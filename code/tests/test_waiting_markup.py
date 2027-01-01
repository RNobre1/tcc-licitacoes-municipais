"""The markup that tells waiting.js which waits to show: one source for the messages, and the pages.

The behaviour in a real browser is checked there; this file pins what the server renders.
"""

import re
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import pytest
from django.template.loader import render_to_string
from django.urls import reverse

from pricing import views
from procurement.models import Procurement, RequestedItem

pytestmark = pytest.mark.django_db

CODE_DIR = Path(__file__).resolve().parent.parent
TEMPLATES = CODE_DIR / "pricing" / "templates", CODE_DIR / "procurement" / "templates"
WAITING_JS = CODE_DIR / "static" / "js" / "waiting.js"


@pytest.fixture
def procurement_with_item():
    proc = Procurement.objects.create(title="Processo sintético de espera")
    item = RequestedItem.objects.create(
        procurement=proc,
        short_description="Farinha de mandioca",
        description="Farinha de mandioca torrada, pacote de 1 kg",
        quantity=Decimal("10"),
        unit="CAT:PCT",
    )
    return proc, item


def _messages_of_waiting_js() -> set[str]:
    source = WAITING_JS.read_text(encoding="utf-8")
    messages = source.split("var MESSAGES = {", 1)[1].split("var GAVE_UP", 1)[0]
    return set(re.findall(r'^\s{8}"?([\w-]+)"?: \{', messages, flags=re.MULTILINE))


def _kinds_in_templates() -> set[str]:
    kinds: set[str] = set()
    for folder in TEMPLATES:
        for path in folder.rglob("*.html"):
            kinds.update(re.findall(r'data-waiting="([\w-]+)"', path.read_text(encoding="utf-8")))
    return kinds


def test_every_kind_used_in_a_template_has_its_message_in_waiting_js():
    kinds = _kinds_in_templates()

    assert kinds, "no page marks a wait"
    assert kinds <= _messages_of_waiting_js(), kinds - _messages_of_waiting_js()


def test_the_base_page_loads_waiting_js_on_every_page():
    base = (CODE_DIR / "templates" / "base.html").read_text(encoding="utf-8")

    assert "js/waiting.js" in base


def test_the_search_form_and_its_links_say_they_wait(
    logged_in_client, procurement_with_item, monkeypatch
):
    _, item = procurement_with_item
    monkeypatch.setattr(views, "search_function", lambda query, date_window, limit: [])

    html = logged_in_client.get(
        reverse("pricing:screening", args=[item.id]), {"query": "resma papel"}
    ).content.decode()

    assert re.search(r'<form method="get" action="[^"]*"[^>]*data-waiting="search"', html)
    assert re.search(r'<a href="[^"]*" data-waiting="search">Voltar ao texto do item</a>', html)


def test_the_procurement_page_marks_the_links_and_forms_that_send_the_person_elsewhere(
    logged_in_client, procurement_with_item
):
    proc, item = procurement_with_item

    html = logged_in_client.get(reverse("procurement:detail", args=[proc.id])).content.decode()

    assert re.search(r'<a href="[^"]*screening/"[^>]*data-waiting="item"', html)
    assert 'data-waiting="import-read"' in html
    assert 'data-waiting="survey"' in html


def test_a_decision_button_is_never_disabled():
    html = render_to_string(
        "pricing/_candidate_decision_content.html",
        {
            "candidate": SimpleNamespace(id=7),
            "decision": None,
            "expected_price": None,
            "current_query": None,
            "is_item_text": True,
            "item_id": 3,
        },
    )

    buttons = re.findall(r'<button[^>]*name="decision"[^>]*>', html)
    assert len(buttons) == 2
    assert all("disabled" not in button for button in buttons)
