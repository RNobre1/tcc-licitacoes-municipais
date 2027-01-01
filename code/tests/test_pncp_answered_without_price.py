"""A price that PNCP answered without a valid value is linked, and not asked again for three days.

The answer is kept as a /resultados record linked to the public item. Nothing is written to the
awarded price, has_pending_result does not change, and warm_screenings still asks, so that running
it renews the answer.
"""

import datetime
import re
from decimal import Decimal
from io import StringIO

import pytest
from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone

from ingestion.models import PublicItem, RawRecord
from pricing import candidates, views
from pricing.candidates import (
    NO_VALID_PRICE_ANSWER_MAX_AGE,
    answered_without_price,
    apply_fetched_item_result_record,
    has_pending_result,
)
from procurement.models import Procurement
from semantic_index.search import ScoredPublicItem
from tests.test_warm_screenings import _make_item, _make_procurement, _make_public_item

pytestmark = pytest.mark.django_db

CSRF_FIELD = re.compile(r'name="csrfmiddlewaretoken" value="[^"]*"')


def _results_endpoint(public_item: PublicItem) -> str:
    return (
        f"/api/pncp/v1/orgaos/00000000000007/compras/2026/{public_item.purchase_sequence}"
        f"/itens/{public_item.item_number}/resultados"
    )


def _no_value_answer(public_item: PublicItem, fetched_at=None) -> RawRecord:
    """What PNCP answers for a price without a valid value: a cancelled result, not saved yet."""
    return RawRecord(
        endpoint=_results_endpoint(public_item),
        fetched_at=fetched_at or timezone.now(),
        status_code=200,
        payload=[
            {
                "numeroItem": 1,
                "situacaoCompraItemResultadoNome": "Cancelado",
                "dataCancelamento": "2026-11-20",
                "valorUnitarioHomologado": 26.5,
            }
        ],
    )


def _link_no_value_answer(public_item: PublicItem, fetched_at=None) -> RawRecord:
    record = _no_value_answer(public_item, fetched_at)
    record.save()
    public_item.raw_records.add(record)
    return record


# The reader


def test_a_linked_answer_without_value_counts_while_it_is_fresh():
    public_item = _make_public_item(9101, pending=True)
    _link_no_value_answer(public_item)
    public_item = PublicItem.objects.prefetch_related("raw_records").get(pk=9101)

    assert answered_without_price(public_item, timezone.now()) is True


def test_the_answer_counts_for_three_days_and_no_longer():
    public_item = _make_public_item(9102, pending=True)
    now = timezone.now()
    _link_no_value_answer(public_item, fetched_at=now - NO_VALID_PRICE_ANSWER_MAX_AGE)
    _link_no_value_answer(public_item, fetched_at=now - NO_VALID_PRICE_ANSWER_MAX_AGE * 2)
    public_item = PublicItem.objects.prefetch_related("raw_records").get(pk=9102)

    assert answered_without_price(public_item, now) is True
    assert answered_without_price(public_item, now + datetime.timedelta(minutes=1)) is False


def test_an_old_answer_is_not_an_answer_for_today():
    public_item = _make_public_item(9103, pending=True)
    old = timezone.now() - NO_VALID_PRICE_ANSWER_MAX_AGE - datetime.timedelta(minutes=1)
    _link_no_value_answer(public_item, fetched_at=old)
    public_item = PublicItem.objects.prefetch_related("raw_records").get(pk=9103)

    assert answered_without_price(public_item, timezone.now()) is False


def test_an_awarded_price_is_never_an_answer_without_value():
    public_item = _make_public_item(9104, pending=True, awarded_unit_price=Decimal("19.90"))
    _link_no_value_answer(public_item)
    public_item = PublicItem.objects.prefetch_related("raw_records").get(pk=9104)

    assert answered_without_price(public_item, timezone.now()) is False


def test_a_record_with_a_valid_value_is_not_an_answer_without_value():
    public_item = _make_public_item(9105, pending=True)
    record = RawRecord(
        endpoint=_results_endpoint(public_item),
        fetched_at=timezone.now(),
        status_code=200,
        payload=[
            {
                "numeroItem": 1,
                "situacaoCompraItemResultadoNome": "Informado",
                "dataCancelamento": None,
                "valorUnitarioHomologado": 26.5,
            }
        ],
    )
    record.save()
    public_item.raw_records.add(record)
    public_item = PublicItem.objects.prefetch_related("raw_records").get(pk=9105)

    assert answered_without_price(public_item, timezone.now()) is False


def test_an_empty_answer_says_nothing_about_the_price():
    public_item = _make_public_item(9107, pending=True)
    record = _no_value_answer(public_item)
    record.payload = []
    record.save()
    public_item.raw_records.add(record)
    public_item = PublicItem.objects.prefetch_related("raw_records").get(pk=9107)

    assert answered_without_price(public_item, timezone.now()) is False


