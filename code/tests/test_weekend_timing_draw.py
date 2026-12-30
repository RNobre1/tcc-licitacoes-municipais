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


def test_draw_requires_non_negative_int_seed_and_portuguese_errors(tmp_path: Path):
    from evaluation.battery.weekend_timing_draw import draw_weekend_items

    items = _make_items("PROC-1", 20)
    with pytest.raises(ValueError, match="semente|seed"):
        draw_weekend_items(items, seed=-1)
    with pytest.raises(ValueError, match="semente|seed"):
        draw_weekend_items(items, seed=True)  # type: ignore[arg-type]

    in_path = tmp_path / "input.json"
    in_path.write_text(json.dumps(items), encoding="utf-8")
    with pytest.raises(CommandError, match="semente|--seed"):
        call_command(
            "draw_weekend_items",
            str(in_path),
            output_dir=str(tmp_path / "out"),
            first_weekend=True,
        )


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

    run_weekend_draw(input_path=in_a, output_dir=out_a1, seed=12345, first_weekend=True)
    run_weekend_draw(input_path=in_a, output_dir=out_a2, seed=12345, first_weekend=True)
    run_weekend_draw(input_path=in_b, output_dir=out_b, seed=12345, first_weekend=True)
    run_weekend_draw(input_path=in_a, output_dir=out_c, seed=99999, first_weekend=True)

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
    assert summary["first_weekend"] is True
    assert summary["previous_plan_sha256"] is None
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
    assert res["summary"]["fewer_than_target"] is False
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

    group_by_key = {(it["procurement"], it["item"]): it["weekend_group"] for it in sat["items"]}
    for proc in ("PROC-1", "PROC-2"):
        a_cnt = sum(1 for (p, _), g in group_by_key.items() if p == proc and g == "A")
        b_cnt = sum(1 for (p, _), g in group_by_key.items() if p == proc and g == "B")
        assert abs(a_cnt - b_cnt) <= 1

    total_a = sum(1 for g in group_by_key.values() if g == "A")
    total_b = sum(1 for g in group_by_key.values() if g == "B")
    assert total_a == 10
    assert total_b == 10

    queue_21 = list(reversed(queue_12))
    res_rev = draw_weekend_items(queue_21, seed=2026)
    assert res_rev["summary"]["input_sha256"] != res["summary"]["input_sha256"]
    assert Counter(it["procurement"] for it in res_rev["saturday_plan"]["items"]) == {
        "PROC-2": 15,
        "PROC-1": 5,
    }


