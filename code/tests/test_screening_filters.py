"""Place and price range filters of the screening, from the manifest of places to the record."""

import datetime
import re
from collections import Counter
from dataclasses import replace
from decimal import Decimal
from importlib import import_module
from types import SimpleNamespace
from unittest.mock import MagicMock
from urllib.parse import parse_qs, urlparse

import pytest
from django.core.cache import cache
from django.db import connection
from django.urls import reverse
from django.utils import timezone

from ingestion.builder import build_public_items
from ingestion.models import PublicItem, PurchaseMunicipality, RawRecord
from ingestion.places import (
    COUNTRY_REGIONS,
    HOME_REGIONS,
    HOME_STATE,
    PLACE_GROUPS,
    PLACES,
    STATE_NAMES,
)
from pricing import views
from pricing.models import ScreeningPresentation
from pricing.screening_filters import SAME_AS_ITEM
from procurement.forms import get_unit_choices
from procurement.models import RequestedItem
from semantic_index.search import ScoredPublicItem, StructuredFilter, semantic_search
from tests.test_out_of_list_accepted import _assert_unique_ids_and_safe_html, _make_item
from tests.test_screening_pagination_and_filter import (
    _extract_pagination_links,
    _make_candidates,
    _make_pending_public_item,
    _stub_corpus,
)

pytestmark = pytest.mark.django_db

PRAINHA = 1506005
BELEM = 1501402
WINDOW = (datetime.date(2026, 1, 1), datetime.date(2026, 12, 30))


# ---- The manifest


def test_every_state_is_in_one_region_and_offered_once():
    assert len(STATE_NAMES) == 27
    assert Counter(s for states in COUNTRY_REGIONS.values() for s in states) == Counter(
        STATE_NAMES.keys()
    )
    single = [
        p.states[0] for p in PLACES.values() if len(p.states) == 1 and not p.municipality_codes
    ]
    assert sorted(single) == sorted(STATE_NAMES)


def test_the_regions_of_the_state_split_its_144_municipalities():
    codes = [code for region in HOME_REGIONS.values() for code in region]

    assert len(codes) == len(set(codes)) == 144
    assert {str(code)[:2] for code in codes} == {"15"}  # the IBGE code of Pará
    assert HOME_REGIONS["Santarém"][PRAINHA] == "Prainha"


def test_the_west_joins_two_regions():
    west = PLACES["pa-oeste"].municipality_codes

    assert west == frozenset(HOME_REGIONS["Santarém"]) | frozenset(HOME_REGIONS["Altamira"])
    assert BELEM not in west


def test_the_keys_are_unique_and_plain():
    keys = [place.key for _, places in PLACE_GROUPS for place in places]

    assert len(keys) == len(set(keys)) == len(PLACES)
    assert all(re.fullmatch(r"[a-z-]+", key) for key in keys)


# ---- The municipality of each purchase


def _publication(sequence: int, *, state=HOME_STATE, code: str | None = str(PRAINHA)) -> dict:
    return {
        "orgaoEntidade": {"cnpj": "11111111000111", "razaoSocial": "Prefeitura Fictícia"},
        "anoCompra": 2026,
        "sequencialCompra": sequence,
        "dataPublicacaoPncp": "2026-11-01T08:30:00",
        "modalidadeId": 6,
        "unidadeOrgao": {"ufSigla": state, "codigoIbge": code, "municipioNome": "Fictício"},
    }


def _collect(*publications: dict, minutes: int = 0) -> None:
    """Raw records of a listing page and of the items of each purchase in it."""
    at = timezone.now() + datetime.timedelta(minutes=minutes)
    RawRecord.objects.create(
        endpoint="/api/consulta/v1/contratacoes/publicacao",
        fetched_at=at,
        payload={"data": list(publications)},
        status_code=200,
    )
    for publication in publications:
        RawRecord.objects.create(
            endpoint=(
                "/api/pncp/v1/orgaos/11111111000111/compras/2026/"
                f"{publication['sequencialCompra']}/itens"
            ),
            fetched_at=at,
            payload=[
                {"numeroItem": 1, "descricao": "Item fictício", "unidadeMedida": "UN",
                 "quantidade": 1, "valorUnitarioEstimado": 10}
            ],
            status_code=200,
        )  # fmt: skip


