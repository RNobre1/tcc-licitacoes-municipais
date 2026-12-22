import datetime
import re
from decimal import Decimal

import pytest
from django.core.management import call_command
from django.db import connection
from django.test import Client
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from ingestion.models import PublicItem
from pricing import views
from pricing.estimation import EstimationMethod
from pricing.models import ItemEstimation, PriceSurvey, ScreeningDecision
from procurement.models import Procurement, RequestedItem
from semantic_index.search import ScoredPublicItem

pytestmark = pytest.mark.django_db


def _make_procurement_with_item(*, is_demo: bool = False) -> tuple[Procurement, RequestedItem]:
    proc = Procurement.objects.create(title="Aquisição sintética C37b", is_demo=is_demo)
    item = RequestedItem.objects.create(
        procurement=proc,
        short_description="Papel sulfite",
        description="Papel sulfite A4 branco, resma 500 folhas",
        quantity=Decimal("10"),
        unit="CAT:PCT",
    )
    return proc, item


def _make_public_item(pk: int, *, price: str = "20.00", unit: str = "pacote") -> PublicItem:
    return PublicItem.objects.create(
        id=pk,
        cnpj="00000000000007",
        year=2026,
        purchase_sequence=100 + pk,
        item_number=1,
        description=f"Papel sulfite candidato {pk}",
        unit=unit,
        quantity=Decimal("10"),
        estimated_unit_price=Decimal("30.00"),
        awarded_unit_price=Decimal(price),
        has_result=True,
        secret_budget=False,
        published_on=datetime.date(2026, 11, 1),
        agency_name=f"Órgão {pk}",
        agency_cnpj="00000000000007",
        state="PA",
        modality=6,
        item_kind="product",
    )


def _setup_screening_candidates(monkeypatch, items_list):
    monkeypatch.setattr(
        views,
        "search_function",
        lambda **kwargs: [ScoredPublicItem(item=pi, score=0.9) for pi in items_list],
    )
    monkeypatch.setattr(
        views,
        "corpus_info_function",
        lambda: views.CorpusInfo(
            len(items_list),
            datetime.date.today(),
            datetime.date.today(),
            is_partial=False,
        ),
    )


def _item_row(html: str, description: str) -> str:
    tbody = re.search(r"<tbody>(.*?)</tbody>", html, re.S).group(1)
    return re.search(rf"<tr>(?:(?!<tr>).)*?{re.escape(description)}.*?</tr>", tbody, re.S).group(0)


def test_procurement_detail_renders_price_survey_section_with_nothing_preselected(client):
    proc, _ = _make_procurement_with_item()

    response = client.get(reverse("procurement:detail", args=[proc.id]))
    assert response.status_code == 200
    html = response.content.decode()

    assert "Pesquisa de preços" in html
    survey_url = reverse("pricing:survey", args=[proc.id])
    assert f'action="{survey_url}"' in html
    assert "Média" in html
    assert "Mediana" in html
    assert "Menor valor" in html
    assert "Justificativa da metodologia" in html

    survey_block = re.search(r'<section[^>]*id="price-survey"[^>]*>.*?</section>', html, re.S)
    assert survey_block is not None
    radios = re.findall(r'<input[^>]*type="radio"[^>]*>', survey_block.group(0))
    assert len(radios) == 3
    assert all("checked" not in radio for radio in radios)

    textarea_match = re.search(
        r'<textarea[^>]*name="methodology_justification"[^>]*>(.*?)</textarea>',
        survey_block.group(0),
        re.S,
    )
    assert textarea_match is not None
    assert textarea_match.group(1).strip() == ""


def test_survey_post_saves_method_without_requiring_justification_and_survives_demo(client):
    call_command("load_demo_procurements")
    demo_proc = Procurement.objects.filter(is_demo=True).first()
    assert demo_proc is not None
    normal_proc, _ = _make_procurement_with_item()

    for proc in (normal_proc, demo_proc):
        resp = client.post(
            reverse("pricing:survey", args=[proc.id]),
            {
                "estimation_method": EstimationMethod.MEDIAN.value,
                "methodology_justification": "",
            },
        )
        assert resp.status_code == 302
        assert resp["Location"] == reverse("procurement:detail", args=[proc.id])

        survey = PriceSurvey.objects.get(procurement=proc)
        assert survey.estimation_method == EstimationMethod.MEDIAN.value
        assert survey.methodology_justification == ""

        page_html = client.get(reverse("procurement:detail", args=[proc.id])).content.decode()
        assert re.search(
            r'<input[^>]*value="median"[^>]*checked|<input[^>]*checked[^>]*value="median"',
            page_html,
        )


def test_survey_post_saves_justification_and_treats_whitespace_as_absent(client):
    proc, _ = _make_procurement_with_item()

    resp_blank = client.post(
        reverse("pricing:survey", args=[proc.id]),
        {
            "estimation_method": EstimationMethod.MEAN.value,
            "methodology_justification": "   \t\n  ",
        },
    )
    assert resp_blank.status_code == 302
    survey = PriceSurvey.objects.get(procurement=proc)
    assert survey.estimation_method == EstimationMethod.MEAN.value
    assert survey.methodology_justification == ""

    resp_ok = client.post(
        reverse("pricing:survey", args=[proc.id]),
        {
            "estimation_method": EstimationMethod.MEAN.value,
            "methodology_justification": "  Média adotada conforme série homogênea.  ",
        },
    )
    assert resp_ok.status_code == 302
    survey.refresh_from_db()
    assert survey.methodology_justification == "Média adotada conforme série homogênea."


def test_survey_post_validation_csrf_and_xss_escaping(client):
    proc, _ = _make_procurement_with_item()
    survey_url = reverse("pricing:survey", args=[proc.id])

    assert client.get(survey_url).status_code == 405
    assert (
        client.post(
            reverse("pricing:survey", args=[999999]),
            {"estimation_method": "mean"},
        ).status_code
        == 404
    )
    assert client.post(survey_url, {"estimation_method": "invalid"}).status_code == 400
    assert PriceSurvey.objects.count() == 0

    csrf_client = Client(enforce_csrf_checks=True)
    assert csrf_client.post(survey_url, {"estimation_method": "mean"}).status_code == 403

    payload = '<script>alert("xss-survey")</script>'
    resp = client.post(
        survey_url,
        {"estimation_method": EstimationMethod.MIN.value, "methodology_justification": payload},
    )
    assert resp.status_code == 302
    html = client.get(reverse("procurement:detail", args=[proc.id])).content.decode()
    assert payload not in html
    assert "&lt;script&gt;alert(&quot;xss-survey&quot;)&lt;/script&gt;" in html


