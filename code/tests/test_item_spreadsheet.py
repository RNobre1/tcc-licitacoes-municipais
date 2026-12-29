"""Reading a spreadsheet of requested items (RF15): files, headers, numbers and units."""

import io
import zipfile

import pytest
from spreadsheet_files import COURT_HEADER, PRICE_DATABASE_HEADER, xlsx

from procurement.item_spreadsheet import (
    MAX_ROWS,
    SpreadsheetRefused,
    SpreadsheetRow,
    read_item_spreadsheet,
)

PAPER = ("", "", "Papel A4", "Papel A4 branco", "Papel A4 branco, 75 g/m²", 30000, "Pacotes")
PEN = ("", "", "Caneta", "Caneta azul", "Caneta azul, ponta média", 1.5, "Cx")


@pytest.mark.parametrize("shared_strings", [True, False])
def test_the_spreadsheet_of_the_price_database_is_read_whole(shared_strings):
    content = xlsx([PRICE_DATABASE_HEADER, PAPER, PEN], shared_strings=shared_strings)

    assert read_item_spreadsheet("itens.xlsx", content) == [
        SpreadsheetRow(2, "Papel A4", "Papel A4 branco, 75 g/m²", "30000", "CAT:PCT", "Pacotes"),
        SpreadsheetRow(3, "Caneta", "Caneta azul, ponta média", "1,5", "CAT:CX", "Cx"),
    ]


def test_the_spreadsheet_of_the_court_of_accounts_is_read_from_csv():
    text = ";".join(COURT_HEADER) + "\r\n1;ALFINETE: caixa com 100;470,0000;CAIXA;11,70;1;339\r\n"

    for encoding in ("utf-8", "utf-8-sig", "cp1252"):
        assert read_item_spreadsheet("itens.csv", text.encode(encoding)) == [
            SpreadsheetRow(2, "", "ALFINETE: caixa com 100", "470,0000", "CAT:CX", "CAIXA")
        ]


@pytest.mark.parametrize("separator", [";", ",", "\t"])
def test_a_csv_may_use_any_usual_separator(separator):
    lines = [("Descrição", "Qtde", "Und"), ('"Papel, branco"', "1.500", "RESMA")]
    content = "\n".join(separator.join(line) for line in lines).encode()

    assert read_item_spreadsheet("x.CSV", content) == [
        SpreadsheetRow(2, "", "Papel, branco", "1.500", "CAT:RES", "RESMA")
    ]


def test_the_separator_is_the_one_that_shows_the_columns():
    """Descriptions are full of commas, more than the semicolons between the columns."""
    content = "Lista, em ordem, por secretaria\nDescrição;Quantidade;Unidade\nA, b, c, d;1;UN\n"

    read = read_item_spreadsheet("a.csv", content.encode())

    assert read == [SpreadsheetRow(3, "", "A, b, c, d", "1", "CAT:UN", "UN")]


def test_a_title_above_the_header_and_blank_lines_are_skipped():
    rows = [("Secretaria de Educação",), (), PRICE_DATABASE_HEADER, PAPER, (), ("", "3"), PEN]

    assert [row.line for row in read_item_spreadsheet("a.xlsx", xlsx(rows))] == [4, 7]


def test_the_first_sheet_with_the_columns_is_used():
    content = xlsx([("Instruções",), ("Preencha a outra aba",)], [PRICE_DATABASE_HEADER, PAPER])

    assert len(read_item_spreadsheet("a.xlsx", content)) == 1


def test_a_description_that_is_missing_falls_back_to_the_shorter_one_and_then_to_the_name():
    rows = [
        PRICE_DATABASE_HEADER,
        ("", "", "Papel", "Papel A4", "", 1, "UN"),
        ("", "", "Papel", "", "", 1, "UN"),
        ("", "", "", "Papel A4", "", 1, "UN"),
    ]

    read = read_item_spreadsheet("a.xlsx", xlsx(rows))

    assert [(row.name, row.description) for row in read] == [
        ("Papel", "Papel A4"),
        ("Papel", "Papel"),
        ("", "Papel A4"),
    ]


