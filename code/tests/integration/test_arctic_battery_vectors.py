"""Vector-equality integration test against the stored Arctic battery query vectors."""

from __future__ import annotations

import gzip
import json
from pathlib import Path

import numpy as np
import pytest
from huggingface_hub import constants as hf_constants

from semantic_index.embedding import SentenceTransformerEmbeddingModel
from semantic_index.system_model import SYSTEM_EMBEDDING_MODEL

BATTERY_DIR = Path.home() / ".local/share/preparatory-phase-support/battery"
QUERIES_PATH = BATTERY_DIR / "queries.jsonl.gz"
ARCTIC_VECTORS_DIR = BATTERY_DIR / "queries/arctic"
ARCTIC_PASSAGE_VECTORS_DIR = BATTERY_DIR / "vectors/arctic"
COSINE_FLOOR = 0.9999


def _load_battery_queries(queries_path: Path) -> list[str]:
    with gzip.open(queries_path, "rt", encoding="utf-8") as fh:
        rows = [json.loads(line) for line in fh]
    rows.sort(key=lambda row: row["i"])
    return [str(row["t"]) for row in rows]


def _cosine_rows(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    a_norm = a / np.linalg.norm(a, axis=1, keepdims=True)
    b_norm = b / np.linalg.norm(b, axis=1, keepdims=True)
    return (a_norm * b_norm).sum(axis=1)


def _assert_manifests_match_spec(
    query_manifest_path: Path,
    passage_manifest_path: Path,
) -> None:
    if query_manifest_path.is_file():
        manifest = json.loads(query_manifest_path.read_text(encoding="utf-8"))
        assert manifest["model"] == SYSTEM_EMBEDDING_MODEL.name
        assert manifest["revision"] == SYSTEM_EMBEDDING_MODEL.revision
        assert manifest["prefix"] == SYSTEM_EMBEDDING_MODEL.query_prefix
        assert manifest["config_kwargs"] == dict(SYSTEM_EMBEDDING_MODEL.config_kwargs)
        assert manifest["max_seq_length"] == SYSTEM_EMBEDDING_MODEL.max_seq_length

    if passage_manifest_path.is_file():
        passage_manifest = json.loads(passage_manifest_path.read_text(encoding="utf-8"))
        assert passage_manifest["model"] == SYSTEM_EMBEDDING_MODEL.name
        assert passage_manifest["revision"] == SYSTEM_EMBEDDING_MODEL.revision
        assert passage_manifest["prefix"] == SYSTEM_EMBEDDING_MODEL.passage_prefix


@pytest.mark.integration
def test_arctic_system_model_matches_recorded_battery_query_vectors(monkeypatch):
    """Verify SentenceTransformerEmbeddingModel matches the 231 stored Arctic query vectors."""
    chunk_path = ARCTIC_VECTORS_DIR / "chunk-00000.npy"
    manifest_path = ARCTIC_VECTORS_DIR / "manifest.json"
    passage_manifest_path = ARCTIC_PASSAGE_VECTORS_DIR / "manifest.json"
    if not QUERIES_PATH.is_file() or not chunk_path.is_file():
        pytest.skip(
            f"Recorded Arctic battery files are absent (expected {QUERIES_PATH} and {chunk_path})"
        )

    texts = _load_battery_queries(QUERIES_PATH)
    reference = np.load(chunk_path)
    assert len(texts) == 231
    assert reference.shape == (231, 768)

    _assert_manifests_match_spec(manifest_path, passage_manifest_path)

    # The model comes from the local Hugging Face cache; the test never reaches the hub.
    monkeypatch.setattr(hf_constants, "HF_HUB_OFFLINE", True)
    model = SentenceTransformerEmbeddingModel(
        **SYSTEM_EMBEDDING_MODEL.sentence_transformer_kwargs()
    )
    produced = np.asarray(model.embed_queries(texts), dtype=np.float32)

    assert produced.shape == reference.shape
    cosines = _cosine_rows(produced, reference)
    min_cosine = float(cosines.min())
    mean_cosine = float(cosines.mean())
    below_floor = int((cosines < COSINE_FLOOR).sum())
    print(
        f"arctic_battery_vector_equality: queries={len(texts)} "
        f"min_cosine={min_cosine:.8f} mean_cosine={mean_cosine:.8f}"
    )

    assert below_floor == 0, (
        f"{below_floor}/{len(texts)} queries fell below cosine {COSINE_FLOOR} "
        f"(min_cosine={min_cosine:.8f})"
    )
