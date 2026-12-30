"""The sanitized mean, the method of the commercial price database, from the sum to the document."""

import datetime
import itertools
import json
import re
from decimal import Decimal

import pytest
from django.template.loader import render_to_string
from django.urls import reverse
from quotation_map_factories import closed_procurement

from ingestion.models import PublicItem
from pricing import issuance, quotation_map_pdf, views
from pricing.candidates import Candidate
from pricing.estimation import (
    CalculationPriceStatus,
    EstimationMethod,
    EstimationMethodSource,
    build_calculation_memo,
    sanitize_prices,
)
from pricing.models import ESTIMATION_METHOD_CHOICES, ItemEstimation, PriceSurvey, ScreeningDecision
from procurement.models import Procurement, RequestedItem

# Three prices far apart (coefficient of variation 0.43) and three close together (0.10).
SPREAD = ("10.00", "11.00", "20.00")
CLOSE = ("10.00", "11.00", "12.00")


def _left(*prices: str) -> list[str]:
    """The prices that stay in the calculation, in the order they were given."""
    steps = sanitize_prices([(index, Decimal(price)) for index, price in enumerate(prices)])
    removed = {step.removed_candidate_id for step in steps}
    return [price for index, price in enumerate(prices) if index not in removed]


def _candidates(*prices: str) -> list[Candidate]:
    return [
        Candidate(
            id=number,
            item_id=1,
            description="Descrição fictícia",
            agency=f"Órgão fictício {number}",
            unit="CAT:UN",
            quantity=Decimal("1"),
            date=datetime.date(2026, 11, number),
            provenance=f"https://exemplo.invalid/{number}",
            awarded_unit_price=Decimal(price),
        )
        for number, price in enumerate(prices, start=1)
    ]


def _memo(*prices: str, **options):
    return build_calculation_memo(
        _candidates(*prices),
        estimation_method=EstimationMethod.SANITIZED_MEAN,
        method_source=EstimationMethodSource.SURVEY,
        **options,
    )


# ---- The rule


def test_prices_that_vary_little_all_stay_even_outside_one_deviation():
    """Of three prices, one is almost always outside; the coefficient decides first."""
    (step,) = sanitize_prices(list(enumerate(map(Decimal, ("10.00", "10.10", "12.00")))))

    assert step.removed_candidate_id is None
    assert Decimal("12.00") > step.upper
    assert _left("10.00", "10.10", "12.00") == ["10.00", "10.10", "12.00"]


@pytest.mark.parametrize(
    ("prices", "left"),
    [
        (SPREAD, ["10.00", "11.00"]),
        (("5.00", "11.00", "12.00"), ["11.00", "12.00"]),  # a low price leaves too
        # One leaves at a time: after 30, the others are far apart, and 20 leaves next.
        (("10.00", "11.00", "20.00", "30.00"), ["10.00", "11.00"]),
        # 8 is outside the first limits, but stays: 18 is farther, and then the limits change.
        (("8.00", "9.00", "10.00", "10.00", "15.00", "18.00", "18.00"),
         ["8.00", "9.00", "10.00", "10.00"]),
    ],
)  # fmt: skip
def test_above_the_limit_the_farthest_price_leaves_and_the_sum_is_made_again(prices, left):
    assert _left(*prices) == left


def test_the_deviation_is_the_sample_one():
    """Dividing by n would give 0.247 and keep everything; by n - 1 it gives 0.303."""
    assert _left("14.00", "19.00", "26.00") == ["14.00", "19.00"]


def test_a_coefficient_of_exactly_a_quarter_keeps_every_price():
    assert _left("3.00", "4.00", "5.00") == ["3.00", "4.00", "5.00"]
    assert _left("2.99", "4.00", "5.00") == ["4.00", "5.00"]


def test_nothing_leaves_when_no_price_is_beyond_one_deviation():
    """Evenly spaced prices are exactly at the limits, however far apart they are."""
    (step,) = sanitize_prices([(1, Decimal("5")), (2, Decimal("10")), (3, Decimal("15"))])

    assert step.variation == Decimal("0.5")
    assert step.removed_candidate_id is None


