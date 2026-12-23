"""Warm up the screening prices of procurement items before the operator opens the screen.

The warm-up asks the question the screen asks when it opens without a typed query, and stores
the awarded prices of the pending candidates. It has no page budget, retries failed lookups in
later passes, and writes no survey start, no ScreeningQuery and no decision.
"""

from __future__ import annotations

from typing import Any

from pricing import views


def warm_items(items: list[Any]) -> None:
    for item in items:
        query = views.compose_item_query(item)
        if query:
            views.search_screening_results(query)
