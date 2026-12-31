from __future__ import annotations

from datetime import date
from enum import StrEnum
from typing import assert_never

import httpx
from qdrant_client.http.exceptions import ResponseHandlingException, UnexpectedResponse

from semantic_index.search import IndexOutOfSyncError


class ModelUnavailableError(OSError):
    """Raised when loading the embedding model fails with an OS-level error."""


class SearchOutcome(StrEnum):
    """All possible outcomes of a screening semantic search."""

    FOUND = "found"
    NO_MATCH = "no_match"
    BLANK_DESCRIPTION = "blank_description"
    INDEX_EMPTY = "index_empty"
    WINDOW_NOT_COVERED = "window_not_covered"
    MODEL_UNAVAILABLE = "model_unavailable"
    QDRANT_UNAVAILABLE = "qdrant_unavailable"
    TIMED_OUT = "timed_out"
    FAILED = "failed"
    OUT_OF_SYNC = "out_of_sync"


NOT_A_VERDICT = "Isso não significa que não existam preços"

SEARCHED_PERIOD_TEMPLATE = "compras publicadas no PNCP de {first_day} a {last_day}."

NO_MORE_PAGE_RESULTS_MESSAGE = "Não há mais preços candidatos nesta página."

NO_AWARDED_MATCH_MESSAGE = (
    "Nenhum preço homologado encontrado entre os candidatos mais parecidos. "
    "Desmarque o filtro para ver os preços estimados."
)

NO_MATCH_IN_RANGE_MESSAGE = (
    "Nenhum preço na faixa pedida entre os candidatos mais parecidos. "
    "Aumente a faixa ou apague os valores."
)

NO_AWARDED_MATCH_IN_RANGE_MESSAGE = (
    "Nenhum preço homologado na faixa pedida entre os candidatos mais parecidos. "
    "Aumente a faixa ou desmarque o filtro de homologados."
)

# Some prices are still unknown, so the page cannot say that the range has none.
NO_KNOWN_MATCH_MESSAGE = "Nenhum dos preços já consultados atende ao filtro."

NO_UNIT_MATCH_MESSAGE = (
    "Nenhum preço na unidade pedida entre os candidatos mais parecidos. "
    'Escolha outra unidade ou volte para "Qualquer unidade".'
)

NO_QUANTITY_MATCH_MESSAGE = (
    "Nenhum preço com quantidade na faixa pedida entre os candidatos mais parecidos. "
    "Aumente a faixa ou apague os valores."
)

NO_UNIT_AND_QUANTITY_MATCH_MESSAGE = (
    "Nenhum preço na unidade e na faixa de quantidade pedidas entre os candidatos mais parecidos. "
    "Mude a unidade ou a faixa, ou apague os valores."
)

PNCP_FAILURE_SINGULAR = (
    "Não foi possível consultar o preço homologado de 1 candidato no PNCP agora. "
    "Ele aparece com o preço estimado, que fica fora do cálculo. "
    "Atualize a página em alguns minutos."
)

PNCP_FAILURE_PLURAL = (
    "Não foi possível consultar o preço homologado de {count} candidatos no PNCP agora. "
    "Eles aparecem com o preço estimado, que fica fora do cálculo. "
    "Atualize a página em alguns minutos."
)

# With a filter on the price, a candidate without an answer from PNCP is not on the list.
PNCP_MISSING_SINGULAR = (
    "Falta consultar no PNCP o resultado de 1 candidato. "
    "Se o preço dele atender ao filtro, ele entra nesta lista. "
    "Atualize a página para continuar a consulta."
)

PNCP_MISSING_PLURAL = (
    "Falta consultar no PNCP o resultado de {count} candidatos. "
    "Os que atenderem ao filtro entram nesta lista. "
    "Atualize a página para continuar a consulta."
)

