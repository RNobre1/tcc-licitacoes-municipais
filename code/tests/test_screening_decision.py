from decimal import Decimal

import pytest
from django.db import IntegrityError, transaction

from pricing.models import ScreeningDecision
from procurement.models import Procurement, RequestedItem

pytestmark = pytest.mark.django_db


def _make_item(
    *,
    short_description: str = "Papel sulfite",
    description: str = "A4 branco, resma com 500 folhas",
) -> RequestedItem:
    proc = Procurement.objects.create(title="Processo de aquisição sintética")
    return RequestedItem.objects.create(
        procurement=proc,
        short_description=short_description,
        description=description,
        quantity=Decimal("10"),
        unit="CAT:PCT",
    )


def test_screening_decision_unique_constraint_holds():
    item = _make_item()
    other_item = _make_item(short_description="Caneta", description="Caneta esferográfica azul")

    ScreeningDecision.objects.create(
        item=item,
        recorded_item_id=item.id,
        item_short_description=item.short_description,
        item_description=item.description,
        candidate_id=101,
        decision=ScreeningDecision.Decision.ACCEPT,
    )

    with pytest.raises(IntegrityError), transaction.atomic():
        ScreeningDecision.objects.create(
            item=item,
            recorded_item_id=item.id,
            item_short_description=item.short_description,
            item_description=item.description,
            candidate_id=101,
            decision=ScreeningDecision.Decision.REJECT,
        )

    # Different candidate on same item is allowed
    ScreeningDecision.objects.create(
        item=item,
        recorded_item_id=item.id,
        item_short_description=item.short_description,
        item_description=item.description,
        candidate_id=102,
        decision=ScreeningDecision.Decision.REJECT,
    )
    # Same candidate on different item is allowed
    ScreeningDecision.objects.create(
        item=other_item,
        recorded_item_id=other_item.id,
        item_short_description=other_item.short_description,
        item_description=other_item.description,
        candidate_id=101,
        decision=ScreeningDecision.Decision.ACCEPT,
    )
    assert ScreeningDecision.objects.count() == 3


@pytest.mark.parametrize("invalid_decision", ["", "maybe", "ACCEPT", "banana"])
def test_screening_decision_vocabulary_enforced_by_database_check_constraint(invalid_decision):
    assert ScreeningDecision.Decision.values == ["accept", "reject"]
    item = _make_item()

    with pytest.raises(IntegrityError), transaction.atomic():
        ScreeningDecision.objects.create(
            item=item,
            recorded_item_id=item.id,
            item_short_description=item.short_description,
            item_description=item.description,
            candidate_id=201,
            decision=invalid_decision,
        )


def test_deleting_item_keeps_screening_decisions_with_snapshot_copies():
    item_a = _make_item(
        short_description="Caneta esferográfica",
        description="Caneta azul ponta média 1,0 mm, caixa com 50 unidades",
    )
    item_b = _make_item(
        short_description="Lápis preto",
        description="Lápis grafite nº 2, caixa com 12 unidades",
    )
    item_a_id = item_a.id
    item_b_id = item_b.id

    dec_a1 = ScreeningDecision.objects.create(
        item=item_a,
        recorded_item_id=item_a_id,
        item_short_description=item_a.short_description,
        item_description=item_a.description,
        candidate_id=301,
        decision=ScreeningDecision.Decision.ACCEPT,
    )
    ScreeningDecision.objects.create(
        item=item_a,
        recorded_item_id=item_a_id,
        item_short_description=item_a.short_description,
        item_description=item_a.description,
        candidate_id=302,
        decision=ScreeningDecision.Decision.REJECT,
    )
    ScreeningDecision.objects.create(
        item=item_b,
        recorded_item_id=item_b_id,
        item_short_description=item_b.short_description,
        item_description=item_b.description,
        candidate_id=301,
        decision=ScreeningDecision.Decision.REJECT,
    )

    assert dec_a1.created_at is not None
    assert dec_a1.updated_at is not None

    item_a.delete()
    item_b.delete()

    kept_a = list(ScreeningDecision.objects.filter(recorded_item_id=item_a_id).order_by("id"))
    assert len(kept_a) == 2
    for row in kept_a:
        assert row.item is None
        assert row.recorded_item_id == item_a_id
        assert row.item_short_description == "Caneta esferográfica"
        assert row.item_description == "Caneta azul ponta média 1,0 mm, caixa com 50 unidades"
    assert [(row.candidate_id, row.decision) for row in kept_a] == [
        (301, "accept"),
        (302, "reject"),
    ]

    kept_b = ScreeningDecision.objects.get(recorded_item_id=item_b_id)
    assert kept_b.item is None
    assert kept_b.candidate_id == 301
    assert kept_b.decision == "reject"
    assert kept_b.item_short_description == "Lápis preto"
