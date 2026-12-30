"""Geometry of the charts of the quotation map, from the frozen data to plain numbers.

One colour in both: the marks are of one kind, and what tells them apart is position and shape, so
the page still reads in a black-and-white copy.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal

ITEMS_IN_CHART = 10
CHART_WIDTH = 700
CHART_SIDE = 64  # room for the labels of the first and last price


@dataclass(frozen=True)
class ShareBar:
    label: str
    value: Decimal
    width: str  # percentage of the longest bar; empty for the others together, which have no bar


def _measure(length: Decimal) -> str:
    """A length of the drawing, with a dot whatever the language of the page."""
    return f"{length:.1f}"  # rounding-exempt: a position on the page, never money


def share_bars(items: Sequence[tuple[str, Decimal]]) -> list[ShareBar]:
    """The items of highest value, longest first, and one line with what the others add up to.

    The others have no bar: together they may be longer than any item and would shrink the rest.
    """
    ordered = sorted(items, key=lambda item: item[1], reverse=True)
    longest = ordered[0][1] if ordered else Decimal(0)
    if len(ordered) < 2 or longest <= 0:
        return []
    shown, rest = ordered[:ITEMS_IN_CHART], ordered[ITEMS_IN_CHART:]
    if len(rest) == 1:
        shown, rest = ordered, []
    bars = [ShareBar(label, value, _measure(value / longest * 100)) for label, value in shown]
    if rest:
        together = sum((value for _, value in rest), Decimal(0))
        bars.append(ShareBar(f"Outros {len(rest)} itens", together, ""))
    return bars


@dataclass(frozen=True)
class PricePoint:
    x: str
    used: bool


@dataclass(frozen=True)
class PriceStrip:
    points: tuple[PricePoint, ...]
    estimate_x: str
    # The label turns to the left of the line on the right half, so it never leaves the chart.
    estimate_on_right: bool


def price_strip(prices: Sequence[tuple[Decimal, bool]], estimate: Decimal) -> PriceStrip | None:
    """Prices of an item along one line, in order; nothing to draw when they are all the same."""
    low, high = min(price for price, _ in prices), max(price for price, _ in prices)
    if low == high:
        return None

    def x(value: Decimal) -> Decimal:
        # The estimate, rounded to the centavo, may fall a little beyond the prices.
        ratio = min(max((value - low) / (high - low), Decimal(0)), Decimal(1))
        return CHART_SIDE + ratio * (CHART_WIDTH - 2 * CHART_SIDE)

    return PriceStrip(
        points=tuple(PricePoint(_measure(x(price)), used) for price, used in sorted(prices)),
        estimate_x=_measure(x(estimate)),
        estimate_on_right=x(estimate) > CHART_WIDTH / 2,
    )
