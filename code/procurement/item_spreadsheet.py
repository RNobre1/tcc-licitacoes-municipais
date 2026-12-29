"""Read the requested items of a spreadsheet (RF15): .xlsx, or .csv saved by any program.

The file is only read: each row becomes text for the item form, which keeps the single set of rules
for descriptions, quantities and units. An .xlsx is a zip of XML files, so the standard library is
enough for the little that is needed here: the texts and numbers of one sheet.
"""

from __future__ import annotations

import csv
import io
import logging
import posixpath
import re
import unicodedata
import zipfile
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from xml.etree import ElementTree

from ingestion.units import canonicalize_unit

logger = logging.getLogger(__name__)

MAX_ROWS = 1000
_MAX_UNPACKED_BYTES = 50 * 1024 * 1024
_HEADER_SEARCH_ROWS = 30

# What each column may be called, without accents, case, punctuation or notes in parentheses. The
# order inside a field is the order of preference when a spreadsheet has more than one of them.
_HEADERS: dict[str, tuple[str, ...]] = {
    # A column called only "item" usually holds the number of the item.
    "name": ("nome", "nome do item"),
    "description": (
        "descricao completa",
        "descricao detalhada",
        "descricao",
        "descricao do item",
        "especificacao",
        "especificacoes",
        "especificacao tecnica",
    ),
    "short_description": ("descricao curta", "descricao resumida"),
    "quantity": ("quantidade", "qtd", "qtde", "quant"),
    "unit": (
        "unidade de medida",
        "unidade de fornecimento",
        "unidade",
        "unid",
        "und",
        "un",
        "medida",
    ),
    "department": ("secretaria demandante", "secretaria"),
}


_FIELD_NAMES = {
    "name": "nome",
    "description": "descrição",
    "short_description": "descrição curta",
    "quantity": "quantidade",
    "unit": "unidade",
    "department": "secretaria",
}


class SpreadsheetRefused(Exception):
    """The file cannot be used; the message is a Portuguese sentence for the page."""


@dataclass(frozen=True)
class SpreadsheetRow:
    """One item as the spreadsheet has it. `unit` is empty when the unit is not recognized."""

    line: int
    name: str
    description: str
    quantity: str
    unit: str
    unit_text: str
    department: str = ""


@dataclass(frozen=True)
class ItemSpreadsheet:
    """The items and, for each field, the title of the column they came from."""

    rows: list[SpreadsheetRow]
    titles: dict[str, str]


_BROKEN_QUOTES = (
    "as aspas do arquivo CSV não fecham direito, e itens poderiam se perder. "
    "Salve a planilha como Excel (.xlsx) e tente outra vez."
)
_UNREADABLE = "não consegui abrir esse arquivo. Salve a planilha de novo e tente outra vez."
_WRONG_KIND = "Salve a planilha como Excel (.xlsx) ou CSV e tente outra vez."


def _plain(text: str, *, notes: bool = False) -> str:
    """Words of a title without accents or case; what is in parentheses only counts as a note."""
    if not notes:
        text = re.sub(r"\(.*?\)", " ", text)
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text.casefold()).split())


def _local_name(element: ElementTree.Element) -> str:
    return element.tag.rpartition("}")[2]


def _children(element: ElementTree.Element, name: str) -> Iterator[ElementTree.Element]:
    return (child for child in element if _local_name(child) == name)


def _text(element: ElementTree.Element) -> str:
    """The text of a cell, in one piece or in runs; the reading aid of Asian scripts is left out."""
    parts = [child.text or "" for child in _children(element, "t")]
    for run in _children(element, "r"):
        parts.extend(child.text or "" for child in _children(run, "t"))
    return "".join(parts)


