"""Importing the items of a process from a spreadsheet: read, check on the screen, then save."""

import re
import threading
from decimal import Decimal
from html.parser import HTMLParser

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test import Client
from django.urls import reverse
from spreadsheet_files import PRICE_DATABASE_HEADER, xlsx

from pricing.models import PriceSurvey
from procurement import import_views
from procurement.models import Procurement, RequestedItem

pytestmark = pytest.mark.django_db

PAPER = ("", "", "Papel A4", "", "Papel A4 branco, 75 g/m²", 30000, "Pacotes")
PEN = ("", "", "Caneta", "", "Caneta azul, ponta média", 12.5, "Cx")
WRONG_UNIT = ("", "", "Lápis", "", "Lápis preto nº 2", 40, "Fardinho")
NO_QUANTITY = ("", "", "Borracha", "", "Borracha branca", "", "UN")


@pytest.fixture
def procurement():
    return Procurement.objects.create(title="Processo fictício de importação")


def _upload(client, procurement, *rows, name="itens.xlsx", content=None):
    data = content if content is not None else xlsx([PRICE_DATABASE_HEADER, *rows])
    return client.post(
        reverse("procurement:item_import", args=[procurement.id]),
        {"spreadsheet": SimpleUploadedFile(name, data)},
    )


def _payload(html: str) -> str:
    return re.search(r'name="payload" value="([^"]+)"', html).group(1)


class _FormFields(HTMLParser):
    """What the browser would send for the import form as it is on the page."""

    def __init__(self, html: str) -> None:
        super().__init__()
        self.fields: dict[str, str] = {}
        self._open: str | None = None
        form = re.search(r'<form id="import-form".*?</form>', html, re.S)
        self.feed(form.group(0))

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        name = attributes.get("name")
        if tag == "input" and name:
            if attributes.get("type") != "checkbox" or "checked" in attributes:
                self.fields[name] = attributes.get("value") or ""
        elif tag in ("textarea", "select") and name:
            self.fields[name] = ""
            self._open = name
        elif tag == "option" and "selected" in attributes:
            self.fields[self._open] = attributes.get("value") or ""

    def handle_data(self, data):
        if self._open and self.get_starttag_text().startswith("<textarea"):
            # The browser drops the line break that Django writes after the opening tag.
            self.fields[self._open] += data.removeprefix("\n")

    def handle_endtag(self, tag):
        if tag in ("textarea", "select"):
            self._open = None


def _submit(client, procurement, html, **typed):
    """Submit the page as the browser does, after typing over some of its fields."""
    return client.post(
        reverse("procurement:item_import_confirm", args=[procurement.id]),
        {**_FormFields(html).fields, **typed},
    )


def _confirm(client, procurement, payload, **fields):
    return client.post(
        reverse("procurement:item_import_confirm", args=[procurement.id]),
        {"payload": payload, **fields},
    )


def _saved(procurement):
    return list(
        RequestedItem.objects.filter(procurement=procurement).values_list(
            "short_description", "description", "quantity", "unit"
        )
    )


def test_the_process_page_offers_the_import(client, procurement):
    html = client.get(reverse("procurement:detail", args=[procurement.id])).content.decode()

    form = re.search(r'<details id="import-items".*?</details>', html, re.S).group(0)
    assert 'enctype="multipart/form-data"' in form
    assert 'accept=".xlsx,.csv"' in form
    assert reverse("procurement:item_import", args=[procurement.id]) in form
    assert "Preencha o primeiro abaixo ou importe uma planilha." in html


def test_reading_the_file_saves_nothing_and_shows_every_item(client, procurement):
    html = _upload(client, procurement, PAPER, PEN).content.decode()

    assert _saved(procurement) == []
    assert "Papel A4 branco, 75 g/m²" in html
    assert "30.000" in html
    assert "12,5" in html
    # The unit the system understood stands beside the one the spreadsheet has.
    assert "na planilha: Cx" in html
    assert "Importar 2 itens" in html
    # Which column was read is said, because a spreadsheet may have several that look right.
    assert "Quantidade: coluna “Quantidade”" in html
    assert "Descrição: coluna “Descrição completa”" in html


def test_confirming_saves_the_items_in_the_order_of_the_file(client, procurement):
    payload = _payload(_upload(client, procurement, PAPER, PEN).content.decode())

    response = _confirm(client, procurement, payload)

    assert response.status_code == 302
    assert response.url == reverse("procurement:detail", args=[procurement.id]) + "#items"
    assert _saved(procurement) == [
        ("Papel A4", "Papel A4 branco, 75 g/m²", Decimal("30000"), "CAT:PCT"),
        ("Caneta", "Caneta azul, ponta média", Decimal("12.5"), "CAT:CX"),
    ]


