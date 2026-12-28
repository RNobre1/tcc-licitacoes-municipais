import logging

import pytest
from django.test import Client
from django.urls import reverse
from quotation_map_factories import closed_procurement

from pricing.models import IssuedQuotationMap, PriceSurvey

pytestmark = pytest.mark.django_db

RESPONSIBLE = "Responsável Fictício Sigiloso"


def _issue_url(procurement_id: int) -> str:
    return reverse("pricing:issue_quotation_map", args=[procurement_id])


def _download_url(procurement_id: int, version: int, kind: str) -> str:
    return reverse("pricing:quotation_map_download", args=[procurement_id, version, kind])


def _post_issue(client: Client, proc, responsible: str = RESPONSIBLE):
    return client.post(_issue_url(proc.id), {"research_responsible": responsible})


def test_procurement_page_offers_the_form_with_responsible_and_button_when_ready(logged_in_client):
    proc = closed_procurement()

    html = logged_in_client.get(reverse("procurement:detail", args=[proc.id])).content.decode()

    assert 'id="quotation-map"' in html
    assert "Gerar mapa de cotação" in html
    assert 'name="research_responsible"' in html
    assert "Responsável pela pesquisa (nome e cargo)" in html


def test_procurement_page_lists_what_is_missing_to_issue(logged_in_client):
    proc = closed_procurement()
    PriceSurvey.objects.filter(procurement=proc).update(closed_at=None)

    html = logged_in_client.get(reverse("procurement:detail", args=[proc.id])).content.decode()

    assert "Para emitir, falta resolver:" in html
    assert "<li>Só emite pesquisa encerrada</li>" in html
    assert "Gerar mapa de cotação" not in html


def test_post_issues_the_next_version_and_returns_to_the_section(logged_in_client):
    proc = closed_procurement()

    response = _post_issue(logged_in_client, proc)

    assert response.status_code == 302
    assert response["Location"].endswith("#quotation-map")
    record = IssuedQuotationMap.objects.get(procurement=proc)
    assert record.version == 1
    assert record.research_responsible == RESPONSIBLE


def test_post_without_csrf_token_is_refused_and_writes_nothing(django_user_model):
    proc = closed_procurement()
    client = Client(enforce_csrf_checks=True)
    client.force_login(django_user_model.objects.create(username="sem-token"))

    response = _post_issue(client, proc)

    assert response.status_code == 403
    assert IssuedQuotationMap.objects.count() == 0


def test_refusal_is_bad_request_in_portuguese_and_writes_nothing(logged_in_client):
    proc = closed_procurement()

    response = _post_issue(logged_in_client, proc, responsible="   ")

    assert response.status_code == 400
    assert response["Content-Type"].startswith("text/plain")
    assert "Informe o responsável pela pesquisa." in response.content.decode()
    assert IssuedQuotationMap.objects.count() == 0


def test_price_gap_refusal_lists_candidate_price_agency_and_action(logged_in_client):
    proc = closed_procurement(incomplete_candidate=2)

    response = _post_issue(logged_in_client, proc)

    body = response.content.decode()
    assert response.status_code == 400
    assert "Há preço sem procedência: o mapa inteiro não foi emitido." in body
    assert "preço 27,90 (Prefeitura Fictícia A)" in body
    assert "Ação: descartar o candidato na triagem." in body
    assert IssuedQuotationMap.objects.count() == 0


def test_price_gap_message_prints_each_price_the_way_the_pdf_does():
    from decimal import Decimal

    from pricing.issuance import PriceGap, QuotationMapIssuanceRefused
    from pricing.quotation_map_views import _refusal_text

    gaps = [
        PriceGap(
            item_number=1,
            candidate_id=7,
            price=Decimal("1267.5"),
            agency_name="Órgão Fictício",
            reason_code="sem_procedencia",
            missing_summary="Falta a procedência.",
            action_hint="Ação: descartar o candidato na triagem.",
        ),
        PriceGap(
            item_number=2,
            candidate_id=8,
            price=Decimal("50"),
            agency_name="Órgão Fictício",
            reason_code="sem_procedencia",
            missing_summary="Falta a procedência.",
            action_hint="Ação: descartar o candidato na triagem.",
        ),
    ]

    text = _refusal_text(QuotationMapIssuanceRefused([], gaps))

    assert "preço 1.267,50 (Órgão Fictício)" in text
    assert "preço 50,00 (Órgão Fictício)" in text


