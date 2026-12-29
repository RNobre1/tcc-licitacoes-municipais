from __future__ import annotations

import datetime
import json
import re
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from enum import StrEnum
from typing import Any

from django.db import connection

from ingestion.models import PublicItem, RawRecord
from ingestion.results import select_valid_result
from pricing.candidates import build_provenance_url

PNCP_PORTAL_BASE_URL = "https://pncp.gov.br"
# Law 14.133/2021, which created the PNCP, took effect on this day. PNCP sometimes publishes an
# empty result date as 1858-11-17, day zero of the Modified Julian Date.
PROCUREMENT_LAW_EFFECTIVE_ON = datetime.date(2021, 4, 1)
PUB_LISTING_ENDPOINT = "/api/consulta/v1/contratacoes/publicacao"
SINGLE_PURCHASE_RE = re.compile(
    r"^/api/consulta/v1/orgaos/(?P<cnpj>\d+)/compras/(?P<ano>\d+)/(?P<seq>\d+)$"
)
ITEMS_ENDPOINT_RE = re.compile(
    r"^/api/pncp/v1/orgaos/(?P<cnpj>\d+)/compras/(?P<ano>\d+)/(?P<seq>\d+)/itens$"
)
RESULTS_ENDPOINT_RE = re.compile(
    r"^/api/pncp/v1/orgaos/(?P<cnpj>\d+)/compras/(?P<ano>\d+)/(?P<seq>\d+)"
    r"/itens/(?P<item>\d+)/resultados$"
)

# Official PNCP modality IDs (Lei 14.133/2021 & PNCP integration manual).
PNCP_MODALITY_NAMES: dict[int, str] = {
    1: "Leilão - Eletrônico",
    2: "Diálogo Competitivo",
    3: "Concurso",
    4: "Concorrência - Eletrônica",
    5: "Concorrência - Presencial",
    6: "Pregão - Eletrônico",
    7: "Pregão - Presencial",
    8: "Dispensa de Licitação",
    9: "Inexigibilidade",
    10: "Manifestação de Interesse",
    11: "Pré-qualificação",
    12: "Credenciamento",
    13: "Leilão - Presencial",
}

DISCARD_CANDIDATE_ACTION_HINT = "Ação: descartar o candidato na triagem."
# The registered name of an individual entrepreneur may carry the CPF of the owner.
# People type it in many ways, with dots, spaces, dashes or the word "CPF" before it.
_CPF_IN_NAME_RE = re.compile(
    r"(?:\bC\.?P\.?F\.?[\s:.\-–]*(?:N[º°o.]*[\s:.]*)?)?"
    r"(?<!\d)\d{3}[\s.\-–]*\d{3}[\s.\-–]*\d{3}[\s./\-–]*\d{2}(?!\d)",
    re.IGNORECASE,
)
# Fourteen characters; since July 2026 the first twelve may be letters.
_CNPJ_RE = re.compile(r"[0-9A-Z]{12}[0-9]{2}")


class SupplierKind(StrEnum):
    COMPANY = "company"
    NATURAL_PERSON = "natural_person"
    FOREIGN = "foreign"
    NOT_INFORMED = "not_informed"


@dataclass(frozen=True)
class Supplier:
    """Who won the item. Only a company is named; anyone who may be a natural person is not."""

    kind: SupplierKind
    name: str = ""
    cnpj: str = ""


@dataclass(frozen=True)
class PriceProvenance:
    """Resolved PNCP provenance metadata for a single quoted price."""

    agency_name: str
    agency_cnpj: str
    purchasing_unit: str
    municipality: str
    state: str
    pncp_control_number: str
    item_number: int
    result_sequence: int
    result_date: datetime.date | None
    modality_name: str
    published_on: datetime.date
    source_description: str
    source_unit: str
    source_quantity: Decimal | None
    awarded_unit_price: Decimal
    portal_url: str
    result_api_url: str
    fetched_at: datetime.datetime
    supplier: Supplier


@dataclass(frozen=True)
class ProvenanceFailure:
    """Structured explanation of why a candidate price failed provenance checks."""

    reason_code: str
    missing_summary: str
    action_hint: str = DISCARD_CANDIDATE_ACTION_HINT


@dataclass(frozen=True)
class ProvenanceResolution:
    """Result of resolving provenance for one (candidate_id, calculation_price) pair."""

    ok: bool
    provenance: PriceProvenance | None
    failure: ProvenanceFailure | None


