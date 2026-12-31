import datetime
import logging
from decimal import Decimal
from urllib.parse import parse_qs, urlsplit

import pytest
from django.test import Client
from django.urls import reverse

from ingestion.models import PublicItem
from pricing import views
from pricing.models import ScreeningPresentation
from procurement.models import Procurement, RequestedItem
from semantic_index.search import ScoredPublicItem

pytestmark = pytest.mark.django_db

ITEM_QUERY = "Papel sulfite A4 branco, resma com 500 folhas"
RESUMED_NOTICE = "Continuando a sua última busca neste item."


def _make_item() -> RequestedItem:
    proc = Procurement.objects.create(title="Processo sintético de retomada")
    return RequestedItem.objects.create(
        procurement=proc,
        short_description="Papel sulfite",
        description="A4 branco, resma com 500 folhas",
        quantity=Decimal("10"),
        unit="CAT:PCT",
    )


def _make_public_item(pk: int) -> PublicItem:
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
        awarded_unit_price=Decimal("26.50"),
        has_result=True,
        secret_budget=False,
        published_on=datetime.date(2026, 11, 1),
        agency_name=f"Órgão {pk}",
        agency_cnpj="00000000000007",
        state="PA",
        modality=6,
        item_kind="product",
    )


def _serve(monkeypatch, calls: list[dict]) -> None:
    """Serve two candidates and record every semantic search the screen asks for."""

    def fake_search(query, date_window, limit, place=None):
        calls.append({"query": query, "limit": limit, "place": place})
        return [
            ScoredPublicItem(item=PublicItem.objects.get(pk=pk), score=0.9) for pk in (7001, 7002)
        ]

    monkeypatch.setattr(views, "search_function", fake_search)


def _screen_url(item: RequestedItem) -> str:
    return reverse("pricing:screening", args=[item.id])


def _other_client(django_user_model) -> Client:
    client = Client()
    client.force_login(django_user_model.objects.create_user(username="other-user"))
    return client


def _record_presentation(item, user, **overrides) -> ScreeningPresentation:
    """A stored presentation with valid defaults, for values a screen could never have written."""
    fields = {
        "item": item,
        "recorded_item_id": item.id,
        "presented_to": user,
        "query_text": ITEM_QUERY,
        "is_item_text": True,
        "expected_price_given": False,
        "window_start": datetime.date(2026, 1, 1),
        "window_end": datetime.date(2026, 12, 31),
        "outcome": "found",
        "awarded_only": False,
        "place": "",
        "price_min": None,
        "price_max": None,
        "candidates": [],
    }
    fields.update(overrides)
    return ScreeningPresentation.objects.create(**fields)


def test_first_opening_is_not_redirected(logged_in_client, monkeypatch):
    item = _make_item()
    _make_public_item(7001)
    _make_public_item(7002)
    _serve(monkeypatch, [])

    response = logged_in_client.get(_screen_url(item))

    assert response.status_code == 200
    assert RESUMED_NOTICE not in response.content.decode()


def test_bare_opening_resumes_the_last_search_with_every_filter(logged_in_client, monkeypatch):
    item = _make_item()
    _make_public_item(7001)
    _make_public_item(7002)
    calls: list[dict] = []
    _serve(monkeypatch, calls)
    logged_in_client.get(
        _screen_url(item),
        {
            "query": "papel branco sulfite",
            "expected_price": "20",
            "awarded_only": "1",
            "price_min": "10",
            "price_max": "50",
            "place": "pa-oeste",
        },
    )
    rows_before = ScreeningPresentation.objects.filter(item=item).count()

    response = logged_in_client.get(_screen_url(item))

    assert response.status_code == 302
    location = response["Location"]
    assert urlsplit(location).path == _screen_url(item)
    assert parse_qs(urlsplit(location).query) == {
        "query": ["papel branco sulfite"],
        "expected_price": ["20"],
        "awarded_only": ["1"],
        "price_min": ["10"],
        "price_max": ["50"],
        "place": ["pa-oeste"],
        "resumed": ["1"],
    }
    # The redirect itself asks PNCP nothing and writes no presentation.
    assert ScreeningPresentation.objects.filter(item=item).count() == rows_before

    calls.clear()
    resumed = logged_in_client.get(location)

    assert resumed.status_code == 200
    body = resumed.content.decode()
    assert RESUMED_NOTICE in body
    assert "Começar do zero" in body
    assert 'value="papel branco sulfite"' in body
    assert 'value="20"' in body
    assert calls[0]["place"].key == "pa-oeste"
    assert calls[0]["limit"] == views.FILTER_SCAN_CAP


def test_a_resumed_page_without_a_page_number_is_the_first_page(logged_in_client, monkeypatch):
    item = _make_item()
    _make_public_item(7001)
    _make_public_item(7002)
    _serve(monkeypatch, [])
    logged_in_client.get(_screen_url(item), {"expected_price": "20"})

    location = logged_in_client.get(_screen_url(item))["Location"]

    assert "page=" not in location


