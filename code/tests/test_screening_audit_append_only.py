import datetime
from decimal import Decimal

import pytest
from django.db import DatabaseError, connection, transaction

from pricing.models import ScreeningPresentation
from procurement.models import Procurement, RequestedItem

pytestmark = pytest.mark.django_db

PRESENTATION_TABLE = "pricing_screeningpresentation"


@pytest.fixture
def viewer(django_user_model):
    return django_user_model.objects.create_user(username="servidora-ficticia")


@pytest.fixture
def item() -> RequestedItem:
    proc = Procurement.objects.create(title="Processo sintético de imutabilidade")
    return RequestedItem.objects.create(
        procurement=proc,
        short_description="Papel sulfite",
        description="A4 branco, resma com 500 folhas",
        quantity=Decimal("10"),
        unit="CAT:PCT",
    )


def _presentation(item: RequestedItem, viewer) -> ScreeningPresentation:
    return ScreeningPresentation.objects.create(
        item=item,
        recorded_item_id=item.id,
        item_short_description=item.short_description,
        item_description=item.description,
        item_unit=item.unit,
        presented_to=viewer,
        query_text="Papel sulfite A4 branco, resma com 500 folhas",
        is_item_text=True,
        window_start=datetime.date(2025, 12, 23),
        window_end=datetime.date(2026, 12, 23),
        outcome="no_match",
        candidates=[],
    )


def test_model_refuses_to_save_an_existing_presentation(item, viewer):
    from pricing.models import ImmutableScreeningAuditError

    presentation = _presentation(item, viewer)
    presentation.query_text = "Outra consulta"

    with pytest.raises(ImmutableScreeningAuditError):
        presentation.save()

    stored = ScreeningPresentation.objects.get(pk=presentation.pk)
    assert stored.query_text == "Papel sulfite A4 branco, resma com 500 folhas"


def test_model_refuses_to_delete_a_presentation(item, viewer):
    from pricing.models import ImmutableScreeningAuditError

    presentation = _presentation(item, viewer)

    with pytest.raises(ImmutableScreeningAuditError):
        presentation.delete()

    assert ScreeningPresentation.objects.filter(pk=presentation.pk).exists()


def test_database_refuses_update_by_queryset(item, viewer):
    presentation = _presentation(item, viewer)

    with pytest.raises(DatabaseError, match="somente de inclusão"), transaction.atomic():
        ScreeningPresentation.objects.filter(pk=presentation.pk).update(outcome="found")

    assert ScreeningPresentation.objects.get(pk=presentation.pk).outcome == "no_match"


def test_database_refuses_raw_update_sql(item, viewer):
    presentation = _presentation(item, viewer)

    with (
        pytest.raises(DatabaseError, match="somente de inclusão"),
        transaction.atomic(),
        connection.cursor() as cur,
    ):
        cur.execute(
            f"UPDATE {PRESENTATION_TABLE} SET pncp_failure_count = 9 WHERE id = %s",
            [presentation.pk],
        )

    assert ScreeningPresentation.objects.get(pk=presentation.pk).pncp_failure_count == 0


def test_database_refuses_raw_delete_sql(item, viewer):
    presentation = _presentation(item, viewer)

    with (
        pytest.raises(DatabaseError, match="somente de inclusão"),
        transaction.atomic(),
        connection.cursor() as cur,
    ):
        cur.execute(f"DELETE FROM {PRESENTATION_TABLE} WHERE id = %s", [presentation.pk])

    assert ScreeningPresentation.objects.filter(pk=presentation.pk).exists()


def test_database_refuses_nulling_the_item_while_the_item_exists(item, viewer):
    presentation = _presentation(item, viewer)

    with (
        pytest.raises(DatabaseError, match="quando o item é apagado"),
        transaction.atomic(),
        connection.cursor() as cur,
    ):
        cur.execute(
            f"UPDATE {PRESENTATION_TABLE} SET item_id = NULL WHERE id = %s",
            [presentation.pk],
        )
        cur.execute("SET CONSTRAINTS ALL IMMEDIATE")

    assert ScreeningPresentation.objects.get(pk=presentation.pk).item_id == item.id


def test_database_refuses_nulling_the_item_together_with_another_change(item, viewer):
    presentation = _presentation(item, viewer)

    with (
        pytest.raises(DatabaseError, match="somente de inclusão"),
        transaction.atomic(),
        connection.cursor() as cur,
    ):
        cur.execute(
            f"UPDATE {PRESENTATION_TABLE} SET item_id = NULL, query_text = 'trocada' WHERE id = %s",
            [presentation.pk],
        )

    stored = ScreeningPresentation.objects.get(pk=presentation.pk)
    assert stored.item_id == item.id
    assert stored.query_text == "Papel sulfite A4 branco, resma com 500 folhas"


