"""The prices that PNCP has not answered yet, asked in the background of the screen.

The address receives the same parameters as the screen and runs the same search. It records
nothing the screen records, and it asks PNCP only in rounds: the answers are kept as the screen
keeps them.
"""

import logging
import threading
from decimal import Decimal
from types import SimpleNamespace

import pytest
from django.core.cache import cache
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from ingestion.models import PublicItem, RawRecord
from pricing import screening_background, views
from pricing.models import PriceSurvey, ScreeningPresentation, ScreeningQuery
from pricing.screening_background import (
    BACKGROUND_FETCH_ATTEMPTS,
    BACKGROUND_FETCH_TIMEOUT_SECONDS,
)
from pricing.screening_filters import ScreeningFilters
from procurement.models import Procurement, RequestedItem
from semantic_index.search import ScoredPublicItem

pytestmark = pytest.mark.django_db

ITEM_QUERY = "Farinha de mandioca torrada"


class FakePncp:
    """Stands for PNCP: the test sets the answer of each price, and every call is counted."""

    def __init__(self):
        self.answers: dict[int, str] = {}
        self.calls: list[tuple[int, float]] = []
        self.in_flight = 0
        self.peak = 0
        self._lock = threading.Lock()

    def __call__(self, public_item, timeout=None, fetch_fn=None):
        with self._lock:
            self.in_flight += 1
            self.peak = max(self.peak, self.in_flight)
            self.calls.append((public_item.pk, timeout))
        try:
            answer = self.answers.get(public_item.pk, "price")
            if answer == "fail":
                raise RuntimeError("PNCP fora do ar")
            if answer == "no-price":
                # What the network lookup returns for a price without a valid value.
                sequence = 100 + public_item.pk
                return RawRecord(
                    endpoint=f"/api/pncp/v1/orgaos/00000000000007/compras/2026/{sequence}/itens/1/resultados",
                    fetched_at=timezone.now(),
                    status_code=200,
                    payload=[{"situacaoCompraItemResultadoNome": "Cancelado"}],
                )
            return SimpleNamespace(
                payload=[
                    {
                        "situacaoCompraItemResultadoNome": "Informado",
                        "dataCancelamento": None,
                        "valorUnitarioHomologado": 26.5,
                    }
                ]
            )
        finally:
            with self._lock:
                self.in_flight -= 1

    def asked(self) -> list[int]:
        return [pk for pk, _ in self.calls]


@pytest.fixture(autouse=True)
def clean_cache():
    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def pncp(monkeypatch):
    """A fake PNCP, and rounds that ask one price each, so that a test counts its steps."""
    fake = FakePncp()
    monkeypatch.setattr(screening_background, "ROUND_SECONDS", 0.0)
    monkeypatch.setattr(views, "fetch_item_results_network", fake)
    monkeypatch.setattr(screening_background, "fetch_item_results_network", fake)
    return fake


@pytest.fixture
def item():
    proc = Procurement.objects.create(title="Processo sintético de espera")
    return RequestedItem.objects.create(
        procurement=proc,
        short_description="Farinha de mandioca",
        description=ITEM_QUERY + ", pacote de 1 kg",
        quantity=Decimal("10"),
        unit="CAT:PCT",
    )


def _public(pk: int, *, awarded: str | None = None, pending: bool = True) -> PublicItem:
    pi = PublicItem.objects.create(
        id=pk,
        cnpj="00000000000007",
        year=2026,
        purchase_sequence=100 + pk,
        item_number=1,
        description=f"Farinha de mandioca candidata {pk}",
        unit="PACOTE",
        quantity=Decimal("10"),
        estimated_unit_price=Decimal("30.00"),
        awarded_unit_price=Decimal(awarded) if awarded is not None else None,
        has_result=True,
        secret_budget=False,
        published_on=timezone.now().date(),
        agency_name=f"Órgão {pk}",
        agency_cnpj="00000000000007",
        state="PA",
        modality=6,
        item_kind="product",
    )
    if pending:
        raw = RawRecord.objects.create(
            endpoint=f"/api/pncp/v1/orgaos/00000000000007/compras/2026/{pk}/itens",
            params={"pagina": 1},
            fetched_at=timezone.now(),
            payload=[{"numeroItem": 1, "temResultado": True}],
            status_code=200,
        )
        pi.raw_records.add(raw)
    return pi


