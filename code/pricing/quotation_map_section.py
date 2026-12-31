"""Section "Mapa de cotação" of the procurement page: condition, versions, and change notice."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from django.conf import settings
from django.urls import reverse

from pricing.court_spreadsheet import units_outside_the_court_list
from pricing.estimation import PENDING_REQUIREMENT_LABELS, PendingRequirement
from pricing.formatting import format_survey_instant
from pricing.issuance import IssueBlocker, find_issue_blockers, quotation_map_change_notice
from pricing.map_options import DEFAULT_OPTIONS, OPTION_TEXTS, last_options_of
from pricing.models import IssuedQuotationMap, PriceSurvey, SignedQuotationMap
from pricing.quotation_map_stamp import timestamp_state
from pricing.views import ProcurementEstimationSummary, can_close_price_survey

DIGEST_PREFIX_LENGTH = 16
METHOD_NOT_CHOSEN = PENDING_REQUIREMENT_LABELS[PendingRequirement.METHOD_NOT_CHOSEN]


@dataclass(frozen=True)
class QuotationMapVersion:
    version: int
    issued_at: str
    digest_prefix: str
    pdf_url: str
    data_url: str
    court_url: str
    stamp_label: str
    stamp_url: str | None
    signed_at: str = ""
    signed_url: str = ""
    sign_url: str = ""


@dataclass(frozen=True)
class MissingRequirement:
    """One line of what the map still needs, with the items it applies to, as (name, url)."""

    label: str
    items: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class MapOptionBox:
    slug: str
    label: str
    checked: bool


@dataclass(frozen=True)
class QuotationMapSection:
    can_issue: bool
    missing: tuple[MissingRequirement, ...]
    default_responsible: str
    change_notice: str | None
    versions: tuple[QuotationMapVersion, ...]
    court_unit_notice: str = ""
    options: tuple[MapOptionBox, ...] = ()
    signing_enabled: bool = False


def _stamp(record: IssuedQuotationMap) -> tuple[str, str | None]:
    """Label of the stamp state, and the download link when a proof exists."""
    state = timestamp_state(getattr(record, "timestamp", None))
    if not state.has_proof:
        return state.label, None
    url = reverse(
        "pricing:quotation_map_download",
        args=[record.procurement_id, record.version, "carimbo"],
    )
    return state.label, url


def _version_row(
    record: IssuedQuotationMap,
    signed: SignedQuotationMap | None,
    *,
    is_latest: bool,
    signing_enabled: bool,
) -> QuotationMapVersion:
    procurement_id = record.procurement_id
    stamp_label, stamp_url = _stamp(record)
    return QuotationMapVersion(
        version=record.version,
        issued_at=format_survey_instant(record.issued_at),
        digest_prefix=record.canonical_sha256[:DIGEST_PREFIX_LENGTH],
        pdf_url=reverse(
            "pricing:quotation_map_download", args=[procurement_id, record.version, "pdf"]
        ),
        data_url=reverse(
            "pricing:quotation_map_download", args=[procurement_id, record.version, "dados"]
        ),
        court_url=reverse(
            "pricing:quotation_map_download", args=[procurement_id, record.version, "tribunal"]
        ),
        stamp_label=stamp_label,
        stamp_url=stamp_url,
        signed_at=format_survey_instant(signed.received_at) if signed else "",
        signed_url=reverse(
            "pricing:quotation_map_download", args=[procurement_id, record.version, "assinado"]
        )
        if signed
        else "",
        # An older version stays as it is: what goes to the process is the latest one.
        sign_url=reverse("pricing:signed_quotation_map", args=[procurement_id, record.version])
        if is_latest and signing_enabled
        else "",
    )


def _court_unit_notice(latest: IssuedQuotationMap | None) -> str:
    """Units of the latest version that the court of accounts does not have, with their items."""
    if latest is None:
        return ""
    outside = units_outside_the_court_list(json.loads(latest.canonical_text))
    parts = [
        f"{unit} ({'item' if len(numbers) == 1 else 'itens'} {', '.join(map(str, numbers))})"
        for unit, numbers in outside
    ]
    if not parts:
        return ""
    return f"Fora da lista de unidades do tribunal: {'; '.join(parts)}. Ajuste na planilha."


def _missing_requirements(
    blockers: list[IssueBlocker], *, survey_has_method: bool
) -> tuple[MissingRequirement, ...]:
    """Group the blockers by reason, in their own order: an item reason appears once.

    Without a survey method every item lacks one, and it is picked on this same page: the reason
    then stands alone, with no links that would lead away from it.
    """
    items_by_label: dict[str, list[tuple[str, str]]] = {}
    for blocker in blockers:
        items = items_by_label.setdefault(blocker.label.rstrip("."), [])
        if blocker.item is not None and (survey_has_method or blocker.label != METHOD_NOT_CHOSEN):
            url = reverse("pricing:screening", args=[blocker.item.id])
            items.append((blocker.item_name, url))
    return tuple(MissingRequirement(label, tuple(items)) for label, items in items_by_label.items())


def build_quotation_map_section(
    procurement,
    *,
    price_survey: PriceSurvey | None,
    summary: ProcurementEstimationSummary,
    user: Any = None,
) -> QuotationMapSection:
    """Build the section from the same summary the procurement page already computed."""
    records = list(
        IssuedQuotationMap.objects.filter(procurement=procurement)
        .select_related("timestamp")
        .defer("canonical_text", "pdf_bytes")
        .order_by("-version")
    )
    latest = records[0] if records else None
    signing_enabled = settings.QUOTATION_MAP_SIGNING_ENABLED
    # In the order they came, so the last signed file of each version is the one that stays.
    # Off, no signed copy is shown, though the copies stay in the database.
    signed = (
        {
            copy.issued_map_id: copy
            for copy in SignedQuotationMap.objects.filter(issued_map__in=records)
            .defer("pdf_bytes")
            .order_by("id")
        }
        if records and signing_enabled
        else {}
    )
    blockers = find_issue_blockers(price_survey, summary)
    can_issue = not blockers and can_close_price_survey(price_survey, summary)
    marked = last_options_of(user) if can_issue and user is not None else DEFAULT_OPTIONS
    return QuotationMapSection(
        can_issue=can_issue,
        missing=_missing_requirements(
            blockers,
            survey_has_method=bool(price_survey is not None and price_survey.estimation_method),
        ),
        default_responsible=latest.research_responsible if latest else "",
        change_notice=quotation_map_change_notice(
            procurement=procurement,
            price_survey=price_survey,
            summary=summary,
            latest=latest,
        ),
        versions=tuple(
            _version_row(
                record,
                signed.get(record.pk),
                is_latest=record is latest,
                signing_enabled=signing_enabled,
            )
            for record in records
        ),
        court_unit_notice=_court_unit_notice(latest),
        options=tuple(
            MapOptionBox(option.value, text.label, option in marked)
            for option, text in OPTION_TEXTS.items()
        ),
        signing_enabled=signing_enabled,
    )
