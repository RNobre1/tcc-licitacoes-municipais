import io
import json
import plistlib
import signal
import threading
import time
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import IntegrityError, OperationalError
from django.utils import timezone
from qdrant_client import models

from ingestion.builder import build_public_items
from ingestion.models import PublicItem, RawRecord
from semantic_index.daily_update import (
    StopFlag,
    format_daily_log_entry,
    pending_daily_days,
    run_catch_up,
)
from semantic_index.system_model import SYSTEM_EMBEDDING_MODEL
from tests.fake_embedding_model import FakeEmbeddingModel

ENVELOPE = {"totalPaginas": 1, "numeroPagina": 1, "paginasRestantes": 0}


@pytest.fixture(autouse=True)
def _isolated_home(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))


def _pub(
    seq: int,
    *,
    cnpj: str = "00000000000001",
    published_at: str = "2026-12-20T09:00:00",
    state: str = "PA",
    modality: int = 6,
) -> dict:
    return {
        "numeroControlePNCP": f"{cnpj}-1-{seq:06d}/2026",
        "anoCompra": 2026,
        "sequencialCompra": seq,
        "dataPublicacaoPncp": published_at,
        "modalidadeId": modality,
        "orgaoEntidade": {"cnpj": cnpj, "razaoSocial": f"Prefeitura Ficticia {seq}"},
        "unidadeOrgao": {"ufSigla": state},
    }


def _item_payload(
    num: int,
    *,
    desc: str | None = None,
    secret_budget: bool = False,
    has_result: bool = False,
) -> dict:
    return {
        "numeroItem": num,
        "descricao": desc or f"DEMO-Item sintetico {num}",
        "quantidade": 10.0,
        "unidadeMedida": "UNIDADE",
        "valorUnitarioEstimado": 0.0 if secret_budget else 25.5,
        "temResultado": has_result,
        "orcamentoSigiloso": secret_budget,
        "materialOuServico": "M",
    }


def _make_memory_qdrant():
    points: dict[int, models.PointStruct] = {}
    client = MagicMock()
    client.collection_exists.return_value = False

    def _upsert(collection_name: str, points: list[models.PointStruct]):
        for p in points:
            points_store[int(p.id)] = p

    def _retrieve(collection_name: str, ids, with_payload=True, with_vectors=False):
        return [
            SimpleNamespace(id=i, payload=points_store[i].payload) for i in ids if i in points_store
        ]

    points_store = points
    client.upsert.side_effect = _upsert
    client.retrieve.side_effect = _retrieve
    client._stored_points = points_store
    return client


def test_default_target_date_uses_yesterday_in_brasilia_timezone():
    from semantic_index.daily_update import default_target_date

    # 2026-12-21T01:30:00Z is 2026-12-20T22:30:00 in America/Sao_Paulo -> yesterday is 2026-12-19
    late_night_utc = datetime(2026, 12, 21, 1, 30, tzinfo=UTC)
    assert default_target_date(late_night_utc) == date(2026, 12, 19)

    # 2026-12-21T05:00:00Z is 2026-12-21T02:00:00 in America/Sao_Paulo -> yesterday is 2026-12-20
    early_morning_brt = datetime(2026, 12, 21, 5, 0, tzinfo=UTC)
    assert default_target_date(early_morning_brt) == date(2026, 12, 20)


def test_update_daily_index_invalid_date_raises_command_error():
    with pytest.raises(CommandError, match="YYYY-MM-DD"):
        call_command("update_daily_index", date="not-a-date", stdout=io.StringIO())


@pytest.mark.parametrize(
    "removed_flag",
    [
        "--uf",
        "--modality",
        "--base-url",
        "--refetch-listings",
        "--batch-size",
        "--model",
        "--revision",
    ],
)
def test_update_daily_index_omits_unrequested_cli_options(removed_flag: str):
    from semantic_index.management.commands.update_daily_index import Command

    parser = Command().create_parser("manage.py", "update_daily_index")
    option_strings = {opt for action in parser._actions for opt in action.option_strings}
    assert removed_flag not in option_strings
    assert {"--date", "--dry-run", "--log-file"}.issubset(option_strings)


def test_update_daily_index_refuses_log_file_inside_repository():
    repo_log = Path(__file__).resolve().parent.parent / "bad_daily_log.jsonl"
    with pytest.raises(CommandError, match="outside the repository"):
        call_command(
            "update_daily_index",
            date="2026-12-20",
            log_file=str(repo_log),
            transport=lambda u, p=None: (204, None),
            stdout=io.StringIO(),
        )


@pytest.mark.django_db
def test_update_daily_index_defaults_to_yesterday_brt_and_indexes_only_target_slice(tmp_path: Path):
    # Pre-existing item from a different day must NOT be indexed by the daily slice
    PublicItem.objects.create(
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

    seen_pub_params: list[dict] = []

    def transport(url: str, params: dict | None = None):
        if "/contratacoes/publicacao" in url:
            seen_pub_params.append(dict(params or {}))
            if (params or {}).get("codigoModalidadeContratacao") == 6:
                return 200, {
                    "data": [_pub(1, published_at="2026-12-20T09:00:00")],
                    "totalRegistros": 1,
                    **ENVELOPE,
                }
            return 204, None
        if url.endswith("/quantidade"):
            return 200, 2
        if url.endswith("/itens"):
            return 200, [
                _item_payload(1, has_result=True),
                _item_payload(2, desc="DEMO-Notebook administrativo", has_result=False),
            ]
        return 404, {}

    fake_model = FakeEmbeddingModel(
        name=SYSTEM_EMBEDDING_MODEL.name,
        revision=SYSTEM_EMBEDDING_MODEL.revision,
        dimension=16,
    )
    mock_qdrant = _make_memory_qdrant()
    log_file = tmp_path / "state" / "daily_runs.jsonl"
    out = io.StringIO()

    with (
        patch(
            "semantic_index.daily_update.timezone.now",
            return_value=datetime(2026, 12, 21, 5, 0, tzinfo=UTC),
        ),
        patch(
            "semantic_index.daily_update.SentenceTransformerEmbeddingModel",
            autospec=True,
            return_value=fake_model,
        ) as mock_model_cls,
        patch("semantic_index.get_qdrant_client", return_value=mock_qdrant),
    ):
        call_command(
            "update_daily_index",
            transport=transport,
            log_file=str(log_file),
            stdout=out,
        )

    assert len(seen_pub_params) == 3
    assert all(
        p["dataInicial"] == "20261220" and p["dataFinal"] == "20261220" for p in seen_pub_params
    )
    assert all("uf" not in p for p in seen_pub_params)
    assert [p["codigoModalidadeContratacao"] for p in seen_pub_params] == [6, 8, 7]

    mock_model_cls.assert_called_once_with(**SYSTEM_EMBEDDING_MODEL.sentence_transformer_kwargs())
    assert len(mock_qdrant._stored_points) == 2

    slice_pks = set(
        PublicItem.objects.filter(published_on=date(2026, 12, 20)).values_list("pk", flat=True)
    )
    assert set(mock_qdrant._stored_points.keys()) == slice_pks

    assert log_file.exists()
    entries = [
        json.loads(line) for line in log_file.read_text(encoding="utf-8").splitlines() if line
    ]
    assert len(entries) == 1
    entry = entries[0]
    assert entry["target_date"] == "2026-12-20"
    assert entry["status"] == "success"
    assert entry["started_at"]
    assert entry["finished_at"]
    assert entry["counts"]["publications_seen"] == 1
    assert entry["counts"]["purchases_fetched"] == 1
    assert entry["counts"]["items_fetched"] == 2
    assert entry["counts"]["items_with_result"] == 1
    assert entry["counts"]["items_built"] == 2
    assert entry["counts"]["items_in_slice"] == 2
    assert entry["counts"]["points_indexed"] == 2
    assert entry["failures"] == []


@pytest.mark.django_db
def test_update_daily_index_dry_run_collects_and_counts_without_writing_db_or_qdrant(
    tmp_path: Path,
):
    PublicItem.objects.create(
        cnpj="00000000000099",
        year=2026,
        purchase_sequence=99,
        item_number=1,
        description="DEMO-Item existente",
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
                        _pub(1, published_at="2026-12-20T09:00:00"),
                        _pub(2, published_at="2026-12-20T10:00:00"),
                    ],
                    "totalRegistros": 2,
                    **ENVELOPE,
                }
            return 204, None
        if url.endswith("/quantidade"):
            return 200, 2 if "/compras/2026/1/" in url else 1
        if url.endswith("/itens"):
            if "/compras/2026/1/" in url:
                return 200, [_item_payload(1, has_result=True), _item_payload(2)]
            return 200, [_item_payload(1)]
        return 404, {}

    log_file = tmp_path / "state" / "daily_runs.jsonl"
    out = io.StringIO()

    with (
        patch(
            "semantic_index.daily_update.build_public_items",
            side_effect=AssertionError("build_public_items must not be called during --dry-run"),
        ),
        patch(
            "semantic_index.daily_update.index_public_items_resumable",
            side_effect=AssertionError("index_public_items must not be called during --dry-run"),
        ),
        patch(
            "semantic_index.daily_update.SentenceTransformerEmbeddingModel",
            side_effect=AssertionError("Model must not be loaded during --dry-run"),
        ),
        patch(
            "semantic_index.get_qdrant_client",
            side_effect=AssertionError("Qdrant client must not be called during --dry-run"),
        ),
    ):
        call_command(
            "update_daily_index",
            date="2026-12-20",
            dry_run=True,
            transport=transport,
            log_file=str(log_file),
            stdout=out,
        )

    assert RawRecord.objects.count() == 0
    assert PublicItem.objects.count() == 1
    assert not log_file.exists()

    output = out.getvalue()
    assert "Dry run" in output
    assert "Publications: 2" in output
    assert "Items fetched/stored: 3" in output
    assert "Built items: n/a (dry run)" in output
    assert "Points indexed: 0" in output


