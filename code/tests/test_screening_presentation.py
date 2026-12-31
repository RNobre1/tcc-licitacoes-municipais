import datetime
from decimal import Decimal
from io import StringIO

import pytest
from django.core.management import call_command
from django.db import connection
from django.test import Client
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from ingestion.models import PublicItem
from pricing import views
from pricing.candidates import build_provenance_url
from pricing.models import ScreeningPresentation
from pricing.search_outcome import SearchOutcome
from procurement.models import Procurement, RequestedItem
from semantic_index.search import ScoredPublicItem

pytestmark = pytest.mark.django_db

ITEM_QUERY = "Papel sulfite A4 branco, resma com 500 folhas"


def _make_item(*, unit: str = "CAT:PCT") -> RequestedItem:
    proc = Procurement.objects.create(title="Processo sintético de apresentação")
    return RequestedItem.objects.create(
        procurement=proc,
        short_description="Papel sulfite",
        description="A4 branco, resma com 500 folhas",
        quantity=Decimal("10"),
        unit=unit,
    )


def _make_public_item(pk: int, *, awarded: str | None = "26.50") -> PublicItem:
    return PublicItem.objects.create(
        id=pk,
        cnpj="00000000000007",
        year=2026,
        purchase_sequence=100 + pk,
        item_number=1,
        description=f"Papel sulfite candidato {pk}",
        unit="PACOTE",
        quantity=Decimal("10"),
        estimated_unit_price=Decimal("30.00"),
        awarded_unit_price=Decimal(awarded) if awarded is not None else None,
        has_result=True,
        secret_budget=False,
        published_on=datetime.date(2026, 11, 1),
        agency_name=f"Órgão {pk}",
        agency_cnpj="00000000000007",
        state="PA",
        modality=6,
        item_kind="product",
    )


def _serve(monkeypatch, order: list[tuple[int, float]]) -> None:
    """Serve the search from the database each time, so price changes reach the screen.

    `order` is read on every call: the test edits it to change the ranking the screen shows.
    """

    def fake_search(query, date_window, limit):
        return [
            ScoredPublicItem(item=PublicItem.objects.get(pk=pk), score=score) for pk, score in order
        ]

    monkeypatch.setattr(views, "search_function", fake_search)


def _screen_url(item: RequestedItem) -> str:
    return reverse("pricing:screening", args=[item.id])


def test_opening_the_screen_records_the_list_in_the_order_shown(
    logged_in_client, django_user_model, monkeypatch
):
    item = _make_item()
    _make_public_item(7001, awarded="26.50")
    _make_public_item(7002, awarded="30.00")
    _make_public_item(7003, awarded="18.00")
    _serve(monkeypatch, [(7001, 0.92), (7002, 0.85), (7003, 0.70)])

    response = logged_in_client.get(_screen_url(item))
    assert response.status_code == 200

    rows = list(ScreeningPresentation.objects.filter(item=item))
    assert len(rows) == 1
    row = rows[0]
    assert row.presented_to == django_user_model.objects.get(username="field-user")
    assert row.presented_at is not None
    assert row.recorded_item_id == item.id
    assert row.item_short_description == "Papel sulfite"
    assert row.item_description == "A4 branco, resma com 500 folhas"
    assert row.item_unit == "CAT:PCT"
    assert row.query_text == ITEM_QUERY
    assert row.is_item_text is True
    assert row.expected_price_given is False
    assert row.expected_price is None
    assert (row.window_start, row.window_end) == views.get_screening_date_window()
    assert row.outcome == SearchOutcome.FOUND
    assert row.pncp_failure_count == 0
    assert row.candidates == [
        {
            "position": 1,
            "candidate_id": 7001,
            "similarity": "0.92",
            "band": "high",
            "price": "26.5",
            "price_kind": "awarded",
            "unit": "PACOTE",
            "quantity": "10",
            "agency": "Órgão 7001",
            "published_on": "2026-11-01",
            "description": "Papel sulfite candidato 7001",
            "proximity": "—",
            "provenance": build_provenance_url("00000000000007", 2026, 7101),
        },
        {
            "position": 2,
            "candidate_id": 7002,
            "similarity": "0.85",
            "band": "high",
            "price": "30",
            "price_kind": "awarded",
            "unit": "PACOTE",
            "quantity": "10",
            "agency": "Órgão 7002",
            "published_on": "2026-11-01",
            "description": "Papel sulfite candidato 7002",
            "proximity": "—",
            "provenance": build_provenance_url("00000000000007", 2026, 7102),
        },
        {
            "position": 3,
            "candidate_id": 7003,
            "similarity": "0.7",
            "band": "medium",
            "price": "18",
            "price_kind": "awarded",
            "unit": "PACOTE",
            "quantity": "10",
            "agency": "Órgão 7003",
            "published_on": "2026-11-01",
            "description": "Papel sulfite candidato 7003",
            "proximity": "—",
            "provenance": build_provenance_url("00000000000007", 2026, 7103),
        },
    ]


