"""Quotation map issuance: freezes the survey into a new version, leaving old versions untouched."""

from __future__ import annotations

import datetime
import hashlib
import logging
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from django.db import transaction
from django.utils import timezone

from pricing.canonical_form import (
    CANONICAL_FORM_NAME,
    CANONICAL_FORM_VERSION,
    CanonicalDocument,
    build_canonical_document,
    compute_calculation_fingerprint,
)
from pricing.map_options import DEFAULT_OPTIONS, MapOption
from pricing.models import IssuedQuotationMap, PriceSurvey
from pricing.provenance import ProvenanceRequest, resolve_prices_provenance
from pricing.views import (
    ProcurementEstimationSummary,
    can_close_price_survey,
    load_estimation_rows,
    summarize_loaded_procurement_estimation,
)
from procurement.models import Procurement

logger = logging.getLogger(__name__)

NOT_STARTED = "Pesquisa ainda não iniciada."
NOT_CLOSED = "Pesquisa ainda não encerrada."
NO_ITEMS = "Nenhum item cadastrado."
NOT_READY = "Pesquisa fora da regra de encerramento."
LOST_CONDITION = "A pesquisa mudou depois da última versão e deixou de ter condição de emitir."
NO_RESPONSIBLE = "Informe o responsável pela pesquisa."
MISSING_PROVENANCE = "Há preço sem procedência: o mapa inteiro não foi emitido."
PDF_UNAVAILABLE = (
    "Não foi possível gerar o PDF do mapa. Nada foi emitido. Avise o responsável pelo sistema."
)


@dataclass(frozen=True)
class PriceGap:
    """One price of the calculation whose PNCP provenance could not be resolved."""

    item_number: int
    candidate_id: int
    price: Decimal
    agency_name: str
    reason_code: str
    missing_summary: str
    action_hint: str


class PdfRendererUnavailable(RuntimeError):
    """The PDF library cannot be loaded here; raised by the renderer, refused by issuance."""


class QuotationMapIssuanceRefused(Exception):
    """Issuance refused: nothing was written. `reasons` are Portuguese sentences for the page."""

    def __init__(self, reasons: Sequence[str], gaps: Sequence[PriceGap] = ()) -> None:
        self.reasons = tuple(reasons)
        self.gaps = tuple(gaps)
        super().__init__(" ".join(self.reasons))


@dataclass(frozen=True)
class IssueBlocker:
    """One reason the map cannot be issued; `item` is set when the reason belongs to one item."""

    label: str
    item_number: int | None = None
    item: Any = None

    @property
    def item_name(self) -> str:
        return self.item.short_description or self.item.description

    def __str__(self) -> str:
        if self.item is None:
            return self.label
        return f"Item {self.item_number} ({self.item_name}): {self.label}"


def find_issue_blockers(
    price_survey: PriceSurvey | None, summary: ProcurementEstimationSummary
) -> list[IssueBlocker]:
    """Reasons the survey cannot be issued now; empty when it can. Same rule as closing."""
    if price_survey is None or price_survey.started_at is None:
        return [IssueBlocker(NOT_STARTED)]
    blockers: list[IssueBlocker] = []
    if not summary.item_summaries:
        blockers.append(IssueBlocker(NO_ITEMS))
    blockers.extend(IssueBlocker(label) for label in summary.survey_pending_labels)
    for number, item in enumerate(summary.items, start=1):
        blockers.extend(
            IssueBlocker(label, number, item)
            for label in summary.item_summaries[item.id].pending_labels
        )
    # Closing is the last step: it only becomes possible once the reasons above are solved.
    if price_survey.closed_at is None:
        blockers.append(IssueBlocker(NOT_CLOSED))
    if not blockers and not can_close_price_survey(price_survey, summary):
        blockers.append(IssueBlocker(NOT_READY))
    return blockers


def issue_blockers(
    price_survey: PriceSurvey | None, summary: ProcurementEstimationSummary
) -> list[str]:
    """The same reasons as Portuguese text, for the refusal."""
    return [str(blocker) for blocker in find_issue_blockers(price_survey, summary)]


def quotation_map_change_notice(
    *,
    procurement: Procurement,
    price_survey: PriceSurvey | None,
    summary: ProcurementEstimationSummary,
    latest: IssuedQuotationMap | None,
) -> str | None:
    """Tell whether the survey changed since the latest issued version.

    Checks the issuance condition first: without it the calculation fingerprint
    cannot be computed, so the page says that instead and lists what is missing.
    """
    if latest is None:
        return None
    if find_issue_blockers(price_survey, summary):
        return LOST_CONDITION
    fingerprint = compute_calculation_fingerprint(
        procurement=procurement,
        price_survey=price_survey,
        items=summary.items,
        item_summaries=summary.item_summaries,
        form_version=latest.canonical_form_version,
    )
    if fingerprint == latest.calculation_fingerprint:
        return None
    return f"A pesquisa mudou depois da versão {latest.version}. Emita uma nova versão."


