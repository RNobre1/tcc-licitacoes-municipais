import re
from decimal import Decimal
from html import escape

import pytest
from django.core.management import call_command
from django.test import Client
from django.urls import reverse

from ingestion.unit_manifest import UNIT_MANIFEST
from ingestion.units import unit_label_sort_key
from procurement.models import Procurement, RequestedItem

pytestmark = pytest.mark.django_db


def _extract_select_options(html: str, select_name: str) -> list[tuple[str, str]]:
    match = re.search(
        rf'<select[^>]*name="{re.escape(select_name)}"[^>]*>(.*?)</select>',
        html,
        re.S,
    )
    assert match is not None, f"Missing <select name='{select_name}'>"
    return [
        (val, label.strip())
        for val, label in re.findall(
            r'<option[^>]*value="([^"]*)"[^>]*>(.*?)</option>', match.group(1), re.S
        )
    ]


def _assert_has_csrf_and_labels(html: str, expected_labels: list[str]) -> None:
    assert 'name="csrfmiddlewaretoken"' in html
    for label in expected_labels:
        assert re.search(rf"<label\b[^>]*>\s*{re.escape(label)}\s*</label>", html), (
            f"Missing <label>{label}</label>"
        )


def _has_rendered_long_description_warning(html: str, message: str) -> bool:
    return (
        re.search(
            rf'<p class="notice notice-warning[^"]*" data-long-description-warning>\s*'
            rf"<small>{re.escape(escape(message))}</small>\s*</p>",
            html,
        )
        is not None
    )


def test_procurement_list_shows_new_process_action_and_demo_tag_only_on_demo(client):
    call_command("load_demo_procurements")
    real_proc = Procurement.objects.create(title="Processo real de limpeza", is_demo=False)

    response = client.get(reverse("procurement:list"))
    assert response.status_code == 200
    html = response.content.decode()

    create_url = reverse("procurement:create")
    assert re.search(
        rf'<a\s+[^>]*href="{re.escape(create_url)}"[^>]*>\s*Novo processo\s*</a>',
        html,
    )

    rows = re.findall(r"<tr>(.*?)</tr>", html, re.S)
    demo_rows = [r for r in rows if 'href="/procurements/1/"' in r]
    real_rows = [r for r in rows if f'href="/procurements/{real_proc.id}/"' in r]
    assert len(demo_rows) == 1
    assert len(real_rows) == 1
    assert "Demonstração" in demo_rows[0]
    assert "Demonstração" not in real_rows[0]


def test_create_procurement_get_and_post_redirect_get(client):
    create_url = reverse("procurement:create")
    get_resp = client.get(create_url)
    assert get_resp.status_code == 200
    _assert_has_csrf_and_labels(get_resp.content.decode(), ["Objeto do processo"])

    bad_resp = client.post(create_url, {"title": "   "})
    assert bad_resp.status_code == 200
    assert Procurement.objects.count() == 0
    assert "Informe o objeto do processo." in bad_resp.content.decode()

    post_resp = client.post(
        create_url,
        {"title": "Aquisição de materiais de limpeza sintéticos"},
    )
    assert post_resp.status_code == 302
    proc = Procurement.objects.get()
    assert proc.title == "Aquisição de materiais de limpeza sintéticos"
    assert proc.is_demo is False
    assert post_resp["Location"] == reverse("procurement:detail", args=[proc.id])


def test_procurement_detail_renders_add_item_form_and_sorted_208_units(client):
    proc = Procurement.objects.create(title="Processo de materiais")
    response = client.get(reverse("procurement:detail", args=[proc.id]))
    assert response.status_code == 200
    html = response.content.decode()

    assert "Adicionar item" in html
    _assert_has_csrf_and_labels(
        html,
        [
            "Nome do item (opcional)",
            "Descrição completa",
            "Quantidade",
            "Unidade de fornecimento",
            "Secretaria demandante (opcional)",
        ],
    )

    options = [(val, lbl) for val, lbl in _extract_select_options(html, "unit") if val != ""]
    assert len(options) == len(UNIT_MANIFEST) == 208
    assert {val for val, _ in options} == set(UNIT_MANIFEST)
    labels = [lbl for _, lbl in options]
    assert labels == sorted(labels, key=unit_label_sort_key)
    # Accented labels sit in Portuguese alphabetical order, not after Z
    assert labels.index("CÁPSULA") < labels.index("CARTELA")
    assert labels.index("MÊS / MESES") < labels.index("MICROLITRO")
    assert labels.index("PÁGINA") < labels.index("PEÇA")
    for val, lbl in options:
        assert lbl == UNIT_MANIFEST[val].display_name


