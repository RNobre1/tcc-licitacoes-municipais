import io
import json
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from django.core.management import CommandError, call_command
from django.utils import timezone

from ingestion.builder import build_public_items
from ingestion.models import PublicItem, RawRecord
from pricing.estimation import calculate_mean, calculate_median, calculate_min


@pytest.mark.integration
@pytest.mark.django_db
def test_public_item_secret_budget_and_usable_price():
    secret_item = PublicItem.objects.create(
        cnpj="00000000000000",
        year=2026,
        purchase_sequence=1,
        item_number=1,
        description="Fictitious secret item",
        unit="UNIDADE",
        quantity=Decimal("10.0000"),
        estimated_unit_price=Decimal("0.0000"),
        awarded_unit_price=None,
        secret_budget=True,
        published_on=date(2026, 10, 26),
        agency_name="Prefeitura Fictícia",
        agency_cnpj="00000000000000",
        state="PA",
        modality=6,
        item_kind="product",
    )

    assert secret_item.has_usable_estimated_price is False
    assert secret_item.usable_estimated_unit_price is None

    # An item with secret_budget must never reach calculation functions as a price
    usable_prices = [
        item.usable_estimated_unit_price
        for item in [secret_item]
        if item.usable_estimated_unit_price is not None
    ]
    assert usable_prices == []

    with pytest.raises(ValueError, match="At least one price is required"):
        calculate_mean(usable_prices)

    normal_item = PublicItem.objects.create(
        cnpj="00000000000000",
        year=2026,
        purchase_sequence=1,
        item_number=2,
        description="Fictitious normal item",
        unit="UNIDADE",
        quantity=Decimal("10.0000"),
        estimated_unit_price=Decimal("28.5000"),
        awarded_unit_price=Decimal("25.0000"),
        secret_budget=False,
        published_on=date(2026, 10, 26),
        agency_name="Prefeitura Fictícia",
        agency_cnpj="00000000000000",
        state="PA",
        modality=6,
        item_kind="product",
    )

    assert normal_item.has_usable_estimated_price is True
    assert normal_item.usable_estimated_unit_price == Decimal("28.5000")

    active_prices = [
        item.usable_estimated_unit_price
        for item in [secret_item, normal_item]
        if item.usable_estimated_unit_price is not None
    ]
    assert active_prices == [Decimal("28.5000")]
    assert calculate_mean(active_prices) == Decimal("28.5000")
    assert calculate_median(active_prices) == Decimal("28.5000")
    assert calculate_min(active_prices) == Decimal("28.5000")


@pytest.mark.integration
@pytest.mark.django_db
def test_build_public_items_uses_service_name_even_when_code_is_material():
    t1 = timezone.now()
    cnpj = "00000000000001"
    RawRecord.objects.create(
        endpoint="/api/consulta/v1/contratacoes/publicacao",
        params={"pagina": 1},
        fetched_at=t1,
        payload={
            "data": [
                {
                    "orgaoEntidade": {"cnpj": cnpj, "razaoSocial": "Prefeitura Fictícia"},
                    "anoCompra": 2026,
                    "sequencialCompra": 1,
                    "dataPublicacaoPncp": "2026-10-26T08:00:00",
                    "modalidadeId": 6,
                    "unidadeOrgao": {"ufSigla": "PA"},
                }
            ]
        },
        status_code=200,
    )
    RawRecord.objects.create(
        endpoint=f"/api/pncp/v1/orgaos/{cnpj}/compras/2026/1/itens",
        params={"pagina": 1},
        fetched_at=t1,
        payload=[
            {
                "numeroItem": 1,
                "descricao": "DEMO-Serviço de apoio",
                "quantidade": 1.0,
                "unidadeMedida": "UNIDADE",
                "valorUnitarioEstimado": 20.0,
                "temResultado": False,
                "orcamentoSigiloso": False,
                "materialOuServico": "M",
                "materialOuServicoNome": "Material de serviço",
            }
        ],
        status_code=200,
    )

    assert build_public_items(failed_purchases_file=None) == 1
    assert PublicItem.objects.get().item_kind == "service"


@pytest.mark.integration
@pytest.mark.django_db
def test_build_public_items_builds_items_with_provenance_and_results():
    t1 = timezone.now()

    pub_record = RawRecord.objects.create(
        endpoint="/api/consulta/v1/contratacoes/publicacao",
        params={"pagina": 1, "dataInicial": "20261026", "dataFinal": "20261030", "uf": "PA"},
        fetched_at=t1,
        payload={
            "data": [
                {
                    "orgaoEntidade": {
                        "cnpj": "00000000000000",
                        "razaoSocial": "Prefeitura Municipal Fictícia",
                    },
                    "anoCompra": 2026,
                    "sequencialCompra": 1,
                    "numeroControlePNCP": "00000000000000-1-000001/2026",
                    "dataPublicacaoPncp": "2026-10-26T08:00:00",
                    "modalidadeId": 6,
                    "unidadeOrgao": {"ufSigla": "PA"},
                }
            ]
        },
        status_code=200,
    )

    item_endpoint = "/api/pncp/v1/orgaos/00000000000000/compras/2026/1/itens"
    item_record = RawRecord.objects.create(
        endpoint=item_endpoint,
        params={"pagina": 1},
        fetched_at=t1,
        payload=[
            {
                "numeroItem": 1,
                "descricao": "DEMO-Produto de escritório",
                "quantidade": 100.0,
                "unidadeMedida": "UNIDADE",
                "valorUnitarioEstimado": 28.5,
                "temResultado": True,
                "orcamentoSigiloso": False,
                "materialOuServico": "M",
            },
            {
                "numeroItem": 2,
                "descricao": "DEMO-Serviço de manutenção",
                "quantidade": 12.0,
                "unidadeMedida": "MÊS",
                "valorUnitarioEstimado": 1500.0,
                "temResultado": False,
                "orcamentoSigiloso": False,
                "materialOuServico": "S",
            },
        ],
        status_code=200,
    )

    result_endpoint = "/api/pncp/v1/orgaos/00000000000000/compras/2026/1/itens/1/resultados"
    res_record = RawRecord.objects.create(
        endpoint=result_endpoint,
        params={},
        fetched_at=t1,
        payload=[
            {
                "numeroItem": 1,
                "situacaoCompraItemResultadoNome": "Informado",
                "dataCancelamento": None,
                "valorUnitarioHomologado": 27.8,
                "quantidadeHomologada": 100.0,
                "dataResultado": "2026-10-28",
                "nomeRazaoSocialFornecedor": "DEMO-Fornecedor Vencedor",
            }
        ],
        status_code=200,
    )

    count = build_public_items(failed_purchases_file=None)
    assert count == 2
    assert PublicItem.objects.count() == 2

    item_1 = PublicItem.objects.get(
        cnpj="00000000000000", year=2026, purchase_sequence=1, item_number=1
    )
    assert item_1.pncp_key == ("00000000000000", 2026, 1, 1)
    assert item_1.description == "DEMO-Produto de escritório"
    assert item_1.unit == "UNIDADE"
    assert item_1.quantity == Decimal("100.0000")
    assert item_1.estimated_unit_price == Decimal("28.5000")
    assert item_1.awarded_unit_price == Decimal("27.8000")
    assert item_1.item_kind == "product"
    assert item_1.state == "PA"
    assert item_1.modality == 6
    assert item_1.published_on == date(2026, 10, 26)
    assert item_1.agency_name == "Prefeitura Municipal Fictícia"
    assert set(item_1.raw_records.all()) == {pub_record, item_record, res_record}

    item_2 = PublicItem.objects.get(
        cnpj="00000000000000", year=2026, purchase_sequence=1, item_number=2
    )
    assert item_2.pncp_key == ("00000000000000", 2026, 1, 2)
    assert item_2.unit_normalized == "mês"
    assert item_2.awarded_unit_price is None
    assert item_2.item_kind == "service"
    assert set(item_2.raw_records.all()) == {pub_record, item_record}