def _stored() -> dict[int, int]:
    return dict(PurchaseMunicipality.objects.values_list("purchase_sequence", "municipality_code"))


def test_building_the_items_keeps_the_municipality_of_the_state_only():
    _collect(_publication(1), _publication(2, state="AM", code="1302603"), _publication(3, code=""))

    build_public_items(failed_purchases_file=None)

    assert PublicItem.objects.count() == 3
    assert _stored() == {1: PRAINHA}


@pytest.mark.parametrize("code", ["²", "150600512345678", "15060", "abc", None])
def test_a_strange_code_does_not_stop_the_build(code):
    """Only seven plain digits are a municipality; a listing page is one record for many buyers."""
    _collect(_publication(1, code=code), _publication(2, state="SP", code="²"))

    build_public_items(failed_purchases_file=None)

    assert PublicItem.objects.count() == 2
    assert _stored() == {}


def test_a_purchase_that_leaves_the_state_leaves_the_table():
    _collect(_publication(1))
    build_public_items(failed_purchases_file=None)
    _collect(_publication(1, state="AM", code="1302603"), minutes=5)

    build_public_items(failed_purchases_file=None)

    assert _stored() == {}


def test_a_newer_record_corrects_the_municipality():
    _collect(_publication(1, code=str(BELEM)))
    build_public_items(failed_purchases_file=None)
    _collect(_publication(1), minutes=5)

    build_public_items(failed_purchases_file=None)

    assert _stored() == {1: PRAINHA}


def test_the_migration_fills_the_purchases_already_collected():
    _collect(_publication(1, code=str(BELEM)), _publication(2, state="AM", code="1302603"))
    _collect(_publication(1), _publication(3, code=""), minutes=5)
    RawRecord.objects.create(
        endpoint="/api/consulta/v1/orgaos/22222222000122/compras/2026/9",
        fetched_at=timezone.now(),
        payload={"unidadeOrgao": {"ufSigla": "PA", "codigoIbge": str(BELEM)}},
        status_code=200,
    )
    strange = [
        {**_publication(20), **change}
        for change in (
            {"anoCompra": ""}, {"anoCompra": 2026.5}, {"sequencialCompra": "1a"},
            {"sequencialCompra": -1}, {"sequencialCompra": 99999999999},
            {"orgaoEntidade": {"cnpj": "11.111.111/0001-11"}}, {"orgaoEntidade": None},
            {"unidadeOrgao": {"ufSigla": "PA", "codigoIbge": "150600512345678"}},
        )
    ]  # fmt: skip
    RawRecord.objects.create(
        endpoint="/api/consulta/v1/orgaos/11111111000111/compras/2026/99999999999",
        fetched_at=timezone.now(),
        payload=_publication(1),
        status_code=200,
    )
    for payload in ({"status": 404}, {"data": None}, {"data": {}}, [1], {"data": strange}):
        RawRecord.objects.create(
            endpoint="/api/consulta/v1/contratacoes/publicacao",
            fetched_at=timezone.now(),
            payload=payload,
            status_code=404,
        )

    _fill_from_collected_records()

    assert _stored() == {1: PRAINHA, 9: BELEM}


def test_the_migration_joins_the_same_purchase_written_in_two_ways():
    _collect({**_publication(1, code=str(BELEM)), "sequencialCompra": "01"})
    _collect(_publication(1), minutes=5)

    _fill_from_collected_records()

    assert _stored() == {1: PRAINHA}