@pytest.mark.parametrize("prices", [("10.00",), ("10.00", "90.00"), ("7.00", "7.00", "7.00")])
def test_one_price_two_prices_and_equal_prices_never_lose_any(prices):
    assert _left(*prices) == list(prices)


def test_of_two_prices_equally_far_the_highest_leaves():
    first, *_ = sanitize_prices(
        list(enumerate(map(Decimal, ("1.00", "10.00", "10.00", "10.00", "19.00"))))
    )

    assert first.removed_candidate_id == 4


def test_the_order_of_the_prices_does_not_change_the_result():
    prices = ("10.00", "11.00", "20.00", "30.00")

    assert {tuple(sorted(_left(*order))) for order in itertools.permutations(prices)} == {
        ("10.00", "11.00")
    }


def test_each_step_keeps_what_the_document_has_to_show():
    first, last = sanitize_prices([(7, Decimal("10")), (8, Decimal("11")), (9, Decimal("20"))])

    assert (first.count, first.removed_candidate_id) == (3, 9)
    assert first.mean == Decimal(41) / 3
    assert round(first.deviation, 4) == Decimal("5.5076")
    assert round(first.variation, 4) == Decimal("0.4030")
    assert (round(first.lower, 2), round(first.upper, 2)) == (Decimal("8.16"), Decimal("19.17"))
    assert (last.count, last.mean, last.removed_candidate_id) == (2, Decimal("10.5"), None)


# ---- The calculation memo


def test_the_memo_takes_the_removed_price_out_and_says_why():
    memo = _memo(*SPREAD)

    assert memo.estimated_value == memo.mean == Decimal("10.5")
    assert (memo.initial_count, memo.remaining_count) == (3, 2)
    (removed,) = memo.discarded_entries
    assert (removed.candidate_id, removed.price) == (3, Decimal("20.00"))
    assert (removed.criterion, removed.threshold) == ("Média saneada", 1)
    assert removed.distance == pytest.approx(1.1499, abs=1e-4)
    assert [step.count for step in memo.sanitization] == [3, 2]


def test_the_other_criterion_does_not_run_together():
    """With this method there is no band, and no price is only flagged."""
    memo = _memo("10.00", "10.10", "10.20", "13.00")

    assert memo.flagged_entries == memo.discarded_entries == ()
    assert memo.criterion_range is memo.scale is memo.scale_source is None
    assert {entry.criterion for entry in memo.entries} == {None}
    assert memo.estimated_value == Decimal("10.825")


def test_a_price_the_person_disregarded_does_not_weigh_on_the_others():
    memo = _memo("10.00", "11.00", "12.00", "90.00", manual_disregards={4: "Frete incluso."})

    assert [entry.status for entry in memo.entries] == [CalculationPriceStatus.USED] * 3 + [
        CalculationPriceStatus.MANUALLY_DISREGARDED
    ]
    assert memo.estimated_value == Decimal("11")
    assert [step.count for step in memo.sanitization] == [3]


def test_a_memo_without_prices_has_no_steps():
    assert build_calculation_memo([], estimation_method=EstimationMethod.SANITIZED_MEAN) == (
        build_calculation_memo([], estimation_method=EstimationMethod.SANITIZED_MEAN)
    )
    assert _memo().sanitization == ()
    assert _memo("10.00").sanitization == ()
    assert _memo("10.00").estimated_value == Decimal("10.00")


@pytest.mark.parametrize("method", [None, *EstimationMethod])
def test_only_this_method_has_steps(method):
    memo = build_calculation_memo(_candidates(*SPREAD), estimation_method=method)

    assert bool(memo.sanitization) == (method == EstimationMethod.SANITIZED_MEAN)


# ---- The screens


