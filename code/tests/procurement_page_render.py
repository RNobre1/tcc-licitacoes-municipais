"""Shared rendering helpers and stubs for the procurement detail page tests."""

import re
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from django.template.loader import render_to_string
from django.test import RequestFactory

TEMPLATES = Path(__file__).resolve().parents[1] / "procurement" / "templates" / "procurement"
STATIC_CSS = Path(__file__).resolve().parents[1] / "static" / "css" / "app.css"


@dataclass(frozen=True)
class ItemStub:
    id: int
    description: str
    short_description: str
    quantity: Decimal
    unit: str
    requesting_department: str


@dataclass(frozen=True)
class ProcurementStub:
    id: int
    title: str
    items: tuple[ItemStub, ...] = ()
    is_demo: bool = False


def _item(
    pk: int = 101,
    description: str = "Projetor multimídia de 3000 lúmens",
    short_description: str = "Projetor multimídia",
    department: str = "Secretaria Municipal de Educação",
) -> ItemStub:
    return ItemStub(
        id=pk,
        description=description,
        short_description=short_description,
        quantity=Decimal("2"),
        unit="unidade",
        requesting_department=department,
    )


def _render_detail(procurement: ProcurementStub, **context) -> str:
    defaults = {
        "item_form": None,
        "price_survey": None,
        "estimation_method_choices": (),
        "survey_pending_labels": (),
        "item_summaries": {},
        "can_close_survey": False,
        "quotation_map": {},
    }
    defaults.update(context)
    request = RequestFactory().get(f"/procurements/{procurement.id}/")
    return render_to_string(
        "procurement/procurement_detail.html",
        {"procurement": procurement, **defaults},
        request=request,
    )


def _position(rendered: str, marker: str) -> int:
    index = rendered.find(marker)
    assert index != -1, f"missing {marker!r} in rendered page"
    return index


def _table_body(rendered: str) -> str:
    match = re.search(r'<table id="items">.*?<tbody>(.*?)</tbody>', rendered, re.S)
    assert match is not None, "items table with id='items' not rendered"
    return match.group(1)


def _first_row(rendered: str) -> str:
    match = re.search(r"<tr[^>]*>(.*?)</tr>", _table_body(rendered), re.S)
    assert match is not None
    return match.group(0)


def _css_rules() -> list[tuple[str, str]]:
    css = re.sub(r"/\*.*?\*/", "", STATIC_CSS.read_text(encoding="utf-8"), flags=re.DOTALL)
    return [
        (prelude.strip(), body.strip())
        for prelude, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css)
    ]