def _fill_from_collected_records() -> None:
    migration = import_module("ingestion.migrations.0007_purchase_municipality")
    with connection.cursor() as cursor:
        cursor.execute(migration.FILL_FROM_COLLECTED_RECORDS)


# ---- The search


def _search(**structured) -> tuple[list, MagicMock]:
    client = MagicMock()
    client.collection_exists.return_value = True
    client.query_points.return_value = SimpleNamespace(points=[])
    model = MagicMock(revision="r")
    model.name = "modelo/ficticio"
    model.embed_queries.return_value = [[0.1, 0.2]]
    found = semantic_search(
        model=model,
        query="arroz",
        structured_filter=StructuredFilter(date_window=WINDOW, **structured),
        client=client,
    )
    return found, client


def _conditions(client: MagicMock) -> list:
    return client.query_points.call_args.kwargs["query_filter"].must


def test_several_states_become_one_condition():
    _found, client = _search(state=("PA", "AM"))

    (_window, state) = _conditions(client)
    assert (state.key, state.match.any) == ("state", ["PA", "AM"])


def test_a_region_of_the_state_limits_the_search_to_its_items():
    _collect(_publication(1), _publication(2, code=str(BELEM)))
    build_public_items(failed_purchases_file=None)
    inside = PublicItem.objects.get(purchase_sequence=1)

    _found, client = _search(state=("PA",), municipality_codes=frozenset({PRAINHA}))

    assert _conditions(client)[-1].has_id == [inside.pk]


def test_items_outside_the_window_are_not_sent_to_the_index():
    _collect(_publication(1))
    build_public_items(failed_purchases_file=None)
    PublicItem.objects.update(published_on=datetime.date(2024, 1, 1))

    found, client = _search(state=("PA",), municipality_codes=frozenset({PRAINHA}))

    assert found == []
    client.query_points.assert_not_called()


# ---- The screen


@pytest.fixture
def item():
    return _make_item()


@pytest.fixture
def searches(monkeypatch):
    """Every call to the search, and the pool that it answers from."""
    calls: list[dict] = []
    pool: list = []

    def fake_search(**call):
        calls.append(call)
        return pool[: call["limit"]]

    monkeypatch.setattr(views, "search_function", fake_search)
    _stub_corpus(monkeypatch)
    calls_and_pool = SimpleNamespace(calls=calls, pool=pool)
    return calls_and_pool


def _priced(item, *prices: str | None, start_id: int = 81000) -> list:
    return [
        _make_candidates(
            1,
            start_id=start_id + n,
            awarded=Decimal(price) if price else None,
            estimated=None,
            item_id=item.id,
        )[0]
        for n, price in enumerate(prices)
    ]


def _page(client, item, **params):
    return client.get(reverse("pricing:screening", args=[item.id]), params)


def _shown(response) -> list[int]:
    return sorted(candidate.id for candidate in response.context["candidates"])


def test_without_filters_the_search_is_the_one_that_was_evaluated(client, item, searches):
    _page(client, item)
    _page(client, item, unit="", qty_min="", qty_max="", place="")  # blank values are no filter

    first, again = searches.calls
    assert set(first) == {"query", "date_window", "limit"}
    assert first["limit"] == views.MAX_SCREENING_CANDIDATES
    assert again == first


@pytest.mark.parametrize(
    ("key", "states", "divided"),
    [("pa", ("PA",), False), ("regiao-norte", COUNTRY_REGIONS["Norte"], False),
     ("pa-oeste", ("PA",), True)],
)  # fmt: skip
def test_the_place_goes_to_the_search_and_stays_on_the_page(
    client, item, searches, key, states, divided
):
    searches.pool.extend(_make_candidates(45, item_id=item.id))

    response = _page(client, item, place=key)

    place = searches.calls[-1]["place"]
    assert place.states == states
    assert bool(place.municipality_codes) is divided
    html = response.content.decode()
    assert re.search(rf'<option value="{key}" selected>', html)
    assert place.label in html
    for label, link in _extract_pagination_links(html).items():
        assert parse_qs(urlparse(link).query)["place"] == [key], label


