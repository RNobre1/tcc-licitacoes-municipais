"""Streaming export of distinct public item descriptions."""

import gzip
import hashlib
import json
import os
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import BinaryIO, Protocol

from django.db import transaction
from django.db.models.functions import Collate

from evaluation.benchmark import ALLOWED_MODALITIES
from ingestion.models import PublicItem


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
