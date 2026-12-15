"""Shared real-dataset verification and loading for benchmark commands."""

from __future__ import annotations

import copy
import hashlib
import json
import math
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

DEFAULT_BM25_K1 = 1.5
DEFAULT_BM25_B = 0.75
DEFAULT_BM25_EPSILON = 0.25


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
    tuning_output_path: Path | None = None
    tuning_output_data: dict[str, Any] | None = None


@dataclass(frozen=True)
class VerifiedMeasurementTuning:
    path: Path
    data: dict[str, Any]
    finalist: str


@dataclass(frozen=True)
class ResolvedBM25Params:
    k1: float
    b: float
    epsilon: float
    bm25_grid: dict[str, Any] | None = None
    unchecked_manifest_checks: tuple[str, ...] = ()


def _parse_finite_float(value: Any, *, field_name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{field_name} must be a finite number, got {value!r}.")
    parsed = float(value)
    if not math.isfinite(parsed):
        raise ValueError(f"{field_name} must be a finite number, got {value!r}.")
    return parsed


def _check_manual_bm25_overrides(
    *,
    cli_k1: float | None,
    cli_b: float | None,
    cli_epsilon: float | None,
    derived_k1: float,
    derived_b: float,
    derived_epsilon: float,
    source_label: str,
) -> None:
    for flag_name, cli_val, derived_val in (
        ("--bm25-k1", cli_k1, derived_k1),
        ("--bm25-b", cli_b, derived_b),
        ("--bm25-epsilon", cli_epsilon, derived_epsilon),
    ):
        if cli_val is None:
            continue
        parsed_cli = _parse_finite_float(cli_val, field_name=flag_name)
        if parsed_cli != derived_val:
            raise ValueError(
                f"Requested {flag_name} ({parsed_cli}) conflicts with derived BM25 parameter "
                f"({derived_val}) from {source_label}."
            )


def _file_sha256(path: Path) -> str:
    hasher = hashlib.sha256()
    with open(path, "rb") as fh:
        while chunk := fh.read(1024 * 1024):
            hasher.update(chunk)
    return hasher.hexdigest()


def _verify_manifest_sha256_provenance(
    *,
    provenance: dict[str, Any],
    source_name: str,
    source_label: str,
    require_fields: bool,
    descriptions_path: Path | str | None,
    items_index_path: Path | str | None,
    require_manifests: bool,
) -> tuple[str, ...]:
    unchecked_manifests: list[str] = []
    for field_name, artifact_path, label, desc_label in (
        (
            "descriptions_manifest_sha256",
            descriptions_path,
            "Descriptions manifest",
            "the loaded descriptions manifest",
        ),
        (
            "items_manifest_sha256",
            items_index_path,
            "Items index manifest",
            "the loaded items index manifest",
        ),
    ):
        expected_sha = provenance.get(field_name)
        if expected_sha is None and not require_fields:
            continue
        if not isinstance(expected_sha, str) or not expected_sha.strip():
            raise ValueError(f"{source_name} is missing 'provenance.{field_name}': {source_label}")
        if artifact_path is None:
            if require_manifests:
                raise ValueError(
                    "descriptions_path and items_index_path are required to validate "
                    f"{source_name}."
                )
            unchecked_manifests.append(field_name)
            continue
        manifest_path = Path(f"{Path(artifact_path)}.manifest.json")
        if not manifest_path.is_file():
            if require_manifests:
                raise ValueError(f"{label} does not exist: {manifest_path}")
            unchecked_manifests.append(field_name)
            continue
        actual_manifest_sha256 = _file_sha256(manifest_path)
        if expected_sha != actual_manifest_sha256:
            raise ValueError(f"{source_name} provenance.{field_name} does not match {desc_label}.")
    return tuple(unchecked_manifests)


def resolve_bm25_params(
    *,
    split_name: str,
    split_hash: str,
    expected_synthetic: bool,
    bm25_grid_output: str | None = None,
    tuning_data: dict[str, Any] | None = None,
    tuning_path: Path | None = None,
    cli_k1: float | None = None,
    cli_b: float | None = None,
    cli_epsilon: float | None = None,
    descriptions_path: Path | str | None = None,
    items_index_path: Path | str | None = None,
    top_n: int | None = None,
    items_count: int | None = None,
    require_manifests: bool = True,
) -> ResolvedBM25Params:
    """Resolve and verify BM25 parameters from grid output (tuning) or verified tuning data."""
    if split_name not in ("tuning", "measurement"):
        raise ValueError(f"Unsupported benchmark split: {split_name}")

    parsed_cli_k1 = (
        _parse_finite_float(cli_k1, field_name="--bm25-k1") if cli_k1 is not None else None
    )
    parsed_cli_b = _parse_finite_float(cli_b, field_name="--bm25-b") if cli_b is not None else None
    parsed_cli_eps = (
        _parse_finite_float(cli_epsilon, field_name="--bm25-epsilon")
        if cli_epsilon is not None
        else None
    )

    if split_name == "tuning":
        if bm25_grid_output is None:
            if not expected_synthetic:
                raise ValueError(
                    "Real tuning run requires --bm25-grid-output from tune_national_bm25."
                )
            return ResolvedBM25Params(
                k1=parsed_cli_k1 if parsed_cli_k1 is not None else DEFAULT_BM25_K1,
                b=parsed_cli_b if parsed_cli_b is not None else DEFAULT_BM25_B,
                epsilon=parsed_cli_eps if parsed_cli_eps is not None else DEFAULT_BM25_EPSILON,
                bm25_grid=None,
            )

        grid_file = Path(bm25_grid_output).resolve()
        if not grid_file.is_file():
            raise ValueError(f"BM25 grid output file does not exist: {grid_file}")
        try:
            grid_bytes = grid_file.read_bytes()
            grid_data = json.loads(grid_bytes.decode("utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError(f"BM25 grid output file is invalid: {grid_file}") from exc

        if not isinstance(grid_data, dict):
            raise ValueError(f"BM25 grid output file must be a JSON object: {grid_file}")
        if grid_data.get("split") != "tuning":
            raise ValueError(
                f"BM25 grid output must come from a tuning run (split='tuning'): {grid_file}"
            )
        if grid_data.get("synthetic") is not expected_synthetic:
            raise ValueError(
                f"BM25 grid output synthetic flag ({grid_data.get('synthetic')!r}) does not match "
                f"expected mode ({expected_synthetic!r})."
            )
        grid_split_hash = grid_data.get("split_hash")
        if (
            not isinstance(grid_split_hash, str)
            or not grid_split_hash
            or grid_split_hash != split_hash
        ):
            raise ValueError(
                "BM25 grid output split_hash does not match the frozen dataset split hash."
            )

        if top_n is None or isinstance(top_n, bool) or not isinstance(top_n, int):
            raise ValueError("top_n must be an integer to validate BM25 grid output.")
        grid_top_n = grid_data.get("top_n")
        if isinstance(grid_top_n, bool) or not isinstance(grid_top_n, int):
            raise ValueError(f"BM25 grid output is missing integer 'top_n': {grid_file}")
        if grid_top_n != top_n:
            raise ValueError(
                f"BM25 grid output top_n ({grid_top_n}) does not match run top_n ({top_n})."
            )

        if items_count is None or isinstance(items_count, bool) or not isinstance(items_count, int):
            raise ValueError("items_count must be an integer to validate BM25 grid output.")
        grid_items_count = grid_data.get("items_count")
        if isinstance(grid_items_count, bool) or not isinstance(grid_items_count, int):
            raise ValueError(f"BM25 grid output is missing integer 'items_count': {grid_file}")
        if grid_items_count != items_count:
            raise ValueError(
                f"BM25 grid output items_count ({grid_items_count}) does not match "
                f"dataset benchmark items count ({items_count})."
            )

        grid_provenance = grid_data.get("provenance")
        if not isinstance(grid_provenance, dict):
            raise ValueError(f"BM25 grid output is missing 'provenance' object: {grid_file}")

        unchecked_manifests = _verify_manifest_sha256_provenance(
            provenance=grid_provenance,
            source_name="BM25 grid output",
            source_label=str(grid_file),
            require_fields=True,
            descriptions_path=descriptions_path,
            items_index_path=items_index_path,
            require_manifests=require_manifests,
        )

        selected = grid_data.get("selected")
        if not isinstance(selected, dict):
            raise ValueError(f"BM25 grid output is missing 'selected' object: {grid_file}")

        k1 = _parse_finite_float(selected.get("k1"), field_name="selected.k1")
        b = _parse_finite_float(selected.get("b"), field_name="selected.b")
        epsilon = _parse_finite_float(selected.get("epsilon"), field_name="selected.epsilon")
        rule = selected.get("rule")
        if rule is not None and (not isinstance(rule, str) or not rule.strip()):
            raise ValueError(f"BM25 grid output selected.rule is malformed: {grid_file}")

        _check_manual_bm25_overrides(
            cli_k1=parsed_cli_k1,
            cli_b=parsed_cli_b,
            cli_epsilon=parsed_cli_eps,
            derived_k1=k1,
            derived_b=b,
            derived_epsilon=epsilon,
            source_label="BM25 grid output",
        )

        grid_sha256 = hashlib.sha256(grid_bytes).hexdigest()
        return ResolvedBM25Params(
            k1=k1,
            b=b,
            epsilon=epsilon,
            bm25_grid={
                "file": grid_file.name,
                "sha256": grid_sha256,
                "selected": {
                    "k1": k1,
                    "b": b,
                    "epsilon": epsilon,
                },
                "rule": rule,
            },
            unchecked_manifest_checks=unchecked_manifests,
        )

    if bm25_grid_output is not None:
        raise ValueError(
            "--bm25-grid-output is only valid on --split tuning; "
            "measurement derives BM25 parameters from --tuning-output."
        )

    tuning_label = str(tuning_path) if tuning_path is not None else "verified tuning output"
    if tuning_data is None:
        raise ValueError(
            "Measurement requires verified tuning output data from load_real_benchmark_items."
        )
    if not isinstance(tuning_data, dict):
        raise ValueError(f"Tuning output file must be a JSON object: {tuning_label}")

    provenance = tuning_data.get("provenance")
    if not isinstance(provenance, dict):
        raise ValueError(f"Tuning output is missing 'provenance.bm25_replica': {tuning_label}")

    bm25_replica = provenance.get("bm25_replica")
    if not isinstance(bm25_replica, dict):
        raise ValueError(f"Tuning output provenance is missing 'bm25_replica': {tuning_label}")

    try:
        k1 = _parse_finite_float(bm25_replica.get("k1"), field_name="provenance.bm25_replica.k1")
        b = _parse_finite_float(bm25_replica.get("b"), field_name="provenance.bm25_replica.b")
        epsilon = _parse_finite_float(
            bm25_replica.get("epsilon"), field_name="provenance.bm25_replica.epsilon"
        )
    except ValueError as exc:
        raise ValueError(f"Malformed provenance.bm25_replica in {tuning_label}: {exc}") from exc

    raw_grid = provenance.get("bm25_grid")
    copied_grid: dict[str, Any] | None = None
    if raw_grid is None:
        if not expected_synthetic:
            raise ValueError(
                f"Real measurement run requires 'provenance.bm25_grid' in tuning output: "
                f"{tuning_label}"
            )
    else:
        if not isinstance(raw_grid, dict):
            raise ValueError(f"Malformed provenance.bm25_grid in {tuning_label}.")
        grid_selected = raw_grid.get("selected")
        if not isinstance(grid_selected, dict):
            raise ValueError(f"Malformed provenance.bm25_grid.selected in {tuning_label}.")
        try:
            grid_k1 = _parse_finite_float(
                grid_selected.get("k1"), field_name="provenance.bm25_grid.selected.k1"
            )
            grid_b = _parse_finite_float(
                grid_selected.get("b"), field_name="provenance.bm25_grid.selected.b"
            )
            grid_epsilon = _parse_finite_float(
                grid_selected.get("epsilon"), field_name="provenance.bm25_grid.selected.epsilon"
            )
        except ValueError as exc:
            raise ValueError(
                f"Malformed provenance.bm25_grid.selected in {tuning_label}: {exc}"
            ) from exc
        if (k1, b, epsilon) != (grid_k1, grid_b, grid_epsilon):
            raise ValueError(
                f"Tuning output provenance.bm25_replica ({k1}, {b}, {epsilon}) does not match "
                f"provenance.bm25_grid.selected ({grid_k1}, {grid_b}, {grid_epsilon}) "
                f"in {tuning_label}."
            )
        copied_grid = copy.deepcopy(raw_grid)

    unchecked_manifests = _verify_manifest_sha256_provenance(
        provenance=provenance,
        source_name="Tuning output",
        source_label=tuning_label,
        require_fields=not expected_synthetic,
        descriptions_path=descriptions_path,
        items_index_path=items_index_path,
        require_manifests=require_manifests,
    )

    _check_manual_bm25_overrides(
        cli_k1=parsed_cli_k1,
        cli_b=parsed_cli_b,
        cli_epsilon=parsed_cli_eps,
        derived_k1=k1,
        derived_b=b,
        derived_epsilon=epsilon,
        source_label="tuning output provenance.bm25_replica",
    )

    return ResolvedBM25Params(
        k1=k1,
        b=b,
        epsilon=epsilon,
        bm25_grid=copied_grid,
        unchecked_manifest_checks=unchecked_manifests,
    )


def _resolve_measurement_tuning(
    *,
    eval_dir: Path,
    tuning_output: str | None,
    split_hash: str,
    cli_finalist: str | None,
    expected_synthetic: bool,
    expected_items_count: int,
    thresholds_note: Path | None,
    default_tuning_filename: str = "benchmark_tuning_results.json",
    thresholds_guard_fn: Callable[..., str] = check_thresholds_note_guard,
    require_thresholds_and_finalist: bool = True,
) -> VerifiedMeasurementTuning:
    """Resolve, SHA-verify, parse, and validate measurement tuning output inside eval_dir."""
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
    if require_thresholds_and_finalist:
        if thresholds_note is None:
            raise ValueError("thresholds_note is required to validate measurement tuning output.")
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

    tuning_finalist = ""
    if require_thresholds_and_finalist:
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

        raw_finalist = tuning_data.get("finalist")
        if (
            not isinstance(raw_finalist, str)
            or not raw_finalist.strip()
            or raw_finalist == "bm25"
            or raw_finalist not in reconstructed_metrics
        ):
            raise ValueError(
                f"Tuning output does not contain a valid finalist candidate: {tuning_file}"
            )

        expected_finalist = select_finalist(reconstructed_metrics, baseline_name="bm25")
        if raw_finalist != expected_finalist:
            raise ValueError(
                f"Tuning output finalist '{raw_finalist}' does not match recomputed finalist "
                f"'{expected_finalist}' from tuning metrics."
            )

        if cli_finalist is not None and cli_finalist != raw_finalist:
            raise ValueError(
                f"Requested --finalist '{cli_finalist}' does not match pinned tuning finalist "
                f"'{raw_finalist}'."
            )
        tuning_finalist = raw_finalist

    return VerifiedMeasurementTuning(
        path=tuning_file,
        data=tuning_data,
        finalist=tuning_finalist,
    )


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
    return _resolve_measurement_tuning(
        eval_dir=eval_dir,
        tuning_output=tuning_output,
        split_hash=split_hash,
        cli_finalist=cli_finalist,
        expected_synthetic=expected_synthetic,
        expected_items_count=expected_items_count,
        thresholds_note=thresholds_note,
        default_tuning_filename=default_tuning_filename,
        thresholds_guard_fn=thresholds_guard_fn,
    ).finalist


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
    require_thresholds_and_finalist: bool = True,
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

    resolved_finalist = finalist
    tuning_output_path: Path | None = None
    tuning_output_data: dict[str, Any] | None = None
    default_thresholds_note = (
        base_dir.parent / "TCC" / "decisões" / "2026-11-24-limiares-de-aceitacao-r1-r2.md"
    )
    note_path = Path(thresholds_note) if thresholds_note else default_thresholds_note
    if require_thresholds_and_finalist:
        thresholds_guard_fn(note_path, split_hash=split_hash)

    if split_name == "measurement":
        verified_tuning = _resolve_measurement_tuning(
            eval_dir=eval_dir,
            tuning_output=tuning_output,
            split_hash=split_hash,
            cli_finalist=finalist,
            expected_synthetic=False,
            expected_items_count=len(tuning_items),
            thresholds_note=note_path if require_thresholds_and_finalist else None,
            default_tuning_filename=default_tuning_filename,
            thresholds_guard_fn=thresholds_guard_fn,
            require_thresholds_and_finalist=require_thresholds_and_finalist,
        )
        if require_thresholds_and_finalist:
            resolved_finalist = verified_tuning.finalist
        tuning_output_path = verified_tuning.path
        tuning_output_data = verified_tuning.data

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
        raw_short_description = report_item.get("short_description")
        benchmark_items.append(
            {
                "item_id": item_id,
                "short_description": ""
                if raw_short_description is None
                else str(raw_short_description).strip(),
                "description": compose_query_text(
                    raw_short_description,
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
        tuning_output_path=tuning_output_path,
        tuning_output_data=tuning_output_data,
    )
