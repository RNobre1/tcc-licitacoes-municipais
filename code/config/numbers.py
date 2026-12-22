import re
from decimal import Decimal, InvalidOperation
from typing import Any

BRAZILIAN_NUMBER_HINT = "use vírgula para os centavos e ponto só para milhar, como em 1.234,50"

# Dot groups of three digits are thousands, not decimals: "1.650" means 1650.
_THOUSANDS_GROUPS = r"[1-9][0-9]{0,2}(?:\.[0-9]{3})+"
_BRAZILIAN_DECIMAL_RE = re.compile(rf"^(?:{_THOUSANDS_GROUPS}|[0-9]+)(?:,[0-9]+)?$")
_THOUSANDS_ONLY_RE = re.compile(_THOUSANDS_GROUPS)


def is_thousands_only(text: str) -> bool:
    """True when text is dot-grouped thousands with no comma, such as "1.650" or "1.234.567"."""
    return _THOUSANDS_ONLY_RE.fullmatch(text) is not None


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
