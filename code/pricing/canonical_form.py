from __future__ import annotations

import datetime
import hashlib
import json
import math
import secrets
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from decimal import (
    ROUND_HALF_EVEN,  # rounding-exempt: 6-decimal MAD scalars
    ROUND_HALF_UP,  # rounding-exempt: criterion display bounds
    Decimal,
    InvalidOperation,
    localcontext,
)
from typing import TYPE_CHECKING, Any

from django.conf import settings

from ingestion.unit_manifest import UNIT_MANIFEST
from pricing.estimation import (
    MAD_CRITERION_LABEL,
    MAD_DISTANCE_TOLERANCE,
    MAD_FLOOR,
    MAD_MIN_AUTO_DISCARD_COUNT,
    MAD_MIN_SCREENING_COUNT,
    MAD_OUTLIER_THRESHOLD,
    MAD_SCALE_CONSTANT,
    SANITIZED_MEAN_DEVIATIONS,
    SANITIZED_MEAN_LABEL,
    SANITIZED_MEAN_MAX_VARIATION,
    CalculationPriceStatus,
    EstimationMethod,
    EstimationMethodSource,
    MadScaleSource,
    item_display_places,
)
from pricing.map_options import DEFAULT_OPTIONS, MapOption, option_slugs
from pricing.money import round_centavo
from pricing.provenance import SupplierKind

if TYPE_CHECKING:
    from pricing.provenance import PriceProvenance

CANONICAL_FORM_NAME = "mapa-de-cotacao"
# 2: the winning supplier of each price. 3: the quantity of each department of an item.
# 4: the sanitized mean, with its steps; each criterion is there only when an item used it; the
# body that answers for the survey; what the person chose to show on the page.
# 5: a price confirmed as the same package in another unit carries that unit and the justification.
#    Without a confirmation, form 5 differs from form 4 only in the version number.
CANONICAL_FORM_VERSION = 5
PNCP_SOURCE_TEXT = (
    "contratações públicas similares registradas no Portal Nacional de "
    "Contratações Públicas (PNCP), IN SEGES/ME nº 65/2021, art. 5º, II"
)
_SIX_PLACES = Decimal("0.000001")
_TWELVE_PLACES = Decimal("0.000000000001")


