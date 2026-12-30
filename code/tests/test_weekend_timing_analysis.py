"""Tests for analyze_weekends (January controlled weekends timing, C52)."""

from __future__ import annotations

import json
import math
from pathlib import Path

import pytest
from django.core.management import CommandError, call_command
from scipy import stats


def _make_weekend_plan_pair(
    tmp_path: Path,
    *,
    subdir: str,
    proc: str,
    items_count: int = 4,
    seed: int = 10,
) -> tuple[Path, Path, dict, dict]:
    from evaluation.battery.weekend_timing_draw import run_weekend_draw

    items = [
        {
            "procurement": proc,
            "item": f"I{idx:02d}",
            "description": f"SEGREDO_DESC_{proc}_{idx}",
            "unit": "UN",
            "quantity": idx,
        }
        for idx in range(1, items_count + 1)
    ]
    in_path = tmp_path / f"{subdir}_input.json"
    in_path.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")
    out_dir = tmp_path / subdir
    run_weekend_draw(
        input_path=in_path,
        output_dir=out_dir,
        seed=seed,
        first_weekend=True,
        sample_size=items_count,
    )
    sat_p = out_dir / "plano-sabado.json"
    sun_p = out_dir / "plano-domingo.json"
    return (
        sat_p,
        sun_p,
        json.loads(sat_p.read_text(encoding="utf-8")),
        json.loads(sun_p.read_text(encoding="utf-8")),
    )


