import datetime
from dataclasses import asdict
from decimal import Decimal

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext

from ingestion.models import PublicItem, RawRecord
from pricing.provenance import (
    ProvenanceRequest,
    resolve_price_provenance,
    resolve_prices_provenance,
)

pytestmark = pytest.mark.django_db


def _create_public_item_with_records(
    *,
    cnpj: str = "00000000000000",
    year: int = 2026,
    purchase_sequence: int = 1,
    item_number: int = 1,
    awarded_price: Decimal = Decimal("27.8000"),
    listing_payload: dict | None = None,
    single_purchase_payload: dict | None = None,
    items_payload: list | None = None,
    results_payload: list | None = None,
    pub_fetched_at: datetime.datetime | None = None,
    items_fetched_at: datetime.datetime | None = None,
    results_fetched_at: datetime.datetime | None = None,
    include_pub: bool = True,
    include_items: bool = True,
    include_results: bool = True,
) -> PublicItem:
    pi = PublicItem.objects.create(
        cnpj=cnpj,
        year=year,
        purchase_sequence=purchase_sequence,
        item_number=item_number,
        description="DEMO-Papel sulfite A4 75g/m2",
        unit="UNIDADE",
        unit_normalized="UNIDADE",
        quantity=Decimal("100.0000"),
        estimated_unit_price=Decimal("28.5000"),
        awarded_unit_price=awarded_price,
        has_result=True,
        secret_budget=False,
        published_on=datetime.date(2026, 11, 1),
        agency_name="Prefeitura Fictícia A",
        agency_cnpj=cnpj,
        state="PA",
        modality=6,
        item_kind="product",
    )
    t_pub = pub_fetched_at or datetime.datetime(2026, 11, 2, 10, 0, tzinfo=datetime.UTC)
    t_items = items_fetched_at or datetime.datetime(2026, 11, 2, 10, 5, tzinfo=datetime.UTC)
    t_res = results_fetched_at or datetime.datetime(2026, 11, 2, 10, 10, tzinfo=datetime.UTC)

    control = f"{cnpj}-1-{purchase_sequence:06d}/{year}"

    if include_pub:
        if single_purchase_payload is not None:
            pub_rec = RawRecord.objects.create(
                endpoint=f"/api/consulta/v1/orgaos/{cnpj}/compras/{year}/{purchase_sequence}",
                params={},
                fetched_at=t_pub,
                payload=single_purchase_payload,
                status_code=200,
            )
        else:
            payload = listing_payload or {
                "data": [
                    {
                        "orgaoEntidade": {
                            "cnpj": cnpj,
                            "razaoSocial": "Prefeitura Fictícia A",
                        },
                        "anoCompra": year,
                        "sequencialCompra": purchase_sequence,
                        "numeroControlePNCP": control,
                        "dataPublicacaoPncp": "2026-11-01T08:30:00",
                        "modalidadeId": 6,
                        "unidadeOrgao": {
                            "nomeUnidade": "Secretaria Municipal de Administração Fictícia",
                            "municipioNome": "Município Fictício Alfa",
                            "ufSigla": "PA",
                        },
                    }
                ]
            }
            pub_rec = RawRecord.objects.create(
                endpoint="/api/consulta/v1/contratacoes/publicacao",
                params={"dataInicial": "20261101", "dataFinal": "20261101", "pagina": 1},
                fetched_at=t_pub,
                payload=payload,
                status_code=200,
            )
        pi.raw_records.add(pub_rec)

    if include_items:
        it_rec = RawRecord.objects.create(
            endpoint=f"/api/pncp/v1/orgaos/{cnpj}/compras/{year}/{purchase_sequence}/itens",
            params={"pagina": 1, "tamanhoPagina": 500},
            fetched_at=t_items,
            payload=items_payload
            if items_payload is not None
            else [
                {
                    "numeroItem": item_number,
                    "descricao": "DEMO-Papel sulfite A4 75g/m2 resma com 500 folhas",
                    "unidadeMedida": "RESMA",
                    "quantidade": 100.25,
                }
            ],
            status_code=200,
        )
        pi.raw_records.add(it_rec)

    if include_results:
        res_rec = RawRecord.objects.create(
            endpoint=(
                f"/api/pncp/v1/orgaos/{cnpj}/compras/{year}/{purchase_sequence}"
                f"/itens/{item_number}/resultados"
            ),
            params={},
            fetched_at=t_res,
            payload=results_payload
            if results_payload is not None
            else [
                {
                    "numeroItem": item_number,
                    "sequencialResultado": 2,
                    "dataResultado": "2026-10-28",
                    "numeroControlePNCPCompra": control,
                    "valorUnitarioHomologado": 27.8,
                    "situacaoCompraItemResultadoNome": "Informado",
                    "dataCancelamento": None,
                    "niFornecedor": "99999999999",
                    "nomeRazaoSocialFornecedor": "DEMO-Pessoa Física Sigilosa",
                }
            ],
            status_code=200,
        )
        pi.raw_records.add(res_rec)

    return pi


