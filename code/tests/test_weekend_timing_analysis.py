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

    # Make w1_a[0] exceed 1800s on BOTH Saturday and Sunday (no wait — preserve hand numbers here
    # and test >1800s item-and-day wording in a dedicated test or keep exact hand-worked numbers!).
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

    expected_delta = (-0.3 - 0.3 - 0.5 - 0.3) / 4.0
    expected_df = 10 - 4
    expected_s2 = 0.26 / expected_df
    expected_se = math.sqrt((expected_s2 / 16.0) * (1 / 3 + 1 / 2 + 1 / 2 + 1 / 3))
    t_crit = float(stats.t.ppf(0.975, expected_df))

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

    txt = out_txt.read_text(encoding="utf-8")
    assert "0,80" in txt or "0.80" in txt
    assert "sem veredito" in txt.lower()
    assert "(feito só no sábado: 1; feito só no domingo: 1;" in txt
    assert "cada ferramenta avaliou itens diferentes" not in txt.lower()
    assert "não são os da outra" in txt.lower()
    assert "compara itens diferentes" in txt.lower()
    assert "mistura" in txt.lower()
    assert "não informados" in txt.lower()
    assert "SEGREDO_DESC" not in txt
    assert "SEGREDO_OBS" not in txt
    json_text = out_json.read_text(encoding="utf-8")
    assert "SEGREDO_DESC" not in json_text
    assert "SEGREDO_OBS" not in json_text


def test_opposite_sides_of_one_strict_and_exact_one_boundary(tmp_path: Path):
    from evaluation.battery.weekend_timing_analysis import (
        WeekendInput,
        analyze_weekends,
        render_weekend_report_text,
    )

    sat_p, sun_p, sat, sun = _make_weekend_plan_pair(
        tmp_path, subdir="opp", proc="PROC-OPP", items_count=4, seed=5
    )
    a_keys = [(it["procurement"], it["item"]) for it in sat["items"] if it["weekend_group"] == "A"]
    b_keys = [(it["procurement"], it["item"]) for it in sat["items"] if it["weekend_group"] == "B"]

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
    txt_single = render_weekend_report_text(res_eq)
    assert "1º fim de semana" not in txt_single
    assert "juntos" not in txt_single.lower()
    assert txt_single.count("sábado =") == 1
    assert txt_single.count("domingo =") == 1


