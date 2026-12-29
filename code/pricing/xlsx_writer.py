"""Write one plain sheet as .xlsx with the standard library: texts and numbers, nothing else.

Texts go to the shared table, as Excel itself does, because some programs ignore the other form.
They are always texts, so a description that starts with "=" never becomes a formula.
"""

from __future__ import annotations

import io
import re
import zipfile
from collections.abc import Sequence
from decimal import Decimal
from xml.sax.saxutils import escape

_DECLARATION = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
_MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_LINKS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_PACKAGE = "http://schemas.openxmlformats.org/package/2006"
_KIND = "application/vnd.openxmlformats-officedocument.spreadsheetml."
_BOOK, _SHEET = "xl", "/".join(("worksheets", "sheet1.xml"))
_HEADER_STYLE, _NUMBER_STYLE = 1, 2

# Characters that XML does not allow: with one of them, Excel refuses the whole file.
_FORBIDDEN_RE = re.compile("[^\t\n\r\x20-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]")
# Excel reads "_x0041_" inside a text as the character of that code, unless it is escaped.
_ESCAPE_RE = re.compile("_(?=x[0-9A-Fa-f]{4}_)")
_LONGEST_TEXT = 32767

Cell = str | int | Decimal | None


def _clean(text: str) -> str:
    return " ".join(_FORBIDDEN_RE.sub(" ", text).split())[:_LONGEST_TEXT]


def _stored(text: str) -> str:
    return escape(_ESCAPE_RE.sub("_x005F_", text))


def _part(body: str) -> str:
    return _DECLARATION + body


def _content_types() -> str:
    parts = {
        "workbook.xml": "sheet.main",
        _SHEET: "worksheet",
        "styles.xml": "styles",
        "sharedStrings.xml": "sharedStrings",
    }
    overrides = "".join(
        f'<Override PartName="/{_BOOK}/{name}" ContentType="{_KIND}{kind}+xml"/>'
        for name, kind in parts.items()
    )
    return (
        f'<Types xmlns="{_PACKAGE}/content-types">'
        '<Default Extension="rels" '
        'ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        f'<Default Extension="xml" ContentType="application/xml"/>{overrides}</Types>'
    )


def _relationships(targets: dict[str, str]) -> str:
    links = "".join(
        f'<Relationship Id="rId{number}" Type="{_LINKS}/{kind}" Target="{target}"/>'
        for number, (kind, target) in enumerate(targets.items(), start=1)
    )
    return f'<Relationships xmlns="{_PACKAGE}/relationships">{links}</Relationships>'


def _styles() -> str:
    """Three cell styles: plain, bold for the header, and numbers with four decimals."""
    font = '<sz val="11"/><name val="Calibri"/>'
    base = 'fontId="0" fillId="0" borderId="0"'
    return (
        f'<styleSheet xmlns="{_MAIN}">'
        '<numFmts count="1"><numFmt numFmtId="164" formatCode="0.0000"/></numFmts>'
        f'<fonts count="2"><font>{font}</font><font><b/>{font}</font></fonts>'
        '<fills count="2"><fill><patternFill patternType="none"/></fill>'
        '<fill><patternFill patternType="gray125"/></fill></fills>'
        '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
        f'<cellStyleXfs count="1"><xf numFmtId="0" {base}/></cellStyleXfs>'
        f'<cellXfs count="3"><xf numFmtId="0" {base} xfId="0"/>'
        '<xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1"/>'
        f'<xf numFmtId="164" {base} xfId="0" applyNumberFormat="1"/></cellXfs>'
        '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>'
        "</styleSheet>"
    )


def write_sheet(
    name: str, header: Sequence[str], rows: Sequence[Sequence[Cell]], widths: Sequence[int]
) -> bytes:
    """One sheet with a bold header. An int is written plain and a Decimal with four decimals."""
    shared: dict[str, int] = {}

    def cell(column: int, line: int, value: Cell) -> str:
        reference = f"{chr(65 + column)}{line}"
        if value is None or value == "":
            return ""
        if isinstance(value, Decimal):
            return f'<c r="{reference}" s="{_NUMBER_STYLE}"><v>{value:f}</v></c>'
        if isinstance(value, int):
            return f'<c r="{reference}"><v>{value}</v></c>'
        style = f' s="{_HEADER_STYLE}"' if line == 1 else ""
        index = shared.setdefault(_clean(value), len(shared))
        return f'<c r="{reference}"{style} t="s"><v>{index}</v></c>'

    lines = "".join(
        f'<row r="{line}">{"".join(cell(c, line, value) for c, value in enumerate(row))}</row>'
        for line, row in enumerate([header, *rows], start=1)
    )
    columns = "".join(
        f'<col min="{n}" max="{n}" width="{width}" customWidth="1"/>'
        for n, width in enumerate(widths, start=1)
    )
    texts = "".join(f'<si><t xml:space="preserve">{_stored(text)}</t></si>' for text in shared)
    book = {
        "workbook.xml": (
            f'<workbook xmlns="{_MAIN}" xmlns:r="{_LINKS}"><sheets>'
            f'<sheet name="{escape(name)}" sheetId="1" r:id="rId1"/></sheets></workbook>'
        ),
        "_rels/workbook.xml.rels": _relationships(
            {
                "worksheet": _SHEET,
                "styles": "styles.xml",
                "sharedStrings": "sharedStrings.xml",
            }
        ),
        "styles.xml": _styles(),
        "sharedStrings.xml": f'<sst xmlns="{_MAIN}" uniqueCount="{len(shared)}">{texts}</sst>',
        _SHEET: (
            f'<worksheet xmlns="{_MAIN}"><cols>{columns}</cols>'
            f"<sheetData>{lines}</sheetData></worksheet>"
        ),
    }
    parts = {
        "[Content_Types].xml": _content_types(),
        "_rels/.rels": _relationships({"officeDocument": f"{_BOOK}/workbook.xml"}),
        **{f"{_BOOK}/{path}": body for path, body in book.items()},
    }
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for path, body in parts.items():
            archive.writestr(path, _part(body))
    return buffer.getvalue()
