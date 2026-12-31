import datetime
import re
from decimal import Decimal
from html.parser import HTMLParser

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from ingestion.models import PublicItem
from pricing import views
from pricing.estimation import EstimationMethod
from pricing.models import (
    PriceSurvey,
    ScreeningDecision,
    ScreeningDecisionEvent,
    ScreeningPresentation,
)
from pricing.screening_audit import change_screening_decision
from procurement.models import Procurement, RequestedItem
from semantic_index.search import ScoredPublicItem

pytestmark = pytest.mark.django_db


class _HtmlIdAndXssInspector(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.ids: list[str] = []
        self.event_attrs: list[tuple[str, str]] = []
        self._in_script = False
        self.script_bodies: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() == "script":
            self._in_script = True
        for name, value in attrs:
            lowered = name.lower()
            if lowered == "id" and value is not None:
                self.ids.append(value)
            if lowered == "onfocus" or lowered.startswith("on"):
                self.event_attrs.append((tag, lowered))

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() == "script":
            self._in_script = False

    def handle_data(self, data: str) -> None:
        if self._in_script:
            self.script_bodies.append(data)


def _assert_unique_ids_and_safe_html(html: str) -> None:
    inspector = _HtmlIdAndXssInspector()
    inspector.feed(html)
    inspector.close()
    duplicates = [el_id for el_id in set(inspector.ids) if inspector.ids.count(el_id) > 1]
    assert not duplicates, f"Duplicate HTML id(s): {duplicates}"
    assert "<script>alert" not in html.lower()
    assert not inspector.event_attrs, f"Unescaped event attrs: {inspector.event_attrs}"
    for body in inspector.script_bodies:
        assert "alert" not in body.lower()


class _TemplateFragmentInspector(HTMLParser):
    """Record the top-level tags of every <template> of an HTMX response."""

    _VOID_TAGS = frozenset({"input", "br", "img", "hr", "meta", "link"})

    def __init__(self) -> None:
        super().__init__()
        self.fragments: list[list[str]] = []
        self._open: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self._open and self._open[-1] == "template":
            self.fragments[-1].append(tag)
        if tag == "template":
            self.fragments.append([])
        if tag not in self._VOID_TAGS:
            self._open.append(tag)

    def handle_endtag(self, tag: str) -> None:
        assert self._open.pop() == tag


def _assert_one_fragment_per_template(html: str) -> None:
    """A browser parses a whole <template> in the mode set by its first tag.

    After a <td>, a sibling <div> is parsed as table content, and its <form> loses the buttons.
    """
    inspector = _TemplateFragmentInspector()
    inspector.feed(html)
    inspector.close()
    assert inspector.fragments, "Expected at least one <template> in the response"
    mixed = [tags for tags in inspector.fragments if len(tags) != 1]
    assert not mixed, f"<template> with more than one fragment: {mixed}"


def _make_item(
    *,
    procurement: Procurement | None = None,
    short_description: str = "Papel sulfite",
    description: str = "A4 branco, resma com 500 folhas",
    unit: str = "CAT:PCT",
) -> RequestedItem:
    proc = procurement or Procurement.objects.create(title="Processo sintético fora da lista")
    return RequestedItem.objects.create(
        procurement=proc,
        short_description=short_description,
        description=description,
        quantity=Decimal("10"),
        unit=unit,
    )


def _make_public_item(
    pk: int,
    *,
    description: str | None = None,
    unit: str = "pacote",
    quantity: str = "10",
    awarded: str | None = "26.50",
    estimated: str | None = "30.00",
    secret_budget: bool = False,
    agency_name: str | None = None,
    published_on: datetime.date | None = None,
    purchase_sequence: int | None = None,
) -> PublicItem:
    return PublicItem.objects.create(
        id=pk,
        cnpj="00000000000007",
        year=2026,
        purchase_sequence=purchase_sequence or (100 + pk),
        item_number=1,
        description=description or f"Papel sulfite candidato {pk}",
        unit=unit,
        quantity=Decimal(quantity),
        estimated_unit_price=Decimal(estimated) if estimated is not None else Decimal("0.00"),
        awarded_unit_price=Decimal(awarded) if awarded is not None else None,
        has_result=awarded is not None,
        secret_budget=secret_budget,
        published_on=published_on or datetime.date(2026, 11, 5),
        agency_name=agency_name or f"Órgão {pk}",
        agency_cnpj="00000000000007",
        state="PA",
        modality=6,
        item_kind="product",
    )


def _serve(monkeypatch, pis: list[PublicItem]) -> None:
    ids = [pi.pk for pi in pis]
    monkeypatch.setattr(
        views,
        "search_function",
        lambda **kwargs: [
            ScoredPublicItem(item=PublicItem.objects.get(pk=pk), score=0.9) for pk in ids
        ],
    )
    monkeypatch.setattr(
        views,
        "corpus_info_function",
        lambda: views.CorpusInfo(
            len(pis),
            datetime.date.today(),
            datetime.date.today(),
            is_partial=False,
            db_items_count=len(pis),
        ),
    )


def _out_of_list_section(html: str) -> str:
    match = re.search(
        r'<section id="out-of-list-accepted".*?</section>',
        html,
        re.S,
    )
    assert match is not None, "Expected #out-of-list-accepted section in HTML"
    return match.group(0)


def test_out_of_list_block_absent_when_none_and_html_matches_baseline(client, monkeypatch):
    item = _make_item()
    pi_in = _make_public_item(7101, description="Papel sulfite na lista")
    _serve(monkeypatch, [pi_in])

    html_before = client.get(reverse("pricing:screening", args=[item.id])).content.decode()
    assert 'id="out-of-list-accepted"' not in html_before
    assert "Preços que você já aceitou e não estão nesta lista" not in html_before
    assert "fora da lista atual" not in html_before

    # Accepting the in-list item must not trigger the out-of-list block either
    client.post(
        reverse("pricing:decide", args=[pi_in.id]),
        {"decision": "accept", "item_id": item.id},
    )
    html_after = client.get(reverse("pricing:screening", args=[item.id])).content.decode()
    assert 'id="out-of-list-accepted"' not in html_after
    assert "Preços que você já aceitou e não estão nesta lista" not in html_after
    _assert_unique_ids_and_safe_html(html_after)


def test_out_of_list_accepted_renders_all_required_fields_and_multiple_items(client, monkeypatch):
    item = _make_item()
    pi_in = _make_public_item(7111, description="Papel reciclado na lista", awarded="22.00")
    pi_out_a = _make_public_item(
        7112,
        description="Resma papel sulfite A4 75g marca Alpha",
        unit="pacote",
        quantity="50",
        awarded="24.50",
        agency_name="Prefeitura de Santarém",
        published_on=datetime.date(2026, 10, 15),
        purchase_sequence=412,
    )
    pi_out_b = _make_public_item(
        7113,
        description="Papel sulfite A4 90g branco especial",
        unit="pacote",
        quantity="120",
        awarded="28.00",
        agency_name="Câmara Municipal de Belterra",
        published_on=datetime.date(2026, 9, 2),
        purchase_sequence=513,
    )
    ScreeningDecision.record(item=item, candidate_id=pi_out_a.id, decision="accept")
    ScreeningDecision.record(item=item, candidate_id=pi_out_b.id, decision="accept")

    _serve(monkeypatch, [pi_in])

    resp = client.get(reverse("pricing:screening", args=[item.id]) + "?expected_price=25,00")
    assert resp.status_code == 200
    html = resp.content.decode()
    _assert_unique_ids_and_safe_html(html)

    section = _out_of_list_section(html)
    assert "Preços que você já aceitou e não estão nesta lista" in section
    assert "Vieram de outra busca ou de outra página, e continuam valendo." in section

    for pi, formatted_price, formatted_date in (
        (pi_out_a, "R$ 24,50", "15/10/2026"),
        (pi_out_b, "R$ 28,00", "02/09/2026"),
    ):
        assert pi.agency_name in section
        assert f"{pi.agency_name}, {pi.state}" in section
        assert pi.description in section
        assert formatted_price in section
        assert pi.unit in section
        assert formatted_date in section
        expected_url = f"https://pncp.gov.br/app/editais/{pi.cnpj}/{pi.year}/{pi.purchase_sequence}"
        assert expected_url in section
        assert "Edital no PNCP" in section

    assert section.count('<span class="stamp stamp-accepted">Aceito</span>') == 2
    assert 'rel="noopener noreferrer"' in section


def test_out_of_list_does_not_repeat_candidate_present_in_current_list(client, monkeypatch):
    item = _make_item()
    pi_both = _make_public_item(7121, description="Papel sulfite compartilhado", awarded="25.00")
    pi_only_out = _make_public_item(7122, description="Papel sulfite só fora", awarded="27.00")
    ScreeningDecision.record(item=item, candidate_id=pi_both.id, decision="accept")
    ScreeningDecision.record(item=item, candidate_id=pi_only_out.id, decision="accept")

    _serve(monkeypatch, [pi_both])

    html = client.get(reverse("pricing:screening", args=[item.id])).content.decode()
    _assert_unique_ids_and_safe_html(html)

    section = _out_of_list_section(html)
    assert "Papel sulfite só fora" in section
    assert "Papel sulfite compartilhado" not in section
    assert f'id="candidate-{pi_both.id}"' in html
    assert f'id="out-of-list-candidate-{pi_both.id}"' not in html


def test_out_of_list_ignores_other_items_procurements_and_users(
    client, django_user_model, monkeypatch
):
    other_user = django_user_model.objects.create_user(username="outra-servidora")
    proc_a = Procurement.objects.create(title="Processo A")
    proc_b = Procurement.objects.create(title="Processo B")
    item_a = _make_item(procurement=proc_a, short_description="Papel A", description="Item A")
    item_same_proc = _make_item(
        procurement=proc_a, short_description="Caneta A2", description="Outro item do processo A"
    )
    item_other_proc = _make_item(
        procurement=proc_b, short_description="Borracha B", description="Item do processo B"
    )

    pi_mine = _make_public_item(7131, description="Candidato aceito deste item")
    pi_same_proc_other_item = _make_public_item(7132, description="Candidato aceito de outro item")
    pi_other_proc = _make_public_item(7133, description="Candidato aceito de outro processo")
    pi_in = _make_public_item(7134, description="Candidato na lista atual")

    ScreeningDecision.record(item=item_a, candidate_id=pi_mine.id, decision="accept")
    change_screening_decision(
        item=item_same_proc,
        candidate_id=pi_same_proc_other_item.id,
        action="accept",
        decided_by=other_user,
    )
    change_screening_decision(
        item=item_other_proc,
        candidate_id=pi_other_proc.id,
        action="accept",
        decided_by=other_user,
    )

    _serve(monkeypatch, [pi_in])

    html = client.get(reverse("pricing:screening", args=[item_a.id])).content.decode()
    section = _out_of_list_section(html)
    assert "Candidato aceito deste item" in section
    assert "Candidato aceito de outro item" not in section
    assert "Candidato aceito de outro processo" not in section


@pytest.mark.enforce_login
def test_rejecting_from_out_of_list_block_updates_calculation_records_user_and_disappears_on_reload(
    logged_in_client, django_user_model, monkeypatch
):
    user = django_user_model.objects.get(username="field-user")
    item = _make_item()
    pi_in = _make_public_item(7141, description="Papel na lista", awarded="20.00")
    pi_out = _make_public_item(7142, description="Papel fora da lista", awarded="30.00")

    _serve(monkeypatch, [pi_in, pi_out])
    logged_in_client.get(reverse("pricing:screening", args=[item.id]))
    logged_in_client.post(
        reverse("pricing:decide", args=[pi_in.id]),
        {"decision": "accept", "item_id": item.id},
    )
    logged_in_client.post(
        reverse("pricing:decide", args=[pi_out.id]),
        {"decision": "accept", "item_id": item.id},
    )

    # Search changes: pi_out drops out of the list
    _serve(monkeypatch, [pi_in])
    page_resp = logged_in_client.get(
        reverse("pricing:screening", args=[item.id]),
        {"expected_price": "25,00", "query": "papel reciclado"},
    )
    assert page_resp.status_code == 200
    assert page_resp.context["estimate"]["mean"] == Decimal("25.00")
    page_html = page_resp.content.decode()
    _assert_unique_ids_and_safe_html(page_html)

    section = _out_of_list_section(page_html)
    # Verify non-JS form structure and HTMX attributes
    assert f'action="{reverse("pricing:decide", args=[pi_out.id])}"' in section
    assert 'method="post"' in section
    assert f'hx-target="#out-of-list-candidate-{pi_out.id}-decision"' in section
    assert 'hx-swap="outerHTML"' in section
    assert '<input type="hidden" name="out_of_list" value="1">' in section
    assert '<input type="hidden" name="expected_price" value="25">' in section
    assert '<input type="hidden" name="query" value="papel reciclado">' in section
    assert f'<input type="hidden" name="item_id" value="{item.id}">' in section

    # Reject from the out-of-list block
    reject_resp = logged_in_client.post(
        reverse("pricing:decide", args=[pi_out.id]),
        {
            "decision": "reject",
            "item_id": item.id,
            "out_of_list": "1",
            "expected_price": "25,00",
            "query": "papel reciclado",
        },
    )
    assert reject_resp.status_code == 200
    reject_html = reject_resp.content.decode()
    _assert_unique_ids_and_safe_html(reject_html)
    assert reject_html.lstrip().startswith(f'<div id="out-of-list-candidate-{pi_out.id}-decision"')
    assert "<tr" not in reject_html
    assert "Descartado" in reject_html
    assert f'id="out-of-list-candidate-{pi_out.id}-accept"' in reject_html
    assert f'id="out-of-list-candidate-{pi_out.id}-reject"' in reject_html
    assert '<input type="hidden" name="out_of_list" value="1">' in reject_html
    assert 'id="estimate-panel"' in reject_html
    assert 'hx-swap-oob="true"' in reject_html
    assert reject_resp.context["estimate"]["count"] == 1
    assert reject_resp.context["estimate"]["mean"] == Decimal("20.00")

    decision_row = ScreeningDecision.objects.get(item=item, candidate_id=pi_out.id)
    assert decision_row.decision == "reject"
    latest_event = (
        ScreeningDecisionEvent.objects.filter(item=item, candidate_id=pi_out.id)
        .order_by("-id")
        .first()
    )
    assert latest_event is not None
    assert latest_event.action == "reject"
    assert latest_event.decided_by == user

    # Undo by clicking Aceitar on the swapped block fragment
    undo_resp = logged_in_client.post(
        reverse("pricing:decide", args=[pi_out.id]),
        {
            "decision": "accept",
            "item_id": item.id,
            "out_of_list": "1",
            "expected_price": "25,00",
            "query": "papel reciclado",
        },
    )
    assert undo_resp.status_code == 200
    undo_html = undo_resp.content.decode()
    assert undo_html.lstrip().startswith(f'<div id="out-of-list-candidate-{pi_out.id}-decision"')
    assert "Aceito" in undo_html
    assert undo_resp.context["estimate"]["count"] == 2
    assert undo_resp.context["estimate"]["mean"] == Decimal("25.00")

    # Reject again and reload -> rejected item disappears from the out-of-list block
    logged_in_client.post(
        reverse("pricing:decide", args=[pi_out.id]),
        {"decision": "reject", "item_id": item.id, "out_of_list": "1"},
    )
    reloaded = logged_in_client.get(reverse("pricing:screening", args=[item.id])).content.decode()
    assert 'id="out-of-list-accepted"' not in reloaded
    assert "Papel fora da lista" not in reloaded


def test_deciding_any_candidate_updates_out_of_list_stamps_via_oob_and_vice_versa(
    client, monkeypatch
):
    item = _make_item()
    pi_out = _make_public_item(7150, description="Outlier fora da lista", awarded="50.00")
    in_list = [
        _make_public_item(7151 + i, description=f"Na lista {i}", awarded="10.00") for i in range(3)
    ]
    pi_trigger = _make_public_item(7159, description="Gatilho MAD", awarded="10.00")

    _serve(monkeypatch, [*in_list, pi_trigger])
    ScreeningDecision.record(item=item, candidate_id=pi_out.id, decision="accept")
    for pi in in_list:
        ScreeningDecision.record(item=item, candidate_id=pi.id, decision="accept")

    # Accepting pi_trigger makes n=5 and marks pi_out (50.00) as outlier (preço discrepante)
    trigger_resp = client.post(
        reverse("pricing:decide", args=[pi_trigger.id]),
        {"decision": "accept", "item_id": item.id},
    )
    assert trigger_resp.status_code == 200
    trigger_html = trigger_resp.content.decode()
    _assert_unique_ids_and_safe_html(trigger_html)
    assert pi_out.id in trigger_resp.context["estimate"]["discarded_candidate_ids"]

    oob_out_match = re.search(
        (
            rf'<template><span id="out-of-list-candidate-{pi_out.id}-accept"'
            r'[^>]*hx-swap-oob="true"[^>]*>(.*?)</template>'
        ),
        trigger_html,
        re.S,
    )
    assert oob_out_match is not None
    assert "fora do cálculo: preço discrepante" in oob_out_match.group(1)
    assert "Aceito" not in oob_out_match.group(1)

    # Full page reload also shows out-of-list item as fora do cálculo: preço discrepante
    page_html = client.get(reverse("pricing:screening", args=[item.id])).content.decode()
    section = _out_of_list_section(page_html)
    assert "fora do cálculo: preço discrepante" in section

    # Rejecting pi_trigger reverts pi_out back to Aceito via OOB
    revert_resp = client.post(
        reverse("pricing:decide", args=[pi_trigger.id]),
        {"decision": "reject", "item_id": item.id},
    )
    revert_html = revert_resp.content.decode()
    _assert_unique_ids_and_safe_html(revert_html)
    oob_revert_match = re.search(
        (
            rf'<template><span id="out-of-list-candidate-{pi_out.id}-accept"'
            r'[^>]*hx-swap-oob="true"[^>]*>(.*?)</template>'
        ),
        revert_html,
        re.S,
    )
    assert oob_revert_match is not None
    assert "Aceito" in oob_revert_match.group(1)
    assert "fora do cálculo: preço discrepante" not in oob_revert_match.group(1)

    # Now re-accept pi_trigger, then reject an out-of-list 10.00 candidate to verify
    # out-of-list -> in-list and out-of-list -> out-of-list OOB updates too.
    pi_out_other = _make_public_item(7158, description="Outro fora 10", awarded="10.00")
    ScreeningDecision.record(item=item, candidate_id=pi_out_other.id, decision="accept")
    client.post(
        reverse("pricing:decide", args=[pi_trigger.id]),
        {"decision": "accept", "item_id": item.id},
    )
    from_out_resp = client.post(
        reverse("pricing:decide", args=[pi_out_other.id]),
        {"decision": "reject", "item_id": item.id, "out_of_list": "1"},
    )
    assert from_out_resp.status_code == 200
    from_out_html = from_out_resp.content.decode()
    _assert_unique_ids_and_safe_html(from_out_html)
    assert f'<template><span id="candidate-{in_list[0].id}-accept"' in from_out_html
    assert f'<template><span id="out-of-list-candidate-{pi_out.id}-accept"' in from_out_html
    assert "fora do cálculo: preço discrepante" in from_out_html


def test_every_oob_template_holds_one_fragment_so_the_buttons_keep_their_form(client, monkeypatch):
    procurement = Procurement.objects.create(title="Processo com vários aceitos fora da lista")
    item = _make_item(procurement=procurement)
    PriceSurvey.record(
        procurement,
        estimation_method=EstimationMethod.MEAN.value,
        methodology_justification="Média.",
    )
    in_list = [_make_public_item(7161 + i, awarded="10.00") for i in range(3)]
    out_of_list = [
        _make_public_item(7165 + i, awarded=awarded)
        for i, awarded in enumerate(["10.00", "10.00", "50.00"])
    ]
    _serve(monkeypatch, in_list)
    for pi in [*in_list, *out_of_list]:
        ScreeningDecision.record(item=item, candidate_id=pi.id, decision="accept")

    from_block = client.post(
        reverse("pricing:decide", args=[out_of_list[0].id]),
        {"decision": "reject", "item_id": item.id, "out_of_list": "1"},
    )
    from_table = client.post(
        reverse("pricing:decide", args=[in_list[0].id]),
        {"decision": "reject", "item_id": item.id},
    )
    from_panel = client.post(
        reverse("pricing:disregard", args=[item.id, out_of_list[2].id]),
        {"justification": "Preço muito acima do mercado"},
    )

    for response in (from_block, from_table, from_panel):
        assert response.status_code == 200
        _assert_one_fragment_per_template(response.content.decode())


def test_out_of_list_missing_price_and_unit_mismatch_stamps(client, monkeypatch):
    item = _make_item(unit="CAT:PCT")
    pi_in = _make_public_item(7160, description="Na lista")
    pi_secret = _make_public_item(
        7161,
        description="Sigiloso fora da lista",
        awarded=None,
        estimated=None,
        secret_budget=True,
    )
    pi_no_price = _make_public_item(
        7162,
        description="Sem preço fora da lista",
        awarded=None,
        estimated=None,
        secret_budget=False,
    )
    pi_estimated = _make_public_item(
        7163,
        description="Estimado fora da lista",
        awarded=None,
        estimated="31.50",
        secret_budget=False,
    )
    pi_diff_unit = _make_public_item(
        7164,
        description="Unidade diferente fora da lista",
        unit="unidade",
        awarded="12.00",
    )
    for pi in (pi_secret, pi_no_price, pi_estimated, pi_diff_unit):
        ScreeningDecision.record(item=item, candidate_id=pi.id, decision="accept")

    _serve(monkeypatch, [pi_in])

    html = client.get(reverse("pricing:screening", args=[item.id])).content.decode()
    _assert_unique_ids_and_safe_html(html)
    section = _out_of_list_section(html)

    item_secret = re.search(
        rf'<li id="out-of-list-candidate-{pi_secret.id}".*?</li>', section, re.S
    ).group(0)
    assert "—" in item_secret
    assert "fora do cálculo: orçamento sigiloso" in item_secret

    item_no_price = re.search(
        rf'<li id="out-of-list-candidate-{pi_no_price.id}".*?</li>', section, re.S
    ).group(0)
    assert "—" in item_no_price
    assert "fora do cálculo: sem preço" in item_no_price

    item_estimated = re.search(
        rf'<li id="out-of-list-candidate-{pi_estimated.id}".*?</li>', section, re.S
    ).group(0)
    assert "31,50" in item_estimated
    assert "estimado" in item_estimated
    assert "fora do cálculo: preço estimado" in item_estimated

    item_diff_unit = re.search(
        rf'<li id="out-of-list-candidate-{pi_diff_unit.id}".*?</li>', section, re.S
    ).group(0)
    assert "unidade" in item_diff_unit
    assert "fora do cálculo: unidade diferente" in item_diff_unit


def test_closed_survey_out_of_list_behaves_like_main_candidate_list(client, monkeypatch):
    t_start = datetime.datetime(2026, 12, 20, 10, 0, tzinfo=datetime.UTC)
    t_close = datetime.datetime(2026, 12, 20, 11, 0, tzinfo=datetime.UTC)
    t_after = datetime.datetime(2026, 12, 20, 12, 0, tzinfo=datetime.UTC)
    now = [t_start]
    monkeypatch.setattr(timezone, "now", lambda: now[0])

    proc = Procurement.objects.create(title="Processo encerrado sintético")
    item = _make_item(procurement=proc)
    PriceSurvey.record_started(proc)
    PriceSurvey.record(
        proc,
        estimation_method=EstimationMethod.MEAN.value,
        methodology_justification="Média adotada.",
    )
    pi_in = _make_public_item(7171, description="Na lista encerrada", awarded="20.00")
    pi_out = _make_public_item(7172, description="Fora da lista encerrada", awarded="30.00")
    pi_c = _make_public_item(7173, description="Terceiro encerrado", awarded="40.00")
    for pi in (pi_in, pi_out, pi_c):
        ScreeningDecision.record(item=item, candidate_id=pi.id, decision="accept")

    now[0] = t_close
    PriceSurvey.close(proc)
    assert PriceSurvey.objects.get(procurement=proc).closed_at == t_close

    _serve(monkeypatch, [pi_in, pi_c])
    html = client.get(reverse("pricing:screening", args=[item.id])).content.decode()
    section = _out_of_list_section(html)
    assert "Fora da lista encerrada" in section
    assert "Aceito" in section
    assert f'id="out-of-list-candidate-{pi_out.id}-reject"' in section

    # Just like the main list under RF28, deciding from the out-of-list block remains active
    # and moves closed_at when calculation prices change.
    now[0] = t_after
    resp = client.post(
        reverse("pricing:decide", args=[pi_out.id]),
        {"decision": "reject", "item_id": item.id, "out_of_list": "1"},
    )
    assert resp.status_code == 200
    assert "Descartado" in resp.content.decode()
    assert PriceSurvey.objects.get(procurement=proc).closed_at == t_after


def test_screening_presentation_audit_excludes_out_of_list_candidates(
    logged_in_client, monkeypatch
):
    item = _make_item()
    pi_in = _make_public_item(7181, description="Na lista apresentada", awarded="22.00")
    pi_out = _make_public_item(7182, description="Fora da lista não apresentada", awarded="28.00")
    ScreeningDecision.record(item=item, candidate_id=pi_out.id, decision="accept")

    _serve(monkeypatch, [pi_in])

    resp = logged_in_client.get(reverse("pricing:screening", args=[item.id]))
    assert resp.status_code == 200
    assert "Fora da lista não apresentada" in _out_of_list_section(resp.content.decode())

    presentation = ScreeningPresentation.objects.get(item=item)
    assert [entry["candidate_id"] for entry in presentation.candidates] == [pi_in.id]


def test_out_of_list_query_count_stays_constant_as_block_grows(client, monkeypatch):
    item_one = _make_item(short_description="Item 1", description="Item com 1 fora da lista")
    item_many = _make_item(short_description="Item 8", description="Item com 8 fora da lista")
    PriceSurvey.record_started(item_one.procurement)
    PriceSurvey.record_started(item_many.procurement)

    pi_in = _make_public_item(7190, description="Na lista")
    out_items = [_make_public_item(7200 + i, description=f"Fora {i}") for i in range(8)]

    ScreeningDecision.record(item=item_one, candidate_id=out_items[0].id, decision="accept")
    for pi in out_items:
        ScreeningDecision.record(item=item_many, candidate_id=pi.id, decision="accept")

    _serve(monkeypatch, [pi_in])

    with CaptureQueriesContext(connection) as q_one:
        resp_one = client.get(reverse("pricing:screening", args=[item_one.id]))
    with CaptureQueriesContext(connection) as q_many:
        resp_many = client.get(reverse("pricing:screening", args=[item_many.id]))

    assert resp_one.status_code == 200
    assert resp_many.status_code == 200
    assert len(q_one) == len(q_many), (
        f"Query count grew with out-of-list block size: 1 item={len(q_one)}, 8 items={len(q_many)}"
    )


def test_out_of_list_escapes_untrusted_pncp_text_without_safe(client, monkeypatch):
    item = _make_item()
    pi_in = _make_public_item(7220, description="Na lista segura")
    pi_xss = _make_public_item(
        7221,
        description='"><script>alert(1)</script>Grampeador " autofocus onfocus=alert(1) x="',
        agency_name='<script>alert(2)</script>Órgão " onfocus=alert(2) x="',
        unit="<script>alert(3)</script>pct",
    )
    ScreeningDecision.record(item=item, candidate_id=pi_xss.id, decision="accept")
    _serve(monkeypatch, [pi_in])

    html = client.get(reverse("pricing:screening", args=[item.id])).content.decode()
    _assert_unique_ids_and_safe_html(html)
    section = _out_of_list_section(html)
    assert "&lt;script&gt;alert(2)&lt;/script&gt;" in section
    assert "&lt;script&gt;alert(3)&lt;/script&gt;" in section
    assert 'class="sr-only"' in section


def test_out_of_list_button_accessible_label_and_disregard_oob(client, monkeypatch):
    proc = Procurement.objects.create(title="Processo acessibilidade e disregard")
    item = _make_item(procurement=proc)
    PriceSurvey.record(
        proc,
        estimation_method=EstimationMethod.MEAN.value,
        methodology_justification="Média.",
    )
    pi_in_1 = _make_public_item(7231, description="Na lista 1", awarded="10.00")
    pi_in_2 = _make_public_item(7232, description="Na lista 2", awarded="10.00")
    pi_in_3 = _make_public_item(7233, description="Na lista 3", awarded="10.00")
    pi_out = _make_public_item(
        7234,
        description="Papel A4 discrepante fora",
        agency_name="Prefeitura de Óbidos",
        awarded="50.00",
    )
    for pi in (pi_in_1, pi_in_2, pi_in_3, pi_out):
        ScreeningDecision.record(item=item, candidate_id=pi.id, decision="accept")

    _serve(monkeypatch, [pi_in_1, pi_in_2, pi_in_3])
    html = client.get(reverse("pricing:screening", args=[item.id])).content.decode()
    section = _out_of_list_section(html)

    reject_btn = re.search(
        rf'<button[^>]*id="out-of-list-candidate-{pi_out.id}-reject"[^>]*>(.*?)</button>',
        section,
        re.S,
    )
    assert reject_btn is not None
    assert "Descartar" in reject_btn.group(1)
    assert 'class="sr-only"' in reject_btn.group(1)
    assert "Papel A4 discrepante fora" in reject_btn.group(1)
    assert "Prefeitura de Óbidos" in reject_btn.group(1)
    assert "50" in reject_btn.group(1)

    # Disregarding the flagged out-of-list price updates #out-of-list-candidate-*-decision OOB
    disregard_resp = client.post(
        reverse("pricing:disregard", args=[item.id, pi_out.id]),
        {"justification": "Preço muito acima do mercado"},
    )
    assert disregard_resp.status_code == 200
    disregard_html = disregard_resp.content.decode()
    _assert_unique_ids_and_safe_html(disregard_html)
    oob_match = re.search(
        (
            rf'<div id="out-of-list-candidate-{pi_out.id}-decision"'
            r'[^>]*hx-swap-oob="true"[^>]*>(.*?)</div>'
        ),
        disregard_html,
        re.S,
    )
    assert oob_match is not None
    assert "fora do cálculo: desconsiderado pela servidora" in oob_match.group(1)
