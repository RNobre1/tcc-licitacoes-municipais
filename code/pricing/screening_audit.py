"""Append-only record of what the screening showed and who decided (RF32).

Presentations are written by the screen after it knows the corpus state. Nothing here
reruns a search: the record keeps what the operator saw, in the order it was shown.
"""

from __future__ import annotations

import datetime
from decimal import Decimal
from typing import Any

from django.db import transaction

from pricing.candidates import as_candidate
from pricing.models import (
    PriceSurvey,
    ScreeningDecision,
    ScreeningDecisionEvent,
    ScreeningPresentation,
)
from pricing.ranking import comparability_band
from pricing.screening_filters import NO_FILTERS, ScreeningFilters


def canonical_decimal_text(value: Decimal | None) -> str | None:
    """Return the exact decimal as text, without trailing zeros, so equal values store equal text.

    The same price comes from the search as Decimal("26.5") and from the database as
    Decimal("26.5000"). `format` does not round, unlike `Decimal.normalize`, which keeps only the
    context precision, so no digit is lost.
    """
    if value is None:
        return None
    text = format(value, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text


def _candidate_entry(position: int, candidate: Any, proximity: str) -> dict[str, Any]:
    similarity = candidate.similarity
    return {
        "position": position,
        "candidate_id": candidate.id,
        "similarity": repr(float(similarity)),
        "band": comparability_band(similarity),
        "price": canonical_decimal_text(candidate.price),
        "price_kind": candidate.price_kind,
        "unit": candidate.unit,
        "quantity": canonical_decimal_text(candidate.quantity),
        "agency": candidate.agency,
        "published_on": candidate.date.isoformat(),
        "description": candidate.description,
        "provenance": candidate.provenance,
        "proximity": proximity,
    }


def build_presentation_content(
    *,
    item: Any,
    query_text: str,
    is_item_text: bool,
    expected_price: Decimal | None,
    date_window: tuple[datetime.date, datetime.date],
    corpus_info: Any,
    outcome: Any,
    pncp_failure_count: int,
    candidates: list[Any],
    proximities: dict[int, str],
    partial_corpus_warned: bool,
    start_position: int = 1,
    filters: ScreeningFilters = NO_FILTERS,
) -> dict[str, Any]:
    """Return every stored field of a presentation except the instant, the item and the viewer.

    Two presentations with equal content describe the same screen, whatever the time, so a new
    expected price (or the new proximities it causes) is a new screen. `proximities` maps each
    candidate id to the text the screen printed for it, so the record and the page come from one
    derivation.
    """
    return {
        "recorded_item_id": item.id,
        "item_short_description": item.short_description,
        "item_description": item.description,
        "item_unit": item.unit,
        "query_text": query_text,
        "is_item_text": is_item_text,
        "expected_price_given": expected_price is not None,
        "expected_price": canonical_decimal_text(expected_price),
        "window_start": date_window[0],
        "window_end": date_window[1],
        "corpus_collection": corpus_info.collection_name if corpus_info is not None else "",
        "corpus_first_date": corpus_info.start_date if corpus_info is not None else None,
        "corpus_last_date": corpus_info.end_date if corpus_info is not None else None,
        "corpus_indexed_count": (
            corpus_info.indexed_items_count if corpus_info is not None else None
        ),
        "corpus_partial_warned": partial_corpus_warned,
        "outcome": str(outcome),
        "pncp_failure_count": pncp_failure_count,
        "awarded_only": filters.awarded_only,
        "place": filters.place.key if filters.place else "",
        "price_min": canonical_decimal_text(filters.price_min),
        "price_max": canonical_decimal_text(filters.price_max),
        "unit_filter": filters.unit,
        "qty_min": canonical_decimal_text(filters.qty_min),
        "qty_max": canonical_decimal_text(filters.qty_max),
        "candidates": [
            _candidate_entry(position, normalized, proximities[normalized.id])
            for position, normalized in enumerate(
                (as_candidate(candidate) for candidate in candidates), start=start_position
            )
        ],
    }


def record_screening_presentation(
    *, item: Any, user: Any, **shown: Any
) -> ScreeningPresentation | None:
    """Write one presentation unless the user's last one for this item has the same content.

    Costs one query to read the last row and one insert when the list changed.
    Returns None when nothing is written.
    """
    if not user.is_authenticated:
        # The screen requires login, so this only happens where login is bypassed in tests.
        return None
    content = build_presentation_content(item=item, **shown)
    last = (
        ScreeningPresentation.objects.filter(item=item, presented_to=user)
        .order_by("-id")
        .values(*content)
        .first()
    )
    if last == content:
        return None
    return ScreeningPresentation.objects.create(item=item, presented_to=user, **content)


def _decision_state(item: Any, candidate_id: int) -> tuple[Any, ...] | None:
    """Read the decision fields that an event describes; None when the candidate has no row."""
    return (
        ScreeningDecision.objects.select_for_update()
        .filter(item=item, candidate_id=candidate_id)
        .values_list(
            "decision",
            "manually_disregarded",
            "disregard_justification",
            "equivalent_to_unit",
            "unit_equivalence_justification",
        )
        .first()
    )


def _latest_presentation_id(item: Any, user: Any, candidate_id: int) -> int | None:
    """Return the latest presentation of the item, shown to this user, that listed the candidate."""
    return (
        ScreeningPresentation.objects.filter(
            item=item,
            presented_to=user,
            candidates__contains=[{"candidate_id": candidate_id}],
        )
        .order_by("-id")
        .values_list("id", flat=True)
        .first()
    )


def change_screening_decision(
    *,
    item: Any,
    candidate_id: int,
    action: str,
    decided_by: Any,
    justification: str = "",
) -> ScreeningDecisionEvent | None:
    """The only write path for a screening decision: change it and record the event together.

    The decision and its event share one transaction, so a failed event write keeps the old
    decision. An action that leaves the decision as it was writes no event, which makes a double
    click harmless. Without an authenticated user the decision changes as before and no event is
    written: the login middleware keeps requests without a session out of the screen, so only
    tests that bypass it reach this branch.
    """
    action = ScreeningDecisionEvent.Action(action)
    cleaned = (
        (justification or "").strip()
        if action
        in (ScreeningDecisionEvent.Action.DISREGARD, ScreeningDecisionEvent.Action.CONFIRM_UNIT)
        else ""
    )

    with transaction.atomic():
        PriceSurvey.objects.select_for_update().filter(
            procurement_id=item.procurement_id
        ).values_list("pk", flat=True).first()
        before = _decision_state(item, candidate_id)

        if action in (ScreeningDecisionEvent.Action.ACCEPT, ScreeningDecisionEvent.Action.REJECT):
            ScreeningDecision.record(item=item, candidate_id=candidate_id, decision=action)
        elif action == ScreeningDecisionEvent.Action.DISREGARD:
            ScreeningDecision.disregard(item=item, candidate_id=candidate_id, justification=cleaned)
        elif action == ScreeningDecisionEvent.Action.CONFIRM_UNIT:
            ScreeningDecision.confirm_unit(
                item=item, candidate_id=candidate_id, justification=cleaned
            )
        elif action == ScreeningDecisionEvent.Action.WITHDRAW_UNIT:
            ScreeningDecision.withdraw_unit(item=item, candidate_id=candidate_id)
        else:
            ScreeningDecision.restore_disregarded(item=item, candidate_id=candidate_id)

        after = _decision_state(item, candidate_id)
        if after == before or not decided_by.is_authenticated:
            return None

        return ScreeningDecisionEvent.objects.create(
            item=item,
            recorded_item_id=item.id,
            item_short_description=item.short_description,
            item_description=item.description,
            candidate_id=candidate_id,
            decided_by=decided_by,
            action=action,
            justification=cleaned,
            presentation_id=_latest_presentation_id(item, decided_by, candidate_id),
        )
