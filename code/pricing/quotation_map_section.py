"""Section "Mapa de cotação" of the procurement page: condition, versions, and change notice."""

from __future__ import annotations

from dataclasses import dataclass

from django.urls import reverse

from pricing.formatting import format_survey_instant
from pricing.issuance import blockers_sentence, issue_blockers, quotation_map_change_notice
from pricing.models import IssuedQuotationMap, PriceSurvey
from pricing.quotation_map_stamp import timestamp_state
from pricing.views import ProcurementEstimationSummary, can_close_price_survey

DIGEST_PREFIX_LENGTH = 16


@dataclass(frozen=True)
class QuotationMapVersion:
    version: int
    issued_at: str
    digest_prefix: str
    pdf_url: str
    data_url: str
    stamp_label: str
    stamp_url: str | None


@dataclass(frozen=True)
class QuotationMapSection:
    can_issue: bool
    blocked_reason: str
    default_responsible: str
    change_notice: str | None
    versions: tuple[QuotationMapVersion, ...]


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


def _version_row(record: IssuedQuotationMap) -> QuotationMapVersion:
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
        stamp_label=stamp_label,
        stamp_url=stamp_url,
    )


def build_quotation_map_section(
    procurement,
    *,
    price_survey: PriceSurvey | None,
    summary: ProcurementEstimationSummary,
) -> QuotationMapSection:
    """Build the section from the same summary the procurement page already computed."""
    records = list(
        IssuedQuotationMap.objects.filter(procurement=procurement)
        .select_related("timestamp")
        .defer("canonical_text", "pdf_bytes")
        .order_by("-version")
    )
    latest = records[0] if records else None
    blockers = issue_blockers(price_survey, summary)
    can_issue = not blockers and can_close_price_survey(price_survey, summary)
    return QuotationMapSection(
        can_issue=can_issue,
        blocked_reason=(
            "" if can_issue else f"Sem condição de emitir: {blockers_sentence(blockers)}"
        ),
        default_responsible=latest.research_responsible if latest else "",
        change_notice=quotation_map_change_notice(
            procurement=procurement,
            price_survey=price_survey,
            summary=summary,
            latest=latest,
        ),
        versions=tuple(_version_row(record) for record in records),
    )