def _serve(monkeypatch, pks):
    """The search reads the prices from the database at each search, as the real one does."""

    def search(query, date_window, limit):
        return [ScoredPublicItem(item=PublicItem.objects.get(pk=pk), score=0.9) for pk in pks]

    monkeypatch.setattr(views, "search_function", search)


def _url(item) -> str:
    return reverse("pricing:screening_background", args=[item.id])


def _open(client, item, shown: list[int] | None = None):
    """What the strip sends when the list opens: the same parameters, and the prices shown."""
    query = f"?shown={','.join(map(str, shown))}" if shown else ""
    return client.get(f"{_url(item)}{query}")


def _key(client, item, shown: list[int] | None = None) -> str:
    return _open(client, item, shown).json()["key"]


def _step(client, item, key: str):
    return client.post(_url(item), {"action": "step", "key": key})


# Opening


@pytest.mark.enforce_login
def test_only_a_person_who_is_logged_in_can_use_the_address(anonymous_client, item):
    response = anonymous_client.get(_url(item))

    assert response.status_code == 302
    assert reverse("login") in response.url


def test_opening_asks_nothing_and_records_nothing_the_screen_records(
    logged_in_client, item, pncp, monkeypatch
):
    _public(7201)
    _public(7202)
    _serve(monkeypatch, [7201, 7202])
    presentations = ScreeningPresentation.objects.count()
    queries = ScreeningQuery.objects.count()
    surveys_started = PriceSurvey.objects.filter(started_at__isnull=False).count()

    response = _open(logged_in_client, item, [7201, 7202])

    assert response.status_code == 200
    assert response.json()["total"] == 2
    assert pncp.calls == []
    assert ScreeningPresentation.objects.count() == presentations
    assert ScreeningQuery.objects.count() == queries
    assert PriceSurvey.objects.filter(started_at__isnull=False).count() == surveys_started


def test_the_total_is_the_pending_prices_of_the_search_and_answered_ones_are_left_out(
    logged_in_client, item, pncp, monkeypatch
):
    _public(7211)
    _public(7212)
    _public(7213, awarded="19.90", pending=False)
    _serve(monkeypatch, [7211, 7212, 7213])

    body = _open(logged_in_client, item, [7211, 7212, 7213]).json()

    assert body["total"] == 2
    assert body["consulted"] == 0
    assert body["done"] is False


def test_nothing_pending_means_done_at_once(logged_in_client, item, pncp, monkeypatch):
    _public(7221, awarded="19.90", pending=False)
    _serve(monkeypatch, [7221])

    body = _open(logged_in_client, item, [7221]).json()

    assert body["total"] == 0
    assert body["done"] is True


def test_the_pool_is_the_same_search_as_the_screen_for_the_page_shown(item, pncp, monkeypatch):
    for pk in range(7231, 7236):
        _public(pk)
    _serve(monkeypatch, list(range(7231, 7236)))

    shown = views.run_screening_search(item, search_fn=views.search_function, page=1)
    pool = screening_background.search_pool(
        item, ITEM_QUERY, ScreeningFilters(), search_fn=views.search_function
    )

    assert {c.id for c in shown.candidates} <= {p.pk for p in pool}


# Asking, in rounds


def test_a_round_asks_one_price_at_a_time_with_the_longer_timeout(
    logged_in_client, item, pncp, monkeypatch
):
    for pk in range(7241, 7246):
        _public(pk)
    _serve(monkeypatch, list(range(7241, 7246)))
    key = _key(logged_in_client, item, list(range(7241, 7246)))

    body = _step(logged_in_client, item, key).json()

    assert pncp.peak == 1
    assert len(pncp.calls) == 1
    assert all(timeout == BACKGROUND_FETCH_TIMEOUT_SECONDS for _, timeout in pncp.calls)
    assert BACKGROUND_FETCH_TIMEOUT_SECONDS == 10.0
    assert body["consulted"] == 1
    first_pk = pncp.calls[0][0]
    assert PublicItem.objects.get(pk=first_pk).awarded_unit_price == Decimal("26.5")


