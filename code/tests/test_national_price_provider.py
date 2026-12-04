"""Property and edge-case tests for the national sorted-array price-only group provider."""

from __future__ import annotations

import math
import random

import numpy as np
import pytest

from evaluation.benchmark import (
    compute_expected_recall_at_k_from_groups,
    compute_expected_success_at_k_from_groups,
)


def _brute_force_price_only_groups(
    prices: np.ndarray,
    is_relevant: np.ndarray,
    anchor: float,
    k: int = 10,
) -> list[tuple[int, int]]:
    """Reference brute-force O(N log N) sorter/grouper matching R2 tie semantics."""
    anchor_f = float(anchor)
    if not math.isfinite(anchor_f) or anchor_f <= 0:
        raise ValueError("Anchor price must be positive")

    scored: list[tuple[float, int]] = []
    for p, rel in zip(prices, is_relevant, strict=True):
        p_val = float(p)
        if not math.isfinite(p_val) or p_val <= 0:
            dist = float("inf")
        else:
            dist = round(abs(math.log(p_val / anchor_f)), 9)
        scored.append((dist, 1 if bool(rel) else 0))

    scored.sort(key=lambda pair: pair[0])

    groups: list[tuple[int, int]] = []
    offset = 0
    idx = 0
    n = len(scored)
    while idx < n and offset < k:
        cur_dist = scored[idx][0]
        end = idx + 1
        rel_sum = scored[idx][1]
        while end < n and scored[end][0] == cur_dist:
            rel_sum += scored[end][1]
            end += 1
        group_size = end - idx
        groups.append((group_size, rel_sum))
        offset += group_size
        idx = end
    return groups


def _provider_from_arrays(
    prices: np.ndarray,
    relevant_positions: list[int],
):
    from evaluation.battery.price_index import DatePriceIndex

    index = DatePriceIndex.from_prices(prices)
    return index.build_query_provider(prices[relevant_positions])


def test_price_provider_symmetric_and_repeated_prices_exact_merge():
    """Symmetric (a*e^d, a/e^d) and repeated equal prices merge into complete tie groups."""
    anchor = 10.0
    d1 = 0.25
    d2 = 0.50
    # 4 at exact anchor, 3 at a*e^d1, 5 at a/e^d1 (tie with a*e^d1 = 8 items), 2 at a*e^d2, 2 NaN
    prices = np.array(
        [anchor] * 4
        + [anchor * math.exp(d1)] * 3
        + [anchor / math.exp(d1)] * 5
        + [anchor * math.exp(d2)] * 2
        + [math.nan, math.nan],
        dtype=np.float64,
    )
    rel_mask = np.array(
        [1, 0, 0, 0] + [1, 0, 0] + [0, 1, 0, 0, 0] + [1, 0] + [1, 0],
        dtype=bool,
    )
    rel_pos = np.flatnonzero(rel_mask).tolist()

    provider = _provider_from_arrays(prices, rel_pos)
    actual = provider(anchor, k=10)
    expected = _brute_force_price_only_groups(prices, rel_mask, anchor, k=10)

    # Group 1: 4 at dist 0 (1 rel); Group 2 merges 3 + 5 = 8 at dist 0.25 (2 rel), total 12
    assert expected == [(4, 1), (8, 2)]
    assert actual == expected
    assert compute_expected_recall_at_k_from_groups(
        actual, int(rel_mask.sum()), k=10
    ) == compute_expected_recall_at_k_from_groups(expected, int(rel_mask.sum()), k=10)