def test_screening_shows_estimated_value_and_origin_only_when_method_and_price_exist(
    client, monkeypatch
):
    proc, item = _make_procurement_with_item()
    pi1 = _make_public_item(9501, price="10.00")
    pi2 = _make_public_item(9502, price="20.00")
    pi3 = _make_public_item(9503, price="30.00")
    _setup_screening_candidates(monkeypatch, [pi1, pi2, pi3])
    for pi in (pi1, pi2, pi3):
        ScreeningDecision.record(item=item, candidate_id=pi.id, decision="accept")

    screening_url = reverse("pricing:screening", args=[item.id])

    # Before choosing any method: shows Média/Mediana/Menor valor, NO chosen Valor estimado
    no_method_html = client.get(screening_url).content.decode()
    assert "<strong>Valor estimado:</strong>" not in no_method_html
    assert "método da pesquisa" not in no_method_html
    assert (
        "Média:" in no_method_html
        and "Mediana:" in no_method_html
        and "Menor valor:" in no_method_html
    )

    # Choose survey method = min (Menor valor)
    PriceSurvey.record(
        proc,
        estimation_method=EstimationMethod.MIN.value,
        methodology_justification="",
    )
    with_method_html = client.get(screening_url).content.decode()
    assert re.search(
        r"<strong>Valor estimado:</strong>.*?R\$\s*10,00.*?Menor valor.*?método da pesquisa",
        with_method_html,
        re.S,
    )
    assert "R$ 20,00" in with_method_html


def test_item_method_override_survives_survey_change_and_can_be_undone(client, monkeypatch):
    proc, item = _make_procurement_with_item()
    sibling_item = RequestedItem.objects.create(
        procurement=proc,
        short_description="Caneta",
        description="Caneta esferográfica azul",
        quantity=Decimal("5"),
        unit="CAT:PCT",
    )
    pi1 = _make_public_item(9511, price="10.00")
    pi2 = _make_public_item(9512, price="10.00")
    pi3 = _make_public_item(9513, price="40.00")
    _setup_screening_candidates(monkeypatch, [pi1, pi2, pi3])
    for pi in (pi1, pi2, pi3):
        ScreeningDecision.record(item=item, candidate_id=pi.id, decision="accept")
        ScreeningDecision.record(item=sibling_item, candidate_id=pi.id, decision="accept")

    PriceSurvey.record(
        proc,
        estimation_method=EstimationMethod.MEDIAN.value,
        methodology_justification="Mediana padrão.",
    )

    # Override item method to MEAN (20,00)
    resp = client.post(
        reverse("pricing:item_method", args=[item.id]),
        {
            "estimation_method": EstimationMethod.MEAN.value,
            "method_justification": "Item exige média simples.",
        },
    )
    assert resp.status_code == 200
    oob_html = resp.content.decode()
    assert 'id="estimate-panel"' in oob_html
    assert 'hx-swap-oob="true"' in oob_html
    assert re.search(
        r"<strong>Valor estimado:</strong>.*?R\$\s*20,00.*?Média.*?método deste item",
        oob_html,
        re.S,
    )

    # Changing survey method to MIN does NOT overwrite item override
    client.post(
        reverse("pricing:survey", args=[proc.id]),
        {
            "estimation_method": EstimationMethod.MIN.value,
            "methodology_justification": "Nova regra.",
        },
    )
    item_html = client.get(reverse("pricing:screening", args=[item.id])).content.decode()
    assert "método deste item" in item_html
    assert re.search(r"<strong>Valor estimado:</strong>.*?R\$\s*20,00", item_html, re.S)

    # Sibling item in same procurement still uses survey method (MIN = 10,00)
    sibling_html = client.get(reverse("pricing:screening", args=[sibling_item.id])).content.decode()
    assert "método da pesquisa" in sibling_html
    assert "método deste item" not in sibling_html
    assert re.search(r"<strong>Valor estimado:</strong>.*?R\$\s*10,00", sibling_html, re.S)

    # Undo item override -> reverts to survey method (MIN = 10,00)
    undo_resp = client.post(
        reverse("pricing:item_method", args=[item.id]),
        {"action": "reset", "estimation_method": EstimationMethod.MEAN.value},
    )
    assert undo_resp.status_code == 200
    assert "método da pesquisa" in undo_resp.content.decode()
    est = ItemEstimation.objects.get(item=item)
    assert est.estimation_method == ""
    assert est.method_justification == ""


def test_sample_justification_appears_below_three_prices_and_persists_independently(
    client, monkeypatch
):
    proc, item = _make_procurement_with_item()
    pi1 = _make_public_item(9521, price="10.00")
    pi2 = _make_public_item(9522, price="20.00")
    pi3 = _make_public_item(9523, price="30.00")
    _setup_screening_candidates(monkeypatch, [pi1, pi2, pi3])

    PriceSurvey.record(
        proc,
        estimation_method=EstimationMethod.MIN.value,
        methodology_justification="",
    )
    ScreeningDecision.record(item=item, candidate_id=pi1.id, decision="accept")
    ScreeningDecision.record(item=item, candidate_id=pi2.id, decision="accept")

    client.post(
        reverse("pricing:item_method", args=[item.id]),
        {
            "estimation_method": EstimationMethod.MEAN.value,
            "method_justification": "Troca do item.",
        },
    )

    html_two = client.get(reverse("pricing:screening", args=[item.id])).content.decode()
    assert "Justificativa do conjunto" in html_two

    sj_resp = client.post(
        reverse("pricing:sample_justification", args=[item.id]),
        {"sample_justification": "Apenas dois fornecedores válidos."},
    )
    assert sj_resp.status_code == 200
    sj_html = sj_resp.content.decode()
    assert 'id="estimate-panel"' in sj_html
    assert 'hx-swap-oob="true"' in sj_html
    assert "Apenas dois fornecedores válidos." in sj_html
    assert "método deste item" in sj_html

    est = ItemEstimation.objects.get(item=item)
    assert est.estimation_method == EstimationMethod.MEAN.value
    assert est.method_justification == "Troca do item."
    assert est.sample_justification == "Apenas dois fornecedores válidos."

    client.post(
        reverse("pricing:sample_justification", args=[item.id]),
        {"sample_justification": "   \n  "},
    )
    est.refresh_from_db()
    assert est.sample_justification == ""

    ScreeningDecision.record(item=item, candidate_id=pi3.id, decision="accept")
    html_three = client.get(reverse("pricing:screening", args=[item.id])).content.decode()
    assert "Justificativa do conjunto" not in html_three


