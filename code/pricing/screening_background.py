"""The prices that PNCP has not answered yet, asked in rounds behind the screen.

The screen shows the prices PNCP has answered, and the others with their estimate. This module asks
PNCP for the rest, two at a time, with the same search as the screen: the same pool, the same unit
and quantity rule, the same way of applying a price. It records nothing the screen records; what the
person sees is recorded when the screen loads, as before.

A round asks one price after another for about ROUND_SECONDS, each for up to
BACKGROUND_FETCH_TIMEOUT_SECONDS. One at a time, because PNCP gets two connections at most, and the
other one is for the person, who may accept a price meanwhile. A price that gets no answer is tried
once more, then left out until the person asks again. A price PNCP answers without a valid value
counts as consulted and is not asked again. Nothing here logs the words of the search or the values
typed in it.
"""

from __future__ import annotations

import secrets
import time
from concurrent.futures import ThreadPoolExecutor, wait
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from django.core.cache import cache
from django.db import connections
from django.db.models import prefetch_related_objects
from django.utils import timezone

from ingestion.models import PublicItem

from . import views
from .candidates import (
    answered_without_price,
    apply_fetched_item_result_record,
    candidate_from_public_item,
    fetch_item_results_network,
    has_pending_result,
)
from .screening_filters import ScreeningFilters

BACKGROUND_FETCH_TIMEOUT_SECONDS = 10.0
BACKGROUND_FETCH_ATTEMPTS = 2
ROUND_SECONDS = 1.0
SESSION_TIMEOUT_SECONDS = 15 * 60


def search_pool(
    item: Any, query: str, filters: ScreeningFilters, search_fn: Any = None
) -> list[PublicItem]:
    """The prices the search of the screen can show, on all its pages, before PNCP is asked."""
    if not query:
        return []
    if filters.needs_scan:
        pairs = views.screening_pairs(
            views.search_screening_results(
                query,
                search_fn=search_fn,
                limit=views.FILTER_SCAN_CAP,
                max_limit=views.FILTER_SCAN_CAP,
                place=filters.place,
            )
        )
        found = [
            public_item
            for public_item, _ in pairs
            if filters.keeps_unit_and_quantity(public_item.unit, public_item.quantity, item.unit)
        ]
    else:
        found = [
            public_item
            for public_item, _ in views._search_pages_after_the_first(
                query,
                search_fn=search_fn,
                page_size=views.MAX_SCREENING_CANDIDATES,
                place=filters.place,
            )
        ]
    return [public_item for public_item in found if isinstance(public_item, PublicItem)]


@dataclass
class Session:
    """What one screen has asked PNCP so far. The total is fixed when the screen opens."""

    pending: list[int]
    shown: set[int]
    consulted: set[int] = field(default_factory=set)
    arrived: set[int] = field(default_factory=set)
    attempts: dict[int, int] = field(default_factory=dict)
    failed: set[int] = field(default_factory=set)
    pool: list[int] = field(default_factory=list)
    filters: ScreeningFilters | None = None
    item_unit: str | None = None
    page: int = 1
    initial_shown: set[int] = field(default_factory=set)
    arrived_on_page: int = 0

    @property
    def total(self) -> int:
        return len(self.pending)

    def remaining(self) -> list[int]:
        return [pk for pk in self.pending if pk not in self.consulted and pk not in self.failed]

    def snapshot(self) -> dict[str, Any]:
        return {
            "total": self.total,
            "consulted": len(self.consulted),
            "failed": len(self.failed),
            "arrivedOnPage": self.arrived_on_page,
            "done": not self.remaining(),
        }


def open_session(
    item: Any,
    query: str,
    filters: ScreeningFilters,
    shown: list[int],
    search_fn: Any = None,
    *,
    page: int = 1,
) -> Session:
    """Find the prices still pending in the search, and which of those the screen is showing."""
    pool = search_pool(item, query, filters, search_fn=search_fn)
    prefetch_related_objects(pool, "raw_records")
    now = timezone.now()
    pending = [public_item.pk for public_item in pool if _still_unanswered(public_item, now)]
    shown_set = set(shown)
    return Session(
        pending=pending,
        shown=shown_set & set(pending),
        pool=[public_item.pk for public_item in pool],
        filters=filters,
        item_unit=getattr(item, "unit", None),
        page=max(1, min(page, views.MAX_SCREENING_PAGES)),
        initial_shown=shown_set,
    )


