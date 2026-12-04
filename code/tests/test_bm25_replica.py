"""Unit tests for vectorized scipy.sparse BM25Okapi replica (Deliverable 5)."""

import gzip
import json
from pathlib import Path

import numpy as np
import pytest
from rank_bm25 import BM25Okapi

from evaluation.battery.bm25_replica import (
    SparseBM25Corpus,
    compare_bm25_against_reference,
    tokenize_bm25,
)
from evaluation.benchmark import (
    BM25SearchMethod,
    PublicItemSim,
    group_tied_scored_ids,
)


def _rank_tie_group_sets(
    scored_pairs: list[tuple[int, float]], top_n: int = 20
) -> list[frozenset[int]]:
    groups = group_tied_scored_ids(scored_pairs)
    prefix_sets: list[frozenset[int]] = []
    offset = 0
    for _score, ids in groups:
        if offset >= top_n:
            break
        prefix_sets.append(frozenset(ids))
        offset += len(ids)
    return prefix_sets


def test_bm25_replica_matches_rank_bm25_with_duplicates_negative_idf_and_repeated_terms():
    # Corpus has duplicate descriptions, a high-frequency word (>50% -> negative IDF),
    # a word in 100% of items, and varied document lengths.
    distinct_descriptions = [
        "comum item caneta azul esferografica",
        "comum item papel sulfite a4 branco",
        "comum item papel reciclado",
        "comum apenas raro",
        "excluido fora da janela",
    ]
    # Item multiplicities for one survey date C(q): desc 4 has multiplicity 0 (excluded)
    desc_counts = np.array([3, 2, 1, 1, 0], dtype=np.int32)
    # 7 items in C(q): "comum" in all 7 (>50%), "item" in 6/7 (>50%), "papel" in 3/7
    items = []
    item_id = 100
    for desc_idx, count in enumerate(desc_counts):
        for _ in range(int(count)):
            items.append((item_id, desc_idx, distinct_descriptions[desc_idx]))
            item_id += 1

    corpus = SparseBM25Corpus.from_descriptions(distinct_descriptions)
    date_model = corpus.build_date_model(desc_counts, k1=1.5, b=0.75, epsilon=0.25)

    ref_tokens = [tokenize_bm25(desc) for _id, _d, desc in items]
    ref_bm25 = BM25Okapi(ref_tokens, k1=1.5, b=0.75, epsilon=0.25)

    queries = [
        "caneta azul",
        "papel sulfite papel",  # repeated query token
        "comum item",  # only negative-IDF terms (floored to 0.25 * average_idf)
        "termo_desconhecido inexistente",  # unknown terms only -> all 0.0
        "excluido",  # present only outside C(q) -> all 0.0
        "papel desconhecido item item",  # mixed known, unknown, repeated, negative IDF
    ]

    for query in queries:
        q_tokens = tokenize_bm25(query)
        ref_scores = np.asarray(ref_bm25.get_scores(q_tokens), dtype=np.float64)
        rep_desc_scores = date_model.score_descriptions(query)
        rep_scores = np.array(
            [rep_desc_scores[d_idx] for _id, d_idx, _desc in items], dtype=np.float64
        )

        nz = ref_scores != 0.0
        if np.any(nz):
            np.testing.assert_allclose(rep_scores[nz], ref_scores[nz], rtol=1e-9, atol=0.0)
        assert np.all(rep_scores[~nz] == 0.0)

        ref_pairs = [
            (i_id, float(s)) for (i_id, _d, _desc), s in zip(items, ref_scores, strict=True)
        ]
        rep_pairs = [
            (i_id, float(s)) for (i_id, _d, _desc), s in zip(items, rep_scores, strict=True)
        ]
        assert _rank_tie_group_sets(rep_pairs) == _rank_tie_group_sets(ref_pairs)

        # Verify against BM25SearchMethod directly
        sim_docs = [PublicItemSim(id=i_id, description=desc) for i_id, _d, desc in items]
        method_pairs = BM25SearchMethod().rank(query, sim_docs)
        assert _rank_tie_group_sets(rep_pairs) == _rank_tie_group_sets(
            [(doc.id, score) for doc, score in method_pairs]
        )


