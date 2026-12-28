from __future__ import annotations

import datetime
from collections.abc import Iterable, Mapping, Sequence
from decimal import Decimal
from enum import StrEnum
from typing import Any

from django.utils import timezone

from ingestion.results import select_valid_result

from .formatting import ORGANIZATION_TIMEZONE, format_grouped_price

_MIN_UTC = datetime.datetime.min.replace(tzinfo=datetime.UTC)


class PriceAgeAnchor(StrEnum):
    CLOSING_OR_TODAY = "closing_or_today"
    STARTED_AT = "started_at"


# Single decision point for which survey date anchors the one-year contract age check.
DEFAULT_PRICE_AGE_ANCHOR = PriceAgeAnchor.CLOSING_OR_TODAY


def resolve_price_age_reference_date(
    price_survey: Any = None,
    *,
    anchor: PriceAgeAnchor | None = None,
    now: datetime.datetime | None = None,
) -> datetime.date:
    """Resolve the reference date for price age in ORGANIZATION_TIMEZONE."""
    effective_anchor = DEFAULT_PRICE_AGE_ANCHOR if anchor is None else anchor
    current = timezone.now() if now is None else now
    if current.tzinfo is None or current.utcoffset() is None:
        current = timezone.make_aware(current, timezone.get_current_timezone())

    if effective_anchor == PriceAgeAnchor.CLOSING_OR_TODAY:
        closed_at = getattr(price_survey, "closed_at", None) if price_survey is not None else None
        if closed_at is not None:
            return closed_at.astimezone(ORGANIZATION_TIMEZONE).date()
        return current.astimezone(ORGANIZATION_TIMEZONE).date()

    if effective_anchor == PriceAgeAnchor.STARTED_AT:
        started_at = getattr(price_survey, "started_at", None) if price_survey is not None else None
        if started_at is not None:
            return started_at.astimezone(ORGANIZATION_TIMEZONE).date()
        return current.astimezone(ORGANIZATION_TIMEZONE).date()

    raise ValueError(f"Unsupported price age anchor: {effective_anchor!r}")


def one_year_cutoff_date(reference_date: datetime.date) -> datetime.date:
    """Return same day and month of the prior year (Feb 29 maps to Mar 1)."""
    try:
        return reference_date.replace(year=reference_date.year - 1)
    except ValueError:
        return reference_date - datetime.timedelta(days=365)


def is_older_than_one_year(
    result_date: datetime.date | None,
    reference_date: datetime.date,
) -> bool:
    """Return True iff result_date is strictly before one year prior to reference_date."""
    if result_date is None:
        return False
    return result_date < one_year_cutoff_date(reference_date)


def _matching_result_record(
    endpoint: str,
    *,
    cnpj: str,
    year: int,
    purchase_sequence: int,
    item_number: int,
) -> bool:
    from .provenance import RESULTS_ENDPOINT_RE

    match = RESULTS_ENDPOINT_RE.match(endpoint)
    if not match:
        return False
    return (
        match.group("cnpj") == str(cnpj)
        and int(match.group("ano")) == int(year)
        and int(match.group("seq")) == int(purchase_sequence)
        and int(match.group("item")) == int(item_number)
    )


def extract_result_date_from_raw_records(
    *,
    cnpj: str,
    year: int,
    purchase_sequence: int,
    item_number: int,
    raw_records: Iterable[Any],
) -> datetime.date | None:
    """Extract valid dataResultado from already-stored /resultados RawRecords."""
    from .provenance import parse_result_date

    matching: list[tuple[datetime.datetime, int, Any]] = []
    for rec in raw_records:
        endpoint = str(getattr(rec, "endpoint", "") or "")
        if not _matching_result_record(
            endpoint,
            cnpj=cnpj,
            year=year,
            purchase_sequence=purchase_sequence,
            item_number=item_number,
        ):
            continue
        fetched_at = getattr(rec, "fetched_at", None) or _MIN_UTC
        rec_id = int(getattr(rec, "pk", None) or 0)
        matching.append((fetched_at, rec_id, getattr(rec, "payload", None)))

    matching.sort(key=lambda row: (row[0], row[1]), reverse=True)
    for _fetched_at, _rec_id, payload in matching:
        valid_res = select_valid_result(payload)
        if isinstance(valid_res, dict):
            return parse_result_date(valid_res.get("dataResultado"))
    return None