@pytest.mark.parametrize("raw", ["", "narnia", "PA-OESTE<script>", "sp,pa"])
def test_an_unknown_place_is_no_filter(client, item, searches, raw):
    response = _page(client, item, place=raw)

    assert "place" not in searches.calls[-1]
    assert "<script>" not in response.content.decode().split("<main", 1)[-1].split("js/")[0]


def test_the_range_keeps_both_ends_and_drops_what_has_no_price(client, item, searches):
    searches.pool.extend(_priced(item, "4.99", "5.00", "7.50", "8.00", "8.01", None))

    response = _page(client, item, price_min="5", price_max="8,00")

    assert _shown(response) == [81001, 81002, 81003]


@pytest.mark.parametrize(
    ("limits", "expected"),
    [
        ({"price_min": "7,50"}, [81001, 81002]),
        ({"price_max": "7,50"}, [81000, 81001]),
        ({"price_min": "0", "price_max": "7,50"}, [81000, 81001]),
        ({"price_max": "0"}, []),
        ({"price_min": "0,00001"}, [81000, 81001, 81002]),
        ({"price_max": "1.000.000.000,00"}, [81000, 81001, 81002]),
    ],
)
def test_one_end_alone_is_enough(client, item, searches, limits, expected):
    searches.pool.extend(_priced(item, "5.00", "7.50", "8.00"))

    assert _shown(_page(client, item, **limits)) == expected


def test_the_range_looks_beyond_the_first_page_and_keeps_its_pages_apart(client, item, searches):
    searches.pool.extend(_priced(item, *(["3.00"] * 30 + ["6.00"] * 25)))

    first = _page(client, item, price_min="5", price_max="7")
    second = _page(client, item, price_min="5", price_max="7", page="2")

    assert searches.calls[0]["limit"] == views.FILTER_SCAN_CAP
    assert len(_shown(first)) == 20
    assert len(_shown(second)) == 5
    assert not set(_shown(first)) & set(_shown(second))
    link = _extract_pagination_links(first.content.decode())["Mais preços deste item"]
    query = parse_qs(urlparse(link).query)
    assert (query["price_min"], query["price_max"]) == (["5"], ["7"])


@pytest.mark.parametrize(
    ("limits", "notice"),
    [
        ({"price_min": "8", "price_max": "5"}, "o menor preço é maior que o maior"),
        ({"price_min": "abc"}, "use vírgula para os centavos"),
        ({"price_max": "1.5"}, "use vírgula para os centavos"),
        ({"price_min": ","}, "use vírgula para os centavos"),
        ({"price_min": "-3"}, "use vírgula para os centavos"),
        ({"price_min": "10", "price_max": "0"}, "o menor preço é maior que o maior"),
        ({"price_max": "9" * 40}, "o valor é grande demais"),
    ],
)
def test_a_range_that_makes_no_sense_is_ignored_and_the_page_says_so(
    client, item, searches, limits, notice
):
    searches.pool.extend(_priced(item, "5.00", "9.00"))

    response = _page(client, item, **limits)

    assert _shown(response) == [81000, 81001]
    html = response.content.decode()
    assert "Faixa de preço ignorada" in html
    assert notice in html


def test_from_zero_is_a_limit_and_leaves_out_what_has_no_price(client, item, searches):
    searches.pool.extend(_priced(item, "5.00", None))

    response = _page(client, item, price_min="0")

    assert _shown(response) == [81000]
    assert 'name="price_min" value="0"' in response.content.decode()