class CanonicalKeys:
    """Single source of truth for all accent-free Portuguese canonical JSON keys."""

    # Top-level document keys
    FORMA = "forma"
    VERSAO_FORMA = "versao_forma"
    SAL = "sal"
    VERSAO = "versao"
    EMITIDO_EM = "emitido_em"
    PESQUISA_INICIADA_EM = "pesquisa_iniciada_em"
    PESQUISA_ENCERRADA_EM = "pesquisa_encerrada_em"
    PROCESSO = "processo"
    RESPONSAVEL = "responsavel"
    METODOLOGIA = "metodologia"
    ORGAO_PESQUISA = "orgao_pesquisa"
    SETOR = "setor"
    APRESENTACAO = "apresentacao"
    VALOR_TOTAL_MAPA = "valor_total_mapa"
    ITENS = "itens"

    # Procurement keys
    ID = "id"
    OBJETO = "objeto"
    DEMONSTRACAO = "demonstracao"

    # Methodology & criterion keys
    METODO = "metodo"
    JUSTIFICATIVA = "justificativa"
    FONTE = "fonte"
    CRITERIO_DISCREPANCIA = "criterio_discrepancia"
    NOME = "nome"
    CONSTANTE_ESCALA = "constante_escala"
    LIMIAR_DESVIO = "limiar_desvio"
    TOLERANCIA_DISTANCIA = "tolerancia_distancia"
    PISO_ESCALA = "piso_escala"
    MINIMO_DESCARTE_AUTOMATICO = "minimo_descarte_automatico"
    MINIMO_TRIAGEM_DISCREPANCIA = "minimo_triagem_discrepancia"
    CRITERIO_MEDIA_SANEADA = "criterio_media_saneada"
    COEFICIENTE_VARIACAO_MAXIMO = "coeficiente_variacao_maximo"

    # Item keys
    NUMERO = "numero"
    ID_ITEM = "id_item"
    DESCRICAO_COMPLETA = "descricao_completa"
    QUANTIDADE = "quantidade"
    UNIDADE = "unidade"
    CODIGO_UNIDADE = "codigo_unidade"
    SECRETARIA = "secretaria"
    QUANTIDADES_POR_SECRETARIA = "quantidades_por_secretaria"
    METODO_EFETIVO = "metodo_efetivo"
    ORIGEM_METODO = "origem_metodo"
    JUSTIFICATIVA_TROCA_METODO = "justificativa_troca_metodo"
    JUSTIFICATIVA_CONJUNTO = "justificativa_conjunto"
    CONTAGEM_INICIAL = "contagem_inicial"
    CONTAGEM_RESTANTE = "contagem_restante"
    MEDIA = "media"
    MEDIANA = "mediana"
    MENOR_VALOR = "menor_valor"
    FAIXA_CRITERIO = "faixa_criterio"
    VALOR_UNITARIO_ESTIMADO = "valor_unitario_estimado"
    VALOR_TOTAL = "valor_total"
    PRECOS = "precos"

    # Criterion range keys
    ORIGEM_ESCALA = "origem_escala"
    ESCALA = "escala"
    INFERIOR = "inferior"
    SUPERIOR = "superior"
    INFERIOR_EXIBICAO = "inferior_exibicao"
    SUPERIOR_EXIBICAO = "superior_exibicao"

    # Sanitized mean keys
    SANEAMENTO = "saneamento"
    CONTAGEM_PRECOS = "contagem_precos"
    DESVIO_PADRAO = "desvio_padrao"
    COEFICIENTE_VARIACAO = "coeficiente_variacao"
    LIMITE_INFERIOR_EXIBICAO = "limite_inferior_exibicao"
    LIMITE_SUPERIOR_EXIBICAO = "limite_superior_exibicao"
    ID_CANDIDATO_RETIRADO = "id_candidato_retirado"

    # Price entry keys
    ID_CANDIDATO = "id_candidato"
    PRECO_CALCULO = "preco_calculo"
    SITUACAO = "situacao"
    JUSTIFICATIVA_DESCONSIDERACAO = "justificativa_desconsideracao"
    UNIDADE_EQUIVALENTE = "unidade_equivalente"
    JUSTIFICATIVA_UNIDADE = "justificativa_unidade"
    CRITERIO = "criterio"
    LIMIAR = "limiar"
    DISTANCIA = "distancia"
    PROCEDENCIA = "procedencia"

    # Provenance keys
    ORGAO = "orgao"
    CNPJ_ORGAO = "cnpj_orgao"
    UNIDADE_COMPRADORA = "unidade_compradora"
    MUNICIPIO = "municipio"
    UF = "uf"
    NUMERO_CONTROLE_PNCP = "numero_controle_pncp"
    NUMERO_ITEM = "numero_item"
    SEQUENCIAL_RESULTADO = "sequencial_resultado"
    DATA_RESULTADO = "data_resultado"
    MODALIDADE = "modalidade"
    DATA_PUBLICACAO = "data_publicacao"
    DESCRICAO_ORIGEM = "descricao_origem"
    UNIDADE_ORIGEM = "unidade_origem"
    QUANTIDADE_ORIGEM = "quantidade_origem"
    VALOR_UNITARIO_HOMOLOGADO = "valor_unitario_homologado"
    ENDERECO_PORTAL = "endereco_portal"
    ENDERECO_API_RESULTADO = "endereco_api_resultado"
    CONSULTADO_EM = "consultado_em"
    FORNECEDOR = "fornecedor"
    TIPO = "tipo"
    CNPJ = "cnpj"


CANONICAL_KEYS = CanonicalKeys