OUTCOME_SENTENCES: dict[SearchOutcome, str] = {
    SearchOutcome.FOUND: "",
    SearchOutcome.NO_MATCH: (
        "Nenhum preço candidato encontrado para este item no período pesquisado."
    ),
    SearchOutcome.BLANK_DESCRIPTION: (
        "O item demandado não tem descrição, então a busca não foi feita. "
        "Preencha a descrição do item e atualize a página."
    ),
    SearchOutcome.INDEX_EMPTY: (
        "Índice de busca semântica vazio: {indexed} de {db_count} itens do banco indexados. "
        "A busca não foi feita. "
        f"{NOT_A_VERDICT}; o índice ainda precisa ser construído."
    ),
    SearchOutcome.WINDOW_NOT_COVERED: (
        "O índice não cobre o período pesquisado (de {window_start} a {window_end}): "
        "ele vai de {index_start} a {index_end}. "
        f"{NOT_A_VERDICT}; o índice precisa ser atualizado."
    ),
    SearchOutcome.MODEL_UNAVAILABLE: (
        "Modelo de busca semântica temporariamente indisponível. "
        "A busca não foi feita. "
        f"{NOT_A_VERDICT}. Atualize a página em alguns minutos; "
        "se continuar, avise o responsável pelo sistema."
    ),
    SearchOutcome.QDRANT_UNAVAILABLE: (
        "Índice de busca semântica temporariamente indisponível. "
        "A busca não foi feita. "
        f"{NOT_A_VERDICT}. Atualize a página em alguns minutos; "
        "se continuar, avise o responsável pelo sistema."
    ),
    SearchOutcome.TIMED_OUT: (
        "A busca demorou demais e foi interrompida. "
        f"{NOT_A_VERDICT}. Atualize a página; se repetir, avise o responsável pelo sistema."
    ),
    SearchOutcome.FAILED: (
        "A busca falhou e não foi concluída. "
        f"{NOT_A_VERDICT}. Atualize a página; se repetir, avise o responsável pelo sistema."
    ),
    SearchOutcome.OUT_OF_SYNC: (
        "O índice de busca está fora de sincronia com o banco: "
        "os itens que ele encontrou não existem mais. "
        f"{NOT_A_VERDICT}; o índice precisa ser refeito."
    ),
}


def get_outcome_notice_level(outcome: SearchOutcome) -> str:
    """Return UI notice level ('none', 'empty_state', 'warning', or 'error') exhaustively."""
    match outcome:
        case SearchOutcome.FOUND:
            return "none"
        case SearchOutcome.NO_MATCH:
            return "empty_state"
        case (
            SearchOutcome.BLANK_DESCRIPTION
            | SearchOutcome.INDEX_EMPTY
            | SearchOutcome.WINDOW_NOT_COVERED
        ):
            return "warning"
        case (
            SearchOutcome.MODEL_UNAVAILABLE
            | SearchOutcome.QDRANT_UNAVAILABLE
            | SearchOutcome.TIMED_OUT
            | SearchOutcome.FAILED
            | SearchOutcome.OUT_OF_SYNC
        ):
            return "error"
        case _:
            assert_never(outcome)


def format_outcome_message(
    outcome: SearchOutcome,
    *,
    indexed: int = 0,
    db_count: int = 0,
    date_window: tuple[date, date] | None = None,
    index_range: tuple[date, date] | None = None,
) -> str:
    """Format the Portuguese user-facing message for a SearchOutcome exhaustively."""
    template = OUTCOME_SENTENCES[outcome]
    match outcome:
        case (
            SearchOutcome.FOUND
            | SearchOutcome.NO_MATCH
            | SearchOutcome.BLANK_DESCRIPTION
            | SearchOutcome.MODEL_UNAVAILABLE
            | SearchOutcome.QDRANT_UNAVAILABLE
            | SearchOutcome.TIMED_OUT
            | SearchOutcome.FAILED
            | SearchOutcome.OUT_OF_SYNC
        ):
            return template
        case SearchOutcome.INDEX_EMPTY:
            return template.format(indexed=indexed, db_count=db_count)
        case SearchOutcome.WINDOW_NOT_COVERED:
            if date_window is None or index_range is None:
                raise ValueError("date_window and index_range are required for WINDOW_NOT_COVERED")
            w_start, w_end = date_window
            i_start, i_end = index_range
            return template.format(
                window_start=f"{w_start:%d/%m/%Y}",
                window_end=f"{w_end:%d/%m/%Y}",
                index_start=f"{i_start:%d/%m/%Y}",
                index_end=f"{i_end:%d/%m/%Y}",
            )
        case _:
            assert_never(outcome)


