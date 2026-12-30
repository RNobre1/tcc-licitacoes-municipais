import datetime
import html
import math
import re
from decimal import (
    ROUND_HALF_UP,  # rounding-exempt: semantic similarity display
    Decimal,
    InvalidOperation,
    localcontext,
)
from typing import Any
from zoneinfo import ZoneInfo

from django.core.exceptions import SuspiciousOperation
from django.utils.html import strip_tags

ORGANIZATION_TIMEZONE = ZoneInfo("America/Santarem")
ORGANIZATION_TIMEZONE_LABEL = "hora legal do Pará"


def format_survey_instant(dt: datetime.datetime | None) -> str:
    """Format a timezone-aware survey timestamp in the organization's local timezone."""
    if dt is None:
        return "—"
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise ValueError("Survey instant must be timezone-aware.")

    local_dt = dt.astimezone(ORGANIZATION_TIMEZONE)
    offset = local_dt.utcoffset()
    assert offset is not None
    total_minutes = round(offset.total_seconds() / 60)  # rounding-exempt: timezone minutes
    if total_minutes == 0:
        offset_label = "UTC"
    else:
        sign = "\u2212" if total_minutes < 0 else "+"
        hours, minutes = divmod(abs(total_minutes), 60)
        offset_label = f"UTC{sign}{hours}:{minutes:02d}" if minutes else f"UTC{sign}{hours}"
    return (
        f"{local_dt:%d/%m/%Y}, às {local_dt:%Hh%M} ({ORGANIZATION_TIMEZONE_LABEL}, {offset_label})"
    )


def format_decimal(value: Any) -> str:
    """Format a decimal price or quantity with Brazilian comma rules and no rounding."""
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

    with localcontext() as ctx:
        ctx.prec = max(28, len(d.as_tuple().digits) + 2)
        norm = d.normalize()

    if norm == 0:
        return "0"

    exponent = norm.as_tuple().exponent
    frac_digits = max(0, -int(exponent))
    if frac_digits == 0:
        target_places = 0
    elif frac_digits <= 2:
        target_places = 2
    elif frac_digits <= 4:
        target_places = 4
    else:
        target_places = frac_digits

    return f"{norm:.{target_places}f}".replace(  # rounding-exempt: exact scale
        ".", ","
    )


_PLAIN_DECIMAL_RE = re.compile(r"(-?)([0-9]+)(,[0-9]+)?")


def format_grouped_decimal(value: Any) -> str:
    """Format like format_decimal, with dot thousands in the integer part: 1267.5 -> "1.267,50".

    For read-only display. Form fields and hidden inputs keep format_decimal, because the
    parser reads them back.
    """
    text = format_decimal(value)
    match = _PLAIN_DECIMAL_RE.fullmatch(text)
    if match is None:
        return text
    sign, whole, fraction = match.groups(default="")
    return f"{sign}{_format_br_integer(int(whole))}{fraction}"


def format_brazilian_decimal(value: Decimal | str, *, min_places: int) -> str:
    """Dot for thousands, comma for decimals. Every digit of a finite value is kept.

    The value keeps its own decimal places (trailing zeros do not count), but never fewer than
    `min_places`. Nothing is rounded. The quotation map PDF and the screen both print money and
    counts with it, so this is the only place where the thousands rule is written.
    """
    number = Decimal(value)
    exponent = number.normalize().as_tuple().exponent
    places = max(min_places, -exponent if exponent < 0 else 0)
    return f"{number:,.{places}f}".translate(  # rounding-exempt: exact scale
        str.maketrans(",.", ".,")
    )


def format_grouped_price(value: Any) -> str:
    """Price with dot thousands, at least two decimals and every digit kept: 27.8512 -> "27,8512".

    Same rule as the quotation map PDF (its _brazilian_decimal), so the screen and the PDF
    show a price the same way. Used for the estimate panel's prices and criterion range.
    """
    if value is None:
        return "—"
    try:
        number = value if isinstance(value, Decimal) else Decimal(str(value).strip())
    except InvalidOperation, ValueError:
        return str(value)
    if not number.is_finite():
        return str(value)
    return format_brazilian_decimal(number, min_places=2)