def test_add_item_accepts_optional_blanks_and_comma_decimal_and_preserves_screening_link(client):
    proc = Procurement.objects.create(title="Processo de suprimentos")
    detail_url = reverse("procurement:detail", args=[proc.id])

    response = client.post(
        detail_url,
        {
            "short_description": "",
            "description": "Papel sulfite A4 branco, resma com 500 folhas",
            "quantity": "1,5",
            "unit": "CAT:PCT",
            "requesting_department": "",
        },
    )
    assert response.status_code == 302
    assert response["Location"] == (
        f"{detail_url}#item-{RequestedItem.objects.get(procurement=proc).id}"
    )

    item = RequestedItem.objects.get(procurement=proc)
    assert item.short_description == ""
    assert item.description == "Papel sulfite A4 branco, resma com 500 folhas"
    assert item.quantity == Decimal("1.5000")
    assert item.unit == "CAT:PCT"
    assert item.requesting_department == ""

    page_html = client.get(detail_url).content.decode()
    tbody_match = re.search(r"<tbody>(.*?)</tbody>", page_html, re.S)
    assert tbody_match is not None
    tbody_html = tbody_match.group(1)
    assert escape(item.description) in tbody_html
    assert '<span class="item-unit">PACOTE</span>' in tbody_html
    assert "CAT:PCT" not in tbody_html
    assert reverse("pricing:screening", args=[item.id]) in page_html
    assert reverse("procurement:item_edit", args=[item.id]) in page_html
    assert reverse("procurement:item_delete", args=[item.id]) in page_html


@pytest.mark.parametrize(
    "bad_quantity",
    [
        "0",
        "0,00",
        "-1",
        "-2,5",
        "1.5",
        "27.00",
        "1.50",
        "1.2345",
        "1,2,3",
        ",5",
        "1.234.5",
        "abc",
        "",
    ],
)
def test_add_item_rejects_invalid_or_non_positive_quantity_in_portuguese(client, bad_quantity):
    proc = Procurement.objects.create(title="Processo de suprimentos")
    detail_url = reverse("procurement:detail", args=[proc.id])

    response = client.post(
        detail_url,
        {
            "short_description": "Detergente",
            "description": "Detergente neutro 500 ml",
            "quantity": bad_quantity,
            "unit": "CAT:FR",
            "requesting_department": "Secretaria de Saúde",
        },
    )
    assert response.status_code == 200
    assert RequestedItem.objects.count() == 0
    html = response.content.decode()
    assert any(
        msg in html
        for msg in (
            "Informe a quantidade",
            "use vírgula para os centavos e ponto só para milhar, como em 1.234,50",
            "A quantidade deve ser maior que zero",
        )
    )


@pytest.mark.parametrize("tampered_unit", ["INVALID_KEY", "pacote", "UNIDADE", ""])
def test_add_item_refuses_tampered_unit_key(client, tampered_unit):
    proc = Procurement.objects.create(title="Processo de suprimentos")
    detail_url = reverse("procurement:detail", args=[proc.id])

    response = client.post(
        detail_url,
        {
            "description": "Detergente neutro 500 ml",
            "quantity": "10",
            "unit": tampered_unit,
        },
    )
    assert response.status_code == 200
    assert RequestedItem.objects.count() == 0
    html = response.content.decode()
    assert "unidade de fornecimento" in html.lower()


def test_add_item_requires_description(client):
    proc = Procurement.objects.create(title="Processo de suprimentos")
    detail_url = reverse("procurement:detail", args=[proc.id])

    response = client.post(
        detail_url,
        {
            "short_description": "Detergente",
            "description": "   ",
            "quantity": "10",
            "unit": "CAT:FR",
        },
    )
    assert response.status_code == 200
    assert RequestedItem.objects.count() == 0
    assert "descrição completa" in response.content.decode().lower()


