"""Emissão do mapa de cotação: congela a pesquisa numa versão nova, sem tocar nas anteriores."""

from __future__ import annotations

import datetime
import hashlib
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from django.db import transaction
from django.utils import timezone

from ingestion.models import PublicItem
from pricing.canonical_form import (
    CANONICAL_FORM_NAME,
    CANONICAL_FORM_VERSION,
    CanonicalDocument,
    build_canonical_document,
    compute_calculation_fingerprint,
)
from pricing.models import IssuedQuotationMap, ItemEstimation, PriceSurvey, ScreeningDecision
from pricing.provenance import ProvenanceRequest, resolve_prices_provenance
from pricing.views import (
    ProcurementEstimationSummary,
    can_close_price_survey,
    summarize_procurement_estimation,
)
from procurement.models import Procurement

NOT_STARTED = "Pesquisa ainda não iniciada."
NOT_CLOSED = "Só emite pesquisa encerrada."
NO_ITEMS = "Nenhum item cadastrado."
NOT_READY = "Pesquisa fora da regra de encerramento."
NO_RESPONSIBLE = "Informe o responsável pela pesquisa."
MISSING_PROVENANCE = "Há preço sem procedência: o mapa inteiro não foi emitido."
PDF_UNAVAILABLE = (
    "A biblioteca WeasyPrint não carregou; o PDF não pôde ser gerado e nada foi emitido."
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


def _issue_blockers(
    price_survey: PriceSurvey | None, summary: ProcurementEstimationSummary
) -> list[str]:
    """Reasons the survey cannot be issued now; empty when it can. Same rule as closing."""
    if price_survey is None or price_survey.started_at is None:
        return [NOT_STARTED]
    blockers: list[str] = []
    if price_survey.closed_at is None:
        blockers.append(NOT_CLOSED)
    if not summary.item_summaries:
        blockers.append(NO_ITEMS)
    blockers.extend(summary.survey_pending_labels)
    for number, item in enumerate(summary.items, start=1):
        name = item.short_description or item.description
        blockers.extend(
            f"Item {number} ({name}): {label}"
            for label in summary.item_summaries[item.id].pending_labels
        )
    if not blockers and not can_close_price_survey(price_survey, summary):
        blockers.append(NOT_READY)
    return blockers


def _as_sentence(text: str) -> str:
    return text if text.endswith(".") else f"{text}."


def quotation_map_change_notice(
    *,
    procurement: Procurement,
    price_survey: PriceSurvey | None,
    summary: ProcurementEstimationSummary,
    latest: IssuedQuotationMap | None,
) -> str | None:
    """Tell whether the survey changed since the latest issued version.

    Checks the issuance condition first: without it the calculation fingerprint
    cannot be computed, so the page says that instead.
    """
    if latest is None:
        return None
    blockers = _issue_blockers(price_survey, summary)
    if blockers:
        return "A pesquisa deixou de ter condição de emitir: " + " ".join(
            _as_sentence(blocker) for blocker in blockers
        )
    fingerprint = compute_calculation_fingerprint(
        procurement=procurement,
        price_survey=price_survey,
        items=summary.items,
        item_summaries=summary.item_summaries,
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
        # Lock order follows RF28: survey, item estimations, screening decisions, public items.
        # Writers of the decisions and estimations take the survey row first, so the reread
        # below sees exactly what the locks hold.
        price_survey = (
            PriceSurvey.objects.select_for_update().filter(procurement=procurement).first()
        )
        item_ids = [item.id for item in procurement.items]
        public_items: dict[int, PublicItem] = {}
        if item_ids:
            list(
                ItemEstimation.objects.select_for_update()
                .filter(item_id__in=item_ids)
                .order_by("pk")
            )
            candidate_ids = sorted(
                {
                    decision.candidate_id
                    for decision in ScreeningDecision.objects.select_for_update()
                    .filter(item_id__in=item_ids, decision=ScreeningDecision.Decision.ACCEPT)
                    .order_by("pk")
                }
            )
            if candidate_ids:
                public_items = {
                    pi.pk: pi
                    for pi in PublicItem.objects.select_for_update()
                    .filter(pk__in=candidate_ids)
                    .order_by("pk")
                }

        # Read the clock under the locks: a close committed before them is then never later.
        issued_at = now or timezone.now()
        summary = summarize_procurement_estimation(procurement, price_survey=price_survey)
        blockers = _issue_blockers(price_survey, summary)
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
        )
        try:
            pdf_bytes = render_pdf(document)
        except PdfRendererUnavailable as exc:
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