def test_price_provider_nine_decimal_rounding_boundary():
    """Distinct prices whose |log(p/a)| rounds to identical 9-decimal distances merge cleanly."""
    anchor = 100.0
    # Distances right around 0.0000000005 (rounds to 0.0 vs 0.000000001) and 0.1234567895
    tiny_zero = anchor * math.exp(4e-10)
    tiny_zero_low = anchor / math.exp(4.9e-10)
    d_base = 0.123456789
    near_hi_a = anchor * math.exp(d_base + 4e-10)
    near_hi_b = anchor / math.exp(d_base - 4e-10)
    strictly_next = anchor * math.exp(d_base + 7e-10)  # rounds to 0.123456790

    prices = np.array(
        [tiny_zero_low, anchor, tiny_zero] * 2 + [near_hi_a, near_hi_b] * 3 + [strictly_next] * 4,
        dtype=np.float64,
    )
    rel_mask = np.array(
        [True, False, True, False, False, False]
        + [True, False, False, True, False, False]
        + [True, False, False, False],
        dtype=bool,
    )
    provider = _provider_from_arrays(prices, np.flatnonzero(rel_mask).tolist())

    for probe_anchor in (anchor, near_hi_a, strictly_next):
        actual = provider(probe_anchor, k=10)
        expected = _brute_force_price_only_groups(prices, rel_mask, probe_anchor, k=10)
        assert actual == expected


def test_price_provider_fewer_than_10_priced_items_and_unpriced_tail():
    """Pools with < 10 priced items emit the unpriced tail; pools >= 10 omit unpriced tail."""
    anchor = 50.0
    # 7 priced + 5 NaN -> offset reaches 7 < 10, so unpriced tail (5, 2) must be emitted
    prices_small = np.array(
        [45.0, 50.0, 55.0, 60.0, 40.0, 50.0, 70.0] + [math.nan] * 5,
        dtype=np.float64,
    )
    rel_small = np.array(
        [False, True, False, False, True, False, False] + [True, False, True, False, False],
        dtype=bool,
    )
    prov_small = _provider_from_arrays(prices_small, np.flatnonzero(rel_small).tolist())
    assert prov_small(anchor, k=10) == _brute_force_price_only_groups(
        prices_small, rel_small, anchor, k=10
    )
    assert prov_small(anchor, k=10)[-1] == (5, 2)

    # 11 priced + 5 NaN -> offset reaches >= 10 within priced items; unpriced tail omitted
    prices_big = np.array(
        [45.0, 50.0, 55.0, 60.0, 40.0, 50.0, 70.0, 80.0, 90.0, 100.0, 110.0] + [math.nan] * 5,
        dtype=np.float64,
    )
    rel_big = np.zeros(len(prices_big), dtype=bool)
    rel_big[[1, 11, 12]] = True
    prov_big = _provider_from_arrays(prices_big, np.flatnonzero(rel_big).tolist())
    assert prov_big(anchor, k=10) == _brute_force_price_only_groups(
        prices_big, rel_big, anchor, k=10
    )


def test_price_provider_empty_all_unpriced_and_invalid_anchor():
    """Handles empty corpus, all-unpriced corpus, and rejects non-positive/non-finite anchors."""
    from evaluation.battery.price_index import DatePriceIndex

    empty_idx = DatePriceIndex.from_prices(np.array([], dtype=np.float64))
    assert empty_idx.build_query_provider([])(10.0) == []

    all_nan = np.array([math.nan, math.nan, math.nan], dtype=np.float64)
    nan_idx = DatePriceIndex.from_prices(all_nan)
    prov = nan_idx.build_query_provider(all_nan[[1]])
    assert prov(10.0, k=10) == [(3, 1)]

    for bad_anchor in (0.0, -5.0, math.nan, math.inf, -math.inf):
        with pytest.raises(ValueError, match="positive"):
            prov(bad_anchor)


