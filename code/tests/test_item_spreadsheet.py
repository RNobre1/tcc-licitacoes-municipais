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


def _rows(name: str, content: bytes) -> list[SpreadsheetRow]:
    return read_item_spreadsheet(name, content).rows


PAPER = ("", "", "Papel A4", "Papel A4 branco", "Papel A4 branco, 75 g/m²", 30000, "Pacotes")
PEN = ("", "", "Caneta", "Caneta azul", "Caneta azul, ponta média", 1.5, "Cx")


@pytest.mark.parametrize("shared_strings", [True, False])
def test_the_spreadsheet_of_the_price_database_is_read_whole(shared_strings):
    content = xlsx([PRICE_DATABASE_HEADER, PAPER, PEN], shared_strings=shared_strings)

    assert _rows("itens.xlsx", content) == [
        SpreadsheetRow(2, "Papel A4", "Papel A4 branco, 75 g/m²", "30000", "CAT:PCT", "Pacotes"),
        SpreadsheetRow(3, "Caneta", "Caneta azul, ponta média", "1,5", "CAT:CX", "Cx"),
    ]


def test_the_spreadsheet_of_the_court_of_accounts_is_read_from_csv():
    text = ";".join(COURT_HEADER) + "\r\n1;ALFINETE: caixa com 100;470,0000;CAIXA;11,70;1;339\r\n"

    for encoding in ("utf-8", "utf-8-sig", "cp1252"):
        assert _rows("itens.csv", text.encode(encoding)) == [
            SpreadsheetRow(2, "", "ALFINETE: caixa com 100", "470,0000", "CAT:CX", "CAIXA")
        ]


@pytest.mark.parametrize("separator", [";", ",", "\t"])
def test_a_csv_may_use_any_usual_separator(separator):
    lines = [("Descrição", "Qtde", "Und"), ('"Papel, branco"', "1.500", "RESMA")]
    content = "\n".join(separator.join(line) for line in lines).encode()

    assert _rows("x.CSV", content) == [
        SpreadsheetRow(2, "", "Papel, branco", "1.500", "CAT:RES", "RESMA")
    ]


def test_the_separator_is_the_one_that_shows_the_columns():
    """Descriptions are full of commas, more than the semicolons between the columns."""
    content = "Lista, em ordem, por secretaria\nDescrição;Quantidade;Unidade\nA, b, c, d;1;UN\n"

    read = _rows("a.csv", content.encode())

    assert read == [SpreadsheetRow(3, "", "A, b, c, d", "1", "CAT:UN", "UN")]


def test_a_title_above_the_header_and_blank_lines_are_skipped():
    rows = [("Secretaria de Educação",), (), PRICE_DATABASE_HEADER, PAPER, (), ("", "3"), PEN]

    assert [row.line for row in _rows("a.xlsx", xlsx(rows))] == [4, 7]


def test_the_first_sheet_with_the_columns_is_used():
    content = xlsx([("Instruções",), ("Preencha a outra aba",)], [PRICE_DATABASE_HEADER, PAPER])

    assert len(_rows("a.xlsx", content)) == 1


def test_a_hidden_sheet_is_not_read():
    draft = [PRICE_DATABASE_HEADER, ("", "", "Rascunho", "", "Rascunho", 999, "UN")]

    read = read_item_spreadsheet(
        "a.xlsx", xlsx(draft, [PRICE_DATABASE_HEADER, PAPER], hidden=(1,), names=("Velho", "Novo"))
    )

    assert [row.name for row in read.rows] == ["Papel A4"]
    assert read.sheet == "Novo"


def test_items_in_more_than_one_sheet_are_refused_by_name():
    content = xlsx(
        [PRICE_DATABASE_HEADER, PAPER], [PRICE_DATABASE_HEADER, PEN], names=("Lote 1", "Lote 2")
    )

    with pytest.raises(SpreadsheetRefused, match="“Lote 1”, “Lote 2”"):
        read_item_spreadsheet("a.xlsx", content)


def test_an_empty_model_before_the_items_is_skipped():
    content = xlsx([PRICE_DATABASE_HEADER], [PRICE_DATABASE_HEADER, PAPER])

    assert [row.name for row in _rows("a.xlsx", content)] == ["Papel A4"]


