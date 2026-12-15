"""Pure helpers for the vector-storage benchmark: exact top-k, recall, latency, scaling."""

from __future__ import annotations

from collections.abc import Callable, Sequence

import numpy as np

MaskFn = Callable[[int, int], np.ndarray]


def exact_topk(
    queries: np.ndarray,
    vectors: np.ndarray,
    k: int,
    chunk_rows: int = 200_000,
    mask_fn: MaskFn | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    """Exact inner-product top-k of every query over `vectors`, scanned in row chunks.

    `mask_fn(start, stop)` returns a boolean (n_queries, stop - start) array: True keeps the
    row for that query. Rows removed by the mask never appear; slots with no candidate are
    padded with id -1 and score -inf. Ties are broken by the lowest row index.
    """
    n_queries = queries.shape[0]
    best_scores = np.full((n_queries, k), -np.inf, dtype=np.float32)
    best_ids = np.full((n_queries, k), -1, dtype=np.int64)
    queries32 = np.ascontiguousarray(queries, dtype=np.float32)

    for start in range(0, vectors.shape[0], chunk_rows):
        stop = min(start + chunk_rows, vectors.shape[0])
        block = np.ascontiguousarray(vectors[start:stop], dtype=np.float32)
        scores = queries32 @ block.T
        if mask_fn is not None:
            scores = np.where(mask_fn(start, stop), scores, -np.inf)
        ids = np.broadcast_to(np.arange(start, stop, dtype=np.int64), scores.shape)
        merged_scores = np.concatenate([best_scores, scores], axis=1)
        merged_ids = np.concatenate([best_ids, ids], axis=1)
        # Stable sort keeps earlier (lower) row indices first among equal scores.
        order = np.argsort(-merged_scores, axis=1, kind="stable")[:, :k]
        best_scores = np.take_along_axis(merged_scores, order, axis=1)
        best_ids = np.take_along_axis(merged_ids, order, axis=1)

    best_ids = np.where(np.isneginf(best_scores), -1, best_ids)
    return best_ids, best_scores


def tie_aware_recall(
    returned_scores: Sequence[float],
    exact_kth_score: float,
    k: int,
    effective_k: int | None = None,
    tolerance: float = 1e-6,
) -> float:
    """Recall@k that treats any result scoring at least the exact k-th score as a hit.

    Identical descriptions share one vector, so the exact top-k is ambiguous at the boundary;
    scoring by value instead of by id makes the metric independent of the tie-break.
    `returned_scores` are the exact (full-precision) scores of the returned ids, best first.
    """
    denominator = effective_k if effective_k is not None else k
    if denominator <= 0:
        return 1.0
    hits = sum(1 for s in list(returned_scores)[:k] if s >= exact_kth_score - tolerance)
    return min(hits, denominator) / denominator


def latency_summary(samples_ms: Sequence[float]) -> dict[str, float]:
    arr = np.asarray(samples_ms, dtype=np.float64)
    return {
        "n": int(arr.size),
        "p50": float(np.percentile(arr, 50)),
        "p95": float(np.percentile(arr, 95)),
        "mean": float(arr.mean()),
        "max": float(arr.max()),
    }


def scale_linear(measured: float, n_sample: int, n_target: int) -> float:
    """Per-point cost measured on the sample, scaled linearly to the target point count."""
    return measured * n_target / n_sample