def test_edit_item_prefills_and_updates_via_post_redirect_get(client):
    proc = Procurement.objects.create(title="Processo de suprimentos")
    item = RequestedItem.objects.create(
        procurement=proc,
        short_description="Detergente",
        description="Detergente líquido 500 ml",
        quantity=Decimal("2.5000"),
        unit="CAT:FR",
        requesting_department="Secretaria de Educação",
    )

    edit_url = reverse("procurement:item_edit", args=[item.id])
    get_resp = client.get(edit_url)
    assert get_resp.status_code == 200
    html = get_resp.content.decode()
    _assert_has_csrf_and_labels(
        html,
        [
            "Nome do item (opcional)",
            "Descrição completa",
            "Quantidade",
            "Unidade de fornecimento",
            "Secretaria demandante (opcional)",
        ],
    )
    assert 'value="Detergente"' in html
    assert "Detergente líquido 500 ml" in html
    assert "2,50" in html
    assert 'value="CAT:FR" selected' in html

    post_resp = client.post(
        edit_url,
        {
            "short_description": "Detergente neutro",
            "description": "Detergente líquido neutro 500 ml",
            "quantity": "3,25",
            "unit": "CAT:UN",
            "requesting_department": "Secretaria de Saúde",
        },
    )
    assert post_resp.status_code == 302
    assert post_resp["Location"] == (
        f"{reverse('procurement:detail', args=[proc.id])}#item-{item.id}"
    )

    item.refresh_from_db()
    assert item.short_description == "Detergente neutro"
    assert item.description == "Detergente líquido neutro 500 ml"
    assert item.quantity == Decimal("3.2500")
    assert item.unit == "CAT:UN"
    assert item.requesting_department == "Secretaria de Saúde"


def test_delete_item_uses_confirmation_page_and_leaves_other_items_intact(client):
    proc = Procurement.objects.create(title="Processo de suprimentos")
    item_keep = RequestedItem.objects.create(
        procurement=proc,
        description="Papel A4",
        quantity=Decimal("10"),
        unit="CAT:PCT",
    )
    item_drop = RequestedItem.objects.create(
        procurement=proc,
        description="Caneta azul",
        quantity=Decimal("50"),
        unit="CAT:UN",
    )

    delete_url = reverse("procurement:item_delete", args=[item_drop.id])
    get_resp = client.get(delete_url)
    assert get_resp.status_code == 200
    html = get_resp.content.decode()
    assert 'name="csrfmiddlewaretoken"' in html
    assert 'method="post"' in html.lower()
    assert "confirm(" not in html
    assert "Caneta azul" in html

    post_resp = client.post(delete_url)
    assert post_resp.status_code == 302
    assert post_resp["Location"] == f"{reverse('procurement:detail', args=[proc.id])}#items"

    assert not RequestedItem.objects.filter(id=item_drop.id).exists()
    assert RequestedItem.objects.filter(id=item_keep.id).exists()


def test_registration_post_endpoints_enforce_csrf():
    proc = Procurement.objects.create(title="Processo CSRF")
    item = RequestedItem.objects.create(
        procurement=proc,
        description="Item CSRF",
        quantity=Decimal("1"),
        unit="CAT:UN",
    )
    csrf_client = Client(enforce_csrf_checks=True)

    assert csrf_client.post(reverse("procurement:create"), {"title": "Teste"}).status_code == 403
    assert (
        csrf_client.post(
            reverse("procurement:detail", args=[proc.id]),
            {"description": "X", "quantity": "1", "unit": "CAT:UN"},
        ).status_code
        == 403
    )
    assert (
        csrf_client.post(
            reverse("procurement:item_edit", args=[item.id]),
            {"description": "Y", "quantity": "1", "unit": "CAT:UN"},
        ).status_code
        == 403
    )
    assert csrf_client.post(reverse("procurement:item_delete", args=[item.id])).status_code == 403


@pytest.mark.parametrize(
    "raw_qty,expected",
    [
        ("1.500", Decimal("1500.0000")),
        ("10.000", Decimal("10000.0000")),
        ("1.234,50", Decimal("1234.5000")),
        ("1234,50", Decimal("1234.5000")),
    ],
)
def test_add_item_accepts_brazilian_thousand_and_decimal_quantities(client, raw_qty, expected):
    proc = Procurement.objects.create(title="Processo D12")
    response = client.post(
        reverse("procurement:detail", args=[proc.id]),
        {
            "description": "Papel A4",
            "quantity": raw_qty,
            "unit": "CAT:PCT",
        },
    )
    assert response.status_code == 302
    item = RequestedItem.objects.get(procurement=proc)
    assert item.quantity == expected


