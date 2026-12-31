import datetime
import re
from dataclasses import dataclass
from decimal import Decimal

import pytest
from django.conf import settings
from django.contrib.staticfiles import finders
from django.template.loader import render_to_string
from django.test import RequestFactory
from django.urls import reverse

from pricing import views
from pricing.templatetags.pricing_extras import lookup
from tests.oob_test_helpers import assert_leading_td_oob_forms_wrapped_in_template

NO_PRICES = {
    "mean": None,
    "median": None,
    "min": None,
    "count": 0,
    "requires_justification": False,
}


@dataclass(frozen=True)
class ProcurementStub:
    id: int
    title: str = ""


@dataclass(frozen=True)
class ItemStub:
    id: int
    description: str
    quantity: Decimal
    unit: str
    requesting_department: str


@dataclass(frozen=True)
class CandidateStub:
    id: int
    description: str
    unit: str
    quantity: Decimal
    agency: str
    date: datetime.date
    source: str
    provenance: str
    price: Decimal | None
    similarity: float
    is_estimated: bool = False
    secret_budget: bool = False
    state: str = ""


pytestmark = pytest.mark.urls("tests.urls_pricing")


def _flat(html: str) -> str:
    return " ".join(html.split())


def _make_item(**kwargs) -> ItemStub:
    defaults = {
        "id": 1,
        "description": "Papel sulfite A4 branco",
        "quantity": Decimal("100"),
        "unit": "pacote",
        "requesting_department": "Secretaria Municipal de Administração",
    }
    defaults.update(kwargs)
    return ItemStub(**defaults)


def _make_candidate(**kwargs) -> CandidateStub:
    defaults = {
        "id": 1,
        "description": "Papel alcalino A4 multiúso 75g/m2, pacote com 500 folhas",
        "unit": "pacote",
        "quantity": Decimal("150"),
        "agency": "Câmara Fictícia B",
        "date": datetime.date(2026, 4, 18),
        "source": "Fonte Fictícia 1",
        "provenance": "DEMO-045/2026-01",
        "price": Decimal("24.80"),
        "similarity": 0.88,
        "is_estimated": False,
        "secret_budget": False,
    }
    defaults.update(kwargs)
    return CandidateStub(**defaults)


def _render_screening(
    item: ItemStub,
    candidates: list[CandidateStub],
    decisions: dict[int, str] | None = None,
    proximities: dict[int, str] | None = None,
    expected_price: Decimal | None = None,
    procurement: ProcurementStub | None = None,
    corpus_info: object | None = None,
    search_outcome: object | None = None,
    outcome_message: str = "",
    show_partial_corpus_note: bool = False,
    current_query: str = "",
) -> str:
    request = RequestFactory().get(f"/items/{item.id}/screening/")
    return render_to_string(
        "pricing/screening.html",
        {
            "item": item,
            "candidates": candidates,
            "decisions": decisions or {},
            "proximities": proximities or {},
            "expected_price": expected_price,
            "procurement": procurement,
            "corpus_info": corpus_info,
            "search_outcome": search_outcome,
            "outcome_message": outcome_message,
            "show_partial_corpus_note": show_partial_corpus_note,
            "current_query": current_query,
        },
        request=request,
    )


def _render_candidate_fragment(
    candidate: CandidateStub,
    decision: str | None = None,
    proximity: str | None = None,
    expected_price: Decimal | None = None,
    item_unit: str | None = None,
) -> str:
    request = RequestFactory().get("/")
    return render_to_string(
        "pricing/_candidate.html",
        {
            "candidate": candidate,
            "decision": decision,
            "proximity": proximity,
            "expected_price": expected_price,
            "item_unit": item_unit,
        },
        request=request,
    )


def test_screening_extends_base_and_sets_the_page_title():
    item = _make_item()
    rendered = _render_screening(item, candidates=[])
    assert f"<title>{item.description} — {settings.SYSTEM_NAME}</title>" in rendered


def test_screening_renders_item_fields():
    item = _make_item(
        description="Resma de papel A4",
        quantity=Decimal("50"),
        unit="pacote",
        requesting_department="Secretaria Municipal de Educação",
    )
    rendered = _render_screening(item, candidates=[])
    assert "Resma de papel A4" in rendered
    assert "50" in rendered
    assert "pacote" in rendered
    assert "Secretaria Municipal de Educação" in rendered


def test_screening_renders_unit_display_label_for_canonical_unit_key():
    item = _make_item(unit="CAT:PCT")
    rendered = _render_screening(item, candidates=[])
    assert re.search(r'<p class="band-facts"><strong>[^<]+</strong> PACOTE', rendered)
    assert "</strong> CAT:PCT" not in rendered


def test_screening_renders_candidates_in_given_order():
    item = _make_item()
    c4 = _make_candidate(id=4, description="Candidato quatro")
    c2 = _make_candidate(id=2, description="Candidato dois")
    c7 = _make_candidate(id=7, description="Candidato sete")
    rendered = _render_screening(item, candidates=[c4, c2, c7])

    pos_4 = rendered.find('id="candidate-4"')
    pos_2 = rendered.find('id="candidate-2"')
    pos_7 = rendered.find('id="candidate-7"')
    assert pos_4 != -1 and pos_2 != -1 and pos_7 != -1
    assert pos_4 < pos_2 < pos_7


def test_screening_renders_two_dimension_headers_separately():
    item = _make_item()
    rendered = _render_screening(
        item, candidates=[_make_candidate()], expected_price=Decimal("12.50")
    )
    assert '<th scope="col" class="col-similarity">Semelhança</th>' in rendered
    assert '<span class="price-gap">Proximidade de valor</span></th>' in rendered


def test_candidate_fragment_renders_proximity_string_when_given():
    candidate = _make_candidate(id=1)
    rendered = _render_candidate_fragment(
        candidate, proximity="1,35× acima", expected_price=Decimal("12.50")
    )
    assert '<span class="price-gap">1,35× acima</span></td>' in rendered


def test_candidate_fragment_has_no_proximity_line_when_it_is_missing():
    candidate = _make_candidate(id=1)
    assert "price-gap" not in _render_candidate_fragment(candidate, proximity=None)
    assert "price-gap" not in _render_candidate_fragment(candidate, proximity="—")


def test_candidate_fragment_renders_decision_text_for_accept():
    candidate = _make_candidate(id=1)
    rendered = _render_candidate_fragment(candidate, decision="accept")
    assert "Aceito" in rendered


def test_candidate_fragment_renders_decision_text_for_reject():
    candidate = _make_candidate(id=1)
    rendered = _render_candidate_fragment(candidate, decision="reject")
    assert "Descartado" in rendered


def test_candidate_fragment_shows_state_after_agency_when_present():
    candidate = _make_candidate(agency="Prefeitura de Santarém", state="PA")
    rendered = _render_candidate_fragment(candidate)
    assert "Prefeitura de Santarém, PA" in rendered


def test_candidate_fragment_shows_no_separator_when_state_is_missing():
    candidate = _make_candidate(agency="Prefeitura de Santarém", state="")
    rendered = _render_candidate_fragment(candidate)
    assert "Prefeitura de Santarém</span>" in rendered
    assert "Prefeitura de Santarém," not in rendered