def test_draw_refuses_fewer_than_20_by_default_and_writes_nothing_until_allow_fewer(tmp_path: Path):
    from io import StringIO

    from evaluation.battery.weekend_timing_draw import draw_weekend_items, run_weekend_draw

    # 11 + 6 = 17 items (missing 3 for 20)
    items = _make_items("PROC-1", 11) + _make_items("PROC-2", 6)
    with pytest.raises(ValueError, match=r"3.*próxima contratação.*20"):
        draw_weekend_items(items, seed=55)

    in_path = tmp_path / "short_queue.json"
    in_path.write_text(json.dumps(items), encoding="utf-8")
    out_refused = tmp_path / "refused_out"

    # Refuses by default and writes nothing
    with pytest.raises(CommandError, match=r"3.*próxima contratação.*20"):
        call_command(
            "draw_weekend_items",
            str(in_path),
            output_dir=str(out_refused),
            seed=55,
            first_weekend=True,
        )
    assert not out_refused.exists()

    # --require-full was replaced by --allow-fewer
    with pytest.raises(TypeError):
        run_weekend_draw(  # type: ignore[call-arg]
            input_path=in_path,
            output_dir=tmp_path / "old_flag",
            seed=55,
            first_weekend=True,
            require_full=True,
        )

    # With allow_fewer / --allow-fewer it draws what there is and outputs say so
    out_fewer = tmp_path / "allow_fewer_out"
    stdout = StringIO()
    call_command(
        "draw_weekend_items",
        str(in_path),
        output_dir=str(out_fewer),
        seed=55,
        first_weekend=True,
        allow_fewer=True,
        stdout=stdout,
    )
    summary = json.loads((out_fewer / "plano-fim-de-semana.json").read_text(encoding="utf-8"))
    assert summary["drawn_count"] == 17
    assert summary["target_size"] == 20
    assert summary["allow_fewer"] is True
    assert summary["fewer_than_target"] is True
    assert summary["missing_for_target"] == 3
    assert {summary["group_a_count"], summary["group_b_count"]} == {8, 9}
    assert "17" in stdout.getvalue() and "20" in stdout.getvalue()
    assert "--allow-fewer" in stdout.getvalue() or "abaixo" in stdout.getvalue().lower()

    sat = json.loads((out_fewer / "plano-sabado.json").read_text(encoding="utf-8"))
    sun = json.loads((out_fewer / "plano-domingo.json").read_text(encoding="utf-8"))
    _assert_alternating_blocks_max_three(sat)
    _assert_alternating_blocks_max_three(sun)

    # Real draw with --sample-size < 20 must also mark in output and summary that it is below 20
    items25 = _make_items("PROC-SS", 25)
    in25 = tmp_path / "full25.json"
    in25.write_text(json.dumps(items25), encoding="utf-8")
    out_ss = tmp_path / "sample_size_12"
    stdout_ss = StringIO()
    call_command(
        "draw_weekend_items",
        str(in25),
        output_dir=str(out_ss),
        seed=55,
        first_weekend=True,
        sample_size=12,
        stdout=stdout_ss,
    )
    sum_ss = json.loads((out_ss / "plano-fim-de-semana.json").read_text(encoding="utf-8"))
    assert sum_ss["drawn_count"] == 12
    assert sum_ss["target_size"] == 12
    assert sum_ss["rule_target_size"] == 20
    assert sum_ss["below_rule_target"] is True
    assert sum_ss["missing_for_rule_target"] == 8
    assert "12" in stdout_ss.getvalue() and "20" in stdout_ss.getvalue()
    assert "regra" in stdout_ss.getvalue().lower()
    assert "abaixo" in stdout_ss.getvalue().lower()


def test_day_first_condition_matches_first_block_including_review_seven_item_case():
    from evaluation.battery.weekend_timing_draw import draw_weekend_items

    # Exact case reported by independent review: 7 items, procurement "P0",
    # item "000" to "006", seed=1 -> Saturday first item is "system".
    p0_items = [
        {
            "procurement": "P0",
            "item": f"{i:03d}",
            "description": f"Item {i:03d}",
        }
        for i in range(7)
    ]
    res7 = draw_weekend_items(p0_items, seed=1, allow_fewer=True)
    for day_key in ("saturday_plan", "sunday_plan"):
        plan = res7[day_key]
        _assert_alternating_blocks_max_three(plan)
        first_block_cond = plan["pairs"][0]["blocks"][0]["condition"]
        assert plan["items"][0]["condition"] == first_block_cond
        assert plan["day_first_condition"] == first_block_cond
        expected_second = "current_tool" if first_block_cond == "system" else "system"
        assert plan["day_second_condition"] == expected_second

    # Exhaustive check across seeds 1..30 and item counts 2..20
    for count in (2, 3, 5, 7, 11, 17, 20):
        sample = _make_items("P0", count)
        for seed in range(1, 31):
            drawn = draw_weekend_items(sample, seed=seed, allow_fewer=True)
            for day_key in ("saturday_plan", "sunday_plan"):
                plan = drawn[day_key]
                assert plan["day_first_condition"] == plan["items"][0]["condition"]
                assert plan["day_first_condition"] == plan["pairs"][0]["blocks"][0]["condition"]
                assert plan["day_second_condition"] != plan["day_first_condition"]