def test_demo_procurement_is_read_only_for_add_edit_and_delete(client):
    call_command("load_demo_procurements")
    demo_proc = Procurement.objects.filter(is_demo=True).first()
    assert demo_proc is not None
    demo_item = demo_proc.requested_items.first()
    assert demo_item is not None
    initial_count = demo_proc.requested_items.count()
    original_description = demo_item.description

    detail_url = reverse("procurement:detail", args=[demo_proc.id])
    detail_get = client.get(detail_url)
    assert detail_get.status_code == 200
    detail_html = detail_get.content.decode()
    assert "Adicionar item" not in detail_html
    assert reverse("procurement:item_edit", args=[demo_item.id]) not in detail_html
    assert reverse("procurement:item_delete", args=[demo_item.id]) not in detail_html

    add_post = client.post(
        detail_url,
        {
            "description": "Item novo em demonstração",
            "quantity": "5",
            "unit": "CAT:UN",
        },
    )
    assert add_post.status_code == 403
    assert "somente leitura" in add_post.content.decode().lower()
    assert demo_proc.requested_items.count() == initial_count

    edit_url = reverse("procurement:item_edit", args=[demo_item.id])
    edit_get = client.get(edit_url)
    assert edit_get.status_code == 403
    assert "<form" not in edit_get.content.decode()

    edit_post = client.post(
        edit_url,
        {
            "description": "Descrição adulterada",
            "quantity": "99",
            "unit": "CAT:UN",
        },
    )
    assert edit_post.status_code == 403
    assert "somente leitura" in edit_post.content.decode().lower()
    demo_item.refresh_from_db()
    assert demo_item.description == original_description

    delete_url = reverse("procurement:item_delete", args=[demo_item.id])
    delete_get = client.get(delete_url)
    assert delete_get.status_code == 403
    assert "<form" not in delete_get.content.decode()

    delete_post = client.post(delete_url)
    assert delete_post.status_code == 403
    assert "somente leitura" in delete_post.content.decode().lower()
    assert RequestedItem.objects.filter(id=demo_item.id).exists()


def test_create_procurement_ignores_mass_assigned_demo_id_and_created_at(client):
    response = client.post(
        reverse("procurement:create"),
        {
            "title": "Processo comum sintético",
            "is_demo": "on",
            "id": "9999",
            "created_at": "2020-01-01T00:00:00Z",
        },
    )
    assert response.status_code == 302
    proc = Procurement.objects.get()
    assert proc.title == "Processo comum sintético"
    assert proc.is_demo is False
    assert proc.id != 9999
    assert proc.created_at.year != 2020


def test_requested_item_form_warns_only_above_long_description_threshold():
    from procurement.forms import (
        LONG_DESCRIPTION_WARNING_LENGTH,
        LONG_DESCRIPTION_WARNING_MESSAGE,
        RequestedItemForm,
    )

    assert LONG_DESCRIPTION_WARNING_LENGTH == 600
    assert RequestedItemForm().long_description_warning is None

    at_limit = RequestedItemForm(
        data={
            "description": "a" * LONG_DESCRIPTION_WARNING_LENGTH,
            "quantity": "1",
            "unit": "CAT:UN",
        }
    )
    assert at_limit.is_valid()
    assert at_limit.long_description_warning is None

    above_limit = RequestedItemForm(
        data={
            "description": "a" * (LONG_DESCRIPTION_WARNING_LENGTH + 1),
            "quantity": "1",
            "unit": "CAT:UN",
        }
    )
    assert above_limit.is_valid()
    assert above_limit.long_description_warning == LONG_DESCRIPTION_WARNING_MESSAGE


def test_requested_item_form_exposes_single_source_data_attributes():
    from procurement.forms import (
        LONG_DESCRIPTION_WARNING_LENGTH,
        LONG_DESCRIPTION_WARNING_MESSAGE,
        RequestedItemForm,
    )

    rendered_textarea = str(RequestedItemForm()["description"])
    assert f'data-long-description-limit="{LONG_DESCRIPTION_WARNING_LENGTH}"' in rendered_textarea
    assert (
        f'data-long-description-message="{escape(LONG_DESCRIPTION_WARNING_MESSAGE)}"'
        in rendered_textarea
    )


