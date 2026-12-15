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

SEARCHED_PERIOD_TEMPLATE = "Período pesquisado: {window_start} a {window_end} (últimos 12 meses)."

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


def format_searched_period(window_start: date, window_end: date) -> str:
    """Format the mandatory 12-month searched date window line."""
    return SEARCHED_PERIOD_TEMPLATE.format(
        window_start=f"{window_start:%d/%m/%Y}",
        window_end=f"{window_end:%d/%m/%Y}",
    )


def format_pncp_failure_notice(count: int) -> str:
    """Format the PNCP awarded-price lookup failure notice, or empty string if count <= 0."""
    if count <= 0:
        return ""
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