def test_item_method_and_sample_justification_validation_csrf_and_xss(client, monkeypatch):
    proc, item = _make_procurement_with_item()
    pi1 = _make_public_item(9531, price="10.00")
    _setup_screening_candidates(monkeypatch, [pi1])
    ScreeningDecision.record(item=item, candidate_id=pi1.id, decision="accept")

    method_url = reverse("pricing:item_method", args=[item.id])
    sample_url = reverse("pricing:sample_justification", args=[item.id])

    assert client.get(method_url).status_code == 405
    assert client.get(sample_url).status_code == 405
    assert (
        client.post(
            reverse("pricing:item_method", args=[999999]),
            {"estimation_method": "mean"},
        ).status_code
        == 404
    )
    assert (
        client.post(
            reverse("pricing:sample_justification", args=[999999]),
            {"sample_justification": "ok"},
        ).status_code
        == 404
    )
    assert client.post(method_url, {"estimation_method": "invalid"}).status_code == 400

    csrf_client = Client(enforce_csrf_checks=True)
    assert csrf_client.post(method_url, {"estimation_method": "mean"}).status_code == 403
    assert csrf_client.post(sample_url, {"sample_justification": "ok"}).status_code == 403

    xss = "<img src=x onerror=alert(1)>"
    client.post(method_url, {"estimation_method": "min", "method_justification": xss})
    client.post(sample_url, {"sample_justification": xss})
    html = client.get(reverse("pricing:screening", args=[item.id])).content.decode()
    assert xss not in html
    assert "&lt;img src=x onerror=alert(1)&gt;" in html


def test_flagged_price_shows_disregard_action_and_requires_non_blank_justification(
    client, monkeypatch
):
    proc, item = _make_procurement_with_item()
    PriceSurvey.record(
        proc,
        estimation_method=EstimationMethod.MEAN.value,
        methodology_justification="Média da série.",
    )
    pi1 = _make_public_item(9601, price="10.00")
    pi2 = _make_public_item(9602, price="10.00")
    pi3 = _make_public_item(9603, price="10.00")
    pi_out = _make_public_item(9604, price="50.00")
    _setup_screening_candidates(monkeypatch, [pi1, pi2, pi3, pi_out])
    for pi in (pi1, pi2, pi3, pi_out):
        ScreeningDecision.record(item=item, candidate_id=pi.id, decision="accept")

    page_html = client.get(reverse("pricing:screening", args=[item.id])).content.decode()
    panel = re.search(r'<section id="estimate-panel".*?</section>', page_html, re.S).group(0)
    assert "Possível discrepante" in panel
    assert "Desconsiderar" in panel
    assert "Descartar" not in panel
    disregard_url = reverse("pricing:disregard", args=[item.id, pi_out.id])
    assert f'action="{disregard_url}"' in panel

    for blank in ("", "   \t\n  "):
        bad = client.post(disregard_url, {"justification": blank})
        assert bad.status_code == 400
        dec = ScreeningDecision.objects.get(item=item, candidate_id=pi_out.id)
        assert dec.manually_disregarded is False
        assert dec.disregard_justification == ""


def test_manual_disregard_updates_value_without_recomputing_mad_and_can_be_restored(
    client, monkeypatch
):
    proc, item = _make_procurement_with_item()
    PriceSurvey.record(
        proc,
        estimation_method=EstimationMethod.MEAN.value,
        methodology_justification="Média.",
    )
    pi1 = _make_public_item(9611, price="10.00")
    pi2 = _make_public_item(9612, price="10.00")
    pi3 = _make_public_item(9613, price="10.00")
    pi_out = _make_public_item(9614, price="50.00")
    _setup_screening_candidates(monkeypatch, [pi1, pi2, pi3, pi_out])
    for pi in (pi1, pi2, pi3, pi_out):
        ScreeningDecision.record(item=item, candidate_id=pi.id, decision="accept")

    before = client.get(reverse("pricing:screening", args=[item.id]))
    before_range = before.context["estimate"]["calculation_memo"].criterion_range
    assert re.search(
        r"<strong>Valor estimado:</strong>.*?R\$\s*20,00", before.content.decode(), re.S
    )

    disregard_url = reverse("pricing:disregard", args=[item.id, pi_out.id])
    resp = client.post(disregard_url, {"justification": "Preço fora da realidade local."})
    assert resp.status_code == 200
    resp_html = resp.content.decode()
    assert 'id="estimate-panel"' in resp_html
    assert 'hx-swap-oob="true"' in resp_html
    assert f'id="candidate-{pi_out.id}-decision"' in resp_html
    assert "fora do cálculo: desconsiderado pela servidora" in resp_html
    assert "Desconsiderado pela servidora" in resp_html
    assert "Preço fora da realidade local." in resp_html
    assert "Voltar a considerar" in resp_html
    assert re.search(r"<strong>Valor estimado:</strong>.*?R\$\s*10,00", resp_html, re.S)
    assert re.search(r"Preços no cálculo:</strong>\s*3\s*</p>", resp_html)

    after = client.get(reverse("pricing:screening", args=[item.id]))
    after_memo = after.context["estimate"]["calculation_memo"]
    assert after_memo.criterion_range == before_range
    row_out = re.search(
        rf'<tr id="candidate-{pi_out.id}".*?</tr>', after.content.decode(), re.S
    ).group(0)
    assert "fora do cálculo: desconsiderado pela servidora" in row_out

    restore_resp = client.post(disregard_url, {"action": "restore"})
    assert restore_resp.status_code == 200
    restore_html = restore_resp.content.decode()
    assert 'id="estimate-panel"' in restore_html
    assert f'id="candidate-{pi_out.id}-decision"' in restore_html
    assert "Possível discrepante" in restore_html
    assert "Desconsiderado pela servidora" not in restore_html
    assert re.search(r"<strong>Valor estimado:</strong>.*?R\$\s*20,00", restore_html, re.S)
    assert '<span class="stamp stamp-accepted' in restore_html
    dec = ScreeningDecision.objects.get(item=item, candidate_id=pi_out.id)
    assert dec.manually_disregarded is False
    assert dec.disregard_justification == ""