def test_bm25_replica_includes_empty_descriptions_in_corpus_size_and_avgdl():
    distinct_descriptions = ["caneta azul", "papel sulfite", "comum item"]
    desc_counts = np.array([2, 1, 1], dtype=np.int32)
    empty_count = 3

    corpus = SparseBM25Corpus.from_descriptions(distinct_descriptions)
    date_model = corpus.build_date_model(desc_counts, empty_count=empty_count)

    ref_docs = [["caneta", "azul"], ["caneta", "azul"], ["papel", "sulfite"], ["comum", "item"]] + [
        []
    ] * empty_count
    ref_bm25 = BM25Okapi(ref_docs, k1=1.5, b=0.75, epsilon=0.25)

    assert date_model.corpus_size == ref_bm25.corpus_size == 7
    assert date_model.avgdl == pytest.approx(ref_bm25.avgdl, rel=1e-12)

    ref_scores = np.asarray(ref_bm25.get_scores(["caneta", "azul"]), dtype=np.float64)
    rep_desc_scores = date_model.score_descriptions("caneta azul")
    assert rep_desc_scores[0] == pytest.approx(ref_scores[0], rel=1e-12)
    assert rep_desc_scores[1] == 0.0


def test_bm25_replica_builds_from_jsonl_gz_and_handles_sparse_zero_tail(tmp_path: Path):
    descriptions = [
        "alpha beta",
        "beta gamma",
    ] + [f"unrelated_{i} doc" for i in range(40)]

    gz_path = tmp_path / "descriptions.jsonl.gz"
    with gzip.open(gz_path, "wt", encoding="utf-8", newline="\n") as fh:
        for idx, text in enumerate(descriptions):
            fh.write(json.dumps({"i": idx, "t": text}) + "\n")

    corpus = SparseBM25Corpus.from_jsonl_gz(gz_path)
    counts = np.ones(len(descriptions), dtype=np.int32)
    counts[1] = 3  # multiplicity 3 on "beta gamma"

    # Build with query_terms optimization
    model = corpus.build_date_model(counts, query_terms={"alpha", "gamma"}, k1=1.2, b=0.8)
    touched_idx, touched_scores = model.score_nonzero_descriptions("alpha gamma")

    # Only descriptions 0 and 1 match "alpha" or "gamma"; the remaining 40 have score 0.0
    assert set(touched_idx.tolist()) == {0, 1}
    assert np.all(touched_scores > 0.0)
    assert int(counts[touched_idx].sum()) == 4  # 1 + 3 items, remaining 40 items are in 0.0 group

    dense = model.score_descriptions("alpha gamma")
    for idx, score in zip(touched_idx.tolist(), touched_scores.tolist(), strict=True):
        assert score == pytest.approx(dense[idx], rel=1e-12)


def test_compare_bm25_against_reference_returns_aggregates_without_descriptions():
    # "comum" appears in 3/4 items (> 4/2 = 2 -> nd > N/2 -> negative raw IDF)
    item_ids = [1, 2, 3, 4]
    item_descs = ["comum caneta azul", "comum caneta azul", "comum papel sulfite", "lapis preto"]
    queries = ["caneta azul", "comum papel", "lapis", "comum"]
    report = compare_bm25_against_reference(item_ids, item_descs, queries)

    assert report["sample_items"] == 4
    assert report["queries_count"] == 4
    assert report["queries_with_negative_idf_terms"] == 2
    assert report["max_abs_diff"] < 1e-12
    assert report["max_rel_diff"] < 1e-12
    assert report["identical_top20_tie_group_share"] == 1.0
    assert report["parameters"] == {"k1": 1.5, "b": 0.75, "epsilon": 0.25}
    serialized = json.dumps(report)
    assert "caneta" not in serialized
    assert "papel" not in serialized


def test_bm25_replica_is_oracle_free_when_labels_change():
    descriptions = ["caneta azul", "papel sulfite", "borracha branca"]
    corpus = SparseBM25Corpus.from_descriptions(descriptions)
    counts = np.array([2, 1, 1], dtype=np.int32)
    model = corpus.build_date_model(counts)

    # Labels live completely outside BM25DateModel and cannot alter scores
    _gt_a = {0}
    scores_a = model.score_descriptions("caneta azul")
    _gt_b = {1, 2}
    scores_b = model.score_descriptions("caneta azul")

    np.testing.assert_array_equal(scores_a, scores_b)