def test_hidden_rows_are_read_and_counted():
    """A filter left on would take items away in silence; the page says they were hidden."""
    read = read_item_spreadsheet(
        "a.xlsx", xlsx([PRICE_DATABASE_HEADER, PAPER, PEN, (), PAPER], hidden_rows=(3, 4))
    )

    assert len(read.rows) == 3
    assert read.hidden_rows == 1


def test_a_hidden_column_is_never_read_in_silence():
    """A hidden total would win over the quantity that the person sees."""
    rows = [("Descrição", "Und", "Quantidade", "Quantidade total"), ("Papel", "UN", 10, 99)]

    with pytest.raises(SpreadsheetRefused, match="“Quantidade total” está oculta"):
        read_item_spreadsheet("a.xlsx", xlsx(rows, hidden_columns=(4,)))
    rows[0] = ("Descrição", "Und", "Quantidade", "Observação")
    assert _rows("a.xlsx", xlsx(rows, hidden_columns=(4,)))[0].quantity == "10"


def test_a_true_or_false_cell_is_not_a_number():
    good = xlsx([("Descrição", "Quantidade", "Unidade"), ("Papel", 1, "UN")])
    source = zipfile.ZipFile(io.BytesIO(good)).read("xl/worksheets/sheet1.xml")
    content = _with_part(
        good, "xl/worksheets/sheet1.xml", source.replace(b'<c r="B2">', b'<c r="B2" t="b">')
    )

    assert _rows("a.xlsx", content)[0].quantity == "VERDADEIRO"


def test_a_csv_without_a_column_is_not_blamed_on_its_quotes():
    with pytest.raises(SpreadsheetRefused, match="não achei as colunas"):
        read_item_spreadsheet("a.csv", 'Descrição,Unidade\n"Papel, branco",UN\n'.encode())


def test_a_description_that_is_missing_falls_back_to_the_shorter_one_and_then_to_the_name():
    rows = [
        PRICE_DATABASE_HEADER,
        ("", "", "Papel", "Papel A4", "", 1, "UN"),
        ("", "", "Papel", "", "", 1, "UN"),
        ("", "", "", "Papel A4", "", 1, "UN"),
    ]

    read = _rows("a.xlsx", xlsx(rows))

    assert [(row.name, row.description) for row in read] == [
        ("Papel", "Papel A4"),
        ("Papel", "Papel"),
        ("", "Papel A4"),
    ]


def test_a_short_description_is_the_name_when_there_is_no_name_column():
    rows = [("Descrição resumida", "Descrição", "Quant.", "Unid."), ("Papel", "Papel A4", 2, "UN")]

    read = read_item_spreadsheet("a.xlsx", xlsx(rows))

    assert read.rows[0].name == "Papel"
    assert read.titles["name"] == "Descrição resumida"


def test_a_column_called_item_is_a_number_and_not_a_name():
    rows = [("Item", "Descrição", "Und.", "Qtd."), (1, "Papel A4", "UN", 2)]

    assert _rows("a.xlsx", xlsx(rows))[0].name == ""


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

    assert _rows("a.xlsx", xlsx(rows))[0].quantity == text


def test_a_number_in_scientific_notation_is_read():
    content = xlsx([("Descrição", "Quantidade", "Unidade"), ("Papel", 1500, "UN")])
    source, target = zipfile.ZipFile(io.BytesIO(content)), io.BytesIO()
    with zipfile.ZipFile(target, "w") as copy:
        for name in source.namelist():
            copy.writestr(name, source.read(name).replace(b"<v>1500</v>", b"<v>1.5E3</v>"))

    assert _rows("a.xlsx", target.getvalue())[0].quantity == "1500"


def test_an_unknown_unit_is_kept_for_the_person_to_choose():
    rows = [("Descrição", "Quantidade", "Unidade"), ("Papel", 1, "Fardinho"), ("Lápis", 1, "")]

    read = _rows("a.xlsx", xlsx(rows))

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
        _rows(name, content)


def test_a_zip_that_is_not_a_spreadsheet_is_refused():
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("word/document.xml", "<w/>")

    with pytest.raises(SpreadsheetRefused, match="não consegui abrir"):
        _rows("itens.xlsx", buffer.getvalue())


def test_a_file_that_grows_too_much_when_opened_is_refused():
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("xl/workbook.xml", b" " * (60 * 1024 * 1024))

    with pytest.raises(SpreadsheetRefused, match="grande demais"):
        _rows("itens.xlsx", buffer.getvalue())


