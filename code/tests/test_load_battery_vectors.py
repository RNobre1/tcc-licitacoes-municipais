from __future__ import annotations

import gzip
import hashlib
import io
import json
from datetime import date
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

import numpy as np
import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from qdrant_client import models

from ingestion.models import PublicItem
from ingestion.units import normalize_unit
from semantic_index.battery_loader import (
    BatteryValidationError,
    run_battery_load,
    verify_and_prepare_battery,
)
from semantic_index.embedding import collection_name_for_model
from semantic_index.indexing import build_public_item_payload
from semantic_index.system_model import SYSTEM_EMBEDDING_MODEL


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _deterministic_embed(texts: list[str], dim: int = 16) -> np.ndarray:
    rows = []
    for text in texts:
        digest = hashlib.sha256(text.encode("utf-8")).digest()
        raw = np.frombuffer(digest[:dim], dtype=np.uint8).astype(np.float64) - 127.5
        norm = float(np.linalg.norm(raw))
        vec = raw / norm if norm > 0 else np.ones(dim, dtype=np.float64) / np.sqrt(dim)
        rows.append(vec)
    return np.vstack(rows).astype(np.float32)


class DeterministicArcticFakeModel:
    """Fake embedding model matching SYSTEM_EMBEDDING_MODEL metadata and deterministic vectors."""

    def __init__(self, dimension: int = 16) -> None:
        self.name = SYSTEM_EMBEDDING_MODEL.name
        self.revision = SYSTEM_EMBEDDING_MODEL.revision
        self.dimension = dimension
        self.passage_calls: list[list[str]] = []

    def embed_queries(self, queries: list[str]) -> list[list[float]]:
        return _deterministic_embed(queries, dim=self.dimension).tolist()

    def embed_passages(self, passages: list[str]) -> list[list[float]]:
        self.passage_calls.append(list(passages))
        return _deterministic_embed(passages, dim=self.dimension).tolist()


class FakeBatteryQdrantClient:
    """In-memory fake QdrantClient supporting REST-style collection, upsert, count, and retrieve."""

    def __init__(self) -> None:
        self.collections: dict[str, models.VectorParams] = {}
        self.payload_indexes: dict[str, list[tuple[str, Any]]] = {}
        self.points: dict[str, dict[int, models.PointStruct]] = {}
        self.upsert_batches: list[dict[str, Any]] = []

    def collection_exists(self, collection_name: str) -> bool:
        return collection_name in self.collections

    def create_collection(self, collection_name: str, vectors_config: models.VectorParams) -> bool:
        self.collections[collection_name] = vectors_config
        self.payload_indexes.setdefault(collection_name, [])
        self.points.setdefault(collection_name, {})
        return True

    def create_payload_index(
        self, collection_name: str, field_name: str, field_schema: Any
    ) -> bool:
        self.payload_indexes.setdefault(collection_name, []).append((field_name, field_schema))
        return True

    def get_collection(self, collection_name: str) -> Any:
        pts = self.points[collection_name]
        return SimpleNamespace(
            status=models.CollectionStatus.GREEN,
            optimizer_status=models.OptimizersStatusOneOf.OK,
            points_count=len(pts),
            indexed_vectors_count=len(pts),
            update_queue=SimpleNamespace(length=0, deferred_points=None),
            segments_count=1,
            config=SimpleNamespace(
                params=SimpleNamespace(vectors=self.collections[collection_name]),
                hnsw_config=SimpleNamespace(m=16, ef_construct=100, on_disk=False),
                quantization_config=None,
            ),
        )

    def count(self, collection_name: str, exact: bool = True, **kwargs: Any) -> Any:
        return SimpleNamespace(count=len(self.points[collection_name]))

    def upsert(
        self, collection_name: str, points: list[models.PointStruct], wait: bool = True
    ) -> Any:
        store = self.points.setdefault(collection_name, {})
        self.upsert_batches.append(
            {"collection_name": collection_name, "count": len(points), "wait": wait}
        )
        for pt in points:
            store[int(pt.id)] = pt
        return SimpleNamespace(status="completed")

    def retrieve(
        self,
        collection_name: str,
        ids: list[int],
        with_payload: bool = True,
        with_vectors: bool = True,
    ) -> list[Any]:
        store = self.points[collection_name]
        out = []
        for point_id in ids:
            pt = store.get(int(point_id))
            if pt is not None:
                out.append(
                    SimpleNamespace(
                        id=pt.id,
                        payload=pt.payload if with_payload else None,
                        vector=pt.vector if with_vectors else None,
                    )
                )
        return out


def _create_item(
    *,
    seq: int,
    description: str,
    modality: int = 6,
    unit: str = "UNIDADE",
    state: str = "PA",
    published_on: date = date(2026, 6, 15),
    item_kind: str = "product",
) -> PublicItem:
    return PublicItem.objects.create(
        cnpj="00000000000001",
        year=2026,
        purchase_sequence=seq,
        item_number=1,
        description=description,
        unit=unit,
        unit_normalized=normalize_unit(unit),
        quantity=Decimal("1.0000"),
        estimated_unit_price=Decimal("10.0000"),
        awarded_unit_price=Decimal("9.5000"),
        secret_budget=False,
        published_on=published_on,
        agency_name="Prefeitura Teste",
        agency_cnpj="00000000000001",
        state=state,
        modality=modality,
        item_kind=item_kind,
    )


