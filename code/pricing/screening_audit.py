"""Append-only record of what the screening showed and who decided (RF32).

Presentations are written by the screen after it knows the corpus state. Nothing here
reruns a search: the record keeps what the operator saw, in the order it was shown.
"""

from __future__ import annotations

import datetime
from decimal import Decimal
from typing import Any

from pricing.models import ScreeningPresentation
from pricing.ranking import comparability_band


def _as_text(value: Any) -> str | None:
    """Store decimal values as text, so no decimal place is lost."""
    return None if value is None else str(value)


def _candidate_entry(position: int, candidate: Any) -> dict[str, Any]:
    similarity = candidate.similarity
    return {
        "position": position,
        "candidate_id": candidate.id,
        "similarity": repr(float(similarity)),
        "band": comparability_band(similarity),
        "price": _as_text(candidate.price),
        "price_kind": candidate.price_kind,
        "unit": candidate.unit,
        "quantity": _as_text(candidate.quantity),
        "agency": candidate.agency,
        "published_on": candidate.date.isoformat(),
        "description": candidate.description,
        "provenance": candidate.provenance,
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
    partial_corpus_warned: bool,
) -> dict[str, Any]:
    """Return every stored field of a presentation except the instant, the item and the viewer.

    Two presentations with equal content describe the same screen, whatever the time. The
    expected price enters only as whether it was given, so changing its value is not a new screen.
    """
    return {
        "recorded_item_id": item.id,
        "item_short_description": item.short_description,
        "item_description": item.description,
        "item_unit": item.unit,
        "query_text": query_text,
        "is_item_text": is_item_text,
        "expected_price_given": expected_price is not None,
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
        "candidates": [
            _candidate_entry(position, candidate)
            for position, candidate in enumerate(candidates, start=1)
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
