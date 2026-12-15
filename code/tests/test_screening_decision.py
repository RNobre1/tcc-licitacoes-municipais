import datetime
import threading
from decimal import Decimal

import pytest
from django.db import IntegrityError, connection, connections, transaction
from django.test import Client
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from ingestion.models import PublicItem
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


def _make_public_item(pk: int, *, price: str = "26.50") -> PublicItem:
    return PublicItem.objects.create(
        id=pk,
        cnpj="00000000000007",
        year=2026,
        purchase_sequence=10,
        item_number=pk,
        description=f"Papel sulfite A4 candidato {pk}",
        unit="pacote",
        quantity=Decimal("10"),
        estimated_unit_price=Decimal("30.00"),
        awarded_unit_price=Decimal(price),
        has_result=True,
        secret_budget=False,
        published_on=datetime.date(2026, 11, 1),
        agency_name="Prefeitura Fictícia",
        agency_cnpj="00000000000007",
        state="PA",
        modality=6,
        item_kind="product",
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


def test_decide_writes_screening_decision_to_db_without_touching_session(client):
    item = _make_item()
    pi = _make_public_item(pk=8101)

    response = client.post(
        reverse("pricing:decide", args=[pi.id]),
        {"decision": "accept", "item_id": item.id},
    )

    assert response.status_code == 200
    assert "screening_decisions" not in client.session

    row = ScreeningDecision.objects.get(item=item, candidate_id=pi.id)
    assert row.decision == "accept"
    assert row.recorded_item_id == item.id
    assert row.item_short_description == item.short_description
    assert row.item_description == item.description


def test_decide_atomic_upsert_replaces_decision_and_updates_timestamp(client, monkeypatch):
    item = _make_item()
    pi = _make_public_item(pk=8102)

    t0 = datetime.datetime(2026, 12, 15, 10, 0, 0, tzinfo=datetime.UTC)
    t1 = datetime.datetime(2026, 12, 15, 11, 30, 0, tzinfo=datetime.UTC)
    now = [t0]
    monkeypatch.setattr(timezone, "now", lambda: now[0])

    resp1 = client.post(
        reverse("pricing:decide", args=[pi.id]),
        {"decision": "accept", "item_id": item.id},
    )
    assert resp1.status_code == 200

    row1 = ScreeningDecision.objects.get(item=item, candidate_id=pi.id)
    assert row1.decision == "accept"
    assert row1.created_at == t0
    assert row1.updated_at == t0

    now[0] = t1
    with CaptureQueriesContext(connection) as queries:
        resp2 = client.post(
            reverse("pricing:decide", args=[pi.id]),
            {"decision": "reject", "item_id": item.id},
        )
    assert resp2.status_code == 200

    write_queries = [
        q["sql"]
        for q in queries
        if "pricing_screeningdecision" in q["sql"] and not q["sql"].lstrip().startswith("SELECT")
    ]
    assert len(write_queries) == 1
    assert "ON CONFLICT" in write_queries[0]

    rows = list(ScreeningDecision.objects.filter(item=item, candidate_id=pi.id))
    assert len(rows) == 1
    assert rows[0].decision == "reject"
    assert rows[0].created_at == t0
    assert rows[0].updated_at == t1
    assert rows[0].updated_at > rows[0].created_at


@pytest.mark.django_db(transaction=True)
def test_decide_concurrent_requests_for_different_candidates_both_survive():
    item = _make_item()
    pi_a = _make_public_item(pk=8103, price="24.00")
    pi_b = _make_public_item(pk=8104, price="26.00")

    barrier = threading.Barrier(2)
    statuses: list[int] = []
    errors: list[BaseException] = []

    def worker(candidate_id: int, decision: str) -> None:
        worker_client = Client()
        try:
            barrier.wait(timeout=5)
            resp = worker_client.post(
                reverse("pricing:decide", args=[candidate_id]),
                {"decision": decision, "item_id": item.id},
            )
            statuses.append(resp.status_code)
        except BaseException as exc:
            errors.append(exc)
        finally:
            connections.close_all()

    t1 = threading.Thread(target=worker, args=(pi_a.id, "accept"))
    t2 = threading.Thread(target=worker, args=(pi_b.id, "reject"))
    t1.start()
    t2.start()
    t1.join(timeout=10)
    t2.join(timeout=10)

    assert not errors
    assert statuses == [200, 200]
    saved = dict(
        ScreeningDecision.objects.filter(item=item).values_list("candidate_id", "decision")
    )
    assert saved == {pi_a.id: "accept", pi_b.id: "reject"}