def _write_gz_jsonl(path: Path, rows: list[dict[str, Any]]) -> tuple[str, str]:
    path.parent.mkdir(parents=True, exist_ok=True)
    content_hasher = hashlib.sha256()
    file_hasher = hashlib.sha256()
    with open(path, "wb") as raw_fh:

        class _HW:
            def write(self, data: bytes) -> int:
                raw = bytes(data)
                file_hasher.update(raw)
                return raw_fh.write(raw)

            def flush(self) -> None:
                raw_fh.flush()

            def tell(self) -> int:
                return raw_fh.tell()

        with gzip.GzipFile(filename="", mode="wb", fileobj=_HW(), mtime=0) as gz:
            for row in rows:
                line_bytes = (json.dumps(row, ensure_ascii=False) + "\n").encode("utf-8")
                content_hasher.update(line_bytes)
                gz.write(line_bytes)
    return file_hasher.hexdigest(), content_hasher.hexdigest()


def _build_battery_for_items(
    base_dir: Path,
    items: list[PublicItem],
    *,
    dim: int = 16,
    chunk_rows: int = 3,
) -> dict[str, Any]:
    """Write a complete verified battery directory matching the given DB PublicItem rows."""
    battery_items = sorted(
        [it for it in items if it.modality in (6, 7, 8)],
        key=lambda it: it.pk,
    )
    distinct_descs = sorted(
        {it.description for it in battery_items if it.description != ""},
        key=lambda s: s.encode("utf-8"),
    )
    desc_to_idx = {d: idx for idx, d in enumerate(distinct_descs)}

    desc_path = base_dir / "descriptions.jsonl.gz"
    desc_file_sha, desc_content_sha = _write_gz_jsonl(
        desc_path, [{"i": idx, "t": text} for idx, text in enumerate(distinct_descs)]
    )
    Path(f"{desc_path}.manifest.json").write_text(
        json.dumps(
            {
                "format": 1,
                "rows": len(distinct_descs),
                "file_sha256": desc_file_sha,
                "content_sha256": desc_content_sha,
            }
        ),
        encoding="utf-8",
    )

    items_npz_path = base_dir / "items.npz"
    np.savez(
        items_npz_path,
        item_id=np.array([it.pk for it in battery_items], dtype=np.int64),
        description_index=np.array(
            [-1 if it.description == "" else desc_to_idx[it.description] for it in battery_items],
            dtype=np.int32,
        ),
        published_on=np.zeros(len(battery_items), dtype=np.int32),
        modality=np.array([it.modality for it in battery_items], dtype=np.int8),
        price=np.ones(len(battery_items), dtype=np.float64),
        unit=np.zeros(len(battery_items), dtype=np.int32),
    )
    Path(f"{items_npz_path}.manifest.json").write_text(
        json.dumps(
            {
                "format": 2,
                "rows": len(battery_items),
                "distinct_description_index_count": len(distinct_descs),
                "descriptions_rows": len(distinct_descs),
                "descriptions_content_sha256": desc_content_sha,
                "empty_description_count": sum(1 for it in battery_items if it.description == ""),
                "null_description_count": 0,
                "allowed_modalities": [6, 7, 8],
                "order": "item_id ascending",
            }
        ),
        encoding="utf-8",
    )

    vec_dir = base_dir / "vectors" / "arctic"
    vec_dir.mkdir(parents=True, exist_ok=True)
    all_vecs = _deterministic_embed(distinct_descs, dim=dim)
    chunks_meta = []
    for chunk_idx, start in enumerate(range(0, len(distinct_descs), chunk_rows)):
        chunk_arr = all_vecs[start : start + chunk_rows]
        fname = f"chunk-{chunk_idx:05d}.npy"
        fpath = vec_dir / fname
        with open(fpath, "wb") as fh:
            np.save(fh, chunk_arr)
        chunks_meta.append(
            {
                "file": fname,
                "rows": int(chunk_arr.shape[0]),
                "sha256": _sha256_bytes(fpath.read_bytes()),
            }
        )

    (vec_dir / "manifest.json").write_text(
        json.dumps(
            {
                "model": SYSTEM_EMBEDDING_MODEL.name,
                "revision": SYSTEM_EMBEDDING_MODEL.revision,
                "prefix": SYSTEM_EMBEDDING_MODEL.passage_prefix,
                "trust_remote_code": SYSTEM_EMBEDDING_MODEL.trust_remote_code,
                "config_kwargs": dict(SYSTEM_EMBEDDING_MODEL.config_kwargs),
                "max_seq_length": SYSTEM_EMBEDDING_MODEL.max_seq_length,
                "chunk_rows": chunk_rows,
                "limit": None,
                "input_sha256": desc_file_sha,
                "rows": len(distinct_descs),
                "dim": dim,
                "dtype": "float32",
                "normalized": True,
                "chunks": chunks_meta,
            }
        ),
        encoding="utf-8",
    )

    empty_gz = base_dir / "empty_passage.jsonl.gz"
    empty_file_sha, empty_content_sha = _write_gz_jsonl(empty_gz, [{"i": 0, "t": ""}])
    Path(f"{empty_gz}.manifest.json").write_text(
        json.dumps(
            {
                "format": 1,
                "rows": 1,
                "file_sha256": empty_file_sha,
                "content_sha256": empty_content_sha,
            }
        ),
        encoding="utf-8",
    )

    empty_vec_dir = base_dir / "empty" / "arctic"
    empty_vec_dir.mkdir(parents=True, exist_ok=True)
    empty_chunk = empty_vec_dir / "chunk-00000.npy"
    empty_arr = _deterministic_embed([""], dim=dim)
    with open(empty_chunk, "wb") as fh:
        np.save(fh, empty_arr)
    (empty_vec_dir / "manifest.json").write_text(
        json.dumps(
            {
                "model": SYSTEM_EMBEDDING_MODEL.name,
                "revision": SYSTEM_EMBEDDING_MODEL.revision,
                "prefix": SYSTEM_EMBEDDING_MODEL.passage_prefix,
                "trust_remote_code": SYSTEM_EMBEDDING_MODEL.trust_remote_code,
                "config_kwargs": dict(SYSTEM_EMBEDDING_MODEL.config_kwargs),
                "max_seq_length": SYSTEM_EMBEDDING_MODEL.max_seq_length,
                "chunk_rows": 100000,
                "limit": None,
                "input_sha256": empty_file_sha,
                "rows": 1,
                "dim": dim,
                "dtype": "float32",
                "normalized": True,
                "chunks": [
                    {
                        "file": "chunk-00000.npy",
                        "rows": 1,
                        "sha256": _sha256_bytes(empty_chunk.read_bytes()),
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    return {
        "items": items,
        "battery_items": battery_items,
        "distinct_descs": distinct_descs,
        "all_vecs": all_vecs,
        "empty_vec": empty_arr[0],
        "desc_to_idx": desc_to_idx,
        "items_npz_sha256": _sha256_bytes(items_npz_path.read_bytes()),
    }


def _build_tiny_battery(
    base_dir: Path,
    *,
    dim: int = 16,
    chunk_rows: int = 3,
) -> dict[str, Any]:
    """Create DB items (modalities 6, 7, 8, 9, 12 + empty description) and matching battery."""
    items = [
        _create_item(seq=1, description="Caneta esferográfica azul", modality=6, unit="UNIDADE"),
        _create_item(seq=2, description="", modality=6, unit="CAIXA"),
        _create_item(seq=3, description="Papel sulfite A4 75g", modality=7, unit="RESMA"),
        _create_item(
            seq=4,
            description="Serviço de limpeza predial",
            modality=9,
            unit="MÊS",
            item_kind="service",
        ),
        _create_item(seq=5, description="Cadeira giratória ergonômica", modality=8, unit="UNIDADE"),
        _create_item(seq=6, description="Mesa de escritório 120cm", modality=6, unit="UNIDADE"),
        _create_item(seq=7, description="Papel sulfite A4 75g", modality=8, unit="RESMA"),
        _create_item(
            seq=8,
            description="Serviço de manutenção elétrica",
            modality=12,
            unit="HORA",
            item_kind="service",
        ),
        _create_item(seq=9, description="Toner para impressora laser", modality=7, unit="UNIDADE"),
    ]
    return _build_battery_for_items(base_dir, items, dim=dim, chunk_rows=chunk_rows)


def test_load_battery_vectors_command_flags_and_defaults():
    from semantic_index.management.commands.load_battery_vectors import (
        DEFAULT_BATTERY_DIR,
        Command,
    )

    assert Path.home() / ".local/share/preparatory-phase-support/battery" == DEFAULT_BATTERY_DIR
    parser = Command().create_parser("manage.py", "load_battery_vectors")
    help_text = parser.format_help()
    for flag in (
        "--dry-run",
        "--collection",
        "--limit",
        "--resume-after-pk",
        "--battery-dir",
        "--post-load-timeout",
        "--verify-only",
        "--update-queue-limit",
    ):
        assert flag in help_text

    parsed = parser.parse_args([])
    assert parsed.post_load_timeout == 21600
    assert parsed.verify_only is False
    assert parsed.update_queue_limit == 1_000_000


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("target", "field", "bad_value"),
    [
        ("vectors", "model", "other/model"),
        ("vectors", "revision", "deadbeef"),
        ("vectors", "prefix", "passage: "),
        ("vectors", "trust_remote_code", False),
        ("vectors", "config_kwargs", {"unpad_inputs": True}),
        ("vectors", "max_seq_length", 512),
        ("vectors", "dim", 32),
        ("empty", "model", "other/model"),
        ("empty", "revision", "deadbeef"),
        ("empty", "prefix", "passage: "),
        ("empty", "trust_remote_code", False),
        ("empty", "config_kwargs", {"use_memory_efficient_attention": True}),
        ("empty", "max_seq_length", 1024),
        ("empty", "dim", 32),
    ],
)
def test_load_battery_vectors_refuses_manifest_mismatches_before_qdrant_write(
    tmp_path: Path, target: str, field: str, bad_value: Any
):
    _build_tiny_battery(tmp_path)
    manifest_path = (
        tmp_path / "vectors" / "arctic" / "manifest.json"
        if target == "vectors"
        else tmp_path / "empty" / "arctic" / "manifest.json"
    )
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest[field] = bad_value
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    client = FakeBatteryQdrantClient()
    fake_model = DeterministicArcticFakeModel(dimension=16)

    with (
        patch(
            "semantic_index.management.commands.load_battery_vectors.SentenceTransformerEmbeddingModel",
            return_value=fake_model,
        ),
        patch("semantic_index.get_qdrant_client", return_value=client),
        pytest.raises(CommandError),
    ):
        call_command("load_battery_vectors", battery_dir=str(tmp_path))

    assert client.collections == {}
    assert client.upsert_batches == []


@pytest.mark.django_db
def test_load_battery_vectors_refuses_model_dimension_mismatch_in_isolation(tmp_path: Path):
    """Both vectors and empty manifests agree at dim=16, but model reports dimension=32."""
    _build_tiny_battery(tmp_path, dim=16, chunk_rows=3)
    client = FakeBatteryQdrantClient()
    fake_model = DeterministicArcticFakeModel(dimension=32)

    with (
        patch(
            "semantic_index.management.commands.load_battery_vectors.SentenceTransformerEmbeddingModel",
            return_value=fake_model,
        ),
        patch("semantic_index.get_qdrant_client", return_value=client),
        pytest.raises(CommandError, match="Model dimension"),
    ):
        call_command("load_battery_vectors", battery_dir=str(tmp_path))

    assert client.collections == {}
    assert client.upsert_batches == []


@pytest.mark.django_db
@pytest.mark.parametrize(
    "break_kind",
    [
        "vectors_input_sha256",
        "descriptions_file_corrupt",
        "items_descriptions_content_sha256",
        "empty_input_sha256",
        "empty_file_corrupt",
        "chunk_sha256",
        "chunk_rows",
    ],
)
def test_load_battery_vectors_refuses_hash_and_chunk_mismatches_before_qdrant_write(
    tmp_path: Path, break_kind: str
):
    _build_tiny_battery(tmp_path)

    if break_kind == "vectors_input_sha256":
        p = tmp_path / "vectors" / "arctic" / "manifest.json"
        m = json.loads(p.read_text(encoding="utf-8"))
        m["input_sha256"] = "0" * 64
        p.write_text(json.dumps(m), encoding="utf-8")
    elif break_kind == "descriptions_file_corrupt":
        (tmp_path / "descriptions.jsonl.gz").write_bytes(b"corrupted")
    elif break_kind == "items_descriptions_content_sha256":
        p = tmp_path / "items.npz.manifest.json"
        m = json.loads(p.read_text(encoding="utf-8"))
        m["descriptions_content_sha256"] = "0" * 64
        p.write_text(json.dumps(m), encoding="utf-8")
    elif break_kind == "empty_input_sha256":
        p = tmp_path / "empty" / "arctic" / "manifest.json"
        m = json.loads(p.read_text(encoding="utf-8"))
        m["input_sha256"] = "0" * 64
        p.write_text(json.dumps(m), encoding="utf-8")
    elif break_kind == "empty_file_corrupt":
        (tmp_path / "empty_passage.jsonl.gz").write_bytes(b"corrupted")
    elif break_kind == "chunk_sha256":
        p = tmp_path / "vectors" / "arctic" / "manifest.json"
        m = json.loads(p.read_text(encoding="utf-8"))
        m["chunks"][1]["sha256"] = "0" * 64
        p.write_text(json.dumps(m), encoding="utf-8")
    elif break_kind == "chunk_rows":
        p = tmp_path / "vectors" / "arctic" / "manifest.json"
        m = json.loads(p.read_text(encoding="utf-8"))
        m["chunks"][1]["rows"] = 999
        p.write_text(json.dumps(m), encoding="utf-8")

    client = FakeBatteryQdrantClient()
    fake_model = DeterministicArcticFakeModel(dimension=16)

    with (
        patch(
            "semantic_index.management.commands.load_battery_vectors.SentenceTransformerEmbeddingModel",
            return_value=fake_model,
        ),
        patch("semantic_index.get_qdrant_client", return_value=client),
        pytest.raises(CommandError),
    ):
        call_command("load_battery_vectors", battery_dir=str(tmp_path))

    assert client.collections == {}
    assert client.upsert_batches == []


@pytest.mark.django_db
@pytest.mark.parametrize(
    "db_break",
    [
        "count_mismatch",
        "missing_pk_in_item_id",
        "description_text_mismatch",
        "empty_db_with_non_negative_index",
        "non_empty_db_with_minus_one_index",
    ],
)
def test_load_battery_vectors_refuses_db_consistency_mismatches_before_qdrant_write(
    tmp_path: Path, db_break: str
):
    data = _build_tiny_battery(tmp_path)
    battery_items: list[PublicItem] = data["battery_items"]

    if db_break == "count_mismatch":
        _create_item(seq=99, description="Item extra fora da bateria", modality=6)
    elif db_break == "missing_pk_in_item_id":
        battery_items[0].delete()
        _create_item(seq=99, description="Caneta esferográfica azul", modality=6)
    elif db_break == "description_text_mismatch":
        non_empty = next(it for it in battery_items if it.description != "")
        non_empty.description = "Descrição alterada no banco"
        non_empty.save(update_fields=["description"])
    elif db_break == "empty_db_with_non_negative_index":
        non_empty = next(it for it in battery_items if it.description != "")
        non_empty.description = ""
        non_empty.save(update_fields=["description"])
    elif db_break == "non_empty_db_with_minus_one_index":
        empty_item = next(it for it in battery_items if it.description == "")
        empty_item.description = "Agora preenchida"
        empty_item.save(update_fields=["description"])

    client = FakeBatteryQdrantClient()
    fake_model = DeterministicArcticFakeModel(dimension=16)

    with (
        patch(
            "semantic_index.management.commands.load_battery_vectors.SentenceTransformerEmbeddingModel",
            return_value=fake_model,
        ),
        patch("semantic_index.get_qdrant_client", return_value=client),
        pytest.raises(CommandError),
    ):
        call_command("load_battery_vectors", battery_dir=str(tmp_path))

    assert client.collections == {}
    assert client.upsert_batches == []


@pytest.mark.django_db
def test_verify_and_prepare_battery_checks_pks_in_configurable_batches(tmp_path: Path):
    data = _build_tiny_battery(tmp_path)
    battery_items: list[PublicItem] = data["battery_items"]
    fake_model = DeterministicArcticFakeModel(dimension=16)

    verified, _model = verify_and_prepare_battery(
        battery_dir=tmp_path,
        model_loader=lambda: fake_model,
        pk_check_batch_size=2,
    )
    assert verified.battery_rows == len(battery_items) == 7

    # Replace item inside 2nd full batch (offset 2, batch size 2 -> batches [2, 2, 2, 1])
    battery_items[2].delete()
    _create_item(seq=99, description="Replacement", modality=6)
    with pytest.raises(BatteryValidationError, match="near offset 2"):
        verify_and_prepare_battery(
            battery_dir=tmp_path,
            model_loader=lambda: fake_model,
            pk_check_batch_size=2,
        )


@pytest.mark.django_db
def test_load_battery_vectors_refuses_unnormalized_units_before_qdrant_write(tmp_path: Path):
    data = _build_tiny_battery(tmp_path)
    item = data["items"][0]
    item.unit = "CAIXA"
    item.unit_normalized = ""
    item.save(update_fields=["unit", "unit_normalized"])

    client = FakeBatteryQdrantClient()
    fake_model = DeterministicArcticFakeModel(dimension=16)

    with (
        patch(
            "semantic_index.management.commands.load_battery_vectors.SentenceTransformerEmbeddingModel",
            return_value=fake_model,
        ),
        patch("semantic_index.get_qdrant_client", return_value=client),
        pytest.raises(CommandError, match="unit_normalized"),
    ):
        call_command("load_battery_vectors", battery_dir=str(tmp_path))

    assert client.collections == {}
    assert client.upsert_batches == []


@pytest.mark.django_db
def test_load_battery_vectors_refuses_nbsp_unit_normalized_and_allows_nbsp_raw_unit(
    tmp_path: Path,
):
    data = _build_tiny_battery(tmp_path)
    item = data["items"][0]

    # NBSP-only raw unit with blank unit_normalized is allowed under Python normalize_unit
    item.unit = "\u00a0"
    item.unit_normalized = ""
    item.save(update_fields=["unit", "unit_normalized"])
    fake_model = DeterministicArcticFakeModel(dimension=16)
    with patch(
        "semantic_index.management.commands.load_battery_vectors.SentenceTransformerEmbeddingModel",
        return_value=fake_model,
    ):
        call_command(
            "load_battery_vectors",
            battery_dir=str(tmp_path),
            dry_run=True,
            stdout=io.StringIO(),
        )

    # NBSP-only unit_normalized must fail preflight even if PostgreSQL \s would miss it
    item.unit = "CAIXA"
    item.unit_normalized = "\u00a0"
    item.save(update_fields=["unit", "unit_normalized"])

    client = FakeBatteryQdrantClient()
    with (
        patch(
            "semantic_index.management.commands.load_battery_vectors.SentenceTransformerEmbeddingModel",
            return_value=fake_model,
        ),
        patch("semantic_index.get_qdrant_client", return_value=client),
        pytest.raises(CommandError, match="unit_normalized"),
    ):
        call_command("load_battery_vectors", battery_dir=str(tmp_path))

    assert client.collections == {}
    assert client.upsert_batches == []


@pytest.mark.django_db
def test_load_battery_vectors_spot_check_widens_to_200_with_boundaries_and_logs_items_sha256(
    tmp_path: Path,
):
    items = [
        _create_item(seq=i + 1, description=f"Item desc {i:03d}", modality=6, unit="UNIDADE")
        for i in range(220)
    ]
    data = _build_battery_for_items(tmp_path, items, dim=16, chunk_rows=100)
    distinct_descs: list[str] = data["distinct_descs"]
    expected_sha = data["items_npz_sha256"]

    client = FakeBatteryQdrantClient()
    fake_model = DeterministicArcticFakeModel(dimension=16)
    out = io.StringIO()

    with (
        patch(
            "semantic_index.management.commands.load_battery_vectors.SentenceTransformerEmbeddingModel",
            return_value=fake_model,
        ),
        patch("semantic_index.get_qdrant_client", return_value=client),
    ):
        call_command(
            "load_battery_vectors",
            battery_dir=str(tmp_path),
            batch_size=100,
            progress_every=200,
            stdout=out,
        )

    # Spot check covers >=200 items and forces chunk boundary (99, 100) + last chunk (200, 219)
    spot_texts = set(fake_model.passage_calls[0])
    assert len(spot_texts) >= 200
    for forced_idx in (99, 100, 200, 219):
        assert distinct_descs[forced_idx] in spot_texts

    output = out.getvalue()
    assert f"items.npz sha256={expected_sha}" in output
    assert f"items.npz sha256: {expected_sha}" in output


@pytest.mark.django_db
def test_load_battery_vectors_refuses_spot_check_cosine_below_threshold(tmp_path: Path):
    _build_tiny_battery(tmp_path)
    # Flip chunk-00000 vectors and update its manifest sha256 so hash preflight passes
    chunk_path = tmp_path / "vectors" / "arctic" / "chunk-00000.npy"
    arr = np.load(chunk_path)
    bad_arr = -arr
    with open(chunk_path, "wb") as fh:
        np.save(fh, bad_arr)
    manifest_path = tmp_path / "vectors" / "arctic" / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["chunks"][0]["sha256"] = _sha256_bytes(chunk_path.read_bytes())
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    client = FakeBatteryQdrantClient()
    fake_model = DeterministicArcticFakeModel(dimension=16)

    with (
        patch(
            "semantic_index.management.commands.load_battery_vectors.SentenceTransformerEmbeddingModel",
            return_value=fake_model,
        ),
        patch("semantic_index.get_qdrant_client", return_value=client),
        pytest.raises(CommandError, match="spot check|cosine"),
    ):
        call_command("load_battery_vectors", battery_dir=str(tmp_path))

    assert client.collections == {}
    assert client.upsert_batches == []


@pytest.mark.django_db
def test_load_battery_vectors_dry_run_checks_without_touching_qdrant(tmp_path: Path):
    _build_tiny_battery(tmp_path)
    out = io.StringIO()
    fake_model = DeterministicArcticFakeModel(dimension=16)

    with (
        patch(
            "semantic_index.management.commands.load_battery_vectors.SentenceTransformerEmbeddingModel",
            return_value=fake_model,
        ),
        patch(
            "semantic_index.get_qdrant_client",
            side_effect=AssertionError("dry-run must not connect to Qdrant"),
        ),
    ):
        call_command("load_battery_vectors", battery_dir=str(tmp_path), dry_run=True, stdout=out)

    output = out.getvalue()
    assert "dry-run" in output.lower() or "dry run" in output.lower()
    assert "spot check" in output.lower()


@pytest.mark.django_db
def test_load_battery_vectors_loads_battery_empty_and_fresh_items_with_progress_and_report(
    tmp_path: Path,
):
    data = _build_tiny_battery(tmp_path, dim=16, chunk_rows=3)
    items: list[PublicItem] = data["items"]
    desc_to_idx: dict[str, int] = data["desc_to_idx"]
    all_vecs: np.ndarray = data["all_vecs"]
    empty_vec: np.ndarray = data["empty_vec"]

    client = FakeBatteryQdrantClient()
    fake_model = DeterministicArcticFakeModel(dimension=16)
    out = io.StringIO()

    with (
        patch(
            "semantic_index.management.commands.load_battery_vectors.SentenceTransformerEmbeddingModel",
            return_value=fake_model,
        ),
        patch("semantic_index.get_qdrant_client", return_value=client),
    ):
        call_command(
            "load_battery_vectors",
            battery_dir=str(tmp_path),
            batch_size=4,
            progress_every=4,
            stdout=out,
        )

    expected_coll = collection_name_for_model(fake_model)
    assert expected_coll in client.collections
    assert client.collections[expected_coll].memory == models.Memory.COLD
    assert client.collections[expected_coll].datatype == models.Datatype.FLOAT32

    stored_points = client.points[expected_coll]
    assert len(stored_points) == len(items) == 9

    for item in items:
        pt = stored_points[item.pk]
        assert pt.payload == build_public_item_payload(item)
        if item.modality in (6, 7, 8):
            if item.description == "":
                np.testing.assert_allclose(pt.vector, empty_vec, atol=1e-6)
            else:
                expected_vec = all_vecs[desc_to_idx[item.description]]
                np.testing.assert_allclose(pt.vector, expected_vec, atol=1e-6)
        else:
            expected_fresh = _deterministic_embed([item.description], dim=16)[0]
            np.testing.assert_allclose(pt.vector, expected_fresh, atol=1e-6)

    # Non-battery items (modalities 9 and 12) were embedded via embed_passages
    # Non-battery items were embedded once during load and re-embedded in DB-driven post-load verify
    load_fresh_texts = [t for batch in fake_model.passage_calls[1:-1] for t in batch]
    assert load_fresh_texts == [
        "Serviço de limpeza predial",
        "Serviço de manutenção elétrica",
    ]
    assert fake_model.passage_calls[-1] == [
        "Serviço de limpeza predial",
        "Serviço de manutenção elétrica",
    ]

    output = out.getvalue()
    assert "pts/s" in output
    assert "ETA" in output or "eta" in output.lower()
    progress_lines = [line for line in output.splitlines() if line.startswith("Progress:")]
    assert len(progress_lines) >= 2
    assert all("last_pk=" in line for line in progress_lines)
    # Final report counts: 6 from battery, 1 from empty, 2 from fresh (= 9 - 7)
    assert "battery: 6" in output.lower() or "from battery: 6" in output.lower()
    assert "empty: 1" in output.lower()
    assert "fresh: 2" in output.lower()


@pytest.mark.django_db
def test_load_battery_vectors_supports_collection_override_limit_and_resume_after_pk(
    tmp_path: Path,
):
    data = _build_tiny_battery(tmp_path, dim=16, chunk_rows=3)
    items: list[PublicItem] = sorted(data["items"], key=lambda it: it.pk)
    client = FakeBatteryQdrantClient()
    fake_model = DeterministicArcticFakeModel(dimension=16)

    with (
        patch(
            "semantic_index.management.commands.load_battery_vectors.SentenceTransformerEmbeddingModel",
            return_value=fake_model,
        ),
        patch("semantic_index.get_qdrant_client", return_value=client),
    ):
        call_command(
            "load_battery_vectors",
            battery_dir=str(tmp_path),
            collection="a7_trial_custom",
            limit=4,
            batch_size=2,
            stdout=io.StringIO(),
        )

    assert "a7_trial_custom" in client.collections
    assert sorted(client.points["a7_trial_custom"].keys()) == [it.pk for it in items[:4]]

    client.upsert_batches.clear()
    resume_pk = items[3].pk
    with (
        patch(
            "semantic_index.management.commands.load_battery_vectors.SentenceTransformerEmbeddingModel",
            return_value=fake_model,
        ),
        patch("semantic_index.get_qdrant_client", return_value=client),
    ):
        call_command(
            "load_battery_vectors",
            battery_dir=str(tmp_path),
            collection="a7_trial_custom",
            resume_after_pk=resume_pk,
            batch_size=2,
            stdout=io.StringIO(),
        )

    assert sum(b["count"] for b in client.upsert_batches) == len(items) - 4
    assert sorted(client.points["a7_trial_custom"].keys()) == [it.pk for it in items]


@pytest.mark.django_db
@pytest.mark.parametrize("tamper_kind", ["vector", "payload"])
def test_load_battery_vectors_detects_post_load_retrieve_mismatch(tmp_path: Path, tamper_kind: str):
    _build_tiny_battery(tmp_path, dim=16, chunk_rows=3)

    class TamperingQdrantClient(FakeBatteryQdrantClient):
        def retrieve(self, collection_name: str, ids: list[int], **kwargs: Any) -> list[Any]:
            recs = super().retrieve(collection_name, ids, **kwargs)
            if tamper_kind == "vector" and recs:
                recs[0].vector = [-float(v) for v in recs[0].vector]
            elif tamper_kind == "payload" and recs:
                recs[0].payload = {**recs[0].payload, "state": "ZZ"}
            return recs

    client = TamperingQdrantClient()
    fake_model = DeterministicArcticFakeModel(dimension=16)

    with (
        patch(
            "semantic_index.management.commands.load_battery_vectors.SentenceTransformerEmbeddingModel",
            return_value=fake_model,
        ),
        patch("semantic_index.get_qdrant_client", return_value=client),
        pytest.raises(CommandError, match="Post-load"),
    ):
        call_command("load_battery_vectors", battery_dir=str(tmp_path), stdout=io.StringIO())


@pytest.mark.django_db
def test_run_battery_load_health_check_logs_raises_on_red_and_pauses_on_queue_backlog(
    tmp_path: Path,
):
    _build_tiny_battery(tmp_path, dim=16, chunk_rows=3)
    fake_model = DeterministicArcticFakeModel(dimension=16)
    verified, model = verify_and_prepare_battery(
        battery_dir=tmp_path,
        model_loader=lambda: fake_model,
    )

    # 1. Backpressure pause loop drains queue before continuing
    class BackpressureClient(FakeBatteryQdrantClient):
        def __init__(self) -> None:
            super().__init__()
            self._health_calls = 0

        def get_collection(self, collection_name: str) -> Any:
            info = super().get_collection(collection_name)
            self._health_calls += 1
            if self._health_calls == 1:
                info.update_queue = SimpleNamespace(length=50, deferred_points=None)
            elif self._health_calls == 2:
                info.update_queue = SimpleNamespace(length=10, deferred_points=None)
            return info

    bp_logs: list[str] = []
    bp_client = BackpressureClient()
    run_battery_load(
        verified=verified,
        model=model,
        client=bp_client,
        collection_name="bp_coll",
        batch_size=4,
        progress_every=4,
        health_check_every=4,
        update_queue_limit=20,
        post_load_poll_interval=0.001,
        post_load_timeout_seconds=5.0,
        log=bp_logs.append,
    )
    assert any("Health check:" in m and "update_queue=50" in m for m in bp_logs)
    assert any("pausing" in m.lower() for m in bp_logs)
    assert any("update_queue=10" in m for m in bp_logs)

    # 2. Red status raises immediately during load
    class RedHealthClient(FakeBatteryQdrantClient):
        def get_collection(self, collection_name: str) -> Any:
            info = super().get_collection(collection_name)
            info.status = models.CollectionStatus.RED
            return info

    with pytest.raises(BatteryValidationError, match="red"):
        run_battery_load(
            verified=verified,
            model=model,
            client=RedHealthClient(),
            collection_name="red_coll",
            batch_size=4,
            health_check_every=4,
            post_load_poll_interval=0.001,
            post_load_timeout_seconds=5.0,
        )


@pytest.mark.django_db
def test_post_load_wait_logs_progress_and_respects_timeout(tmp_path: Path):
    _build_tiny_battery(tmp_path, dim=16, chunk_rows=3)
    fake_model = DeterministicArcticFakeModel(dimension=16)
    verified, model = verify_and_prepare_battery(
        battery_dir=tmp_path,
        model_loader=lambda: fake_model,
    )

    class IndexingProgressClient(FakeBatteryQdrantClient):
        def __init__(self) -> None:
            super().__init__()
            self._polls = 0

        def get_collection(self, collection_name: str) -> Any:
            info = super().get_collection(collection_name)
            self._polls += 1
            if self._polls <= 2:
                info.status = models.CollectionStatus.YELLOW
                info.optimizer_status = models.OptimizersStatusOneOf.OK
                info.indexed_vectors_count = 3
                info.update_queue = SimpleNamespace(length=4, deferred_points=None)
            return info

    wait_logs: list[str] = []
    client = IndexingProgressClient()
    run_battery_load(
        verified=verified,
        model=model,
        client=client,
        collection_name="wait_coll",
        batch_size=9,
        post_load_poll_interval=0.001,
        post_load_timeout_seconds=5.0,
        log=wait_logs.append,
    )
    waiting_lines = [line for line in wait_logs if line.startswith("Post-load waiting:")]
    assert len(waiting_lines) >= 1
    assert "status=yellow" in waiting_lines[0]
    assert "indexed_vectors_count=3" in waiting_lines[0]
    assert "points_count=9" in waiting_lines[0]
    assert "update_queue=4" in waiting_lines[0]

    class StuckYellowClient(FakeBatteryQdrantClient):
        def get_collection(self, collection_name: str) -> Any:
            info = super().get_collection(collection_name)
            info.status = models.CollectionStatus.YELLOW
            return info

    from semantic_index.battery_loader import verify_collection_post_load

    stuck_client = StuckYellowClient()
    stuck_client.create_collection(
        "stuck_coll", models.VectorParams(size=16, distance=models.Distance.COSINE)
    )
    with pytest.raises(BatteryValidationError, match="timed out"):
        verify_collection_post_load(
            verified=verified,
            model=model,
            client=stuck_client,
            collection_name="stuck_coll",
            expected_points_count=verified.db_total_count,
            post_load_poll_interval=0.005,
            post_load_timeout_seconds=0.02,
        )


@pytest.mark.django_db
@pytest.mark.parametrize("bad_exact_count", [8, 10])
def test_load_battery_vectors_refuses_exact_count_mismatch_even_when_approx_matches(
    tmp_path: Path, bad_exact_count: int
):
    _build_tiny_battery(tmp_path, dim=16, chunk_rows=3)

    class WrongExactCountClient(FakeBatteryQdrantClient):
        def count(self, collection_name: str, exact: bool = True, **kwargs: Any) -> Any:
            assert exact is True
            return SimpleNamespace(count=bad_exact_count)

    client = WrongExactCountClient()
    fake_model = DeterministicArcticFakeModel(dimension=16)

    with (
        patch(
            "semantic_index.management.commands.load_battery_vectors.SentenceTransformerEmbeddingModel",
            return_value=fake_model,
        ),
        patch("semantic_index.get_qdrant_client", return_value=client),
        pytest.raises(CommandError, match="exact count mismatch"),
    ):
        call_command("load_battery_vectors", battery_dir=str(tmp_path), stdout=io.StringIO())


@pytest.mark.django_db
def test_run_battery_load_refuses_fresh_count_mismatch_and_missing_battery_pk(tmp_path: Path):
    _build_tiny_battery(tmp_path, dim=16, chunk_rows=3)
    fake_model = DeterministicArcticFakeModel(dimension=16)
    verified, model = verify_and_prepare_battery(
        battery_dir=tmp_path,
        model_loader=lambda: fake_model,
    )

    # Extra non-battery item causes fresh_points != db_total - battery_rows
    extra_fresh = _create_item(seq=98, description="Serviço extra", modality=9, item_kind="service")
    with pytest.raises(BatteryValidationError, match="Fresh embedding count mismatch"):
        run_battery_load(
            verified=verified,
            model=model,
            client=FakeBatteryQdrantClient(),
            collection_name="fresh_mismatch",
            batch_size=20,
            post_load_poll_interval=0.001,
        )
    extra_fresh.delete()

    # Battery modality (6/7/8) item missing from items.npz triggers load-loop guard
    extra_bat = _create_item(seq=99, description="Item 6 fora da bateria", modality=6)
    with pytest.raises(BatteryValidationError, match="missing from items.npz"):
        run_battery_load(
            verified=verified,
            model=model,
            client=FakeBatteryQdrantClient(),
            collection_name="missing_bat",
            batch_size=20,
            post_load_poll_interval=0.001,
        )
    extra_bat.delete()


@pytest.mark.django_db
def test_load_battery_vectors_never_skips_post_load_check_and_supports_verify_only(tmp_path: Path):
    data = _build_tiny_battery(tmp_path, dim=16, chunk_rows=3)
    items: list[PublicItem] = sorted(data["items"], key=lambda it: it.pk)
    client = FakeBatteryQdrantClient()
    fake_model = DeterministicArcticFakeModel(dimension=16)

    with (
        patch(
            "semantic_index.management.commands.load_battery_vectors.SentenceTransformerEmbeddingModel",
            return_value=fake_model,
        ),
        patch("semantic_index.get_qdrant_client", return_value=client),
    ):
        call_command(
            "load_battery_vectors",
            battery_dir=str(tmp_path),
            collection="verify_coll",
            stdout=io.StringIO(),
        )

    # 1. --verify-only performs zero upserts and passes on valid collection
    client.upsert_batches.clear()
    out_verify = io.StringIO()
    with (
        patch(
            "semantic_index.management.commands.load_battery_vectors.SentenceTransformerEmbeddingModel",
            return_value=fake_model,
        ),
        patch("semantic_index.get_qdrant_client", return_value=client),
    ):
        call_command(
            "load_battery_vectors",
            battery_dir=str(tmp_path),
            collection="verify_coll",
            verify_only=True,
            stdout=out_verify,
        )
    assert client.upsert_batches == []
    assert "Post-load verification passed (9/9 points" in out_verify.getvalue()

    # 2. Tampering fails both --verify-only and --resume-after-pk past max pk (even when 0 loaded)
    target_pk = items[0].pk
    client.points["verify_coll"][target_pk].payload = {
        **client.points["verify_coll"][target_pk].payload,
        "state": "XX",
    }
    with (
        patch(
            "semantic_index.management.commands.load_battery_vectors.SentenceTransformerEmbeddingModel",
            return_value=fake_model,
        ),
        patch("semantic_index.get_qdrant_client", return_value=client),
        pytest.raises(CommandError, match="Post-load payload mismatch"),
    ):
        call_command(
            "load_battery_vectors",
            battery_dir=str(tmp_path),
            collection="verify_coll",
            verify_only=True,
            stdout=io.StringIO(),
        )

    with (
        patch(
            "semantic_index.management.commands.load_battery_vectors.SentenceTransformerEmbeddingModel",
            return_value=fake_model,
        ),
        patch("semantic_index.get_qdrant_client", return_value=client),
        pytest.raises(CommandError, match="Post-load payload mismatch"),
    ):
        call_command(
            "load_battery_vectors",
            battery_dir=str(tmp_path),
            collection="verify_coll",
            resume_after_pk=items[-1].pk,
            stdout=io.StringIO(),
        )
