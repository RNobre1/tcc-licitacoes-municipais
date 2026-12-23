"""Procurement detail page: section order and the survey status line under the title."""

import re
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from django.template.loader import render_to_string
from django.utils.html import strip_tags
from procurement_page_render import (
    TEMPLATES,
    ProcurementStub,
    _item,
    _position,
    _render_detail,
)

from procurement.forms import RequestedItemForm


def test_detail_orders_title_status_items_item_form_survey_and_quotation_map():
    procurement = ProcurementStub(id=1, title="Material de expediente", items=(_item(),))
    rendered = _render_detail(procurement, item_form=RequestedItemForm())

    positions = [
        _position(rendered, "<h1>Material de expediente</h1>"),
        _position(rendered, 'href="#price-survey"'),
        _position(rendered, 'id="items"'),
        _position(rendered, "Adicionar item</h2>"),
        _position(rendered, 'id="price-survey"'),
        _position(rendered, 'id="quotation-map"'),
    ]
    assert positions == sorted(positions)
    assert len(set(positions)) == len(positions)


def test_status_line_under_title_shows_survey_state_and_links_to_both_sections():
    procurement = ProcurementStub(id=1, title="Material de expediente", items=(_item(),))
    rendered = _render_detail(procurement)

    title_end = _position(rendered, "</h1>")
    table_start = _position(rendered, 'id="items"')
    status_line = rendered[title_end:table_start]
    assert "Pesquisa ainda não iniciada" in status_line
    assert re.search(
        r'<a\s+[^>]*href="#price-survey"[^>]*>\s*Método e encerramento\s*</a>', status_line
    )
    assert re.search(r'<a\s+[^>]*href="#quotation-map"[^>]*>\s*Mapa de cotação\s*</a>', status_line)


def test_survey_state_rule_is_one_include_used_by_status_line_and_survey_section():
    partial = TEMPLATES / "_survey_state.html"
    assert partial.exists(), "the survey state texts must live in procurement/_survey_state.html"
    assert "Pesquisa ainda não iniciada" in partial.read_text(encoding="utf-8")

    detail_source = (TEMPLATES / "procurement_detail.html").read_text(encoding="utf-8")
    assert "Pesquisa ainda não iniciada" not in detail_source
    assert detail_source.count('{% include "procurement/_survey_state.html" %}') == 2


@pytest.mark.parametrize(
    ("closed_at", "second_sentence"),
    [(None, "Em andamento"), (datetime(2027, 1, 4, 13, 0, tzinfo=UTC), "Encerrada em")],
)
def test_survey_state_sentences_are_separated_by_a_space(closed_at, second_sentence):
    price_survey = SimpleNamespace(
        started_at=datetime(2027, 1, 3, 13, 0, tzinfo=UTC), closed_at=closed_at
    )
    rendered = render_to_string("procurement/_survey_state.html", {"price_survey": price_survey})

    assert f"). {second_sentence}" in strip_tags(rendered)