@pytest.mark.parametrize("limits", [{"price_max": "10"}, {"price_max": "30"}])
def test_a_price_still_unknown_never_decides_the_range(client, item, searches, monkeypatch, limits):
    """The estimate of a purchase that has a result is not its price; PNCP has to answer first."""
    cache.clear()
    searches.pool.extend(
        ScoredPublicItem(item=_make_pending_public_item(82000 + n), score=0.9) for n in range(3)
    )

    def fail(public_item, timeout=2.0, fetch_fn=None):
        raise RuntimeError("PNCP unavailable")

    monkeypatch.setattr(views, "fetch_item_results_network", fail)

    response = _page(client, item, **limits)

    assert _shown(response) == []  # the estimate is 28: inside one range and outside the other
    html = response.content.decode()
    assert "Falta consultar no PNCP o resultado de 3 candidatos." in html
    # Nothing is known about them, so the page does not say that the range has no price.
    assert "Nenhum dos preços já consultados atende ao filtro." in html
    assert "Aumente a faixa" not in html
    assert "aparecem com o preço estimado" not in html


def test_the_filters_work_together(client, item, searches):
    searches.pool.extend(_priced(item, "4.00", "6.00"))
    searches.pool.extend(
        _make_candidates(1, start_id=81500, awarded=None, estimated=Decimal("6"), item_id=item.id)
    )

    response = _page(client, item, awarded_only="1", price_min="5", place="pa")

    assert _shown(response) == [81001]
    assert searches.calls[-1]["place"].key == "pa"


@pytest.mark.parametrize(
    ("params", "message"),
    [
        ({"price_min": "50"}, "Nenhum preço na faixa pedida entre os candidatos mais parecidos."),
        ({"place": "pa-oeste"}, "Nenhum preço candidato encontrado para este item"),
        (
            {"price_min": "50", "awarded_only": "1"},
            "Nenhum preço homologado na faixa pedida entre os candidatos mais parecidos.",
        ),
    ],
)
def test_an_empty_list_says_which_filter_emptied_it(client, item, searches, params, message):
    if "place" not in params:
        searches.pool.extend(_priced(item, "5.00"))

    assert message in _page(client, item, **params).content.decode()


def test_the_line_above_the_list_names_the_place(client, item, searches):
    searches.pool.extend(_priced(item, "5.00", "6.00"))

    html = _page(client, item, place="pa-oeste", price_max="9").content.decode()

    assert "Os 2 preços mais parecidos, na faixa pedida, em compras publicadas no PNCP" in html
    assert "Localidade: Oeste do Pará (Santarém e Altamira)." in html


def test_the_filters_survive_going_back_to_the_text_of_the_item(client, item, searches):
    html = _page(
        client, item, query="outra coisa", place="pa", price_min="5", price_max="8"
    ).content.decode()

    link = re.search(r'query-reset-link">\s*<a href="([^"]+)"', html).group(1)
    assert parse_qs(urlparse(link.replace("&amp;", "&")).query) == {
        "place": ["pa"], "price_min": ["5"], "price_max": ["8"],
    }  # fmt: skip
    _assert_unique_ids_and_safe_html(html)


def test_the_record_of_the_list_says_which_filters_were_on(
    client, django_user_model, item, searches
):
    client.force_login(django_user_model.objects.create_user("servidora-faixa", password="x"))
    searches.pool.extend(_priced(item, "5.00"))

    _page(client, item)
    _page(client, item, place="pa-oeste", price_min="1", price_max="9,50")
    _page(client, item, place="pa-oeste", price_min="1", price_max="9,50")

    assert list(
        ScreeningPresentation.objects.order_by("id").values_list("place", "price_min", "price_max")
    ) == [("", None, None), ("pa-oeste", "1", "9.5")]


# ---- Unit and quantity


def _pool_of(item, *specs, start_id: int = 82000) -> list:
    """One priced candidate per (unit, quantity) pair, numbered from start_id in order."""
    return [
        replace(
            _make_candidates(1, start_id=start_id + n, awarded=Decimal("5.00"), estimated=None,
                             item_id=item.id)[0],
            unit=unit,
            quantity=None if quantity is None else Decimal(quantity),
        )
        for n, (unit, quantity) in enumerate(specs)
    ]  # fmt: skip


