from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError

from ingestion.unit_manifest import UNIT_MANIFEST
from procurement.forms import RequestedItemForm
from procurement.models import Procurement, RequestedItem

pytestmark = pytest.mark.django_db


def test_requested_item_unit_field_has_no_choices_and_form_choices_equal_manifest():
    unit_field = RequestedItem._meta.get_field("unit")
    assert not unit_field.choices

    form = RequestedItemForm()
    form_choices = [(key, label) for key, label in form.fields["unit"].choices if key != ""]
    assert {key for key, _ in form_choices} == set(UNIT_MANIFEST)
    for key, label in form_choices:
        assert label == UNIT_MANIFEST[key].display_name


def test_procurement_defaults_and_required_title():
    blank_proc = Procurement(title="")
    with pytest.raises(ValidationError) as exc_info:
        blank_proc.full_clean()
    assert "title" in exc_info.value.message_dict

    whitespace_proc = Procurement(title="   ")
    with pytest.raises(ValidationError) as exc_info_ws:
        whitespace_proc.full_clean()
    assert "title" in exc_info_ws.value.message_dict

    proc = Procurement(title="Aquisição de material de escritório")
    proc.full_clean()
    proc.save()
    assert proc.is_demo is False
    assert proc.created_at is not None


def test_requested_item_validates_required_and_optional_fields():
    proc = Procurement.objects.create(title="Aquisição de suprimentos")

    # short_description and requesting_department may be blank
    item = RequestedItem(
        procurement=proc,
        short_description="",
        description="Papel sulfite A4 branco, resma com 500 folhas",
        quantity=Decimal("1.5"),
        unit="CAT:PCT",
        requesting_department="",
    )
    item.full_clean()
    item.save()
    assert item.pk is not None

    # description is required
    no_desc = RequestedItem(
        procurement=proc,
        short_description="Papel sulfite",
        description="",
        quantity=Decimal("1"),
        unit="CAT:PCT",
    )
    with pytest.raises(ValidationError) as exc_info:
        no_desc.full_clean()
    assert "description" in exc_info.value.message_dict


@pytest.mark.parametrize(
    "bad_quantity", [Decimal("0"), Decimal("0.0000"), Decimal("-5"), Decimal("-0.01")]
)
def test_requested_item_rejects_zero_or_negative_quantity(bad_quantity):
    proc = Procurement.objects.create(title="Aquisição de suprimentos")
    item = RequestedItem(
        procurement=proc,
        description="Caneta esferográfica azul",
        quantity=bad_quantity,
        unit="CAT:UN",
    )
    with pytest.raises(ValidationError) as exc_info:
        item.full_clean()
    assert "quantity" in exc_info.value.message_dict


@pytest.mark.parametrize("bad_unit", ["pacote", "UNIDADE", "INVALID_KEY", ""])
def test_requested_item_rejects_unit_outside_unit_manifest(bad_unit):
    proc = Procurement.objects.create(title="Aquisição de suprimentos")
    item = RequestedItem(
        procurement=proc,
        description="Caneta esferográfica azul",
        quantity=Decimal("10"),
        unit=bad_unit,
    )
    with pytest.raises(ValidationError) as exc_info:
        item.full_clean()
    assert "unit" in exc_info.value.message_dict