def test_candidate_fragment_renders_decide_form_with_htmx_attributes_and_csrf():
    candidate = _make_candidate(id=1)
    rendered = _render_candidate_fragment(candidate)
    assert f'id="candidate-{candidate.id}"' in rendered
    assert f'hx-post="/candidates/{candidate.id}/decision/"' in rendered
    assert f'id="candidate-{candidate.id}-decision"' in rendered
    assert f'hx-target="#candidate-{candidate.id}-decision"' in rendered
    assert 'hx-swap="outerHTML"' in rendered
    assert 'name="csrfmiddlewaretoken"' in rendered
    assert (
        f'<button type="submit" id="candidate-{candidate.id}-accept" name="decision" '
        f'value="accept" hx-post="/candidates/{candidate.id}/decision/">Aceitar</button>'
    ) in rendered
    assert (
        f'<button type="submit" id="candidate-{candidate.id}-reject" name="decision" '
        f'value="reject" hx-post="/candidates/{candidate.id}/decision/">Descartar</button>'
    ) in rendered


def test_screening_pre_fills_expected_price_field_when_given():
    item = _make_item()
    rendered = _render_screening(item, candidates=[], expected_price=Decimal("12.50"))
    assert 'value="12,50"' in rendered


def test_screening_renders_empty_expected_price_field_when_missing():
    item = _make_item()
    rendered = _render_screening(item, candidates=[], expected_price=None)
    assert 'value=""' in rendered


def test_screening_renders_htmx_script_resolving_to_vendored_file():
    item = _make_item()
    rendered = _render_screening(item, candidates=[])
    match = re.search(r'<script\s+src="/static/([^"]+)"></script>', rendered)
    assert match, "screening.html has no HTMX <script> link under /static/"
    assert finders.find(match.group(1)), f"{match.group(1)} is not a static file"


def test_lookup_filter_returns_value_for_present_key():
    assert lookup({1: "accept", 2: "reject"}, 1) == "accept"


def test_lookup_filter_returns_none_for_missing_key():
    assert lookup({1: "accept"}, 99) is None


def test_lookup_filter_returns_none_for_none_mapping():
    assert lookup(None, 1) is None


def test_candidate_fragment_renders_every_evidence_field_in_column_order():
    candidate = _make_candidate(
        id=5,
        description="Descrição X",
        unit="caixa",
        quantity=Decimal("20"),
        agency="Prefeitura Fictícia A",
        date=datetime.date(2026, 3, 12),
        source="Fonte Fictícia 2",
        provenance="DEMO-007/2026-03",
        price=Decimal("24.80"),
        similarity=0.88,
    )
    flat = _flat(
        _render_candidate_fragment(
            candidate, proximity="1,35× acima", expected_price=Decimal("18.37")
        )
    )
    tokens = [
        "Descrição X",
        "Prefeitura Fictícia A",
        "12/03/2026",
        "Fonte Fictícia 2",
        "DEMO-007/2026-03",
        "caixa",
        ">20<",
        "0,88",
        "24,80",
        "1,35× acima",
        'id="candidate-5-decision"',
    ]
    positions = [flat.find(tok) for tok in tokens]
    assert all(pos != -1 for pos in positions), flat
    assert positions == sorted(positions), positions
    assert "·" not in flat


def test_screening_header_row_lists_every_column_in_the_fragment_order():
    c = _make_candidate()
    flat = _flat(_render_screening(_make_item(), candidates=[c]))
    thead = re.search(r"<thead>(.*?)</thead>", flat, re.S).group(1)
    assert re.findall(r'<th scope="col"[^>]*>(.*?)</th>', thead) == [
        "Descrição",
        "Unidade",
        "Semelhança",
        "Preço (R$)",
        "Decisão",
    ]
    assert thead.count("<th ") == 5


def test_screening_looks_decisions_and_proximities_up_by_candidate_id():
    cands = [_make_candidate(id=7), _make_candidate(id=3), _make_candidate(id=9)]
    rendered = _render_screening(
        _make_item(),
        candidates=cands,
        decisions={7: "accept", 9: "reject"},
        proximities={3: "2,00× acima", 9: "unidade diferente"},
        expected_price=Decimal("12.50"),
    )
    rows = {
        int(i): row for i, row in re.findall(r'<tr id="candidate-(\d+)">(.*?)</tr>', rendered, re.S)
    }
    assert "Aceito" in rows[7] and "Descartado" not in rows[7]
    assert "price-gap" not in rows[7]
    assert "Aceito" not in rows[3] and "Descartado" not in rows[3]
    assert '<span class="price-gap">2,00× acima</span>' in rows[3]
    assert "Descartado" in rows[9]
    assert '<span class="price-gap">unidade diferente</span>' in rows[9]


def test_screening_keeps_the_given_order_whatever_the_field_values_are():
    a = _make_candidate(
        id=4,
        description="m",
        unit="pacote",
        quantity=Decimal("20"),
        agency="Fictícia M",
        date=datetime.date(2026, 3, 1),
        source="Fonte M",
        provenance="DEMO-2",
        price=Decimal("25"),
        similarity=0.8,
    )
    b = _make_candidate(
        id=7,
        description="z",
        unit="unidade",
        quantity=Decimal("30"),
        agency="Fictícia Z",
        date=datetime.date(2026, 4, 1),
        source="Fonte Z",
        provenance="DEMO-3",
        price=Decimal("30"),
        similarity=0.9,
    )
    c = _make_candidate(
        id=2,
        description="a",
        unit="caixa",
        quantity=Decimal("10"),
        agency="Fictícia A",
        date=datetime.date(2026, 2, 1),
        source="Fonte A",
        provenance="DEMO-1",
        price=Decimal("20"),
        similarity=0.7,
    )
    rendered = _render_screening(_make_item(), candidates=[a, b, c])
    assert re.findall(r'<tr id="candidate-(\d+)">', rendered) == ["4", "7", "2"]


def test_candidate_fragment_form_posts_to_decide_for_its_own_candidate():
    flat = _flat(_render_candidate_fragment(_make_candidate(id=7)))
    assert (
        '<form method="post" action="/candidates/7/decision/" '
        'hx-target="#candidate-7-decision" hx-swap="outerHTML">'
    ) in flat


def test_screening_get_form_has_one_expected_price_field_submitting_to_the_same_url():
    flat = _flat(
        _render_screening(_make_item(id=3), candidates=[], expected_price=Decimal("12.50"))
    )
    assert '<form method="get" action="/items/3/screening/"' in flat
    assert '<label for="expected_price">Preço esperado</label>' in flat
    assert (
        '<input type="text" id="expected_price" name="expected_price" '
        'value="12,50" autocomplete="off" inputmode="decimal" placeholder="opcional">'
    ) in flat
    form_match = re.search(r'<form method="get" action="/items/3/screening/"[^>]*>.*?</form>', flat)
    assert form_match is not None
    form_html = form_match.group(0)
    assert re.findall(r"<button\b[^>]*>.*?</button>", form_html) == [
        '<button type="submit">Buscar</button>'
    ]
    assert "Atualizar" not in form_html


def test_only_the_price_inputs_disable_autocomplete():
    """The browser must not offer an old price or quantity: either can tell a sealed budget."""
    flat = _flat(
        _render_screening(
            _make_item(id=3),
            candidates=[_make_candidate(id=1)],
            expected_price=Decimal("12.50"),
        )
    )
    inputs = re.findall(r"<input\b[^>]*>", flat)
    price_ids = {"expected_price", "price_min", "price_max", "qty_min", "qty_max"}
    without = {
        match.group(1)
        for tag in inputs
        if 'autocomplete="off"' in tag and (match := re.search(r'\bid="([^"]+)"', tag))
    }
    assert without == price_ids
    assert len(inputs) > len(price_ids), "expected the query and candidate hidden fields"


