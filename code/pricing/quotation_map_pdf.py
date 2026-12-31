"""Quotation map PDF/A-3, built only from the canonical form.

The document and the attached `dados-da-pesquisa.json` come from the same `CanonicalDocument`,
and the PDF never reads the database: the screen and the attachment show the same values.
"""

from __future__ import annotations

import datetime
import io
import logging
import re
import threading
from collections.abc import Mapping
from decimal import (
    ROUND_CEILING,  # rounding-exempt: PDF wording lookup key
    ROUND_DOWN,  # rounding-exempt: PDF wording lookup key
    ROUND_FLOOR,  # rounding-exempt: PDF wording lookup key
    ROUND_HALF_UP,  # rounding-exempt: share of the total, not money
    ROUND_UP,  # rounding-exempt: PDF wording lookup key
    Decimal,
)
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from django.conf import settings
from django.template.loader import render_to_string

from pricing import money
from pricing.canonical_form import (
    CANONICAL_KEYS,
    PT_METHOD,
    PT_METHOD_SOURCE,
    PT_PRICE_STATUS,
    PT_SUPPLIER_KIND,
    CanonicalDocument,
)
from pricing.estimation import (
    SANITIZED_MEAN_MAX_VARIATION,
    CalculationPriceStatus,
    EstimationMethod,
    EstimationMethodSource,
    item_display_places,
)
from pricing.formatting import (
    ORGANIZATION_TIMEZONE,
    ORGANIZATION_TIMEZONE_LABEL,
    format_brazilian_decimal,
    format_percentage,
)
from pricing.issuance import PdfRendererUnavailable
from pricing.map_charts import CHART_SIDE, CHART_WIDTH, price_strip, share_bars
from pricing.map_options import MapOption, read_options
from pricing.models import ESTIMATION_METHOD_CHOICES
from pricing.money import format_estimated_money
from pricing.provenance import SupplierKind
from procurement.models import department_label

ATTACHMENT_NAME = "dados-da-pesquisa.json"
PDF_VARIANT = "pdf/a-3u"
TEMPLATE_NAME = "pricing/quotation_map_pdf.html"
FONT_DIR = Path(settings.BASE_DIR, "static", "vendor", "atkinson-hyperlegible-next")
TITLE = "Mapa de cotação da pesquisa de preços"
FAILED_FONT_RE = re.compile(r"Failed to load font at '([^']+)'")
NOT_INFORMED = "não informada"
TITLE_LENGTH = 90
PRICES_IN_A_PAGE = 3
DEMONSTRATION_BANNER = "DEMONSTRAÇÃO: sem valor administrativo"
_ROUNDING_NOTE = (
    "O valor unitário estimado é {how}, e o valor total do item é esse valor multiplicado pela "
    "quantidade. Os valores exatos constam do arquivo de dados anexado."
)
_ROUNDING_WORDING_BY_RULE: Mapping[str, str] = {
    ROUND_DOWN: "truncado no centavo",  # rounding-exempt: wording keyed by the rule
    ROUND_FLOOR: "truncado no centavo",  # rounding-exempt: wording keyed by the rule
    ROUND_UP: "arredondado para cima, ao centavo",  # rounding-exempt: wording keyed by the rule
    ROUND_CEILING: "arredondado para cima, ao centavo",  # rounding-exempt: wording by the rule
}
_DEFAULT_ROUNDING_WORDING = "arredondado ao centavo mais próximo"
LEGAL_BASIS = (
    "Pesquisa de preços realizada com base na Instrução Normativa SEGES/ME nº 65, de 7 de julho "
    "de 2021, e na Lei nº 14.133, de 1º de abril de 2021."
)


def rounding_note_for_rule(rule: str | None = None) -> str:
    """Return the Portuguese rounding note matching the active estimate rounding rule."""
    active_rule = money.ESTIMATE_ROUNDING if rule is None else rule
    how = _ROUNDING_WORDING_BY_RULE.get(active_rule, _DEFAULT_ROUNDING_WORDING)
    return _ROUNDING_NOTE.format(how=how)