@pytest.fixture
def screening(client, monkeypatch, db):
    """The screening page of an item with the spread prices accepted, and the survey behind it."""
    procurement = Procurement.objects.create(title="Processo fictício")
    item = RequestedItem.objects.create(
        procurement=procurement,
        short_description="Item fictício",
        description="Descrição fictícia",
        quantity=Decimal("2"),
        unit="CAT:UN",
    )
    public_items = [
        PublicItem.objects.create(
            cnpj=f"{number:014d}",
            year=2026,
            purchase_sequence=number,
            item_number=1,
            description="Descrição fictícia",
            unit="UNIDADE",
            unit_normalized="CAT:UN",
            quantity=Decimal("1"),
            estimated_unit_price=Decimal(price),
            awarded_unit_price=Decimal(price),
            has_result=True,
            state="PA",
            modality=6,
            item_kind="product",
            published_on=datetime.date(2026, 11, 1),
            agency_name=f"Órgão fictício {number}",
            agency_cnpj=f"{number:014d}",
        )
        for number, price in enumerate(SPREAD, start=1)
    ]
    monkeypatch.setattr(views, "search_function", lambda *a, **k: [(p, 0.9) for p in public_items])
    for public_item in public_items:
        ScreeningDecision.record(item=item, candidate_id=public_item.id, decision="accept")

    def page(method=EstimationMethod.SANITIZED_MEAN) -> str:
        PriceSurvey.record(
            procurement, estimation_method=method.value, methodology_justification="Fictícia."
        )
        html = client.get(reverse("pricing:screening", args=[item.id])).content.decode()
        return re.search(r'<section id="estimate-panel".*?</section>', html, re.S).group(0)

    page.item, page.procurement = item, procurement
    return page


def test_the_process_page_offers_the_method_and_explains_it(client, screening):
    url = reverse("procurement:detail", args=[screening.procurement.id])
    html = client.get(url).content.decode()

    assert (EstimationMethod.SANITIZED_MEAN.value, "Média saneada") in ESTIMATION_METHOD_CHOICES
    assert re.search(r'value="sanitized_mean">\s*Média saneada', html)
    assert "variam mais de 25%" in html

    client.post(
        reverse("pricing:survey", args=[screening.procurement.id]),
        {"estimation_method": "sanitized_mean", "methodology_justification": "Fictícia."},
    )
    assert PriceSurvey.objects.get().estimation_method == "sanitized_mean"


def test_the_panel_shows_the_value_and_the_price_that_left(screening):
    panel = screening()

    assert re.search(r'estimate-value num">R\$\s*10,50<', panel)
    assert "Média saneada, método da pesquisa" in panel
    assert "Coeficiente de variação: 40,30% com 3 preços; 6,73% com 2." in panel
    assert re.search(r"Órgão fictício 3</strong>.*?R\$ 20,00.*?Retirado pela média saneada", panel)
    assert "fora da faixa do critério" not in panel
    # Two prices are left, and the rule about fewer than three still holds.
    assert "Justificativa do conjunto" in panel


def test_the_panel_of_another_method_does_not_mention_it(screening):
    panel = screening(EstimationMethod.MEAN)

    assert "Coeficiente de variação" not in panel
    assert re.search(r'estimate-value num">R\$\s*13,67<', panel)


def test_one_item_alone_may_use_it(client, screening):
    screening(EstimationMethod.MEDIAN)
    client.post(
        reverse("pricing:item_method", args=[screening.item.id]),
        {"estimation_method": "sanitized_mean", "method_justification": "Preços dispersos."},
    )

    assert "Média saneada, método deste item" in screening(EstimationMethod.MEDIAN)


# ---- The document


@pytest.fixture
def issue(django_user_model, db):
    """Issue the map of a closed survey; gives the frozen data and the page behind the PDF."""
    pages: list[str] = []
    user = django_user_model.objects.create(username="emissor-saneada")

    def render(document) -> bytes:
        context = quotation_map_pdf.build_pdf_context(document, font_urls={})
        pages.append(render_to_string(quotation_map_pdf.TEMPLATE_NAME, context))
        return b"%PDF-1.7"

    def _issue(procurement):
        record = issuance.issue_quotation_map(
            procurement.id,
            user=user,
            research_responsible="Responsável Fictício",
            render_pdf=render,
        )
        return json.loads(record.canonical_text), " ".join(pages[-1].split())

    return _issue


def _survey(prices, method=EstimationMethod.SANITIZED_MEAN, **options):
    procurement = closed_procurement(prices=prices, estimation_method=method.value, **options)
    ItemEstimation.record_sample_justification(
        procurement.requested_items.get(), sample_justification="Só duas contratações similares."
    )
    return procurement


