from __future__ import annotations

import math
from decimal import (
    ROUND_HALF_UP,  # rounding-exempt: defines ESTIMATE_ROUNDING
    Decimal,
    InvalidOperation,
)
from typing import Any

from pricing.formatting import format_brazilian_decimal

# Single source of truth for rounding estimated values (and screening panel summary figures)
# to centavos. Change here to switch every screen, canonical JSON, and PDF together.
ESTIMATE_ROUNDING = ROUND_HALF_UP  # rounding-exempt: single source of truth rule
_CENTAVO = Decimal("0.01")


def round_centavo(value: Decimal) -> Decimal:
    """Close a Decimal value to centavos (2 decimal places) under ESTIMATE_ROUNDING."""
    return value.quantize(  # rounding-exempt: centralized centavo closing
        _CENTAVO, rounding=ESTIMATE_ROUNDING
    )


def format_estimated_money(value: Any) -> str:
    """Round an estimated value or summary figure to centavos and format in Brazilian style."""
    if value is None:
        return "—"
    if isinstance(value, bool):
        return str(value)

    if isinstance(value, Decimal):
        d = value
    elif isinstance(value, float):
        if not math.isfinite(value):
            return str(value)
        d = Decimal(str(value))
    else:
        try:
            d = Decimal(str(value).strip())
        except InvalidOperation, ValueError:
            return str(value)

    if not d.is_finite():
        return str(value)

    rounded = round_centavo(d)
    if rounded == 0:
        rounded = Decimal("0.00")
    return format_brazilian_decimal(rounded, min_places=2)


def is_estimate_below_centavo(value: Decimal | None) -> bool:
    """Return True when exact estimated_value > 0 closes to zero centavos (RN05)."""
    return value is not None and value > Decimal("0") and round_centavo(value) == Decimal("0")
