"""Small .xlsx and .csv files for the import tests, written with the standard library."""

import io
import zipfile
from xml.sax.saxutils import escape

_MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_PACKAGE_REL = "http://schemas.openxmlformats.org/package/2006/relationships"


def _column(index: int) -> str:
    name = ""
    index += 1
    while index:
        index, rest = divmod(index - 1, 26)
        name = chr(65 + rest) + name
    return name


def _sheet(rows, shared: list[str] | None, hidden_rows=(), hidden_columns=()) -> str:
    body = []
    for number, row in enumerate(rows, start=1):
        cells = []
        for index, value in enumerate(row):
            ref = f"{_column(index)}{number}"
            if value is None or value == "":
                continue
            if isinstance(value, (int, float)):
                cells.append(f'<c r="{ref}"><v>{value}</v></c>')
            elif shared is None:
                cells.append(f'<c r="{ref}" t="inlineStr"><is><t>{escape(str(value))}</t></is></c>')
            else:
                if value not in shared:
                    shared.append(value)
                cells.append(f'<c r="{ref}" t="s"><v>{shared.index(value)}</v></c>')
        hidden = ' hidden="1"' if number in hidden_rows else ""
        body.append(f'<row r="{number}"{hidden}>{"".join(cells)}</row>')
    columns = "".join(f'<col min="{n}" max="{n}" hidden="1"/>' for n in hidden_columns)
    columns = f"<cols>{columns}</cols>" if columns else ""
    return f'<worksheet xmlns="{_MAIN}">{columns}<sheetData>{"".join(body)}</sheetData></worksheet>'


def xlsx(*sheets, shared_strings: bool = True, names=(), hidden=(), **hides) -> bytes:
    """A workbook with the given sheets; Excel keeps the texts in a shared table by default.

    `names` titles the sheets in order; `hidden` holds the numbers of the hidden ones. `hides`
    takes `hidden_rows` and `hidden_columns`, for every sheet.
    """
    shared: list[str] | None = [] if shared_strings else None
    pages = [_sheet(rows, shared, **hides) for rows in sheets]
    titles = dict(enumerate(names, start=1))
    entries = "".join(
        f'<sheet name="{titles.get(n, f"Plan{n}")}" sheetId="{n}" r:id="rId{n}"'
        f"{' state="hidden"' if n in hidden else ''}/>"
        for n in range(1, len(pages) + 1)
    )
    links = "".join(
        f'<Relationship Id="rId{n}" Type="{_REL}/worksheet" Target="worksheets/sheet{n}.xml"/>'
        for n in range(1, len(pages) + 1)
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(
            "xl/workbook.xml",
            f'<workbook xmlns="{_MAIN}" xmlns:r="{_REL}"><sheets>{entries}</sheets></workbook>',
        )
        archive.writestr(
            "xl/_rels/workbook.xml.rels",
            f'<Relationships xmlns="{_PACKAGE_REL}">{links}</Relationships>',
        )
        for number, page in enumerate(pages, start=1):
            archive.writestr(f"xl/worksheets/sheet{number}.xml", page)
        if shared is not None:
            # The first text is split in two runs, as Excel does when part of it is bold.
            texts = [f"<si><t>{escape(text)}</t></si>" for text in shared]
            if shared:
                half = len(shared[0]) // 2
                texts[0] = (
                    f'<si><r><t xml:space="preserve">{escape(shared[0][:half])}</t></r>'
                    f'<r><t xml:space="preserve">{escape(shared[0][half:])}</t></r>'
                    "<rPh><t>ignored reading aid</t></rPh></si>"
                )
            archive.writestr("xl/sharedStrings.xml", f'<sst xmlns="{_MAIN}">{"".join(texts)}</sst>')
    return buffer.getvalue()


# The columns of the commercial price database, as the user described them.
PRICE_DATABASE_HEADER = (
    "Código", "Lote", "Nome", "Descrição curta", "Descrição completa", "Quantidade",
    "Unidade de medida",
)  # fmt: skip
# The columns of the spreadsheet of the court of accounts.
COURT_HEADER = (
    "Nº ITEM", "DESCRIÇÃO", "QUANTIDADE", "UNIDADE", "CUSTO UNITÁRIO", "LOTE",
    "SUBELEMENTO DESPESA",
)  # fmt: skip