@dataclass(frozen=True)
class ProvenanceRequest:
    """Input entry for batch provenance resolution."""

    candidate_id: int
    price: Decimal
    public_item: PublicItem | None
    agency_name: str = ""


def _failure(reason_code: str, missing_summary: str) -> ProvenanceResolution:
    return ProvenanceResolution(
        ok=False,
        provenance=None,
        failure=ProvenanceFailure(
            reason_code=reason_code,
            missing_summary=missing_summary,
            action_hint=DISCARD_CANDIDATE_ACTION_HINT,
        ),
    )


def _parse_iso_date(value: Any) -> datetime.date | None:
    if value is None:
        return None
    if isinstance(value, datetime.datetime):
        return value.date()
    if isinstance(value, datetime.date):
        return value
    raw = str(value).strip()
    if not raw:
        return None
    if len(raw) == 8 and raw.isdigit():
        try:
            return datetime.datetime.strptime(raw, "%Y%m%d").date()
        except ValueError:
            return None
    try:
        return datetime.date.fromisoformat(raw[:10])
    except ValueError:
        return None


def parse_result_date(value: Any) -> datetime.date | None:
    """Result date, or None when absent or earlier than any purchase the PNCP can hold."""
    parsed = _parse_iso_date(value)
    if parsed is None or parsed < PROCUREMENT_LAW_EFFECTIVE_ON:
        return None
    return parsed


_parse_result_date = parse_result_date


def _parse_decimal(value: Any) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        d = Decimal(str(value).strip())
    except InvalidOperation, ValueError:
        return None
    if not d.is_finite():
        return None
    return d


def _parse_int(value: Any) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return int(str(value).strip())
    except ValueError, TypeError:
        return None


def _resolve_modality_name(pub_obj: dict[str, Any], fallback_modality: int) -> str:
    explicit = str(pub_obj.get("modalidadeNome") or "").strip()
    if explicit:
        return explicit
    mod_id = _parse_int(pub_obj.get("modalidadeId")) or fallback_modality
    if mod_id in PNCP_MODALITY_NAMES:
        return PNCP_MODALITY_NAMES[mod_id]
    if mod_id > 0:
        return f"Modalidade {mod_id}"
    return "Não informada"


def _supplier_name(value: Any) -> str:
    name = " ".join(str(value or "").split())
    without_cpf, cut = _CPF_IN_NAME_RE.subn(" ", name)
    return " ".join(without_cpf.split()).strip(" .:-–") if cut else name


def resolve_supplier(result: dict[str, Any]) -> Supplier:
    """The winner as the document may show it.

    The document goes to a public process, so a natural person gets neither name nor CPF: the
    registry link identifies them. Either sign of a natural person is enough to hide them.
    """
    kind = str(result.get("tipoPessoa") or "").strip().upper()
    document = re.sub(r"[^0-9A-Z]", "", str(result.get("niFornecedor") or "").upper())
    if kind == "PF" or re.fullmatch(r"\d{11}", document):
        return Supplier(SupplierKind.NATURAL_PERSON)
    if kind == "PE":
        # The PNCP does not say whether a foreign supplier is a company or a person.
        return Supplier(SupplierKind.FOREIGN)
    if _CNPJ_RE.fullmatch(document):
        name = _supplier_name(result.get("nomeRazaoSocialFornecedor"))
        return Supplier(SupplierKind.COMPANY, name, document)
    return Supplier(SupplierKind.NOT_INFORMED)


def _build_api_url(endpoint: str) -> str:
    if endpoint.startswith("http://") or endpoint.startswith("https://"):
        return endpoint
    return f"{PNCP_PORTAL_BASE_URL}{endpoint}"


