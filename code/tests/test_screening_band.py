"""The header of the price screening: one line for the item, the words, then the filters.

What the server renders is checked here; the behaviour in a browser is checked in the browser
harness. Everything must be visible and usable without JavaScript: the description is in the
HTML, not hidden, and the title is a heading that is never removed.
"""

import re
from decimal import Decimal

import pytest
from django.urls import reverse

from pricing import views
from procurement.models import Procurement, RequestedItem

pytestmark = pytest.mark.django_db

LONG_TITLE = "FARINHA DE MANDIOCA TORRADA TIPO 1 " * 7 + "ATÉ O FIM"
SPECIFICATION = "Embalagem plástica transparente, com rótulo, lote e validade. " * 8


@pytest.fixture
def item():
    proc = Procurement.objects.create(title="Processo sintético da triagem")
    return RequestedItem.objects.create(
        procurement=proc,
        short_description=LONG_TITLE,
        description=LONG_TITLE + " " + SPECIFICATION,
        quantity=Decimal("12000"),
        unit="CAT:PCT",
    )


@pytest.fixture(autouse=True)
def no_candidates(monkeypatch):
    monkeypatch.setattr(views, "search_function", lambda query, date_window, limit: [])


def _screen(client, item, params=None) -> str:
    return client.get(reverse("pricing:screening", args=[item.id]), params or {}).content.decode()


def _band(html: str) -> str:
    return html.split('<header class="site-header">', 1)[1].split("</header>", 1)[0]


def test_the_band_is_three_strips_in_order_then_the_notices(logged_in_client, item):
    band = _band(_screen(logged_in_client, item))

    markers = [
        'class="band-back"',
        '<h1 class="band-title"',
        'class="band-facts"',
        "data-description-toggle",
        'id="band-description"',
        'id="query"',
        'name="expected_price"',
        ">Buscar</button>",
        'name="place"',
        'name="unit"',
        'name="price_min"',
        'name="qty_min"',
        'name="awarded_only"',
    ]
    positions = [band.index(marker) for marker in markers]
    assert positions == sorted(positions), list(zip(markers, positions, strict=True))


def test_the_title_is_the_page_heading_in_one_line_with_the_whole_name_in_title(
    logged_in_client, item
):
    band = _band(_screen(logged_in_client, item))

    heading = re.search(r'<h1 class="band-title" title="([^"]+)"', band)
    assert heading is not None
    assert "ATÉ O FIM" in heading.group(1)
    assert "hidden" not in re.search(r"<h1[^>]*>", band).group(0)


def test_the_description_is_in_the_html_and_not_hidden_without_javascript(logged_in_client, item):
    band = _band(_screen(logged_in_client, item))

    description = re.search(r'<div id="band-description"[^>]*>', band).group(0)
    assert "hidden" not in description
    assert "Embalagem plástica transparente" in band


def test_the_description_buttons_say_what_they_control(logged_in_client, item):
    band = _band(_screen(logged_in_client, item))

    open_button = re.search(r"<button[^>]*data-description-toggle[^>]*>", band).group(0)
    assert 'aria-expanded="false"' in open_button
    assert 'aria-controls="band-description"' in open_button
    assert 'type="button"' in open_button
    hide_button = re.search(r"<button[^>]*data-title-toggle[^>]*>", band).group(0)
    assert 'aria-controls="band-title band-description"' in hide_button
    assert 'type="button"' in hide_button
    assert "Ver descrição" in band
    assert "Esconder título" in band
    assert "Mostrar título" in band


def test_the_words_are_a_textarea_tied_to_its_label(logged_in_client, item):
    band = _band(_screen(logged_in_client, item, {"query": "resma <b>A4</b> & cia"}))

    assert '<label for="query">Palavras da busca</label>' in band
    field = re.search(r'<textarea id="query"[^>]*>', band).group(0)
    assert 'name="query"' in field
    assert 'rows="2"' in field
    assert "resma &lt;b&gt;A4&lt;/b&gt; &amp; cia</textarea>" in band
    assert "<b>A4</b>" not in band


def test_the_quantity_fields_have_the_same_care_as_the_price_fields(logged_in_client, item):
    band = _band(_screen(logged_in_client, item))

    for name in ("qty_min", "qty_max"):
        field = re.search(rf'<input[^>]*name="{name}"[^>]*>', band).group(0)
        assert 'autocomplete="off"' in field, name
        assert 'placeholder="qtd."' in field, name
        assert 'inputmode="decimal"' in field, name
    for name in ("price_min", "price_max"):
        field = re.search(rf'<input[^>]*name="{name}"[^>]*>', band).group(0)
        assert 'autocomplete="off"' in field, name


def test_every_field_of_the_band_has_a_label(logged_in_client, item):
    band = _band(_screen(logged_in_client, item))

    for field_id, text in (
        ("query", "Palavras da busca"),
        ("expected_price", "Preço esperado"),
        ("place", "Localidade da compra"),
        ("unit", "Unidade"),
        ("price_min", "Preço de"),
        ("price_max", "até"),
        ("qty_min", "Quantidade de"),
        ("qty_max", "até"),
        ("awarded_only", "Só homologados"),
    ):
        assert f'for="{field_id}"' in band, field_id
        assert text in band, text


def test_the_only_homologated_filter_label_is_the_short_one(logged_in_client, item):
    band = _band(_screen(logged_in_client, item))

    assert "Só homologados" in band
    assert "Somente preços homologados" not in band


def test_the_notices_are_one_block_and_only_when_there_is_something_to_say(logged_in_client, item):
    short = RequestedItem.objects.create(
        procurement=item.procurement,
        short_description="Papel sulfite",
        description="A4 branco, resma com 500 folhas",
        quantity=Decimal("10"),
        unit="CAT:PCT",
    )
    quiet = _band(_screen(logged_in_client, short))
    assert 'class="band-notices"' not in quiet

    loud = _band(_screen(logged_in_client, item, {"query": "papel " * 120}))
    assert loud.count('class="band-notices"') == 1
    notices = loud.split('class="band-notices"', 1)[1].split("</div>", 1)[0]
    assert "A consulta foi limitada a 500 caracteres." in notices
