"""Pre-registered R3 timing session analysis and stratified log-time t-interval (Part 2)."""

from __future__ import annotations

import json
import math
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from scipy import stats

from evaluation.battery.timing_session_page import (
    compute_plan_sha256,
    validate_repo_output_privacy,
)
from evaluation.files import atomic_write_json

VALID_CONDITIONS: tuple[str, str] = ("system", "current_tool")
VALID_OUTCOMES: frozenset[str] = frozenset({"done", "no_price"})
GAP_EVENT_TYPES: frozenset[str] = frozenset({"closed_gap", "suspended_gap"})
INTERVAL_METHOD = "t_on_log_time"
R3_ACCEPTANCE_MARGIN = 0.80
R3_TIE_LOWER = 0.80
R3_TIE_UPPER = 1.25
R3_LOSS_THRESHOLD = 1.00
LONG_ITEM_SECONDS_THRESHOLD = 1800.0


def _validate_output_privacy(output_path: Path) -> None:
    validate_repo_output_privacy(output_path, label="timing session analysis")


def evaluate_r3_acceptance(
    ratio: float,
    ci_95_lower: float,
    ci_95_upper: float,
    ci_90_lower: float,
    ci_90_upper: float,
) -> dict[str, Any]:
    """Evaluate the pre-registered R3 decision rule and inconclusive-below-margin flag."""
    r_cmp = round(float(ratio), 12)
    c95_l = round(float(ci_95_lower), 12)
    c95_u = round(float(ci_95_upper), 12)
    c90_l = round(float(ci_90_lower), 12)
    c90_u = round(float(ci_90_upper), 12)

    if c95_u < R3_ACCEPTANCE_MARGIN:
        outcome = "accepted"
    elif c90_l >= R3_TIE_LOWER and c90_u <= R3_TIE_UPPER:
        outcome = "refuted_tie"
    elif c95_l > R3_LOSS_THRESHOLD:
        outcome = "refuted_loss"
    else:
        outcome = "inconclusive"

    return {
        "outcome": outcome,
        "inconclusive_point_below_margin": (
            outcome == "inconclusive" and r_cmp < R3_ACCEPTANCE_MARGIN
        ),
        "ratio": ratio,
        "ci_95": [ci_95_lower, ci_95_upper],
        "ci_90": [ci_90_lower, ci_90_upper],
    }


def _strata_sizes_from_records(records: Sequence[Mapping[str, Any]]) -> dict[str, dict[str, int]]:
    counts: dict[tuple[str, str], int] = {}
    for rec in records:
        key = (str(rec["procurement"]), str(rec["condition"]))
        counts[key] = counts.get(key, 0) + 1
    strata_sizes: dict[str, dict[str, int]] = {}
    for proc, cond in sorted(counts):
        strata_sizes.setdefault(proc, {})[cond] = counts[(proc, cond)]
    return strata_sizes


