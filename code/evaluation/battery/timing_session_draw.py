"""Reproducible stratified draw for the R3 timing session (C42 / C34)."""

from __future__ import annotations

import json
import os
import tempfile
import uuid
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from evaluation.battery.draw_common import (
    DEFAULT_REPORT_PATTERN,
    HAMILTON_TIE_BREAK_RULE,
    MANIFEST_FILENAME,
    apportion_hamilton,
    build_draw_manifest,
    load_and_verify_split,
    load_json_file,
    load_quotation_reports,
    ordinal_label,
    parse_item_stratum_id,
    resolve_sample_exclusions,
)
from evaluation.battery.timing_session_page import validate_repo_output_privacy
from evaluation.benchmark import compose_query_text
from evaluation.files import file_sha256

TIMING_SESSION_DRAW_SEED = 999521271
TIMING_SESSION_SAMPLE_SIZE = 40
TIMING_SESSION_EXPECTED_JUDGED_COUNT = 7
TIMING_SESSION_EXPECTED_PRICE_GUESS_COUNT = 11
TIMING_SESSION_EXPECTED_ELIGIBLE_COUNT = 121
ITEMS_FILENAME = "itens.json"
REGISTRATION_FILENAME = "cadastro.json"


@dataclass(frozen=True, slots=True)
class TimingSessionCandidateItem:
    item_id: str
    report_id: str
    item_number: int
    short_description: str
    description: str
    quantity: str | int | float
    unit: str
    query_text: str


def _coerce_candidate(
    raw: TimingSessionCandidateItem | Mapping[str, Any],
    *,
    pos: int | None = None,
) -> TimingSessionCandidateItem:
    pos_label = f"{ordinal_label(pos)} candidate item" if pos is not None else "candidate item"
    if isinstance(raw, TimingSessionCandidateItem):
        return raw
    if not isinstance(raw, Mapping):
        raise ValueError(
            f"{pos_label.capitalize()} must be a mapping or TimingSessionCandidateItem"
        )

    item_id = raw.get("item_id")
    report_id = raw.get("report_id")
    item_number = raw.get("item_number")
    short_desc = "" if raw.get("short_description") is None else raw.get("short_description")
    desc = raw.get("description")
    quantity = raw.get("quantity")
    raw_u = raw.get("unit")

    if not isinstance(short_desc, str):
        raise ValueError(f"Invalid short_description at {pos_label}")
    if not isinstance(desc, str):
        raise ValueError(f"Missing description at {pos_label}")
    query_text = raw.get("query_text")
    if query_text is None:
        query_text = compose_query_text(short_desc, desc)

    return TimingSessionCandidateItem(
        item_id=str(item_id) if isinstance(item_id, str) else "",
        report_id=str(report_id) if isinstance(report_id, str) else "",
        item_number=item_number if not isinstance(item_number, bool) else -1,  # type: ignore[arg-type]
        short_description=short_desc,
        description=desc,
        quantity=quantity,  # type: ignore[arg-type]
        unit=raw_u if isinstance(raw_u, str) else "",
        query_text=str(query_text) if isinstance(query_text, str) else "",
    )


