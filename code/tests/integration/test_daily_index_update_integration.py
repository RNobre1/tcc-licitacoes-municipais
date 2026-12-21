import contextlib
import io
import uuid
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from django.core.management import call_command
from qdrant_client import models

from ingestion.models import PublicItem, RawRecord
from semantic_index import collection_name_for_model, get_qdrant_client, index_public_items
from tests.fake_embedding_model import FakeEmbeddingModel

ENVELOPE = {"totalPaginas": 1, "numeroPagina": 1, "paginasRestantes": 0}


@pytest.fixture(autouse=True)
def _isolated_home(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))


@pytest.mark.integration
@pytest.mark.django_db
def test_update_daily_index_live_qdrant_slice_a7_config_and_idempotency(
    tmp_path: Path, monkeypatch
):
    client = get_qdrant_client()
    model = FakeEmbeddingModel(
        name=f"test_a3_daily_{uuid.uuid4().hex[:8]}",
        revision="rev1",
        dimension=16,
    )
    collection_name = collection_name_for_model(model)
    assert collection_name.startswith("items_test_a3_daily_")

    # Seed an item and its Qdrant point from another date to prove it stays untouched.
    other_day_item = PublicItem.objects.create(
        cnpj="00000000000099",
        year=2026,
        purchase_sequence=99,
        item_number=1,
        description="DEMO-Item antigo fora da fatia",
        unit="UNIDADE",
        unit_normalized="unidade",
        quantity=Decimal("1.0000"),
        estimated_unit_price=Decimal("10.0000"),
        secret_budget=False,
        published_on=date(2026, 12, 19),
        agency_name="Prefeitura Antiga",
        agency_cnpj="00000000000099",
        state="PA",
        modality=6,
        item_kind="product",
    )

    def transport(url: str, params: dict | None = None):
        if "/contratacoes/publicacao" in url:
            if (params or {}).get("codigoModalidadeContratacao") == 6:
                return 200, {
                    "data": [
                        {
                            "numeroControlePNCP": "00000000000001-1-000001/2026",
                            "anoCompra": 2026,
                            "sequencialCompra": 1,
                            "dataPublicacaoPncp": "2026-12-20T09:00:00",
                            "modalidadeId": 6,
                            "orgaoEntidade": {
                                "cnpj": "00000000000001",
                                "razaoSocial": "Prefeitura Teste 1",
                            },
                            "unidadeOrgao": {"ufSigla": "PA"},
                        },
                        {
                            "numeroControlePNCP": "00000000000002-1-000002/2026",
                            "anoCompra": 2026,
                            "sequencialCompra": 2,
                            "dataPublicacaoPncp": "2026-12-20T11:00:00",
                            "modalidadeId": 6,
                            "orgaoEntidade": {
                                "cnpj": "00000000000002",
                                "razaoSocial": "Prefeitura Teste 2",
                            },
                            "unidadeOrgao": {"ufSigla": "SP"},
                        },
                    ],
                    "totalRegistros": 2,
                    **ENVELOPE,
                }
            return 204, None
        if url.endswith("/quantidade"):
            return 200, 2 if "/compras/2026/1/" in url else 1
        if url.endswith("/itens"):
            if "/compras/2026/1/" in url:
                return 200, [
                    {
                        "numeroItem": 1,
                        "descricao": "DEMO-Caneta esferografica azul",
                        "quantidade": 100.0,
                        "unidadeMedida": "UNIDADE",
                        "valorUnitarioEstimado": 1.5,
                        "temResultado": False,
                        "orcamentoSigiloso": False,
                        "materialOuServico": "M",
                    },
                    {
                        "numeroItem": 2,
                        "descricao": "DEMO-Papel A4 75g",
                        "quantidade": 50.0,
                        "unidadeMedida": "RESMA",
                        "valorUnitarioEstimado": 25.0,
                        "temResultado": False,
                        "orcamentoSigiloso": False,
                        "materialOuServico": "M",
                    },
                ]
            return 200, [
                {
                    "numeroItem": 1,
                    "descricao": "DEMO-Manutencao preventiva",
                    "quantidade": 1.0,
                    "unidadeMedida": "SERVIÇO",
                    "valorUnitarioEstimado": 500.0,
                    "temResultado": False,
                    "orcamentoSigiloso": False,
                    "materialOuServico": "S",
                }
            ]
        return 404, {}

    log_file = tmp_path / "daily_runs.jsonl"

    try:
        index_public_items(model=model, items=[other_day_item], client=client)
        other_point_before = client.retrieve(
            collection_name=collection_name,
            ids=[other_day_item.pk],
            with_payload=True,
            with_vectors=True,
        )[0]

        call_command(
            "update_daily_index",
            date="2026-12-20",
            transport=transport,
            embedding_model=model,
            qdrant_client=client,
            log_file=str(log_file),
            stdout=io.StringIO(),
        )

        assert PublicItem.objects.filter(published_on=date(2026, 12, 20)).count() == 3
        assert client.collection_exists(collection_name)

        info = client.get_collection(collection_name)
        assert info.config.params.vectors.memory == models.Memory.COLD
        assert info.config.params.vectors.datatype == models.Datatype.FLOAT32
        vec_quant = info.config.params.vectors.quantization_config
        assert isinstance(vec_quant, models.BinaryQuantization)
        assert vec_quant.binary.encoding == models.BinaryQuantizationEncoding.ONE_AND_HALF_BITS
        assert vec_quant.binary.memory == models.Memory.PINNED
        assert "published_on" in info.payload_schema
        assert client.count(collection_name=collection_name, exact=True).count == 4

        other_point_after = client.retrieve(
            collection_name=collection_name,
            ids=[other_day_item.pk],
            with_payload=True,
            with_vectors=True,
        )[0]
        assert other_point_after.payload == other_point_before.payload
        assert other_point_after.vector == other_point_before.vector

        item_count_before_rerun = PublicItem.objects.count()
        raw_items_before_rerun = RawRecord.objects.filter(endpoint__endswith="/itens").count()
        # Rerun same date -> completely idempotent (no duplicate items or points)
        call_command(
            "update_daily_index",
            date="2026-12-20",
            transport=transport,
            embedding_model=model,
            qdrant_client=client,
            log_file=str(log_file),
            stdout=io.StringIO(),
        )

        assert PublicItem.objects.filter(published_on=date(2026, 12, 20)).count() == 3
        assert PublicItem.objects.count() == item_count_before_rerun
        assert (
            RawRecord.objects.filter(endpoint__endswith="/itens").count() == raw_items_before_rerun
        )
        assert client.count(collection_name=collection_name, exact=True).count == 4
    finally:
        with contextlib.suppress(Exception):
            if client.collection_exists(collection_name):
                client.delete_collection(collection_name)
        client.close()