@pytest.mark.django_db
def test_update_daily_index_dry_run_on_already_collected_and_built_day(tmp_path: Path):
    t1 = timezone.now()
    pub_rec = RawRecord.objects.create(
        endpoint="/api/consulta/v1/contratacoes/publicacao",
        params={"dataInicial": "20261220", "dataFinal": "20261220", "pagina": 1},
        fetched_at=t1,
        payload={"data": [_pub(1, published_at="2026-12-20T09:00:00")], **ENVELOPE},
        status_code=200,
    )
    item_rec = RawRecord.objects.create(
        endpoint="/api/pncp/v1/orgaos/00000000000001/compras/2026/1/itens",
        params={"pagina": 1},
        fetched_at=t1,
        payload=[_item_payload(1, has_result=True), _item_payload(2)],
        status_code=200,
    )
    PublicItem.objects.create(
        cnpj="00000000000001",
        year=2026,
        purchase_sequence=1,
        item_number=1,
        description="DEMO-Item 1",
        unit="UNIDADE",
        unit_normalized="unidade",
        quantity=Decimal("10.0000"),
        estimated_unit_price=Decimal("25.5000"),
        has_result=True,
        secret_budget=False,
        published_on=date(2026, 12, 20),
        agency_name="Prefeitura Ficticia 1",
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
        description="DEMO-Item 2",
        unit="UNIDADE",
        unit_normalized="unidade",
        quantity=Decimal("10.0000"),
        estimated_unit_price=Decimal("25.5000"),
        has_result=False,
        secret_budget=False,
        published_on=date(2026, 12, 20),
        agency_name="Prefeitura Ficticia 1",
        agency_cnpj="00000000000001",
        state="PA",
        modality=6,
        item_kind="product",
    )
    assert pub_rec.pk and item_rec.pk

    def transport(url: str, params: dict | None = None):
        if "/contratacoes/publicacao" in url:
            if (params or {}).get("codigoModalidadeContratacao") == 6:
                return 200, {
                    "data": [_pub(1, published_at="2026-12-20T09:00:00")],
                    "totalRegistros": 1,
                    **ENVELOPE,
                }
            return 204, None
        raise AssertionError(f"Stored purchase should not be fetched on dry-run: {url}")

    log_file = tmp_path / "state" / "daily_runs.jsonl"
    out = io.StringIO()

    with (
        patch(
            "semantic_index.daily_update.build_public_items",
            side_effect=AssertionError("build_public_items must not be called during --dry-run"),
        ),
        patch(
            "semantic_index.daily_update.index_public_items_resumable",
            side_effect=AssertionError("index_public_items must not be called during --dry-run"),
        ),
        patch(
            "semantic_index.daily_update.SentenceTransformerEmbeddingModel",
            side_effect=AssertionError("Model must not be loaded during --dry-run"),
        ),
        patch(
            "semantic_index.get_qdrant_client",
            side_effect=AssertionError("Qdrant client must not be called during --dry-run"),
        ),
    ):
        call_command(
            "update_daily_index",
            date="2026-12-20",
            dry_run=True,
            transport=transport,
            log_file=str(log_file),
            stdout=out,
        )

    assert RawRecord.objects.count() == 2
    assert PublicItem.objects.count() == 2
    assert not log_file.exists()

    output = out.getvalue()
    assert "Purchases: fetched=0, skipped=1, failed=0" in output
    assert "Items fetched/stored: 2" in output
    assert "Built items: n/a (dry run)" in output
    assert "Points indexed: 0" in output


@pytest.mark.django_db
def test_update_daily_index_is_idempotent_across_reruns_on_same_date(tmp_path: Path):
    item_fetch_calls = 0

    def transport(url: str, params: dict | None = None):
        nonlocal item_fetch_calls
        if "/contratacoes/publicacao" in url:
            if (params or {}).get("codigoModalidadeContratacao") == 6:
                return 200, {
                    "data": [_pub(1, published_at="2026-12-20T09:00:00")],
                    "totalRegistros": 1,
                    **ENVELOPE,
                }
            return 200, {"data": [], "totalRegistros": 0, **ENVELOPE}
        if url.endswith("/quantidade"):
            return 200, 2
        if url.endswith("/itens"):
            item_fetch_calls += 1
            return 200, [_item_payload(1), _item_payload(2)]
        return 404, {}

    fake_model = FakeEmbeddingModel(
        name="test-a3-model",
        revision="rev1",
        dimension=16,
    )
    mock_qdrant = _make_memory_qdrant()
    log_file = tmp_path / "daily_runs.jsonl"

    with (
        patch("semantic_index.get_qdrant_client", return_value=mock_qdrant),
    ):
        call_command(
            "update_daily_index",
            date="2026-12-20",
            transport=transport,
            embedding_model=fake_model,
            log_file=str(log_file),
            stdout=io.StringIO(),
        )

        items_count_after_first = PublicItem.objects.filter(published_on=date(2026, 12, 20)).count()
        points_count_after_first = len(mock_qdrant._stored_points)
        item_fetch_calls_after_first = item_fetch_calls

        call_command(
            "update_daily_index",
            date="2026-12-20",
            transport=transport,
            embedding_model=fake_model,
            log_file=str(log_file),
            stdout=io.StringIO(),
        )

    assert items_count_after_first == 2
    assert points_count_after_first == 2
    assert PublicItem.objects.filter(published_on=date(2026, 12, 20)).count() == 2
    assert len(mock_qdrant._stored_points) == 2
    assert item_fetch_calls == item_fetch_calls_after_first

    entries = [
        json.loads(line) for line in log_file.read_text(encoding="utf-8").splitlines() if line
    ]
    assert len(entries) == 2
    assert entries[1]["counts"]["purchases_fetched"] == 0
    assert entries[1]["counts"]["purchases_skipped"] == 1
    # The rerun finds the same points with the same payload in Qdrant and skips them.
    assert entries[1]["counts"]["points_indexed"] == 0
    assert entries[1]["counts"]["points_skipped"] == 2


@pytest.mark.django_db
def test_update_daily_index_recovery_run_logs_day_total_items_with_result(tmp_path: Path):
    fail_mod_8 = True

    def transport(url: str, params: dict | None = None):
        if "/contratacoes/publicacao" in url:
            mod = (params or {}).get("codigoModalidadeContratacao")
            if mod == 6:
                return 200, {
                    "data": [_pub(1, published_at="2026-12-20T09:00:00", modality=6)],
                    "totalRegistros": 1,
                    **ENVELOPE,
                }
            if mod == 8 and fail_mod_8:
                return 500, {"error": "temporarily unavailable"}
            return 204, None
        if url.endswith("/quantidade"):
            return 200, 2
        if url.endswith("/itens"):
            return 200, [
                _item_payload(1, has_result=True),
                _item_payload(2, has_result=True),
            ]
        return 404, {}

    fake_model = FakeEmbeddingModel(name="test-a3-model", revision="rev1", dimension=16)
    mock_qdrant = _make_memory_qdrant()
    log_file = tmp_path / "daily_runs.jsonl"

    # First run succeeds on modality 6 (saving 2 items with temResultado=True)
    # and fails on modality 8
    with (
        patch("semantic_index.get_qdrant_client", return_value=mock_qdrant),
        pytest.raises(CommandError, match="Failed to fetch publications"),
    ):
        call_command(
            "update_daily_index",
            date="2026-12-20",
            transport=transport,
            embedding_model=fake_model,
            log_file=str(log_file),
            stdout=io.StringIO(),
            stderr=io.StringIO(),
        )

    # Recovery --date run fetches nothing new (mod 6 skipped as already stored, mod 8 empty)
    fail_mod_8 = False
    with patch("semantic_index.get_qdrant_client", return_value=mock_qdrant):
        call_command(
            "update_daily_index",
            date="2026-12-20",
            transport=transport,
            embedding_model=fake_model,
            log_file=str(log_file),
            stdout=io.StringIO(),
        )

    entries = [
        json.loads(line) for line in log_file.read_text(encoding="utf-8").splitlines() if line
    ]
    assert len(entries) == 2
    recovery = entries[-1]
    assert recovery["status"] == "success"
    assert recovery["counts"]["purchases_fetched"] == 0
    assert recovery["counts"]["purchases_skipped"] == 1
    assert recovery["counts"]["items_in_slice"] == 2
    assert recovery["counts"]["items_with_result"] == 2


