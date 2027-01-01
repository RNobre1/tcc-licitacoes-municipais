from __future__ import annotations

import contextlib
import threading
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any

import httpx

FETCH_FAILURE_CACHE_TIMEOUT_SECONDS = 300
ON_DEMAND_FETCH_TIMEOUT_SECONDS = 2.0
PNCP_HTTP_MAX_CONNECTIONS = 2
PNCP_HTTP_MAX_KEEPALIVE_CONNECTIONS = 2
# 15s stays warm across quick interactive screening/decide actions while expiring
# sockets before common reverse-proxy idle timeouts (30-60s).
PNCP_HTTP_KEEPALIVE_EXPIRY_SECONDS = 15.0
# A PNCP answer without a valid value is kept for this long. Three days: the screen and the warm-up
# would otherwise ask again, on every load, for a price PNCP has already answered.
NO_VALID_PRICE_ANSWER_MAX_AGE = timedelta(days=3)

_PNCP_HTTP_CLIENT: Any = None
_PNCP_HTTP_CLIENT_LOCK = threading.Lock()


def get_pncp_http_client() -> Any:
    """Return the process-wide thread-safe httpx.Client for on-demand PNCP lookups."""
    global _PNCP_HTTP_CLIENT
    if _PNCP_HTTP_CLIENT is None:
        with _PNCP_HTTP_CLIENT_LOCK:
            if _PNCP_HTTP_CLIENT is None:
                limits = httpx.Limits(
                    max_connections=PNCP_HTTP_MAX_CONNECTIONS,
                    max_keepalive_connections=PNCP_HTTP_MAX_KEEPALIVE_CONNECTIONS,
                    keepalive_expiry=PNCP_HTTP_KEEPALIVE_EXPIRY_SECONDS,
                )
                _PNCP_HTTP_CLIENT = httpx.Client(
                    limits=limits,
                    timeout=ON_DEMAND_FETCH_TIMEOUT_SECONDS,
                    http2=False,
                )
    return _PNCP_HTTP_CLIENT


def _reset_pncp_http_client() -> None:
    """Close and clear the cached httpx.Client (primarily for test isolation)."""
    global _PNCP_HTTP_CLIENT
    with _PNCP_HTTP_CLIENT_LOCK:
        client = _PNCP_HTTP_CLIENT
        _PNCP_HTTP_CLIENT = None
    if client is not None:
        with contextlib.suppress(Exception):
            client.close()


def build_provenance_url(cnpj: str, year: int, purchase_sequence: int) -> str:
    """Build the public PNCP purchase page URL from PNCP key components."""
    return f"https://pncp.gov.br/app/editais/{cnpj}/{year}/{purchase_sequence}"


@dataclass(frozen=True)
class Candidate:
    """A price candidate built from a normalized PublicItem."""

    id: int
    description: str
    unit: str
    quantity: Decimal
    agency: str
    date: date
    source: str = "PNCP"
    provenance: str = ""
    similarity: float = 0.0
    awarded_unit_price: Decimal | None = None
    estimated_unit_price: Decimal | None = None
    secret_budget: bool = False
    item_id: int | None = None
    result_date: date | None = None
    state: str = ""

    @property
    def published_on(self) -> date:
        return self.date

    @property
    def price(self) -> Decimal | None:
        """Display price: awarded when present, else estimated if not secret budget."""
        if self.secret_budget:
            return None
        if self.awarded_unit_price is not None and self.awarded_unit_price > Decimal("0.00"):
            return self.awarded_unit_price
        if self.estimated_unit_price is not None and self.estimated_unit_price > Decimal("0.00"):
            return self.estimated_unit_price
        return None

    @property
    def is_estimated(self) -> bool:
        """Return True when displaying estimated price instead of awarded."""
        if self.secret_budget:
            return False
        has_awarded = self.awarded_unit_price is not None and self.awarded_unit_price > Decimal(
            "0.00"
        )
        has_estimated = (
            self.estimated_unit_price is not None and self.estimated_unit_price > Decimal("0.00")
        )
        return not has_awarded and has_estimated

    @property
    def price_kind(self) -> str:
        """Price classification: 'awarded', 'estimated', 'secret_budget', or 'no_price'."""
        if self.secret_budget:
            return "secret_budget"
        if self.awarded_unit_price is not None and self.awarded_unit_price > Decimal("0.00"):
            return "awarded"
        if self.estimated_unit_price is not None and self.estimated_unit_price > Decimal("0.00"):
            return "estimated"
        return "no_price"

    @property
    def usable_calculation_price(self) -> Decimal | None:
        """Price usable for estimation calculation: awarded prices only.

        Estimated prices, zero prices, and secret budget items return None
        and never enter calculation.
        """
        if self.secret_budget or self.is_estimated:
            return None
        if self.awarded_unit_price is not None and self.awarded_unit_price > Decimal("0.00"):
            return self.awarded_unit_price
        return None

    @property
    def has_usable_calculation_price(self) -> bool:
        return self.usable_calculation_price is not None


