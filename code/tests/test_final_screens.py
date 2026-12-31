"""Behaviour of the screens frozen for the R3 session and the field test (decided 27/12/2026)."""

import datetime
import json
import re
from decimal import Decimal
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from django.contrib.staticfiles import finders
from django.core.cache import cache
from django.test import Client, RequestFactory
from django.urls import reverse
from django.views.defaults import server_error
from quotation_map_factories import closed_procurement

from pricing import views
from pricing.estimation import EstimationMethod
from pricing.issuance import issue_quotation_map
from pricing.models import PriceSurvey, ScreeningDecision
from procurement.models import Procurement, RequestedItem
from tests.test_out_of_list_accepted import _make_item, _make_public_item, _serve

pytestmark = pytest.mark.django_db


def _set_method(procurement, method: str) -> None:
    PriceSurvey.record(procurement, estimation_method=method, methodology_justification="")


def _get(client, name: str, *args, **params) -> str:
    response = client.get(reverse(name, args=args), params)
    assert response.status_code == 200
    return " ".join(response.content.decode().split())


def _between(html: str, start: str, end: str) -> str:
    match = re.search(rf"{start}.*?{end}", html, re.S)
    assert match is not None, f"no {start} in the page"
    return match.group(0)


def _header(html: str) -> str:
    return _between(html, "<header", "</header>")


def _decision(html: str, candidate_id: int) -> str:
    return _between(html, f'<td id="candidate-{candidate_id}-decision"', "</td>")


# --- Screening: the item band ---------------------------------------------------------------


def test_the_item_stays_in_the_header_band_with_its_position_and_whole_specification(
    client, monkeypatch
):
    procurement = Procurement.objects.create(title="Material de expediente")
    _make_item(procurement=procurement)
    item = _make_item(
        procurement=procurement,
        short_description="Papel sulfite",
        description="Papel sulfite A4 branco, resma com 500 folhas",
    )
    _make_item(procurement=procurement)
    _serve(monkeypatch, [])

    band = _header(_get(client, "pricing:screening", item.id))

    assert "Item 2 de 3" in band
    assert re.search(r"<h1[^>]*>Papel sulfite</h1>", band)
    assert "A4 branco, resma com 500 folhas" in band
    assert "<strong>10</strong> PACOTE" in band
    assert '<form method="get"' in band
    assert 'id="query"' in band and 'id="expected_price"' in band


def test_an_item_without_a_name_uses_its_description_as_the_heading(client, monkeypatch):
    item = _make_item(short_description="", description="Caneta esferográfica azul")
    _serve(monkeypatch, [])

    band = _header(_get(client, "pricing:screening", item.id))

    assert re.search(r"<h1[^>]*>Caneta esferográfica azul</h1>", band)
    # the heading, its whole name in the title attribute, the description, and the search field
    assert band.count("Caneta esferográfica azul") == 4


def test_the_link_back_to_the_item_text_shows_only_after_a_rewritten_search(client, monkeypatch):
    item = _make_item()
    _serve(monkeypatch, [])

    assert "Voltar ao texto do item" not in _get(client, "pricing:screening", item.id)
    rewritten = _get(client, "pricing:screening", item.id, query="papel A4 75 g")
    assert "Voltar ao texto do item" in rewritten


# --- Screening: the decision cell -----------------------------------------------------------


def test_the_stamp_takes_the_place_of_the_used_button(client, monkeypatch):
    item = _make_item()
    undecided, accepted, rejected = (_make_public_item(pk) for pk in (8101, 8102, 8103))
    _serve(monkeypatch, [undecided, accepted, rejected])
    ScreeningDecision.record(item=item, candidate_id=8102, decision="accept")
    ScreeningDecision.record(item=item, candidate_id=8103, decision="reject")

    html = _get(client, "pricing:screening", item.id)

    cell = _decision(html, 8101)
    assert ">Aceitar</button>" in cell and ">Descartar</button>" in cell
    assert "stamp" not in cell

    cell = _decision(html, 8102)
    assert re.search(
        r'<span id="candidate-8102-accept" tabindex="-1"[^>]*><span class="stamp [^>]*>Aceito<',
        cell,
    )
    assert "Aceitar</button>" not in cell and ">Descartar</button>" in cell

    cell = _decision(html, 8103)
    assert re.search(
        r'<span id="candidate-8103-reject" tabindex="-1"[^>]*><span class="stamp [^>]*>Descartado<',
        cell,
    )
    assert "Descartar</button>" not in cell and ">Aceitar</button>" in cell
    assert cell.index(">Aceitar</button>") < cell.index(">Descartado<")


