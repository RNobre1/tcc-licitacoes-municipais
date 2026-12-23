from decimal import Decimal
from io import StringIO

import pytest
from django.core.management import call_command

from pricing import views
from procurement.models import Procurement, RequestedItem

pytestmark = pytest.mark.django_db


def _make_procurement(title: str = "Processo sintético") -> Procurement:
    return Procurement.objects.create(title=title)


def _make_item(
    procurement: Procurement,
    *,
    short_description: str,
    description: str,
) -> RequestedItem:
    return RequestedItem.objects.create(
        procurement=procurement,
        short_description=short_description,
        description=description,
        quantity=Decimal("10"),
        unit="CAT:PCT",
    )


@pytest.fixture(autouse=True)
def _no_semantic_search_by_default(monkeypatch):
    monkeypatch.setattr(views, "search_function", lambda query, date_window, limit: [])


def test_warm_searches_each_item_with_the_query_window_and_limit_of_the_screen(monkeypatch):
    procurement = _make_procurement()
    first = _make_item(
        procurement,
        short_description="Papel sulfite",
        description="A4 branco, resma com 500 folhas",
    )
    second = _make_item(
        procurement,
        short_description="Caneta",
        description="Caneta esferográfica azul",
    )
    calls = []

    def fake_search(query, date_window, limit):
        calls.append((query, date_window, limit))
        return []

    monkeypatch.setattr(views, "search_function", fake_search)

    call_command("warm_screenings", str(procurement.id), stdout=StringIO())

    window = views.get_screening_date_window()
    assert calls == [
        (views.resolve_screening_query(first, None)[0], window, views.MAX_SCREENING_CANDIDATES),
        (views.resolve_screening_query(second, None)[0], window, views.MAX_SCREENING_CANDIDATES),
    ]


def test_warm_visits_the_procurements_in_the_order_given(monkeypatch):
    first_procurement = _make_procurement("Processo A")
    second_procurement = _make_procurement("Processo B")
    first = _make_item(first_procurement, short_description="Papel", description="Papel A4")
    second = _make_item(second_procurement, short_description="Caneta", description="Caneta azul")
    queries = []

    def fake_search(query, date_window, limit):
        queries.append(query)
        return []

    monkeypatch.setattr(views, "search_function", fake_search)

    call_command(
        "warm_screenings",
        str(second_procurement.id),
        str(first_procurement.id),
        stdout=StringIO(),
    )

    assert queries == [
        views.resolve_screening_query(second, None)[0],
        views.resolve_screening_query(first, None)[0],
    ]
