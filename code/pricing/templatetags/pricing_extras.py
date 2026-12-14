from typing import Any

from django import template

from pricing.formatting import format_decimal as _format_decimal
from pricing.formatting import format_similarity as _format_similarity
from pricing.search_outcome import (
    SearchOutcome,
    format_outcome_message,
    get_outcome_notice_level,
)

register = template.Library()


@register.filter
def lookup(mapping: dict[Any, Any] | None, key: Any) -> Any:
    if not isinstance(mapping, dict):
        return None
    return mapping.get(key)


@register.filter
def units_match(unit_a: Any, unit_b: Any) -> bool:
    from ingestion.units import units_equal

    return units_equal(unit_a, unit_b)


@register.filter
def format_decimal(value: Any) -> str:
    return _format_decimal(value)


@register.filter
def format_similarity(value: Any) -> str:
    return _format_similarity(value)


@register.simple_tag
def resolve_empty_notice(
    corpus_info: Any = None,
    outcome: SearchOutcome | str | None = None,
    outcome_message: str | None = None,
) -> dict[str, str]:
    """Return notice level and single-source message for an empty screening list."""
    if outcome and outcome_message:
        resolved = SearchOutcome(outcome)
        return {"level": get_outcome_notice_level(resolved), "message": outcome_message}

    resolved = SearchOutcome.NO_MATCH
    indexed = 0
    db_count = 0
    if corpus_info is not None and not isinstance(corpus_info, str):
        indexed = int(getattr(corpus_info, "indexed_items_count", 0) or 0)
        db_count = int(getattr(corpus_info, "db_items_count", 0) or 0)
        if getattr(corpus_info, "model_error", False):
            resolved = SearchOutcome.MODEL_UNAVAILABLE
        elif getattr(corpus_info, "qdrant_error", False):
            resolved = SearchOutcome.QDRANT_UNAVAILABLE
        elif getattr(corpus_info, "db_error", False):
            resolved = SearchOutcome.FAILED
        elif getattr(corpus_info, "empty_index", False) or (
            getattr(corpus_info, "is_partial", False) and indexed == 0
        ):
            resolved = SearchOutcome.INDEX_EMPTY

    return {
        "level": get_outcome_notice_level(resolved),
        "message": format_outcome_message(resolved, indexed=indexed, db_count=db_count),
    }


@register.simple_tag
def should_show_partial_corpus_note(
    corpus_info: Any = None,
    outcome: SearchOutcome | str | None = None,
    show_partial_corpus_note: bool | str | None = None,
) -> bool:
    """Return True when the partial-corpus informational note should render."""
    if isinstance(show_partial_corpus_note, bool):
        return show_partial_corpus_note
    if (
        corpus_info is None
        or isinstance(corpus_info, str)
        or not getattr(corpus_info, "is_partial", False)
    ):
        return False
    if (
        getattr(corpus_info, "model_error", False)
        or getattr(corpus_info, "qdrant_error", False)
        or getattr(corpus_info, "db_error", False)
        or getattr(corpus_info, "empty_index", False)
        or (getattr(corpus_info, "indexed_items_count", 0) or 0) <= 0
    ):
        return False
    if not outcome:
        return True
    return SearchOutcome(outcome) in (SearchOutcome.FOUND, SearchOutcome.NO_MATCH)
