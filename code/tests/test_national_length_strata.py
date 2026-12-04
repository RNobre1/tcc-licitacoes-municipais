"""Tests for Serafim length strata in run_national_r1 and run_national_benchmark."""

from __future__ import annotations

import gzip
import hashlib
import json
from datetime import date
from decimal import Decimal
from pathlib import Path

import numpy as np
import pytest
from django.core.management import call_command

from evaluation.battery.export import write_queries_jsonl_gz
from evaluation.battery.national import (
    DEFAULT_LENGTH_MODEL,
    DEFAULT_LENGTH_REVISION,
    DEFAULT_LENGTH_THRESHOLD,
    is_long_description,
    run_national_r1,
)
from evaluation.battery.vectors import encode_corpus
from evaluation.benchmark import ALLOWED_MODALITIES, PublicItemSim, create_dataset_split


class _WhitespaceSpecialTokenizer:
    """Fake tokenizer returning 1 token per word plus 2 special tokens."""

    def __init__(self) -> None:
        self.calls: list[str] = []

    def __call__(self, text: str, *, add_special_tokens: bool = False) -> dict[str, list[int]]:
        assert add_special_tokens is True
        self.calls.append(text)
        tokens = text.split()
        ids = [101] + list(range(1, len(tokens) + 1)) + [102]
        return {"input_ids": ids}


class _AxisEmbedder:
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


def _build_battery(
    corpus: list[PublicItemSim],
    queries: list[dict],
    base_dir: Path,
) -> dict[str, Path]:
    embedder = _AxisEmbedder()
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


def test_is_long_description_threshold_and_empty_handling():
    """Boundary at > 128 tokens (no truncation, no prefix) and empty descriptions stay short."""
    tok = _WhitespaceSpecialTokenizer()
    at_limit = " ".join(["termo"] * 126)  # 126 words + 2 special tokens = 128
    over_limit = " ".join(["termo"] * 127)  # 127 words + 2 special tokens = 129
    very_long = " ".join(["termo"] * 300)  # must not truncate before counting

    assert is_long_description(at_limit, tok, threshold=128) is False
    assert is_long_description(over_limit, tok, threshold=128) is True
    assert is_long_description(very_long, tok, threshold=301) is True
    assert is_long_description("", tok, threshold=0) is False
    assert tok.calls == [at_limit, over_limit, very_long]