@pytest.mark.django_db
def test_update_daily_index_preserves_awarded_price_and_result_provenance(tmp_path: Path):
    t1 = timezone.now()
    cnpj = "00000000000001"
    pub_rec = RawRecord.objects.create(
        endpoint="/api/consulta/v1/contratacoes/publicacao",
        params={"pagina": 1},
        fetched_at=t1,
        payload={"data": [_pub(1, cnpj=cnpj, published_at="2026-12-20T09:00:00")], **ENVELOPE},
        status_code=200,
    )
    item_rec = RawRecord.objects.create(
        endpoint=f"/api/pncp/v1/orgaos/{cnpj}/compras/2026/1/itens",
        params={"pagina": 1},
        fetched_at=t1,
        payload=[_item_payload(1, has_result=True)],
        status_code=200,
    )
    res_rec = RawRecord.objects.create(
        endpoint=f"/api/pncp/v1/orgaos/{cnpj}/compras/2026/1/itens/1/resultados",
        params={},
        fetched_at=t1,
        payload=[
            {
                "numeroItem": 1,
                "situacaoCompraItemResultadoNome": "Informado",
                "dataCancelamento": None,
                "valorUnitarioHomologado": 18.5,
            }
        ],
        status_code=200,
    )
    item = PublicItem.objects.create(
        cnpj=cnpj,
        year=2026,
        purchase_sequence=1,
        item_number=1,
        description="DEMO-Item com homologacao",
        unit="UNIDADE",
        unit_normalized="unidade",
        quantity=Decimal("10.0000"),
        estimated_unit_price=Decimal("25.5000"),
        awarded_unit_price=Decimal("18.5000"),
        has_result=True,
        secret_budget=False,
        published_on=date(2026, 12, 20),
        agency_name="Prefeitura Ficticia 1",
        agency_cnpj=cnpj,
        state="PA",
        modality=6,
        item_kind="product",
    )
    item.raw_records.add(pub_rec, item_rec, res_rec)

    build_public_items(
        start=date(2026, 12, 20),
        end=date(2026, 12, 20),
        failed_purchases_file=None,
        pub_records=[pub_rec],
        include_results=False,
    )
    item.refresh_from_db()
    assert item.awarded_unit_price == Decimal("18.5000")
    assert set(item.raw_records.all()) == {pub_rec, item_rec, res_rec}

    def transport(url: str, params: dict | None = None):
        if "/contratacoes/publicacao" in url:
            if (params or {}).get("codigoModalidadeContratacao") == 6:
                return 200, {
                    "data": [_pub(1, cnpj=cnpj, published_at="2026-12-20T09:00:00")],
                    "totalRegistros": 1,
                    **ENVELOPE,
                }
            return 204, None
        raise AssertionError(f"Stored purchase should not be fetched: {url}")

    fake_model = FakeEmbeddingModel(name="test-a3-model", revision="rev1", dimension=16)
    mock_qdrant = _make_memory_qdrant()
    log_file = tmp_path / "daily_runs.jsonl"

    with patch("semantic_index.get_qdrant_client", return_value=mock_qdrant):
        for _ in range(2):
            call_command(
                "update_daily_index",
                date="2026-12-20",
                transport=transport,
                embedding_model=fake_model,
                log_file=str(log_file),
                stdout=io.StringIO(),
            )

    item.refresh_from_db()
    assert item.awarded_unit_price == Decimal("18.5000")
    prov_endpoints = set(item.raw_records.values_list("endpoint", flat=True))
    assert f"/api/pncp/v1/orgaos/{cnpj}/compras/2026/1/itens/1/resultados" in prov_endpoints


@pytest.mark.django_db
def test_build_public_items_with_start_end_deletes_preexisting_item_having_only_results():
    t1 = timezone.now()
    cnpj = "00000000000001"
    RawRecord.objects.create(
        endpoint="/api/consulta/v1/contratacoes/publicacao",
        params={"pagina": 1},
        fetched_at=t1,
        payload={"data": [_pub(1, cnpj=cnpj, published_at="2026-10-27T09:00:00")], **ENVELOPE},
        status_code=200,
    )
    RawRecord.objects.create(
        endpoint=f"/api/pncp/v1/orgaos/{cnpj}/compras/2026/1/itens/1/resultados",
        params={},
        fetched_at=t1,
        payload=[
            {
                "numeroItem": 1,
                "situacaoCompraItemResultadoNome": "Informado",
                "dataCancelamento": None,
                "valorUnitarioHomologado": 15.0,
            }
        ],
        status_code=200,
    )
    PublicItem.objects.create(
        cnpj=cnpj,
        year=2026,
        purchase_sequence=1,
        item_number=1,
        description="DEMO-Item obsoleto",
        unit="UNIDADE",
        unit_normalized="unidade",
        quantity=Decimal("1.0000"),
        estimated_unit_price=Decimal("20.0000"),
        secret_budget=False,
        published_on=date(2026, 10, 27),
        agency_name="Prefeitura Ficticia 1",
        agency_cnpj=cnpj,
        state="PA",
        modality=6,
        item_kind="product",
    )

    build_public_items(start="2026-10-27", end="2026-10-27", failed_purchases_file=None)
    assert PublicItem.objects.count() == 0


@pytest.mark.django_db
def test_update_daily_index_passes_day_filter_and_include_results_false_to_builder(tmp_path: Path):
    def transport(url: str, params: dict | None = None):
        if "/contratacoes/publicacao" in url:
            if (params or {}).get("codigoModalidadeContratacao") == 6:
                return 200, {
                    "data": [
                        _pub(1, published_at="2026-12-20T09:00:00"),
                        _pub(2, published_at="2026-12-19T23:59:00"),
                    ],
                    "totalRegistros": 2,
                    **ENVELOPE,
                }
            return 204, None
        if url.endswith("/quantidade"):
            return 200, 1
        if url.endswith("/itens"):
            return 200, [_item_payload(1)]
        return 404, {}

    fake_model = FakeEmbeddingModel(name="test-a3-model", revision="rev1", dimension=16)
    mock_qdrant = _make_memory_qdrant()
    log_file = tmp_path / "daily_runs.jsonl"

    with (
        patch(
            "semantic_index.daily_update.build_public_items",
            wraps=build_public_items,
        ) as spy_builder,
        patch("semantic_index.get_qdrant_client", return_value=mock_qdrant),
    ):
        call_command(
            "update_daily_index",
            date="2026-12-20",
            transport=transport,
            embedding_model=fake_model,
            log_file=str(log_file),
            stdout=io.StringIO(),
        )

    assert spy_builder.call_count == 1
    kwargs = spy_builder.call_args.kwargs
    assert kwargs["start"] == date(2026, 12, 20)
    assert kwargs["end"] == date(2026, 12, 20)
    assert kwargs["include_results"] is False
    assert PublicItem.objects.filter(published_on=date(2026, 12, 19)).count() == 0
    assert PublicItem.objects.filter(published_on=date(2026, 12, 20)).count() == 1


@pytest.mark.django_db
def test_update_daily_index_partial_failure_indexes_remaining_items_and_omits_payload(
    tmp_path: Path,
):
    payload_marker = "PAYLOAD_LEAK_MARKER_500"

    def transport(url: str, params: dict | None = None):
        if "/contratacoes/publicacao" in url:
            if (params or {}).get("codigoModalidadeContratacao") == 6:
                return 200, {
                    "data": [
                        _pub(1, published_at="2026-12-20T09:00:00"),
                        _pub(2, published_at="2026-12-20T10:00:00"),
                    ],
                    "totalRegistros": 2,
                    **ENVELOPE,
                }
            return 204, None
        if "/compras/2026/2/" in url:
            return 500, {"message": payload_marker}
        if url.endswith("/quantidade"):
            return 200, 2
        if url.endswith("/itens"):
            return 200, [_item_payload(1, has_result=True), _item_payload(2)]
        return 404, {}

    fake_model = FakeEmbeddingModel(name="test-a3-model", revision="rev1", dimension=16)
    mock_qdrant = _make_memory_qdrant()
    log_file = tmp_path / "daily_runs.jsonl"
    err_buf = io.StringIO()

    with (
        patch("semantic_index.get_qdrant_client", return_value=mock_qdrant),
        pytest.raises(CommandError, match="1 failure"),
    ):
        call_command(
            "update_daily_index",
            date="2026-12-20",
            transport=transport,
            embedding_model=fake_model,
            log_file=str(log_file),
            stdout=io.StringIO(),
            stderr=err_buf,
        )

    assert PublicItem.objects.filter(published_on=date(2026, 12, 20)).count() == 2
    assert len(mock_qdrant._stored_points) == 2

    raw_log = log_file.read_text(encoding="utf-8")
    entry = json.loads(raw_log.strip())
    assert entry["status"] == "partial_failure"
    assert entry["counts"]["purchases_fetched"] == 1
    assert entry["counts"]["purchases_failed"] == 1
    assert entry["counts"]["items_built"] == 2
    assert entry["counts"]["items_with_result"] == 1
    assert entry["counts"]["points_indexed"] == 2
    assert len(entry["failures"]) == 1
    assert entry["failures"][0]["stage"] == "fetch_items"
    assert "00000000000001/2026/2" in str(entry["failures"][0]["pncp_key"])
    assert entry["failures"][0]["reason"] == "PncpResponseError (HTTP 500)"
    assert payload_marker not in raw_log
    assert payload_marker not in err_buf.getvalue()