def test_candidate_fragment_renders_hidden_expected_price_field():
    candidate = _make_candidate(id=1)
    rendered = _render_candidate_fragment(candidate, expected_price=Decimal("12.50"))
    assert '<input type="hidden" name="expected_price" value="12,50">' in rendered


def test_candidate_fragment_renders_empty_hidden_expected_price_when_none():
    candidate = _make_candidate(id=1)
    rendered = _render_candidate_fragment(candidate, expected_price=None)
    assert '<input type="hidden" name="expected_price" value="">' in rendered


def test_screening_passes_expected_price_to_candidate_fragments():
    item = _make_item()
    candidate = _make_candidate(id=1)
    rendered = _render_screening(item, candidates=[candidate], expected_price=Decimal("12.50"))
    assert '<input type="hidden" name="expected_price" value="12,50">' in rendered


def test_expected_price_fields_that_come_back_through_the_form_carry_no_thousands_grouping():
    rendered = _render_screening(
        _make_item(),
        [_make_candidate(id=1)],
        expected_price=Decimal("1267.5"),
        current_query="palavras reescritas",
    )
    assert '<input type="hidden" name="expected_price" value="1267,50">' in rendered
    assert 'name="expected_price" value="1267,50" autocomplete="off"' in rendered
    # The links of the page are built in one place, with the same rule.
    link = views._build_screening_url(7, expected_price=Decimal("1267.5"), page=2)
    assert link.endswith("?expected_price=1267,50&page=2")


def test_screening_renders_ignored_expected_price_notice_when_input_was_unusable():
    item = _make_item()
    rendered_notice = render_to_string(
        "pricing/screening.html",
        {
            "item": item,
            "candidates": [],
            "decisions": {},
            "proximities": {},
            "expected_price": None,
            "expected_price_ignored": True,
        },
        request=RequestFactory().get("/items/1/screening/?expected_price=27.00"),
    )
    assert (
        "Preço esperado ignorado: "
        "use vírgula para os centavos e ponto só para milhar, como em 1.234,50." in rendered_notice
    )

    rendered_clean = render_to_string(
        "pricing/screening.html",
        {
            "item": item,
            "candidates": [],
            "decisions": {},
            "proximities": {},
            "expected_price": None,
            "expected_price_ignored": False,
        },
        request=RequestFactory().get("/items/1/screening/"),
    )
    assert "Preço esperado ignorado" not in rendered_clean


def test_the_panel_without_prices_shows_three_dashes_and_no_zero_value():
    rendered = render_to_string("pricing/_estimate_panel.html", {"estimate": NO_PRICES})
    assert rendered.count("—") == 3 and "0,00" not in rendered
    assert re.search(r"Preços no cálculo:</strong>\s*0\s*</p>", rendered)
    assert "Menos de três preços" not in rendered


def test_the_panel_shows_how_many_prices_are_in_the_calculation():
    for count in (1, 2, 3, 7):
        estimate = {
            "mean": Decimal("10"),
            "median": Decimal("10"),
            "min": Decimal("10"),
            "count": count,
            "requires_justification": count < 3,
        }
        rendered = render_to_string("pricing/_estimate_panel.html", {"estimate": estimate})
        assert re.search(rf"Preços no cálculo:</strong>\s*{count}\s*</p>", rendered)


def test_the_panel_prints_each_value_with_exactly_two_decimals():
    estimate = {
        "mean": Decimal("27.8"),
        "median": Decimal("27.9"),
        "min": Decimal("26.5"),
        "count": 3,
        "requires_justification": False,
    }
    rendered = render_to_string("pricing/_estimate_panel.html", {"estimate": estimate})
    for value in ("27,80", "27,90", "26,50"):
        assert re.search(rf"R\$ {value}(?!\d)", rendered)


def test_estimate_panel_renders_wrapper_with_grid_class_and_aria_live():
    rendered = render_to_string("pricing/_estimate_panel.html", {"estimate": NO_PRICES})
    assert 'aria-live="polite"' in rendered
    wrapper = re.search(r'<div class="([^"]*)">\s*<p>', rendered)
    assert wrapper and "grid" in wrapper.group(1).split()


def test_the_estimate_wrapper_carries_the_grid_class_as_a_token():
    rendered = render_to_string("pricing/_estimate_panel.html", {"estimate": NO_PRICES})
    wrapper = re.search(r'<div class="([^"]*)">\s*<p>', rendered)
    assert wrapper and "grid" in wrapper.group(1).split()


def test_no_justification_notice_from_three_prices_on():
    for count in (3, 4, 7):
        estimate = {
            "mean": Decimal("10"),
            "median": Decimal("10"),
            "min": Decimal("10"),
            "count": count,
            "requires_justification": False,
        }
        rendered = render_to_string("pricing/_estimate_panel.html", {"estimate": estimate})
        assert "Menos de três preços" not in rendered


def test_estimate_panel_renders_values_in_brazilian_currency_and_justification_notice():
    estimate = {
        "mean": Decimal("26.50"),
        "median": Decimal("26.50"),
        "min": Decimal("26.50"),
        "count": 1,
        "requires_justification": True,
    }
    rendered = render_to_string("pricing/_estimate_panel.html", {"estimate": estimate})
    assert re.search(r"R\$ 26,50(?!\d)", rendered)
    assert re.search(r"Preços no cálculo:</strong>\s*1\s*</p>", rendered)
    assert (
        "Menos de três preços: a pesquisa exige justificativa (IN 65/2021, art. 6º, § 5º)."
        in rendered
    )


def test_estimate_panel_notices_keep_a_four_decimal_price_and_group_thousands():
    estimate = {
        "count": 3,
        "requires_justification": False,
        "calculation_memo": {
            "discarded_entries": [{"agency": "Órgão Fictício", "price": Decimal("27.8512")}],
            "flagged_entries": [{"agency": "Órgão Dois", "price": Decimal("1267")}],
            "manually_disregarded_entries": [],
        },
    }
    rendered = render_to_string("pricing/_estimate_panel.html", {"estimate": estimate})
    assert "R$ 27,8512</span><br>Desconsiderado" in rendered
    assert "R$ 1.267,00</span><br>Possível discrepante" in rendered


def test_estimate_panel_groups_thousands_in_value_range_and_discarded_prices():
    estimate = {
        "estimated_value": Decimal("1267.5"),
        "count": 3,
        "requires_justification": False,
        "calculation_memo": {
            "criterion_range": {
                "display_lower": Decimal("1000.00"),
                "display_upper": Decimal("1500.00"),
            },
            "discarded_entries": [{"agency": "Órgão Fictício", "price": Decimal("1267.5")}],
            "flagged_entries": [],
            "manually_disregarded_entries": [],
        },
    }
    rendered = render_to_string("pricing/_estimate_panel.html", {"estimate": estimate})
    assert '<p class="estimate-value num">R$ 1.267,50</p>' in rendered
    assert "Faixa do critério: de R$ 1.000,00 a R$ 1.500,00" in rendered
    assert "R$ 1.267,50</span><br>Desconsiderado" in rendered