def test_a_second_click_on_import_does_not_save_twice(client, procurement):
    payload = _payload(_upload(client, procurement, PAPER, PEN).content.decode())

    _confirm(client, procurement, payload)
    again = _confirm(client, procurement, payload)

    assert again.status_code == 302
    assert len(_saved(procurement)) == 2


@pytest.mark.django_db(transaction=True)
def test_two_clicks_at_the_same_time_save_the_items_once(client, procurement, monkeypatch):
    """Both requests read the process before either of them saves, as a fast double click does."""
    payload = _payload(_upload(client, procurement, PAPER, PEN).content.decode())
    both_have_read = threading.Barrier(2, timeout=10)
    real = import_views.repository.get_procurement

    def read_together(procurement_id):
        found = real(procurement_id)
        both_have_read.wait()
        return found

    monkeypatch.setattr(import_views.repository, "get_procurement", read_together)
    codes = []

    def click():
        try:
            codes.append(_confirm(Client(), procurement, payload).status_code)
        finally:
            connection.close()

    clicks = [threading.Thread(target=click) for _ in range(2)]
    for thread in clicks:
        thread.start()
    for thread in clicks:
        thread.join(timeout=20)

    assert codes == [302, 302]
    assert len(_saved(procurement)) == 2


def test_an_item_typed_meanwhile_is_not_taken_for_the_import(client, procurement):
    """The number of items matches what an import that already happened would give."""
    payload = _payload(_upload(client, procurement, PAPER).content.decode())
    RequestedItem.objects.create(
        procurement=procurement, description="Outro", quantity=1, unit="CAT:UN"
    )

    html = _confirm(client, procurement, payload).content.decode()

    assert "mudaram enquanto" in html
    assert "pode já estar na lista" in html
    assert len(_saved(procurement)) == 1


def test_a_second_tab_with_another_file_of_the_same_size_is_not_lost(client, procurement):
    first = _payload(_upload(client, procurement, PAPER).content.decode())
    second = _payload(_upload(client, procurement, PEN).content.decode())

    _confirm(client, procurement, first)
    response = _confirm(client, procurement, second)

    assert response.status_code == 200
    assert "mudaram enquanto" in response.content.decode()


def test_items_added_meanwhile_ask_for_a_new_check(client, procurement):
    payload = _payload(_upload(client, procurement, PAPER).content.decode())
    for _ in range(2):
        RequestedItem.objects.create(
            procurement=procurement, description="Outro", quantity=1, unit="CAT:UN"
        )

    html = _confirm(client, procurement, payload).content.decode()

    assert "mudaram enquanto" in html
    assert len(_saved(procurement)) == 2
    _confirm(client, procurement, _payload(html))
    assert len(_saved(procurement)) == 3


def test_a_row_with_a_problem_is_fixed_on_the_screen(client, procurement):
    html = _upload(client, procurement, PAPER, WRONG_UNIT, NO_QUANTITY).content.decode()

    assert "2 linhas precisam de correção" in html
    assert "Fardinho" in html
    assert 'name="row-3-unit"' in html
    assert 'name="row-4-quantity"' in html
    assert 'name="row-2-unit"' not in html

    # Fixing only one of them keeps the page, with what was typed, and saves nothing.
    typed = {"row-3-unit": "CAT:PCT", "row-3-quantity": "45", "row-4-quantity": "dez"}
    html = _submit(client, procurement, html, **typed).content.decode()
    assert _saved(procurement) == []
    assert 'value="dez"' in html
    assert "1 linha precisa de correção" in html

    response = _submit(client, procurement, html, **{"row-4-quantity": "1.200"})
    assert response.status_code == 302
    assert [row[2:] for row in _saved(procurement)] == [
        (Decimal("30000"), "CAT:PCT"),
        (Decimal("45"), "CAT:PCT"),
        (Decimal("1200"), "CAT:UN"),
    ]


def test_a_row_can_be_left_out(client, procurement):
    payload = _payload(_upload(client, procurement, PAPER, NO_QUANTITY).content.decode())

    response = _confirm(client, procurement, payload, **{"row-3-skip": "on"})

    assert response.status_code == 302
    assert len(_saved(procurement)) == 1


def test_a_row_left_out_stays_out_while_another_is_fixed(client, procurement):
    html = _upload(client, procurement, PAPER, NO_QUANTITY, WRONG_UNIT).content.decode()

    html = _submit(
        client, procurement, html, **{"row-3-quantity": "5", "row-3-skip": "on"}
    ).content.decode()
    assert "1 linha precisa de correção" in html
    assert re.search(r'name="row-3-skip"[^>]* checked', html)

    response = _submit(client, procurement, html, **{"row-4-unit": "CAT:UN"})
    assert response.status_code == 302
    assert [row[0] for row in _saved(procurement)] == ["Papel A4", "Lápis"]


