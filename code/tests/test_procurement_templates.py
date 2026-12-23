import re
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

import pytest
from django.conf import settings
from django.template.loader import render_to_string
from django.test import RequestFactory
from django.urls import reverse


@dataclass(frozen=True)
class ItemStub:
    id: int
    description: str
    quantity: Decimal
    unit: str
    requesting_department: str
    short_description: str = ""


@dataclass(frozen=True)
class ProcurementStub:
    id: int
    title: str
    items: tuple[ItemStub, ...] = ()


pytestmark = pytest.mark.urls("tests.urls")


def _render_home() -> str:
    request = RequestFactory().get("/")
    return render_to_string("procurement/home.html", request=request)


def _render_procurement_list(procurements: list[ProcurementStub]) -> str:
    request = RequestFactory().get("/procurements/")
    return render_to_string(
        "procurement/procurement_list.html",
        {"procurements": procurements},
        request=request,
    )


def _render_procurement_detail(procurement: ProcurementStub) -> str:
    request = RequestFactory().get(f"/procurements/{procurement.id}/")
    return render_to_string(
        "procurement/procurement_detail.html",
        {"procurement": procurement},
        request=request,
    )


def test_home_renders_link_to_procurement_list():
    rendered = _render_home()
    list_url = reverse("procurement:list")
    assert re.search(
        rf'<a\s+[^>]*href="{re.escape(list_url)}"[^>]*>\s*Ver processos\s*</a>',
        rendered,
    )


def test_procurement_list_extends_base_and_sets_the_page_title():
    rendered = _render_procurement_list([])
    assert f"<title>Processos de contratação — {settings.SYSTEM_NAME}</title>" in rendered


def test_procurement_list_renders_each_title():
    p1 = ProcurementStub(id=1, title="Aquisição de merenda escolar")
    p2 = ProcurementStub(id=2, title="Reforma da Unidade Básica de Saúde")
    rendered = _render_procurement_list([p1, p2])

    assert "Aquisição de merenda escolar" in rendered
    assert "Reforma da Unidade Básica de Saúde" in rendered
    assert "Nenhum processo de contratação encontrado." not in rendered


def test_procurement_list_links_each_procurement_to_detail():
    p1 = ProcurementStub(id=7, title="Aquisição de merenda escolar")
    p2 = ProcurementStub(id=3, title="Reforma da Unidade Básica de Saúde")
    rendered = _render_procurement_list([p1, p2])

    assert 'href="/procurements/7/"' in rendered
    assert 'href="/procurements/3/"' in rendered


def test_procurement_list_renders_empty_message_when_no_procurements():
    rendered = _render_procurement_list([])

    assert "Nenhum processo de contratação encontrado." in rendered


def test_procurement_detail_extends_base_and_sets_the_page_title():
    procurement = ProcurementStub(id=1, title="Material de expediente")
    rendered = _render_procurement_detail(procurement)
    assert f"<title>Material de expediente — {settings.SYSTEM_NAME}</title>" in rendered


def test_procurement_detail_renders_title_in_h1():
    procurement = ProcurementStub(id=1, title="Aquisição de merenda escolar")
    rendered = _render_procurement_detail(procurement)

    assert "<h1>Aquisição de merenda escolar</h1>" in rendered


def test_procurement_detail_renders_all_item_fields_in_table():
    item1 = ItemStub(
        id=101,
        description="Resma de papel A4",
        quantity=Decimal("50"),
        unit="pacote",
        requesting_department="Secretaria Municipal de Educação",
    )
    item2 = ItemStub(
        id=102,
        description="Caneta esferográfica azul",
        quantity=Decimal("200"),
        unit="caixa",
        requesting_department="Secretaria Municipal de Saúde",
    )
    procurement = ProcurementStub(
        id=1,
        title="Material de expediente",
        items=(item1, item2),
    )
    rendered = _render_procurement_detail(procurement)

    assert '<table id="items">' in rendered
    flat = " ".join(rendered.split())
    assert (
        '<th scope="col">Item</th> <th scope="col" class="col-quantity">Quantidade</th> '
        '<th scope="col">Unidade</th>' in flat
    )
    for item in (item1, item2):
        assert f'<td class="item-cell" title="{item.description}">' in flat
        assert (
            f'<span class="item-description item-description-only">{item.description}</span>'
            in flat
        )
        assert f'<span class="item-department">{item.requesting_department}</span>' in flat
        assert f'<td class="col-quantity">{item.quantity}</td>' in flat
        assert f"<td>{item.unit}</td>" in flat


def test_procurement_detail_renders_back_link_to_list():
    procurement = ProcurementStub(id=1, title="Material de expediente")
    rendered = _render_procurement_detail(procurement)

    assert 'href="/procurements/"' in rendered


def test_procurement_detail_has_no_separate_prices_column():
    procurement = ProcurementStub(id=1, title="Material de expediente")
    rendered = _render_procurement_detail(procurement)

    assert '<th scope="col">Preços</th>' not in rendered


