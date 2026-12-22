"""Shared reproducible stratified draw helpers for R3 evaluation commands."""

from __future__ import annotations

import json
import subprocess
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from evaluation.benchmark import verify_split_hash
from evaluation.files import file_sha256

HAMILTON_TIE_BREAK_RULE = "ascending_report_id"
DEFAULT_REPORT_PATTERN = "*Cotacao*.json"
MANIFEST_FILENAME = "manifesto.json"


def ordinal_label(position: int) -> str:
    """Format a 1-based position as an English ordinal string without exposing IDs."""
    if position < 1:
        return str(position)
    if 10 <= (position % 100) <= 20:
        suffix = "th"
    else:
        suffix = {1: "st", 2: "nd", 3: "rd"}.get(position % 10, "th")
    return f"{position}{suffix}"


@dataclass(frozen=True, slots=True)
class SplitData:
    tuning_items: tuple[str, ...]
    measurement_items: tuple[str, ...]
    split_hash: str
    file_name: str
    file_sha256: str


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
    for pos, (report_id, count) in enumerate(sorted(stratum_counts.items()), start=1):
        if isinstance(count, bool) or not isinstance(count, int) or count < 0:
            raise ValueError(
                f"{ordinal_label(pos)} stratum count must be a non-negative integer, got {count!r}"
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


def parse_item_stratum_id(item_id: str) -> tuple[str, int]:
    """Extract ``(report_id, item_number)`` from canonical ``<report_id>_<item_number>``."""
    report_id, separator, item_num_str = item_id.rpartition("_")
    if not separator or not report_id.strip():
        raise ValueError("Malformed item_id")
    try:
        item_number = int(item_num_str)
    except ValueError as exc:
        raise ValueError("Malformed item number in item_id") from exc
    return report_id, item_number


def load_json_file(path: Path, *, label: str) -> Any:
    if not path.is_file():
        raise ValueError(f"{label} does not exist")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"Invalid JSON in {label}") from exc


def resolve_code_version(repo_anchor: Path) -> dict[str, Any]:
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


def load_and_verify_split(split_path: Path) -> SplitData:
    """Load `dataset_split.json`, verify `sha256_hash`, and check split disjointness."""
    split_data = load_json_file(split_path, label="Dataset split file")
    try:
        tuning_items = [str(x) for x in split_data["tuning_items"]]
        measurement_items = [str(x) for x in split_data["measurement_items"]]
        split_hash = str(split_data["sha256_hash"])
    except (KeyError, TypeError) as exc:
        raise ValueError("Malformed dataset split file") from exc

    if not verify_split_hash(tuning_items, measurement_items, split_hash):
        raise ValueError("Dataset split file failed SHA-256 verification")

    overlap = set(tuning_items) & set(measurement_items)
    if overlap:
        raise ValueError("Dataset split tuning_items and measurement_items overlap")

    if not tuning_items and not measurement_items:
        raise ValueError("Dataset split universe is empty")

    return SplitData(
        tuning_items=tuple(tuning_items),
        measurement_items=tuple(measurement_items),
        split_hash=split_hash,
        file_name=split_path.name,
        file_sha256=file_sha256(split_path),
    )


def load_quotation_reports(
    eval_dir: Path,
    *,
    report_pattern: str = DEFAULT_REPORT_PATTERN,
) -> tuple[dict[str, dict[int, Mapping[str, Any]]], list[dict[str, str]]]:
    """Load quotation report JSONs matching `report_pattern` inside `eval_dir`."""
    report_files = sorted(path for path in eval_dir.glob(report_pattern) if path.is_file())
    if not report_files:
        raise ValueError(f"No quotation report files matched pattern {report_pattern!r}")

    reports_by_id: dict[str, dict[int, Mapping[str, Any]]] = {}
    report_meta: list[dict[str, str]] = []
    for rep_pos, report_file in enumerate(report_files, start=1):
        rep_label = f"{ordinal_label(rep_pos)} quotation report"
        report_data = load_json_file(report_file, label=rep_label)
        if not isinstance(report_data, Mapping):
            raise ValueError(f"{rep_label} must be a JSON object")
        rep_id = str(report_data.get("report_id") or report_file.stem).strip()
        if not rep_id:
            raise ValueError(f"{rep_label} missing 'report_id'")
        if rep_id in reports_by_id:
            raise ValueError(f"Duplicate quotation report_id in {rep_label}")
        raw_items = report_data.get("items")
        if not isinstance(raw_items, list):
            raise ValueError(f"{rep_label} missing 'items' list")

        by_num: dict[int, Mapping[str, Any]] = {}
        for item_pos, raw_it in enumerate(raw_items, start=1):
            item_label = f"{ordinal_label(item_pos)} item"
            if not isinstance(raw_it, Mapping):
                raise ValueError(f"Invalid item object at {item_label} in {rep_label}")
            try:
                num = int(raw_it["item_number"])
            except (KeyError, TypeError, ValueError) as exc:
                raise ValueError(f"Invalid item_number at {item_label} in {rep_label}") from exc
            if num in by_num:
                raise ValueError(f"Duplicate item_number at {item_label} in {rep_label}")
            by_num[num] = raw_it

        reports_by_id[rep_id] = by_num
        report_meta.append(
            {
                "report_id": rep_id,
                "file": report_file.name,
                "sha256": file_sha256(report_file),
            }
        )
    report_meta.sort(key=lambda entry: entry["report_id"])
    return reports_by_id, report_meta


