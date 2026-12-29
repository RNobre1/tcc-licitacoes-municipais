"""Import the requested items of a process from a spreadsheet (RF15).

Two steps, and nothing is saved in the first: read the file and show every item, then save them all
together. What was read travels signed inside the page, so no half-done import stays on the server.
A row goes through the same form as an item typed by hand, and only the rows with a problem open as
fields on the screen.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass, replace

from django.core import signing
from django.db import transaction
from django.http import Http404
from django.shortcuts import redirect, render

from pricing.formatting import format_decimal
from pricing.models import lock_price_survey_for_item_writes

from . import repository
from .forms import RequestedItemForm
from .item_spreadsheet import SpreadsheetRefused, SpreadsheetRow, read_item_spreadsheet
from .links import procurement_detail_url
from .models import Procurement, RequestedItem
from .views import demo_read_only_response, render_procurement_detail

_SIGNING_SALT = "procurement.item-import"
_NO_FILE = "Escolha o arquivo da planilha antes de enviar."
_READ_AGAIN = "Não dá mais para usar essa conferência. Envie a planilha de novo."
_ITEMS_CHANGED = (
    "Os itens deste processo mudaram enquanto você conferia a planilha, e parte dela pode já "
    "estar na lista. Veja o processo antes de importar."
)
_COLUMN_LABELS = (
    ("name", "Nome"),
    ("description", "Descrição"),
    ("short_description", "Descrição"),
    ("quantity", "Quantidade"),
    ("unit", "Unidade"),
    ("department", "Secretaria"),
)
_NOTHING_TO_IMPORT = "Nenhum item para importar: todas as linhas ficaram de fora."


@dataclass(frozen=True)
class _ImportRow:
    """One row of the file with the form that checks it."""

    source: SpreadsheetRow
    form: RequestedItemForm
    on_screen: bool
    skipped: bool

    @property
    def prefix(self) -> str:
        return self.form.prefix

    @property
    def current(self) -> SpreadsheetRow:
        """The row with what was fixed on the screen, so the next page does not ask again."""
        if not (self.on_screen and self.form.is_valid()):
            return self.source
        fixed = self.form.cleaned_data
        return replace(
            self.source,
            name=fixed["short_description"],
            description=fixed["description"],
            quantity=format_decimal(fixed["quantity"]),
            unit=fixed["unit"],
            department=fixed["requesting_department"],
        )

    @property
    def unit_differs(self) -> bool:
        """Whether the unit is written in another way in the spreadsheet, so it is worth a look."""
        label = dict(self.form.fields["unit"].choices).get(self.form.cleaned_data["unit"], "")
        return label.casefold() != self.source.unit_text.casefold()


def _check(source: SpreadsheetRow, posted: Mapping[str, str]) -> _ImportRow:
    """Validate a row with what the person typed for it, or with what the file has."""
    prefix = f"row-{source.line}"
    on_screen = f"{prefix}-description" in posted
    if on_screen:
        data = posted
    else:
        values = {
            "short_description": source.name[:255],
            "description": source.description,
            "quantity": source.quantity,
            "unit": source.unit,
            "requesting_department": source.department[:255],
        }
        data = {f"{prefix}-{field}": value for field, value in values.items()}
    return _ImportRow(
        source=source,
        form=RequestedItemForm(data, prefix=prefix),
        on_screen=on_screen,
        skipped=f"{prefix}-skip" in posted,
    )


def _render_check(
    request,
    procurement: Procurement,
    rows: Sequence[_ImportRow],
    titles: Mapping[str, str],
    source: Mapping[str, str | int],
    *,
    notice: str = "",
):
    existing = RequestedItem.objects.filter(procurement_id=procurement.pk).order_by("id")
    # A row left out keeps its box on the page, or the next submit would bring it back.
    problems = [row for row in rows if row.skipped or not row.form.is_valid()]
    payload = signing.dumps(
        {
            "procurement": procurement.pk,
            "existing": len(existing),
            "state": _state(existing),
            "rows": [asdict(row.current) for row in rows],
            "titles": titles,
            "source": source,
        },
        salt=_SIGNING_SALT,
        compress=True,
    )
    return render(
        request,
        "procurement/item_import.html",
        {
            "procurement": procurement,
            "rows": [row for row in rows if row.form.is_valid() and not row.skipped],
            "problems": problems,
            "to_fix": sum(not row.skipped for row in problems),
            "total": len(rows),
            "existing": len(existing),
            "payload": payload,
            "source": source,
            "columns": [
                (label, titles[field]) for field, label in _COLUMN_LABELS if field in titles
            ],
            "notice": notice,
        },
    )


def _state(items: Iterable[RequestedItem]) -> str:
    """Which rows the process has, and how much of each. The number of rows is not enough: joining
    rows after an import brings it back to what it was before."""
    rows = [f"{item.pk}:{item.quantity:f}" for item in items]
    return hashlib.sha256(" ".join(rows).encode()).hexdigest()


def _content(item: RequestedItem) -> tuple:
    return (
        item.short_description,
        item.description,
        item.quantity,
        item.unit,
        item.requesting_department,
    )


def _open_process(request, procurement_id: int):
    """The process and, when it cannot receive an import, the response that says so."""
    procurement = repository.get_procurement(procurement_id)
    if procurement is None:
        raise Http404
    if request.method != "POST":
        return procurement, redirect(procurement_detail_url(procurement.id, "import-items"))
    if procurement.is_demo:
        return procurement, demo_read_only_response()
    return procurement, None


def item_import(request, procurement_id: int):
    procurement, refusal = _open_process(request, procurement_id)
    if refusal is not None:
        return refusal
    upload = request.FILES.get("spreadsheet")
    if upload is None:
        return render_procurement_detail(request, procurement, import_error=_NO_FILE)
    try:
        spreadsheet = read_item_spreadsheet(upload.name, upload.read())
    except SpreadsheetRefused as refused:
        message = str(refused)
        return render_procurement_detail(
            request, procurement, import_error=message[:1].upper() + message[1:]
        )
    rows = [_check(source, {}) for source in spreadsheet.rows]
    source = {"sheet": spreadsheet.sheet, "hidden_rows": spreadsheet.hidden_rows}
    return _render_check(request, procurement, rows, spreadsheet.titles, source)


def item_import_confirm(request, procurement_id: int):
    procurement, refusal = _open_process(request, procurement_id)
    if refusal is not None:
        return refusal
    try:
        read = signing.loads(request.POST.get("payload", ""), salt=_SIGNING_SALT)
    except signing.BadSignature:
        read = None
    if read is None or read["procurement"] != procurement.pk:
        return render_procurement_detail(request, procurement, import_error=_READ_AGAIN)

    rows = [_check(SpreadsheetRow(**source), request.POST) for source in read["rows"]]
    chosen = [row for row in rows if not row.skipped]
    if not chosen:
        return _render_check(
            request, procurement, rows, read["titles"], read["source"], notice=_NOTHING_TO_IMPORT
        )
    if not all(row.form.is_valid() for row in chosen):
        return _render_check(request, procurement, rows, read["titles"], read["source"])

    with transaction.atomic():
        # One import at a time: a double click waits here and then finds the items already saved.
        Procurement.objects.select_for_update(no_key=True).get(pk=procurement.pk)
        lock_price_survey_for_item_writes(procurement.pk)
        items = [row.form.save(commit=False) for row in chosen]
        # Read again under the lock: `procurement` came with its items, from before the wait.
        current = list(RequestedItem.objects.filter(procurement_id=procurement.pk).order_by("id"))
        added = current[read["existing"] :]
        if _state(current) == read["state"]:
            for item in items:
                item.procurement = procurement
            RequestedItem.objects.bulk_create(items)
        elif [_content(item) for item in added] != [_content(item) for item in items]:
            return _render_check(
                request, procurement, rows, read["titles"], read["source"], notice=_ITEMS_CHANGED
            )
    return redirect(procurement_detail_url(procurement.id, "items"))
