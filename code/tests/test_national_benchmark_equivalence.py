"""Equivalence, guard, provenance, and no-oracle tests for national R1 runner."""

import gzip
import hashlib
import itertools
import json
import math
import random
from datetime import date
from decimal import Decimal
from fractions import Fraction
from pathlib import Path

import numpy as np
import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from evaluation.battery.export import write_queries_jsonl_gz
from evaluation.battery.price_index import DatePriceIndex
from evaluation.battery.vectors import encode_corpus
from evaluation.benchmark import (
    ALLOWED_MODALITIES,
    BenchmarkOrchestrator,
    BM25SearchMethod,
    FakeDeterministicEmbeddingModel,
    PublicItemSim,
    SemanticSearchMethod,
    _normalized_candidate_unit,
    compute_expected_recall_at_k_from_groups,
    compute_recall_at_k,
    create_dataset_split,
    filter_candidate_corpus,
    resolve_candidate_price,
)
from tests.battery_test_helpers import WhitespaceSpecialTokenizer


class _AltWeakEmbeddingModel:
    """Second deterministic model that differs from FakeDeterministicEmbeddingModel."""

    name: str = "alt-weak-embed"
    revision: str = "v1"
    dimension: int = 8

    def embed_queries(self, queries):
        vectors = []
        for text in queries:
            vector = [0.0] * self.dimension
            if text.strip():
                vector[0] = 1.0
            vectors.append(vector)
        return vectors

    def embed_passages(self, passages):
        vectors = []
        for text in passages:
            vector = [0.0] * self.dimension
            if text.strip():
                # Only matches "caneta" docs on axis 0; other passages sit on orthogonal axis 1
                idx = 0 if "caneta" in text.lower() else 1
                vector[idx] = 1.0
            vectors.append(vector)
        return vectors


