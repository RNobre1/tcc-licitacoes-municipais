"""Procurement detail page: the items table (columns, item cell, situation, actions)."""

import re
from decimal import Decimal
from types import SimpleNamespace

from procurement_page_render import (
    ProcurementStub,
    _css_rules,
    _first_row,
    _item,
    _render_detail,
)


def test_items_table_has_its_columns_in_the_agreed_order():
    procurement = ProcurementStub(id=1, title="Material de expediente", items=(_item(),))
    flat = " ".join(_render_detail(procurement).split())

    thead = re.search(r"<thead>(.*?)</thead>", flat)
    assert thead is not None
    headers = [
        re.sub(r"<[^>]+>", "", cell).strip()
        for cell in re.findall(r"<th[^>]*>.*?</th>", thead.group(1))
    ]
    assert headers == [
        "Nº",
        "Item",
        "Quantidade",
        "Valor estimado",
        "Situação",
        "Ações",
    ]


def test_items_table_headers_declare_column_scope():
    procurement = ProcurementStub(id=1, title="Material de expediente", items=(_item(),))
    thead = re.search(r"<thead>(.*?)</thead>", _render_detail(procurement), re.S).group(1)
    headers = re.findall(r"<th\b[^>]*>", thead)

    assert len(headers) == 6
    assert all('scope="col"' in header for header in headers)


def test_item_name_is_bold_and_description_follows_without_repeating_the_name():
    item = _item(
        description="Projetor multimídia de 3000 lúmens",
        short_description="Projetor multimídia",
    )
    row = _first_row(_render_detail(ProcurementStub(id=1, title="Processo", items=(item,))))

    assert '<strong class="item-name">Projetor multimídia</strong>' in row
    visible_description = re.search(r'<span class="item-description"[^>]*>(.*?)</span>', row, re.S)
    assert visible_description is not None
    assert "de 3000 lúmens" in visible_description.group(1)
    assert "Projetor multimídia" not in visible_description.group(1)


def test_item_full_description_stays_in_title_attribute_of_the_item_cell():
    description = "Projetor multimídia de 3000 lúmens"
    row = _first_row(
        _render_detail(
            ProcurementStub(id=1, title="Processo", items=(_item(description=description),))
        )
    )

    assert f'title="{description}"' in row


def test_description_equal_to_name_ignoring_case_and_spaces_is_not_repeated():
    item = _item(description="  papel   SULFITE a4 ", short_description="Papel sulfite A4")
    row = _first_row(_render_detail(ProcurementStub(id=1, title="Processo", items=(item,))))

    assert '<strong class="item-name">Papel sulfite A4</strong>' in row
    assert 'class="item-description"' not in row


def test_item_without_name_shows_only_the_description():
    item = _item(description="Caneta esferográfica azul", short_description="")
    row = _first_row(_render_detail(ProcurementStub(id=1, title="Processo", items=(item,))))

    assert 'class="item-name"' not in row
    assert "Caneta esferográfica azul" in row


def test_requesting_department_is_small_text_in_the_item_cell_only_when_present():
    with_department = _first_row(
        _render_detail(ProcurementStub(id=1, title="Processo", items=(_item(department="Saúde"),)))
    )
    without_department = _first_row(
        _render_detail(ProcurementStub(id=1, title="Processo", items=(_item(department=""),)))
    )

    cell = re.search(r'<td class="item-cell"[^>]*>(.*?)</td>', with_department, re.S)
    assert cell is not None
    assert 'class="item-department"' in cell.group(1)
    assert "Saúde" in cell.group(1)
    assert 'class="item-department"' not in without_department


def test_each_pending_label_takes_a_line_of_its_own():
    summary = SimpleNamespace(
        estimated_value=Decimal("20.00"),
        pending_labels=("Método não escolhido", "Nenhum preço no cálculo"),
    )
    rendered = _render_detail(
        ProcurementStub(id=1, title="Processo", items=(_item(),)),
        item_summaries={101: summary},
    )
    flat = " ".join(rendered.split())

    assert "<span>Método não escolhido</span><span>Nenhum preço no cálculo</span>" in flat
    assert "·" not in flat