def _extract_listing_purchases_from_postgres(
    listing_targets: set[tuple[int, str, int, int]],
) -> dict[tuple[int, str, int, int], dict[str, Any]]:
    if not listing_targets:
        return {}

    sorted_targets = sorted(listing_targets)
    rec_ids = [t[0] for t in sorted_targets]
    cnpjs = [t[1] for t in sorted_targets]
    anos = [t[2] for t in sorted_targets]
    seqs = [t[3] for t in sorted_targets]

    extracted: dict[tuple[int, str, int, int], dict[str, Any]] = {}
    if connection.vendor == "postgresql":
        sql = """
            WITH targets AS (
                SELECT DISTINCT t.rec_id, t.cnpj, t.ano, t.seq
                FROM unnest(%s::bigint[], %s::text[], %s::int[], %s::int[])
                     AS t(rec_id, cnpj, ano, seq)
            )
            SELECT
                r.id,
                t.cnpj,
                t.ano,
                t.seq,
                elem
            FROM ingestion_rawrecord AS r
            JOIN (SELECT DISTINCT rec_id FROM targets) AS tr ON tr.rec_id = r.id
            CROSS JOIN LATERAL jsonb_array_elements(
                CASE
                    WHEN jsonb_typeof(r.payload -> 'data') = 'array' THEN r.payload -> 'data'
                    ELSE '[]'::jsonb
                END
            ) AS elem
            JOIN targets AS t
              ON t.rec_id = r.id
             AND (elem -> 'orgaoEntidade' ->> 'cnpj') = t.cnpj
             AND (elem ->> 'anoCompra') = t.ano::text
             AND (elem ->> 'sequencialCompra') = t.seq::text
        """
        with connection.cursor() as cursor:
            cursor.execute(sql, [rec_ids, cnpjs, anos, seqs])
            for rec_id, cnpj, ano, seq, elem in cursor.fetchall():
                if isinstance(elem, str):
                    try:
                        elem = json.loads(elem)
                    except json.JSONDecodeError:
                        continue
                if isinstance(elem, dict):
                    extracted[(int(rec_id), str(cnpj), int(ano), int(seq))] = elem
        return extracted

    # Fallback for non-PostgreSQL backends (not used in project CI/local).
    by_rec: dict[int, list[tuple[str, int, int]]] = defaultdict(list)
    for rec_id, cnpj, ano, seq in sorted_targets:
        by_rec[rec_id].append((cnpj, ano, seq))
    for rec_id, payload in RawRecord.objects.filter(id__in=list(by_rec)).values_list(
        "id", "payload"
    ):
        if not isinstance(payload, dict):
            continue
        data = payload.get("data")
        if not isinstance(data, list):
            continue
        wanted = set(by_rec[rec_id])
        for elem in data:
            if not isinstance(elem, dict):
                continue
            agency_info = elem.get("orgaoEntidade") or {}
            cnpj = str(agency_info.get("cnpj") or "") if isinstance(agency_info, dict) else ""
            ano = _parse_int(elem.get("anoCompra"))
            seq = _parse_int(elem.get("sequencialCompra"))
            if ano is not None and seq is not None and (cnpj, ano, seq) in wanted:
                extracted[(rec_id, cnpj, ano, seq)] = elem
    return extracted