def draw_timing_session_items(
    items: Sequence[TimingSessionCandidateItem | Mapping[str, Any]],
    *,
    judged_item_ids: Iterable[str],
    price_guess_item_ids: Iterable[str],
    sample_size: int = TIMING_SESSION_SAMPLE_SIZE,
    seed: int = TIMING_SESSION_DRAW_SEED,
    expected_judged_count: int | None = TIMING_SESSION_EXPECTED_JUDGED_COUNT,
    expected_price_guess_count: int | None = TIMING_SESSION_EXPECTED_PRICE_GUESS_COUNT,
    expected_eligible_count: int | None = TIMING_SESSION_EXPECTED_ELIGIBLE_COUNT,
) -> dict[str, Any]:
    """Draw a reproducible stratified sample for the R3 timing session."""
    if isinstance(seed, bool) or not isinstance(seed, int) or seed < 0:
        raise ValueError(f"seed must be a non-negative integer, got {seed!r}")
    if isinstance(sample_size, bool) or not isinstance(sample_size, int) or sample_size <= 0:
        raise ValueError(f"sample_size must be a positive integer, got {sample_size!r}")
    if not items:
        raise ValueError("Universe items must be non-empty")

    items_by_id: dict[str, TimingSessionCandidateItem] = {}
    universe_counts_by_stratum: dict[str, int] = {}

    for pos, raw_entry in enumerate(items, start=1):
        pos_label = f"{ordinal_label(pos)} candidate item"
        item = _coerce_candidate(raw_entry, pos=pos)
        item_id = item.item_id.strip() if isinstance(item.item_id, str) else ""
        if not item_id or item_id != item.item_id:
            raise ValueError(f"Invalid item_id at {pos_label}")
        if item_id in items_by_id:
            raise ValueError(f"Duplicate item_id in universe at {pos_label}")

        report_id = item.report_id.strip() if isinstance(item.report_id, str) else ""
        if not report_id or report_id != item.report_id:
            raise ValueError(f"Missing or invalid report_id at {pos_label}")

        if isinstance(item.item_number, bool) or not isinstance(item.item_number, int):
            raise ValueError(f"Invalid item_number at {pos_label}")

        if not isinstance(item.query_text, str) or not item.query_text.strip():
            raise ValueError(f"Missing description at {pos_label}")
        # Presence check only: preserve verbatim report unit without calling strip().
        if not isinstance(item.unit, str) or not item.unit or item.unit.isspace():
            raise ValueError(f"Missing unit at {pos_label}")
        if (
            item.quantity is None
            or isinstance(item.quantity, bool)
            or (isinstance(item.quantity, str) and not item.quantity.strip())
        ):
            raise ValueError(f"Missing quantity at {pos_label}")

        items_by_id[item_id] = item
        universe_counts_by_stratum[report_id] = universe_counts_by_stratum.get(report_id, 0) + 1

    judged_in_universe = {str(iid) for iid in judged_item_ids} & items_by_id.keys()
    if expected_judged_count is not None and len(judged_in_universe) != expected_judged_count:
        raise ValueError(
            f"Expected exactly {expected_judged_count} judged exclusion(s) in measurement "
            f"partition, got {len(judged_in_universe)}"
        )

    price_guess_in_universe = {str(iid) for iid in price_guess_item_ids} & items_by_id.keys()
    if (
        expected_price_guess_count is not None
        and len(price_guess_in_universe) != expected_price_guess_count
    ):
        raise ValueError(
            f"Expected exactly {expected_price_guess_count} price guess exclusion(s) in "
            f"measurement partition, got {len(price_guess_in_universe)}"
        )

    excluded_set = judged_in_universe | price_guess_in_universe
    eligible_count = len(items_by_id) - len(excluded_set)
    if expected_eligible_count is not None and eligible_count != expected_eligible_count:
        raise ValueError(
            f"Expected exactly {expected_eligible_count} eligible item(s), got {eligible_count}"
        )

    sorted_strata = sorted(universe_counts_by_stratum)
    excluded_judged_by_stratum = {rep: 0 for rep in sorted_strata}
    for iid in judged_in_universe:
        excluded_judged_by_stratum[items_by_id[iid].report_id] += 1

    excluded_pg_by_stratum = {rep: 0 for rep in sorted_strata}
    for iid in price_guess_in_universe:
        excluded_pg_by_stratum[items_by_id[iid].report_id] += 1

    excluded_by_stratum = {rep: 0 for rep in sorted_strata}
    for iid in excluded_set:
        excluded_by_stratum[items_by_id[iid].report_id] += 1

    eligible_by_stratum: dict[str, list[TimingSessionCandidateItem]] = {
        rep: [] for rep in sorted_strata
    }
    for iid in sorted(items_by_id):
        if iid not in excluded_set:
            candidate = items_by_id[iid]
            eligible_by_stratum[candidate.report_id].append(candidate)

    eligible_counts_by_stratum = {
        rep: len(eligible_by_stratum[rep]) for rep in sorted(eligible_by_stratum)
    }
    allocations = apportion_hamilton(eligible_counts_by_stratum, sample_size)

    single_item_positions = [
        ordinal_label(pos)
        for pos, rep in enumerate(sorted(allocations), start=1)
        if allocations[rep] == 1
    ]
    if single_item_positions:
        raise ValueError(
            "Refusing allocation yielding 1 item for stratum position(s) "
            "(timing session requires at least 2 items per procurement): "
            + ", ".join(single_item_positions)
        )

    rng = np.random.default_rng(seed)
    rng_bit_generator = type(rng.bit_generator).__name__
    rng_calls: list[dict[str, Any]] = []
    drawn_items: list[TimingSessionCandidateItem] = []

    for report_id in sorted(allocations):
        quota = allocations[report_id]
        if quota == 0:
            continue
        stratum_pool = eligible_by_stratum[report_id]
        picked_indices = rng.choice(len(stratum_pool), size=quota, replace=False)
        rng_calls.append(
            {
                "step": "stratum_choice",
                "report_id": report_id,
                "method": "choice",
                "population_size": len(stratum_pool),
                "size": quota,
                "replace": False,
            }
        )
        for idx in picked_indices:
            drawn_items.append(stratum_pool[int(idx)])

    active_reports = [rep for rep in sorted(allocations) if allocations[rep] > 0]
    report_to_label = {rep: f"Processo {idx}" for idx, rep in enumerate(active_reports, start=1)}
    label_to_report_id = {label: rep for rep, label in report_to_label.items()}
    drawn_counts_by_label = {
        label: allocations[rep] for label, rep in sorted(label_to_report_id.items())
    }

    ordered_drawn = sorted(drawn_items, key=lambda it: (it.report_id, it.item_number, it.item_id))

    proc_item_positions: dict[str, int] = {}
    timing_items: list[dict[str, Any]] = []
    for it in ordered_drawn:
        proc_label = report_to_label[it.report_id]
        proc_item_positions[proc_label] = proc_item_positions.get(proc_label, 0) + 1
        timing_items.append(
            {
                "procurement": proc_label,
                "item": str(proc_item_positions[proc_label]),
                "description": it.query_text,
                "unit": it.unit,
                "quantity": it.quantity,
            }
        )
    registration_items = [
        {
            "procurement": report_to_label[it.report_id],
            "item": it.item_number,
            "short_description": it.short_description,
            "description": it.description,
            "quantity": it.quantity,
            "unit": it.unit,
        }
        for it in ordered_drawn
    ]

    return {
        "seed": seed,
        "rng_bit_generator": rng_bit_generator,
        "rng_calls": rng_calls,
        "sample_size": sample_size,
        "hamilton_tie_break_rule": HAMILTON_TIE_BREAK_RULE,
        "universe_count": len(items_by_id),
        "excluded_judged_count": len(judged_in_universe),
        "excluded_price_guess_count": len(price_guess_in_universe),
        "excluded_count": len(excluded_set),
        "eligible_count": eligible_count,
        "universe_counts_by_stratum": {
            rep: universe_counts_by_stratum[rep] for rep in sorted_strata
        },
        "excluded_judged_counts_by_stratum": excluded_judged_by_stratum,
        "excluded_price_guess_counts_by_stratum": excluded_pg_by_stratum,
        "excluded_counts_by_stratum": excluded_by_stratum,
        "eligible_counts_by_stratum": eligible_counts_by_stratum,
        "drawn_counts_by_stratum": allocations,
        "drawn_counts_by_label": drawn_counts_by_label,
        "label_to_report_id": label_to_report_id,
        "excluded_judged_item_ids": sorted(judged_in_universe),
        "excluded_price_guess_item_ids": sorted(price_guess_in_universe),
        "excluded_item_ids": sorted(excluded_set),
        "drawn_item_ids": [it.item_id for it in ordered_drawn],
        "timing_items": timing_items,
        "registration_items": registration_items,
    }


