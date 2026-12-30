"""What the person chooses to put in the quotation map, and how the choice is kept."""

import json
import re
from decimal import Decimal

import pytest
from django.template.loader import render_to_string
from django.urls import reverse
from quotation_map_factories import closed_procurement

from pricing import issuance, quotation_map_pdf, quotation_map_views
from pricing.map_options import (
    DEFAULT_OPTIONS,
    OPTION_TEXTS,
    MapOption,
    last_options_of,
    option_slugs,
    read_options,
)
from pricing.models import IssuedQuotationMap, ItemEstimation, PriceSurvey, ScreeningDecision
from procurement.models import RequestedItem

pytestmark = pytest.mark.django_db

LONG_NAME = "AÇÚCAR CRISTAL 1 kg, de origem vegetal, " + "constituído por sacarose, " * 8
COMPANY = {
    "niFornecedor": "11222333000181",
    "nomeRazaoSocialFornecedor": "DEMO-Comércio Fictício Ltda",
    "tipoPessoa": "PJ",
}


@pytest.fixture
def user(django_user_model):
    return django_user_model.objects.create_user("servidora-opcoes", password="x")


def _page(document) -> str:
    context = quotation_map_pdf.build_pdf_context(document, font_urls={})
    return " ".join(render_to_string(quotation_map_pdf.TEMPLATE_NAME, context).split())


@pytest.fixture
def issue(user):
    """Issue with the given options; gives the frozen data and the page behind the PDF."""

    def _issue(procurement, *options, by=None):
        pages = []
        record = issuance.issue_quotation_map(
            procurement.id,
            user=by or user,
            research_responsible="Responsável Fictício",
            render_pdf=lambda document: pages.append(_page(document)) or b"%PDF-1.7",
            options=frozenset(options),
        )
        return json.loads(record.canonical_text), pages[-1]

    return _issue


def _add_item(procurement, name: str, quantity: str, unit_price: str) -> RequestedItem:
    """One more item, priced by the candidates of the first one."""
    first = procurement.requested_items.first()
    item = RequestedItem.objects.create(
        procurement=procurement, short_description=name, description=name,
        quantity=Decimal(quantity), unit="CAT:UN",
    )  # fmt: skip
    for decision in list(ScreeningDecision.objects.filter(item=first)):
        ScreeningDecision.record(item=item, candidate_id=decision.candidate_id, decision="accept")
    PriceSurvey.close(procurement)
    return item


# ---- The choice


def test_every_option_has_a_text_and_the_slugs_are_plain():
    assert set(OPTION_TEXTS) == set(MapOption)
    assert all(re.fullmatch(r"[a-z-]+", option.value) for option in MapOption)


def test_the_slugs_are_written_in_the_order_of_the_screen():
    assert option_slugs({MapOption.SUPPLIER, MapOption.SUMMARY}) == ["quadro-resumo", "fornecedor"]
    assert read_options(["fornecedor", "narnia", "quadro-resumo"]) == {
        MapOption.SUPPLIER,
        MapOption.SUMMARY,
    }


def _marked(html: str) -> set[str]:
    form = re.search(r'<fieldset class="map-options">.*?</fieldset>', html, re.S).group(0)
    boxes = re.findall(r'<input type="checkbox"[^>]*>', form)
    assert len(boxes) == len(MapOption)
    return {re.search(r'value="([^"]+)"', box).group(1) for box in boxes if "checked" in box}


def _issue_on_screen(client, monkeypatch, procurement, **data):
    monkeypatch.setattr(quotation_map_views, "render_quotation_map_pdf", lambda document: b"%PDF")
    monkeypatch.setattr(
        quotation_map_views.quotation_map_stamp, "submit_proof", lambda record: None
    )
    response = client.post(
        reverse("pricing:issue_quotation_map", args=[procurement.id]),
        {"research_responsible": "Responsável Fictício", **data},
    )
    assert response.status_code == 302
    return json.loads(IssuedQuotationMap.objects.latest("id").canonical_text)


def test_the_screen_remembers_what_was_marked_in_the_last_map_of_the_person(
    client, user, monkeypatch, django_user_model
):
    client.force_login(user)
    first, second = closed_procurement(), closed_procurement()
    url = reverse("procurement:detail", args=[second.id])
    assert _marked(client.get(url).content.decode()) == {o.value for o in DEFAULT_OPTIONS}

    data = _issue_on_screen(
        client, monkeypatch, first, options_shown="1", options=["fornecedor", "item-por-pagina"]
    )

    assert data["apresentacao"] == ["fornecedor", "item-por-pagina"]
    assert _marked(client.get(url).content.decode()) == {"fornecedor", "item-por-pagina"}
    client.force_login(django_user_model.objects.create_user("outra", password="x"))
    assert _marked(client.get(url).content.decode()) == {o.value for o in DEFAULT_OPTIONS}


