"""Management command to snapshot the federal Compras.gov.br unit catalog."""

import hashlib
import json
import time
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any

from django.core.management.base import BaseCommand, CommandError

from ingestion.client import TransportCallable, urllib_transport
from ingestion.management.commands.fetch_pncp import RetryingTransport

MATERIAL_URL = (
    "https://dadosabertos.compras.gov.br/modulo-material/6_consultarMaterialUnidadeFornecimento"
)
SERVICE_URL = "https://dadosabertos.compras.gov.br/modulo-servico/7_consultarUndMedidaServico"
DEFAULT_SNAPSHOT_PATH = Path(__file__).resolve().parents[2] / "unit_catalog_snapshot.json"
DEFAULT_PAGE_SIZE = 500


def compute_payload_sha256(payload: dict[str, Any]) -> str:
    """Compute a deterministic SHA-256 hex digest of the catalog payload."""
    canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _clean_catalog_text(value: Any) -> str:
    if value is None:
        return ""
    return " ".join(str(value).split())


def _fetch_all_pages(
    transport: Callable[[str, dict[str, Any] | None], tuple[int, Any]],
    url: str,
    *,
    page_size: int = DEFAULT_PAGE_SIZE,
) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    page = 1
    total_pages: int | None = None

    while total_pages is None or page <= total_pages:
        status, data = transport(url, {"pagina": page, "tamanhoPagina": page_size})
        if status != 200 or not isinstance(data, dict):
            raise CommandError(f"Failed to fetch catalog from {url} (page {page}): HTTP {status}")
        rows = data.get("resultado")
        if not isinstance(rows, list):
            raise CommandError(
                f"Malformed catalog response from {url} (page {page}): missing 'resultado' list"
            )
        records.extend(rows)

        raw_total = data.get("totalPaginas")
        if raw_total is not None:
            total_pages = int(raw_total)
        elif data.get("paginasRestantes") == 0 or not rows:
            break
        page += 1

    return records


def _extract_material_entries(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    unique: dict[tuple[str, str, str, bool], dict[str, Any]] = {}
    for row in rows:
        if not isinstance(row, dict):
            raise CommandError(f"Expected dict row in material catalog, got {type(row).__name__}")
        abbr = _clean_catalog_text(row.get("siglaUnidadeFornecimento"))
        name = _clean_catalog_text(row.get("nomeUnidadeFornecimento"))
        desc = _clean_catalog_text(row.get("descricaoUnidadeFornecimento"))
        if not abbr or not name:
            raise CommandError(f"Material catalog entry missing abbreviation or name: {row!r}")
        active = bool(row.get("statusUnidadeFornecimento"))
        key = (abbr, name, desc, active)
        unique[key] = {
            "abbreviation": abbr,
            "name": name,
            "description": desc,
            "active": active,
        }
    return [unique[k] for k in sorted(unique)]


def _extract_service_entries(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    unique: dict[tuple[str, str, bool], dict[str, Any]] = {}
    for row in rows:
        if not isinstance(row, dict):
            raise CommandError(f"Expected dict row in service catalog, got {type(row).__name__}")
        abbr = _clean_catalog_text(row.get("siglaUnidadeMedida"))
        name = _clean_catalog_text(row.get("nomeUnidadeMedida"))
        if not abbr or not name:
            raise CommandError(f"Service catalog entry missing abbreviation or name: {row!r}")
        active = bool(row.get("statusUnidadeMedida"))
        key = (abbr, name, active)
        unique[key] = {
            "abbreviation": abbr,
            "name": name,
            "active": active,
        }
    return [unique[k] for k in sorted(unique)]


def fetch_catalog_snapshot(
    *,
    transport: TransportCallable | None = None,
    retrieved_on: str | None = None,
    page_size: int = DEFAULT_PAGE_SIZE,
    sleep_func: Callable[[float], None] | None = None,
    max_attempts: int = 5,
    backoff_factor: float = 2.0,
) -> dict[str, Any]:
    """Download both Compras.gov.br catalog endpoints and build a sorted snapshot dict."""
    base_transport = transport or urllib_transport
    retrying = RetryingTransport(
        base_transport=base_transport,
        max_attempts=max_attempts,
        backoff_factor=backoff_factor,
        sleep_func=sleep_func or time.sleep,
        rate_limit_initial_wait=5.0,
        rate_limit_max_wait=120.0,
        rate_limit_max_attempts=max_attempts,
    )

    material_rows = _fetch_all_pages(retrying, MATERIAL_URL, page_size=page_size)
    service_rows = _fetch_all_pages(retrying, SERVICE_URL, page_size=page_size)

    payload = {
        "material": _extract_material_entries(material_rows),
        "service": _extract_service_entries(service_rows),
    }
    snapshot_date = retrieved_on or date.today().isoformat()
    return {
        "retrieved_on": snapshot_date,
        "sources": {
            "material": MATERIAL_URL,
            "service": SERVICE_URL,
        },
        "payload_sha256": compute_payload_sha256(payload),
        "payload": payload,
    }


class Command(BaseCommand):
    help = "Fetch Compras.gov.br supply-unit catalogs and write a deterministic JSON snapshot."

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--output",
            default=str(DEFAULT_SNAPSHOT_PATH),
            help=f"Destination JSON path (default: {DEFAULT_SNAPSHOT_PATH})",
        )
        parser.add_argument(
            "--retrieved-on",
            default=None,
            help="Override retrieval ISO date (YYYY-MM-DD); defaults to today.",
        )
        parser.add_argument(
            "--page-size",
            type=int,
            default=DEFAULT_PAGE_SIZE,
            help=f"API page size (default: {DEFAULT_PAGE_SIZE}).",
        )

    def handle(self, *args, **options) -> None:
        output_path = Path(options["output"])
        snapshot = fetch_catalog_snapshot(
            transport=urllib_transport,
            retrieved_on=options.get("retrieved_on"),
            page_size=options["page_size"],
        )
        output_path.parent.mkdir(parents=True, exist_ok=True)
        serialized = json.dumps(snapshot, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
        output_path.write_text(serialized, encoding="utf-8")
        self.stdout.write(
            f"Wrote {len(snapshot['payload']['material'])} material and "
            f"{len(snapshot['payload']['service'])} service entries to {output_path} "
            f"(sha256={snapshot['payload_sha256']})."
        )
