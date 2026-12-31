"""Warm up the screening prices of procurement items before the operator opens the screen.

The warm-up asks the question the screen asks when it opens without a typed query, and stores
the awarded prices of the pending candidates. With places, it also asks, for each place, the
question the screen asks with that place on and the awarded-only or range filter: up to
FILTER_SCAN_CAP candidates. It has no page budget, retries failed lookups in later passes, and
writes no survey start, no ScreeningQuery and no decision.

Counts are per candidate appearance: a public item listed under two items counts in both rows,
but it is looked up at PNCP once, which is what ``pncp_requests`` reports.
"""

from __future__ import annotations

import time
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from ingestion.places import Place
from pricing import candidates, views

WARM_FETCH_TIMEOUT_SECONDS = 15.0
WARM_MAX_ATTEMPTS = 3
WARM_RETRY_WAIT_SECONDS = 20.0

_COUNT_KEYS = ("candidates", "already_priced", "fetched_now", "no_result", "failed")


@dataclass(frozen=True)
class ItemLine:
    position: int
    item_id: int
    place: str
    candidates: int
    already_priced: int
    fetched_now: int
    no_result: int
    failed: int
    search_failed: bool = False


@dataclass(frozen=True)
class WarmupReport:
    lines: tuple[ItemLine, ...]
    pncp_requests: int
    public_items: int

    def totals(self) -> dict[str, int]:
        return {key: sum(getattr(line, key) for line in self.lines) for key in _COUNT_KEYS}

    def search_failures(self) -> int:
        return sum(line.search_failed for line in self.lines)


@dataclass
class _Lookup:
    public_item: Any
    attempts: int = 0
    failed: bool = False


def _pause(seconds: float) -> None:
    time.sleep(seconds)


def _attempt(lookup: _Lookup) -> None:
    lookup.attempts += 1
    try:
        record = candidates.fetch_item_results_network(
            lookup.public_item, timeout=WARM_FETCH_TIMEOUT_SECONDS
        )
        candidates.apply_fetched_item_result_record(lookup.public_item, record)
    except Exception:
        # Network, PNCP response or database error: the lookup waits for the next pass.
        lookup.failed = True
    else:
        lookup.failed = False


class _Warmup:
    def __init__(self, *, every_page: bool) -> None:
        self._every_page = every_page
        self._first_seen: dict[Any, Any] = {}
        self._priced_before: dict[Any, bool] = {}
        self._pending: dict[Any, bool] = {}
        self._lookups: dict[Any, _Lookup] = {}
        self._rows: list[tuple[Any, list[Any], bool]] = []

    def visit_item(self, item: Any, place: Place | None = None) -> None:
        query = views.compose_item_query(item)
        keys: list[Any] = []
        search_failed = False
        if query:
            try:
                results = self._search(query, place)
            except Exception:
                # The item keeps its line and the command fails at the end; the other items go on.
                search_failed = True
                results = []
            for public_item, _score in results:
                # The first page and the wider search bring the same candidates.
                if public_item.pk not in keys:
                    keys.append(public_item.pk)
                    self._see(public_item)
        self._rows.append((item, place, keys, search_failed))

    def _search(self, query: str, place: Place | None = None) -> list[tuple[Any, Any]]:
        if place is not None:
            # The screen with a place and the awarded-only or range filter scans up to the cap.
            cap = views.FILTER_SCAN_CAP
            return views.screening_pairs(
                views.search_screening_results(query, limit=cap, max_limit=cap, place=place)
            )
        results = views.screening_pairs(views.search_screening_results(query))
        if self._every_page:
            cap = views.FILTER_SCAN_CAP
            results += views.screening_pairs(
                views.search_screening_results(query, limit=cap, max_limit=cap)
            )
        return results

    def _see(self, public_item: Any) -> None:
        key = public_item.pk
        if key in self._first_seen:
            return
        self._first_seen[key] = public_item
        self._priced_before[key] = public_item.awarded_unit_price is not None
        self._pending[key] = candidates.has_pending_result(public_item)
        if self._pending[key]:
            lookup = _Lookup(public_item)
            self._lookups[key] = lookup
            _attempt(lookup)

    def retry_failed(self) -> None:
        for _ in range(WARM_MAX_ATTEMPTS - 1):
            failed = [lookup for lookup in self._lookups.values() if lookup.failed]
            if not failed:
                return
            _pause(WARM_RETRY_WAIT_SECONDS)
            for lookup in failed:
                _attempt(lookup)

    def _outcome(self, key: Any) -> str:
        if self._priced_before[key]:
            return "already_priced"
        if not self._pending[key]:
            return "no_result"
        lookup = self._lookups[key]
        if lookup.failed:
            return "failed"
        if lookup.public_item.awarded_unit_price is not None:
            return "fetched_now"
        return "no_result"

    def report(self) -> WarmupReport:
        lines = []
        for position, (item, place, keys, search_failed) in enumerate(self._rows, start=1):
            counts = Counter(self._outcome(key) for key in keys)
            lines.append(
                ItemLine(
                    position=position,
                    item_id=item.id,
                    place=place.key if place is not None else "",
                    candidates=len(keys),
                    already_priced=counts["already_priced"],
                    fetched_now=counts["fetched_now"],
                    no_result=counts["no_result"],
                    failed=counts["failed"],
                    search_failed=search_failed,
                )
            )
        return WarmupReport(
            lines=tuple(lines),
            pncp_requests=sum(lookup.attempts for lookup in self._lookups.values()),
            public_items=len(self._first_seen),
        )


def warm_items(
    items: list[Any], *, every_page: bool = False, places: Sequence[Place] = ()
) -> WarmupReport:
    """Warm the first page of each item, or all that the pages and the awarded filter can show.

    Each place adds one more visit per item, after its plain one, with that place on.
    """
    warmup = _Warmup(every_page=every_page)
    for item in items:
        warmup.visit_item(item)
        for place in places:
            warmup.visit_item(item, place=place)
    warmup.retry_failed()
    return warmup.report()