def test_manual_disregard_persists_when_candidate_set_changes_and_clears_on_reject(
    client, monkeypatch
):
    proc, item = _make_procurement_with_item()
    PriceSurvey.record(
        proc,
        estimation_method=EstimationMethod.MEAN.value,
        methodology_justification="Média.",
    )
    pi1 = _make_public_item(9621, price="10.00")
    pi2 = _make_public_item(9622, price="10.00")
    pi_out = _make_public_item(9623, price="50.00")
    _setup_screening_candidates(monkeypatch, [pi1, pi2, pi_out])
    for pi in (pi1, pi2, pi_out):
        ScreeningDecision.record(item=item, candidate_id=pi.id, decision="accept")

    disregard_url = reverse("pricing:disregard", args=[item.id, pi_out.id])
    assert (
        client.post(disregard_url, {"justification": "Justificativa persistente."}).status_code
        == 200
    )

    # Reject pi2 so only 2 accepted candidates remain (below MAD screening count 3)
    client.post(
        reverse("pricing:decide", args=[pi2.id]),
        {"decision": "reject", "item_id": item.id},
    )
    page = client.get(reverse("pricing:screening", args=[item.id]))
    html = page.content.decode()
    assert page.context["estimate"]["count"] == 1
    assert page.context["estimate"]["estimated_value"] == Decimal("10.00")
    assert "Desconsiderado pela servidora" in html
    assert "Justificativa persistente." in html
    assert "fora do cálculo: desconsiderado pela servidora" in html

    # Rejecting the manually disregarded candidate clears the manual disregard
    client.post(
        reverse("pricing:decide", args=[pi_out.id]),
        {"decision": "reject", "item_id": item.id},
    )
    dec = ScreeningDecision.objects.get(item=item, candidate_id=pi_out.id)
    assert dec.manually_disregarded is False
    assert dec.disregard_justification == ""


def test_disregard_rejects_non_flagged_prices_with_400_and_no_side_effect(client):
    # Case 1: 5 prices all USED -> none flagged
    proc5, item5 = _make_procurement_with_item()
    items5 = [_make_public_item(9641 + i, price="10.00") for i in range(5)]
    for pi in items5:
        ScreeningDecision.record(item=item5, candidate_id=pi.id, decision="accept")

    resp_used5 = client.post(
        reverse("pricing:disregard", args=[item5.id, items5[0].id]),
        {"justification": "Não está sinalizado"},
    )
    assert resp_used5.status_code == 400
    dec_used5 = ScreeningDecision.objects.get(item=item5, candidate_id=items5[0].id)
    assert dec_used5.manually_disregarded is False
    assert dec_used5.disregard_justification == ""

    # Case 2: 5 prices with 1 auto-discarded -> DISCARDED is not FLAGGED
    proc_disc, item_disc = _make_procurement_with_item()
    used_4 = [_make_public_item(9651 + i, price="10.00") for i in range(4)]
    auto_out = _make_public_item(9655, price="50.00")
    for pi in (*used_4, auto_out):
        ScreeningDecision.record(item=item_disc, candidate_id=pi.id, decision="accept")

    resp_disc = client.post(
        reverse("pricing:disregard", args=[item_disc.id, auto_out.id]),
        {"justification": "Já descartado automaticamente"},
    )
    assert resp_disc.status_code == 400
    dec_disc = ScreeningDecision.objects.get(item=item_disc, candidate_id=auto_out.id)
    assert dec_disc.manually_disregarded is False
    assert dec_disc.disregard_justification == ""

    # Case 3: 2 prices (even wide spread) -> below MAD screening threshold, none flagged
    proc2, item2 = _make_procurement_with_item()
    p_low = _make_public_item(9661, price="10.00")
    p_high = _make_public_item(9662, price="500.00")
    for pi in (p_low, p_high):
        ScreeningDecision.record(item=item2, candidate_id=pi.id, decision="accept")

    resp_two = client.post(
        reverse("pricing:disregard", args=[item2.id, p_high.id]),
        {"justification": "Apenas dois preços"},
    )
    assert resp_two.status_code == 400
    dec_two = ScreeningDecision.objects.get(item=item2, candidate_id=p_high.id)
    assert dec_two.manually_disregarded is False
    assert dec_two.disregard_justification == ""

    # Case 4: 4 prices with 1 flagged -> non-flagged USED price is still rejected
    proc4, item4 = _make_procurement_with_item()
    used_3 = [_make_public_item(9671 + i, price="10.00") for i in range(3)]
    flagged = _make_public_item(9674, price="50.00")
    for pi in (*used_3, flagged):
        ScreeningDecision.record(item=item4, candidate_id=pi.id, decision="accept")

    resp_used4 = client.post(
        reverse("pricing:disregard", args=[item4.id, used_3[0].id]),
        {"justification": "Preço normal dentro da faixa"},
    )
    assert resp_used4.status_code == 400
    dec_used4 = ScreeningDecision.objects.get(item=item4, candidate_id=used_3[0].id)
    assert dec_used4.manually_disregarded is False
    assert dec_used4.disregard_justification == ""


def test_restore_works_when_previously_disregarded_price_is_no_longer_flagged(client):
    proc, item = _make_procurement_with_item()
    PriceSurvey.record(
        proc,
        estimation_method=EstimationMethod.MEAN.value,
        methodology_justification="Média.",
    )
    pi1 = _make_public_item(9681, price="10.00")
    pi2 = _make_public_item(9682, price="10.00")
    pi_out = _make_public_item(9683, price="50.00")
    for pi in (pi1, pi2, pi_out):
        ScreeningDecision.record(item=item, candidate_id=pi.id, decision="accept")

    disregard_url = reverse("pricing:disregard", args=[item.id, pi_out.id])
    assert client.post(disregard_url, {"justification": "Discrepante"}).status_code == 200

    # Drop to 2 accepted prices so pi_out is no longer flagged
    ScreeningDecision.record(item=item, candidate_id=pi2.id, decision="reject")

    restore_resp = client.post(disregard_url, {"action": "restore"})
    assert restore_resp.status_code == 200
    dec = ScreeningDecision.objects.get(item=item, candidate_id=pi_out.id)
    assert dec.manually_disregarded is False
    assert dec.disregard_justification == ""
    assert re.search(
        r"<strong>Valor estimado:</strong>.*?R\$\s*30,00",
        restore_resp.content.decode(),
        re.S,
    )