def test_too_many_items_are_refused_instead_of_cut():
    lines = ["Descrição;Quantidade;Unidade", *["Papel;1;UN"] * (MAX_ROWS + 1)]

    with pytest.raises(SpreadsheetRefused, match=str(MAX_ROWS)):
        _rows("itens.csv", "\n".join(lines).encode())


@pytest.mark.parametrize(
    "total",
    [
        "Qtd Total",
        "Quantidade Total",
        "QUANT. TOTAL",
        "Total (Qtd)",
        "Quantidade total (un)",
        "Total de quantidade",
    ],
)
def test_the_total_is_used_when_each_department_has_its_own_quantity(total):
    rows = [
        ("Descrição", "Und", "Qtd (SEMED)", "Qtd (SEMSA)", total),
        ("Papel", "UN", 10, 20, 30),
    ]

    read = read_item_spreadsheet("a.xlsx", xlsx(rows))

    assert read.rows[0].quantity == "30"
    assert read.titles["quantity"] == total


@pytest.mark.parametrize(
    "header",
    [
        ("Descrição", "Und", "Qtd (SEMED)", "Qtd (SEMSA)", "Valor"),
        ("Descrição", "Und", "Quantidade", "Qtd", "Valor"),
        # A bare total may be money, so it does not decide.
        ("Descrição", "Und", "Quantidade (SEMED)", "Qtd SEMSA", "Total"),
        ("Descrição", "Und", "Quantidade mínima", "Quantidade máxima", "Valor"),
    ],
)
def test_more_than_one_quantity_without_a_total_is_refused_by_name(header):
    """Reading the first one would save the quantity of a single department in silence."""
    rows = [header, ("Papel", "UN", 10, 20, 30)]

    with pytest.raises(SpreadsheetRefused, match="mais de uma coluna de quantidade") as refused:
        read_item_spreadsheet("a.xlsx", xlsx(rows))
    assert header[2] in str(refused.value)


@pytest.mark.parametrize(
    "title",
    [
        "VALOR TOTAL (QTD x VLR UNIT)",
        "Preço total (Quant. x Unit.)",
        "Valor total da quantidade",
        "Total (Qtde x R$)",
        "Custo total por quantidade",
        "Quantidade total (R$)",
        "Qtd total (valor)",
        "Total",
    ],
)
def test_a_total_in_money_is_never_the_quantity(title):
    rows = [
        ("Descrição", "Unidade", "Quantidade", "Valor unitário", title),
        ("Papel", "UN", 10, 2.5, 25),
    ]

    read = read_item_spreadsheet("a.xlsx", xlsx(rows))

    assert read.rows[0].quantity == "10"
    assert read.titles["quantity"] == "Quantidade"


def test_one_title_over_several_quantities_is_refused():
    """The merged title stays in the first column, and the next ones have numbers and no title."""
    rows = [("Descrição", "Und", "Quantidade", "", ""), ("Papel", "UN", 10, 20, 30)]

    with pytest.raises(SpreadsheetRefused, match="“Quantidade” continua em colunas sem título"):
        read_item_spreadsheet("a.xlsx", xlsx(rows))

    # The advice of the message works.
    rows[0] = ("Descrição", "Und", "", "", "Quantidade total")
    assert _rows("a.xlsx", xlsx(rows))[0].quantity == "30"


@pytest.mark.parametrize(
    "title",
    [
        "Qtd. mínima por pedido",
        "Quantidade por caixa",
        "Quantidade já entregue",
        "Qtd. em estoque",
        "Quantidade de parcelas",
        "Quantidade (SEMED)",
        "Quantidade (por caixa)",
        "Qtd (entregue)",
    ],
)
def test_another_kind_of_quantity_is_never_read(title):
    rows = [("Descrição", "Und", "SEMED", "SEMSA", "Total", title), ("Papel", "UN", 10, 20, 30, 5)]

    with pytest.raises(SpreadsheetRefused, match="não parece ser a quantidade pedida") as refused:
        read_item_spreadsheet("a.xlsx", xlsx(rows))
    assert title in str(refused.value)


