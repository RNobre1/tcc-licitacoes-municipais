from decimal import Decimal

import pytest
from django.core.management import CommandError, call_command

from ingestion.units import canonicalize_unit
from procurement import demo_data
from procurement.models import Procurement, RequestedItem
from procurement.repository import (
    get_item,
    get_procurement,
    get_procurement_for_item,
    list_procurements,
)

pytestmark = pytest.mark.django_db


def test_load_demo_procurements_inserts_demo_rows_with_exact_ids_and_canonical_units():
    call_command("load_demo_procurements")

    demo_procs = demo_data.list_procurements()
    db_procs = list_procurements()
    assert [p.id for p in db_procs] == [p.id for p in demo_procs]

    for demo_proc, db_proc in zip(demo_procs, db_procs, strict=True):
        assert db_proc.is_demo is True
        assert db_proc.title == demo_proc.title
        assert [it.id for it in db_proc.items] == [it.id for it in demo_proc.items]
        for demo_item, db_item in zip(demo_proc.items, db_proc.items, strict=True):
            assert db_item.short_description == ""
            assert db_item.description == demo_item.description
            assert db_item.quantity == demo_item.quantity
            stored_key = db_item.unit
            expected_key = canonicalize_unit(demo_item.unit).canonical_key
            assert stored_key == expected_key
            assert db_item.requesting_department == demo_item.requesting_department


def test_load_demo_procurements_is_idempotent():
    call_command("load_demo_procurements")
    call_command("load_demo_procurements")

    demo_procs = demo_data.list_procurements()
    expected_item_count = sum(len(p.items) for p in demo_procs)
    assert Procurement.objects.count() == len(demo_procs)
    assert RequestedItem.objects.count() == expected_item_count


def test_load_demo_procurements_resets_pk_sequences():
    call_command("load_demo_procurements")

    max_proc_id = max(p.id for p in demo_data.list_procurements())
    max_item_id = max(it.id for p in demo_data.list_procurements() for it in p.items)

    new_proc = Procurement.objects.create(title="Processo real de teste")
    new_item = RequestedItem.objects.create(
        procurement=new_proc,
        description="Material de limpeza sintético",
        quantity=Decimal("10"),
        unit="CAT:UN",
    )

    assert new_proc.id > max_proc_id
    assert new_item.id > max_item_id


def test_load_demo_procurements_delete_removes_only_demo_rows():
    call_command("load_demo_procurements")
    real_proc = Procurement.objects.create(title="Processo municipal real", is_demo=False)
    real_item = RequestedItem.objects.create(
        procurement=real_proc,
        description="Cadeira giratória ergonômica",
        quantity=Decimal("5"),
        unit="CAT:UN",
    )

    call_command("load_demo_procurements", delete=True)

    assert Procurement.objects.filter(is_demo=True).count() == 0
    assert list(Procurement.objects.values_list("id", flat=True)) == [real_proc.id]
    assert list(RequestedItem.objects.values_list("id", flat=True)) == [real_item.id]


def test_repository_lookup_functions():
    call_command("load_demo_procurements")

    proc = get_procurement(1)
    assert proc is not None
    assert proc.id == 1
    assert get_procurement(999) is None

    item = get_item(1)
    assert item is not None
    assert item.id == 1
    assert get_item(999) is None

    parent = get_procurement_for_item(1)
    assert parent is not None
    assert parent.id == 1
    assert get_procurement_for_item(999) is None


def test_load_demo_procurements_aborts_without_writing_if_real_row_occupies_demo_id():
    demo_procs = demo_data.list_procurements()
    assert len(demo_procs) >= 2
    target_demo = demo_procs[1]

    real_proc = Procurement.objects.create(
        id=target_demo.id,
        title="Processo municipal real no mesmo ID",
        is_demo=False,
    )
    real_item = RequestedItem.objects.create(
        procurement=real_proc,
        description="Item real preservado",
        quantity=Decimal("3.0000"),
        unit="CAT:UN",
    )

    with pytest.raises(CommandError):
        call_command("load_demo_procurements")

    # Neither the colliding procurement nor earlier demo procurements were written
    assert Procurement.objects.count() == 1
    real_proc.refresh_from_db()
    assert real_proc.is_demo is False
    assert real_proc.title == "Processo municipal real no mesmo ID"
    assert list(RequestedItem.objects.values_list("id", flat=True)) == [real_item.id]


def test_load_demo_procurements_aborts_without_writing_if_real_item_only_occupies_demo_id():
    demo_proc_ids = {p.id for p in demo_data.list_procurements()}
    demo_item_ids = sorted(it.id for p in demo_data.list_procurements() for it in p.items)
    target_item_id = next(item_id for item_id in demo_item_ids if 4 <= item_id <= 11)
    non_demo_proc_id = max(demo_proc_ids) + 97

    real_proc = Procurement.objects.create(
        id=non_demo_proc_id,
        title="Processo municipal real fora dos IDs de demonstração",
        is_demo=False,
    )
    real_item = RequestedItem.objects.create(
        id=target_item_id,
        procurement=real_proc,
        description="Item real preservado em ID de demonstração",
        quantity=Decimal("3.0000"),
        unit="CAT:UN",
    )

    with pytest.raises(CommandError):
        call_command("load_demo_procurements")

    assert list(Procurement.objects.values_list("id", flat=True)) == [non_demo_proc_id]
    assert list(RequestedItem.objects.values_list("id", flat=True)) == [target_item_id]
    real_item.refresh_from_db()
    assert real_item.procurement_id == non_demo_proc_id
    assert real_item.description == "Item real preservado em ID de demonstração"
