import datetime

import pytest
from django.db import connection
from django.db.migrations.executor import MigrationExecutor

pytestmark = pytest.mark.django_db(transaction=True)

PREVIOUS = ("pricing", "0010_screening_decision_event_append_only")
HEAD = ("pricing", "0011_screening_presentation_expected_price")
BEFORE_AUDIT = ("pricing", "0006_quotation_map_timestamp")
AUDIT_TRIGGERS = [
    "pricing_screening_decision_event_append_only",
    "pricing_screening_decision_event_item_released",
    "pricing_screening_presentation_append_only",
    "pricing_screening_presentation_item_released",
]


def _audit_triggers() -> list[str]:
    with connection.cursor() as cur:
        cur.execute(
            "SELECT tgname FROM pg_trigger "
            "WHERE tgrelid IN (to_regclass('pricing_screeningpresentation'), "
            "to_regclass('pricing_screeningdecisionevent')) AND NOT tgisinternal "
            "ORDER BY tgname"
        )
        return [row[0] for row in cur.fetchall()]


def _presentation_columns() -> set[str]:
    with connection.cursor() as cur:
        description = connection.introspection.get_table_description(
            cur, "pricing_screeningpresentation"
        )
    return {column.name for column in description}


def test_screening_audit_migrations_apply_and_reverse_on_the_test_database():
    executor = MigrationExecutor(connection)
    try:
        executor.migrate([BEFORE_AUDIT])
        executor.loader.build_graph()
        tables = connection.introspection.table_names()
        assert "pricing_screeningpresentation" not in tables
        assert "pricing_screeningdecisionevent" not in tables
        assert _audit_triggers() == []

        executor.migrate([PREVIOUS])
        executor.loader.build_graph()
        assert "expected_price_given" in _presentation_columns()
        assert "expected_price" not in _presentation_columns()

        executor.migrate([HEAD])
        executor.loader.build_graph()
        assert executor.migration_plan([HEAD]) == []
        assert _audit_triggers() == AUDIT_TRIGGERS
        assert {"expected_price_given", "expected_price"} <= _presentation_columns()
    finally:
        executor.loader.build_graph()
        executor.migrate(executor.loader.graph.leaf_nodes())


def test_row_written_before_0011_keeps_its_flag_and_has_no_number(django_user_model):
    executor = MigrationExecutor(connection)
    try:
        executor.migrate([PREVIOUS])
        executor.loader.build_graph()
        old_model = executor.loader.project_state([PREVIOUS]).apps.get_model(
            "pricing", "ScreeningPresentation"
        )
        viewer = django_user_model.objects.create_user(username="servidora-antes-da-0011")
        old_row = old_model.objects.create(
            recorded_item_id=1,
            presented_to_id=viewer.pk,
            query_text="Papel sulfite A4",
            is_item_text=True,
            expected_price_given=True,
            window_start=datetime.date(2025, 12, 1),
            window_end=datetime.date(2026, 12, 22),
            outcome="found",
            candidates=[],
        )

        executor.migrate([HEAD])
        executor.loader.build_graph()

        with connection.cursor() as cur:
            cur.execute(
                "SELECT expected_price_given, expected_price FROM pricing_screeningpresentation "
                "WHERE id = %s",
                [old_row.pk],
            )
            assert cur.fetchone() == (True, None)
    finally:
        executor.loader.build_graph()
        executor.migrate(executor.loader.graph.leaf_nodes())