def test_a_price_left_out_of_the_calculation_says_why_and_can_only_be_rejected(client, monkeypatch):
    item = _make_item(unit="CAT:PCT")
    other_unit = _make_public_item(8111, unit="caixa")
    _serve(monkeypatch, [other_unit])
    ScreeningDecision.record(item=item, candidate_id=8111, decision="accept")

    cell = _decision(_get(client, "pricing:screening", item.id), 8111)

    assert "fora do cálculo: unidade diferente" in cell
    assert "Aceitar</button>" not in cell and ">Descartar</button>" in cell


def test_the_answer_to_a_decision_leaves_the_buttons_of_the_other_prices_alone(client, monkeypatch):
    """HTMX drops the click that waits in the queue when its button leaves the page."""
    item = _make_item()
    candidates = [_make_public_item(8115 + i, awarded=f"{20 + i}.00") for i in range(3)]
    _serve(monkeypatch, candidates[:2])
    for candidate in candidates:
        ScreeningDecision.record(item=item, candidate_id=candidate.id, decision="accept")

    answer = client.post(
        reverse("pricing:decide", args=[8115]), {"decision": "reject", "item_id": item.id}
    ).content.decode()

    assert re.findall(r'<button[^>]* id="([^"]*candidate-[^"]+)"', answer) == [
        "candidate-8115-accept"
    ]
    for other in ("candidate-8116", "out-of-list-candidate-8117"):
        slot = _between(answer, f'<template><span id="{other}-accept"', "</template>")
        assert 'hx-swap-oob="true"' in slot
        assert ">Aceito<" in slot


def test_each_button_sends_its_own_decision(client, monkeypatch):
    item = _make_item()
    _serve(monkeypatch, [_make_public_item(8118)])

    cell = _decision(_get(client, "pricing:screening", item.id), 8118)

    url = reverse("pricing:decide", args=[8118])
    form = _between(cell, "<form", ">")
    assert f'action="{url}"' in form and "hx-post" not in form
    for decision in ("accept", "reject"):
        button = _between(cell, f'<button type="submit" id="candidate-8118-{decision}"', ">")
        assert f'name="decision" value="{decision}"' in button and f'hx-post="{url}"' in button


# --- Screening: prices, proximity and period ------------------------------------------------


def test_a_whole_price_shows_its_cents(client, monkeypatch):
    item = _make_item()
    _serve(monkeypatch, [_make_public_item(8121, awarded="219.00")])

    assert '<td class="col-price num">219,00</td>' in _get(client, "pricing:screening", item.id)


def test_proximity_shows_only_with_an_expected_price_and_apart_from_similarity(client, monkeypatch):
    item = _make_item()
    _serve(monkeypatch, [_make_public_item(8131, awarded="30.00")])

    without = _get(client, "pricing:screening", item.id)
    assert "Proximidade de valor" not in without
    assert "Semelhança" in without

    with_price = _get(client, "pricing:screening", item.id, expected_price="20")
    assert "Proximidade de valor" in with_price
    assert '<td class="col-similarity num">0,90</td>' in with_price
    assert '<span class="price-gap">1,50× acima</span>' in with_price


def _corpus(monkeypatch, start: datetime.date, end: datetime.date, **kwargs) -> None:
    monkeypatch.setattr(
        views,
        "corpus_info_function",
        lambda: views.CorpusInfo(5, start, end, is_partial=False, db_items_count=5, **kwargs),
    )