def test_procurement_detail_renders_long_description_warning_only_above_threshold(client):
    from procurement.forms import LONG_DESCRIPTION_WARNING_LENGTH, LONG_DESCRIPTION_WARNING_MESSAGE

    proc = Procurement.objects.create(title="Processo descrição longa")
    detail_url = reverse("procurement:detail", args=[proc.id])

    clean_html = client.get(detail_url).content.decode()
    assert f'data-long-description-limit="{LONG_DESCRIPTION_WARNING_LENGTH}"' in clean_html
    assert (
        f'data-long-description-message="{escape(LONG_DESCRIPTION_WARNING_MESSAGE)}"' in clean_html
    )
    assert "data-long-description-warning" not in clean_html
    assert not _has_rendered_long_description_warning(clean_html, LONG_DESCRIPTION_WARNING_MESSAGE)

    at_limit_rerender = client.post(
        detail_url,
        {
            "description": "a" * LONG_DESCRIPTION_WARNING_LENGTH,
            "quantity": "0",
            "unit": "CAT:UN",
        },
    )
    assert at_limit_rerender.status_code == 200
    at_limit_html = at_limit_rerender.content.decode()
    assert "data-long-description-warning" not in at_limit_html
    assert not _has_rendered_long_description_warning(
        at_limit_html, LONG_DESCRIPTION_WARNING_MESSAGE
    )

    above_limit_rerender = client.post(
        detail_url,
        {
            "description": "a" * (LONG_DESCRIPTION_WARNING_LENGTH + 1),
            "quantity": "0",
            "unit": "CAT:UN",
        },
    )
    assert above_limit_rerender.status_code == 200
    above_limit_html = above_limit_rerender.content.decode()
    assert _has_rendered_long_description_warning(
        above_limit_html, LONG_DESCRIPTION_WARNING_MESSAGE
    )


def test_add_item_accepts_description_above_threshold_without_error(client):
    from procurement.forms import LONG_DESCRIPTION_WARNING_LENGTH

    proc = Procurement.objects.create(title="Processo aceita descrição longa")
    detail_url = reverse("procurement:detail", args=[proc.id])
    long_text = "x" * (LONG_DESCRIPTION_WARNING_LENGTH + 1)

    accepted_resp = client.post(
        detail_url,
        {
            "description": long_text,
            "quantity": "5",
            "unit": "CAT:UN",
        },
    )
    assert accepted_resp.status_code == 302
    item = RequestedItem.objects.get(procurement=proc)
    assert item.description == long_text


def test_item_edit_renders_long_description_warning_only_above_threshold(client):
    from procurement.forms import LONG_DESCRIPTION_WARNING_LENGTH, LONG_DESCRIPTION_WARNING_MESSAGE

    proc = Procurement.objects.create(title="Processo edição descrição longa")
    item = RequestedItem.objects.create(
        procurement=proc,
        description="x" * (LONG_DESCRIPTION_WARNING_LENGTH + 1),
        quantity=Decimal("5"),
        unit="CAT:UN",
    )

    edit_url = reverse("procurement:item_edit", args=[item.id])
    edit_long_html = client.get(edit_url).content.decode()
    assert _has_rendered_long_description_warning(edit_long_html, LONG_DESCRIPTION_WARNING_MESSAGE)
    assert f'data-long-description-limit="{LONG_DESCRIPTION_WARNING_LENGTH}"' in edit_long_html
    assert (
        f'data-long-description-message="{escape(LONG_DESCRIPTION_WARNING_MESSAGE)}"'
        in edit_long_html
    )

    item.description = "y" * LONG_DESCRIPTION_WARNING_LENGTH
    item.save()
    edit_ok_html = client.get(edit_url).content.decode()
    assert "data-long-description-warning" not in edit_ok_html
    assert not _has_rendered_long_description_warning(
        edit_ok_html, LONG_DESCRIPTION_WARNING_MESSAGE
    )


def test_item_edit_accepts_20000_char_synthetic_description(client):
    proc = Procurement.objects.create(title="Processo edição 20k")
    item = RequestedItem.objects.create(
        procurement=proc,
        description="Descrição curta inicial",
        quantity=Decimal("5"),
        unit="CAT:UN",
    )
    very_long = "z" * 20_000

    edit_post_resp = client.post(
        reverse("procurement:item_edit", args=[item.id]),
        {
            "description": very_long,
            "quantity": "5",
            "unit": "CAT:UN",
        },
    )
    assert edit_post_resp.status_code == 302
    item.refresh_from_db()
    assert len(item.description) == 20_000


def test_add_item_accepts_20000_char_synthetic_description(client):
    proc = Procurement.objects.create(title="Processo 20k")
    detail_url = reverse("procurement:detail", args=[proc.id])
    very_long = " ".join(["item"] * 4005)
    assert len(very_long) >= 20_000

    response = client.post(
        detail_url,
        {
            "short_description": "Item sintético extenso",
            "description": very_long,
            "quantity": "10",
            "unit": "CAT:PCT",
        },
    )
    assert response.status_code == 302
    item = RequestedItem.objects.get(procurement=proc)
    assert item.description == very_long
