"""The spreadsheet of the court of accounts (RF41), written from an issued quotation map."""

import io
import zipfile
from decimal import Decimal

import pytest
from django.urls import reverse
from quotation_map_factories import closed_procurement

from ingestion.unit_manifest import UNIT_MANIFEST
from pricing import issuance
from pricing.court_spreadsheet import (
    COURT_HEADER,
    COURT_UNITS,
    render_court_spreadsheet,
    units_outside_the_court_list,
)
from pricing.models import IssuedQuotationMap
from procurement.item_spreadsheet import _Workbook, read_item_spreadsheet


def _item(number=1, **changes) -> dict:
    return {
        "numero": number,
        "nome": "Papel A4",
        "descricao_completa": "Papel A4 branco, 75 g/m²",
        "quantidade": "1200",
        "unidade": "RESMA",
        "codigo_unidade": "CAT:RES",
        "valor_unitario_estimado": "32.25",
        **changes,
    }


def _cells(content: bytes) -> list[list[str]]:
    (sheet,) = _Workbook(content).sheets()
    return [cells for _line, cells in sheet.rows]


def test_the_columns_and_the_values_are_the_ones_the_court_imports():
    rows = _cells(render_court_spreadsheet({"itens": [_item(), _item(2, quantidade="0.5")]}))

    assert rows[0] == list(COURT_HEADER)
    assert rows[1][:6] == ["1", "Papel A4 branco, 75 g/m²", "1200", "RESMA", "32,25", "1"]
    assert rows[2][:3] == ["2", "Papel A4 branco, 75 g/m²", "0,5"]
    # The code of the expense is a decision of the person: the column is there, and empty.
    assert len(rows[1]) == 6


@pytest.mark.parametrize(
    ("name", "description", "expected"),
    [
        ("Papel A4", "Papel A4 branco", "Papel A4 branco"),
        ("Papel A4", "branco, 75 g/m²", "Papel A4: branco, 75 g/m²"),
        ("", "Papel branco", "Papel branco"),
        ("Papel", "PAPEL branco", "PAPEL branco"),
    ],
)
def test_the_name_goes_before_a_description_that_does_not_have_it(name, description, expected):
    item = _item(nome=name, descricao_completa=description)

    assert _cells(render_court_spreadsheet({"itens": [item]}))[1][1] == expected


def test_numbers_are_numbers_with_four_decimals_and_texts_are_never_formulas():
    content = render_court_spreadsheet({"itens": [_item(descricao_completa="=1+1 <b>&", nome="")]})
    archive = zipfile.ZipFile(io.BytesIO(content))
    sheet = archive.read("xl/worksheets/sheet1.xml").decode()

    assert "<v>1200</v>" in sheet
    assert "<v>32.25</v>" in sheet
    assert 'formatCode="0.0000"' in archive.read("xl/styles.xml").decode()
    assert "<f>" not in sheet
    assert "=1+1 &lt;b&gt;&amp;" in archive.read("xl/sharedStrings.xml").decode()


def test_characters_that_break_the_file_are_left_out():
    """Texts pasted from other programs carry control characters, which XML does not allow."""
    text = "Papel\x00 A4\x0b com\x1f marca\ufffe d\u2019\u00e1gua \U0001f4c4\r\nsegunda linha\ttab"
    content = render_court_spreadsheet({"itens": [_item(nome="", descricao_completa=text)]})

    assert _cells(content)[1][1] == (
        "Papel A4 com marca d\u2019\u00e1gua \U0001f4c4 segunda linha tab"
    )


def test_a_forbidden_character_between_words_does_not_join_them():
    content = render_court_spreadsheet(
        {"itens": [_item(nome="", descricao_completa="a\u00e7\u00facar\x02\x0bcristal")]}
    )

    assert _cells(content)[1][1] == "a\u00e7\u00facar cristal"


def test_a_text_that_looks_like_an_escape_of_excel_stays_as_it_was_written():
    """Excel reads "_x0041_" as the letter A unless the first underscore is escaped."""
    content = render_court_spreadsheet(
        {"itens": [_item(nome="", descricao_completa="Cabo_x0041_ preto_x2_")]}
    )

    texts = zipfile.ZipFile(io.BytesIO(content)).read("/".join(("xl", "sharedStrings.xml")))
    assert "Cabo_x005F_x0041_ preto_x2_</t>" in texts.decode()