def test_the_unit_options_are_any_then_the_item_then_the_form_units(client, item, searches):
    html = _page(client, item).content.decode()

    select = re.search(r'<select id="unit"[^>]*>(.*?)</select>', html, re.S).group(1)
    assert re.findall(r'<option value="([^"]*)"', select) == [
        "",
        SAME_AS_ITEM,
        *(key for key, _ in get_unit_choices()),
    ]
    assert "Qualquer unidade" in select
    assert "Igual à do item (Pacote)" in select


def test_the_item_unit_keeps_every_spelling_of_the_same_canonical_unit(client, item, searches):
    searches.pool.extend(
        _pool_of(item, ("pacote", "10"), ("PACOTE", "10"), ("pac", "10"), ("UN", "10"))
    )

    response = _page(client, item, unit=SAME_AS_ITEM)

    assert _shown(response) == [82000, 82001, 82002]
    assert re.search(r'<option value="item" selected>', response.content.decode())


def test_the_item_unit_follows_the_item_when_its_unit_changes(client, item, searches):
    searches.pool.extend(_pool_of(item, ("pacote", "10"), ("UN", "10")))
    assert _shown(_page(client, item, unit=SAME_AS_ITEM)) == [82000]

    RequestedItem.objects.filter(pk=item.pk).update(unit="CAT:UN")
    response = _page(client, item, unit=SAME_AS_ITEM)

    assert _shown(response) == [82001]
    assert re.search(r'<option value="item" selected>', response.content.decode())


def test_a_unit_key_keeps_the_candidates_of_that_unit(client, item, searches):
    searches.pool.extend(_pool_of(item, ("pacote", "10"), ("UN", "10"), ("unid", "10")))

    response = _page(client, item, unit="CAT:UN")

    assert _shown(response) == [82001, 82002]
    assert re.search(r'<option value="CAT:UN" selected>', response.content.decode())


@pytest.mark.parametrize("raw", ["nao-existe", "CAT:PCT<script>", "item,CAT:UN"])
def test_an_unknown_unit_is_no_filter(client, item, searches, raw):
    searches.pool.extend(_pool_of(item, ("pacote", "10"), ("UN", "10")))

    response = _page(client, item, unit=raw)

    assert _shown(response) == [82000, 82001]
    assert "<script>" not in response.content.decode().split("<main", 1)[-1].split("js/")[0]


def test_the_quantity_range_keeps_both_ends_and_drops_a_missing_quantity(client, item, searches):
    searches.pool.extend(
        _pool_of(
            item,
            ("pacote", "4.99"),
            ("pacote", "5"),
            ("pacote", "20"),
            ("pacote", "20.01"),
            ("pacote", None),
        )
    )

    assert _shown(_page(client, item, qty_min="5", qty_max="20")) == [82001, 82002]


@pytest.mark.parametrize(
    ("params", "shown"),
    [({"qty_min": "5"}, [82001, 82002, 82003]), ({"qty_max": "5"}, [82000, 82001])],
)
def test_one_end_of_the_quantity_range_alone_is_enough(client, item, searches, params, shown):
    searches.pool.extend(
        _pool_of(
            item,
            ("pacote", "4.99"),
            ("pacote", "5"),
            ("pacote", "20"),
            ("pacote", "20.01"),
            ("pacote", None),
        )
    )

    assert _shown(_page(client, item, **params)) == shown


@pytest.mark.parametrize(
    "params",
    [{"qty_min": "10", "qty_max": "5"}, {"qty_min": "0"}, {"qty_max": "-3"}, {"qty_min": "abc"}],
)
def test_a_quantity_range_that_makes_no_sense_is_ignored_and_the_page_says_so(
    client, item, searches, params
):
    searches.pool.extend(_pool_of(item, ("pacote", "4"), ("pacote", "12")))

    response = _page(client, item, **params)

    assert _shown(response) == [82000, 82001]
    assert "Faixa de quantidade ignorada:" in response.content.decode()


