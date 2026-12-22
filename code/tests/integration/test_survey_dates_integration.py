import datetime
import threading
import time
from decimal import Decimal
from unittest.mock import patch

import pytest
from django.db import IntegrityError, connection, connections, transaction
from django.db.migrations.executor import MigrationExecutor
from django.test import RequestFactory
from django.utils import timezone

from ingestion.models import PublicItem
from pricing.estimation import EstimationMethod
from pricing.models import ItemEstimation, PriceSurvey, ScreeningDecision
from pricing.views import close_survey
from procurement.models import Procurement, RequestedItem

pytestmark = [pytest.mark.integration, pytest.mark.django_db(transaction=True)]


def test_price_survey_dates_check_constraint_enforces_started_before_or_equal_closed():
    t0 = datetime.datetime(2026, 12, 22, 12, 0, tzinfo=datetime.UTC)
    t1 = datetime.datetime(2026, 12, 22, 14, 0, tzinfo=datetime.UTC)
    t2 = datetime.datetime(2026, 12, 22, 15, 0, tzinfo=datetime.UTC)

    proc_unstarted = Procurement.objects.create(title="Processo sem início")
    with pytest.raises(IntegrityError), transaction.atomic():
        PriceSurvey.objects.create(
            procurement=proc_unstarted,
            started_at=None,
            closed_at=t1,
        )

    proc_inverted = Procurement.objects.create(title="Processo com datas invertidas")
    with pytest.raises(IntegrityError), transaction.atomic():
        PriceSurvey.objects.create(
            procurement=proc_inverted,
            started_at=t1,
            closed_at=t0,
        )

    proc_equal = Procurement.objects.create(title="Processo datas iguais")
    survey_equal = PriceSurvey.objects.create(
        procurement=proc_equal,
        started_at=t1,
        closed_at=t1,
    )
    assert survey_equal.started_at == t1
    assert survey_equal.closed_at == t1

    proc_ordered = Procurement.objects.create(title="Processo datas ordenadas")
    survey_ordered = PriceSurvey.objects.create(
        procurement=proc_ordered,
        started_at=t1,
        closed_at=t2,
    )
    assert survey_ordered.started_at == t1
    assert survey_ordered.closed_at == t2


def test_concurrent_record_started_keeps_first_instant():
    # 1. Existing survey row with started_at=None: concurrent writer blocked on row lock
    # cannot overwrite the first committed started_at.
    proc_existing = Procurement.objects.create(title="Concorrência linha existente")
    PriceSurvey.objects.create(
        procurement=proc_existing,
        estimation_method=EstimationMethod.MEAN.value,
        started_at=None,
    )
    t_first = datetime.datetime(2026, 12, 22, 10, 0, tzinfo=datetime.UTC)
    t_second = datetime.datetime(2026, 12, 22, 11, 0, tzinfo=datetime.UTC)

    first_locked = threading.Event()
    errors: list[BaseException] = []

    def first_writer() -> None:
        try:
            with transaction.atomic():
                PriceSurvey.objects.filter(
                    procurement=proc_existing,
                    started_at__isnull=True,
                ).update(started_at=t_first, updated_at=t_first)
                first_locked.set()
                time.sleep(0.15)
        except BaseException as exc:
            errors.append(exc)
        finally:
            connections.close_all()

    def second_writer() -> None:
        try:
            assert first_locked.wait(timeout=5)
            with patch.object(timezone, "now", return_value=t_second):
                PriceSurvey.record_started(proc_existing)
        except BaseException as exc:
            errors.append(exc)
        finally:
            connections.close_all()

    t1 = threading.Thread(target=first_writer)
    t2 = threading.Thread(target=second_writer)
    t1.start()
    t2.start()
    t1.join(timeout=10)
    t2.join(timeout=10)

    assert not errors
    survey = PriceSurvey.objects.get(procurement=proc_existing)
    assert survey.started_at == t_first
    assert survey.estimation_method == EstimationMethod.MEAN.value

    # 2. Missing PriceSurvey row: concurrent record_started calls leave a single row
    # with the earliest winning timestamp and no IntegrityError.
    proc_new = Procurement.objects.create(title="Concorrência criação")
    barrier = threading.Barrier(2)
    race_timestamps = [
        datetime.datetime(2026, 12, 22, 9, 0, tzinfo=datetime.UTC),
        datetime.datetime(2026, 12, 22, 9, 30, tzinfo=datetime.UTC),
    ]
    race_errors: list[BaseException] = []

    def race_worker(ts: datetime.datetime) -> None:
        try:
            barrier.wait(timeout=5)
            with patch.object(timezone, "now", return_value=ts):
                PriceSurvey.record_started(proc_new)
        except BaseException as exc:
            race_errors.append(exc)
        finally:
            connections.close_all()

    w1 = threading.Thread(target=race_worker, args=(race_timestamps[0],))
    w2 = threading.Thread(target=race_worker, args=(race_timestamps[1],))
    w1.start()
    w2.start()
    w1.join(timeout=10)
    w2.join(timeout=10)

    assert not race_errors
    created = PriceSurvey.objects.get(procurement=proc_new)
    assert created.started_at in race_timestamps


