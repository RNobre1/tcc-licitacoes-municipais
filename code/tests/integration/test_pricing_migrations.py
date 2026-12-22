import pytest
from django.db import connection
from django.db.migrations.executor import MigrationExecutor

pytestmark = [pytest.mark.integration, pytest.mark.django_db(transaction=True)]


def test_pricing_c37b_migration_applies_and_reverses_cleanly():
    executor = MigrationExecutor(connection)
    leaf_nodes = [node for node in executor.loader.graph.leaf_nodes() if node[0] == "pricing"]
    assert len(leaf_nodes) == 1
    latest_pricing_node = leaf_nodes[0]
    assert latest_pricing_node != ("pricing", "0002_screeningdecision")

    try:
        # Reverse to 0002
        executor.migrate([("pricing", "0002_screeningdecision")])
        executor.loader.build_graph()
        assert executor.migration_plan([latest_pricing_node])

        # Seed a ScreeningDecision row using the 0002 schema
        old_state = executor.loader.project_state([("pricing", "0002_screeningdecision")])
        OldProcurement = old_state.apps.get_model("procurement", "Procurement")
        OldRequestedItem = old_state.apps.get_model("procurement", "RequestedItem")
        OldScreeningDecision = old_state.apps.get_model("pricing", "ScreeningDecision")

        proc = OldProcurement.objects.create(title="Processo pré-migração")
        item = OldRequestedItem.objects.create(
            procurement=proc,
            short_description="Item antigo",
            description="Descrição do item pré-migração",
            quantity="5",
            unit="CAT:UN",
        )
        OldScreeningDecision.objects.create(
            item=item,
            recorded_item_id=item.id,
            item_short_description=item.short_description,
            item_description=item.description,
            candidate_id=777,
            decision="accept",
        )

        # Apply forward to latest C37b migration and verify existing data stays intact
        executor.migrate([latest_pricing_node])
        executor.loader.build_graph()
        assert executor.migration_plan([latest_pricing_node]) == []

        new_state = executor.loader.project_state([latest_pricing_node])
        NewScreeningDecision = new_state.apps.get_model("pricing", "ScreeningDecision")
        preserved = NewScreeningDecision.objects.get(item_id=item.id, candidate_id=777)
        assert preserved.decision == "accept"
        assert preserved.manually_disregarded is False
        assert preserved.disregard_justification == ""

        # Clean up synthetic rows before leaving
        NewScreeningDecision.objects.filter(pk=preserved.pk).delete()
        new_state.apps.get_model("procurement", "Procurement").objects.filter(pk=proc.pk).delete()
    finally:
        # Guarantee test database ends at head even if an assertion failed
        executor = MigrationExecutor(connection)
        executor.migrate([latest_pricing_node])