def test_the_frozen_data_brings_each_step(issue):
    data, _page = issue(_survey(SPREAD))

    assert data["versao_forma"] == 4
    assert data["metodologia"]["metodo"] == "media-saneada"
    assert data["metodologia"]["criterio_media_saneada"] == {
        "nome": "Média saneada",
        "coeficiente_variacao_maximo": "0.25",
        "limiar_desvio": "1",
    }
    assert "criterio_discrepancia" not in data["metodologia"]
    (item,) = data["itens"]
    assert item["valor_unitario_estimado"] == "10.50"
    assert item["faixa_criterio"] is None
    assert item["saneamento"] == [
        {
            "contagem_precos": 3,
            "media": "13.666667",
            "desvio_padrao": "5.507571",
            "coeficiente_variacao": "0.402993",
            "id_candidato_retirado": item["precos"][2]["id_candidato"],
        },
        {
            "contagem_precos": 2,
            "media": "10.500000",
            "desvio_padrao": "0.707107",
            "coeficiente_variacao": "0.067344",
            "id_candidato_retirado": None,
        },
    ]
    assert [price["situacao"] for price in item["precos"]] == [
        "usado", "usado", "descartado-pelo-criterio",
    ]  # fmt: skip


def test_the_data_of_the_other_methods_does_not_change(issue):
    data, page = issue(_survey(CLOSE, EstimationMethod.MEAN))

    assert "criterio_media_saneada" not in data["metodologia"]
    assert data["metodologia"]["criterio_discrepancia"]["limiar_desvio"] == "3"
    assert "saneamento" not in data["itens"][0]
    assert "saneada" not in page


def test_the_document_opens_with_how_the_value_is_calculated(issue):
    _data, page = issue(_survey(SPREAD))
    opening = page.split("2. Quadro-resumo")[0]

    assert "Instrução Normativa SEGES/ME nº 65, de 7 de julho de 2021" in opening
    assert "<strong>Método estatístico aplicado:</strong> média saneada dos preços obtidos." in page
    for step in ("desvio-padrão", "até 25%", "limite superior", "limite inferior", "retirado"):
        assert step in opening
    assert "art. 3º, V" in opening
    # The other criterion was not used in this survey, so the document does not describe it.
    assert "desvio absoluto mediano" not in page


@pytest.mark.parametrize(
    ("method", "words"),
    [
        (EstimationMethod.MEAN, "média aritmética dos preços obtidos."),
        (EstimationMethod.MEDIAN, "mediana dos preços obtidos."),
        (EstimationMethod.MIN, "menor dos preços obtidos."),
    ],
)
def test_every_method_is_explained_with_the_criterion_that_goes_with_it(issue, method, words):
    _data, page = issue(_survey(CLOSE, method))

    assert f"<strong>Método estatístico aplicado:</strong> {words}" in page
    assert "desvio absoluto mediano" in page


def test_the_memory_of_the_item_shows_the_steps(issue):
    _data, page = issue(_survey(SPREAD))

    rows = re.search(r'<table class="steps">.*?</table>', page).group(0)
    cells = [re.findall(r"<td[^>]*>(.*?)</td>", row) for row in rows.split("<tr>")[2:]]
    assert cells == [
        ["1ª", "3", "R$ 13,67", "R$ 5,51", "40,30%", "R$ 8,16 a R$ 19,17", "R$ 20,00"],
        ["2ª", "2", "R$ 10,50", "R$ 0,71", "6,73%", "R$ 9,79 a R$ 11,21", "nenhum"],
    ]
    assert "Retirado: fora dos limites da média saneada" in page
    assert "Faixa do critério" not in page


def test_an_item_with_its_own_method_is_explained_apart(issue):
    procurement = _survey(CLOSE, EstimationMethod.MEAN)
    ItemEstimation.record_method(
        procurement.requested_items.get(),
        estimation_method=EstimationMethod.SANITIZED_MEAN.value,
        method_justification="Preços dispersos.",
    )

    data, page = issue(procurement)

    assert "<strong>Item 1:</strong> média saneada dos preços obtidos." in page
    assert "criterio_media_saneada" in data["metodologia"]