def test_a_round_goes_on_for_a_while_and_leaves_one_connection_for_the_person(
    logged_in_client, item, pncp, monkeypatch
):
    monkeypatch.setattr(screening_background, "ROUND_SECONDS", 30.0)
    for pk in range(7241, 7246):
        _public(pk)
    _serve(monkeypatch, list(range(7241, 7246)))
    key = _key(logged_in_client, item, list(range(7241, 7246)))

    body = _step(logged_in_client, item, key).json()

    assert body["consulted"] == 5
    assert body["done"] is True
    assert pncp.peak == 1


def test_a_price_that_failed_waits_for_the_others(logged_in_client, item, pncp, monkeypatch):
    for pk in (7246, 7247, 7248):
        _public(pk)
    _serve(monkeypatch, [7246, 7247, 7248])
    pncp.answers[7246] = "fail"
    key = _key(logged_in_client, item, [7246, 7247, 7248])

    for _ in range(4):
        _step(logged_in_client, item, key)

    assert [pk for pk, _ in pncp.calls] == [7246, 7247, 7248, 7246]


def test_stepping_asks_pncp_and_records_nothing_the_screen_records(
    logged_in_client, item, pncp, monkeypatch
):
    _public(7431)
    _public(7432)
    _serve(monkeypatch, [7431, 7432])
    key = _key(logged_in_client, item, [7431, 7432])
    presentations = ScreeningPresentation.objects.count()
    queries = ScreeningQuery.objects.count()
    surveys_started = PriceSurvey.objects.filter(started_at__isnull=False).count()

    _step(logged_in_client, item, key)
    _step(logged_in_client, item, key)

    assert len(pncp.calls) == 2
    assert ScreeningPresentation.objects.count() == presentations
    assert ScreeningQuery.objects.count() == queries
    assert PriceSurvey.objects.filter(started_at__isnull=False).count() == surveys_started


def test_the_rounds_go_on_until_there_is_nothing_left_to_ask(
    logged_in_client, item, pncp, monkeypatch
):
    for pk in range(7251, 7254):
        _public(pk)
    _serve(monkeypatch, list(range(7251, 7254)))
    key = _key(logged_in_client, item, list(range(7251, 7254)))

    for _ in range(3):
        body = _step(logged_in_client, item, key).json()

    assert body["consulted"] == 3
    assert body["done"] is True
    assert body["failed"] == 0
    assert sorted(pncp.asked()) == [7251, 7252, 7253]


def test_an_answer_without_a_valid_price_is_consulted_and_never_asked_again(
    logged_in_client, item, pncp, monkeypatch
):
    _public(7261)
    _public(7262)
    _serve(monkeypatch, [7261, 7262])
    pncp.answers[7261] = "no-price"
    key = _key(logged_in_client, item, [7261, 7262])

    _step(logged_in_client, item, key)
    body = _step(logged_in_client, item, key).json()

    assert body["consulted"] == 2
    assert body["done"] is True
    assert pncp.asked().count(7261) == 1


def test_a_price_answered_without_a_valid_value_is_left_out_of_the_next_opening(
    logged_in_client, item, pncp, monkeypatch
):
    _public(7401)
    _public(7402)
    _serve(monkeypatch, [7401, 7402])
    pncp.answers[7401] = "no-price"
    key = _key(logged_in_client, item, [7401, 7402])
    _step(logged_in_client, item, key)
    assert _step(logged_in_client, item, key).json()["done"] is True
    calls_before = len(pncp.calls)

    again = _open(logged_in_client, item, [7401, 7402]).json()
    next_key = again["key"]
    step = _step(logged_in_client, item, next_key).json()

    assert again["total"] == 0
    assert again["done"] is True
    assert step["done"] is True
    assert len(pncp.calls) == calls_before


