"""Reproducible stratified draw for the R3 price guess step (C33)."""

from __future__ import annotations

import json
import subprocess
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

import numpy as np

from evaluation.battery.timing_session_page import _atomic_write_json, validate_repo_output_privacy
from evaluation.benchmark import (
    compose_query_text,
    compute_geometric_mean_anchor,
    verify_split_hash,
)
from evaluation.real_data import _file_sha256

PRICE_GUESS_SEED = 263795206
PRICE_GUESS_SAMPLE_SIZE = 20
PRICE_GUESS_EXPECTED_EXCLUSION_COUNT = 7
HAMILTON_TIE_BREAK_RULE = "ascending_report_id"
DEFAULT_REPORT_PATTERN = "105588_Cotacao_*.json"
SESSION_SHEET_FILENAME = "folha-sessao.json"
SCORING_ANCHOR_FILENAME = "ancora-pontuacao.json"
MANIFEST_FILENAME = "manifesto.json"


@dataclass(frozen=True, slots=True)
class PriceGuessItem:
    item_id: str
    report_id: str
    description: str
    unit: str
    quantity: str | int | float
    chosen_prices: tuple[Decimal | float, ...]


def apportion_hamilton(
    stratum_counts: Mapping[str, int],
    total_size: int,
) -> dict[str, int]:
    """Apportion `total_size` across strata by largest remainders (Hamilton method).

    Ties in remainder are broken deterministically by ascending `report_id`.
    """
    if isinstance(total_size, bool) or not isinstance(total_size, int) or total_size < 0:
        raise ValueError(f"total_size must be a non-negative integer, got {total_size!r}")
    if not stratum_counts:
        if total_size > 0:
            raise ValueError("stratum_counts must be non-empty when total_size > 0")
        return {}

    validated_counts: dict[str, int] = {}
    for report_id, count in sorted(stratum_counts.items()):
        if isinstance(count, bool) or not isinstance(count, int) or count < 0:
            raise ValueError(
                f"Stratum {report_id!r} count must be a non-negative integer, got {count!r}"
            )
        validated_counts[str(report_id)] = count

    total_eligible = sum(validated_counts.values())
    if total_size > total_eligible:
        raise ValueError(
            f"Requested total_size ({total_size}) exceeds total eligible items ({total_eligible})"
        )
    if total_size == 0:
        return {report_id: 0 for report_id in validated_counts}

    allocations: dict[str, int] = {}
    remainders: list[tuple[int, str]] = []
    for report_id, count in validated_counts.items():
        numerator = total_size * count
        allocations[report_id] = numerator // total_eligible
        remainders.append((numerator % total_eligible, report_id))

    remaining = total_size - sum(allocations.values())
    remainders.sort(key=lambda entry: (-entry[0], entry[1]))
    for _rem, report_id in remainders[:remaining]:
        allocations[report_id] += 1

    return allocations