# Wording of the screen for each price situation, keyed by the status enum so a new status
# fails the type check until it gets a sentence here.
_SITUATION_WORDING: Mapping[CalculationPriceStatus, str] = {
    CalculationPriceStatus.USED: "Usado no cálculo",
    CalculationPriceStatus.DISCARDED: "Descartado: fora da faixa do critério",
    CalculationPriceStatus.FLAGGED: "Sinalizado: possível discrepante",
    CalculationPriceStatus.MANUALLY_DISREGARDED: "Desconsiderado pela servidora",
}
_METHOD_SOURCE_WORDING: Mapping[EstimationMethodSource, str] = {
    EstimationMethodSource.SURVEY: "método da pesquisa",
    EstimationMethodSource.ITEM: "método deste item",
}
# What the supplier cell says when there is no company to name.
_SUPPLIER_WORDING: Mapping[SupplierKind, str] = {
    SupplierKind.COMPANY: "",
    SupplierKind.NATURAL_PERSON: "Pessoa física, identificada no registro do PNCP",
    SupplierKind.FOREIGN: "Fornecedor estrangeiro, identificado no registro do PNCP",
    SupplierKind.NOT_INFORMED: "não informado no registro",
}
# The canonical form stores Portuguese slugs; these tables are read from the same enums.
_SITUATION_BY_SLUG = {PT_PRICE_STATUS[status]: text for status, text in _SITUATION_WORDING.items()}
_METHOD_BY_SLUG = {
    PT_METHOD[EstimationMethod(value)]: label for value, label in ESTIMATION_METHOD_CHOICES
}
_METHOD_SOURCE_BY_SLUG = {
    PT_METHOD_SOURCE[source]: text for source, text in _METHOD_SOURCE_WORDING.items()
}
# How the document names each method and says how the value is reached. A new method fails the
# type check, and then the test of this file, until it gets its text here.
_METHOD_NAME: Mapping[EstimationMethod, str] = {
    EstimationMethod.MEAN: "média aritmética dos preços obtidos",
    EstimationMethod.MEDIAN: "mediana dos preços obtidos",
    EstimationMethod.MIN: "menor dos preços obtidos",
    EstimationMethod.SANITIZED_MEAN: "média saneada dos preços obtidos",
}
_METHOD_EXPLANATION: Mapping[EstimationMethod, str] = {
    EstimationMethod.MEAN: (
        "O valor estimado é a soma dos preços que ficaram no cálculo do item, dividida pela "
        "quantidade deles."
    ),
    EstimationMethod.MEDIAN: (
        "Os preços que ficaram no cálculo do item são postos em ordem crescente. O valor "
        "estimado é o preço do meio ou, com quantidade par de preços, a média dos dois do meio."
    ),
    EstimationMethod.MIN: ("O valor estimado é o menor dos preços que ficaram no cálculo do item."),
    # The two numbers come from the frozen criterion.
    EstimationMethod.SANITIZED_MEAN: (
        "Calculam-se a média aritmética dos preços do item, o desvio-padrão da amostra e o "
        "coeficiente de variação, que é o desvio-padrão dividido pela média. Com coeficiente de "
        "até {limit}%, a amostra é homogênea, e nenhum preço é retirado. Acima de {limit}%, o "
        "limite superior é a média mais {deviations}, e o limite inferior é a média menos "
        "{deviations}. O preço mais distante da média é retirado, se estiver fora desses limites; "
        "entre dois igualmente distantes, sai o maior. O cálculo se repete com os preços "
        "restantes, até que o coeficiente fique em {limit}% ou menos ou que nenhum preço esteja "
        "fora dos limites. O valor estimado é a média dos preços que ficaram. A memória do "
        "cálculo de cada item mostra as etapas e os preços retirados."
    ),
}
_METHOD_BY_CANONICAL_SLUG = {slug: method for method, slug in PT_METHOD.items()}
_SANITIZED_REMOVAL_WORDING = "Retirado: fora dos limites da média saneada"
_SUPPLIER_NOTE_BY_SLUG = {PT_SUPPLIER_KIND[kind]: text for kind, text in _SUPPLIER_WORDING.items()}


# WeasyPrint logs through one shared logger, which this module changes for each render. Two renders
# at once would save and restore each other's settings, and the logger could stay muted. The lock
# covers only the WeasyPrint call, which reads no database: the issuance transaction that calls
# the render keeps its row locks, and nothing here waits on them.
_WEASYPRINT_LOCK = threading.Lock()