def test_weekend_flag_exclusivity_and_previous_plan_refuses_repeated_procurement(tmp_path: Path):
    w1_items = _make_items("PROC-W1-A", 12) + _make_items("PROC-W1-B", 10)
    w1_in = tmp_path / "w1.json"
    w1_in.write_text(json.dumps(w1_items), encoding="utf-8")
    w1_dir = tmp_path / "w1_out"

    # Neither --first-weekend nor --previous-plan -> Portuguese CommandError
    with pytest.raises(CommandError, match=r"--first-weekend.*--previous-plan"):
        call_command("draw_weekend_items", str(w1_in), output_dir=str(w1_dir), seed=10)

    # Both --first-weekend and --previous-plan -> Portuguese CommandError
    with pytest.raises(CommandError, match=r"--first-weekend.*--previous-plan"):
        call_command(
            "draw_weekend_items",
            str(w1_in),
            output_dir=str(w1_dir),
            seed=10,
            first_weekend=True,
            previous_plan=str(tmp_path / "fake.json"),
        )

    call_command(
        "draw_weekend_items",
        str(w1_in),
        output_dir=str(w1_dir),
        seed=10,
        first_weekend=True,
    )
    prev_plan_path = w1_dir / "plano-sabado.json"
    prev_plan = json.loads(prev_plan_path.read_text(encoding="utf-8"))

    # Weekend 2 input reusing PROC-W1-B must be refused by name before anything is written
    w2_bad_items = _make_items("PROC-W2-NEW", 15) + _make_items("PROC-W1-B", 10)
    w2_bad_in = tmp_path / "w2_bad.json"
    w2_bad_in.write_text(json.dumps(w2_bad_items), encoding="utf-8")
    w2_bad_dir = tmp_path / "w2_bad_out"
    with pytest.raises(CommandError, match=r"PROC-W1-B"):
        call_command(
            "draw_weekend_items",
            str(w2_bad_in),
            output_dir=str(w2_bad_dir),
            seed=20,
            previous_plan=str(prev_plan_path),
        )
    assert not w2_bad_dir.exists()

    # Valid Weekend 2 with disjoint procurements succeeds and records previous_plan SHA-256
    w2_ok_items = _make_items("PROC-W2-NEW", 22)
    w2_ok_in = tmp_path / "w2_ok.json"
    w2_ok_in.write_text(json.dumps(w2_ok_items), encoding="utf-8")
    w2_ok_dir = tmp_path / "w2_ok_out"
    call_command(
        "draw_weekend_items",
        str(w2_ok_in),
        output_dir=str(w2_ok_dir),
        seed=20,
        previous_plan=str(prev_plan_path),
    )
    w2_summary = json.loads((w2_ok_dir / "plano-fim-de-semana.json").read_text(encoding="utf-8"))
    assert w2_summary["first_weekend"] is False
    assert w2_summary["previous_plan_sha256"] == prev_plan["plan_sha256"]

    # Case/whitespace variants against --previous-plan must be refused before writing
    for variant in ("proc-w1-b", " PROC-W1-B ", "PROC-W1-B  "):
        w2_var_in = tmp_path / f"w2_var_{abs(hash(variant))}.json"
        w2_var_in.write_text(
            json.dumps(_make_items("PROC-W2-VAR", 12) + _make_items(variant, 10)),
            encoding="utf-8",
        )
        w2_var_dir = tmp_path / f"w2_var_out_{abs(hash(variant))}"
        with pytest.raises(CommandError, match="repetida|já usada"):
            call_command(
                "draw_weekend_items",
                str(w2_var_in),
                output_dir=str(w2_var_dir),
                seed=21,
                previous_plan=str(prev_plan_path),
            )
        assert not w2_var_dir.exists()

    # R3 session plan passed to --previous-plan must be refused in Portuguese
    from evaluation.battery.timing_session_page import create_timing_session_plan

    r3_raw = _make_items("R3-PROC", 12)
    r3_plan = create_timing_session_plan(r3_raw, seed=42)
    r3_plan_path = tmp_path / "plano-r3.json"
    r3_plan_path.write_text(json.dumps(r3_plan), encoding="utf-8")
    r3_rejected_dir = tmp_path / "r3_rejected"
    with pytest.raises(CommandError, match="weekend_day|fim de semana|R3"):
        call_command(
            "draw_weekend_items",
            str(w2_ok_in),
            output_dir=str(r3_rejected_dir),
            seed=22,
            previous_plan=str(r3_plan_path),
        )
    assert not r3_rejected_dir.exists()