def draw_price_guess_items(
    items: Sequence[PriceGuessItem],
    *,
    excluded_item_ids: Iterable[str],
    sample_size: int = PRICE_GUESS_SAMPLE_SIZE,
    seed: int = PRICE_GUESS_SEED,
    expected_exclusion_count: int | None = PRICE_GUESS_EXPECTED_EXCLUSION_COUNT,
) -> dict[str, Any]:
    """Draw a reproducible stratified sample for the R3 price guess step.

    Uses ``numpy.random.default_rng(seed)`` over eligible items sorted by
    ``item_id`` inside each ``report_id`` stratum (sorted ascending), then
    shuffles the final drawn items with the same RNG so sheet order does not
    depend on input file order or leak stratum blocks.
    """
    if isinstance(seed, bool) or not isinstance(seed, int) or seed < 0:
        raise ValueError(f"seed must be a non-negative integer, got {seed!r}")
    if isinstance(sample_size, bool) or not isinstance(sample_size, int) or sample_size <= 0:
        raise ValueError(f"sample_size must be a positive integer, got {sample_size!r}")
    if not items:
        raise ValueError("Universe items must be non-empty")

    items_by_id: dict[str, PriceGuessItem] = {}
    anchors_by_id: dict[str, float] = {}
    universe_counts_by_stratum: dict[str, int] = {}

    for item in items:
        item_id = item.item_id.strip() if isinstance(item.item_id, str) else ""
        if not item_id or item_id != item.item_id:
            raise ValueError(f"Invalid item_id: {item.item_id!r}")
        if item_id in items_by_id:
            raise ValueError(f"Duplicate item_id in universe: {item_id!r}")

        report_id = item.report_id.strip() if isinstance(item.report_id, str) else ""
        if not report_id or report_id != item.report_id:
            raise ValueError(f"Missing or invalid report_id for item {item_id!r}")

        if not isinstance(item.description, str) or not item.description.strip():
            raise ValueError(f"Missing description for item {item_id!r}")
        if not isinstance(item.unit, str) or not item.unit.strip():
            raise ValueError(f"Missing unit for item {item_id!r}")
        if item.quantity is None or (isinstance(item.quantity, str) and not item.quantity.strip()):
            raise ValueError(f"Missing quantity for item {item_id!r}")

        anchors_by_id[item_id] = compute_geometric_mean_anchor(item.chosen_prices)
        items_by_id[item_id] = item
        universe_counts_by_stratum[report_id] = universe_counts_by_stratum.get(report_id, 0) + 1

    excluded_set = {str(item_id) for item_id in excluded_item_ids}
    if expected_exclusion_count is not None and len(excluded_set) != expected_exclusion_count:
        raise ValueError(
            f"Expected exactly {expected_exclusion_count} excluded items, got {len(excluded_set)}"
        )

    unknown_excluded = sorted(excluded_set - items_by_id.keys())
    if unknown_excluded:
        raise ValueError(f"Excluded item(s) not in universe: {', '.join(unknown_excluded)}")

    excluded_counts_by_stratum: dict[str, int] = {
        report_id: 0 for report_id in sorted(universe_counts_by_stratum)
    }
    for item_id in excluded_set:
        rep = items_by_id[item_id].report_id
        excluded_counts_by_stratum[rep] += 1

    eligible_by_stratum: dict[str, list[PriceGuessItem]] = {
        report_id: [] for report_id in sorted(universe_counts_by_stratum)
    }
    for item_id in sorted(items_by_id):
        if item_id not in excluded_set:
            item = items_by_id[item_id]
            eligible_by_stratum[item.report_id].append(item)

    eligible_counts_by_stratum = {
        report_id: len(stratum_items)
        for report_id, stratum_items in sorted(eligible_by_stratum.items())
    }
    allocations = apportion_hamilton(eligible_counts_by_stratum, sample_size)

    rng = np.random.default_rng(seed)
    drawn_items: list[PriceGuessItem] = []
    for report_id in sorted(allocations):
        quota = allocations[report_id]
        if quota == 0:
            continue
        stratum_pool = eligible_by_stratum[report_id]
        picked_indices = rng.choice(len(stratum_pool), size=quota, replace=False)
        for idx in picked_indices:
            drawn_items.append(stratum_pool[int(idx)])

    order_perm = rng.permutation(len(drawn_items))
    ordered_drawn = [drawn_items[int(idx)] for idx in order_perm]

    session_sheet = [
        {
            "order": order_idx,
            "description": item.description,
            "unit": item.unit,
            "quantity": item.quantity,
        }
        for order_idx, item in enumerate(ordered_drawn, start=1)
    ]
    scoring_anchor = [
        {
            "order": order_idx,
            "item_id": item.item_id,
            "report_id": item.report_id,
            "geometric_mean_anchor": anchors_by_id[item.item_id],
        }
        for order_idx, item in enumerate(ordered_drawn, start=1)
    ]

    return {
        "seed": seed,
        "sample_size": sample_size,
        "hamilton_tie_break_rule": HAMILTON_TIE_BREAK_RULE,
        "universe_count": len(items_by_id),
        "excluded_count": len(excluded_set),
        "eligible_count": len(items_by_id) - len(excluded_set),
        "universe_counts_by_stratum": {
            rep: universe_counts_by_stratum[rep] for rep in sorted(universe_counts_by_stratum)
        },
        "excluded_counts_by_stratum": excluded_counts_by_stratum,
        "eligible_counts_by_stratum": eligible_counts_by_stratum,
        "drawn_counts_by_stratum": allocations,
        "excluded_item_ids": sorted(excluded_set),
        "session_sheet": session_sheet,
        "scoring_anchor": scoring_anchor,
    }