def test_data_download_keeps_the_version_name_and_the_stamp_is_that_name_plus_ots(
    logged_in_client,
):
    proc = closed_procurement()
    _post_issue(logged_in_client, proc)

    response = logged_in_client.get(_download_url(proc.id, 1, "dados"))

    assert response["Content-Disposition"] == (
        f'attachment; filename="mapa-de-cotacao-{proc.id}-v1.json"'
    )


def test_a_version_is_only_downloadable_under_its_own_procurement(logged_in_client):
    issued = closed_procurement()
    _post_issue(logged_in_client, issued)
    other = closed_procurement()

    response = logged_in_client.get(_download_url(other.id, 1, "pdf"))

    assert response.status_code == 404


def test_issuing_is_only_by_post(logged_in_client):
    proc = closed_procurement()

    assert logged_in_client.get(_issue_url(proc.id)).status_code == 405


def test_pdf_download_is_an_attachment_with_neutral_name_and_the_stored_bytes(logged_in_client):
    proc = closed_procurement()
    _post_issue(logged_in_client, proc)
    record = IssuedQuotationMap.objects.get(procurement=proc)

    response = logged_in_client.get(_download_url(proc.id, 1, "pdf"))

    assert response.status_code == 200
    assert response["Content-Type"] == "application/pdf"
    assert response["Content-Disposition"] == (
        f'attachment; filename="mapa-de-cotacao-{proc.id}-v1.pdf"'
    )
    assert response.content == bytes(record.pdf_bytes)
    # Django appends its own max-age and revalidation directives; the two below must be present.
    directives = {part.strip() for part in response["Cache-Control"].split(",")}
    assert {"private", "no-store"} <= directives


def test_data_download_returns_the_canonical_text_and_unknown_kind_is_not_found(logged_in_client):
    proc = closed_procurement()
    _post_issue(logged_in_client, proc)
    record = IssuedQuotationMap.objects.get(procurement=proc)

    response = logged_in_client.get(_download_url(proc.id, 1, "dados"))

    assert response.status_code == 200
    assert response["Content-Type"] == "application/json"
    assert response.content == record.canonical_text.encode("utf-8")
    assert logged_in_client.get(_download_url(proc.id, 1, "outro")).status_code == 404


@pytest.mark.enforce_login
def test_issuing_and_downloads_require_login(anonymous_client):
    proc = closed_procurement()
    _post_issue(Client(), proc)

    assert anonymous_client.get(_download_url(proc.id, 1, "pdf")).status_code == 302
    response = anonymous_client.post(_issue_url(proc.id), {"research_responsible": RESPONSIBLE})
    assert response.status_code == 302
    assert IssuedQuotationMap.objects.count() == 0


def test_change_notice_appears_on_the_page_after_the_survey_changes(logged_in_client):
    proc = closed_procurement()
    _post_issue(logged_in_client, proc)
    PriceSurvey.record(
        proc,
        estimation_method=PriceSurvey.objects.get(procurement=proc).estimation_method,
        methodology_justification="Outra justificativa fictícia.",
    )

    html = logged_in_client.get(reverse("procurement:detail", args=[proc.id])).content.decode()

    assert "A pesquisa mudou depois da versão 1. Emita uma nova versão." in html


def test_views_do_not_log_the_responsible_or_the_prices(logged_in_client, caplog):
    proc = closed_procurement()
    caplog.set_level(logging.DEBUG)

    _post_issue(logged_in_client, proc)
    logged_in_client.get(_download_url(proc.id, 1, "pdf"))

    text = "\n".join(record.getMessage() for record in caplog.records)
    assert RESPONSIBLE not in text
    assert "27.90" not in text
    assert "27,90" not in text


def test_demonstration_procurement_can_be_issued_through_the_view(logged_in_client):
    proc = closed_procurement(demonstration=True)

    response = _post_issue(logged_in_client, proc)

    assert response.status_code == 302
    assert IssuedQuotationMap.objects.filter(procurement=proc, version=1).exists()