@pytest.mark.django_db
def test_update_daily_index_writes_404_sentinel_without_payload_and_skips_on_rerun(
    tmp_path: Path,
):
    payload_marker = "PAYLOAD_404_SECRET_MARKER"
    calls_for_purchase_2 = 0

    def transport(url: str, params: dict | None = None):
        nonlocal calls_for_purchase_2
        if "/contratacoes/publicacao" in url:
            if (params or {}).get("codigoModalidadeContratacao") == 6:
                return 200, {
                    "data": [
                        _pub(1, published_at="2026-12-20T09:00:00"),
                        _pub(2, published_at="2026-12-20T10:00:00"),
                    ],
                    "totalRegistros": 2,
                    **ENVELOPE,
                }
            return 204, None
        if "/compras/2026/2/" in url:
            calls_for_purchase_2 += 1
            return 404, {"detail": payload_marker}
        if url.endswith("/quantidade"):
            return 200, 1
        if url.endswith("/itens"):
            return 200, [_item_payload(1)]
        return 404, {}

    fake_model = FakeEmbeddingModel(name="test-a3-model", revision="rev1", dimension=16)
    mock_qdrant = _make_memory_qdrant()
    log_file = tmp_path / "daily_runs.jsonl"
    err_buf = io.StringIO()

    with (
        patch("semantic_index.get_qdrant_client", return_value=mock_qdrant),
        pytest.raises(CommandError, match="1 failure"),
    ):
        call_command(
            "update_daily_index",
            date="2026-12-20",
            transport=transport,
            embedding_model=fake_model,
            log_file=str(log_file),
            stdout=io.StringIO(),
            stderr=err_buf,
        )

    sentinel = RawRecord.objects.get(
        endpoint="/api/pncp/v1/orgaos/00000000000001/compras/2026/2/itens",
        status_code=404,
    )
    assert payload_marker not in json.dumps(sentinel.payload)
    assert payload_marker not in log_file.read_text(encoding="utf-8")
    assert payload_marker not in err_buf.getvalue()
    assert calls_for_purchase_2 == 1
    first_pass = [json.loads(line) for line in log_file.read_text(encoding="utf-8").splitlines()][
        -1
    ]
    assert first_pass["counts"]["purchases_without_items_404"] == 1

    # Rerun must skip purchase 2 via the 404 sentinel and succeed
    with patch("semantic_index.get_qdrant_client", return_value=mock_qdrant):
        call_command(
            "update_daily_index",
            date="2026-12-20",
            transport=transport,
            embedding_model=fake_model,
            log_file=str(log_file),
            stdout=io.StringIO(),
        )

    assert calls_for_purchase_2 == 1
    entries = [
        json.loads(line) for line in log_file.read_text(encoding="utf-8").splitlines() if line
    ]
    assert entries[-1]["status"] == "success"
    assert entries[-1]["counts"]["purchases_skipped"] == 2
    # The skipped purchase had no items on PNCP; the count is kept although the day closed success.
    assert entries[-1]["counts"]["purchases_without_items_404"] == 1
    shown = io.StringIO()
    call_command("show_daily_index_log", log_file=str(log_file), stdout=shown)
    assert "Purchases without items (PNCP 404): 1" in shown.getvalue()


@pytest.mark.django_db
def test_update_daily_index_skips_old_format_404_sentinel_on_rerun(tmp_path: Path):
    # fetch_pncp.py stores legacy 404 sentinels as {"status": 404, "message": ...}
    RawRecord.objects.create(
        endpoint="/api/pncp/v1/orgaos/00000000000001/compras/2026/2/itens",
        params={},
        fetched_at=timezone.now(),
        payload={"status": 404, "message": "PNCP returned 404 for legacy sentinel"},
        status_code=404,
    )

    def transport(url: str, params: dict | None = None):
        if "/contratacoes/publicacao" in url:
            if (params or {}).get("codigoModalidadeContratacao") == 6:
                return 200, {
                    "data": [_pub(2, published_at="2026-12-20T10:00:00")],
                    "totalRegistros": 1,
                    **ENVELOPE,
                }
            return 204, None
        raise AssertionError(f"Old-format 404 sentinel purchase must be skipped: {url}")

    fake_model = FakeEmbeddingModel(name="test-a3-model", revision="rev1", dimension=16)
    mock_qdrant = _make_memory_qdrant()
    log_file = tmp_path / "daily_runs.jsonl"

    with patch("semantic_index.get_qdrant_client", return_value=mock_qdrant):
        call_command(
            "update_daily_index",
            date="2026-12-20",
            transport=transport,
            embedding_model=fake_model,
            log_file=str(log_file),
            stdout=io.StringIO(),
        )

    entry = json.loads(log_file.read_text(encoding="utf-8").strip())
    assert entry["status"] == "success"
    assert entry["counts"]["purchases_skipped"] == 1
    assert entry["counts"]["purchases_fetched"] == 0


@pytest.mark.django_db
def test_update_daily_index_fatal_qdrant_failure_writes_failed_log_entry(tmp_path: Path):
    qdrant_marker = "SENSITIVE_QDRANT_ENDPOINT_TOKEN"

    def transport(url: str, params: dict | None = None):
        if "/contratacoes/publicacao" in url:
            if (params or {}).get("codigoModalidadeContratacao") == 6:
                return 200, {
                    "data": [_pub(1, published_at="2026-12-20T09:00:00")],
                    "totalRegistros": 1,
                    **ENVELOPE,
                }
            return 204, None
        if url.endswith("/quantidade"):
            return 200, 1
        if url.endswith("/itens"):
            return 200, [_item_payload(1, secret_budget=True)]
        return 404, {}

    fake_model = FakeEmbeddingModel(name="test-a3-model", revision="rev1", dimension=16)
    mock_qdrant = MagicMock()
    mock_qdrant.collection_exists.side_effect = RuntimeError(qdrant_marker)
    log_file = tmp_path / "daily_runs.jsonl"
    err_buf = io.StringIO()

    with (
        patch("semantic_index.get_qdrant_client", return_value=mock_qdrant),
        pytest.raises(CommandError, match="RuntimeError"),
    ):
        call_command(
            "update_daily_index",
            date="2026-12-20",
            transport=transport,
            embedding_model=fake_model,
            log_file=str(log_file),
            stdout=io.StringIO(),
            stderr=err_buf,
        )

    raw_text = log_file.read_text(encoding="utf-8")
    entry = json.loads(raw_text.strip())
    assert entry["status"] == "failed"
    assert entry["started_at"]
    assert entry["finished_at"]
    assert entry["counts"]["items_built"] == 1
    assert entry["counts"]["points_indexed"] == 0
    assert entry["failures"][0]["stage"] == "index_public_items"
    assert entry["failures"][0]["reason"] == "RuntimeError"
    assert qdrant_marker not in raw_text
    assert qdrant_marker not in err_buf.getvalue()


@pytest.mark.django_db
def test_update_daily_index_fatal_build_error_propagates_and_logs_failed(tmp_path: Path):
    def transport(url: str, params: dict | None = None):
        if "/contratacoes/publicacao" in url:
            if (params or {}).get("codigoModalidadeContratacao") == 6:
                return 200, {
                    "data": [_pub(1, published_at="2026-12-20T09:00:00")],
                    "totalRegistros": 1,
                    **ENVELOPE,
                }
            return 204, None
        if url.endswith("/quantidade"):
            return 200, 1
        if url.endswith("/itens"):
            return 200, [_item_payload(1)]
        return 404, {}

    log_file = tmp_path / "daily_runs.jsonl"
    err_buf = io.StringIO()

    with (
        patch(
            "semantic_index.daily_update.build_public_items",
            side_effect=RuntimeError("BUILD_INTERNAL_PAYLOAD_MARKER"),
        ),
        patch(
            "semantic_index.get_qdrant_client",
            side_effect=AssertionError("Qdrant must not be called on fatal build error"),
        ),
        pytest.raises(CommandError, match="RuntimeError"),
    ):
        call_command(
            "update_daily_index",
            date="2026-12-20",
            transport=transport,
            log_file=str(log_file),
            stdout=io.StringIO(),
            stderr=err_buf,
        )

    raw_text = log_file.read_text(encoding="utf-8")
    entry = json.loads(raw_text.strip())
    assert entry["status"] == "failed"
    assert entry["failures"][0]["stage"] == "build_public_items"
    assert entry["failures"][0]["reason"] == "RuntimeError"
    assert "BUILD_INTERNAL_PAYLOAD_MARKER" not in raw_text
    assert "BUILD_INTERNAL_PAYLOAD_MARKER" not in err_buf.getvalue()