def _resolve_single_item(
    req: ProvenanceRequest,
    *,
    links_by_pi: dict[int, list[tuple[int, str, datetime.datetime]]],
    small_payloads: dict[int, Any],
    listing_purchases: dict[tuple[int, str, int, int], dict[str, Any]],
) -> ProvenanceResolution:
    pi = req.public_item
    if pi is None:
        return _failure(
            "demo_candidate",
            "Candidato de demonstração não possui vínculo com registro público do PNCP.",
        )

    target_price = _parse_decimal(req.price)
    if target_price is None or target_price <= 0:
        return _failure(
            "invalid_calculation_price",
            "Preço do cálculo inválido para verificação de procedência.",
        )

    pi_links = links_by_pi.get(pi.pk, [])
    # Most recent (fetched_at, record_id) first.
    sorted_links = sorted(pi_links, key=lambda row: (row[2], row[0]), reverse=True)

    # 1. Resolve publication object (listing entry or single-purchase header).
    pub_obj: dict[str, Any] | None = None
    for rec_id, endpoint, _fetched_at in sorted_links:
        if endpoint.startswith(PUB_LISTING_ENDPOINT):
            candidate_obj = listing_purchases.get(
                (rec_id, str(pi.cnpj), int(pi.year), int(pi.purchase_sequence))
            )
            if isinstance(candidate_obj, dict):
                pub_obj = candidate_obj
                break
        else:
            m_pub = SINGLE_PURCHASE_RE.match(endpoint)
            if m_pub and (
                m_pub.group("cnpj") == str(pi.cnpj)
                and int(m_pub.group("ano")) == int(pi.year)
                and int(m_pub.group("seq")) == int(pi.purchase_sequence)
            ):
                payload = small_payloads.get(rec_id)
                if isinstance(payload, dict):
                    pub_obj = payload
                    break

    if pub_obj is None:
        return _failure(
            "missing_publication_record",
            "Registro de publicação da compra no PNCP não encontrado.",
        )

    pncp_control_number = str(pub_obj.get("numeroControlePNCP") or "").strip()
    if not pncp_control_number:
        return _failure(
            "missing_control_number",
            "Número de Controle PNCP ausente no registro de publicação da compra.",
        )

    # 2. Resolve result record matching calculation_price.
    result_records: list[tuple[int, str, datetime.datetime, Any]] = []
    for rec_id, endpoint, fetched_at in sorted_links:
        m_res = RESULTS_ENDPOINT_RE.match(endpoint)
        if m_res and (
            m_res.group("cnpj") == str(pi.cnpj)
            and int(m_res.group("ano")) == int(pi.year)
            and int(m_res.group("seq")) == int(pi.purchase_sequence)
            and int(m_res.group("item")) == int(pi.item_number)
        ):
            result_records.append((rec_id, endpoint, fetched_at, small_payloads.get(rec_id)))

    if not result_records:
        return _failure(
            "missing_result_record",
            "Registro de resultado homologado do item no PNCP não encontrado.",
        )

    matched_rec_id: int | None = None
    matched_endpoint: str = ""
    matched_fetched_at: datetime.datetime | None = None
    matched_result: dict[str, Any] | None = None
    matched_awarded_price: Decimal | None = None

    for rec_id, endpoint, fetched_at, payload in result_records:
        valid_res = select_valid_result(payload)
        if not isinstance(valid_res, dict):
            continue
        awarded_val = _parse_decimal(valid_res.get("valorUnitarioHomologado"))
        if awarded_val is None:
            continue
        if awarded_val == target_price:
            matched_rec_id = rec_id
            matched_endpoint = endpoint
            matched_fetched_at = fetched_at
            matched_result = valid_res
            matched_awarded_price = awarded_val
            break

    if matched_result is None or matched_rec_id is None or matched_fetched_at is None:
        return _failure(
            "no_matching_result_price",
            (
                "Nenhum registro de resultado guardado possui valor homologado "
                "igual ao preço do cálculo."
            ),
        )

    res_control_number = str(matched_result.get("numeroControlePNCPCompra") or "").strip()
    if not res_control_number:
        return _failure(
            "missing_result_control_number",
            "Número de Controle PNCP da compra ausente no registro de resultado.",
        )
    if res_control_number != pncp_control_number:
        return _failure(
            "mismatched_control_number",
            "Número de Controle PNCP do resultado diverge do registro da compra.",
        )

    res_item_number = _parse_int(matched_result.get("numeroItem"))
    if res_item_number is None or res_item_number <= 0:
        return _failure(
            "missing_item_number",
            "Número do item ausente no registro de resultado do PNCP.",
        )
    if res_item_number != int(pi.item_number):
        return _failure(
            "mismatched_item_number",
            "Número do item no resultado diverge do item da compra.",
        )

    result_sequence = _parse_int(matched_result.get("sequencialResultado"))
    if result_sequence is None or result_sequence <= 0:
        return _failure(
            "missing_result_sequence",
            "Sequencial do resultado ausente no registro de resultado do PNCP.",
        )

    # 3. Resolve source item from /itens record.
    source_item_obj: dict[str, Any] | None = None
    for rec_id, endpoint, _fetched_at in sorted_links:
        m_items = ITEMS_ENDPOINT_RE.match(endpoint)
        if m_items and (
            m_items.group("cnpj") == str(pi.cnpj)
            and int(m_items.group("ano")) == int(pi.year)
            and int(m_items.group("seq")) == int(pi.purchase_sequence)
        ):
            payload = small_payloads.get(rec_id)
            if isinstance(payload, list):
                for entry in payload:
                    if isinstance(entry, dict) and _parse_int(entry.get("numeroItem")) == int(
                        pi.item_number
                    ):
                        source_item_obj = entry
                        break
            if source_item_obj is not None:
                break

    if source_item_obj is None:
        return _failure(
            "missing_item_record",
            "Registro do item (/itens) no PNCP não encontrado.",
        )

    # Extract provenance fields.
    agency_info = pub_obj.get("orgaoEntidade") or {}
    if not isinstance(agency_info, dict):
        agency_info = {}
    unit_info = pub_obj.get("unidadeOrgao") or {}
    if not isinstance(unit_info, dict):
        unit_info = {}

    agency_name = str(agency_info.get("razaoSocial") or pi.agency_name or "").strip()
    agency_cnpj = str(agency_info.get("cnpj") or pi.agency_cnpj or pi.cnpj).strip()
    purchasing_unit = str(unit_info.get("nomeUnidade") or "").strip()
    municipality = str(unit_info.get("municipioNome") or "").strip()
    state = str(unit_info.get("ufSigla") or pi.state or "").strip()

    published_on = _parse_iso_date(pub_obj.get("dataPublicacaoPncp")) or pi.published_on
    result_date = _parse_result_date(matched_result.get("dataResultado"))
    modality_name = _resolve_modality_name(pub_obj, int(pi.modality))

    source_description = str(source_item_obj.get("descricao") or "").strip()
    source_unit = str(source_item_obj.get("unidadeMedida") or "")
    # Quantity as the source record publishes it; absent stays None, never our own column.
    source_quantity = _parse_decimal(source_item_obj.get("quantidade"))

    assert matched_awarded_price is not None
    provenance = PriceProvenance(
        agency_name=agency_name,
        agency_cnpj=agency_cnpj,
        purchasing_unit=purchasing_unit,
        municipality=municipality,
        state=state,
        pncp_control_number=pncp_control_number,
        item_number=res_item_number,
        result_sequence=result_sequence,
        result_date=result_date,
        modality_name=modality_name,
        published_on=published_on,
        source_description=source_description,
        source_unit=source_unit,
        source_quantity=source_quantity,
        awarded_unit_price=matched_awarded_price,
        portal_url=build_provenance_url(pi.cnpj, pi.year, pi.purchase_sequence),
        result_api_url=_build_api_url(matched_endpoint),
        fetched_at=matched_fetched_at,
        supplier=resolve_supplier(matched_result),
    )
    return ProvenanceResolution(ok=True, provenance=provenance, failure=None)