@pytest.mark.integration
@pytest.mark.django_db
def test_build_public_items_is_idempotent():
    t1 = timezone.now()
    RawRecord.objects.create(
        endpoint="/api/consulta/v1/contratacoes/publicacao",
        params={"pagina": 1},
        fetched_at=t1,
        payload={
            "data": [
                {
                    "orgaoEntidade": {"cnpj": "00000000000000", "razaoSocial": "Prefeitura"},
                    "anoCompra": 2026,
                    "sequencialCompra": 1,
                    "dataPublicacaoPncp": "2026-10-26T08:00:00",
                    "modalidadeId": 6,
                    "unidadeOrgao": {"ufSigla": "PA"},
                }
            ]
        },
        status_code=200,
    )
    RawRecord.objects.create(
        endpoint="/api/pncp/v1/orgaos/00000000000000/compras/2026/1/itens",
        params={"pagina": 1},
        fetched_at=t1,
        payload=[
            {
                "numeroItem": 1,
                "descricao": "DEMO-Item",
                "quantidade": 10.0,
                "unidadeMedida": "UNIDADE",
                "valorUnitarioEstimado": 50.0,
                "temResultado": False,
                "orcamentoSigiloso": False,
                "materialOuServico": "M",
            }
        ],
        status_code=200,
    )

    first_run = build_public_items(failed_purchases_file=None)
    assert first_run == 1
    assert PublicItem.objects.count() == 1

    second_run = build_public_items(failed_purchases_file=None)
    assert second_run == 1
    assert PublicItem.objects.count() == 1


@pytest.mark.integration
@pytest.mark.django_db
def test_build_public_items_skips_items_without_publication_metadata():
    """B1: an items page without publication metadata is NEVER built."""
    t1 = timezone.now()
    RawRecord.objects.create(
        endpoint="/api/pncp/v1/orgaos/99999999000199/compras/2026/99/itens",
        params={"pagina": 1},
        fetched_at=t1,
        payload=[
            {
                "numeroItem": 1,
                "descricao": "DEMO-Item sem publicacao",
                "quantidade": 1.0,
                "unidadeMedida": "UNIDADE",
                "valorUnitarioEstimado": 10.0,
                "temResultado": False,
                "orcamentoSigiloso": False,
                "materialOuServico": "M",
            }
        ],
        status_code=200,
    )

    result = build_public_items(failed_purchases_file=None)
    assert PublicItem.objects.count() == 0
    assert result == 0
    assert getattr(result, "skipped_without_publication", 0) == 1


@pytest.mark.integration
@pytest.mark.django_db
def test_build_public_items_supports_single_purchase_raw_record():
    """B1: single purchase endpoint fills metadata for purchases missing from publication pages."""
    t1 = timezone.now()
    # Single purchase record
    RawRecord.objects.create(
        endpoint="/api/consulta/v1/orgaos/00000000000000/compras/2026/5",
        params={},
        fetched_at=t1,
        payload={
            "orgaoEntidade": {"cnpj": "00000000000000", "razaoSocial": "Secretaria Municipal"},
            "anoCompra": 2026,
            "sequencialCompra": 5,
            "dataPublicacaoPncp": "2026-10-27T10:00:00",
            "modalidadeId": 8,
            "unidadeOrgao": {"ufSigla": "PA"},
        },
        status_code=200,
    )
    # Item page record
    RawRecord.objects.create(
        endpoint="/api/pncp/v1/orgaos/00000000000000/compras/2026/5/itens",
        params={"pagina": 1},
        fetched_at=t1,
        payload=[
            {
                "numeroItem": 1,
                "descricao": "DEMO-Item compra avulsa",
                "quantidade": 5.0,
                "unidadeMedida": "UNIDADE",
                "valorUnitarioEstimado": 20.0,
                "temResultado": False,
                "orcamentoSigiloso": False,
                "materialOuServico": "M",
            }
        ],
        status_code=200,
    )

    result = build_public_items(failed_purchases_file=None)
    assert result == 1
    item = PublicItem.objects.get(cnpj="00000000000000", year=2026, purchase_sequence=5)
    assert item.state == "PA"
    assert item.modality == 8
    assert item.published_on == date(2026, 10, 27)
    assert item.agency_name == "Secretaria Municipal"


@pytest.mark.integration
@pytest.mark.django_db
def test_build_public_items_picks_valid_informado_result_and_ignores_cancelled():
    """N5: builder picks valid 'Informado' result and ignores cancelled results."""
    t1 = timezone.now()
    RawRecord.objects.create(
        endpoint="/api/consulta/v1/contratacoes/publicacao",
        params={"pagina": 1},
        fetched_at=t1,
        payload={
            "data": [
                {
                    "orgaoEntidade": {"cnpj": "00000000000000", "razaoSocial": "Prefeitura"},
                    "anoCompra": 2026,
                    "sequencialCompra": 1,
                    "dataPublicacaoPncp": "2026-10-26T08:00:00",
                    "modalidadeId": 6,
                    "unidadeOrgao": {"ufSigla": "PA"},
                }
            ]
        },
        status_code=200,
    )
    RawRecord.objects.create(
        endpoint="/api/pncp/v1/orgaos/00000000000000/compras/2026/1/itens",
        params={"pagina": 1},
        fetched_at=t1,
        payload=[
            {
                "numeroItem": 1,
                "descricao": "DEMO-Item com resultado cancelado",
                "quantidade": 1.0,
                "unidadeMedida": "UNIDADE",
                "valorUnitarioEstimado": 50.0,
                "temResultado": True,
                "orcamentoSigiloso": False,
                "materialOuServico": "M",
            }
        ],
        status_code=200,
    )
    # Result payload with a cancelled result first, then valid informado result
    RawRecord.objects.create(
        endpoint="/api/pncp/v1/orgaos/00000000000000/compras/2026/1/itens/1/resultados",
        params={},
        fetched_at=t1,
        payload=[
            {
                "numeroItem": 1,
                "situacaoCompraItemResultadoNome": "Cancelado",
                "dataCancelamento": "2026-10-27T10:00:00",
                "valorUnitarioHomologado": 99.0,
            },
            {
                "numeroItem": 1,
                "situacaoCompraItemResultadoNome": "Informado",
                "dataCancelamento": None,
                "valorUnitarioHomologado": 10.0,
            },
        ],
        status_code=200,
    )

    build_public_items(failed_purchases_file=None)
    item = PublicItem.objects.get()
    assert item.awarded_unit_price == Decimal("10.0000")


