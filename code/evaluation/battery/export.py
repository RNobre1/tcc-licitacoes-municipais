"""Streaming export of distinct public item descriptions, item index, and query texts."""

import gzip
import hashlib
import json
import os
import random
from array import array
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, BinaryIO, Protocol

import numpy as np
from django.db import connection, transaction
from django.db.models import Q
from django.db.models.functions import Collate

from evaluation.benchmark import ALLOWED_MODALITIES
from ingestion.models import PublicItem

DEFAULT_BATTERY_DIR = Path.home() / ".local" / "share" / "preparatory-phase-support" / "battery"
DEFAULT_DESCRIPTIONS_PATH = DEFAULT_BATTERY_DIR / "descriptions.jsonl.gz"
DEFAULT_ITEMS_INDEX_PATH = DEFAULT_BATTERY_DIR / "items.npz"
DEFAULT_QUERIES_PATH = DEFAULT_BATTERY_DIR / "queries.jsonl.gz"


class _Hasher(Protocol):
    def update(self, data: bytes, /) -> None: ...


class _HashingWriter:
    """Binary file-object wrapper that updates a SHA-256 hasher on write."""

    def __init__(self, target: BinaryIO, hasher: _Hasher) -> None:
        self._target = target
        self._hasher = hasher

    def write(self, data: bytes | bytearray | memoryview) -> int:
        raw = bytes(data) if not isinstance(data, bytes) else data
        self._hasher.update(raw)
        return self._target.write(raw)

    def flush(self) -> None:
        self._target.flush()

    def tell(self) -> int:
        return self._target.tell()


def export_public_descriptions(
    output_path: Path | str,
    *,
    overwrite: bool = False,
    progress_fn: Callable[[str], None] | None = None,
    progress_every: int = 500_000,
    chunk_size: int = 10_000,
) -> int:
    """Export distinct PublicItem descriptions sorted by C collation to a gzip JSONL file."""
    out_path = Path(output_path)
    if out_path.exists() and not overwrite:
        raise FileExistsError(f"Output file already exists: {out_path}")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = Path(f"{out_path}.tmp")
    manifest_path = Path(f"{out_path}.manifest.json")
    manifest_tmp_path = Path(f"{manifest_path}.tmp")

    file_hasher = hashlib.sha256()
    content_hasher = hashlib.sha256()

    queryset = (
        PublicItem.objects.filter(modality__in=ALLOWED_MODALITIES)
        .exclude(description="")
        .annotate(desc_c=Collate("description", "C"))
        .values_list("desc_c", flat=True)
        .distinct()
        .order_by("desc_c")
    )

    row_count = 0
    try:
        with open(tmp_path, "wb") as raw_fh:
            hashing_writer = _HashingWriter(raw_fh, file_hasher)
            with (
                gzip.GzipFile(filename="", mode="wb", fileobj=hashing_writer, mtime=0) as gz,
                transaction.atomic(),
            ):
                for row_idx, description in enumerate(queryset.iterator(chunk_size=chunk_size)):
                    line = json.dumps({"i": row_idx, "t": description}, ensure_ascii=False) + "\n"
                    line_bytes = line.encode("utf-8")
                    content_hasher.update(line_bytes)
                    gz.write(line_bytes)
                    row_count = row_idx + 1
                    if (
                        progress_fn is not None
                        and progress_every > 0
                        and row_count % progress_every == 0
                    ):
                        progress_fn(f"Exported {row_count} distinct descriptions...")
            raw_fh.flush()

        os.replace(tmp_path, out_path)

        manifest = {
            "format": 1,
            "rows": row_count,
            "file_sha256": file_hasher.hexdigest(),
            "content_sha256": content_hasher.hexdigest(),
            "source": (
                f"{PublicItem._meta.db_table} "
                f"WHERE modality IN {tuple(ALLOWED_MODALITIES)} AND description <> ''"
            ),
            "order": 'description COLLATE "C" ascending',
            "created_at": datetime.now(UTC).isoformat(),
        }
        manifest_tmp_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        os.replace(manifest_tmp_path, manifest_path)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        manifest_tmp_path.unlink(missing_ok=True)
        raise

    if progress_fn is not None:
        progress_fn(f"Export complete: {row_count} distinct descriptions written to {out_path}.")
    return row_count