def test_a_last_search_that_was_plain_is_not_resumed(logged_in_client, monkeypatch):
    item = _make_item()
    _make_public_item(7001)
    _make_public_item(7002)
    _serve(monkeypatch, [])
    logged_in_client.get(_screen_url(item))

    response = logged_in_client.get(_screen_url(item))

    assert response.status_code == 200
    assert RESUMED_NOTICE not in response.content.decode()


def test_fresh_search_starts_from_the_plain_search(logged_in_client, monkeypatch):
    item = _make_item()
    _make_public_item(7001)
    _make_public_item(7002)
    calls: list[dict] = []
    _serve(monkeypatch, calls)
    logged_in_client.get(_screen_url(item), {"query": "papel branco", "place": "pa-oeste"})
    calls.clear()

    response = logged_in_client.get(f"{_screen_url(item)}?fresh=1")

    assert response.status_code == 200
    body = response.content.decode()
    assert RESUMED_NOTICE not in body
    assert calls[0]["query"] == ITEM_QUERY
    assert calls[0]["place"] is None
    assert calls[0]["limit"] == views.MAX_SCREENING_CANDIDATES
    latest = ScreeningPresentation.objects.filter(item=item).order_by("-id").first()
    assert latest.is_item_text is True
    assert latest.place == ""


def test_another_users_presentations_do_not_resume(
    logged_in_client, django_user_model, monkeypatch
):
    item = _make_item()
    _make_public_item(7001)
    _make_public_item(7002)
    _serve(monkeypatch, [])
    logged_in_client.get(_screen_url(item), {"expected_price": "20"})

    response = _other_client(django_user_model).get(_screen_url(item))

    assert response.status_code == 200
    assert RESUMED_NOTICE not in response.content.decode()


def test_stored_values_no_longer_valid_are_dropped_not_an_error(
    logged_in_client, django_user_model, monkeypatch
):
    item = _make_item()
    _make_public_item(7001)
    _make_public_item(7002)
    _serve(monkeypatch, [])
    user = django_user_model.objects.get(username="field-user")
    _record_presentation(
        item,
        user,
        expected_price_given=True,
        expected_price="abc",
        place="nao-existe",
        price_min="x",
        price_max="y",
    )

    response = logged_in_client.get(_screen_url(item))

    assert response.status_code == 200
    assert RESUMED_NOTICE not in response.content.decode()


def test_a_still_valid_value_is_kept_when_another_is_dropped(
    logged_in_client, django_user_model, monkeypatch
):
    item = _make_item()
    _make_public_item(7001)
    _make_public_item(7002)
    _serve(monkeypatch, [])
    user = django_user_model.objects.get(username="field-user")
    _record_presentation(
        item,
        user,
        expected_price_given=True,
        expected_price="20",
        place="nao-existe",
        price_min="50",
        price_max="10",
    )

    response = logged_in_client.get(_screen_url(item))

    assert response.status_code == 302
    assert parse_qs(urlsplit(response["Location"]).query) == {
        "expected_price": ["20"],
        "resumed": ["1"],
    }


def test_confidential_values_do_not_reach_the_log(logged_in_client, monkeypatch, caplog):
    item = _make_item()
    _make_public_item(7001)
    _make_public_item(7002)
    _serve(monkeypatch, [])
    logged_in_client.get(
        _screen_url(item),
        {"expected_price": "123,45", "price_min": "7,77", "price_max": "888,88"},
    )

    with caplog.at_level(logging.DEBUG):
        location = logged_in_client.get(_screen_url(item))["Location"]
        logged_in_client.get(location)

    for secret in ("123,45", "123.45", "7,77", "888,88", "888.88"):
        assert secret not in caplog.text


def test_bare_opening_resumes_the_unit_and_the_quantity_range(logged_in_client, monkeypatch):
    item = _make_item()
    _make_public_item(7001)
    _make_public_item(7002)
    _serve(monkeypatch, [])
    logged_in_client.get(_screen_url(item), {"unit": "CAT:UN", "qty_min": "5", "qty_max": "20"})

    response = logged_in_client.get(_screen_url(item))

    assert response.status_code == 302
    assert parse_qs(urlsplit(response["Location"]).query) == {
        "unit": ["CAT:UN"],
        "qty_min": ["5"],
        "qty_max": ["20"],
        "resumed": ["1"],
    }


# ---- Part D: awarded-only and place go on to the next item of the same procurement


def _items_of_one_procurement(count: int) -> list[RequestedItem]:
    proc = Procurement.objects.create(title="Processo sintético de filtros mantidos")
    return [
        RequestedItem.objects.create(
            procurement=proc,
            short_description=f"Papel {n}",
            description=f"Papel A4 branco {n}",
            quantity=Decimal("10"),
            unit="CAT:PCT",
        )
        for n in range(count)
    ]


CARRIED_NOTICE = (
    "Filtros mantidos do item anterior: só homologados, Oeste do Pará (Santarém e Altamira)."
)


