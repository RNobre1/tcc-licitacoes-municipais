from django.db import migrations

# The functions come from 0008; the event table gets the same triggers as the presentation.
CREATE_EVENT_TRIGGERS_SQL = """
CREATE TRIGGER pricing_screening_decision_event_append_only
BEFORE UPDATE OR DELETE ON pricing_screeningdecisionevent
FOR EACH ROW EXECUTE FUNCTION pricing_refuse_screening_audit_change();

CREATE CONSTRAINT TRIGGER pricing_screening_decision_event_item_released
AFTER UPDATE ON pricing_screeningdecisionevent
DEFERRABLE INITIALLY DEFERRED
FOR EACH ROW
WHEN (OLD.item_id IS NOT NULL AND NEW.item_id IS NULL)
EXECUTE FUNCTION pricing_confirm_screening_item_released();
"""

DROP_EVENT_TRIGGERS_SQL = """
DROP TRIGGER IF EXISTS pricing_screening_decision_event_item_released
ON pricing_screeningdecisionevent;
DROP TRIGGER IF EXISTS pricing_screening_decision_event_append_only
ON pricing_screeningdecisionevent;
"""


class Migration(migrations.Migration):
    dependencies = [
        ("pricing", "0009_screening_decision_event"),
        ("pricing", "0008_screening_presentation_append_only"),
    ]

    operations = [
        migrations.RunSQL(
            sql=[CREATE_EVENT_TRIGGERS_SQL],
            reverse_sql=[DROP_EVENT_TRIGGERS_SQL],
        ),
    ]