# Values written in the form are Portuguese and accent-free, because the reader is whoever
# receives the document. Code identifiers stay in English. Every enum member needs an entry;
# the test for this file fails when a member has none.
PT_PRICE_STATUS: Mapping[CalculationPriceStatus, str] = {
    CalculationPriceStatus.USED: "usado",
    CalculationPriceStatus.DISCARDED: "descartado-pelo-criterio",
    CalculationPriceStatus.FLAGGED: "sinalizado",
    CalculationPriceStatus.MANUALLY_DISREGARDED: "desconsiderado",
}
PT_METHOD: Mapping[EstimationMethod, str] = {
    EstimationMethod.MEAN: "media",
    EstimationMethod.MEDIAN: "mediana",
    EstimationMethod.MIN: "menor-valor",
    EstimationMethod.SANITIZED_MEAN: "media-saneada",
}
PT_METHOD_SOURCE: Mapping[EstimationMethodSource, str] = {
    EstimationMethodSource.SURVEY: "pesquisa",
    EstimationMethodSource.ITEM: "item",
}
PT_SCALE_SOURCE: Mapping[MadScaleSource, str] = {
    MadScaleSource.MAD: "desvio-absoluto-mediano",
    MadScaleSource.FLOOR: "piso",
}
PT_SUPPLIER_KIND: Mapping[SupplierKind, str] = {
    SupplierKind.COMPANY: "empresa",
    SupplierKind.NATURAL_PERSON: "pessoa-fisica",
    SupplierKind.FOREIGN: "estrangeiro",
    SupplierKind.NOT_INFORMED: "nao-informado",
}


def _pt_status(status: CalculationPriceStatus | str) -> str:
    return PT_PRICE_STATUS[CalculationPriceStatus(status)]


def _pt_method(method: EstimationMethod | str | None) -> str:
    return "" if not method else PT_METHOD[EstimationMethod(method)]


def _pt_method_source(source: EstimationMethodSource | str | None) -> str:
    return "" if not source else PT_METHOD_SOURCE[EstimationMethodSource(source)]


def _pt_scale_source(source: MadScaleSource | str | None) -> str | None:
    return None if source is None else PT_SCALE_SOURCE[MadScaleSource(source)]


@dataclass(frozen=True)
class CanonicalDocument:
    """Serialized UTF-8 canonical quotation map, digests, and rounded totals."""

    canonical_bytes: bytes
    canonical_text: str
    canonical_sha256: str
    calculation_fingerprint: str
    payload: dict[str, Any]
    map_total: Decimal
    item_totals: dict[int, Decimal]
    item_rounded_units: dict[int, Decimal]
    salt: str
    issued_at: datetime.datetime


def _format_utc_z(dt: datetime.datetime) -> str:
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise ValueError("Instant must be timezone-aware.")
    return dt.astimezone(datetime.UTC).isoformat().replace("+00:00", "Z")


def _decimal_to_simple_str(value: Decimal | int | float | None) -> str | None:
    if value is None:
        return None
    if isinstance(value, bool):
        raise TypeError("Boolean cannot be formatted as decimal string.")
    if isinstance(value, Decimal):
        d = value
    elif isinstance(value, int):
        return str(value)
    elif isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError(f"Non-finite float in canonical form: {value!r}")
        d = Decimal(str(value))
    else:
        try:
            d = Decimal(str(value).strip())
        except InvalidOperation as exc:
            raise ValueError(f"Invalid decimal value: {value!r}") from exc

    if not d.is_finite():
        raise ValueError(f"Non-finite decimal value: {value!r}")

    with localcontext() as ctx:
        ctx.prec = max(28, len(d.as_tuple().digits) + 4)
        norm = d.normalize()

    if norm == 0:
        return "0"
    rendered = format(norm, "f")
    if "." in rendered:
        rendered = rendered.rstrip("0").rstrip(".")
    return rendered or "0"


def _centavo_str(value: Decimal) -> str:
    return format(round_centavo(value), "f")


def _grid_str(value: Decimal, places: int) -> str:
    """Money on the decimal grid of its item: exactly `places` digits, rounded commercially."""
    return format(
        value.quantize(  # rounding-exempt: criterion range display bounds
            Decimal(1).scaleb(-places),
            rounding=ROUND_HALF_UP,  # rounding-exempt: criterion range display bounds
        ),
        "f",
    )