def _restore_previous_outputs(committed: Sequence[tuple[Path, Path | None]]) -> None:
    """Undo a partial commit: drop each new file and move its previous version back, if any."""
    for target, aside in reversed(committed):
        target.unlink(missing_ok=True)
        if aside is not None:
            os.replace(aside, target)


def _load_price_guess_exclusions(
    *,
    anchor_path: Path,
    valid_split_ids: set[str],
) -> set[str]:
    raw_anchor = load_json_file(anchor_path, label="Price guess anchor file")
    if not isinstance(raw_anchor, list) or not raw_anchor:
        raise ValueError("Price guess anchor file must be a non-empty JSON list")

    pg_ids: set[str] = set()
    for pos, entry in enumerate(raw_anchor, start=1):
        entry_label = f"{ordinal_label(pos)} price guess anchor entry"
        if not isinstance(entry, Mapping):
            raise ValueError(f"{entry_label} must be a JSON object")
        iid = entry.get("item_id")
        if not isinstance(iid, str) or not iid.strip() or iid != iid.strip():
            raise ValueError(f"{entry_label} missing valid 'item_id'")
        if iid in pg_ids:
            raise ValueError(f"Duplicate item_id at {entry_label}")
        if iid not in valid_split_ids:
            raise ValueError(f"{entry_label} item_id is outside dataset split")
        pg_ids.add(iid)
    return pg_ids


