"""Candidate ranking and price proximity calculations for RF23.

BAND_HIGH_MIN and BAND_MEDIUM_MIN were fixed on 2026-12-23 (backlog item C15), before the
measurement split was scored. The tuning split does not tell any of the 25 tested pairs apart,
so they are a design choice, not a calibrated optimum. They depend on the embedding model.
"""

import math
from decimal import Decimal
from typing import TYPE_CHECKING

from config.numbers import parse_brazilian_decimal
from ingestion.units import pricing_units_match

if TYPE_CHECKING:
    from pricing.demo_data import PriceCandidate

BAND_HIGH_MIN = 0.80
BAND_MEDIUM_MIN = 0.60

EXPECTED_PRICE_MIN = Decimal("0.0001")
EXPECTED_PRICE_MAX = Decimal("999999999.99")


def compute_proximity(price, expected_price, candidate_unit, item_unit) -> float | None:
    if price is None or expected_price is None or price <= 0 or expected_price <= 0:
        return None

    if candidate_unit is None or item_unit is None:
        return None

    if not pricing_units_match(candidate_unit, item_unit):
        return None

    return abs(math.log(float(price) / float(expected_price)))


def format_proximity(price, expected_price, proximity, candidate_unit, item_unit) -> str:
    if expected_price is None or price is None:
        return "—"

    if price <= 0:
        return "preço inválido"

    if item_unit is None or candidate_unit is None:
        return "—"

    if not pricing_units_match(item_unit, candidate_unit):
        return "unidade diferente"

    if proximity is not None:
        factor = math.exp(proximity)
        formatted = f"{factor:.2f}".replace(  # rounding-exempt: proximity ratio
            ".", ","
        )

        if price > expected_price:
            return f"{formatted}× acima"
        if price < expected_price:
            return f"{formatted}× abaixo"
        if price == expected_price:
            return "1,00×"

    return "—"


def comparability_band(similarity: float) -> str:
    """Return the comparability band of a similarity score: 'high', 'medium' or 'low'."""
    if similarity >= BAND_HIGH_MIN:
        return "high"
    if similarity >= BAND_MEDIUM_MIN:
        return "medium"
    return "low"


_BAND_RANK = {"high": 0, "medium": 1, "low": 2}


def _band_rank(similarity: float) -> int:
    return _BAND_RANK[comparability_band(similarity)]


def rank_candidates(candidates, expected_price=None, item_unit=None) -> list[PriceCandidate]:
    def sort_key(candidate):
        band = _band_rank(candidate.similarity)
        if expected_price is not None:
            prox = compute_proximity(
                candidate.price, expected_price, candidate.unit, item_unit or ""
            )
            # Undefined proximity (None) goes to the end of the band:
            # 0 comes before 1, so (0, prox) comes before (1, 0.0)
            has_no_prox = 1 if prox is None else 0
            distance = (
                round(prox, 9) if prox is not None else 0.0  # rounding-exempt: tie-break scale
            )
            return (band, has_no_prox, distance, -candidate.similarity, candidate.id)
        else:
            # When expected_price is None, order is strictly band, similarity desc, id asc
            return (band, -candidate.similarity, candidate.id)

    return sorted(candidates, key=sort_key)


def parse_expected_price(raw: str | None) -> Decimal | None:
    val = parse_brazilian_decimal(raw)
    if val is None:
        return None
    if val < EXPECTED_PRICE_MIN or val > EXPECTED_PRICE_MAX:
        return None
    return val
