from django.db import migrations, models


class Migration(migrations.Migration):
    """Unit and quantity filters (presentations), and the unit equivalence of a decision.

    Forward: every new column is nullable or empty, and the two decision columns keep an empty
    database default, so a decision written by the code from before them still stores.

    Backward: it is not lossless once a `confirm_unit` event exists. Events are never deleted, so
    the constraint on the event actions cannot be put back over them, and the reversal fails.
    Without such an event, going back and forward keeps every row.
    """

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
        migrations.AddField(
            model_name="screeningdecision",
            name="equivalent_to_unit",
            field=models.CharField(blank=True, db_default="", default="", max_length=50),
        ),
        migrations.AddField(
            model_name="screeningdecision",
            name="unit_equivalence_justification",
            field=models.TextField(blank=True, db_default="", default=""),
        ),
        migrations.AddConstraint(
            model_name="screeningdecision",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    models.Q(("equivalent_to_unit", ""), ("unit_equivalence_justification", "")),
                    models.Q(
                        ("decision", "accept"),
                        models.Q(("equivalent_to_unit", ""), _negated=True),
                        models.Q(
                            ("unit_equivalence_justification__regex", r"^\s*$"), _negated=True
                        ),
                        _connector="AND",
                    ),
                    _connector="OR",
                ),
                name="valid_unit_equivalence",
            ),
        ),
        migrations.RemoveConstraint(
            model_name="screeningdecisionevent",
            name="valid_screening_decision_event_action",
        ),
        migrations.AlterField(
            model_name="screeningdecisionevent",
            name="action",
            field=models.CharField(
                choices=[
                    ("accept", "Aceitar"),
                    ("reject", "Descartar"),
                    ("disregard", "Desconsiderar"),
                    ("restore", "Voltar a considerar"),
                    ("confirm_unit", "Confirmar unidade equivalente"),
                    ("withdraw_unit", "Desfazer a equivalência"),
                ],
                max_length=16,
            ),
        ),
        migrations.AddConstraint(
            model_name="screeningdecisionevent",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    (
                        "action__in",
                        [
                            "accept",
                            "reject",
                            "disregard",
                            "restore",
                            "confirm_unit",
                            "withdraw_unit",
                        ],
                    )
                ),
                name="valid_screening_decision_event_action",
            ),
        ),
    ]
