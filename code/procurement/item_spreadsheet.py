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


# A title with one of these is about money, even when it also says "quantidade".
_MONEY_WORDS = frozenset({"valor", "vlr", "vl", "preco", "custo", "unitario", "unit", "r"})
_QUANTITY_WORDS = frozenset(_HEADERS["quantity"])
# What may stand beside them, in parentheses or not, in the title of the requested quantity.
_QUANTITY_COMPANIONS = frozenset(
    {"total", "geral", "de", "a", "ser", "licitar", "licitada", "estimada", "solicitada", "pedida"}
    | {"un", "und", "unid", "unidades"}
)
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
    """The items, the title of the column each field came from, and what the file had hidden."""

    rows: list[SpreadsheetRow]
    titles: dict[str, str]
    sheet: str = ""
    hidden_rows: int = 0


@dataclass(frozen=True)
class _Sheet:
    name: str
    rows: list[tuple[int, list[str]]]
    hidden_lines: frozenset[int] = frozenset()
    hidden_columns: frozenset[int] = frozenset()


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

    def sheets(self) -> Iterator[_Sheet]:
        """The sheets a person sees when the file is open, in order."""
        workbook = self._part("workbook.xml")
        targets = {
            link.get("Id"): link.get("Target", "") for link in self._part("_rels/workbook.xml.rels")
        }
        shared: list[str] = []
        if self._path("sharedStrings.xml") in self._archive.namelist():
            shared = [_text(entry) for entry in self._part("sharedStrings.xml")]
        for group in _children(workbook, "sheets"):
            for sheet in group:
                if sheet.get("state", "visible") != "visible":
                    continue
                link = next(value for key, value in sheet.items() if key.endswith("}id"))
                yield self._sheet(sheet.get("name", ""), targets[link], shared)

    def _sheet(self, name: str, target: str, shared: Sequence[str]) -> _Sheet:
        rows, hidden, line = [], set(), 0
        root = self._part(target)
        hidden_columns = {
            index - 1
            for columns in _children(root, "cols")
            for column in columns
            if column.get("hidden") in ("1", "true")
            for index in range(int(column.get("min", 1)), int(column.get("max", 0)) + 1)
        }
        for data in _children(root, "sheetData"):
            for row in _children(data, "row"):
                line = int(row.get("r") or line + 1)
                if row.get("hidden") in ("1", "true"):
                    hidden.add(line)
                cells: list[str] = []
                for cell in _children(row, "c"):
                    column = _column_index(cell.get("r"), default=len(cells))
                    cells.extend([""] * (column - len(cells) + 1))
                    cells[column] = _cell_text(cell, shared)
                rows.append((line, cells))
        return _Sheet(name, rows, frozenset(hidden), frozenset(hidden_columns))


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
    if kind == "b":
        return "VERDADEIRO" if value == "1" else "FALSO"
    if kind == "n" and value:
        return _brazilian(value)
    return value


def _brazilian(number: str) -> str:
    """A numeric cell as the form reads it: 6600.5 becomes 6600,5.

    Excel stores 0.3 as 0.30000000000000004, so what is beyond ten decimals is noise.
    """
    text = f"{float(number):.10f}"  # rounding-exempt: float noise of a cell, never money
    return text.rstrip("0").rstrip(".").replace(".", ",")


def _csv_sheet(content: bytes) -> _Sheet:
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
            # Only the separator of this file tells whether the quotes are wrong.
            lines = list(enumerate(line.split(separator) for line in text.splitlines()))
            broken = broken or any(
                _has_the_columns(cells, lines[position + 1 :])
                for position, cells in lines[:_HEADER_SEARCH_ROWS]
            )
            continue
        if any(
            _has_the_columns(cells, rows[position + 1 :])
            for position, (_line, cells) in enumerate(rows[:_HEADER_SEARCH_ROWS])
        ):
            return _Sheet("", rows)
    if broken:
        raise SpreadsheetRefused(_BROKEN_QUOTES)
    return _Sheet("", rows)


def _titled(titles: Sequence[str], field: str) -> list[int]:
    """Columns that may hold a field: every one with its most preferred title."""
    for name in _HEADERS[field]:
        columns = [column for column, title in enumerate(titles) if _plain(title) == name]
        if columns:
            return columns
    return []


def _quantity_words(title: str) -> set[str] | None:
    """Words of a title that names the requested quantity, or None when it says anything else.

    The list is closed: "quantidade por caixa" and "quantidade entregue" are other quantities.
    """
    words = set(_plain(title, notes=True).split())
    if words & _QUANTITY_WORDS and words <= _QUANTITY_WORDS | _QUANTITY_COMPANIONS:
        return words
    return None


def _quantity_columns(titles: Sequence[str]) -> list[int]:
    """The column with the total quantity, when there is one, or every column about a quantity.

    A list gathered from several departments has one quantity for each of them, all with nearly the
    same title. Reading the first would save the part of one department in silence.
    """
    totals = [c for c, title in enumerate(titles) if "total" in (_quantity_words(title) or ())]
    if totals:
        return totals
    words = [set(_plain(title, notes=True).split()) for title in titles]
    return [c for c, own in enumerate(words) if own & _QUANTITY_WORDS and not own & _MONEY_WORDS]


def _continues_without_title(
    titles: Sequence[str], column: int, below: Sequence[tuple[int, list[str]]]
) -> bool:
    """Whether one title covers several columns of numbers, as a merged title does.

    Only the first of them has the text. A note in words beside the quantity does not count.
    """
    titled = (index for index in range(column + 1, len(titles)) if titles[index].strip())
    end = next(titled, None)
    return any(
        cell.strip().replace(".", "").replace(",", "").isdigit()
        for _line, cells in below
        for cell in cells[column + 1 : end]
    )