def test_the_period_line_ends_on_the_last_day_the_base_has(client, monkeypatch):
    item = _make_item()
    _serve(monkeypatch, [_make_public_item(8141), _make_public_item(8142)])
    window_start, window_end = views.get_screening_date_window()
    last_day = window_end - datetime.timedelta(days=3)
    _corpus(monkeypatch, window_start - datetime.timedelta(days=30), last_day)

    html = _get(client, "pricing:screening", item.id)

    assert (
        "Os 2 preços mais parecidos, em compras publicadas no PNCP de "
        f"{window_start:%d/%m/%Y} a {last_day:%d/%m/%Y}."
    ) in html
    assert "Período pesquisado" not in html
    assert "Busca em base parcial" not in html


@pytest.mark.parametrize(("lag_days", "partial"), [(1, False), (7, False), (8, True)])
def test_the_base_counts_as_partial_only_after_a_week_without_new_days(lag_days, partial):
    end = datetime.date(2026, 11, 24)
    client = MagicMock()
    client.collection_exists.return_value = True
    client.count.return_value.count = 10
    first, last = MagicMock(), MagicMock()
    first.payload = {"published_on": "2025-11-24"}
    last.payload = {"published_on": (end - datetime.timedelta(days=lag_days)).isoformat()}
    client.scroll.side_effect = [([first], None), ([last], None)]
    model = MagicMock()
    model.name = f"lag-{lag_days}"
    model.revision = "rev1"
    cache.set("corpus_db_items_count", 10, 300)

    info = views.get_corpus_info(client=client, model=model, reference_date=end)

    assert info.is_partial is partial


# --- Screening: the calculation panel -------------------------------------------------------


def _panel(html: str) -> str:
    return _between(html, '<section id="estimate-panel"', "</section>")


def test_the_panel_leads_with_the_estimate_and_keeps_the_method_form_closed(client, monkeypatch):
    item = _make_item()
    candidates = [_make_public_item(8150 + i, awarded=f"{20 + i}.00") for i in range(3)]
    _serve(monkeypatch, candidates)
    _set_method(item.procurement, EstimationMethod.MEDIAN)
    for candidate in candidates:
        ScreeningDecision.record(item=item, candidate_id=candidate.id, decision="accept")

    panel = _panel(_get(client, "pricing:screening", item.id))

    assert '<p class="estimate-value num">R$ 21,00</p>' in panel
    assert "Mediana, método da pesquisa" in panel
    assert '<details class="item-method">' in panel
    assert panel.index("estimate-value") < panel.index("Preços no cálculo")

    client.post(
        reverse("pricing:item_method", args=[item.id]),
        {"estimation_method": "min", "method_justification": ""},
    )
    panel = _panel(_get(client, "pricing:screening", item.id))
    assert "Menor valor, método deste item" in panel
    assert '<details class="item-method" open>' in panel


def test_the_panel_says_when_the_method_is_still_to_be_chosen(client, monkeypatch):
    item = _make_item()
    _serve(monkeypatch, [_make_public_item(8161)])
    ScreeningDecision.record(item=item, candidate_id=8161, decision="accept")

    panel = _panel(_get(client, "pricing:screening", item.id))

    assert "Falta escolher o método na página do processo." in panel
    assert '<details class="sample-justification">' in panel


# --- Process page ---------------------------------------------------------------------------


def test_the_add_item_form_closes_once_the_research_starts(client):
    procurement = Procurement.objects.create(title="Material de expediente")
    url = reverse("procurement:detail", args=[procurement.id])
    open_form = '<details id="add-item" class="paper-card add-item" open>'
    closed_form = '<details id="add-item" class="paper-card add-item">'

    assert open_form in client.get(url).content.decode()
    RequestedItem.objects.create(
        procurement=procurement, description="Papel", quantity=Decimal("1"), unit="CAT:UN"
    )
    assert open_form in client.get(url).content.decode()

    PriceSurvey.record_started(procurement)
    assert closed_form in client.get(url).content.decode()
    assert open_form in client.post(url, {"description": ""}).content.decode()


def test_the_band_counts_the_items_that_have_a_price(client, monkeypatch):
    item = _make_item()
    _make_item(procurement=item.procurement)
    _set_method(item.procurement, EstimationMethod.MEAN)
    _make_public_item(8171)
    ScreeningDecision.record(item=item, candidate_id=8171, decision="accept")

    band = _header(_get(client, "procurement:detail", item.procurement_id))

    assert "1 de 2 itens com preço" in band
    assert 'href="#add-item"' in band


