"""Streaming export of distinct public item descriptions, item index, and query texts."""

import gzip
import hashlib
import json
import math
import os
import random
from array import array
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, BinaryIO, Protocol

import numpy as np
from django.db import connection, transaction
from django.db.models.functions import Collate

from evaluation.benchmark import (
    ALLOWED_MODALITIES,
    _normalized_candidate_unit,
    resolve_candidate_price,
)
from ingestion.models import PublicItem

DEFAULT_BATTERY_DIR = Path.home() / ".local" / "share" / "preparatory-phase-support" / "battery"
DEFAULT_DESCRIPTIONS_PATH = DEFAULT_BATTERY_DIR / "descriptions.jsonl.gz"
DEFAULT_ITEMS_INDEX_PATH = DEFAULT_BATTERY_DIR / "items.npz"
DEFAULT_QUERIES_PATH = DEFAULT_BATTERY_DIR / "queries.jsonl.gz"
DEFAULT_EMPTY_PASSAGE_PATH = DEFAULT_BATTERY_DIR / "empty_passage.jsonl.gz"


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


def _count_null_descriptions() -> int:
    return PublicItem.objects.filter(
        modality__in=ALLOWED_MODALITIES,
        description__isnull=True,
    ).count()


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
    if len(item_id_arr) == 0:
        return 0, 0

    checked_non_empty = 0
    distinct_checked = 0

    if expected_desc_rows > 0:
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
                            f"Descriptions row mismatch at line {row_idx}: got {obj.get('i')!r}"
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

        checked_non_empty = len(desc_to_item)
        distinct_checked = len(sampled_desc_indices)

    empty_positions = np.flatnonzero(desc_idx_arr == -1)
    if empty_positions.size > 0:
        check_empty_ids = item_id_arr[empty_positions[:sample_size]].astype(int).tolist()
        db_empty = dict(
            PublicItem.objects.filter(pk__in=check_empty_ids).values_list("pk", "description")
        )
        if len(db_empty) != len(check_empty_ids):
            raise ValueError("Sample verification failed for empty-description items")
        for item_id in check_empty_ids:
            if db_empty[item_id] != "":
                raise ValueError(
                    f"Empty description sentinel mismatch for item_id={item_id}: "
                    "non-empty in database"
                )

    return checked_non_empty, distinct_checked