def test_estimated_value_uses_brazilian_thousands_separators():
    summary = SimpleNamespace(estimated_value=Decimal("1234567.89"), pending_labels=())
    row = _first_row(
        _render_detail(
            ProcurementStub(id=1, title="Processo", items=(_item(),)),
            item_summaries={101: summary},
        )
    )

    assert "R$ 1.234.567,89" in row


def test_actions_cell_wraps_a_flex_div_with_the_prices_first_then_editar_and_remover():
    row = _first_row(_render_detail(ProcurementStub(id=1, title="Processo", items=(_item(),))))

    assert '<td class="row-actions">' not in row
    container = re.search(
        r'<td class="col-actions">\s*<div class="row-actions">(.*?)</div>\s*</td>', row, re.S
    )
    assert container is not None
    labels = [
        re.sub(r"<[^>]+>", "", link).strip()
        for link in re.findall(r"<a\s[^>]*>.*?</a>", container.group(1), re.S)
    ]
    assert labels == ["Escolher preços", "Editar", "Remover"]


def test_prices_link_stands_out_until_the_item_has_a_value_and_names_its_item():
    items = (_item(pk=101), _item(pk=102, description="Bebedouro", short_description=""))
    done = SimpleNamespace(estimated_value=Decimal("20.00"), price_count=3, pending_labels=())
    rendered = _render_detail(
        ProcurementStub(id=1, title="Processo", items=items), item_summaries={101: done}
    )

    first, second = re.findall(r"<a\s[^>]*>\s*(?:Escolher|Rever) preços\s*</a>", rendered)
    assert 'aria-label="Rever preços do item 1"' in first
    assert "btn-outline" in first
    assert 'aria-label="Escolher preços do item 2"' in second
    assert "btn-primary" in second


def test_each_item_row_has_an_anchor_id_with_its_primary_key():
    rendered = _render_detail(
        ProcurementStub(id=1, title="Processo", items=(_item(pk=101), _item(pk=205)))
    )

    assert '<tr id="item-101">' in rendered
    assert '<tr id="item-205">' in rendered


def test_demo_process_keeps_the_prices_link_and_hides_edit_and_remove():
    demo = ProcurementStub(id=1, title="Processo de demonstração", items=(_item(),), is_demo=True)
    rendered = _render_detail(demo)

    assert re.search(r"<a\s[^>]*>\s*Escolher preços\s*</a>", rendered)
    assert ">Editar</a>" not in rendered
    assert ">Remover</a>" not in rendered
    assert "Adicionar item" not in rendered


def test_items_sheet_clamps_each_description_to_two_lines():
    rules = [
        body
        for prelude, body in _css_rules()
        if ".items-sheet" in prelude and ".item-description" in prelude
    ]
    assert rules, "no .items-sheet rule styles .item-description"
    assert any(re.search(r"-webkit-line-clamp:\s*2\b", body) for body in rules)
    assert any(re.search(r"(?<!-webkit-)line-clamp:\s*2\b", body) for body in rules)


def test_items_sheet_keeps_digits_of_money_and_quantity_on_one_line():
    rules = [
        body for prelude, body in _css_rules() if ".items-sheet" in prelude and ".num" in prelude
    ]
    assert any("white-space: nowrap" in body for body in rules)


def test_target_item_row_is_highlighted_and_scrolled_below_the_page_margin():
    highlight = [
        body for prelude, body in _css_rules() if ":target" in prelude and "items-sheet" in prelude
    ]
    assert any("background-color" in body for body in highlight)

    margin = [
        body for prelude, body in _css_rules() if 'id^="item-"' in prelude or "#items" in prelude
    ]
    assert any("scroll-margin-top" in body for body in margin)