def issue_quotation_map(
    procurement_id: int,
    *,
    user: Any,
    research_responsible: str,
    render_pdf: Callable[[CanonicalDocument], bytes],
    now: datetime.datetime | None = None,
    salt: str | None = None,
    options: Iterable[MapOption] = DEFAULT_OPTIONS,
) -> IssuedQuotationMap:
    """Issue the next version of the quotation map, or refuse and write nothing."""
    responsible = research_responsible.strip()
    max_length = IssuedQuotationMap._meta.get_field("research_responsible").max_length
    if not responsible:
        raise QuotationMapIssuanceRefused([NO_RESPONSIBLE])
    if len(responsible) > max_length:
        raise QuotationMapIssuanceRefused(
            [f"O responsável pela pesquisa tem no máximo {max_length} caracteres."]
        )

    procurement = Procurement.objects.get(pk=procurement_id)

    with transaction.atomic():
        # RF28 lock order: survey, requested items, item estimations, screening decisions,
        # public items. Writers take the survey row first, so the rows loaded under these locks
        # are the rows the version records.
        price_survey = (
            PriceSurvey.objects.select_for_update().filter(procurement=procurement).first()
        )
        if price_survey is None:
            # Without a survey row there is nothing to hold the lock order; refuse before the items.
            raise QuotationMapIssuanceRefused([NOT_STARTED])
        rows = load_estimation_rows(procurement, lock=True)
        public_items = rows.public_items
        # Read the clock under the locks: a close committed before them is then never later.
        issued_at = now or timezone.now()
        summary = summarize_loaded_procurement_estimation(
            rows.items,
            price_survey=price_survey,
            item_estimations=rows.item_estimations,
            accepted_ids_by_item=rows.accepted_ids_by_item,
            manual_disregards_by_item=rows.manual_disregards_by_item,
            public_items=rows.public_items,
            unit_confirmations_by_item=rows.unit_confirmations_by_item,
        )
        blockers = issue_blockers(price_survey, summary)
        if blockers:
            raise QuotationMapIssuanceRefused(blockers)

        requests: dict[tuple[int, Decimal], ProvenanceRequest] = {}
        for item in summary.items:
            for entry in summary.item_summaries[item.id].calculation_memo.entries:
                key = (entry.candidate_id, entry.price)
                public_item = public_items.get(entry.candidate_id)
                requests.setdefault(
                    key,
                    ProvenanceRequest(
                        candidate_id=entry.candidate_id,
                        price=entry.price,
                        public_item=public_item,
                        agency_name=public_item.agency_name if public_item else "",
                    ),
                )
        resolutions = resolve_prices_provenance(list(requests.values()))

        provenance_by_key = {}
        gaps: list[PriceGap] = []
        for number, item in enumerate(summary.items, start=1):
            for entry in summary.item_summaries[item.id].calculation_memo.entries:
                key = (entry.candidate_id, entry.price)
                resolution = resolutions[key]
                if resolution.ok:
                    provenance_by_key[key] = resolution.provenance
                    continue
                public_item = public_items.get(entry.candidate_id)
                gaps.append(
                    PriceGap(
                        item_number=number,
                        candidate_id=entry.candidate_id,
                        price=entry.price,
                        agency_name=public_item.agency_name if public_item else "",
                        reason_code=resolution.failure.reason_code,
                        missing_summary=resolution.failure.missing_summary,
                        action_hint=resolution.failure.action_hint,
                    )
                )
        if gaps:
            raise QuotationMapIssuanceRefused([MISSING_PROVENANCE], gaps)

        last_version = (
            IssuedQuotationMap.objects.filter(procurement=procurement)
            .order_by("-version")
            .values_list("version", flat=True)
            .first()
        )
        version = (last_version or 0) + 1
        document = build_canonical_document(
            procurement=procurement,
            price_survey=price_survey,
            items=summary.items,
            item_summaries=summary.item_summaries,
            provenance_by_key=provenance_by_key,
            version=version,
            issued_at=issued_at,
            research_responsible=responsible,
            salt=salt,
            options=options,
        )
        try:
            pdf_bytes = render_pdf(document)
        except PdfRendererUnavailable as exc:
            # The cause names only the library or the font file: never the research data.
            logger.warning("Quotation map not issued, PDF unavailable: %s", exc)
            raise QuotationMapIssuanceRefused([PDF_UNAVAILABLE]) from exc

        return IssuedQuotationMap.objects.create(
            procurement=procurement,
            version=version,
            issued_at=issued_at,
            issued_by=user,
            research_responsible=responsible,
            canonical_form_name=CANONICAL_FORM_NAME,
            canonical_form_version=CANONICAL_FORM_VERSION,
            canonical_text=document.canonical_text,
            canonical_sha256=document.canonical_sha256,
            calculation_fingerprint=document.calculation_fingerprint,
            pdf_bytes=pdf_bytes,
            pdf_sha256=hashlib.sha256(pdf_bytes).hexdigest(),
        )