@pytest.mark.parametrize(
    "title", ["Quantidade estimada", "Qtde. solicitada", "Quantidade a licitar", "QUANT."]
)
def test_the_usual_names_of_the_requested_quantity_are_read(title):
    rows = [("Descrição", "Und", title), ("Papel", "UN", 10)]

    assert _rows("a.xlsx", xlsx(rows))[0].quantity == "10"


def test_a_merged_title_over_departments_is_refused_even_when_most_cells_are_blank():
    header = ("Descrição", "Und", "Quantidade", "", "", "Observação")
    items = [(f"Item {n}", "UN", 10, "", "", "") for n in range(1, 6)]
    items[3] = ("Item 4", "UN", 10, "", 7, "")

    with pytest.raises(SpreadsheetRefused, match="continua em colunas sem título"):
        read_item_spreadsheet("a.xlsx", xlsx([header, *items]))


def test_a_loose_note_beside_the_quantity_is_no_problem():
    header = ("Descrição", "Und", "Quantidade", "")
    items = [(f"Item {n}", "UN", n, "") for n in range(1, 6)]
    items[2] = ("Item 3", "UN", 3, "conferir com a SEMED")

    assert [row.quantity for row in _rows("a.xlsx", xlsx([header, *items]))] == list("12345")


@pytest.mark.parametrize("title", ["Unidade", "Descrição"])
def test_the_same_title_twice_is_refused(title):
    rows = [("Descrição", "Quantidade", "Unidade", title), ("Papel", 1, "UN", "CX")]

    with pytest.raises(SpreadsheetRefused, match="mais de uma coluna"):
        read_item_spreadsheet("a.xlsx", xlsx(rows))


def test_an_empty_column_after_the_quantity_is_no_problem():
    rows = [("Descrição", "Unidade", "Quantidade", ""), ("Papel", "UN", 10, "")]

    assert _rows("a.xlsx", xlsx(rows))[0].quantity == "10"


def test_the_titles_of_the_columns_used_come_with_the_items():
    read = read_item_spreadsheet("a.xlsx", xlsx([PRICE_DATABASE_HEADER, PAPER]))

    assert read.titles == {
        "name": "Nome",
        "description": "Descrição completa",
        "quantity": "Quantidade",
        "unit": "Unidade de medida",
    }


@pytest.mark.parametrize(
    "line",
    ['"Papel sem fechar;1;UN', '"Papel" branco;1;UN', '"' + "x" * 200_000 + ";1;UN"],
)
def test_a_csv_with_broken_quotes_is_refused_instead_of_joining_lines(line):
    """An open quote would swallow the next items into one description."""
    content = f"Descrição;Quantidade;Unidade\n{line}\nCaneta;2;UN\n".encode()

    with pytest.raises(SpreadsheetRefused, match="aspas"):
        read_item_spreadsheet("a.csv", content)


def test_a_quote_as_inches_in_the_middle_of_a_text_is_read():
    content = 'Descrição;Quantidade;Unidade\nTubo 1/2" PVC;1;UN\nCaneta;2;UN\n'.encode()

    assert [row.description for row in _rows("a.csv", content)] == ['Tubo 1/2" PVC', "Caneta"]


def _with_part(content: bytes, name: str, data: bytes) -> bytes:
    source, target = zipfile.ZipFile(io.BytesIO(content)), io.BytesIO()
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as copy:
        for part in source.namelist():
            copy.writestr(part, data if part == name else source.read(part))
    return target.getvalue()