def format_searched_period(
    date_window: tuple[date, date],
    index_range: tuple[date, date] | None = None,
    *,
    candidate_count: int = 0,
    start_position: int = 1,
    awarded_only: bool = False,
    in_range: bool = False,
    place_label: str = "",
) -> str:
    """One line with the days the list really covers: the search window inside the index range.

    Without a known index range, or when it does not touch the window, the window itself is
    shown and the notice about the index says the rest.
    """
    first_day, last_day = date_window
    if index_range is not None and index_range[0] <= last_day and index_range[1] >= first_day:
        first_day = max(first_day, index_range[0])
        last_day = min(last_day, index_range[1])
    period = SEARCHED_PERIOD_TEMPLATE.format(
        first_day=f"{first_day:%d/%m/%Y}", last_day=f"{last_day:%d/%m/%Y}"
    )
    if place_label:
        period = f"{period} Localidade: {place_label}."
    where = f"na faixa pedida, em {period}" if in_range else f"em {period}"
    if candidate_count == 0:
        return f"C{period[1:]}"
    if start_position > 1:
        end_position = start_position + candidate_count - 1
        if candidate_count == 1:
            noun = "Preço homologado" if awarded_only else "Preço"
            return f"{noun} {start_position} mais parecido, {where}"
        noun = "Preços homologados" if awarded_only else "Preços"
        return f"{noun} {start_position} a {end_position} mais parecidos, {where}"
    if candidate_count == 1:
        if awarded_only:
            return f"O preço homologado mais parecido, {where}"
        return f"O preço mais parecido, {where}"
    if awarded_only:
        return f"Os {candidate_count} preços homologados mais parecidos, {where}"
    return f"Os {candidate_count} preços mais parecidos, {where}"


def format_pncp_failure_notice(count: int, *, filtered: bool = False) -> str:
    """Format the PNCP awarded-price lookup failure notice, or empty string if count <= 0."""
    if count <= 0:
        return ""
    if filtered:
        return PNCP_MISSING_SINGULAR if count == 1 else PNCP_MISSING_PLURAL.format(count=count)
    if count == 1:
        return PNCP_FAILURE_SINGULAR
    return PNCP_FAILURE_PLURAL.format(count=count)


def classify_search_exception(exc: BaseException) -> SearchOutcome:
    """Classify an exception raised during semantic search into a SearchOutcome."""
    if isinstance(exc, IndexOutOfSyncError):
        return SearchOutcome.OUT_OF_SYNC
    if isinstance(exc, ModelUnavailableError):
        return SearchOutcome.MODEL_UNAVAILABLE
    if isinstance(exc, ResponseHandlingException):
        source = getattr(exc, "source", None)
        if isinstance(source, (TimeoutError, httpx.TimeoutException)):
            return SearchOutcome.TIMED_OUT
        if isinstance(source, (UnexpectedResponse, httpx.HTTPStatusError)):
            return SearchOutcome.FAILED
        return SearchOutcome.QDRANT_UNAVAILABLE
    if isinstance(exc, (TimeoutError, httpx.TimeoutException)):
        return SearchOutcome.TIMED_OUT
    if isinstance(exc, (UnexpectedResponse, httpx.HTTPStatusError)):
        return SearchOutcome.FAILED
    if isinstance(exc, (ConnectionError, httpx.TransportError)):
        return SearchOutcome.QDRANT_UNAVAILABLE
    if isinstance(exc, ValueError) and "does not exist" in str(exc).lower():
        return SearchOutcome.INDEX_EMPTY
    return SearchOutcome.FAILED
