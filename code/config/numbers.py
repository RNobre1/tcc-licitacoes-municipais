import re
from decimal import Decimal, InvalidOperation
from typing import Any

BRAZILIAN_NUMBER_HINT = "use vírgula para os centavos e ponto só para milhar, como em 1.234,50"

_BRAZILIAN_DECIMAL_RE = re.compile(r"^(?:[1-9][0-9]{0,2}(?:\.[0-9]{3})+|[0-9]+)(?:,[0-9]+)?$")


def parse_brazilian_decimal(raw: Any) -> Decimal | None:
    """Parse a user-typed non-negative Brazilian decimal, rejecting ambiguous dot usage."""
    if raw is None or isinstance(raw, bool):
        return None
    text = str(raw).strip()
    if not text or not _BRAZILIAN_DECIMAL_RE.match(text):
        return None

    normalized = text.replace(".", "").replace(",", ".")
    try:
        value = Decimal(normalized)
    except InvalidOperation, TypeError:
        return None
    if not value.is_finite():
        return None
    return value