def _load_json_file(path: Path, *, label: str) -> Any:
    if not path.is_file():
        raise ValueError(f"{label} does not exist: {path}")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"Invalid JSON in {label}: {path}") from exc


def _resolve_code_version(repo_anchor: Path) -> dict[str, Any]:
    try:
        commit_proc = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=repo_anchor,
            capture_output=True,
            text=True,
            check=False,
        )
        if commit_proc.returncode != 0:
            return {"git_commit": None, "git_dirty": None}
        commit_hash = commit_proc.stdout.strip()
        status_proc = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=repo_anchor,
            capture_output=True,
            text=True,
            check=False,
        )
        dirty = bool(status_proc.stdout.strip()) if status_proc.returncode == 0 else None
        return {"git_commit": commit_hash, "git_dirty": dirty}
    except OSError:
        return {"git_commit": None, "git_dirty": None}


def _resolve_sample_exclusions(
    *,
    sample_pairs_path: Path,
    universe_items_by_id: Mapping[str, PriceGuessItem],
    key_path: Path | None,
    expected_exclusion_count: int,
) -> set[str]:
    raw_pairs = _load_json_file(sample_pairs_path, label="Sample pairs file")
    if not isinstance(raw_pairs, list) or not raw_pairs:
        raise ValueError(f"Sample pairs file must be a non-empty JSON list: {sample_pairs_path}")

    query_by_code: dict[str, str] = {}
    for idx, entry in enumerate(raw_pairs):
        if not isinstance(entry, Mapping):
            raise ValueError(f"Sample pairs entry {idx} must be a JSON object")
        code = entry.get("item")
        query = entry.get("consulta")
        if not isinstance(code, str) or not code.strip():
            raise ValueError(f"Sample pairs entry {idx} missing non-empty 'item' code")
        if not isinstance(query, str) or not query.strip():
            raise ValueError(f"Sample pairs entry {idx} missing non-empty 'consulta'")
        prev_query = query_by_code.get(code)
        if prev_query is not None and prev_query != query:
            raise ValueError(f"Sample item code {code!r} has inconsistent 'consulta' values")
        query_by_code[code] = query

    key_code_to_id: dict[str, str] | None = None
    if key_path is not None:
        key_data = _load_json_file(key_path, label="Judgment key file")
        if not isinstance(key_data, Mapping) or not isinstance(key_data.get("pairs"), Mapping):
            raise ValueError(f"Judgment key file missing 'pairs' mapping: {key_path}")
        key_code_to_id = {}
        for pair_entry in key_data["pairs"].values():
            if not isinstance(pair_entry, Mapping):
                continue
            code = pair_entry.get("item_code")
            iid = pair_entry.get("item_id")
            if isinstance(code, str) and isinstance(iid, str):
                prev_iid = key_code_to_id.get(code)
                if prev_iid is not None and prev_iid != iid:
                    raise ValueError(
                        f"Judgment key maps item code {code!r} to multiple item_ids"
                    )
                key_code_to_id[code] = iid

    ids_by_query: dict[str, list[str]] = {}
    for item_id, item in sorted(universe_items_by_id.items()):
        ids_by_query.setdefault(item.description, []).append(item_id)

    excluded_ids: set[str] = set()
    for code, query in sorted(query_by_code.items()):
        if key_code_to_id is not None:
            if code not in key_code_to_id:
                raise ValueError(f"Sample item code {code!r} not found in judgment key")
            resolved_id = key_code_to_id[code]
            if resolved_id not in universe_items_by_id:
                raise ValueError(
                    f"Judgment key item_id {resolved_id!r} for {code!r} is not in universe"
                )
            if universe_items_by_id[resolved_id].description != query:
                raise ValueError(
                    f"Sample item code {code!r} query mismatch against judgment key item"
                )
            excluded_ids.add(resolved_id)
            continue

        matches = ids_by_query.get(query, [])
        if not matches:
            raise ValueError(
                f"Sample item code {code!r} could not be matched to any universe item"
            )
        if len(matches) > 1:
            raise ValueError(
                f"Sample item code {code!r} matched {len(matches)} universe items ambiguously"
            )
        excluded_ids.add(matches[0])

    if len(excluded_ids) != expected_exclusion_count:
        raise ValueError(
            f"Expected exactly {expected_exclusion_count} excluded items from sample pairs, "
            f"got {len(excluded_ids)}"
        )

    return excluded_ids


