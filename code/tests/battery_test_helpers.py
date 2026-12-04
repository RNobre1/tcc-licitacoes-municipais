"""Shared synthetic battery builders and fake tokenizer for national R1 tests."""

from __future__ import annotations

import gzip
import hashlib
import json
import math
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np

from evaluation.battery.export import write_queries_jsonl_gz
from evaluation.battery.vectors import encode_corpus
from evaluation.benchmark import (
    ALLOWED_MODALITIES,
    PublicItemSim,
    _normalized_candidate_unit,
    resolve_candidate_price,
)


class WhitespaceSpecialTokenizer:
    """Fake tokenizer returning 1 token per whitespace word plus 2 special tokens."""

    def __init__(self) -> None:
        self.calls: list[str] = []

    def __call__(self, text: str, *, add_special_tokens: bool = False) -> dict[str, list[int]]:
        assert add_special_tokens is True
        self.calls.append(text)
        tokens = text.split()
        ids = [101] + list(range(1, len(tokens) + 1)) + [102]
        return {"input_ids": ids}


class KeywordAxisEmbedder:
    """Deterministic fake embedder mapping distinct item keywords onto orthogonal unit axes."""

    name: str = "axis-embed"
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
            if "caneta" in low:
                vectors.append([1.0, 0.0, 0.0, 0.0])
            elif "caderno" in low:
                vectors.append([0.0, 1.0, 0.0, 0.0])
            elif low.strip():
                vectors.append([0.0, 0.0, 1.0, 0.0])
            else:
                vectors.append([0.0, 0.0, 0.0, 1.0])
        return vectors


def _resolved_price_float(item: PublicItemSim) -> float:
    p_val = getattr(item, "price", None)
    if p_val is None:
        p_val = resolve_candidate_price(item, prefer_awarded=True)
    if p_val is None:
        return math.nan
    p_f = float(p_val)
    return p_f if p_f > 0 else math.nan


def build_synthetic_battery(
    corpus: list[PublicItemSim],
    queries: list[dict[str, Any]],
    base_dir: Path,
    *,
    embedder: Any | None = None,
) -> dict[str, Path]:
    """Build synthetic descriptions, items.npz, queries, and vector dirs on disk."""
    active_embedder = embedder if embedder is not None else KeywordAxisEmbedder()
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
    norm_units = [_normalized_candidate_unit(it) for it in allowed_items]
    unit_vocab = sorted(set(norm_units))
    unit_to_code = {u: idx for idx, u in enumerate(unit_vocab)}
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
        price=np.array([_resolved_price_float(it) for it in allowed_items], dtype=np.float64),
        unit=np.array([unit_to_code[u] for u in norm_units], dtype=np.int32),
    )
    items_manifest = {
        "format": 2,
        "rows": len(allowed_items),
        "distinct_description_index_count": len(distinct_descs),
        "descriptions_rows": len(distinct_descs),
        "descriptions_content_sha256": desc_manifest["content_sha256"],
        "empty_description_count": sum(1 for it in allowed_items if it.description == ""),
        "null_description_count": 0,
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
    }
    Path(f"{items_npz_path}.manifest.json").write_text(json.dumps(items_manifest), encoding="utf-8")

    queries_path = base_dir / "queries.jsonl.gz"
    queries_manifest = write_queries_jsonl_gz(queries, queries_path)

    corpus_vec_dir = base_dir / "vectors" / "e5"
    encode_corpus(
        input_path=desc_path,
        output_dir=corpus_vec_dir,
        model=active_embedder.name,
        revision=active_embedder.revision,
        prefix="",
        encode_fn=lambda texts: np.array(active_embedder.embed_passages(texts), dtype=np.float32),
        chunk_rows=4,
        log_fn=lambda _msg: None,
    )

    query_vec_dir = base_dir / "queries_vec" / "e5"
    encode_corpus(
        input_path=queries_path,
        output_dir=query_vec_dir,
        model=active_embedder.name,
        revision=active_embedder.revision,
        prefix="",
        encode_fn=lambda texts: np.array(active_embedder.embed_queries(texts), dtype=np.float32),
        chunk_rows=4,
        log_fn=lambda _msg: None,
    )

    empty_vec_dir = base_dir / "empty_vec" / "e5"
    empty_vec_dir.mkdir(parents=True, exist_ok=True)
    empty_chunk = empty_vec_dir / "chunk-00000.npy"
    empty_arr = np.array(active_embedder.embed_passages([""]), dtype=np.float32)
    with open(empty_chunk, "wb") as fh:
        np.save(fh, empty_arr)
    empty_manifest = {
        "model": active_embedder.name,
        "revision": active_embedder.revision,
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