def test_a_failed_answer_is_tried_once_more_and_then_left_out(
    logged_in_client, item, pncp, monkeypatch
):
    _public(7271)
    _serve(monkeypatch, [7271])
    pncp.answers[7271] = "fail"
    key = _key(logged_in_client, item, [7271])

    first = _step(logged_in_client, item, key).json()
    second = _step(logged_in_client, item, key).json()
    third = _step(logged_in_client, item, key).json()

    assert BACKGROUND_FETCH_ATTEMPTS == 2
    assert pncp.asked() == [7271, 7271]
    assert first["failed"] == 0 and first["done"] is False
    assert second["failed"] == 1 and second["done"] is True
    assert third["failed"] == 1
    assert third["consulted"] == 0


def test_retry_asks_again_even_when_the_five_minute_failure_cache_says_no(
    logged_in_client, item, pncp, monkeypatch
):
    _public(7281)
    _serve(monkeypatch, [7281])
    pncp.answers[7281] = "fail"
    key = _key(logged_in_client, item, [7281])
    _step(logged_in_client, item, key)
    _step(logged_in_client, item, key)
    cache.set("pncp_fetch_failed_7281", True, timeout=300)
    pncp.answers[7281] = "price"
    asked_before = len(pncp.asked())

    body = logged_in_client.post(_url(item), {"action": "retry", "key": key}).json()
    _step(logged_in_client, item, key)

    assert body["failed"] == 0
    assert len(pncp.asked()) == asked_before + 1
    assert PublicItem.objects.get(pk=7281).awarded_unit_price == Decimal("26.5")


def test_the_background_ignores_the_failure_cache_that_the_page_load_respects(
    logged_in_client, item, pncp, monkeypatch
):
    _public(7291)
    _serve(monkeypatch, [7291])
    cache.set("pncp_fetch_failed_7291", True, timeout=300)
    key = _key(logged_in_client, item, [7291])

    body = _step(logged_in_client, item, key).json()

    assert pncp.asked() == [7291]
    assert body["consulted"] == 1


def test_the_count_never_goes_back(logged_in_client, item, pncp, monkeypatch):
    for pk in range(7301, 7305):
        _public(pk)
    _serve(monkeypatch, list(range(7301, 7305)))
    pncp.answers[7302] = "fail"
    key = _key(logged_in_client, item, list(range(7301, 7305)))

    seen = [_step(logged_in_client, item, key).json()["consulted"] for _ in range(5)]

    assert seen == sorted(seen)
    assert seen[-1] == 3


def test_prices_of_the_page_that_arrive_are_counted_and_others_are_not(
    logged_in_client, item, pncp, monkeypatch
):
    _public(7311)
    _public(7312)
    _public(7313)
    _serve(monkeypatch, [7311, 7312, 7313])
    pncp.answers[7313] = "fail"
    key = _key(logged_in_client, item, [7311, 7312])

    for _ in range(4):
        body = _step(logged_in_client, item, key).json()

    assert body["arrivedOnPage"] == 2
    assert body["consulted"] == 2


def test_a_later_opening_of_the_same_address_does_not_take_over_an_earlier_one(
    logged_in_client, item, pncp, monkeypatch
):
    for pk in range(7411, 7415):
        _public(pk)
    _serve(monkeypatch, list(range(7411, 7415)))
    first_key = _key(logged_in_client, item, list(range(7411, 7415)))
    _step(logged_in_client, item, first_key)

    second_key = _key(logged_in_client, item, list(range(7411, 7415)))
    body = _step(logged_in_client, item, first_key).json()

    assert body["consulted"] == 2
    assert second_key != first_key


def test_a_key_opens_a_session_only_for_the_person_who_opened_it(
    logged_in_client, item, pncp, monkeypatch, django_user_model
):
    _public(7421)
    _serve(monkeypatch, [7421])
    key = _key(logged_in_client, item, [7421])
    other = Client()
    other.force_login(django_user_model.objects.create_user("outra", password="x" * 14))

    response = _step(other, item, key)

    assert response.status_code == 409
    assert pncp.calls == []


