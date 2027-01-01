"""Filters that the operator may turn on in the screening; all off when the page opens.

The place goes to the index, which searches only inside it. The unit and the purchase quantity
are on each record, so they are checked before any PNCP lookup. Being awarded and the price range
are only known price by price, so they are applied to a wider scan of the most similar candidates.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any

from config.numbers import parse_brazilian_decimal
from ingestion.places import PLACES, Place
from ingestion.unit_manifest import UNIT_MANIFEST
from ingestion.units import pricing_units_match
from pricing.candidates import as_candidate
from pricing.formatting import format_decimal

_ENABLED = frozenset({"1", "true", "on", "yes"})
SAME_AS_ITEM = "item"
RANGE_NOT_READ = "use vírgula para os centavos e ponto só para milhar, como em 1.234,50"
RANGE_INVERTED = "o menor preço é maior que o maior"
RANGE_TOO_LARGE = "o valor é grande demais"
RANGE_NOT_POSITIVE = "a quantidade tem de ser maior que zero"
RANGE_QUANTITY_INVERTED = "a menor quantidade é maior que a maior"
_LARGEST_LIMIT = Decimal("1e15")


@dataclass(frozen=True)
class ScreeningFilters:
    awarded_only: bool = False
    price_min: Decimal | None = None
    price_max: Decimal | None = None
    place: Place | None = None
    # "" for any unit, SAME_AS_ITEM for the unit of the item, or a key of UNIT_MANIFEST.
    unit: str = ""
    qty_min: Decimal | None = None
    qty_max: Decimal | None = None

    @property
    def by_range(self) -> bool:
        return self.price_min is not None or self.price_max is not None

    @property
    def by_unit(self) -> bool:
        return bool(self.unit)

    @property
    def by_quantity(self) -> bool:
        return self.qty_min is not None or self.qty_max is not None

    @property
    def needs_scan(self) -> bool:
        """Whether the list depends on each price, or on a field of each record."""
        return self.awarded_only or self.by_range or self.by_unit or self.by_quantity

    def keeps_unit_and_quantity(
        self, unit: str | None, quantity: Decimal | None, item_unit: str | None
    ) -> bool:
        """Whether a record's unit and purchase quantity pass, before PNCP is asked."""
        if self.by_unit:
            wanted = item_unit if self.unit == SAME_AS_ITEM else self.unit
            if not pricing_units_match(unit, wanted):
                return False
        if self.by_quantity:
            # Zero is how the database stores a quantity that was not informed.
            if not quantity:
                return False
            if self.qty_min is not None and quantity < self.qty_min:
                return False
            if self.qty_max is not None and quantity > self.qty_max:
                return False
        return True

    def keeps(self, candidate: Any, *, item_unit: str | None) -> bool:
        """Whether a candidate stays on the list; without a price it is outside any range."""
        candidate = as_candidate(candidate)
        if self.awarded_only and candidate.price_kind != "awarded":
            return False
        if not self.keeps_unit_and_quantity(candidate.unit, candidate.quantity, item_unit):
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
        if self.unit:
            params.append(("unit", self.unit))
        if self.qty_min is not None:
            params.append(("qty_min", format_decimal(self.qty_min)))
        if self.qty_max is not None:
            params.append(("qty_max", format_decimal(self.qty_max)))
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
    filters, _, _ = read_filters(
        {
            "awarded_only": "1" if presentation.awarded_only else "",
            "place": presentation.place or "",
            "unit": presentation.unit_filter or "",
            "price_min": typed_decimal_text(presentation.price_min),
            "price_max": typed_decimal_text(presentation.price_max),
            "qty_min": typed_decimal_text(presentation.qty_min),
            "qty_max": typed_decimal_text(presentation.qty_max),
        }
    )
    return filters


def _range_problem(
    raw_low: str,
    low: Decimal | None,
    raw_high: str,
    high: Decimal | None,
    *,
    positive: bool,
    inverted: str = RANGE_INVERTED,
) -> str:
    """Why a range makes no sense, or "" when it does. Both ends are included."""
    if (raw_low and low is None) or (raw_high and high is None):
        return RANGE_NOT_READ
    if any(limit is not None and limit > _LARGEST_LIMIT for limit in (low, high)):
        return RANGE_TOO_LARGE
    if positive and any(limit is not None and limit <= 0 for limit in (low, high)):
        return RANGE_NOT_POSITIVE
    if low is not None and high is not None and low > high:
        return inverted
    return ""


def _unit_key(raw: str) -> str:
    """The unit a request asks for: SAME_AS_ITEM or a key of UNIT_MANIFEST, else no filter."""
    raw = raw.strip()
    return raw if raw == SAME_AS_ITEM or raw in UNIT_MANIFEST else ""


def read_filters(params: Mapping[str, str]) -> tuple[ScreeningFilters, str, str]:
    """Filters of a request, and why its price range and its quantity range were ignored, if so."""
    raw_min, raw_max = (params.get(name, "").strip() for name in ("price_min", "price_max"))
    price_min, price_max = parse_brazilian_decimal(raw_min), parse_brazilian_decimal(raw_max)
    price_problem = _range_problem(raw_min, price_min, raw_max, price_max, positive=False)
    if price_problem:
        price_min = price_max = None

    raw_qty_min, raw_qty_max = (params.get(name, "").strip() for name in ("qty_min", "qty_max"))
    qty_min = parse_brazilian_decimal(raw_qty_min)
    qty_max = parse_brazilian_decimal(raw_qty_max)
    quantity_problem = _range_problem(
        raw_qty_min,
        qty_min,
        raw_qty_max,
        qty_max,
        positive=True,
        inverted=RANGE_QUANTITY_INVERTED,
    )
    if quantity_problem:
        qty_min = qty_max = None

    return (
        ScreeningFilters(
            awarded_only=params.get("awarded_only", "").strip().lower() in _ENABLED,
            price_min=price_min,
            price_max=price_max,
            place=PLACES.get(params.get("place", "")),
            unit=_unit_key(params.get("unit", "")),
            qty_min=qty_min,
            qty_max=qty_max,
        ),
        price_problem,
        quantity_problem,
    )