def _verify_sample_against_descriptions(
    *,
    desc_path: Path,
    item_id_arr: np.ndarray,
    desc_idx_arr: np.ndarray,
    expected_desc_rows: int,
    sample_size: int,
    seed: int,
) -> tuple[int, int]:
    """Verify a deterministic sample of description_index values against gzip and DB."""
    if expected_desc_rows == 0 or len(item_id_arr) == 0:
        return 0, 0

    n_distinct_to_sample = min(sample_size, expected_desc_rows)
    rng = random.Random(seed)
    sampled_desc_indices = sorted(rng.sample(range(expected_desc_rows), n_distinct_to_sample))

    target_arr = np.array(sampled_desc_indices, dtype=np.int32)
    match_positions = np.flatnonzero(np.isin(desc_idx_arr, target_arr))

    desc_to_item: dict[int, int] = {}
    for pos in match_positions:
        d_idx = int(desc_idx_arr[pos])
        if d_idx not in desc_to_item:
            desc_to_item[d_idx] = int(item_id_arr[pos])
            if len(desc_to_item) == len(sampled_desc_indices):
                break

    if len(desc_to_item) != len(sampled_desc_indices):
        raise ValueError(
            f"Sample verification failed: matched {len(desc_to_item)} of "
            f"{len(sampled_desc_indices)} sampled description indices"
        )

    needed_indices = set(desc_to_item.keys())
    gz_texts: dict[int, str] = {}
    with gzip.open(desc_path, "rt", encoding="utf-8", newline="\n") as fh:
        for row_idx, line in enumerate(fh):
            if row_idx in needed_indices:
                obj = json.loads(line)
                if obj.get("i") != row_idx:
                    raise ValueError(
                        f"Descriptions file row mismatch at line {row_idx}: got i={obj.get('i')!r}"
                    )
                gz_texts[row_idx] = str(obj["t"])
                if len(gz_texts) == len(needed_indices):
                    break

    if len(gz_texts) != len(needed_indices):
        raise ValueError(
            f"Descriptions file ended early during sample verification: "
            f"found {len(gz_texts)} of {len(needed_indices)} indices"
        )

    sampled_item_ids = list(desc_to_item.values())
    db_descriptions = dict(
        PublicItem.objects.filter(pk__in=sampled_item_ids).values_list("pk", "description")
    )
    if len(db_descriptions) != len(sampled_item_ids):
        raise ValueError(
            f"Sample verification failed: loaded {len(db_descriptions)} of "
            f"{len(sampled_item_ids)} items from database"
        )

    for d_idx, item_id in desc_to_item.items():
        if db_descriptions[item_id] != gz_texts[d_idx]:
            raise ValueError(
                f"Description index mismatch at description_index={d_idx}, item_id={item_id}"
            )

    return len(desc_to_item), len(sampled_desc_indices)


def export_public_items_index(
    output_path: Path | str = DEFAULT_ITEMS_INDEX_PATH,
    *,
    descriptions_path: Path | str = DEFAULT_DESCRIPTIONS_PATH,
    overwrite: bool = False,
    sample_size: int = 1000,
    seed: int = 42,
    progress_fn: Callable[[str], None] | None = None,
    progress_every: int = 1_000_000,
    chunk_size: int = 50_000,
) -> dict[str, Any]:
    """Export PublicItem metadata mapped to description_index in descriptions.jsonl.gz."""
    if sample_size <= 0:
        raise ValueError("sample_size must be positive")

    desc_path = Path(descriptions_path)
    desc_manifest_path = Path(f"{desc_path}.manifest.json")
    if not desc_path.is_file():
        raise FileNotFoundError(f"Descriptions file does not exist: {desc_path}")
    if not desc_manifest_path.is_file():
        raise FileNotFoundError(f"Descriptions manifest does not exist: {desc_manifest_path}")

    desc_manifest = json.loads(desc_manifest_path.read_text(encoding="utf-8"))
    expected_desc_rows = int(desc_manifest["rows"])
    desc_content_sha256 = str(desc_manifest["content_sha256"])

    out_path = Path(output_path)
    if out_path.exists() and not overwrite:
        raise FileExistsError(f"Output file already exists: {out_path}")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = Path(f"{out_path}.tmp")
    manifest_path = Path(f"{out_path}.manifest.json")
    manifest_tmp_path = Path(f"{manifest_path}.tmp")

    empty_description_count = (
        PublicItem.objects.filter(modality__in=ALLOWED_MODALITIES)
        .filter(Q(description="") | Q(description__isnull=True))
        .count()
    )

    table_name = connection.ops.quote_name(PublicItem._meta.db_table)
    sql = (
        "SELECT "
        "id, "
        '(DENSE_RANK() OVER (ORDER BY description COLLATE "C") - 1)::integer AS desc_idx, '
        "(published_on - DATE '1970-01-01')::integer AS pub_days, "
        "modality::smallint "
        f"FROM {table_name} "
        "WHERE modality = ANY(%s) "
        "AND description IS NOT NULL "
        "AND description <> '' "
        "ORDER BY id ASC"
    )

    item_ids = array("q")
    desc_indices = array("i")
    published_days = array("i")
    modalities = array("b")
    seen_desc = np.zeros(expected_desc_rows, dtype=bool)
    row_count = 0

    try:
        connection.ensure_connection()
        with (
            transaction.atomic(),
            connection.connection.cursor(name="export_public_items_index") as cur,
        ):
            cur.itersize = chunk_size
            cur.execute(sql, [list(ALLOWED_MODALITIES)])
            for item_id, desc_idx, pub_days, mod in cur:
                if desc_idx < 0 or desc_idx >= expected_desc_rows:
                    raise ValueError(
                        f"Description index mismatch: SQL produced index {desc_idx}, "
                        f"but descriptions manifest has rows={expected_desc_rows}"
                    )
                seen_desc[desc_idx] = True
                item_ids.append(int(item_id))
                desc_indices.append(int(desc_idx))
                published_days.append(int(pub_days))
                modalities.append(int(mod))
                row_count += 1
                if (
                    progress_fn is not None
                    and progress_every > 0
                    and row_count % progress_every == 0
                ):
                    progress_fn(f"Indexed {row_count} public items...")

        distinct_desc_count = int(seen_desc.sum())
        del seen_desc
        if distinct_desc_count != expected_desc_rows:
            raise ValueError(
                f"Distinct description_index count ({distinct_desc_count}) does not match "
                f"descriptions manifest rows ({expected_desc_rows})"
            )

        item_id_arr = np.frombuffer(item_ids, dtype=np.int64).copy()
        del item_ids
        desc_idx_arr = np.frombuffer(desc_indices, dtype=np.int32).copy()
        del desc_indices
        published_arr = np.frombuffer(published_days, dtype=np.int32).copy()
        del published_days
        modality_arr = np.frombuffer(modalities, dtype=np.int8).copy()
        del modalities

        sample_checked, sample_distinct_checked = _verify_sample_against_descriptions(
            desc_path=desc_path,
            item_id_arr=item_id_arr,
            desc_idx_arr=desc_idx_arr,
            expected_desc_rows=expected_desc_rows,
            sample_size=sample_size,
            seed=seed,
        )

        with open(tmp_path, "wb") as npz_fh:
            np.savez(
                npz_fh,
                item_id=item_id_arr,
                description_index=desc_idx_arr,
                published_on=published_arr,
                modality=modality_arr,
            )
            npz_fh.flush()
        os.replace(tmp_path, out_path)

        manifest = {
            "format": 1,
            "rows": row_count,
            "distinct_description_index_count": distinct_desc_count,
            "descriptions_rows": expected_desc_rows,
            "descriptions_content_sha256": desc_content_sha256,
            "empty_description_count": empty_description_count,
            "sample_seed": seed,
            "sample_checked": sample_checked,
            "sample_distinct_indices_checked": sample_distinct_checked,
            "sample_mismatches": 0,
            "dtypes": {
                "item_id": "int64",
                "description_index": "int32",
                "published_on": "int32",
                "modality": "int8",
            },
            "allowed_modalities": list(ALLOWED_MODALITIES),
            "order": "item_id ascending",
            "created_at": datetime.now(UTC).isoformat(),
        }
        manifest_tmp_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        os.replace(manifest_tmp_path, manifest_path)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        manifest_tmp_path.unlink(missing_ok=True)
        raise

    if progress_fn is not None:
        progress_fn(
            f"Export complete: {row_count} items ({distinct_desc_count} distinct descriptions, "
            f"empty_description_count={empty_description_count}) written to {out_path}."
        )
    return manifest