def _make_integration_public_item(pk: int, price: str = "10.00") -> PublicItem:
    return PublicItem.objects.create(
        id=pk,
        cnpj="00000000000008",
        year=2026,
        purchase_sequence=20000 + pk,
        item_number=1,
        description=f"Item integração {pk}",
        unit="pacote",
        quantity=Decimal("10"),
        estimated_unit_price=Decimal("20.00"),
        awarded_unit_price=Decimal(price),
        has_result=True,
        secret_budget=False,
        published_on=datetime.date(2026, 11, 1),
        agency_name=f"Órgão {pk}",
        agency_cnpj="00000000000008",
        state="PA",
        modality=6,
        item_kind="product",
    )


def test_concurrent_screening_decision_record_serializes_before_after_state():
    t_start = datetime.datetime(2026, 12, 22, 12, 0, tzinfo=datetime.UTC)
    t_close = datetime.datetime(2026, 12, 22, 13, 0, tzinfo=datetime.UTC)
    t_one = datetime.datetime(2026, 12, 22, 16, 0, tzinfo=datetime.UTC)
    t_two = datetime.datetime(2026, 12, 22, 15, 0, tzinfo=datetime.UTC)
    thread_now: dict[int, datetime.datetime] = {}

    proc = Procurement.objects.create(title="Concorrência ScreeningDecision.record")
    item = RequestedItem.objects.create(
        procurement=proc,
        short_description="Papel A4",
        description="Papel sulfite A4",
        quantity=Decimal("10"),
        unit="CAT:PCT",
    )
    pi = _make_integration_public_item(9801, price="10.00")

    try:
        with patch.object(
            timezone, "now", side_effect=lambda: thread_now.get(threading.get_ident(), t_start)
        ):
            PriceSurvey.record_started(proc)
            ScreeningDecision.record(item=item, candidate_id=pi.id, decision="accept")
            thread_now[threading.get_ident()] = t_close
            PriceSurvey.close(proc)

            t1_before_write = threading.Event()
            t2_done = threading.Event()
            t1_ident: list[int] = []
            errors: list[BaseException] = []
            orig_bulk_create = ScreeningDecision.objects.bulk_create

            def wrapped_bulk_create(*args, **kwargs):
                if t1_ident and threading.get_ident() == t1_ident[0]:
                    t1_before_write.set()
                    t2_done.wait(timeout=0.35)
                return orig_bulk_create(*args, **kwargs)

            def first_writer() -> None:
                try:
                    t1_ident.append(threading.get_ident())
                    thread_now[threading.get_ident()] = t_one
                    ScreeningDecision.record(item=item, candidate_id=pi.id, decision="accept")
                except BaseException as exc:
                    errors.append(exc)
                finally:
                    t1_before_write.set()
                    connections.close_all()

            def second_writer() -> None:
                try:
                    assert t1_before_write.wait(timeout=5)
                    thread_now[threading.get_ident()] = t_two
                    ScreeningDecision.record(item=item, candidate_id=pi.id, decision="reject")
                except BaseException as exc:
                    errors.append(exc)
                finally:
                    t2_done.set()
                    connections.close_all()

            with patch.object(
                ScreeningDecision.objects, "bulk_create", side_effect=wrapped_bulk_create
            ):
                t1 = threading.Thread(target=first_writer)
                t2 = threading.Thread(target=second_writer)
                t1.start()
                t2.start()
                t1.join(timeout=10)
                t2.join(timeout=10)

        assert not errors
        decision = ScreeningDecision.objects.get(item=item, candidate_id=pi.id).decision
        closed_at = PriceSurvey.objects.get(procurement=proc).closed_at
        assert (decision == "reject" and closed_at == t_two) or (
            decision == "accept" and closed_at == t_one
        )
    finally:
        proc.delete()
        pi.delete()