def test_estimate_panel_renders_hx_swap_oob_attribute_when_flagged():
    rendered = render_to_string(
        "pricing/_estimate_panel.html", {"estimate": NO_PRICES, "hx_swap_oob": True}
    )
    assert 'id="estimate-panel"' in rendered
    assert 'hx-swap-oob="true"' in rendered


def test_candidate_fragment_renders_fora_do_calculo_when_accepted_with_unit_mismatch():
    candidate = _make_candidate(id=4, unit="unidade")
    rendered = _render_candidate_fragment(candidate, decision="accept", item_unit="pacote")
    assert "fora do cálculo: unidade diferente" in rendered
    assert "Aceito" not in rendered


def test_candidate_fragment_renders_aceito_when_accepted_with_matching_unit():
    candidate = _make_candidate(id=1, unit="pacote")
    rendered = _render_candidate_fragment(candidate, decision="accept", item_unit="pacote")
    assert "Aceito" in rendered
    assert "fora do cálculo: unidade diferente" not in rendered


def test_candidate_fragment_derives_decision_label_from_estimate_counted_ids():
    candidate = _make_candidate(id=1, unit="pacote")
    estimate_excluding = {"counted_candidate_ids": set()}
    rendered = render_to_string(
        "pricing/_candidate.html",
        {"candidate": candidate, "decision": "accept", "estimate": estimate_excluding},
    )
    assert "fora do cálculo: unidade diferente" in rendered
    assert "Aceito" not in rendered

    estimate_including = {"counted_candidate_ids": {1}}
    rendered_inc = render_to_string(
        "pricing/_candidate.html",
        {"candidate": candidate, "decision": "accept", "estimate": estimate_including},
    )
    assert "Aceito" in rendered_inc
    assert "fora do cálculo: unidade diferente" not in rendered_inc


def test_screening_renders_back_link_to_procurement():
    item = _make_item()
    procurement = ProcurementStub(id=7, title="Processo 7")
    rendered = _render_screening(item, candidates=[], procurement=procurement)
    detail_url = reverse("procurement:detail", args=[procurement.id])
    assert re.search(
        rf'<a\s+[^>]*href="{re.escape(detail_url)}#item-{item.id}"[^>]*>'
        r"\s*Voltar para o processo\s*</a>",
        rendered,
    )


def test_screening_renders_no_back_link_when_procurement_is_none():
    item = _make_item()
    rendered = _render_screening(item, candidates=[], procurement=None)
    assert "Voltar para o processo" not in rendered


def test_candidate_fragment_renders_awarded_price():
    candidate = _make_candidate(price=Decimal("24.80"), is_estimated=False)
    rendered = _render_candidate_fragment(candidate)
    assert '<td class="col-price num">24,80</td>' in rendered


def test_candidate_fragment_renders_estimated_price_with_marker():
    candidate = _make_candidate(price=Decimal("24.80"), is_estimated=True)
    rendered = _render_candidate_fragment(candidate)
    assert ">24,80<" in rendered
    assert '<span class="estimated-marker">estimado</span>' in rendered


def test_candidate_fragment_renders_dash_for_secret_budget():
    candidate = _make_candidate(price=None, secret_budget=True)
    rendered = _render_candidate_fragment(candidate)
    assert '<td class="col-price num">—</td>' in rendered


def test_screening_renders_clear_portuguese_message_when_no_candidates():
    from pricing.search_outcome import OUTCOME_SENTENCES, SearchOutcome

    item = _make_item()
    rendered = _render_screening(item, candidates=[])
    assert OUTCOME_SENTENCES[SearchOutcome.NO_MATCH] in rendered
    assert "<table>" not in rendered


def test_screening_renders_table_when_candidates_present():
    from pricing.search_outcome import OUTCOME_SENTENCES, SearchOutcome

    item = _make_item()
    candidate = _make_candidate(id=1)
    rendered = _render_screening(item, candidates=[candidate])
    assert OUTCOME_SENTENCES[SearchOutcome.NO_MATCH] not in rendered
    assert "<table>" in rendered


def test_candidate_fragment_renders_fora_do_calculo_preco_estimado():
    candidate = _make_candidate(id=1, is_estimated=True, unit="pacote")
    estimate = {"counted_candidate_ids": set()}
    rendered = render_to_string(
        "pricing/_candidate.html",
        {
            "candidate": candidate,
            "decision": "accept",
            "estimate": estimate,
            "item_unit": "pacote",
        },
    )
    assert "fora do cálculo: preço estimado" in rendered


def test_candidate_fragment_renders_fora_do_calculo_orcamento_sigiloso():
    candidate = _make_candidate(id=1, price=None, secret_budget=True, unit="pacote")
    estimate = {"counted_candidate_ids": set()}
    rendered = render_to_string(
        "pricing/_candidate.html",
        {
            "candidate": candidate,
            "decision": "accept",
            "estimate": estimate,
            "item_unit": "pacote",
        },
    )
    assert "fora do cálculo: orçamento sigiloso" in rendered


def test_screening_renders_partial_corpus_notice_when_partial():
    from pricing.views import CorpusInfo

    item = _make_item()
    corpus_info = CorpusInfo(
        indexed_items_count=5111,
        start_date=datetime.date(2026, 10, 26),
        end_date=datetime.date(2026, 10, 30),
        is_partial=True,
        db_items_count=16498819,
    )
    rendered = _render_screening(
        item, candidates=[], corpus_info=corpus_info, show_partial_corpus_note=True
    )
    assert (
        "Busca em base parcial: o índice cobre compras publicadas de "
        "26/10/2026 a 30/10/2026, e tem 5.111 de 16.498.819 itens do banco."
    ) in rendered


def test_screening_omits_partial_corpus_notice_when_not_partial():
    from pricing.views import CorpusInfo

    item = _make_item()
    corpus_info = CorpusInfo(
        indexed_items_count=50000,
        start_date=datetime.date(2025, 11, 24),
        end_date=datetime.date(2026, 11, 24),
        is_partial=False,
    )
    rendered = _render_screening(item, candidates=[], corpus_info=corpus_info)
    assert "Busca em base parcial" not in rendered


def test_candidate_fragment_renders_fora_do_calculo_sem_preco_when_not_secret():
    """N5: Item without price and not secret budget is labeled 'fora do cálculo: sem preço'."""
    candidate = _make_candidate(price=None, secret_budget=False)
    rendered = _render_candidate_fragment(candidate, decision="accept")
    assert "fora do cálculo: sem preço" in rendered
    assert "orçamento sigiloso" not in rendered


def test_candidate_fragment_renders_fora_do_calculo_orcamento_sigiloso_only_when_secret():
    """N5: Only actual secret budget items are labeled 'fora do cálculo: orçamento sigiloso'."""
    candidate = _make_candidate(price=None, secret_budget=True)
    rendered = _render_candidate_fragment(candidate, decision="accept")
    assert "fora do cálculo: orçamento sigiloso" in rendered
    assert "fora do cálculo: sem preço" not in rendered