@pytest.mark.django_db
def test_update_daily_index_unexpected_exception_logs_failed_and_never_masks_original(
    tmp_path: Path,
):
    def transport(url: str, params: dict | None = None):
        if "/contratacoes/publicacao" in url:
            return 200, {
                "data": [_pub(1, published_at="2026-12-20T09:00:00")],
                "totalRegistros": 1,
                **ENVELOPE,
            }
        return 204, None

    log_file = tmp_path / "daily_runs.jsonl"

    with (
        patch(
            "semantic_index.daily_update._existing_item_endpoints",
            side_effect=OperationalError("DB_CONNECTION_SECRET"),
        ),
        pytest.raises(OperationalError),
    ):
        call_command(
            "update_daily_index",
            date="2026-12-20",
            transport=transport,
            log_file=str(log_file),
            stdout=io.StringIO(),
        )

    raw_text = log_file.read_text(encoding="utf-8")
    entry = json.loads(raw_text.strip())
    assert entry["status"] == "failed"
    assert len(entry["failures"]) == 1
    assert entry["failures"][0]["stage"] == "unexpected"
    assert entry["failures"][0]["reason"] == "OperationalError"
    assert "DB_CONNECTION_SECRET" not in raw_text

    # Logging failure in finally must never mask the original OperationalError
    err_buf = io.StringIO()
    with (
        patch(
            "semantic_index.daily_update._existing_item_endpoints",
            side_effect=OperationalError("orig"),
        ),
        patch(
            "semantic_index.daily_update.append_daily_log_entry",
            side_effect=OSError("disk full"),
        ),
        pytest.raises(OperationalError, match="orig"),
    ):
        call_command(
            "update_daily_index",
            date="2026-12-20",
            transport=transport,
            log_file=str(log_file),
            stdout=io.StringIO(),
            stderr=err_buf,
        )


@pytest.mark.parametrize("exc_type", [KeyboardInterrupt, SystemExit])
@pytest.mark.django_db
def test_update_daily_index_propagates_base_exceptions_and_logs_failed(
    tmp_path: Path, exc_type: type[BaseException]
):
    def transport(url: str, params: dict | None = None):
        if "/contratacoes/publicacao" in url:
            return 200, {
                "data": [_pub(1, published_at="2026-12-20T09:00:00")],
                "totalRegistros": 1,
                **ENVELOPE,
            }
        return 204, None

    log_file = tmp_path / "daily_runs.jsonl"

    with (
        patch(
            "semantic_index.daily_update._existing_item_endpoints",
            side_effect=exc_type(),
        ),
        pytest.raises(exc_type),
    ):
        call_command(
            "update_daily_index",
            date="2026-12-20",
            transport=transport,
            log_file=str(log_file),
            stdout=io.StringIO(),
        )

    entry = json.loads(log_file.read_text(encoding="utf-8").strip())
    assert entry["status"] == "failed"
    assert entry["failures"][0]["stage"] == "unexpected"
    assert entry["failures"][0]["reason"] == exc_type.__name__


@pytest.mark.django_db
def test_update_daily_index_success_path_raises_on_log_write_failure(tmp_path: Path):
    log_file = tmp_path / "daily_runs.jsonl"

    with (
        patch(
            "semantic_index.daily_update.append_daily_log_entry",
            side_effect=OSError("disk full"),
        ),
        pytest.raises(OSError, match="disk full"),
    ):
        call_command(
            "update_daily_index",
            date="2026-12-20",
            transport=lambda u, p=None: (204, None),
            log_file=str(log_file),
            stdout=io.StringIO(),
        )


def test_show_daily_index_log_prints_previous_night_and_supports_filters(tmp_path: Path):
    log_file = tmp_path / "daily_runs.jsonl"
    records = [
        {
            "target_date": "2026-12-19",
            "started_at": "2026-12-20T02:00:00-03:00",
            "finished_at": "2026-12-20T02:10:00-03:00",
            "duration_seconds": 600.0,
            "status": "success",
            "modalities": [6, 8, 7],
            "collection_name": "items_test",
            "counts": {
                "publications_seen": 100,
                "purchases_fetched": 100,
                "purchases_skipped": 0,
                "purchases_failed": 0,
                "items_fetched": 500,
                "items_with_result": 42,
                "items_built": 500,
                "build_failed_purchases": 0,
                "items_in_slice": 500,
                "points_indexed": 500,
            },
            "failures": [],
        },
        {
            "target_date": "2026-12-20",
            "started_at": "2026-12-21T02:00:00-03:00",
            "finished_at": "2026-12-21T02:12:30-03:00",
            "duration_seconds": 750.0,
            "status": "partial_failure",
            "modalities": [6, 8, 7],
            "collection_name": "items_test",
            "counts": {
                "publications_seen": 120,
                "purchases_fetched": 119,
                "purchases_skipped": 0,
                "purchases_failed": 1,
                "items_fetched": 640,
                "items_with_result": 55,
                "items_built": 640,
                "build_failed_purchases": 0,
                "items_in_slice": 640,
                "points_indexed": 640,
            },
            "failures": [
                {
                    "stage": "fetch_items",
                    "pncp_key": "00000000000001/2026/2",
                    "control": "00000000000001-1-000002/2026",
                    "reason": "PncpResponseError (HTTP 500)",
                }
            ],
        },
    ]
    log_file.write_text("\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")

    # Default shows the latest (previous night) run
    out_latest = io.StringIO()
    call_command("show_daily_index_log", log_file=str(log_file), stdout=out_latest)
    text_latest = out_latest.getvalue()
    assert "2026-12-20" in text_latest
    assert "2026-12-19" not in text_latest
    assert "partial_failure" in text_latest
    assert "119" in text_latest
    assert "640" in text_latest
    assert "55" in text_latest
    assert "PncpResponseError (HTTP 500)" in text_latest
    assert "00000000000001/2026/2" in text_latest

    # Date filter shows 2026-12-19
    out_date = io.StringIO()
    call_command(
        "show_daily_index_log",
        log_file=str(log_file),
        date="2026-12-19",
        stdout=out_date,
    )
    assert "2026-12-19" in out_date.getvalue()
    assert "500" in out_date.getvalue()

    # JSON output mode
    out_json = io.StringIO()
    call_command(
        "show_daily_index_log",
        log_file=str(log_file),
        last=2,
        json=True,
        stdout=out_json,
    )
    parsed = json.loads(out_json.getvalue())
    assert [r["target_date"] for r in parsed] == ["2026-12-19", "2026-12-20"]

    # Missing log file produces clean message
    out_missing = io.StringIO()
    call_command(
        "show_daily_index_log",
        log_file=str(tmp_path / "missing.jsonl"),
        stdout=out_missing,
    )
    assert "No daily index runs" in out_missing.getvalue()


def test_launchd_plist_template_is_valid_and_runs_catch_up_at_two_and_six_thirty():
    """D30 item 2: the nightly routine catches up at 02:00 and retries at 06:30.

    The retry moved from 05:00 because the PNCP listing was down every morning from 04:00.
    """
    code_dir = Path(__file__).resolve().parent.parent
    plist_path = code_dir / "deploy" / "br.dev.rnobre.tcc-daily-index-update.plist"
    assert plist_path.is_file(), f"Missing launchd plist template at {plist_path}"

    data = plistlib.loads(plist_path.read_bytes())
    assert data["Label"] == "br.dev.rnobre.tcc-daily-index-update"
    assert "catch_up_daily_index" in data["ProgramArguments"]
    assert "update_daily_index" not in data["ProgramArguments"]
    assert data["RunAtLoad"] is False
    calendar = data["StartCalendarInterval"]
    assert [(entry["Hour"], entry["Minute"]) for entry in calendar] == [(2, 0), (6, 30)]
    assert "StandardOutPath" in data
    assert "StandardErrorPath" in data
    assert str(code_dir) not in data["WorkingDirectory"]


def test_readme_documents_daily_index_update_scheduling_and_logs():
    readme = (Path(__file__).resolve().parent.parent / "README.md").read_text(encoding="utf-8")
    assert "update_daily_index" in readme
    assert "show_daily_index_log" in readme
    assert "launchctl bootstrap" in readme
    assert "launchctl bootout" in readme
    assert "br.dev.rnobre.tcc-daily-index-update.plist" in readme
    assert "D17" in readme
    assert "temResultado" in readme
    assert "--date" in readme
    assert "stderr" in readme
    assert "catch_up_daily_index" in readme
    assert "--list" in readme
    assert "--until" in readme
    assert "--max-days" in readme
    assert "--rate-limit" in readme
    assert "--concurrency" in readme
    # Order and success rule, as the command help states them.
    assert "the one tried longest ago first" in readme
    assert "only when it started after its day ended" in readme
    # New pacing defaults and the reason for them, in one sentence.
    assert "`2.0` and `3`" in readme
    assert "`6.0` and `8`" in readme
    assert "`--request-timeout`" in readme
    assert "rate limit, not PNCP, was the bottleneck" in readme
    assert "SIGINT" in readme
    assert "130" in readme
    assert "143" in readme
    assert "10 minutes" in readme
    assert "PNCP is unreachable" in readme
    assert "daily_index.lock" in readme
    assert "Another daily index run is already active" in readme
    # Stop: a purchase still waiting for another request is abandoned, not waited for.
    assert "is abandoned, not waited for" in readme
    assert "before each PNCP request" in readme
    assert "A request already sent" in readme
    assert "fetched again on resume" in readme
    # PNCP outage: the budget belongs to each listing call, one per modality.
    assert "each publications listing call" in readme
    # The budget counts only time spent failing; a request that answers, however slowly, is free.
    assert "gives the whole budget back" in readme
    assert "since its last answer" in readme
    assert "wait 45 seconds before retrying" in readme
    # Known limit: restoring PostgreSQL alone can leave old vectors under other items.
    assert "restoring a PostgreSQL copy" in readme
    assert "which skips nothing" in readme