def test_what_the_map_still_needs_is_a_list_that_links_to_each_item(client):
    procurement = Procurement.objects.create(title="Material de expediente")
    pen = _make_item(procurement=procurement, short_description="Caneta azul")
    folder = _make_item(procurement=procurement, short_description="Pasta suspensa")
    PriceSurvey.record_started(procurement)
    _set_method(procurement, EstimationMethod.MEAN)

    html = _get(client, "procurement:detail", procurement.id)
    section = _between(html, '<section id="quotation-map"', "</section>")

    assert "Sem condição de emitir" not in section
    entries = re.findall(r"<li>(.*?)</li>", _between(section, "<ul", "</ul>"))
    texts = [re.sub(r"<[^>]+>", "", entry).strip() for entry in entries]
    assert texts == [
        "Justificativa da metodologia ausente",
        "Nenhum preço no cálculo: Caneta azul, Pasta suspensa",
        "Pesquisa ainda não encerrada",
    ]
    for item in (pen, folder):
        assert f'<a href="{reverse("pricing:screening", args=[item.id])}">' in entries[1]


def test_the_item_button_says_what_there_is_to_do(client):
    item = _make_item()
    done = _make_item(procurement=item.procurement)
    _set_method(item.procurement, EstimationMethod.MEAN)
    _make_public_item(8181)
    ScreeningDecision.record(item=done, candidate_id=8181, decision="accept")

    html = _get(client, "procurement:detail", item.procurement_id)

    assert 'aria-label="Escolher preços do item 1">Escolher preços</a>' in html
    assert 'aria-label="Rever preços do item 2">Rever preços</a>' in html


def test_prices_already_chosen_show_before_the_method_is_picked(client):
    item = _make_item()
    _make_item(procurement=item.procurement)
    for pk in (8191, 8192):
        _make_public_item(pk)
        ScreeningDecision.record(item=item, candidate_id=pk, decision="accept")

    html = _get(client, "procurement:detail", item.procurement_id)
    chosen, untouched = re.findall(r'<tr id="item-.*?</tr>', html, re.S)

    assert "1 de 2 itens com preço" in _header(html)
    assert "2 preços no cálculo" in chosen
    assert "a pesquisar" not in chosen
    assert ">Rever preços</a>" in chosen
    assert "Método não escolhido" in chosen
    assert "a pesquisar" in untouched
    assert ">Escolher preços</a>" in untouched


def test_a_survey_without_a_method_asks_for_it_once(client):
    procurement = Procurement.objects.create(title="Material de expediente")
    _make_item(procurement=procurement, short_description="Caneta azul")
    _make_item(procurement=procurement, short_description="Pasta suspensa")
    PriceSurvey.record_started(procurement)

    html = _get(client, "procurement:detail", procurement.id)
    section = _between(html, '<section id="quotation-map"', "</section>")

    assert "<li>Método não escolhido</li>" in section
    _set_method(procurement, EstimationMethod.MEAN)
    html = _get(client, "procurement:detail", procurement.id)
    assert "Método não escolhido" not in html


def test_the_survey_card_says_when_the_closing_button_appears(client):
    item = _make_item()
    PriceSurvey.record_started(item.procurement)

    html = _get(client, "procurement:detail", item.procurement_id)
    card = _between(html, '<section id="price-survey"', "</section>")

    assert "O botão para fechar a pesquisa aparece aqui quando não faltar nada." in card
    assert "Encerrar pesquisa</button>" not in card


def _survey_ready_to_close() -> Procurement:
    item = _make_item()
    PriceSurvey.record_started(item.procurement)
    PriceSurvey.record(
        item.procurement,
        estimation_method=EstimationMethod.MEAN,
        methodology_justification="Média dos preços públicos.",
    )
    for pk in (8201, 8202, 8203):
        _make_public_item(pk)
        ScreeningDecision.record(item=item, candidate_id=pk, decision="accept")
    return item.procurement