@pytest.mark.parametrize(
    ("params", "message"),
    [
        ({"unit": "CAT:UN"}, "Nenhum preço na unidade pedida entre os candidatos mais parecidos."),
        (
            {"qty_min": "50"},
            "Nenhum preço com quantidade na faixa pedida entre os candidatos mais parecidos.",
        ),
        (
            {"unit": "CAT:UN", "qty_min": "50"},
            "Nenhum preço na unidade e na faixa de quantidade pedidas",
        ),
    ],
)
def test_an_empty_list_names_the_unit_or_the_quantity_that_emptied_it(
    client, item, searches, params, message
):
    searches.pool.extend(_pool_of(item, ("pacote", "10")))

    assert message in _page(client, item, **params).content.decode()


def test_the_pages_and_the_reset_link_keep_the_unit_and_the_quantity(client, item, searches):
    searches.pool.extend(_pool_of(item, *[("UN", "10")] * 10, start_id=83000))
    searches.pool.extend(_make_candidates(45, item_id=item.id))  # pacote, quantity 10

    first = _page(client, item, unit="CAT:PCT", qty_min="5", query="outra coisa")
    links = _extract_pagination_links(first.content.decode())
    second = client.get(links["Mais preços deste item"])

    assert _shown(first) and len(_shown(first)) == 20
    assert not set(_shown(first)) & set(_shown(second))
    assert len(_shown(second)) == 20
    for label, link in links.items():
        query = parse_qs(urlparse(link).query)
        assert query["unit"] == ["CAT:PCT"] and query["qty_min"] == ["5"], label
    html = first.content.decode()
    reset = re.search(r'query-reset-link">\s*<a href="([^"]+)"', html).group(1)
    assert parse_qs(urlparse(reset.replace("&amp;", "&")).query) == {
        "unit": ["CAT:PCT"], "qty_min": ["5"],
    }  # fmt: skip


def test_the_quantity_and_the_unit_work_with_the_place_and_the_price(client, item, searches):
    searches.pool.extend(
        _pool_of(item, ("pacote", "10"), ("UN", "10"), ("pacote", "3"), ("pacote", "10"))
    )

    response = _page(client, item, unit="CAT:PCT", qty_min="5", price_min="1", place="pa")

    assert _shown(response) == [82000, 82003]
    assert searches.calls[-1]["place"].key == "pa"


def test_the_unit_and_the_quantity_are_checked_before_pncp_is_asked(
    client, item, searches, monkeypatch
):
    _make_pending_public_item(7301)
    _make_pending_public_item(7302)
    PublicItem.objects.filter(pk=7302).update(unit="UN")
    _make_pending_public_item(7303)
    PublicItem.objects.filter(pk=7303).update(quantity=Decimal("2"))
    searches.pool.extend(
        ScoredPublicItem(item=PublicItem.objects.get(pk=pk), score=0.9) for pk in (7301, 7302, 7303)
    )
    asked: list[int] = []
    monkeypatch.setattr(
        views,
        "fetch_item_results_network",
        lambda public_item, timeout=None: asked.append(public_item.pk),
    )

    _page(client, item, unit="CAT:PCT", qty_min="5")

    assert asked == [7301]


def test_the_record_of_the_list_keeps_the_unit_of_the_item_and_the_quantity_range(
    client, django_user_model, item, searches
):
    client.force_login(django_user_model.objects.create_user("servidora-unidade", password="x"))
    searches.pool.extend(_pool_of(item, ("pacote", "10")))

    _page(client, item)
    _page(client, item, unit=SAME_AS_ITEM, qty_min="5", qty_max="20")

    assert list(
        ScreeningPresentation.objects.order_by("id").values_list(
            "unit_filter", "item_unit", "qty_min", "qty_max"
        )
    ) == [("", "CAT:PCT", None, None), (SAME_AS_ITEM, "CAT:PCT", "5", "20")]
