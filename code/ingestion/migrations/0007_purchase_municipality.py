from django.db import migrations, models

# The purchases already collected get their municipality from the records they came from: the
# pages of the daily listing and the records of single purchases. The newest record wins, as in
# the builder, which keeps the table from here on.
FILL_FROM_COLLECTED_RECORDS = r"""
INSERT INTO ingestion_purchasemunicipality (cnpj, year, purchase_sequence, municipality_code)
SELECT DISTINCT ON (cnpj, year, purchase_sequence)
       cnpj, year, purchase_sequence, municipality_code::integer
FROM (
    SELECT purchase -> 'orgaoEntidade' ->> 'cnpj' AS cnpj,
           (purchase ->> 'anoCompra')::integer AS year,
           (purchase ->> 'sequencialCompra')::integer AS purchase_sequence,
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
           split_part(record.endpoint, '/', 8)::integer,
           split_part(record.endpoint, '/', 9)::integer,
           record.payload -> 'unidadeOrgao' ->> 'codigoIbge',
           record.payload -> 'unidadeOrgao' ->> 'ufSigla',
           record.fetched_at,
           record.id
    FROM ingestion_rawrecord AS record
    WHERE record.endpoint ~ '^/api/consulta/v1/orgaos/[0-9]+/compras/[0-9]+/[0-9]+$'
) AS found
WHERE state = 'PA'
  AND municipality_code ~ '^[0-9]{1,9}$'
  AND cnpj IS NOT NULL AND year IS NOT NULL AND purchase_sequence IS NOT NULL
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
