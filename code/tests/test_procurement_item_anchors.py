"""Procurement item anchors: back links to the item row and focus on the first invalid field."""

import re
from decimal import Decimal

import pytest
from django.urls import reverse

from procurement.models import Procurement, RequestedItem


@pytest.mark.django_db
def test_item_edit_back_link_points_to_the_item_row(client):
    procurement = Procurement.objects.create(title="Processo de suprimentos")
    item = RequestedItem.objects.create(
        procurement=procurement,
        short_description="Caneta",
        description="Caneta esferográfica azul",
        quantity=Decimal("10"),
        unit="CAT:UN",
    )

    html = client.get(reverse("procurement:item_edit", args=[item.id])).content.decode()

    detail_url = reverse("procurement:detail", args=[procurement.id])
    assert re.search(
        rf'<a\s+[^>]*href="{re.escape(detail_url)}#item-{item.id}"[^>]*>'
        r"\s*Voltar para o processo\s*</a>",
        html,
    )


@pytest.mark.django_db
def test_invalid_item_post_focuses_the_first_field_with_an_error(client):
    procurement = Procurement.objects.create(title="Processo de suprimentos")
    detail_url = reverse("procurement:detail", args=[procurement.id])

    response = client.post(
        detail_url,
        {
            "short_description": "Detergente",
            "description": "",
            "quantity": "abc",
            "unit": "CAT:FR",
            "requesting_department": "",
        },
    )

    assert response.status_code == 200
    html = response.content.decode()
    assert html.count("autofocus") == 1
    description_tag = re.search(r'<textarea[^>]*id="id_description"[^>]*>', html)
    assert description_tag is not None
    assert "autofocus" in description_tag.group(0)


@pytest.mark.django_db
def test_invalid_item_edit_post_focuses_the_first_field_with_an_error(client):
    procurement = Procurement.objects.create(title="Processo de suprimentos")
    item = RequestedItem.objects.create(
        procurement=procurement,
        short_description="Caneta",
        description="Caneta esferográfica azul",
        quantity=Decimal("10"),
        unit="CAT:UN",
    )

    response = client.post(
        reverse("procurement:item_edit", args=[item.id]),
        {
            "short_description": "Caneta",
            "description": "Caneta esferográfica azul",
            "quantity": "",
            "unit": "CAT:UN",
            "requesting_department": "",
        },
    )

    assert response.status_code == 200
    html = response.content.decode()
    assert html.count("autofocus") == 1
    quantity_tag = re.search(r'<input[^>]*id="id_quantity"[^>]*>', html)
    assert quantity_tag is not None
    assert "autofocus" in quantity_tag.group(0)