def test_price_provider_random_property_fuzz_against_brute_force():
    """Property test: 120 random pools match brute force on groups, Recall@10, Success@10."""
    rng = random.Random(20261204)

    for trial in range(120):
        n = rng.randint(1, 80)
        distinct_bank = [
            round(math.exp(rng.uniform(-3.0, 5.0)), rng.choice([2, 4, 9]))
            for _ in range(rng.randint(1, min(n, 15)))
        ]
        prices_list: list[float] = []
        for _ in range(n):
            roll = rng.random()
            if roll < 0.2:
                prices_list.append(math.nan)
            elif roll < 0.55 and distinct_bank:
                # Duplicate existing price or symmetric mirror
                base = rng.choice(distinct_bank)
                if rng.random() < 0.5:
                    prices_list.append(base)
                else:
                    prices_list.append(base * math.exp(rng.choice([-0.2, 0.2, 1e-10, -1e-10])))
            else:
                prices_list.append(math.exp(rng.uniform(-3.0, 5.0)))

        prices = np.array(prices_list, dtype=np.float64)
        n_rel = rng.randint(0, min(8, n))
        rel_positions = rng.sample(range(n), n_rel)
        rel_mask = np.zeros(n, dtype=bool)
        rel_mask[rel_positions] = True

        provider = _provider_from_arrays(prices, rel_positions)

        candidate_anchors = [
            math.exp(rng.uniform(-3.0, 5.0)),
            rng.choice(distinct_bank),
            prices[0] if math.isfinite(prices[0]) and prices[0] > 0 else 10.0,
        ]
        # Exact midpoint log-space anchor between two distinct bank prices guarantees symmetric ties
        if len(distinct_bank) >= 2:
            candidate_anchors.append(math.sqrt(distinct_bank[0] * distinct_bank[1]))

        for anchor in candidate_anchors:
            k = rng.choice([1, 5, 10, 20])
            actual = provider(anchor, k=k)
            expected = _brute_force_price_only_groups(prices, rel_mask, anchor, k=k)
            assert actual == expected, f"trial={trial} anchor={anchor} k={k}"

            # Recall and Success parity
            total_rel = int(rel_mask.sum()) + (1 if trial % 7 == 0 else 0)
            assert compute_expected_recall_at_k_from_groups(
                actual, total_rel, k=k
            ) == compute_expected_recall_at_k_from_groups(expected, total_rel, k=k)
            assert compute_expected_success_at_k_from_groups(
                actual, total_rel, k=k
            ) == compute_expected_success_at_k_from_groups(expected, total_rel, k=k)


def test_price_provider_no_oracle_and_large_tie_group_o_log_n():
    """Changing relevant positions preserves group sizes; massive equal-price pools stay fast."""
    from evaluation.battery.price_index import DatePriceIndex

    n = 100_000
    prices = np.full(n, 25.0, dtype=np.float64)
    prices[:5] = [10.0, 20.0, 25.0, 30.0, 40.0]
    prices[-3:] = math.nan

    index = DatePriceIndex.from_prices(prices)
    prov_a = index.build_query_provider(prices[[0, 1]])
    prov_b = index.build_query_provider(prices[[10, 50_000, n - 1]])

    groups_a = prov_a(25.0, k=10)
    groups_b = prov_b(25.0, k=10)
    assert [m for m, _r in groups_a] == [m for m, _r in groups_b]
    assert groups_a == [(99993, 0)]
    assert groups_b == [(99993, 2)]


def test_date_price_index_from_prices_excludes_zero_negative_and_non_finite():
    """DatePriceIndex.from_prices routes 0, negative, NaN, and +/-inf to unpriced_count."""
    from evaluation.battery.price_index import DatePriceIndex

    prices = np.array(
        [0.0, -5.0, math.inf, -math.inf, math.nan, 10.0, 20.0, 10.0], dtype=np.float64
    )
    idx = DatePriceIndex.from_prices(prices)
    assert idx.unique_prices.tolist() == [10.0, 20.0]
    assert idx.price_counts.tolist() == [2, 1]
    assert idx.unpriced_count == 5

    prov = idx.build_query_provider([10.0, 0.0, -5.0])
    assert prov(10.0, k=10) == [(2, 1), (1, 0), (5, 2)]


