import hashlib
import logging
import queue
import re
import sys
import threading
import zlib
from decimal import ROUND_DOWN, ROUND_HALF_UP, ROUND_UP
from pathlib import Path

import pytest
import weasyprint
from quotation_map_factories import closed_procurement
from weasyprint import HTML

from pricing import issuance, quotation_map_pdf
from pricing.canonical_form import CANONICAL_KEYS
from pricing.estimation import EstimationMethod
from pricing.issuance import QuotationMapIssuanceRefused
from pricing.models import IssuedQuotationMap, ItemEstimation
from pricing.quotation_map_fetcher import BundledFontFetcher, ExternalResourceRefused
from pricing.quotation_map_pdf import render_quotation_map_pdf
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

    assert tuple(refused.value.reasons) == (issuance.PDF_UNAVAILABLE,)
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
    from weasyprint.urls import URLFetcherResponse

    fetcher = BundledFontFetcher(quotation_map_pdf.FONT_DIR)
    font = quotation_map_pdf.FONT_DIR / "AtkinsonHyperlegibleNext-Regular.woff2"
    served = fetcher(font.as_uri())
    try:
        assert isinstance(served, URLFetcherResponse)
        assert served.content_type == "font/woff2"
        assert served.url == font.as_uri()
    finally:
        served.close()

    for refused_url in (
        "https://exemplo.invalid/imagem.png",
        "http://127.0.0.1/",
        Path("/etc/hosts").as_uri(),
        (quotation_map_pdf.FONT_DIR / ".." / "LICENSE").as_uri(),
    ):
        with pytest.raises(ExternalResourceRefused):
            fetcher(refused_url)