@pytest.mark.integration
@pytest.mark.django_db
def test_build_public_items_survives_unit_longer_than_50_chars():
    """N9: builder gracefully truncates units longer than 50 chars without failing."""
    t1 = timezone.now()
    RawRecord.objects.create(
        endpoint="/api/consulta/v1/contratacoes/publicacao",
        params={"pagina": 1},
        fetched_at=t1,
        payload={
            "data": [
                {
                    "orgaoEntidade": {"cnpj": "00000000000000", "razaoSocial": "Prefeitura"},
                    "anoCompra": 2026,
                    "sequencialCompra": 1,
                    "dataPublicacaoPncp": "2026-10-26T08:00:00",
                    "modalidadeId": 6,
                    "unidadeOrgao": {"ufSigla": "PA"},
                }
            ]
        },
        status_code=200,
    )
    long_unit = "U" * 65
    RawRecord.objects.create(
        endpoint="/api/pncp/v1/orgaos/00000000000000/compras/2026/1/itens",
        params={"pagina": 1},
        fetched_at=t1,
        payload=[
            {
                "numeroItem": 1,
                "descricao": "DEMO-Item com unidade longa",
                "quantidade": 1.0,
                "unidadeMedida": long_unit,
                "valorUnitarioEstimado": 50.0,
                "temResultado": False,
                "orcamentoSigiloso": False,
                "materialOuServico": "M",
            }
        ],
        status_code=200,
    )

    count = build_public_items(failed_purchases_file=None)
    assert count == 1
    item = PublicItem.objects.get()
    assert len(item.unit) == 50
    assert item.unit == "U" * 50


@pytest.mark.integration
@pytest.mark.django_db
def test_build_public_items_newest_copy_wins_when_older_copy_has_more_items():
    """N2: older copy has item 1 and 2, but newer copy has only item 1."""
    t1 = timezone.now()
    RawRecord.objects.create(
        endpoint="/api/consulta/v1/contratacoes/publicacao",
        params={"pagina": 1},
        fetched_at=t1,
        payload={
            "data": [
                {
                    "orgaoEntidade": {"cnpj": "00000000000000", "razaoSocial": "Prefeitura"},
                    "anoCompra": 2026,
                    "sequencialCompra": 1,
                    "dataPublicacaoPncp": "2026-10-26T08:00:00",
                    "modalidadeId": 6,
                    "unidadeOrgao": {"ufSigla": "PA"},
                }
            ]
        },
        status_code=200,
    )
    item_endpoint = "/api/pncp/v1/orgaos/00000000000000/compras/2026/1/itens"
    # Older copy with item 1 and item 2
    RawRecord.objects.create(
        endpoint=item_endpoint,
        params={"pagina": 1},
        fetched_at=t1,
        payload=[
            {
                "numeroItem": 1,
                "descricao": "Item 1",
                "quantidade": 10.0,
                "unidadeMedida": "UNIDADE",
                "valorUnitarioEstimado": 50.0,
                "temResultado": False,
                "orcamentoSigiloso": False,
                "materialOuServico": "M",
            },
            {
                "numeroItem": 2,
                "descricao": "Item 2 removed later",
                "quantidade": 5.0,
                "unidadeMedida": "UNIDADE",
                "valorUnitarioEstimado": 20.0,
                "temResultado": False,
                "orcamentoSigiloso": False,
                "materialOuServico": "M",
            },
        ],
        status_code=200,
    )

    build_public_items(failed_purchases_file=None)
    assert PublicItem.objects.count() == 2

    # Newer copy has only item 1
    t2 = t1 + timezone.timedelta(hours=2)
    RawRecord.objects.create(
        endpoint=item_endpoint,
        params={"pagina": 1},
        fetched_at=t2,
        payload=[
            {
                "numeroItem": 1,
                "descricao": "Item 1 updated",
                "quantidade": 10.0,
                "unidadeMedida": "UNIDADE",
                "valorUnitarioEstimado": 55.0,
                "temResultado": False,
                "orcamentoSigiloso": False,
                "materialOuServico": "M",
            }
        ],
        status_code=200,
    )

    build_public_items(failed_purchases_file=None)
    # Newest copy wins: item 2 should not exist or be removed from active public items
    # for this purchase
    assert PublicItem.objects.filter(item_number=1).count() == 1
    assert PublicItem.objects.get(item_number=1).description == "Item 1 updated"
    assert not PublicItem.objects.filter(item_number=2).exists()


@pytest.mark.integration
@pytest.mark.django_db
def test_build_public_items_newest_copy_wins_when_newer_has_lower_pk():
    """N2: newer copy wins by fetched_at even if it has a lower id/pk."""
    t1 = timezone.now()
    t2 = t1 + timezone.timedelta(hours=1)
    RawRecord.objects.create(
        endpoint="/api/consulta/v1/contratacoes/publicacao",
        params={"pagina": 1},
        fetched_at=t1,
        payload={
            "data": [
                {
                    "orgaoEntidade": {"cnpj": "00000000000000", "razaoSocial": "Prefeitura"},
                    "anoCompra": 2026,
                    "sequencialCompra": 1,
                    "dataPublicacaoPncp": "2026-10-26T08:00:00",
                    "modalidadeId": 6,
                    "unidadeOrgao": {"ufSigla": "PA"},
                }
            ]
        },
        status_code=200,
    )

    item_endpoint = "/api/pncp/v1/orgaos/00000000000000/compras/2026/1/itens"
    # Newer record with lower pk
    rec_newer = RawRecord.objects.create(
        endpoint=item_endpoint,
        params={"pagina": 1},
        fetched_at=t2,
        payload=[
            {
                "numeroItem": 1,
                "descricao": "Description from newer copy",
                "quantidade": 10.0,
                "unidadeMedida": "UNIDADE",
                "valorUnitarioEstimado": 60.0,
                "temResultado": False,
                "orcamentoSigiloso": False,
                "materialOuServico": "M",
            }
        ],
        status_code=200,
    )
    # Older record with higher pk
    rec_older = RawRecord.objects.create(
        endpoint=item_endpoint,
        params={"pagina": 1},
        fetched_at=t1,
        payload=[
            {
                "numeroItem": 1,
                "descricao": "Description from older copy",
                "quantidade": 10.0,
                "unidadeMedida": "UNIDADE",
                "valorUnitarioEstimado": 40.0,
                "temResultado": False,
                "orcamentoSigiloso": False,
                "materialOuServico": "M",
            }
        ],
        status_code=200,
    )
    assert rec_newer.pk < rec_older.pk

    build_public_items(failed_purchases_file=None)
    item = PublicItem.objects.get()
    assert item.description == "Description from newer copy"
    assert item.estimated_unit_price == Decimal("60.0000")