def test_price_provider_o_log_n_operation_count_kills_linear_scan(monkeypatch):
    """Query provider stays O(log N) in both distance evaluations and per-query allocations."""
    import tracemalloc

    import evaluation.battery.price_index as pi

    calls = 0
    orig_dist = pi.price_log_distance

    def counted_dist(price: float, anchor: float) -> float:
        nonlocal calls
        calls += 1
        return orig_dist(price, anchor)

    monkeypatch.setattr(pi, "price_log_distance", counted_dist)
    rng = np.random.default_rng(3)

    for label, prices in (
        ("unique_1k", np.exp(rng.uniform(-2, 8, 1_000))),
        ("unique_200k", np.exp(rng.uniform(-2, 8, 200_000))),
        ("all_equal_200k", np.full(200_000, 25.0)),
    ):
        idx = pi.DatePriceIndex.from_prices(prices)
        rel = [float(x) for x in prices[rng.integers(0, prices.size, 5)]]
        prov = idx.build_query_provider(rel)
        anchors = [float(np.exp(rng.uniform(-2, 8))) for _ in range(50)]

        calls = 0
        tracemalloc.start()
        for a in anchors:
            prov(a, k=10)
        _, peak_bytes = tracemalloc.get_traced_memory()
        tracemalloc.stop()

        avg_calls = calls / len(anchors)
        assert avg_calls <= 35, f"{label}: avg price_log_distance calls={avg_calls}"
        assert peak_bytes < 16_384, f"{label}: peak allocation={peak_bytes} bytes"


def test_price_provider_symmetric_tiny_adjacent_edge_sweep():
    """200 seeded edge-case pools (symmetric 9-decimal ties, nextafter, zeros) match brute force."""
    from evaluation.battery.price_index import DatePriceIndex

    rng = random.Random(1)
    for trial in range(200):
        n = rng.choice([1, 2, 5, 10, 11, 25, 60])
        kind = rng.choice(["dups", "sym", "tiny", "adjacent", "equal"])
        anchor = math.exp(rng.uniform(-2, 6))
        raw_prices: list[float] = []
        if kind == "dups":
            bank = [
                round(math.exp(rng.uniform(-2, 6)), rng.choice([2, 4]))
                for _ in range(rng.randint(1, 5))
            ]
            raw_prices = [rng.choice(bank) for _ in range(n)]
        elif kind == "sym":
            ds = [
                rng.choice([0.0, 0.01, 0.25, 1e-10, 4e-10, 5e-10, 6e-10])
                for _ in range(rng.randint(1, 5))
            ]
            for _ in range(n):
                d = rng.choice(ds)
                signed = anchor * math.exp(d) if rng.random() < 0.5 else anchor / math.exp(d)
                raw_prices.append(signed)
        elif kind == "tiny":
            raw_prices = [
                anchor * math.exp(rng.choice([-1, 1]) * rng.uniform(0, 3e-9)) for _ in range(n)
            ]
        elif kind == "adjacent":
            p = anchor
            for _ in range(n):
                p = float(np.nextafter(p, rng.choice([0.0, 1e12])))
                raw_prices.append(p)
        else:
            raw_prices = [anchor] * n

        prices = np.array(
            [
                math.nan if rng.random() < 0.12 else (0.0 if rng.random() < 0.15 else float(p))
                for p in raw_prices
            ],
            dtype=np.float64,
        )
        rel_pos = rng.sample(range(n), rng.randint(0, min(n, 6)))
        rel_mask = np.zeros(n, dtype=bool)
        rel_mask[rel_pos] = True

        idx = DatePriceIndex.from_prices(prices)
        prov = idx.build_query_provider([float(prices[i]) for i in rel_pos])
        finite = [float(p) for p in prices if math.isfinite(p) and p > 0]
        anchors = [anchor, math.exp(rng.uniform(-5, 8))]
        if finite:
            anchors.append(rng.choice(finite))
            if len(finite) >= 2:
                a, b = rng.sample(finite, 2)
                anchors.append(math.sqrt(a * b))

        for a in anchors:
            k = rng.choice([1, 5, 10, 20])
            assert prov(a, k=k) == _brute_force_price_only_groups(prices, rel_mask, a, k=k), (
                f"trial={trial} kind={kind} a={a} k={k}"
            )
