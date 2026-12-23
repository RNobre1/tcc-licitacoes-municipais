"""Warm up the screening prices of procurement items before the operator opens the screen.

The warm-up asks the question the screen asks when it opens without a typed query, and stores
the awarded prices of the pending candidates. It has no page budget, retries failed lookups in
later passes, and writes no survey start, no ScreeningQuery and no decision.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

from pricing import candidates, views

WARM_FETCH_TIMEOUT_SECONDS = 15.0
WARM_MAX_ATTEMPTS = 3
WARM_RETRY_WAIT_SECONDS = 20.0


@dataclass
class _Lookup:
    public_item: Any
    failed: bool = False


def _pause(seconds: float) -> None:
    time.sleep(seconds)


def _attempt(lookup: _Lookup) -> None:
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


def warm_items(items: list[Any]) -> None:
    lookups: dict[Any, _Lookup] = {}
    for item in items:
        query = views.compose_item_query(item)
        if not query:
            continue
        for public_item, _score in views.screening_pairs(views.search_screening_results(query)):
            key = public_item.pk
            if key in lookups or not candidates.has_pending_result(public_item):
                continue
            lookup = _Lookup(public_item)
            lookups[key] = lookup
            _attempt(lookup)

    for _ in range(WARM_MAX_ATTEMPTS - 1):
        failed = [lookup for lookup in lookups.values() if lookup.failed]
        if not failed:
            break
        _pause(WARM_RETRY_WAIT_SECONDS)
        for lookup in failed:
            _attempt(lookup)