@pytest.mark.integration
@pytest.mark.django_db
def test_build_public_items_newest_result_wins():
    """N2: results deduplication: newest result record wins."""
    t1 = timezone.now()
    t2 = t1 + timezone.timedelta(hours=2)
    RawRecord.objects.create(
        endpoint="/api/consulta/v1/contratacoes/publicacao",
        params={"pagina": 1},
        fetched_at=t1,
        payload={
            "data": [
                {
                    "orgaoEntidade": {"cnpj": "00000000000000", "razaoSocial": "Prefeitura"},
                    "anoCompra": 2026,
                    "sequencialCompra": 1,
                    "dataPublicacaoPncp": "2026-10-26T08:00:00",
                    "modalidadeId": 6,
                    "unidadeOrgao": {"ufSigla": "PA"},
                }
            ]
        },
        status_code=200,
    )
    RawRecord.objects.create(
        endpoint="/api/pncp/v1/orgaos/00000000000000/compras/2026/1/itens",
        params={"pagina": 1},
        fetched_at=t1,
        payload=[
            {
                "numeroItem": 1,
                "descricao": "Item 1",
                "quantidade": 1.0,
                "unidadeMedida": "UNIDADE",
                "valorUnitarioEstimado": 100.0,
                "temResultado": True,
                "orcamentoSigiloso": False,
                "materialOuServico": "M",
            }
        ],
        status_code=200,
    )
    result_endpoint = "/api/pncp/v1/orgaos/00000000000000/compras/2026/1/itens/1/resultados"
    # Older result
    RawRecord.objects.create(
        endpoint=result_endpoint,
        params={},
        fetched_at=t1,
        payload=[
            {
                "numeroItem": 1,
                "situacaoCompraItemResultadoNome": "Informado",
                "dataCancelamento": None,
                "valorUnitarioHomologado": 90.0,
            }
        ],
        status_code=200,
    )
    # Newer result
    RawRecord.objects.create(
        endpoint=result_endpoint,
        params={},
        fetched_at=t2,
        payload=[
            {
                "numeroItem": 1,
                "situacaoCompraItemResultadoNome": "Informado",
                "dataCancelamento": None,
                "valorUnitarioHomologado": 85.0,
            }
        ],
        status_code=200,
    )

    build_public_items(failed_purchases_file=None)
    item = PublicItem.objects.get()
    assert item.awarded_unit_price == Decimal("85.0000")


@pytest.mark.integration
@pytest.mark.django_db
def test_build_public_items_command(tmp_path):
    t1 = timezone.now()
    RawRecord.objects.create(
        endpoint="/api/consulta/v1/contratacoes/publicacao",
        params={"pagina": 1},
        fetched_at=t1,
        payload={
            "data": [
                {
                    "orgaoEntidade": {"cnpj": "00000000000000", "razaoSocial": "Prefeitura"},
                    "anoCompra": 2026,
                    "sequencialCompra": 1,
                    "dataPublicacaoPncp": "2026-10-26T08:00:00",
                    "modalidadeId": 6,
                    "unidadeOrgao": {"ufSigla": "PA"},
                }
            ]
        },
        status_code=200,
    )
    RawRecord.objects.create(
        endpoint="/api/pncp/v1/orgaos/00000000000000/compras/2026/1/itens",
        params={"pagina": 1},
        fetched_at=t1,
        payload=[
            {
                "numeroItem": 1,
                "descricao": "DEMO-Item",
                "quantidade": 10.0,
                "unidadeMedida": "UNIDADE",
                "valorUnitarioEstimado": 50.0,
                "temResultado": False,
                "orcamentoSigiloso": False,
                "materialOuServico": "M",
            }
        ],
        status_code=200,
    )
    call_command("build_public_items", failed_purchases_file=str(tmp_path / "failed.jsonl"))
    assert PublicItem.objects.count() == 1


@pytest.mark.integration
@pytest.mark.django_db
def test_build_public_items_filters_by_start_and_end_date():
    t1 = timezone.now()
    RawRecord.objects.create(
        endpoint="/api/consulta/v1/contratacoes/publicacao",
        params={"pagina": 1},
        fetched_at=t1,
        payload={
            "data": [
                {
                    "orgaoEntidade": {"cnpj": "00000000000001", "razaoSocial": "Prefeitura 1"},
                    "anoCompra": 2026,
                    "sequencialCompra": 1,
                    "dataPublicacaoPncp": "2026-10-26T08:00:00",
                    "modalidadeId": 6,
                    "unidadeOrgao": {"ufSigla": "PA"},
                },
                {
                    "orgaoEntidade": {"cnpj": "00000000000002", "razaoSocial": "Prefeitura 2"},
                    "anoCompra": 2026,
                    "sequencialCompra": 2,
                    "dataPublicacaoPncp": "2026-10-27T08:00:00",
                    "modalidadeId": 6,
                    "unidadeOrgao": {"ufSigla": "PA"},
                },
                {
                    "orgaoEntidade": {"cnpj": "00000000000003", "razaoSocial": "Prefeitura 3"},
                    "anoCompra": 2026,
                    "sequencialCompra": 3,
                    "dataPublicacaoPncp": "2026-10-28T08:00:00",
                    "modalidadeId": 6,
                    "unidadeOrgao": {"ufSigla": "PA"},
                },
            ]
        },
        status_code=200,
    )
    for i in (1, 2, 3):
        RawRecord.objects.create(
            endpoint=f"/api/pncp/v1/orgaos/0000000000000{i}/compras/2026/{i}/itens",
            params={"pagina": 1},
            fetched_at=t1,
            payload=[
                {
                    "numeroItem": 1,
                    "descricao": f"DEMO-Item {i}",
                    "quantidade": 1.0,
                    "unidadeMedida": "UNIDADE",
                    "valorUnitarioEstimado": 10.0,
                    "temResultado": False,
                    "orcamentoSigiloso": False,
                    "materialOuServico": "M",
                }
            ],
            status_code=200,
        )

    res = build_public_items(start="2026-10-27", end="2026-10-27", failed_purchases_file=None)
    assert res.built_count == 1
    assert PublicItem.objects.count() == 1
    item = PublicItem.objects.get()
    assert item.agency_cnpj == "00000000000002"
    assert item.published_on == date(2026, 10, 27)


@pytest.mark.integration
@pytest.mark.django_db
def test_build_public_items_command_accepts_start_and_end_options(tmp_path):
    t1 = timezone.now()
    RawRecord.objects.create(
        endpoint="/api/consulta/v1/contratacoes/publicacao",
        params={"pagina": 1},
        fetched_at=t1,
        payload={
            "data": [
                {
                    "orgaoEntidade": {"cnpj": "00000000000001", "razaoSocial": "Prefeitura 1"},
                    "anoCompra": 2026,
                    "sequencialCompra": 1,
                    "dataPublicacaoPncp": "2026-10-26T08:00:00",
                    "modalidadeId": 6,
                    "unidadeOrgao": {"ufSigla": "PA"},
                },
                {
                    "orgaoEntidade": {"cnpj": "00000000000002", "razaoSocial": "Prefeitura 2"},
                    "anoCompra": 2026,
                    "sequencialCompra": 2,
                    "dataPublicacaoPncp": "2026-10-27T08:00:00",
                    "modalidadeId": 6,
                    "unidadeOrgao": {"ufSigla": "PA"},
                },
            ]
        },
        status_code=200,
    )
    for i in (1, 2):
        RawRecord.objects.create(
            endpoint=f"/api/pncp/v1/orgaos/0000000000000{i}/compras/2026/{i}/itens",
            params={"pagina": 1},
            fetched_at=t1,
            payload=[
                {
                    "numeroItem": 1,
                    "descricao": f"DEMO-Item {i}",
                    "quantidade": 1.0,
                    "unidadeMedida": "UNIDADE",
                    "valorUnitarioEstimado": 10.0,
                    "temResultado": False,
                    "orcamentoSigiloso": False,
                    "materialOuServico": "M",
                }
            ],
            status_code=200,
        )

    out = io.StringIO()
    call_command(
        "build_public_items",
        start="2026-10-26",
        end="2026-10-26",
        failed_purchases_file=str(tmp_path / "failed.jsonl"),
        stdout=out,
    )
    assert PublicItem.objects.count() == 1
    assert PublicItem.objects.get().agency_cnpj == "00000000000001"


