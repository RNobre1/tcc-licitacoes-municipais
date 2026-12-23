from django.db import migrations

# Migration 0005 pattern, extended for the one exception: the item reference of a row may be
# nulled when the item is deleted, and nothing else in the row may change.
# The immediate trigger checks the row shape. A deferred constraint trigger checks at commit
# that the item is really gone, so a raw UPDATE that nulls a live item's reference fails.
# Known limit, as in 0005: TRUNCATE is not covered and the database owner can drop the triggers.
REFUSE_CHANGE_FUNCTION_SQL = """
CREATE OR REPLACE FUNCTION pricing_refuse_screening_audit_change()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION
            'Registro da triagem é somente de inclusão: alteração e exclusão são recusadas.';
    END IF;
    IF OLD.item_id IS NOT NULL AND NEW.item_id IS NULL
       AND to_jsonb(NEW) - 'item_id' = to_jsonb(OLD) - 'item_id' THEN
        RETURN NEW;
    END IF;
    RAISE EXCEPTION
        'Registro da triagem é somente de inclusão: alteração e exclusão são recusadas.';
END;
$$;
"""

CONFIRM_ITEM_RELEASED_FUNCTION_SQL = """
CREATE OR REPLACE FUNCTION pricing_confirm_screening_item_released()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    IF EXISTS (SELECT 1 FROM procurement_requesteditem WHERE id = OLD.item_id) THEN
        RAISE EXCEPTION
            'A referência ao item só pode ser anulada quando o item é apagado.';
    END IF;
    RETURN NULL;
END;
$$;
"""

CREATE_PRESENTATION_TRIGGERS_SQL = """
CREATE TRIGGER pricing_screening_presentation_append_only
BEFORE UPDATE OR DELETE ON pricing_screeningpresentation
FOR EACH ROW EXECUTE FUNCTION pricing_refuse_screening_audit_change();

CREATE CONSTRAINT TRIGGER pricing_screening_presentation_item_released
AFTER UPDATE ON pricing_screeningpresentation
DEFERRABLE INITIALLY DEFERRED
FOR EACH ROW
WHEN (OLD.item_id IS NOT NULL AND NEW.item_id IS NULL)
EXECUTE FUNCTION pricing_confirm_screening_item_released();
"""

DROP_PRESENTATION_TRIGGERS_SQL = """
DROP TRIGGER IF EXISTS pricing_screening_presentation_item_released
ON pricing_screeningpresentation;
DROP TRIGGER IF EXISTS pricing_screening_presentation_append_only
ON pricing_screeningpresentation;
"""

DROP_FUNCTIONS_SQL = """
DROP FUNCTION IF EXISTS pricing_confirm_screening_item_released();
DROP FUNCTION IF EXISTS pricing_refuse_screening_audit_change();
"""


class Migration(migrations.Migration):
    dependencies = [
        ("pricing", "0007_screening_presentation"),
    ]

    operations = [
        migrations.RunSQL(
            sql=[
                REFUSE_CHANGE_FUNCTION_SQL,
                CONFIRM_ITEM_RELEASED_FUNCTION_SQL,
                CREATE_PRESENTATION_TRIGGERS_SQL,
            ],
            reverse_sql=[DROP_PRESENTATION_TRIGGERS_SQL, DROP_FUNCTIONS_SQL],
        ),
    ]