def candidate_from_public_item(
    public_item: Any,
    similarity: float = 0.0,
    item_id: int | None = None,
    result_date: date | None = None,
) -> Candidate:
    """Build a Candidate instance from a PublicItem and search score."""
    from pricing.price_age import extract_result_date_from_public_item

    provenance = build_provenance_url(
        cnpj=public_item.cnpj,
        year=public_item.year,
        purchase_sequence=public_item.purchase_sequence,
    )
    resolved_result_date = (
        result_date
        if result_date is not None
        else extract_result_date_from_public_item(public_item)
    )
    return Candidate(
        id=public_item.pk,
        description=public_item.description,
        unit=public_item.unit,
        quantity=public_item.quantity,
        agency=public_item.agency_name,
        date=public_item.published_on,
        source="PNCP",
        provenance=provenance,
        similarity=float(similarity),
        awarded_unit_price=public_item.awarded_unit_price,
        estimated_unit_price=public_item.estimated_unit_price,
        secret_budget=public_item.secret_budget,
        item_id=item_id,
        result_date=resolved_result_date,
        state=getattr(public_item, "state", None) or "",
    )


def as_candidate(candidate: Any) -> Candidate:
    """Normalize a Candidate or demo PriceCandidate to Candidate."""
    from . import demo_data

    if isinstance(candidate, demo_data.PriceCandidate):
        return Candidate(
            id=candidate.id,
            description=candidate.description,
            unit=candidate.unit,
            quantity=candidate.quantity,
            agency=candidate.agency,
            date=candidate.date,
            source=candidate.source,
            provenance=candidate.provenance,
            similarity=candidate.similarity,
            awarded_unit_price=candidate.price,
            item_id=candidate.item_id,
        )
    return candidate


def _failure_cache_key(public_item: Any) -> str | None:
    item_pk = getattr(public_item, "pk", None)
    if isinstance(item_pk, (int, str)) and str(item_pk).isalnum():
        return f"pncp_fetch_failed_{item_pk}"
    return None


def is_fetch_failure_cached(public_item: Any) -> bool:
    """Return True if a recent on-demand PNCP fetch failed for this item."""
    from django.core.cache import cache

    cache_key = _failure_cache_key(public_item)
    if not cache_key:
        return False
    try:
        return bool(cache.get(cache_key))
    except Exception:
        # A cache outage must not turn an optional lookup into a page error.
        return False


def record_fetch_failure(public_item: Any) -> None:
    """Remember a failed PNCP fetch for 5 minutes to prevent retry storms."""
    from django.core.cache import cache

    cache_key = _failure_cache_key(public_item)
    if not cache_key:
        return
    with contextlib.suppress(Exception):
        cache.set(cache_key, True, timeout=FETCH_FAILURE_CACHE_TIMEOUT_SECONDS)


def has_pending_result(public_item: Any) -> bool:
    """Return True if public_item has no awarded price yet and temResultado is True."""
    from ingestion.models import PublicItem

    if getattr(public_item, "awarded_unit_price", None) is not None:
        return False

    if isinstance(public_item, PublicItem) and public_item._state.adding:
        return False

    raw_records = getattr(public_item, "raw_records", None)
    if raw_records is None:
        return False

    for r in raw_records.all():
        endpoint = getattr(r, "endpoint", "")
        if "itens" in endpoint and not endpoint.endswith("resultados"):
            payload = getattr(r, "payload", None)
            if isinstance(payload, list):
                for it in payload:
                    if (
                        isinstance(it, dict)
                        and it.get("numeroItem") == getattr(public_item, "item_number", None)
                        and it.get("temResultado") is True
                    ):
                        return True
    return False


def answered_without_price(public_item: Any, now: datetime) -> bool:
    """True if PNCP answered this price within NO_VALID_PRICE_ANSWER_MAX_AGE with no valid value.

    Reads raw_records through the prefetch cache when it is there (no query per price); without
    it, it reads them once, as has_pending_result does. An awarded price always wins.
    """
    if getattr(public_item, "awarded_unit_price", None) is not None:
        return False
    state = getattr(public_item, "_state", None)
    if state is not None and state.adding:
        # Not saved yet: it has no stored answer, and reading its records would query the database.
        return False

    from ingestion.results import select_valid_result

    cutoff = now - NO_VALID_PRICE_ANSWER_MAX_AGE
    raw_records = getattr(public_item, "raw_records", None)
    if raw_records is None:
        return False
    for record in raw_records.all():
        endpoint = str(getattr(record, "endpoint", "") or "")
        fetched_at = getattr(record, "fetched_at", None)
        payload = getattr(record, "payload", None)
        if not endpoint.endswith("/resultados") or fetched_at is None or fetched_at < cutoff:
            continue
        # An empty answer says nothing about the price, so it is asked again next time.
        if payload and select_valid_result(payload) is None:
            return True
    return False