def test_run_national_r1_length_strata_rules_and_hand_computed_means(tmp_path: Path):
    """Verify strata assignment rules (C(q), empty, duplicate desc) and exact per-stratum means."""
    survey_day = date(2026, 6, 1)
    # Threshold = 6 tokens -> > 4 whitespace words (with +2 special tokens) is long, <= 4 is short.
    short_caneta = "caneta azul"  # 2 + 2 = 4 <= 6 -> short
    long_caneta = "caneta azul ponta fina retratil escolar"  # 6 + 2 = 8 > 6 -> long
    short_caderno = "caderno capa dura"  # 3 + 2 = 5 <= 6 -> short
    long_outside_cq = (
        "caderno espiral universitario duzentas folhas pautado"  # 6 + 2 = 8 > 6 -> long
    )

    corpus = [
        # Long relevant for q_long (id 1) alongside short relevant (ids 2, 3 sharing description)
        PublicItemSim(
            id=1,
            description=long_caneta,
            unit="UNIDADE",
            published_on=date(2026, 5, 10),
            modality=6,
            price=Decimal("3.00"),
        ),
        PublicItemSim(
            id=2,
            description=short_caneta,
            unit="UNIDADE",
            published_on=date(2026, 5, 11),
            modality=6,
            price=Decimal("2.00"),
        ),
        PublicItemSim(
            id=3,
            description=short_caneta,  # same description as id 2
            unit="UNIDADE",
            published_on=date(2026, 5, 12),
            modality=6,
            price=Decimal("2.10"),
        ),
        # Short relevant for q_short_out_cq (id 10 inside C(q), id 11 outside C(q) date window)
        PublicItemSim(
            id=10,
            description=short_caderno,
            unit="UNIDADE",
            published_on=date(2026, 5, 15),
            modality=6,
            price=Decimal("15.00"),
        ),
        PublicItemSim(
            id=11,
            description=long_outside_cq,
            unit="UNIDADE",
            published_on=date(2024, 1, 1),  # > 366 days before 2026-06-01 -> outside C(q)
            modality=6,
            price=Decimal("20.00"),
        ),
        # Relevant item with empty description inside C(q) for q_empty
        PublicItemSim(
            id=20,
            description="",
            unit="UNIDADE",
            published_on=date(2026, 5, 16),
            modality=6,
            price=Decimal("5.00"),
        ),
        # Non-relevant distractors with empty/other descriptions so empty item ranks outside top 10
        *[
            PublicItemSim(
                id=idx,
                description="borracha branca escolar",
                unit="UNIDADE",
                published_on=date(2026, 5, 18),
                modality=6,
                price=Decimal("1.50"),
            )
            for idx in range(30, 42)
        ],
    ]

    queries = [
        {
            "item_id": "q_long",
            "description": "caneta azul",
            "survey_date": survey_day,
            "chosen_prices": [Decimal("2.00")],
            "ground_truth": {1, 2, 3},
        },
        {
            "item_id": "q_short_out_cq",
            "description": "caderno capa dura",
            "survey_date": survey_day,
            "chosen_prices": [Decimal("15.00")],
            "ground_truth": {10, 11},
        },
        {
            "item_id": "q_empty",
            "description": "item sem match",
            "survey_date": survey_day,
            "chosen_prices": [Decimal("5.00")],
            "ground_truth": {20},
        },
    ]

    paths = _build_battery(corpus, queries, tmp_path)
    tok = _WhitespaceSpecialTokenizer()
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
        length_model="fake/serafim",
        length_revision="rev-1",
        length_threshold=6,
        length_tokenizer=tok,
    )

    # Stratum assignments
    assert res["per_item"]["q_long"]["length_stratum"] == "long"
    assert res["per_item"]["q_short_out_cq"]["length_stratum"] == "short"
    assert res["per_item"]["q_empty"]["length_stratum"] == "short"

    # Distinct descriptions inside C(q) relevant items: {long_caneta, short_caneta, short_caderno}
    # long_outside_cq is outside C(q), "" is empty, and short_caneta appears twice -> tokenized once
    assert sorted(tok.calls) == sorted([long_caneta, short_caneta, short_caderno])
    assert len(tok.calls) == 3

    # Hand computation of per-item Recall@10:
    # C(q) has 17 items (ids 1, 2, 3, 10, 20, and 30..41).
    # - q_long (gt={1, 2, 3}): ids 1, 2, 3 all rank in top 3 for both bm25 and e5 -> 1.0
    # - q_short_out_cq (gt={10, 11}; id 11 outside C(q)): only id 10 in C(q) ranks #1 -> 1/2 = 0.5
    # - q_empty (gt={20}, empty desc):
    #   bm25 gives 0.0 to zero-overlap queries, tying all 17 items in C(q) -> 10/17
    #   e5 puts "item sem match" on axis 2, tying with the 12 "borracha..." docs (12 items), leaving
    #   "empty" at axis 3 below them (ranks 13..17) -> 0.0
    assert res["per_item"]["q_long"]["recall_at_10"]["bm25"] == pytest.approx(1.0)
    assert res["per_item"]["q_short_out_cq"]["recall_at_10"]["bm25"] == pytest.approx(0.5)
    assert res["per_item"]["q_empty"]["recall_at_10"]["bm25"] == pytest.approx(10.0 / 17.0)

    assert res["per_item"]["q_long"]["recall_at_10"]["e5"] == pytest.approx(1.0)
    assert res["per_item"]["q_short_out_cq"]["recall_at_10"]["e5"] == pytest.approx(0.5)
    assert res["per_item"]["q_empty"]["recall_at_10"]["e5"] == pytest.approx(0.0)

    strata = res["length_strata"]
    assert strata["model"] == "fake/serafim"
    assert strata["revision"] == "rev-1"
    assert strata["threshold"] == 6
    assert strata["strata"]["long"]["items_count"] == 1
    assert strata["strata"]["short"]["items_count"] == 2

    assert strata["strata"]["long"]["methods"]["bm25"]["recall_at_10"] == pytest.approx(1.0)
    assert strata["strata"]["long"]["methods"]["e5"]["recall_at_10"] == pytest.approx(1.0)

    expected_short_bm25 = (0.5 + (10.0 / 17.0)) / 2.0
    expected_short_e5 = (0.5 + 0.0) / 2.0
    assert strata["strata"]["short"]["methods"]["bm25"]["recall_at_10"] == pytest.approx(
        expected_short_bm25
    )
    assert strata["strata"]["short"]["methods"]["e5"]["recall_at_10"] == pytest.approx(
        expected_short_e5
    )
    for method in ("bm25", "e5"):
        weighted = (
            strata["strata"]["short"]["items_count"]
            * strata["strata"]["short"]["methods"][method]["recall_at_10"]
            + strata["strata"]["long"]["items_count"]
            * strata["strata"]["long"]["methods"][method]["recall_at_10"]
        ) / res["items_count"]
        assert weighted == pytest.approx(res["methods"][method]["metrics"]["recall_at_10"])