def run_timing_session_draw(
    *,
    eval_dir: Path | str,
    split_path: Path | str | None = None,
    sample_pairs_path: Path | str | None = None,
    price_guess_anchor_path: Path | str | None = None,
    report_pattern: str = DEFAULT_REPORT_PATTERN,
    output_dir: Path | str | None = None,
    seed: int = TIMING_SESSION_DRAW_SEED,
    sample_size: int = TIMING_SESSION_SAMPLE_SIZE,
    expected_judged_count: int = TIMING_SESSION_EXPECTED_JUDGED_COUNT,
    expected_price_guess_count: int = TIMING_SESSION_EXPECTED_PRICE_GUESS_COUNT,
    expected_eligible_count: int = TIMING_SESSION_EXPECTED_ELIGIBLE_COUNT,
    force: bool = False,
) -> dict[str, Any]:
    """Load evaluation inputs, draw stratified R3 timing items, and write artifacts."""
    resolved_eval_dir = Path(eval_dir).resolve()
    resolved_split_path = (
        Path(split_path).resolve() if split_path else (resolved_eval_dir / "dataset_split.json")
    )
    resolved_sample_pairs_path = (
        Path(sample_pairs_path).resolve()
        if sample_pairs_path
        else (resolved_eval_dir / "julgamento" / "pares-amostra.json")
    )
    resolved_anchor_path = (
        Path(price_guess_anchor_path).resolve()
        if price_guess_anchor_path
        else (resolved_eval_dir / "palpites" / "ancora-pontuacao.json")
    )
    resolved_output_dir = (
        Path(output_dir).resolve() if output_dir else (resolved_eval_dir / "sessao-tempo")
    )

    validate_repo_output_privacy(resolved_output_dir, label="timing session draw output")

    items_path = resolved_output_dir / ITEMS_FILENAME
    registration_path = resolved_output_dir / REGISTRATION_FILENAME
    manifest_path = resolved_output_dir / MANIFEST_FILENAME
    if not force:
        existing = [p.name for p in (items_path, registration_path, manifest_path) if p.exists()]
        if existing:
            raise ValueError(
                f"Refusing to overwrite existing output file(s) in {resolved_output_dir}: "
                f"{', '.join(existing)}. Pass --force to overwrite."
            )

    split_info = load_and_verify_split(resolved_split_path)
    measurement_ids = sorted(set(split_info.measurement_items))
    if not measurement_ids:
        raise ValueError("Dataset split measurement_items is empty")
    all_split_ids = sorted(set(split_info.tuning_items) | set(measurement_ids))
    all_split_set = set(all_split_ids)

    reports_by_id, report_meta = load_quotation_reports(
        resolved_eval_dir,
        report_pattern=report_pattern,
    )
    report_pos_by_id = {rep_id: pos for pos, rep_id in enumerate(sorted(reports_by_id), start=1)}

    split_queries_by_id: dict[str, str] = {}
    measurement_candidates: list[TimingSessionCandidateItem] = []
    measurement_set = set(measurement_ids)

    for split_pos, iid in enumerate(all_split_ids, start=1):
        try:
            rep_id, item_num = parse_item_stratum_id(iid)
        except ValueError as exc:
            raise ValueError(
                f"Malformed item identifier at {ordinal_label(split_pos)} split item"
            ) from exc
        if rep_id not in reports_by_id:
            raise ValueError(
                f"Missing quotation report stratum for {ordinal_label(split_pos)} split item"
            )
        rep_pos_label = f"{ordinal_label(report_pos_by_id[rep_id])} quotation report"
        item_pos_num = item_num if item_num >= 1 else split_pos
        item_pos_label = f"{ordinal_label(item_pos_num)} item"

        raw_it = reports_by_id[rep_id].get(item_num)
        if raw_it is None:
            raise ValueError(f"{item_pos_label} missing from {rep_pos_label}")

        raw_short = raw_it.get("short_description")
        short_desc = "" if raw_short is None else raw_short
        if not isinstance(short_desc, str):
            raise ValueError(f"Invalid short_description at {item_pos_label} of {rep_pos_label}")
        raw_desc = raw_it.get("description")
        if not isinstance(raw_desc, str):
            raise ValueError(f"Missing description at {item_pos_label} of {rep_pos_label}")
        query_desc = compose_query_text(short_desc, raw_desc)
        split_queries_by_id[iid] = query_desc

        if iid in measurement_set:
            raw_u = raw_it.get("unit")
            measurement_candidates.append(
                TimingSessionCandidateItem(
                    item_id=iid,
                    report_id=rep_id,
                    item_number=item_num,
                    short_description=short_desc,
                    description=raw_desc,
                    quantity=raw_it.get("quantity"),  # type: ignore[arg-type]
                    unit=raw_u if isinstance(raw_u, str) else "",
                    query_text=query_desc,
                )
            )

    judged_ids = resolve_sample_exclusions(
        sample_pairs_path=resolved_sample_pairs_path,
        item_queries_by_id=split_queries_by_id,
    )
    price_guess_ids = _load_price_guess_exclusions(
        anchor_path=resolved_anchor_path,
        valid_split_ids=all_split_set,
    )

    draw_result = draw_timing_session_items(
        measurement_candidates,
        judged_item_ids=judged_ids,
        price_guess_item_ids=price_guess_ids,
        sample_size=sample_size,
        seed=seed,
        expected_judged_count=expected_judged_count,
        expected_price_guess_count=expected_price_guess_count,
        expected_eligible_count=expected_eligible_count,
    )

    input_files_manifest: dict[str, Any] = {
        "dataset_split": {
            "file": split_info.file_name,
            "sha256": split_info.file_sha256,
            "split_hash": split_info.split_hash,
        },
        "sample_pairs": {
            "file": resolved_sample_pairs_path.name,
            "sha256": file_sha256(resolved_sample_pairs_path),
        },
        "price_guess_anchor": {
            "file": resolved_anchor_path.name,
            "sha256": file_sha256(resolved_anchor_path),
        },
        "quotation_reports": report_meta,
    }

    resolved_output_dir.mkdir(parents=True, exist_ok=True)
    staged_tmps: list[Path] = []
    asides: list[Path] = []
    committed: list[tuple[Path, Path | None]] = []

    def _stage_json(target: Path, data: Any) -> Path:
        fd, raw_tmp = tempfile.mkstemp(
            dir=resolved_output_dir,
            prefix=f".{target.name}.",
            suffix=".tmp",
        )
        os.close(fd)
        tmp_path = Path(raw_tmp)
        staged_tmps.append(tmp_path)
        tmp_path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return tmp_path

    try:
        tmp_items = _stage_json(items_path, draw_result["timing_items"])
        tmp_registration = _stage_json(registration_path, draw_result["registration_items"])

        items_sha256 = file_sha256(tmp_items)
        registration_sha256 = file_sha256(tmp_registration)

        manifest = build_draw_manifest(
            seed=draw_result["seed"],
            rng_bit_generator=draw_result["rng_bit_generator"],
            rng_calls=draw_result["rng_calls"],
            sample_size=draw_result["sample_size"],
            hamilton_tie_break_rule=draw_result["hamilton_tie_break_rule"],
            universe_count=draw_result["universe_count"],
            excluded_count=draw_result["excluded_count"],
            eligible_count=draw_result["eligible_count"],
            universe_counts_by_stratum=draw_result["universe_counts_by_stratum"],
            excluded_counts_by_stratum=draw_result["excluded_counts_by_stratum"],
            eligible_counts_by_stratum=draw_result["eligible_counts_by_stratum"],
            drawn_counts_by_stratum=draw_result["drawn_counts_by_stratum"],
            excluded_item_ids=draw_result["excluded_item_ids"],
            config_fields={
                "universe_split": "measurement_items",
                "expected_judged_exclusion_count": expected_judged_count,
                "expected_price_guess_exclusion_count": expected_price_guess_count,
                "expected_eligible_count": expected_eligible_count,
            },
            extra_fields={
                "excluded_judged_count": draw_result["excluded_judged_count"],
                "excluded_price_guess_count": draw_result["excluded_price_guess_count"],
                "excluded_judged_counts_by_stratum": draw_result[
                    "excluded_judged_counts_by_stratum"
                ],
                "excluded_price_guess_counts_by_stratum": draw_result[
                    "excluded_price_guess_counts_by_stratum"
                ],
                "excluded_judged_item_ids": draw_result["excluded_judged_item_ids"],
                "excluded_price_guess_item_ids": draw_result["excluded_price_guess_item_ids"],
                "label_to_report_id": draw_result["label_to_report_id"],
                "drawn_item_ids": draw_result["drawn_item_ids"],
            },
            input_files=input_files_manifest,
            output_files={
                "items": {
                    "file": items_path.name,
                    "sha256": items_sha256,
                },
                "registration": {
                    "file": registration_path.name,
                    "sha256": registration_sha256,
                },
            },
            repo_anchor=Path(__file__).resolve().parent,
        )
        tmp_manifest = _stage_json(manifest_path, manifest)

        succeeded = False
        try:
            for target, staged in (
                (items_path, tmp_items),
                (registration_path, tmp_registration),
                (manifest_path, tmp_manifest),
            ):
                aside: Path | None = None
                if target.exists():
                    aside = target.with_name(f".{target.name}.{uuid.uuid4().hex}.old")
                    os.replace(target, aside)
                    asides.append(aside)
                committed.append((target, aside))
                os.replace(staged, target)
            succeeded = True
        except BaseException:
            _restore_previous_outputs(committed)
            raise
        finally:
            if succeeded:
                for aside_path in asides:
                    aside_path.unlink(missing_ok=True)
    finally:
        for tmp_path in staged_tmps:
            tmp_path.unlink(missing_ok=True)

    return {
        "output_dir": str(resolved_output_dir),
        "items_path": str(items_path),
        "registration_path": str(registration_path),
        "manifest_path": str(manifest_path),
        "items_sha256": items_sha256,
        "registration_sha256": registration_sha256,
        "manifest_sha256": file_sha256(manifest_path),
        "seed": draw_result["seed"],
        "universe_count": draw_result["universe_count"],
        "excluded_judged_count": draw_result["excluded_judged_count"],
        "excluded_price_guess_count": draw_result["excluded_price_guess_count"],
        "excluded_count": draw_result["excluded_count"],
        "eligible_count": draw_result["eligible_count"],
        "drawn_counts_by_label": draw_result["drawn_counts_by_label"],
    }
