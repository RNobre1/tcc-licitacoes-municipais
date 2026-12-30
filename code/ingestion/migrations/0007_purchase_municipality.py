from django.db import migrations, models

# The purchases already collected get their municipality from the records they came from: the
# pages of the daily listing and the records of single purchases. The newest record wins, as in
# the builder, which keeps the table from here on.
FILL_FROM_COLLECTED_RECORDS = r"""
INSERT INTO ingestion_purchasemunicipality (cnpj, year, purchase_sequence, municipality_code)
SELECT DISTINCT ON (cnpj, year, purchase_sequence)
       cnpj,
       CASE WHEN year ~ '^[0-9]{4}$' THEN year::integer END,
       CASE WHEN purchase_sequence ~ '^[0-9]{1,9}$' THEN purchase_sequence::integer END,
       CASE WHEN municipality_code ~ '^[0-9]{7}$' THEN municipality_code::integer END
FROM (
    SELECT purchase -> 'orgaoEntidade' ->> 'cnpj' AS cnpj,
           purchase ->> 'anoCompra' AS year,
           purchase ->> 'sequencialCompra' AS purchase_sequence,
           purchase -> 'unidadeOrgao' ->> 'codigoIbge' AS municipality_code,
           purchase -> 'unidadeOrgao' ->> 'ufSigla' AS state,
           record.fetched_at,
           record.id
    FROM ingestion_rawrecord AS record
    CROSS JOIN LATERAL jsonb_array_elements(
        CASE WHEN jsonb_typeof(record.payload -> 'data') = 'array'
             THEN record.payload -> 'data' ELSE '[]'::jsonb END
    ) AS purchase
    WHERE record.endpoint = '/api/consulta/v1/contratacoes/publicacao'
    UNION ALL
    SELECT split_part(record.endpoint, '/', 6),
           split_part(record.endpoint, '/', 8),
           split_part(record.endpoint, '/', 9),
           record.payload -> 'unidadeOrgao' ->> 'codigoIbge',
           record.payload -> 'unidadeOrgao' ->> 'ufSigla',
           record.fetched_at,
           record.id
    FROM ingestion_rawrecord AS record
    WHERE record.endpoint ~ '^/api/consulta/v1/orgaos/[0-9]+/compras/[0-9]+/[0-9]+$'
) AS found
-- A strange record is left out instead of stopping the migration. The planner may run the casts
-- before the filter, so the subquery keeps text and each cast below is guarded again.
WHERE state = 'PA'
  AND length(cnpj) <= 14
  AND year ~ '^[0-9]{4}$'
  AND purchase_sequence ~ '^[0-9]{1,9}$'
  AND municipality_code ~ '^[0-9]{7}$'
ORDER BY cnpj, year, purchase_sequence, fetched_at DESC, id DESC
"""


class Migration(migrations.Migration):
    dependencies = [
        ("ingestion", "0006_widen_publicitem_decimals"),
    ]

    operations = [
        migrations.CreateModel(
            name="PurchaseMunicipality",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True, primary_key=True, serialize=False, verbose_name="ID"
                    ),
                ),
                ("cnpj", models.CharField(max_length=14)),
                ("year", models.PositiveIntegerField()),
                ("purchase_sequence", models.PositiveIntegerField()),
                ("municipality_code", models.PositiveIntegerField(db_index=True)),
            ],
            options={
                "constraints": [
                    models.UniqueConstraint(
                        fields=("cnpj", "year", "purchase_sequence"),
                        name="unique_purchase_municipality",
                    )
                ],
            },
        ),
        migrations.RunSQL(FILL_FROM_COLLECTED_RECORDS, migrations.RunSQL.noop),
    ]