def test_a_short_description_is_the_name_when_there_is_no_name_column():
    rows = [("Descrição resumida", "Descrição", "Quant.", "Unid."), ("Papel", "Papel A4", 2, "UN")]

    assert read_item_spreadsheet("a.xlsx", xlsx(rows))[0].name == "Papel"


def test_a_column_called_item_is_a_number_and_not_a_name():
    rows = [("Item", "Descrição", "Und.", "Qtd."), (1, "Papel A4", "UN", 2)]

    assert read_item_spreadsheet("a.xlsx", xlsx(rows))[0].name == ""


@pytest.mark.parametrize(
    ("number", "text"),
    [
        (30000, "30000"),
        (30000.0, "30000"),
        (6600.5, "6600,5"),
        (0.1 + 0.2, "0,3"),
        ("1.5E3", "1.5E3"),
        ("6.600", "6.600"),
        ("12,5", "12,5"),
    ],
)
def test_a_number_becomes_brazilian_text_and_a_text_is_left_for_the_form(number, text):
    """A numeric cell has no thousands dot to misread; 6.600 typed as text means 6600."""
    rows = [("Descrição", "Quantidade", "Unidade"), ("Papel", number, "UN")]

    assert read_item_spreadsheet("a.xlsx", xlsx(rows))[0].quantity == text


def test_a_number_in_scientific_notation_is_read():
    content = xlsx([("Descrição", "Quantidade", "Unidade"), ("Papel", 1500, "UN")])
    source, target = zipfile.ZipFile(io.BytesIO(content)), io.BytesIO()
    with zipfile.ZipFile(target, "w") as copy:
        for name in source.namelist():
            copy.writestr(name, source.read(name).replace(b"<v>1500</v>", b"<v>1.5E3</v>"))

    assert read_item_spreadsheet("a.xlsx", target.getvalue())[0].quantity == "1500"


def test_an_unknown_unit_is_kept_for_the_person_to_choose():
    rows = [("Descrição", "Quantidade", "Unidade"), ("Papel", 1, "Fardinho"), ("Lápis", 1, "")]

    read = read_item_spreadsheet("a.xlsx", xlsx(rows))

    assert [(row.unit, row.unit_text) for row in read] == [("", "Fardinho"), ("", "")]


@pytest.mark.parametrize(
    ("name", "content", "reason"),
    [
        ("itens.xls", b"\xd0\xcf\x11\xe0", "Salve a planilha como"),
        ("itens.pdf", b"%PDF-1.7", "Salve a planilha como"),
        ("itens.xlsx", b"not a zip", "não consegui abrir"),
        ("itens.xlsx", b"", "não consegui abrir"),
        ("itens.csv", b"", "nenhuma linha"),
        ("itens.csv", "Nome;Preço\nPapel;10\n".encode(), "descrição, quantidade e unidade"),
        ("itens.csv", "Descrição;Quantidade;Unidade\n".encode(), "nenhum item"),
    ],
)
def test_a_file_that_cannot_be_read_says_why(name, content, reason):
    with pytest.raises(SpreadsheetRefused, match=reason):
        read_item_spreadsheet(name, content)


def test_a_zip_that_is_not_a_spreadsheet_is_refused():
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("word/document.xml", "<w/>")

    with pytest.raises(SpreadsheetRefused, match="não consegui abrir"):
        read_item_spreadsheet("itens.xlsx", buffer.getvalue())


def test_a_file_that_grows_too_much_when_opened_is_refused():
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("xl/workbook.xml", b" " * (60 * 1024 * 1024))

    with pytest.raises(SpreadsheetRefused, match="grande demais"):
        read_item_spreadsheet("itens.xlsx", buffer.getvalue())


def test_too_many_items_are_refused_instead_of_cut():
    lines = ["Descrição;Quantidade;Unidade", *["Papel;1;UN"] * (MAX_ROWS + 1)]

    with pytest.raises(SpreadsheetRefused, match=str(MAX_ROWS)):
        read_item_spreadsheet("itens.csv", "\n".join(lines).encode())
