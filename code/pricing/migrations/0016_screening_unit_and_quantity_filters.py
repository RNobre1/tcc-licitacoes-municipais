from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("pricing", "0015_screening_presentation_place_and_range"),
    ]

    operations = [
        migrations.AddField(
            model_name="screeningpresentation",
            name="unit_filter",
            field=models.CharField(blank=True, max_length=50, null=True),
        ),
        migrations.AddField(
            model_name="screeningpresentation",
            name="qty_max",
            field=models.TextField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="screeningpresentation",
            name="qty_min",
            field=models.TextField(blank=True, null=True),
        ),
    ]