def test_concurrent_price_survey_record_serializes_before_after_state():
    t_start = datetime.datetime(2026, 12, 22, 12, 0, tzinfo=datetime.UTC)
    t_close = datetime.datetime(2026, 12, 22, 13, 0, tzinfo=datetime.UTC)
    t_one = datetime.datetime(2026, 12, 22, 16, 0, tzinfo=datetime.UTC)
    t_two = datetime.datetime(2026, 12, 22, 15, 0, tzinfo=datetime.UTC)
    thread_now: dict[int, datetime.datetime] = {}

    proc = Procurement.objects.create(title="Concorrência PriceSurvey.record")
    RequestedItem.objects.create(
        procurement=proc,
        short_description="Papel A4",
        description="Papel sulfite A4",
        quantity=Decimal("10"),
        unit="CAT:PCT",
    )

    try:
        with patch.object(
            timezone, "now", side_effect=lambda: thread_now.get(threading.get_ident(), t_start)
        ):
            PriceSurvey.record_started(proc)
            PriceSurvey.record(
                proc,
                estimation_method=EstimationMethod.MEAN.value,
                methodology_justification="Média inicial.",
            )
            thread_now[threading.get_ident()] = t_close
            PriceSurvey.close(proc)

            t1_before_write = threading.Event()
            t2_done = threading.Event()
            t1_ident: list[int] = []
            errors: list[BaseException] = []
            orig_bulk_create = PriceSurvey.objects.bulk_create

            def wrapped_bulk_create(*args, **kwargs):
                if t1_ident and threading.get_ident() == t1_ident[0]:
                    t1_before_write.set()
                    t2_done.wait(timeout=0.35)
                return orig_bulk_create(*args, **kwargs)

            def first_writer() -> None:
                try:
                    t1_ident.append(threading.get_ident())
                    thread_now[threading.get_ident()] = t_one
                    PriceSurvey.record(
                        proc,
                        estimation_method=EstimationMethod.MEAN.value,
                        methodology_justification="Justificativa T1.",
                    )
                except BaseException as exc:
                    errors.append(exc)
                finally:
                    t1_before_write.set()
                    connections.close_all()

            def second_writer() -> None:
                try:
                    assert t1_before_write.wait(timeout=5)
                    thread_now[threading.get_ident()] = t_two
                    PriceSurvey.record(
                        proc,
                        estimation_method=EstimationMethod.MEDIAN.value,
                        methodology_justification="Justificativa T2.",
                    )
                except BaseException as exc:
                    errors.append(exc)
                finally:
                    t2_done.set()
                    connections.close_all()

            with patch.object(PriceSurvey.objects, "bulk_create", side_effect=wrapped_bulk_create):
                t1 = threading.Thread(target=first_writer)
                t2 = threading.Thread(target=second_writer)
                t1.start()
                t2.start()
                t1.join(timeout=10)
                t2.join(timeout=10)

        assert not errors
        survey = PriceSurvey.objects.get(procurement=proc)
        assert (
            survey.estimation_method == EstimationMethod.MEDIAN.value and survey.closed_at == t_two
        ) or (
            survey.estimation_method == EstimationMethod.MEAN.value and survey.closed_at == t_one
        )
    finally:
        proc.delete()


