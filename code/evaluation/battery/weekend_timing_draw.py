"""Reproducible draw and day planning for the January controlled weekends (C52)."""

from __future__ import annotations

import hashlib
import json
import math
import random
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from evaluation.battery.timing_session_page import (
    MAX_BLOCK_ITEMS,
    OPTIONAL_ITEM_FIELDS,
    compute_plan_sha256,
    split_into_balanced_blocks,
    validate_repo_output_privacy,
)
from evaluation.files import file_sha256

WEEKEND_TARGET_SIZE = 20
WEEKEND_GROUPS: tuple[str, str] = ("A", "B")
WEEKEND_DAYS: tuple[str, str] = ("saturday", "sunday")
SATURDAY_PLAN_FILENAME = "plano-sabado.json"
SUNDAY_PLAN_FILENAME = "plano-domingo.json"
WEEKEND_SUMMARY_FILENAME = "plano-fim-de-semana.json"


def _present_item_fields(entry: Mapping[str, Any]) -> dict[str, Any]:
    return {field: entry[field] for field in OPTIONAL_ITEM_FIELDS if field in entry}


def _validate_optional_field(entry: Mapping[str, Any], field: str, idx: int) -> Any:
    value = entry[field]
    if field == "unit":
        valid = isinstance(value, str) and value != "" and not value.isspace()
    else:
        valid = (isinstance(value, str) and value.strip() != "") or (
            isinstance(value, int | float) and not isinstance(value, bool) and math.isfinite(value)
        )
    if not valid:
        raise ValueError(f"Input entry {idx} has an invalid {field!r}")
    return value


def _extract_item(entry: Mapping[str, Any], *, proc: str, idx: int) -> dict[str, Any]:
    extracted: dict[str, Any] = {"procurement": proc}
    for field in ("item", "description"):
        val = entry.get(field)
        if not isinstance(val, str) or not val.strip():
            raise ValueError(f"Input entry {idx} must have a non-empty string {field!r}")
        extracted[field] = val
    for field in OPTIONAL_ITEM_FIELDS:
        if field in entry:
            extracted[field] = _validate_optional_field(entry, field, idx)
    return extracted


def validate_weekend_draw_input(raw_data: Any) -> list[tuple[str, list[dict[str, Any]]]]:
    """Validate queue-ordered weekend input (flat item list or list of procurement objects)."""
    if not isinstance(raw_data, list) or not raw_data:
        raise ValueError("Weekend draw input must be a non-empty JSON list")

    first = raw_data[0]
    if not isinstance(first, Mapping):
        raise ValueError("Input entry 0 must be a JSON object")

    seen_keys: set[tuple[str, str]] = set()
    queue: list[tuple[str, list[dict[str, Any]]]] = []

    if "items" in first:
        seen_procs: set[str] = set()
        item_counter = 0
        for p_idx, proc_entry in enumerate(raw_data):
            if not isinstance(proc_entry, Mapping):
                raise ValueError(f"Procurement entry {p_idx} must be a JSON object")
            proc = proc_entry.get("procurement")
            if not isinstance(proc, str) or not proc.strip():
                raise ValueError(f"Procurement entry {p_idx} must have a non-empty 'procurement'")
            if proc in seen_procs:
                raise ValueError(f"Duplicate procurement in queue input: {proc!r}")
            seen_procs.add(proc)

            raw_subitems = proc_entry.get("items")
            if not isinstance(raw_subitems, list) or not raw_subitems:
                raise ValueError(f"Procurement {proc!r} must have a non-empty 'items' list")

            proc_items: list[dict[str, Any]] = []
            for sub_entry in raw_subitems:
                if not isinstance(sub_entry, Mapping):
                    raise ValueError(f"Input entry {item_counter} must be a JSON object")
                inner_proc = sub_entry.get("procurement")
                if inner_proc is not None and inner_proc != proc:
                    raise ValueError(
                        f"Input entry {item_counter} has procurement={inner_proc!r}, "
                        f"expected {proc!r}"
                    )
                extracted = _extract_item(sub_entry, proc=proc, idx=item_counter)
                key = (proc, extracted["item"])
                if key in seen_keys:
                    raise ValueError(f"Duplicate (procurement, item) pair in input: {key!r}")
                seen_keys.add(key)
                proc_items.append(extracted)
                item_counter += 1
            queue.append((proc, proc_items))
    else:
        seen_procs = set()
        current_proc: str | None = None
        current_items: list[dict[str, Any]] = []
        for idx, entry in enumerate(raw_data):
            if not isinstance(entry, Mapping):
                raise ValueError(f"Input entry {idx} must be a JSON object")
            proc = entry.get("procurement")
            if not isinstance(proc, str) or not proc.strip():
                raise ValueError(f"Input entry {idx} must have a non-empty string 'procurement'")
            if proc != current_proc:
                if proc in seen_procs:
                    raise ValueError(
                        f"Procurement {proc!r} is not contiguous in queue order at entry {idx}"
                    )
                if current_proc is not None:
                    queue.append((current_proc, current_items))
                seen_procs.add(proc)
                current_proc = proc
                current_items = []
            extracted = _extract_item(entry, proc=proc, idx=idx)
            key = (proc, extracted["item"])
            if key in seen_keys:
                raise ValueError(f"Duplicate (procurement, item) pair in input: {key!r}")
            seen_keys.add(key)
            current_items.append(extracted)
        if current_proc is not None:
            queue.append((current_proc, current_items))

    total_items = sum(len(proc_items) for _, proc_items in queue)
    if total_items < 2:
        raise ValueError(
            "Weekend draw requires at least 2 items so both groups A and B are non-empty; "
            f"got {total_items}"
        )
    return queue


