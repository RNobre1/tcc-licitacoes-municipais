"""Independent reference oracles for price-only ranking and easy/hard classification."""

from __future__ import annotations

import math
from collections.abc import Sequence
from decimal import Decimal
from typing import Any

from evaluation.benchmark import compute_expected_success_at_k


def rank_by_price_only(
    candidates: Sequence[Any],
    anchor: Decimal | float,
) -> list[Any]:
    """Reference oracle: rank candidates by |ln(price / anchor)| asc, tie-break by id."""
    anchor_f = float(anchor)
    if anchor_f <= 0:
        raise ValueError("Anchor price must be positive")

    def sort_key(candidate: Any) -> tuple[float, Any]:
        p = getattr(candidate, "price", None)
        p_val = float(p) if p is not None else 0.0
        if p_val <= 0:
            return (float("inf"), candidate.id)
        dist = abs(math.log(p_val / anchor_f))
        return (round(dist, 9), candidate.id)

    return sorted(candidates, key=sort_key)


def classify_easy_hard_items(
    candidates: Sequence[Any],
    anchor: Decimal | float,
    ground_truth_ids: set[Any],
    k: int = 10,
) -> bool:
    """Reference oracle: easy if expected Success@k of price-only under ties > 0."""
    anchor_f = float(anchor)
    if anchor_f <= 0:
        raise ValueError("Anchor price must be positive")
    if not ground_truth_ids or not candidates:
        return False

    scored_candidates: list[tuple[Any, float]] = []
    for candidate in candidates:
        p = getattr(candidate, "price", None)
        p_val = float(p) if p is not None else 0.0
        if p_val <= 0:
            scored_candidates.append((candidate, float("-inf")))
        else:
            dist = abs(math.log(p_val / anchor_f))
            scored_candidates.append((candidate, -round(dist, 9)))

    p_success = compute_expected_success_at_k(scored_candidates, ground_truth_ids, k=k)
    return p_success > 0.0