def extract_result_date_from_public_item(public_item: Any) -> datetime.date | None:
    """Extract valid dataResultado from prefetched raw_records on public_item without querying."""
    cache = getattr(public_item, "_prefetched_objects_cache", None)
    if not isinstance(cache, dict) or "raw_records" not in cache:
        return None
    raw_records = list(cache["raw_records"])
    if not raw_records:
        return None
    return extract_result_date_from_raw_records(
        cnpj=str(public_item.cnpj),
        year=int(public_item.year),
        purchase_sequence=int(public_item.purchase_sequence),
        item_number=int(public_item.item_number),
        raw_records=raw_records,
    )


def load_candidate_result_dates(candidate_ids: Sequence[int]) -> dict[int, datetime.date]:
    """Batch-load valid result dates for candidate PublicItem IDs in one query."""
    from types import SimpleNamespace

    from ingestion.models import PublicItem

    unique_ids = sorted({int(cid) for cid in candidate_ids})
    if not unique_ids:
        return {}

    rows = PublicItem.raw_records.through.objects.filter(
        publicitem_id__in=unique_ids,
        rawrecord__endpoint__endswith="/resultados",
    ).values_list(
        "publicitem_id",
        "publicitem__cnpj",
        "publicitem__year",
        "publicitem__purchase_sequence",
        "publicitem__item_number",
        "rawrecord_id",
        "rawrecord__endpoint",
        "rawrecord__fetched_at",
        "rawrecord__payload",
    )

    by_item: dict[int, tuple[tuple[str, int, int, int], list[Any]]] = {}
    for (
        publicitem_id,
        cnpj,
        year,
        purchase_sequence,
        item_number,
        rawrecord_id,
        endpoint,
        fetched_at,
        payload,
    ) in rows:
        pid = int(publicitem_id)
        entry = by_item.get(pid)
        if entry is None:
            entry = ((str(cnpj), int(year), int(purchase_sequence), int(item_number)), [])
            by_item[pid] = entry
        entry[1].append(
            SimpleNamespace(
                pk=rawrecord_id,
                endpoint=endpoint,
                fetched_at=fetched_at,
                payload=payload,
            )
        )

    result_dates: dict[int, datetime.date] = {}
    for pid, ((cnpj, year, purchase_sequence, item_number), recs) in by_item.items():
        parsed = extract_result_date_from_raw_records(
            cnpj=cnpj,
            year=year,
            purchase_sequence=purchase_sequence,
            item_number=item_number,
            raw_records=recs,
        )
        if parsed is not None:
            result_dates[pid] = parsed
    return result_dates


def format_item_old_contract_warning(
    item_number: int,
    entries: Sequence[tuple[str, Decimal]],
) -> str:
    """Format the per-item procurement-detail warning for contracts older than one year."""
    count = len(entries)
    if count <= 0:
        raise ValueError("entries must be non-empty")
    details = "; ".join(f"{agency} (R$ {format_grouped_price(price)})" for agency, price in entries)
    if count == 1:
        return (
            f"Item {item_number}: 1 preço de contratação concluída há mais de um ano — {details}. "
            "Confira se o contrato ainda está em execução."
        )
    return (
        f"Item {item_number}: {count} preços de contratações concluídas há mais de um ano — "
        f"{details}. Confira se os contratos ainda estão em execução."
    )


def summarize_old_contract_warnings(
    estimation_summary: Any,
    *,
    price_survey: Any = None,
    anchor: PriceAgeAnchor | None = None,
    result_dates_by_candidate: Mapping[int, datetime.date | None] | None = None,
) -> tuple[str, ...]:
    """Return one warning line per item with >= 1 counted price from a >1-year contract."""
    items = getattr(estimation_summary, "items", ()) or ()
    item_summaries = getattr(estimation_summary, "item_summaries", {}) or {}
    if not items:
        return ()

    counted_ids: list[int] = []
    for item in items:
        summary = item_summaries.get(item.id)
        memo = getattr(summary, "calculation_memo", None) if summary is not None else None
        if memo is not None:
            counted_ids.extend(memo.counted_candidate_ids)

    if not counted_ids:
        return ()

    resolved_dates = (
        result_dates_by_candidate
        if result_dates_by_candidate is not None
        else load_candidate_result_dates(counted_ids)
    )
    reference_date = resolve_price_age_reference_date(price_survey, anchor=anchor)

    warnings: list[str] = []
    for item_number, item in enumerate(items, start=1):
        summary = item_summaries.get(item.id)
        memo = getattr(summary, "calculation_memo", None) if summary is not None else None
        if memo is None:
            continue
        old_entries = [
            (entry.agency, entry.price)
            for entry in memo.remaining_entries
            if is_older_than_one_year(resolved_dates.get(entry.candidate_id), reference_date)
        ]
        if old_entries:
            warnings.append(format_item_old_contract_warning(item_number, old_entries))
    return tuple(warnings)