def test_procurement_detail_links_each_item_to_screening():
    item1 = ItemStub(
        id=101,
        description="Resma de papel A4",
        quantity=Decimal("50"),
        unit="pacote",
        requesting_department="Secretaria Municipal de Educação",
    )
    item2 = ItemStub(
        id=102,
        description="Caneta esferográfica azul",
        quantity=Decimal("200"),
        unit="caixa",
        requesting_department="Secretaria Municipal de Saúde",
    )
    procurement = ProcurementStub(
        id=1,
        title="Material de expediente",
        items=(item1, item2),
    )
    rendered = _render_procurement_detail(procurement)

    for item in (item1, item2):
        screening_url = reverse("pricing:screening", args=[item.id])
        assert re.search(
            rf'<a\s+[^>]*href="{re.escape(screening_url)}"[^>]*>\s*Triagem\s*</a>',
            rendered,
        )


def test_procurement_list_renders_table_with_item_counts():
    item = ItemStub(
        id=101,
        description="Resma de papel A4",
        quantity=Decimal("50"),
        unit="pacote",
        requesting_department="Secretaria Municipal de Educação",
    )
    p = ProcurementStub(id=7, title="Aquisição de merenda escolar", items=(item,))
    rendered = _render_procurement_list([p])
    assert "<table>" in rendered
    assert "<th>Itens</th>" in rendered
    assert "<td>1</td>" in rendered


def test_procurement_detail_formats_item_quantity_with_format_decimal():
    item_int = ItemStub(
        id=101,
        description="Resma de papel A4",
        quantity=Decimal("50.0000"),
        unit="pacote",
        requesting_department="Secretaria Municipal de Educação",
    )
    item_micro = ItemStub(
        id=102,
        description="Reagente laboratorial",
        quantity=Decimal("0.0450"),
        unit="litro",
        requesting_department="Secretaria Municipal de Saúde",
    )
    procurement = ProcurementStub(
        id=1,
        title="Material de expediente",
        items=(item_int, item_micro),
    )
    rendered = _render_procurement_detail(procurement)

    assert '<td class="col-quantity">50</td>' in rendered
    assert "50,0000" not in rendered
    assert '<td class="col-quantity">0,0450</td>' in rendered


def test_procurement_detail_groups_thousands_in_item_quantity():
    item = ItemStub(
        id=103,
        description="Papel sulfite A4",
        quantity=Decimal("1267.5000"),
        unit="pacote",
        requesting_department="Secretaria Municipal de Administração",
    )
    procurement = ProcurementStub(id=2, title="Material de expediente", items=(item,))
    rendered = _render_procurement_detail(procurement)

    assert '<td class="col-quantity">1.267,50</td>' in rendered


def test_d2_procurement_detail_renders_item_ordinal_number_column():
    item1 = ItemStub(
        id=101,
        description="Resma de papel A4",
        quantity=Decimal("50"),
        unit="pacote",
        requesting_department="Secretaria Municipal de Educação",
    )
    item2 = ItemStub(
        id=105,
        description="Caneta esferográfica azul",
        quantity=Decimal("200"),
        unit="caixa",
        requesting_department="Secretaria Municipal de Saúde",
    )
    procurement = ProcurementStub(
        id=1,
        title="Material de expediente",
        items=(item1, item2),
    )
    rendered = _render_procurement_detail(procurement)
    flat = " ".join(rendered.split())
    assert '<tr> <th scope="col">Nº</th> <th scope="col">Item</th>' in flat
    assert '<td>1</td> <td class="item-cell" title="Resma de papel A4">' in flat
    assert '<td>2</td> <td class="item-cell" title="Caneta esferográfica azul">' in flat


def test_procurement_detail_marks_quantity_header_and_cells_with_col_quantity_class():
    item = ItemStub(
        id=101,
        description="Resma de papel A4",
        quantity=Decimal("50"),
        unit="pacote",
        requesting_department="Secretaria Municipal de Educação",
    )
    procurement = ProcurementStub(id=1, title="Material de expediente", items=(item,))
    flat = " ".join(_render_procurement_detail(procurement).split())

    assert '<th scope="col" class="col-quantity">Quantidade</th>' in flat
    assert '<td class="col-quantity">50</td>' in flat


def _app_css_rules() -> list[tuple[str, str]]:
    css_path = Path(__file__).resolve().parents[1] / "static" / "css" / "app.css"
    css = re.sub(r"/\*.*?\*/", "", css_path.read_text(encoding="utf-8"), flags=re.DOTALL)
    return [
        (prelude.strip(), body.strip())
        for prelude, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css)
    ]


def test_items_sheet_rules_do_not_select_columns_by_position():
    for prelude, _body in _app_css_rules():
        for selector in prelude.split(","):
            if ".items-sheet" in selector:
                assert "nth-" not in selector, selector


def test_quantity_column_is_styled_by_its_class_inside_items_sheet():
    styled = [
        body
        for prelude, body in _app_css_rules()
        if ".items-sheet" in prelude and ".col-quantity" in prelude
    ]
    assert styled, "no .items-sheet rule styles the .col-quantity class"
    assert any("text-align: right" in body for body in styled)


def test_no_template_or_script_selects_table_columns_by_position():
    code_root = Path(__file__).resolve().parents[1]
    offenders = []
    for path in code_root.rglob("*"):
        if path.suffix not in {".html", ".js"} or "vendor" in path.parts or ".venv" in path.parts:
            continue
        if re.search(r":nth-(child|of-type)|cells\[\d\]", path.read_text(encoding="utf-8")):
            offenders.append(str(path.relative_to(code_root)))
    assert offenders == []