def resolve_prices_provenance(
    requests: Sequence[ProvenanceRequest],
) -> dict[tuple[int, Decimal], ProvenanceResolution]:
    """Resolve PNCP provenance for candidate prices without network calls or N+1 queries."""
    if not requests:
        return {}

    public_items_by_id: dict[int, PublicItem] = {}
    for req in requests:
        if req.public_item is not None and req.public_item.pk is not None:
            public_items_by_id[int(req.public_item.pk)] = req.public_item

    links_by_pi: dict[int, list[tuple[int, str, datetime.datetime]]] = defaultdict(list)
    listing_targets: set[tuple[int, str, int, int]] = set()
    small_record_ids: set[int] = set()

    if public_items_by_id:
        through_model = PublicItem.raw_records.through
        rows = through_model.objects.filter(publicitem_id__in=list(public_items_by_id)).values_list(
            "publicitem_id",
            "rawrecord_id",
            "rawrecord__endpoint",
            "rawrecord__fetched_at",
        )
        for pi_id, rec_id, endpoint, fetched_at in rows:
            links_by_pi[int(pi_id)].append((int(rec_id), str(endpoint), fetched_at))
            if str(endpoint).startswith(PUB_LISTING_ENDPOINT):
                pi = public_items_by_id[int(pi_id)]
                listing_targets.add(
                    (int(rec_id), str(pi.cnpj), int(pi.year), int(pi.purchase_sequence))
                )
            else:
                small_record_ids.add(int(rec_id))

    small_payloads: dict[int, Any] = {}
    if small_record_ids:
        small_payloads = dict(
            RawRecord.objects.filter(id__in=list(small_record_ids)).values_list("id", "payload")
        )

    listing_purchases = _extract_listing_purchases_from_postgres(listing_targets)

    results: dict[tuple[int, Decimal], ProvenanceResolution] = {}
    for req in requests:
        key = (req.candidate_id, req.price)
        results[key] = _resolve_single_item(
            req,
            links_by_pi=links_by_pi,
            small_payloads=small_payloads,
            listing_purchases=listing_purchases,
        )
    return results


def resolve_price_provenance(
    public_item: PublicItem | None,
    calculation_price: Decimal,
    *,
    candidate_id: int | None = None,
    agency_name: str = "",
) -> ProvenanceResolution:
    """Resolve PNCP provenance for a single PublicItem and calculation price."""
    cid = (
        candidate_id
        if candidate_id is not None
        else (int(public_item.pk) if public_item is not None and public_item.pk is not None else 0)
    )
    resolved = resolve_prices_provenance(
        [
            ProvenanceRequest(
                candidate_id=cid,
                price=calculation_price,
                public_item=public_item,
                agency_name=agency_name,
            )
        ]
    )
    return resolved[(cid, calculation_price)]