def test_unmarking_everything_is_a_choice_and_is_kept(client, user, monkeypatch):
    client.force_login(user)

    data = _issue_on_screen(client, monkeypatch, closed_procurement(), options_shown="1")

    assert data["apresentacao"] == []
    assert last_options_of(user) == frozenset()


def test_a_request_without_the_list_uses_what_the_person_marked_before(client, user, monkeypatch):
    """A page opened before the choices existed must not issue an empty map."""
    client.force_login(user)

    data = _issue_on_screen(client, monkeypatch, closed_procurement())

    assert read_options(data["apresentacao"]) == DEFAULT_OPTIONS


def test_the_choice_does_not_look_like_a_change_in_the_survey(client, user, issue):
    client.force_login(user)
    procurement = closed_procurement()
    issue(procurement, MapOption.SUPPLIER)

    html = client.get(reverse("procurement:detail", args=[procurement.id])).content.decode()

    assert "A pesquisa mudou" not in html


# ---- The document


def test_what_the_regulation_asks_is_there_with_nothing_marked(issue):
    data, page = issue(closed_procurement(supplier=COMPANY))

    for part in (
        "Método estatístico aplicado",
        "Justificativa",
        "Fonte consultada",
        "Preços do cálculo do item 1",
        "Registro no PNCP",
        "Memória do cálculo",
        "Valor total estimado",
        "Verificação de autenticidade",
    ):
        assert part in page, part
    for absent in ("Quadro-resumo", "DEMO-Comércio", "DEMO-Papel sulfite", "<svg class="):
        assert absent not in page, absent
    # The attached data does not depend on the choices.
    supplier = data["itens"][0]["precos"][0]["procedencia"]["fornecedor"]
    assert supplier["nome"] == "DEMO-Comércio Fictício Ltda"


@pytest.mark.parametrize(
    ("option", "text"),
    [
        (MapOption.SUMMARY, "Quadro-resumo"),
        (MapOption.SPECIFICATION, "Descrição fictícia do item 1"),
        (MapOption.SUPPLIER, "DEMO-Comércio Fictício Ltda"),
        (MapOption.SOURCE_DESCRIPTION, "DEMO-Papel sulfite A4 75g/m2"),
        (MapOption.VALUE_CHART, "Itens de maior valor"),
        (MapOption.PRICE_CHART, '<svg class="price-chart"'),
        (MapOption.PAGE_PER_ITEM, 'class="item new-page"'),
    ],
)
def test_each_option_brings_its_part_and_only_it(issue, option, text):
    first, second = closed_procurement(supplier=COMPANY), closed_procurement(supplier=COMPANY)
    for procurement in (first, second):
        _add_item(procurement, "Item fictício 2", "5", "10.00")

    _data, without = issue(first, *(set(MapOption) - {option}))
    _data, alone = issue(second, option)

    assert text not in without
    assert text in alone


def test_the_sections_are_numbered_without_a_gap(issue):
    _data, full = issue(closed_procurement(), *MapOption)
    _data, short = issue(closed_procurement())

    def numbers(page):
        return re.findall(r"<h2[^>]*>(\d)\. ", page)

    assert numbers(full) == ["1", "2", "3", "4"]
    assert numbers(short) == ["1", "2", "3"]


def test_the_share_of_each_item_is_in_the_summary(issue):
    procurement = closed_procurement(prices=("10.00", "10.00", "10.00"))
    _add_item(procurement, "Item fictício 2", "30", "10.00")

    _data, page = issue(procurement, MapOption.SUMMARY, MapOption.SHARE)
    _data, without = issue(procurement, MapOption.SUMMARY)

    assert re.findall(r'<td class="num share">([^<]+)</td>', page) == ["25,0%", "75,0%"]
    assert "% do total" in page
    assert "% do total" not in without


def test_the_share_goes_with_the_item_when_there_is_no_summary(issue):
    procurement = closed_procurement(prices=("10.00", "10.00", "10.00"))
    _add_item(procurement, "Item fictício 2", "30", "10.00")

    _data, page = issue(procurement, MapOption.SHARE)
    _data, without = issue(procurement)

    assert re.findall(r"valor total R\$ [\d.,]+ \(([^)]+) do total\)", page) == ["25,0%", "75,0%"]
    assert "do total)" not in without


def test_a_map_worth_zero_has_no_shares(issue):
    procurement = closed_procurement(prices=("0.01", "0.01", "0.01"))
    procurement.requested_items.update(quantity=Decimal("0.2"))
    PriceSurvey.close(procurement)

    _data, page = issue(procurement, MapOption.SUMMARY, MapOption.SHARE)
    _data, short = issue(procurement, MapOption.SHARE)

    assert re.findall(r'<td class="num share">([^<]+)</td>', page) == ["—"]
    assert "do total)" not in short