def test_screening_renders_qdrant_error_notice_when_qdrant_unavailable():
    """N1 & N7: When Qdrant is down or errored, render Portuguese warning."""
    from pricing.search_outcome import SearchOutcome, format_outcome_message
    from pricing.views import CorpusInfo

    item = _make_item()
    corpus_info = CorpusInfo(
        indexed_items_count=0,
        start_date=None,
        end_date=None,
        is_partial=True,
        db_items_count=5111,
        qdrant_error=True,
    )
    rendered = _render_screening(
        item,
        candidates=[],
        corpus_info=corpus_info,
        search_outcome=SearchOutcome.QDRANT_UNAVAILABLE,
        outcome_message=format_outcome_message(SearchOutcome.QDRANT_UNAVAILABLE),
    )
    assert "Índice de busca semântica temporariamente indisponível." in rendered


def test_screening_renders_empty_index_notice_when_indexed_is_zero_and_no_error():
    """N1: When index is empty, render Portuguese warning."""
    from pricing.search_outcome import SearchOutcome, format_outcome_message
    from pricing.views import CorpusInfo

    item = _make_item()
    corpus_info = CorpusInfo(
        indexed_items_count=0,
        start_date=None,
        end_date=None,
        is_partial=True,
        db_items_count=5111,
        empty_index=True,
    )
    rendered = _render_screening(
        item,
        candidates=[],
        corpus_info=corpus_info,
        search_outcome=SearchOutcome.INDEX_EMPTY,
        outcome_message=format_outcome_message(SearchOutcome.INDEX_EMPTY, indexed=0, db_count=5111),
    )
    assert "Índice de busca semântica vazio" in rendered


def test_screening_omits_counts_when_indexed_matches_db_count():
    from pricing.views import CorpusInfo

    item = _make_item()
    corpus_info = CorpusInfo(
        indexed_items_count=16498819,
        start_date=datetime.date(2025, 6, 1),
        end_date=datetime.date(2026, 10, 30),
        is_partial=True,
        db_items_count=16498819,
    )
    rendered = _render_screening(
        item, candidates=[], corpus_info=corpus_info, show_partial_corpus_note=True
    )
    assert (
        "Busca em base parcial: o índice cobre compras publicadas de 01/06/2025 a 30/10/2026."
    ) in rendered
    assert "16.498.819" not in rendered
    assert "itens do banco" not in rendered


def test_screening_partial_corpus_unavailable_period_omits_equal_counts():
    from pricing.views import CorpusInfo

    item = _make_item()
    corpus_info = CorpusInfo(
        indexed_items_count=5111,
        start_date=None,
        end_date=None,
        is_partial=True,
        db_items_count=5111,
    )
    rendered = _render_screening(
        item, candidates=[], corpus_info=corpus_info, show_partial_corpus_note=True
    )
    assert ("Busca em base parcial: o período coberto pelo índice está indisponível.") in rendered
    assert "5.111" not in rendered


def test_candidate_fragment_renders_decision_cell_id_and_targets_only_decision_cell():
    candidate = _make_candidate(id=7)
    rendered = _render_candidate_fragment(candidate, decision="accept", item_unit="pacote")
    assert '<td id="candidate-7-decision">' in rendered
    assert 'hx-target="#candidate-7-decision"' in rendered
    assert 'hx-swap="outerHTML"' in rendered


def test_candidate_decision_template_renders_labels_and_optional_oob_panel():
    candidate = _make_candidate(id=7, unit="pacote", price=Decimal("24.80"))
    rendered = render_to_string(
        "pricing/_candidate_decision.html",
        {
            "candidate": candidate,
            "decision": "accept",
            "item_unit": "pacote",
            "estimate": {"counted_candidate_ids": {7}},
            "oob_estimate": {
                "mean": Decimal("24.80"),
                "median": Decimal("24.80"),
                "min": Decimal("24.80"),
                "count": 1,
                "requires_justification": True,
            },
        },
        request=RequestFactory().post("/candidates/7/decision/"),
    )
    assert rendered.lstrip().startswith('<td id="candidate-7-decision">')
    assert "Aceito" in rendered
    assert "<tr" not in rendered
    assert 'id="estimate-panel"' in rendered
    assert 'hx-swap-oob="true"' in rendered


def test_candidate_fragment_formats_price_quantity_and_similarity():
    candidate = _make_candidate(
        id=11,
        quantity=Decimal("50.0000"),
        price=Decimal("41.1400"),
        similarity=0.89414424,
    )
    flat = _flat(_render_candidate_fragment(candidate))
    assert ">50<" in flat
    assert "50,0000" not in flat
    assert '<td class="col-price num">41,14</td>' in flat
    assert "41,1400" not in flat
    assert '<td class="col-similarity num">0,89</td>' in flat
    assert "0,89414424" not in flat

    candidate_micro = _make_candidate(
        id=12,
        quantity=Decimal("0.045"),
        price=Decimal("0.0450"),
        similarity=0.5,
        is_estimated=True,
    )
    flat_micro = _flat(_render_candidate_fragment(candidate_micro))
    assert '<td class="col-price num">0,045<' in flat_micro
    assert '<span class="estimated-marker">estimado</span>' in flat_micro
    assert '<td class="col-similarity num">0,50</td>' in flat_micro

    candidate_int_price = _make_candidate(
        id=13,
        quantity=Decimal("1000.0000"),
        price=Decimal("28.00"),
        similarity=0.885,
        is_estimated=True,
    )
    flat_int = _flat(_render_candidate_fragment(candidate_int_price))
    assert ">1.000<" in flat_int
    assert ">28,00<" in flat_int
    assert '<span class="estimated-marker">estimado</span>' in flat_int
    assert '<td class="col-similarity num">0,89</td>' in flat_int

    candidate_half_up = _make_candidate(id=14, similarity=0.895)
    assert '<td class="col-similarity num">0,90</td>' in _flat(
        _render_candidate_fragment(candidate_half_up)
    )


def test_screening_formats_requested_item_quantity_without_trailing_zeros():
    item_int = _make_item(quantity=Decimal("50.0000"))
    rendered_int = _render_screening(item_int, candidates=[])
    assert '<p class="band-facts"><strong>50</strong> ' in rendered_int
    assert "50,0000" not in rendered_int

    item_micro = _make_item(quantity=Decimal("0.0450"))
    rendered_micro = _render_screening(item_micro, candidates=[])
    assert '<p class="band-facts"><strong>0,0450</strong> ' in rendered_micro


def test_screening_groups_thousands_in_requested_item_quantity():
    rendered = _render_screening(_make_item(quantity=Decimal("1267.5000")), candidates=[])
    assert '<p class="band-facts"><strong>1.267,50</strong> ' in rendered


def test_candidate_fragment_groups_thousands_in_quantity_and_price():
    candidate = _make_candidate(quantity=Decimal("1267"), price=Decimal("1267.5"))
    rendered = _render_candidate_fragment(candidate)
    assert '<span class="meta-sub num">1.267</span>' in rendered
    assert '<td class="col-price num">1.267,50</td>' in rendered


def test_candidate_fragment_renders_edital_link_for_http_provenance():
    candidate = _make_candidate(
        source="PNCP",
        provenance="https://pncp.gov.br/app/editais/00000000000007/2026/42",
    )
    rendered = _render_candidate_fragment(candidate)
    assert 'href="https://pncp.gov.br/app/editais/00000000000007/2026/42"' in rendered
    assert 'rel="noopener noreferrer"' in rendered
    assert "noopener" in rendered
    assert ">Edital no PNCP</a>" in rendered