def test_two_weekends_four_days_apart_reviewer_case_and_opposite_sides(tmp_path: Path):
    from evaluation.battery.weekend_timing_analysis import (
        WeekendInput,
        analyze_weekends,
        render_weekend_report_text,
    )

    # Reviewer case: W1 Sat 0.5, Sun 1.1; W2 Sat 0.5, Sun 0.7 -> joined Sun = 0.8775 (< 1)
    w1_sat_p, w1_sun_p, w1_sat, w1_sun = _make_weekend_plan_pair(
        tmp_path, subdir="rev_w1", proc="PROC-REV-1", items_count=4, seed=31
    )
    w2_sat_p, w2_sun_p, w2_sat, w2_sun = _make_weekend_plan_pair(
        tmp_path, subdir="rev_w2", proc="PROC-REV-2", items_count=4, seed=32
    )
    w1_a = [(it["procurement"], it["item"]) for it in w1_sat["items"] if it["weekend_group"] == "A"]
    w1_b = [(it["procurement"], it["item"]) for it in w1_sat["items"] if it["weekend_group"] == "B"]
    w2_a = [(it["procurement"], it["item"]) for it in w2_sat["items"] if it["weekend_group"] == "A"]
    w2_b = [(it["procurement"], it["item"]) for it in w2_sat["items"] if it["weekend_group"] == "B"]

    w1_sat_exp = _write_day_export(
        tmp_path / "rev_w1_sat.json",
        plan=w1_sat,
        times_by_item={k: 100.0 for k in w1_a} | {k: 50.0 for k in w1_b},
    )
    w1_sun_exp = _write_day_export(
        tmp_path / "rev_w1_sun.json",
        plan=w1_sun,
        times_by_item={k: 110.0 for k in w1_a} | {k: 100.0 for k in w1_b},
    )
    w2_sat_exp = _write_day_export(
        tmp_path / "rev_w2_sat.json",
        plan=w2_sat,
        times_by_item={k: 100.0 for k in w2_a} | {k: 50.0 for k in w2_b},
    )
    w2_sun_exp = _write_day_export(
        tmp_path / "rev_w2_sun.json",
        plan=w2_sun,
        times_by_item={k: 70.0 for k in w2_a} | {k: 100.0 for k in w2_b},
    )

    out_txt = tmp_path / "reviewer_case.txt"
    res = analyze_weekends(
        [
            WeekendInput(1, w1_sat_p, (w1_sat_exp,), w1_sun_p, (w1_sun_exp,)),
            WeekendInput(2, w2_sat_p, (w2_sat_exp,), w2_sun_p, (w2_sun_exp,)),
        ],
        text_output_path=out_txt,
    )
    assert res["opposite_sides_of_one"] is False
    assert res["joint"]["ratio"] is not None
    assert math.isclose(res["by_day"]["saturday"]["ratio"], 0.5, rel_tol=1e-12)
    assert math.isclose(res["by_day"]["sunday"]["ratio"], math.sqrt(1.1 * 0.7), rel_tol=1e-12)
    assert math.isclose(res["weekends"][0]["saturday_ratio"], 0.5, rel_tol=1e-12)
    assert math.isclose(res["weekends"][0]["sunday_ratio"], 1.1, rel_tol=1e-12)
    assert math.isclose(res["weekends"][1]["saturday_ratio"], 0.5, rel_tol=1e-12)
    assert math.isclose(res["weekends"][1]["sunday_ratio"], 0.7, rel_tol=1e-12)

    txt = out_txt.read_text(encoding="utf-8")
    assert "0,8775" in txt
    assert "1º fim de semana (descritiva, sem teste): sábado = 0,5000; domingo = 1,1000." in txt
    assert "2º fim de semana (descritiva, sem teste): sábado = 0,5000; domingo = 0,7000." in txt

    # When joined Saturday (<1) and joined Sunday (>1) ARE on opposite sides of 1,
    # joint ratio is hidden AND all four days apart are still printed.
    w2_sun_opp_exp = _write_day_export(
        tmp_path / "rev_w2_sun_opp.json",
        plan=w2_sun,
        times_by_item={k: 120.0 for k in w2_a} | {k: 100.0 for k in w2_b},
    )
    res_opp = analyze_weekends(
        [
            WeekendInput(1, w1_sat_p, (w1_sat_exp,), w1_sun_p, (w1_sun_exp,)),
            WeekendInput(2, w2_sat_p, (w2_sat_exp,), w2_sun_p, (w2_sun_opp_exp,)),
        ],
    )
    assert res_opp["opposite_sides_of_one"] is True
    assert res_opp["joint"]["ratio"] is None
    txt_opp = render_weekend_report_text(res_opp)
    assert "lados opostos de 1" in txt_opp.lower()
    assert "1º fim de semana (descritiva, sem teste): sábado = 0,5000; domingo = 1,1000." in txt_opp
    assert "2º fim de semana (descritiva, sem teste): sábado = 0,5000; domingo = 1,2000." in txt_opp


def test_missing_item_leaves_all_counts_and_no_price_stays_with_give_up_time(tmp_path: Path):
    from evaluation.battery.weekend_timing_analysis import WeekendInput, analyze_weekends

    sat_p, sun_p, sat, sun = _make_weekend_plan_pair(
        tmp_path, subdir="np", proc="PROC-NP", items_count=6, seed=9
    )
    a_keys = [(it["procurement"], it["item"]) for it in sat["items"] if it["weekend_group"] == "A"]
    b_keys = [(it["procurement"], it["item"]) for it in sat["items"] if it["weekend_group"] == "B"]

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

    assert res["paired_items_count"] == 5
    assert res["excluded_items_count"] == 1
    assert res["excluded_items_by_reason"]["missing_sunday"] == 1

    exp_a = math.log(0.5)
    exp_b = (math.log(1.2) + 2.0 * math.log(0.6)) / 3.0
    assert math.isclose(res["joint"]["ratio"], math.exp(0.5 * (exp_a + exp_b)), rel_tol=1e-12)

    p8 = res["point_8"]
    assert p8["paired_items_count"] == 5
    assert p8["prices_chosen"]["system"]["total"] == 13
    assert p8["reached_three"]["system"]["count"] == 4
    assert p8["no_price"]["system"]["count"] == 1
    assert p8["prices_chosen"]["current_tool"]["total"] == 12
    assert p8["reached_three"]["current_tool"]["count"] == 3
    assert p8["no_price"]["current_tool"]["count"] == 0

    ev = p8["estimated_value"]
    assert ev["provided"] is True
    assert ev["both_values_items_count"] == 3
    assert ev["excluded_unpaired_items_count"] == 1
    assert ev["missing_value_items_count"] == 1
    assert math.isclose(
        ev["ratio_system_over_current_tool"], (0.9 * 1.1 * 1.0) ** (1 / 3), rel_tol=1e-12
    )