def test_a_description_longer_than_a_cell_is_cut_at_the_limit_of_excel():
    content = render_court_spreadsheet({"itens": [_item(nome="", descricao_completa="x" * 40000)]})

    assert len(_cells(content)[1][1]) == 32767


def test_the_file_has_every_part_that_excel_asks_for():
    names = zipfile.ZipFile(io.BytesIO(render_court_spreadsheet({"itens": [_item()]}))).namelist()

    assert {
        "[Content_Types].xml",
        "_rels/.rels",
        "xl/workbook.xml",
        "xl/_rels/workbook.xml.rels",
        "xl/styles.xml",
        "xl/sharedStrings.xml",
        "xl/worksheets/sheet1.xml",
    } == set(names)


def test_the_units_of_the_court_are_known_and_the_others_are_named():
    assert len(COURT_UNITS) == 78
    assert set(COURT_UNITS) <= set(UNIT_MANIFEST)
    items = [
        _item(),
        _item(2, codigo_unidade="CAT:CTE", unidade="CARTELA"),
        _item(3, codigo_unidade="CAT:CTE", unidade="CARTELA"),
    ]

    assert units_outside_the_court_list({"itens": items}) == [("CARTELA", [2, 3])]
    # The unit of the person stays: only they know what to put in its place.
    assert _cells(render_court_spreadsheet({"itens": items}))[2][3] == "CARTELA"


def _issue(procurement, django_user_model):
    issuance.issue_quotation_map(
        procurement.id,
        user=django_user_model.objects.create(username="emissor"),
        research_responsible="Responsável Fictício",
        render_pdf=lambda document: b"%PDF-1.7",
    )
    return procurement


@pytest.fixture
def issued(client, django_user_model):
    return _issue(closed_procurement(), django_user_model)


@pytest.mark.django_db
def test_the_spreadsheet_comes_from_the_issued_map_and_not_from_what_changed_later(client, issued):
    issued.requested_items.update(quantity=Decimal("999"))
    url = reverse("pricing:quotation_map_download", args=[issued.id, 1, "tribunal"])

    page = client.get(reverse("procurement:detail", args=[issued.id])).content.decode()
    response = client.get(url)

    assert f'<a href="{url}">Baixar planilha do tribunal</a>' in page
    assert response["Content-Disposition"] == (
        f'attachment; filename="mapa-de-cotacao-{issued.id}-v1-tribunal.xlsx"'
    )
    read = read_item_spreadsheet("tribunal.xlsx", response.content)
    assert [(row.quantity, row.unit) for row in read.rows] == [("10", "CAT:UN")]
    assert _cells(response.content)[1][4] == "27,9"


@pytest.mark.django_db
def test_the_name_of_the_file_says_when_the_process_is_a_demonstration(client, django_user_model):
    procurement = _issue(closed_procurement(demonstration=True), django_user_model)

    response = client.get(
        reverse("pricing:quotation_map_download", args=[procurement.id, 1, "tribunal"])
    )

    assert response["Content-Disposition"] == (
        f'attachment; filename="mapa-de-cotacao-{procurement.id}-v1-tribunal-demonstracao.xlsx"'
    )


@pytest.mark.django_db
def test_the_page_names_the_units_the_court_does_not_have(client, issued):
    page = client.get(reverse("procurement:detail", args=[issued.id])).content.decode()
    assert "lista de unidades do tribunal" not in page

    record = IssuedQuotationMap.objects.get(procurement=issued)
    text = record.canonical_text.replace("CAT:UN", "CAT:CTE").replace(
        '"unidade":"UNIDADE"', '"unidade":"CARTELA"'
    )
    IssuedQuotationMap.objects.create(
        procurement=issued,
        version=2,
        issued_at=record.issued_at,
        issued_by=record.issued_by,
        research_responsible=record.research_responsible,
        canonical_form_name=record.canonical_form_name,
        canonical_form_version=record.canonical_form_version,
        canonical_text=text,
        canonical_sha256=record.canonical_sha256,
        calculation_fingerprint=record.calculation_fingerprint,
        pdf_bytes=b"%PDF-1.7",
        pdf_sha256=record.pdf_sha256,
    )

    page = client.get(reverse("procurement:detail", args=[issued.id])).content.decode()
    assert "Fora da lista de unidades do tribunal: CARTELA (item 1)" in page