def test_concurrent_item_estimation_record_method_serializes_before_after_state():
    t_start = datetime.datetime(2026, 12, 22, 12, 0, tzinfo=datetime.UTC)
    t_close = datetime.datetime(2026, 12, 22, 13, 0, tzinfo=datetime.UTC)
    t_one = datetime.datetime(2026, 12, 22, 16, 0, tzinfo=datetime.UTC)
    t_two = datetime.datetime(2026, 12, 22, 15, 0, tzinfo=datetime.UTC)
    thread_now: dict[int, datetime.datetime] = {}

    proc = Procurement.objects.create(title="Concorrência ItemEstimation.record_method")
    item = RequestedItem.objects.create(
        procurement=proc,
        short_description="Papel A4",
        description="Papel sulfite A4",
        quantity=Decimal("10"),
        unit="CAT:PCT",
    )

    try:
        with patch.object(
            timezone, "now", side_effect=lambda: thread_now.get(threading.get_ident(), t_start)
        ):
            PriceSurvey.record_started(proc)
            PriceSurvey.record(
                proc,
                estimation_method=EstimationMethod.MEAN.value,
                methodology_justification="Média da pesquisa.",
            )
            thread_now[threading.get_ident()] = t_close
            PriceSurvey.close(proc)

            t1_before_write = threading.Event()
            t2_done = threading.Event()
            t1_ident: list[int] = []
            errors: list[BaseException] = []
            orig_bulk_create = ItemEstimation.objects.bulk_create

            def wrapped_bulk_create(*args, **kwargs):
                if t1_ident and threading.get_ident() == t1_ident[0]:
                    t1_before_write.set()
                    t2_done.wait(timeout=0.35)
                return orig_bulk_create(*args, **kwargs)

            def first_writer() -> None:
                try:
                    t1_ident.append(threading.get_ident())
                    thread_now[threading.get_ident()] = t_one
                    ItemEstimation.record_method(
                        item=item,
                        estimation_method="",
                        method_justification="",
                    )
                except BaseException as exc:
                    errors.append(exc)
                finally:
                    t1_before_write.set()
                    connections.close_all()

            def second_writer() -> None:
                try:
                    assert t1_before_write.wait(timeout=5)
                    thread_now[threading.get_ident()] = t_two
                    ItemEstimation.record_method(
                        item=item,
                        estimation_method=EstimationMethod.MIN.value,
                        method_justification="Menor valor.",
                    )
                except BaseException as exc:
                    errors.append(exc)
                finally:
                    t2_done.set()
                    connections.close_all()

            with patch.object(
                ItemEstimation.objects, "bulk_create", side_effect=wrapped_bulk_create
            ):
                t1 = threading.Thread(target=first_writer)
                t2 = threading.Thread(target=second_writer)
                t1.start()
                t2.start()
                t1.join(timeout=10)
                t2.join(timeout=10)

        assert not errors
        est = ItemEstimation.objects.get(item=item)
        survey = PriceSurvey.objects.get(procurement=proc)
        assert (
            est.estimation_method == EstimationMethod.MIN.value and survey.closed_at == t_two
        ) or (est.estimation_method == "" and survey.closed_at == t_one)
    finally:
        proc.delete()