def test_closing_saves_what_is_on_the_form(client):
    procurement = _survey_ready_to_close()
    close_url = reverse("pricing:close_survey", args=[procurement.id])

    html = _get(client, "procurement:detail", procurement.id)
    form = _between(html, '<section id="price-survey".*?<form', "</form>")
    assert re.search(
        rf'<button[^>]* formaction="{close_url}"[^>]*>Encerrar pesquisa</button>', form
    )
    assert "O botão para fechar" not in html

    client.post(
        close_url,
        {"estimation_method": "median", "methodology_justification": "Mediana, há dispersão."},
    )

    survey = PriceSurvey.objects.get(procurement=procurement)
    assert survey.closed_at is not None
    assert survey.estimation_method == EstimationMethod.MEDIAN
    assert survey.methodology_justification == "Mediana, há dispersão."


def test_a_refused_closing_does_not_save_the_form_either(client):
    procurement = _survey_ready_to_close()

    response = client.post(
        reverse("pricing:close_survey", args=[procurement.id]),
        {"estimation_method": "median", "methodology_justification": "  "},
    )

    survey = PriceSurvey.objects.get(procurement=procurement)
    assert response.status_code == 400
    assert survey.closed_at is None
    assert survey.estimation_method == EstimationMethod.MEAN
    assert survey.methodology_justification == "Média dos preços públicos."
    # The page goes back to the saved text, so the reason has to be said here.
    assert "<li>Justificativa da metodologia ausente</li>" in response.content.decode()


def test_closing_again_changes_nothing(client):
    procurement = _survey_ready_to_close()
    close_url = reverse("pricing:close_survey", args=[procurement.id])
    client.post(close_url)

    client.post(close_url, {"estimation_method": "median", "methodology_justification": "Outra."})

    survey = PriceSurvey.objects.get(procurement=procurement)
    assert survey.estimation_method == EstimationMethod.MEAN


# --- Process list and home ------------------------------------------------------------------


def test_the_list_shows_the_situation_of_each_survey(client, django_user_model):
    waiting = Procurement.objects.create(title="Sem pesquisa")
    running = Procurement.objects.create(title="Em curso")
    PriceSurvey.record_started(running)
    closed = closed_procurement()
    issued = closed_procurement()
    issue_quotation_map(
        issued.id,
        user=django_user_model.objects.create_user("emissor"),
        research_responsible="Servidora Fictícia",
        render_pdf=lambda document: b"%PDF",
    )

    html = _get(client, "procurement:list")

    situations = {
        int(pk): text
        for pk, text in re.findall(
            r'href="/procurements/(\d+)/".*?<td class="col-situation">(.*?)</td>', html
        )
    }
    assert situations == {
        waiting.id: "Não iniciada",
        running.id: "Em andamento",
        closed.id: "Encerrada",
        issued.id: "Mapa emitido",
    }


def test_the_list_situation_costs_the_same_number_of_queries_for_any_number_of_rows(
    client, django_assert_max_num_queries
):
    for number in range(6):
        PriceSurvey.record_started(Procurement.objects.create(title=f"Processo {number}"))
    with django_assert_max_num_queries(6):
        client.get(reverse("procurement:list"))


def test_the_first_page_is_the_process_list(client):
    response = client.get("/")

    assert response.status_code == 302
    assert response.headers["Location"] == reverse("procurement:list")


# --- Visual identity ------------------------------------------------------------------------


def test_the_typeface_is_served_by_the_system_and_no_page_loads_a_remote_one():
    css = Path(finders.find("css/app.css")).read_text(encoding="utf-8")

    sources = re.findall(r'url\("([^"]+)"\)', css)
    assert sources and all(source.startswith("../vendor/archivo/") for source in sources)
    for source in sources:
        assert finders.find(source.removeprefix("../")), source
    assert finders.find("vendor/archivo/OFL.txt")


def test_decision_colours_do_not_depend_on_a_swap_of_the_whole_row():
    """HTMX swaps only the decision cell, so the row takes its colour from the stamp inside it."""
    css = Path(finders.find("css/app.css")).read_text(encoding="utf-8")

    assert "tr:has(.stamp-accepted)" in css
    assert "tr:has(.stamp-rejected)" in css


