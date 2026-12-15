"""Reproducible stratified draw for the R3 price guess step (C33)."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

import numpy as np

from evaluation.benchmark import compute_geometric_mean_anchor

PRICE_GUESS_SEED = 263795206
PRICE_GUESS_SAMPLE_SIZE = 20
PRICE_GUESS_EXPECTED_EXCLUSION_COUNT = 7
HAMILTON_TIE_BREAK_RULE = "ascending_report_id"


@dataclass(frozen=True, slots=True)
class PriceGuessItem:
    item_id: str
    report_id: str
    description: str
    unit: str
    quantity: str | int | float
    chosen_prices: tuple[Decimal | float, ...]


def apportion_hamilton(
    stratum_counts: Mapping[str, int],
    total_size: int,
) -> dict[str, int]:
    """Apportion `total_size` across strata by largest remainders (Hamilton method).

    Ties in remainder are broken deterministically by ascending `report_id`.
    """
    if isinstance(total_size, bool) or not isinstance(total_size, int) or total_size < 0:
        raise ValueError(f"total_size must be a non-negative integer, got {total_size!r}")
    if not stratum_counts:
        if total_size > 0:
            raise ValueError("stratum_counts must be non-empty when total_size > 0")
        return {}

    validated_counts: dict[str, int] = {}
    for report_id, count in sorted(stratum_counts.items()):
        if isinstance(count, bool) or not isinstance(count, int) or count < 0:
            raise ValueError(
                f"Stratum {report_id!r} count must be a non-negative integer, got {count!r}"
            )
        validated_counts[str(report_id)] = count

    total_eligible = sum(validated_counts.values())
    if total_size > total_eligible:
        raise ValueError(
            f"Requested total_size ({total_size}) exceeds total eligible items ({total_eligible})"
        )
    if total_size == 0:
        return {report_id: 0 for report_id in validated_counts}

    allocations: dict[str, int] = {}
    remainders: list[tuple[int, str]] = []
    for report_id, count in validated_counts.items():
        numerator = total_size * count
        allocations[report_id] = numerator // total_eligible
        remainders.append((numerator % total_eligible, report_id))

    remaining = total_size - sum(allocations.values())
    remainders.sort(key=lambda entry: (-entry[0], entry[1]))
    for _rem, report_id in remainders[:remaining]:
        allocations[report_id] += 1

    return allocations


def draw_price_guess_items(
    items: Sequence[PriceGuessItem],
    *,
    excluded_item_ids: Iterable[str],
    sample_size: int = PRICE_GUESS_SAMPLE_SIZE,
    seed: int = PRICE_GUESS_SEED,
    expected_exclusion_count: int | None = PRICE_GUESS_EXPECTED_EXCLUSION_COUNT,
) -> dict[str, Any]:
    """Draw a reproducible stratified sample for the R3 price guess step.

    Uses ``numpy.random.default_rng(seed)`` over eligible items sorted by
    ``item_id`` inside each ``report_id`` stratum (sorted ascending), then
    shuffles the final drawn items with the same RNG so sheet order does not
    depend on input file order or leak stratum blocks.
    """
    if isinstance(seed, bool) or not isinstance(seed, int) or seed < 0:
        raise ValueError(f"seed must be a non-negative integer, got {seed!r}")
    if isinstance(sample_size, bool) or not isinstance(sample_size, int) or sample_size <= 0:
        raise ValueError(f"sample_size must be a positive integer, got {sample_size!r}")
    if not items:
        raise ValueError("Universe items must be non-empty")

    items_by_id: dict[str, PriceGuessItem] = {}
    anchors_by_id: dict[str, float] = {}
    universe_counts_by_stratum: dict[str, int] = {}

    for item in items:
        item_id = item.item_id.strip() if isinstance(item.item_id, str) else ""
        if not item_id or item_id != item.item_id:
            raise ValueError(f"Invalid item_id: {item.item_id!r}")
        if item_id in items_by_id:
            raise ValueError(f"Duplicate item_id in universe: {item_id!r}")

        report_id = item.report_id.strip() if isinstance(item.report_id, str) else ""
        if not report_id or report_id != item.report_id:
            raise ValueError(f"Missing or invalid report_id for item {item_id!r}")

        if not isinstance(item.description, str) or not item.description.strip():
            raise ValueError(f"Missing description for item {item_id!r}")
        if not isinstance(item.unit, str) or not item.unit.strip():
            raise ValueError(f"Missing unit for item {item_id!r}")
        if item.quantity is None or (isinstance(item.quantity, str) and not item.quantity.strip()):
            raise ValueError(f"Missing quantity for item {item_id!r}")

        anchors_by_id[item_id] = compute_geometric_mean_anchor(item.chosen_prices)
        items_by_id[item_id] = item
        universe_counts_by_stratum[report_id] = universe_counts_by_stratum.get(report_id, 0) + 1

    excluded_set = {str(item_id) for item_id in excluded_item_ids}
    if expected_exclusion_count is not None and len(excluded_set) != expected_exclusion_count:
        raise ValueError(
            f"Expected exactly {expected_exclusion_count} excluded items, got {len(excluded_set)}"
        )

    unknown_excluded = sorted(excluded_set - items_by_id.keys())
    if unknown_excluded:
        raise ValueError(
            f"Excluded item(s) not in universe: {', '.join(unknown_excluded)}"
        )

    excluded_counts_by_stratum: dict[str, int] = {
        report_id: 0 for report_id in sorted(universe_counts_by_stratum)
    }
    for item_id in excluded_set:
        rep = items_by_id[item_id].report_id
        excluded_counts_by_stratum[rep] += 1

    eligible_by_stratum: dict[str, list[PriceGuessItem]] = {
        report_id: [] for report_id in sorted(universe_counts_by_stratum)
    }
    for item_id in sorted(items_by_id):
        if item_id not in excluded_set:
            item = items_by_id[item_id]
            eligible_by_stratum[item.report_id].append(item)

    eligible_counts_by_stratum = {
        report_id: len(stratum_items)
        for report_id, stratum_items in sorted(eligible_by_stratum.items())
    }
    allocations = apportion_hamilton(eligible_counts_by_stratum, sample_size)

    rng = np.random.default_rng(seed)
    drawn_items: list[PriceGuessItem] = []
    for report_id in sorted(allocations):
        quota = allocations[report_id]
        if quota == 0:
            continue
        stratum_pool = eligible_by_stratum[report_id]
        picked_indices = rng.choice(len(stratum_pool), size=quota, replace=False)
        for idx in picked_indices:
            drawn_items.append(stratum_pool[int(idx)])

    order_perm = rng.permutation(len(drawn_items))
    ordered_drawn = [drawn_items[int(idx)] for idx in order_perm]

    session_sheet = [
        {
            "order": order_idx,
            "description": item.description,
            "unit": item.unit,
            "quantity": item.quantity,
        }
        for order_idx, item in enumerate(ordered_drawn, start=1)
    ]
    scoring_anchor = [
        {
            "order": order_idx,
            "item_id": item.item_id,
            "report_id": item.report_id,
            "geometric_mean_anchor": anchors_by_id[item.item_id],
        }
        for order_idx, item in enumerate(ordered_drawn, start=1)
    ]

    return {
        "seed": seed,
        "sample_size": sample_size,
        "hamilton_tie_break_rule": HAMILTON_TIE_BREAK_RULE,
        "universe_count": len(items_by_id),
        "excluded_count": len(excluded_set),
        "eligible_count": len(items_by_id) - len(excluded_set),
        "universe_counts_by_stratum": {
            rep: universe_counts_by_stratum[rep] for rep in sorted(universe_counts_by_stratum)
        },
        "excluded_counts_by_stratum": excluded_counts_by_stratum,
        "eligible_counts_by_stratum": eligible_counts_by_stratum,
        "drawn_counts_by_stratum": allocations,
        "excluded_item_ids": sorted(excluded_set),
        "session_sheet": session_sheet,
        "scoring_anchor": scoring_anchor,
    }