def test_reloading_the_same_list_creates_no_row(logged_in_client, monkeypatch):
    item = _make_item()
    _make_public_item(7011)
    _serve(monkeypatch, [(7011, 0.9)])

    logged_in_client.get(_screen_url(item))
    logged_in_client.get(_screen_url(item))

    assert ScreeningPresentation.objects.filter(item=item).count() == 1


def test_each_change_in_question_order_price_or_viewer_creates_a_row(
    logged_in_client, django_user_model, monkeypatch
):
    item = _make_item()
    _make_public_item(7021, awarded="26.50")
    _make_public_item(7022, awarded="20.00")
    order = [(7021, 0.92), (7022, 0.85)]
    _serve(monkeypatch, order)
    url = _screen_url(item)
    query = {"query": "papel sulfite 75g"}

    def rows_count() -> int:
        return ScreeningPresentation.objects.filter(item=item).count()

    logged_in_client.get(url)
    assert rows_count() == 1

    logged_in_client.get(url, {"expected_price": "25"})
    assert rows_count() == 2

    # A different expected price is a different screen: the proximities change.
    logged_in_client.get(url, {"expected_price": "30"})
    assert rows_count() == 3

    logged_in_client.get(url, {"expected_price": "30", **query})
    assert rows_count() == 4

    order[:] = [(7022, 0.92), (7021, 0.85)]
    logged_in_client.get(url, query)
    assert rows_count() == 5

    PublicItem.objects.filter(pk=7022).update(awarded_unit_price=Decimal("19.00"))
    logged_in_client.get(url, query)
    assert rows_count() == 6

    other = django_user_model.objects.create_user(username="segunda-servidora")
    other_client = Client()
    other_client.force_login(other)
    other_client.get(url, query)
    assert rows_count() == 7
    assert ScreeningPresentation.objects.filter(item=item, presented_to=other).count() == 1

    logged_in_client.get(url, query)
    assert rows_count() == 7

    own = list(
        ScreeningPresentation.objects.filter(
            item=item, presented_to=django_user_model.objects.get(username="field-user")
        ).order_by("id")
    )
    assert [row.expected_price for row in own] == [None, "25", "30", "30", None, None]
    assert [row.expected_price_given for row in own] == [False, True, True, True, False, False]


def test_the_same_expected_price_typed_two_ways_is_one_screen(logged_in_client, monkeypatch):
    item = _make_item()
    _make_public_item(7041, awarded="26.50")
    _serve(monkeypatch, [(7041, 0.9)])
    url = _screen_url(item)

    logged_in_client.get(url, {"expected_price": "25"})
    logged_in_client.get(url, {"expected_price": "25,00"})
    logged_in_client.get(url, {"expected_price": "25,0"})

    rows = list(ScreeningPresentation.objects.filter(item=item))
    assert [row.expected_price for row in rows] == ["25"]


def test_expected_price_is_kept_exactly_as_decimal_text(logged_in_client, monkeypatch):
    item = _make_item()
    _make_public_item(7051, awarded="26.50")
    _serve(monkeypatch, [(7051, 0.9)])

    logged_in_client.get(_screen_url(item), {"expected_price": "1.234,1234567"})

    row = ScreeningPresentation.objects.get(item=item)
    assert row.expected_price == "1234.1234567"


def test_each_candidate_keeps_the_proximity_the_screen_showed(logged_in_client, monkeypatch):
    item = _make_item(unit="PACOTE")
    _make_public_item(7061, awarded="26.50")
    _make_public_item(7062, awarded="18.00")
    _serve(monkeypatch, [(7061, 0.92), (7062, 0.85)])

    response = logged_in_client.get(_screen_url(item), {"expected_price": "25"})
    assert response.status_code == 200

    row = ScreeningPresentation.objects.get(item=item)
    proximities = [entry["proximity"] for entry in row.candidates]
    assert proximities == ["1,06× acima", "1,39× abaixo"]
    html = response.content.decode()
    for text in proximities:
        assert text in html


def test_empty_list_and_search_failure_are_recorded_with_the_outcome_shown(
    logged_in_client, monkeypatch
):
    item = _make_item()
    _serve(monkeypatch, [])

    empty = logged_in_client.get(_screen_url(item))
    empty_row = ScreeningPresentation.objects.get(item=item)
    assert empty_row.candidates == []
    assert empty_row.outcome == empty.context["search_outcome"]

    def failing_search(query, date_window, limit):
        raise RuntimeError("Qdrant fora do ar")

    monkeypatch.setattr(views, "search_function", failing_search)
    failed = logged_in_client.get(_screen_url(item))

    rows = list(ScreeningPresentation.objects.filter(item=item).order_by("id"))
    assert len(rows) == 2
    assert rows[1].candidates == []
    assert rows[1].outcome == failed.context["search_outcome"]
    assert rows[1].outcome != SearchOutcome.NO_MATCH