def test_deleting_the_item_keeps_its_presentations(item, viewer):
    presentation = _presentation(item, viewer)
    item_id = item.id

    item.delete()
    with connection.cursor() as cur:
        cur.execute("SET CONSTRAINTS ALL IMMEDIATE")

    stored = ScreeningPresentation.objects.get(pk=presentation.pk)
    assert stored.item_id is None
    assert stored.recorded_item_id == item_id
    assert stored.item_short_description == "Papel sulfite"
    assert stored.query_text == "Papel sulfite A4 branco, resma com 500 folhas"


def test_deleting_items_by_queryset_keeps_their_presentations(item, viewer):
    presentation = _presentation(item, viewer)

    RequestedItem.objects.filter(pk=item.pk).delete()

    stored = ScreeningPresentation.objects.get(pk=presentation.pk)
    assert stored.item_id is None
    assert stored.recorded_item_id == item.id


@pytest.mark.django_db(transaction=True)
def test_nulling_a_live_item_reference_fails_at_commit_in_autocommit(viewer):
    proc = Procurement.objects.create(title="Processo sintético de commit")
    item = RequestedItem.objects.create(
        procurement=proc,
        short_description="Caneta",
        description="Caneta esferográfica azul",
        quantity=Decimal("5"),
        unit="CAT:UN",
    )
    presentation = _presentation(item, viewer)

    # Autocommit: the statement is its own transaction, so the deferred check runs at its commit.
    with pytest.raises(DatabaseError, match="quando o item é apagado"), connection.cursor() as cur:
        cur.execute(
            f"UPDATE {PRESENTATION_TABLE} SET item_id = NULL WHERE id = %s",
            [presentation.pk],
        )

    assert ScreeningPresentation.objects.get(pk=presentation.pk).item_id == item.id


EVENT_TABLE = "pricing_screeningdecisionevent"


def _event(item: RequestedItem, viewer):
    from pricing.models import ScreeningDecisionEvent

    return ScreeningDecisionEvent.objects.create(
        item=item,
        recorded_item_id=item.id,
        item_short_description=item.short_description,
        item_description=item.description,
        candidate_id=8001,
        decided_by=viewer,
        action="accept",
        justification="",
    )


def test_event_model_refuses_to_save_an_existing_event_or_delete_it(item, viewer):
    from pricing.models import ImmutableScreeningAuditError

    event = _event(item, viewer)
    event.action = "reject"

    with pytest.raises(ImmutableScreeningAuditError):
        event.save()
    with pytest.raises(ImmutableScreeningAuditError):
        event.delete()

    stored = event.__class__.objects.get(pk=event.pk)
    assert stored.action == "accept"


def test_database_refuses_update_and_delete_sql_on_events(item, viewer):
    from pricing.models import ScreeningDecisionEvent

    event = _event(item, viewer)

    with pytest.raises(DatabaseError, match="somente de inclusão"), transaction.atomic():
        ScreeningDecisionEvent.objects.filter(pk=event.pk).update(action="reject")
    with (
        pytest.raises(DatabaseError, match="somente de inclusão"),
        transaction.atomic(),
        connection.cursor() as cur,
    ):
        cur.execute(f"DELETE FROM {EVENT_TABLE} WHERE id = %s", [event.pk])
    with (
        pytest.raises(DatabaseError, match="somente de inclusão"),
        transaction.atomic(),
        connection.cursor() as cur,
    ):
        cur.execute(f"UPDATE {EVENT_TABLE} SET candidate_id = 1 WHERE id = %s", [event.pk])

    stored = ScreeningDecisionEvent.objects.get(pk=event.pk)
    assert (stored.action, stored.candidate_id) == ("accept", 8001)


def test_database_refuses_nulling_a_live_item_on_events(item, viewer):
    event = _event(item, viewer)

    with (
        pytest.raises(DatabaseError, match="quando o item é apagado"),
        transaction.atomic(),
        connection.cursor() as cur,
    ):
        cur.execute(f"UPDATE {EVENT_TABLE} SET item_id = NULL WHERE id = %s", [event.pk])
        cur.execute("SET CONSTRAINTS ALL IMMEDIATE")

    from pricing.models import ScreeningDecisionEvent

    assert ScreeningDecisionEvent.objects.get(pk=event.pk).item_id == item.id


def test_deleting_the_item_keeps_its_events(item, viewer):
    from pricing.models import ScreeningDecisionEvent

    event = _event(item, viewer)
    item_id = item.id

    item.delete()
    with connection.cursor() as cur:
        cur.execute("SET CONSTRAINTS ALL IMMEDIATE")

    stored = ScreeningDecisionEvent.objects.get(pk=event.pk)
    assert stored.item_id is None
    assert stored.recorded_item_id == item_id
    assert stored.candidate_id == 8001
    assert stored.action == "accept"