def fixed_six_text(value: float | Decimal | None, *, places: Decimal = _SIX_PLACES) -> str | None:
    """Scale, distance, limits and floor as text at six decimal places, half-even.

    One function feeds the canonical text and the calculation fingerprint, so both see the
    same digits on every machine. Money does not use it: money keeps round_centavo.
    """
    if value is None:
        return None
    if isinstance(value, bool):
        raise TypeError("Boolean cannot be formatted as a fixed-point scalar.")
    # str(float) is the shortest round-trip repr, identical on every platform.
    d = value if isinstance(value, Decimal) else Decimal(str(value))
    if not d.is_finite():
        raise ValueError(f"Non-finite scalar in canonical form: {value!r}")
    return format(
        d.quantize(  # rounding-exempt: non-monetary scalar of a criterion
            places,
            rounding=ROUND_HALF_EVEN,  # rounding-exempt: 6-decimal MAD scalar
        ),
        "f",
    )


def _assert_no_floats(value: Any) -> None:
    if isinstance(value, float):
        raise TypeError(f"Floating-point value is forbidden in canonical JSON: {value!r}")
    if value is None or isinstance(value, (bool, int, str)):
        return
    if isinstance(value, dict):
        for k, v in value.items():
            if not isinstance(k, str):
                raise TypeError(f"Canonical JSON keys must be str, got {type(k).__name__}")
            _assert_no_floats(v)
        return
    if isinstance(value, list):
        for item in value:
            _assert_no_floats(item)
        return
    raise TypeError(f"Unsupported type in canonical JSON: {type(value).__name__}")


