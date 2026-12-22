import re
from decimal import Decimal

import pytest
from django.core.management import call_command
from django.test import Client
from django.urls import reverse

from pricing.estimation import EstimationMethod
from pricing.models import PriceSurvey
from procurement.models import Procurement, RequestedItem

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
            {"estimation_method": EstimationMethod.MEDIAN.value, "methodology_justification": ""},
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
    assert client.post(reverse("pricing:survey", args=[999999]), {"estimation_method": "mean"}).status_code == 404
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