def _still_unanswered(public_item: PublicItem, now: datetime) -> bool:
    """Whether PNCP still has to say the price. An answer without a valid value is an answer: the
    screen shows that price with its estimate."""
    return has_pending_result(public_item) and not answered_without_price(public_item, now)


def _update_arrived_on_page(session: Session) -> None:
    if session.filters is None or not session.filters.needs_scan:
        session.arrived_on_page = len(session.shown & session.arrived)
        return
    page_size = views.MAX_SCREENING_CANDIDATES
    offset = (session.page - 1) * page_size
    needed = offset + page_size
    stored = {
        public_item.pk: public_item
        for public_item in PublicItem.objects.prefetch_related("raw_records").filter(
            pk__in=session.pool
        )
    }
    now = timezone.now()
    kept: list[int] = []
    for pk in session.pool:
        public_item = stored.get(pk)
        if public_item is None or _still_unanswered(public_item, now):
            continue
        candidate = candidate_from_public_item(public_item, similarity=0.0)
        if session.filters.keeps(candidate, item_unit=session.item_unit):
            kept.append(pk)
            if len(kept) >= needed:
                break
    current_page_pks = set(kept[offset:needed])
    session.arrived_on_page = len((current_page_pks - session.initial_shown) & session.consulted)


def consult_round(session: Session, fetch: Any = None) -> Session:
    """Ask PNCP for the prices still pending, one after another, for about ROUND_SECONDS."""
    if not session.remaining():
        return session
    deadline = time.monotonic() + ROUND_SECONDS
    while True:
        _consult_next(session, fetch or fetch_item_results_network)
        if not session.remaining() or time.monotonic() >= deadline:
            break
    _update_arrived_on_page(session)
    return session


def _consult_next(session: Session, fetch: Any) -> None:
    """Ask the next price; one that already failed waits for the others to be asked first."""
    pk = min(session.remaining(), key=lambda pending: session.attempts.get(pending, 0))
    public_item = PublicItem.objects.prefetch_related("raw_records").filter(pk=pk).first()
    if public_item is not None and has_pending_result(public_item):
        _ask_pncp(session, public_item, fetch)
        return
    # Answered in the meantime, or gone: PNCP is not asked again for it.
    session.consulted.add(pk)
    if public_item is not None and public_item.awarded_unit_price is not None:
        session.arrived.add(pk)


def _ask_pncp(session: Session, public_item: PublicItem, fetch: Any) -> None:
    def ask() -> Any:
        try:
            return fetch(public_item, timeout=BACKGROUND_FETCH_TIMEOUT_SECONDS)
        finally:
            connections.close_all()

    executor = ThreadPoolExecutor(max_workers=1)
    future = executor.submit(ask)
    done, _ = wait([future], timeout=BACKGROUND_FETCH_TIMEOUT_SECONDS + 1.0)
    executor.shutdown(wait=False, cancel_futures=True)
    if not done:
        _failed_attempt(session, public_item.pk)
        return
    try:
        apply_fetched_item_result_record(public_item, future.result())
    except Exception:
        # Only the class of the error is kept: the words of the search never reach a log.
        _failed_attempt(session, public_item.pk)
        return
    session.consulted.add(public_item.pk)
    session.attempts.pop(public_item.pk, None)
    if PublicItem.objects.filter(pk=public_item.pk, awarded_unit_price__isnull=False).exists():
        session.arrived.add(public_item.pk)


def _failed_attempt(session: Session, pk: int) -> None:
    session.attempts[pk] = session.attempts.get(pk, 0) + 1
    if session.attempts[pk] >= BACKGROUND_FETCH_ATTEMPTS:
        session.failed.add(pk)


def retry_failed(session: Session) -> Session:
    """Forget the prices given up on, so that the next rounds ask PNCP for them again."""
    session.failed.clear()
    session.attempts.clear()
    return session


def new_session_key() -> str:
    """A key for one opening of the screen: two tabs on the same address get two keys."""
    return secrets.token_hex(16)


def session_key(user_pk: int, item_pk: int, key: str) -> str:
    """The cache key of one opening: it belongs to one person and one item."""
    return f"screening_background:{user_pk}:{item_pk}:{key}"


def save_session(key: str, session: Session) -> None:
    cache.set(key, session, timeout=SESSION_TIMEOUT_SECONDS)


def load_session(key: str) -> Session | None:
    session = cache.get(key)
    return session if isinstance(session, Session) else None