class _FontLoadWatch(logging.Handler):
    """Collects the names of the font files WeasyPrint could not load.

    WeasyPrint logs each failed @font-face at DEBUG level with its URL; only the file name is kept.
    """

    def __init__(self) -> None:
        super().__init__(level=logging.DEBUG)
        self.names: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        match = FAILED_FONT_RE.search(record.getMessage())
        if match:
            self.names.append(Path(urlparse(match.group(1)).path).name)


def download_stem(procurement_id: int, version: int) -> str:
    """Neutral base name of a quotation map version; its files add their own extension."""
    return f"mapa-de-cotacao-{procurement_id}-v{version}"


def data_file_name(procurement_id: int, version: int) -> str:
    """Name of the canonical data file as downloaded."""
    return download_stem(procurement_id, version) + ".json"


def stamp_file_name(procurement_id: int, version: int) -> str:
    """Name of the stamp: the data file name plus .ots, which the official client looks for."""
    return data_file_name(procurement_id, version) + ".ots"


def _parse_utc(value: str | None) -> datetime.datetime | None:
    return None if value is None else datetime.datetime.fromisoformat(value)


def _money(value: str | None) -> str:
    return NOT_INFORMED if value is None else f"R$ {format_brazilian_decimal(value, min_places=2)}"


def _estimated_money(value: str | None) -> str:
    if value is None:
        return NOT_INFORMED
    return f"R$ {format_estimated_money(Decimal(value))}"


def _money_at(value: str | None, places: int) -> str:
    """Money with exactly `places` decimals, following `money.ESTIMATE_ROUNDING`."""
    if value is None:
        return NOT_INFORMED
    rounded = Decimal(value).quantize(  # rounding-exempt: follows money.ESTIMATE_ROUNDING
        Decimal(1).scaleb(-places),
        rounding=money.ESTIMATE_ROUNDING,
    )
    return f"R$ {format_brazilian_decimal(rounded, min_places=places)}"


def _number(value: str | None) -> str:
    return NOT_INFORMED if value is None else format_brazilian_decimal(value, min_places=0)


def _text(value: str | None) -> str:
    return value if value else "—"


def _wording(value: str | None, table: Mapping[str, str]) -> str:
    """Screen wording for a canonical slug; an empty slug means the value was never set."""
    return table[value] if value else NOT_INFORMED


def _cnpj(digits: str) -> str:
    if len(digits) != 14 or not digits.isalnum():
        return digits
    return f"{digits[:2]}.{digits[2:5]}.{digits[5:8]}/{digits[8:12]}-{digits[12:]}"


def _date_br(value: str | None) -> str:
    if not value:
        return NOT_INFORMED
    return datetime.date.fromisoformat(value).strftime("%d/%m/%Y")


def _instant_br(value: datetime.datetime | None) -> str:
    """Date and clock time in the organization's timezone; the header states the zone."""
    if value is None:
        return NOT_INFORMED
    local = value.astimezone(ORGANIZATION_TIMEZONE)
    return f"{local:%d/%m/%Y}, às {local:%Hh%M}"


