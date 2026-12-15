"""Tests for analyze_timing_session (R3 pre-registered timing analysis)."""

from __future__ import annotations

import json
import math
from io import StringIO
from pathlib import Path

import pytest
from django.core.management import CommandError, call_command


def _make_plan_and_dir(tmp_path: Path, items: list[dict[str, str]], seed: int = 42) -> dict:
    from evaluation.battery.timing_session_page import create_timing_session_plan

    plan = create_timing_session_plan(items, seed=seed)
    plan_path = tmp_path / "plano.json"
    plan_path.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    return plan


def _make_export_items(
    plan: dict,
    *,
    overrides: dict[tuple[str, str], dict] | None = None,
    only_indices: set[int] | None = None,
) -> list[dict]:
    overrides = overrides or {}
    out: list[dict] = []
    for idx, entry in enumerate(plan["items"]):
        if only_indices is not None and idx not in only_indices:
            continue
        key = (entry["process"], entry["item"])
        ov = overrides.get(key, {})
        prices = ov.get("prices_chosen", 3 if ov.get("outcome", "done") == "done" else 0)
        out.append(
            {
                "process": entry["process"],
                "item": entry["item"],
                "condition": entry["condition"],
                "block": entry["block"],
                "pair": entry["pair"],
                "events": [{"type": "start", "epoch_ms": 1000, "perf_ms": 10.0}],
                "active_seconds": ov.get("active_seconds", 60.0),
                "examined_candidates": ov.get("examined_candidates", 4),
                "outcome": ov.get("outcome", "done"),
                "prices_chosen": prices,
                "reached_three": ov.get("reached_three", prices >= 3),
                "pauses_count": ov.get("pauses_count", 0),
                "paused_seconds": ov.get("paused_seconds", 0.0),
                "observation": ov.get("observation", "SEGREDO_OBS"),
            }
        )
    return out