def test_resolve_provenance_from_listing_publication_and_excludes_supplier():
    t_res = datetime.datetime(2026, 11, 2, 13, 45, tzinfo=datetime.UTC)
    pi = _create_public_item_with_records(results_fetched_at=t_res)

    resolution = resolve_price_provenance(pi, Decimal("27.8000"))

    assert resolution.ok is True
    assert resolution.failure is None
    prov = resolution.provenance
    assert prov is not None
    assert prov.agency_name == "Prefeitura Fictícia A"
    assert prov.agency_cnpj == "00000000000000"
    assert prov.purchasing_unit == "Secretaria Municipal de Administração Fictícia"
    assert prov.municipality == "Município Fictício Alfa"
    assert prov.state == "PA"
    assert prov.pncp_control_number == "00000000000000-1-000001/2026"
    assert prov.item_number == 1
    assert prov.result_sequence == 2
    assert prov.result_date == datetime.date(2026, 10, 28)
    assert prov.modality_name == "Pregão - Eletrônico"
    assert prov.published_on == datetime.date(2026, 11, 1)
    assert prov.source_description == "DEMO-Papel sulfite A4 75g/m2 resma com 500 folhas"
    assert prov.source_unit == "RESMA"
    assert prov.source_quantity == Decimal("100.25")
    assert prov.awarded_unit_price == Decimal("27.8")
    assert prov.portal_url == "https://pncp.gov.br/app/editais/00000000000000/2026/1"
    assert (
        prov.result_api_url
        == "https://pncp.gov.br/api/pncp/v1/orgaos/00000000000000/compras/2026/1/itens/1/resultados"
    )
    assert prov.fetched_at == t_res

    serialized = str(asdict(prov))
    assert "99999999999" not in serialized
    assert "DEMO-Pessoa Física Sigilosa" not in serialized
    assert "Fornecedor" not in serialized


def test_resolve_provenance_from_single_purchase_record():
    pi = _create_public_item_with_records(
        cnpj="99999999999999",
        purchase_sequence=12,
        item_number=3,
        awarded_price=Decimal("15.1250"),
        single_purchase_payload={
            "orgaoEntidade": {"cnpj": "99999999999999", "razaoSocial": "Prefeitura Fictícia B"},
            "anoCompra": 2026,
            "sequencialCompra": 12,
            "numeroControlePNCP": "99999999999999-1-000012/2026",
            "dataPublicacaoPncp": "2026-11-05T09:00:00",
            "modalidadeId": 8,
            "modalidadeNome": "Dispensa de Licitação",
            "unidadeOrgao": {
                "nomeUnidade": "Fundo Municipal de Saúde Fictício",
                "municipioNome": "Município Fictício Beta",
                "ufSigla": "PA",
            },
        },
        items_payload=[
            {
                "numeroItem": 3,
                "descricao": "DEMO-Álcool etílico 70%",
                "unidadeMedida": "FRASCO",
                "quantidade": 50,
            }
        ],
        results_payload=[
            {
                "numeroItem": 3,
                "sequencialResultado": 1,
                "dataResultado": "2026-11-06T14:00:00",
                "numeroControlePNCPCompra": "99999999999999-1-000012/2026",
                "valorUnitarioHomologado": 15.125,
                "situacaoCompraItemResultadoNome": "Informado",
                "dataCancelamento": None,
            }
        ],
    )

    resolution = resolve_price_provenance(pi, Decimal("15.1250"))
    assert resolution.ok is True
    assert resolution.provenance is not None
    assert resolution.provenance.modality_name == "Dispensa de Licitação"
    assert resolution.provenance.result_date == datetime.date(2026, 11, 6)
    assert resolution.provenance.awarded_unit_price == Decimal("15.125")