def test_disregard_validation_scope_csrf_and_xss(client, monkeypatch):
    proc, item = _make_procurement_with_item()
    other_item = RequestedItem.objects.create(
        procurement=proc,
        short_description="Lápis",
        description="Lápis preto",
        quantity=Decimal("10"),
        unit="CAT:PCT",
    )
    pi1 = _make_public_item(9631, price="10.00")
    pi2 = _make_public_item(9632, price="10.00")
    pi_out = _make_public_item(9633, price="50.00")
    _setup_screening_candidates(monkeypatch, [pi1, pi2, pi_out])
    for pi in (pi1, pi2, pi_out):
        ScreeningDecision.record(item=item, candidate_id=pi.id, decision="accept")
        ScreeningDecision.record(item=other_item, candidate_id=pi.id, decision="accept")

    disregard_url = reverse("pricing:disregard", args=[item.id, pi_out.id])
    assert client.get(disregard_url).status_code == 405
    assert (
        client.post(
            reverse("pricing:disregard", args=[999999, pi_out.id]),
            {"justification": "ok"},
        ).status_code
        == 404
    )
    assert (
        client.post(
            reverse("pricing:disregard", args=[item.id, 999999]),
            {"justification": "ok"},
        ).status_code
        == 404
    )

    ScreeningDecision.record(item=item, candidate_id=pi_out.id, decision="reject")
    assert client.post(disregard_url, {"justification": "ok"}).status_code == 400
    ScreeningDecision.record(item=item, candidate_id=pi_out.id, decision="accept")

    csrf_client = Client(enforce_csrf_checks=True)
    assert csrf_client.post(disregard_url, {"justification": "ok"}).status_code == 403

    xss = "<script>alert('disregard-xss')</script>"
    resp = client.post(disregard_url, {"justification": xss})
    assert resp.status_code == 200
    assert xss not in resp.content.decode()
    assert "&lt;script&gt;alert(&#x27;disregard-xss&#x27;)&lt;/script&gt;" in resp.content.decode()

    other_html = client.get(reverse("pricing:screening", args=[other_item.id])).content.decode()
    assert "Desconsiderado pela servidora" not in other_html


def test_procurement_detail_shows_estimated_value_and_all_five_pending_states_without_close_button(
    client,
):
    proc, item_a = _make_procurement_with_item()
    item_b = RequestedItem.objects.create(
        procurement=proc,
        short_description="Caneta",
        description="Caneta esferográfica azul",
        quantity=Decimal("20"),
        unit="CAT:PCT",
    )
    pi1 = _make_public_item(9701, price="10.00")
    pi2 = _make_public_item(9702, price="20.00")
    pi3 = _make_public_item(9703, price="30.00")
    ScreeningDecision.record(item=item_b, candidate_id=pi1.id, decision="accept")
    ScreeningDecision.record(item=item_b, candidate_id=pi2.id, decision="accept")
    ItemEstimation.record_method(
        item=item_b,
        estimation_method=EstimationMethod.MEAN.value,
        method_justification="",
    )

    detail_url = reverse("procurement:detail", args=[proc.id])
    html_initial = client.get(detail_url).content.decode()
    assert "<th>Valor estimado</th>" in html_initial
    assert "<th>Pendências</th>" in html_initial
    assert "Justificativa da metodologia ausente" in html_initial
    assert "Encerrar" not in html_initial

    row_a = _item_row(html_initial, item_a.description)
    assert "—" in row_a
    assert "Método não escolhido" in row_a
    assert "Nenhum preço no cálculo" in row_a
    assert "Justificativa do conjunto ausente" not in row_a

    row_b = _item_row(html_initial, item_b.description)
    assert re.search(r"R\$\s*15,00", row_b)
    assert "Justificativa da troca de método ausente" in row_b
    assert "Justificativa do conjunto ausente" in row_b
    assert "Método não escolhido" not in row_b

    # Save survey method + justification -> clears survey pending & item_a method pending
    PriceSurvey.record(
        proc,
        estimation_method=EstimationMethod.MEDIAN.value,
        methodology_justification="Mediana definida para a pesquisa.",
    )
    html_survey_done = client.get(detail_url).content.decode()
    assert "Justificativa da metodologia ausente" not in html_survey_done
    row_a_after = _item_row(html_survey_done, item_a.description)
    assert "Método não escolhido" not in row_a_after
    assert "Nenhum preço no cálculo" in row_a_after

    # Complete item_a (3 prices) and item_b (both justifications) -> Nenhuma pendência
    for pi in (pi1, pi2, pi3):
        ScreeningDecision.record(item=item_a, candidate_id=pi.id, decision="accept")
    ItemEstimation.record_method(
        item=item_b,
        estimation_method=EstimationMethod.MEAN.value,
        method_justification="Média para caneta.",
    )
    ItemEstimation.record_sample_justification(
        item=item_b,
        sample_justification="Apenas dois fornecedores válidos.",
    )

    html_complete = client.get(detail_url).content.decode()
    row_a_done = _item_row(html_complete, item_a.description)
    row_b_done = _item_row(html_complete, item_b.description)
    assert re.search(r"R\$\s*20,00", row_a_done)
    assert "Nenhuma" in row_a_done
    assert re.search(r"R\$\s*15,00", row_b_done)
    assert "Nenhuma" in row_b_done


def test_procurement_detail_pending_respects_manual_disregard(client):
    proc, item = _make_procurement_with_item()
    PriceSurvey.record(
        proc,
        estimation_method=EstimationMethod.MEAN.value,
        methodology_justification="Média adotada.",
    )
    pi1 = _make_public_item(9711, price="10.00")
    pi2 = _make_public_item(9712, price="10.00")
    pi_out = _make_public_item(9713, price="50.00")
    for pi in (pi1, pi2, pi_out):
        ScreeningDecision.record(item=item, candidate_id=pi.id, decision="accept")

    ScreeningDecision.disregard(
        item=item,
        candidate_id=pi_out.id,
        justification="Desconsiderado manualmente.",
    )
    html = client.get(reverse("procurement:detail", args=[proc.id])).content.decode()
    row = _item_row(html, item.description)
    assert re.search(r"R\$\s*10,00", row)
    assert "Justificativa do conjunto ausente" in row