def compute_weekend_input_sha256(
    queue: Sequence[tuple[str, Sequence[Mapping[str, Any]]]],
) -> str:
    """Compute canonical queue-order SHA-256 (permutation-invariant within each procurement)."""
    canonical = [
        {
            "procurement": proc,
            "items": sorted(
                (
                    {
                        "procurement": entry["procurement"],
                        "item": entry["item"],
                        "description": entry["description"],
                        **_present_item_fields(entry),
                    }
                    for entry in proc_items
                ),
                key=lambda row: row["item"],
            ),
        }
        for proc, proc_items in queue
    ]
    payload = json.dumps(canonical, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _build_day_plan(
    *,
    day: str,
    group_a_items: Sequence[Mapping[str, Any]],
    group_b_items: Sequence[Mapping[str, Any]],
    seed: int,
    input_sha256: str,
    target_size: int,
    rehearsal: bool,
) -> dict[str, Any]:
    day_rng = random.Random(f"weekend-day:{day}:{seed}")
    day_system_first = random.Random(f"weekend-day-order:{day}:{seed}").random() < 0.5

    if day == "saturday":
        cur_pool = [dict(it) for it in group_a_items]
        sys_pool = [dict(it) for it in group_b_items]
    elif day == "sunday":
        sys_pool = [dict(it) for it in group_a_items]
        cur_pool = [dict(it) for it in group_b_items]
    else:
        raise ValueError(f"Unsupported weekend_day: {day!r}")

    day_rng.shuffle(sys_pool)
    day_rng.shuffle(cur_pool)

    sys_blocks = split_into_balanced_blocks(sys_pool, max_size=MAX_BLOCK_ITEMS)
    cur_blocks = split_into_balanced_blocks(cur_pool, max_size=MAX_BLOCK_ITEMS)
    day_rng.shuffle(sys_blocks)
    day_rng.shuffle(cur_blocks)

    n_common = min(len(sys_blocks), len(cur_blocks))
    first_cond = "system" if day_system_first else "current_tool"
    second_cond = "current_tool" if day_system_first else "system"

    raw_pairs: list[list[tuple[str, list[dict[str, Any]]]]] = []
    for idx in range(n_common):
        if day_system_first:
            raw_pairs.append([("system", sys_blocks[idx]), ("current_tool", cur_blocks[idx])])
        else:
            raw_pairs.append([("current_tool", cur_blocks[idx]), ("system", sys_blocks[idx])])

    # At most one extra block exists because |len(A) - len(B)| <= 1 implies
    # |len(sys_blocks) - len(cur_blocks)| <= 1. Place it at the end when its condition matches
    # first_cond, or at the start otherwise, so blocks strictly alternate.
    if len(sys_blocks) > n_common:
        extra_spec = [("system", sys_blocks[n_common])]
        if first_cond == "system":
            raw_pairs.append(extra_spec)
        else:
            raw_pairs.insert(0, extra_spec)
    elif len(cur_blocks) > n_common:
        extra_spec = [("current_tool", cur_blocks[n_common])]
        if first_cond == "current_tool":
            raw_pairs.append(extra_spec)
        else:
            raw_pairs.insert(0, extra_spec)

    pairs_count = len(raw_pairs)
    break_after_pairs = [p for p in range(2, pairs_count, 2)]

    plan_items: list[dict[str, Any]] = []
    plan_pairs: list[dict[str, Any]] = []
    block_counter = 0
    item_counter = 0

    for pair_idx, blocks_spec in enumerate(raw_pairs, start=1):
        pair_blocks: list[dict[str, Any]] = []
        pair_procs: list[str] = []
        for cond, blk_items in blocks_spec:
            block_counter += 1
            blk_refs: list[dict[str, str]] = []
            for entry in blk_items:
                item_counter += 1
                if entry["procurement"] not in pair_procs:
                    pair_procs.append(entry["procurement"])
                plan_items.append(
                    {
                        "index": item_counter,
                        "procurement": entry["procurement"],
                        "item": entry["item"],
                        "description": entry["description"],
                        **_present_item_fields(entry),
                        "weekend_group": entry["weekend_group"],
                        "condition": cond,
                        "block": block_counter,
                        "pair": pair_idx,
                    }
                )
                blk_refs.append({"procurement": entry["procurement"], "item": entry["item"]})
            pair_blocks.append(
                {
                    "block": block_counter,
                    "condition": cond,
                    "items": blk_refs,
                }
            )
        plan_pairs.append(
            {
                "pair": pair_idx,
                "procurements": pair_procs,
                "blocks": pair_blocks,
                "break_after": (pair_idx % 2 == 0 and pair_idx < pairs_count),
            }
        )

    plan_body: dict[str, Any] = {
        "seed": int(seed),
        "rehearsal": bool(rehearsal),
        "weekend_day": day,
        "weekend_groups": (
            {"A": "current_tool", "B": "system"}
            if day == "saturday"
            else {"A": "system", "B": "current_tool"}
        ),
        "pair_order": "per-session",
        "day_first_condition": first_cond,
        "day_second_condition": second_cond,
        "input_sha256": input_sha256,
        "target_size": int(target_size),
        "items_count": len(plan_items),
        "blocks_count": block_counter,
        "pairs_count": pairs_count,
        "break_after_pairs": break_after_pairs,
        "items": plan_items,
        "pairs": plan_pairs,
    }
    return {**plan_body, "plan_sha256": compute_plan_sha256(plan_body)}


def draw_weekend_items(
    raw_data: Any,
    *,
    seed: int,
    sample_size: int = WEEKEND_TARGET_SIZE,
    require_full: bool = False,
    rehearsal: bool = False,
) -> dict[str, Any]:
    """Draw up to `sample_size` items in queue order and build Saturday & Sunday plans."""
    if isinstance(seed, bool) or not isinstance(seed, int) or seed < 0:
        raise ValueError(f"seed must be a non-negative integer, got {seed!r}")
    if isinstance(sample_size, bool) or not isinstance(sample_size, int) or sample_size < 2:
        raise ValueError(f"sample_size must be an integer >= 2, got {sample_size!r}")

    queue = validate_weekend_draw_input(raw_data)
    input_sha256 = compute_weekend_input_sha256(queue)

    rng = random.Random(seed)
    drawn_by_proc: list[tuple[str, list[dict[str, Any]]]] = []
    drawn_total = 0

    for proc, proc_items in queue:
        needed = sample_size - drawn_total
        if needed <= 0:
            break
        ordered_pool = sorted(proc_items, key=lambda row: row["item"])
        if len(ordered_pool) <= needed:
            picked = [dict(it) for it in ordered_pool]
        else:
            picked = [dict(it) for it in rng.sample(ordered_pool, needed)]
        drawn_by_proc.append((proc, picked))
        drawn_total += len(picked)

    if require_full and drawn_total < sample_size:
        raise ValueError(
            f"Cannot reach {sample_size} items from queue input (only {drawn_total} available)"
        )

    group_a: list[dict[str, Any]] = []
    group_b: list[dict[str, Any]] = []
    proc_summary: list[dict[str, Any]] = []

    available_counts = {proc: len(items) for proc, items in queue}
    for proc, picked in drawn_by_proc:
        rng.shuffle(picked)
        half = len(picked) // 2
        proc_a = picked[:half]
        proc_b = picked[half : 2 * half]
        if len(picked) % 2 == 1:
            extra = picked[-1]
            diff = len(group_a) - len(group_b)
            if diff == 0:
                if rng.random() < 0.5:
                    proc_a.append(extra)
                else:
                    proc_b.append(extra)
            elif diff > 0:
                proc_b.append(extra)
            else:
                proc_a.append(extra)

        for it in proc_a:
            it["weekend_group"] = "A"
            group_a.append(it)
        for it in proc_b:
            it["weekend_group"] = "B"
            group_b.append(it)

        proc_summary.append(
            {
                "procurement": proc,
                "available_count": available_counts[proc],
                "drawn_count": len(picked),
                "group_a_count": len(proc_a),
                "group_b_count": len(proc_b),
            }
        )

    saturday_plan = _build_day_plan(
        day="saturday",
        group_a_items=group_a,
        group_b_items=group_b,
        seed=seed,
        input_sha256=input_sha256,
        target_size=sample_size,
        rehearsal=rehearsal,
    )
    sunday_plan = _build_day_plan(
        day="sunday",
        group_a_items=group_a,
        group_b_items=group_b,
        seed=seed,
        input_sha256=input_sha256,
        target_size=sample_size,
        rehearsal=rehearsal,
    )

    summary = {
        "seed": int(seed),
        "rehearsal": bool(rehearsal),
        "input_sha256": input_sha256,
        "target_size": int(sample_size),
        "drawn_count": drawn_total,
        "group_a_count": len(group_a),
        "group_b_count": len(group_b),
        "procurements": proc_summary,
        "saturday_plan_sha256": saturday_plan["plan_sha256"],
        "sunday_plan_sha256": sunday_plan["plan_sha256"],
    }
    return {
        "saturday_plan": saturday_plan,
        "sunday_plan": sunday_plan,
        "summary": summary,
    }


def _write_json_exclusive(path: Path, data: Any) -> None:
    payload = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    try:
        with path.open("x", encoding="utf-8") as handle:
            handle.write(payload)
    except FileExistsError as exc:
        raise ValueError(f"Refusing to overwrite existing plan file: {path}") from exc


def run_weekend_draw(
    *,
    input_path: Path | str,
    output_dir: Path | str,
    seed: int,
    sample_size: int = WEEKEND_TARGET_SIZE,
    require_full: bool = False,
    rehearsal: bool = False,
) -> dict[str, Any]:
    """Load queue input JSON, draw weekend plans, and write non-existing output files."""
    in_path = Path(input_path)
    if not in_path.is_file():
        raise ValueError(f"Input JSON file does not exist: {in_path}")
    try:
        raw_data = json.loads(in_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"Invalid weekend draw input JSON file: {in_path}") from exc

    resolved_out_dir = Path(output_dir).resolve()
    validate_repo_output_privacy(resolved_out_dir, label="weekend timing draw output")

    sat_path = resolved_out_dir / SATURDAY_PLAN_FILENAME
    sun_path = resolved_out_dir / SUNDAY_PLAN_FILENAME
    summary_path = resolved_out_dir / WEEKEND_SUMMARY_FILENAME
    existing = [p.name for p in (sat_path, sun_path, summary_path) if p.exists()]
    if existing:
        raise ValueError(
            f"Refusing to overwrite existing file(s) in {resolved_out_dir}: {', '.join(existing)}"
        )

    drawn = draw_weekend_items(
        raw_data,
        seed=seed,
        sample_size=sample_size,
        require_full=require_full,
        rehearsal=rehearsal,
    )
    summary_payload = {
        **drawn["summary"],
        "input_file": in_path.name,
        "input_file_sha256": file_sha256(in_path),
        "saturday_plan_file": SATURDAY_PLAN_FILENAME,
        "sunday_plan_file": SUNDAY_PLAN_FILENAME,
    }

    resolved_out_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    try:
        _write_json_exclusive(sat_path, drawn["saturday_plan"])
        written.append(sat_path)
        _write_json_exclusive(sun_path, drawn["sunday_plan"])
        written.append(sun_path)
        _write_json_exclusive(summary_path, summary_payload)
        written.append(summary_path)
    except BaseException:
        for created in written:
            created.unlink(missing_ok=True)
        raise

    return {
        **summary_payload,
        "output_dir": str(resolved_out_dir),
        "saturday_plan_path": str(sat_path),
        "sunday_plan_path": str(sun_path),
        "summary_path": str(summary_path),
    }