def _bulk_transport(total: int, *, on_item_fetch=None):
    """Transport with `total` purchases in modality 6 for 2026-12-20, one item each."""

    def transport(url: str, params: dict | None = None):
        if "/contratacoes/publicacao" in url:
            if (params or {}).get("codigoModalidadeContratacao") == 6:
                return 200, {
                    "data": [
                        _pub(seq, published_at="2026-12-20T09:00:00") for seq in range(1, total + 1)
                    ],
                    "totalRegistros": total,
                    **ENVELOPE,
                }
            return 204, None
        if url.endswith("/quantidade"):
            return 200, 1
        if url.endswith("/itens"):
            if on_item_fetch is not None:
                on_item_fetch(url)
            seq = url.split("/compras/2026/")[1].split("/")[0]
            return 200, [_item_payload(1, desc=f"DEMO-Item sintetico {seq}", has_result=True)]
        return 404, {}

    return transport


def _stored_item_endpoints() -> set[str]:
    return set(
        RawRecord.objects.filter(endpoint__endswith="/itens").values_list("endpoint", flat=True)
    )


@pytest.mark.django_db
def test_update_daily_index_commits_purchases_in_batches_of_200(tmp_path: Path):
    def interrupt_on_purchase_401(url: str):
        if "/compras/2026/401/" in url:
            raise KeyboardInterrupt

    with (
        patch("semantic_index.get_qdrant_client", return_value=_make_memory_qdrant()),
        pytest.raises(KeyboardInterrupt),
    ):
        call_command(
            "update_daily_index",
            date="2026-12-20",
            transport=_bulk_transport(450, on_item_fetch=interrupt_on_purchase_401),
            log_file=str(tmp_path / "daily_runs.jsonl"),
            stdout=io.StringIO(),
        )

    stored = _stored_item_endpoints()
    assert len(stored) == 400
    assert "/api/pncp/v1/orgaos/00000000000001/compras/2026/401/itens" not in stored


def _day_snapshot() -> list[dict]:
    rows = (
        PublicItem.objects.filter(published_on=date(2026, 12, 20))
        .order_by("cnpj", "purchase_sequence", "item_number")
        .values()
    )
    return [
        {k: v for k, v in row.items() if k not in {"id", "created_at", "updated_at"}}
        for row in rows
    ]


@pytest.mark.django_db
def test_update_daily_index_resumed_day_matches_uninterrupted_slice(tmp_path: Path):
    fake_model = FakeEmbeddingModel(name="test-a3-model", revision="rev1", dimension=16)
    log_file = tmp_path / "daily_runs.jsonl"

    def run(transport, qdrant):
        with patch("semantic_index.get_qdrant_client", return_value=qdrant):
            call_command(
                "update_daily_index",
                date="2026-12-20",
                transport=transport,
                embedding_model=fake_model,
                log_file=str(log_file),
                stdout=io.StringIO(),
            )

    clean_qdrant = _make_memory_qdrant()
    run(_bulk_transport(250), clean_qdrant)
    clean_slice = _day_snapshot()
    clean_endpoints = _stored_item_endpoints()
    assert len(clean_slice) == 250

    PublicItem.objects.all().delete()
    RawRecord.objects.all().delete()

    def interrupt_on_purchase_201(url: str):
        if "/compras/2026/201/" in url:
            raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        run(_bulk_transport(250, on_item_fetch=interrupt_on_purchase_201), _make_memory_qdrant())
    assert len(_stored_item_endpoints()) == 200

    fetched_on_resume: list[str] = []
    resumed_qdrant = _make_memory_qdrant()
    run(_bulk_transport(250, on_item_fetch=fetched_on_resume.append), resumed_qdrant)

    assert len(fetched_on_resume) == 50
    assert _day_snapshot() == clean_slice
    assert _stored_item_endpoints() == clean_endpoints
    assert len(resumed_qdrant._stored_points) == len(clean_qdrant._stored_points) == 250


def test_clean_stop_wakes_rate_limit_backoff_wait_at_once():
    from ingestion.management.commands.fetch_pncp import create_retrying_transport
    from semantic_index.daily_update import StopFlag, StopRequested

    stop = StopFlag()
    transport = create_retrying_transport(
        base_transport=lambda url, params=None: (429, {"retry_after": 600}),
        sleep_func=stop.sleep,
        rate_limit=0,
    )
    threading.Timer(0.1, stop.request).start()

    started = time.monotonic()
    with pytest.raises(StopRequested):
        transport("https://pncp.invalid/api/unused", None)
    assert time.monotonic() - started < 5


@pytest.mark.django_db
def test_update_daily_index_wires_clean_stop_into_retry_backoff(tmp_path: Path):
    from semantic_index.daily_update import StopFlag

    retrying = MagicMock(return_value=lambda url, params=None: (204, None))
    with patch("semantic_index.daily_update.create_retrying_transport", retrying):
        call_command(
            "update_daily_index",
            date="2026-12-20",
            log_file=str(tmp_path / "daily_runs.jsonl"),
            stdout=io.StringIO(),
        )

    sleep_func = retrying.call_args.kwargs["sleep_func"]
    assert isinstance(sleep_func.__self__, StopFlag)


@pytest.mark.parametrize(("signum", "exit_code"), [(signal.SIGINT, 130), (signal.SIGTERM, 143)])
@pytest.mark.django_db
def test_update_daily_index_stop_signal_finishes_in_flight_purchases_and_exits_nonzero(
    tmp_path: Path, signum: int, exit_code: int
):
    # Purchases 1, 2 and 3 must all be in flight before the signal; purchases 2 and 3
    # then finish, while purchase 4 is still queued and must not start.
    in_flight = threading.Barrier(3)
    release = threading.Event()

    def on_item_fetch(url: str):
        if "/compras/2026/1/" in url:
            try:
                in_flight.wait(10)
                if signal.getsignal(signum) in (signal.SIG_DFL, signal.default_int_handler):
                    raise AssertionError("no clean-stop handler installed for this signal")
                signal.raise_signal(signum)
                time.sleep(0.5)
            finally:
                release.set()
        elif "/compras/2026/2/" in url or "/compras/2026/3/" in url:
            in_flight.wait(10)
            release.wait(10)

    log_file = tmp_path / "daily_runs.jsonl"
    out = io.StringIO()
    err = io.StringIO()
    qdrant = _make_memory_qdrant()

    with (
        patch("semantic_index.get_qdrant_client", return_value=qdrant),
        pytest.raises(SystemExit) as exit_info,
    ):
        call_command(
            "update_daily_index",
            date="2026-12-20",
            transport=_bulk_transport(250, on_item_fetch=on_item_fetch),
            log_file=str(log_file),
            stdout=out,
            stderr=err,
        )

    assert exit_info.value.code == exit_code
    assert _stored_item_endpoints() == {
        f"/api/pncp/v1/orgaos/00000000000001/compras/2026/{seq}/itens" for seq in (1, 2, 3)
    }
    entry = json.loads(log_file.read_text(encoding="utf-8").strip())
    assert entry["status"] == "interrupted"
    assert entry["counts"]["purchases_fetched"] == 3
    assert entry["failures"] == []
    assert PublicItem.objects.count() == 0
    assert len(qdrant._stored_points) == 0
    assert "Run the same command again" in out.getvalue()
    assert err.getvalue() == ""


def test_update_daily_index_rate_limit_and_concurrency_defaults_are_unchanged():
    from semantic_index.management.commands.update_daily_index import Command

    parser = Command().create_parser("manage.py", "update_daily_index")
    assert parser.get_default("rate_limit") == 2.0
    assert parser.get_default("concurrency") == 3


def test_update_daily_index_request_timeout_defaults_to_ninety_seconds():
    from semantic_index.management.commands.update_daily_index import Command

    parser = Command().create_parser("manage.py", "update_daily_index")
    assert parser.get_default("request_timeout") == 90.0


@pytest.mark.parametrize("bad_timeout", ["0", "-5", "nan", "inf", "soon"])
def test_update_daily_index_refuses_a_request_timeout_that_is_not_positive_and_finite(
    bad_timeout: str,
):
    with pytest.raises(CommandError, match="must be a positive, finite number of seconds"):
        call_command(
            "update_daily_index",
            "--request-timeout",
            bad_timeout,
            date="2026-12-20",
            stdout=io.StringIO(),
        )


@pytest.mark.parametrize(
    ("cli_args", "expected"),
    [(["--request-timeout", "45"], 45.0), ([], 90.0)],
)
def test_update_daily_index_sends_the_request_timeout_to_every_pncp_request(
    monkeypatch, cli_args: list[str], expected: float
):
    timeouts: list[float | None] = []

    def pncp(url, params=None, *, timeout=None):
        timeouts.append(timeout)
        return 204, None

    monkeypatch.setattr("semantic_index.daily_update.urllib_transport", pncp)
    call_command(
        "update_daily_index",
        *cli_args,
        "--rate-limit",
        "1000",
        date="2026-12-20",
        dry_run=True,
        stdout=io.StringIO(),
        stderr=io.StringIO(),
    )

    assert timeouts
    assert set(timeouts) == {expected}


@pytest.mark.parametrize(
    "args",
    [
        ["--rate-limit", "0"],
        ["--rate-limit", "-1"],
        ["--rate-limit", "nan"],
        ["--rate-limit", "fast"],
        ["--concurrency", "0"],
        ["--concurrency", "9"],
        ["--concurrency", "two"],
        ["--concurrency", "2.5"],
    ],
)
def test_update_daily_index_refuses_invalid_rate_limit_and_concurrency(args: list[str]):
    with (
        patch(
            "semantic_index.daily_update.create_retrying_transport",
            side_effect=AssertionError("no request may be prepared for an invalid option"),
        ),
        pytest.raises(CommandError, match="must be"),
    ):
        call_command("update_daily_index", *args, date="2026-12-20", stdout=io.StringIO())


