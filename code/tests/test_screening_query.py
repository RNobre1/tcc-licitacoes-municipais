from decimal import Decimal

import pytest

from pricing.search_outcome import SearchOutcome
from pricing.views import run_screening_search
from procurement.models import Procurement, RequestedItem

pytestmark = pytest.mark.django_db


def test_compose_query_text_single_definition_in_semantic_index_query():
    from evaluation.benchmark import compose_query_text as bench_compose
    from semantic_index.query import compose_query_text as neutral_compose

    assert bench_compose is neutral_compose


def test_run_screening_search_composes_query_from_short_description_and_description():
    proc = Procurement.objects.create(title="Processo de limpeza e escritório")
    item_contained = RequestedItem.objects.create(
        procurement=proc,
        short_description="Detergente",
        description="Detergente neutro 500 ml",
        quantity=Decimal("10"),
        unit="CAT:FR",
    )
    item_prepended = RequestedItem.objects.create(
        procurement=proc,
        short_description="Papel sulfite",
        description="A4 branco, resma com 500 folhas",
        quantity=Decimal("20"),
        unit="CAT:PCT",
    )
    item_demo = RequestedItem.objects.create(
        procurement=proc,
        short_description="",
        description="Caneta esferográfica azul com ponta média 1.0mm",
        quantity=Decimal("50"),
        unit="CAT:UN",
    )

    captured_queries: list[str] = []

    def fake_search(query, date_window, limit=20):
        captured_queries.append(query)
        return []

    run_screening_search(item_contained, search_fn=fake_search)
    run_screening_search(item_prepended, search_fn=fake_search)
    run_screening_search(item_demo, search_fn=fake_search)

    assert captured_queries == [
        "Detergente neutro 500 ml",
        "Papel sulfite A4 branco, resma com 500 folhas",
        "Caneta esferográfica azul com ponta média 1.0mm",
    ]


def test_run_screening_search_returns_blank_description_when_both_texts_are_blank():
    proc = Procurement.objects.create(title="Processo vazio")
    item_blank = RequestedItem(
        procurement=proc,
        short_description="   ",
        description="   ",
        quantity=Decimal("1"),
        unit="CAT:UN",
    )

    called = False

    def fake_search(query, date_window, limit=20):
        nonlocal called
        called = True
        return []

    result = run_screening_search(item_blank, search_fn=fake_search)
    assert called is False
    assert result.outcome == SearchOutcome.BLANK_DESCRIPTION
    assert result.candidates == []