def test_external_image_in_a_description_is_text_and_triggers_no_request(issuer, monkeypatch):
    proc = closed_procurement()
    RequestedItem.objects.filter(procurement=proc).update(description=EXTERNAL_IMAGE)
    requested: list[str] = []

    class SpyFetcher(BundledFontFetcher):
        def fetch(self, url, headers=None):
            requested.append(url)
            return super().fetch(url, headers)

    captured = _capture_html(monkeypatch)

    record = issuance.issue_quotation_map(
        proc.id,
        user=issuer,
        research_responsible=RESPONSIBLE,
        render_pdf=lambda document: render_quotation_map_pdf(
            document, fetcher=SpyFetcher(quotation_map_pdf.FONT_DIR)
        ),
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


def _provenance() -> dict:
    k = CANONICAL_KEYS
    return {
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
        k.FORNECEDOR: {k.TIPO: "nao-informado", k.NOME: "", k.CNPJ: ""},
    }


def _price_entry(situation: str) -> dict:
    k = CANONICAL_KEYS
    return {
        k.ID_CANDIDATO: 1,
        k.PRECO_CALCULO: "27.8",
        k.SITUACAO: situation,
        k.JUSTIFICATIVA_DESCONSIDERACAO: None,
        k.PROCEDENCIA: _provenance(),
    }


def test_missing_source_quantity_renders_not_informed_in_the_price_row():
    row = quotation_map_pdf._price_row(_price_entry("usado"))

    assert row["source_quantity"] == quotation_map_pdf.NOT_INFORMED
    assert row["price"] == "R$ 27,80"


def test_pdf_html_carries_the_canonical_digest_and_the_total_row(issuer, monkeypatch):
    proc = closed_procurement(prices=("27.80", "27.90", "28.00"))
    captured = _capture_html(monkeypatch)

    record = _issue_real(proc, issuer)

    assert "Valor total do mapa" in captured[-1]
    assert record.canonical_sha256 in captured[-1]


def test_map_total_is_written_once_as_the_last_row_of_the_summary(issuer, monkeypatch):
    captured = _capture_html(monkeypatch)

    _issue_real(closed_procurement(prices=("27.80", "27.90", "28.00")), issuer)

    html = captured[-1]
    summary = html.split("<h2>2. Quadro-resumo</h2>", 1)[1].split("</table>", 1)[0]
    rows = re.findall(r"<tr>.*?</tr>", summary, re.DOTALL)
    assert html.count("Valor total do mapa") == 1
    assert "<tfoot" not in summary
    assert "Valor total do mapa" in rows[-1]


def _unreadable_font_fetcher(url, *args, **kwargs):
    from weasyprint.urls import URLFetcherResponse

    return URLFetcherResponse(url, body=b"nao e uma fonte", headers={"Content-Type": "font/woff2"})


def test_pdf_embeds_only_the_bundled_font(issuer):
    record = _issue_real(closed_procurement(), issuer)

    pdf = bytes(record.pdf_bytes)
    names = set(
        re.findall(rb"/BaseFont\s*/([A-Za-z0-9+_,\-]+)", b"".join([pdf, *_pdf_streams(pdf)]))
    )

    assert names, "no embedded font was found in the PDF"
    assert all(b"Atkinson" in name for name in names), names


def test_font_that_does_not_load_refuses_the_issuance_instead_of_falling_back(issuer):
    proc = closed_procurement()

    with pytest.raises(QuotationMapIssuanceRefused):
        issuance.issue_quotation_map(
            proc.id,
            user=issuer,
            research_responsible=RESPONSIBLE,
            render_pdf=lambda document: render_quotation_map_pdf(
                document, fetcher=_unreadable_font_fetcher
            ),
        )

    assert IssuedQuotationMap.objects.count() == 0


def test_external_image_is_refused_without_stopping_the_render_or_asking_the_network(monkeypatch):
    import socket

    from weasyprint import HTML

    def no_network(self, *args, **kwargs):
        raise AssertionError("the PDF renderer tried to open a network connection")

    monkeypatch.setattr(socket.socket, "connect", no_network)
    html = (
        "<!doctype html><html><body><p>Texto</p>"
        '<img src="https://exemplo.invalid/imagem.png" alt="fictícia"></body></html>'
    )

    pdf = HTML(string=html, url_fetcher=BundledFontFetcher(quotation_map_pdf.FONT_DIR)).write_pdf()

    assert pdf.startswith(b"%PDF")


def test_missing_bundled_font_refuses_the_issuance_instead_of_falling_back(
    issuer, monkeypatch, tmp_path
):
    monkeypatch.setattr(quotation_map_pdf, "FONT_DIR", tmp_path)
    proc = closed_procurement()

    with pytest.raises(QuotationMapIssuanceRefused):
        _issue_real(proc, issuer)

    assert IssuedQuotationMap.objects.count() == 0


def test_money_has_thousands_dots_and_at_least_two_decimals_without_rounding():
    assert quotation_map_pdf._money("11188") == "R$ 11.188,00"
    assert quotation_map_pdf._money("1000000") == "R$ 1.000.000,00"
    assert quotation_map_pdf._money("27.8") == "R$ 27,80"
    assert quotation_map_pdf._money("27.8123") == "R$ 27,8123"
    assert quotation_map_pdf._money(None) == quotation_map_pdf.NOT_INFORMED


def test_quantity_keeps_no_decimals_when_whole_and_groups_thousands():
    assert quotation_map_pdf._number("10") == "10"
    assert quotation_map_pdf._number("1000") == "1.000"
    assert quotation_map_pdf._number("2.5") == "2,5"
    assert quotation_map_pdf._number(None) == quotation_map_pdf.NOT_INFORMED


def test_every_pdf_failure_shows_the_same_plain_message(issuer, monkeypatch, tmp_path):
    monkeypatch.setitem(sys.modules, "weasyprint", None)
    with pytest.raises(QuotationMapIssuanceRefused) as library_missing:
        _issue_real(closed_procurement(), issuer)
    monkeypatch.undo()
    monkeypatch.setattr(quotation_map_pdf, "FONT_DIR", tmp_path)
    with pytest.raises(QuotationMapIssuanceRefused) as font_missing:
        _issue_real(closed_procurement(), issuer)

    assert (
        tuple(library_missing.value.reasons)
        == tuple(font_missing.value.reasons)
        == (issuance.PDF_UNAVAILABLE,)
    )
    assert "WeasyPrint" not in issuance.PDF_UNAVAILABLE
    assert "Nada foi emitido." in issuance.PDF_UNAVAILABLE
    assert IssuedQuotationMap.objects.count() == 0


def test_log_names_each_cause_and_never_the_research_data(issuer, monkeypatch, tmp_path, caplog):
    caplog.set_level(logging.WARNING, logger="pricing")
    monkeypatch.setitem(sys.modules, "weasyprint", None)
    with pytest.raises(QuotationMapIssuanceRefused):
        _issue_real(closed_procurement(), issuer)
    library_log = caplog.text
    caplog.clear()
    monkeypatch.undo()
    monkeypatch.setattr(quotation_map_pdf, "FONT_DIR", tmp_path)
    with pytest.raises(QuotationMapIssuanceRefused):
        _issue_real(closed_procurement(), issuer)
    font_log = caplog.text

    assert "WeasyPrint library unavailable" in library_log
    assert "AtkinsonHyperlegibleNext" not in library_log
    assert "font missing: AtkinsonHyperlegibleNext-Regular.woff2" in font_log
    assert str(tmp_path) not in font_log
    for research_data in (RESPONSIBLE, "Processo fictício de emissão", "Item fictício"):
        assert research_data not in library_log + font_log


def test_unreadable_font_is_logged_as_unreadable_by_name(issuer, monkeypatch, caplog):
    caplog.set_level(logging.WARNING, logger="pricing")
    proc = closed_procurement()

    with pytest.raises(QuotationMapIssuanceRefused):
        issuance.issue_quotation_map(
            proc.id,
            user=issuer,
            research_responsible=RESPONSIBLE,
            render_pdf=lambda document: render_quotation_map_pdf(
                document, fetcher=_unreadable_font_fetcher
            ),
        )

    assert "font unreadable: AtkinsonHyperlegibleNext-Regular.woff2" in caplog.text
    assert RESPONSIBLE not in caplog.text


def _capture_context(monkeypatch) -> list[dict]:
    captured: list[dict] = []
    real_build = quotation_map_pdf.build_pdf_context

    def spy(document, **kwargs):
        context = real_build(document, **kwargs)
        captured.append(context)
        return context

    monkeypatch.setattr(quotation_map_pdf, "build_pdf_context", spy)
    return captured


def test_criterion_numbers_are_brazilian_and_keep_their_value(issuer, monkeypatch):
    contexts = _capture_context(monkeypatch)

    _issue_real(closed_procurement(), issuer)

    context = contexts[-1]
    assert "constante 1,4826, com piso de escala 0,074381" in context["criterion_explanation"]
    sentence = quotation_map_pdf._criterion_sentence(
        {
            CANONICAL_KEYS.LIMIAR_DESVIO: "3",
            CANONICAL_KEYS.CONSTANTE_ESCALA: "1.482600",
            CANONICAL_KEYS.PISO_ESCALA: "0.074381",
            CANONICAL_KEYS.MINIMO_DESCARTE_AUTOMATICO: 5,
            CANONICAL_KEYS.MINIMO_TRIAGEM_DISCREPANCIA: 3,
        }
    )
    assert "constante 1,4826, com piso de escala 0,074381" in sentence


def test_range_ends_use_the_displayed_centavo_value_with_reais(issuer, monkeypatch):
    contexts = _capture_context(monkeypatch)

    _issue_real(closed_procurement(prices=("27.80", "27.90", "28.00", "28.10", "28.20")), issuer)

    item = contexts[-1]["items"][0]
    assert re.fullmatch(r"R\$ \d+,\d{2}", item["band_lower"]), item["band_lower"]
    assert re.fullmatch(r"R\$ \d+,\d{2}", item["band_upper"]), item["band_upper"]


def test_price_count_is_the_number_that_entered_the_calculation(issuer, monkeypatch):
    contexts = _capture_context(monkeypatch)

    _issue_real(closed_procurement(prices=("27.80", "27.90", "28.00", "27.85", "900.00")), issuer)

    item = contexts[-1]["summary"][0]
    assert item["prices_in_calculation"] == 4


@pytest.mark.parametrize(
    ("situation", "wording"),
    [
        ("usado", "Usado no cálculo"),
        ("descartado-pelo-criterio", "Descartado: fora da faixa do critério"),
        ("sinalizado", "Sinalizado: possível discrepante"),
        ("desconsiderado", "Desconsiderado pela servidora"),
    ],
)
def test_price_situation_is_written_with_the_wording_of_the_screen(situation, wording):
    row = quotation_map_pdf._price_row(_price_entry(situation))

    assert row["situation"] == wording


def test_method_and_its_source_are_written_in_portuguese_labels(issuer, monkeypatch):
    contexts = _capture_context(monkeypatch)

    _issue_real(closed_procurement(), issuer)

    context = contexts[-1]
    (method,) = context["methods"]
    assert method["label"] == "Método estatístico aplicado"
    assert method["name"] == "média aritmética dos preços obtidos"
    assert context["items"][0]["method"] == "Média"
    assert context["items"][0]["method_source"] == "método da pesquisa"


def test_timezone_is_stated_once_in_the_header_and_not_after_each_date(issuer, monkeypatch):
    captured = _capture_html(monkeypatch)

    _issue_real(closed_procurement(), issuer)

    html = captured[-1]
    assert html.count("Datas e horas na hora legal do Pará, UTC−3") == 1
    assert "(hora legal do Pará" not in html
    assert re.search(r"\d{2}/\d{2}/\d{4}, às \d{2}h\d{2}", html)


def test_price_table_has_eight_groups_in_reading_order_and_keeps_identifiers_whole(
    issuer, monkeypatch
):
    captured = _capture_html(monkeypatch)

    _issue_real(closed_procurement(), issuer)

    html = captured[-1]
    table = html.split('<table class="prices">', 1)[1].split("</thead>", 1)[0]
    assert re.findall(r"<th[^>]*>(.*?)</th>", table) == [
        "Preços do cálculo do item 1",
        "Contratação",
        "Fornecedor",
        "Registro no PNCP",
        "Descrição de origem",
        "Unidade e quantidade",
        "Preço",
        "Data do resultado",
        "Situação",
    ]
    assert re.search(r'<span class="nowrap">\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}</span>', html)
    assert re.search(r'<span class="nowrap">\d{14}-\d-\d{6}/\d{4}</span>', html)
    assert "Consultado em " in html


def _price_rows_html(issuer, monkeypatch, **supplier) -> str:
    captured = _capture_html(monkeypatch)
    _issue_real(closed_procurement(supplier=supplier), issuer)
    return captured[-1].split('<table class="prices">', 1)[1].split("</table>", 1)[0]


def test_the_winning_company_is_printed_with_its_cnpj(issuer, monkeypatch):
    rows = _price_rows_html(
        issuer,
        monkeypatch,
        niFornecedor="11222333000181",
        tipoPessoa="PJ",
        nomeRazaoSocialFornecedor="DEMO-Papelaria Fictícia Ltda",
    )

    assert rows.count("DEMO-Papelaria Fictícia Ltda") == 3
    assert rows.count('CNPJ <span class="nowrap">11.222.333/0001-81</span>') == 3


def test_a_natural_person_is_only_pointed_to_the_registry(issuer, monkeypatch):
    rows = _price_rows_html(
        issuer,
        monkeypatch,
        niFornecedor="12345678901",
        tipoPessoa="PF",
        nomeRazaoSocialFornecedor="DEMO-Fulano de Tal",
    )

    assert rows.count("Pessoa física, identificada no registro do PNCP") == 3
    assert "Fulano" not in rows
    assert "12345678901" not in rows
    assert "123.456.789-01" not in rows


def test_a_cnpj_with_letters_is_printed_with_its_marks():
    assert quotation_map_pdf._cnpj("12ABC34501DE35") == "12.ABC.345/01DE-35"


def test_a_high_price_stays_inside_its_column(issuer, monkeypatch):
    captured = _capture_html(monkeypatch)
    _issue_real(closed_procurement(prices=("850000.00", "851234.56", "1250000.00")), issuer)
    document = HTML(
        string=captured[-1], url_fetcher=BundledFontFetcher(quotation_map_pdf.FONT_DIR)
    ).render()

    checked = 0
    stack = [(page._page_box, None) for page in document.pages]
    while stack:
        box, cell = stack.pop()
        if type(box).__name__ == "TableCellBox":
            cell = box
        text = getattr(box, "text", None)
        if (
            cell is not None
            and isinstance(text, str)
            and text in ("R$ 850.000,00", "R$ 1.250.000,00")
        ):
            assert box.position_x + box.width <= cell.position_x + cell.border_width(), text
            checked += 1
        stack.extend((child, cell) for child in getattr(box, "children", ()))
    assert checked >= 2


def test_a_price_without_supplier_says_so(issuer, monkeypatch):
    rows = _price_rows_html(issuer, monkeypatch, niFornecedor=None, nomeRazaoSocialFornecedor=None)

    assert rows.count("não informado no registro") == 3


def test_numeric_headers_are_right_aligned_like_their_values(issuer, monkeypatch):
    captured = _capture_html(monkeypatch)

    _issue_real(closed_procurement(), issuer)

    html = captured[-1]
    assert re.search(r"th\.num\s*,\s*td\.num\s*\{[^}]*text-align:\s*right", html)
    assert '<th class="num">Preço</th>' in html


def test_items_start_under_a_section_title_after_the_summary(issuer, monkeypatch):
    captured = _capture_html(monkeypatch)

    _issue_real(closed_procurement(), issuer)

    html = captured[-1]
    title = html.index("<h2>3. Itens</h2>")
    assert html.index("<h2>2. Quadro-resumo</h2>") < title < html.index("<h2>3.1 Item 1")
    # Inside the first item, so that the title never stays alone in a page.
    assert html.index('<div class="item whole">') < title


def test_price_counts_say_what_entered_the_calculation(issuer, monkeypatch):
    captured = _capture_html(monkeypatch)

    _issue_real(closed_procurement(prices=("27.80", "27.90", "28.00", "27.85", "900.00")), issuer)

    html = captured[-1]
    assert "5 na triagem; 4 no cálculo" in html
    assert "após a desconsideração" not in html


def test_source_text_starts_with_a_capital_letter(issuer, monkeypatch):
    captured = _capture_html(monkeypatch)

    _issue_real(closed_procurement(), issuer)

    assert "<dd>Contratações públicas similares" in captured[-1]


DISREGARD_TEXT = "Preço de outra região, sem frete comparável."


def test_disregarded_price_has_its_justification_in_a_row_kept_with_the_price(issuer, monkeypatch):
    captured = _capture_html(monkeypatch)

    _issue_real(
        closed_procurement(
            prices=("27.80", "27.90", "28.00", "28.10", "900.00"),
            disregards={5: DISREGARD_TEXT},
        ),
        issuer,
    )

    html = captured[-1]
    group = next(
        chunk
        for chunk in html.split('<tbody class="price">')
        if "Desconsiderado pela servidora" in chunk
    ).split("</tbody>", 1)[0]
    justification = (
        '<tr class="disregard"><td colspan="8">'
        f"Justificativa da desconsideração: {DISREGARD_TEXT}</td></tr>"
    )
    assert justification in group
    assert group.index("Desconsiderado pela servidora") < group.index(
        "Justificativa da desconsideração"
    )
    assert html.count('<tr class="disregard">') == 1
    assert re.search(r"tbody\.price\s*\{[^}]*break-inside:\s*avoid", html)


def _page_texts(html: str) -> list[str]:
    """Text of each page as WeasyPrint lays it out from the same HTML the PDF is written from."""
    document = HTML(
        string=html,
        url_fetcher=BundledFontFetcher(quotation_map_pdf.FONT_DIR),
    ).render()
    texts = []
    for page in document.pages:
        words: list[str] = []
        stack = [page._page_box]
        while stack:
            box = stack.pop()
            text = getattr(box, "text", None)
            if text:
                words.append(text.decode() if isinstance(text, bytes) else text)
            stack.extend(getattr(box, "children", ()))
        texts.append(" ".join(words))
    return texts


def test_price_and_its_justification_stay_on_the_same_page_when_the_table_breaks(
    issuer, monkeypatch
):
    captured = _capture_html(monkeypatch)
    prices = [f"{20 + index * 0.13 + (index % 5) * 0.01:.2f}" for index in range(60)]
    disregards = {
        number: (f"Justificativa longa número {number} para verificar a quebra. ")
        * (1 + (number * 3) % 6)
        for number in range(1, 61)
        if number % 2 == 1
    }
    _issue_real(closed_procurement(prices=prices, disregards=disregards), issuer)

    pages = _page_texts(captured[-1])
    assert len(pages) > 3
    for number in disregards:
        price = f"R$ {prices[number - 1]}".replace(".", ",")
        justification_pages = [i for i, text in enumerate(pages) if f"número {number} para" in text]
        price_pages = [i for i, text in enumerate(pages) if price in text]
        assert justification_pages == price_pages, (number, price, justification_pages, price_pages)


def test_a_price_table_never_starts_at_the_foot_of_a_page_without_a_price(issuer, monkeypatch):
    """A title and a header alone at the foot of the page would point to an empty table."""
    captured = _capture_html(monkeypatch)
    _issue_real(closed_procurement(), issuer)
    opening = '<div class="item whole">'
    body, _, ending = captured[-1].partition(opening)[2].partition('<div class="memory">\n<h2>')
    one_item, before, after = opening + body, captured[-1].partition(opening)[0], ending

    for spacing in range(0, 170, 10):
        spacer = f'<div style="height: {spacing}mm"></div>'
        rest = '<div class="memory">\n<h2>' + after
        pages = _page_texts(before + one_item + spacer + one_item + rest)
        for page in pages:
            # The texts of a page come in reverse order, so the last table of the page comes first.
            below, title, _above = page.partition("Preços do cálculo")
            assert not title or "Número de controle" in below, f"empty table with {spacing} mm"
            # Each price opens with the buyer and closes with the date of the lookup.
            assert page.count("Prefeitura Fictícia A") == page.count("Consultado em"), (
                f"price cut in two with {spacing} mm"
            )


def test_mean_median_and_minimum_are_rounded_to_the_item_places_with_one_note(issuer, monkeypatch):
    contexts = _capture_context(monkeypatch)
    captured = _capture_html(monkeypatch)

    _issue_real(closed_procurement(prices=("10.00", "10.00", "11.00")), issuer)

    item = contexts[-1]["items"][0]
    assert item["mean"] == "R$ 10,33"
    assert item["median"] == "R$ 10,00"
    assert item["min_value"] == "R$ 10,00"
    note = "O valor unitário estimado é arredondado ao centavo mais próximo"
    assert captured[-1].count(note) == 1


def test_item_with_four_decimal_prices_shows_its_figures_with_four_decimals(issuer, monkeypatch):
    contexts = _capture_context(monkeypatch)

    _issue_real(closed_procurement(prices=("27.8512", "27.9034", "28.0107")), issuer)

    item = contexts[-1]["items"][0]
    assert item["mean"] == "R$ 27,9218"
    assert item["median"] == "R$ 27,9034"
    assert item["min_value"] == "R$ 27,8512"
    assert re.fullmatch(r"R\$ \d+,\d{4}", item["band_lower"]), item["band_lower"]
    assert re.fullmatch(r"R\$ \d+,\d{4}", item["band_upper"]), item["band_upper"]
    assert item["estimated_unit_value"] == "R$ 27,92"


def test_the_last_section_says_how_to_check_each_part_of_the_document(
    issuer, monkeypatch, settings
):
    """In the register of the process: a table like the first one, and not advice to the reader."""
    settings.QUOTATION_MAP_SIGNING_ENABLED = True
    captured = _capture_html(monkeypatch)

    _issue_real(closed_procurement(), issuer)

    section = captured[-1].split("<h2>4. Verificação de autenticidade</h2>", 1)[1]
    parts = re.findall(r"<dt>([^<]+)</dt>", section)
    assert parts == [
        "Assinatura digital",
        "Procedência dos preços",
        "Dados da pesquisa",
        "Carimbo de tempo",
    ]
    # The system issues the file without a signature, so the text cannot say that there is one.
    assert "Quando assinado com certificado digital ICP-Brasil" in section
    assert 'href="https://validar.iti.gov.br"' in section


def test_the_document_names_the_system_that_issued_it(issuer, monkeypatch, settings):
    settings.SYSTEM_NAME = "Nome Fictício"
    captured = _capture_html(monkeypatch)

    record = _issue_real(closed_procurement(), issuer)

    digest = record.canonical_sha256[:12]
    assert f"Emitido pelo sistema Nome Fictício. Versão 1. SHA-256 {digest}" in captured[-1]


def test_the_first_page_has_the_brand_beside_the_title(issuer, monkeypatch, settings):
    captured = _capture_html(monkeypatch)

    _issue_real(closed_procurement(), issuer)

    before_the_process = captured[-1].split("<strong>Processo:</strong>", 1)[0]
    assert f'aria-label="{settings.SYSTEM_NAME}"' in before_the_process
    assert captured[-1].count("<svg") == 1


def test_an_item_without_a_criterion_band_says_that_it_does_not_apply(issuer, monkeypatch):
    captured = _capture_html(monkeypatch)
    procurement = closed_procurement(prices=("27.8000", "28.0000"))
    ItemEstimation.record_sample_justification(
        procurement.requested_items.get(), sample_justification="Só duas contratações similares."
    )

    _issue_real(procurement, issuer)

    assert "<dt>Faixa do critério</dt><dd>não se aplica</dd>" in captured[-1]
    assert "não informada a não informada" not in captured[-1]


def test_pdf_tells_how_to_verify_the_stamp_with_the_name_it_is_downloaded_under(
    issuer, monkeypatch
):
    captured = _capture_html(monkeypatch)
    proc = closed_procurement()

    _issue_real(proc, issuer)

    html = captured[-1]
    assert (
        f"<code>ots verify -f dados-da-pesquisa.json mapa-de-cotacao-{proc.id}-v1.json.ots</code>"
        in html
    )
    assert f"<dd>Arquivo mapa-de-cotacao-{proc.id}-v1.json.ots, disponível no sistema." in html


def test_concurrent_renders_do_not_overlap_and_leave_the_weasyprint_logger_as_it_was(
    issuer, monkeypatch
):
    documents = []
    issuance.issue_quotation_map(
        closed_procurement().id,
        user=issuer,
        research_responsible=RESPONSIBLE,
        render_pdf=lambda document: documents.append(document) or b"%PDF-spy",
    )
    entered: queue.Queue[str] = queue.Queue()
    release = threading.Event()

    class GatedHTML:
        def __init__(self, string, url_fetcher):
            self.url_fetcher = url_fetcher

        def write_pdf(self, attachments=None, pdf_variant=None):
            entered.put(threading.current_thread().name)
            release.wait(timeout=10)
            return b"%PDF-gated"

    monkeypatch.setattr(weasyprint, "HTML", GatedHTML)
    logger = logging.getLogger("weasyprint")
    before = (logger.level, logger.propagate, list(logger.handlers))

    first = threading.Thread(
        target=render_quotation_map_pdf, args=(documents[0],), name="first", daemon=True
    )
    second = threading.Thread(
        target=render_quotation_map_pdf, args=(documents[0],), name="second", daemon=True
    )
    first.start()
    assert entered.get(timeout=10) == "first"
    second.start()
    try:
        # A second render must wait for the first one: it cannot be inside write_pdf too.
        with pytest.raises(queue.Empty):
            entered.get(timeout=0.5)
    finally:
        release.set()
    assert entered.get(timeout=10) == "second"
    first.join(timeout=10)
    second.join(timeout=10)

    assert (logger.level, logger.propagate, list(logger.handlers)) == before


def test_fetcher_refuses_a_font_file_outside_the_bundled_directory(tmp_path):
    outside = tmp_path / "fonte-de-fora.woff2"
    outside.write_bytes(b"not a real font")
    fetcher = BundledFontFetcher(quotation_map_pdf.FONT_DIR)

    with pytest.raises(ExternalResourceRefused):
        fetcher(outside.as_uri())


def test_summary_unit_value_is_the_estimate_of_the_chosen_method_not_the_mean(issuer, monkeypatch):
    contexts = _capture_context(monkeypatch)

    _issue_real(
        closed_procurement(
            prices=("10.00", "20.00", "60.00"),
            estimation_method=EstimationMethod.MEDIAN.value,
        ),
        issuer,
    )

    context = contexts[-1]
    assert context["summary"][0]["unit_value"] == "R$ 20,00"
    assert context["items"][0]["estimated_unit_value"] == "R$ 20,00"
    assert context["items"][0]["mean"] == "R$ 30,00"


def test_pdf_band_is_the_displayed_band_on_the_item_grid_not_the_exact_one(issuer, monkeypatch):
    contexts = _capture_context(monkeypatch)

    # Exact band 0,01224 to 0,019125: displayed inward on four places it is 0,0123 to 0,0191.
    _issue_real(closed_procurement(prices=("0.0153", "0.0153", "0.0153")), issuer)

    item = contexts[-1]["items"][0]
    assert item["band_lower"] == "R$ 0,0123"
    assert item["band_upper"] == "R$ 0,0191"


def test_money_at_and_rounding_note_follow_estimate_rounding_rule(issuer, monkeypatch):
    from pricing import money

    contexts = _capture_context(monkeypatch)
    captured = _capture_html(monkeypatch)
    monkeypatch.setattr(money, "ESTIMATE_ROUNDING", ROUND_DOWN)

    proc = closed_procurement(prices=("10.00", "10.01"))
    ItemEstimation.record_sample_justification(
        item=RequestedItem.objects.filter(procurement=proc).first(),
        sample_justification="Dois preços válidos.",
    )
    _issue_real(proc, issuer)

    context = contexts[-1]
    item = context["items"][0]
    html = captured[-1]
    assert item["estimated_unit_value"] == "R$ 10,00"
    assert item["mean"] == "R$ 10,00"
    assert item["median"] == "R$ 10,00"
    assert "R$ 10,01" not in item["mean"]
    assert "truncado no centavo" in context["rounding_note"]
    assert "truncado no centavo" in html
    assert "arredondado" not in html
    assert "arredondado para cima" in quotation_map_pdf.rounding_note_for_rule(ROUND_UP)
    assert "centavo mais próximo" in quotation_map_pdf.rounding_note_for_rule(ROUND_HALF_UP)