def test_resolve_provenance_picks_most_recent_result_matching_calculation_price():
    pi = _create_public_item_with_records(
        awarded_price=Decimal("20.0000"),
        include_results=False,
    )
    control = "00000000000000-1-000001/2026"
    endpoint = "/api/pncp/v1/orgaos/00000000000000/compras/2026/1/itens/1/resultados"

    older_matching = RawRecord.objects.create(
        endpoint=endpoint,
        params={},
        fetched_at=datetime.datetime(2026, 11, 2, 10, 0, tzinfo=datetime.UTC),
        payload=[
            {
                "numeroItem": 1,
                "sequencialResultado": 1,
                "dataResultado": "2026-10-20",
                "numeroControlePNCPCompra": control,
                "valorUnitarioHomologado": 20.0,
                "situacaoCompraItemResultadoNome": "Informado",
                "dataCancelamento": None,
            }
        ],
    )
    newer_matching = RawRecord.objects.create(
        endpoint=endpoint,
        params={},
        fetched_at=datetime.datetime(2026, 11, 3, 10, 0, tzinfo=datetime.UTC),
        payload=[
            {
                "numeroItem": 1,
                "sequencialResultado": 2,
                "dataResultado": "2026-10-25",
                "numeroControlePNCPCompra": control,
                "valorUnitarioHomologado": 20.0,
                "situacaoCompraItemResultadoNome": "Informado",
                "dataCancelamento": None,
            }
        ],
    )
    newest_different_price = RawRecord.objects.create(
        endpoint=endpoint,
        params={},
        fetched_at=datetime.datetime(2026, 11, 4, 10, 0, tzinfo=datetime.UTC),
        payload=[
            {
                "numeroItem": 1,
                "sequencialResultado": 3,
                "dataResultado": "2026-10-28",
                "numeroControlePNCPCompra": control,
                "valorUnitarioHomologado": 25.0,
                "situacaoCompraItemResultadoNome": "Informado",
                "dataCancelamento": None,
            }
        ],
    )
    pi.raw_records.add(older_matching, newer_matching, newest_different_price)

    resolution = resolve_price_provenance(pi, Decimal("20.00"))
    assert resolution.ok is True
    assert resolution.provenance is not None
    assert resolution.provenance.result_sequence == 2
    assert resolution.provenance.fetched_at == newer_matching.fetched_at


def test_resolve_provenance_refuses_demo_candidate():
    resolution = resolve_price_provenance(
        None,
        Decimal("10.00"),
        candidate_id=900001,
        agency_name="DEMO Órgão",
    )
    assert resolution.ok is False
    assert resolution.provenance is None
    assert resolution.failure is not None
    assert resolution.failure.reason_code == "demo_candidate"
    assert "demonstração" in resolution.failure.missing_summary.lower()
    assert "descartar o candidato na triagem" in resolution.failure.action_hint


def test_resolve_provenance_refuses_missing_control_number():
    pi = _create_public_item_with_records(
        listing_payload={
            "data": [
                {
                    "orgaoEntidade": {"cnpj": "00000000000000", "razaoSocial": "Prefeitura A"},
                    "anoCompra": 2026,
                    "sequencialCompra": 1,
                    "dataPublicacaoPncp": "2026-11-01T08:30:00",
                    "modalidadeId": 6,
                    "unidadeOrgao": {"ufSigla": "PA"},
                }
            ]
        }
    )
    resolution = resolve_price_provenance(pi, Decimal("27.80"))
    assert resolution.ok is False
    assert resolution.failure is not None
    assert resolution.failure.reason_code == "missing_control_number"


