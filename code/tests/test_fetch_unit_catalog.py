import json
from pathlib import Path
from unittest.mock import patch

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError


def _fake_catalog_transport(responses_by_url_page):
    calls = []

    def transport(url, params=None, timeout=30.0):
        page = int((params or {}).get("pagina", 1))
        calls.append((url, dict(params or {})))
        key = (url, page)
        if key not in responses_by_url_page:
            raise AssertionError(f"Unexpected request: {key}")
        outcome = responses_by_url_page[key]
        if callable(outcome):
            return outcome()
        return outcome

    return transport, calls


def test_fetch_unit_catalog_paginates_sorts_deduplicates_and_writes_sha256(tmp_path: Path):
    from ingestion.management.commands.fetch_unit_catalog import (
        MATERIAL_URL,
        SERVICE_URL,
        compute_payload_sha256,
        fetch_catalog_snapshot,
    )

    responses = {
        (MATERIAL_URL, 1): (
            200,
            {
                "totalPaginas": 2,
                "paginasRestantes": 1,
                "resultado": [
                    {
                        "siglaUnidadeFornecimento": "UN",
                        "nomeUnidadeFornecimento": "UNIDADE",
                        "descricaoUnidadeFornecimento": "UNIDADE",
                        "statusUnidadeFornecimento": True,
                    },
                    {
                        "siglaUnidadeFornecimento": "CX",
                        "nomeUnidadeFornecimento": "CAIXA",
                        "descricaoUnidadeFornecimento": "CAIXA",
                        "statusUnidadeFornecimento": True,
                    },
                ],
            },
        ),
        (MATERIAL_URL, 2): (
            200,
            {
                "totalPaginas": 2,
                "paginasRestantes": 0,
                "resultado": [
                    {
                        "siglaUnidadeFornecimento": "CX",
                        "nomeUnidadeFornecimento": "CAIXA",
                        "descricaoUnidadeFornecimento": "CAIXA",
                        "statusUnidadeFornecimento": True,
                    },
                    {
                        "siglaUnidadeFornecimento": "TB",
                        "nomeUnidadeFornecimento": "TAMBOR",
                        "descricaoUnidadeFornecimento": "TAMBOR",
                        "statusUnidadeFornecimento": True,
                    },
                ],
            },
        ),
        (SERVICE_URL, 1): (
            200,
            {
                "totalPaginas": 2,
                "paginasRestantes": 1,
                "resultado": [
                    {
                        "siglaUnidadeMedida": "UN",
                        "nomeUnidadeMedida": "UNIDADE",
                        "statusUnidadeMedida": True,
                    },
                ],
            },
        ),
        (SERVICE_URL, 2): (
            200,
            {
                "totalPaginas": 2,
                "paginasRestantes": 0,
                "resultado": [
                    {
                        "siglaUnidadeMedida": "TB",
                        "nomeUnidadeMedida": "TERABYTE",
                        "statusUnidadeMedida": True,
                    },
                ],
            },
        ),
    }
    transport, calls = _fake_catalog_transport(responses)

    snapshot = fetch_catalog_snapshot(
        transport=transport,
        retrieved_on="2026-12-05",
        sleep_func=lambda _sec: None,
    )

    assert len(calls) == 4
    assert snapshot["retrieved_on"] == "2026-12-05"
    assert snapshot["sources"] == {"material": MATERIAL_URL, "service": SERVICE_URL}
    assert snapshot["payload"]["material"] == [
        {
            "abbreviation": "CX",
            "name": "CAIXA",
            "description": "CAIXA",
            "active": True,
        },
        {
            "abbreviation": "TB",
            "name": "TAMBOR",
            "description": "TAMBOR",
            "active": True,
        },
        {
            "abbreviation": "UN",
            "name": "UNIDADE",
            "description": "UNIDADE",
            "active": True,
        },
    ]
    assert snapshot["payload"]["service"] == [
        {
            "abbreviation": "TB",
            "name": "TERABYTE",
            "active": True,
        },
        {
            "abbreviation": "UN",
            "name": "UNIDADE",
            "active": True,
        },
    ]
    assert snapshot["payload_sha256"] == compute_payload_sha256(snapshot["payload"])

    out_path = tmp_path / "snapshot.json"
    with patch(
        "ingestion.management.commands.fetch_unit_catalog.urllib_transport",
        side_effect=transport,
    ):
        call_command(
            "fetch_unit_catalog",
            output=str(out_path),
            retrieved_on="2026-12-05",
        )

    written = json.loads(out_path.read_text(encoding="utf-8"))
    assert written == snapshot


def test_fetch_unit_catalog_retries_transient_server_error():
    from ingestion.management.commands.fetch_unit_catalog import (
        MATERIAL_URL,
        SERVICE_URL,
        fetch_catalog_snapshot,
    )

    attempts = {"mat": 0}

    def flaky_material():
        attempts["mat"] += 1
        if attempts["mat"] == 1:
            return (503, {"error": "unavailable"})
        return (
            200,
            {
                "totalPaginas": 1,
                "paginasRestantes": 0,
                "resultado": [
                    {
                        "siglaUnidadeFornecimento": "KG",
                        "nomeUnidadeFornecimento": "QUILOGRAMA",
                        "descricaoUnidadeFornecimento": "QUILOGRAMA",
                        "statusUnidadeFornecimento": True,
                    }
                ],
            },
        )

    responses = {
        (MATERIAL_URL, 1): flaky_material,
        (SERVICE_URL, 1): (
            200,
            {
                "totalPaginas": 1,
                "paginasRestantes": 0,
                "resultado": [
                    {
                        "siglaUnidadeMedida": "H",
                        "nomeUnidadeMedida": "HORA",
                        "statusUnidadeMedida": True,
                    }
                ],
            },
        ),
    }
    transport, _calls = _fake_catalog_transport(responses)
    slept = []

    snapshot = fetch_catalog_snapshot(
        transport=transport,
        retrieved_on="2026-12-05",
        sleep_func=slept.append,
    )

    assert attempts["mat"] == 2
    assert len(slept) == 1
    assert len(snapshot["payload"]["material"]) == 1
    assert len(snapshot["payload"]["service"]) == 1


def test_fetch_unit_catalog_raises_command_error_on_bad_response(tmp_path: Path):
    from ingestion.management.commands.fetch_unit_catalog import MATERIAL_URL

    def fail_transport(url, params=None, timeout=30.0):
        if url == MATERIAL_URL:
            return (400, {"error": "bad request"})
        return (200, {"totalPaginas": 1, "paginasRestantes": 0, "resultado": []})

    out_path = tmp_path / "snapshot.json"
    with (
        patch(
            "ingestion.management.commands.fetch_unit_catalog.urllib_transport",
            side_effect=fail_transport,
        ),
        pytest.raises(CommandError),
    ):
        call_command(
            "fetch_unit_catalog",
            output=str(out_path),
            retrieved_on="2026-12-05",
        )
    assert not out_path.exists()
