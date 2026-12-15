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