def test_portuguese_singular_plural_and_long_items_item_and_day_wording(tmp_path: Path):
    from evaluation.battery.weekend_timing_analysis import (
        WeekendInput,
        analyze_weekends,
        render_weekend_report_text,
    )

    sat_p, sun_p, sat, sun = _make_weekend_plan_pair(
        tmp_path, subdir="pt", proc="PROC-PT", items_count=4, seed=13
    )
    a_keys = [(it["procurement"], it["item"]) for it in sat["items"] if it["weekend_group"] == "A"]
    b_keys = [(it["procurement"], it["item"]) for it in sat["items"] if it["weekend_group"] == "B"]

    # a_keys[0] exceeds 1800 s on BOTH days -> 2 occurrences (item and day)
    # a_keys[1] missing on Saturday -> "Feitos só no domingo: 1"
    sat_ov = {
        a_keys[0]: {"active_seconds": 1900.0},
        b_keys[0]: {"active_seconds": 100.0},
        b_keys[1]: {"active_seconds": 120.0},
    }
    sun_ov = {
        a_keys[0]: {"active_seconds": 1850.0},
        a_keys[1]: {"active_seconds": 90.0},
        b_keys[0]: {"active_seconds": 110.0},
        b_keys[1]: {"active_seconds": 130.0},
    }
    sat_exp = _write_day_export(
        tmp_path / "sat_pt.json", plan=sat, overrides=sat_ov, skip_keys={a_keys[1]}
    )
    sun_exp = _write_day_export(tmp_path / "sun_pt.json", plan=sun, overrides=sun_ov)
    est_path = tmp_path / "est_one.json"
    est_path.write_text(
        json.dumps(
            [{"procurement": b_keys[0][0], "item": b_keys[0][1], "bank": 50.0, "system": 40.0}]
        ),
        encoding="utf-8",
    )

    out_txt = tmp_path / "pt.txt"
    res = analyze_weekends(
        [WeekendInput(1, sat_p, (sat_exp,), sun_p, (sun_exp,))],
        estimated_values_path=est_path,
        text_output_path=out_txt,
    )
    assert res["warnings"]["long_items_count"] == 2
    txt = out_txt.read_text(encoding="utf-8")
    assert "Item que saiu da conta: 1" in txt
    assert "(feitos só no sábado: 0; feito só no domingo: 1;" in txt
    assert "sobre 1 item com ambos os valores" in txt
    assert "mesmo peso" in txt.lower()
    assert "total da contratação" in txt.lower()
    assert "1 itens" not in txt
    assert "item e dia" in txt.lower()

    # Also check singular rendering when paired_items_count == 1
    singular_sample = dict(res)
    singular_sample["planned_items_count"] = 1
    singular_sample["paired_items_count"] = 1
    singular_sample["excluded_items_count"] = 0
    singular_sample["point_8"] = {
        **res["point_8"],
        "paired_items_count": 1,
    }
    singular_sample["warnings"] = {"long_items_count": 1, "gap_items_count": 0}
    txt_one = render_weekend_report_text(singular_sample)
    assert "sobre 1 item):" in txt_one
    assert "1 item concluído" in txt_one
    assert "1 itens" not in txt_one


