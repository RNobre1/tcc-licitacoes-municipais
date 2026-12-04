"""Tests for per-item expected Recall@10 output in run_national_r1."""

from __future__ import annotations

import gzip
import hashlib
import json
from datetime import date
from decimal import Decimal
from pathlib import Path

import numpy as np
import pytest

from evaluation.battery.export import write_queries_jsonl_gz
from evaluation.battery.national import run_national_r1
from evaluation.battery.vectors import encode_corpus
from evaluation.benchmark import ALLOWED_MODALITIES, PublicItemSim


class _ToyEmbedder:
    name: str = "toy-embed"
    revision: str = "v1"
    dimension: int = 4

    def embed_queries(self, queries: list[str]) -> list[list[float]]:
        return self._encode(queries)

    def embed_passages(self, passages: list[str]) -> list[list[float]]:
        return self._encode(passages)

    def _encode(self, texts: list[str]) -> list[list[float]]:
        vectors = []
        for text in texts:
            low = text.lower()
            if "caderno" in low:
                vectors.append([1.0, 0.0, 0.0, 0.0])
            elif "caneta" in low:
                vectors.append([0.0, 1.0, 0.0, 0.0])
            elif low.strip():
                vectors.append([0.0, 0.0, 1.0, 0.0])
            else:
                vectors.append([0.0, 0.0, 0.0, 1.0])
        return vectors


def _build_synthetic_battery(
    corpus: list[PublicItemSim],
    queries: list[dict],
    base_dir: Path,
) -> dict[str, Path]:
    embedder = _ToyEmbedder()
    distinct_descs = sorted(
        {it.description for it in corpus if it.modality in ALLOWED_MODALITIES and it.description},
        key=lambda s: s.encode("utf-8"),
    )
    desc_to_idx = {d: idx for idx, d in enumerate(distinct_descs)}

    desc_path = base_dir / "descriptions.jsonl.gz"
    desc_path.parent.mkdir(parents=True, exist_ok=True)
    content_hasher = hashlib.sha256()
    file_hasher = hashlib.sha256()
    with open(desc_path, "wb") as raw_fh:

        class _HW:
            def write(self, data):
                raw = bytes(data)
                file_hasher.update(raw)
                return raw_fh.write(raw)

            def flush(self):
                raw_fh.flush()

            def tell(self):
                return raw_fh.tell()

        with gzip.GzipFile(filename="", mode="wb", fileobj=_HW(), mtime=0) as gz:
            for idx, text in enumerate(distinct_descs):
                line_bytes = (json.dumps({"i": idx, "t": text}, ensure_ascii=False) + "\n").encode(
                    "utf-8"
                )
                content_hasher.update(line_bytes)
                gz.write(line_bytes)

    desc_manifest = {
        "format": 1,
        "rows": len(distinct_descs),
        "file_sha256": file_hasher.hexdigest(),
        "content_sha256": content_hasher.hexdigest(),
        "source": "synthetic",
        "order": 'description COLLATE "C" ascending',
    }
    Path(f"{desc_path}.manifest.json").write_text(json.dumps(desc_manifest), encoding="utf-8")

    allowed_items = sorted(
        [it for it in corpus if it.modality in ALLOWED_MODALITIES],
        key=lambda it: it.id,
    )
    epoch = date(1970, 1, 1)
    items_npz_path = base_dir / "items.npz"
    np.savez(
        items_npz_path,
        item_id=np.array([it.id for it in allowed_items], dtype=np.int64),
        description_index=np.array(
            [-1 if it.description == "" else desc_to_idx[it.description] for it in allowed_items],
            dtype=np.int32,
        ),
        published_on=np.array(
            [(it.published_on - epoch).days for it in allowed_items], dtype=np.int32
        ),
        modality=np.array([it.modality for it in allowed_items], dtype=np.int8),
    )
    items_manifest = {
        "format": 1,
        "rows": len(allowed_items),
        "distinct_description_index_count": len(distinct_descs),
        "descriptions_rows": len(distinct_descs),
        "descriptions_content_sha256": desc_manifest["content_sha256"],
        "empty_description_count": sum(1 for it in allowed_items if it.description == ""),
        "null_description_count": 0,
        "dtypes": {
            "item_id": "int64",
            "description_index": "int32",
            "published_on": "int32",
            "modality": "int8",
        },
        "allowed_modalities": list(ALLOWED_MODALITIES),
        "order": "item_id ascending",
    }
    Path(f"{items_npz_path}.manifest.json").write_text(json.dumps(items_manifest), encoding="utf-8")

    queries_path = base_dir / "queries.jsonl.gz"
    queries_manifest = write_queries_jsonl_gz(queries, queries_path)

    corpus_vec_dir = base_dir / "vectors" / "e5"
    encode_corpus(
        input_path=desc_path,
        output_dir=corpus_vec_dir,
        model=embedder.name,
        revision=embedder.revision,
        prefix="",
        encode_fn=lambda texts: np.array(embedder.embed_passages(texts), dtype=np.float32),
        chunk_rows=4,
        log_fn=lambda _msg: None,
    )

    query_vec_dir = base_dir / "queries_vec" / "e5"
    encode_corpus(
        input_path=queries_path,
        output_dir=query_vec_dir,
        model=embedder.name,
        revision=embedder.revision,
        prefix="",
        encode_fn=lambda texts: np.array(embedder.embed_queries(texts), dtype=np.float32),
        chunk_rows=4,
        log_fn=lambda _msg: None,
    )

    empty_vec_dir = base_dir / "empty_vec" / "e5"
    empty_vec_dir.mkdir(parents=True, exist_ok=True)
    empty_chunk = empty_vec_dir / "chunk-00000.npy"
    empty_arr = np.array(embedder.embed_passages([""]), dtype=np.float32)
    with open(empty_chunk, "wb") as fh:
        np.save(fh, empty_arr)
    empty_manifest = {
        "model": embedder.name,
        "revision": embedder.revision,
        "prefix": "",
        "input_sha256": queries_manifest["empty_passage_file_sha256"],
        "rows": 1,
        "dim": int(empty_arr.shape[1]),
        "dtype": "float32",
        "normalized": True,
        "chunks": [
            {
                "file": "chunk-00000.npy",
                "rows": 1,
                "sha256": hashlib.sha256(empty_chunk.read_bytes()).hexdigest(),
            }
        ],
    }
    (empty_vec_dir / "manifest.json").write_text(json.dumps(empty_manifest), encoding="utf-8")

    return {
        "descriptions": desc_path,
        "items_index": items_npz_path,
        "queries": queries_path,
        "queries_manifest": Path(f"{queries_path}.manifest.json"),
        "corpus_vectors": corpus_vec_dir,
        "query_vectors": query_vec_dir,
        "empty_vectors": empty_vec_dir,
    }