def resolve_sample_exclusions(
    *,
    sample_pairs_path: Path,
    item_queries_by_id: Mapping[str, str],
) -> set[str]:
    """Resolve distinct judged sample item IDs 1-to-1 from `pares-amostra.json`."""
    raw_pairs = load_json_file(sample_pairs_path, label="Sample pairs file")
    if not isinstance(raw_pairs, list) or not raw_pairs:
        raise ValueError("Sample pairs file must be a non-empty JSON list")

    query_by_code: dict[str, str] = {}
    for entry_pos, entry in enumerate(raw_pairs, start=1):
        entry_label = f"{ordinal_label(entry_pos)} sample pairs entry"
        if not isinstance(entry, Mapping):
            raise ValueError(f"{entry_label} must be a JSON object")
        code = entry.get("item")
        query = entry.get("consulta")
        if not isinstance(code, str) or not code.strip():
            raise ValueError(f"{entry_label} missing non-empty 'item' code")
        if not isinstance(query, str) or not query.strip():
            raise ValueError(f"{entry_label} missing non-empty 'consulta'")
        prev_query = query_by_code.get(code)
        if prev_query is not None and prev_query != query:
            raise ValueError(f"{entry_label} has inconsistent 'consulta' values")
        query_by_code[code] = query

    ids_by_query: dict[str, list[str]] = {}
    for item_id, query_text in sorted(item_queries_by_id.items()):
        ids_by_query.setdefault(query_text, []).append(item_id)

    excluded_ids: set[str] = set()
    for code_pos, (_code, query) in enumerate(sorted(query_by_code.items()), start=1):
        matches = ids_by_query.get(query, [])
        if not matches:
            raise ValueError(
                f"{ordinal_label(code_pos)} sample item could not be matched to any universe item"
            )
        if len(matches) > 1:
            raise ValueError(
                f"{ordinal_label(code_pos)} sample item matched {len(matches)} "
                "universe items ambiguously"
            )
        excluded_ids.add(matches[0])

    return excluded_ids


def build_draw_manifest(
    *,
    seed: int,
    rng_bit_generator: str,
    rng_calls: Sequence[Mapping[str, Any]],
    sample_size: int,
    hamilton_tie_break_rule: str,
    universe_count: int,
    excluded_count: int,
    eligible_count: int,
    universe_counts_by_stratum: Mapping[str, int],
    excluded_counts_by_stratum: Mapping[str, int],
    eligible_counts_by_stratum: Mapping[str, int],
    drawn_counts_by_stratum: Mapping[str, int],
    excluded_item_ids: Sequence[str],
    input_files: Mapping[str, Any],
    output_files: Mapping[str, Any],
    repo_anchor: Path,
    config_fields: Mapping[str, Any] | None = None,
    extra_fields: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Assemble the reproducible draw `manifesto.json` payload."""
    manifest: dict[str, Any] = {
        "seed": seed,
        "rng": "numpy.random.default_rng",
        "numpy_version": np.__version__,
        "rng_bit_generator": rng_bit_generator,
        "rng_calls": list(rng_calls),
        "sample_size": sample_size,
    }
    if config_fields:
        manifest.update(config_fields)
    manifest.update(
        {
            "hamilton_tie_break_rule": hamilton_tie_break_rule,
            "universe_count": universe_count,
            "excluded_count": excluded_count,
            "eligible_count": eligible_count,
            "universe_counts_by_stratum": dict(universe_counts_by_stratum),
            "excluded_counts_by_stratum": dict(excluded_counts_by_stratum),
            "eligible_counts_by_stratum": dict(eligible_counts_by_stratum),
            "drawn_counts_by_stratum": dict(drawn_counts_by_stratum),
            "excluded_item_ids": list(excluded_item_ids),
        }
    )
    if extra_fields:
        manifest.update(extra_fields)
    manifest.update(
        {
            "input_files": dict(input_files),
            "output_files": dict(output_files),
            "code_version": resolve_code_version(repo_anchor),
        }
    )
    return manifest