def _write_day_export(
    path: Path,
    *,
    plan: dict,
    times_by_item: dict[tuple[str, str], float] | None = None,
    overrides: dict[tuple[str, str], dict] | None = None,
    skip_keys: set[tuple[str, str]] | None = None,
    rehearsal: bool | None = None,
    plan_sha_override: str | None = None,
) -> Path:
    times_by_item = times_by_item or {}
    overrides = overrides or {}
    skip_keys = skip_keys or set()
    rows: list[dict] = []
    for entry in plan["items"]:
        key = (entry["procurement"], entry["item"])
        if key in skip_keys:
            continue
        ov = overrides.get(key, {})
        outcome = ov.get("outcome", "done")
        prices = ov.get("prices_chosen", 3 if outcome == "done" else 0)
        rows.append(
            {
                "procurement": entry["procurement"],
                "item": entry["item"],
                "condition": ov.get("condition", entry["condition"]),
                "block": entry["block"],
                "pair": entry["pair"],
                "events": ov.get("events", [{"type": "start", "epoch_ms": 1000, "perf_ms": 10.0}]),
                "active_seconds": ov.get("active_seconds", times_by_item.get(key, 60.0)),
                "examined_candidates": ov.get("examined_candidates", 4),
                "outcome": outcome,
                "prices_chosen": prices,
                "reached_three": ov.get("reached_three", prices >= 3),
                "pauses_count": ov.get("pauses_count", 0),
                "paused_seconds": ov.get("paused_seconds", 0.0),
                "observation": ov.get("observation", f"SEGREDO_OBS_{entry['item']}"),
            }
        )
    payload = {
        "plan_sha256": plan_sha_override if plan_sha_override is not None else plan["plan_sha256"],
        "exported_at": "2027-01-17T16:00:00Z",
        "rehearsal": plan["rehearsal"] if rehearsal is None else rehearsal,
        "items": rows,
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def test_hand_worked_two_weekends_unbalanced_cells_and_day_identity(tmp_path: Path):
    from evaluation.battery.weekend_timing_analysis import WeekendInput, analyze_weekends

    # Weekend 1: 6 items drawn (A has 3, B has 3), drop 1 item from B -> unbalanced cells (3, 2)
    # Weekend 2: 6 items drawn (A has 3, B has 3), drop 1 item from A -> unbalanced cells (2, 3)
    w1_sat_p, w1_sun_p, w1_sat, w1_sun = _make_weekend_plan_pair(
        tmp_path, subdir="w1", proc="PROC-W1", items_count=6, seed=11
    )
    w2_sat_p, w2_sun_p, w2_sat, w2_sun = _make_weekend_plan_pair(
        tmp_path, subdir="w2", proc="PROC-W2", items_count=6, seed=22
    )

    w1_a = [(it["procurement"], it["item"]) for it in w1_sat["items"] if it["weekend_group"] == "A"]
    w1_b = [(it["procurement"], it["item"]) for it in w1_sat["items"] if it["weekend_group"] == "B"]
    w2_a = [(it["procurement"], it["item"]) for it in w2_sat["items"] if it["weekend_group"] == "A"]
    w2_b = [(it["procurement"], it["item"]) for it in w2_sat["items"] if it["weekend_group"] == "B"]

    # Exact log-times so every number is verified by hand:
    # W1 A (Sat=bank, Sun=sys): 3 paired items
    #   bank(Sat): ln(t) = [4.0, 4.0, 4.0] -> mean_A_sat = 4.0
    #   sys(Sun):  ln(t) = [3.5, 3.7, 3.9] -> mean_A_sun = 3.7
    #   contrasts d_i = [-0.5, -0.3, -0.1] -> mean_d_W1A = -0.3, SS = (-0.2)^2 + 0 + 0.2^2 = 0.08
    # W1 B (Sat=sys, Sun=bank): drop w1_b[2] on Sunday -> 2 paired items (missing item leaves ALL!)
    #   sys(Sat):  ln(t) = [3.6, 3.8]      -> mean_B_sat = 3.7
    #   bank(Sun): ln(t) = [4.1, 3.9]      -> mean_B_sun = 4.0
    #   contrasts d_i = [-0.5, -0.1]       -> mean_d_W1B = -0.3, SS = (-0.2)^2 + 0.2^2 = 0.08
    #   (dropped w1_b[2] had Sat ln(t)=10.0! Must NOT affect any calculation.)
    #
    # W2 A (Sat=bank, Sun=sys): drop w2_a[2] on Saturday -> 2 paired items
    #   bank(Sat): ln(t) = [5.0, 5.2]      -> mean_A_sat = 5.1
    #   sys(Sun):  ln(t) = [4.6, 4.6]      -> mean_A_sun = 4.6
    #   contrasts d_i = [-0.4, -0.6]       -> mean_d_W2A = -0.5, SS = 0.1^2 + (-0.1)^2 = 0.02
    # W2 B (Sat=sys, Sun=bank): 3 paired items
    #   sys(Sat):  ln(t) = [4.5, 4.7, 4.9] -> mean_B_sat = 4.7
    #   bank(Sun): ln(t) = [5.0, 5.0, 5.0] -> mean_B_sun = 5.0
    #   contrasts d_i = [-0.5, -0.3, -0.1] -> mean_d_W2B = -0.3, SS = (-0.2)^2 + 0 + 0.2^2 = 0.08
    w1_sat_times = {
        w1_a[0]: math.exp(4.0),
        w1_a[1]: math.exp(4.0),
        w1_a[2]: math.exp(4.0),
        w1_b[0]: math.exp(3.6),
        w1_b[1]: math.exp(3.8),
        w1_b[2]: math.exp(10.0),  # dropped because missing on Sunday
    }
    w1_sun_times = {
        w1_a[0]: math.exp(3.5),
        w1_a[1]: math.exp(3.7),
        w1_a[2]: math.exp(3.9),
        w1_b[0]: math.exp(4.1),
        w1_b[1]: math.exp(3.9),
    }
    w2_sat_times = {
        w2_a[0]: math.exp(5.0),
        w2_a[1]: math.exp(5.2),
        w2_b[0]: math.exp(4.5),
        w2_b[1]: math.exp(4.7),
        w2_b[2]: math.exp(4.9),
    }
    w2_sun_times = {
        w2_a[0]: math.exp(4.6),
        w2_a[1]: math.exp(4.6),
        w2_a[2]: math.exp(10.0),  # dropped because missing on Saturday
        w2_b[0]: math.exp(5.0),
        w2_b[1]: math.exp(5.0),
        w2_b[2]: math.exp(5.0),
    }

    w1_sat_exp = _write_day_export(
        tmp_path / "w1_sat.json", plan=w1_sat, times_by_item=w1_sat_times
    )
    w1_sun_exp = _write_day_export(
        tmp_path / "w1_sun.json", plan=w1_sun, times_by_item=w1_sun_times, skip_keys={w1_b[2]}
    )
    w2_sat_exp = _write_day_export(
        tmp_path / "w2_sat.json", plan=w2_sat, times_by_item=w2_sat_times, skip_keys={w2_a[2]}
    )
    w2_sun_exp = _write_day_export(
        tmp_path / "w2_sun.json", plan=w2_sun, times_by_item=w2_sun_times
    )

    out_json = tmp_path / "analise.json"
    out_txt = tmp_path / "analise.txt"
    result = analyze_weekends(
        [
            WeekendInput(
                weekend_number=1,
                saturday_plan_path=w1_sat_p,
                saturday_export_paths=(w1_sat_exp,),
                sunday_plan_path=w1_sun_p,
                sunday_export_paths=(w1_sun_exp,),
            ),
            WeekendInput(
                weekend_number=2,
                saturday_plan_path=w2_sat_p,
                saturday_export_paths=(w2_sat_exp,),
                sunday_plan_path=w2_sun_p,
                sunday_export_paths=(w2_sun_exp,),
            ),
        ],
        output_path=out_json,
        text_output_path=out_txt,
    )

    # Hand calculations:
    # Cell means: [-0.3, -0.3, -0.5, -0.3] -> simple mean delta = -1.4 / 4 = -0.35
    # n = 10, C = 4 -> df = 6
    # SS = 0.08 + 0.08 + 0.02 + 0.08 = 0.26 -> s^2 = 0.26 / 6
    # SE = sqrt((0.26 / 6) / 16 * (1/3 + 1/2 + 1/2 + 1/3)) = sqrt((0.26 / 96) * (5/3))
    expected_delta = (-0.3 - 0.3 - 0.5 - 0.3) / 4.0
    expected_df = 10 - 4
    expected_s2 = 0.26 / expected_df
    expected_se = math.sqrt((expected_s2 / 16.0) * (1 / 3 + 1 / 2 + 1 / 2 + 1 / 3))
    t_crit = float(stats.t.ppf(0.975, expected_df))

    # Sat log ratios: W1 = 3.7 - 4.0 = -0.3; W2 = 4.7 - 5.1 = -0.4 -> mean = -0.35
    # Sun log ratios: W1 = 3.7 - 4.0 = -0.3; W2 = 4.6 - 5.0 = -0.4 -> mean = -0.35
    # Second-day log ratios (Sunday - Saturday per tool):
    #   system: W1 = 3.7 - 3.7 = 0.0; W2 = 4.6 - 4.7 = -0.1 -> mean = -0.05 -> exp(-0.05)
    #   current_tool: W1 = 4.0 - 4.0 = 0.0; W2 = 5.0 - 5.1 = -0.1 -> mean = -0.05 -> exp(-0.05)
    assert result["weekends_count"] == 2
    assert result["planned_items_count"] == 12
    assert result["paired_items_count"] == 10
    assert result["excluded_items_count"] == 2
    assert result["excluded_items_by_reason"] == {
        "missing_saturday": 1,
        "missing_sunday": 1,
        "missing_both": 0,
    }
    assert result["opposite_sides_of_one"] is False
    assert math.isclose(result["joint"]["ratio"], math.exp(expected_delta), rel_tol=1e-12)
    assert result["joint"]["degrees_of_freedom"] == expected_df
    assert math.isclose(result["joint"]["log_residual_variance"], expected_s2, rel_tol=1e-12)
    assert math.isclose(
        result["joint"]["ci_95"][0], math.exp(expected_delta - t_crit * expected_se), rel_tol=1e-12
    )
    assert math.isclose(
        result["joint"]["ci_95"][1], math.exp(expected_delta + t_crit * expected_se), rel_tol=1e-12
    )

    # Mandatory algebraic identity with unbalanced cells:
    # 0.5 * (ln(sat_ratio) + ln(sun_ratio)) == joint log estimate
    sat_r = result["by_day"]["saturday"]["ratio"]
    sun_r = result["by_day"]["sunday"]["ratio"]
    assert math.isclose(
        0.5 * (math.log(sat_r) + math.log(sun_r)),
        math.log(result["joint"]["ratio"]),
        rel_tol=1e-12,
    )
    assert math.isclose(sat_r, math.exp(-0.35), rel_tol=1e-12)
    assert math.isclose(sun_r, math.exp(-0.35), rel_tol=1e-12)
    assert math.isclose(result["second_day_ratio"]["system"], math.exp(-0.05), rel_tol=1e-12)
    assert math.isclose(result["second_day_ratio"]["current_tool"], math.exp(-0.05), rel_tol=1e-12)

    # Text report checks: Portuguese, R3 reference margin, no verdict,
    # missing count/why, no leaked secrets, no estimated values given, second-day caveat
    txt = out_txt.read_text(encoding="utf-8")
    assert "0,80" in txt or "0.80" in txt
    assert "sem veredito" in txt.lower()
    assert "itens diferentes" in txt.lower()
    assert "mistura" in txt.lower()
    assert "não informados" in txt.lower()
    assert "2" in txt
    assert "SEGREDO_DESC" not in txt
    assert "SEGREDO_OBS" not in txt
    json_text = out_json.read_text(encoding="utf-8")
    assert "SEGREDO_DESC" not in json_text
    assert "SEGREDO_OBS" not in json_text


def test_opposite_sides_of_one_strict_and_exact_one_boundary(tmp_path: Path):
    from evaluation.battery.weekend_timing_analysis import WeekendInput, analyze_weekends

    sat_p, sun_p, sat, sun = _make_weekend_plan_pair(
        tmp_path, subdir="opp", proc="PROC-OPP", items_count=4, seed=5
    )
    a_keys = [(it["procurement"], it["item"]) for it in sat["items"] if it["weekend_group"] == "A"]
    b_keys = [(it["procurement"], it["item"]) for it in sat["items"] if it["weekend_group"] == "B"]

    # Case 1: Saturday ratio = 0.80 (< 1), Sunday ratio = 1.25 (> 1) -> opposite sides of 1
    sat_times = {k: 100.0 for k in a_keys} | {k: 80.0 for k in b_keys}
    sun_times = {k: 100.0 for k in a_keys} | {k: 80.0 for k in b_keys}
    sat_exp = _write_day_export(tmp_path / "sat_opp.json", plan=sat, times_by_item=sat_times)
    sun_exp = _write_day_export(tmp_path / "sun_opp.json", plan=sun, times_by_item=sun_times)

    out_txt = tmp_path / "opp.txt"
    res_opp = analyze_weekends(
        [WeekendInput(1, sat_p, (sat_exp,), sun_p, (sun_exp,))],
        text_output_path=out_txt,
    )
    assert res_opp["opposite_sides_of_one"] is True
    assert res_opp["joint"]["ratio"] is None
    assert res_opp["joint"]["ci_95"] is None
    assert res_opp["joint"]["omitted_reason"] is not None
    assert math.isclose(res_opp["by_day"]["saturday"]["ratio"], 0.80, rel_tol=1e-12)
    assert math.isclose(res_opp["by_day"]["sunday"]["ratio"], 1.25, rel_tol=1e-12)
    txt_opp = out_txt.read_text(encoding="utf-8")
    assert "lados opostos de 1" in txt_opp.lower()
    assert "ic 95%" not in txt_opp.lower()
    assert "0,8000" in txt_opp or "0.8000" in txt_opp
    assert "1,2500" in txt_opp or "1.2500" in txt_opp

    # Case 2: Saturday = 1.0 exactly, Sunday = 0.80 -> NOT opposite (1 is on neither side)
    sat_times_eq = {k: 100.0 for k in a_keys + b_keys}
    sun_times_eq = {k: 80.0 for k in a_keys} | {k: 100.0 for k in b_keys}
    sat_exp_eq = _write_day_export(tmp_path / "sat_eq.json", plan=sat, times_by_item=sat_times_eq)
    sun_exp_eq = _write_day_export(tmp_path / "sun_eq.json", plan=sun, times_by_item=sun_times_eq)

    res_eq = analyze_weekends([WeekendInput(1, sat_p, (sat_exp_eq,), sun_p, (sun_exp_eq,))])
    assert res_eq["opposite_sides_of_one"] is False
    assert math.isclose(res_eq["by_day"]["saturday"]["ratio"], 1.0, rel_tol=1e-12)
    assert math.isclose(res_eq["by_day"]["sunday"]["ratio"], 0.80, rel_tol=1e-12)
    assert math.isclose(res_eq["joint"]["ratio"], math.sqrt(0.80), rel_tol=1e-12)
    assert res_eq["joint"]["ci_95"] is not None


def test_missing_item_leaves_all_counts_and_no_price_stays_with_give_up_time(tmp_path: Path):
    from evaluation.battery.weekend_timing_analysis import WeekendInput, analyze_weekends

    sat_p, sun_p, sat, sun = _make_weekend_plan_pair(
        tmp_path, subdir="np", proc="PROC-NP", items_count=6, seed=9
    )
    a_keys = [(it["procurement"], it["item"]) for it in sat["items"] if it["weekend_group"] == "A"]
    b_keys = [(it["procurement"], it["item"]) for it in sat["items"] if it["weekend_group"] == "B"]

    # Item a_keys[2] is done on Saturday only -> skipped on Sunday -> MUST leave all calculations,
    # including Point 8 prices_chosen/reached_three/no_price counts and estimated values!
    # Item b_keys[0] has outcome="no_price" in system (Saturday) with active_seconds=120.0 -> STAYS!
    sat_ov = {
        a_keys[0]: {"active_seconds": 100.0, "prices_chosen": 3},
        a_keys[1]: {"active_seconds": 100.0, "prices_chosen": 2},
        a_keys[2]: {"active_seconds": 9999.0, "prices_chosen": 5, "outcome": "no_price"},
        b_keys[0]: {"active_seconds": 120.0, "outcome": "no_price", "prices_chosen": 0},
        b_keys[1]: {"active_seconds": 60.0, "prices_chosen": 3},
        b_keys[2]: {"active_seconds": 60.0, "prices_chosen": 4},
    }
    sun_ov = {
        a_keys[0]: {"active_seconds": 50.0, "prices_chosen": 3},
        a_keys[1]: {"active_seconds": 50.0, "prices_chosen": 3},
        b_keys[0]: {"active_seconds": 100.0, "prices_chosen": 3},
        b_keys[1]: {"active_seconds": 100.0, "prices_chosen": 1},
        b_keys[2]: {"active_seconds": 100.0, "prices_chosen": 3},
    }
    sat_exp = _write_day_export(tmp_path / "sat.json", plan=sat, overrides=sat_ov)
    sun_exp = _write_day_export(
        tmp_path / "sun.json", plan=sun, overrides=sun_ov, skip_keys={a_keys[2]}
    )

    # Estimated values: include dropped item a_keys[2], item b_keys[0] with system=None (no_price),
    # and paired items with both values. Only paired items with BOTH non-null enter the ratio!
    est_path = tmp_path / "estimated.json"
    est_path.write_text(
        json.dumps(
            [
                {
                    "procurement": a_keys[0][0],
                    "item": a_keys[0][1],
                    "current_tool": 100.0,
                    "system": 90.0,
                },
                {
                    "procurement": a_keys[1][0],
                    "item": a_keys[1][1],
                    "current_tool": 200.0,
                    "system": 220.0,
                },
                {
                    "procurement": a_keys[2][0],
                    "item": a_keys[2][1],
                    "current_tool": 100.0,
                    "system": 500.0,
                },
                {
                    "procurement": b_keys[0][0],
                    "item": b_keys[0][1],
                    "current_tool": 150.0,
                    "system": None,
                },
                {
                    "procurement": b_keys[1][0],
                    "item": b_keys[1][1],
                    "current_tool": 100.0,
                    "system": 100.0,
                },
            ]
        ),
        encoding="utf-8",
    )

    res = analyze_weekends(
        [WeekendInput(1, sat_p, (sat_exp,), sun_p, (sun_exp,))],
        estimated_values_path=est_path,
    )

    # Paired sample has 5 items (a_keys[2] dropped)
    assert res["paired_items_count"] == 5
    assert res["excluded_items_count"] == 1
    assert res["excluded_items_by_reason"]["missing_sunday"] == 1

    # no_price item b_keys[0] (120s sys, 100s cur -> contrast ln(1.2)) stayed in timing!
    # A contrasts: ln(0.5), ln(0.5) -> mean ln(0.5)
    # B contrasts: ln(1.2), ln(0.6), ln(0.6) -> mean (ln(1.2)+2*ln(0.6))/3
    exp_a = math.log(0.5)
    exp_b = (math.log(1.2) + 2.0 * math.log(0.6)) / 3.0
    assert math.isclose(res["joint"]["ratio"], math.exp(0.5 * (exp_a + exp_b)), rel_tol=1e-12)

    # Point 8 counts strictly over the 5 paired items
    p8 = res["point_8"]
    assert p8["paired_items_count"] == 5
    # System prices over 5 paired: a0=3, a1=3, b0=0, b1=3, b2=4 -> total=13, >=3: 4, no_price: 1
    assert p8["prices_chosen"]["system"]["total"] == 13
    assert p8["reached_three"]["system"]["count"] == 4
    assert p8["no_price"]["system"]["count"] == 1
    # Current tool prices over 5 paired:
    #   a0=3, a1=2, b0=3, b1=1, b2=3 -> total=12, >=3: 3, no_price: 0
    assert p8["prices_chosen"]["current_tool"]["total"] == 12
    assert p8["reached_three"]["current_tool"]["count"] == 3
    assert p8["no_price"]["current_tool"]["count"] == 0

    # Estimated values: only 3 paired items have both values (a0: 0.9, a1: 1.1, b1: 1.0)
    ev = p8["estimated_value"]
    assert ev["provided"] is True
    assert ev["both_values_items_count"] == 3
    assert ev["excluded_unpaired_items_count"] == 1
    assert ev["missing_value_items_count"] == 1
    assert math.isclose(
        ev["ratio_system_over_current_tool"], (0.9 * 1.1 * 1.0) ** (1 / 3), rel_tol=1e-12
    )


def test_refuses_wrong_plan_export_rehearsal_tampered_overlap_and_repo_privacy(tmp_path: Path):
    from evaluation.battery.weekend_timing_analysis import WeekendInput, analyze_weekends

    sat_p, sun_p, sat, sun = _make_weekend_plan_pair(
        tmp_path, subdir="w1", proc="PROC-1", items_count=4, seed=1
    )
    sat_exp = _write_day_export(tmp_path / "sat.json", plan=sat)
    sun_exp = _write_day_export(tmp_path / "sun.json", plan=sun)

    # 1. Passing Saturday export in Sunday (wrong plan_sha256)
    with pytest.raises(ValueError, match="plan_sha256"):
        analyze_weekends([WeekendInput(1, sat_p, (sat_exp,), sun_p, (sat_exp,))])

    # 2. Rehearsal export refused
    reh_exp = _write_day_export(tmp_path / "reh.json", plan=sun, rehearsal=True)
    with pytest.raises(ValueError, match="rehearsal"):
        analyze_weekends([WeekendInput(1, sat_p, (sat_exp,), sun_p, (reh_exp,))])

    # 3. Tampered plan refused
    tampered = dict(sat)
    tampered["seed"] = 999
    tampered_p = tmp_path / "tampered_sat.json"
    tampered_p.write_text(json.dumps(tampered), encoding="utf-8")
    with pytest.raises(ValueError, match="plan_sha256"):
        analyze_weekends([WeekendInput(1, tampered_p, (sat_exp,), sun_p, (sun_exp,))])

    # 4. Overlapping procurement between Weekend 1 and Weekend 2 refused
    sat2_p, sun2_p, sat2, sun2 = _make_weekend_plan_pair(
        tmp_path, subdir="w1_dup", proc="PROC-1", items_count=4, seed=2
    )
    sat2_exp = _write_day_export(tmp_path / "sat2.json", plan=sat2)
    sun2_exp = _write_day_export(tmp_path / "sun2.json", plan=sun2)
    with pytest.raises(ValueError, match="procurement|different"):
        analyze_weekends(
            [
                WeekendInput(1, sat_p, (sat_exp,), sun_p, (sun_exp,)),
                WeekendInput(2, sat2_p, (sat2_exp,), sun2_p, (sun2_exp,)),
            ]
        )

    # 5. Unknown item in --estimated-values refused
    bad_est = tmp_path / "bad_est.json"
    bad_est.write_text(
        json.dumps([{"procurement": "PROC-1", "item": "NOPE", "current_tool": 10, "system": 10}]),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="outside|unknown|NOPE"):
        analyze_weekends(
            [WeekendInput(1, sat_p, (sat_exp,), sun_p, (sun_exp,))],
            estimated_values_path=bad_est,
        )

    # 6. Output inside git repo outside dados-dominio/ refused
    fake_repo = tmp_path / "repo"
    (fake_repo / ".git").mkdir(parents=True)
    with pytest.raises(ValueError, match="git repository|dados-dominio"):
        analyze_weekends(
            [WeekendInput(1, sat_p, (sat_exp,), sun_p, (sun_exp,))],
            output_path=fake_repo / "out.json",
        )


def test_analyze_weekends_command_single_and_two_weekends(tmp_path: Path):
    w1_sat_p, w1_sun_p, w1_sat, w1_sun = _make_weekend_plan_pair(
        tmp_path, subdir="cmd_w1", proc="PROC-CMD-1", items_count=4, seed=3
    )
    w1_sat_exp = _write_day_export(tmp_path / "cmd_w1_sat.json", plan=w1_sat)
    w1_sun_exp = _write_day_export(tmp_path / "cmd_w1_sun.json", plan=w1_sun)

    out_json = tmp_path / "out.json"
    out_txt = tmp_path / "out.txt"
    call_command(
        "analyze_weekends",
        w1_sat_plan=str(w1_sat_p),
        w1_sat_exports=[str(w1_sat_exp)],
        w1_sun_plan=str(w1_sun_p),
        w1_sun_exports=[str(w1_sun_exp)],
        output=str(out_json),
        text_output=str(out_txt),
    )
    data = json.loads(out_json.read_text(encoding="utf-8"))
    assert data["weekends_count"] == 1
    assert data["joint"]["cells_count"] == 2
    assert data["joint"]["degrees_of_freedom"] == 2
    assert out_txt.is_file()

    # Two weekends + --estimated-values via CLI
    w2_sat_p, w2_sun_p, w2_sat, w2_sun = _make_weekend_plan_pair(
        tmp_path, subdir="cmd_w2", proc="PROC-CMD-2", items_count=4, seed=4
    )
    w2_sat_exp = _write_day_export(tmp_path / "cmd_w2_sat.json", plan=w2_sat)
    w2_sun_exp = _write_day_export(tmp_path / "cmd_w2_sun.json", plan=w2_sun)
    est_path = tmp_path / "cmd_est.json"
    est_path.write_text(
        json.dumps([{"item_id": "PROC-CMD-1_I01", "bank": 100.0, "system": 80.0}]),
        encoding="utf-8",
    )
    out2_json = tmp_path / "out2.json"
    out2_txt = tmp_path / "out2.txt"
    call_command(
        "analyze_weekends",
        w1_sat_plan=str(w1_sat_p),
        w1_sat_exports=[str(w1_sat_exp)],
        w1_sun_plan=str(w1_sun_p),
        w1_sun_exports=[str(w1_sun_exp)],
        w2_sat_plan=str(w2_sat_p),
        w2_sat_exports=[str(w2_sat_exp)],
        w2_sun_plan=str(w2_sun_p),
        w2_sun_exports=[str(w2_sun_exp)],
        estimated_values=str(est_path),
        output=str(out2_json),
        text_output=str(out2_txt),
    )
    data2 = json.loads(out2_json.read_text(encoding="utf-8"))
    assert data2["weekends_count"] == 2
    assert data2["joint"]["cells_count"] == 4
    assert data2["joint"]["degrees_of_freedom"] == 4
    assert data2["point_8"]["estimated_value"]["both_values_items_count"] == 1
    assert math.isclose(
        data2["point_8"]["estimated_value"]["ratio_system_over_current_tool"], 0.80, rel_tol=1e-12
    )
    assert "0,8000" in out2_txt.read_text(encoding="utf-8")

    # Partial weekend 2 flags refused
    with pytest.raises(CommandError, match="weekend 2"):
        call_command(
            "analyze_weekends",
            w1_sat_plan=str(w1_sat_p),
            w1_sat_exports=[str(w1_sat_exp)],
            w1_sun_plan=str(w1_sun_p),
            w1_sun_exports=[str(w1_sun_exp)],
            w2_sat_plan=str(w1_sat_p),
        )