def test_concurrent_close_survey_and_price_survey_record_prevents_closing_invalid_state():
    t_start = datetime.datetime(2026, 12, 22, 12, 0, tzinfo=datetime.UTC)
    t_close = datetime.datetime(2026, 12, 22, 13, 0, tzinfo=datetime.UTC)
    t_two = datetime.datetime(2026, 12, 22, 15, 0, tzinfo=datetime.UTC)
    thread_now: dict[int, datetime.datetime] = {}

    proc = Procurement.objects.create(title="Concorrência close_survey")
    item = RequestedItem.objects.create(
        procurement=proc,
        short_description="Papel A4",
        description="Papel sulfite A4",
        quantity=Decimal("10"),
        unit="CAT:PCT",
    )
    pis = [_make_integration_public_item(9811 + i, price="10.00") for i in range(3)]

    try:
        with patch.object(
            timezone, "now", side_effect=lambda: thread_now.get(threading.get_ident(), t_start)
        ):
            PriceSurvey.record_started(proc)
            PriceSurvey.record(
                proc,
                estimation_method=EstimationMethod.MEAN.value,
                methodology_justification="Média válida.",
            )
            for pi in pis:
                ScreeningDecision.record(item=item, candidate_id=pi.id, decision="accept")

            t1_before_close = threading.Event()
            t2_done = threading.Event()
            t1_ident: list[int] = []
            errors: list[BaseException] = []
            close_statuses: list[int] = []
            rf = RequestFactory()
            orig_close = PriceSurvey.close

            def wrapped_close(cls, *args, **kwargs):
                if t1_ident and threading.get_ident() == t1_ident[0]:
                    t1_before_close.set()
                    t2_done.wait(timeout=0.35)
                return orig_close(*args, **kwargs)

            def closer_thread() -> None:
                try:
                    t1_ident.append(threading.get_ident())
                    thread_now[threading.get_ident()] = t_close
                    request = rf.post(f"/pricing/survey/{proc.id}/close/")
                    response = close_survey(request, proc.id)
                    close_statuses.append(response.status_code)
                except BaseException as exc:
                    errors.append(exc)
                finally:
                    t1_before_close.set()
                    connections.close_all()

            def mutator_thread() -> None:
                try:
                    assert t1_before_close.wait(timeout=5)
                    thread_now[threading.get_ident()] = t_two
                    PriceSurvey.record(
                        proc,
                        estimation_method="",
                        methodology_justification="",
                    )
                except BaseException as exc:
                    errors.append(exc)
                finally:
                    t2_done.set()
                    connections.close_all()

            with patch.object(PriceSurvey, "close", classmethod(wrapped_close)):
                t1 = threading.Thread(target=closer_thread)
                t2 = threading.Thread(target=mutator_thread)
                t1.start()
                t2.start()
                t1.join(timeout=10)
                t2.join(timeout=10)

        assert not errors
        assert len(close_statuses) == 1
        survey = PriceSurvey.objects.get(procurement=proc)
        assert not (survey.closed_at == t_close and survey.estimation_method == "")
        assert (close_statuses[0] == 400 and survey.closed_at is None) or (
            close_statuses[0] == 302 and survey.closed_at == t_two
        )
    finally:
        proc.delete()
        PublicItem.objects.filter(id__in=[p.id for p in pis]).delete()