def test_a_key_that_is_not_a_session_key_is_refused(logged_in_client, item, pncp):
    response = _step(logged_in_client, item, "../../outra-chave")

    assert response.status_code == 400
    assert pncp.calls == []


def test_an_expired_session_says_so_and_does_not_restart_the_count(logged_in_client, item, pncp):
    response = _step(logged_in_client, item, "0" * 32)

    assert response.status_code == 409
    assert response.json() == {"expired": True}
    assert pncp.calls == []


@pytest.mark.enforce_login
def test_only_a_signed_in_person_can_ask_in_rounds(anonymous_client, item):
    response = anonymous_client.post(_url(item), {"action": "step"})

    assert response.status_code == 302


# What is not logged


def test_expected_price_and_range_are_not_logged(logged_in_client, item, pncp, monkeypatch, caplog):
    _public(7321)
    _serve(monkeypatch, [7321])
    caplog.set_level(logging.DEBUG)

    key = _key(logged_in_client, item, [7321])
    logged_in_client.get(
        f"{_url(item)}?expected_price=12%2C34&price_min=77%2C77&price_max=88%2C88&awarded_only=1"
    )
    _step(logged_in_client, item, key)

    assert "12,34" not in caplog.text
    assert "77,77" not in caplog.text
    assert "88,88" not in caplog.text


# The screen


def test_the_screen_has_the_strip_hidden_and_keeps_its_notice_for_those_without_javascript(
    logged_in_client, item, pncp, monkeypatch
):
    _public(7331)
    _serve(monkeypatch, [7331])
    pncp.answers[7331] = "fail"

    html = logged_in_client.get(reverse("pricing:screening", args=[item.id])).content.decode()

    strip_tag = html.split('<section class="pncp-strip"', 1)[1].split(">", 1)[0]
    assert "hidden" in strip_tag
    assert f'data-start-url="{_url(item)}"' in html
    assert 'name="csrfmiddlewaretoken"' in html.split('<section class="pncp-strip"', 1)[1]
    assert "no-js-only" in html


def test_filtered_search_counts_newly_arrived_prices_that_match_the_filter_on_the_page(
    logged_in_client, item, pncp, monkeypatch
):
    _public(7341, awarded="15.00", pending=False)
    _public(7342)
    _public(7343)
    _serve(monkeypatch, [7341, 7342, 7343])
    pncp.answers[7343] = "no-price"

    # Under awarded_only, pending items 7342 and 7343 were excluded from the screen initially.
    opened = logged_in_client.get(f"{_url(item)}?awarded_only=1&shown=7341").json()
    assert opened["total"] == 2
    assert opened["arrivedOnPage"] == 0

    for _ in range(2):
        body = logged_in_client.post(
            f"{_url(item)}?awarded_only=1", {"action": "step", "key": opened["key"]}
        ).json()

    assert body["consulted"] == 2
    assert body["arrivedOnPage"] == 1


def test_blank_query_has_nothing_to_consult(logged_in_client, pncp, monkeypatch):
    proc = Procurement.objects.create(title="Processo vazio")
    blank_item = RequestedItem.objects.create(
        procurement=proc,
        short_description="",
        description="   ",
        quantity=Decimal("1"),
        unit="CAT:UN",
    )
    called = []
    monkeypatch.setattr(views, "search_function", lambda **kwargs: called.append(kwargs) or [])

    body = _open(logged_in_client, blank_item).json()

    assert body["total"] == 0
    assert body["done"] is True
    assert called == []


def test_an_answer_without_a_value_arrives_with_its_estimate_under_a_unit_filter(
    logged_in_client, item, pncp, monkeypatch
):
    """The screen shows such a price with the estimate, so the strip has to offer it."""
    _public(7351)
    _public(7352)
    _serve(monkeypatch, [7351, 7352])
    pncp.answers.update({7351: "no-price", 7352: "no-price"})
    opened = logged_in_client.get(f"{_url(item)}?unit=item").json()

    for _ in range(2):
        body = logged_in_client.post(
            f"{_url(item)}?unit=item", {"action": "step", "key": opened["key"]}
        ).json()

    assert body["done"] is True
    assert body["arrivedOnPage"] == 2