@pytest.mark.integration
@pytest.mark.django_db
def test_build_public_items_query_count_is_batched_per_purchase(django_assert_num_queries):
    t1 = timezone.now()
    RawRecord.objects.create(
        endpoint="/api/consulta/v1/contratacoes/publicacao",
        params={"pagina": 1},
        fetched_at=t1,
        payload={
            "data": [
                {
                    "orgaoEntidade": {"cnpj": "00000000000001", "razaoSocial": "Prefeitura 1"},
                    "anoCompra": 2026,
                    "sequencialCompra": 1,
                    "dataPublicacaoPncp": "2026-10-26T08:00:00",
                    "modalidadeId": 6,
                    "unidadeOrgao": {"ufSigla": "PA"},
                }
            ]
        },
        status_code=200,
    )
    items_payload = [
        {
            "numeroItem": i,
            "descricao": f"DEMO-Item {i}",
            "quantidade": 1.0,
            "unidadeMedida": "UNIDADE",
            "valorUnitarioEstimado": 10.0,
            "temResultado": False,
            "orcamentoSigiloso": False,
            "materialOuServico": "M",
        }
        for i in range(1, 21)
    ]
    RawRecord.objects.create(
        endpoint="/api/pncp/v1/orgaos/00000000000001/compras/2026/1/itens",
        params={"pagina": 1},
        fetched_at=t1,
        payload=items_payload,
        status_code=200,
    )

    # 20 items previously did ~100 queries; batched streaming should take <= 10 queries total.
    # The tenth keeps the municipality of the purchase: one query per purchase, never per item.
    with django_assert_num_queries(10):
        build_public_items(failed_purchases_file=None)
    assert PublicItem.objects.count() == 20


@pytest.mark.integration
@pytest.mark.django_db
def test_public_item_has_a_has_result_boolean_column():
    field = PublicItem._meta.get_field("has_result")
    assert field.get_internal_type() == "BooleanField"
    assert field.default is False


@pytest.mark.integration
@pytest.mark.django_db
def test_build_public_items_populates_has_result_from_item_payload():
    t1 = timezone.now()
    RawRecord.objects.create(
        endpoint="/api/consulta/v1/contratacoes/publicacao",
        params={"pagina": 1},
        fetched_at=t1,
        payload={
            "data": [
                {
                    "orgaoEntidade": {"cnpj": "00000000000001", "razaoSocial": "Prefeitura Teste"},
                    "anoCompra": 2026,
                    "sequencialCompra": 1,
                    "dataPublicacaoPncp": "2026-10-26T08:00:00",
                    "modalidadeId": 6,
                    "unidadeOrgao": {"ufSigla": "PA"},
                }
            ]
        },
        status_code=200,
    )
    RawRecord.objects.create(
        endpoint="/api/pncp/v1/orgaos/00000000000001/compras/2026/1/itens",
        params={"pagina": 1},
        fetched_at=t1,
        payload=[
            {
                "numeroItem": 1,
                "descricao": "DEMO-Item com resultado",
                "quantidade": 1.0,
                "unidadeMedida": "UNIDADE",
                "valorUnitarioEstimado": 10.0,
                "temResultado": True,
                "orcamentoSigiloso": False,
                "materialOuServico": "M",
            },
            {
                "numeroItem": 2,
                "descricao": "DEMO-Item sem resultado",
                "quantidade": 1.0,
                "unidadeMedida": "UNIDADE",
                "valorUnitarioEstimado": 20.0,
                "temResultado": False,
                "orcamentoSigiloso": False,
                "materialOuServico": "M",
            },
        ],
        status_code=200,
    )
    build_public_items(failed_purchases_file=None)
    item1 = PublicItem.objects.get(item_number=1)
    item2 = PublicItem.objects.get(item_number=2)
    assert item1.has_result is True
    assert item2.has_result is False


@pytest.mark.integration
@pytest.mark.django_db
def test_build_public_items_skips_items_without_state_or_modality():
    """R7: publications missing state (unidadeOrgao.ufSigla) or modalityId are skipped."""
    t1 = timezone.now()
    # Publication 1: missing unidadeOrgao
    # Publication 2: modalityId is None
    RawRecord.objects.create(
        endpoint="/api/consulta/v1/contratacoes/publicacao",
        params={"pagina": 1},
        fetched_at=t1,
        payload={
            "data": [
                {
                    "orgaoEntidade": {"cnpj": "00000000000001", "razaoSocial": "Prefeitura 1"},
                    "anoCompra": 2026,
                    "sequencialCompra": 1,
                    "dataPublicacaoPncp": "2026-10-26T08:00:00",
                    "modalidadeId": 6,
                },
                {
                    "orgaoEntidade": {"cnpj": "00000000000002", "razaoSocial": "Prefeitura 2"},
                    "anoCompra": 2026,
                    "sequencialCompra": 2,
                    "dataPublicacaoPncp": "2026-10-26T08:00:00",
                    "modalidadeId": None,
                    "unidadeOrgao": {"ufSigla": "PA"},
                },
            ]
        },
        status_code=200,
    )
    # Single purchase 3: unidadeOrgao is None
    RawRecord.objects.create(
        endpoint="/api/consulta/v1/orgaos/00000000000003/compras/2026/3",
        params={},
        fetched_at=t1,
        payload={
            "orgaoEntidade": {"cnpj": "00000000000003", "razaoSocial": "Prefeitura 3"},
            "anoCompra": 2026,
            "sequencialCompra": 3,
            "dataPublicacaoPncp": "2026-10-26T08:00:00",
            "modalidadeId": 8,
            "unidadeOrgao": None,
        },
        status_code=200,
    )
    for i in (1, 2, 3):
        RawRecord.objects.create(
            endpoint=f"/api/pncp/v1/orgaos/0000000000000{i}/compras/2026/{i}/itens",
            params={"pagina": 1},
            fetched_at=t1,
            payload=[
                {
                    "numeroItem": 1,
                    "descricao": f"DEMO-Item {i}",
                    "quantidade": 1.0,
                    "unidadeMedida": "UNIDADE",
                    "valorUnitarioEstimado": 10.0,
                    "temResultado": False,
                    "orcamentoSigiloso": False,
                    "materialOuServico": "M",
                }
            ],
            status_code=200,
        )

    result = build_public_items(failed_purchases_file=None)
    assert result == 0
    assert PublicItem.objects.count() == 0
    assert result.skipped_without_publication == 3


