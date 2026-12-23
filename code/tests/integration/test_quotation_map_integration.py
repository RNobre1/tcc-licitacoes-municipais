import datetime
import json
import threading
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.db import connection, connections
from django.db.migrations.executor import MigrationExecutor
from quotation_map_factories import closed_procurement

from ingestion.models import PublicItem
from pricing import issuance
from pricing.estimation import EstimationMethod
from pricing.models import (
    IssuedQuotationMap,
    ItemEstimation,
    PriceSurvey,
    ScreeningDecision,
)
from procurement.models import RequestedItem

pytestmark = [pytest.mark.integration, pytest.mark.django_db(transaction=True)]

RESPONSIBLE = "Responsável Fictício"
TRIGGER_NAME = "pricing_issued_quotation_map_append_only"
FUNCTION_NAME = "pricing_refuse_issued_quotation_map_change"


def _fake_pdf(document):
    return b"%PDF-1.7 documento ficticio " + document.canonical_sha256.encode("ascii")


def _database_has(sql: str, name: str) -> bool:
    with connection.cursor() as cursor:
        cursor.execute(sql, [name])
        return cursor.fetchone()[0] == 1


def test_concurrent_issuance_on_the_same_survey_creates_two_versions_without_error():
    proc = closed_procurement()
    user = get_user_model().objects.create(username="emissor-concorrente")
    barrier = threading.Barrier(2)
    versions: list[int] = []
    errors: list[BaseException] = []

    def issue() -> None:
        try:
            barrier.wait(timeout=5)
            record = issuance.issue_quotation_map(
                proc.id,
                user=user,
                research_responsible=RESPONSIBLE,
                render_pdf=_fake_pdf,
            )
            versions.append(record.version)
        except BaseException as exc:
            errors.append(exc)
        finally:
            connections.close_all()

    threads = [threading.Thread(target=issue) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)

    assert not errors
    assert sorted(versions) == [1, 2]
    stored = IssuedQuotationMap.objects.filter(procurement=proc).order_by("version")
    assert list(stored.values_list("version", flat=True)) == [1, 2]


def _writes_the_survey(proc, item) -> None:
    PriceSurvey.record(
        proc,
        estimation_method=EstimationMethod.MEAN.value,
        methodology_justification="Outra justificativa fictícia.",
    )


def _writes_the_requested_item(proc, item) -> None:
    RequestedItem.objects.filter(pk=item.pk).update(short_description="Item fictício alterado")


def _writes_the_item_estimation(proc, item) -> None:
    ItemEstimation.objects.filter(item_id=item.pk).update(sample_justification="Amostra alterada.")


def _writes_the_screening_decision(proc, item) -> None:
    ScreeningDecision.objects.filter(item_id=item.pk).update(
        manually_disregarded=True,
        disregard_justification="Descartado depois da emissão.",
    )


def _writes_the_public_item(proc, item) -> None:
    PublicItem.objects.update(awarded_unit_price=Decimal("29.00"))


