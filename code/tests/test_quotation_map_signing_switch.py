"""The quotation map's digital signature is off unless QUOTATION_MAP_SIGNING_ENABLED turns it on.

Off: the page has no sign button, no upload and no signed copy, and does not load sign_map.js; the
signed-file endpoint answers 404; the PDF has no "Assinatura digital" row. On: as before (see
test_signed_quotation_map.py). Nothing is deleted either way.
"""

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.template.loader import render_to_string
from django.urls import reverse
from quotation_map_factories import closed_procurement
from signed_pdf_files import signed_copy

from pricing import issuance, quotation_map_pdf
from pricing.models import SignedQuotationMap

pytestmark = pytest.mark.django_db

CODE_DIR = Path(__file__).resolve().parent.parent
VARIABLE = "QUOTATION_MAP_SIGNING_ENABLED"
PDF = b"%PDF-1.7\n1 0 obj\n<< /Type /Catalog >>\nendobj\n%%EOF\n"
OTHER_SECTIONS = ["Procedência dos preços", "Dados da pesquisa", "Carimbo de tempo"]


@pytest.fixture
def issued(django_user_model):
    """A map issued from a closed procurement; keeps the document it was rendered from."""
    documents = []

    def render(document):
        documents.append(document)
        return PDF

    record = issuance.issue_quotation_map(
        closed_procurement().id,
        user=django_user_model.objects.create(username="emissor-chave"),
        research_responsible="Responsável Fictício",
        render_pdf=render,
    )
    return record, documents[0]


def _setting_in_a_new_process(value: str | None) -> bool:
    """Read the setting the way the application reads it at start, with the variable set or not."""
    env = {name: text for name, text in os.environ.items() if name != VARIABLE}
    if value is not None:
        env[VARIABLE] = value
    result = subprocess.run(
        [sys.executable, "-c", f"import config.settings as s; print(s.{VARIABLE})"],
        cwd=CODE_DIR,
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout.strip() == "True"


def test_the_signature_is_off_when_the_variable_is_not_set():
    assert _setting_in_a_new_process(None) is False


@pytest.mark.parametrize(
    ("value", "on"),
    [
        ("true", True),
        ("True", True),
        ("TRUE", True),
        (" yes ", True),
        ("1", True),
        ("false", False),
        ("0", False),
        ("no", False),
        ("", False),
        # Same words as the other switches: "on" and "sim" do not turn it on.
        ("on", False),
        ("sim", False),
    ],
)
def test_the_variable_is_read_like_the_other_switches(value, on):
    assert _setting_in_a_new_process(value) is on


def _page(client, record) -> str:
    return client.get(reverse("procurement:detail", args=[record.procurement_id])).content.decode()


def _sign_url(record) -> str:
    return reverse("pricing:signed_quotation_map", args=[record.procurement_id, record.version])


def _signed_download_url(record) -> str:
    return reverse(
        "pricing:quotation_map_download", args=[record.procurement_id, record.version, "assinado"]
    )


@pytest.mark.parametrize("on", [False, True])
def test_the_page_has_the_signature_controls_only_when_it_is_on(
    logged_in_client, settings, issued, on
):
    record, _ = issued
    settings.QUOTATION_MAP_SIGNING_ENABLED = on

    page = _page(logged_in_client, record)

    assert "Baixar PDF" in page
    for marker in (
        "data-sign-map",
        "js/sign_map",
        "Assinar com o certificado digital",
        "Enviar PDF assinado",
        _sign_url(record),
    ):
        assert (marker in page) is on, marker


def test_a_signed_copy_is_not_shown_while_it_is_off_and_is_not_deleted(
    logged_in_client, settings, issued
):
    record, _ = issued
    signed = signed_copy(PDF)
    settings.QUOTATION_MAP_SIGNING_ENABLED = True
    upload = SimpleUploadedFile("mapa.pdf", signed, content_type="application/pdf")
    assert logged_in_client.post(_sign_url(record), {"signed_pdf": upload}).status_code == 302

    settings.QUOTATION_MAP_SIGNING_ENABLED = False
    page = _page(logged_in_client, record)

    assert "PDF assinado, guardado em" not in page
    assert _signed_download_url(record) not in page
    assert logged_in_client.get(_signed_download_url(record)).status_code == 404
    kept = SignedQuotationMap.objects.get()
    assert bytes(kept.pdf_bytes) == signed

    settings.QUOTATION_MAP_SIGNING_ENABLED = True
    assert logged_in_client.get(_signed_download_url(record)).content == signed


def test_the_signed_file_endpoint_is_not_found_while_it_is_off(logged_in_client, settings, issued):
    record, _ = issued
    settings.QUOTATION_MAP_SIGNING_ENABLED = False
    upload = SimpleUploadedFile("mapa.pdf", signed_copy(PDF), content_type="application/pdf")

    assert logged_in_client.get(_sign_url(record)).status_code == 404
    assert logged_in_client.post(_sign_url(record), {"signed_pdf": upload}).status_code == 404
    assert not SignedQuotationMap.objects.exists()


def _pdf_html(document, settings, on: bool) -> str:
    settings.QUOTATION_MAP_SIGNING_ENABLED = on
    context = quotation_map_pdf.build_pdf_context(document, font_urls={})
    return " ".join(render_to_string(quotation_map_pdf.TEMPLATE_NAME, context).split())


@pytest.mark.parametrize("on", [False, True])
def test_the_pdf_has_the_signature_row_only_when_it_is_on(issued, settings, on):
    _, document = issued

    html = _pdf_html(document, settings, on)
    section = html.split("Verificação de autenticidade</h2>", 1)[1]
    parts = re.findall(r"<dt>([^<]+)</dt>", section)

    assert parts == (["Assinatura digital", *OTHER_SECTIONS] if on else OTHER_SECTIONS)
    assert ("validar.iti.gov.br" in section) is on
    assert ("Quando assinado com certificado digital" in section) is on


def test_the_signature_row_is_the_only_difference_in_the_pdf(issued, settings):
    _, document = issued

    on = _pdf_html(document, settings, True)
    off = _pdf_html(document, settings, False)

    assert re.sub(r"<dt>Assinatura digital</dt> <dd>.*?</dd> ?", "", on, count=1) == off