@pytest.mark.integration
@pytest.mark.django_db
def test_build_public_items_newest_publication_wins_across_different_pages():
    """R8: newest publication across different pages wins even when its RawRecord pk is lower."""
    t1 = timezone.now()
    t2 = t1 + timezone.timedelta(hours=2)

    rec_newer = RawRecord.objects.create(
        endpoint="/api/consulta/v1/contratacoes/publicacao",
        params={"pagina": 1},
        fetched_at=t2,
        payload={
            "data": [
                {
                    "orgaoEntidade": {"cnpj": "00000000000001", "razaoSocial": "Prefeitura Nova"},
                    "anoCompra": 2026,
                    "sequencialCompra": 1,
                    "dataPublicacaoPncp": "2026-10-28T08:00:00",
                    "modalidadeId": 8,
                    "unidadeOrgao": {"ufSigla": "SP"},
                }
            ]
        },
        status_code=200,
    )
    rec_older = RawRecord.objects.create(
        endpoint="/api/consulta/v1/contratacoes/publicacao",
        params={"pagina": 2},
        fetched_at=t1,
        payload={
            "data": [
                {
                    "orgaoEntidade": {"cnpj": "00000000000001", "razaoSocial": "Prefeitura Antiga"},
                    "anoCompra": 2026,
                    "sequencialCompra": 1,
                    "dataPublicacaoPncp": "2026-10-26T08:00:00",
                    "modalidadeId": 6,
                    "unidadeOrgao": {"ufSigla": "PA"},
                }
            ]
        },
        status_code=200,
    )
    assert rec_newer.pk < rec_older.pk

    RawRecord.objects.create(
        endpoint="/api/pncp/v1/orgaos/00000000000001/compras/2026/1/itens",
        params={"pagina": 1},
        fetched_at=t1,
        payload=[
            {
                "numeroItem": 1,
                "descricao": "DEMO-Item publicacao",
                "quantidade": 1.0,
                "unidadeMedida": "UNIDADE",
                "valorUnitarioEstimado": 10.0,
                "temResultado": False,
                "orcamentoSigiloso": False,
                "materialOuServico": "M",
            }
        ],
        status_code=200,
    )

    build_public_items(failed_purchases_file=None)
    item = PublicItem.objects.get()
    assert item.agency_name == "Prefeitura Nova"
    assert item.state == "SP"
    assert item.modality == 8
    assert item.published_on == date(2026, 10, 28)


@pytest.mark.integration
@pytest.mark.django_db
def test_build_public_items_newest_result_wins_even_with_lower_pk():
    """R8: newest result record wins by fetched_at even when inserted with a lower pk."""
    t1 = timezone.now()
    t2 = t1 + timezone.timedelta(hours=2)

    RawRecord.objects.create(
        endpoint="/api/consulta/v1/contratacoes/publicacao",
        params={"pagina": 1},
        fetched_at=t1,
        payload={
            "data": [
                {
                    "orgaoEntidade": {"cnpj": "00000000000001", "razaoSocial": "Prefeitura"},
                    "anoCompra": 2026,
                    "sequencialCompra": 1,
                    "dataPublicacaoPncp": "2026-10-26T08:00:00",
                    "modalidadeId": 6,
                    "unidadeOrgao": {"ufSigla": "PA"},
                }
            ]
        },
        status_code=200,
    )
    RawRecord.objects.create(
        endpoint="/api/pncp/v1/orgaos/00000000000001/compras/2026/1/itens",
        params={"pagina": 1},
        fetched_at=t1,
        payload=[
            {
                "numeroItem": 1,
                "descricao": "DEMO-Item resultado",
                "quantidade": 1.0,
                "unidadeMedida": "UNIDADE",
                "valorUnitarioEstimado": 100.0,
                "temResultado": True,
                "orcamentoSigiloso": False,
                "materialOuServico": "M",
            }
        ],
        status_code=200,
    )
    result_endpoint = "/api/pncp/v1/orgaos/00000000000001/compras/2026/1/itens/1/resultados"
    rec_newer = RawRecord.objects.create(
        endpoint=result_endpoint,
        params={},
        fetched_at=t2,
        payload=[
            {
                "numeroItem": 1,
                "situacaoCompraItemResultadoNome": "Informado",
                "dataCancelamento": None,
                "valorUnitarioHomologado": 82.0,
            }
        ],
        status_code=200,
    )
    rec_older = RawRecord.objects.create(
        endpoint=result_endpoint,
        params={},
        fetched_at=t1,
        payload=[
            {
                "numeroItem": 1,
                "situacaoCompraItemResultadoNome": "Informado",
                "dataCancelamento": None,
                "valorUnitarioHomologado": 95.0,
            }
        ],
        status_code=200,
    )
    assert rec_newer.pk < rec_older.pk

    build_public_items(failed_purchases_file=None)
    item = PublicItem.objects.get()
    assert item.awarded_unit_price == Decimal("82.0000")


@pytest.mark.integration
@pytest.mark.django_db
def test_migration_0005_backfills_unit_normalized_with_single_source():
    import importlib

    from django.apps import apps

    migration_mod = importlib.import_module("ingestion.migrations.0005_backfill_unit_normalized")

    PublicItem.objects.create(
        cnpj="00000000000001",
        year=2026,
        purchase_sequence=1,
        item_number=1,
        description="DEMO-Old row pre-0003",
        unit=" Caixa ",
        unit_normalized="",
        quantity=Decimal("1.0000"),
        estimated_unit_price=Decimal("10.0000"),
        awarded_unit_price=None,
        secret_budget=False,
        published_on=date(2026, 10, 26),
        agency_name="Prefeitura Teste",
        agency_cnpj="00000000000001",
        state="PA",
        modality=6,
        item_kind="product",
    )
    PublicItem.objects.create(
        cnpj="00000000000001",
        year=2026,
        purchase_sequence=1,
        item_number=2,
        description="DEMO-Blank unit",
        unit="   ",
        unit_normalized="",
        quantity=Decimal("1.0000"),
        estimated_unit_price=Decimal("10.0000"),
        awarded_unit_price=None,
        secret_budget=False,
        published_on=date(2026, 10, 26),
        agency_name="Prefeitura Teste",
        agency_cnpj="00000000000001",
        state="PA",
        modality=6,
        item_kind="product",
    )

    migration_mod.backfill_unit_normalized(apps, None)

    assert PublicItem.objects.get(item_number=1).unit_normalized == "caixa"
    assert PublicItem.objects.get(item_number=2).unit_normalized == ""