@pytest.mark.parametrize(
    "write",
    [
        pytest.param(_writes_the_survey, id="pesquisa"),
        pytest.param(_writes_the_requested_item, id="item-solicitado"),
        pytest.param(_writes_the_item_estimation, id="estimativa-do-item"),
        pytest.param(_writes_the_screening_decision, id="decisao-de-triagem"),
        pytest.param(_writes_the_public_item, id="registro-publico"),
    ],
)
def test_issuance_holds_every_locked_table_until_the_version_is_written(monkeypatch, write):
    # Each writer goes straight to its own table, from another connection, while the issuance is
    # paused after its locks. The writer must wait; the version must record the rows it locked.
    proc = closed_procurement()
    item = proc.items[0]
    ItemEstimation.objects.create(
        item=item,
        recorded_item_id=item.id,
        sample_justification="Amostra fictícia.",
    )
    user = get_user_model().objects.create(username=f"emissor-trava-{write.__name__}")
    inside = threading.Event()
    release = threading.Event()
    errors: list[BaseException] = []
    real_summarize = issuance.summarize_loaded_procurement_estimation

    def paused_summarize(*args, **kwargs):
        summary = real_summarize(*args, **kwargs)
        inside.set()
        assert release.wait(timeout=10)
        return summary

    monkeypatch.setattr(issuance, "summarize_loaded_procurement_estimation", paused_summarize)

    def issue() -> None:
        try:
            issuance.issue_quotation_map(
                proc.id,
                user=user,
                research_responsible=RESPONSIBLE,
                render_pdf=_fake_pdf,
            )
        except BaseException as exc:
            errors.append(exc)
        finally:
            connections.close_all()

    writer_done = threading.Event()

    def write_from_another_connection() -> None:
        try:
            write(proc, item)
        except BaseException as exc:
            errors.append(exc)
        finally:
            writer_done.set()
            connections.close_all()

    issuer_thread = threading.Thread(target=issue)
    issuer_thread.start()
    assert inside.wait(timeout=10)
    writer_thread = threading.Thread(target=write_from_another_connection)
    writer_thread.start()
    blocked = not writer_done.wait(timeout=1)
    release.set()
    issuer_thread.join(timeout=10)
    writer_thread.join(timeout=10)

    assert blocked, "a escrita passou pela emissão em andamento"
    assert not errors
    assert IssuedQuotationMap.objects.filter(procurement=proc).count() == 1


def test_survey_closed_in_the_gap_before_the_locks_is_never_later_than_the_version(monkeypatch):
    # The close is a real commit from another connection. It lands after the issuance read the
    # clock but before the issuance takes its locks. The version must still record an emission
    # instant no earlier than the close it saw.
    proc = closed_procurement()
    user = get_user_model().objects.create(username="emissor-intervalo")
    real_now = issuance.timezone.now
    first_read = True
    errors: list[BaseException] = []
    writers: list[threading.Thread] = []

    def close_in_another_connection() -> None:
        try:
            closed_at = datetime.datetime.now(datetime.UTC)
            PriceSurvey.objects.filter(procurement=proc).update(closed_at=closed_at)
        except BaseException as exc:
            errors.append(exc)
        finally:
            connections.close_all()

    def gap_clock() -> datetime.datetime:
        nonlocal first_read
        if first_read:
            first_read = False
            instant = real_now()
            writer = threading.Thread(target=close_in_another_connection)
            writers.append(writer)
            writer.start()
            writer.join(timeout=2)
            return instant
        return real_now()

    monkeypatch.setattr(issuance.timezone, "now", gap_clock)

    record = issuance.issue_quotation_map(
        proc.id,
        user=user,
        research_responsible=RESPONSIBLE,
        render_pdf=_fake_pdf,
    )
    for writer in writers:
        writer.join(timeout=10)

    assert not errors
    payload = json.loads(record.canonical_text)
    emitted = datetime.datetime.fromisoformat(payload["emitido_em"])
    closed = datetime.datetime.fromisoformat(payload["pesquisa_encerrada_em"])
    assert emitted >= closed


def test_migration_0005_reverses_cleanly_and_forward_restores_append_only_guard():
    executor = MigrationExecutor(connection)
    leaf_nodes = [node for node in executor.loader.graph.leaf_nodes() if node[0] == "pricing"]
    assert len(leaf_nodes) == 1
    head = leaf_nodes[0]
    node_0004 = ("pricing", "0004_pricesurvey_started_at_closed_at")
    table = IssuedQuotationMap._meta.db_table
    try:
        executor.migrate([node_0004])
        executor.loader.build_graph()
        assert table not in connection.introspection.table_names()
        assert not _database_has(
            "SELECT count(*) FROM pg_trigger WHERE tgname = %s AND NOT tgisinternal",
            TRIGGER_NAME,
        )

        executor.migrate([head])
        executor.loader.build_graph()
        assert table in connection.introspection.table_names()
        assert _database_has(
            "SELECT count(*) FROM pg_trigger WHERE tgname = %s AND NOT tgisinternal",
            TRIGGER_NAME,
        )
        assert _database_has("SELECT count(*) FROM pg_proc WHERE proname = %s", FUNCTION_NAME)
    finally:
        executor = MigrationExecutor(connection)
        executor.loader.build_graph()
        executor.migrate([head])