def test_resolve_provenance_refuses_missing_result_control_number():
    pi = _create_public_item_with_records(
        results_payload=[
            {
                "numeroItem": 1,
                "sequencialResultado": 1,
                "dataResultado": "2026-10-28",
                "valorUnitarioHomologado": 27.8,
                "situacaoCompraItemResultadoNome": "Informado",
                "dataCancelamento": None,
            }
        ]
    )
    resolution = resolve_price_provenance(pi, Decimal("27.80"))
    assert resolution.ok is False
    assert resolution.failure is not None
    assert resolution.failure.reason_code == "missing_result_control_number"


def test_resolve_provenance_refuses_mismatched_control_numbers():
    pi = _create_public_item_with_records(
        results_payload=[
            {
                "numeroItem": 1,
                "sequencialResultado": 1,
                "dataResultado": "2026-10-28",
                "numeroControlePNCPCompra": "99999999999999-1-999999/2026",
                "valorUnitarioHomologado": 27.8,
                "situacaoCompraItemResultadoNome": "Informado",
                "dataCancelamento": None,
            }
        ]
    )
    resolution = resolve_price_provenance(pi, Decimal("27.80"))
    assert resolution.ok is False
    assert resolution.failure is not None
    assert resolution.failure.reason_code == "mismatched_control_number"


def test_resolve_provenance_refuses_missing_result_sequence():
    pi = _create_public_item_with_records(
        results_payload=[
            {
                "numeroItem": 1,
                "dataResultado": "2026-10-28",
                "numeroControlePNCPCompra": "00000000000000-1-000001/2026",
                "valorUnitarioHomologado": 27.8,
                "situacaoCompraItemResultadoNome": "Informado",
                "dataCancelamento": None,
            }
        ]
    )
    resolution = resolve_price_provenance(pi, Decimal("27.80"))
    assert resolution.ok is False
    assert resolution.failure is not None
    assert resolution.failure.reason_code == "missing_result_sequence"


def test_resolve_provenance_refuses_missing_item_number_in_result_or_missing_items_record():
    pi_no_res_item = _create_public_item_with_records(
        purchase_sequence=10,
        results_payload=[
            {
                "sequencialResultado": 1,
                "dataResultado": "2026-10-28",
                "numeroControlePNCPCompra": "00000000000000-1-000010/2026",
                "valorUnitarioHomologado": 27.8,
                "situacaoCompraItemResultadoNome": "Informado",
                "dataCancelamento": None,
            }
        ],
    )
    res1 = resolve_price_provenance(pi_no_res_item, Decimal("27.80"))
    assert res1.ok is False
    assert res1.failure is not None
    assert res1.failure.reason_code == "missing_item_number"

    pi_no_items_rec = _create_public_item_with_records(
        purchase_sequence=11,
        include_items=False,
    )
    res2 = resolve_price_provenance(pi_no_items_rec, Decimal("27.80"))
    assert res2.ok is False
    assert res2.failure is not None
    assert res2.failure.reason_code == "missing_item_record"


def test_resolve_provenance_refuses_when_no_stored_result_matches_calculation_price():
    pi = _create_public_item_with_records(awarded_price=Decimal("27.8000"))
    resolution = resolve_price_provenance(pi, Decimal("29.0000"))
    assert resolution.ok is False
    assert resolution.failure is not None
    assert resolution.failure.reason_code == "no_matching_result_price"