def log_time_ratio_t_interval(records: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Compute geometric-mean time ratio and Student-t CIs on log active time (C42).

    Fits cells (procurement, condition) on ``x = ln(active_seconds)``:
    - ``d = mean(x_system) - mean(x_current_tool)``, ``ratio = exp(d)``
    - ``df = n - num_nonempty_cells``
    - ``s² = sum_cells sum_items (x - cell_mean)² / df``
    - ``se = sqrt(s² * (1/n_system + 1/n_current_tool))``
    - CIs: ``exp(d ± t(1 - α/2; df) * se)`` via ``scipy.stats.t.ppf``.
    """
    strata_logs: dict[tuple[str, str], list[float]] = {}
    logs_by_condition: dict[str, list[float]] = {"system": [], "current_tool": []}

    for rec in records:
        proc = str(rec["procurement"])
        cond = str(rec["condition"])
        if cond not in logs_by_condition:
            raise ValueError(f"Unknown condition {cond!r}")
        t = float(rec["active_seconds"])
        if not math.isfinite(t) or t <= 0.0:
            raise ValueError(f"active_seconds must be positive and finite, got {t!r}")
        log_t = math.log(t)
        strata_logs.setdefault((proc, cond), []).append(log_t)
        logs_by_condition[cond].append(log_t)

    if not logs_by_condition["system"] or not logs_by_condition["current_tool"]:
        raise ValueError("Both 'system' and 'current_tool' conditions must have at least one item")

    sys_sorted = sorted(logs_by_condition["system"])
    cur_sorted = sorted(logs_by_condition["current_tool"])
    n_sys = len(sys_sorted)
    n_cur = len(cur_sorted)
    mean_log_sys = sum(sys_sorted) / n_sys
    mean_log_cur = sum(cur_sorted) / n_cur
    d = mean_log_sys - mean_log_cur
    geom_sys = math.exp(mean_log_sys)
    geom_cur = math.exp(mean_log_cur)
    ratio = math.exp(d)

    sorted_strata_keys = sorted(strata_logs.keys())
    n_total = n_sys + n_cur
    df = n_total - len(sorted_strata_keys)

    strata_sizes: dict[str, dict[str, int]] = {}
    ss_residual = 0.0
    for proc, cond in sorted_strata_keys:
        vals = sorted(strata_logs[(proc, cond)])
        k = len(vals)
        strata_sizes.setdefault(proc, {})[cond] = k
        cell_mean = sum(vals) / k
        ss_residual += sum((x - cell_mean) ** 2 for x in vals)

    if df < 1:
        log_residual_variance: float | None = None
        ci_95: list[float] | None = None
        ci_90: list[float] | None = None
    else:
        log_residual_variance = ss_residual / df
        se = math.sqrt(log_residual_variance * (1.0 / n_sys + 1.0 / n_cur))
        t_95 = float(stats.t.ppf(0.975, df))
        t_90 = float(stats.t.ppf(0.95, df))
        ci_95 = [math.exp(d - t_95 * se), math.exp(d + t_95 * se)]
        ci_90 = [math.exp(d - t_90 * se), math.exp(d + t_90 * se)]

    return {
        "interval_method": INTERVAL_METHOD,
        "ratio": ratio,
        "geom_mean_seconds": {
            "system": geom_sys,
            "current_tool": geom_cur,
        },
        "ci_95": ci_95,
        "ci_90": ci_90,
        "degrees_of_freedom": int(df),
        "log_residual_variance": log_residual_variance,
        "strata_sizes": strata_sizes,
    }


def _linear_quantile(sorted_vals: Sequence[float | int], q: float) -> float:
    n = len(sorted_vals)
    pos = q * (n - 1)
    lo = math.floor(pos)
    hi = math.ceil(pos)
    if lo == hi:
        return float(sorted_vals[lo])
    frac = pos - lo
    return float(sorted_vals[lo]) + frac * (float(sorted_vals[hi]) - float(sorted_vals[lo]))


def _summarize_candidates(values: Sequence[int]) -> dict[str, Any]:
    if not values:
        return {
            "count": 0,
            "zeros_count": 0,
            "mean": None,
            "median": None,
            "q1": None,
            "q3": None,
            "min": None,
            "max": None,
        }
    ordered = sorted(values)
    n = len(ordered)
    return {
        "count": n,
        "zeros_count": sum(1 for v in ordered if v == 0),
        "mean": sum(ordered) / n,
        "median": _linear_quantile(ordered, 0.5),
        "q1": _linear_quantile(ordered, 0.25),
        "q3": _linear_quantile(ordered, 0.75),
        "min": ordered[0],
        "max": ordered[-1],
    }


def _summarize_prices(values: Sequence[int], reached_three_flags: Sequence[bool]) -> dict[str, Any]:
    if not values:
        return {
            "count": 0,
            "mean": None,
            "median": None,
            "total": 0,
            "reached_three_count": 0,
            "reached_three_proportion": None,
        }
    ordered = sorted(values)
    n = len(ordered)
    r3 = sum(1 for flag in reached_three_flags if flag)
    return {
        "count": n,
        "mean": sum(ordered) / n,
        "median": _linear_quantile(ordered, 0.5),
        "total": sum(ordered),
        "reached_three_count": r3,
        "reached_three_proportion": r3 / n,
    }


def _load_and_validate_plan(
    plan_path: Path,
) -> tuple[dict[str, Any], dict[tuple[str, str], dict[str, Any]]]:
    if not plan_path.is_file():
        raise ValueError(f"Plan JSON file does not exist: {plan_path}")
    try:
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Invalid plan JSON file: {plan_path}") from exc

    if not isinstance(plan, dict) or not isinstance(plan.get("items"), list) or not plan["items"]:
        raise ValueError(f"Plan JSON missing non-empty 'items': {plan_path}")

    plan_sha256 = plan.get("plan_sha256")
    if not isinstance(plan_sha256, str) or not plan_sha256.strip():
        raise ValueError(f"Plan JSON missing 'plan_sha256': {plan_path}")

    expected_sha = compute_plan_sha256(plan)
    if plan_sha256 != expected_sha:
        raise ValueError(
            f"Plan file {plan_path.name} failed plan_sha256 integrity check "
            f"(stored={plan_sha256}, computed={expected_sha})"
        )

    by_key: dict[tuple[str, str], dict[str, Any]] = {}
    for entry in plan["items"]:
        if not isinstance(entry, dict):
            raise ValueError("Invalid entry in plan['items']")
        proc = entry.get("procurement")
        item_id = entry.get("item")
        cond = entry.get("condition")
        if (
            not isinstance(proc, str)
            or not isinstance(item_id, str)
            or cond not in VALID_CONDITIONS
        ):
            raise ValueError(f"Malformed item entry in plan: {entry!r}")
        key = (proc, item_id)
        if key in by_key:
            raise ValueError(f"Duplicate (procurement, item) in plan: {key!r}")
        by_key[key] = entry

    return plan, by_key


def _row_fingerprint(record: Mapping[str, Any], raw_row: Mapping[str, Any]) -> str:
    paused_raw = raw_row.get("paused_seconds", 0.0)
    paused_norm = (
        float(paused_raw)
        if not isinstance(paused_raw, bool) and isinstance(paused_raw, int | float)
        else paused_raw
    )
    canonical = {
        **record,
        "paused_seconds": paused_norm,
        "pauses_count": raw_row.get("pauses_count", 0),
        "observation": raw_row.get("observation", ""),
        "events": raw_row.get("events", []),
    }
    return json.dumps(canonical, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _load_and_merge_exports(
    export_paths: Sequence[Path | str],
    *,
    plan_sha256: str,
    plan_by_key: Mapping[tuple[str, str], Mapping[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    if not export_paths:
        raise ValueError("At least one export JSON file is required")

    seen_items: dict[tuple[str, str], tuple[str, str]] = {}
    merged_records: list[dict[str, Any]] = []
    export_provenance: list[dict[str, Any]] = []

    for raw_path in export_paths:
        exp_path = Path(raw_path)
        if not exp_path.is_file():
            raise ValueError(f"Export JSON file does not exist: {exp_path}")
        try:
            raw = json.loads(exp_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ValueError(f"Invalid export JSON file: {exp_path}") from exc

        if not isinstance(raw, dict):
            raise ValueError(f"Export JSON must be an object: {exp_path}")

        exp_plan_sha = raw.get("plan_sha256")
        if not isinstance(exp_plan_sha, str) or exp_plan_sha != plan_sha256:
            raise ValueError(
                f"Refusing export {exp_path.name!r}: plan_sha256 ({exp_plan_sha!r}) "
                f"differs from plan ({plan_sha256!r})"
            )

        rehearsal_flag = raw.get("rehearsal")
        if not isinstance(rehearsal_flag, bool):
            raise ValueError(f"Refusing export {exp_path.name!r}: missing boolean 'rehearsal' flag")
        if rehearsal_flag:
            raise ValueError(
                f"Refusing export {exp_path.name!r}: rehearsal=true exports cannot be analyzed"
            )

        items_raw = raw.get("items")
        if not isinstance(items_raw, list):
            raise ValueError(f"Export {exp_path.name!r} missing 'items' array")

        for idx, row in enumerate(items_raw):
            if not isinstance(row, dict):
                raise ValueError(f"Export {exp_path.name!r} item {idx} must be an object")
            proc = row.get("procurement")
            item_id = row.get("item")
            if not isinstance(proc, str) or not isinstance(item_id, str):
                raise ValueError(
                    f"Export {exp_path.name!r} item {idx} missing string 'procurement' or 'item'"
                )
            key = (proc, item_id)
            if key not in plan_by_key:
                raise ValueError(
                    f"Refusing export {exp_path.name!r}: item {key!r} is outside the plan"
                )

            plan_entry = plan_by_key[key]
            cond = row.get("condition")
            if cond != plan_entry["condition"]:
                raise ValueError(
                    f"Export {exp_path.name!r} item {key!r} has condition={cond!r}, "
                    f"expected {plan_entry['condition']!r}"
                )

            outcome = row.get("outcome")
            if outcome not in VALID_OUTCOMES:
                raise ValueError(
                    f"Export {exp_path.name!r} item {key!r} has invalid outcome={outcome!r}"
                )

            active_raw = row.get("active_seconds")
            if isinstance(active_raw, bool) or not isinstance(active_raw, int | float):
                raise ValueError(
                    f"Export {exp_path.name!r} item {key!r} missing numeric 'active_seconds'"
                )
            active_seconds = float(active_raw)
            if not math.isfinite(active_seconds) or active_seconds <= 0.0:
                raise ValueError(
                    f"Export {exp_path.name!r} item {key!r} has non-positive "
                    f"active_seconds={active_seconds}"
                )

            cand_raw = row.get("examined_candidates")
            if isinstance(cand_raw, bool) or not isinstance(cand_raw, int) or cand_raw < 0:
                raise ValueError(
                    f"Export {exp_path.name!r} item {key!r} has invalid "
                    f"examined_candidates={cand_raw!r}"
                )

            prices_raw = row.get("prices_chosen")
            if isinstance(prices_raw, bool) or not isinstance(prices_raw, int) or prices_raw < 0:
                raise ValueError(
                    f"Export {exp_path.name!r} item {key!r} has invalid "
                    f"prices_chosen={prices_raw!r}"
                )

            reached_raw = row.get("reached_three")
            reached_three = (
                bool(reached_raw) if isinstance(reached_raw, bool) else (prices_raw >= 3)
            )
            events_raw = row.get("events", [])
            has_gap = isinstance(events_raw, list) and any(
                isinstance(ev, Mapping) and ev.get("type") in GAP_EVENT_TYPES for ev in events_raw
            )

            record = {
                "plan_index": int(plan_entry["index"]),
                "procurement": proc,
                "item": item_id,
                "condition": cond,
                "block": int(plan_entry["block"]),
                "pair": int(plan_entry["pair"]),
                "active_seconds": active_seconds,
                "examined_candidates": cand_raw,
                "outcome": outcome,
                "prices_chosen": prices_raw,
                "reached_three": reached_three,
                "has_gap": has_gap,
            }
            fp = _row_fingerprint(record, row)
            if key in seen_items:
                prev_file, prev_fp = seen_items[key]
                if fp == prev_fp:
                    continue
                raise ValueError(
                    f"Refusing export {exp_path.name!r}: conflicting duplicate for item {key!r} "
                    f"(differs from record in {prev_file!r})"
                )
            seen_items[key] = (exp_path.name, fp)
            merged_records.append(record)

        export_provenance.append(
            {
                "file": exp_path.name,
                "exported_at": raw.get("exported_at"),
                "items_count": len(items_raw),
            }
        )

    merged_records.sort(key=lambda r: r["plan_index"])
    return merged_records, export_provenance


def analyze_timing_session(
    *,
    plan_path: Path | str,
    export_paths: Sequence[Path | str],
    output_path: Path | str | None = None,
) -> dict[str, Any]:
    """Analyze exported R3 timing session JSON files against the pre-registered rule."""
    if output_path is not None:
        _validate_output_privacy(Path(output_path))

    p_path = Path(plan_path)
    plan, plan_by_key = _load_and_validate_plan(p_path)
    plan_sha256 = str(plan["plan_sha256"])

    merged, export_provenance = _load_and_merge_exports(
        export_paths,
        plan_sha256=plan_sha256,
        plan_by_key=plan_by_key,
    )

    plan_items_count = len(plan_by_key)
    done_items_count = len(merged)
    missing_items_count = plan_items_count - done_items_count
    is_complete = missing_items_count == 0
    long_items = sorted(
        int(rec["plan_index"])
        for rec in merged
        if float(rec["active_seconds"]) > LONG_ITEM_SECONDS_THRESHOLD
    )
    gap_items = sorted(int(rec["plan_index"]) for rec in merged if rec["has_gap"])

    by_cond_records: dict[str, list[dict[str, Any]]] = {"system": [], "current_tool": []}
    for rec in merged:
        by_cond_records[rec["condition"]].append(rec)

    if is_complete:
        t_res = log_time_ratio_t_interval(merged)
        if t_res["ci_95"] is not None and t_res["ci_90"] is not None:
            acceptance = evaluate_r3_acceptance(
                t_res["ratio"],
                t_res["ci_95"][0],
                t_res["ci_95"][1],
                t_res["ci_90"][0],
                t_res["ci_90"][1],
            )
            outcome_val: str | None = acceptance["outcome"]
            below_margin_val: bool | None = acceptance["inconclusive_point_below_margin"]
        else:
            outcome_val = None
            below_margin_val = None
        decisive_block: dict[str, Any] = {
            "items_count": done_items_count,
            "items_by_condition": {c: len(by_cond_records[c]) for c in VALID_CONDITIONS},
            "interval_method": t_res["interval_method"],
            "geom_mean_seconds": t_res["geom_mean_seconds"],
            "ratio": t_res["ratio"],
            "ci_95": t_res["ci_95"],
            "ci_90": t_res["ci_90"],
            "degrees_of_freedom": t_res["degrees_of_freedom"],
            "log_residual_variance": t_res["log_residual_variance"],
            "outcome": outcome_val,
            "inconclusive_point_below_margin": below_margin_val,
            "strata_sizes": t_res["strata_sizes"],
        }
    elif by_cond_records["system"] and by_cond_records["current_tool"]:
        t_res = log_time_ratio_t_interval(merged)
        decisive_block = {
            "items_count": done_items_count,
            "items_by_condition": {c: len(by_cond_records[c]) for c in VALID_CONDITIONS},
            "interval_method": t_res["interval_method"],
            "partial_geom_mean_seconds": t_res["geom_mean_seconds"],
            "partial_ratio": t_res["ratio"],
            "partial_ci_95": t_res["ci_95"],
            "partial_ci_90": t_res["ci_90"],
            "degrees_of_freedom": t_res["degrees_of_freedom"],
            "log_residual_variance": t_res["log_residual_variance"],
            "outcome": None,
            "inconclusive_point_below_margin": None,
            "strata_sizes": t_res["strata_sizes"],
        }
    else:
        decisive_block = {
            "items_count": done_items_count,
            "items_by_condition": {c: len(by_cond_records[c]) for c in VALID_CONDITIONS},
            "interval_method": INTERVAL_METHOD,
            "partial_geom_mean_seconds": None,
            "partial_ratio": None,
            "partial_ci_95": None,
            "partial_ci_90": None,
            "degrees_of_freedom": None,
            "log_residual_variance": None,
            "outcome": None,
            "inconclusive_point_below_margin": None,
            "strata_sizes": _strata_sizes_from_records(merged),
        }

    # Sensitivity: no_price proportions + same estimator excluding no_price items
    no_price_proportion: dict[str, dict[str, Any]] = {}
    for cond in VALID_CONDITIONS:
        recs = by_cond_records[cond]
        total_c = len(recs)
        np_c = sum(1 for r in recs if r["outcome"] == "no_price")
        no_price_proportion[cond] = {
            "no_price_count": np_c,
            "done_count": total_c - np_c,
            "total_count": total_c,
            "proportion": (np_c / total_c) if total_c > 0 else None,
        }

    done_only = [r for r in merged if r["outcome"] == "done"]
    done_sys = [r for r in done_only if r["condition"] == "system"]
    done_cur = [r for r in done_only if r["condition"] == "current_tool"]
    if done_sys and done_cur:
        sens_t = log_time_ratio_t_interval(done_only)
        if is_complete:
            if sens_t["ci_95"] is not None and sens_t["ci_90"] is not None:
                sens_acc = evaluate_r3_acceptance(
                    sens_t["ratio"],
                    sens_t["ci_95"][0],
                    sens_t["ci_95"][1],
                    sens_t["ci_90"][0],
                    sens_t["ci_90"][1],
                )
                sens_outcome: str | None = sens_acc["outcome"]
                sens_below_margin: bool | None = sens_acc["inconclusive_point_below_margin"]
            else:
                sens_outcome = None
                sens_below_margin = None
            without_no_price: dict[str, Any] = {
                "items_count": len(done_only),
                "items_by_condition": {"system": len(done_sys), "current_tool": len(done_cur)},
                "interval_method": sens_t["interval_method"],
                "geom_mean_seconds": sens_t["geom_mean_seconds"],
                "ratio": sens_t["ratio"],
                "ci_95": sens_t["ci_95"],
                "ci_90": sens_t["ci_90"],
                "degrees_of_freedom": sens_t["degrees_of_freedom"],
                "log_residual_variance": sens_t["log_residual_variance"],
                "outcome": sens_outcome,
                "inconclusive_point_below_margin": sens_below_margin,
                "strata_sizes": sens_t["strata_sizes"],
            }
        else:
            without_no_price = {
                "items_count": len(done_only),
                "items_by_condition": {"system": len(done_sys), "current_tool": len(done_cur)},
                "interval_method": sens_t["interval_method"],
                "partial_geom_mean_seconds": sens_t["geom_mean_seconds"],
                "partial_ratio": sens_t["ratio"],
                "partial_ci_95": sens_t["ci_95"],
                "partial_ci_90": sens_t["ci_90"],
                "degrees_of_freedom": sens_t["degrees_of_freedom"],
                "log_residual_variance": sens_t["log_residual_variance"],
                "outcome": None,
                "inconclusive_point_below_margin": None,
                "strata_sizes": sens_t["strata_sizes"],
            }
    elif is_complete:
        without_no_price = {
            "items_count": len(done_only),
            "items_by_condition": {"system": len(done_sys), "current_tool": len(done_cur)},
            "interval_method": INTERVAL_METHOD,
            "geom_mean_seconds": None,
            "ratio": None,
            "ci_95": None,
            "ci_90": None,
            "degrees_of_freedom": None,
            "log_residual_variance": None,
            "outcome": None,
            "inconclusive_point_below_margin": None,
            "strata_sizes": _strata_sizes_from_records(done_only),
        }
    else:
        without_no_price = {
            "items_count": len(done_only),
            "items_by_condition": {"system": len(done_sys), "current_tool": len(done_cur)},
            "interval_method": INTERVAL_METHOD,
            "partial_geom_mean_seconds": None,
            "partial_ratio": None,
            "partial_ci_95": None,
            "partial_ci_90": None,
            "degrees_of_freedom": None,
            "log_residual_variance": None,
            "outcome": None,
            "inconclusive_point_below_margin": None,
            "strata_sizes": _strata_sizes_from_records(done_only),
        }

    # Descriptives (never deciding)
    examined_candidates_desc = {
        cond: _summarize_candidates([r["examined_candidates"] for r in by_cond_records[cond]])
        for cond in VALID_CONDITIONS
    }
    prices_chosen_desc = {
        cond: _summarize_prices(
            [r["prices_chosen"] for r in by_cond_records[cond]],
            [r["reached_three"] for r in by_cond_records[cond]],
        )
        for cond in VALID_CONDITIONS
    }
    per_item_points = [
        {
            "procurement": r["procurement"],
            "item": r["item"],
            "condition": r["condition"],
            "t": r["active_seconds"],
            "candidates": r["examined_candidates"],
            "outcome": r["outcome"],
            "prices_chosen": r["prices_chosen"],
            "reached_three": r["reached_three"],
            "block": r["block"],
            "pair": r["pair"],
        }
        for r in merged
    ]

    result = {
        "complete": is_complete,
        "outcome": decisive_block["outcome"] if is_complete else None,
        "plan_items_count": plan_items_count,
        "done_items_count": done_items_count,
        "missing_items_count": missing_items_count,
        "long_items": long_items,
        "gap_items": gap_items,
        "decisive": decisive_block,
        "sensitivity": {
            "label": "sensitivity_without_no_price",
            "no_price_proportion": no_price_proportion,
            "without_no_price": without_no_price,
        },
        "descriptives": {
            "examined_candidates": examined_candidates_desc,
            "prices_chosen": prices_chosen_desc,
            "per_item_points": per_item_points,
        },
        "provenance": {
            "plan_sha256": plan_sha256,
            "input_sha256": plan.get("input_sha256"),
            "plan_seed": plan.get("seed"),
            "interval_method": INTERVAL_METHOD,
            "exports": export_provenance,
        },
    }

    if output_path is not None:
        atomic_write_json(Path(output_path), result)

    return result