def _verify_sample_price_and_unit(
    *,
    item_id_arr: np.ndarray,
    price_arr: np.ndarray,
    unit_arr: np.ndarray,
    unit_vocab: Sequence[str],
    sample_size: int,
    seed: int,
) -> int:
    """Verify exported price and unit on a deterministic item sample against DB model methods."""
    if len(item_id_arr) == 0:
        return 0

    n_to_sample = min(sample_size, len(item_id_arr))
    rng = random.Random(seed)
    sampled_positions = sorted(rng.sample(range(len(item_id_arr)), n_to_sample))
    sampled_item_ids = [int(item_id_arr[pos]) for pos in sampled_positions]

    db_items = {
        item.pk: item
        for item in PublicItem.objects.filter(pk__in=sampled_item_ids).only(
            "pk",
            "awarded_unit_price",
            "estimated_unit_price",
            "secret_budget",
            "unit",
            "unit_normalized",
        )
    }
    if len(db_items) != len(sampled_item_ids):
        raise ValueError(
            f"Price/unit sample verification failed: loaded {len(db_items)} of "
            f"{len(sampled_item_ids)} items from database"
        )

    for pos in sampled_positions:
        item_id = int(item_id_arr[pos])
        db_item = db_items[item_id]

        expected_price = resolve_candidate_price(db_item, prefer_awarded=True)
        actual_price = float(price_arr[pos])
        if expected_price is None:
            if not math.isnan(actual_price):
                raise ValueError(
                    f"Price mismatch for item_id={item_id}: expected NaN, got {actual_price!r}"
                )
        else:
            expected_price_f = float(expected_price)
            if math.isnan(actual_price) or actual_price != expected_price_f:
                raise ValueError(
                    f"Price mismatch for item_id={item_id}: expected {expected_price_f!r}, "
                    f"got {actual_price!r}"
                )

        expected_unit = _normalized_candidate_unit(db_item)
        unit_code = int(unit_arr[pos])
        if unit_code < 0 or unit_code >= len(unit_vocab) or unit_vocab[unit_code] != expected_unit:
            actual_unit = (
                unit_vocab[unit_code] if 0 <= unit_code < len(unit_vocab) else f"<code:{unit_code}>"
            )
            raise ValueError(
                f"Unit mismatch for item_id={item_id}: expected {expected_unit!r}, "
                f"got {actual_unit!r}"
            )

    return n_to_sample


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
    """Export PublicItem metadata mapped to description_index (-1 for empty) in items.npz."""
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

    null_description_count = _count_null_descriptions()
    if null_description_count > 0:
        raise ValueError(
            f"Refusing export: found {null_description_count} PublicItem row(s) with NULL "
            f"description in ALLOWED_MODALITIES={ALLOWED_MODALITIES}"
        )

    empty_description_count = PublicItem.objects.filter(
        modality__in=ALLOWED_MODALITIES,
        description="",
    ).count()

    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = Path(f"{out_path}.tmp")
    manifest_path = Path(f"{out_path}.manifest.json")
    manifest_tmp_path = Path(f"{manifest_path}.tmp")

    # Under C collation, "" always sorts strictly before every non-empty description (rank 1).
    # Subtracting 2 when empty descriptions exist gives -1 to "" and 0..rows-1 to non-empty rows.
    rank_offset = 2 if empty_description_count > 0 else 1

    table_name = connection.ops.quote_name(PublicItem._meta.db_table)
    sql = (
        "SELECT "
        "id, "
        '(DENSE_RANK() OVER (ORDER BY description COLLATE "C") - %s)::integer AS desc_idx, '
        "(published_on - DATE '1970-01-01')::integer AS pub_days, "
        "modality::smallint, "
        "CASE "
        "WHEN secret_budget THEN NULL::double precision "
        "WHEN awarded_unit_price IS NOT NULL AND awarded_unit_price > 0 "
        "THEN awarded_unit_price::double precision "
        "WHEN estimated_unit_price IS NOT NULL AND estimated_unit_price > 0 "
        "THEN estimated_unit_price::double precision "
        "ELSE NULL::double precision "
        "END AS resolved_price, "
        "unit_normalized, "
        "unit "
        f"FROM {table_name} "
        "WHERE modality = ANY(%s) "
        "AND description IS NOT NULL "
        "ORDER BY id ASC"
    )

    item_ids = array("q")
    desc_indices = array("i")
    published_days = array("i")
    modalities = array("b")
    prices = array("d")
    unit_codes = array("i")
    raw_unit_cache: dict[tuple[str, str], int] = {}
    norm_unit_to_temp: dict[str, int] = {}
    temp_vocab: list[str] = []

    seen_desc = np.zeros(expected_desc_rows, dtype=bool)
    observed_empty_count = 0
    row_count = 0

    try:
        connection.ensure_connection()
        with (
            transaction.atomic(),
            connection.connection.cursor(name="export_public_items_index") as cur,
        ):
            cur.itersize = chunk_size
            cur.execute(sql, [rank_offset, list(ALLOWED_MODALITIES)])
            for item_id, desc_idx, pub_days, mod, resolved_price, unit_norm_raw, unit_raw in cur:
                d_idx = int(desc_idx)
                if d_idx == -1:
                    observed_empty_count += 1
                elif d_idx < -1 or d_idx >= expected_desc_rows:
                    raise ValueError(
                        f"Description index mismatch: SQL produced index {d_idx}, "
                        f"but descriptions manifest has rows={expected_desc_rows}"
                    )
                else:
                    seen_desc[d_idx] = True

                raw_key = (
                    "" if unit_norm_raw is None else str(unit_norm_raw),
                    "" if unit_raw is None else str(unit_raw),
                )
                u_code = raw_unit_cache.get(raw_key)
                if u_code is None:
                    norm_unit = _normalized_candidate_unit(
                        {"unit_normalized": raw_key[0], "unit": raw_key[1]}
                    )
                    u_code = norm_unit_to_temp.get(norm_unit)
                    if u_code is None:
                        u_code = len(temp_vocab)
                        norm_unit_to_temp[norm_unit] = u_code
                        temp_vocab.append(norm_unit)
                    raw_unit_cache[raw_key] = u_code

                item_ids.append(int(item_id))
                desc_indices.append(d_idx)
                published_days.append(int(pub_days))
                modalities.append(int(mod))
                prices.append(math.nan if resolved_price is None else float(resolved_price))
                unit_codes.append(u_code)
                row_count += 1
                if (
                    progress_fn is not None
                    and progress_every > 0
                    and row_count % progress_every == 0
                ):
                    progress_fn(f"Indexed {row_count} public items...")

        if observed_empty_count != empty_description_count:
            raise ValueError(
                f"Observed empty description count ({observed_empty_count}) does not match "
                f"pre-count ({empty_description_count})"
            )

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
        price_arr = np.frombuffer(prices, dtype=np.float64).copy()
        del prices

        unit_vocab = sorted(temp_vocab)
        sorted_pos = {u: idx for idx, u in enumerate(unit_vocab)}
        raw_unit_arr = np.frombuffer(unit_codes, dtype=np.int32)
        if temp_vocab:
            remap = np.array([sorted_pos[u] for u in temp_vocab], dtype=np.int32)
            unit_arr = remap[raw_unit_arr]
        else:
            unit_arr = raw_unit_arr.copy()
        del unit_codes, raw_unit_arr

        sample_checked, sample_distinct_checked = _verify_sample_against_descriptions(
            desc_path=desc_path,
            item_id_arr=item_id_arr,
            desc_idx_arr=desc_idx_arr,
            expected_desc_rows=expected_desc_rows,
            sample_size=sample_size,
            seed=seed,
        )
        price_unit_sample_checked = _verify_sample_price_and_unit(
            item_id_arr=item_id_arr,
            price_arr=price_arr,
            unit_arr=unit_arr,
            unit_vocab=unit_vocab,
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
                price=price_arr,
                unit=unit_arr,
            )
            npz_fh.flush()
        os.replace(tmp_path, out_path)

        manifest = {
            "format": 2,
            "rows": row_count,
            "distinct_description_index_count": distinct_desc_count,
            "descriptions_rows": expected_desc_rows,
            "descriptions_content_sha256": desc_content_sha256,
            "empty_description_count": empty_description_count,
            "null_description_count": null_description_count,
            "sample_seed": seed,
            "sample_checked": sample_checked,
            "sample_distinct_indices_checked": sample_distinct_checked,
            "sample_mismatches": 0,
            "price_unit_sample_checked": price_unit_sample_checked,
            "price_unit_sample_mismatches": 0,
            "price_rule": "resolve_candidate_price(prefer_awarded=True)",
            "unit_rule": "_normalized_candidate_unit",
            "unit_vocab": unit_vocab,
            "unit_vocab_size": len(unit_vocab),
            "dtypes": {
                "item_id": "int64",
                "description_index": "int32",
                "published_on": "int32",
                "modality": "int8",
                "price": "float64",
                "unit": "int32",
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
            f"empty_description_count={empty_description_count}, "
            f"null_description_count={null_description_count}, "
            f"unit_vocab_size={len(unit_vocab)}) written to {out_path}."
        )
    return manifest


def write_empty_passage_jsonl_gz(
    output_path: Path | str = DEFAULT_EMPTY_PASSAGE_PATH,
    *,
    overwrite: bool = True,
) -> dict[str, Any]:
    """Write the one-row empty passage JSONL (`{"i": 0, "t": ""}`) for vectors.py encoding."""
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
                line_bytes = (json.dumps({"i": 0, "t": ""}, ensure_ascii=False) + "\n").encode(
                    "utf-8"
                )
                content_hasher.update(line_bytes)
                gz.write(line_bytes)
            raw_fh.flush()

        os.replace(tmp_path, out_path)

        manifest = {
            "format": 1,
            "rows": 1,
            "file_sha256": file_hasher.hexdigest(),
            "content_sha256": content_hasher.hexdigest(),
            "created_at": datetime.now(UTC).isoformat(),
        }
        manifest_tmp_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        os.replace(manifest_tmp_path, manifest_path)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        manifest_tmp_path.unlink(missing_ok=True)
        raise

    return manifest


def write_queries_jsonl_gz(
    items: Sequence[dict[str, Any]],
    output_path: Path | str = DEFAULT_QUERIES_PATH,
    *,
    empty_passage_output: Path | str | None = None,
    overwrite: bool = True,
) -> dict[str, Any]:
    """Write query texts sorted by item_id plus empty_passage.jsonl.gz matching vectors.py."""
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

        empty_path = (
            Path(empty_passage_output)
            if empty_passage_output is not None
            else out_path.parent / "empty_passage.jsonl.gz"
        )
        empty_manifest = write_empty_passage_jsonl_gz(empty_path, overwrite=overwrite)

        manifest = {
            "format": 1,
            "rows": len(ordered),
            "file_sha256": file_hasher.hexdigest(),
            "content_sha256": content_hasher.hexdigest(),
            "item_ids": item_ids,
            "order": "item_id ascending",
            "empty_passage_path": str(empty_path),
            "empty_passage_file_sha256": empty_manifest["file_sha256"],
            "created_at": datetime.now(UTC).isoformat(),
        }
        manifest_tmp_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        os.replace(manifest_tmp_path, manifest_path)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        manifest_tmp_path.unlink(missing_ok=True)
        raise

    return manifest