def test_batch_provenance_uses_constant_query_count_and_extracts_listing_in_postgres():
    # Create a large listing payload with 200 unrelated purchases alongside 5 real ones.
    other_purchases = [
        {
            "orgaoEntidade": {"cnpj": "99999999999999", "razaoSocial": f"Prefeitura Extra {i}"},
            "anoCompra": 2026,
            "sequencialCompra": 1000 + i,
            "numeroControlePNCP": f"99999999999999-1-{1000 + i:06d}/2026",
            "dataPublicacaoPncp": "2026-11-01T08:00:00",
            "modalidadeId": 6,
            "unidadeOrgao": {"ufSigla": "PA"},
        }
        for i in range(200)
    ]
    target_purchases = [
        {
            "orgaoEntidade": {"cnpj": "00000000000000", "razaoSocial": f"Prefeitura Batch {i}"},
            "anoCompra": 2026,
            "sequencialCompra": 100 + i,
            "numeroControlePNCP": f"00000000000000-1-{100 + i:06d}/2026",
            "dataPublicacaoPncp": "2026-11-01T08:30:00",
            "modalidadeId": 6,
            "unidadeOrgao": {
                "nomeUnidade": f"Unidade {i}",
                "municipioNome": f"Município Fictício {i}",
                "ufSigla": "PA",
            },
        }
        for i in range(1, 6)
    ]
    big_listing = RawRecord.objects.create(
        endpoint="/api/consulta/v1/contratacoes/publicacao",
        params={"dataInicial": "20261101", "dataFinal": "20261101", "pagina": 1},
        fetched_at=datetime.datetime(2026, 11, 2, 10, 0, tzinfo=datetime.UTC),
        payload={"data": other_purchases + target_purchases},
        status_code=200,
    )

    items = []
    for i in range(1, 6):
        pi = _create_public_item_with_records(
            purchase_sequence=100 + i,
            item_number=1,
            awarded_price=Decimal(f"{10 + i}.0000"),
            include_pub=False,
            items_payload=[
                {
                    "numeroItem": 1,
                    "descricao": f"DEMO-Item Batch {i}",
                    "unidadeMedida": "UNIDADE",
                    "quantidade": 10,
                }
            ],
            results_payload=[
                {
                    "numeroItem": 1,
                    "sequencialResultado": 1,
                    "dataResultado": "2026-10-28",
                    "numeroControlePNCPCompra": f"00000000000000-1-{100 + i:06d}/2026",
                    "valorUnitarioHomologado": float(10 + i),
                    "situacaoCompraItemResultadoNome": "Informado",
                    "dataCancelamento": None,
                }
            ],
        )
        pi.raw_records.add(big_listing)
        items.append(pi)

    requests = [
        ProvenanceRequest(
            candidate_id=pi.id,
            price=pi.awarded_unit_price,
            public_item=pi,
            agency_name=pi.agency_name,
        )
        for pi in items
    ]

    with CaptureQueriesContext(connection) as queries:
        resolved = resolve_prices_provenance(requests)

    # Constant number of batch queries (no N+1 per item) and PostgreSQL JSONB extraction.
    assert len(queries) <= 4
    assert any("jsonb_array_elements" in q["sql"] for q in queries)
    # The full 205-entry listing payload must not be selected wholesale.
    assert not any(
        "ingestion_rawrecord" in q["sql"]
        and "payload" in q["sql"]
        and "jsonb_array_elements" not in q["sql"]
        and str(big_listing.id) in q["sql"]
        for q in queries
    )
    for pi in items:
        res = resolved[(pi.id, pi.awarded_unit_price)]
        assert res.ok is True
        assert res.provenance is not None
        assert res.provenance.pncp_control_number == (
            f"00000000000000-1-{pi.purchase_sequence:06d}/2026"
        )


OTHER_CNPJ = "11111111111111"
RIGHT_CONTROL = "00000000000000-1-000001/2026"
OTHER_CNPJ_CONTROL = "11111111111111-1-000001/2026"


def _listing_entry(*, cnpj: str, year: int, sequence: int, control: str, agency: str, unit: str):
    return {
        "orgaoEntidade": {"cnpj": cnpj, "razaoSocial": agency},
        "anoCompra": year,
        "sequencialCompra": sequence,
        "numeroControlePNCP": control,
        "dataPublicacaoPncp": "2026-11-01T08:30:00",
        "modalidadeId": 6,
        "unidadeOrgao": {
            "nomeUnidade": unit,
            "municipioNome": "Município Fictício Beta",
            "ufSigla": "PA",
        },
    }


def _link_raw_record(pi: PublicItem, *, endpoint: str, payload, fetched_at) -> None:
    record = RawRecord.objects.create(
        endpoint=endpoint,
        params={},
        fetched_at=fetched_at,
        payload=payload,
        status_code=200,
    )
    pi.raw_records.add(record)


