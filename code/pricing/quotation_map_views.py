"""Issuance and downloads of the quotation map. Login only (global middleware); POST only to issue.

None of these views logs the description, the price, or the responsible person: the error response
gives the reason to the user, and the log is left out.
"""

import json
import logging

from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views.decorators.http import require_GET, require_POST

from pricing import issuance, quotation_map_stamp
from pricing.canonical_form import CANONICAL_KEYS
from pricing.court_spreadsheet import render_court_spreadsheet
from pricing.formatting import format_grouped_price
from pricing.issuance import QuotationMapIssuanceRefused
from pricing.models import IssuedQuotationMap
from pricing.quotation_map_pdf import (
    data_file_name,
    download_stem,
    render_quotation_map_pdf,
    stamp_file_name,
)
from pricing.views import render_refusal
from procurement.models import Procurement

DOWNLOAD_KINDS = {
    "pdf": "application/pdf",
    "dados": "application/json",
    "carimbo": "application/octet-stream",
    "tribunal": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}

logger = logging.getLogger(__name__)


def _refusal_reasons(refused: QuotationMapIssuanceRefused) -> list[str]:
    lines = list(refused.reasons)
    for gap in refused.gaps:
        agency = gap.agency_name or "órgão não identificado"
        lines.append(
            f"Item {gap.item_number}, candidato {gap.candidate_id}, "
            f"preço {format_grouped_price(gap.price)} ({agency}): "
            f"{gap.missing_summary} {gap.action_hint}"
        )
    return lines


@require_POST
def issue_quotation_map(request, procurement_id: int):
    procurement = get_object_or_404(Procurement, pk=procurement_id)
    try:
        record = issuance.issue_quotation_map(
            procurement.id,
            user=request.user,
            research_responsible=request.POST.get("research_responsible", ""),
            render_pdf=render_quotation_map_pdf,
        )
    except QuotationMapIssuanceRefused as refused:
        return render_refusal(
            request,
            procurement,
            heading="O mapa não foi emitido",
            reasons=_refusal_reasons(refused),
        )
    # issue_quotation_map has already committed the version, so the stamp is sent outside its
    # transaction. A failure leaves the version valid and the stamp pending; only the class of
    # the error is logged.
    try:
        quotation_map_stamp.submit_proof(record)
    except Exception as exc:
        logger.warning("Quotation map stamp not sent: %s", type(exc).__name__)
    return redirect(reverse("procurement:detail", args=[procurement.id]) + "#quotation-map")


@require_GET
def quotation_map_download(request, procurement_id: int, version: int, kind: str):
    k = CANONICAL_KEYS
    if kind not in DOWNLOAD_KINDS:
        raise Http404("Arquivo não disponível.")
    record = get_object_or_404(IssuedQuotationMap, procurement_id=procurement_id, version=version)
    content_type = DOWNLOAD_KINDS[kind]
    mark = ""
    if kind == "pdf":
        body = bytes(record.pdf_bytes)
    elif kind == "dados":
        body = record.canonical_text.encode("utf-8")
    elif kind == "tribunal":
        payload = json.loads(record.canonical_text)
        body = render_court_spreadsheet(payload)
        # The PDF carries a banner, but the court imports the sheet, so the name has to say it.
        mark = "-demonstracao" if payload[k.PROCESSO][k.DEMONSTRACAO] else ""
    else:
        row = getattr(record, "timestamp", None)
        if row is None:
            raise Http404("Carimbo ainda pendente.")
        body = bytes(row.proof)
    response = HttpResponse(body, content_type=content_type)
    names = {
        "pdf": download_stem(procurement_id, version) + ".pdf",
        "dados": data_file_name(procurement_id, version),
        "carimbo": stamp_file_name(procurement_id, version),
        "tribunal": download_stem(procurement_id, version) + f"-tribunal{mark}.xlsx",
    }
    response["Content-Disposition"] = f'attachment; filename="{names[kind]}"'
    return response
