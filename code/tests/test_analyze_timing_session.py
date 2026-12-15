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
        key = (entry["procurement"], entry["item"])
        ov = overrides.get(key, {})
        prices = ov.get("prices_chosen", 3 if ov.get("outcome", "done") == "done" else 0)
        out.append(
            {
                "procurement": entry["procurement"],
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
        {"procurement": "P1", "item": f"I{i}", "description": f"SENSITIVE_DESC_P1_{i}"}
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
        key = (entry["procurement"], entry["item"])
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
    assert result["long_items"] == []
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


def test_stratified_bootstrap_preserves_strata_sizes_determinism_and_ci_levels():
    from evaluation.battery.timing_session_analysis import (
        _percentile_interval,
        stratified_geometric_mean_ratio_bootstrap,
    )

    # Two strata with identical values within each (procurement, condition) stratum,
    # but different across procurements.
    records = [
        {"procurement": "P1", "condition": "system", "active_seconds": 10.0},
        {"procurement": "P1", "condition": "system", "active_seconds": 10.0},
        {"procurement": "P1", "condition": "current_tool", "active_seconds": 20.0},
        {"procurement": "P1", "condition": "current_tool", "active_seconds": 20.0},
        {"procurement": "P2", "condition": "system", "active_seconds": 100.0},
        {"procurement": "P2", "condition": "system", "active_seconds": 100.0},
        {"procurement": "P2", "condition": "current_tool", "active_seconds": 200.0},
        {"procurement": "P2", "condition": "current_tool", "active_seconds": 200.0},
    ]
    res1 = stratified_geometric_mean_ratio_bootstrap(records, n_resamples=1000, seed=77)
    res2 = stratified_geometric_mean_ratio_bootstrap(records, n_resamples=1000, seed=77)

    assert res1 == res2
    assert math.isclose(res1["ratio"], 0.5, rel_tol=1e-12)
    assert math.isclose(res1["ci_95"][0], 0.5, rel_tol=1e-12)
    assert math.isclose(res1["ci_95"][1], 0.5, rel_tol=1e-12)
    assert math.isclose(res1["ci_90"][0], 0.5, rel_tol=1e-12)
    assert math.isclose(res1["ci_90"][1], 0.5, rel_tol=1e-12)

    # A19, A20, A21: Exact quantile indices check (proves alpha/2 vs alpha on lower & 0.05 vs 0.10)
    grid = [float(i) for i in range(1000)]
    assert _percentile_interval(grid, alpha=0.05) == [25.0, 975.0]
    assert _percentile_interval(grid, alpha=0.10) == [50.0, 950.0]

    # Varied symmetric dataset around 1.0:
    # - ci_95 strictly wider than ci_90 on both sides (kills A19, A20)
    # - product ci_95[0]*ci_95[1] close to 1.0 (kills A21 missing /2 on lower bound)
    # - n_resamples=5 differs from n_resamples=100 and n_resamples=500 (kills A24 hardcoded 100)
    varied = [
        {"procurement": "P1", "condition": "system", "active_seconds": float(x)}
        for x in (10, 14, 19, 27, 35, 48, 62, 85)
    ] + [
        {"procurement": "P1", "condition": "current_tool", "active_seconds": float(x)}
        for x in (10, 14, 19, 27, 35, 48, 62, 85)
    ]
    v_a1 = stratified_geometric_mean_ratio_bootstrap(varied, n_resamples=1000, seed=11)
    v_a2 = stratified_geometric_mean_ratio_bootstrap(varied, n_resamples=1000, seed=11)
    v_b = stratified_geometric_mean_ratio_bootstrap(varied, n_resamples=1000, seed=99)
    assert v_a1 == v_a2
    assert v_a1["ci_95"] != v_b["ci_95"]

    assert v_a1["ci_95"][0] < v_a1["ci_90"][0]
    assert v_a1["ci_90"][1] < v_a1["ci_95"][1]
    # Symmetric logs: if lower skipped /2 (0.05 vs 0.975), ci_95[0]*ci_95[1] shifts strongly upward
    assert math.isclose(v_a1["ci_95"][0] * v_a1["ci_95"][1], 1.0, abs_tol=0.08)

    # A24: n_resamples must control the actual loop count, never a fixed constant like 100
    v_5 = stratified_geometric_mean_ratio_bootstrap(varied, n_resamples=5, seed=11)
    v_100 = stratified_geometric_mean_ratio_bootstrap(varied, n_resamples=100, seed=11)
    v_500 = stratified_geometric_mean_ratio_bootstrap(varied, n_resamples=500, seed=11)
    assert v_5["ci_95"] != v_100["ci_95"]
    assert v_100["ci_95"] != v_500["ci_95"]


@pytest.mark.parametrize(
    ("ratio", "ci95_l", "ci95_u", "ci90_l", "ci90_u", "expected_outcome", "expected_flag"),
    [
        (0.60, 0.45, 0.79, 0.48, 0.76, "accepted", False),
        (1.02, 0.78, 1.30, 0.80, 1.25, "refuted_tie", False),
        (1.20, 1.01, 1.45, 1.04, 1.40, "refuted_loss", False),
        # 90% CI covers [0.80, 1.25] partially and 95% lower <= 1.00 -> inconclusive
        (0.75, 0.62, 0.92, 0.65, 0.89, "inconclusive", True),
        (0.85, 0.70, 1.05, 0.73, 1.02, "inconclusive", False),
        # A5 boundary: ci95_u == 0.80 is NOT < 0.80 -> inconclusive
        (0.79, 0.72, 0.80, 0.74, 0.79, "inconclusive", True),
        # A6 boundary: ci95_l == 1.00 is NOT > 1.00 -> inconclusive (not refuted_loss)
        (1.10, 1.00, 1.35, 1.02, 1.30, "inconclusive", False),
        # A9 boundary: ratio == 0.80 is NOT < 0.80 -> inconclusive_point_below_margin is False
        (0.80, 0.65, 1.05, 0.70, 0.95, "inconclusive", False),
        # A22 precedence: overlapping tie (ci90 inside [0.80, 1.25]) and loss (ci95_l > 1.00)
        # MUST yield refuted_tie before refuted_loss!
        (1.12, 1.01, 1.26, 1.03, 1.22, "refuted_tie", False),
        # L1 boundary: 0.7999999999999999 rounds to 0.80 at 12 decimals
        (
            0.7999999999999999,
            0.7999999999999999,
            0.7999999999999999,
            0.7999999999999999,
            0.7999999999999999,
            "refuted_tie",
            False,
        ),
    ],
)
def test_evaluate_r3_acceptance_all_outcomes_boundaries_and_precedence(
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


def test_l1_floating_point_boundary_80_over_100_equals_60_over_75(tmp_path: Path):
    """L1: 80/100 and 60/75 have exact ratio 0.80 and must both yield refuted_tie."""
    from evaluation.battery.timing_session_analysis import analyze_timing_session

    raw = [
        {"procurement": f"P{p}", "item": f"I{i}", "description": f"Item {p}-{i}"}
        for p in range(1, 5)
        for i in range(1, 5)
    ]
    plan = _make_plan_and_dir(tmp_path, raw, seed=42)

    def run_ratio(name: str, sys_val: float, cur_val: float) -> dict:
        overrides = {
            (e["procurement"], e["item"]): {
                "active_seconds": sys_val if e["condition"] == "system" else cur_val
            }
            for e in plan["items"]
        }
        exp = _write_export(
            tmp_path / f"{name}.json",
            plan_sha256=plan["plan_sha256"],
            items=_make_export_items(plan, overrides=overrides),
        )
        return analyze_timing_session(
            plan_path=tmp_path / "plano.json",
            export_paths=[exp],
            n_bootstrap_resamples=200,
            seed=42,
        )["decisive"]

    res_80_100 = run_ratio("r80_100", 80.0, 100.0)
    res_60_75 = run_ratio("r60_75", 60.0, 75.0)
    assert res_80_100["outcome"] == "refuted_tie"
    assert res_60_75["outcome"] == "refuted_tie"
    assert res_80_100["inconclusive_point_below_margin"] is False
    assert res_60_75["inconclusive_point_below_margin"] is False


def test_candidates_never_enter_decision_and_all_four_outcomes(tmp_path: Path):
    from evaluation.battery.timing_session_analysis import analyze_timing_session

    raw = [
        {"procurement": f"P{p}", "item": f"I{i}", "description": f"Item {p}-{i}"}
        for p in range(1, 5)
        for i in range(1, 5)
    ]
    plan = _make_plan_and_dir(tmp_path, raw, seed=42)

    def run_case(
        name: str, sys_vals: list[float], cur_vals: list[float], cand_val: int = 4
    ) -> dict:
        sys_it = iter(sys_vals)
        cur_it = iter(cur_vals)
        overrides = {}
        for entry in plan["items"]:
            t = next(sys_it) if entry["condition"] == "system" else next(cur_it)
            overrides[(entry["procurement"], entry["item"])] = {
                "active_seconds": t,
                "examined_candidates": cand_val,
            }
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

    acc = run_case("accepted", [50.0] * 8, [100.0] * 8)
    assert acc["outcome"] == "accepted"
    assert acc["inconclusive_point_below_margin"] is False

    tie = run_case("tie", [100.0] * 8, [100.0] * 8)
    assert tie["outcome"] == "refuted_tie"
    assert tie["inconclusive_point_below_margin"] is False

    loss = run_case("loss", [140.0] * 8, [100.0] * 8)
    assert loss["outcome"] == "refuted_loss"
    assert loss["inconclusive_point_below_margin"] is False

    inc_zero_cand = run_case(
        "inc_zero_cand",
        [40.0, 120.0, 40.0, 120.0, 40.0, 120.0, 40.0, 120.0],
        [100.0] * 8,
        cand_val=0,
    )
    inc_many_cand = run_case(
        "inc_many_cand",
        [40.0, 120.0, 40.0, 120.0, 40.0, 120.0, 40.0, 120.0],
        [100.0] * 8,
        cand_val=999,
    )
    assert inc_zero_cand["outcome"] == "inconclusive"
    assert inc_zero_cand["inconclusive_point_below_margin"] is True
    # A23: examined_candidates must NEVER change decisive timing result
    assert inc_zero_cand == inc_many_cand


def test_refusals_tampered_plan_condition_mismatch_rehearsal_hash_unknown_and_missing(
    tmp_path: Path,
):
    from evaluation.battery.timing_session_analysis import analyze_timing_session

    raw = [
        {"procurement": "P1", "item": f"I{i}", "description": f"HIDDEN_DESC_{i}"}
        for i in range(1, 5)
    ] + [
        {"procurement": "P2", "item": f"I{i}", "description": f"HIDDEN_DESC_P2_{i}"}
        for i in range(1, 5)
    ]
    plan = _make_plan_and_dir(tmp_path, raw, seed=42)
    plan_path = tmp_path / "plano.json"
    all_items = _make_export_items(plan)

    # A11: Tampered plan JSON (sha unchanged, body edited) MUST be refused
    tampered_plan = json.loads(json.dumps(plan))
    tampered_plan["items"][0]["condition"] = (
        "current_tool" if tampered_plan["items"][0]["condition"] == "system" else "system"
    )
    tampered_plan_path = tmp_path / "tampered_plano.json"
    tampered_plan_path.write_text(json.dumps(tampered_plan), encoding="utf-8")
    good_exp = _write_export(
        tmp_path / "good.json",
        plan_sha256=plan["plan_sha256"],
        items=all_items,
    )
    with pytest.raises(ValueError, match="plan_sha256"):
        analyze_timing_session(plan_path=tampered_plan_path, export_paths=[good_exp])

    # A10: Plan sha256 mismatch in export refused
    bad_hash_exp = _write_export(
        tmp_path / "bad_hash.json",
        plan_sha256="0" * 64,
        items=all_items,
    )
    with pytest.raises(ValueError, match="plan_sha256"):
        analyze_timing_session(plan_path=plan_path, export_paths=[bad_hash_exp])

    # A12: Rehearsal export refused
    reh_exp = _write_export(
        tmp_path / "reh.json",
        plan_sha256=plan["plan_sha256"],
        items=all_items,
        rehearsal=True,
    )
    with pytest.raises(ValueError, match="rehearsal"):
        analyze_timing_session(plan_path=plan_path, export_paths=[reh_exp])

    # A15: Condition mismatch between export item and plan refused
    flipped_cond = "current_tool" if all_items[0]["condition"] == "system" else "system"
    cond_mismatch_items = [{**all_items[0], "condition": flipped_cond}, *all_items[1:]]
    cond_exp = _write_export(
        tmp_path / "cond_mismatch.json",
        plan_sha256=plan["plan_sha256"],
        items=cond_mismatch_items,
    )
    with pytest.raises(ValueError, match="condition"):
        analyze_timing_session(plan_path=plan_path, export_paths=[cond_exp])

    # A14: Unknown item outside the plan refused
    unknown_item = {**all_items[0], "item": "UNKNOWN-999"}
    unk_exp = _write_export(
        tmp_path / "unk.json",
        plan_sha256=plan["plan_sha256"],
        items=[unknown_item, *all_items[1:]],
    )
    with pytest.raises(ValueError, match="outside the plan|unknown"):
        analyze_timing_session(plan_path=plan_path, export_paths=[unk_exp])

    # Missing plan items reported by count only (never descriptions)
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


def test_m3_cumulative_exports_deduplicate_identical_and_refuse_conflicts(tmp_path: Path):
    from evaluation.battery.timing_session_analysis import analyze_timing_session

    raw = [
        {"procurement": "P1", "item": f"I{i}", "description": f"Desc P1 {i}"} for i in range(1, 5)
    ] + [{"procurement": "P2", "item": f"I{i}", "description": f"Desc P2 {i}"} for i in range(1, 5)]
    plan = _make_plan_and_dir(tmp_path, raw, seed=42)
    all_items = _make_export_items(plan)

    # Identical cumulative exports: day1 has items[0..3], day2 has all items[0..7] verbatim
    day1 = _write_export(
        tmp_path / "day1.json",
        plan_sha256=plan["plan_sha256"],
        items=all_items[:4],
    )
    day2_cumul = _write_export(
        tmp_path / "day2_cumul.json",
        plan_sha256=plan["plan_sha256"],
        items=all_items,
    )
    res = analyze_timing_session(
        plan_path=tmp_path / "plano.json",
        export_paths=[day1, day2_cumul],
        n_bootstrap_resamples=200,
        seed=42,
    )
    assert res["done_items_count"] == 8
    assert res["missing_items_count"] == 0

    # Conflicting duplicate (same procurement+item, different active_seconds) MUST be refused
    conflicting_row = {**all_items[2], "active_seconds": 99.0}
    day2_conflict = _write_export(
        tmp_path / "day2_conflict.json",
        plan_sha256=plan["plan_sha256"],
        items=[conflicting_row, *all_items[4:]],
    )
    with pytest.raises(ValueError, match="conflict"):
        analyze_timing_session(
            plan_path=tmp_path / "plano.json",
            export_paths=[day1, day2_conflict],
        )


def test_b3_long_items_warn_on_stdout_and_record_only_indices(tmp_path: Path):
    raw = [
        {"procurement": "P1", "item": f"I{i}", "description": f"SENSITIVE_LONG_{i}"}
        for i in range(1, 5)
    ]
    plan = _make_plan_and_dir(tmp_path, raw, seed=42)

    overrides = {}
    expected_long_indices = []
    for idx, entry in enumerate(plan["items"]):
        key = (entry["procurement"], entry["item"])
        if idx == 1:
            overrides[key] = {"active_seconds": 1800.0}  # boundary: <= 1800 is not long
        elif idx == 2:
            overrides[key] = {"active_seconds": 2500.0}
            expected_long_indices.append(entry["index"])
        else:
            overrides[key] = {"active_seconds": 60.0}

    exp = _write_export(
        tmp_path / "long.json",
        plan_sha256=plan["plan_sha256"],
        items=_make_export_items(plan, overrides=overrides),
    )
    out_file = tmp_path / "long_analysis.json"
    stdout_buf = StringIO()
    call_command(
        "analyze_timing_session",
        "--plan",
        str(tmp_path / "plano.json"),
        "--exports",
        str(exp),
        "--output",
        str(out_file),
        "--bootstrap-resamples",
        "200",
        "--seed",
        "42",
        stdout=stdout_buf,
    )
    data = json.loads(out_file.read_text(encoding="utf-8"))
    assert data["long_items"] == expected_long_indices
    assert "long_items" in stdout_buf.getvalue()
    assert str(expected_long_indices[0]) in stdout_buf.getvalue()
    assert "SENSITIVE_LONG" not in stdout_buf.getvalue()


def test_l4_output_privacy_refuses_git_repo_except_dados_dominio(tmp_path: Path):
    from evaluation.battery.timing_session_analysis import analyze_timing_session

    raw = [
        {"procurement": "P1", "item": "I1", "description": "A"},
        {"procurement": "P1", "item": "I2", "description": "B"},
    ]
    plan = _make_plan_and_dir(tmp_path, raw, seed=42)
    exp = _write_export(
        tmp_path / "e1.json",
        plan_sha256=plan["plan_sha256"],
        items=_make_export_items(plan),
    )

    # Synthetic git repo directory (also test worktree .git file)
    fake_repo = tmp_path / "repo_dir"
    (fake_repo / ".git").mkdir(parents=True)
    inside_repo = fake_repo / "code" / "leaked.json"
    with pytest.raises(ValueError, match="git repository|dados-dominio"):
        analyze_timing_session(
            plan_path=tmp_path / "plano.json",
            export_paths=[exp],
            output_path=inside_repo,
            n_bootstrap_resamples=50,
        )
    assert not inside_repo.exists()

    worktree_repo = tmp_path / "worktree_repo"
    worktree_repo.mkdir()
    (worktree_repo / ".git").write_text("gitdir: /some/path\n", encoding="utf-8")
    with pytest.raises(ValueError, match="git repository|dados-dominio"):
        analyze_timing_session(
            plan_path=tmp_path / "plano.json",
            export_paths=[exp],
            output_path=worktree_repo / "subdir" / "leaked.json",
            n_bootstrap_resamples=50,
        )

    # Allowed inside dados-dominio/ under a git repo
    allowed_out = fake_repo / "dados-dominio" / "r3_result.json"
    analyze_timing_session(
        plan_path=tmp_path / "plano.json",
        export_paths=[exp],
        output_path=allowed_out,
        n_bootstrap_resamples=50,
    )
    assert allowed_out.is_file()


def test_two_exports_merged_and_candidates_descriptives_with_zeros(tmp_path: Path):
    raw = [
        {"procurement": "P1", "item": f"I{i}", "description": f"Desc P1 {i}"} for i in range(1, 5)
    ] + [{"procurement": "P2", "item": f"I{i}", "description": f"Desc P2 {i}"} for i in range(1, 5)]
    plan = _make_plan_and_dir(tmp_path, raw, seed=42)

    sys_cands = iter([0, 0, 2, 10])
    cur_cands = iter([1, 3, 5, 7])
    sys_prices = iter([0, 2, 3, 4])
    cur_prices = iter([1, 3, 3, 2])
    overrides = {}
    for entry in plan["items"]:
        key = (entry["procurement"], entry["item"])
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
        assert {"procurement", "condition", "t", "candidates", "outcome"}.issubset(pt.keys())
        assert "process" not in pt
        assert "description" not in pt


def test_command_rejects_positional_and_flag_exports_together(tmp_path: Path):
    plan = _make_plan_and_dir(
        tmp_path,
        [
            {"procurement": "P1", "item": "I1", "description": "A"},
            {"procurement": "P1", "item": "I2", "description": "B"},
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


def test_a23_changing_only_candidates_leaves_ratio_cis_and_outcome_identical(tmp_path: Path):
    """A23: changing only examined_candidates keeps ratio, CIs, and outcome identical."""
    from evaluation.battery.timing_session_analysis import analyze_timing_session

    raw = [
        {"procurement": f"P{p}", "item": f"I{i}", "description": f"Item {p}-{i}"}
        for p in range(1, 4)
        for i in range(1, 5)
    ]
    plan = _make_plan_and_dir(tmp_path, raw, seed=21)

    base_times = {}
    for idx, entry in enumerate(plan["items"]):
        key = (entry["procurement"], entry["item"])
        base_times[key] = (
            20.0 + (idx % 4) * 15.0 if entry["condition"] == "system" else 45.0 + (idx % 3) * 20.0
        )

    exp_low = _write_export(
        tmp_path / "cand_low.json",
        plan_sha256=plan["plan_sha256"],
        items=_make_export_items(
            plan,
            overrides={
                k: {"active_seconds": t, "examined_candidates": 0} for k, t in base_times.items()
            },
        ),
    )
    exp_high = _write_export(
        tmp_path / "cand_high.json",
        plan_sha256=plan["plan_sha256"],
        items=_make_export_items(
            plan,
            overrides={
                k: {"active_seconds": t, "examined_candidates": 50 + idx}
                for idx, (k, t) in enumerate(base_times.items())
            },
        ),
    )

    res_low = analyze_timing_session(
        plan_path=tmp_path / "plano.json",
        export_paths=[exp_low],
        n_bootstrap_resamples=500,
        seed=42,
    )
    res_high = analyze_timing_session(
        plan_path=tmp_path / "plano.json",
        export_paths=[exp_high],
        n_bootstrap_resamples=500,
        seed=42,
    )

    assert res_low["complete"] is True
    assert res_low["outcome"] == res_low["decisive"]["outcome"]
    assert res_low["decisive"]["ratio"] == res_high["decisive"]["ratio"]
    assert res_low["decisive"]["ci_95"] == res_high["decisive"]["ci_95"]
    assert res_low["decisive"]["ci_90"] == res_high["decisive"]["ci_90"]
    assert res_low["decisive"]["outcome"] == res_high["decisive"]["outcome"]
    assert (
        res_low["descriptives"]["examined_candidates"]
        != res_high["descriptives"]["examined_candidates"]
    )


def test_n2_gap_items_listed_by_index_and_warned_without_changing_calculations(tmp_path: Path):
    """N2: closed_gap and suspended_gap appear in gap_items and stdout without altering math."""
    from evaluation.battery.timing_session_analysis import analyze_timing_session

    raw = [
        {"procurement": "P1", "item": f"I{i}", "description": f"SENSITIVE_GAP_{i}"}
        for i in range(1, 5)
    ] + [
        {"procurement": "P2", "item": f"I{i}", "description": f"SENSITIVE_GAP_P2_{i}"}
        for i in range(1, 5)
    ]
    plan = _make_plan_and_dir(tmp_path, raw, seed=42)

    plain_items = _make_export_items(plan)
    gap_items = _make_export_items(plan)
    idx_closed = plan["items"][1]["index"]
    idx_suspended = plan["items"][5]["index"]
    gap_items[1]["events"].append(
        {"type": "closed_gap", "epoch_ms": 5000, "perf_ms": 100.0, "gap_ms": 120000}
    )
    gap_items[5]["events"].append(
        {"type": "suspended_gap", "epoch_ms": 9000, "perf_ms": 200.0, "gap_ms": 7200000}
    )

    plain_exp = _write_export(
        tmp_path / "plain.json",
        plan_sha256=plan["plan_sha256"],
        items=plain_items,
    )
    gap_exp = _write_export(
        tmp_path / "with_gaps.json",
        plan_sha256=plan["plan_sha256"],
        items=gap_items,
    )

    plain_res = analyze_timing_session(
        plan_path=tmp_path / "plano.json",
        export_paths=[plain_exp],
        n_bootstrap_resamples=300,
        seed=42,
    )
    assert plain_res["gap_items"] == []

    out_file = tmp_path / "gap_analysis.json"
    stdout_buf = StringIO()
    call_command(
        "analyze_timing_session",
        "--plan",
        str(tmp_path / "plano.json"),
        "--exports",
        str(gap_exp),
        "--output",
        str(out_file),
        "--bootstrap-resamples",
        "300",
        "--seed",
        "42",
        stdout=stdout_buf,
    )
    gap_res = json.loads(out_file.read_text(encoding="utf-8"))
    expected_indices = sorted([idx_closed, idx_suspended])
    assert gap_res["gap_items"] == expected_indices
    assert gap_res["decisive"] == plain_res["decisive"]
    stdout_txt = stdout_buf.getvalue()
    assert "gap_items" in stdout_txt
    for idx_val in expected_indices:
        assert str(idx_val) in stdout_txt
    assert "SENSITIVE_GAP" not in stdout_txt
    assert "SEGREDO_OBS" not in stdout_txt


def test_n5_partial_analysis_sets_complete_false_null_outcome_and_partial_labels(tmp_path: Path):
    """N5: incomplete export sets complete=False, outcome=None, partial_* keys, and stdout."""
    raw = [
        {"procurement": "P1", "item": f"I{i}", "description": f"HIDDEN_PARTIAL_{i}"}
        for i in range(1, 5)
    ] + [
        {"procurement": "P2", "item": f"I{i}", "description": f"HIDDEN_PARTIAL_P2_{i}"}
        for i in range(1, 5)
    ]
    plan = _make_plan_and_dir(tmp_path, raw, seed=42)
    all_items = _make_export_items(plan)
    partial_exp = _write_export(
        tmp_path / "partial.json",
        plan_sha256=plan["plan_sha256"],
        items=all_items[:5],
    )
    out_file = tmp_path / "partial_analysis.json"
    stdout_buf = StringIO()
    call_command(
        "analyze_timing_session",
        "--plan",
        str(tmp_path / "plano.json"),
        "--exports",
        str(partial_exp),
        "--output",
        str(out_file),
        "--bootstrap-resamples",
        "200",
        "--seed",
        "42",
        stdout=stdout_buf,
    )
    data = json.loads(out_file.read_text(encoding="utf-8"))
    assert data["complete"] is False
    assert data["outcome"] is None
    assert data["missing_items_count"] == 3
    dec = data["decisive"]
    assert dec["outcome"] is None
    assert dec["inconclusive_point_below_margin"] is None
    assert "partial_ratio" in dec and isinstance(dec["partial_ratio"], float)
    assert "partial_ci_95" in dec and len(dec["partial_ci_95"]) == 2
    assert "partial_ci_90" in dec and len(dec["partial_ci_90"]) == 2
    assert "partial_geom_mean_seconds" in dec
    assert "ratio" not in dec
    assert "ci_95" not in dec
    assert "ci_90" not in dec

    sens = data["sensitivity"]["without_no_price"]
    assert sens["outcome"] is None
    assert "partial_ratio" in sens
    assert "ratio" not in sens

    stdout_txt = stdout_buf.getvalue()
    assert "incompleto: 3 itens faltam" in stdout_txt
    assert "outcome=" not in stdout_txt
    assert "HIDDEN_PARTIAL" not in stdout_txt
