import pytest
from django.db import connection
from django.db.migrations.executor import MigrationExecutor

pytestmark = pytest.mark.django_db(transaction=True)

HEAD = ("pricing", "0010_screening_decision_event_append_only")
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


def test_screening_audit_migrations_apply_and_reverse_on_the_test_database():
    executor = MigrationExecutor(connection)
    try:
        executor.migrate([BEFORE_AUDIT])
        executor.loader.build_graph()
        tables = connection.introspection.table_names()
        assert "pricing_screeningpresentation" not in tables
        assert "pricing_screeningdecisionevent" not in tables
        assert _audit_triggers() == []

        executor.migrate([HEAD])
        executor.loader.build_graph()
        assert executor.migration_plan([HEAD]) == []
        assert _audit_triggers() == AUDIT_TRIGGERS
    finally:
        executor.loader.build_graph()
        executor.migrate(executor.loader.graph.leaf_nodes())
