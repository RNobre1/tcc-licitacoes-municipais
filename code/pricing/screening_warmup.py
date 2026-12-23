"""Warm up the screening prices of procurement items before the operator opens the screen.

The warm-up asks the question the screen asks when it opens without a typed query, and stores
the awarded prices of the pending candidates. It has no page budget, retries failed lookups in
later passes, and writes no survey start, no ScreeningQuery and no decision.
"""

from __future__ import annotations

from typing import Any

from pricing import candidates, views

WARM_FETCH_TIMEOUT_SECONDS = 15.0


def warm_items(items: list[Any]) -> None:
    looked_up: set[Any] = set()
    for item in items:
        query = views.compose_item_query(item)
        if not query:
            continue
        for public_item, _score in views.screening_pairs(views.search_screening_results(query)):
            if public_item.pk in looked_up or not candidates.has_pending_result(public_item):
                continue
            looked_up.add(public_item.pk)
            record = candidates.fetch_item_results_network(
                public_item, timeout=WARM_FETCH_TIMEOUT_SECONDS
            )
            candidates.apply_fetched_item_result_record(public_item, record)