def test_run_national_r1_empty_long_stratum(tmp_path: Path):
    """When no item falls in long stratum, count is 0 and mean recall_at_10 is 0.0."""
    survey_day = date(2026, 6, 1)
    corpus = [
        PublicItemSim(
            id=1,
            description="caneta azul",
            unit="UNIDADE",
            published_on=date(2026, 5, 10),
            modality=6,
            price=Decimal("2.00"),
        ),
    ]
    queries = [
        {
            "item_id": "q_1",
            "description": "caneta azul",
            "survey_date": survey_day,
            "chosen_prices": [Decimal("2.00")],
            "ground_truth": {1},
        },
    ]
    paths = _build_battery(corpus, queries, tmp_path)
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
        length_threshold=128,
        length_tokenizer=_WhitespaceSpecialTokenizer(),
    )
    assert res["length_strata"]["strata"]["short"]["items_count"] == 1
    assert res["length_strata"]["strata"]["long"]["items_count"] == 0
    assert res["length_strata"]["strata"]["long"]["methods"]["bm25"]["recall_at_10"] == 0.0
    assert res["length_strata"]["strata"]["long"]["methods"]["e5"]["recall_at_10"] == 0.0


@pytest.mark.django_db
def test_run_national_benchmark_cli_length_flags_and_no_dry_run_load(monkeypatch, tmp_path: Path):
    """CLI exposes --length-* flags, skips tokenizer in --dry-run, passes it when scoring."""
    from transformers import AutoTokenizer

    from ingestion.models import PublicItem

    survey_day = date(2026, 6, 1)
    long_desc = " ".join(["caneta"] * 6)
    corpus = [
        PublicItemSim(
            id=1,
            description=long_desc,
            unit="UNIDADE",
            published_on=date(2026, 5, 10),
            modality=6,
            price=Decimal("2.00"),
        ),
        PublicItemSim(
            id=2,
            description="caderno azul",
            unit="UNIDADE",
            published_on=date(2026, 5, 11),
            modality=6,
            price=Decimal("10.00"),
        ),
    ]
    for it in corpus:
        PublicItem.objects.create(
            cnpj="11111111000111",
            year=2026,
            purchase_sequence=100,
            item_number=it.id,
            pk=it.id,
            description=it.description,
            unit=it.unit,
            quantity=Decimal("1"),
            estimated_unit_price=it.price,
            awarded_unit_price=None,
            secret_budget=False,
            published_on=it.published_on,
            agency_name="Prefeitura Ficticia",
            agency_cnpj="11111111000111",
            state="PA",
            modality=it.modality,
            item_kind="product",
        )

    queries = [
        {
            "item_id": "rep1_1",
            "report_id": "rep1",
            "description": "caneta",
            "unit": "UNIDADE",
            "survey_date": survey_day,
            "chosen_prices": [Decimal("2.00")],
            "ground_truth": {1},
        },
        {
            "item_id": "rep1_2",
            "report_id": "rep1",
            "description": "caderno azul",
            "unit": "UNIDADE",
            "survey_date": survey_day,
            "chosen_prices": [Decimal("10.00")],
            "ground_truth": {2},
        },
    ]

    eval_dir = tmp_path / "avaliacao"
    eval_dir.mkdir()
    split = create_dataset_split(queries, tuning_fraction=1.0, seed=42)
    (eval_dir / "dataset_split.json").write_text(
        json.dumps(
            {
                "tuning_items": list(split.tuning_items),
                "measurement_items": list(split.measurement_items),
                "sha256_hash": split.sha256_hash,
            }
        ),
        encoding="utf-8",
    )
    resolved_items = {}
    for q in queries:
        rep_id, it_num_str = q["item_id"].rsplit("_", 1)
        for gt_idx, gt_id in enumerate(sorted(q["ground_truth"]), start=1):
            resolved_items[f"{rep_id}_it{it_num_str}_p{gt_idx}"] = {
                "cnpj": "11111111000111",
                "year": 2026,
                "purchase_sequence": 100,
                "item_number": gt_id,
                "found": True,
                "item_kind": "product",
            }
    (eval_dir / "ground_truth_resolved.json").write_text(
        json.dumps({"resolved_items": resolved_items}), encoding="utf-8"
    )
    (eval_dir / "report_rep1.json").write_text(
        json.dumps(
            {
                "report_id": "rep1",
                "survey_end": survey_day.strftime("%d/%m/%Y"),
                "items": [
                    {
                        "item_number": int(q["item_id"].rsplit("_", 1)[1]),
                        "description": q["description"],
                        "unit": q["unit"],
                        "chosen_prices": [{"unit_price": str(p)} for p in q["chosen_prices"]],
                    }
                    for q in queries
                ],
            }
        ),
        encoding="utf-8",
    )

    battery_dir = tmp_path / "battery"
    paths = _build_battery(corpus, queries, battery_dir)

    loader_calls: list[tuple[str, str | None]] = []
    fake_tok = _WhitespaceSpecialTokenizer()

    def _fake_from_pretrained(model_name: str, *, revision: str | None = None):
        loader_calls.append((model_name, revision))
        return fake_tok

    note_path = tmp_path / "synthetic-thresholds.md"
    note_path.write_text("---\nstatus: aceita\n---\n", encoding="utf-8")
    monkeypatch.setattr(
        "evaluation.management.commands.run_national_benchmark.check_thresholds_note_guard",
        lambda _p, split_hash=None, tuning_output_hash=None: "synthetic note",
    )
    monkeypatch.setattr(AutoTokenizer, "from_pretrained", staticmethod(_fake_from_pretrained))

    # 1. --dry-run must NOT call AutoTokenizer.from_pretrained
    call_command(
        "run_national_benchmark",
        split="tuning",
        eval_dir=str(eval_dir),
        pattern="report_*.json",
        thresholds_note=str(note_path),
        queries_output=str(tmp_path / "dry" / "queries.jsonl.gz"),
        allow_real_data=True,
        dry_run=True,
    )
    assert loader_calls == []

    # 2. Scoring with defaults uses DEFAULT_LENGTH_MODEL/REVISION/THRESHOLD
    out_default = eval_dir / "out_default.json"
    call_command(
        "run_national_benchmark",
        split="tuning",
        eval_dir=str(eval_dir),
        pattern="report_*.json",
        thresholds_note=str(note_path),
        descriptions=str(paths["descriptions"]),
        items_index=str(paths["items_index"]),
        queries_output=str(paths["queries"]),
        model_dir=[f"e5={paths['corpus_vectors']}"],
        query_dir=[f"e5={paths['query_vectors']}"],
        empty_dir=[f"e5={paths['empty_vectors']}"],
        output=str(out_default),
        allow_real_data=True,
    )
    assert loader_calls == [(DEFAULT_LENGTH_MODEL, DEFAULT_LENGTH_REVISION)]
    default_data = json.loads(out_default.read_text(encoding="utf-8"))
    assert default_data["length_strata"]["model"] == DEFAULT_LENGTH_MODEL
    assert default_data["length_strata"]["revision"] == DEFAULT_LENGTH_REVISION
    assert default_data["length_strata"]["threshold"] == DEFAULT_LENGTH_THRESHOLD

    # 3. Scoring with custom flags overrides model, revision, threshold
    loader_calls.clear()
    out_custom = eval_dir / "out_custom.json"
    call_command(
        "run_national_benchmark",
        split="tuning",
        eval_dir=str(eval_dir),
        pattern="report_*.json",
        thresholds_note=str(note_path),
        descriptions=str(paths["descriptions"]),
        items_index=str(paths["items_index"]),
        queries_output=str(paths["queries"]),
        model_dir=[f"e5={paths['corpus_vectors']}"],
        query_dir=[f"e5={paths['query_vectors']}"],
        empty_dir=[f"e5={paths['empty_vectors']}"],
        length_model="custom/model",
        length_revision="abc123",
        length_threshold=6,
        output=str(out_custom),
        allow_real_data=True,
    )
    assert loader_calls == [("custom/model", "abc123")]
    custom_data = json.loads(out_custom.read_text(encoding="utf-8"))
    assert custom_data["length_strata"]["model"] == "custom/model"
    assert custom_data["length_strata"]["revision"] == "abc123"
    assert custom_data["length_strata"]["threshold"] == 6
    assert custom_data["per_item"]["rep1_1"]["length_stratum"] == "long"
    assert custom_data["per_item"]["rep1_2"]["length_stratum"] == "short"
    assert custom_data["length_strata"]["strata"]["long"]["items_count"] == 1
    assert custom_data["length_strata"]["strata"]["short"]["items_count"] == 1