def _write_vectors_dir_raw(
    out_dir: Path,
    vectors: np.ndarray,
    *,
    model_name: str,
    revision: str,
    prefix: str,
    input_sha256: str = "synthetic",
) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    chunk_path = out_dir / "chunk-00000.npy"
    f32 = np.asarray(vectors, dtype=np.float32)
    with open(chunk_path, "wb") as fh:
        np.save(fh, f32)
    sha = hashlib.sha256(chunk_path.read_bytes()).hexdigest()
    manifest = {
        "model": model_name,
        "revision": revision,
        "prefix": prefix,
        "input_sha256": input_sha256,
        "rows": int(f32.shape[0]),
        "dim": int(f32.shape[1]),
        "dtype": "float32",
        "normalized": True,
        "chunks": [{"file": "chunk-00000.npy", "rows": int(f32.shape[0]), "sha256": sha}],
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return out_dir


def _encode_model_artifact_dirs(
    *,
    embedder,
    desc_path: Path,
    queries_path: Path,
    empty_passage_sha256: str,
    model_root: Path,
) -> dict[str, Path]:
    corpus_vec_dir = model_root / "corpus"
    encode_corpus(
        input_path=desc_path,
        output_dir=corpus_vec_dir,
        model=embedder.name,
        revision=embedder.revision,
        prefix="",
        encode_fn=lambda texts: np.array(embedder.embed_passages(texts), dtype=np.float32),
        chunk_rows=3,
        log_fn=lambda _msg: None,
    )

    query_vec_dir = model_root / "queries"
    encode_corpus(
        input_path=queries_path,
        output_dir=query_vec_dir,
        model=embedder.name,
        revision=embedder.revision,
        prefix="",
        encode_fn=lambda texts: np.array(embedder.embed_queries(texts), dtype=np.float32),
        chunk_rows=2,
        log_fn=lambda _msg: None,
    )

    empty_vec_dir = _write_vectors_dir_raw(
        model_root / "empty",
        np.array(embedder.embed_passages([""]), dtype=np.float32),
        model_name=embedder.name,
        revision=embedder.revision,
        prefix="",
        input_sha256=empty_passage_sha256,
    )
    return {
        "corpus": corpus_vec_dir,
        "queries": query_vec_dir,
        "empty": empty_vec_dir,
    }


def _write_synthetic_vectors(
    items_corpus: list[PublicItemSim],
    queries: list[dict],
    base_dir: Path,
    model_name: str = "fake-embed",
    revision: str = "v1",
    extra_models: dict[str, object] | None = None,
) -> dict[str, object]:
    """Build descriptions.jsonl.gz, items.npz (with -1 for empty), and vectors dirs."""
    embedder = FakeDeterministicEmbeddingModel()
    embedder.name = model_name
    embedder.revision = revision

    # Non-empty distinct descriptions for allowed modalities, sorted by UTF-8 bytes (C collation)
    distinct_descs = sorted(
        {
            it.description
            for it in items_corpus
            if it.modality in ALLOWED_MODALITIES and it.description
        },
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

    # Export items.npz (allowed modalities sorted by item_id ascending; empty "" -> -1)
    allowed_items = sorted(
        [it for it in items_corpus if it.modality in ALLOWED_MODALITIES],
        key=lambda it: it.id,
    )
    empty_count = sum(1 for it in allowed_items if it.description == "")
    epoch = date(1970, 1, 1)
    item_id_arr = np.array([it.id for it in allowed_items], dtype=np.int64)
    desc_idx_arr = np.array(
        [-1 if it.description == "" else desc_to_idx[it.description] for it in allowed_items],
        dtype=np.int32,
    )
    pub_days_arr = np.array(
        [(it.published_on - epoch).days for it in allowed_items], dtype=np.int32
    )
    mod_arr = np.array([it.modality for it in allowed_items], dtype=np.int8)
    resolved_prices = []
    for it in allowed_items:
        p_val = getattr(it, "price", None)
        if p_val is None:
            p_val = resolve_candidate_price(it, prefer_awarded=True)
        resolved_prices.append(
            float(p_val) if (p_val is not None and float(p_val) > 0) else math.nan
        )
    price_arr = np.array(resolved_prices, dtype=np.float64)
    norm_units = [_normalized_candidate_unit(it) for it in allowed_items]
    unit_vocab = sorted(set(norm_units))
    unit_to_code = {u: idx for idx, u in enumerate(unit_vocab)}
    unit_arr = np.array([unit_to_code[u] for u in norm_units], dtype=np.int32)

    items_npz_path = base_dir / "items.npz"
    np.savez(
        items_npz_path,
        item_id=item_id_arr,
        description_index=desc_idx_arr,
        published_on=pub_days_arr,
        modality=mod_arr,
        price=price_arr,
        unit=unit_arr,
    )
    items_manifest = {
        "format": 2,
        "rows": len(allowed_items),
        "distinct_description_index_count": len(distinct_descs),
        "descriptions_rows": len(distinct_descs),
        "descriptions_content_sha256": desc_manifest["content_sha256"],
        "empty_description_count": empty_count,
        "null_description_count": 0,
        "sample_seed": 42,
        "sample_checked": len(distinct_descs),
        "sample_distinct_indices_checked": len(distinct_descs),
        "sample_mismatches": 0,
        "price_unit_sample_checked": len(allowed_items),
        "price_unit_sample_mismatches": 0,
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
    empty_sha = queries_manifest["empty_passage_file_sha256"]

    primary_dirs = _encode_model_artifact_dirs(
        embedder=embedder,
        desc_path=desc_path,
        queries_path=queries_path,
        empty_passage_sha256=empty_sha,
        model_root=base_dir / "vectors_primary",
    )

    extra_dirs: dict[str, dict[str, Path]] = {}
    if extra_models:
        for key, extra_embedder in extra_models.items():
            extra_dirs[key] = _encode_model_artifact_dirs(
                embedder=extra_embedder,
                desc_path=desc_path,
                queries_path=queries_path,
                empty_passage_sha256=empty_sha,
                model_root=base_dir / f"vectors_{key}",
            )

    return {
        "descriptions": desc_path,
        "items_index": items_npz_path,
        "corpus_vectors": primary_dirs["corpus"],
        "query_vectors": primary_dirs["queries"],
        "empty_vectors": primary_dirs["empty"],
        "queries": queries_path,
        "empty_passage": Path(queries_manifest["empty_passage_path"]),
        "extra_dirs": extra_dirs,
    }


def _build_equivalence_fixture():
    """Build synthetic fixture covering ties, >16 dupes, cross-chunk cutoffs, empty, and neg IDF."""
    corpus: list[PublicItemSim] = []

    # 1. Interleaved 18 identical descriptions (>16 defeats numpy quicksort insertion threshold!)
    #    Even IDs 100..134 use "Papel sulfite A4 75g branco"; interleaved odd IDs 101..135 use
    #    filler/other descriptions so cq_non_empty_desc is unsorted prior to argsort.
    for idx in range(18):
        corpus.append(
            PublicItemSim(
                id=100 + 2 * idx,
                description="Papel sulfite A4 75g branco",
                price=Decimal("20"),
                unit="UNIDADE",
                published_on=date(2026, 5, 1 + (idx % 15)),
                modality=6 if idx % 2 == 0 else 7,
            )
        )
        corpus.append(
            PublicItemSim(
                id=101 + 2 * idx,
                description=f"Parafuso sextavado galvanizado lote {idx:02d}",
                price=Decimal("5"),
                unit="UNIDADE",
                published_on=date(2026, 3, 1 + (idx % 20)),
                modality=6,
            )
        )

    # 2. Cross-chunk cutoff tie for q_1 AND >2 tied descriptions:
    #    18 items of "Papel sulfite A4 75g branco" rank #1..18 for q_1;
    #    then three permutations of the same words ("Caderno...", "Escolar...", "Sulfite...")
    #    span different chunks and tie at cutoff_q around rank 19..21!
    corpus.extend(
        [
            PublicItemSim(
                id=201,
                description="Caderno sulfite escolar azul",
                price=Decimal("15"),
                unit="UNIDADE",
                published_on=date(2026, 5, 12),
                modality=8,
            ),
            PublicItemSim(
                id=202,
                description="Escolar sulfite caderno azul",
                price=Decimal("15"),
                unit="UNIDADE",
                published_on=date(2026, 5, 12),
                modality=8,
            ),
            PublicItemSim(
                id=203,
                description="Sulfite escolar azul caderno",
                price=Decimal("15"),
                unit="UNIDADE",
                published_on=date(2026, 5, 12),
                modality=8,
            ),
            # Interleaved item IDs across tied descriptions (catches itertools.chain vs heapq.merge)
            PublicItemSim(
                id=210,
                description="Caneta azul esferografica fina",
                price=Decimal("2"),
                unit="UNIDADE",
                published_on=date(2026, 4, 15),
                modality=6,
            ),
            PublicItemSim(
                id=211,
                description="Fina esferografica azul caneta",
                price=Decimal("3"),
                unit="UNIDADE",
                published_on=date(2026, 4, 16),
                modality=6,
            ),
            PublicItemSim(
                id=214,
                description="Caneta azul esferografica fina",
                price=Decimal("2"),
                unit="UNIDADE",
                published_on=date(2026, 4, 17),
                modality=6,
            ),
            PublicItemSim(
                id=215,
                description="Fina esferografica azul caneta",
                price=Decimal("3"),
                unit="UNIDADE",
                published_on=date(2026, 4, 18),
                modality=6,
            ),
            PublicItemSim(
                id=218,
                description="Caneta azul esferografica fina",
                price=Decimal("2"),
                unit="UNIDADE",
                published_on=date(2026, 4, 19),
                modality=6,
            ),
            PublicItemSim(
                id=219,
                description="Fina esferografica azul caneta",
                price=Decimal("3"),
                unit="UNIDADE",
                published_on=date(2026, 4, 20),
                modality=6,
            ),
            # Relevant item in rank 6..15 for q_1 & q_2 (kills top_depth=top_n=5!)
            PublicItemSim(
                id=230,
                description="Agenda resma papel",
                price=Decimal("12"),
                unit="UNIDADE",
                published_on=date(2026, 5, 1),
                modality=6,
            ),
            # Earlier date item (inside 2025-05-20..2026-05-20 window)
            PublicItemSim(
                id=240,
                description="Grampeador metalico grande mesa",
                price=Decimal("30"),
                unit="UNIDADE",
                published_on=date(2025, 6, 15),
                modality=6,
            ),
            # Out-of-window items (too old for 2026-06-01, and future relative to 2026-06-01)
            PublicItemSim(
                id=250,
                description="Papel sulfite A4 75g branco",  # OUT OF WINDOW for 2026-06-01
                price=Decimal("19"),
                unit="UNIDADE",
                published_on=date(2025, 5, 31),
                modality=6,
            ),
            PublicItemSim(
                id=251,
                description="Papel sulfite A4 75g branco",  # future relative to 2026-06-01
                price=Decimal("22"),
                unit="UNIDADE",
                published_on=date(2026, 6, 2),
                modality=6,
            ),
            # Disallowed modality item
            PublicItemSim(
                id=252,
                description="Caneta azul esferografica fina",
                price=Decimal("1.5"),
                unit="UNIDADE",
                published_on=date(2026, 5, 1),
                modality=5,  # NOT in ALLOWED_MODALITIES (6, 7, 8)
            ),
            # 3 empty-description items inside 2026 C(q) so empty_count (3) != desc_counts[-1] (1)!
            PublicItemSim(
                id=260,
                description="",
                price=Decimal("4"),
                unit="UNIDADE",
                published_on=date(2026, 5, 15),
                modality=6,
            ),
            PublicItemSim(
                id=261,
                description="",
                price=Decimal("4"),
                unit="UNIDADE",
                published_on=date(2026, 5, 16),
                modality=6,
            ),
            PublicItemSim(
                id=262,
                description="",
                price=Decimal("4"),
                unit="UNIDADE",
                published_on=date(2026, 5, 17),
                modality=6,
            ),
            # Empty item outside 2026 window
            PublicItemSim(
                id=263,
                description="",
                price=Decimal("4"),
                unit="UNIDADE",
                published_on=date(2025, 5, 1),
                modality=6,
            ),
            # Unique last description in C-collation order (desc_counts[-1] == 1)
            PublicItemSim(
                id=270,
                description="Zebra unica etiqueta final",
                price=Decimal("9"),
                unit="UNIDADE",
                published_on=date(2026, 5, 1),
                modality=6,
            ),
        ]
    )

    # 3. Disjoint 2020 C(q) where EVERY active term appears in > 50% of documents -> average_idf < 0
    #    14 items total in 2020 window:
    #      "unificado": 12/14, "geral": 10/14, "base": 8/14 (all > 7 -> all negative raw IDF)
    #      2 empty items (id 300, 301) get BM25 0.0 and rank ABOVE negative-score docs!
    for idx in range(2):
        corpus.append(
            PublicItemSim(
                id=300 + idx,
                description="",
                price=Decimal("5"),
                unit="UNIDADE",
                published_on=date(2020, 5, 10),
                modality=6,
            )
        )
    for idx in range(6):
        corpus.append(
            PublicItemSim(
                id=310 + idx,
                description="unificado geral base",
                price=Decimal("10"),
                unit="UNIDADE",
                published_on=date(2020, 5, 10),
                modality=6,
            )
        )
    for idx in range(4):
        corpus.append(
            PublicItemSim(
                id=320 + idx,
                description="unificado geral",
                price=Decimal("11"),
                unit="UNIDADE",
                published_on=date(2020, 5, 11),
                modality=6,
            )
        )
    for idx in range(2):
        corpus.append(
            PublicItemSim(
                id=330 + idx,
                description="unificado base",
                price=Decimal("12"),
                unit="UNIDADE",
                published_on=date(2020, 5, 12),
                modality=6,
            )
        )

    queries = [
        {
            "item_id": "q_1",
            "report_id": "rep_a",
            "item_kind": "product",
            "description": "Papel sulfite branco resma",
            "unit": "UNIDADE",
            "survey_date": date(2026, 6, 1),
            "chosen_prices": [Decimal("20.0")],
            # In-C(q) items + out-of-window (250) + disallowed modality (252) + chunk tie (203)
            "ground_truth": {100, 203, 250, 252},
        },
        {
            "item_id": "q_2",
            "report_id": "rep_a",
            "item_kind": "product",
            "description": "Caneta azul ponta media",
            "unit": "UNIDADE",
            "survey_date": date(2026, 6, 1),
            "chosen_prices": [Decimal("2.0")],
            # Interleaved tied group 210/211/214/215/218/219 + disallowed modality 252
            "ground_truth": {210, 211, 252},
        },
        {
            "item_id": "q_3",
            "report_id": "rep_b",
            "item_kind": "product",
            "description": "Grampeador metalico mesa",
            "unit": "UNIDADE",
            "survey_date": date(2026, 5, 20),  # includes 240 (2025-06-15)
            "chosen_prices": [Decimal("30.0")],
            "ground_truth": {240, 260},
        },
        {
            "item_id": "q_4",
            "report_id": "rep_b",
            "item_kind": "product",
            "description": "Termo inexistente sem correspondencia",  # 0 BM25 hits -> 0 tie group
            "unit": "UNIDADE",
            "survey_date": date(2026, 6, 1),
            "chosen_prices": [Decimal("10.0")],
            "ground_truth": {105, 260},
        },
        {
            "item_id": "q_5",
            "report_id": "rep_c",
            "item_kind": "product",
            "description": "unificado geral base",
            "unit": "UNIDADE",
            "survey_date": date(2020, 6, 1),  # all terms > 50% -> average_idf < 0
            "chosen_prices": [Decimal("10.0")],
            "ground_truth": {310, 320, 330},
        },
    ]
    return corpus, queries


def _assert_equivalence(nat: dict, ref: dict) -> None:
    assert nat["finalist"] == ref["finalist"]
    assert set(nat["methods"].keys()) == set(ref["methods"].keys())
    assert nat["ranked_ids_by_method"] == ref["ranked_ids_by_method"]

    for method_name in ref["methods"]:
        ref_m = ref["methods"][method_name]["metrics"]
        nat_m = nat["methods"][method_name]["metrics"]
        for metric_key, ref_val in ref_m.items():
            assert nat_m[metric_key] == pytest.approx(ref_val, rel=1e-12, abs=1e-12), (
                f"{method_name}.{metric_key}: {nat_m[metric_key]} != {ref_val}"
            )
        assert (
            nat["methods"][method_name]["tie_sensitivity"]
            == ref["methods"][method_name]["tie_sensitivity"]
        )

    assert nat["tie_sensitivity"] == ref["tie_sensitivity"]
    assert nat["r1_acceptance"]["outcome"] == ref["r1_acceptance"]["outcome"]
    assert nat["r1_acceptance"]["diff_mean"] == pytest.approx(
        ref["r1_acceptance"]["diff_mean"], rel=1e-12, abs=1e-12
    )
    assert list(nat["r1_acceptance"]["ci_95"]) == pytest.approx(
        list(ref["r1_acceptance"]["ci_95"]), rel=1e-12, abs=1e-12
    )
    assert list(nat["r1_acceptance"]["ci_90"]) == pytest.approx(
        list(ref["r1_acceptance"]["ci_90"]), rel=1e-12, abs=1e-12
    )
    assert nat["r1_acceptance"]["p_value"] == pytest.approx(
        ref["r1_acceptance"]["p_value"], rel=1e-12, abs=1e-12
    )
    assert nat["constants"]["n_noise_draws"] == ref["constants"]["n_noise_draws"]
    assert nat["constants"]["r2_tie_break_seed"] == ref["constants"]["r2_tie_break_seed"]
    assert nat["r2"]["easy_items_count"] == ref["r2"]["easy_items_count"]
    assert nat["r2"]["g_sigma"] == ref["r2"]["g_sigma"]
    assert nat["r2"]["gain_over_price_only_sigma"] == ref["r2"]["gain_over_price_only_sigma"]
    expected_r2_keys = {
        "g_sigma",
        "gain_over_price_only_sigma",
        "system_recall_at_10",
        "system_no_anchor_recall_at_10",
        "proximity_defined_fraction",
        "definitions",
        "price_only_baseline",
        "easy_items_count",
    }
    assert set(ref["r2"].keys()) == expected_r2_keys
    assert set(nat["r2"].keys()) == expected_r2_keys
    assert nat["r2"]["definitions"] == ref["r2"]["definitions"]
    assert set(ref["r2"]["definitions"].keys()) == {
        "r2_schema",
        "g_sigma",
        "gain_over_price_only_sigma",
        "proximity_defined_fraction",
    }
    assert nat["r2"]["definitions"]["r2_schema"] == 2
    for s_key in ref["r2"]["system_recall_at_10"]:
        assert nat["r2"]["system_recall_at_10"][s_key] == pytest.approx(
            ref["r2"]["system_recall_at_10"][s_key], rel=1e-12, abs=1e-12
        )
    assert nat["r2"]["system_no_anchor_recall_at_10"] == pytest.approx(
        ref["r2"]["system_no_anchor_recall_at_10"], rel=1e-12, abs=1e-12
    )
    if ref["r2"]["proximity_defined_fraction"] is None:
        assert nat["r2"]["proximity_defined_fraction"] is None
    else:
        assert nat["r2"]["proximity_defined_fraction"] == pytest.approx(
            ref["r2"]["proximity_defined_fraction"], rel=1e-12, abs=1e-12
        )
    assert nat["r2"]["price_only_baseline"] == pytest.approx(
        ref["r2"]["price_only_baseline"], rel=1e-12, abs=1e-12
    )
    assert nat["r2_acceptance"]["accepted"] == ref["r2_acceptance"]["accepted"]
    assert list(nat["r2_acceptance"]["sigma_025_ci"]) == pytest.approx(
        list(ref["r2_acceptance"]["sigma_025_ci"]), rel=1e-12, abs=1e-12
    )
    assert list(nat["r2_acceptance"]["hard_gain_ci"]) == pytest.approx(
        list(ref["r2_acceptance"]["hard_gain_ci"]), rel=1e-12, abs=1e-12
    )


def test_national_r1_matches_orchestrator_on_synthetic_equivalence_fixture(
    monkeypatch, tmp_path: Path
):
    """GATE: National R1 matches BenchmarkOrchestrator on IDs, metrics, ties, finalist, R1."""
    import evaluation.battery.national as national_mod
    from evaluation.battery.national import run_national_r1

    corpus, queries = _build_equivalence_fixture()
    alt_model = _AltWeakEmbeddingModel()
    paths = _write_synthetic_vectors(
        corpus,
        queries,
        tmp_path,
        model_name="fake-embed",
        extra_models={"alpha_weak": alt_model},
    )
    alt_dirs = paths["extra_dirs"]["alpha_weak"]

    # Non-alphabetical finalist test: "alpha_weak" is alphabetically first, "zeta_e5" is stronger
    orch = BenchmarkOrchestrator(
        n_noise_draws=50,
        n_bootstrap_resamples=1000,
        seed=42,
        top_n=5,
    )
    ref = orch.run_benchmark(
        items=queries,
        corpus=corpus,
        split_name="tuning",
        candidate_methods=[
            SemanticSearchMethod(model=alt_model, name="alpha_weak"),
            SemanticSearchMethod(model=FakeDeterministicEmbeddingModel(), name="zeta_e5"),
        ],
        baseline_method=BM25SearchMethod(name="bm25"),
        synthetic=True,
        top_n=5,
    )

    nat = run_national_r1(
        eval_items=queries,
        all_query_items=queries,
        descriptions_path=paths["descriptions"],
        items_index_path=paths["items_index"],
        model_dirs={"alpha_weak": alt_dirs["corpus"], "zeta_e5": paths["corpus_vectors"]},
        query_dirs={"alpha_weak": alt_dirs["queries"], "zeta_e5": paths["query_vectors"]},
        empty_dirs={"alpha_weak": alt_dirs["empty"], "zeta_e5": paths["empty_vectors"]},
        queries_manifest_path=Path(f"{paths['queries']}.manifest.json"),
        split_name="tuning",
        split_hash="synthetic-hash",
        synthetic=True,
        top_n=5,
        n_noise_draws=50,
        n_bootstrap_resamples=1000,
        seed=42,
        length_tokenizer=WhitespaceSpecialTokenizer(),
    )

    assert nat["finalist"] == "zeta_e5"
    _assert_equivalence(nat, ref)
    assert nat["r2"]["gain_over_price_only_sigma"] == {
        "0.0": -0.2457,
        "0.1": -0.2524,
        "0.25": -0.2229,
        "0.5": -0.1956,
        "1.0": -0.1682,
    }

    # Also verify exact equivalence at top_n=20 (covering multi-chunk cutoff ties around rank 20)
    ref_20 = orch.run_benchmark(
        items=queries,
        corpus=corpus,
        split_name="tuning",
        candidate_methods=[
            SemanticSearchMethod(model=alt_model, name="alpha_weak"),
            SemanticSearchMethod(model=FakeDeterministicEmbeddingModel(), name="zeta_e5"),
        ],
        baseline_method=BM25SearchMethod(name="bm25"),
        synthetic=True,
        top_n=20,
    )
    nat_20 = run_national_r1(
        eval_items=queries,
        all_query_items=queries,
        descriptions_path=paths["descriptions"],
        items_index_path=paths["items_index"],
        model_dirs={"alpha_weak": alt_dirs["corpus"], "zeta_e5": paths["corpus_vectors"]},
        query_dirs={"alpha_weak": alt_dirs["queries"], "zeta_e5": paths["query_vectors"]},
        empty_dirs={"alpha_weak": alt_dirs["empty"], "zeta_e5": paths["empty_vectors"]},
        queries_manifest_path=Path(f"{paths['queries']}.manifest.json"),
        split_name="tuning",
        split_hash="synthetic-hash",
        synthetic=True,
        top_n=20,
        n_noise_draws=50,
        n_bootstrap_resamples=1000,
        seed=42,
        length_tokenizer=WhitespaceSpecialTokenizer(),
    )
    _assert_equivalence(nat_20, ref_20)
    assert nat_20["r2"]["gain_over_price_only_sigma"] == {
        "0.0": 0.0133,
        "0.1": -0.0061,
        "0.25": 0.0281,
        "0.5": 0.0494,
        "1.0": 0.0644,
    }

    # Cover the > _LARGE_TIE_GROUP_DESC_THRESHOLD path by lowering threshold to 2
    monkeypatch.setattr(national_mod, "_LARGE_TIE_GROUP_DESC_THRESHOLD", 2)
    nat_large_group = run_national_r1(
        eval_items=queries,
        all_query_items=queries,
        descriptions_path=paths["descriptions"],
        items_index_path=paths["items_index"],
        model_dirs={"alpha_weak": alt_dirs["corpus"], "zeta_e5": paths["corpus_vectors"]},
        query_dirs={"alpha_weak": alt_dirs["queries"], "zeta_e5": paths["query_vectors"]},
        empty_dirs={"alpha_weak": alt_dirs["empty"], "zeta_e5": paths["empty_vectors"]},
        queries_manifest_path=Path(f"{paths['queries']}.manifest.json"),
        split_name="tuning",
        split_hash="synthetic-hash",
        synthetic=True,
        top_n=20,
        n_noise_draws=50,
        n_bootstrap_resamples=1000,
        seed=42,
        length_tokenizer=WhitespaceSpecialTokenizer(),
    )
    _assert_equivalence(nat_large_group, ref_20)

    expected_union_ids = {
        it.id
        for q in queries
        for it in filter_candidate_corpus(corpus, q["survey_date"], ALLOWED_MODALITIES)
    }
    assert nat["r2"] is not None
    assert "r2_status" not in nat
    assert nat["index_coverage"]["zeta_e5"]["expected_count"] == len(expected_union_ids)
    assert nat["index_coverage"]["zeta_e5"]["present_count"] == len(expected_union_ids)
    assert nat["index_coverage"]["zeta_e5"]["missing_count"] == 0
    assert nat["index_coverage"]["zeta_e5"]["coverage_ratio"] == 1.0
    assert nat["provenance"]["vectors"]["zeta_e5"]["corpus"]["model"] == "fake-embed"
    assert nat["provenance"]["vectors"]["zeta_e5"]["corpus"]["revision"] == "v1"
    assert "chunks_sha256_list_digest" in nat["provenance"]["vectors"]["zeta_e5"]["corpus"]
    assert (
        "vector_file_sha256" in nat["provenance"]["vectors"]["zeta_e5"]["corpus"]["empty_passage"]
    )
    assert nat["provenance"]["empty_descriptions_in_c_q"] == {
        "2020-06-01": 2,
        "2026-05-20": 3,
        "2026-06-01": 3,
    }
    assert "items_manifest" in nat["provenance"]
    assert "descriptions_manifest" in nat["provenance"]
    assert nat["provenance"]["bm25_replica"]["k1"] == 1.5
    assert nat["provenance"]["bm25_replica"]["b"] == 0.75
    assert nat["provenance"]["bm25_replica"]["epsilon"] == 0.25


def test_national_r1_with_nonzero_empty_passage_vector_and_refusal(tmp_path: Path):
    """Non-zero empty-passage vector scores -1 group properly (empty_count != desc_counts[-1])."""
    from evaluation.battery.national import run_national_r1

    corpus, queries = _build_equivalence_fixture()
    q_2026 = [q for q in queries if q["survey_date"].year == 2026]
    paths = _write_synthetic_vectors(corpus, q_2026, tmp_path, model_name="hand-model")

    desc_manifest = json.loads(
        Path(f"{paths['descriptions']}.manifest.json").read_text(encoding="utf-8")
    )
    queries_manifest = json.loads(
        Path(f"{paths['queries']}.manifest.json").read_text(encoding="utf-8")
    )
    empty_manifest = json.loads(
        Path(f"{paths['empty_passage']}.manifest.json").read_text(encoding="utf-8")
    )
    n_desc = int(desc_manifest["rows"])

    # Empty vector scores 0.99; desc 0 scores 0.8 (18 items at ranks 4..21); others score 0.1.
    # On 2026 C(q), empty_count == 3 while desc_counts[-1] == 1.
    vec_high = np.array([0.8, float(np.sqrt(1.0 - 0.64)), 0.0, 0.0], dtype=np.float32)
    vec_low = np.array([0.1, float(np.sqrt(0.99)), 0.0, 0.0], dtype=np.float32)
    desc_vecs = np.tile(vec_low, (n_desc, 1))
    # Find index of "Papel sulfite A4 75g branco" (not assumed to be 0)
    with gzip.open(paths["descriptions"], "rt", encoding="utf-8") as fh:
        papel_idx = next(
            json.loads(line)["i"]
            for line in fh
            if json.loads(line)["t"] == "Papel sulfite A4 75g branco"
        )
    desc_vecs[papel_idx] = vec_high

    hand_corpus = _write_vectors_dir_raw(
        tmp_path / "hand_corpus",
        desc_vecs,
        model_name="hand-model",
        revision="v1",
        prefix="passage: ",
        input_sha256=desc_manifest["file_sha256"],
    )
    hand_queries = _write_vectors_dir_raw(
        tmp_path / "hand_queries",
        np.tile(np.array([[1.0, 0.0, 0.0, 0.0]], dtype=np.float32), (len(q_2026), 1)),
        model_name="hand-model",
        revision="v1",
        prefix="query: ",
        input_sha256=queries_manifest["file_sha256"],
    )
    hand_empty = _write_vectors_dir_raw(
        tmp_path / "hand_empty",
        np.array([[0.99, float(np.sqrt(1.0 - 0.99**2)), 0.0, 0.0]], dtype=np.float32),
        model_name="hand-model",
        revision="v1",
        prefix="passage: ",
        input_sha256=empty_manifest["file_sha256"],
    )

    # Missing empty_dirs must refuse because items.npz contains description_index == -1
    with pytest.raises(ValueError, match="empty"):
        run_national_r1(
            eval_items=q_2026,
            all_query_items=q_2026,
            descriptions_path=paths["descriptions"],
            items_index_path=paths["items_index"],
            model_dirs={"hand": hand_corpus},
            query_dirs={"hand": hand_queries},
            queries_manifest_path=Path(f"{paths['queries']}.manifest.json"),
            split_name="tuning",
            split_hash="h",
            synthetic=True,
            top_n=20,
            n_bootstrap_resamples=100,
            seed=42,
            length_tokenizer=WhitespaceSpecialTokenizer(),
        )

    res = run_national_r1(
        eval_items=q_2026,
        all_query_items=q_2026,
        descriptions_path=paths["descriptions"],
        items_index_path=paths["items_index"],
        model_dirs={"hand": hand_corpus},
        query_dirs={"hand": hand_queries},
        empty_dirs={"hand": hand_empty},
        queries_manifest_path=Path(f"{paths['queries']}.manifest.json"),
        split_name="tuning",
        split_hash="h",
        synthetic=True,
        top_n=10,
        n_bootstrap_resamples=100,
        seed=42,
        length_tokenizer=WhitespaceSpecialTokenizer(),
    )

    # Items 260, 261, 262 have description="" inside C(q), so all 3 rank #1..#3
    for q in q_2026:
        assert res["ranked_ids_by_method"]["hand"][q["item_id"]][:3] == [260, 261, 262]

    # Exact literal MRR@20 across q_1..q_4 (sensitive to empty_count=3 vs desc_counts[-1]=1)
    expected_q1_mrr = sum((1.0 / 18.0) / (3 + j) for j in range(1, 18))
    expected_q3_mrr = (1.0 / 3.0) * (1.0 + 0.5 + 1.0 / 3.0)
    expected_hand_mrr = (expected_q1_mrr + 0.0 + expected_q3_mrr + expected_q3_mrr) / 4.0
    assert res["methods"]["hand"]["metrics"]["mrr_at_20"] == pytest.approx(
        expected_hand_mrr, abs=1e-12
    )
    assert res["methods"]["hand"]["tie_sensitivity"]["mrr_at_20"] == 0.75

    empty_sha = json.loads((hand_empty / "manifest.json").read_text())["chunks"][0]["sha256"]
    assert (
        res["provenance"]["vectors"]["hand"]["corpus"]["empty_passage"]["vector_file_sha256"]
        == empty_sha
    )


def test_national_r1_fails_closed_on_missing_or_mismatched_sha256(tmp_path: Path):
    """S1: Any missing or mismatched input_sha256/file_sha256 or manifest must refuse to run."""
    from evaluation.battery.national import run_national_r1

    corpus, queries = _build_equivalence_fixture()
    paths = _write_synthetic_vectors(corpus, queries, tmp_path)

    base_kwargs = dict(
        eval_items=queries,
        all_query_items=queries,
        descriptions_path=paths["descriptions"],
        items_index_path=paths["items_index"],
        model_dirs={"e5": paths["corpus_vectors"]},
        query_dirs={"e5": paths["query_vectors"]},
        empty_dirs={"e5": paths["empty_vectors"]},
        queries_manifest_path=Path(f"{paths['queries']}.manifest.json"),
        split_name="tuning",
        split_hash="h",
        synthetic=True,
        top_n=20,
        n_bootstrap_resamples=100,
        seed=42,
        length_tokenizer=WhitespaceSpecialTokenizer(),
    )

    # 1. queries_manifest_path omitted (must fail closed, never silently skip)
    with pytest.raises(ValueError, match="queries.*manifest|Queries manifest"):
        run_national_r1(**{**base_kwargs, "queries_manifest_path": None})

    def _mutate_json(path: Path, transform):
        orig = path.read_text(encoding="utf-8")
        try:
            data = json.loads(orig)
            transform(data)
            path.write_text(json.dumps(data), encoding="utf-8")
            yield
        finally:
            path.write_text(orig, encoding="utf-8")

    # 2. Corpus vectors manifest: mismatched and missing input_sha256
    corpus_m_path = Path(paths["corpus_vectors"]) / "manifest.json"
    for fn in (
        lambda d: d.__setitem__("input_sha256", "0" * 64),
        lambda d: d.pop("input_sha256", None),
    ):
        for _ in _mutate_json(corpus_m_path, fn):
            with pytest.raises(ValueError, match="input_sha256|descriptions"):
                run_national_r1(**base_kwargs)

    # 3. Descriptions manifest: missing file_sha256
    desc_m_path = Path(f"{paths['descriptions']}.manifest.json")
    for _ in _mutate_json(desc_m_path, lambda d: d.pop("file_sha256", None)):
        with pytest.raises(ValueError, match="file_sha256|descriptions manifest"):
            run_national_r1(**base_kwargs)

    # 4. Query vectors manifest: mismatched and missing input_sha256
    qvec_m_path = Path(paths["query_vectors"]) / "manifest.json"
    for fn in (
        lambda d: d.__setitem__("input_sha256", "f" * 64),
        lambda d: d.pop("input_sha256", None),
    ):
        for _ in _mutate_json(qvec_m_path, fn):
            with pytest.raises(ValueError, match="input_sha256|queries"):
                run_national_r1(**base_kwargs)

    # 5. Queries manifest: missing file_sha256
    qm_path = Path(f"{paths['queries']}.manifest.json")
    for _ in _mutate_json(qm_path, lambda d: d.pop("file_sha256", None)):
        with pytest.raises(ValueError, match="file_sha256|queries manifest"):
            run_national_r1(**base_kwargs)

    # 6. Empty-passage vectors manifest: mismatched and missing input_sha256
    evec_m_path = Path(paths["empty_vectors"]) / "manifest.json"
    for fn in (
        lambda d: d.__setitem__("input_sha256", "a" * 64),
        lambda d: d.pop("input_sha256", None),
    ):
        for _ in _mutate_json(evec_m_path, fn):
            with pytest.raises(ValueError, match="input_sha256|empty"):
                run_national_r1(**base_kwargs)

    # 7. Empty-passage jsonl manifest: missing file_sha256 and missing manifest file
    ep_m_path = Path(f"{paths['empty_passage']}.manifest.json")
    for _ in _mutate_json(ep_m_path, lambda d: d.pop("file_sha256", None)):
        with pytest.raises(ValueError, match="file_sha256|empty"):
            run_national_r1(**base_kwargs)

    ep_backup = ep_m_path.read_text(encoding="utf-8")
    try:
        ep_m_path.unlink()
        with pytest.raises(ValueError, match="empty.*manifest"):
            run_national_r1(**base_kwargs)
    finally:
        ep_m_path.write_text(ep_backup, encoding="utf-8")

    # 8. Cross-check: queries manifest empty_passage_file_sha256 mutated -> ValueError
    for _ in _mutate_json(qm_path, lambda d: d.__setitem__("empty_passage_file_sha256", "b" * 64)):
        with pytest.raises(ValueError, match="empty_passage_file_sha256"):
            run_national_r1(**base_kwargs)


def test_national_r1_refuses_format1_items_index_without_price_or_unit(tmp_path: Path):
    """D1: run_national_r1 refuses format-1 items.npz or missing price/unit/unit_vocab."""
    from evaluation.battery.national import run_national_r1

    corpus, queries = _build_equivalence_fixture()
    paths = _write_synthetic_vectors(corpus, queries, tmp_path)

    base_kwargs = dict(
        eval_items=queries,
        all_query_items=queries,
        descriptions_path=paths["descriptions"],
        items_index_path=paths["items_index"],
        model_dirs={"e5": paths["corpus_vectors"]},
        query_dirs={"e5": paths["query_vectors"]},
        empty_dirs={"e5": paths["empty_vectors"]},
        queries_manifest_path=Path(f"{paths['queries']}.manifest.json"),
        split_name="tuning",
        split_hash="h",
        synthetic=True,
        top_n=20,
        n_bootstrap_resamples=100,
        seed=42,
        length_tokenizer=WhitespaceSpecialTokenizer(),
    )

    items_path = Path(paths["items_index"])
    manifest_path = Path(f"{items_path}.manifest.json")
    orig_npz = items_path.read_bytes()
    orig_manifest = manifest_path.read_text(encoding="utf-8")

    try:
        # 1. Legacy format-1 items.npz (missing price, unit, unit_vocab, format == 1)
        with np.load(items_path) as data:
            legacy_arrays = {
                k: data[k] for k in ("item_id", "description_index", "published_on", "modality")
            }
        np.savez(items_path, **legacy_arrays)
        m1 = json.loads(orig_manifest)
        m1["format"] = 1
        m1.pop("unit_vocab", None)
        manifest_path.write_text(json.dumps(m1), encoding="utf-8")

        with pytest.raises(ValueError, match="format 2|price|unit"):
            run_national_r1(**base_kwargs)

        # 2. Format-2 manifest with unit_vocab, but npz missing price/unit arrays
        m2 = json.loads(orig_manifest)
        m2["format"] = 2
        m2.setdefault("unit_vocab", ["unidade"])
        manifest_path.write_text(json.dumps(m2), encoding="utf-8")

        with pytest.raises(ValueError, match="missing arrays.*price|price.*unit"):
            run_national_r1(**base_kwargs)

        # 3. Format-2 npz restored, but manifest missing unit_vocab
        items_path.write_bytes(orig_npz)
        m2_no_vocab = json.loads(orig_manifest)
        m2_no_vocab["format"] = 2
        m2_no_vocab.pop("unit_vocab", None)
        manifest_path.write_text(json.dumps(m2_no_vocab), encoding="utf-8")

        with pytest.raises(ValueError, match="unit_vocab"):
            run_national_r1(**base_kwargs)

        # 4. Format-3 manifest with otherwise valid format-2 npz + unit_vocab (kills N14)
        m3 = json.loads(orig_manifest)
        m3["format"] = 3
        manifest_path.write_text(json.dumps(m3), encoding="utf-8")

        with pytest.raises(ValueError, match="has format 3"):
            run_national_r1(**base_kwargs)
    finally:
        items_path.write_bytes(orig_npz)
        manifest_path.write_text(orig_manifest, encoding="utf-8")


def test_stream_file_sha256_matches_whole_file_across_multiple_chunks(tmp_path: Path):
    """Streaming SHA-256 reads every chunk beyond the first read."""
    from evaluation.battery.national import _stream_file_sha256

    payload = bytes((idx * 37) % 256 for idx in range(100))
    target = tmp_path / "payload.bin"
    target.write_bytes(payload)

    assert _stream_file_sha256(target, chunk_size=7) == hashlib.sha256(payload).hexdigest()


def test_national_r1_rehashes_jsonl_gz_files_on_load_without_rehashing_chunks(tmp_path: Path):
    """Streaming SHA-256 re-hash catches edited .jsonl.gz files without re-hashing vector chunks."""
    from evaluation.battery.national import run_national_r1

    corpus, queries = _build_equivalence_fixture()
    paths = _write_synthetic_vectors(corpus, queries, tmp_path)

    base_kwargs = dict(
        eval_items=queries,
        all_query_items=queries,
        descriptions_path=paths["descriptions"],
        items_index_path=paths["items_index"],
        model_dirs={"e5": paths["corpus_vectors"]},
        query_dirs={"e5": paths["query_vectors"]},
        empty_dirs={"e5": paths["empty_vectors"]},
        queries_manifest_path=Path(f"{paths['queries']}.manifest.json"),
        split_name="tuning",
        split_hash="h",
        synthetic=True,
        top_n=20,
        n_bootstrap_resamples=100,
        seed=42,
        length_tokenizer=WhitespaceSpecialTokenizer(),
    )

    def _tamper_gzip_first_row_text(gz_path: Path, suffix: str) -> bytes:
        orig_bytes = gz_path.read_bytes()
        with gzip.open(gz_path, "rt", encoding="utf-8", newline="\n") as fh:
            rows = [json.loads(line) for line in fh]
        rows[0]["t"] = f"{rows[0]['t']}{suffix}"
        with (
            open(gz_path, "wb") as raw_fh,
            gzip.GzipFile(filename="", mode="wb", fileobj=raw_fh, mtime=0) as gz,
        ):
            for row in rows:
                gz.write((json.dumps(row, ensure_ascii=False) + "\n").encode("utf-8"))
        return orig_bytes

    # 1. descriptions.jsonl.gz edited after export (valid gzip, same row count, manifest untouched)
    desc_path = Path(paths["descriptions"])
    desc_orig = _tamper_gzip_first_row_text(desc_path, " editado")
    try:
        with pytest.raises(ValueError, match="descriptions|Descriptions.*SHA-256|file_sha256"):
            run_national_r1(**base_kwargs)
    finally:
        desc_path.write_bytes(desc_orig)

    # 2. queries.jsonl.gz edited after export (manifest untouched)
    queries_path = Path(paths["queries"])
    queries_orig = _tamper_gzip_first_row_text(queries_path, " editado")
    try:
        with pytest.raises(ValueError, match="queries|Queries.*SHA-256|file_sha256"):
            run_national_r1(**base_kwargs)
    finally:
        queries_path.write_bytes(queries_orig)

    # 3. Missing queries.jsonl.gz on disk must fail closed
    try:
        queries_path.unlink()
        with pytest.raises(ValueError, match="Queries file|does not exist"):
            run_national_r1(**base_kwargs)
    finally:
        queries_path.write_bytes(queries_orig)

    # 4. empty_passage.jsonl.gz edited after export (manifest untouched)
    ep_path = Path(paths["empty_passage"])
    ep_orig = _tamper_gzip_first_row_text(ep_path, "nao vazio")
    try:
        with pytest.raises(ValueError, match="empty|Empty passage.*SHA-256|file_sha256"):
            run_national_r1(**base_kwargs)
    finally:
        ep_path.write_bytes(ep_orig)

    # 5. Missing empty_passage.jsonl.gz on disk must fail closed
    try:
        ep_path.unlink()
        with pytest.raises(ValueError, match="Empty passage file|does not exist"):
            run_national_r1(**base_kwargs)
    finally:
        ep_path.write_bytes(ep_orig)

    # 6. Vector .npy chunk bytes are NOT re-hashed (valid shape/dtype with modified values runs)
    chunk0_path = Path(paths["corpus_vectors"]) / "chunk-00000.npy"
    chunk0_orig = chunk0_path.read_bytes()
    try:
        arr = np.load(chunk0_path).copy()
        arr[0, 0] = -arr[0, 0] if arr[0, 0] != 0 else 0.5
        with open(chunk0_path, "wb") as fh:
            np.save(fh, arr)
        res = run_national_r1(**base_kwargs)
        assert res["items_count"] == len(queries)
    finally:
        chunk0_path.write_bytes(chunk0_orig)


def test_national_r1_no_oracle_scorers_never_see_labels(tmp_path: Path):
    """Mutating ground_truth and chosen_prices leaves all ranked outputs identical."""
    from evaluation.battery.national import run_national_r1

    corpus, queries_a = _build_equivalence_fixture()
    paths = _write_synthetic_vectors(corpus, queries_a, tmp_path)

    queries_b = []
    for q in queries_a:
        mutated = dict(q)
        mutated["ground_truth"] = {101, 103}
        mutated["chosen_prices"] = [Decimal("999.99")]
        queries_b.append(mutated)

    res_a = run_national_r1(
        eval_items=queries_a,
        all_query_items=queries_a,
        descriptions_path=paths["descriptions"],
        items_index_path=paths["items_index"],
        model_dirs={"e5": paths["corpus_vectors"]},
        query_dirs={"e5": paths["query_vectors"]},
        empty_dirs={"e5": paths["empty_vectors"]},
        queries_manifest_path=Path(f"{paths['queries']}.manifest.json"),
        split_name="tuning",
        split_hash="h",
        synthetic=True,
        top_n=20,
        n_bootstrap_resamples=100,
        seed=42,
        length_tokenizer=WhitespaceSpecialTokenizer(),
    )
    res_b = run_national_r1(
        eval_items=queries_b,
        all_query_items=queries_b,
        descriptions_path=paths["descriptions"],
        items_index_path=paths["items_index"],
        model_dirs={"e5": paths["corpus_vectors"]},
        query_dirs={"e5": paths["query_vectors"]},
        empty_dirs={"e5": paths["empty_vectors"]},
        queries_manifest_path=Path(f"{paths['queries']}.manifest.json"),
        split_name="tuning",
        split_hash="h",
        synthetic=True,
        top_n=20,
        n_bootstrap_resamples=100,
        seed=42,
        length_tokenizer=WhitespaceSpecialTokenizer(),
    )

    assert res_a["ranked_ids_by_method"] == res_b["ranked_ids_by_method"]


def test_run_national_benchmark_guards_and_dry_run(tmp_path: Path):
    """CLI guards (--allow-real-data, --thresholds-note) are enforced."""
    eval_dir = tmp_path / "avaliacao"
    eval_dir.mkdir()

    with pytest.raises(CommandError, match="--allow-real-data"):
        call_command("run_national_benchmark", split="tuning", eval_dir=str(eval_dir))

    with pytest.raises(CommandError, match="--thresholds-note"):
        call_command(
            "run_national_benchmark",
            split="measurement",
            eval_dir=str(eval_dir),
            allow_real_data=True,
        )


@pytest.mark.django_db
def test_run_national_benchmark_cli_dry_run_and_full_measurement_flow(monkeypatch, tmp_path: Path):
    """Test CLI flow: --dry-run writes queries, tuning selects finalist, measurement checks pin."""
    from ingestion.models import PublicItem

    corpus, queries = _build_equivalence_fixture()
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

    eval_dir = tmp_path / "avaliacao"
    eval_dir.mkdir()
    split = create_dataset_split(queries, tuning_fraction=0.5, seed=42)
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

    by_report: dict[str, dict] = {}
    for q in queries:
        rep_id, it_num_str = q["item_id"].rsplit("_", 1)
        rep = by_report.setdefault(
            rep_id,
            {
                "report_id": rep_id,
                "survey_end": q["survey_date"].strftime("%d/%m/%Y"),
                "items": [],
            },
        )
        rep["items"].append(
            {
                "item_number": int(it_num_str),
                "description": q["description"],
                "unit": q["unit"],
                "chosen_prices": [{"unit_price": str(p)} for p in q["chosen_prices"]],
            }
        )
    for rep_id, payload in by_report.items():
        (eval_dir / f"report_{rep_id}.json").write_text(json.dumps(payload), encoding="utf-8")

    note_path = tmp_path / "synthetic-thresholds.md"
    note_path.write_text("---\nstatus: aceita\n---\n", encoding="utf-8")
    monkeypatch.setattr(
        "evaluation.management.commands.run_national_benchmark.check_thresholds_note_guard",
        lambda _p, split_hash=None, tuning_output_hash=None: "synthetic note",
    )
    monkeypatch.setattr(
        "evaluation.management.commands.run_national_benchmark.load_length_tokenizer",
        lambda *, model, revision: WhitespaceSpecialTokenizer(),
    )

    # 1. Dry-run with NO vector dirs writes queries + empty_passage.jsonl.gz before scoring
    dry_grid_out = eval_dir / "dry_bm25_grid.json"
    dry_grid_out.write_text(
        json.dumps(
            {
                "split": "tuning",
                "synthetic": False,
                "split_hash": split.sha256_hash,
                "top_n": 20,
                "items_count": len(split.tuning_items),
                "provenance": {
                    "descriptions_manifest_sha256": "a" * 64,
                    "items_manifest_sha256": "b" * 64,
                },
                "selected": {
                    "k1": 1.2,
                    "b": 0.4,
                    "epsilon": 0.25,
                    "rule": "highest_mean_recall_at_10",
                },
            }
        ),
        encoding="utf-8",
    )
    queries_out = tmp_path / "battery" / "queries.jsonl.gz"
    dry_out = tmp_path / "dry_should_not_exist.json"
    call_command(
        "run_national_benchmark",
        split="tuning",
        eval_dir=str(eval_dir),
        pattern="report_*.json",
        thresholds_note=str(note_path),
        bm25_grid_output=str(dry_grid_out),
        descriptions=str(tmp_path / "missing_battery" / "descriptions.jsonl.gz"),
        items_index=str(tmp_path / "missing_battery" / "items.npz"),
        queries_output=str(queries_out),
        output=str(dry_out),
        allow_real_data=True,
        dry_run=True,
    )
    assert queries_out.is_file()
    assert (queries_out.parent / "empty_passage.jsonl.gz").is_file()
    assert not dry_out.exists()
    q_manifest = json.loads(Path(f"{queries_out}.manifest.json").read_text(encoding="utf-8"))
    assert q_manifest["rows"] == len(queries)
    assert q_manifest["item_ids"] == sorted(q["item_id"] for q in queries)

    # 2. Encode vectors and run full tuning + measurement CLI
    battery_dir = tmp_path / "battery"
    paths = _write_synthetic_vectors(corpus, queries, battery_dir, model_name="fake-embed")
    grid_out = eval_dir / "national_bm25_tuning_results.json"
    grid_out.write_text(
        json.dumps(
            {
                "split": "tuning",
                "synthetic": False,
                "split_hash": split.sha256_hash,
                "top_n": 20,
                "items_count": len(split.tuning_items),
                "provenance": {
                    "descriptions_manifest_sha256": hashlib.sha256(
                        Path(f"{paths['descriptions']}.manifest.json").read_bytes()
                    ).hexdigest(),
                    "items_manifest_sha256": hashlib.sha256(
                        Path(f"{paths['items_index']}.manifest.json").read_bytes()
                    ).hexdigest(),
                },
                "selected": {
                    "k1": 1.2,
                    "b": 0.4,
                    "epsilon": 0.25,
                    "rule": "highest_mean_recall_at_10",
                },
            }
        ),
        encoding="utf-8",
    )
    tuning_out = eval_dir / "national_benchmark_tuning_results.json"
    call_command(
        "run_national_benchmark",
        split="tuning",
        eval_dir=str(eval_dir),
        pattern="report_*.json",
        thresholds_note=str(note_path),
        bm25_grid_output=str(grid_out),
        descriptions=str(paths["descriptions"]),
        items_index=str(paths["items_index"]),
        queries_output=str(paths["queries"]),
        model_dir=[f"e5={paths['corpus_vectors']}"],
        query_dir=[f"e5={paths['query_vectors']}"],
        empty_dir=[f"e5={paths['empty_vectors']}"],
        output=str(tuning_out),
        allow_real_data=True,
    )
    tuning_data = json.loads(tuning_out.read_text(encoding="utf-8"))
    assert tuning_data["split"] == "tuning"
    assert tuning_data["items_count"] == len(split.tuning_items)
    assert tuning_data["r2"] is not None
    assert "r2_status" not in tuning_data
    assert tuning_data["finalist"] == "e5"
    assert tuning_data["provenance"]["bm25_replica"]["k1"] == 1.2
    assert tuning_data["provenance"]["bm25_replica"]["b"] == 0.4
    assert tuning_data["provenance"]["bm25_grid"]["file"] == "national_bm25_tuning_results.json"

    # Mismatched query/model pair should fail
    with pytest.raises(CommandError, match="Missing --query-dir|do not match"):
        call_command(
            "run_national_benchmark",
            split="tuning",
            eval_dir=str(eval_dir),
            pattern="report_*.json",
            thresholds_note=str(note_path),
            bm25_grid_output=str(grid_out),
            descriptions=str(paths["descriptions"]),
            items_index=str(paths["items_index"]),
            queries_output=str(paths["queries"]),
            model_dir=[f"e5={paths['corpus_vectors']}"],
            allow_real_data=True,
        )

    # 3. Measurement run succeeds using pinned finalist
    meas_out = eval_dir / "national_benchmark_measurement_results.json"
    call_command(
        "run_national_benchmark",
        split="measurement",
        eval_dir=str(eval_dir),
        pattern="report_*.json",
        thresholds_note=str(note_path),
        descriptions=str(paths["descriptions"]),
        items_index=str(paths["items_index"]),
        queries_output=str(paths["queries"]),
        model_dir=[f"e5={paths['corpus_vectors']}"],
        query_dir=[f"e5={paths['query_vectors']}"],
        empty_dir=[f"e5={paths['empty_vectors']}"],
        tuning_output=str(tuning_out),
        finalist="e5",
        output=str(meas_out),
        allow_real_data=True,
    )
    meas_data = json.loads(meas_out.read_text(encoding="utf-8"))
    assert meas_data["split"] == "measurement"
    assert meas_data["items_count"] == len(split.measurement_items)
    assert meas_data["finalist"] == "e5"
    assert meas_data["r2"] is not None
    assert "r2_status" not in meas_data
    assert meas_data["provenance"]["bm25_replica"]["k1"] == 1.2
    assert meas_data["provenance"]["bm25_replica"]["b"] == 0.4
    assert meas_data["provenance"]["bm25_grid"] == tuning_data["provenance"]["bm25_grid"]


def test_national_r2_matches_orchestrator_on_mixed_units_unpriced_and_hard_items(
    tmp_path: Path,
):
    """GATE: R2 matches across mixed units, unpriced items, and non-zero hard_gain_ci."""
    from evaluation.battery.national import run_national_r1

    class _SemanticGainEmbedder:
        name: str = "semantic-gain"
        revision: str = "v1"
        dimension: int = 4

        def embed_queries(self, q_texts):
            out = []
            for t in q_texts:
                if "borracha" in t:
                    out.append([1.0, 0.0, 0.0, 0.0])
                elif "caderno" in t:
                    out.append([0.0, 1.0, 0.0, 0.0])
                else:
                    out.append([0.0, 0.0, 0.0, 0.0])
            return out

        def embed_passages(self, p_texts):
            out = []
            for t in p_texts:
                if "apagador" in t:
                    out.append([1.0, 0.0, 0.0, 0.0])
                elif "caderno" in t:
                    out.append([0.0, 1.0, 0.0, 0.0])
                elif t.strip():
                    out.append([0.0, 0.0, 1.0, 0.0])
                else:
                    out.append([0.0, 0.0, 0.0, 0.0])
            return out

    survey_day = date(2026, 6, 1)
    corpus = [
        PublicItemSim(
            id=1,
            description="caderno escolar",
            unit="PACOTE",
            published_on=date(2026, 5, 10),
            modality=6,
            price=Decimal("10.00"),
        ),
        PublicItemSim(
            id=2,
            # Zero BM25 token overlap with query "borracha escolar", but matched semantically!
            description="apagador vinil macio",
            unit="CAIXA",
            published_on=date(2026, 5, 10),
            modality=6,
            price=Decimal("200.00"),
        ),
        PublicItemSim(
            id=3,
            description="item sem preco none",
            unit="  pacote ",
            published_on=date(2026, 5, 10),
            modality=6,
            price=None,
        ),
        PublicItemSim(
            id=4,
            description="item preco zero",
            unit="UN",
            published_on=date(2026, 5, 10),
            modality=6,
            price=Decimal("0"),
        ),
        *[
            PublicItemSim(
                id=10 + i,
                description="material administrativo",
                unit="  Pacote " if i % 2 == 0 else "CAIXA",
                published_on=date(2026, 5, 12),
                modality=6,
                price=Decimal("10.00") * Decimal(str(1 + (i % 3) * 0.05)),
            )
            for i in range(15)
        ],
    ]
    queries = [
        {
            "item_id": "q_easy",
            "report_id": "rep1",
            "item_kind": "product",
            "description": "caderno escolar",
            "unit": "  Pacote ",
            "survey_date": survey_day,
            "chosen_prices": [Decimal("10.00")],
            "ground_truth": {1},
        },
        {
            "item_id": "q_hard",
            "report_id": "rep1",
            "item_kind": "product",
            "description": "borracha escolar",
            "unit": "caixa",
            "survey_date": survey_day,
            # Price 10.00 keeps all 15 distractors ahead of gt={2} priced at 200.00 -> hard item!
            "chosen_prices": [Decimal("10.00")],
            "ground_truth": {2},
        },
    ]

    embedder = _SemanticGainEmbedder()
    paths = _write_synthetic_vectors(
        corpus, queries, tmp_path, model_name="fake-embed", extra_models={"e5": embedder}
    )
    sem_dirs = paths["extra_dirs"]["e5"]
    orch = BenchmarkOrchestrator(
        n_noise_draws=40,
        n_bootstrap_resamples=200,
        seed=42,
        top_n=20,
    )
    ref = orch.run_benchmark(
        items=queries,
        corpus=corpus,
        split_name="tuning",
        candidate_methods=[SemanticSearchMethod(model=embedder, name="e5")],
        baseline_method=BM25SearchMethod(name="bm25"),
        synthetic=True,
        top_n=20,
    )
    nat = run_national_r1(
        eval_items=queries,
        all_query_items=queries,
        descriptions_path=paths["descriptions"],
        items_index_path=paths["items_index"],
        model_dirs={"e5": sem_dirs["corpus"]},
        query_dirs={"e5": sem_dirs["queries"]},
        empty_dirs={"e5": sem_dirs["empty"]},
        queries_manifest_path=Path(f"{paths['queries']}.manifest.json"),
        split_name="tuning",
        split_hash="synthetic-hash",
        synthetic=True,
        top_n=20,
        n_noise_draws=40,
        n_bootstrap_resamples=200,
        seed=42,
        length_tokenizer=WhitespaceSpecialTokenizer(),
    )
    assert nat["r2"]["easy_items_count"] == 1
    assert nat["r2_acceptance"]["hard_gain_ci"] != [0.0, 0.0, 0.0]
    _assert_equivalence(nat, ref)


def test_national_r2_price_only_exhaustive_tie_group_permutations():
    """Exact expected Recall@10 equals the mean over ALL tie-group permutations."""
    anchor = 20.0

    # Case 1: priced groups of sizes [2, 3, 3, 3] plus 2 unpriced (k=10 splits group 4 of size 3)
    # Groups:
    #   G0 (d=0): 2 items at 20.0
    #   G1 (symmetric d=ln(1.25)): 20*1.25=25.0, 20/1.25=16.0 (2+1=3 items)
    #   G2 (symmetric d=ln(1.6)): 20*1.6=32.0, 20/1.6=12.5 (1+2=3 items)
    #   G3 (tied at p=40.0, cut by k=10 at 2/3): 3 items
    #   G4 (unpriced tail): 2 items
    prices_case1 = np.array(
        [
            20.0,
            20.0,
            25.0,
            16.0,
            25.0,
            32.0,
            12.5,
            32.0,
            40.0,
            40.0,
            40.0,
            math.nan,
            math.nan,
        ],
        dtype=np.float64,
    )
    rel_case1 = np.array(
        [
            True,
            False,
            True,
            False,
            True,
            False,
            True,
            False,
            True,
            True,
            False,
            True,
            False,
        ],
        dtype=bool,
    )
    groups_indices_1 = [
        [0, 1],
        [2, 3, 4],
        [5, 6, 7],
        [8, 9, 10],
        [11, 12],
    ]

    for prices, rel, group_lists in [
        (prices_case1, rel_case1, groups_indices_1),
        (
            # Case 2: k=10 splits inside unpriced tail ([2, 3, 2, 5_unpriced])
            np.array(
                [20.0, 20.0, 25.0, 16.0, 25.0, 32.0, 12.5] + [math.nan] * 5,
                dtype=np.float64,
            ),
            np.array(
                [True, False, True, False, True, False, True, True, True, False, False, False],
                dtype=bool,
            ),
            [[0, 1], [2, 3, 4], [5, 6], [7, 8, 9, 10, 11]],
        ),
    ]:
        index = DatePriceIndex.from_prices(prices)
        provider = index.build_query_provider(prices[rel])
        gt_ids = {idx for idx, flag in enumerate(rel) if flag}
        exact_groups = provider(anchor, k=10)
        exact_val = compute_expected_recall_at_k_from_groups(exact_groups, len(gt_ids), k=10)

        total_hits = 0
        total_perms = 0
        for combo in itertools.product(*(itertools.permutations(g) for g in group_lists)):
            flat_order = [item_id for sub in combo for item_id in sub]
            total_hits += len(set(flat_order[:10]) & gt_ids)
            total_perms += 1

        exhaustive_fraction = Fraction(total_hits, total_perms * len(gt_ids))
        assert exact_val == pytest.approx(float(exhaustive_fraction), rel=0.0, abs=1e-12)


def test_national_r2_price_only_statistical_20k_reshuffles():
    """On a tied synthetic pool, 20,000 seeded reshuffles fall within 4 SE of exact value."""
    anchor = 50.0
    # 40 items: duplicated prices, symmetric pairs a*exp(d) & a/exp(d), boundary ties, unpriced tail
    d1 = 0.25
    d2 = 0.60
    # Group sizes [4, 8, 8, 12, 8]: k=10 cuts right through the 8-item symmetric d1 group!
    p_list = (
        [50.0] * 4
        + [anchor * math.exp(d1)] * 4
        + [anchor * math.exp(-d1)] * 4
        + [anchor * math.exp(d2)] * 4
        + [anchor * math.exp(-d2)] * 4
        + [150.0] * 12
        + [math.nan] * 8
    )
    prices = np.array(p_list, dtype=np.float64)
    rel = np.zeros(len(p_list), dtype=bool)
    # Place relevant items in G0 (1) and inside the boundary-crossing d1 group (4, 6, 8, 11) + tail
    for idx in (1, 4, 6, 8, 11, 15, 25, 34):
        rel[idx] = True

    index = DatePriceIndex.from_prices(prices)
    provider = index.build_query_provider(prices[rel])
    gt_ids = {idx for idx, flag in enumerate(rel) if flag}
    exact_groups = provider(anchor, k=10)
    exact_recall = compute_expected_recall_at_k_from_groups(exact_groups, len(gt_ids), k=10)

    # Group items identically by (0, round(abs(log(p/a)), 9)) or (1, 0.0) for unpriced
    grouped: dict[tuple[int, float], list[int]] = {}
    log_a = math.log(anchor)
    for idx, p in enumerate(p_list):
        key = (1, 0.0) if math.isnan(p) else (0, round(abs(math.log(p) - log_a), 9))
        grouped.setdefault(key, []).append(idx)
    ordered_groups = [grouped[k] for k in sorted(grouped.keys())]

    rng = random.Random(20261204)
    n_draws = 20_000
    draws: list[float] = []
    for _ in range(n_draws):
        ranking: list[int] = []
        for g in ordered_groups:
            shuffled = list(g)
            rng.shuffle(shuffled)
            ranking.extend(shuffled)
            if len(ranking) >= 10:
                break
        draws.append(compute_recall_at_k(ranking, gt_ids, k=10))

    mean_draw = sum(draws) / n_draws
    variance = sum((x - mean_draw) ** 2 for x in draws) / (n_draws - 1)
    se = math.sqrt(variance / n_draws)
    assert se > 0.0
    assert abs(exact_recall - mean_draw) <= 4.0 * se


def test_national_r2_respects_candidate_and_query_units_kills_n04_n13(tmp_path: Path):
    """Tied candidates with mixed units follow RF23 query-unit tie-breaking in national R2."""
    from evaluation.battery.national import run_national_r1

    survey_day = date(2026, 6, 1)
    # unit_vocab sorted alphabetically puts "caixa" at index 0, "pacote" at 1, "unidade" at 2.
    # All 15 items share description and price, so RF23 sorts inside top-20 purely by unit.
    corpus = [
        PublicItemSim(
            id=1,
            description="caderno escolar tied",
            unit="PACOTE",
            published_on=date(2026, 5, 10),
            modality=6,
            price=Decimal("10.00"),
        ),
        PublicItemSim(
            id=2,
            description="caderno escolar tied",
            unit="UNIDADE",
            published_on=date(2026, 5, 10),
            modality=6,
            price=Decimal("10.00"),
        ),
        PublicItemSim(
            id=3,
            description="caderno escolar tied",
            unit="CAIXA",
            published_on=date(2026, 5, 10),
            modality=6,
            price=Decimal("10.00"),
        ),
        *[
            PublicItemSim(
                id=idx,
                description="caderno escolar tied",
                unit="LITRO",
                published_on=date(2026, 5, 10),
                modality=6,
                price=Decimal("10.00"),
            )
            for idx in range(4, 16)
        ],
    ]
    queries = [
        {
            "item_id": "q_unit_pacote",
            "report_id": "r1",
            "item_kind": "product",
            "description": "caderno escolar tied",
            "unit": "  Pacote ",
            "survey_date": survey_day,
            "chosen_prices": [Decimal("10.00")],
            "ground_truth": {1},
        },
        {
            "item_id": "q_unit_caixa",
            "report_id": "r1",
            "item_kind": "product",
            "description": "caderno escolar tied",
            "unit": "CAIXA",
            "survey_date": survey_day,
            "chosen_prices": [Decimal("10.00")],
            "ground_truth": {3},
        },
    ]

    paths = _write_synthetic_vectors(corpus, queries, tmp_path, model_name="e5")
    embedder = FakeDeterministicEmbeddingModel()
    embedder.name = "e5"
    embedder.revision = "v1"

    orch = BenchmarkOrchestrator(n_noise_draws=10, n_bootstrap_resamples=30, seed=7, top_n=20)
    ref = orch.run_benchmark(
        items=queries,
        corpus=corpus,
        split_name="tuning",
        candidate_methods=[SemanticSearchMethod(model=embedder, name="e5")],
        baseline_method=BM25SearchMethod(name="bm25"),
        synthetic=True,
        top_n=20,
    )
    nat = run_national_r1(
        eval_items=queries,
        all_query_items=queries,
        descriptions_path=paths["descriptions"],
        items_index_path=paths["items_index"],
        model_dirs={"e5": paths["corpus_vectors"]},
        query_dirs={"e5": paths["query_vectors"]},
        empty_dirs={"e5": paths["empty_vectors"]},
        queries_manifest_path=Path(f"{paths['queries']}.manifest.json"),
        split_name="tuning",
        split_hash="h",
        synthetic=True,
        top_n=20,
        n_noise_draws=10,
        n_bootstrap_resamples=30,
        seed=7,
        length_tokenizer=WhitespaceSpecialTokenizer(),
    )
    _assert_equivalence(nat, ref)
    # Candidate 1 (PACOTE) and 3 (CAIXA) each uniquely match their query -> sys_r10 == 1.0,
    # while price-only across 15 equal prices gives 10/15, so gain_over_price_only_sigma[0.0] > 0.
    assert nat["r2"]["gain_over_price_only_sigma"]["0.0"] == round(1.0 - (10.0 / 15.0), 4)


def test_national_r2_mixed_units_and_ties_equivalence_sweep(tmp_path: Path):
    """Seeded unit-heavy, tie-boundary sweep matches BenchmarkOrchestrator on full R2 outputs."""
    from evaluation.battery.national import run_national_r1

    units = ["UNIDADE", "CAIXA", "  Pacote ", "CX", "kg", "M²"]
    prices_bank = [
        Decimal("10.00"),
        Decimal("10.00"),
        Decimal("12.50"),
        Decimal("8.00"),
        Decimal("20.00"),
    ]
    embedder = FakeDeterministicEmbeddingModel()
    embedder.name = "e5"
    embedder.revision = "v1"

    for trial in range(8):
        rng = random.Random(1000 + trial)
        n_groups = rng.randint(2, 4)
        corpus = []
        cid = 1
        for g in range(n_groups):
            for _ in range(rng.randint(8, 28)):
                corpus.append(
                    PublicItemSim(
                        id=cid,
                        description=f"caderno escolar tipo {g}",
                        unit=rng.choice(units),
                        published_on=date(2026, 5, rng.randint(1, 20)),
                        modality=rng.choice([6, 7, 8]),
                        price=rng.choice([*prices_bank, None, Decimal("0")]),
                    )
                )
                cid += 1

        all_ids = [c.id for c in corpus]
        queries = [
            {
                "item_id": f"q{qi}",
                "report_id": f"r{qi % 2}",
                "item_kind": "product",
                "description": f"caderno escolar tipo {rng.randint(0, n_groups - 1)}",
                "unit": rng.choice(units),
                "survey_date": date(2026, 6, 1),
                "chosen_prices": [rng.choice(prices_bank) for _ in range(rng.randint(1, 3))],
                "ground_truth": set(rng.sample(all_ids, rng.randint(2, 6))),
            }
            for qi in range(rng.randint(2, 4))
        ]

        trial_dir = tmp_path / f"trial_{trial}"
        paths = _write_synthetic_vectors(corpus, queries, trial_dir, model_name="e5")
        orch = BenchmarkOrchestrator(n_noise_draws=15, n_bootstrap_resamples=30, seed=7, top_n=20)
        ref = orch.run_benchmark(
            items=queries,
            corpus=corpus,
            split_name="tuning",
            candidate_methods=[SemanticSearchMethod(model=embedder, name="e5")],
            baseline_method=BM25SearchMethod(name="bm25"),
            synthetic=True,
            top_n=20,
        )
        nat = run_national_r1(
            eval_items=queries,
            all_query_items=queries,
            descriptions_path=paths["descriptions"],
            items_index_path=paths["items_index"],
            model_dirs={"e5": paths["corpus_vectors"]},
            query_dirs={"e5": paths["query_vectors"]},
            empty_dirs={"e5": paths["empty_vectors"]},
            queries_manifest_path=Path(f"{paths['queries']}.manifest.json"),
            split_name="tuning",
            split_hash="h",
            synthetic=True,
            top_n=20,
            n_noise_draws=15,
            n_bootstrap_resamples=30,
            seed=7,
            length_tokenizer=WhitespaceSpecialTokenizer(),
        )
        _assert_equivalence(nat, ref)


def test_national_items_index_loader_validations(tmp_path: Path):
    """Loader rejects bad dtypes, out-of-range unit codes, inf, and <= 0 finite prices."""
    from evaluation.battery.national import _load_items_index

    corpus, queries = _build_equivalence_fixture()
    paths = _write_synthetic_vectors(corpus, queries, tmp_path)
    items_path = Path(paths["items_index"])
    desc_manifest = json.loads(Path(f"{paths['descriptions']}.manifest.json").read_text())
    items_manifest_path = Path(f"{items_path}.manifest.json")
    orig_manifest = items_manifest_path.read_text(encoding="utf-8")
    with np.load(items_path) as data:
        orig_arrays = {k: np.array(data[k]) for k in data.files}

    def _write_npz(**overrides: np.ndarray) -> None:
        payload = {k: np.array(v) for k, v in orig_arrays.items()}
        payload.update(overrides)
        np.savez(items_path, **payload)

    try:
        # 1. Wrong price dtype (integer instead of floating)
        bad_price_int = np.ones_like(orig_arrays["price"], dtype=np.int64)
        _write_npz(price=bad_price_int)
        with pytest.raises(ValueError, match="floating dtype"):
            _load_items_index(items_path, desc_manifest=desc_manifest)

        # 2. Wrong unit dtype (float instead of integer)
        bad_unit_float = np.zeros_like(orig_arrays["unit"], dtype=np.float32)
        _write_npz(unit=bad_unit_float)
        with pytest.raises(ValueError, match="integer dtype"):
            _load_items_index(items_path, desc_manifest=desc_manifest)

        # 3. Unit code < 0
        neg_unit = np.array(orig_arrays["unit"], dtype=np.int32)
        neg_unit[0] = -1
        _write_npz(unit=neg_unit)
        with pytest.raises(ValueError, match="out-of-range unit codes"):
            _load_items_index(items_path, desc_manifest=desc_manifest)

        # 4. Unit code >= len(unit_vocab)
        vocab_len = len(json.loads(orig_manifest)["unit_vocab"])
        high_unit = np.array(orig_arrays["unit"], dtype=np.int32)
        high_unit[0] = vocab_len
        _write_npz(unit=high_unit)
        with pytest.raises(ValueError, match="out-of-range unit codes"):
            _load_items_index(items_path, desc_manifest=desc_manifest)

        # 5. Infinite (+inf and -inf) prices
        for inf_val in (math.inf, -math.inf):
            inf_prices = np.array(orig_arrays["price"], dtype=np.float64)
            inf_prices[0] = inf_val
            _write_npz(price=inf_prices)
            with pytest.raises(ValueError, match="infinite price"):
                _load_items_index(items_path, desc_manifest=desc_manifest)

        # 6. Zero and negative finite prices
        for bad_finite in (0.0, -5.0):
            bad_prices = np.array(orig_arrays["price"], dtype=np.float64)
            bad_prices[0] = bad_finite
            _write_npz(price=bad_prices)
            with pytest.raises(ValueError, match="non-positive finite price"):
                _load_items_index(items_path, desc_manifest=desc_manifest)
    finally:
        _write_npz()
        items_manifest_path.write_text(orig_manifest, encoding="utf-8")


def test_national_r2_label_swap_no_oracle(monkeypatch, tmp_path: Path):
    """Swapping GT labels alters only hit counts, never scores/prefixes/seeds/RF23 inputs."""
    import copy

    import evaluation.battery.national as nat_mod
    import evaluation.benchmark as bm_mod
    from evaluation.benchmark import R2PrefixGroup

    corpus, queries_a = _build_equivalence_fixture()
    corpus_ids = sorted(c.id for c in corpus if c.modality in ALLOWED_MODALITIES)
    queries_b = copy.deepcopy(queries_a)
    rng = random.Random(5)
    for q in queries_b:
        q["ground_truth"] = set(rng.sample(corpus_ids, len(q["ground_truth"])))

    def _run_and_capture(q_variant, tag: str):
        captured: dict[str, list] = {"core": [], "rf23": []}
        orig_core = nat_mod.evaluate_item_r2
        orig_rf23 = bm_mod._default_rank_rf23

        def _snap_price(p):
            p_f = float(p)
            return "nan" if math.isnan(p_f) else p_f

        def spy_core(**kw):
            prov = kw["price_only_group_provider"]
            po_sizes = (
                [[m for m, _r in prov(a)] for a in (0.5, 2.0, 10.0, 20.0, 50.0, 300.0)]
                if prov is not None
                else None
            )
            serialized_groups = []
            for grp in kw["finalist_score_groups"]:
                if isinstance(grp, R2PrefixGroup):
                    serialized_groups.append(
                        (
                            round(float(grp.score), 12),
                            [int(x) for x in grp.ids],
                            [_snap_price(p) for p in grp.prices],
                            [int(u) for u in grp.units],
                            tuple(grp.unit_vocab),
                        )
                    )
                else:
                    s_val, members = grp
                    serialized_groups.append(
                        (
                            round(float(s_val), 12),
                            [(m.id, str(m.price), m.unit) for m in members],
                        )
                    )
            captured["core"].append(
                {
                    "item": kw["item_id"],
                    "prefix": serialized_groups,
                    "po_sizes": po_sizes,
                    "chosen": [str(p) for p in kw["chosen_prices"]],
                    "unit": kw["item_unit"],
                }
            )
            return orig_core(**kw)

        def spy_rf23(candidates, anchor=None, unit="UNIDADE"):
            captured["rf23"].append(
                (
                    str(anchor),
                    unit,
                    tuple((c.id, str(c.price), c.similarity, c.unit) for c in candidates),
                )
            )
            return orig_rf23(candidates, anchor=anchor, unit=unit)

        with monkeypatch.context() as mp:
            mp.setattr(nat_mod, "evaluate_item_r2", spy_core)
            mp.setattr(bm_mod, "_default_rank_rf23", spy_rf23)
            paths = _write_synthetic_vectors(corpus, q_variant, tmp_path / tag)
            res = nat_mod.run_national_r1(
                eval_items=q_variant,
                all_query_items=q_variant,
                descriptions_path=paths["descriptions"],
                items_index_path=paths["items_index"],
                model_dirs={"e5": paths["corpus_vectors"]},
                query_dirs={"e5": paths["query_vectors"]},
                empty_dirs={"e5": paths["empty_vectors"]},
                queries_manifest_path=Path(f"{paths['queries']}.manifest.json"),
                split_name="tuning",
                split_hash="h",
                synthetic=True,
                top_n=20,
                n_noise_draws=15,
                n_bootstrap_resamples=30,
                seed=42,
                length_tokenizer=WhitespaceSpecialTokenizer(),
            )
        return res, captured

    res_a, cap_a = _run_and_capture(queries_a, "swap_a")
    res_b, cap_b = _run_and_capture(queries_b, "swap_b")

    assert cap_a["core"] and cap_a["core"] == cap_b["core"]
    assert cap_a["rf23"] and cap_a["rf23"] == cap_b["rf23"]
    assert res_a["ranked_ids_by_method"] == res_b["ranked_ids_by_method"]
    assert res_a["r2"]["gain_over_price_only_sigma"] != res_b["r2"]["gain_over_price_only_sigma"]
    assert res_a["r2"]["g_sigma"] != res_b["r2"]["g_sigma"]