def test_procurement_detail_estimation_summary_avoids_n_plus_one_queries(client):
    proc_small, item_small = _make_procurement_with_item()
    PriceSurvey.record(
        proc_small,
        estimation_method=EstimationMethod.MEAN.value,
        methodology_justification="Média.",
    )
    candidates = [_make_public_item(9720 + j, price=f"{10 + j}.00") for j in range(3)]
    ItemEstimation.record_method(
        item=item_small,
        estimation_method=EstimationMethod.MEDIAN.value,
        method_justification="Mediana.",
    )
    for cand in candidates:
        ScreeningDecision.record(item=item_small, candidate_id=cand.id, decision="accept")

    proc_large, item_first = _make_procurement_with_item()
    PriceSurvey.record(
        proc_large,
        estimation_method=EstimationMethod.MEAN.value,
        methodology_justification="Média.",
    )
    large_items = [item_first]
    for i in range(6):
        large_items.append(
            RequestedItem.objects.create(
                procurement=proc_large,
                short_description=f"Item {i}",
                description=f"Descrição detalhada {i}",
                quantity=Decimal("10"),
                unit="CAT:PCT",
            )
        )
    for item in large_items:
        ItemEstimation.record_method(
            item=item,
            estimation_method=EstimationMethod.MEDIAN.value,
            method_justification="Mediana.",
        )
        for cand in candidates:
            ScreeningDecision.record(item=item, candidate_id=cand.id, decision="accept")

    with CaptureQueriesContext(connection) as q_small:
        assert client.get(reverse("procurement:detail", args=[proc_small.id])).status_code == 200
    with CaptureQueriesContext(connection) as q_large:
        assert client.get(reverse("procurement:detail", args=[proc_large.id])).status_code == 200

    assert len(q_large) == len(q_small)
    assert len(q_large) <= 7
    assert any("itemestimation" in q["sql"].lower() for q in q_large)


def _assert_leading_td_oob_forms_wrapped_in_template(html: str) -> None:
    from html.parser import HTMLParser

    class _Parser(HTMLParser):
        def __init__(self):
            super().__init__()
            self.template_depth = 0
            self.stack: list[str] = []
            self.first_tag: str | None = None
            self.panel_depths: list[int] = []
            self.unwrapped_forms: list[str] = []

        def handle_starttag(self, tag, attrs):
            attr_map = dict(attrs)
            if self.first_tag is None:
                self.first_tag = tag
            if tag == "template":
                self.template_depth += 1
            if attr_map.get("id") == "estimate-panel":
                self.panel_depths.append(self.template_depth)
            if tag == "form" and self.template_depth == 0 and "td" not in self.stack:
                self.unwrapped_forms.append("->".join(self.stack) or "root")
            self.stack.append(tag)

        def handle_endtag(self, tag):
            while self.stack:
                top = self.stack.pop()
                if top == "template" and self.template_depth > 0:
                    self.template_depth -= 1
                if top == tag:
                    break

    parser = _Parser()
    parser.feed(html)
    parser.close()
    assert parser.first_tag == "td"
    assert parser.panel_depths and all(d >= 1 for d in parser.panel_depths), parser.panel_depths
    assert not parser.unwrapped_forms, parser.unwrapped_forms


def test_decide_and_disregard_oob_responses_wrap_panel_forms_in_template(client, monkeypatch):
    proc, item = _make_procurement_with_item()
    PriceSurvey.record(
        proc,
        estimation_method=EstimationMethod.MEAN.value,
        methodology_justification="Média.",
    )
    pi1 = _make_public_item(9801, price="10.00")
    pi2 = _make_public_item(9802, price="10.00")
    pi3 = _make_public_item(9803, price="10.00")
    pi_out = _make_public_item(9804, price="50.00")
    _setup_screening_candidates(monkeypatch, [pi1, pi2, pi3, pi_out])
    for pi in (pi1, pi2, pi3):
        ScreeningDecision.record(item=item, candidate_id=pi.id, decision="accept")

    decide_resp = client.post(
        reverse("pricing:decide", args=[pi_out.id]),
        {"decision": "accept", "item_id": item.id},
    )
    assert decide_resp.status_code == 200
    decide_html = decide_resp.content.decode()
    assert f'<td id="candidate-{pi1.id}-decision" hx-swap-oob="true">' in decide_html
    _assert_leading_td_oob_forms_wrapped_in_template(decide_html)

    disregard_resp = client.post(
        reverse("pricing:disregard", args=[item.id, pi_out.id]),
        {"justification": "Valor discrepante"},
    )
    assert disregard_resp.status_code == 200
    _assert_leading_td_oob_forms_wrapped_in_template(disregard_resp.content.decode())

    reject_resp = client.post(
        reverse("pricing:decide", args=[pi_out.id]),
        {"decision": "reject", "item_id": item.id},
    )
    assert reject_resp.status_code == 200
    _assert_leading_td_oob_forms_wrapped_in_template(reject_resp.content.decode())


def test_reaccepting_disregarded_candidate_preserves_disregard_while_reject_clears_it(
    client, monkeypatch
):
    proc, item = _make_procurement_with_item()
    PriceSurvey.record(
        proc,
        estimation_method=EstimationMethod.MEAN.value,
        methodology_justification="Média.",
    )
    pi1 = _make_public_item(9691, price="10.00")
    pi2 = _make_public_item(9692, price="10.00")
    pi3 = _make_public_item(9693, price="10.00")
    pi_out = _make_public_item(9694, price="50.00")
    _setup_screening_candidates(monkeypatch, [pi1, pi2, pi3, pi_out])
    for pi in (pi1, pi2, pi3, pi_out):
        ScreeningDecision.record(item=item, candidate_id=pi.id, decision="accept")

    disregard_url = reverse("pricing:disregard", args=[item.id, pi_out.id])
    assert client.post(disregard_url, {"justification": "Frete incompatível."}).status_code == 200

    reaccept_resp = client.post(
        reverse("pricing:decide", args=[pi_out.id]),
        {"decision": "accept", "item_id": item.id},
    )
    assert reaccept_resp.status_code == 200
    reaccept_html = reaccept_resp.content.decode()
    assert "fora do cálculo: desconsiderado pela servidora" in reaccept_html
    assert "Desconsiderado pela servidora" in reaccept_html
    assert "Frete incompatível." in reaccept_html
    assert re.search(r"<strong>Valor estimado:</strong>.*?R\$\s*10,00", reaccept_html, re.S)
    dec = ScreeningDecision.objects.get(item=item, candidate_id=pi_out.id)
    assert dec.manually_disregarded is True
    assert dec.disregard_justification == "Frete incompatível."

    reject_resp = client.post(
        reverse("pricing:decide", args=[pi_out.id]),
        {"decision": "reject", "item_id": item.id},
    )
    assert reject_resp.status_code == 200
    reject_html = reject_resp.content.decode()
    assert "Frete incompatível." not in reject_html
    dec.refresh_from_db()
    assert dec.decision == ScreeningDecision.Decision.REJECT
    assert dec.manually_disregarded is False
    assert dec.disregard_justification == ""