@pytest.mark.integration
@pytest.mark.django_db
def test_build_public_items_stores_large_decimal_prices_without_overflow():
    """R13(a): schema widens quantity, estimated_unit_price, awarded_unit_price to 24 digits."""
    t1 = timezone.now()
    RawRecord.objects.create(
        endpoint="/api/consulta/v1/contratacoes/publicacao",
        params={"pagina": 1},
        fetched_at=t1,
        payload={
            "data": [
                {
                    "orgaoEntidade": {"cnpj": "00000000000001", "razaoSocial": "Prefeitura Teste"},
                    "anoCompra": 2026,
                    "sequencialCompra": 1,
                    "dataPublicacaoPncp": "2026-10-26T08:00:00",
                    "modalidadeId": 6,
                    "unidadeOrgao": {"ufSigla": "PA"},
                }
            ]
        },
        status_code=200,
    )
    RawRecord.objects.create(
        endpoint="/api/pncp/v1/orgaos/00000000000001/compras/2026/1/itens",
        params={"pagina": 1},
        fetched_at=t1,
        payload=[
            {
                "numeroItem": 1,
                "descricao": "DEMO-Fictitious large estimated price item",
                "quantidade": "12345678901.2345",
                "unidadeMedida": "UNIDADE",
                "valorUnitarioEstimado": 12345678901.2345,
                "temResultado": True,
                "orcamentoSigiloso": False,
                "materialOuServico": "M",
            }
        ],
        status_code=200,
    )
    RawRecord.objects.create(
        endpoint="/api/pncp/v1/orgaos/00000000000001/compras/2026/1/itens/1/resultados",
        params={},
        fetched_at=t1,
        payload=[
            {
                "numeroItem": 1,
                "situacaoCompraItemResultadoNome": "Informado",
                "dataCancelamento": None,
                "valorUnitarioHomologado": "12345678901.2345",
            }
        ],
        status_code=200,
    )

    count = build_public_items(failed_purchases_file=None)
    assert count == 1
    item = PublicItem.objects.get()
    assert item.quantity == Decimal("12345678901.2345")
    assert item.estimated_unit_price == Decimal("12345678901.2345")
    assert item.awarded_unit_price == Decimal("12345678901.2345")


@pytest.mark.integration
@pytest.mark.django_db
def test_build_public_items_isolates_purchase_failure_rolls_back_savepoint_and_exits_nonzero(
    tmp_path, monkeypatch
):
    """R13(b): failing purchase rolls back savepoint, logs key+class, continues, exits != 0."""
    t1 = timezone.now()
    RawRecord.objects.create(
        endpoint="/api/consulta/v1/contratacoes/publicacao",
        params={"pagina": 1},
        fetched_at=t1,
        payload={
            "data": [
                {
                    "orgaoEntidade": {"cnpj": f"0000000000000{i}", "razaoSocial": f"Pref {i}"},
                    "anoCompra": 2026,
                    "sequencialCompra": i,
                    "dataPublicacaoPncp": "2026-10-26T08:00:00",
                    "modalidadeId": 6,
                    "unidadeOrgao": {"ufSigla": "PA"},
                }
                for i in (1, 2, 3)
            ]
        },
        status_code=200,
    )
    for i in (1, 2, 3):
        RawRecord.objects.create(
            endpoint=f"/api/pncp/v1/orgaos/0000000000000{i}/compras/2026/{i}/itens",
            params={"pagina": 1},
            fetched_at=t1,
            payload=[
                {
                    "numeroItem": 1,
                    "descricao": f"DEMO-Item {i}",
                    "quantidade": 1.0,
                    "unidadeMedida": "UNIDADE",
                    "valorUnitarioEstimado": 10.0 * i,
                    "temResultado": False,
                    "orcamentoSigiloso": False,
                    "materialOuServico": "M",
                }
            ],
            status_code=200,
        )

    through_manager = PublicItem.raw_records.through.objects
    orig_bulk_create = through_manager.bulk_create

    def failing_for_purchase_2(objs, *args, **kwargs):
        rows = list(objs)
        if (
            rows
            and PublicItem.objects.filter(pk=rows[0].publicitem_id, cnpj="00000000000002").exists()
        ):
            raise RuntimeError("synthetic purchase build failure")
        return orig_bulk_create(rows, *args, **kwargs)

    monkeypatch.setattr(through_manager, "bulk_create", failing_for_purchase_2)

    failed_file = tmp_path / "build_failed.jsonl"
    out = io.StringIO()
    err = io.StringIO()

    with pytest.raises(CommandError) as exc_info:
        call_command(
            "build_public_items",
            failed_purchases_file=str(failed_file),
            stdout=out,
            stderr=err,
        )

    assert "1 failure" in str(exc_info.value)
    assert "Failures: 1" in out.getvalue()
    assert "00000000000002/2026/2" in err.getvalue()
    assert "RuntimeError" in err.getvalue()

    # Purchases 1 and 3 built cleanly; purchase 2 savepoint rolled back completely
    assert list(PublicItem.objects.order_by("cnpj").values_list("cnpj", flat=True)) == [
        "00000000000001",
        "00000000000003",
    ]

    assert failed_file.exists()
    lines = failed_file.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 1
    record = json.loads(lines[0])
    assert record["purchase_key"] == ["00000000000002", 2026, 2]
    assert record["pncp_key"] == "00000000000002/2026/2"
    assert record["exception_class"] == "RuntimeError"
    assert "synthetic purchase build failure" in record["error"]


@pytest.mark.integration
@pytest.mark.django_db
def test_build_public_items_isolates_postgres_data_error_per_purchase(tmp_path):
    """R13(b): a real PostgreSQL DataError on one purchase does not abort remaining purchases."""
    t1 = timezone.now()
    RawRecord.objects.create(
        endpoint="/api/consulta/v1/contratacoes/publicacao",
        params={"pagina": 1},
        fetched_at=t1,
        payload={
            "data": [
                {
                    "orgaoEntidade": {"cnpj": f"0000000000000{i}", "razaoSocial": f"Pref {i}"},
                    "anoCompra": 2026,
                    "sequencialCompra": i,
                    "dataPublicacaoPncp": "2026-10-26T08:00:00",
                    "modalidadeId": 6,
                    "unidadeOrgao": {"ufSigla": "PA"},
                }
                for i in (1, 2, 3)
            ]
        },
        status_code=200,
    )
    for i in (1, 2, 3):
        price = "1" + "0" * 22 if i == 2 else 10.0 * i
        RawRecord.objects.create(
            endpoint=f"/api/pncp/v1/orgaos/0000000000000{i}/compras/2026/{i}/itens",
            params={"pagina": 1},
            fetched_at=t1,
            payload=[
                {
                    "numeroItem": 1,
                    "descricao": f"DEMO-Item {i}",
                    "quantidade": 1.0,
                    "unidadeMedida": "UNIDADE",
                    "valorUnitarioEstimado": price,
                    "temResultado": False,
                    "orcamentoSigiloso": False,
                    "materialOuServico": "M",
                }
            ],
            status_code=200,
        )

    failed_file = tmp_path / "build_failed.jsonl"
    result = build_public_items(failed_purchases_file=failed_file)

    assert result.built_count == 2
    assert result.failed_count == 1
    assert list(PublicItem.objects.order_by("cnpj").values_list("cnpj", flat=True)) == [
        "00000000000001",
        "00000000000003",
    ]
    record = json.loads(failed_file.read_text(encoding="utf-8").strip())
    assert record["purchase_key"] == ["00000000000002", 2026, 2]
    assert record["exception_class"] == "DataError"


def _seed_items_by_purchase(items_by_seq: dict[int, list[dict]]) -> None:
    """Store one publication per purchase (CNPJ 0000000000000<seq>) and its raw item list."""
    t1 = timezone.now()
    RawRecord.objects.create(
        endpoint="/api/consulta/v1/contratacoes/publicacao",
        params={"pagina": 1},
        fetched_at=t1,
        payload={
            "data": [
                {
                    "orgaoEntidade": {"cnpj": f"0000000000000{seq}", "razaoSocial": f"Pref {seq}"},
                    "anoCompra": 2026,
                    "sequencialCompra": seq,
                    "dataPublicacaoPncp": "2026-10-26T08:00:00",
                    "modalidadeId": 6,
                    "unidadeOrgao": {"ufSigla": "PA"},
                }
                for seq in items_by_seq
            ]
        },
        status_code=200,
    )
    for seq, items in items_by_seq.items():
        RawRecord.objects.create(
            endpoint=f"/api/pncp/v1/orgaos/0000000000000{seq}/compras/2026/{seq}/itens",
            params={"pagina": 1},
            fetched_at=t1,
            payload=items,
            status_code=200,
        )


