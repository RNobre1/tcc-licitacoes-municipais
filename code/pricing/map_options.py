"""What the person may leave out of the quotation map, or ask for more.

The regulation asks for the method, the justifications, the prices with their source and the
calculation memo (IN SEGES/ME 65/2021, art. 3), so those are always in the document and are not
here. The attached data is always complete: the choices change the page, not the survey.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum
from typing import Any


class MapOption(StrEnum):
    """Values are the slugs written in the frozen data, in Portuguese and without accents."""

    SUMMARY = "quadro-resumo"
    SHARE = "participacao-no-total"
    VALUE_CHART = "grafico-maiores-itens"
    SPECIFICATION = "especificacao-do-item"
    SUPPLIER = "fornecedor"
    SOURCE_DESCRIPTION = "descricao-de-origem"
    PRICE_CHART = "grafico-precos-do-item"
    PAGE_PER_ITEM = "item-por-pagina"


@dataclass(frozen=True)
class OptionText:
    label: str
    on_by_default: bool = True


OPTION_TEXTS: dict[MapOption, OptionText] = {
    MapOption.SUMMARY: OptionText("Quadro-resumo, com todos os itens numa tabela"),
    MapOption.SHARE: OptionText("Percentual de cada item no valor total"),
    MapOption.VALUE_CHART: OptionText("Gráfico dos itens de maior valor"),
    MapOption.SPECIFICATION: OptionText("Especificação completa de cada item"),
    MapOption.SUPPLIER: OptionText("Fornecedor vencedor de cada preço, com CNPJ"),
    MapOption.SOURCE_DESCRIPTION: OptionText("Descrição de cada preço, como está no PNCP"),
    MapOption.PRICE_CHART: OptionText("Gráfico dos preços de cada item", on_by_default=False),
    MapOption.PAGE_PER_ITEM: OptionText("Cada item em uma página nova", on_by_default=False),
}
DEFAULT_OPTIONS = frozenset(option for option, text in OPTION_TEXTS.items() if text.on_by_default)


def read_options(slugs: Iterable[str]) -> frozenset[MapOption]:
    """Options among the given slugs; what is not an option is ignored."""
    known = {option.value: option for option in MapOption}
    return frozenset(known[slug] for slug in slugs if slug in known)


def option_slugs(options: Iterable[MapOption]) -> list[str]:
    """Slugs in the order of the screen, so equal choices are written equal."""
    chosen = set(options)
    return [option.value for option in MapOption if option in chosen]


def last_options_of(user: Any) -> frozenset[MapOption]:
    """What this person marked in the last map they issued, in any process, or the default."""
    from pricing.canonical_form import CANONICAL_KEYS
    from pricing.models import IssuedQuotationMap

    if not user.is_authenticated:
        return DEFAULT_OPTIONS
    last = (
        IssuedQuotationMap.objects.filter(issued_by=user)
        .order_by("-id")
        .values_list("canonical_text", flat=True)
        .first()
    )
    # Maps issued before the choices existed do not have the key.
    slugs = json.loads(last).get(CANONICAL_KEYS.APRESENTACAO) if last else None
    return DEFAULT_OPTIONS if slugs is None else read_options(slugs)