def _write_export(
    path: Path,
    *,
    plan_sha256: str,
    items: list[dict],
    rehearsal: bool = False,
) -> Path:
    payload = {
        "plan_sha256": plan_sha256,
        "exported_at": "2027-01-10T14:00:00Z",
        "rehearsal": rehearsal,
        "items": items,
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def test_hand_computed_geometric_mean_ratio_and_no_price_kept(tmp_path: Path):
    from evaluation.battery.timing_session_analysis import analyze_timing_session

    raw = [
        {"process": "P1", "item": f"I{i}", "description": f"SENSITIVE_DESC_P1_{i}"}
        for i in range(1, 5)
    ]
    plan = _make_plan_and_dir(tmp_path, raw, seed=10)

    # Assign exact times per condition:
    # system: [10.0, 40.0] -> geom mean = sqrt(400) = 20.0
    # current_tool: [25.0, 100.0] (100.0 is no_price, must stay in!) -> geom mean = 50.0
    # ratio = 20.0 / 50.0 = 0.40
    sys_times = iter([10.0, 40.0])
    cur_specs = iter([(25.0, "done"), (100.0, "no_price")])
    overrides = {}
    for entry in plan["items"]:
        key = (entry["process"], entry["item"])
        if entry["condition"] == "system":
            overrides[key] = {"active_seconds": next(sys_times)}
        else:
            t, outcome = next(cur_specs)
            overrides[key] = {"active_seconds": t, "outcome": outcome}

    exp_path = _write_export(
        tmp_path / "exp.json",
        plan_sha256=plan["plan_sha256"],
        items=_make_export_items(plan, overrides=overrides),
    )
    out_path = tmp_path / "analysis.json"
    result = analyze_timing_session(
        plan_path=tmp_path / "plano.json",
        export_paths=[exp_path],
        output_path=out_path,
        n_bootstrap_resamples=500,
        seed=42,
    )

    assert out_path.is_file()
    dec = result["decisive"]
    assert math.isclose(dec["geom_mean_seconds"]["system"], 20.0, rel_tol=1e-9)
    assert math.isclose(dec["geom_mean_seconds"]["current_tool"], 50.0, rel_tol=1e-9)
    assert math.isclose(dec["ratio"], 0.40, rel_tol=1e-9)
    assert dec["seed"] == 42
    assert dec["n_resamples"] == 500

    # Sensitivity excludes no_price (100.0): system=20.0, current_tool=25.0 -> ratio=0.80
    sens = result["sensitivity"]["without_no_price"]
    assert math.isclose(sens["ratio"], 0.80, rel_tol=1e-9)
    props = result["sensitivity"]["no_price_proportion"]
    assert props["system"]["no_price_count"] == 0
    assert math.isclose(props["system"]["proportion"], 0.0)
    assert props["current_tool"]["no_price_count"] == 1
    assert props["current_tool"]["total_count"] == 2
    assert math.isclose(props["current_tool"]["proportion"], 0.5)

    # No descriptions or observations leaked into analysis output
    out_text = out_path.read_text(encoding="utf-8")
    assert "SENSITIVE_DESC" not in out_text
    assert "SEGREDO_OBS" not in out_text


def test_stratified_bootstrap_preserves_strata_sizes_and_is_deterministic():
    from evaluation.battery.timing_session_analysis import (
        stratified_geometric_mean_ratio_bootstrap,
    )

    # Two strata with identical values within each (process, condition) stratum,
    # but different across processes.
    # Unstratified bootstrap would vary counts from P1 vs P2 and produce CI width > 0.
    # Stratified bootstrap preserves each (process, condition) stratum size in EVERY resample,
    # so every resample has the exact same ratio!
    records = [
        {"process": "P1", "condition": "system", "active_seconds": 10.0},
        {"process": "P1", "condition": "system", "active_seconds": 10.0},
        {"process": "P1", "condition": "current_tool", "active_seconds": 20.0},
        {"process": "P1", "condition": "current_tool", "active_seconds": 20.0},
        {"process": "P2", "condition": "system", "active_seconds": 100.0},
        {"process": "P2", "condition": "system", "active_seconds": 100.0},
        {"process": "P2", "condition": "current_tool", "active_seconds": 200.0},
        {"process": "P2", "condition": "current_tool", "active_seconds": 200.0},
    ]
    res1 = stratified_geometric_mean_ratio_bootstrap(records, n_resamples=1000, seed=77)
    res2 = stratified_geometric_mean_ratio_bootstrap(records, n_resamples=1000, seed=77)

    assert res1 == res2
    assert math.isclose(res1["ratio"], 0.5, rel_tol=1e-12)
    assert math.isclose(res1["ci_95"][0], 0.5, rel_tol=1e-12)
    assert math.isclose(res1["ci_95"][1], 0.5, rel_tol=1e-12)
    assert math.isclose(res1["ci_90"][0], 0.5, rel_tol=1e-12)
    assert math.isclose(res1["ci_90"][1], 0.5, rel_tol=1e-12)

    # With variation inside strata, determinism by seed holds and different seeds can differ
    varied = [
        {"process": "P1", "condition": "system", "active_seconds": 10.0},
        {"process": "P1", "condition": "system", "active_seconds": 30.0},
        {"process": "P1", "condition": "current_tool", "active_seconds": 20.0},
        {"process": "P1", "condition": "current_tool", "active_seconds": 60.0},
    ]
    v_a1 = stratified_geometric_mean_ratio_bootstrap(varied, n_resamples=500, seed=11)
    v_a2 = stratified_geometric_mean_ratio_bootstrap(varied, n_resamples=500, seed=11)
    v_b = stratified_geometric_mean_ratio_bootstrap(varied, n_resamples=500, seed=99)
    assert v_a1 == v_a2
    assert v_a1["ci_95"] != v_b["ci_95"]


@pytest.mark.parametrize(
    ("ratio", "ci95_l", "ci95_u", "ci90_l", "ci90_u", "expected_outcome", "expected_flag"),
    [
        (0.60, 0.45, 0.79, 0.48, 0.76, "accepted", False),
        (1.02, 0.78, 1.30, 0.80, 1.25, "refuted_tie", False),
        (1.20, 1.01, 1.45, 1.04, 1.40, "refuted_loss", False),
        # 90% CI covers [0.80, 1.25] partially and 95% lower <= 1.00 -> inconclusive
        (0.75, 0.62, 0.92, 0.65, 0.89, "inconclusive", True),
        (0.85, 0.70, 1.05, 0.73, 1.02, "inconclusive", False),
        # Boundary: ci95_u == 0.80 is NOT < 0.80, so not accepted
        (0.79, 0.72, 0.80, 0.74, 0.79, "inconclusive", True),
    ],
)
def test_evaluate_r3_acceptance_all_four_outcomes_and_flag(
    ratio: float,
    ci95_l: float,
    ci95_u: float,
    ci90_l: float,
    ci90_u: float,
    expected_outcome: str,
    expected_flag: bool,
):
    from evaluation.battery.timing_session_analysis import evaluate_r3_acceptance

    res = evaluate_r3_acceptance(ratio, ci95_l, ci95_u, ci90_l, ci90_u)
    assert res["outcome"] == expected_outcome
    assert res["inconclusive_point_below_margin"] is expected_flag


def test_end_to_end_constructed_data_hits_all_four_outcomes_and_flag(tmp_path: Path):
    from evaluation.battery.timing_session_analysis import analyze_timing_session

    raw = [
        {"process": f"P{p}", "item": f"I{i}", "description": f"Item {p}-{i}"}
        for p in range(1, 5)
        for i in range(1, 5)
    ]
    plan = _make_plan_and_dir(tmp_path, raw, seed=42)

    def run_case(name: str, sys_vals: list[float], cur_vals: list[float]) -> dict:
        sys_it = iter(sys_vals)
        cur_it = iter(cur_vals)
        overrides = {}
        for entry in plan["items"]:
            t = next(sys_it) if entry["condition"] == "system" else next(cur_it)
            overrides[(entry["process"], entry["item"])] = {"active_seconds": t}
        exp = _write_export(
            tmp_path / f"{name}.json",
            plan_sha256=plan["plan_sha256"],
            items=_make_export_items(plan, overrides=overrides),
        )
        return analyze_timing_session(
            plan_path=tmp_path / "plano.json",
            export_paths=[exp],
            n_bootstrap_resamples=1000,
            seed=42,
        )["decisive"]

    # 1. accepted: ratio ~ 0.50 everywhere
    acc = run_case("accepted", [50.0] * 8, [100.0] * 8)
    assert acc["outcome"] == "accepted"
    assert acc["inconclusive_point_below_margin"] is False

    # 2. refuted_tie: ratio ~ 1.00 everywhere
    tie = run_case("tie", [100.0] * 8, [100.0] * 8)
    assert tie["outcome"] == "refuted_tie"
    assert tie["inconclusive_point_below_margin"] is False

    # 3. refuted_loss: ratio ~ 1.40 everywhere
    loss = run_case("loss", [140.0] * 8, [100.0] * 8)
    assert loss["outcome"] == "refuted_loss"
    assert loss["inconclusive_point_below_margin"] is False

    # 4. inconclusive with point < 0.80 -> flag True
    # Spread around 0.72 so CI upper crosses >= 0.80 while point estimate stays < 0.80
    inc = run_case(
        "inconclusive_flag",
        [40.0, 120.0, 40.0, 120.0, 40.0, 120.0, 40.0, 120.0],
        [100.0] * 8,
    )
    assert inc["outcome"] == "inconclusive"
    assert inc["ratio"] < 0.80
    assert inc["inconclusive_point_below_margin"] is True


def test_refusals_mismatch_rehearsal_duplicate_unknown_and_missing_count(tmp_path: Path):
    from evaluation.battery.timing_session_analysis import analyze_timing_session

    raw = [
        {"process": "P1", "item": f"I{i}", "description": f"HIDDEN_DESC_{i}"} for i in range(1, 5)
    ] + [
        {"process": "P2", "item": f"I{i}", "description": f"HIDDEN_DESC_P2_{i}"}
        for i in range(1, 5)
    ]
    plan = _make_plan_and_dir(tmp_path, raw, seed=42)
    plan_path = tmp_path / "plano.json"
    all_items = _make_export_items(plan)

    # 1. Plan sha256 mismatch
    bad_hash_exp = _write_export(
        tmp_path / "bad_hash.json",
        plan_sha256="0" * 64,
        items=all_items,
    )
    with pytest.raises(ValueError, match="plan_sha256"):
        analyze_timing_session(plan_path=plan_path, export_paths=[bad_hash_exp])

    # 2. Rehearsal export refused
    reh_exp = _write_export(
        tmp_path / "reh.json",
        plan_sha256=plan["plan_sha256"],
        items=all_items,
        rehearsal=True,
    )
    with pytest.raises(ValueError, match="rehearsal"):
        analyze_timing_session(plan_path=plan_path, export_paths=[reh_exp])

    # 3. Duplicate item across two exports
    day1 = _write_export(
        tmp_path / "day1.json",
        plan_sha256=plan["plan_sha256"],
        items=all_items[:5],
    )
    day2_dup = _write_export(
        tmp_path / "day2_dup.json",
        plan_sha256=plan["plan_sha256"],
        items=all_items[4:],
    )
    with pytest.raises(ValueError, match="duplicate|twice"):
        analyze_timing_session(plan_path=plan_path, export_paths=[day1, day2_dup])

    # 4. Unknown item outside the plan
    unknown_item = {**all_items[0], "item": "UNKNOWN-999"}
    unk_exp = _write_export(
        tmp_path / "unk.json",
        plan_sha256=plan["plan_sha256"],
        items=[unknown_item, *all_items[1:]],
    )
    with pytest.raises(ValueError, match="outside the plan|unknown"):
        analyze_timing_session(plan_path=plan_path, export_paths=[unk_exp])

    # 5. Missing plan items reported by count only (never descriptions)
    partial_exp = _write_export(
        tmp_path / "partial.json",
        plan_sha256=plan["plan_sha256"],
        items=all_items[:6],
    )
    out_file = tmp_path / "partial_out.json"
    stdout_buf = StringIO()
    call_command(
        "analyze_timing_session",
        str(partial_exp),
        plan=str(plan_path),
        output=str(out_file),
        bootstrap_resamples=200,
        seed=42,
        stdout=stdout_buf,
    )
    out_json = json.loads(out_file.read_text(encoding="utf-8"))
    assert out_json["plan_items_count"] == 8
    assert out_json["done_items_count"] == 6
    assert out_json["missing_items_count"] == 2
    assert "HIDDEN_DESC" not in stdout_buf.getvalue()
    assert "HIDDEN_DESC" not in out_file.read_text(encoding="utf-8")


def test_two_exports_merged_and_candidates_descriptives_with_zeros(tmp_path: Path):
    raw = [
        {"process": "P1", "item": f"I{i}", "description": f"Desc P1 {i}"} for i in range(1, 5)
    ] + [{"process": "P2", "item": f"I{i}", "description": f"Desc P2 {i}"} for i in range(1, 5)]
    plan = _make_plan_and_dir(tmp_path, raw, seed=42)

    sys_cands = iter([0, 0, 2, 10])
    cur_cands = iter([1, 3, 5, 7])
    sys_prices = iter([0, 2, 3, 4])
    cur_prices = iter([1, 3, 3, 2])
    overrides = {}
    for entry in plan["items"]:
        key = (entry["process"], entry["item"])
        if entry["condition"] == "system":
            c = next(sys_cands)
            p = next(sys_prices)
        else:
            c = next(cur_cands)
            p = next(cur_prices)
        overrides[key] = {
            "active_seconds": 30.0 if entry["condition"] == "system" else 60.0,
            "examined_candidates": c,
            "prices_chosen": p,
            "reached_three": p >= 3,
        }

    all_items = _make_export_items(plan, overrides=overrides)
    day1 = _write_export(
        tmp_path / "day1.json",
        plan_sha256=plan["plan_sha256"],
        items=all_items[:4],
    )
    day2 = _write_export(
        tmp_path / "day2.json",
        plan_sha256=plan["plan_sha256"],
        items=all_items[4:],
    )
    out_path = tmp_path / "merged_analysis.json"
    call_command(
        "analyze_timing_session",
        "--plan",
        str(tmp_path / "plano.json"),
        "--exports",
        str(day1),
        str(day2),
        "--output",
        str(out_path),
        "--bootstrap-resamples",
        "200",
        "--seed",
        "42",
    )

    data = json.loads(out_path.read_text(encoding="utf-8"))
    assert data["done_items_count"] == 8
    assert data["missing_items_count"] == 0

    cand_sys = data["descriptives"]["examined_candidates"]["system"]
    # [0, 0, 2, 10] -> mean=3.0, median=1.0, q1=0.0, q3=4.0 (linear interpolation)
    assert cand_sys["zeros_count"] == 2
    assert math.isclose(cand_sys["mean"], 3.0)
    assert math.isclose(cand_sys["median"], 1.0)
    assert math.isclose(cand_sys["q1"], 0.0)
    assert math.isclose(cand_sys["q3"], 4.0)
    assert "geom_mean" not in cand_sys

    prices_sys = data["descriptives"]["prices_chosen"]["system"]
    assert prices_sys["reached_three_count"] == 2
    assert math.isclose(prices_sys["reached_three_proportion"], 0.5)

    points = data["descriptives"]["per_item_points"]
    assert len(points) == 8
    for pt in points:
        assert set(["process", "condition", "t", "candidates", "outcome"]).issubset(pt.keys())
        assert "description" not in pt


def test_command_rejects_positional_and_flag_exports_together(tmp_path: Path):
    plan = _make_plan_and_dir(
        tmp_path,
        [
            {"process": "P1", "item": "I1", "description": "A"},
            {"process": "P1", "item": "I2", "description": "B"},
        ],
    )
    e1 = _write_export(
        tmp_path / "e1.json", plan_sha256=plan["plan_sha256"], items=_make_export_items(plan)
    )
    with pytest.raises(CommandError, match="not both"):
        call_command(
            "analyze_timing_session",
            str(e1),
            plan=str(tmp_path / "plano.json"),
            exports=[str(e1)],
        )
