"""Pre-registered R3 timing session analysis and stratified bootstrap (Part 2)."""

from __future__ import annotations

import json
import math
import random
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from evaluation.battery.timing_session_page import (
    compute_plan_sha256,
    validate_repo_output_privacy,
)
from evaluation.files import atomic_write_json

VALID_CONDITIONS: tuple[str, str] = ("system", "current_tool")
VALID_OUTCOMES: frozenset[str] = frozenset({"done", "no_price"})
GAP_EVENT_TYPES: frozenset[str] = frozenset({"closed_gap", "suspended_gap"})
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


def _percentile_interval(sorted_values: Sequence[float], alpha: float) -> list[float]:
    n = len(sorted_values)
    lower_idx = int((alpha / 2.0) * n)
    upper_idx = min(int((1.0 - alpha / 2.0) * n), n - 1)
    return [float(sorted_values[lower_idx]), float(sorted_values[upper_idx])]


def stratified_geometric_mean_ratio_bootstrap(
    records: Sequence[Mapping[str, Any]],
    *,
    n_resamples: int = 10000,
    seed: int = 42,
) -> dict[str, Any]:
    """Compute geometric-mean time ratio and stratified percentile bootstrap CIs.

    Resamples items with replacement within each (procurement, condition) stratum,
    preserving every stratum's exact size.
    """
    if n_resamples <= 0:
        raise ValueError(f"n_resamples must be positive, got {n_resamples}")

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

    mean_log_sys = sum(logs_by_condition["system"]) / len(logs_by_condition["system"])
    mean_log_cur = sum(logs_by_condition["current_tool"]) / len(logs_by_condition["current_tool"])
    geom_sys = math.exp(mean_log_sys)
    geom_cur = math.exp(mean_log_cur)
    ratio = math.exp(mean_log_sys - mean_log_cur)

    sorted_strata_keys = sorted(strata_logs.keys())
    rng = random.Random(seed)
    boot_ratios: list[float] = []

    for _ in range(n_resamples):
        sum_sys = 0.0
        n_sys = 0
        sum_cur = 0.0
        n_cur = 0
        for proc, cond in sorted_strata_keys:
            vals = strata_logs[(proc, cond)]
            k = len(vals)
            drawn_sum = sum(vals[rng.randrange(k)] for _ in range(k))
            if cond == "system":
                sum_sys += drawn_sum
                n_sys += k
            else:
                sum_cur += drawn_sum
                n_cur += k
        boot_ratios.append(math.exp((sum_sys / n_sys) - (sum_cur / n_cur)))

    boot_ratios.sort()
    ci_95 = _percentile_interval(boot_ratios, alpha=0.05)
    ci_90 = _percentile_interval(boot_ratios, alpha=0.10)

    strata_sizes: dict[str, dict[str, int]] = {}
    for proc, cond in sorted_strata_keys:
        strata_sizes.setdefault(proc, {})[cond] = len(strata_logs[(proc, cond)])

    return {
        "ratio": ratio,
        "geom_mean_seconds": {
            "system": geom_sys,
            "current_tool": geom_cur,
        },
        "ci_95": ci_95,
        "ci_90": ci_90,
        "n_resamples": int(n_resamples),
        "seed": int(seed),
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
    n_bootstrap_resamples: int = 10000,
    seed: int = 42,
) -> dict[str, Any]:
    """Analyze exported R3 timing session JSON files against the pre-registered rule."""
    if n_bootstrap_resamples <= 0:
        raise ValueError(f"n_bootstrap_resamples must be positive, got {n_bootstrap_resamples}")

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
        boot = stratified_geometric_mean_ratio_bootstrap(
            merged,
            n_resamples=n_bootstrap_resamples,
            seed=seed,
        )
        acceptance = evaluate_r3_acceptance(
            boot["ratio"],
            boot["ci_95"][0],
            boot["ci_95"][1],
            boot["ci_90"][0],
            boot["ci_90"][1],
        )
        decisive_block: dict[str, Any] = {
            "items_count": done_items_count,
            "items_by_condition": {c: len(by_cond_records[c]) for c in VALID_CONDITIONS},
            "geom_mean_seconds": boot["geom_mean_seconds"],
            "ratio": boot["ratio"],
            "ci_95": boot["ci_95"],
            "ci_90": boot["ci_90"],
            "outcome": acceptance["outcome"],
            "inconclusive_point_below_margin": acceptance["inconclusive_point_below_margin"],
            "n_resamples": boot["n_resamples"],
            "seed": boot["seed"],
            "strata_sizes": boot["strata_sizes"],
        }
    elif by_cond_records["system"] and by_cond_records["current_tool"]:
        boot = stratified_geometric_mean_ratio_bootstrap(
            merged,
            n_resamples=n_bootstrap_resamples,
            seed=seed,
        )
        decisive_block = {
            "items_count": done_items_count,
            "items_by_condition": {c: len(by_cond_records[c]) for c in VALID_CONDITIONS},
            "partial_geom_mean_seconds": boot["geom_mean_seconds"],
            "partial_ratio": boot["ratio"],
            "partial_ci_95": boot["ci_95"],
            "partial_ci_90": boot["ci_90"],
            "outcome": None,
            "inconclusive_point_below_margin": None,
            "n_resamples": boot["n_resamples"],
            "seed": boot["seed"],
            "strata_sizes": boot["strata_sizes"],
        }
    else:
        decisive_block = {
            "items_count": done_items_count,
            "items_by_condition": {c: len(by_cond_records[c]) for c in VALID_CONDITIONS},
            "partial_geom_mean_seconds": None,
            "partial_ratio": None,
            "partial_ci_95": None,
            "partial_ci_90": None,
            "outcome": None,
            "inconclusive_point_below_margin": None,
            "n_resamples": int(n_bootstrap_resamples),
            "seed": int(seed),
            "strata_sizes": {},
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
        sens_boot = stratified_geometric_mean_ratio_bootstrap(
            done_only,
            n_resamples=n_bootstrap_resamples,
            seed=seed,
        )
        if is_complete:
            sens_acc = evaluate_r3_acceptance(
                sens_boot["ratio"],
                sens_boot["ci_95"][0],
                sens_boot["ci_95"][1],
                sens_boot["ci_90"][0],
                sens_boot["ci_90"][1],
            )
            without_no_price: dict[str, Any] = {
                "items_count": len(done_only),
                "items_by_condition": {"system": len(done_sys), "current_tool": len(done_cur)},
                "geom_mean_seconds": sens_boot["geom_mean_seconds"],
                "ratio": sens_boot["ratio"],
                "ci_95": sens_boot["ci_95"],
                "ci_90": sens_boot["ci_90"],
                "outcome": sens_acc["outcome"],
                "inconclusive_point_below_margin": sens_acc["inconclusive_point_below_margin"],
                "n_resamples": sens_boot["n_resamples"],
                "seed": sens_boot["seed"],
            }
        else:
            without_no_price = {
                "items_count": len(done_only),
                "items_by_condition": {"system": len(done_sys), "current_tool": len(done_cur)},
                "partial_geom_mean_seconds": sens_boot["geom_mean_seconds"],
                "partial_ratio": sens_boot["ratio"],
                "partial_ci_95": sens_boot["ci_95"],
                "partial_ci_90": sens_boot["ci_90"],
                "outcome": None,
                "inconclusive_point_below_margin": None,
                "n_resamples": sens_boot["n_resamples"],
                "seed": sens_boot["seed"],
            }
    elif is_complete:
        without_no_price = {
            "items_count": len(done_only),
            "items_by_condition": {"system": len(done_sys), "current_tool": len(done_cur)},
            "geom_mean_seconds": None,
            "ratio": None,
            "ci_95": None,
            "ci_90": None,
            "outcome": None,
            "inconclusive_point_below_margin": None,
            "n_resamples": int(n_bootstrap_resamples),
            "seed": int(seed),
        }
    else:
        without_no_price = {
            "items_count": len(done_only),
            "items_by_condition": {"system": len(done_sys), "current_tool": len(done_cur)},
            "partial_geom_mean_seconds": None,
            "partial_ratio": None,
            "partial_ci_95": None,
            "partial_ci_90": None,
            "outcome": None,
            "inconclusive_point_below_margin": None,
            "n_resamples": int(n_bootstrap_resamples),
            "seed": int(seed),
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
            "exports": export_provenance,
            "seed": int(seed),
            "n_bootstrap_resamples": int(n_bootstrap_resamples),
        },
    }

    if output_path is not None:
        atomic_write_json(Path(output_path), result)

    return result