def write_queries_jsonl_gz(
    items: Sequence[dict[str, Any]],
    output_path: Path | str = DEFAULT_QUERIES_PATH,
    *,
    overwrite: bool = True,
) -> dict[str, Any]:
    """Write query texts in deterministic item_id order to gzip JSONL matching vectors.py schema."""
    if not items:
        raise ValueError("Cannot write queries file for empty item list")

    ordered = sorted(items, key=lambda item: str(item["item_id"]))
    item_ids = [str(item["item_id"]) for item in ordered]
    if len(set(item_ids)) != len(item_ids):
        raise ValueError("Duplicate item_id entries detected when exporting queries")

    out_path = Path(output_path)
    if out_path.exists() and not overwrite:
        raise FileExistsError(f"Output file already exists: {out_path}")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = Path(f"{out_path}.tmp")
    manifest_path = Path(f"{out_path}.manifest.json")
    manifest_tmp_path = Path(f"{manifest_path}.tmp")

    file_hasher = hashlib.sha256()
    content_hasher = hashlib.sha256()

    try:
        with open(tmp_path, "wb") as raw_fh:
            hashing_writer = _HashingWriter(raw_fh, file_hasher)
            with gzip.GzipFile(filename="", mode="wb", fileobj=hashing_writer, mtime=0) as gz:
                for row_idx, item in enumerate(ordered):
                    line = (
                        json.dumps(
                            {"i": row_idx, "t": str(item.get("description", ""))},
                            ensure_ascii=False,
                        )
                        + "\n"
                    )
                    line_bytes = line.encode("utf-8")
                    content_hasher.update(line_bytes)
                    gz.write(line_bytes)
            raw_fh.flush()

        os.replace(tmp_path, out_path)

        manifest = {
            "format": 1,
            "rows": len(ordered),
            "file_sha256": file_hasher.hexdigest(),
            "content_sha256": content_hasher.hexdigest(),
            "item_ids": item_ids,
            "order": "item_id ascending",
            "created_at": datetime.now(UTC).isoformat(),
        }
        manifest_tmp_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        os.replace(manifest_tmp_path, manifest_path)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        manifest_tmp_path.unlink(missing_ok=True)
        raise

    return manifest