def test_warm_screenings_records_no_presentation(monkeypatch):
    item = _make_item()
    _make_public_item(7031)
    _serve(monkeypatch, [(7031, 0.9)])

    call_command("warm_screenings", str(item.procurement_id), stdout=StringIO())

    assert ScreeningPresentation.objects.count() == 0


def test_presentation_costs_at_most_two_queries_and_does_not_grow_with_candidates(
    logged_in_client, monkeypatch
):
    def presentation_queries(candidate_count: int) -> list[str]:
        item = _make_item()
        base = 9000 + candidate_count * 100
        order = []
        for offset in range(candidate_count):
            _make_public_item(base + offset, awarded=str(20 + offset))
            order.append((base + offset, 0.9 - offset * 0.01))
        _serve(monkeypatch, order)
        # `fresh=1` skips the one read a bare opening makes to resume the last search (A.2).
        with CaptureQueriesContext(connection) as context:
            logged_in_client.get(f"{_screen_url(item)}?fresh=1")
        return [
            query["sql"]
            for query in context.captured_queries
            if "pricing_screeningpresentation" in query["sql"]
        ]

    few = presentation_queries(2)
    many = presentation_queries(20)

    assert 1 <= len(few) <= 2
    assert len(many) == len(few)


def test_presentation_keeps_the_corpus_state_the_screen_reported(logged_in_client, monkeypatch):
    item = _make_item()
    _make_public_item(7041)
    _serve(monkeypatch, [(7041, 0.9)])
    monkeypatch.setattr(
        views,
        "corpus_info_function",
        lambda: views.CorpusInfo(
            indexed_items_count=2,
            start_date=datetime.date(2025, 12, 1),
            end_date=datetime.date(2026, 12, 20),
            is_partial=True,
            db_items_count=3,
            collection_name="items_teste_rev",
        ),
    )

    logged_in_client.get(_screen_url(item))

    row = ScreeningPresentation.objects.get(item=item)
    assert row.corpus_collection == "items_teste_rev"
    assert row.corpus_first_date == datetime.date(2025, 12, 1)
    assert row.corpus_last_date == datetime.date(2026, 12, 20)
    assert row.corpus_indexed_count == 2
    assert row.corpus_partial_warned is True


@pytest.mark.enforce_login
def test_opening_without_a_session_never_reaches_the_screen(anonymous_client, monkeypatch):
    item = _make_item()
    searches: list[dict] = []
    monkeypatch.setattr(
        views,
        "search_function",
        lambda **kwargs: searches.append(kwargs) or [],
    )

    response = anonymous_client.get(_screen_url(item))

    assert response.status_code == 302
    assert searches == []
    assert ScreeningPresentation.objects.count() == 0


def _make_pending_public_item(pk: int) -> PublicItem:
    """A public item whose result PNCP has published but whose awarded price is not stored yet."""
    from django.utils import timezone

    from ingestion.models import RawRecord

    pi = _make_public_item(pk, awarded=None)
    raw = RawRecord.objects.create(
        endpoint=f"/api/pncp/v1/orgaos/00000000000007/compras/2026/{pk}/itens",
        params={"pagina": 1},
        fetched_at=timezone.now(),
        payload=[{"numeroItem": 1, "temResultado": True}],
        status_code=200,
    )
    pi.raw_records.add(raw)
    return pi


def test_price_seen_on_the_first_opening_and_read_back_later_is_one_list(
    logged_in_client, monkeypatch
):
    item = _make_item()
    _make_pending_public_item(7091)

    def pncp_answers(public_item, timeout):
        # The price arrives as PNCP sends it; the database keeps it with four decimal places.
        if public_item.awarded_unit_price is None:
            public_item.awarded_unit_price = Decimal("26.5")

    monkeypatch.setattr(views, "fetch_awarded_price_on_demand", pncp_answers)
    _serve(monkeypatch, [(7091, 0.9)])

    logged_in_client.get(_screen_url(item))
    PublicItem.objects.filter(pk=7091).update(awarded_unit_price=Decimal("26.5"))
    logged_in_client.get(_screen_url(item))

    rows = list(ScreeningPresentation.objects.filter(item=item))
    assert len(rows) == 1
    assert rows[0].candidates[0]["price"] == "26.5"


def test_pncp_failure_count_is_recorded_with_the_list_shown(logged_in_client, monkeypatch):
    item = _make_item()
    _make_pending_public_item(7101)

    def pncp_unavailable(public_item, timeout):
        raise RuntimeError("PNCP indisponível")

    monkeypatch.setattr(views, "fetch_awarded_price_on_demand", pncp_unavailable)
    _serve(monkeypatch, [(7101, 0.9)])

    response = logged_in_client.get(_screen_url(item))

    assert response.status_code == 200
    row = ScreeningPresentation.objects.get(item=item)
    assert row.pncp_failure_count == 1
    assert row.outcome == SearchOutcome.FOUND
    assert [entry["candidate_id"] for entry in row.candidates] == [7101]
