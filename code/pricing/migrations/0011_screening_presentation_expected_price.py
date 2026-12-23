from django.db import migrations, models


class Migration(migrations.Migration):
    # Adds the exact expected price, as text, null when none was given. The flag
    # `expected_price_given` stays: rows written before this migration have the flag but no
    # number, and the database refuses the update that would repair them. ADD COLUMN does not fire
    # row triggers, so the append-only guard does not block it.
    dependencies = [
        ("pricing", "0010_screening_decision_event_append_only"),
    ]

    operations = [
        migrations.AddField(
            model_name="screeningpresentation",
            name="expected_price",
            field=models.TextField(blank=True, null=True),
        ),
    ]