def test_candidate_fragment_renders_non_pncp_source_with_http_provenance():
    candidate = _make_candidate(
        source="Portal Estadual",
        provenance="https://example.org/edital/1",
    )
    rendered = _render_candidate_fragment(candidate)
    assert "<span>Portal Estadual</span>" in rendered
    assert 'href="https://example.org/edital/1"' in rendered
    assert 'rel="noopener noreferrer"' in rendered
    assert ">Edital no PNCP</a>" in rendered


def test_candidate_decision_keeps_action_form_inside_swapped_cell():
    candidate = _make_candidate(id=7, unit="pacote", price=Decimal("24.80"))
    rendered = render_to_string(
        "pricing/_candidate_decision.html",
        {
            "candidate": candidate,
            "decision": "accept",
            "item_unit": "pacote",
            "item_id": 1,
            "expected_price": Decimal("25.00"),
            "estimate": {"counted_candidate_ids": {7}},
            "oob_estimate": None,
        },
        request=RequestFactory().post("/candidates/7/decision/"),
    )
    assert rendered.count("<td") == 1
    assert '<form method="post" action="/candidates/7/decision/"' in rendered
    assert '<input type="hidden" name="expected_price" value="25">' in rendered
    assert '<input type="hidden" name="item_id" value="1">' in rendered
    assert '<span id="candidate-7-accept" tabindex="-1" class="decision-slot">' in rendered
    assert ">Aceitar</button>" not in rendered
    assert (
        '<button type="submit" id="candidate-7-reject" name="decision" value="reject" '
        'hx-post="/candidates/7/decision/">Descartar</button>'
    ) in rendered


def test_template_tags_dispatch_view_context_without_reimplementing_corpus_rules():
    import inspect

    from pricing.search_outcome import SearchOutcome
    from pricing.templatetags.pricing_extras import (
        resolve_empty_notice,
        should_show_partial_corpus_note,
    )

    assert "corpus_info" not in inspect.signature(resolve_empty_notice).parameters
    assert "corpus_info" not in inspect.signature(should_show_partial_corpus_note).parameters
    assert "outcome" not in inspect.signature(should_show_partial_corpus_note).parameters

    assert resolve_empty_notice(SearchOutcome.WINDOW_NOT_COVERED, "janela fora") == {
        "level": "warning",
        "message": "janela fora",
    }
    assert should_show_partial_corpus_note(True) is True
    assert should_show_partial_corpus_note(False) is False


def _level_cases():
    from pricing.search_outcome import SearchOutcome, get_outcome_notice_level

    return [o for o in SearchOutcome if get_outcome_notice_level(o) != "none"]


@pytest.mark.parametrize("outcome", _level_cases(), ids=lambda o: o.value)
def test_screening_renders_expected_css_class_for_each_outcome_level(outcome):
    from pricing.search_outcome import format_outcome_message, get_outcome_notice_level

    expected_class_by_level = {
        "error": "notice notice-error",
        "warning": "notice-warning",
        "empty_state": "empty-state",
    }
    level = get_outcome_notice_level(outcome)
    expected_class = expected_class_by_level[level]
    message = format_outcome_message(
        outcome,
        indexed=0,
        db_count=10,
        date_window=(datetime.date(2025, 11, 24), datetime.date(2026, 11, 24)),
        index_range=(datetime.date(2024, 1, 1), datetime.date(2025, 6, 30)),
    )

    rendered = _render_screening(
        _make_item(),
        candidates=[],
        search_outcome=outcome,
        outcome_message=message,
    )

    assert re.search(
        rf'<p class="[^\"]*\b{re.escape(expected_class)}\b[^\"]*">(?:<small>)?{re.escape(message)}',
        rendered,
    )


def test_screening_candidate_list_container_serializes_decision_posts_with_hx_sync():
    rendered = _render_screening(_make_item(), candidates=[_make_candidate(id=1)])
    tbody_match = re.search(
        r'<tbody\b[^>]*\bhx-sync="this:queue all"[^>]*>(.*?)</tbody>',
        rendered,
        re.S,
    )
    assert tbody_match is not None
    assert 'hx-post="/candidates/1/decision/"' in tbody_match.group(1)


def test_candidate_fragment_strips_html_tags_and_unescapes_entities():
    candidate = _make_candidate(
        description=(
            "GRAMPEADOR DE METAL PARA 30 FOLHAS. "
            "<p>GRAMPEADOR DE METAL PARA 30 FOLHAS (PAPEL DE 75 g/m&sup2;)"
            "<br /> &bull; Descri&ccedil;&atilde;o:   cabo  met&aacute;lico</p>"
        )
    )
    rendered = _render_candidate_fragment(candidate)
    assert (
        '<div class="cand-desc">'
        "GRAMPEADOR DE METAL PARA 30 FOLHAS. GRAMPEADOR DE METAL PARA 30 FOLHAS "
        "(PAPEL DE 75 g/m²) • Descrição: cabo metálico"
        "</div>"
    ) in rendered


def test_candidate_fragment_separates_tag_boundaries_and_collapses_whitespace():
    candidate = _make_candidate(description="folhas<br/>Descrição\n\t <p>Linha 1</p><p>Linha 2</p>")
    rendered = _render_candidate_fragment(candidate)
    assert '<div class="cand-desc">folhas Descrição Linha 1 Linha 2</div>' in rendered


@pytest.mark.parametrize(
    "raw_description",
    [
        "",
        "   \n\t  ",
        "<p>&nbsp;</p>",
        "<br />",
        "<img src=x onerror=alert(1)>",
    ],
)
def test_candidate_fragment_renders_em_dash_when_description_becomes_empty_after_stripping(
    raw_description,
):
    candidate = _make_candidate(description=raw_description)
    rendered = _render_candidate_fragment(candidate)
    assert '<div class="cand-desc">—</div>' in rendered


def test_estimate_panel_renders_discarded_outlier_with_exact_portuguese_text():
    from pricing.estimation import (
        MAD_CRITERION_LABEL,
        MAD_OUTLIER_THRESHOLD,
        CalculationMemo,
        CalculationMemoEntry,
        CalculationPriceStatus,
        CriterionRange,
    )

    discarded = CalculationMemoEntry(
        candidate_id=5,
        agency="Prefeitura de Óbidos",
        date=datetime.date(2026, 4, 1),
        provenance="https://pncp.gov.br/app/editais/00000000000001/2026/5",
        price=Decimal("120.00"),
        status=CalculationPriceStatus.DISCARDED,
        criterion=MAD_CRITERION_LABEL,
        threshold=MAD_OUTLIER_THRESHOLD,
        distance=4.23,
    )
    memo = CalculationMemo(
        entries=(discarded,),
        initial_count=5,
        remaining_count=4,
        mean=Decimal("11.50"),
        median=Decimal("11.50"),
        min=Decimal("10.00"),
        criterion_range=CriterionRange(
            lower=8.15,
            upper=17.67,
            display_lower=Decimal("8.15"),
            display_upper=Decimal("17.67"),
            display_places=2,
        ),
    )
    estimate = {
        "mean": Decimal("11.50"),
        "median": Decimal("11.50"),
        "min": Decimal("10.00"),
        "count": 4,
        "requires_justification": False,
        "calculation_memo": memo,
    }

    rendered = render_to_string("pricing/_estimate_panel.html", {"estimate": estimate})

    assert re.search(r"Preços no cálculo:</strong>\s*4\s*</p>", rendered)
    assert "Faixa do critério: de R$ 8,15 a R$ 17,67" in rendered
    assert "Prefeitura de Óbidos" in rendered
    assert "R$ 120,00" in rendered
    assert "Desconsiderado: fora da faixa do critério (IN 65/2021, art. 6º)" in rendered
    assert "MAD da mediana" not in rendered
    assert "escala:" not in rendered