class _Workbook:
    def __init__(self, content: bytes) -> None:
        self._archive = zipfile.ZipFile(io.BytesIO(content))
        self._left = _MAX_UNPACKED_BYTES

    @staticmethod
    def _path(target: str) -> str:
        """Address inside the zip; a link is relative to the "xl" folder, or absolute."""
        return posixpath.normpath(posixpath.join("/xl", target)).removeprefix("/")

    def _part(self, target: str) -> ElementTree.Element:
        with self._archive.open(self._path(target)) as part:
            data = part.read(self._left + 1)
        self._left -= len(data)
        if self._left < 0:
            raise SpreadsheetRefused("a planilha é grande demais. Deixe só a aba dos itens.")
        if b"<!DOCTYPE" in data:
            raise SpreadsheetRefused(_UNREADABLE)
        return ElementTree.fromstring(data)

    def sheets(self) -> Iterator[list[tuple[int, list[str]]]]:
        workbook = self._part("workbook.xml")
        targets = {
            link.get("Id"): link.get("Target", "") for link in self._part("_rels/workbook.xml.rels")
        }
        shared: list[str] = []
        if self._path("sharedStrings.xml") in self._archive.namelist():
            shared = [_text(entry) for entry in self._part("sharedStrings.xml")]
        for group in _children(workbook, "sheets"):
            for sheet in group:
                link = next(value for key, value in sheet.items() if key.endswith("}id"))
                yield list(self._rows(targets[link], shared))

    def _rows(self, target: str, shared: Sequence[str]) -> Iterator[tuple[int, list[str]]]:
        line = 0
        for data in _children(self._part(target), "sheetData"):
            for row in _children(data, "row"):
                line = int(row.get("r") or line + 1)
                cells: list[str] = []
                for cell in _children(row, "c"):
                    column = _column_index(cell.get("r"), default=len(cells))
                    cells.extend([""] * (column - len(cells) + 1))
                    cells[column] = _cell_text(cell, shared)
                yield line, cells


def _column_index(reference: str | None, *, default: int) -> int:
    letters = re.match(r"[A-Z]{1,3}", reference or "")
    if letters is None:
        return default
    index = 0
    for letter in letters.group():
        index = index * 26 + ord(letter) - 64
    return index - 1


def _cell_text(cell: ElementTree.Element, shared: Sequence[str]) -> str:
    kind = cell.get("t", "n")
    if kind == "inlineStr":
        return "".join(_text(inline) for inline in _children(cell, "is"))
    value = next((child.text or "" for child in _children(cell, "v")), "")
    if kind == "s":
        return shared[int(value)]
    if kind == "n" and value:
        return _brazilian(value)
    return value


def _brazilian(number: str) -> str:
    """A numeric cell as the form reads it: 6600.5 becomes 6600,5.

    Excel stores 0.3 as 0.30000000000000004, so what is beyond ten decimals is noise.
    """
    text = f"{float(number):.10f}"  # rounding-exempt: float noise of a cell, never money
    return text.rstrip("0").rstrip(".").replace(".", ",")


def _csv_rows(content: bytes) -> list[tuple[int, list[str]]]:
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = content.decode("cp1252", errors="replace")
    # Descriptions are full of commas, so the right separator is the one that shows the header.
    # Strict reading: an open quote would swallow the next lines into one description.
    rows: list[tuple[int, list[str]]] = []
    broken = False
    for separator in ";\t,":
        reader = csv.reader(io.StringIO(text, newline=""), delimiter=separator, strict=True)
        try:
            rows = list(enumerate(reader, start=1))
        except csv.Error:
            broken = True
            continue
        if any(_has_the_columns(cells) for _line, cells in rows[:_HEADER_SEARCH_ROWS]):
            return rows
    if broken:
        raise SpreadsheetRefused(_BROKEN_QUOTES)
    return rows


def _titled(titles: Sequence[str], field: str) -> list[int]:
    """Columns that may hold a field: every one with its most preferred title."""
    for name in _HEADERS[field]:
        columns = [column for column, title in enumerate(titles) if _plain(title) == name]
        if columns:
            return columns
    return []


def _quantity_columns(titles: Sequence[str]) -> list[int]:
    """The column with the total, when there is one, or every column that is a quantity.

    A list gathered from several departments has one quantity for each of them, all with nearly the
    same title. Reading the first would save the part of one department in silence.
    """
    names = set(_HEADERS["quantity"])
    words = [set(_plain(title, notes=True).split()) for title in titles]
    totals = [column for column, own in enumerate(words) if "total" in own and own & names]
    return totals or [column for column, title in enumerate(titles) if _plain(title) in names]


def _has_the_columns(titles: Sequence[str]) -> bool:
    described = _titled(titles, "description") or _titled(titles, "short_description")
    return bool(described and _quantity_columns(titles) and _titled(titles, "unit"))