def pncp_httpx_transport(
    url: str,
    params: dict[str, Any] | None = None,
    *,
    timeout: float = ON_DEMAND_FETCH_TIMEOUT_SECONDS,
) -> tuple[int, Any]:
    """HTTP transport using the shared pooled httpx.Client for PncpClient."""
    from ingestion.client import PncpResponseError

    client = get_pncp_http_client()
    headers = {"Accept": "application/json"}

    for attempt in range(2):
        try:
            response = client.get(url, params=params, headers=headers, timeout=timeout)
        except httpx.RemoteProtocolError, httpx.ReadError:
            if attempt == 1:
                raise
            # Reused keep-alive socket closed by upstream; retry once without touching timeouts.
            continue

        status = response.status_code
        if status == 204:
            return 204, None
        if status != 200:
            # Never decode or pass response bodies into errors or logs on non-200 paths.
            return status, None
        try:
            return status, response.json()
        except Exception as exc:
            raise PncpResponseError(
                f"Failed to decode PNCP response as JSON (status {status})",
                status=status,
            ) from exc

    raise httpx.ReadError("PNCP request failed without a response")  # pragma: no cover


def fetch_item_results_network(
    public_item: Any,
    timeout: float = ON_DEMAND_FETCH_TIMEOUT_SECONDS,
    fetch_fn: Any = None,
) -> Any:
    """Execute only the network lookup for PNCP item results without touching the DB."""
    if fetch_fn is not None:
        return fetch_fn(
            cnpj=public_item.cnpj,
            ano=public_item.year,
            sequencial=public_item.purchase_sequence,
            numero_item=public_item.item_number,
        )

    from ingestion import client as pncp_client_module

    transport = (
        pncp_httpx_transport
        if timeout == ON_DEMAND_FETCH_TIMEOUT_SECONDS
        else lambda url, params=None: pncp_httpx_transport(url, params, timeout=timeout)
    )
    return pncp_client_module.PncpClient(
        base_url=pncp_client_module.DEFAULT_PNCP_BASE_URL,
        transport=transport,
    ).fetch_item_results(
        cnpj=str(public_item.cnpj),
        ano=int(public_item.year),
        sequencial=int(public_item.purchase_sequence),
        numero_item=int(public_item.item_number),
        save=False,
    )


def apply_fetched_item_result_record(public_item: Any, record: Any) -> None:
    """Persist fetched RawRecord and awarded price on the main thread."""
    from django.db import transaction

    from ingestion.models import PublicItem, RawRecord
    from ingestion.results import select_valid_result
    from pricing.models import PriceSurvey

    new_price: Decimal | None = None
    if record and isinstance(getattr(record, "payload", None), list) and record.payload:
        valid_res = select_valid_result(record.payload)
        if valid_res and isinstance(valid_res, dict):
            val = valid_res.get("valorUnitarioHomologado")
            if val is not None:
                new_price = Decimal(str(val))

    def _cache_prefetched_record() -> None:
        if not isinstance(record, RawRecord):
            return
        cache = getattr(public_item, "_prefetched_objects_cache", None)
        if not isinstance(cache, dict) or "raw_records" not in cache:
            return
        cached = cache["raw_records"]
        result_list = cached if isinstance(cached, list) else getattr(cached, "_result_cache", None)
        if isinstance(result_list, list) and record not in result_list:
            result_list.append(record)

    if new_price is not None and isinstance(public_item, PublicItem) and public_item.pk is not None:
        PriceSurvey.record_candidate_awarded_price(
            public_item,
            awarded_unit_price=new_price,
            raw_record=record if isinstance(record, RawRecord) else None,
        )
        _cache_prefetched_record()
        return

    if isinstance(record, RawRecord) and record.pk is None:
        with transaction.atomic():
            record.save()

    if new_price is None and isinstance(record, RawRecord) and isinstance(public_item, PublicItem):
        # PNCP answered without a valid value: the answer is linked, so that answered_without_price
        # knows it. No awarded price is written, and the price keeps its estimate as before.
        if public_item.pk is not None:
            public_item.raw_records.add(record)
            _cache_prefetched_record()
        return

    if new_price is not None:
        public_item.awarded_unit_price = new_price
        if hasattr(public_item, "save"):
            public_item.save(update_fields=["awarded_unit_price"])
        if hasattr(public_item.raw_records, "add"):
            public_item.raw_records.add(record)
        _cache_prefetched_record()


def fetch_awarded_price_on_demand(
    public_item: Any,
    timeout: float = ON_DEMAND_FETCH_TIMEOUT_SECONDS,
    fetch_fn: Any = None,
) -> None:
    """Fetch awarded price on demand when a displayed item has a result in PNCP.

    Uses the shared httpx.Client pool with short timeout. If the fetch fails,
    records the failure briefly in cache and leaves the candidate as estimado.
    """
    if not has_pending_result(public_item):
        return
    if is_fetch_failure_cached(public_item):
        return

    try:
        record = fetch_item_results_network(public_item, timeout=timeout, fetch_fn=fetch_fn)
    except httpx.PoolTimeout:
        # Local connection-pool contention is not a PNCP outage; retry on next open.
        return
    except Exception:
        record_fetch_failure(public_item)
        return

    try:
        apply_fetched_item_result_record(public_item, record)
    except Exception:
        # Persistence failures leave the candidate as estimado so the page still renders.
        return
