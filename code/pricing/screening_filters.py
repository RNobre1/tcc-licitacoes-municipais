"""Filters that the operator may turn on in the screening; all off when the page opens.

The place goes to the index, which searches only inside it. Being awarded and the price range are
only known price by price, so they are applied to a wider scan of the most similar candidates.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any

from config.numbers import parse_brazilian_decimal
from ingestion.places import PLACES, Place
from pricing.candidates import as_candidate
from pricing.formatting import format_decimal

_ENABLED = frozenset({"1", "true", "on", "yes"})
RANGE_NOT_READ = "use vírgula para os centavos e ponto só para milhar, como em 1.234,50"
RANGE_INVERTED = "o menor preço é maior que o maior"
RANGE_TOO_LARGE = "o valor é grande demais"
_LARGEST_LIMIT = Decimal("1e15")


@dataclass(frozen=True)
class ScreeningFilters:
    awarded_only: bool = False
    price_min: Decimal | None = None
    price_max: Decimal | None = None
    place: Place | None = None

    @property
    def by_range(self) -> bool:
        return self.price_min is not None or self.price_max is not None

    @property
    def needs_scan(self) -> bool:
        """Whether the list depends on each price, and not only on what the index knows."""
        return self.awarded_only or self.by_range

    def keeps(self, candidate: Any) -> bool:
        """Whether a candidate stays on the list; without a price it is outside any range."""
        candidate = as_candidate(candidate)
        if self.awarded_only and candidate.price_kind != "awarded":
            return False
        if not self.by_range:
            return True
        price = candidate.price
        return (
            price is not None
            and (self.price_min is None or price >= self.price_min)
            and (self.price_max is None or price <= self.price_max)
        )

    def url_params(self) -> list[tuple[str, str]]:
        params = []
        if self.awarded_only:
            params.append(("awarded_only", "1"))
        if self.price_min is not None:
            params.append(("price_min", format_decimal(self.price_min)))
        if self.price_max is not None:
            params.append(("price_max", format_decimal(self.price_max)))
        if self.place is not None:
            params.append(("place", self.place.key))
        return params


NO_FILTERS = ScreeningFilters()


def typed_decimal_text(stored: str | None) -> str:
    """A decimal stored as canonical text, typed as the operator types it; "" if unreadable."""
    if not stored:
        return ""
    try:
        value = Decimal(stored)
    except InvalidOperation:
        return ""
    return format_decimal(value) if value.is_finite() else ""


def filters_from_presentation(presentation: Any) -> ScreeningFilters:
    """The filters a presentation was shown with. A stored value no longer valid is dropped."""
    filters, _ = read_filters(
        {
            "awarded_only": "1" if presentation.awarded_only else "",
            "place": presentation.place or "",
            "price_min": typed_decimal_text(presentation.price_min),
            "price_max": typed_decimal_text(presentation.price_max),
        }
    )
    return filters


def read_filters(params: Mapping[str, str]) -> tuple[ScreeningFilters, str]:
    """Filters of a request, and why its price range was ignored, if it was."""
    raw_min, raw_max = (params.get(name, "").strip() for name in ("price_min", "price_max"))
    price_min, price_max = parse_brazilian_decimal(raw_min), parse_brazilian_decimal(raw_max)
    problem = ""
    if (raw_min and price_min is None) or (raw_max and price_max is None):
        problem = RANGE_NOT_READ
    elif any(limit is not None and limit > _LARGEST_LIMIT for limit in (price_min, price_max)):
        problem = RANGE_TOO_LARGE
    elif price_min is not None and price_max is not None and price_min > price_max:
        problem = RANGE_INVERTED
    if problem:
        price_min = price_max = None
    return (
        ScreeningFilters(
            awarded_only=params.get("awarded_only", "").strip().lower() in _ENABLED,
            price_min=price_min,
            price_max=price_max,
            place=PLACES.get(params.get("place", "")),
        ),
        problem,
    )
