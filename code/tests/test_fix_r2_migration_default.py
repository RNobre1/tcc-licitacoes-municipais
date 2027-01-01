"""Review round 2, item 3: a decision written by the code from before the unit equivalence, on
the migrated database, still stores: the two new columns have a default in the database."""

import datetime
from decimal import Decimal

import pytest
from django.db import connection
from django.utils import timezone

from pricing.models import ScreeningDecision
from procurement.models import Procurement, RequestedItem

pytestmark = pytest.mark.django_db


def test_a_decision_inserted_without_the_unit_columns_is_stored_plain():
    proc = Procurement.objects.create(title="Processo sintético da migração")
    item = RequestedItem.objects.create(
        procurement=proc,
        short_description="Papel",
        description="A4 branco",
        quantity=Decimal("10"),
        unit="CAT:PCT",
    )
    table = ScreeningDecision._meta.db_table
    now = timezone.now()
    columns = [
        "item_id",
        "recorded_item_id",
        "item_short_description",
        "item_description",
        "candidate_id",
        "decision",
        "manually_disregarded",
        "disregard_justification",
        "created_at",
        "updated_at",
    ]
    values = [item.id, item.id, "Papel", "A4 branco", 424242, "accept", False, "", now, now]
    placeholders = ", ".join(["%s"] * len(columns))
    with connection.cursor() as cursor:
        cursor.execute(
            f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({placeholders})",
            values,
        )

    row = ScreeningDecision.objects.get(item=item, candidate_id=424242)
    assert row.equivalent_to_unit == ""
    assert row.unit_equivalence_justification == ""
    assert row.decision == ScreeningDecision.Decision.ACCEPT
    assert isinstance(row.created_at, datetime.datetime)


def test_the_two_columns_declare_a_database_default_for_the_old_code():
    fields = {f.name: f for f in ScreeningDecision._meta.get_fields() if hasattr(f, "db_default")}

    assert fields["equivalent_to_unit"].db_default == ""
    assert fields["unit_equivalence_justification"].db_default == ""