def test_draw_normalizes_procurement_names_in_queue_and_preserves_written_name():
    from evaluation.battery.weekend_timing_draw import draw_weekend_items

    # Queue duplicate with different case / inner / outer spaces (nested and flat)
    nested_dup = [
        {"procurement": "PREGAO  A", "items": _make_items("PREGAO  A", 12)},
        {"procurement": " pregao a ", "items": _make_items(" pregao a ", 10)},
    ]
    with pytest.raises(ValueError, match="duplicada"):
        draw_weekend_items(nested_dup, seed=1)

    flat_non_contig = (
        _make_items("PREGAO-A", 12) + _make_items("PROC-B", 5) + _make_items(" pregao-a", 5)
    )
    with pytest.raises(ValueError, match="contígua|repete"):
        draw_weekend_items(flat_non_contig, seed=1)

    flat_adj_diff_spelling = _make_items("PREGAO-A", 10) + _make_items("pregao-a", 10)
    with pytest.raises(ValueError, match="grafia|repete"):
        draw_weekend_items(flat_adj_diff_spelling, seed=1)

    # Consistent written name with spaces/mixed case is kept verbatim in outputs
    written_name = "  Pregao  Alfa "
    res = draw_weekend_items(_make_items(written_name, 20), seed=3)
    assert {it["procurement"] for it in res["saturday_plan"]["items"]} == {written_name}
    assert {it["procurement"] for it in res["sunday_plan"]["items"]} == {written_name}
    assert res["summary"]["procurements"][0]["procurement"] == written_name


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
    sat_group_seq = [it["weekend_group"] for it in sat["items"]]
    sun_group_seq = [it["weekend_group"] for it in sun["items"]]
    assert sat_group_seq != sun_group_seq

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

    items = _make_items("PROC-1", 20)
    in_path = tmp_path / "items.json"
    in_path.write_text(json.dumps(items), encoding="utf-8")

    out_dir = tmp_path / "plans"
    run_weekend_draw(input_path=in_path, output_dir=out_dir, seed=7, first_weekend=True)

    with pytest.raises(ValueError, match="sobrescrever"):
        run_weekend_draw(input_path=in_path, output_dir=out_dir, seed=7, first_weekend=True)

    # Also refuses when only one of the plan files exists
    partial_dir = tmp_path / "partial"
    partial_dir.mkdir()
    (partial_dir / "plano-sabado.json").write_text("{}", encoding="utf-8")
    with pytest.raises(ValueError, match="sobrescrever"):
        run_weekend_draw(input_path=in_path, output_dir=partial_dir, seed=7, first_weekend=True)

    # Enforces git repo privacy (unless under dados-dominio/) in Portuguese
    fake_repo = tmp_path / "repo"
    (fake_repo / ".git").mkdir(parents=True)
    with pytest.raises(ValueError, match="repositório git|dados-dominio"):
        run_weekend_draw(
            input_path=in_path, output_dir=fake_repo / "out", seed=7, first_weekend=True
        )

    allowed = fake_repo / "dados-dominio" / "janeiro"
    summary = run_weekend_draw(input_path=in_path, output_dir=allowed, seed=7, first_weekend=True)
    assert Path(summary["saturday_plan_path"]).is_file()
    assert Path(summary["sunday_plan_path"]).is_file()