def test_leaving_every_row_out_imports_nothing_and_says_so(client, procurement):
    payload = _payload(_upload(client, procurement, NO_QUANTITY).content.decode())

    response = _confirm(client, procurement, payload, **{"row-2-skip": "on"})

    assert response.status_code == 200
    assert "Nenhum item para importar" in response.content.decode()


def test_a_file_that_cannot_be_read_says_why_on_the_process_page(client, procurement):
    response = _upload(client, procurement, name="itens.xls", content=b"\xd0\xcf")

    html = response.content.decode()
    section = re.search(r'<details id="import-items".*?</details>', html, re.S).group(0)
    assert "Salve a planilha como Excel (.xlsx) ou CSV" in section
    assert re.match(r'<details id="import-items"[^>]* open', section)
    # The page opens at its top, so the answer has to land on the section.
    address = reverse("procurement:item_import", args=[procurement.id])
    assert f'action="{address}#import-items"' in section
    assert 'role="alert"' in section
    assert _saved(procurement) == []


def test_no_file_chosen_says_so(client, procurement):
    response = client.post(reverse("procurement:item_import", args=[procurement.id]))

    assert "Escolha o arquivo da planilha" in response.content.decode()


def test_a_changed_payload_or_one_of_another_process_is_refused(client, procurement):
    payload = _payload(_upload(client, procurement, PAPER).content.decode())
    other = Procurement.objects.create(title="Outro processo")

    for target, sent in ((procurement, payload[:-2] + "xx"), (procurement, ""), (other, payload)):
        response = _confirm(client, target, sent)
        assert response.status_code == 200
        assert "Envie a planilha de novo" in response.content.decode()
        assert _saved(target) == []


def test_a_demonstration_process_refuses_the_import(client):
    demo = Procurement.objects.create(title="Demonstração", is_demo=True)

    html = client.get(reverse("procurement:detail", args=[demo.id])).content.decode()
    assert "import-items" not in html
    assert _upload(client, demo, PAPER).status_code == 403
    assert _confirm(client, demo, "x").status_code == 403


def test_the_addresses_only_answer_to_a_form(client, procurement):
    for name in ("item_import", "item_import_confirm"):
        response = client.get(reverse(f"procurement:{name}", args=[procurement.id]))
        assert response.status_code == 302
        assert response.url == (
            reverse("procurement:detail", args=[procurement.id]) + "#import-items"
        )
        assert client.get(reverse(f"procurement:{name}", args=[999999])).status_code == 404


def test_text_from_the_file_is_escaped(client, procurement):
    row = ("", "", "<script>alert(1)</script>", "", "<img src=x onerror=1>", "", "UN")

    html = _upload(client, procurement, PAPER, row).content.decode()

    assert "<script>alert(1)" not in html
    assert "<img src=x" not in html


def test_importing_after_the_research_was_closed_follows_the_rule_of_a_new_item(
    client, procurement
):
    """The import takes the same lock as the single item, so closing never misses the new rows."""
    PriceSurvey.record_started(procurement)
    payload = _payload(_upload(client, procurement, PAPER).content.decode())

    assert _confirm(client, procurement, payload).status_code == 302
    html = client.get(reverse("procurement:detail", args=[procurement.id])).content.decode()
    assert "a pesquisar" in html


def test_a_whole_list_with_an_unknown_unit_can_be_fixed_at_once(client, procurement):
    rows = [("", "", f"Item {n}", "", f"Descrição {n}", n, "Fardinho") for n in range(1, 401)]
    html = _upload(client, procurement, *rows).content.decode()

    response = _submit(
        client, procurement, html, **{f"row-{line}-unit": "CAT:UN" for line in range(2, 402)}
    )

    assert response.status_code == 302
    assert len(_saved(procurement)) == 400


def test_the_page_says_which_sheet_was_read_and_that_rows_were_hidden(client, procurement):
    content = xlsx([PRICE_DATABASE_HEADER, PAPER, PEN], names=("Itens da SEMED",), hidden_rows=(3,))

    html = _upload(client, procurement, content=content).content.decode()

    assert "aba “Itens da SEMED”" in html
    assert "1 linha estava oculta na planilha" in html


def test_five_hundred_items_fit_in_one_import(client, procurement):
    rows = [
        ("", "", f"Item {n}", "", f"Descrição do item {n} " * 12, n, "UN") for n in range(1, 501)
    ]

    html = _upload(client, procurement, *rows).content.decode()
    payload = _payload(html)

    # The server refuses requests above one mebibyte.
    assert len(payload) < 500_000
    assert _confirm(client, procurement, payload).status_code == 302
    assert len(_saved(procurement)) == 500
