"""Tests for the R3 price guess draw (C33)."""

from __future__ import annotations

from decimal import Decimal

import pytest


def test_compute_geometric_mean_anchor_matches_r2_zero_sigma():
    from evaluation.benchmark import compute_geometric_mean_anchor, generate_anchor_prices

    chosen = [Decimal("10.00"), Decimal("40.00"), Decimal("20.00")]
    anchor = compute_geometric_mean_anchor(chosen)
    expected = generate_anchor_prices(chosen, sigmas=[0.0], n_draws=1, seed=42)[0.0][0]
    assert anchor == pytest.approx(expected, rel=1e-12)
    assert anchor == pytest.approx(20.0, rel=1e-12)

    with pytest.raises(ValueError, match="positive price"):
        compute_geometric_mean_anchor([])
    with pytest.raises(ValueError, match="positive price"):
        compute_geometric_mean_anchor([Decimal("0"), Decimal("-5.00")])


def test_hamilton_apportionment_proportional_and_tie_break():
    from evaluation.battery.price_guess_draw import apportion_hamilton

    # Standard largest-remainder apportionment (synthetic proportions)
    alloc = apportion_hamilton({"R1": 94, "R2": 129, "R3": 1}, total_size=20)
    assert alloc == {"R1": 8, "R2": 12, "R3": 0}
    assert sum(alloc.values()) == 20

    # Equal remainders: ties broken by ascending report_id regardless of input dict order
    tie_two = apportion_hamilton({"R_BETA": 10, "R_ALPHA": 10}, total_size=1)
    assert tie_two == {"R_ALPHA": 1, "R_BETA": 0}

    tie_three = apportion_hamilton({"R_C": 5, "R_B": 5, "R_A": 5}, total_size=5)
    assert tie_three == {"R_A": 2, "R_B": 2, "R_C": 1}

    # Exact division with zero remainder
    exact = apportion_hamilton({"R_B": 20, "R_A": 10}, total_size=3)
    assert exact == {"R_A": 1, "R_B": 2}


def test_hamilton_apportionment_validation_errors():
    from evaluation.battery.price_guess_draw import apportion_hamilton

    with pytest.raises(ValueError, match="non-negative"):
        apportion_hamilton({"R1": 10}, total_size=-1)
    with pytest.raises(ValueError, match="non-empty"):
        apportion_hamilton({}, total_size=5)
    with pytest.raises(ValueError, match="exceeds"):
        apportion_hamilton({"R1": 3, "R2": 4}, total_size=10)
    with pytest.raises(ValueError, match="non-negative integer"):
        apportion_hamilton({"R1": -2, "R2": 10}, total_size=5)
    with pytest.raises(ValueError, match="non-negative integer"):
        apportion_hamilton({"R1": True, "R2": 10}, total_size=5)