def _extract_csrf_token_from_form(html: str, form_pattern: str) -> str:
    form_match = re.search(rf"<form[^>]*{form_pattern}[^>]*>.*?</form>", html, re.S)
    assert form_match is not None, f"Missing form matching {form_pattern!r}"
    token_match = re.search(
        r"""<input[^>]*name=["']csrfmiddlewaretoken["'][^>]*value=["']([^"']+)["']""",
        form_match.group(0),
    )
    assert token_match is not None, f"Missing csrfmiddlewaretoken inside {form_pattern!r}"
    assert token_match.group(1)
    return token_match.group(1)


def test_disregard_restore_view_only_touches_targeted_item(client):
    proc_a, item_a = _make_procurement_with_item()
    proc_b, item_b = _make_procurement_with_item()
    for proc in (proc_a, proc_b):
        PriceSurvey.record(
            proc,
            estimation_method=EstimationMethod.MEAN.value,
            methodology_justification="Média.",
        )

    pi1 = _make_public_item(9811, price="10.00")
    pi2 = _make_public_item(9812, price="10.00")
    pi_out = _make_public_item(9813, price="50.00")
    for item in (item_a, item_b):
        for pi in (pi1, pi2, pi_out):
            ScreeningDecision.record(item=item, candidate_id=pi.id, decision="accept")

    assert (
        client.post(
            reverse("pricing:disregard", args=[item_a.id, pi_out.id]),
            {"justification": "Discrepante A"},
        ).status_code
        == 200
    )
    assert (
        client.post(
            reverse("pricing:disregard", args=[item_b.id, pi_out.id]),
            {"justification": "Discrepante B"},
        ).status_code
        == 200
    )

    resp = client.post(
        reverse("pricing:disregard", args=[item_a.id, pi_out.id]),
        {"action": "restore"},
    )
    assert resp.status_code == 200

    dec_a = ScreeningDecision.objects.get(item=item_a, candidate_id=pi_out.id)
    dec_b = ScreeningDecision.objects.get(item=item_b, candidate_id=pi_out.id)
    assert dec_a.manually_disregarded is False
    assert dec_a.disregard_justification == ""
    assert dec_b.manually_disregarded is True
    assert dec_b.disregard_justification == "Discrepante B"


def test_rendered_survey_disregard_and_restore_forms_include_working_csrf_tokens(monkeypatch):
    csrf_client = Client(enforce_csrf_checks=True)
    proc, item = _make_procurement_with_item()

    detail_url = reverse("procurement:detail", args=[proc.id])
    detail_html = csrf_client.get(detail_url).content.decode()
    survey_url = reverse("pricing:survey", args=[proc.id])
    survey_token = _extract_csrf_token_from_form(
        detail_html, rf"""action=["']{re.escape(survey_url)}["']"""
    )
    survey_resp = csrf_client.post(
        survey_url,
        {
            "csrfmiddlewaretoken": survey_token,
            "estimation_method": EstimationMethod.MEAN.value,
            "methodology_justification": "Média via CSRF.",
        },
    )
    assert survey_resp.status_code == 302

    pi1 = _make_public_item(9821, price="10.00")
    pi2 = _make_public_item(9822, price="10.00")
    pi3 = _make_public_item(9823, price="10.00")
    pi_out = _make_public_item(9824, price="50.00")
    _setup_screening_candidates(monkeypatch, [pi1, pi2, pi3, pi_out])
    for pi in (pi1, pi2, pi3, pi_out):
        ScreeningDecision.record(item=item, candidate_id=pi.id, decision="accept")

    screening_url = reverse("pricing:screening", args=[item.id])
    flagged_html = csrf_client.get(screening_url).content.decode()
    disregard_token = _extract_csrf_token_from_form(
        flagged_html, r"""class=["']disregard-form["']"""
    )
    disregard_url = reverse("pricing:disregard", args=[item.id, pi_out.id])
    disregard_resp = csrf_client.post(
        disregard_url,
        {
            "csrfmiddlewaretoken": disregard_token,
            "justification": "Discrepante com token CSRF.",
        },
    )
    assert disregard_resp.status_code == 200

    disregarded_html = csrf_client.get(screening_url).content.decode()
    restore_token = _extract_csrf_token_from_form(
        disregarded_html, r"""class=["']restore-disregard-form["']"""
    )
    restore_resp = csrf_client.post(
        disregard_url,
        {
            "csrfmiddlewaretoken": restore_token,
            "action": "restore",
        },
    )
    assert restore_resp.status_code == 200
    assert (
        ScreeningDecision.objects.get(item=item, candidate_id=pi_out.id).manually_disregarded
        is False
    )


def test_procurement_summary_ignores_demo_candidate_of_another_item():
    proc, _ = _make_procurement_with_item()
    # Ensure item.id != 1 (demo candidate 1 belongs to demo item_id=1, unit="pacote")
    other_item = RequestedItem.objects.create(
        procurement=proc,
        short_description="Outro papel",
        description="Item diferente do demo 1",
        quantity=Decimal("10"),
        unit="CAT:PCT",
    )
    assert other_item.id != 1
    assert not PublicItem.objects.filter(pk=1).exists()

    survey = PriceSurvey.record(
        proc,
        estimation_method=EstimationMethod.MEAN.value,
        methodology_justification="Média.",
    )
    ScreeningDecision.record(item=other_item, candidate_id=1, decision="accept")

    from pricing.estimation import PendingRequirement
    from procurement.repository import get_procurement

    loaded_proc = get_procurement(proc.id)
    summary = views.summarize_procurement_estimation(loaded_proc, price_survey=survey)
    item_summary = summary.item_summaries[other_item.id]
    assert item_summary.estimated_value is None
    assert PendingRequirement.NO_PRICES_IN_CALCULATION in item_summary.pending

    panel, _ = views.build_item_estimate_panel(other_item)
    assert panel["count"] == 0
    assert panel["estimated_value"] is None