def test_a_damaged_workbook_is_refused_whatever_breaks_inside_it():
    good = xlsx([PRICE_DATABASE_HEADER, PAPER])
    sheet = "xl/worksheets/sheet1.xml"
    damaged = bytearray(good)
    start = good.index(sheet.encode()) + len(sheet)
    damaged[start + 5 : start + 40] = b"\xff" * 35

    for content in (
        bytes(damaged),
        _with_part(good, sheet, b'<?xml version="1.0" encoding="nothing"?><worksheet/>'),
        _with_part(good, sheet, b'<!DOCTYPE x [<!ENTITY a "b">]><worksheet>&a;</worksheet>'),
        _with_part(good, "xl/workbook.xml", b"<workbook><sheets><sheet/></sheets></workbook>"),
        _with_part(good, "xl/sharedStrings.xml", b"<sst/>"),
        good[: len(good) // 2],
    ):
        with pytest.raises(SpreadsheetRefused, match="não consegui abrir"):
            read_item_spreadsheet("a.xlsx", content)


# The model file that the price database offers: the column of the unit comes without a title, and
# a second sheet lists the units.
UNTITLED_UNIT_HEADER = (
    "Código",
    "Nome (Até 250 caracteres)",
    "Descrição (Texto Livre)",
    "Quantidade ",
)
UNIT_LIST = [(), ("Nome da Unidade", "ID", "", "UF"), ("Pacotes", "PCT", "", "PA")]


def test_the_model_file_of_the_price_database_has_no_title_over_the_units():
    rows = [
        UNTITLED_UNIT_HEADER,
        ("", "Arroz", "Arroz branco, 1 kg", 550, "PACOTE"),
        ("", "Alho", "Alho in natura", 28, "QUILOGRAMA"),
    ]

    read = read_item_spreadsheet("Modelo.xlsx", xlsx(rows, UNIT_LIST))

    assert read.rows == [
        SpreadsheetRow(2, "Arroz", "Arroz branco, 1 kg", "550", "CAT:PCT", "PACOTE"),
        SpreadsheetRow(3, "Alho", "Alho in natura", "28", "CAT:KG", "QUILOGRAMA"),
    ]
    assert read.titles["unit"] == "E, sem título"


def test_the_model_file_saved_as_csv_is_read_too():
    content = "Nome;Descrição;Quantidade;\nArroz;Arroz branco;550;PACOTE\n".encode()

    assert _rows("a.csv", content) == [
        SpreadsheetRow(2, "Arroz", "Arroz branco", "550", "CAT:PCT", "PACOTE")
    ]


def test_a_unit_outside_the_list_does_not_hide_the_column_without_title():
    """It is shown as not recognized, as in a column with a title."""
    rows = [
        UNTITLED_UNIT_HEADER,
        ("", "Arroz", "Arroz branco", 550, "PACOTE"),
        ("", "Alho", "Alho in natura", 28, "QUILOGRAMA"),
        ("", "Couve", "Couve fresca", 10, "PUNHADO"),
    ]

    assert [(row.unit_text, row.unit) for row in _rows("a.xlsx", xlsx(rows))] == [
        ("PACOTE", "CAT:PCT"),
        ("QUILOGRAMA", "CAT:KG"),
        ("PUNHADO", ""),
    ]


@pytest.mark.parametrize(
    "beside",
    [
        ("urgente", "conferir"),  # a note
        (12.5, 30),  # a price
        ("PACOTE", "conferir"),  # not a column of units
        ("", ""),
    ],
)
def test_a_column_without_title_that_is_not_about_units_is_not_taken(beside):
    rows = [
        UNTITLED_UNIT_HEADER,
        ("", "Arroz", "Arroz branco", 550, beside[0]),
        ("", "Alho", "Alho in natura", 28, beside[1]),
    ]

    with pytest.raises(SpreadsheetRefused, match="não achei as colunas"):
        _rows("a.xlsx", xlsx(rows))


def test_two_columns_of_units_without_title_are_refused():
    rows = [UNTITLED_UNIT_HEADER, ("", "Arroz", "Arroz branco", 550, "PACOTE", "CAIXA")]

    with pytest.raises(SpreadsheetRefused, match="mais de uma coluna de unidade"):
        _rows("a.xlsx", xlsx(rows))


def test_the_column_with_the_title_wins_over_the_one_without():
    header = (*UNTITLED_UNIT_HEADER, "", "Unidade")
    rows = [header, ("", "Arroz", "Arroz branco", 550, "PACOTE", "CAIXA")]

    assert [row.unit_text for row in _rows("a.xlsx", xlsx(rows))] == ["CAIXA"]


def test_a_csv_of_the_model_with_broken_quotes_is_blamed_on_its_quotes():
    content = 'Descrição;Quantidade;\nArroz branco;550;PACOTE\n"Alho;28;QUILOGRAMA\n'.encode()

    with pytest.raises(SpreadsheetRefused, match="aspas"):
        _rows("a.csv", content)


def test_a_hidden_column_of_units_without_title_is_refused_by_its_letter():
    rows = [UNTITLED_UNIT_HEADER, ("", "Arroz", "Arroz branco", 550, "PACOTE")]

    with pytest.raises(SpreadsheetRefused, match="“E, sem título” está oculta"):
        _rows("a.xlsx", xlsx(rows, hidden_columns=(5,)))