def test_migration_0004_backfills_started_at_from_live_queries_and_reverses_cleanly():
    executor = MigrationExecutor(connection)
    leaf_nodes = [node for node in executor.loader.graph.leaf_nodes() if node[0] == "pricing"]
    assert len(leaf_nodes) == 1
    latest_pricing_node = leaf_nodes[0]
    node_0003 = ("pricing", "0003_itemestimation_pricesurvey_and_more")

    created_procurement_ids: list[int] = []
    try:
        executor.migrate([node_0003])
        executor.loader.build_graph()
        assert executor.migration_plan([latest_pricing_node])

        old_state = executor.loader.project_state([node_0003])
        OldProcurement = old_state.apps.get_model("procurement", "Procurement")
        OldRequestedItem = old_state.apps.get_model("procurement", "RequestedItem")
        OldPriceSurvey = old_state.apps.get_model("pricing", "PriceSurvey")
        OldScreeningQuery = old_state.apps.get_model("pricing", "ScreeningQuery")

        t_earliest = datetime.datetime(2026, 12, 10, 14, 0, tzinfo=datetime.UTC)
        t_later = datetime.datetime(2026, 12, 11, 16, 0, tzinfo=datetime.UTC)
        t_existing = datetime.datetime(2026, 12, 12, 15, 30, tzinfo=datetime.UTC)
        t_deleted = datetime.datetime(2026, 12, 9, 10, 0, tzinfo=datetime.UTC)

        # 1. Procurement missing PriceSurvey with two items: min(created_at) wins
        proc_missing = OldProcurement.objects.create(title="Migração sem PriceSurvey")
        created_procurement_ids.append(proc_missing.id)
        item_m1 = OldRequestedItem.objects.create(
            procurement=proc_missing,
            short_description="Item 1",
            description="Descrição 1",
            quantity=Decimal("10"),
            unit="CAT:UN",
        )
        item_m2 = OldRequestedItem.objects.create(
            procurement=proc_missing,
            short_description="Item 2",
            description="Descrição 2",
            quantity=Decimal("5"),
            unit="CAT:PCT",
        )
        q_later = OldScreeningQuery.objects.create(
            item=item_m1,
            recorded_item_id=item_m1.id,
            query_text="Descrição 1",
        )
        q_earliest = OldScreeningQuery.objects.create(
            item=item_m2,
            recorded_item_id=item_m2.id,
            query_text="Descrição 2",
        )
        OldScreeningQuery.objects.filter(pk=q_later.pk).update(created_at=t_later)
        OldScreeningQuery.objects.filter(pk=q_earliest.pk).update(created_at=t_earliest)

        # 2. Procurement with existing PriceSurvey: preserves method/justification, fills started_at
        proc_existing = OldProcurement.objects.create(title="Migração com PriceSurvey")
        created_procurement_ids.append(proc_existing.id)
        OldPriceSurvey.objects.create(
            procurement=proc_existing,
            estimation_method=EstimationMethod.MEDIAN.value,
            methodology_justification="Mediana prévia.",
        )
        item_e = OldRequestedItem.objects.create(
            procurement=proc_existing,
            short_description="Item E",
            description="Descrição E",
            quantity=Decimal("2"),
            unit="CAT:UN",
        )
        q_existing = OldScreeningQuery.objects.create(
            item=item_e,
            recorded_item_id=item_e.id,
            query_text="Descrição E",
        )
        OldScreeningQuery.objects.filter(pk=q_existing.pk).update(created_at=t_existing)

        # 3. Procurement with only deleted-item ScreeningQuery (item=None): ignored
        proc_deleted = OldProcurement.objects.create(title="Migração item excluído")
        created_procurement_ids.append(proc_deleted.id)
        q_deleted = OldScreeningQuery.objects.create(
            item=None,
            recorded_item_id=999999,
            query_text="Órfão",
        )
        OldScreeningQuery.objects.filter(pk=q_deleted.pk).update(created_at=t_deleted)

        # 4. Procurement with PriceSurvey and no ScreeningQuery: started_at remains None
        proc_empty = OldProcurement.objects.create(title="Migração sem consultas")
        created_procurement_ids.append(proc_empty.id)
        OldPriceSurvey.objects.create(
            procurement=proc_empty,
            estimation_method=EstimationMethod.MEAN.value,
            methodology_justification="Média.",
        )

        # Apply forward to head (0004)
        executor.migrate([latest_pricing_node])
        executor.loader.build_graph()
        assert executor.migration_plan([latest_pricing_node]) == []

        new_state = executor.loader.project_state([latest_pricing_node])
        NewPriceSurvey = new_state.apps.get_model("pricing", "PriceSurvey")

        s_missing = NewPriceSurvey.objects.get(procurement_id=proc_missing.id)
        assert s_missing.started_at == t_earliest
        assert s_missing.closed_at is None
        assert s_missing.estimation_method == ""

        s_existing = NewPriceSurvey.objects.get(procurement_id=proc_existing.id)
        assert s_existing.started_at == t_existing
        assert s_existing.closed_at is None
        assert s_existing.estimation_method == EstimationMethod.MEDIAN.value
        assert s_existing.methodology_justification == "Mediana prévia."

        assert not NewPriceSurvey.objects.filter(procurement_id=proc_deleted.id).exists()

        s_empty = NewPriceSurvey.objects.get(procurement_id=proc_empty.id)
        assert s_empty.started_at is None
        assert s_empty.closed_at is None

        # Verify reverse migration runs cleanly (reverse data step is noop)
        executor.migrate([node_0003])
        executor.loader.build_graph()
        assert executor.migration_plan([latest_pricing_node])
    finally:
        executor = MigrationExecutor(connection)
        executor.migrate([latest_pricing_node])
        if created_procurement_ids:
            Procurement.objects.filter(id__in=created_procurement_ids).delete()
        from pricing.models import ScreeningQuery

        ScreeningQuery.objects.filter(item__isnull=True, recorded_item_id=999999).delete()
