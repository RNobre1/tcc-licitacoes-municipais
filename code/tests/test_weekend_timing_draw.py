"""Tests for draw_weekend_items (January controlled weekends timing, C52)."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

import pytest
from django.core.management import CommandError, call_command


def _make_items(procurement: str, count: int, *, start: int = 1) -> list[dict[str, object]]:
    return [
        {
            "procurement": procurement,
            "item": f"I{idx:02d}",
            "description": f"Descricao {procurement} item {idx}",
            "unit": "UN",
            "quantity": idx,
        }
        for idx in range(start, start + count)
    ]


def _assert_alternating_blocks_max_three(plan: dict) -> None:
    items = plan["items"]
    assert items
    runs: list[tuple[str, int]] = []
    cur_cond = items[0]["condition"]
    cur_len = 1
    for entry in items[1:]:
        if entry["condition"] == cur_cond:
            cur_len += 1
        else:
            runs.append((cur_cond, cur_len))
            cur_cond = entry["condition"]
            cur_len = 1
    runs.append((cur_cond, cur_len))

    for cond, length in runs:
        assert cond in ("system", "current_tool")
        assert 1 <= length <= 3

    for left, right in zip(runs, runs[1:], strict=False):
        assert left[0] != right[0]

    # Blocks in plan["items"] match those contiguous runs
    block_ids = [entry["block"] for entry in items]
    assert block_ids == sorted(block_ids)
    assert block_ids[0] == 1
    assert block_ids[-1] == plan["blocks_count"]

    by_block: dict[int, list[dict]] = {}
    for entry in items:
        by_block.setdefault(entry["block"], []).append(entry)
    for blk_items in by_block.values():
        assert 1 <= len(blk_items) <= 3
        assert len({it["condition"] for it in blk_items}) == 1
    for b1, b2 in zip(sorted(by_block), sorted(by_block)[1:], strict=False):
        assert by_block[b1][0]["condition"] != by_block[b2][0]["condition"]


def test_draw_requires_non_negative_int_seed(tmp_path: Path):
    from evaluation.battery.weekend_timing_draw import draw_weekend_items

    items = _make_items("PROC-1", 10)
    with pytest.raises(ValueError, match="seed"):
        draw_weekend_items(items, seed=-1)
    with pytest.raises(ValueError, match="seed"):
        draw_weekend_items(items, seed=True)  # type: ignore[arg-type]

    in_path = tmp_path / "input.json"
    in_path.write_text(json.dumps(items), encoding="utf-8")
    with pytest.raises(CommandError, match="seed"):
        call_command("draw_weekend_items", str(in_path), output_dir=str(tmp_path / "out"))


def test_draw_reproducible_byte_identical_and_records_input_sha256(tmp_path: Path):
    from evaluation.battery.timing_session_page import compute_plan_sha256
    from evaluation.battery.weekend_timing_draw import run_weekend_draw
    from evaluation.files import file_sha256

    items = _make_items("PROC-1", 25)
    in_a = tmp_path / "in_a.json"
    in_b = tmp_path / "in_b.json"
    in_a.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")
    # Same procurement items in reversed order -> same canonical queue input_sha256 & day plans
    in_b.write_text(json.dumps(list(reversed(items)), ensure_ascii=False), encoding="utf-8")

    out_a1 = tmp_path / "out_a1"
    out_a2 = tmp_path / "out_a2"
    out_b = tmp_path / "out_b"
    out_c = tmp_path / "out_c"

    run_weekend_draw(input_path=in_a, output_dir=out_a1, seed=12345)
    run_weekend_draw(input_path=in_a, output_dir=out_a2, seed=12345)
    run_weekend_draw(input_path=in_b, output_dir=out_b, seed=12345)
    run_weekend_draw(input_path=in_a, output_dir=out_c, seed=99999)

    for fname in ("plano-sabado.json", "plano-domingo.json", "plano-fim-de-semana.json"):
        assert (out_a1 / fname).read_bytes() == (out_a2 / fname).read_bytes()

    for fname in ("plano-sabado.json", "plano-domingo.json"):
        assert (out_a1 / fname).read_bytes() == (out_b / fname).read_bytes()

    assert (out_a1 / "plano-sabado.json").read_bytes() != (out_c / "plano-sabado.json").read_bytes()

    sat = json.loads((out_a1 / "plano-sabado.json").read_text(encoding="utf-8"))
    sun = json.loads((out_a1 / "plano-domingo.json").read_text(encoding="utf-8"))
    summary = json.loads((out_a1 / "plano-fim-de-semana.json").read_text(encoding="utf-8"))

    assert sat["seed"] == 12345
    assert sun["seed"] == 12345
    assert summary["seed"] == 12345
    assert sat["input_sha256"] == sun["input_sha256"] == summary["input_sha256"]
    assert summary["input_file_sha256"] == file_sha256(in_a)
    assert sat["plan_sha256"] == compute_plan_sha256(sat)
    assert sun["plan_sha256"] == compute_plan_sha256(sun)
    assert sat["plan_sha256"] != sun["plan_sha256"]
    assert sat["weekend_day"] == "saturday"
    assert sun["weekend_day"] == "sunday"


def test_draw_draws_20_when_first_procurement_has_more_than_20():
    from evaluation.battery.weekend_timing_draw import draw_weekend_items

    items = _make_items("PROC-1", 28) + _make_items("PROC-2", 10)
    res = draw_weekend_items(items, seed=77)
    sat = res["saturday_plan"]
    sun = res["sunday_plan"]

    assert sat["items_count"] == 20
    assert sun["items_count"] == 20
    assert res["summary"]["drawn_count"] == 20
    assert res["summary"]["target_size"] == 20
    assert res["summary"]["group_a_count"] == 10
    assert res["summary"]["group_b_count"] == 10

    assert {it["procurement"] for it in sat["items"]} == {"PROC-1"}
    assert {it["procurement"] for it in sun["items"]} == {"PROC-1"}

    sat_keys = {(it["procurement"], it["item"]) for it in sat["items"]}
    sun_keys = {(it["procurement"], it["item"]) for it in sun["items"]}
    assert sat_keys == sun_keys
    assert len(sat_keys) == 20


def test_draw_completes_from_next_procurement_in_queue_order_and_balances_per_procurement():
    from evaluation.battery.weekend_timing_draw import draw_weekend_items

    # Queue: PROC-1 has 13 items, PROC-2 has 15 items.
    # All 13 of PROC-1 enter; 7 are drawn from PROC-2 (total 20).
    # Split within PROC-1: |A - B| <= 1 (6 vs 7 or 7 vs 6).
    # Split within PROC-2: |A - B| <= 1 (3 vs 4 or 4 vs 3).
    # Total A vs B: |A - B| <= 1 -> exactly 10 and 10!
    queue_12 = [
        {"procurement": "PROC-1", "items": _make_items("PROC-1", 13)},
        {"procurement": "PROC-2", "items": _make_items("PROC-2", 15)},
    ]
    res = draw_weekend_items(queue_12, seed=2026)
    sat = res["saturday_plan"]
    sun = res["sunday_plan"]

    assert sat["items_count"] == 20
    assert sun["items_count"] == 20
    proc_counts = Counter(it["procurement"] for it in sat["items"])
    assert proc_counts == {"PROC-1": 13, "PROC-2": 7}
    assert Counter(it["procurement"] for it in sun["items"]) == {"PROC-1": 13, "PROC-2": 7}

    # Check A/B balance within each procurement and in total
    group_by_key = {(it["procurement"], it["item"]): it["weekend_group"] for it in sat["items"]}
    for proc in ("PROC-1", "PROC-2"):
        a_cnt = sum(1 for (p, _), g in group_by_key.items() if p == proc and g == "A")
        b_cnt = sum(1 for (p, _), g in group_by_key.items() if p == proc and g == "B")
        assert abs(a_cnt - b_cnt) <= 1

    total_a = sum(1 for g in group_by_key.values() if g == "A")
    total_b = sum(1 for g in group_by_key.values() if g == "B")
    assert total_a == 10
    assert total_b == 10

    # Reversing queue order changes input_sha256 and drawn items (all 15 of PROC-2 + 5 of PROC-1)
    queue_21 = list(reversed(queue_12))
    res_rev = draw_weekend_items(queue_21, seed=2026)
    assert res_rev["summary"]["input_sha256"] != res["summary"]["input_sha256"]
    assert Counter(it["procurement"] for it in res_rev["saturday_plan"]["items"]) == {
        "PROC-2": 15,
        "PROC-1": 5,
    }


def test_draw_fewer_than_20_allowed_by_default_and_refused_with_require_full():
    from evaluation.battery.weekend_timing_draw import draw_weekend_items

    # Odd total < 20 across two procurements: 11 + 6 = 17 items (A/B split 9 vs 8)
    items = _make_items("PROC-1", 11) + _make_items("PROC-2", 6)
    res = draw_weekend_items(items, seed=55)
    assert res["summary"]["target_size"] == 20
    assert res["summary"]["drawn_count"] == 17
    assert res["saturday_plan"]["items_count"] == 17
    assert res["sunday_plan"]["items_count"] == 17
    assert {res["summary"]["group_a_count"], res["summary"]["group_b_count"]} == {8, 9}

    _assert_alternating_blocks_max_three(res["saturday_plan"])
    _assert_alternating_blocks_max_three(res["sunday_plan"])

    with pytest.raises(ValueError, match="20"):
        draw_weekend_items(items, seed=55, require_full=True)


def test_draw_swaps_tools_on_sunday_with_independent_order():
    from evaluation.battery.weekend_timing_draw import draw_weekend_items

    items = _make_items("PROC-1", 20)
    res = draw_weekend_items(items, seed=31415)
    sat = res["saturday_plan"]
    sun = res["sunday_plan"]

    _assert_alternating_blocks_max_three(sat)
    _assert_alternating_blocks_max_three(sun)

    sat_by_key = {(it["procurement"], it["item"]): it for it in sat["items"]}
    sun_by_key = {(it["procurement"], it["item"]): it for it in sun["items"]}

    for key, sat_it in sat_by_key.items():
        sun_it = sun_by_key[key]
        assert sat_it["weekend_group"] == sun_it["weekend_group"]
        if sat_it["weekend_group"] == "A":
            assert sat_it["condition"] == "current_tool"
            assert sun_it["condition"] == "system"
        else:
            assert sat_it["weekend_group"] == "B"
            assert sat_it["condition"] == "system"
            assert sun_it["condition"] == "current_tool"

    sat_seq = [(it["procurement"], it["item"]) for it in sat["items"]]
    sun_seq = [(it["procurement"], it["item"]) for it in sun["items"]]
    assert sat_seq != sun_seq
    # Not simply A/B blocks in identical order either
    sat_group_seq = [it["weekend_group"] for it in sat["items"]]
    sun_group_seq = [it["weekend_group"] for it in sun["items"]]
    assert sat_group_seq != sun_group_seq

    # Both days can independently draw starting tool across seeds
    starts_sat = {
        draw_weekend_items(items, seed=s)["saturday_plan"]["items"][0]["condition"]
        for s in range(1, 20)
    }
    starts_sun = {
        draw_weekend_items(items, seed=s)["sunday_plan"]["items"][0]["condition"]
        for s in range(1, 20)
    }
    assert starts_sat == {"system", "current_tool"}
    assert starts_sun == {"system", "current_tool"}


def test_draw_refuses_to_overwrite_existing_plan_and_enforces_repo_privacy(tmp_path: Path):
    from evaluation.battery.weekend_timing_draw import run_weekend_draw

    items = _make_items("PROC-1", 10)
    in_path = tmp_path / "items.json"
    in_path.write_text(json.dumps(items), encoding="utf-8")

    out_dir = tmp_path / "plans"
    run_weekend_draw(input_path=in_path, output_dir=out_dir, seed=7)

    with pytest.raises(ValueError, match="overwrite|exists"):
        run_weekend_draw(input_path=in_path, output_dir=out_dir, seed=7)

    # Also refuses when only one of the plan files exists
    partial_dir = tmp_path / "partial"
    partial_dir.mkdir()
    (partial_dir / "plano-sabado.json").write_text("{}", encoding="utf-8")
    with pytest.raises(ValueError, match="overwrite|exists"):
        run_weekend_draw(input_path=in_path, output_dir=partial_dir, seed=7)

    # Enforces git repo privacy (unless under dados-dominio/)
    fake_repo = tmp_path / "repo"
    (fake_repo / ".git").mkdir(parents=True)
    with pytest.raises(ValueError, match="git repository|dados-dominio"):
        run_weekend_draw(input_path=in_path, output_dir=fake_repo / "out", seed=7)

    allowed = fake_repo / "dados-dominio" / "janeiro"
    summary = run_weekend_draw(input_path=in_path, output_dir=allowed, seed=7)
    assert Path(summary["saturday_plan_path"]).is_file()
    assert Path(summary["sunday_plan_path"]).is_file()


def test_draw_command_smoke_with_require_full_and_flat_or_queue_input(tmp_path: Path):
    items = _make_items("PROC-A", 8) + _make_items("PROC-B", 8)
    in_path = tmp_path / "queue.json"
    in_path.write_text(json.dumps(items), encoding="utf-8")

    out_ok = tmp_path / "ok"
    call_command(
        "draw_weekend_items",
        input=str(in_path),
        output_dir=str(out_ok),
        seed=42,
    )
    assert (out_ok / "plano-sabado.json").is_file()
    assert (out_ok / "plano-domingo.json").is_file()
    assert (out_ok / "plano-fim-de-semana.json").is_file()

    out_strict = tmp_path / "strict"
    with pytest.raises(CommandError, match="20"):
        call_command(
            "draw_weekend_items",
            str(in_path),
            output_dir=str(out_strict),
            seed=42,
            require_full=True,
        )
