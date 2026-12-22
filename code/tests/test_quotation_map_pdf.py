import hashlib
import re
import sys
import zlib
from pathlib import Path

import pytest
from quotation_map_factories import closed_procurement

from pricing import issuance, quotation_map_pdf
from pricing.canonical_form import CANONICAL_KEYS
from pricing.issuance import QuotationMapIssuanceRefused
from pricing.models import IssuedQuotationMap
from pricing.quotation_map_pdf import (
    ExternalResourceRefused,
    render_quotation_map_pdf,
    restricted_url_fetcher,
)
from procurement.models import RequestedItem

pytestmark = pytest.mark.django_db

RESPONSIBLE = "Responsável Fictício"
EXTERNAL_IMAGE = '<img src="https://exemplo.invalid/imagem.png" alt="fictícia">'


@pytest.fixture
def issuer(django_user_model):
    return django_user_model.objects.create(username="emissor-pdf")


def _issue_real(proc, user):
    return issuance.issue_quotation_map(
        proc.id,
        user=user,
        research_responsible=RESPONSIBLE,
        render_pdf=render_quotation_map_pdf,
    )


def _capture_html(monkeypatch) -> list[str]:
    captured: list[str] = []
    real_render = quotation_map_pdf.render_to_string

    def spy(template_name, context=None, *args, **kwargs):
        html = real_render(template_name, context, *args, **kwargs)
        captured.append(html)
        return html

    monkeypatch.setattr(quotation_map_pdf, "render_to_string", spy)
    return captured


def _pdf_streams(pdf: bytes) -> list[bytes]:
    """Every stream of the PDF, decompressed when it is Flate-encoded."""
    streams = []
    for match in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", pdf, re.DOTALL):
        raw = match.group(1)
        try:
            streams.append(zlib.decompress(raw))
        except zlib.error:
            streams.append(raw)
    return streams


def test_issuance_refuses_when_pdf_library_is_unavailable_and_saves_nothing(issuer, monkeypatch):
    proc = closed_procurement()
    monkeypatch.setitem(sys.modules, "weasyprint", None)

    with pytest.raises(QuotationMapIssuanceRefused) as refused:
        _issue_real(proc, issuer)

    assert any("WeasyPrint" in reason for reason in refused.value.reasons)
    assert any("nada foi emitido" in reason for reason in refused.value.reasons)
    assert IssuedQuotationMap.objects.count() == 0


def test_pdf_is_pdfa3u_and_carries_the_canonical_json_as_data_attachment(issuer):
    proc = closed_procurement()

    record = _issue_real(proc, issuer)

    pdf = bytes(record.pdf_bytes)
    assert pdf.startswith(b"%PDF-1.7")
    streams = _pdf_streams(pdf)
    searchable = b"".join([pdf, *streams])
    assert re.search(rb"pdfaid:part(>|=\"?)\s*3", searchable)
    assert re.search(rb"pdfaid:conformance(>|=\"?)\s*U", searchable)
    assert re.search(rb"/AFRelationship\s*/Data", searchable)
    embedded = [s for s in streams if s.startswith(bytes(record.canonical_text, "utf-8")[:64])]
    assert embedded, "the attachment is not in the PDF"
    attached = embedded[0]
    assert hashlib.sha256(attached).hexdigest() == record.canonical_sha256
    assert attached == record.canonical_text.encode("utf-8")
    assert hashlib.sha256(pdf).hexdigest() == record.pdf_sha256


def test_fetcher_serves_only_the_bundled_fonts_and_refuses_everything_else():
    font = quotation_map_pdf.FONT_DIR / "AtkinsonHyperlegibleNext-Regular.woff2"
    served = restricted_url_fetcher(font.as_uri())
    try:
        assert served["mime_type"] == "font/woff2"
    finally:
        served["file_obj"].close()

    for refused_url in (
        "https://exemplo.invalid/imagem.png",
        "http://127.0.0.1/",
        Path("/etc/hosts").as_uri(),
        (quotation_map_pdf.FONT_DIR / ".." / "LICENSE").as_uri(),
    ):
        with pytest.raises(ExternalResourceRefused):
            restricted_url_fetcher(refused_url)