def test_panel_and_procurement_summary_agree_across_estimation_combinations():
    from pricing.estimation import PendingRequirement
    from procurement.repository import get_procurement

    proc, item = _make_procurement_with_item()
    # 6 candidates: first 2 normal, 3rd is outlier for 3-4 prices and auto-discarded at 5+,
    # 4th-6th are normal so 0..6 prices cover empty, <3, flagged, auto-discard, and full sets.
    pool = [
        _make_public_item(9901, price="10.00"),
        _make_public_item(9902, price="12.00"),
        _make_public_item(9903, price="80.00"),
        _make_public_item(9904, price="11.00"),
        _make_public_item(9905, price="13.00"),
        _make_public_item(9906, price="14.00"),
    ]
    PriceSurvey.objects.create(procurement=proc)
    ItemEstimation.objects.create(
        item=item,
        recorded_item_id=item.id,
        item_short_description=item.short_description,
        item_description=item.description,
    )

    methods = (
        "",
        EstimationMethod.MEAN.value,
        EstimationMethod.MEDIAN.value,
        EstimationMethod.MIN.value,
    )
    combinations_checked = 0

    for survey_method in methods:
        for item_method in methods:
            for has_method_just, has_sample_just in ((False, False), (True, True)):
                PriceSurvey.objects.filter(procurement=proc).update(
                    estimation_method=survey_method,
                    methodology_justification="Justificativa" if has_method_just else "",
                )
                ItemEstimation.objects.filter(item=item).update(
                    estimation_method=item_method,
                    method_justification="Motivo item" if has_method_just else "",
                    sample_justification="Amostra reduzida" if has_sample_just else "",
                )
                survey = PriceSurvey.objects.get(procurement=proc)

                for count in range(len(pool) + 1):
                    ScreeningDecision.objects.filter(item=item).delete()
                    for pi in pool[:count]:
                        ScreeningDecision.record(item=item, candidate_id=pi.id, decision="accept")

                    disregard_options = (False, True) if count >= 1 else (False,)
                    for use_disregard in disregard_options:
                        if use_disregard:
                            ScreeningDecision.disregard(
                                item=item,
                                candidate_id=pool[min(2, count - 1)].id,
                                justification="Discrepante.",
                            )

                        panel, _ = views.build_item_estimate_panel(item)
                        summary = views.summarize_procurement_estimation(
                            get_procurement(proc.id),
                            price_survey=survey,
                        )
                        item_summary = summary.item_summaries[item.id]

                        assert item_summary.estimated_value == panel["estimated_value"]
                        assert (PendingRequirement.METHOD_NOT_CHOSEN in item_summary.pending) is (
                            panel["estimation_method"] == ""
                        )
                        assert (
                            PendingRequirement.METHOD_JUSTIFICATION_MISSING in item_summary.pending
                        ) is panel["method_justification_missing"]
                        assert (
                            PendingRequirement.NO_PRICES_IN_CALCULATION in item_summary.pending
                        ) is (panel["count"] == 0)
                        assert (
                            PendingRequirement.SAMPLE_JUSTIFICATION_MISSING in item_summary.pending
                        ) is (
                            panel["count"] > 0
                            and panel["requires_justification"]
                            and not panel["sample_justification"].strip()
                        )
                        combinations_checked += 1

    assert combinations_checked == 4 * 4 * 2 * (1 + 6 * 2)


def test_demo_procurement_detail_marks_only_items_as_read_only(client):
    call_command("load_demo_procurements")
    demo_proc = Procurement.objects.filter(is_demo=True).first()
    assert demo_proc is not None

    html = client.get(reverse("procurement:detail", args=[demo_proc.id])).content.decode()
    assert "Processo de demonstração (itens somente leitura)." in html
    assert "Processo de demonstração (somente leitura)." not in html


def test_whitespace_only_sample_justification_in_model_counts_as_missing_in_panel_and_summary(
    client, monkeypatch
):
    from pricing.estimation import PendingRequirement
    from procurement.repository import get_procurement

    proc, item = _make_procurement_with_item()
    survey = PriceSurvey.record(
        proc,
        estimation_method=EstimationMethod.MEAN.value,
        methodology_justification="Média adotada.",
    )
    pi1 = _make_public_item(9921, price="10.00")
    pi2 = _make_public_item(9922, price="20.00")
    pi3 = _make_public_item(9923, price="30.00")
    _setup_screening_candidates(monkeypatch, [pi1, pi2, pi3])
    ScreeningDecision.record(item=item, candidate_id=pi1.id, decision="accept")
    ScreeningDecision.record(item=item, candidate_id=pi2.id, decision="accept")

    ItemEstimation.record_sample_justification(item=item, sample_justification="   ")

    panel, _ = views.build_item_estimate_panel(item)
    assert panel["requires_justification"] is True
    assert panel["sample_justification_missing"] is True

    summary = views.summarize_procurement_estimation(get_procurement(proc.id), price_survey=survey)
    assert PendingRequirement.SAMPLE_JUSTIFICATION_MISSING in summary.item_summaries[item.id].pending

    detail_html = client.get(reverse("procurement:detail", args=[proc.id])).content.decode()
    assert "Justificativa do conjunto ausente" in _item_row(detail_html, item.description)

    screening_html = client.get(reverse("pricing:screening", args=[item.id])).content.decode()
    assert "Menos de três preços: a pesquisa exige justificativa" in screening_html

    ItemEstimation.record_sample_justification(
        item=item, sample_justification="  Apenas dois fornecedores válidos.  "
    )
    panel_ok, _ = views.build_item_estimate_panel(item)
    assert panel_ok["sample_justification_missing"] is False
    summary_ok = views.summarize_procurement_estimation(
        get_procurement(proc.id), price_survey=survey
    )
    assert (
        PendingRequirement.SAMPLE_JUSTIFICATION_MISSING
        not in summary_ok.item_summaries[item.id].pending
    )