def run_price_guess_draw(
    *,
    eval_dir: Path | str,
    split_path: Path | str | None = None,
    ground_truth_path: Path | str | None = None,
    sample_pairs_path: Path | str | None = None,
    report_pattern: str = DEFAULT_REPORT_PATTERN,
    key_path: Path | str | None = None,
    output_dir: Path | str | None = None,
    seed: int = PRICE_GUESS_SEED,
    sample_size: int = PRICE_GUESS_SAMPLE_SIZE,
    expected_exclusion_count: int = PRICE_GUESS_EXPECTED_EXCLUSION_COUNT,
) -> dict[str, Any]:
    """Load real or synthetic evaluation inputs, draw 20 items, and write session outputs."""
    resolved_eval_dir = Path(eval_dir).resolve()
    resolved_split_path = (
        Path(split_path).resolve() if split_path else (resolved_eval_dir / "dataset_split.json")
    )
    resolved_gt_path = (
        Path(ground_truth_path).resolve()
        if ground_truth_path
        else (resolved_eval_dir / "ground_truth_resolved.json")
    )
    resolved_sample_pairs_path = (
        Path(sample_pairs_path).resolve()
        if sample_pairs_path
        else (resolved_eval_dir / "julgamento" / "pares-amostra.json")
    )
    resolved_key_path = Path(key_path).resolve() if key_path else None
    resolved_output_dir = (
        Path(output_dir).resolve() if output_dir else (resolved_eval_dir / "palpites")
    )

    validate_repo_output_privacy(resolved_output_dir, label="price guess draw output")

    split_data = _load_json_file(resolved_split_path, label="Dataset split file")
    try:
        tuning_items = [str(x) for x in split_data["tuning_items"]]
        measurement_items = [str(x) for x in split_data["measurement_items"]]
        split_hash = str(split_data["sha256_hash"])
    except (KeyError, TypeError) as exc:
        raise ValueError(f"Malformed dataset split file: {resolved_split_path}") from exc

    if not verify_split_hash(tuning_items, measurement_items, split_hash):
        raise ValueError(f"Dataset split file failed SHA-256 verification: {resolved_split_path}")

    overlap = set(tuning_items) & set(measurement_items)
    if overlap:
        raise ValueError("Dataset split tuning_items and measurement_items overlap")

    universe_ids = sorted(set(tuning_items) | set(measurement_items))
    if not universe_ids:
        raise ValueError("Dataset split universe is empty")

    gt_data = _load_json_file(resolved_gt_path, label="Ground truth file")
    resolved_items = gt_data.get("resolved_items") if isinstance(gt_data, Mapping) else None
    if not isinstance(resolved_items, Mapping) or not resolved_items:
        raise ValueError(f"Ground truth file missing 'resolved_items': {resolved_gt_path}")

    gt_strata_by_item: dict[str, set[tuple[str, int]]] = {}
    for reference in resolved_items:
        if not isinstance(reference, str):
            raise ValueError("Ground truth contains non-string reference key")
        report_id, separator, suffix = reference.rpartition("_it")
        if not separator or "_p" not in suffix or not report_id.strip():
            raise ValueError(f"Malformed ground truth reference key: {reference!r}")
        item_num_str = suffix.split("_p", 1)[0]
        try:
            item_number = int(item_num_str)
        except ValueError as exc:
            raise ValueError(f"Malformed item number in ground truth key: {reference!r}") from exc
        item_id = f"{report_id}_{item_number}"
        gt_strata_by_item.setdefault(item_id, set()).add((report_id, item_number))

    missing_gt = [iid for iid in universe_ids if iid not in gt_strata_by_item]
    if missing_gt:
        raise ValueError(
            f"{len(missing_gt)} universe item(s) missing stratum in ground truth: "
            f"{missing_gt[0]!r}"
        )

    item_stratum_coord: dict[str, tuple[str, int]] = {}
    for iid in universe_ids:
        coords = gt_strata_by_item[iid]
        if len(coords) != 1:
            raise ValueError(f"Ambiguous stratum in ground truth for item {iid!r}")
        item_stratum_coord[iid] = next(iter(coords))

    report_files = sorted(
        path for path in resolved_eval_dir.glob(report_pattern) if path.is_file()
    )
    if not report_files:
        raise ValueError(
            f"No quotation report files matched pattern {report_pattern!r} in {resolved_eval_dir}"
        )

    reports_by_id: dict[str, dict[int, Mapping[str, Any]]] = {}
    report_meta: list[dict[str, str]] = []
    for report_file in report_files:
        report_data = _load_json_file(report_file, label="Quotation report")
        if not isinstance(report_data, Mapping):
            raise ValueError(f"Quotation report must be a JSON object: {report_file}")
        rep_id = str(report_data.get("report_id") or report_file.stem).strip()
        if not rep_id:
            raise ValueError(f"Quotation report missing 'report_id': {report_file}")
        if rep_id in reports_by_id:
            raise ValueError(f"Duplicate quotation report_id {rep_id!r}")
        raw_items = report_data.get("items")
        if not isinstance(raw_items, list):
            raise ValueError(f"Quotation report missing 'items' list: {report_file}")

        by_num: dict[int, Mapping[str, Any]] = {}
        for raw_it in raw_items:
            if not isinstance(raw_it, Mapping):
                raise ValueError(f"Invalid item object in report {report_file.name}")
            try:
                num = int(raw_it["item_number"])
            except (KeyError, TypeError, ValueError) as exc:
                raise ValueError(f"Invalid item_number in report {report_file.name}") from exc
            if num in by_num:
                raise ValueError(f"Duplicate item_number {num} in report {rep_id!r}")
            by_num[num] = raw_it

        reports_by_id[rep_id] = by_num
        report_meta.append(
            {
                "report_id": rep_id,
                "file": report_file.name,
                "sha256": _file_sha256(report_file),
            }
        )
    report_meta.sort(key=lambda entry: entry["report_id"])

    universe_items: list[PriceGuessItem] = []
    universe_items_by_id: dict[str, PriceGuessItem] = {}
    for iid in universe_ids:
        rep_id, item_num = item_stratum_coord[iid]
        if rep_id not in reports_by_id:
            raise ValueError(
                f"Ground truth stratum {rep_id!r} for item {iid!r} is missing from report files"
            )
        raw_it = reports_by_id[rep_id].get(item_num)
        if raw_it is None:
            raise ValueError(f"Item {iid!r} missing from quotation report {rep_id!r}")

        query_desc = compose_query_text(raw_it.get("short_description"), raw_it.get("description"))
        unit = str(raw_it.get("unit") or "").strip()
        quantity = raw_it.get("quantity")
        raw_chosen = raw_it.get("chosen_prices") or []
        chosen_prices: list[Decimal] = []
        for cp in raw_chosen:
            if not isinstance(cp, Mapping) or cp.get("unit_price") is None:
                continue
            try:
                val = Decimal(str(cp["unit_price"]))
            except InvalidOperation as exc:
                raise ValueError(
                    f"Invalid unit_price in report {rep_id!r} item {item_num}"
                ) from exc
            if val > 0:
                chosen_prices.append(val)

        guess_item = PriceGuessItem(
            item_id=iid,
            report_id=rep_id,
            description=query_desc,
            unit=unit,
            quantity=quantity,
            chosen_prices=tuple(chosen_prices),
        )
        universe_items.append(guess_item)
        universe_items_by_id[iid] = guess_item

    excluded_ids = _resolve_sample_exclusions(
        sample_pairs_path=resolved_sample_pairs_path,
        universe_items_by_id=universe_items_by_id,
        key_path=resolved_key_path,
        expected_exclusion_count=expected_exclusion_count,
    )

    draw_result = draw_price_guess_items(
        universe_items,
        excluded_item_ids=excluded_ids,
        sample_size=sample_size,
        seed=seed,
        expected_exclusion_count=expected_exclusion_count,
    )

    resolved_output_dir.mkdir(parents=True, exist_ok=True)
    sheet_path = resolved_output_dir / SESSION_SHEET_FILENAME
    anchor_path = resolved_output_dir / SCORING_ANCHOR_FILENAME
    manifest_path = resolved_output_dir / MANIFEST_FILENAME

    _atomic_write_json(sheet_path, draw_result["session_sheet"])
    _atomic_write_json(anchor_path, draw_result["scoring_anchor"])

    sheet_sha256 = _file_sha256(sheet_path)
    anchor_sha256 = _file_sha256(anchor_path)

    input_files_manifest: dict[str, Any] = {
        "dataset_split": {
            "file": resolved_split_path.name,
            "sha256": _file_sha256(resolved_split_path),
            "split_hash": split_hash,
        },
        "ground_truth_resolved": {
            "file": resolved_gt_path.name,
            "sha256": _file_sha256(resolved_gt_path),
        },
        "sample_pairs": {
            "file": resolved_sample_pairs_path.name,
            "sha256": _file_sha256(resolved_sample_pairs_path),
        },
        "quotation_reports": report_meta,
    }
    if resolved_key_path is not None:
        input_files_manifest["key"] = {
            "file": resolved_key_path.name,
            "sha256": _file_sha256(resolved_key_path),
        }

    manifest = {
        "seed": draw_result["seed"],
        "rng": "numpy.random.default_rng",
        "sample_size": draw_result["sample_size"],
        "expected_exclusion_count": expected_exclusion_count,
        "hamilton_tie_break_rule": draw_result["hamilton_tie_break_rule"],
        "universe_count": draw_result["universe_count"],
        "excluded_count": draw_result["excluded_count"],
        "eligible_count": draw_result["eligible_count"],
        "universe_counts_by_stratum": draw_result["universe_counts_by_stratum"],
        "excluded_counts_by_stratum": draw_result["excluded_counts_by_stratum"],
        "eligible_counts_by_stratum": draw_result["eligible_counts_by_stratum"],
        "drawn_counts_by_stratum": draw_result["drawn_counts_by_stratum"],
        "excluded_item_ids": draw_result["excluded_item_ids"],
        "input_files": input_files_manifest,
        "output_files": {
            "session_sheet": {
                "file": sheet_path.name,
                "sha256": sheet_sha256,
            },
            "scoring_anchor": {
                "file": anchor_path.name,
                "sha256": anchor_sha256,
            },
        },
        "code_version": _resolve_code_version(Path(__file__).resolve().parent),
    }
    _atomic_write_json(manifest_path, manifest)

    return {
        "output_dir": str(resolved_output_dir),
        "session_sheet_path": str(sheet_path),
        "scoring_anchor_path": str(anchor_path),
        "manifest_path": str(manifest_path),
        "session_sheet_sha256": sheet_sha256,
        "scoring_anchor_sha256": anchor_sha256,
        "manifest_sha256": _file_sha256(manifest_path),
        "seed": draw_result["seed"],
        "universe_count": draw_result["universe_count"],
        "excluded_count": draw_result["excluded_count"],
        "eligible_count": draw_result["eligible_count"],
        "drawn_counts_by_stratum": draw_result["drawn_counts_by_stratum"],
    }
