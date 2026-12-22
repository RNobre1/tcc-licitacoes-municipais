import datetime
import re
from decimal import Decimal

import pytest
from django.core.management import call_command
from django.test import Client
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
        {"estimation_method": EstimationMethod.MEAN.value, "method_justification": "Troca do item."},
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
