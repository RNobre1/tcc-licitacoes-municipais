"""Shared real-dataset verification and loading for benchmark commands."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

from django.db.models import Q

from evaluation.benchmark import (
    check_thresholds_note_guard,
    compose_query_text,
    select_finalist,
    verify_split_hash,
)
from evaluation.parser import parse_date_br
from ingestion.models import PublicItem


@dataclass(frozen=True)
class RealBenchmarkDataset:
    split_name: str
    split_hash: str
    tuning_items: tuple[str, ...]
    measurement_items: tuple[str, ...]
    active_item_ids: set[str]
    finalist: str | None
    benchmark_items: list[dict[str, Any]]
    all_query_items: list[dict[str, Any]]


def resolve_measurement_finalist(
    *,
    eval_dir: Path,
    tuning_output: str | None,
    split_hash: str,
    cli_finalist: str | None,
    expected_synthetic: bool,
    expected_items_count: int,
    thresholds_note: Path,
    default_tuning_filename: str = "benchmark_tuning_results.json",
    thresholds_guard_fn: Callable[..., str] = check_thresholds_note_guard,
) -> str:
    """Validate and return pinned finalist from tuning output inside eval_dir."""
    resolved_eval_dir = eval_dir.resolve()
    tuning_file = (
        Path(tuning_output).resolve()
        if tuning_output
        else (resolved_eval_dir / default_tuning_filename).resolve()
    )
    try:
        tuning_file.relative_to(resolved_eval_dir)
    except ValueError:
        raise ValueError(
            f"Tuning output file must reside strictly inside eval directory "
            f"{eval_dir}: {tuning_file}"
        ) from None

    if not tuning_file.is_file():
        raise ValueError(
            f"Measurement requires tuning output file ({default_tuning_filename}); "
            f"missing at {tuning_file}."
        )
    try:
        tuning_bytes = tuning_file.read_bytes()
    except OSError as exc:
        raise ValueError(f"Tuning output file is invalid: {tuning_file}") from exc

    actual_tuning_sha256 = hashlib.sha256(tuning_bytes).hexdigest()
    thresholds_guard_fn(
        thresholds_note,
        split_hash=split_hash,
        tuning_output_hash=actual_tuning_sha256,
    )

    try:
        tuning_data = json.loads(tuning_bytes.decode("utf-8"))
    except (TypeError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"Tuning output file is invalid: {tuning_file}") from exc

    if not isinstance(tuning_data, dict):
        raise ValueError(f"Tuning output file must be a JSON object: {tuning_file}")

    if tuning_data.get("split") != "tuning":
        raise ValueError(
            f"Tuning output file must come from a tuning run (split='tuning'): {tuning_file}"
        )

    tuning_split_hash = tuning_data.get("split_hash")
    if not tuning_split_hash or tuning_split_hash != split_hash:
        raise ValueError("Tuning output split_hash does not match the frozen dataset split hash.")

    if tuning_data.get("synthetic") is not expected_synthetic:
        raise ValueError(
            f"Tuning output synthetic flag ({tuning_data.get('synthetic')!r}) does not match "
            f"expected mode ({expected_synthetic!r})."
        )

    items_count = tuning_data.get("items_count")
    if (
        isinstance(items_count, bool)
        or not isinstance(items_count, int)
        or items_count != expected_items_count
    ):
        raise ValueError(
            f"Tuning output items_count ({items_count!r}) does not match tuning split size "
            f"({expected_items_count})."
        )

    methods_payload = tuning_data.get("methods")
    if not isinstance(methods_payload, dict) or not methods_payload:
        raise ValueError(f"Tuning output is missing 'methods' metrics: {tuning_file}")

    reconstructed_metrics: dict[str, dict[str, float]] = {}
    for method_name, method_entry in methods_payload.items():
        if not isinstance(method_entry, dict):
            raise ValueError(f"Invalid method entry '{method_name}' in tuning output.")
        metrics = method_entry.get("metrics")
        if not isinstance(metrics, dict):
            raise ValueError(f"Missing metrics for method '{method_name}' in tuning output.")
        recall_10 = metrics.get("recall_at_10")
        mrr_20 = metrics.get("mrr_at_20")
        if (
            isinstance(recall_10, bool)
            or not isinstance(recall_10, (int, float))
            or isinstance(mrr_20, bool)
            or not isinstance(mrr_20, (int, float))
        ):
            raise ValueError(
                f"Tuning metrics for '{method_name}' must include numeric "
                "recall_at_10 and mrr_at_20."
            )
        reconstructed_metrics[str(method_name)] = {
            "recall_at_10": float(recall_10),
            "mrr_at_20": float(mrr_20),
        }

    tuning_finalist = tuning_data.get("finalist")
    if (
        not isinstance(tuning_finalist, str)
        or not tuning_finalist.strip()
        or tuning_finalist == "bm25"
        or tuning_finalist not in reconstructed_metrics
    ):
        raise ValueError(
            f"Tuning output does not contain a valid finalist candidate: {tuning_file}"
        )

    expected_finalist = select_finalist(reconstructed_metrics, baseline_name="bm25")
    if tuning_finalist != expected_finalist:
        raise ValueError(
            f"Tuning output finalist '{tuning_finalist}' does not match recomputed finalist "
            f"'{expected_finalist}' from tuning metrics."
        )

    if cli_finalist is not None and cli_finalist != tuning_finalist:
        raise ValueError(
            f"Requested --finalist '{cli_finalist}' does not match pinned tuning finalist "
            f"'{tuning_finalist}'."
        )

    return tuning_finalist


def load_real_benchmark_items(
    *,
    split_name: str,
    eval_dir: Path,
    thresholds_note: str | None,
    finalist: str | None,
    tuning_output: str | None,
    report_pattern: str | None,
    allow_real_data: bool,
    base_dir: Path,
    default_tuning_filename: str = "benchmark_tuning_results.json",
    thresholds_guard_fn: Callable[..., str] = check_thresholds_note_guard,
    collect_all_queries: bool = False,
) -> RealBenchmarkDataset:
    """Verify guards/split/ground-truth and load active real benchmark items from DB + reports."""
    if not allow_real_data:
        raise ValueError("Real benchmark execution requires explicit --allow-real-data approval.")
    if split_name not in ("tuning", "measurement"):
        raise ValueError("Real benchmark supports only tuning or measurement split.")
    if not report_pattern:
        raise ValueError(
            "Parsed report filename pattern must be provided via --pattern for real "
            "benchmark execution."
        )

    split_file = eval_dir / "dataset_split.json"
    if not split_file.exists():
        raise ValueError("The frozen dataset split file is missing.")

    try:
        split_data = json.loads(split_file.read_text(encoding="utf-8"))
        tuning_items = split_data["tuning_items"]
        measurement_items = split_data["measurement_items"]
        split_hash = split_data["sha256_hash"]
    except (KeyError, TypeError, json.JSONDecodeError) as exc:
        raise ValueError("The frozen dataset split file is invalid.") from exc

    if not verify_split_hash(tuning_items, measurement_items, split_hash):
        raise ValueError("Dataset split file failed SHA-256 verification!")

    default_thresholds_note = (
        base_dir.parent / "TCC" / "decisões" / "2026-11-24-limiares-de-aceitacao-r1-r2.md"
    )
    note_path = Path(thresholds_note) if thresholds_note else default_thresholds_note
    thresholds_guard_fn(note_path, split_hash=split_hash)

    resolved_finalist = finalist
    if split_name == "measurement":
        resolved_finalist = resolve_measurement_finalist(
            eval_dir=eval_dir,
            tuning_output=tuning_output,
            split_hash=split_hash,
            cli_finalist=finalist,
            expected_synthetic=False,
            expected_items_count=len(tuning_items),
            thresholds_note=note_path,
            default_tuning_filename=default_tuning_filename,
            thresholds_guard_fn=thresholds_guard_fn,
        )

    ground_truth_path = eval_dir / "ground_truth_resolved.json"
    if not ground_truth_path.is_file():
        raise ValueError("The resolved ground-truth file is missing.")
    try:
        ground_truth_data = json.loads(ground_truth_path.read_text(encoding="utf-8"))
        resolved_items = ground_truth_data["resolved_items"]
    except (KeyError, TypeError, json.JSONDecodeError) as exc:
        raise ValueError("The resolved ground-truth file is invalid.") from exc

    target_items = tuning_items if split_name == "tuning" else measurement_items
    active_item_ids = {str(item_id) for item_id in target_items}
    if not active_item_ids:
        raise ValueError(f"The frozen {split_name} split contains no items.")

    all_eligible_ids = {str(item_id) for item_id in tuning_items} | {
        str(item_id) for item_id in measurement_items
    }
    wanted_report_ids = all_eligible_ids if collect_all_queries else active_item_ids

    parsed_items: dict[str, tuple[dict[str, Any], date]] = {}
    report_files = sorted(path for path in eval_dir.glob(report_pattern) if path.is_file())
    if not report_files:
        raise ValueError(
            f"No parsed report files matched pattern '{report_pattern}' in {eval_dir}."
        )
    for report_file in report_files:
        try:
            report_data = json.loads(report_file.read_text(encoding="utf-8"))
            report_id = str(report_data.get("report_id") or report_file.stem)
            survey_date = parse_date_br(report_data["survey_end"])
            report_items = report_data["items"]
        except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
            raise ValueError("A parsed quotation report is invalid or has no survey date.") from exc

        for report_item in report_items:
            try:
                item_number = int(report_item["item_number"])
            except (KeyError, TypeError, ValueError) as exc:
                raise ValueError(
                    "A parsed quotation report contains an invalid item number."
                ) from exc
            item_id = f"{report_id}_{item_number}"
            if item_id in wanted_report_ids:
                parsed_items[item_id] = (report_item, survey_date)

    missing_parsed_active = active_item_ids.difference(parsed_items)
    if missing_parsed_active:
        raise ValueError(
            f"{len(missing_parsed_active)} {split_name} item(s) are missing from parsed reports."
        )
    if collect_all_queries:
        missing_parsed_all = all_eligible_ids.difference(parsed_items)
        if missing_parsed_all:
            raise ValueError(
                f"{len(missing_parsed_all)} eligible split item(s) are missing from parsed reports."
            )

    ground_truth_keys_by_item: dict[str, set[tuple[str, int, int, int]]] = {}
    for reference, resolved_item in resolved_items.items():
        if not resolved_item.get("found"):
            continue
        report_id, separator, suffix = reference.rpartition("_it")
        if not separator or "_p" not in suffix:
            raise ValueError("The resolved ground-truth file has a malformed item reference.")
        item_number_text = suffix.split("_p", 1)[0]
        try:
            item_number = int(item_number_text)
            pncp_key = (
                str(resolved_item["cnpj"]),
                int(resolved_item["year"]),
                int(resolved_item["purchase_sequence"]),
                int(resolved_item["item_number"]),
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError("The resolved ground-truth file has an invalid PNCP key.") from exc
        item_id = f"{report_id}_{item_number}"
        if item_id in active_item_ids:
            ground_truth_keys_by_item.setdefault(item_id, set()).add(pncp_key)

    missing_ground_truth = active_item_ids.difference(ground_truth_keys_by_item)
    if missing_ground_truth:
        raise ValueError(
            f"{len(missing_ground_truth)} {split_name} item(s) have no resolved relevant records."
        )

    all_ground_truth_keys = set().union(*ground_truth_keys_by_item.values())
    key_query = Q(pk__in=[])
    for cnpj, year, purchase_sequence, item_number in all_ground_truth_keys:
        key_query |= Q(
            cnpj=cnpj,
            year=year,
            purchase_sequence=purchase_sequence,
            item_number=item_number,
        )
    public_items_by_key = {
        (item.cnpj, item.year, item.purchase_sequence, item.item_number): item.pk
        for item in PublicItem.objects.filter(key_query).only(
            "pk", "cnpj", "year", "purchase_sequence", "item_number"
        )
    }
    missing_public_items = {
        key
        for keys in ground_truth_keys_by_item.values()
        for key in keys
        if key not in public_items_by_key
    }
    if missing_public_items:
        raise ValueError(
            f"{len(missing_public_items)} resolved relevant record(s) are absent from PublicItem."
        )

    benchmark_items: list[dict[str, Any]] = []
    missing_chosen_price_count = 0
    for item_id in sorted(active_item_ids):
        report_item, survey_date = parsed_items[item_id]
        ground_truth_ids = {public_items_by_key[key] for key in ground_truth_keys_by_item[item_id]}
        raw_chosen = report_item.get("chosen_prices") or []
        chosen_prices = [
            Decimal(str(price["unit_price"]))
            for price in raw_chosen
            if isinstance(price, dict) and price.get("unit_price") is not None
        ]
        if not [p for p in chosen_prices if p > 0]:
            missing_chosen_price_count += 1
            continue
        benchmark_items.append(
            {
                "item_id": item_id,
                "description": compose_query_text(
                    report_item.get("short_description"),
                    report_item.get("description"),
                ),
                "unit": str(report_item.get("unit", "UNIDADE")),
                "survey_date": survey_date,
                "chosen_prices": chosen_prices,
                "ground_truth": ground_truth_ids,
            }
        )

    if missing_chosen_price_count > 0:
        raise ValueError(
            f"{missing_chosen_price_count} {split_name} item(s) have no chosen price "
            "for the R2 anchor."
        )

    all_query_items = [
        {
            "item_id": item_id,
            "description": compose_query_text(
                parsed_items[item_id][0].get("short_description"),
                parsed_items[item_id][0].get("description"),
            ),
        }
        for item_id in sorted(wanted_report_ids)
    ]

    return RealBenchmarkDataset(
        split_name=split_name,
        split_hash=split_hash,
        tuning_items=tuple(str(x) for x in tuning_items),
        measurement_items=tuple(str(x) for x in measurement_items),
        active_item_ids=active_item_ids,
        finalist=resolved_finalist,
        benchmark_items=benchmark_items,
        all_query_items=all_query_items,
    )