def test_estimate_panel_renders_flagged_outlier_with_exact_portuguese_text():
    from pricing.estimation import (
        MAD_CRITERION_LABEL,
        MAD_OUTLIER_THRESHOLD,
        CalculationMemo,
        CalculationMemoEntry,
        CalculationPriceStatus,
        CriterionRange,
    )

    flagged = CalculationMemoEntry(
        candidate_id=16,
        agency="Prefeitura Fictícia C",
        date=datetime.date(2026, 5, 14),
        provenance="DEMO-019/2026-04",
        price=Decimal("49.00"),
        status=CalculationPriceStatus.FLAGGED,
        criterion=MAD_CRITERION_LABEL,
        threshold=MAD_OUTLIER_THRESHOLD,
        distance=4.23,
    )
    memo = CalculationMemo(
        entries=(flagged,),
        initial_count=4,
        remaining_count=4,
        mean=Decimal("15.88"),
        median=Decimal("5.00"),
        min=Decimal("4.50"),
        criterion_range=CriterionRange(
            lower=3.62,
            upper=6.89,
            display_lower=Decimal("3.62"),
            display_upper=Decimal("6.89"),
            display_places=2,
        ),
    )
    estimate = {
        "mean": Decimal("15.88"),
        "median": Decimal("5.00"),
        "min": Decimal("4.50"),
        "count": 4,
        "requires_justification": False,
        "calculation_memo": memo,
    }

    rendered = render_to_string("pricing/_estimate_panel.html", {"estimate": estimate})

    assert re.search(r"Preços no cálculo:</strong>\s*4\s*</p>", rendered)
    assert "Faixa do critério: de R$ 3,62 a R$ 6,89" in rendered
    assert "Prefeitura Fictícia C" in rendered
    assert "R$ 49,00" in rendered
    assert (
        "Possível discrepante: fora da faixa do critério. "
        "Com menos de cinco preços, o sistema não descarta sozinho" in rendered
    )
    assert "MAD da mediana" not in rendered
    assert "escala:" not in rendered


def test_estimate_panel_escapes_malicious_agency_in_outlier_notice():
    from pricing.estimation import (
        MAD_CRITERION_LABEL,
        MAD_OUTLIER_THRESHOLD,
        CalculationMemo,
        CalculationMemoEntry,
        CalculationPriceStatus,
    )

    discarded = CalculationMemoEntry(
        candidate_id=5,
        agency="<script>alert(1)</script>",
        date=datetime.date(2026, 4, 1),
        provenance="DEMO-1",
        price=Decimal("120.00"),
        status=CalculationPriceStatus.DISCARDED,
        criterion=MAD_CRITERION_LABEL,
        threshold=MAD_OUTLIER_THRESHOLD,
        distance=4.2,
    )
    memo = CalculationMemo(
        entries=(discarded,),
        initial_count=5,
        remaining_count=4,
        mean=Decimal("11.50"),
        median=Decimal("11.50"),
        min=Decimal("10.00"),
    )
    estimate = {
        "mean": Decimal("11.50"),
        "median": Decimal("11.50"),
        "min": Decimal("10.00"),
        "count": 4,
        "requires_justification": False,
        "calculation_memo": memo,
    }

    rendered = render_to_string("pricing/_estimate_panel.html", {"estimate": estimate})

    assert "<script>alert(1)</script>" not in rendered
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in rendered


def test_candidate_fragment_renders_preco_discrepante_for_mad_discarded_accepted_candidate():
    candidate = _make_candidate(id=5, unit="pacote")
    estimate = {"counted_candidate_ids": set(), "discarded_candidate_ids": {5}}
    rendered = render_to_string(
        "pricing/_candidate.html",
        {"candidate": candidate, "decision": "accept", "estimate": estimate},
    )
    assert "fora do cálculo: preço discrepante" in rendered
    assert "unidade diferente" not in rendered
    assert "Aceito" not in rendered


def test_candidate_fragment_renders_aceito_for_flagged_accepted_candidate():
    candidate = _make_candidate(id=16, unit="caixa")
    estimate = {
        "counted_candidate_ids": {16},
        "discarded_candidate_ids": set(),
        "flagged_candidate_ids": {16},
    }
    rendered = render_to_string(
        "pricing/_candidate.html",
        {"candidate": candidate, "decision": "accept", "estimate": estimate},
    )
    assert "Aceito" in rendered
    assert "fora do cálculo" not in rendered


def test_estimate_panel_renders_criterion_range_without_scale_label_for_mad_and_floor():
    from pricing.estimation import CalculationMemo, CriterionRange, MadScaleSource

    for source in (MadScaleSource.MAD, MadScaleSource.FLOOR):
        memo = CalculationMemo(
            entries=(),
            initial_count=5,
            remaining_count=5,
            mean=Decimal("10.00"),
            median=Decimal("10.00"),
            min=Decimal("8.00"),
            scale_source=source,
            scale=0.07438118377140325,
            criterion_range=CriterionRange(
                lower=8.00,
                upper=12.50,
                display_lower=Decimal("8.00"),
                display_upper=Decimal("12.50"),
                display_places=2,
            ),
        )
        estimate = {
            "mean": Decimal("10.00"),
            "median": Decimal("10.00"),
            "min": Decimal("8.00"),
            "count": 5,
            "requires_justification": False,
            "calculation_memo": memo,
        }

        rendered = render_to_string("pricing/_estimate_panel.html", {"estimate": estimate})

        assert "Faixa do critério: de R$ 8,00 a R$ 12,50" in rendered
        assert "escala:" not in rendered


def test_estimate_panel_omits_criterion_range_when_none():
    from pricing.estimation import CalculationMemo

    memo = CalculationMemo(
        entries=(),
        initial_count=2,
        remaining_count=2,
        mean=Decimal("15.00"),
        median=Decimal("15.00"),
        min=Decimal("10.00"),
        criterion_range=None,
    )
    estimate = {
        "mean": Decimal("15.00"),
        "median": Decimal("15.00"),
        "min": Decimal("10.00"),
        "count": 2,
        "requires_justification": True,
        "calculation_memo": memo,
    }

    rendered = render_to_string("pricing/_estimate_panel.html", {"estimate": estimate})

    assert "Faixa do critério" not in rendered
    assert "escala:" not in rendered