def _unit_columns(titles: Sequence[str], below: Sequence[tuple[int, list[str]]]) -> list[int]:
    """The columns titled as the unit or, without any, the untitled ones that hold units.

    The model file of the commercial price database has no title over the units. A column is taken
    for them only when most of what is written in it is in the list of units.
    """
    titled = _titled(titles, "unit")
    if titled:
        return titled
    found = []
    for column in range(max((len(cells) for _line, cells in below), default=0)):
        if column < len(titles) and titles[column].strip():
            continue
        written = [
            cells[column] for _line, cells in below if column < len(cells) and cells[column].strip()
        ]
        known = sum(canonicalize_unit(text).canonical_key is not None for text in written)
        if known * 2 > len(written):
            found.append(column)
    return found


def _title(titles: Sequence[str], column: int) -> str:
    """The title of a column or, when it has none, the letter that Excel shows above it."""
    title = " ".join(titles[column].split()) if column < len(titles) else ""
    return title or f"{_column_letters(column)}, sem título"


def _column_letters(column: int) -> str:
    letters, rest = "", column + 1
    while rest:
        rest, letter = divmod(rest - 1, 26)
        letters = chr(65 + letter) + letters
    return letters


def _has_the_columns(titles: Sequence[str], below: Sequence[tuple[int, list[str]]]) -> bool:
    described = _titled(titles, "description") or _titled(titles, "short_description")
    return bool(described and _quantity_columns(titles) and _unit_columns(titles, below))


def _choose_columns(
    titles: Sequence[str], below: Sequence[tuple[int, list[str]]]
) -> dict[str, int]:
    """One column for each field that the header has; more than one is refused by name."""
    chosen = {}
    for field in _HEADERS:
        if field == "quantity":
            columns = _quantity_columns(titles)
        elif field == "unit":
            columns = _unit_columns(titles, below)
        else:
            columns = _titled(titles, field)
        if len(columns) > 1:
            names = ", ".join(f"“{_title(titles, column)}”" for column in columns)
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
    title = titles[chosen["quantity"]]
    words = _quantity_words(title)
    if words is None:
        raise SpreadsheetRefused(
            f"a coluna “{title}” não parece ser a quantidade pedida. Dê o título “Quantidade” à "
            "coluna certa e tente de novo."
        )
    if "total" not in words and _continues_without_title(titles, chosen["quantity"], below):
        raise SpreadsheetRefused(
            f"a coluna “{title}” continua em colunas sem título ao lado, com números. Dê o título "
            "“Quantidade total” à que vale, ou apague as outras."
        )
    return chosen


def _read_sheet(sheet: _Sheet) -> ItemSpreadsheet | None:
    """Items below the header of one sheet; None when the sheet has no such header."""
    rows = sheet.rows
    header = next(
        (
            position
            for position, (_line, cells) in enumerate(rows[:_HEADER_SEARCH_ROWS])
            if _has_the_columns(cells, rows[position + 1 :])
        ),
        None,
    )
    if header is None:
        return None
    titles, below = rows[header][1], rows[header + 1 :]
    columns = _choose_columns(titles, below)
    out_of_sight = next((c for c in columns.values() if c in sheet.hidden_columns), None)
    if out_of_sight is not None:
        raise SpreadsheetRefused(
            f"a coluna “{_title(titles, out_of_sight)}” está oculta na planilha. Mostre a coluna, "
            "ou apague se ela não vale, e tente de novo."
        )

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
        rows=items,
        titles={field: _title(titles, column) for field, column in columns.items()},
        sheet=sheet.name,
        hidden_rows=sum(item.line in sheet.hidden_lines for item in items),
    )


def read_item_spreadsheet(file_name: str, content: bytes) -> ItemSpreadsheet:
    """Items of the only sheet that has the needed columns, or `SpreadsheetRefused`."""
    kind = file_name.rpartition(".")[2].casefold()
    if kind not in ("csv", "xlsx"):
        raise SpreadsheetRefused(_WRONG_KIND)
    try:
        sheets = [_csv_sheet(content)] if kind == "csv" else list(_Workbook(content).sheets())
        return _only_with_items(sheets)
    except SpreadsheetRefused:
        raise
    except Exception as error:  # A file from outside may break any of the readers in its own way.
        logger.warning("Spreadsheet not read: %s", type(error).__name__)
        raise SpreadsheetRefused(_UNREADABLE) from error


def _only_with_items(sheets: Sequence[_Sheet]) -> ItemSpreadsheet:
    read = [items for items in map(_read_sheet, sheets) if items is not None]
    filled = [items for items in read if items.rows]
    if len(filled) == 1:
        return filled[0]
    if filled:
        names = ", ".join(f"“{items.sheet}”" for items in filled)
        raise SpreadsheetRefused(
            f"a planilha tem itens em mais de uma aba: {names}. Deixe uma aba por arquivo e "
            "importe um de cada vez."
        )
    if read:
        raise SpreadsheetRefused("a planilha não tem nenhum item abaixo do cabeçalho.")
    if not any(any(cells) for sheet in sheets for _line, cells in sheet.rows):
        raise SpreadsheetRefused("a planilha não tem nenhuma linha preenchida.")
    raise SpreadsheetRefused(
        "não achei as colunas de descrição, quantidade e unidade. "
        "Confira o nome delas na primeira linha."
    )