# --- When something goes wrong --------------------------------------------------------------


def test_a_refused_map_is_a_page_with_the_reasons_and_the_way_back(client):
    procurement = closed_procurement(incomplete_candidate=2)

    response = client.post(
        reverse("pricing:issue_quotation_map", args=[procurement.id]),
        {"research_responsible": "Servidora de teste"},
    )
    html = " ".join(response.content.decode().split())

    assert response.status_code == 400
    assert re.search(r"<h1[^>]*>O mapa não foi emitido</h1>", html)
    reasons = re.findall(r"<li>(.*?)</li>", _between(html, '<ul class="refusal-reasons"', "</ul>"))
    assert reasons[0] == "Há preço sem procedência: o mapa inteiro não foi emitido."
    assert "Ação: descartar o candidato na triagem." in reasons[1]
    assert f'href="{reverse("procurement:detail", args=[procurement.id])}"' in _header(html)


def test_a_refused_closing_is_a_page_with_the_reason_and_the_way_back(client):
    item = _make_item()
    PriceSurvey.record_started(item.procurement)

    response = client.post(reverse("pricing:close_survey", args=[item.procurement_id]))
    html = " ".join(response.content.decode().split())

    assert response.status_code == 400
    assert re.search(r"<h1[^>]*>A pesquisa não foi encerrada</h1>", html)
    reasons = re.findall(r"<li>(.*?)</li>", _between(html, '<ul class="refusal-reasons">', "</ul>"))
    assert reasons[0] == "Justificativa da metodologia ausente"
    assert all(reason.startswith("Item 1 (") for reason in reasons[1:])
    assert len(reasons) > 1
    assert "encerrada" not in " ".join(reasons)
    assert f'href="{reverse("procurement:detail", args=[item.procurement_id])}"' in _header(html)


def test_a_missing_page_is_in_portuguese_with_the_way_back(client):
    response = client.get("/procurements/999999/")
    html = response.content.decode()

    assert response.status_code == 404
    assert "Página não encontrada" in html
    assert f'href="{reverse("procurement:list")}"' in html


def test_a_form_left_open_too_long_is_explained_in_portuguese(django_user_model):
    procurement = Procurement.objects.create(title="Material de expediente")
    strict = Client(enforce_csrf_checks=True)
    strict.force_login(django_user_model.objects.create(username="sem-token"))

    response = strict.post(reverse("pricing:close_survey", args=[procurement.id]))
    html = response.content.decode()

    assert response.status_code == 403
    assert "Nada foi gravado" in html
    assert f'href="{reverse("procurement:list")}"' in html


def test_the_failure_page_renders_without_a_request():
    html = server_error(RequestFactory().get("/")).content.decode()

    assert "O sistema falhou" in html
    assert 'href="/"' in html


def test_the_screening_page_warns_when_an_action_gets_no_answer(client, monkeypatch):
    item = _make_item()
    _serve(monkeypatch, [])

    html = _get(client, "pricing:screening", item.id)

    assert re.search(r'<p id="action-failed"[^>]* role="alert"[^>]* hidden>', html)
    assert "js/failed_action.js" in html
    assert '"timeout": 20000' in html
    script = Path(finders.find("js/failed_action.js")).read_text()
    for failure in ("htmx:responseError", "htmx:sendError", "htmx:timeout"):
        assert failure in script


def test_every_answer_that_repaints_the_panel_says_when_it_read_the_data(client, monkeypatch):
    item = _make_item()
    _set_method(item.procurement, EstimationMethod.MEAN)
    for pk, price in ((8211, "26.50"), (8212, "26.90"), (8213, "61.00")):
        _make_public_item(pk, awarded=price)

    def read_at(name, *args, **data) -> int:
        response = client.post(reverse(name, args=args), data)
        assert response.status_code == 200, response.content.decode()
        assert 'id="estimate-panel"' in response.content.decode()
        return int(response["X-Read-At"])

    answers = [
        read_at("pricing:decide", pk, decision="accept", item_id=item.id)
        for pk in (8211, 8212, 8213)
    ]
    answers.append(read_at("pricing:disregard", item.id, 8213, justification="Outra linha."))
    answers.append(read_at("pricing:disregard", item.id, 8213, action="restore"))
    answers.append(read_at("pricing:item_method", item.id, estimation_method="median"))
    answers.append(
        read_at("pricing:sample_justification", item.id, sample_justification="Só três.")
    )

    assert answers == sorted(set(answers))
    # The browser keeps it as a float: past 2**53 two answers could look simultaneous.
    assert answers[-1] < 2**53