def test_candidate_decision_renders_oob_cells_for_other_accepted_candidates_before_panel():
    primary = _make_candidate(id=10, unit="pacote", price=Decimal("12.00"))
    other_ok = _make_candidate(id=11, unit="pacote", price=Decimal("12.00"))
    other_discarded = _make_candidate(id=16, unit="pacote", price=Decimal("16.00"))
    estimate = {
        "mean": Decimal("12.00"),
        "median": Decimal("12.00"),
        "min": Decimal("10.00"),
        "count": 7,
        "requires_justification": False,
        "counted_candidate_ids": {10, 11},
        "discarded_candidate_ids": {16},
    }
    rendered = render_to_string(
        "pricing/_candidate_decision.html",
        {
            "candidate": primary,
            "decision": "accept",
            "item_unit": "pacote",
            "item_id": 1,
            "expected_price": Decimal("12.00"),
            "estimate": estimate,
            "oob_estimate": estimate,
            "oob_candidates": [other_ok, other_discarded],
        },
        request=RequestFactory().post("/candidates/10/decision/"),
    )

    assert rendered.lstrip().startswith('<td id="candidate-10-decision">')
    assert re.search(r'<template><span id="candidate-11-accept"[^>]* hx-swap-oob="true">', rendered)

    oob_16_match = re.search(
        r'<template><span id="candidate-16-accept"[^>]* hx-swap-oob="true">(.*?)</template>',
        rendered,
        re.S,
    )
    assert oob_16_match is not None
    oob_16_html = oob_16_match.group(1)
    assert "fora do cálculo: preço discrepante" in oob_16_html
    assert "Aceito" not in oob_16_html
    assert "<form" not in oob_16_html

    assert rendered.find('id="candidate-16-accept"') < rendered.find('id="estimate-panel"')


def test_estimate_panel_renders_inward_rounded_criterion_range_matching_included_prices():
    from pricing.candidates import Candidate
    from pricing.estimation import build_calculation_memo, requires_justification

    def _cands(prices: list[Decimal]) -> list[Candidate]:
        return [
            Candidate(
                id=idx + 1,
                description="Item",
                unit="unidade",
                quantity=Decimal("1"),
                agency=f"Órgão {idx + 1}",
                date=datetime.date(2026, 5, idx + 1),
                provenance=f"DEMO-{idx + 1}",
                awarded_unit_price=price,
            )
            for idx, price in enumerate(prices)
        ]

    def _panel_for(prices: list[Decimal]) -> str:
        memo = build_calculation_memo(_cands(prices))
        remaining = [e.price for e in memo.remaining_entries]
        estimate = {
            "mean": memo.mean,
            "median": memo.median,
            "min": memo.min,
            "count": memo.remaining_count,
            "requires_justification": requires_justification(remaining),
            "calculation_memo": memo,
        }
        return render_to_string("pricing/_estimate_panel.html", {"estimate": estimate})

    html_out = _panel_for(
        [
            Decimal("16.17"),
            Decimal("23.26"),
            Decimal("26.17"),
            Decimal("48.82"),
            Decimal("222.75"),
        ]
    )
    assert "Faixa do critério: de R$ 3,08 a R$ 222,74" in html_out
    assert "de R$ 3,07 a R$ 222,75" not in html_out
    assert "R$ 222,75" in html_out
    assert "Desconsiderado: fora da faixa do critério" in html_out

    html_in = _panel_for(
        [
            Decimal("16.17"),
            Decimal("23.26"),
            Decimal("26.17"),
            Decimal("48.82"),
            Decimal("222.74"),
        ]
    )
    assert "Faixa do critério: de R$ 3,08 a R$ 222,74" in html_in
    assert "Desconsiderado" not in html_in

    html_low_in = _panel_for(
        [Decimal("5.34"), Decimal("10.00"), Decimal("12.00"), Decimal("14.00"), Decimal("16.00")]
    )
    assert "Faixa do critério: de R$ 5,34 a R$ 26,99" in html_low_in
    assert "Desconsiderado" not in html_low_in

    html_low_out = _panel_for(
        [Decimal("5.33"), Decimal("10.00"), Decimal("12.00"), Decimal("14.00"), Decimal("16.00")]
    )
    assert "Faixa do critério: de R$ 5,34 a R$ 26,99" in html_low_out
    assert "R$ 5,33" in html_low_out
    assert "Desconsiderado: fora da faixa do critério" in html_low_out

    html_floor = _panel_for(
        [Decimal("10.00"), Decimal("10.00"), Decimal("10.00"), Decimal("12.00"), Decimal("15.00")]
    )
    assert "Faixa do critério: de R$ 8,00 a R$ 12,50" in html_floor


@pytest.mark.parametrize(
    ("median_price", "expected_range"),
    [
        (Decimal("0.001"), "de R$ 0,001 a R$ 0,001"),
        (Decimal("0.002"), "de R$ 0,002 a R$ 0,002"),
        (Decimal("0.003"), "de R$ 0,003 a R$ 0,003"),
        (Decimal("0.004"), "de R$ 0,004 a R$ 0,005"),
    ],
)
def test_estimate_panel_shows_the_criterion_range_on_the_item_grid_for_sub_centavo_prices(
    median_price, expected_range
):
    from pricing.candidates import Candidate
    from pricing.estimation import build_calculation_memo, requires_justification

    candidates = [
        Candidate(
            id=idx + 1,
            description="Item",
            unit="unidade",
            quantity=Decimal("1"),
            agency=f"Órgão {idx + 1}",
            date=datetime.date(2026, 5, idx + 1),
            provenance=f"DEMO-{idx + 1}",
            awarded_unit_price=median_price,
        )
        for idx in range(3)
    ]
    memo = build_calculation_memo(candidates)
    assert memo.criterion_range is not None
    assert memo.criterion_range.display_places == 3

    estimate = {
        "mean": memo.mean,
        "median": memo.median,
        "min": memo.min,
        "count": memo.remaining_count,
        "requires_justification": requires_justification([e.price for e in memo.remaining_entries]),
        "calculation_memo": memo,
    }
    rendered = render_to_string("pricing/_estimate_panel.html", {"estimate": estimate})

    assert f"Faixa do critério: {expected_range}" in rendered


def test_candidate_decision_and_disregard_oob_wrap_panel_inside_template_after_td():
    from pricing.estimation import CalculationMemo, CalculationMemoEntry, CalculationPriceStatus

    primary = _make_candidate(id=10, unit="pacote", price=Decimal("12.00"))
    other = _make_candidate(id=11, unit="pacote", price=Decimal("12.00"))
    flagged = CalculationMemoEntry(
        candidate_id=10,
        agency="Prefeitura A",
        date=datetime.date(2026, 5, 1),
        provenance="DEMO-1",
        price=Decimal("50.00"),
        status=CalculationPriceStatus.FLAGGED,
    )
    memo = CalculationMemo(
        entries=(flagged,),
        initial_count=4,
        remaining_count=4,
        mean=Decimal("20.00"),
        median=Decimal("10.00"),
        min=Decimal("10.00"),
    )
    estimate = {
        "mean": Decimal("20.00"),
        "median": Decimal("10.00"),
        "min": Decimal("10.00"),
        "count": 4,
        "requires_justification": False,
        "counted_candidate_ids": {10, 11},
        "flagged_candidate_ids": {10},
        "calculation_memo": memo,
        "estimation_method_choices": [("mean", "Média")],
    }
    decision_html = render_to_string(
        "pricing/_candidate_decision.html",
        {
            "candidate": primary,
            "decision": "accept",
            "item_unit": "pacote",
            "item_id": 1,
            "estimate": estimate,
            "oob_estimate": estimate,
            "oob_candidates": [other],
        },
        request=RequestFactory().post("/candidates/10/decision/"),
    )
    assert_leading_td_oob_forms_wrapped_in_template(decision_html)

    disregard_html = render_to_string(
        "pricing/_disregard_oob.html",
        {
            "candidate": primary,
            "decision": "accept",
            "item_unit": "pacote",
            "item_id": 1,
            "estimate": estimate,
        },
        request=RequestFactory().post("/items/1/candidates/10/disregard/"),
    )
    assert_leading_td_oob_forms_wrapped_in_template(disregard_html)