def test_a_first_opening_keeps_the_awarded_only_and_the_place_of_the_previous_item(
    logged_in_client, monkeypatch
):
    first, second = _items_of_one_procurement(2)
    _make_public_item(7001)
    _make_public_item(7002)
    calls: list[dict] = []
    _serve(monkeypatch, calls)
    logged_in_client.get(_screen_url(first), {"awarded_only": "1", "place": "pa-oeste"})

    response = logged_in_client.get(_screen_url(second))

    assert response.status_code == 302
    assert parse_qs(urlsplit(response["Location"]).query) == {
        "awarded_only": ["1"],
        "place": ["pa-oeste"],
        "carried": ["1"],
    }
    calls.clear()
    shown = logged_in_client.get(response["Location"])
    html = shown.content.decode()
    assert CARRIED_NOTICE in html
    assert f'href="{_screen_url(second)}?fresh=1"' in html
    assert "Tirar os filtros" in html
    assert calls[0]["place"].key == "pa-oeste"
    assert calls[0]["limit"] == views.FILTER_SCAN_CAP


def test_the_words_the_price_the_unit_and_the_quantity_never_carry(logged_in_client, monkeypatch):
    first, second = _items_of_one_procurement(2)
    _serve(monkeypatch, [])
    logged_in_client.get(
        _screen_url(first),
        {
            "query": "papel branco",
            "expected_price": "20",
            "price_min": "10",
            "price_max": "50",
            "unit": "CAT:UN",
            "qty_min": "5",
            "awarded_only": "1",
            "place": "pa",
        },
    )

    response = logged_in_client.get(_screen_url(second))

    assert parse_qs(urlsplit(response["Location"]).query) == {
        "awarded_only": ["1"],
        "place": ["pa"],
        "carried": ["1"],
    }


def test_nothing_on_at_the_previous_item_means_no_redirect(logged_in_client, monkeypatch):
    first, second = _items_of_one_procurement(2)
    _serve(monkeypatch, [])
    logged_in_client.get(_screen_url(first), {"expected_price": "20", "unit": "CAT:UN"})

    response = logged_in_client.get(_screen_url(second))

    assert response.status_code == 200
    assert "Filtros mantidos do item anterior" not in response.content.decode()


def test_another_procurement_does_not_carry(logged_in_client, monkeypatch):
    first = _make_item()
    other = _make_item()
    _serve(monkeypatch, [])
    logged_in_client.get(_screen_url(first), {"awarded_only": "1"})

    assert logged_in_client.get(_screen_url(other)).status_code == 200


def test_another_user_does_not_carry(logged_in_client, django_user_model, monkeypatch):
    first, second = _items_of_one_procurement(2)
    _serve(monkeypatch, [])
    logged_in_client.get(_screen_url(first), {"awarded_only": "1"})

    response = _other_client(django_user_model).get(_screen_url(second))

    assert response.status_code == 200


def test_the_items_own_presentation_decides_before_the_previous_item(logged_in_client, monkeypatch):
    first, second = _items_of_one_procurement(2)
    _serve(monkeypatch, [])
    logged_in_client.get(_screen_url(first), {"awarded_only": "1"})
    logged_in_client.get(_screen_url(second), {"fresh": "1"})

    assert logged_in_client.get(_screen_url(second)).status_code == 200


def test_a_fresh_search_is_recorded_plain_so_the_next_item_opens_plain(
    logged_in_client, monkeypatch
):
    first, second, third = _items_of_one_procurement(3)
    _serve(monkeypatch, [])
    logged_in_client.get(_screen_url(first), {"awarded_only": "1"})
    logged_in_client.get(logged_in_client.get(_screen_url(second))["Location"])
    logged_in_client.get(f"{_screen_url(second)}?fresh=1")

    assert logged_in_client.get(_screen_url(third)).status_code == 200


def test_the_record_keeps_the_carried_filters_and_nothing_secret_reaches_the_log(
    logged_in_client, monkeypatch, caplog
):
    first, second = _items_of_one_procurement(2)
    _serve(monkeypatch, [])
    logged_in_client.get(
        _screen_url(first),
        {"awarded_only": "1", "place": "pa-oeste", "price_min": "123,45"},
    )

    with caplog.at_level(logging.DEBUG):
        location = logged_in_client.get(_screen_url(second))["Location"]
        logged_in_client.get(location)

    row = ScreeningPresentation.objects.filter(item=second).order_by("-id").first()
    assert (row.awarded_only, row.place, row.price_min) == (True, "pa-oeste", None)
    for secret in ("123,45", "123.45"):
        assert secret not in caplog.text


def test_a_whole_state_is_named_by_the_state_in_the_notice(logged_in_client, monkeypatch):
    first, second = _items_of_one_procurement(2)
    _serve(monkeypatch, [])
    logged_in_client.get(_screen_url(first), {"awarded_only": "1", "place": "pa"})

    location = logged_in_client.get(_screen_url(second))["Location"]
    html = logged_in_client.get(location).content.decode()

    assert "Filtros mantidos do item anterior: só homologados, Pará." in html