def serialize_canonical_json(payload: dict[str, Any]) -> bytes:
    """Serialize payload as compact sorted UTF-8 JSON without ASCII escapes or floats."""
    _assert_no_floats(payload)
    return json.dumps(
        payload,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")


def _unit_display_name(unit_code: str) -> str:
    if unit_code in UNIT_MANIFEST:
        return UNIT_MANIFEST[unit_code].display_name
    return str(unit_code)


def _serialize_criterion_range(memo: Any) -> dict[str, Any] | None:
    k = CANONICAL_KEYS
    cr = getattr(memo, "criterion_range", None)
    if cr is None:
        return None
    scale_source = getattr(memo, "scale_source", None)
    return {
        k.ORIGEM_ESCALA: _pt_scale_source(scale_source),
        k.ESCALA: fixed_six_text(getattr(memo, "scale", None)),
        k.INFERIOR: fixed_six_text(cr.lower),
        k.SUPERIOR: fixed_six_text(cr.upper),
        k.INFERIOR_EXIBICAO: _grid_str(cr.display_lower, cr.display_places),
        k.SUPERIOR_EXIBICAO: _grid_str(cr.display_upper, cr.display_places),
    }


def _serialize_sanitization(memo: Any) -> list[dict[str, Any]]:
    """Steps with twelve places, so that a coefficient near the limit stays on its side of it."""
    k = CANONICAL_KEYS
    steps = getattr(memo, "sanitization", ())
    places = item_display_places(entry.price for entry in memo.entries) if steps else 0
    serialized = []
    for step in steps:
        lower, upper = step.display_limits(places)
        serialized.append(
            {
                k.CONTAGEM_PRECOS: int(step.count),
                k.MEDIA: fixed_six_text(step.mean, places=_TWELVE_PLACES),
                k.DESVIO_PADRAO: fixed_six_text(step.deviation, places=_TWELVE_PLACES),
                k.COEFICIENTE_VARIACAO: fixed_six_text(step.variation, places=_TWELVE_PLACES),
                k.LIMITE_INFERIOR_EXIBICAO: _grid_str(lower, places),
                k.LIMITE_SUPERIOR_EXIBICAO: _grid_str(upper, places),
                k.ID_CANDIDATO_RETIRADO: step.removed_candidate_id,
            }
        )
    return serialized


def _serialize_criteria(methods: Iterable[EstimationMethod | str | None]) -> dict[str, Any]:
    """The criteria that the items used: the sanitized mean has its own, the others share one."""
    k = CANONICAL_KEYS
    sanitized = {method == EstimationMethod.SANITIZED_MEAN for method in methods}
    criteria: dict[str, Any] = {}
    if False in sanitized:
        criteria[k.CRITERIO_DISCREPANCIA] = {
            k.NOME: MAD_CRITERION_LABEL,
            k.CONSTANTE_ESCALA: fixed_six_text(MAD_SCALE_CONSTANT),
            k.LIMIAR_DESVIO: _decimal_to_simple_str(MAD_OUTLIER_THRESHOLD),
            # Exact decimal text, outside the six-place rule: six places would print 0.000000.
            k.TOLERANCIA_DISTANCIA: _decimal_to_simple_str(MAD_DISTANCE_TOLERANCE),
            k.PISO_ESCALA: fixed_six_text(MAD_FLOOR),
            k.MINIMO_DESCARTE_AUTOMATICO: int(MAD_MIN_AUTO_DISCARD_COUNT),
            k.MINIMO_TRIAGEM_DISCREPANCIA: int(MAD_MIN_SCREENING_COUNT),
        }
    if True in sanitized:
        criteria[k.CRITERIO_MEDIA_SANEADA] = {
            k.NOME: SANITIZED_MEAN_LABEL,
            k.COEFICIENTE_VARIACAO_MAXIMO: _decimal_to_simple_str(SANITIZED_MEAN_MAX_VARIATION),
            k.LIMIAR_DESVIO: _decimal_to_simple_str(SANITIZED_MEAN_DEVIATIONS),
        }
    return criteria


def _serialize_provenance(prov: PriceProvenance) -> dict[str, Any]:
    k = CANONICAL_KEYS
    return {
        k.ORGAO: prov.agency_name,
        k.CNPJ_ORGAO: prov.agency_cnpj,
        k.UNIDADE_COMPRADORA: prov.purchasing_unit,
        k.MUNICIPIO: prov.municipality,
        k.UF: prov.state,
        k.NUMERO_CONTROLE_PNCP: prov.pncp_control_number,
        k.NUMERO_ITEM: int(prov.item_number),
        k.SEQUENCIAL_RESULTADO: int(prov.result_sequence),
        k.DATA_RESULTADO: prov.result_date.isoformat() if prov.result_date else None,
        k.MODALIDADE: prov.modality_name,
        k.DATA_PUBLICACAO: prov.published_on.isoformat(),
        k.DESCRICAO_ORIGEM: prov.source_description,
        k.UNIDADE_ORIGEM: prov.source_unit,
        k.QUANTIDADE_ORIGEM: _decimal_to_simple_str(prov.source_quantity),
        k.VALOR_UNITARIO_HOMOLOGADO: _decimal_to_simple_str(prov.awarded_unit_price),
        k.ENDERECO_PORTAL: prov.portal_url,
        k.ENDERECO_API_RESULTADO: prov.result_api_url,
        k.CONSULTADO_EM: _format_utc_z(prov.fetched_at),
        k.FORNECEDOR: {
            k.TIPO: PT_SUPPLIER_KIND[prov.supplier.kind],
            k.NOME: prov.supplier.name,
            k.CNPJ: prov.supplier.cnpj,
        },
    }


def _build_calculation_core(
    *,
    procurement: Any,
    price_survey: Any,
    items: Sequence[Any],
    item_summaries: Mapping[int, Any],
    form_version: int | None = None,
) -> tuple[dict[str, Any], Decimal, dict[int, Decimal], dict[int, Decimal]]:
    k = CANONICAL_KEYS
    started_at = getattr(price_survey, "started_at", None)
    closed_at = getattr(price_survey, "closed_at", None)
    if started_at is None or closed_at is None:
        raise ValueError("PriceSurvey must have started_at and closed_at to build canonical form.")

    item_totals: dict[int, Decimal] = {}
    item_rounded_units: dict[int, Decimal] = {}
    map_total = Decimal("0.00")
    serialized_items: list[dict[str, Any]] = []

    for index, item in enumerate(items, start=1):
        summary = item_summaries[item.id]
        memo = summary.calculation_memo
        if memo is None:
            raise ValueError(f"Item {item.id} is missing calculation_memo.")
        raw_estimated = summary.estimated_value
        if raw_estimated is None:
            raise ValueError(f"Item {item.id} is missing estimated_value.")

        rounded_unit = round_centavo(raw_estimated)
        item_total = round_centavo(rounded_unit * item.quantity)
        item_rounded_units[item.id] = rounded_unit
        item_totals[item.id] = item_total
        map_total += item_total

        serialized_prices: list[dict[str, Any]] = []
        for entry in memo.entries:
            price_payload = {
                k.ID_CANDIDATO: int(entry.candidate_id),
                k.PRECO_CALCULO: _decimal_to_simple_str(entry.price),
                k.SITUACAO: _pt_status(entry.status),
                k.JUSTIFICATIVA_DESCONSIDERACAO: entry.disregard_justification,
                k.CRITERIO: entry.criterion,
                k.LIMIAR: _decimal_to_simple_str(entry.threshold),
                k.DISTANCIA: fixed_six_text(entry.distance),
            }
            if entry.equivalent_unit:
                price_payload[k.UNIDADE_EQUIVALENTE] = _unit_display_name(entry.equivalent_unit)
                price_payload[k.JUSTIFICATIVA_UNIDADE] = entry.unit_justification or ""
            serialized_prices.append(price_payload)

        shares = [
            {k.SECRETARIA: share.department, k.QUANTIDADE: _decimal_to_simple_str(share.quantity)}
            for share in getattr(item, "department_shares", ())
        ]
        sanitization = _serialize_sanitization(memo)
        serialized_items.append(
            {
                k.NUMERO: index,
                k.ID_ITEM: int(item.id),
                k.NOME: str(item.short_description or ""),
                k.DESCRICAO_COMPLETA: str(item.description or ""),
                k.QUANTIDADE: _decimal_to_simple_str(item.quantity),
                k.UNIDADE: _unit_display_name(str(item.unit)),
                k.CODIGO_UNIDADE: str(item.unit),
                k.SECRETARIA: str(item.requesting_department or ""),
                **({k.QUANTIDADES_POR_SECRETARIA: shares} if shares else {}),
                k.METODO_EFETIVO: _pt_method(getattr(summary, "effective_method", "")),
                k.ORIGEM_METODO: _pt_method_source(getattr(summary, "method_source", "")),
                k.JUSTIFICATIVA_TROCA_METODO: str(
                    getattr(summary, "method_justification", "") or ""
                ),
                k.JUSTIFICATIVA_CONJUNTO: str(getattr(summary, "sample_justification", "") or ""),
                k.CONTAGEM_INICIAL: int(memo.initial_count),
                k.CONTAGEM_RESTANTE: int(memo.remaining_count),
                k.MEDIA: _decimal_to_simple_str(memo.mean),
                k.MEDIANA: _decimal_to_simple_str(memo.median),
                k.MENOR_VALOR: _decimal_to_simple_str(memo.min),
                k.FAIXA_CRITERIO: _serialize_criterion_range(memo),
                **({k.SANEAMENTO: sanitization} if sanitization else {}),
                k.VALOR_UNITARIO_ESTIMADO: _centavo_str(rounded_unit),
                k.VALOR_TOTAL: _centavo_str(item_total),
                k.PRECOS: serialized_prices,
            }
        )

    map_total = round_centavo(map_total)
    core_payload: dict[str, Any] = {
        k.FORMA: CANONICAL_FORM_NAME,
        k.VERSAO_FORMA: CANONICAL_FORM_VERSION if form_version is None else form_version,
        k.PESQUISA_INICIADA_EM: _format_utc_z(started_at),
        k.PESQUISA_ENCERRADA_EM: _format_utc_z(closed_at),
        k.PROCESSO: {
            k.ID: int(procurement.id),
            k.OBJETO: str(procurement.title),
            k.DEMONSTRACAO: bool(procurement.is_demo),
        },
        k.METODOLOGIA: {
            k.METODO: _pt_method(price_survey.estimation_method),
            k.JUSTIFICATIVA: str(price_survey.methodology_justification or ""),
            k.FONTE: PNCP_SOURCE_TEXT,
            **_serialize_criteria(
                getattr(item_summaries[item.id], "effective_method", None) for item in items
            ),
        },
        k.VALOR_TOTAL_MAPA: _centavo_str(map_total),
        k.ITENS: serialized_items,
    }
    return core_payload, map_total, item_totals, item_rounded_units


def _serialize_organization() -> dict[str, Any]:
    k = CANONICAL_KEYS
    if not settings.ORGANIZATION_NAME:
        return {}
    return {
        k.ORGAO_PESQUISA: {
            k.NOME: settings.ORGANIZATION_NAME,
            k.CNPJ: settings.ORGANIZATION_CNPJ,
            k.SETOR: settings.ORGANIZATION_DEPARTMENT,
        }
    }


def compute_calculation_fingerprint(
    *,
    procurement: Any,
    price_survey: Any,
    items: Sequence[Any],
    item_summaries: Mapping[int, Any],
    form_version: int | None = None,
) -> str:
    """Hash calculation data excluding version, salt, issued_at, responsible, and provenance.

    To compare with an issued map, pass the form version of that map: a newer form is not a
    change in the survey.
    """
    core_payload, _, _, _ = _build_calculation_core(
        procurement=procurement,
        price_survey=price_survey,
        items=items,
        item_summaries=item_summaries,
        form_version=form_version,
    )
    core_bytes = serialize_canonical_json(core_payload)
    return hashlib.sha256(core_bytes).hexdigest()


def build_canonical_document(
    *,
    procurement: Any,
    price_survey: Any,
    items: Sequence[Any],
    item_summaries: Mapping[int, Any],
    provenance_by_key: Mapping[tuple[int, Decimal], PriceProvenance],
    version: int,
    issued_at: datetime.datetime,
    research_responsible: str,
    salt: str | None = None,
    options: Iterable[MapOption] = DEFAULT_OPTIONS,
) -> CanonicalDocument:
    """Build canonical UTF-8 quotation map JSON bytes, SHA-256 digest, and fingerprint."""
    k = CANONICAL_KEYS
    resolved_salt = salt if salt is not None else secrets.token_hex(32)
    if len(resolved_salt) != 64 or any(c not in "0123456789abcdef" for c in resolved_salt):
        raise ValueError("Canonical salt must be 64 lowercase hex chars (32 bytes).")

    core_payload, map_total, item_totals, item_rounded_units = _build_calculation_core(
        procurement=procurement,
        price_survey=price_survey,
        items=items,
        item_summaries=item_summaries,
    )
    calculation_fingerprint = hashlib.sha256(serialize_canonical_json(core_payload)).hexdigest()

    # Attach provenance to every price entry in a copy of the core payload.
    full_items: list[dict[str, Any]] = []
    for item, item_dict in zip(items, core_payload[k.ITENS], strict=True):
        memo = item_summaries[item.id].calculation_memo
        full_prices: list[dict[str, Any]] = []
        for entry, price_dict in zip(memo.entries, item_dict[k.PRECOS], strict=True):
            prov = provenance_by_key[(entry.candidate_id, entry.price)]
            full_prices.append({**price_dict, k.PROCEDENCIA: _serialize_provenance(prov)})
        full_items.append({**item_dict, k.PRECOS: full_prices})

    full_payload: dict[str, Any] = {
        **core_payload,
        k.SAL: resolved_salt,
        k.VERSAO: int(version),
        k.EMITIDO_EM: _format_utc_z(issued_at),
        k.RESPONSAVEL: research_responsible.strip(),
        **_serialize_organization(),
        k.APRESENTACAO: option_slugs(options),
        k.ITENS: full_items,
    }

    canonical_bytes = serialize_canonical_json(full_payload)
    canonical_text = canonical_bytes.decode("utf-8")
    canonical_sha256 = hashlib.sha256(canonical_bytes).hexdigest()

    return CanonicalDocument(
        canonical_bytes=canonical_bytes,
        canonical_text=canonical_text,
        canonical_sha256=canonical_sha256,
        calculation_fingerprint=calculation_fingerprint,
        payload=full_payload,
        map_total=map_total,
        item_totals=item_totals,
        item_rounded_units=item_rounded_units,
        salt=resolved_salt,
        issued_at=issued_at.astimezone(datetime.UTC),
    )