def format_percentage(ratio: Decimal, *, limit: Decimal) -> str:
    """A ratio as a Brazilian percentage: 0.402993 becomes 40,30%.

    It takes more than two decimals only when two would put the ratio on the wrong side of the
    limit it is compared with: 0.25003 is above 25%, and becomes 25,003%.
    """
    for places in range(2, 11):
        rounded = (ratio * 100).quantize(  # rounding-exempt: display of a coefficient, never money
            Decimal(1).scaleb(-places),
            rounding=ROUND_HALF_UP,  # rounding-exempt: display of a coefficient, never money
        )
        if (rounded > limit * 100) == (ratio > limit):
            break
    return f"{format_brazilian_decimal(rounded, min_places=2)}%"


def format_similarity(value: Any) -> str:
    """Format a semantic similarity score to two decimal places with Brazilian comma."""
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

    rounded = d.quantize(  # rounding-exempt: similarity score
        Decimal("0.01"),
        rounding=ROUND_HALF_UP,  # rounding-exempt: similarity score display
    )
    if rounded == 0:
        return "0,00"
    return f"{rounded:.2f}".replace(".", ",")  # rounding-exempt: similarity score


def format_candidate_description(value: Any) -> str:
    """Strip HTML tags, unescape entities, and collapse whitespace for display."""
    if value is None:
        return "—"
    text = str(value)
    # Insert spaces at tag boundaries so adjacent tags do not glue words together.
    spaced = text.replace("<", " <").replace(">", "> ")
    try:
        stripped = strip_tags(spaced)
    except SuspiciousOperation:
        stripped = text.replace("<", " ").replace(">", " ")
    unescaped = html.unescape(stripped)
    collapsed = " ".join(unescaped.split())
    return collapsed or "—"


def _format_br_integer(value: int) -> str:
    return format_brazilian_decimal(Decimal(int(value)), min_places=0)


def format_partial_corpus_note(corpus_info: Any) -> str:
    """Format the user-facing partial-corpus note in Portuguese."""
    if corpus_info is None:
        return ""
    indexed = getattr(corpus_info, "indexed_items_count", 0)
    db_count = getattr(corpus_info, "db_items_count", 0)
    start_date = getattr(corpus_info, "start_date", None)
    end_date = getattr(corpus_info, "end_date", None)
    counts_differ = indexed != db_count

    if start_date and end_date:
        base = (
            "Busca em base parcial: o índice cobre compras publicadas de "
            f"{start_date:%d/%m/%Y} a {end_date:%d/%m/%Y}"
        )
        if counts_differ:
            return (
                f"{base}, e tem {_format_br_integer(indexed)} "
                f"de {_format_br_integer(db_count)} itens do banco."
            )
        return f"{base}."

    base = "Busca em base parcial: o período coberto pelo índice está indisponível"
    if counts_differ:
        return (
            f"{base}, e o índice tem {_format_br_integer(indexed)} "
            f"de {_format_br_integer(db_count)} itens do banco."
        )
    return f"{base}."


# A sign attached to a digit is part of the number: the "-" of "-20 °C" is kept.
_NAME_SEPARATORS = re.compile(r"^\s*(?:[-–—:;,.]+(?!\d)\s*)*")


def item_description_beyond_name(description: str | None, name: str | None) -> str:
    """Return the item description without the words the item name already says.

    Case and spacing are ignored. The description is returned whole when it does
    not start with the name, or when a letter or digit follows the name (so
    "Papel A42" does not repeat "Papel A4"). It is empty when the description is
    the name, or when only separators follow the name.
    """
    text = " ".join((description or "").split())
    name_text = " ".join((name or "").split())
    if not name_text or text[: len(name_text)].casefold() != name_text.casefold():
        return text
    rest = text[len(name_text) :]
    if rest and rest[0].isalnum():
        return text
    return _NAME_SEPARATORS.sub("", rest)