def test_run_national_r1_returns_per_item_expected_recall_at_10(tmp_path: Path):
    """run_national_r1 records expected recall_at_10 per evaluation item and method."""
    survey_day = date(2026, 6, 1)

    # For rep_1_1 ("caderno escolar", gt={1, 2}):
    # - Item 1 hits rank 1 for both BM25 and e5.
    # - Items 2..16 ("material diverso") and item 20 ("caneta esferografica") tie at 0.0 score
    #   for both BM25 and e5 (16 tied items across ranks 2..17, 9 slots left in top-10).
    #   Expected Recall@10 = (1 + 9/16) / 2 = 0.78125.
    # For rep_1_2 ("caneta", gt={20}):
    # - Item 20 hits rank 1 for both BM25 and e5 -> Recall@10 = 1.0.
    corpus = [
        PublicItemSim(
            id=1,
            description="caderno escolar",
            unit="UNIDADE",
            published_on=date(2026, 5, 10),
            modality=6,
            price=Decimal("12.00"),
        ),
        PublicItemSim(
            id=20,
            description="caneta esferografica",
            unit="UNIDADE",
            published_on=date(2026, 5, 11),
            modality=6,
            price=Decimal("2.50"),
        ),
        *[
            PublicItemSim(
                id=idx,
                description="material diverso",
                unit="UNIDADE",
                published_on=date(2026, 5, 12),
                modality=6,
                price=Decimal("5.00"),
            )
            for idx in range(2, 17)
        ],
    ]
    queries = [
        {
            "item_id": "rep_1_1",
            "description": "caderno escolar",
            "survey_date": survey_day,
            "chosen_prices": [Decimal("12.00")],
            "ground_truth": {1, 2},
        },
        {
            "item_id": "rep_1_2",
            "description": "caneta",
            "survey_date": survey_day,
            "chosen_prices": [Decimal("2.50")],
            "ground_truth": {20},
        },
    ]

    paths = _build_synthetic_battery(corpus, queries, tmp_path)
    res = run_national_r1(
        eval_items=queries,
        all_query_items=queries,
        descriptions_path=paths["descriptions"],
        items_index_path=paths["items_index"],
        model_dirs={"e5": paths["corpus_vectors"]},
        query_dirs={"e5": paths["query_vectors"]},
        empty_dirs={"e5": paths["empty_vectors"]},
        queries_manifest_path=paths["queries_manifest"],
        split_name="tuning",
        split_hash="h",
        synthetic=True,
        top_n=20,
        n_bootstrap_resamples=50,
        seed=42,
    )

    expected_existing_keys = {
        "split",
        "synthetic",
        "items_count",
        "top_n",
        "n",
        "finalist",
        "split_hash",
        "index_coverage",
        "tie_sensitivity",
        "methods",
        "constants",
        "r1_acceptance",
        "r2_acceptance",
        "r2",
        "r2_status",
        "ranked_ids_by_method",
        "provenance",
    }
    assert expected_existing_keys.issubset(res.keys())

    assert "per_item" in res
    assert list(res["per_item"].keys()) == ["rep_1_1", "rep_1_2"]

    assert set(res["per_item"]["rep_1_1"]["recall_at_10"].keys()) == {"bm25", "e5"}
    assert set(res["per_item"]["rep_1_2"]["recall_at_10"].keys()) == {"bm25", "e5"}

    assert res["per_item"]["rep_1_1"]["recall_at_10"]["bm25"] == pytest.approx(0.78125)
    assert res["per_item"]["rep_1_1"]["recall_at_10"]["e5"] == pytest.approx(0.78125)
    assert res["per_item"]["rep_1_2"]["recall_at_10"]["bm25"] == pytest.approx(1.0)
    assert res["per_item"]["rep_1_2"]["recall_at_10"]["e5"] == pytest.approx(1.0)

    for method in ("bm25", "e5"):
        mean_r10 = (
            sum(res["per_item"][qid]["recall_at_10"][method] for qid in ("rep_1_1", "rep_1_2"))
            / 2.0
        )
        assert mean_r10 == pytest.approx(res["methods"][method]["metrics"]["recall_at_10"])
