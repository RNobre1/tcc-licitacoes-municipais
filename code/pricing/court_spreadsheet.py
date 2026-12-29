"""The spreadsheet that the court of accounts imports (RF41), from one issued quotation map.

It is written from the frozen data of the version, so its values are always the ones of the PDF.
"""

from __future__ import annotations

from collections.abc import Mapping
from decimal import Decimal
from typing import Any

from ingestion.unit_manifest import UNIT_MANIFEST
from pricing.canonical_form import CANONICAL_KEYS
from pricing.xlsx_writer import Cell, write_sheet

COURT_HEADER = (
    "Nº ITEM",
    "DESCRIÇÃO",
    "QUANTIDADE",
    "UNIDADE",
    "CUSTO UNITÁRIO",
    "LOTE",
    "SUBELEMENTO DESPESA",
)
_WIDTHS = (9, 80, 14, 16, 16, 8, 22)
# The survey has no lots, so every item goes in the first one.
_ONLY_LOT = 1

# The court accepts only these units. A few have another name there.
_COURT_CATALOG_UNITS = (
    "A BD CJ CM CM2 CM3 CX D DZ FD FL FR G GL H HOMEM/H J JG K KG KM L LOTE M M2 M3 MG MIN MM MM2 "
    "MM3 MÇ MÊS PAR PC PCT RES SAC SC T UN V VEÍCULO W"
)
_COURT_PROJECT_UNITS = (
    "CALORIA CENTIGRAMA COULOMB CUBA DECIBEL DECIGRAMA DECILITRO DECIMETRO DIARIA DIA_HOMEM "
    "GIGAWATT_HORA GRAU_CELSIUS GRAU_FAHRENHEIT HECTARE HECTOLITRO HECTOMETRO HERTZ HORA_MAQUINA "
    "HORA_TRATOR KILOLITRO KIT KM2 KWH MEGAGRAMA MEGA_HERTZ PARTE_POR_MILHAO PESSOA PORCENTAGEM "
    "QUILOWATT QUILO_HERTZ ROTACAO_POR_MINUTO ROTACAO_POR_SEGUNDO SEGUNDO SEMANA"
)
_OTHER_NAMES = {
    "CAT:CM2": "CENTÍMETRO QUADRADO",
    "CAT:HOMEM/H": "HORA-HOMEM",
    "CAT:KM": "QUILÔMETRO",
    "CAT:MÊS": "MÊS",
    "CAT:SAC": "SACHE",
    "CAT:SC": "SACA",
}
COURT_UNITS: Mapping[str, str] = {
    key: _OTHER_NAMES.get(key, UNIT_MANIFEST[key].display_name)
    for key in (
        *(f"CAT:{code}" for code in _COURT_CATALOG_UNITS.split()),
        *(f"PROJ:{code}" for code in _COURT_PROJECT_UNITS.split()),
    )
}


def _description(item: Mapping[str, Any]) -> str:
    k = CANONICAL_KEYS
    name, description = item[k.NOME].strip(), item[k.DESCRICAO_COMPLETA].strip()
    if not name or description.casefold().startswith(name.casefold()):
        return description
    return f"{name}: {description}"


def units_outside_the_court_list(payload: Mapping[str, Any]) -> list[tuple[str, list[int]]]:
    """Units the court does not have, each with the numbers of its items."""
    k = CANONICAL_KEYS
    outside: dict[str, list[int]] = {}
    for item in payload[k.ITENS]:
        if item[k.CODIGO_UNIDADE] not in COURT_UNITS:
            outside.setdefault(item[k.UNIDADE], []).append(item[k.NUMERO])
    return list(outside.items())


def render_court_spreadsheet(payload: Mapping[str, Any]) -> bytes:
    """One row for each item. The code of the expense stays empty: the person knows it."""
    k = CANONICAL_KEYS
    rows: list[list[Cell]] = [
        [
            item[k.NUMERO],
            _description(item),
            Decimal(item[k.QUANTIDADE]),
            COURT_UNITS.get(item[k.CODIGO_UNIDADE], item[k.UNIDADE]),
            Decimal(item[k.VALOR_UNITARIO_ESTIMADO]),
            _ONLY_LOT,
        ]
        for item in payload[k.ITENS]
    ]
    return write_sheet("Itens", COURT_HEADER, rows, _WIDTHS)