def test_the_screening_page_orders_the_answers_and_keeps_what_was_typed(client, monkeypatch):
    item = _make_item()
    _serve(monkeypatch, [])

    html = _get(client, "pricing:screening", item.id)

    assert "js/panel_updates.js" in html
    script = Path(finders.find("js/panel_updates.js")).read_text()
    for event in ("htmx:beforeSwap", "htmx:oobBeforeSwap", "htmx:oobAfterSwap"):
        assert event in script
    # HTMX gives the focus back after the repaint only to elements that have an id.
    for button in re.findall(
        r"<button[^>]*>", _between(html, '<section id="estimate-panel"', "</section>")
    ):
        assert " id=" in button


def test_an_answer_finds_its_place_after_its_own_form_was_repainted(client, monkeypatch):
    """Another answer can repaint the form or the button whose answer is still on its way.

    HTMX then speaks only to the removed form. The page is the target of the panel forms, so the
    answer still reaches the scripts, which look for the panel in the page.
    """
    item = _make_item()
    _serve(monkeypatch, [])

    html = _get(client, "pricing:screening", item.id)

    assert re.search(r'<section id="estimate-panel"[^>]* hx-target="body"', html)
    updates = Path(finders.find("js/panel_updates.js")).read_text()
    assert "!sender.isConnected" in updates
    assert "htmx.swap(answer.target" in updates
    failures = Path(finders.find("js/failed_action.js")).read_text()
    assert "event.detail.elt.addEventListener(failure, show)" in failures


def test_a_repeated_click_on_a_waiting_price_does_not_stop_the_line(client, monkeypatch):
    item = _make_item()
    _serve(monkeypatch, [])

    html = _get(client, "pricing:screening", item.id)

    assert "js/one_decision_per_price.js" in html
    script = Path(finders.find("js/one_decision_per_price.js")).read_text()
    assert "button[name=decision]" in script
    # The price that waits its turn fades too, so the click is seen before it is sent.
    assert "is-waiting" in script
    assert "form.is-waiting button" in Path(finders.find("css/app.css")).read_text()


def test_a_waiting_button_is_not_replaced_by_the_answer_of_another_price(client, monkeypatch):
    """The answer of an accepted price was lost, so the page still shows its button. The person
    clicks it again, and the answer of another price brings its stamp while the click waits its
    turn. HTMX stops the whole line at a waiting button that is no longer on the page."""
    item = _make_item()
    _serve(monkeypatch, [])

    html = _get(client, "pricing:screening", item.id)

    assert "js/panel_updates.js" in html
    script = Path(finders.find("js/panel_updates.js")).read_text()
    handler = _between(script, '"htmx:oobBeforeSwap"', "htmx:oobAfterSwap")
    assert "isWaitingButton(event.detail.target)" in handler
    assert 'closest("form.is-waiting")' in script
    # A stamp still follows the calculation: if the waiting click fails, nothing else repaints it.
    assert 'target.tagName === "BUTTON"' in script
    # A click already sent has its own answer on the way, and that one may be the older of the two.
    assert '!form.querySelector(".htmx-request")' in script


def test_a_button_works_from_the_moment_it_is_painted(client, monkeypatch):
    """HTMX waits 20 ms by default before it takes over the new buttons. A click in between sent the
    form the plain way, and the browser left the page for the bare answer of the decision."""
    item = _make_item()
    _serve(monkeypatch, [])

    html = _get(client, "pricing:screening", item.id)

    config = re.search(r"<meta name=\"htmx-config\" content='([^']*)'>", html).group(1)
    assert json.loads(config)["defaultSettleDelay"] == 0