def test_the_items_record_is_not_an_answer_about_the_price():
    public_item = _make_public_item(9106, pending=True)
    public_item = PublicItem.objects.prefetch_related("raw_records").get(pk=9106)

    assert answered_without_price(public_item, timezone.now()) is False


def test_reading_the_answer_costs_no_query_once_the_records_are_prefetched(
    django_assert_num_queries,
):
    public_item = _make_public_item(9107, pending=True)
    _link_no_value_answer(public_item)
    public_item = PublicItem.objects.prefetch_related("raw_records").get(pk=9107)

    with django_assert_num_queries(0):
        assert answered_without_price(public_item, timezone.now()) is True


def test_without_a_prefetch_the_answer_is_read_with_one_query(django_assert_num_queries):
    public_item = _make_public_item(9108, pending=True)
    _link_no_value_answer(public_item)
    public_item = PublicItem.objects.get(pk=9108)

    with django_assert_num_queries(1):
        assert answered_without_price(public_item, timezone.now()) is True


# The link


def test_a_no_value_answer_is_saved_and_linked_and_writes_no_price():
    public_item = _make_public_item(9111, pending=True)

    apply_fetched_item_result_record(public_item, _no_value_answer(public_item))

    public_item.refresh_from_db()
    assert public_item.awarded_unit_price is None
    assert public_item.raw_records.filter(endpoint=_results_endpoint(public_item)).count() == 1
    assert has_pending_result(public_item) is True


def test_a_no_value_answer_is_read_back_as_an_answer_without_value():
    public_item = _make_public_item(9112, pending=True)
    apply_fetched_item_result_record(public_item, _no_value_answer(public_item))

    assert answered_without_price(
        PublicItem.objects.prefetch_related("raw_records").get(pk=9112), timezone.now()
    )


# The screen: asked once, then the same list without asking again


def _list_of(response) -> str:
    return CSRF_FIELD.sub("", response.content.decode())


def test_the_screen_asks_once_and_the_next_load_asks_nothing_and_shows_the_same_list(
    logged_in_client, monkeypatch
):
    procurement: Procurement = _make_procurement()
    item = _make_item(procurement, short_description="Papel sulfite", description="A4 branco")
    _make_public_item(9121, pending=True)
    asked: list[int] = []

    def fake_search(query, date_window, limit):
        # A fresh read from the database, as the real search returns it.
        return [ScoredPublicItem(item=PublicItem.objects.get(pk=9121), score=0.9)]

    def fake_fetch(public_item, timeout=None, fetch_fn=None):
        asked.append(public_item.pk)
        return _no_value_answer(public_item)

    monkeypatch.setattr(views, "search_function", fake_search)
    monkeypatch.setattr(views, "fetch_item_results_network", fake_fetch)
    url = reverse("pricing:screening", args=[item.id])

    first = logged_in_client.get(url, {"query": "A4 branco"})
    assert asked == [9121]
    asked.clear()
    second = logged_in_client.get(url, {"query": "A4 branco"})

    assert asked == []
    assert first.status_code == second.status_code == 200
    assert _list_of(first) == _list_of(second)


def test_the_answer_is_left_out_of_the_awarded_only_list_as_it_is_after_asking(
    logged_in_client, monkeypatch
):
    procurement = _make_procurement()
    item = _make_item(procurement, short_description="Papel sulfite", description="A4 branco")
    _make_public_item(9122, pending=True)
    _link_no_value_answer(PublicItem.objects.get(pk=9122))

    def fake_search(query, date_window, limit):
        return [ScoredPublicItem(item=PublicItem.objects.get(pk=9122), score=0.9)]

    monkeypatch.setattr(views, "search_function", fake_search)
    monkeypatch.setattr(
        views,
        "fetch_item_results_network",
        lambda *a, **k: pytest.fail("the answer is known: PNCP is not asked"),
    )

    response = logged_in_client.get(
        reverse("pricing:screening", args=[item.id]),
        {"query": "A4 branco", "awarded_only": "1"},
    )

    assert response.status_code == 200
    assert 'id="candidate-9122"' not in response.content.decode()


# warm_screenings keeps asking, so that running it renews the answer


def test_warm_screenings_asks_again_for_an_answer_without_value_and_renews_it(monkeypatch):
    procurement = _make_procurement()
    _make_item(procurement, short_description="Papel sulfite", description="A4 branco")
    _make_public_item(9131, pending=True)
    calls: list[int] = []

    def fake_search(query, date_window, limit):
        return [ScoredPublicItem(item=PublicItem.objects.get(pk=9131), score=0.9)]

    def fake_lookup(public_item, timeout=None, fetch_fn=None):
        calls.append(public_item.pk)
        return _no_value_answer(public_item)

    monkeypatch.setattr(views, "search_function", fake_search)
    monkeypatch.setattr(candidates, "fetch_item_results_network", fake_lookup)
    call_command("warm_screenings", str(procurement.id), stdout=StringIO())
    call_command("warm_screenings", str(procurement.id), stdout=StringIO())

    assert calls == [9131, 9131]
