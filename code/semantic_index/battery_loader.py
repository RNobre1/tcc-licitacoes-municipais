"""Preflight, verification, and streaming loader for the precomputed Arctic battery."""

from __future__ import annotations

import gzip
import hashlib
import json
import math
import random
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from django.db import transaction
from qdrant_client import models

from ingestion.models import PublicItem
from ingestion.units import normalize_unit
from semantic_index.embedding import (
    EmbeddingModel,
    collection_name_for_model,
)
from semantic_index.indexing import build_public_item_payload
from semantic_index.system_model import SYSTEM_EMBEDDING_MODEL

DEFAULT_BATTERY_DIR = Path.home() / ".local/share/preparatory-phase-support/battery"
SPOT_CHECK_SAMPLE_SIZE = 200
DESCRIPTION_SAMPLE_SIZE = 1000
POST_LOAD_SAMPLE_SIZE = 50
SPOT_CHECK_MIN_COSINE = 0.9999
POST_LOAD_MIN_COSINE = 0.999999
SAMPLE_SEED = 42
EXPECTED_BATTERY_MODALITIES = (6, 7, 8)
DEFAULT_POST_LOAD_TIMEOUT_SECONDS = 6 * 3600
DEFAULT_HEALTH_CHECK_EVERY = 100_000
DEFAULT_UPDATE_QUEUE_LIMIT = 1_000_000
DEFAULT_WAIT_PROGRESS_INTERVAL_SECONDS = 30.0


class BatteryValidationError(ValueError):
    """Raised when battery manifests, hashes, DB consistency, or post-load checks fail."""


@dataclass(frozen=True)
class LoadedChunkSet:
    """Validated manifest metadata and open memmap arrays for a chunked .npy directory."""

    manifest: dict[str, Any]
    chunk_rows: int
    dim: int
    rows: int
    arrays: tuple[np.ndarray, ...]


@dataclass(frozen=True)
class VerifiedBattery:
    """Validated battery artefacts ready for streaming load."""

    battery_dir: Path
    items_npz_sha256: str
    item_id: np.ndarray
    description_index: np.ndarray
    allowed_modalities: tuple[int, ...]
    battery_rows: int
    db_total_count: int
    vector_chunks: LoadedChunkSet
    empty_vector: np.ndarray


@dataclass(frozen=True)
class LoadSummary:
    """Counts and throughput recorded by a load_battery_vectors run."""

    collection_name: str
    battery_points: int
    empty_points: int
    fresh_points: int
    total_loaded: int
    elapsed_seconds: float
    points_per_second: float


def _sha256_file(path: Path) -> str:
    with open(path, "rb") as fh:
        return hashlib.file_digest(fh, "sha256").hexdigest()


def _load_json(path: Path, *, label: str) -> dict[str, Any]:
    if not path.is_file():
        raise BatteryValidationError(f"Missing required {label}: {path}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise BatteryValidationError(f"Unreadable JSON in {label} ({path}): {exc}") from exc
    if not isinstance(data, dict):
        raise BatteryValidationError(f"Expected JSON object in {label} ({path})")
    return data


def _format_duration(seconds: float) -> str:
    total = max(0, int(round(seconds)))
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}"