def _choose_columns(
    titles: Sequence[str], below: Sequence[tuple[int, list[str]]]
) -> dict[str, int]:
    """One column for each field that the header has; more than one is refused by name."""
    chosen = {}
    for field in _HEADERS:
        columns = _quantity_columns(titles) if field == "quantity" else _titled(titles, field)
        if field == "quantity":
            # One title over several columns leaves the next ones without a title, but with data.
            for column in range(
                columns[0] + 1, max(len(cells) for _line, cells in below or [(0, [])])
            ):
                if column < len(titles) and titles[column].strip():
                    break
                if any(column < len(cells) and cells[column].strip() for _line, cells in below):
                    columns.append(column)
        if len(columns) > 1:
            names = ", ".join(
                f"“{titles[column]}”"
                for column in columns
                if column < len(titles) and titles[column].strip()
            )
            advice = (
                " Deixe só uma, ou dê a uma delas o título “Quantidade total”."
                if field == "quantity"
                else " Deixe só a que vale."
            )
            raise SpreadsheetRefused(
                f"a planilha tem mais de uma coluna de {_FIELD_NAMES[field]}: {names}.{advice}"
            )
        if columns:
            chosen[field] = columns[0]
    return chosen


def _read_sheet(rows: Sequence[tuple[int, list[str]]]) -> ItemSpreadsheet | None:
    """Items below the header of one sheet; None when the sheet has no such header."""
    header = next(
        (
            position
            for position, (_line, cells) in enumerate(rows[:_HEADER_SEARCH_ROWS])
            if _has_the_columns(cells)
        ),
        None,
    )
    if header is None:
        return None
    titles, below = rows[header][1], rows[header + 1 :]
    columns = _choose_columns(titles, below)

    items = []
    for line, cells in below:

        def value(field: str, cells: Sequence[str] = cells) -> str:
            column = columns.get(field)
            return " ".join(cells[column].split()) if column in range(len(cells)) else ""

        name, short, full = value("name"), value("short_description"), value("description")
        quantity, unit_text = value("quantity"), value("unit")
        description = full or short or name
        if not (description or quantity or unit_text):
            continue
        items.append(
            SpreadsheetRow(
                line=line,
                name=name or (short if full else ""),
                description=description,
                quantity=quantity,
                unit=canonicalize_unit(unit_text).canonical_key or "" if unit_text else "",
                unit_text=unit_text,
                department=value("department"),
            )
        )
        if len(items) > MAX_ROWS:
            raise SpreadsheetRefused(
                f"a planilha tem mais de {MAX_ROWS} itens. Divida em mais de um arquivo."
            )
    if "description" in columns and "short_description" in columns:
        columns.setdefault("name", columns.pop("short_description"))
    return ItemSpreadsheet(
        items, {field: " ".join(titles[column].split()) for field, column in columns.items()}
    )


def read_item_spreadsheet(file_name: str, content: bytes) -> ItemSpreadsheet:
    """Items of the first sheet that has the needed columns, or `SpreadsheetRefused`."""
    kind = file_name.rpartition(".")[2].casefold()
    if kind not in ("csv", "xlsx"):
        raise SpreadsheetRefused(_WRONG_KIND)
    try:
        return _read_first_with_items(
            iter([_csv_rows(content)]) if kind == "csv" else _Workbook(content).sheets()
        )
    except SpreadsheetRefused:
        raise
    except Exception as error:  # A file from outside may break any of the readers in its own way.
        logger.warning("Spreadsheet not read: %s", type(error).__name__)
        raise SpreadsheetRefused(_UNREADABLE) from error


def _read_first_with_items(
    sheets: Iterator[list[tuple[int, list[str]]]],
) -> ItemSpreadsheet:
    has_rows = False
    for rows in sheets:
        has_rows = has_rows or any(any(cells) for _line, cells in rows)
        read = _read_sheet(rows)
        if read is None:
            continue
        if not read.rows:
            raise SpreadsheetRefused("a planilha não tem nenhum item abaixo do cabeçalho.")
        return read
    if not has_rows:
        raise SpreadsheetRefused("a planilha não tem nenhuma linha preenchida.")
    raise SpreadsheetRefused(
        "não achei as colunas de descrição, quantidade e unidade. "
        "Confira o nome delas na primeira linha."
    )