def test_run_daily_index_update_refuses_invalid_rate_limit_before_any_work():
    from semantic_index.daily_update import run_daily_index_update

    with pytest.raises(CommandError, match="--rate-limit must be"):
        run_daily_index_update(
            target_date_raw="2026-12-20",
            rate_limit=0,
            transport=lambda u, p=None: (204, None),
        )


@pytest.mark.django_db
def test_update_daily_index_passes_rate_limit_and_concurrency_to_transport_and_pool(
    tmp_path: Path,
):
    import concurrent.futures

    retrying = MagicMock(return_value=_bulk_transport(3))
    pool = MagicMock(wraps=concurrent.futures.ThreadPoolExecutor)
    with (
        patch("semantic_index.daily_update.create_retrying_transport", retrying),
        patch("semantic_index.daily_update.concurrent.futures.ThreadPoolExecutor", pool),
        patch("semantic_index.get_qdrant_client", return_value=_make_memory_qdrant()),
    ):
        call_command(
            "update_daily_index",
            date="2026-12-20",
            rate_limit=0.5,
            concurrency=5,
            embedding_model=FakeEmbeddingModel(name="test-a3-model", revision="rev1", dimension=16),
            log_file=str(tmp_path / "daily_runs.jsonl"),
            stdout=io.StringIO(),
        )

    assert retrying.call_args.kwargs["rate_limit"] == 0.5
    assert pool.call_args.kwargs["max_workers"] == 5


class _StopAfterFirstEmbedding(FakeEmbeddingModel):
    """Fake model that requests a clean stop as soon as its first batch is embedded."""

    def __init__(self, stop, **kwargs):
        super().__init__(**kwargs)
        self._stop = stop
        self._batches = 0

    def embed_passages(self, passages):
        vectors = super().embed_passages(passages)
        self._batches += 1
        if self._batches == 1:
            self._stop.request()
        return vectors


def _run_day(tmp_path: Path, *, qdrant, model, stop=None) -> dict:
    from semantic_index.daily_update import run_daily_index_update

    return run_daily_index_update(
        target_date_raw="2026-12-20",
        transport=_bulk_transport(5),
        embedding_model=model,
        qdrant_client=qdrant,
        log_file=tmp_path / "daily_runs.jsonl",
        stop=stop,
    )


@pytest.mark.django_db
def test_stop_during_indexing_finishes_batch_in_flight_and_records_interrupted(tmp_path: Path):
    from semantic_index.daily_update import StopFlag

    stop = StopFlag()
    model = _StopAfterFirstEmbedding(stop, name="test-a3-model", revision="rev1", dimension=16)
    qdrant = _make_memory_qdrant()

    with patch("semantic_index.daily_update.DEFAULT_BATCH_SIZE", 2):
        entry = _run_day(tmp_path, qdrant=qdrant, model=model, stop=stop)

    assert entry["status"] == "interrupted"
    assert entry["counts"]["points_indexed"] == 2
    assert len(model.embedded_passages) == 2
    assert len(qdrant._stored_points) == 2


def _point_snapshot(client) -> dict:
    return {pid: (point.payload, point.vector) for pid, point in client._stored_points.items()}


@pytest.mark.django_db
def test_resumed_indexing_embeds_only_remaining_items_and_matches_clean_collection(
    tmp_path: Path,
):
    from semantic_index.daily_update import StopFlag

    with patch("semantic_index.daily_update.DEFAULT_BATCH_SIZE", 2):
        clean_qdrant = _make_memory_qdrant()
        clean = _run_day(
            tmp_path,
            qdrant=clean_qdrant,
            model=FakeEmbeddingModel(name="test-a3-model", revision="rev1", dimension=16),
        )
        assert clean["status"] == "success"
        clean_points = _point_snapshot(clean_qdrant)
        assert len(clean_points) == 5
        descriptions = list(
            PublicItem.objects.filter(published_on=date(2026, 12, 20))
            .order_by("pk")
            .values_list("description", flat=True)
        )

        stop = StopFlag()
        qdrant = _make_memory_qdrant()
        first = _StopAfterFirstEmbedding(stop, name="test-a3-model", revision="rev1", dimension=16)
        interrupted = _run_day(tmp_path, qdrant=qdrant, model=first, stop=stop)
        assert interrupted["status"] == "interrupted"

        second_model = FakeEmbeddingModel(name="test-a3-model", revision="rev1", dimension=16)
        resumed = _run_day(tmp_path, qdrant=qdrant, model=second_model)

    assert second_model.embedded_passages == descriptions[2:]
    assert resumed["status"] == "success"
    assert resumed["counts"]["points_indexed"] == 3
    assert resumed["counts"]["points_skipped"] == 2
    assert _point_snapshot(qdrant) == clean_points


@pytest.mark.django_db
def test_indexing_embeds_again_only_points_whose_stored_payload_differs(tmp_path: Path):
    with patch("semantic_index.daily_update.DEFAULT_BATCH_SIZE", 2):
        qdrant = _make_memory_qdrant()
        _run_day(
            tmp_path,
            qdrant=qdrant,
            model=FakeEmbeddingModel(name="test-a3-model", revision="rev1", dimension=16),
        )
        changed_id = min(qdrant._stored_points)
        qdrant._stored_points[changed_id].payload["state"] = "XX"

        model = FakeEmbeddingModel(name="test-a3-model", revision="rev1", dimension=16)
        entry = _run_day(tmp_path, qdrant=qdrant, model=model)

    assert len(model.embedded_passages) == 1
    assert entry["counts"]["points_indexed"] == 1
    assert entry["counts"]["points_skipped"] == 4
    assert qdrant._stored_points[changed_id].payload["state"] == "PA"


def test_a_stop_is_seen_before_the_next_listing_page_is_requested(monkeypatch):
    import time

    from semantic_index.daily_update import StopFlag, run_daily_index_update

    stop = StopFlag()
    listing_pages: list[int] = []

    def pncp(url, params=None, *, timeout=None):
        params = params or {}
        if "/contratacoes/publicacao" not in url:
            return 404, {}
        if params.get("codigoModalidadeContratacao") != 6:
            return 204, None
        page = params["pagina"]
        listing_pages.append(page)
        # A slow PNCP: each answer comes after the rate limiter's interval, so the limiter never
        # sleeps and only the stop check before each request can see the signal.
        time.sleep(0.01)
        if page == 2:
            stop.request()
        return 200, {
            "data": [],
            "totalRegistros": 0,
            "totalPaginas": 15,
            "numeroPagina": page,
            "paginasRestantes": 15 - page,
        }

    monkeypatch.setattr("semantic_index.daily_update.urllib_transport", pncp)

    run_daily_index_update(
        target_date_raw="2026-12-20",
        dry_run=True,
        stop=stop,
        rate_limit=1000,
        stdout_write=lambda _message: None,
        stderr_write=lambda _message: None,
    )

    assert listing_pages == [1, 2]


def test_a_stop_on_the_catch_up_listing_is_seen_before_the_next_page(monkeypatch):
    import time

    from semantic_index.daily_update import (
        CATCH_UP_LISTING_DEADLINE_SECONDS,
        StopFlag,
        run_daily_index_update,
    )

    stop = StopFlag()
    listing_pages: list[int] = []
    calls_after_stop: list[int] = []

    def pncp(url, params=None, *, timeout=None):
        params = params or {}
        if "/contratacoes/publicacao" not in url:
            return 404, {}
        if params.get("codigoModalidadeContratacao") != 6:
            return 204, None
        page = params["pagina"]
        if stop.requested:
            calls_after_stop.append(page)
        listing_pages.append(page)
        # Same slow PNCP as above, on the catch-up path: the 600 s listing transport, not the
        # plain one, must check the stop before each page.
        time.sleep(0.01)
        if page == 2:
            stop.request()
        return 200, {
            "data": [],
            "totalRegistros": 0,
            "totalPaginas": 15,
            "numeroPagina": page,
            "paginasRestantes": 15 - page,
        }

    monkeypatch.setattr("semantic_index.daily_update.urllib_transport", pncp)

    run_daily_index_update(
        target_date_raw="2026-12-20",
        dry_run=True,
        stop=stop,
        rate_limit=1000,
        listing_deadline_seconds=CATCH_UP_LISTING_DEADLINE_SECONDS,
        stdout_write=lambda _message: None,
        stderr_write=lambda _message: None,
    )

    assert listing_pages == [1, 2]
    assert calls_after_stop == []