def _raw_item(num, desc="DEMO-Item") -> dict:
    item = {
        "numeroItem": num,
        "descricao": desc,
        "quantidade": 1.0,
        "unidadeMedida": "UNIDADE",
        "valorUnitarioEstimado": 10.0,
        "temResultado": False,
        "orcamentoSigiloso": False,
        "materialOuServico": "M",
    }
    return item


@pytest.mark.integration
@pytest.mark.django_db
def test_build_public_items_isolates_negative_item_number_as_invalid_purchase(tmp_path):
    """D30(5): a negative numeroItem isolates its purchase before the database, no description."""
    _seed_items_by_purchase(
        {
            1: [_raw_item(1)],
            2: [_raw_item(1), _raw_item(-3, desc="SECRET-DESCRIPTION-MARKER")],
            3: [_raw_item(1)],
        }
    )

    failed_file = tmp_path / "build_failed.jsonl"
    result = build_public_items(failed_purchases_file=failed_file)

    assert result.built_count == 2
    assert result.failed_count == 1
    assert list(PublicItem.objects.order_by("cnpj").values_list("cnpj", flat=True)) == [
        "00000000000001",
        "00000000000003",
    ]
    raw = failed_file.read_text(encoding="utf-8")
    record = json.loads(raw.strip())
    assert record["purchase_key"] == ["00000000000002", 2026, 2]
    assert record["exception_class"] == "InvalidItemNumberError"
    assert "-3" in record["error"]
    assert "SECRET-DESCRIPTION-MARKER" not in raw


@pytest.mark.integration
@pytest.mark.django_db
@pytest.mark.parametrize("bad_number", [0, -3, "3a", 1.5, 2.9, True])
def test_build_public_items_treats_zero_and_non_integer_item_numbers_as_invalid(
    tmp_path, bad_number
):
    """D30(5): numeroItem that is not an integer of 1 or more isolates its purchase."""
    _seed_items_by_purchase({1: [_raw_item(1)], 2: [_raw_item(bad_number)]})

    failed_file = tmp_path / "build_failed.jsonl"
    result = build_public_items(failed_purchases_file=failed_file)

    assert result.built_count == 1
    assert result.failed_count == 1
    assert PublicItem.objects.filter(cnpj="00000000000002").count() == 0
    record = json.loads(failed_file.read_text(encoding="utf-8").strip())
    assert record["purchase_key"] == ["00000000000002", 2026, 2]
    assert record["exception_class"] == "InvalidItemNumberError"


@pytest.mark.integration
@pytest.mark.django_db
def test_build_public_items_keeps_skipping_an_item_without_numero_item(tmp_path):
    """Pinned: an item with no numeroItem key is skipped alone, as before; the purchase is built."""
    without_number = _raw_item(1)
    del without_number["numeroItem"]
    _seed_items_by_purchase({1: [_raw_item(1), without_number]})

    failed_file = tmp_path / "build_failed.jsonl"
    result = build_public_items(failed_purchases_file=failed_file)

    assert result.built_count == 1
    assert result.failed_count == 0
    assert failed_file.read_text(encoding="utf-8") == ""


@pytest.mark.integration
@pytest.mark.django_db
def test_build_public_items_fraction_does_not_overwrite_item_one(tmp_path):
    """D30(5): 1.5 must not be read as item 1 and overwrite it; its whole purchase is isolated."""
    _seed_items_by_purchase(
        {
            1: [_raw_item(1)],
            2: [_raw_item(1, desc="FIRST-ITEM"), _raw_item(1.5, desc="SECOND-ITEM")],
        }
    )

    failed_file = tmp_path / "build_failed.jsonl"
    result = build_public_items(failed_purchases_file=failed_file)

    assert result.built_count == 1
    assert result.failed_count == 1
    assert PublicItem.objects.filter(cnpj="00000000000002").count() == 0
    raw = failed_file.read_text(encoding="utf-8")
    assert json.loads(raw.strip())["exception_class"] == "InvalidItemNumberError"
    assert "SECOND-ITEM" not in raw


@pytest.mark.integration
@pytest.mark.django_db
@pytest.mark.parametrize("whole_number", [1.0, "1"])
def test_build_public_items_keeps_whole_number_float_and_text_item_numbers(tmp_path, whole_number):
    """Pinned: 1.0 and "1" are still item 1, as before."""
    _seed_items_by_purchase({1: [_raw_item(whole_number)]})

    failed_file = tmp_path / "build_failed.jsonl"
    result = build_public_items(failed_purchases_file=failed_file)

    assert result.built_count == 1
    assert result.failed_count == 0
    assert PublicItem.objects.get(cnpj="00000000000001").item_number == 1


def test_build_public_items_default_failed_purchases_file_is_outside_repository():
    from ingestion.management.commands.build_public_items import Command

    parser = Command().create_parser("manage.py", "build_public_items")
    default_path = Path(parser.get_default("failed_purchases_file")).resolve()
    repo_root = Path(__file__).resolve().parents[3]
    assert not default_path.is_relative_to(repo_root)


@pytest.mark.integration
@pytest.mark.django_db
def test_build_public_items_fails_at_startup_when_failures_file_is_unwritable(tmp_path):
    """N6: unwritable failed_purchases_file fails immediately at start before any build."""
    t1 = timezone.now()
    RawRecord.objects.create(
        endpoint="/api/consulta/v1/contratacoes/publicacao",
        params={"pagina": 1},
        fetched_at=t1,
        payload={
            "data": [
                {
                    "orgaoEntidade": {"cnpj": "00000000000001", "razaoSocial": "Pref 1"},
                    "anoCompra": 2026,
                    "sequencialCompra": 1,
                    "dataPublicacaoPncp": "2026-10-26T08:00:00",
                    "modalidadeId": 6,
                    "unidadeOrgao": {"ufSigla": "PA"},
                }
            ]
        },
        status_code=200,
    )
    RawRecord.objects.create(
        endpoint="/api/pncp/v1/orgaos/00000000000001/compras/2026/1/itens",
        params={"pagina": 1},
        fetched_at=t1,
        payload=[
            {
                "numeroItem": 1,
                "descricao": "DEMO-Item 1",
                "quantidade": 1.0,
                "unidadeMedida": "UNIDADE",
                "valorUnitarioEstimado": 10.0,
                "temResultado": False,
                "orcamentoSigiloso": False,
                "materialOuServico": "M",
            }
        ],
        status_code=200,
    )

    blocker = tmp_path / "not_a_directory"
    blocker.write_text("occupied", encoding="utf-8")
    unwritable = blocker / "build_failed.jsonl"

    with pytest.raises(OSError):
        call_command(
            "build_public_items",
            failed_purchases_file=str(unwritable),
            stdout=io.StringIO(),
            stderr=io.StringIO(),
        )

    assert PublicItem.objects.count() == 0