def test_a_share_too_small_to_show_is_not_shown_as_nothing(issue):
    procurement = closed_procurement(prices=("10.00", "10.00", "10.00"))
    _add_item(procurement, "Item fictício 2", "90000", "10.00")

    _data, page = issue(procurement, MapOption.SUMMARY, MapOption.SHARE)

    assert re.findall(r'<td class="num share">([^<]+)</td>', page) == [
        "menos de 0,1%",
        "mais de 99,9%",
    ]


def test_the_chart_orders_the_items_and_joins_the_small_ones(issue):
    procurement = closed_procurement(prices=("10.00", "10.00", "10.00"))
    for number in range(2, 14):
        _add_item(procurement, f"Item fictício {number}", str(number * 10), "10.00")

    _data, page = issue(procurement, MapOption.VALUE_CHART)

    chart = re.search(r'<table class="value-chart">.*?</table>', page).group(0)
    labels = re.findall(r'<td class="chart-label">([^<]+)</td>', chart)
    assert labels[0] == "13. Item fictício 13"
    assert labels[9] == "4. Item fictício 4"
    assert labels[10] == "Outros 3 itens"
    assert len(labels) == 11
    widths = [float(w) for w in re.findall(r"width: ([\d.]+)%", chart)]
    assert len(widths) == 10  # the others together have a number and no bar
    assert widths[0] == 100
    assert widths == sorted(widths, reverse=True)


def test_a_chart_of_a_single_item_is_left_out(issue):
    """One bar of 100% says nothing."""
    _data, page = issue(closed_procurement(), MapOption.VALUE_CHART)

    assert "value-chart" not in page.split("</style>")[1]


def test_the_chart_of_an_item_shows_the_prices_that_left(issue):
    procurement = closed_procurement(
        prices=("10.00", "11.00", "20.00"), estimation_method="sanitized_mean"
    )
    ItemEstimation.record_sample_justification(
        procurement.requested_items.get(), sample_justification="Poucas contratações."
    )

    _data, page = issue(procurement, MapOption.PRICE_CHART)

    chart = re.search(r'<svg class="price-chart".*?</svg>', page).group(0)
    assert chart.count('class="used"') == 2
    assert chart.count('class="left"') == 1
    assert "valor estimado R$ 10,50" in chart
    xs = [float(x) for x in re.findall(r'<circle[^>]*cx="([\d.]+)"', chart)]
    assert xs == sorted(xs) and xs[0] > 0 and xs[-1] < 700


def test_an_item_that_does_not_fit_in_a_page_starts_a_new_one(issue):
    """Kept whole, it would leave the page before it blank; the title goes with the first item."""
    many = tuple(f"{10 + n / 10:.2f}" for n in range(12))
    first, second = closed_procurement(prices=many), closed_procurement()

    _data, long_item = issue(first)
    _data, short_item = issue(second)

    assert re.search(r'<div class="item new-page"> <h2>\d\. Itens</h2>', long_item)
    assert re.search(r'<div class="item whole"> <h2>\d\. Itens</h2>', short_item)


def test_a_long_name_is_cut_only_when_the_specification_follows(issue):
    procurement = closed_procurement()
    procurement.requested_items.update(short_description=LONG_NAME[:255], description=LONG_NAME)

    _data, cut = issue(procurement, MapOption.SPECIFICATION, MapOption.SUMMARY)
    _data, whole = issue(procurement, MapOption.SUMMARY)

    title = re.search(r"<h2>\d\.1 Item 1: ([^<]+)</h2>", cut).group(1)
    assert title.startswith("AÇÚCAR CRISTAL 1 kg") and title.endswith("…")
    assert len(title) <= 91
    assert LONG_NAME.strip() in cut
    assert LONG_NAME[:255].strip() in whole


def test_the_body_that_answers_for_the_survey_opens_the_document(issue, settings):
    settings.ORGANIZATION_NAME = "Prefeitura Fictícia"
    settings.ORGANIZATION_CNPJ = "11222333000181"
    settings.ORGANIZATION_DEPARTMENT = "Setor de licitações"

    data, page = issue(closed_procurement())

    assert data["orgao_pesquisa"] == {
        "nome": "Prefeitura Fictícia", "cnpj": "11222333000181", "setor": "Setor de licitações",
    }  # fmt: skip
    opening = page.split("1. Metodologia")[0]
    assert "Prefeitura Fictícia" in opening
    assert "CNPJ 11.222.333/0001-81" in opening
    assert "Setor de licitações" in opening


def test_without_the_body_in_the_settings_the_document_has_no_empty_line(issue, settings):
    settings.ORGANIZATION_NAME = ""

    data, page = issue(closed_procurement())

    assert "orgao_pesquisa" not in data
    assert 'class="organization"' not in page