def _timezone_note(instant: datetime.datetime) -> str:
    hours = int(instant.astimezone(ORGANIZATION_TIMEZONE).utcoffset().total_seconds() // 3600)
    sign = "−" if hours < 0 else "+"
    return f"Datas e horas na {ORGANIZATION_TIMEZONE_LABEL}, UTC{sign}{abs(hours)}"


def _capitalized(value: str) -> str:
    """Capital first letter for display only; the canonical text keeps the stored wording."""
    return value[:1].upper() + value[1:]


def _criterion_number(value: Any) -> str:
    return format_brazilian_decimal(str(value), min_places=0)


def _criterion_sentence(criterion: dict[str, Any], *, for_some_items: bool = False) -> str:
    """The criterion of the methods other than the sanitized mean, which has its own."""
    k = CANONICAL_KEYS
    fewest = int(criterion[k.MINIMO_TRIAGEM_DISCREPANCIA])
    enough = int(criterion[k.MINIMO_DESCARTE_AUTOMATICO])
    return (
        ("Critério dos itens que não usam a média saneada: é" if for_some_items else "É")
        + " discrepante o preço que se afasta da mediana do item mais de "
        f"{_criterion_number(criterion[k.LIMIAR_DESVIO])} vezes o desvio absoluto mediano, medido "
        f"no logaritmo dos preços (constante {_criterion_number(criterion[k.CONSTANTE_ESCALA])}, "
        f"com piso de escala {_criterion_number(criterion[k.PISO_ESCALA])}). Com {enough} preços "
        f"ou mais, ele é retirado do cálculo. De {fewest} a {enough - 1} preços, ele é "
        "sinalizado, e a retirada depende de justificativa do responsável pela pesquisa."
    )


def _method_text(slug: str, methodology: dict[str, Any]) -> dict[str, str]:
    """Name and explanation of a method, with the numbers of the criterion frozen in the map."""
    k = CANONICAL_KEYS
    method = _METHOD_BY_CANONICAL_SLUG[slug]
    explanation = _METHOD_EXPLANATION[method]
    if method == EstimationMethod.SANITIZED_MEAN:
        criterion = methodology[k.CRITERIO_MEDIA_SANEADA]
        count = int(criterion[k.LIMIAR_DESVIO])
        explanation = explanation.format(
            limit=_criterion_number(Decimal(criterion[k.COEFICIENTE_VARIACAO_MAXIMO]) * 100),
            deviations="um desvio-padrão" if count == 1 else f"{count} desvios-padrão",
        )
    return {"name": _METHOD_NAME[method], "explanation": explanation}


def _methods_used(payload: dict[str, Any]) -> list[dict[str, str]]:
    """The method of the survey first, and then the ones that only some items use."""
    k = CANONICAL_KEYS
    methodology = payload[k.METODOLOGIA]
    items_by_method: dict[str, list[str]] = {}
    for item in payload[k.ITENS]:
        items_by_method.setdefault(item[k.METODO_EFETIVO], []).append(str(item[k.NUMERO]))
    texts = []
    survey_slug = methodology[k.METODO]
    if survey_slug in items_by_method:
        items_by_method.pop(survey_slug)
        texts.append(
            {"label": "Método estatístico aplicado", **_method_text(survey_slug, methodology)}
        )
    elif survey_slug:
        texts.append(
            {
                "label": "Método da pesquisa",
                "name": _METHOD_NAME[_METHOD_BY_CANONICAL_SLUG[survey_slug]],
                "explanation": "Todos os itens usam outro método, indicado abaixo.",
            }
        )
    for slug, numbers in items_by_method.items():
        label = f"Item {numbers[0]}" if len(numbers) == 1 else f"Itens {_joined(numbers)}"
        texts.append({"label": label, **_method_text(slug, methodology)})
    return texts


def _joined(words: list[str]) -> str:
    return f"{', '.join(words[:-1])} e {words[-1]}"


def _step_rows(item: dict[str, Any], places: int) -> list[dict[str, Any]]:
    """The steps of the sanitized mean, one row each."""
    k = CANONICAL_KEYS
    price_by_id = {entry[k.ID_CANDIDATO]: entry[k.PRECO_CALCULO] for entry in item[k.PRECOS]}
    rows = []
    for number, step in enumerate(item.get(k.SANEAMENTO, ()), start=1):
        mean, deviation = Decimal(step[k.MEDIA]), Decimal(step[k.DESVIO_PADRAO])
        removed = step[k.ID_CANDIDATO_RETIRADO]
        rows.append(
            {
                "number": number,
                "count": step[k.CONTAGEM_PRECOS],
                "mean": _money_at(str(mean), places),
                "deviation": _money_at(str(deviation), places),
                "variation": format_percentage(
                    Decimal(step[k.COEFICIENTE_VARIACAO]), limit=SANITIZED_MEAN_MAX_VARIATION
                ),
                "lower": _money_at(step[k.LIMITE_INFERIOR_EXIBICAO], places),
                "upper": _money_at(step[k.LIMITE_SUPERIOR_EXIBICAO], places),
                "removed": "nenhum" if removed is None else _money(price_by_id[removed]),
            }
        )
    return rows


def _price_row(entry: dict[str, Any], *, sanitized: bool = False) -> dict[str, Any]:
    k = CANONICAL_KEYS
    prov = entry[k.PROCEDENCIA]
    supplier = prov[k.FORNECEDOR]
    return {
        "agency": prov[k.ORGAO],
        "agency_cnpj": _cnpj(prov[k.CNPJ_ORGAO]),
        "buying_unit": prov[k.UNIDADE_COMPRADORA],
        "municipality": prov[k.MUNICIPIO],
        "state": prov[k.UF],
        "supplier_name": supplier[k.NOME],
        "supplier_cnpj": _cnpj(supplier[k.CNPJ]),
        "supplier_note": _SUPPLIER_NOTE_BY_SLUG[supplier[k.TIPO]],
        "control_number": prov[k.NUMERO_CONTROLE_PNCP],
        "item_number": prov[k.NUMERO_ITEM],
        "result_sequence": prov[k.SEQUENCIAL_RESULTADO],
        "result_date": _date_br(prov[k.DATA_RESULTADO]),
        "modality": prov[k.MODALIDADE],
        "source_description": prov[k.DESCRICAO_ORIGEM],
        "source_unit": prov[k.UNIDADE_ORIGEM],
        "source_quantity": _number(prov[k.QUANTIDADE_ORIGEM]),
        "price": _money(entry[k.PRECO_CALCULO]),
        "situation": _SANITIZED_REMOVAL_WORDING
        if sanitized and entry[k.SITUACAO] == PT_PRICE_STATUS[CalculationPriceStatus.DISCARDED]
        else _wording(entry[k.SITUACAO], _SITUATION_BY_SLUG),
        "disregard_justification": entry[k.JUSTIFICATIVA_DESCONSIDERACAO] or None,
        "equivalent_unit": entry.get(k.UNIDADE_EQUIVALENTE) or None,
        "unit_justification": entry.get(k.JUSTIFICATIVA_UNIDADE) or None,
        "portal_address": prov[k.ENDERECO_PORTAL],
        "consulted_at": _instant_br(_parse_utc(prov[k.CONSULTADO_EM])),
    }


def _title_of(item: dict[str, Any], options: frozenset[MapOption]) -> str:
    """Name of the item, cut at a word only when the whole specification comes right below."""
    k = CANONICAL_KEYS
    name = item[k.NOME] or item[k.DESCRICAO_COMPLETA]
    if MapOption.SPECIFICATION not in options or len(name) <= TITLE_LENGTH:
        return name
    return name[: TITLE_LENGTH + 1].rsplit(" ", 1)[0][:TITLE_LENGTH].rstrip(" ,;:.—–-") + "…"


def _share(value: Decimal, total: Decimal) -> str:
    """Part of the total with one decimal; a part too small to show is said to be so."""
    if total <= 0:
        return "—"
    percentage = (value / total * 100).quantize(  # rounding-exempt: share of the total, not money
        Decimal("0.1"),
        rounding=ROUND_HALF_UP,  # rounding-exempt: share of the total, not money
    )
    if value > 0 and percentage == 0:
        return "menos de 0,1%"
    if value < total and percentage == 100:
        return "mais de 99,9%"
    return f"{format_brazilian_decimal(percentage, min_places=1)}%"


def _price_chart(item: dict[str, Any]) -> dict[str, Any] | None:
    k = CANONICAL_KEYS
    out = {
        PT_PRICE_STATUS[CalculationPriceStatus.DISCARDED],
        PT_PRICE_STATUS[CalculationPriceStatus.MANUALLY_DISREGARDED],
    }
    points = [
        (Decimal(entry[k.PRECO_CALCULO]), entry[k.SITUACAO] not in out) for entry in item[k.PRECOS]
    ]
    strip = price_strip(points, Decimal(item[k.VALOR_UNITARIO_ESTIMADO]))
    if strip is None:
        return None
    lowest, highest = min(points)[0], max(points)[0]
    return {
        "strip": strip,
        "width": CHART_WIDTH,
        "low_x": CHART_SIDE,
        "high_x": CHART_WIDTH - CHART_SIDE,
        "lowest": _money(str(lowest)),
        "highest": _money(str(highest)),
        "some_left": any(not used for _, used in points),
    }


def _item_view(
    item: dict[str, Any], options: frozenset[MapOption], total: Decimal
) -> dict[str, Any]:
    k = CANONICAL_KEYS
    band = item[k.FAIXA_CRITERIO]
    places = item_display_places(Decimal(entry[k.PRECO_CALCULO]) for entry in item[k.PRECOS])
    sanitized = item[k.METODO_EFETIVO] == PT_METHOD[EstimationMethod.SANITIZED_MEAN]
    return {
        "number": item[k.NUMERO],
        "name": _title_of(item, options),
        "description": item[k.DESCRICAO_COMPLETA],
        "quantity": _number(item[k.QUANTIDADE]),
        "unit": item[k.UNIDADE],
        "department_shares": "; ".join(
            f"{department_label(share[k.SECRETARIA])}: {_number(share[k.QUANTIDADE])}"
            for share in item.get(k.QUANTIDADES_POR_SECRETARIA, ())
        ),
        "estimated_unit_value": _estimated_money(item[k.VALOR_UNITARIO_ESTIMADO]),
        "total_value": _estimated_money(item[k.VALOR_TOTAL]),
        "prices": [_price_row(entry, sanitized=sanitized) for entry in item[k.PRECOS]],
        "sanitized": sanitized,
        "steps": _step_rows(item, places),
        # The summary has a column for it; without the summary, it goes with the item.
        "share": _share(Decimal(item[k.VALOR_TOTAL]), total)
        if total > 0 and MapOption.SHARE in options and MapOption.SUMMARY not in options
        else "",
        # Kept whole, an item that does not fit in a page would leave the one before it blank.
        "fits_in_a_page": len(item[k.PRECOS]) <= PRICES_IN_A_PAGE,
        "price_chart": _price_chart(item) if MapOption.PRICE_CHART in options else None,
        "count_screening": item[k.CONTAGEM_INICIAL],
        "count_calculation": item[k.CONTAGEM_RESTANTE],
        "mean": _money_at(item[k.MEDIA], places),
        "median": _money_at(item[k.MEDIANA], places),
        "min_value": _money_at(item[k.MENOR_VALOR], places),
        "method": _wording(item[k.METODO_EFETIVO], _METHOD_BY_SLUG),
        "method_source": _wording(item[k.ORIGEM_METODO], _METHOD_SOURCE_BY_SLUG),
        "method_change_justification": _text(item[k.JUSTIFICATIVA_TROCA_METODO]),
        "set_justification": _text(item[k.JUSTIFICATIVA_CONJUNTO]),
        # With few prices there is no criterion, and so no band.
        "has_band": band is not None,
        "band_lower": _money_at(band[k.INFERIOR_EXIBICAO], places) if band else NOT_INFORMED,
        "band_upper": _money_at(band[k.SUPERIOR_EXIBICAO], places) if band else NOT_INFORMED,
    }


def build_pdf_context(document: CanonicalDocument, *, font_urls: dict[str, str]) -> dict[str, Any]:
    """Turn the canonical payload into display strings. No database access here."""
    k = CANONICAL_KEYS
    payload = document.payload
    procurement = payload[k.PROCESSO]
    methodology = payload[k.METODOLOGIA]
    criterion = methodology.get(k.CRITERIO_DISCREPANCIA)
    version = payload[k.VERSAO]
    short_digest = document.canonical_sha256[:12]
    stamp_name = stamp_file_name(procurement[k.ID], version)
    options = read_options(payload[k.APRESENTACAO])
    total = Decimal(payload[k.VALOR_TOTAL_MAPA])
    bars = []
    if MapOption.VALUE_CHART in options:
        bars = [
            {"label": bar.label, "width": bar.width, "share": _share(bar.value, total)}
            for bar in share_bars(
                [
                    (f"{item[k.NUMERO]}. {_title_of(item, options)}", Decimal(item[k.VALOR_TOTAL]))
                    for item in payload[k.ITENS]
                ]
            )
        ]
    organization = payload.get(k.ORGAO_PESQUISA)
    # The sections after the methodology depend on the choices, and so do their numbers.
    items_section = 3 if MapOption.SUMMARY in options or bars else 2
    return {
        "shows": {option.name.lower(): option in options for option in MapOption},
        "organization": {
            "name": organization[k.NOME],
            "cnpj": _cnpj(organization[k.CNPJ]),
            "department": organization[k.SETOR],
        }
        if organization
        else None,
        "value_bars": bars,
        "items_section": items_section,
        "price_columns": 6
        + (MapOption.SUPPLIER in options)
        + (MapOption.SOURCE_DESCRIPTION in options),
        "last_section": items_section + 1,
        **font_urls,
        "title": TITLE,
        "system_name": settings.SYSTEM_NAME,
        "procurement_object": procurement[k.OBJETO],
        "demonstration": procurement[k.DEMONSTRACAO],
        "banner": DEMONSTRATION_BANNER,
        "footer": f"Emitido pelo sistema {settings.SYSTEM_NAME}. Versão {version}. "
        f"SHA-256 {short_digest}",
        "version": version,
        "timezone_note": _timezone_note(document.issued_at),
        "issued_at": _instant_br(document.issued_at),
        "survey_started_at": _instant_br(_parse_utc(payload[k.PESQUISA_INICIADA_EM])),
        "survey_closed_at": _instant_br(_parse_utc(payload[k.PESQUISA_ENCERRADA_EM])),
        "responsible": payload[k.RESPONSAVEL],
        "legal_basis": LEGAL_BASIS,
        "methods": _methods_used(payload),
        "justification": _text(methodology[k.JUSTIFICATIVA]),
        "source": _capitalized(methodology[k.FONTE]),
        "criterion_explanation": _criterion_sentence(
            criterion, for_some_items=k.CRITERIO_MEDIA_SANEADA in methodology
        )
        if criterion
        else "",
        "rounding_note": rounding_note_for_rule(),
        "summary": [
            {
                "number": item[k.NUMERO],
                "item_name": _title_of(item, options),
                "share": _share(Decimal(item[k.VALOR_TOTAL]), total),
                "quantity": _number(item[k.QUANTIDADE]),
                "unit": item[k.UNIDADE],
                "prices_in_calculation": item[k.CONTAGEM_RESTANTE],
                "unit_value": _estimated_money(item[k.VALOR_UNITARIO_ESTIMADO]),
                "total_value": _estimated_money(item[k.VALOR_TOTAL]),
            }
            for item in payload[k.ITENS]
        ],
        "map_total": _estimated_money(payload[k.VALOR_TOTAL_MAPA]),
        "items": [_item_view(item, options, total) for item in payload[k.ITENS]],
        "sha256": document.canonical_sha256,
        "form": payload[k.FORMA],
        "form_version": payload[k.VERSAO_FORMA],
        "attachment_name": ATTACHMENT_NAME,
        "stamp_name": stamp_name,
        "signing_enabled": settings.QUOTATION_MAP_SIGNING_ENABLED,
    }


def render_quotation_map_pdf(
    document: CanonicalDocument,
    *,
    fetcher: Any = None,
) -> bytes:
    """Render the PDF/A-3u with the canonical JSON attached as `Data`."""
    # WeasyPrint loads Pango when imported; keep that out of the module import so a missing
    # library refuses the issuance instead of breaking the rest of the application.
    try:
        from weasyprint import HTML, Attachment
    except (ImportError, OSError) as exc:
        raise PdfRendererUnavailable(
            f"WeasyPrint library unavailable: {type(exc).__name__}"
        ) from exc

    from pricing.quotation_map_fetcher import BundledFontFetcher

    if fetcher is None:
        fetcher = BundledFontFetcher(FONT_DIR)
    font_urls = {
        "font_regular": (FONT_DIR / "AtkinsonHyperlegibleNext-Regular.woff2").as_uri(),
        "font_bold": (FONT_DIR / "AtkinsonHyperlegibleNext-Bold.woff2").as_uri(),
    }
    context = build_pdf_context(document, font_urls=font_urls)
    html = render_to_string(TEMPLATE_NAME, context)
    attachment = Attachment(
        file_obj=io.BytesIO(document.canonical_bytes),
        name=ATTACHMENT_NAME,
        description=f"Dados da pesquisa, forma {document.payload[CANONICAL_KEYS.FORMA]}",
        relationship="Data",
    )
    watch = _FontLoadWatch()
    weasyprint_logger = logging.getLogger("weasyprint")
    with _WEASYPRINT_LOCK:
        previous_level, previous_propagate = weasyprint_logger.level, weasyprint_logger.propagate
        weasyprint_logger.addHandler(watch)
        weasyprint_logger.setLevel(logging.DEBUG)
        weasyprint_logger.propagate = False
        try:
            pdf = HTML(string=html, url_fetcher=fetcher).write_pdf(
                attachments=[attachment],
                pdf_variant=PDF_VARIANT,
            )
        finally:
            weasyprint_logger.removeHandler(watch)
            weasyprint_logger.setLevel(previous_level)
            weasyprint_logger.propagate = previous_propagate
    # A font that does not load would be replaced by a system face without any error: refuse.
    if watch.names:
        details = ", ".join(
            f"font {'missing' if not (FONT_DIR / name).is_file() else 'unreadable'}: {name}"
            for name in sorted(set(watch.names))
        )
        raise PdfRendererUnavailable(details)
    return pdf