def test_external_image_in_a_description_is_text_and_triggers_no_request(issuer, monkeypatch):
    proc = closed_procurement()
    RequestedItem.objects.filter(procurement=proc).update(description=EXTERNAL_IMAGE)
    requested: list[str] = []

    def spy_fetcher(url, *args, **kwargs):
        requested.append(url)
        return restricted_url_fetcher(url, *args, **kwargs)

    captured = _capture_html(monkeypatch)

    record = issuance.issue_quotation_map(
        proc.id,
        user=issuer,
        research_responsible=RESPONSIBLE,
        render_pdf=lambda document: render_quotation_map_pdf(document, fetcher=spy_fetcher),
    )

    assert record.version == 1
    assert "&lt;img src=&quot;https://exemplo.invalid/imagem.png&quot;" in captured[-1]
    assert "<img src=" not in captured[-1]
    assert requested, "the bundled fonts should have been requested"
    assert all(url.startswith(quotation_map_pdf.FONT_DIR.as_uri()) for url in requested)


def test_demonstration_banner_on_every_page_only_for_demonstration_procurements(
    issuer, monkeypatch
):
    banner = quotation_map_pdf.DEMONSTRATION_BANNER
    captured = _capture_html(monkeypatch)

    _issue_real(closed_procurement(demonstration=True), issuer)
    _issue_real(closed_procurement(), issuer)

    assert banner in captured[0]
    assert banner not in captured[1]


def test_numbers_are_brazilian_in_the_pdf_html(issuer, monkeypatch):
    proc = closed_procurement(prices=("27.80", "27.90", "28.00"))
    captured = _capture_html(monkeypatch)

    _issue_real(proc, issuer)

    html = captured[-1]
    assert "R$ 27,90" in html
    assert "R$ 27.90" not in html


def test_missing_source_quantity_renders_not_informed_in_the_price_row():
    k = CANONICAL_KEYS
    provenance = {
        k.ORGAO: "Prefeitura Fictícia A",
        k.CNPJ_ORGAO: "10000000000001",
        k.UNIDADE_COMPRADORA: "Secretaria fictícia",
        k.MUNICIPIO: "Município Fictício Alfa",
        k.UF: "PA",
        k.NUMERO_CONTROLE_PNCP: "10000000000001-1-000001/2026",
        k.NUMERO_ITEM: 1,
        k.SEQUENCIAL_RESULTADO: 2,
        k.DATA_RESULTADO: "2026-10-28",
        k.MODALIDADE: "Pregão - Eletrônico",
        k.DATA_PUBLICACAO: "2026-11-01",
        k.DESCRICAO_ORIGEM: "DEMO-Papel sulfite A4",
        k.UNIDADE_ORIGEM: "RESMA",
        k.QUANTIDADE_ORIGEM: None,
        k.VALOR_UNITARIO_HOMOLOGADO: "27.8",
        k.ENDERECO_PORTAL: "https://pncp.gov.br/app/editais/10000000000001/2026/1",
        k.ENDERECO_API_RESULTADO: "https://pncp.gov.br/api/pncp/v1/x",
        k.CONSULTADO_EM: "2026-11-02T10:10:00Z",
    }
    entry = {
        k.ID_CANDIDATO: 1,
        k.PRECO_CALCULO: "27.8",
        k.SITUACAO: "utilizado",
        k.PROCEDENCIA: provenance,
    }

    row = quotation_map_pdf._price_row(entry)

    assert row["quantidade_origem"] == quotation_map_pdf.NOT_INFORMED
    assert row["preco"] == "R$ 27,80"


def test_pdf_html_carries_the_canonical_digest_and_the_total_row(issuer, monkeypatch):
    proc = closed_procurement(prices=("27.80", "27.90", "28.00"))
    captured = _capture_html(monkeypatch)

    record = _issue_real(proc, issuer)

    assert "Valor total do mapa" in captured[-1]
    assert record.canonical_sha256 in captured[-1]