def test_refuses_real_rehearsal_page_export_empty_cell_overlap_and_privacy(tmp_path: Path):
    from evaluation.battery.timing_session_page import build_timing_session_page
    from evaluation.battery.weekend_timing_analysis import WeekendInput, analyze_weekends

    sat_p, sun_p, sat, sun = _make_weekend_plan_pair(
        tmp_path, subdir="w1", proc="PROC-1", items_count=4, seed=1
    )
    sat_exp = _write_day_export(tmp_path / "sat.json", plan=sat)
    sun_exp = _write_day_export(tmp_path / "sun.json", plan=sun)

    # 1. Passing Saturday export in Sunday (wrong plan_sha256, non-rehearsal, "no domingo")
    with pytest.raises(ValueError, match=r"no domingo.*plan_sha256"):
        analyze_weekends([WeekendInput(1, sat_p, (sat_exp,), sun_p, (sat_exp,))])

    # 2. Realistic rehearsal export built with build_timing_session_page(..., rehearsal=True)
    #    has a DIFFERENT plan_sha256 from sat_plan, and MUST still be refused as a rehearsal!
    reh_html_out = tmp_path / "sabado_ensaio.html"
    reh_summary = build_timing_session_page(
        plan_path=sat_p,
        output_path=reh_html_out,
        rehearsal=True,
    )
    assert reh_summary["plan_sha256"] != sat["plan_sha256"]
    reh_export = _write_day_export(
        tmp_path / "reh_real.json",
        plan=sat,
        rehearsal=True,
        plan_sha_override=reh_summary["plan_sha256"],
    )
    with pytest.raises(ValueError, match=r"ensaio|rehearsal") as exc_info:
        analyze_weekends([WeekendInput(1, sat_p, (reh_export,), sun_p, (sun_exp,))])
    assert "plan_sha256" not in str(exc_info.value)

    # 3. Tampered plan refused in Portuguese
    tampered = dict(sat)
    tampered["seed"] = 999
    tampered_p = tmp_path / "tampered_sat.json"
    tampered_p.write_text(json.dumps(tampered), encoding="utf-8")
    with pytest.raises(ValueError, match="plan_sha256"):
        analyze_weekends([WeekendInput(1, tampered_p, (sat_exp,), sun_p, (sun_exp,))])

    # 4. Overlapping procurement between Weekend 1 and Weekend 2 refused in Portuguese
    #    including case/whitespace differences (" proc-1  ")
    sat2_p, sun2_p, sat2, sun2 = _make_weekend_plan_pair(
        tmp_path, subdir="w1_dup", proc=" proc-1  ", items_count=4, seed=2
    )
    sat2_exp = _write_day_export(tmp_path / "sat2.json", plan=sat2)
    sun2_exp = _write_day_export(tmp_path / "sun2.json", plan=sun2)
    with pytest.raises(ValueError, match="contrataç"):
        analyze_weekends(
            [
                WeekendInput(1, sat_p, (sat_exp,), sun_p, (sun_exp,)),
                WeekendInput(2, sat2_p, (sat2_exp,), sun2_p, (sun2_exp,)),
            ]
        )

    # 5. Empty cell in Weekend 2 stops analysis, names weekend and empty group, offers way out
    w2_sat_p, w2_sun_p, w2_sat, w2_sun = _make_weekend_plan_pair(
        tmp_path, subdir="w2_empty", proc="PROC-W2-EMPTY", items_count=4, seed=7
    )
    w2_b = {(it["procurement"], it["item"]) for it in w2_sat["items"] if it["weekend_group"] == "B"}
    w2_sat_exp = _write_day_export(tmp_path / "w2_empty_sat.json", plan=w2_sat)
    w2_sun_exp = _write_day_export(tmp_path / "w2_empty_sun.json", plan=w2_sun, skip_keys=w2_b)
    with pytest.raises(ValueError, match=r"fim de semana 2.*grupo B.*sem o fim de semana 2"):
        analyze_weekends(
            [
                WeekendInput(1, sat_p, (sat_exp,), sun_p, (sun_exp,)),
                WeekendInput(2, w2_sat_p, (w2_sat_exp,), w2_sun_p, (w2_sun_exp,)),
            ]
        )

    # 5b. Single weekend with empty group does NOT suggest running without it
    with pytest.raises(ValueError, match="não há o que analisar") as single_empty_exc:
        analyze_weekends([WeekendInput(1, w2_sat_p, (w2_sat_exp,), w2_sun_p, (w2_sun_exp,))])
    assert "sem o fim de semana" not in str(single_empty_exc.value).lower()

    # 5c. Both groups empty -> plural & article ("o grupo A e o grupo B ficaram vazios")
    #     and when first of two weekends is empty, says 2nd goes in options of 1st
    w2_sun_all_skip = _write_day_export(
        tmp_path / "w2_empty_both.json",
        plan=w2_sun,
        skip_keys={(it["procurement"], it["item"]) for it in w2_sun["items"]},
    )
    with pytest.raises(
        ValueError,
        match=r"o grupo A e o grupo B ficaram vazios.*opções do 1º|--w1-\*",
    ):
        analyze_weekends(
            [
                WeekendInput(1, w2_sat_p, (w2_sat_exp,), w2_sun_p, (w2_sun_all_skip,)),
                WeekendInput(2, sat_p, (sat_exp,), sun_p, (sun_exp,)),
            ]
        )

    # 6. Unknown item in --estimated-values refused in Portuguese
    bad_est = tmp_path / "bad_est.json"
    bad_est.write_text(
        json.dumps([{"procurement": "PROC-1", "item": "NOPE", "current_tool": 10, "system": 10}]),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="fora dos planos|NOPE"):
        analyze_weekends(
            [WeekendInput(1, sat_p, (sat_exp,), sun_p, (sun_exp,))],
            estimated_values_path=bad_est,
        )

    # 7. Output inside git repo outside dados-dominio/ refused in Portuguese
    fake_repo = tmp_path / "repo"
    (fake_repo / ".git").mkdir(parents=True)
    with pytest.raises(ValueError, match="repositório git|dados-dominio"):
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
    txt2 = out2_txt.read_text(encoding="utf-8")
    assert "0,8000" in txt2
    assert "sobre 1 item com ambos os valores" in txt2

    # Partial weekend 2 flags refused in Portuguese
    with pytest.raises(CommandError, match="fim de semana 2"):
        call_command(
            "analyze_weekends",
            w1_sat_plan=str(w1_sat_p),
            w1_sat_exports=[str(w1_sat_exp)],
            w1_sun_plan=str(w1_sun_p),
            w1_sun_exports=[str(w1_sun_exp)],
            w2_sat_plan=str(w1_sat_p),
        )