def _cosine_similarity(vec_a: np.ndarray, vec_b: np.ndarray) -> float:
    a = np.asarray(vec_a, dtype=np.float64)
    b = np.asarray(vec_b, dtype=np.float64)
    norm_a = float(np.linalg.norm(a))
    norm_b = float(np.linalg.norm(b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return float(np.dot(a, b) / (norm_a * norm_b))


def _verify_vector_manifest_against_system_model(manifest: dict[str, Any], *, label: str) -> None:
    expected_pairs: list[tuple[str, Any, Any]] = [
        ("model", manifest.get("model"), SYSTEM_EMBEDDING_MODEL.name),
        ("revision", manifest.get("revision"), SYSTEM_EMBEDDING_MODEL.revision),
        ("prefix", manifest.get("prefix"), SYSTEM_EMBEDDING_MODEL.passage_prefix),
        (
            "trust_remote_code",
            manifest.get("trust_remote_code"),
            SYSTEM_EMBEDDING_MODEL.trust_remote_code,
        ),
        (
            "config_kwargs",
            dict(manifest.get("config_kwargs") or {})
            if isinstance(manifest.get("config_kwargs"), dict)
            else manifest.get("config_kwargs"),
            dict(SYSTEM_EMBEDDING_MODEL.config_kwargs),
        ),
        ("max_seq_length", manifest.get("max_seq_length"), SYSTEM_EMBEDDING_MODEL.max_seq_length),
        ("dtype", manifest.get("dtype"), "float32"),
        ("normalized", manifest.get("normalized"), True),
    ]
    for field_name, actual, expected in expected_pairs:
        if actual != expected:
            raise BatteryValidationError(
                f"{label} manifest mismatch on '{field_name}': "
                f"expected {expected!r}, got {actual!r}"
            )


def _verify_and_open_chunks(
    vec_dir: Path,
    manifest: dict[str, Any],
    *,
    label: str,
) -> LoadedChunkSet:
    chunks_meta = manifest.get("chunks")
    if not isinstance(chunks_meta, list) or not chunks_meta:
        raise BatteryValidationError(f"{label} manifest has missing or empty 'chunks' list")

    chunk_rows = manifest.get("chunk_rows")
    dim = manifest.get("dim")
    declared_rows = manifest.get("rows")
    if not isinstance(chunk_rows, int) or chunk_rows <= 0:
        raise BatteryValidationError(f"{label} manifest has invalid 'chunk_rows': {chunk_rows!r}")
    if not isinstance(dim, int) or dim <= 0:
        raise BatteryValidationError(f"{label} manifest has invalid 'dim': {dim!r}")
    if not isinstance(declared_rows, int) or declared_rows <= 0:
        raise BatteryValidationError(f"{label} manifest has invalid 'rows': {declared_rows!r}")

    arrays: list[np.ndarray] = []
    total_chunk_rows = 0
    last_idx = len(chunks_meta) - 1

    for idx, entry in enumerate(chunks_meta):
        if not isinstance(entry, dict):
            raise BatteryValidationError(f"{label} chunk entry {idx} is not an object")
        filename = entry.get("file")
        expected_sha = entry.get("sha256")
        expected_rows = entry.get("rows")
        if not isinstance(filename, str) or not filename:
            raise BatteryValidationError(f"{label} chunk entry {idx} missing 'file'")
        if not isinstance(expected_sha, str) or not expected_sha:
            raise BatteryValidationError(f"{label} chunk '{filename}' missing 'sha256'")
        if not isinstance(expected_rows, int) or expected_rows <= 0:
            raise BatteryValidationError(
                f"{label} chunk '{filename}' has invalid row count: {expected_rows!r}"
            )
        if idx < last_idx and expected_rows != chunk_rows:
            raise BatteryValidationError(
                f"{label} non-final chunk '{filename}' has rows={expected_rows}, "
                f"expected chunk_rows={chunk_rows}"
            )
        if expected_rows > chunk_rows:
            raise BatteryValidationError(
                f"{label} chunk '{filename}' rows={expected_rows} exceeds chunk_rows={chunk_rows}"
            )

        chunk_path = vec_dir / filename
        if not chunk_path.is_file():
            raise BatteryValidationError(f"Missing {label} chunk file: {chunk_path}")

        actual_sha = _sha256_file(chunk_path)
        if actual_sha != expected_sha:
            raise BatteryValidationError(
                f"{label} chunk '{filename}' sha256 mismatch: "
                f"expected {expected_sha}, got {actual_sha}"
            )

        try:
            arr = np.load(chunk_path, mmap_mode="r")
        except Exception as exc:
            raise BatteryValidationError(
                f"Failed to mmap {label} chunk '{chunk_path}': {exc}"
            ) from exc

        if arr.dtype != np.float32:
            raise BatteryValidationError(
                f"{label} chunk '{filename}' dtype is {arr.dtype}, expected float32"
            )
        if arr.shape != (expected_rows, dim):
            raise BatteryValidationError(
                f"{label} chunk '{filename}' shape is {arr.shape}, "
                f"expected ({expected_rows}, {dim})"
            )

        arrays.append(arr)
        total_chunk_rows += expected_rows

    if total_chunk_rows != declared_rows:
        raise BatteryValidationError(
            f"{label} chunks total rows={total_chunk_rows} does not match "
            f"manifest rows={declared_rows}"
        )

    return LoadedChunkSet(
        manifest=manifest,
        chunk_rows=chunk_rows,
        dim=dim,
        rows=declared_rows,
        arrays=tuple(arrays),
    )


def _lookup_battery_vector(chunk_set: LoadedChunkSet, description_index: int) -> np.ndarray:
    chunk_idx, row_idx = divmod(description_index, chunk_set.chunk_rows)
    return chunk_set.arrays[chunk_idx][row_idx]


def _scan_descriptions_and_verify_content_hash(
    desc_path: Path,
    desc_manifest: dict[str, Any],
    needed_indices: set[int],
) -> dict[int, str]:
    expected_rows = desc_manifest.get("rows")
    expected_content_sha = desc_manifest.get("content_sha256")
    content_hasher = hashlib.sha256()
    extracted: dict[int, str] = {}
    line_count = 0

    try:
        with gzip.open(desc_path, "rb") as gz:
            for idx, raw_line in enumerate(gz):
                content_hasher.update(raw_line)
                line_count += 1
                if idx in needed_indices:
                    try:
                        record = json.loads(raw_line.decode("utf-8"))
                    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                        raise BatteryValidationError(
                            f"Invalid JSON in {desc_path} at line {idx}: {exc}"
                        ) from exc
                    if record.get("i") != idx or "t" not in record:
                        raise BatteryValidationError(
                            f"Malformed record in {desc_path} at line {idx}: {record!r}"
                        )
                    extracted[idx] = str(record["t"])
    except OSError as exc:
        raise BatteryValidationError(f"Failed to decompress {desc_path}: {exc}") from exc

    if line_count != expected_rows:
        raise BatteryValidationError(
            f"{desc_path.name} row count mismatch: expected {expected_rows}, got {line_count}"
        )
    actual_content_sha = content_hasher.hexdigest()
    if actual_content_sha != expected_content_sha:
        raise BatteryValidationError(
            f"{desc_path.name} content_sha256 mismatch: "
            f"expected {expected_content_sha}, got {actual_content_sha}"
        )
    if len(extracted) != len(needed_indices):
        missing = sorted(needed_indices - extracted.keys())[:5]
        raise BatteryValidationError(
            f"Missing sampled description indices in {desc_path.name}: {missing}"
        )
    return extracted


def verify_and_prepare_battery(
    *,
    battery_dir: Path,
    model_loader: Callable[[], EmbeddingModel],
    limit: int | None = None,
    resume_after_pk: int | None = None,
    pk_check_batch_size: int = 100_000,
    log: Callable[[str], None] | None = None,
) -> tuple[VerifiedBattery, EmbeddingModel]:
    """Run manifest, hash-chain, chunk, DB consistency, unit, and spot checks."""
    if pk_check_batch_size <= 0:
        raise ValueError("pk_check_batch_size must be a positive integer.")

    emit = log or (lambda _msg: None)
    base = Path(battery_dir).expanduser()
    if not base.is_dir():
        raise BatteryValidationError(f"Battery directory does not exist: {base}")

    desc_path = base / "descriptions.jsonl.gz"
    desc_manifest_path = Path(f"{desc_path}.manifest.json")
    items_npz_path = base / "items.npz"
    items_manifest_path = Path(f"{items_npz_path}.manifest.json")
    empty_gz_path = base / "empty_passage.jsonl.gz"
    empty_gz_manifest_path = Path(f"{empty_gz_path}.manifest.json")
    vectors_dir = base / "vectors" / "arctic"
    vectors_manifest_path = vectors_dir / "manifest.json"
    empty_vectors_dir = base / "empty" / "arctic"
    empty_vectors_manifest_path = empty_vectors_dir / "manifest.json"

    desc_manifest = _load_json(desc_manifest_path, label="descriptions manifest")
    items_manifest = _load_json(items_manifest_path, label="items manifest")
    empty_desc_manifest = _load_json(empty_gz_manifest_path, label="empty passage manifest")
    vectors_manifest = _load_json(vectors_manifest_path, label="vectors manifest")
    empty_vectors_manifest = _load_json(empty_vectors_manifest_path, label="empty vectors manifest")

    emit("Preflight: checking manifests against SYSTEM_EMBEDDING_MODEL...")
    _verify_vector_manifest_against_system_model(vectors_manifest, label="vectors/arctic")
    _verify_vector_manifest_against_system_model(empty_vectors_manifest, label="empty/arctic")

    if not desc_path.is_file():
        raise BatteryValidationError(f"Missing descriptions archive: {desc_path}")
    if not empty_gz_path.is_file():
        raise BatteryValidationError(f"Missing empty passage archive: {empty_gz_path}")
    if not items_npz_path.is_file():
        raise BatteryValidationError(f"Missing items archive: {items_npz_path}")

    emit("Preflight: verifying hash chains...")
    actual_desc_file_sha = _sha256_file(desc_path)
    if actual_desc_file_sha != desc_manifest.get("file_sha256"):
        raise BatteryValidationError(
            f"descriptions.jsonl.gz file_sha256 mismatch: "
            f"manifest={desc_manifest.get('file_sha256')}, actual={actual_desc_file_sha}"
        )
    if vectors_manifest.get("input_sha256") != actual_desc_file_sha:
        raise BatteryValidationError(
            f"vectors/arctic input_sha256 ({vectors_manifest.get('input_sha256')}) "
            f"does not match descriptions.jsonl.gz file_sha256 ({actual_desc_file_sha})"
        )
    if items_manifest.get("descriptions_content_sha256") != desc_manifest.get("content_sha256"):
        raise BatteryValidationError(
            f"items.npz descriptions_content_sha256 "
            f"({items_manifest.get('descriptions_content_sha256')}) does not match "
            f"descriptions content_sha256 ({desc_manifest.get('content_sha256')})"
        )
    if items_manifest.get("descriptions_rows") != desc_manifest.get("rows"):
        raise BatteryValidationError(
            f"items.npz descriptions_rows ({items_manifest.get('descriptions_rows')}) "
            f"does not match descriptions rows ({desc_manifest.get('rows')})"
        )
    if vectors_manifest.get("rows") != desc_manifest.get("rows"):
        raise BatteryValidationError(
            f"vectors/arctic rows ({vectors_manifest.get('rows')}) does not match "
            f"descriptions rows ({desc_manifest.get('rows')})"
        )

    actual_empty_file_sha = _sha256_file(empty_gz_path)
    if actual_empty_file_sha != empty_desc_manifest.get("file_sha256"):
        raise BatteryValidationError(
            f"empty_passage.jsonl.gz file_sha256 mismatch: "
            f"manifest={empty_desc_manifest.get('file_sha256')}, actual={actual_empty_file_sha}"
        )
    if empty_vectors_manifest.get("input_sha256") != actual_empty_file_sha:
        raise BatteryValidationError(
            f"empty/arctic input_sha256 ({empty_vectors_manifest.get('input_sha256')}) "
            f"does not match empty_passage.jsonl.gz file_sha256 ({actual_empty_file_sha})"
        )
    empty_texts = _scan_descriptions_and_verify_content_hash(
        empty_gz_path, empty_desc_manifest, {0}
    )
    if empty_desc_manifest.get("rows") != 1 or empty_texts.get(0) != "":
        raise BatteryValidationError(
            f"empty_passage.jsonl.gz must contain 1 empty string row, got {empty_texts!r}"
        )
    if empty_vectors_manifest.get("rows") != 1:
        raise BatteryValidationError(
            f"empty/arctic must contain 1 row, got {empty_vectors_manifest.get('rows')!r}"
        )

    emit("Preflight: verifying chunk SHA-256 checksums and shapes...")
    vector_chunks = _verify_and_open_chunks(vectors_dir, vectors_manifest, label="vectors/arctic")
    empty_chunks = _verify_and_open_chunks(
        empty_vectors_dir, empty_vectors_manifest, label="empty/arctic"
    )
    if empty_chunks.dim != vector_chunks.dim:
        raise BatteryValidationError(
            f"Dimension mismatch between empty/arctic ({empty_chunks.dim}) "
            f"and vectors/arctic ({vector_chunks.dim})"
        )
    empty_vector = np.array(empty_chunks.arrays[0][0], dtype=np.float32, copy=True)

    items_npz_sha256 = _sha256_file(items_npz_path)
    emit(f"Preflight: items.npz sha256={items_npz_sha256}")
    emit("Preflight: loading items.npz and validating battery index invariants...")
    allowed_modalities = tuple(int(m) for m in (items_manifest.get("allowed_modalities") or []))
    if tuple(sorted(allowed_modalities)) != EXPECTED_BATTERY_MODALITIES:
        raise BatteryValidationError(
            f"items.npz allowed_modalities {allowed_modalities!r} does not match "
            f"{list(EXPECTED_BATTERY_MODALITIES)!r}"
        )

    with np.load(items_npz_path, allow_pickle=False) as npz:
        item_id = np.asarray(npz["item_id"], dtype=np.int64)
        description_index = np.asarray(npz["description_index"], dtype=np.int32)

    battery_rows = int(items_manifest.get("rows", -1))
    if item_id.ndim != 1 or description_index.ndim != 1 or len(item_id) != len(description_index):
        raise BatteryValidationError("items.npz item_id and description_index shapes do not match")
    if len(item_id) != battery_rows:
        raise BatteryValidationError(
            f"items.npz row count {len(item_id)} does not match manifest rows={battery_rows}"
        )
    if len(item_id) > 1 and not bool(np.all(item_id[1:] > item_id[:-1])):
        raise BatteryValidationError("items.npz item_id is not strictly ascending")
    if len(description_index) > 0:
        min_idx = int(description_index.min())
        max_idx = int(description_index.max())
        if min_idx < -1 or max_idx >= vector_chunks.rows:
            raise BatteryValidationError(
                f"items.npz description_index out of bounds: min={min_idx}, max={max_idx}, "
                f"vectors rows={vector_chunks.rows}"
            )

    empty_mask = description_index == -1
    if int(empty_mask.sum()) != int(items_manifest.get("empty_description_count", -1)):
        raise BatteryValidationError(
            f"items.npz -1 count ({int(empty_mask.sum())}) does not match "
            f"empty_description_count ({items_manifest.get('empty_description_count')})"
        )

    emit("Consistency: verifying PostgreSQL PublicItem rows against battery...")
    db_total_count = PublicItem.objects.count()
    battery_qs = PublicItem.objects.filter(modality__in=allowed_modalities).order_by("pk")
    db_battery_count = battery_qs.count()
    if db_battery_count != len(item_id):
        raise BatteryValidationError(
            f"DB count in modalities {allowed_modalities} is {db_battery_count}, "
            f"expected {len(item_id)} from items.npz"
        )

    offset = 0
    batch_buf: list[int] = []
    with transaction.atomic():
        for pk in battery_qs.values_list("pk", flat=True).iterator(chunk_size=pk_check_batch_size):
            batch_buf.append(int(pk))
            if len(batch_buf) >= pk_check_batch_size:
                end = offset + len(batch_buf)
                if not np.array_equal(np.array(batch_buf, dtype=np.int64), item_id[offset:end]):
                    raise BatteryValidationError(
                        f"DB PublicItem pk mismatch against items.npz near offset {offset}"
                    )
                offset = end
                batch_buf.clear()
    if batch_buf:
        end = offset + len(batch_buf)
        if not np.array_equal(np.array(batch_buf, dtype=np.int64), item_id[offset:end]):
            raise BatteryValidationError(
                f"DB PublicItem pk mismatch against items.npz near offset {offset}"
            )
        offset = end

    if offset != len(item_id):
        raise BatteryValidationError(
            f"Streamed {offset} battery PKs from DB, expected {len(item_id)}"
        )

    db_null_count = battery_qs.filter(description__isnull=True).count()
    if db_null_count:
        raise BatteryValidationError(
            f"Found {db_null_count} NULL descriptions in DB battery modalities"
        )

    db_empty_pks = np.array(
        list(battery_qs.filter(description="").order_by("pk").values_list("pk", flat=True)),
        dtype=np.int64,
    )
    expected_empty_pks = item_id[empty_mask]
    if not np.array_equal(db_empty_pks, expected_empty_pks):
        raise BatteryValidationError(
            "Empty description invariant violated: DB empty descriptions (count="
            f"{len(db_empty_pks)}) do not match description_index == -1 (count="
            f"{len(expected_empty_pks)})"
        )

    # Check shared Python normalize_unit invariant for all items in target scope before writing.
    target_qs = PublicItem.objects.all().order_by("pk")
    if resume_after_pk is not None:
        target_qs = target_qs.filter(pk__gt=resume_after_pk)
    if limit is not None:
        target_qs = target_qs[:limit]
    with transaction.atomic():
        unnorm_count = sum(
            1
            for raw_unit, norm_unit in target_qs.values_list("unit", "unit_normalized").iterator(
                chunk_size=50_000
            )
            if not normalize_unit(norm_unit) and normalize_unit(raw_unit)
        )
    if unnorm_count:
        raise BatteryValidationError(
            f"Refusing to index {unnorm_count} item(s) with non-blank unit "
            "and blank unit_normalized"
        )

    emit(
        f"Consistency: sampling {DESCRIPTION_SAMPLE_SIZE:,} non-empty items against "
        "descriptions.jsonl.gz..."
    )
    non_empty_positions = np.flatnonzero(description_index >= 0)
    forced_desc_indices: list[int] = []
    if vector_chunks.rows > 0:
        candidates: list[int] = []
        if len(vector_chunks.arrays) >= 2:
            candidates.extend([vector_chunks.chunk_rows - 1, vector_chunks.chunk_rows])
        last_chunk_first = (len(vector_chunks.arrays) - 1) * vector_chunks.chunk_rows
        last_chunk_last = vector_chunks.rows - 1
        candidates.extend([last_chunk_first, last_chunk_last])
        seen_d: set[int] = set()
        for d in candidates:
            if 0 <= d < vector_chunks.rows and d not in seen_d:
                seen_d.add(d)
                forced_desc_indices.append(d)

    forced_positions: list[int] = []
    for d_idx in forced_desc_indices:
        matches = np.nonzero(description_index == d_idx)[0]
        if len(matches) == 0:
            raise BatteryValidationError(
                f"Required boundary/last-chunk description_index={d_idx} missing from items.npz"
            )
        forced_positions.append(int(matches[0]))

    forced_pos_set = set(forced_positions)
    rng = random.Random(SAMPLE_SEED)
    desc_sample_count = min(DESCRIPTION_SAMPLE_SIZE, len(non_empty_positions))
    remaining_target = max(0, desc_sample_count - len(forced_pos_set))
    remaining_positions = [
        int(pos) for pos in non_empty_positions if int(pos) not in forced_pos_set
    ]
    sampled_remaining = (
        rng.sample(remaining_positions, remaining_target)
        if remaining_target <= len(remaining_positions)
        else remaining_positions
    )
    chosen_positions = sorted([*forced_pos_set, *sampled_remaining])

    sampled_pairs = [(int(item_id[pos]), int(description_index[pos])) for pos in chosen_positions]
    forced_pairs = [(int(item_id[pos]), int(description_index[pos])) for pos in forced_positions]
    needed_desc_indices = {d_idx for _pk, d_idx in sampled_pairs}
    desc_texts = _scan_descriptions_and_verify_content_hash(
        desc_path, desc_manifest, needed_desc_indices
    )

    sampled_pks = [pk for pk, _d_idx in sampled_pairs]
    db_desc_by_pk = dict(
        PublicItem.objects.filter(pk__in=sampled_pks).values_list("pk", "description")
    )
    for pk, d_idx in sampled_pairs:
        db_desc = db_desc_by_pk.get(pk)
        expected_desc = desc_texts[d_idx]
        if db_desc != expected_desc:
            raise BatteryValidationError(
                f"Description mismatch for PublicItem pk={pk} at description_index={d_idx}: "
                f"db={db_desc[:60]!r} vs battery={expected_desc[:60]!r}"
            )

    emit(
        "Preflight: loading embedding model and checking dimensions + "
        f"{SPOT_CHECK_SAMPLE_SIZE}-item vector spot check..."
    )
    model = model_loader()
    if model.dimension != vector_chunks.dim or model.dimension != empty_chunks.dim:
        raise BatteryValidationError(
            f"Model dimension ({model.dimension}) does not match battery vector dim "
            f"(vectors={vector_chunks.dim}, empty={empty_chunks.dim})"
        )

    spot_count = min(SPOT_CHECK_SAMPLE_SIZE, len(sampled_pairs))
    if spot_count > 0:
        forced_pair_set = set(forced_pairs)
        remaining_pairs = [pair for pair in sampled_pairs if pair not in forced_pair_set]
        extra_needed = max(0, spot_count - len(forced_pairs))
        spot_pairs = [
            *forced_pairs,
            *rng.sample(remaining_pairs, min(extra_needed, len(remaining_pairs))),
        ]
        spot_texts = [desc_texts[d_idx] for _pk, d_idx in spot_pairs]
        fresh_vectors = model.embed_passages(spot_texts)
        for (pk, d_idx), fresh_vec in zip(spot_pairs, fresh_vectors, strict=True):
            stored_vec = _lookup_battery_vector(vector_chunks, d_idx)
            cos = _cosine_similarity(np.asarray(fresh_vec, dtype=np.float32), stored_vec)
            if math.isnan(cos) or cos < SPOT_CHECK_MIN_COSINE:
                raise BatteryValidationError(
                    f"Vector spot check failed for PublicItem pk={pk} (description_index={d_idx}): "
                    f"cosine={cos:.6f} < {SPOT_CHECK_MIN_COSINE}"
                )

    emit(
        f"Spot check passed ({len(spot_pairs) if spot_count > 0 else 0}/"
        f"{len(spot_pairs) if spot_count > 0 else 0} vectors >= {SPOT_CHECK_MIN_COSINE} cosine; "
        f"{len(sampled_pairs)} descriptions matched)."
    )

    verified = VerifiedBattery(
        battery_dir=base,
        items_npz_sha256=items_npz_sha256,
        item_id=item_id,
        description_index=description_index,
        allowed_modalities=allowed_modalities,
        battery_rows=battery_rows,
        db_total_count=db_total_count,
        vector_chunks=vector_chunks,
        empty_vector=empty_vector,
    )
    return verified, model


def _status_value(val: Any) -> str:
    if hasattr(val, "value"):
        return str(val.value).lower()
    return str(val).lower()


def _update_queue_length(info: Any) -> int:
    uq = getattr(info, "update_queue", None)
    if uq is None:
        return 0
    return int(getattr(uq, "length", 0) or 0)


def _check_collection_health_and_backpressure(
    *,
    client: Any,
    collection_name: str,
    update_queue_limit: int,
    poll_interval: float,
    timeout_seconds: float,
    emit: Callable[[str], None],
) -> None:
    info = client.get_collection(collection_name)
    status_str = _status_value(getattr(info, "status", ""))
    points_count = int(getattr(info, "points_count", 0) or 0)
    queue_len = _update_queue_length(info)
    emit(
        f"Health check: status={status_str} | points_count={points_count} | "
        f"update_queue={queue_len}"
    )
    if status_str == "red":
        raise BatteryValidationError(
            f"Collection '{collection_name}' health check failed: status=red "
            f"(points_count={points_count}, update_queue={queue_len})"
        )
    if queue_len > update_queue_limit:
        emit(
            f"Backpressure: update_queue={queue_len} exceeds limit={update_queue_limit}; "
            "pausing load until queue drains..."
        )
        deadline = time.monotonic() + timeout_seconds
        while queue_len > update_queue_limit:
            if time.monotonic() >= deadline:
                raise BatteryValidationError(
                    f"Update queue backpressure timed out for '{collection_name}': "
                    f"update_queue={queue_len} > limit={update_queue_limit}"
                )
            time.sleep(poll_interval)
            info = client.get_collection(collection_name)
            status_str = _status_value(getattr(info, "status", ""))
            points_count = int(getattr(info, "points_count", 0) or 0)
            queue_len = _update_queue_length(info)
            emit(
                f"Health check (paused): status={status_str} | "
                f"points_count={points_count} | update_queue={queue_len}"
            )
            if status_str == "red":
                raise BatteryValidationError(
                    f"Collection '{collection_name}' health check failed while paused: "
                    f"status=red (points_count={points_count}, update_queue={queue_len})"
                )


def _wait_for_post_load_collection(
    client: Any,
    collection_name: str,
    *,
    poll_interval: float = 1.0,
    timeout_seconds: float = DEFAULT_POST_LOAD_TIMEOUT_SECONDS,
    wait_progress_interval: float = DEFAULT_WAIT_PROGRESS_INTERVAL_SECONDS,
    log: Callable[[str], None] | None = None,
) -> Any:
    emit = log or (lambda _msg: None)
    start = time.monotonic()
    deadline = start + timeout_seconds
    last_log_time = float("-inf")
    last_state: tuple[str, str] | None = None

    while True:
        info = client.get_collection(collection_name)
        status_str = _status_value(getattr(info, "status", ""))
        opt_str = _status_value(getattr(info, "optimizer_status", ""))
        points_count = int(getattr(info, "points_count", 0) or 0)
        indexed_count = getattr(info, "indexed_vectors_count", None)
        queue_len = _update_queue_length(info)

        if status_str == "red":
            raise BatteryValidationError(
                f"Post-load indexing failed for '{collection_name}': status=red "
                f"(points_count={points_count}, indexed_vectors_count={indexed_count}, "
                f"update_queue={queue_len})"
            )
        if status_str == "green" and opt_str == "ok" and queue_len == 0:
            return info

        now = time.monotonic()
        state_key = (status_str, opt_str)
        if state_key != last_state or now - last_log_time >= wait_progress_interval:
            emit(
                f"Post-load waiting: status={status_str} | optimizer_status={opt_str} | "
                f"indexed_vectors_count={indexed_count} | points_count={points_count} | "
                f"update_queue={queue_len} | elapsed {_format_duration(now - start)}"
            )
            last_log_time = now
            last_state = state_key

        if now >= deadline:
            raise BatteryValidationError(
                f"Post-load indexing check timed out for '{collection_name}': "
                f"status={status_str}, optimizer_status={opt_str}, "
                f"points_count={points_count}, indexed_vectors_count={indexed_count}, "
                f"update_queue={queue_len}"
            )
        time.sleep(poll_interval)


def _supports_wait_kwarg(client: Any) -> bool:
    import inspect

    try:
        sig = inspect.signature(client.upsert)
    except (TypeError, ValueError):  # fmt: skip
        return False
    return "wait" in sig.parameters or any(
        p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()
    )


def verify_collection_post_load(
    *,
    verified: VerifiedBattery,
    model: EmbeddingModel,
    client: Any,
    collection_name: str,
    expected_points_count: int | None = None,
    exact_count_expected: bool = True,
    limit: int | None = None,
    post_load_poll_interval: float = 1.0,
    post_load_timeout_seconds: float = DEFAULT_POST_LOAD_TIMEOUT_SECONDS,
    wait_progress_interval: float = DEFAULT_WAIT_PROGRESS_INTERVAL_SECONDS,
    log: Callable[[str], None] | None = None,
) -> int:
    """Wait for green, check exact Qdrant count against DB, and verify 50 DB-sampled PKs."""
    emit = log or (lambda _msg: None)
    if not client.collection_exists(collection_name):
        raise BatteryValidationError(f"Collection '{collection_name}' does not exist in Qdrant.")

    target_expected = (
        expected_points_count
        if expected_points_count is not None
        else (min(limit, verified.db_total_count) if limit is not None else verified.db_total_count)
    )

    emit("Post-load: waiting for collection indexing and verifying exact points count...")
    info = _wait_for_post_load_collection(
        client,
        collection_name,
        poll_interval=post_load_poll_interval,
        timeout_seconds=post_load_timeout_seconds,
        wait_progress_interval=wait_progress_interval,
        log=emit,
    )

    count_res = client.count(collection_name=collection_name, exact=True)
    exact_count = int(getattr(count_res, "count", 0))
    emit(
        f"Post-load status: green/ok | exact_count={exact_count} | "
        f"points_count={getattr(info, 'points_count', None)} | "
        f"indexed_vectors_count={getattr(info, 'indexed_vectors_count', None)} | "
        f"update_queue={_update_queue_length(info)}"
    )
    count_ok = (
        exact_count == target_expected if exact_count_expected else exact_count >= target_expected
    )
    if not count_ok:
        op = "==" if exact_count_expected else ">="
        raise BatteryValidationError(
            f"Post-load exact count mismatch for '{collection_name}': "
            f"got {exact_count}, expected {op} {target_expected}"
        )

    with transaction.atomic():
        non_battery_pks = np.array(
            list(
                PublicItem.objects.exclude(modality__in=verified.allowed_modalities)
                .order_by("pk")
                .values_list("pk", flat=True)
                .iterator(chunk_size=10_000)
            ),
            dtype=np.int64,
        )
    all_pks = np.union1d(verified.item_id, non_battery_pks)
    scope_pks = all_pks[:limit] if limit is not None else all_pks
    if len(scope_pks) == 0:
        raise BatteryValidationError(
            "Post-load 50-point verification cannot run: 0 PublicItems in DB scope."
        )

    sample_count = min(POST_LOAD_SAMPLE_SIZE, len(scope_pks))
    rng = random.Random(SAMPLE_SEED)
    chosen_offsets = sorted(rng.sample(range(len(scope_pks)), sample_count))
    sample_pks = [int(scope_pks[off]) for off in chosen_offsets]

    emit(f"Post-load: spot-checking {sample_count} DB-sampled points in Qdrant...")
    db_items_by_pk = {
        int(it.pk): it
        for it in PublicItem.objects.filter(pk__in=sample_pks).only(
            "pk",
            "description",
            "unit",
            "unit_normalized",
            "state",
            "published_on",
            "item_kind",
            "modality",
        )
    }
    if len(db_items_by_pk) != len(sample_pks):
        missing_db = sorted(set(sample_pks) - set(db_items_by_pk.keys()))[:5]
        raise BatteryValidationError(
            f"Post-load check failed: sampled DB PKs missing: {missing_db}"
        )

    expected_vec_by_pk: dict[int, np.ndarray] = {}
    fresh_pks: list[int] = []
    fresh_texts: list[str] = []
    item_id = verified.item_id
    desc_idx_arr = verified.description_index
    allowed_set = set(verified.allowed_modalities)
    for pk in sample_pks:
        pos = int(np.searchsorted(item_id, pk, side="left"))
        if pos < len(item_id) and int(item_id[pos]) == pk:
            d_idx = int(desc_idx_arr[pos])
            expected_vec_by_pk[pk] = (
                verified.empty_vector
                if d_idx == -1
                else _lookup_battery_vector(verified.vector_chunks, d_idx)
            )
        else:
            db_item = db_items_by_pk[pk]
            if db_item.modality in allowed_set:
                raise BatteryValidationError(
                    f"Post-load check failed: PublicItem pk={pk} has battery modality "
                    f"{db_item.modality} but is missing from items.npz"
                )
            fresh_pks.append(pk)
            fresh_texts.append(db_item.description)

    if fresh_texts:
        fresh_vectors = model.embed_passages(fresh_texts)
        for pk, fresh_vec in zip(fresh_pks, fresh_vectors, strict=True):
            expected_vec_by_pk[pk] = np.asarray(fresh_vec, dtype=np.float32)

    records = client.retrieve(
        collection_name=collection_name,
        ids=sample_pks,
        with_payload=True,
        with_vectors=True,
    )
    records_by_id = {int(rec.id): rec for rec in records}
    for pk in sample_pks:
        rec = records_by_id.get(pk)
        if rec is None:
            raise BatteryValidationError(
                f"Post-load check failed: pk={pk} missing from Qdrant retrieve()"
            )
        expected_payload = build_public_item_payload(db_items_by_pk[pk])
        if rec.payload != expected_payload:
            raise BatteryValidationError(
                f"Post-load payload mismatch for pk={pk}: "
                f"stored={rec.payload!r} != expected={expected_payload!r}"
            )
        stored_vec = np.asarray(rec.vector, dtype=np.float32)
        cos = _cosine_similarity(stored_vec, expected_vec_by_pk[pk])
        if math.isnan(cos) or cos < POST_LOAD_MIN_COSINE:
            raise BatteryValidationError(
                f"Post-load vector mismatch for pk={pk}: cosine={cos:.8f} < {POST_LOAD_MIN_COSINE}"
            )

    emit(
        f"Post-load verification passed ({sample_count}/{sample_count} points "
        f"matched payload and cosine >= {POST_LOAD_MIN_COSINE})."
    )
    return exact_count


def run_battery_load(
    *,
    verified: VerifiedBattery,
    model: EmbeddingModel,
    client: Any,
    collection_name: str | None = None,
    batch_size: int = 500,
    limit: int | None = None,
    resume_after_pk: int | None = None,
    progress_every: int = 10_000,
    health_check_every: int = DEFAULT_HEALTH_CHECK_EVERY,
    update_queue_limit: int = DEFAULT_UPDATE_QUEUE_LIMIT,
    post_load_poll_interval: float = 1.0,
    post_load_timeout_seconds: float = DEFAULT_POST_LOAD_TIMEOUT_SECONDS,
    wait_progress_interval: float = DEFAULT_WAIT_PROGRESS_INTERVAL_SECONDS,
    log: Callable[[str], None] | None = None,
) -> LoadSummary:
    """Stream all PublicItems, upsert over REST in batches, report progress, and verify."""
    emit = log or (lambda _msg: None)
    target_collection = collection_name or collection_name_for_model(model)

    from semantic_index import create_collection

    create_collection(
        client=client,
        collection_name=target_collection,
        vector_size=model.dimension,
        distance=models.Distance.COSINE,
    )

    qs = PublicItem.objects.all().order_by("pk")
    if resume_after_pk is not None:
        qs = qs.filter(pk__gt=resume_after_pk)
    if limit is not None:
        total_target = min(limit, qs.count())
        qs = qs[:limit]
    else:
        total_target = qs.count()

    qs = qs.only(
        "pk",
        "description",
        "modality",
        "unit",
        "unit_normalized",
        "state",
        "published_on",
        "item_kind",
    )

    item_id = verified.item_id
    desc_idx_arr = verified.description_index
    battery_len = len(item_id)
    allowed_set = set(verified.allowed_modalities)
    pos = (
        int(np.searchsorted(item_id, resume_after_pk + 1, side="left"))
        if resume_after_pk is not None
        else 0
    )
    empty_vec_list = verified.empty_vector.tolist()
    supports_wait = _supports_wait_kwarg(client)

    battery_points = 0
    empty_points = 0
    fresh_points = 0
    loaded_count = 0
    last_pk: int | None = None
    next_progress_mark = progress_every if progress_every > 0 else total_target + 1
    next_health_mark = health_check_every if health_check_every > 0 else total_target + 1
    start_time = time.monotonic()

    pending_entries: list[tuple[PublicItem, np.ndarray | None, dict[str, Any]]] = []
    pending_fresh_positions: list[int] = []
    pending_fresh_texts: list[str] = []

    def _flush_pending(*, wait: bool) -> None:
        nonlocal loaded_count, last_pk, next_progress_mark, next_health_mark
        if not pending_entries:
            return

        if pending_fresh_texts:
            fresh_vectors = model.embed_passages(pending_fresh_texts)
            for batch_idx, fresh_vec in zip(pending_fresh_positions, fresh_vectors, strict=True):
                item, _vec, payload = pending_entries[batch_idx]
                pending_entries[batch_idx] = (
                    item,
                    np.asarray(fresh_vec, dtype=np.float32),
                    payload,
                )

        points: list[models.PointStruct] = []
        for item, vec_arr, payload in pending_entries:
            assert vec_arr is not None
            vec_list = empty_vec_list if vec_arr is verified.empty_vector else vec_arr.tolist()
            points.append(
                models.PointStruct(
                    id=int(item.pk),
                    vector=vec_list,
                    payload=payload,
                )
            )

        if supports_wait:
            client.upsert(collection_name=target_collection, points=points, wait=wait)
        else:
            client.upsert(collection_name=target_collection, points=points)

        loaded_count += len(pending_entries)
        last_pk = int(pending_entries[-1][0].pk)

        pending_entries.clear()
        pending_fresh_positions.clear()
        pending_fresh_texts.clear()

        if progress_every > 0 and loaded_count >= next_progress_mark:
            elapsed = max(time.monotonic() - start_time, 1e-6)
            rate = loaded_count / elapsed
            remaining = max(0, total_target - loaded_count)
            eta = remaining / rate if rate > 0 else 0.0
            pct = (100.0 * loaded_count / total_target) if total_target > 0 else 100.0
            emit(
                f"Progress: {loaded_count}/{total_target} points ({pct:.1f}%) | "
                f"last_pk={last_pk} | {rate:,.1f} pts/s | "
                f"elapsed {_format_duration(elapsed)} | ETA {_format_duration(eta)}"
            )
            while next_progress_mark <= loaded_count:
                next_progress_mark += progress_every

        if health_check_every > 0 and loaded_count >= next_health_mark:
            _check_collection_health_and_backpressure(
                client=client,
                collection_name=target_collection,
                update_queue_limit=update_queue_limit,
                poll_interval=post_load_poll_interval,
                timeout_seconds=post_load_timeout_seconds,
                emit=emit,
            )
            while next_health_mark <= loaded_count:
                next_health_mark += health_check_every

    cursor_chunk = min(max(batch_size, 2000), 10_000)
    with transaction.atomic():
        for item in qs.iterator(chunk_size=cursor_chunk):
            pk = int(item.pk)
            while pos < battery_len and int(item_id[pos]) < pk:
                pos += 1

            payload = build_public_item_payload(item)
            if pos < battery_len and int(item_id[pos]) == pk:
                d_idx = int(desc_idx_arr[pos])
                pos += 1
                if d_idx == -1:
                    vec_arr: np.ndarray | None = verified.empty_vector
                    empty_points += 1
                else:
                    vec_arr = _lookup_battery_vector(verified.vector_chunks, d_idx)
                    battery_points += 1
                pending_entries.append((item, vec_arr, payload))
            else:
                if item.modality in allowed_set:
                    raise BatteryValidationError(
                        f"PublicItem pk={pk} has battery modality {item.modality} "
                        "but is missing from items.npz"
                    )
                pending_fresh_positions.append(len(pending_entries))
                pending_fresh_texts.append(item.description)
                pending_entries.append((item, None, payload))
                fresh_points += 1

            if len(pending_entries) >= batch_size:
                is_final_exact = loaded_count + len(pending_entries) >= total_target
                _flush_pending(wait=is_final_exact)

    _flush_pending(wait=True)

    elapsed = max(time.monotonic() - start_time, 1e-6)
    rate = loaded_count / elapsed if loaded_count > 0 else 0.0
    if loaded_count > 0 and (progress_every <= 0 or loaded_count % progress_every != 0):
        emit(
            f"Progress: {loaded_count}/{total_target} points (100.0%) | "
            f"last_pk={last_pk} | {rate:,.1f} pts/s | "
            f"elapsed {_format_duration(elapsed)} | ETA 0:00:00"
        )

    is_full_run = limit is None and resume_after_pk is None
    if is_full_run:
        expected_fresh = verified.db_total_count - verified.battery_rows
        if fresh_points != expected_fresh:
            raise BatteryValidationError(
                f"Fresh embedding count mismatch: got {fresh_points}, expected {expected_fresh} "
                f"(db_total={verified.db_total_count} - battery_rows={verified.battery_rows})"
            )

    emit(
        "Load summary:\n"
        f"  Collection: {target_collection}\n"
        f"  items.npz sha256: {verified.items_npz_sha256}\n"
        f"  From battery: {battery_points}\n"
        f"  From empty: {empty_points}\n"
        f"  From fresh: {fresh_points}\n"
        f"  Total loaded: {loaded_count}\n"
        f"  Throughput: {rate:,.1f} pts/s ({elapsed:.2f}s)"
    )

    if is_full_run or resume_after_pk is not None and limit is None:
        expected_points = verified.db_total_count
        exact_expected = True
        verify_limit: int | None = None
    elif limit is not None and resume_after_pk is None:
        expected_points = loaded_count
        exact_expected = True
        verify_limit = limit
    else:
        expected_points = loaded_count
        exact_expected = False
        verify_limit = None

    verify_collection_post_load(
        verified=verified,
        model=model,
        client=client,
        collection_name=target_collection,
        expected_points_count=expected_points,
        exact_count_expected=exact_expected,
        limit=verify_limit,
        post_load_poll_interval=post_load_poll_interval,
        post_load_timeout_seconds=post_load_timeout_seconds,
        wait_progress_interval=wait_progress_interval,
        log=emit,
    )

    return LoadSummary(
        collection_name=target_collection,
        battery_points=battery_points,
        empty_points=empty_points,
        fresh_points=fresh_points,
        total_loaded=loaded_count,
        elapsed_seconds=elapsed,
        points_per_second=rate,
    )