@pytest.mark.django_db
def test_a_stop_during_a_purchase_stops_its_next_item_page(monkeypatch):
    import time

    from semantic_index.daily_update import StopFlag, run_daily_index_update

    stop = StopFlag()
    item_pages: list[int] = []

    def pncp(url, params=None, *, timeout=None):
        params = params or {}
        if "/contratacoes/publicacao" in url:
            if params.get("codigoModalidadeContratacao") == 6:
                return 200, {
                    "data": [_pub(1, published_at="2026-12-20T09:00:00")],
                    "totalRegistros": 1,
                    **ENVELOPE,
                }
            return 204, None
        if url.endswith("/quantidade"):
            return 200, 3
        if url.endswith("/itens"):
            page = params["pagina"]
            item_pages.append(page)
            time.sleep(0.01)  # slow PNCP, as in the listing test above
            if page == 1:
                stop.request()
            return 200, [_item_payload(page)]
        return 404, {}

    monkeypatch.setattr("semantic_index.daily_update.urllib_transport", pncp)

    run_daily_index_update(
        target_date_raw="2026-12-20",
        dry_run=True,
        stop=stop,
        rate_limit=1000,
        stdout_write=lambda _message: None,
        stderr_write=lambda _message: None,
    )

    assert item_pages == [1]


def _purchases_transport(items_by_seq: dict[int, list[dict]]):
    """Serve one 2026-12-20 publication per purchase (CNPJ 00000000000001) and its items."""

    def transport(url: str, params: dict | None = None):
        if "/contratacoes/publicacao" in url:
            if (params or {}).get("codigoModalidadeContratacao") == 6:
                return 200, {
                    "data": [_pub(seq) for seq in items_by_seq],
                    "totalRegistros": len(items_by_seq),
                    **ENVELOPE,
                }
            return 204, None
        for seq, items in items_by_seq.items():
            if f"/compras/2026/{seq}/" in url:
                if url.endswith("/quantidade"):
                    return 200, len(items)
                if url.endswith("/itens"):
                    return 200, items
        return 404, {}

    return transport


def _last_log_entry(log_file: Path) -> dict:
    return json.loads(log_file.read_text(encoding="utf-8").strip().splitlines()[-1])


@pytest.mark.django_db
def test_update_daily_index_negative_item_number_closes_day_as_success(tmp_path: Path):
    """D30(5): a purchase whose only problem is a negative numeroItem; the day succeeds."""
    transport = _purchases_transport(
        {
            1: [_item_payload(1), _item_payload(2)],
            2: [_item_payload(1), _item_payload(-3, desc="SECRET_INVALID_ITEM_MARKER")],
        }
    )
    fake_model = FakeEmbeddingModel(name="test-a3-model", revision="rev1", dimension=16)
    mock_qdrant = _make_memory_qdrant()
    log_file = tmp_path / "daily_runs.jsonl"
    out = io.StringIO()
    err = io.StringIO()

    with patch("semantic_index.get_qdrant_client", return_value=mock_qdrant):
        call_command(
            "update_daily_index",
            date="2026-12-20",
            transport=transport,
            embedding_model=fake_model,
            log_file=str(log_file),
            stdout=out,
            stderr=err,
        )

    entry = _last_log_entry(log_file)
    assert entry["status"] == "success"
    assert entry["failures"] == []
    assert [p["pncp_key"] for p in entry["invalid_purchases"]] == ["00000000000001/2026/2"]
    assert "-3" in entry["invalid_purchases"][0]["reason"]
    assert entry["counts"]["purchases_invalid"] == 1
    assert entry["counts"]["build_failed_purchases"] == 0
    assert entry["counts"]["items_built"] == 2
    assert PublicItem.objects.filter(published_on=date(2026, 12, 20)).count() == 2
    assert "Invalid purchases: 1" in out.getvalue()
    assert "00000000000001/2026/2" in out.getvalue()
    assert "SECRET_INVALID_ITEM_MARKER" not in log_file.read_text(encoding="utf-8")
    assert "SECRET_INVALID_ITEM_MARKER" not in out.getvalue() + err.getvalue()


@pytest.mark.django_db
def test_catch_up_closes_old_partial_failure_left_by_a_negative_item(tmp_path: Path):
    """D30(5): an old partial_failure from a negative item's IntegrityError closes on the retry."""
    transport = _purchases_transport(
        {
            1: [_item_payload(1)],
            2: [_item_payload(1), _item_payload(-3)],
        }
    )
    fake_model = FakeEmbeddingModel(name="test-a3-model", revision="rev1", dimension=16)
    mock_qdrant = _make_memory_qdrant()
    log_file = tmp_path / "daily_runs.jsonl"
    old_entry = {
        "target_date": "2026-12-20",
        "started_at": "2026-12-21T02:00:00-03:00",
        "finished_at": "2026-12-21T02:05:00-03:00",
        "duration_seconds": 300.0,
        "status": "partial_failure",
        "modalities": [6],
        "collection_name": "old",
        "counts": {},
        "failures": [
            {
                "stage": "build_public_items",
                "pncp_key": "00000000000001/2026/2",
                "control": None,
                "reason": "IntegrityError",
            }
        ],
    }
    log_file.write_text(json.dumps(old_entry) + "\n", encoding="utf-8")
    until = date(2026, 12, 20)
    assert pending_daily_days(log_file, until=until) == [(until, "partial_failure")]

    with patch("semantic_index.get_qdrant_client", return_value=mock_qdrant):
        result = run_catch_up(
            until=until,
            log_path=log_file,
            stop=StopFlag(),
            stdout_write=lambda _message: None,
            stderr_write=lambda _message: None,
            transport=transport,
            embedding_model=fake_model,
            qdrant_client=mock_qdrant,
        )

    assert result.partial_days == []
    assert result.entries[-1]["status"] == "success"
    assert pending_daily_days(log_file, until=until) == []


@pytest.mark.django_db
def test_update_daily_index_other_integrity_error_stays_partial_failure(
    tmp_path: Path, monkeypatch
):
    """D30(5) guard: an IntegrityError with another cause keeps the day as partial_failure."""
    transport = _purchases_transport({1: [_item_payload(1)], 2: [_item_payload(1)]})
    through_manager = PublicItem.raw_records.through.objects
    original_bulk_create = through_manager.bulk_create

    def failing_for_purchase_2(objs, *args, **kwargs):
        rows = list(objs)
        if rows and PublicItem.objects.filter(pk=rows[0].publicitem_id, purchase_sequence=2):
            raise IntegrityError('duplicate key value violates unique constraint "synthetic"')
        return original_bulk_create(rows, *args, **kwargs)

    monkeypatch.setattr(through_manager, "bulk_create", failing_for_purchase_2)
    fake_model = FakeEmbeddingModel(name="test-a3-model", revision="rev1", dimension=16)
    mock_qdrant = _make_memory_qdrant()
    log_file = tmp_path / "daily_runs.jsonl"

    with (
        patch("semantic_index.get_qdrant_client", return_value=mock_qdrant),
        pytest.raises(CommandError, match="1 failure"),
    ):
        call_command(
            "update_daily_index",
            date="2026-12-20",
            transport=transport,
            embedding_model=fake_model,
            log_file=str(log_file),
            stdout=io.StringIO(),
            stderr=io.StringIO(),
        )

    entry = _last_log_entry(log_file)
    assert entry["status"] == "partial_failure"
    assert [failure["reason"] for failure in entry["failures"]] == ["IntegrityError"]
    assert entry.get("invalid_purchases", []) == []
    assert entry["counts"].get("purchases_invalid", 0) == 0


def test_format_daily_log_entry_lists_invalid_purchases_and_reads_old_records():
    new_entry = {
        "target_date": "2026-12-20",
        "status": "success",
        "counts": {"purchases_invalid": 1},
        "failures": [],
        "invalid_purchases": [
            {"pncp_key": "00000000000001/2026/2", "reason": "numeroItem -3 is not an integer"}
        ],
    }
    text = format_daily_log_entry(new_entry)
    assert "Invalid purchases (1)" in text
    assert "00000000000001/2026/2: numeroItem -3 is not an integer" in text

    old_entry = {
        "target_date": "2026-12-19",
        "status": "partial_failure",
        "counts": {"purchases_fetched": 3},
        "failures": [
            {
                "stage": "build_public_items",
                "pncp_key": "00000000000001/2026/2",
                "control": None,
                "reason": "IntegrityError",
            }
        ],
    }
    old_text = format_daily_log_entry(old_entry)
    assert "Invalid purchases: none" in old_text
    assert "IntegrityError" in old_text


@pytest.mark.django_db
def test_update_daily_index_day_with_only_invalid_purchases_is_not_success(tmp_path: Path):
    """D30(7): a day that built no item and has invalid purchases is retried, not closed.

    If PNCP changes the numeroItem format, every purchase is invalid and the day must stay open.
    """
    transport = _purchases_transport({1: [_item_payload(-3)], 2: [_item_payload(0)]})
    fake_model = FakeEmbeddingModel(name="test-a3-model", revision="rev1", dimension=16)
    mock_qdrant = _make_memory_qdrant()
    log_file = tmp_path / "daily_runs.jsonl"

    with (
        patch("semantic_index.get_qdrant_client", return_value=mock_qdrant),
        pytest.raises(CommandError, match="invalid numeroItem"),
    ):
        call_command(
            "update_daily_index",
            date="2026-12-20",
            transport=transport,
            embedding_model=fake_model,
            log_file=str(log_file),
            stdout=io.StringIO(),
            stderr=io.StringIO(),
        )

    entry = _last_log_entry(log_file)
    assert entry["status"] == "partial_failure"
    assert entry["failures"] == []
    assert len(entry["invalid_purchases"]) == 2
    assert entry["counts"]["items_built"] == 0
