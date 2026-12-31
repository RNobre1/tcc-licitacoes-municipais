from typing import Any

from django import template

from ingestion.unit_manifest import UNIT_MANIFEST
from ingestion.units import pricing_units_match
from pricing.candidates import as_candidate
from pricing.estimation import (
    PENDING_REQUIREMENT_LABELS,
    SANITIZED_MEAN_MAX_VARIATION,
    PendingRequirement,
)
from pricing.formatting import format_brazilian_decimal
from pricing.formatting import (
    format_candidate_description as _format_candidate_description,
)
from pricing.formatting import format_decimal as _format_decimal
from pricing.formatting import format_grouped_decimal as _format_grouped_decimal
from pricing.formatting import format_grouped_price as _format_grouped_price
from pricing.formatting import (
    format_partial_corpus_note as _format_partial_corpus_note,
)
from pricing.formatting import format_percentage as _format_percentage
from pricing.formatting import format_similarity as _format_similarity
from pricing.formatting import format_survey_instant as _format_survey_instant
from pricing.formatting import (
    item_description_beyond_name as _item_description_beyond_name,
)
from pricing.money import format_estimated_money as _format_estimated_money
from pricing.search_outcome import (
    SearchOutcome,
    format_outcome_message,
    get_outcome_notice_level,
)

register = template.Library()


@register.filter
def beyond_item_name(description: Any, name: Any) -> str:
    return _item_description_beyond_name(description, name)


@register.filter
def lookup(mapping: dict[Any, Any] | None, key: Any) -> Any:
    if not isinstance(mapping, dict):
        return None
    return mapping.get(key)


@register.filter
def units_match(unit_a: Any, unit_b: Any) -> bool:
    return pricing_units_match(unit_a, unit_b)


@register.simple_tag
def unit_differs(candidate: Any, item_unit: Any) -> bool:
    """Whether a candidate's unit is another one than the item's: only then it has a unit row."""
    if not isinstance(item_unit, str) or not item_unit:
        return False
    return not pricing_units_match(as_candidate(candidate).unit, item_unit)


@register.simple_tag
def unit_equivalence_state(
    candidate: Any, estimate: Any, item_unit: Any, decision: Any = ""
) -> str:
    """The unit-equivalence state of an accepted price, the one rule the row and the form share.

    "confirmed": the price counts because the operator confirmed its unit as the same package.
    "confirmable": the price is accepted, out of the calculation only because of its unit, and it
    has an awarded price to confirm. Anything else is "".
    """
    if decision != "accept":
        return ""
    if estimate and candidate.id in (estimate.get("counted_candidate_ids") or ()):
        if candidate.id in (estimate.get("unit_confirmed_candidate_ids") or ()):
            return "confirmed"
        return ""
    if not isinstance(item_unit, str) or not item_unit:
        return ""
    if calculation_exclusion(candidate, estimate, item_unit) != "unidade diferente":
        return ""
    normalized = as_candidate(candidate)
    # A candidate without the property has no awarded price to confirm.
    if getattr(normalized, "usable_calculation_price", None) is None:
        return ""
    return "confirmable"


@register.simple_tag
def calculation_exclusion(candidate: Any, estimate: Any, item_unit: Any) -> str:
    """Why an accepted price stays out of the calculation; empty when it is in.

    `estimate` is the item panel. Without it, only what the candidate itself tells is used.
    """
    if estimate:
        if candidate.id in (estimate.get("counted_candidate_ids") or ()):
            return ""
        if candidate.id in (estimate.get("manually_disregarded_candidate_ids") or ()):
            return "desconsiderado pela servidora"
        if candidate.id in (estimate.get("discarded_candidate_ids") or ()):
            return "preço discrepante"
    elif item_unit and not pricing_units_match(candidate.unit, item_unit):
        return "unidade diferente"
    # Demonstration candidates carry neither of these two attributes.
    if getattr(candidate, "is_estimated", False):
        return "preço estimado"
    if getattr(candidate, "secret_budget", False):
        return "orçamento sigiloso"
    if candidate.price is None:
        return "sem preço"
    return "unidade diferente" if estimate else ""


@register.filter
def unit_display(value: Any) -> str:
    if isinstance(value, str) and value in UNIT_MANIFEST:
        return UNIT_MANIFEST[value].display_name
    return "" if value is None else str(value)


@register.filter
def format_decimal(value: Any) -> str:
    return _format_decimal(value)


@register.filter
def grouped_decimal(value: Any) -> str:
    """Read-only quantity or price with dot thousands; form fields keep format_decimal."""
    return _format_grouped_decimal(value)


@register.filter
def grouped_price(value: Any) -> str:
    """Estimate prices and criterion range: dot thousands, two decimals at least, no rounding."""
    return _format_grouped_price(value)


@register.filter
def estimated_money(value: Any) -> str:
    """Estimated value and summary stats rounded under ESTIMATE_ROUNDING."""
    return _format_estimated_money(value)


@register.filter
def variation(value: Any) -> str:
    """Coefficient of variation of the sanitized mean, as a percentage."""
    return _format_percentage(value, limit=SANITIZED_MEAN_MAX_VARIATION)


@register.filter
def format_similarity(value: Any) -> str:
    return _format_similarity(value)


@register.filter
def format_survey_instant(value: Any) -> str:
    return _format_survey_instant(value)


@register.filter
def format_candidate_description(value: Any) -> str:
    return _format_candidate_description(value)


@register.simple_tag
def partial_corpus_note(corpus_info: Any) -> str:
    return _format_partial_corpus_note(corpus_info)


@register.simple_tag
def pending_requirement_label(key: str) -> str:
    """Return the canonical label for a PendingRequirement key."""
    return PENDING_REQUIREMENT_LABELS[PendingRequirement(key)]


@register.simple_tag
def sanitized_mean_limit() -> str:
    """Coefficient of variation above which the sanitized mean takes a price out: 25%."""
    return f"{format_brazilian_decimal(SANITIZED_MEAN_MAX_VARIATION * 100, min_places=0)}%"


@register.simple_tag
def resolve_empty_notice(
    outcome: SearchOutcome | str | None = None,
    outcome_message: str | None = None,
) -> dict[str, str]:
    """Dispatch the notice level and view-supplied message for an empty screening list."""
    resolved = SearchOutcome(outcome) if outcome else SearchOutcome.NO_MATCH
    message = outcome_message or format_outcome_message(resolved)
    return {"level": get_outcome_notice_level(resolved), "message": message}


@register.simple_tag
def should_show_partial_corpus_note(
    show_partial_corpus_note: bool | str | None = None,
) -> bool:
    """Return True only when the view enabled the partial-corpus note."""
    return show_partial_corpus_note is True
