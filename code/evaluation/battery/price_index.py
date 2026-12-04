"""Sorted-array per-date price index for O(log N) exact price-only tie groups."""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable
from dataclasses import dataclass

import numpy as np

PRICE_LOG_DISTANCE_DECIMALS = 9


def price_log_distance(price: float, anchor: float) -> float:
    """Return |ln(price / anchor)| rounded to PRICE_LOG_DISTANCE_DECIMALS places."""
    return round(abs(math.log(price / anchor)), PRICE_LOG_DISTANCE_DECIMALS)


@dataclass(frozen=True)
class DatePriceIndex:
    """Per-date C(q) price summary sorted ascending by price (monotone in log(price)).

    Unpriced items (NaN or non-positive) are excluded from `unique_prices` and tracked
    separately in `unpriced_count` so they form the infinite-distance tail.
    """

    unique_prices: np.ndarray  # float64, strictly ascending, all finite and > 0
    price_counts: np.ndarray  # int64, aligned with unique_prices
    unpriced_count: int

    @classmethod
    def from_prices(cls, cq_prices: np.ndarray) -> DatePriceIndex:
        """Build a DatePriceIndex from C(q) float64 prices without reading labels."""
        prices_arr = np.asarray(cq_prices, dtype=np.float64)
        valid_mask = np.isfinite(prices_arr) & (prices_arr > 0)
        valid_prices = prices_arr[valid_mask]
        unpriced_count = int(prices_arr.size - valid_prices.size)

        if valid_prices.size == 0:
            return cls(
                unique_prices=np.empty(0, dtype=np.float64),
                price_counts=np.empty(0, dtype=np.int64),
                unpriced_count=unpriced_count,
            )

        unique_prices, price_counts = np.unique(valid_prices, return_counts=True)
        return cls(
            unique_prices=np.asarray(unique_prices, dtype=np.float64),
            price_counts=np.asarray(price_counts, dtype=np.int64),
            unpriced_count=unpriced_count,
        )

    def build_query_provider(
        self,
        relevant_prices: Iterable[float],
    ) -> Callable[[float, int], list[tuple[int, int]]]:
        """Return a price-only group provider callable `(anchor, k=10) -> [(m, r), ...]`."""
        unique_prices = self.unique_prices
        price_counts = self.price_counts
        unpriced_count = self.unpriced_count
        n_unique = int(unique_prices.size)

        rel_by_price_idx: dict[int, int] = {}
        unpriced_rel_count = 0
        for raw_p in relevant_prices:
            p_f = float(raw_p)
            if not math.isfinite(p_f) or p_f <= 0:
                unpriced_rel_count += 1
                continue
            u_idx = int(np.searchsorted(unique_prices, p_f, side="left"))
            if u_idx >= n_unique or float(unique_prices[u_idx]) != p_f:
                raise ValueError(f"Relevant item price {p_f!r} not found in DatePriceIndex")
            rel_by_price_idx[u_idx] = rel_by_price_idx.get(u_idx, 0) + 1

        def _provider(anchor: float, k: int = 10) -> list[tuple[int, int]]:
            anchor_f = float(anchor)
            if not math.isfinite(anchor_f) or anchor_f <= 0:
                raise ValueError("Anchor price must be positive")
            if k <= 0:
                return []

            pos = int(np.searchsorted(unique_prices, anchor_f, side="left")) if n_unique else 0
            left = pos - 1
            right = pos

            d_left = price_log_distance(float(unique_prices[left]), anchor_f) if left >= 0 else None
            d_right = (
                price_log_distance(float(unique_prices[right]), anchor_f)
                if right < n_unique
                else None
            )

            groups: list[tuple[int, int]] = []
            offset = 0
            while (left >= 0 or right < n_unique) and offset < k:
                if d_left is not None and (d_right is None or d_left <= d_right):
                    cur_dist = d_left
                else:
                    assert d_right is not None
                    cur_dist = d_right

                group_size = 0
                group_rel = 0
                while left >= 0 and d_left == cur_dist:
                    group_size += int(price_counts[left])
                    group_rel += rel_by_price_idx.get(left, 0)
                    left -= 1
                    d_left = (
                        price_log_distance(float(unique_prices[left]), anchor_f)
                        if left >= 0
                        else None
                    )
                while right < n_unique and d_right == cur_dist:
                    group_size += int(price_counts[right])
                    group_rel += rel_by_price_idx.get(right, 0)
                    right += 1
                    d_right = (
                        price_log_distance(float(unique_prices[right]), anchor_f)
                        if right < n_unique
                        else None
                    )

                groups.append((group_size, group_rel))
                offset += group_size

            if offset < k and unpriced_count > 0:
                groups.append((unpriced_count, unpriced_rel_count))

            return groups

        return _provider
