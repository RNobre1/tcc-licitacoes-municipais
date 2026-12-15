import numpy as np
import pytest

from scripts.vector_bench_metrics import (
    exact_topk,
    latency_summary,
    scale_linear,
    tie_aware_recall,
)


def _naive_topk(queries, vectors, k, mask=None):
    scores = queries @ vectors.T
    ids, vals = [], []
    for qi in range(scores.shape[0]):
        row = scores[qi].copy()
        if mask is not None:
            row[~mask[qi]] = -np.inf
        order = np.argsort(-row, kind="stable")[:k]
        ids.append(order)
        vals.append(row[order])
    return np.array(ids), np.array(vals)


def test_exact_topk_matches_naive_full_sort_across_chunks():
    rng = np.random.default_rng(0)
    vectors = rng.standard_normal((1000, 16)).astype(np.float32)
    queries = rng.standard_normal((7, 16)).astype(np.float32)
    ids, scores = exact_topk(queries, vectors, k=25, chunk_rows=128)
    ref_ids, ref_scores = _naive_topk(queries, vectors, 25)
    np.testing.assert_allclose(scores, ref_scores, rtol=1e-5)
    assert (ids == ref_ids).all()


def test_exact_topk_with_per_query_mask_never_returns_masked_rows():
    rng = np.random.default_rng(1)
    vectors = rng.standard_normal((500, 8)).astype(np.float32)
    queries = rng.standard_normal((4, 8)).astype(np.float32)
    mask = rng.random((4, 500)) < 0.3

    def mask_fn(start, stop):
        return mask[:, start:stop]

    ids, scores = exact_topk(queries, vectors, k=10, chunk_rows=64, mask_fn=mask_fn)
    ref_ids, ref_scores = _naive_topk(queries, vectors, 10, mask=mask)
    assert (ids == ref_ids).all()
    np.testing.assert_allclose(scores, ref_scores, rtol=1e-5)
    for qi in range(4):
        assert mask[qi, ids[qi]].all()


def test_exact_topk_pads_with_minus_one_when_fewer_candidates_than_k():
    vectors = np.eye(4, dtype=np.float32)
    queries = np.ones((1, 4), dtype=np.float32)
    mask = np.array([[True, True, False, False]])
    ids, scores = exact_topk(queries, vectors, k=3, chunk_rows=2, mask_fn=lambda a, b: mask[:, a:b])
    assert ids[0].tolist()[:2] != [-1, -1]
    assert ids[0, 2] == -1
    assert np.isneginf(scores[0, 2])


def test_tie_aware_recall_counts_equal_score_duplicates_as_hits():
    # Exact top-3 has scores .9, .8, .8; a duplicate of the .8 vector is an equally good answer.
    kth = 0.8
    returned_scores = [0.9, 0.8, 0.8]
    assert tie_aware_recall(returned_scores, kth, k=3) == 1.0


def test_tie_aware_recall_penalises_worse_scores():
    assert tie_aware_recall([0.9, 0.7, 0.6], 0.8, k=3) == pytest.approx(1 / 3)


def test_tie_aware_recall_uses_effective_k_when_fewer_exact_candidates():
    assert tie_aware_recall([0.9, 0.8], 0.8, k=10, effective_k=2) == 1.0


def test_tie_aware_recall_ignores_extra_returned_beyond_k():
    assert tie_aware_recall([0.9, 0.9, 0.9, 0.1], 0.9, k=3) == 1.0


def test_latency_summary_percentiles():
    samples = list(range(1, 101))
    summary = latency_summary(samples)
    assert summary["p50"] == pytest.approx(50.5)
    assert summary["p95"] == pytest.approx(95.05)
    assert summary["n"] == 100


def test_scale_linear_extrapolates_per_point_cost():
    assert scale_linear(measured=2.0, n_sample=2_000_000, n_target=16_000_000) == pytest.approx(
        16.0
    )


def test_parse_params_maps_flags_to_rest_search_params():
    from scripts.a7_storage_bench import parse_params

    assert parse_params("") == {}
    assert parse_params("ef=128") == {"hnsw_ef": 128}
    assert parse_params("ef=64,os=3,rescore=1") == {
        "hnsw_ef": 64,
        "quantization": {"oversampling": 3.0, "rescore": True},
    }
    assert parse_params("exact=1") == {"exact": True}
    with pytest.raises(ValueError):
        parse_params("bogus=1")


def test_build_filter_is_none_without_window_and_carries_mandatory_conditions_otherwise():
    from scripts.a7_storage_bench import build_filter

    assert build_filter("all", 0) is None
    flt = build_filter("win12", 20_600)  # 2026-07-xx
    keys = [c["key"] for c in flt["must"]]
    assert keys == ["published_on", "modality"]
    window = flt["must"][0]["range"]
    assert window["gte"] < window["lte"]
    assert flt["must"][1]["match"]["any"] == [6, 7, 8]


def test_make_window_ends_stay_inside_the_dense_range_and_are_reproducible():
    from scripts.a7_storage_bench import make_window_ends

    rng = np.random.default_rng(3)
    pub = rng.integers(20_240, 20_660, size=50_000).astype(np.int32)
    pub[:5] = 20_755  # sparse tail that must not become a window end
    first = make_window_ends(pub, 231)
    again = make_window_ends(pub, 231)
    assert (first["win12"] == again["win12"]).all()
    assert first["win12"].min() >= 20_240 + 365
    assert first["win12"].max() <= 20_660
    assert first["narrow"].min() >= 20_240 + 30