def test_provenance_never_confuses_other_purchases_or_items_with_the_right_one():
    # One publication page: the right purchase first, then a purchase of another CNPJ and a
    # purchase of another year with the same sequence. The SQL keeps the last match, so both
    # decoys would win if CNPJ or year were dropped from the join.
    listing = {
        "data": [
            _listing_entry(
                cnpj="00000000000000",
                year=2026,
                sequence=1,
                control=RIGHT_CONTROL,
                agency="Prefeitura Fictícia A",
                unit="Secretaria Municipal de Administração Fictícia",
            ),
            _listing_entry(
                cnpj=OTHER_CNPJ,
                year=2026,
                sequence=1,
                control=OTHER_CNPJ_CONTROL,
                agency="Prefeitura Fictícia B",
                unit="Secretaria Fictícia de Obras",
            ),
            _listing_entry(
                cnpj="00000000000000",
                year=2025,
                sequence=1,
                control="00000000000000-1-000001/2025",
                agency="Prefeitura Fictícia A",
                unit="Secretaria Fictícia de Saúde",
            ),
        ]
    }
    pi = _create_public_item_with_records(listing_payload=listing)
    later = datetime.datetime(2026, 11, 3, 10, 0, tzinfo=datetime.UTC)

    # One foreign record of each kind, all fetched after the right ones and all carrying the
    # calculation price, so only the address checks keep them out.
    _link_raw_record(
        pi,
        endpoint=f"/api/consulta/v1/orgaos/{OTHER_CNPJ}/compras/2026/1",
        payload={"numeroControlePNCP": OTHER_CNPJ_CONTROL, "unidadeOrgao": {}},
        fetched_at=later,
    )
    _link_raw_record(
        pi,
        endpoint=f"/api/pncp/v1/orgaos/{OTHER_CNPJ}/compras/2026/1/itens",
        payload=[
            {
                "numeroItem": 1,
                "descricao": "DEMO-Item de outro órgão",
                "unidadeMedida": "CAIXA",
                "quantidade": 5,
            }
        ],
        fetched_at=later + datetime.timedelta(minutes=5),
    )
    _link_raw_record(
        pi,
        endpoint=f"/api/pncp/v1/orgaos/{OTHER_CNPJ}/compras/2026/1/itens/1/resultados",
        payload=[
            {
                "numeroItem": 1,
                "sequencialResultado": 9,
                "dataResultado": "2026-10-29",
                "numeroControlePNCPCompra": OTHER_CNPJ_CONTROL,
                "valorUnitarioHomologado": 27.8,
                "situacaoCompraItemResultadoNome": "Informado",
                "dataCancelamento": None,
            }
        ],
        fetched_at=later + datetime.timedelta(minutes=10),
    )

    resolution = resolve_price_provenance(pi, Decimal("27.8000"))

    assert resolution.ok is True, resolution.failure
    prov = resolution.provenance
    assert prov is not None
    assert prov.agency_name == "Prefeitura Fictícia A"
    assert prov.agency_cnpj == "00000000000000"
    assert prov.purchasing_unit == "Secretaria Municipal de Administração Fictícia"
    assert prov.pncp_control_number == RIGHT_CONTROL
    assert prov.result_sequence == 2
    assert prov.source_description == "DEMO-Papel sulfite A4 75g/m2 resma com 500 folhas"
    assert prov.result_api_url.startswith("https://pncp.gov.br/api/pncp/v1/orgaos/00000000000000/")


def test_provenance_refuses_result_whose_item_number_diverges_from_the_item():
    diverging_result = [
        {
            "numeroItem": 2,
            "sequencialResultado": 2,
            "dataResultado": "2026-10-28",
            "numeroControlePNCPCompra": RIGHT_CONTROL,
            "valorUnitarioHomologado": 27.8,
            "situacaoCompraItemResultadoNome": "Informado",
            "dataCancelamento": None,
        }
    ]
    pi = _create_public_item_with_records(results_payload=diverging_result)

    resolution = resolve_price_provenance(pi, Decimal("27.8000"))

    assert resolution.ok is False
    assert resolution.failure is not None
    assert resolution.failure.reason_code == "mismatched_item_number"
