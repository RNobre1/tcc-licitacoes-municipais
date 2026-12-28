"""Zero candidates on the screening page: which cause does the procurement officer see?

Investigation of the search that came back empty (plan item of 10/12). The page used to
show the same sentence, "Nenhum preço candidato encontrado.", for a search that found
nothing and for a search that never ran. A procurement officer who reads that sentence
concludes "there is no price" when the cause may be technical.

Every test drives the real screening view, the real ``default_search_function``, the real
``semantic_search`` and the real ``get_corpus_info``. Fakes stand only at the boundaries:

* the Qdrant client (``semantic_index.get_qdrant_client``),
* the embedding model (``views._EMBEDDING_MODEL``),
* PostgreSQL hydration (``PublicItem.objects``),
* the PNCP lookup (``views.fetch_item_results_network``).

No database, no network, no model download, no real procurement data.

Wording. The three notices that already exist keep their current wording. The others are
the proposal of the investigation report (section "O que a tela deve dizer"); they are
pinned once, in the constants below, so that approving different wording is a one-place
edit. Rule that does not depend on wording: the sentence that says no candidate exists is a
claim of fact and may appear only when the search really ran and really found nothing.
"""

import dataclasses
import datetime
import logging
import threading
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock

import httpx
import pytest
from django.core.cache import cache
from django.db import OperationalError
from django.urls import reverse
from qdrant_client import models as qmodels
from qdrant_client.http.exceptions import ResponseHandlingException

from ingestion.models import PublicItem
from pricing import views
from pricing.search_outcome import (
    NOT_A_VERDICT,
    OUTCOME_SENTENCES,
    PNCP_FAILURE_PLURAL,
    SEARCHED_PERIOD_TEMPLATE,
    SearchOutcome,
    format_outcome_message,
    format_pncp_failure_notice,
)
from procurement.demo_data import get_item
from procurement.models import RequestedItem as ModelRequestedItem
from tests.fake_embedding_model import FakeEmbeddingModel

DB_ITEMS_COUNT = 10


def _window() -> tuple[datetime.date, datetime.date]:
    return views.get_screening_date_window()


# --- What the page says (single source: pricing.search_outcome) ----------------------------

NONE_FOUND = OUTCOME_SENTENCES[SearchOutcome.NO_MATCH]
NONE_FOUND_CLAIM = NONE_FOUND.split(" para este item", 1)[0]

QDRANT_DOWN = OUTCOME_SENTENCES[SearchOutcome.QDRANT_UNAVAILABLE]
MODEL_DOWN = OUTCOME_SENTENCES[SearchOutcome.MODEL_UNAVAILABLE]
INDEX_EMPTY = format_outcome_message(SearchOutcome.INDEX_EMPTY, indexed=0, db_count=DB_ITEMS_COUNT)
SEARCH_TIMED_OUT = OUTCOME_SENTENCES[SearchOutcome.TIMED_OUT]
SEARCH_FAILED = OUTCOME_SENTENCES[SearchOutcome.FAILED]
INDEX_OUT_OF_SYNC = OUTCOME_SENTENCES[SearchOutcome.OUT_OF_SYNC]
WINDOW_NOT_COVERED = format_outcome_message(
    SearchOutcome.WINDOW_NOT_COVERED,
    date_window=_window(),
    index_range=(datetime.date(2024, 1, 1), datetime.date(2025, 6, 30)),
)
BLANK_DESCRIPTION = OUTCOME_SENTENCES[SearchOutcome.BLANK_DESCRIPTION]
PRICE_LOOKUP_FAILED = format_pncp_failure_notice(2)
SEARCHED_PERIOD = SEARCHED_PERIOD_TEMPLATE.split("{", 1)[0].removeprefix("c")

ALL_FAILURE_NOTICES = (
    QDRANT_DOWN,
    MODEL_DOWN,
    OUTCOME_SENTENCES[SearchOutcome.INDEX_EMPTY].split("{", 1)[0],
    SEARCH_TIMED_OUT,
    SEARCH_FAILED,
    INDEX_OUT_OF_SYNC,
    OUTCOME_SENTENCES[SearchOutcome.WINDOW_NOT_COVERED].split("{", 1)[0],
    BLANK_DESCRIPTION,
    PNCP_FAILURE_PLURAL.split("{", 1)[0],
)


# --- Boundaries ----------------------------------------------------------------------------


def _synthetic_item(pk: int, *, awarded: str | None = "25.50") -> PublicItem:
    """An unsaved PublicItem: exercises the real code without touching PostgreSQL."""
    return PublicItem(
        id=pk,
        cnpj="00000000000007",
        year=2026,
        purchase_sequence=42,
        item_number=pk - 1000,
        description=f"Papel A4 sintético {pk}",
        unit="pacote",
        quantity=Decimal("100"),
        agency_name="Prefeitura Fictícia",
        published_on=_window()[1] - datetime.timedelta(days=2),
        awarded_unit_price=Decimal(awarded) if awarded is not None else None,
        estimated_unit_price=Decimal("30.00"),
        secret_budget=False,
    )


def _qdrant(
    *,
    exists: bool = True,
    count: int = DB_ITEMS_COUNT,
    covers: tuple[datetime.date, datetime.date] | None = None,
    point_ids: tuple[int, ...] = (),
) -> MagicMock:
    """A Qdrant client that is healthy, complete over the window, and finds ``point_ids``."""
    first, last = covers or (_window()[0], _window()[1] - datetime.timedelta(days=1))
    client = MagicMock(name="qdrant")
    client.collection_exists.return_value = exists
    client.count.return_value = SimpleNamespace(count=count)

    def scroll(**kwargs):
        ascending = kwargs["order_by"].direction == qmodels.Direction.ASC
        day = first if ascending else last
        return ([SimpleNamespace(id=1, payload={"published_on": day.isoformat()})], None)

    client.scroll.side_effect = scroll
    client.query_points.return_value = SimpleNamespace(
        points=[SimpleNamespace(id=pk, score=0.9 - i / 100) for i, pk in enumerate(point_ids)]
    )
    return client


def _refused() -> ResponseHandlingException:
    return ResponseHandlingException(httpx.ConnectError("connection refused"))


def _timed_out() -> ResponseHandlingException:
    return ResponseHandlingException(httpx.ReadTimeout("timed out"))


class Env:
    """The four boundaries of one screening request, healthy until a scenario breaks one."""

    def __init__(self, monkeypatch, client):
        self.monkeypatch = monkeypatch
        self.client = client
        self.model = FakeEmbeddingModel()
        self.qdrant = _qdrant()
        self.postgres: dict[int, PublicItem] = {}
        self.postgres_error: Exception | None = None
        self.model_loader_error: Exception | None = None
        demo_item = get_item(1)
        self.item = ModelRequestedItem(
            id=demo_item.id,
            short_description="",
            description=demo_item.description,
            quantity=demo_item.quantity,
            unit=demo_item.unit,
            requesting_department=demo_item.requesting_department,
        )

    def warm_corpus_cache(self) -> None:
        """A healthy page view a moment ago: the 5-minute corpus cache is full."""
        views.get_corpus_info(client=self.qdrant, model=self.model)

    def serve(self, *pks: int, awarded: str | None = "25.50") -> None:
        """Qdrant finds these points and PostgreSQL knows the matching items."""
        self.qdrant.query_points.return_value = SimpleNamespace(
            points=[SimpleNamespace(id=pk, score=0.9 - i / 100) for i, pk in enumerate(pks)]
        )
        self.postgres = {pk: _synthetic_item(pk, awarded=awarded) for pk in pks}

    def open_page(self) -> str:
        postgres = self.postgres

        def filter_(*, pk__in):
            if self.postgres_error is not None:
                raise self.postgres_error
            return [postgres[pk] for pk in pk__in if pk in postgres]

        self.monkeypatch.setattr(
            PublicItem, "objects", SimpleNamespace(filter=filter_, count=lambda: DB_ITEMS_COUNT)
        )
        self.monkeypatch.setattr("semantic_index.get_qdrant_client", lambda *a, **k: self.qdrant)
        self.monkeypatch.setattr(views, "search_function", views.default_search_function)
        self.monkeypatch.setattr(views, "corpus_info_function", views.get_corpus_info)
        self.monkeypatch.setattr(views, "get_item", lambda item_id: self.item)
        self.monkeypatch.setattr(views, "get_procurement_for_item", lambda item_id: None)
        self.monkeypatch.setattr(views, "record_screening_query", lambda *a, **k: None)
        self.monkeypatch.setattr(views, "get_item_decisions", lambda item: {})
        if self.model_loader_error is None:
            self.monkeypatch.setattr(views, "_EMBEDDING_MODEL", self.model)
        else:
            self.monkeypatch.setattr(views, "_EMBEDDING_MODEL", None)

            def broken_loader(*args, **kwargs):
                raise self.model_loader_error

            self.monkeypatch.setattr(
                "semantic_index.embedding.SentenceTransformerEmbeddingModel", broken_loader
            )
        response = self.client.get(reverse("pricing:screening", args=[1]))
        assert response.status_code == 200
        return response.content.decode()


@pytest.fixture(autouse=True)
def _fresh_cache():
    cache.clear()
    cache.set("corpus_db_items_count", DB_ITEMS_COUNT, 300)
    yield
    cache.clear()


@pytest.fixture
def env(monkeypatch, client):
    return Env(monkeypatch, client)


def _rows(html: str) -> int:
    return html.count('<tr id="candidate-')


# --- Causes, one arrangement each ---------------------------------------------------------


def _qdrant_refused_cold(env: Env) -> None:
    env.qdrant.collection_exists.side_effect = _refused()


def _qdrant_refused_warm(env: Env) -> None:
    env.warm_corpus_cache()
    env.qdrant.query_points.side_effect = _refused()


def _qdrant_timeout_warm(env: Env) -> None:
    env.warm_corpus_cache()
    env.qdrant.query_points.side_effect = _timed_out()


def _collection_missing(env: Env) -> None:
    env.qdrant.collection_exists.return_value = False


def _collection_empty(env: Env) -> None:
    env.qdrant.count.return_value = SimpleNamespace(count=0)


def _model_unavailable(env: Env) -> None:
    env.model_loader_error = OSError("Cannot load model offline")


def _index_outside_window(env: Env) -> None:
    env.qdrant = _qdrant(covers=(datetime.date(2024, 1, 1), datetime.date(2025, 6, 30)))


def _unexpected_error_warm(env: Env) -> None:
    env.warm_corpus_cache()
    env.qdrant.query_points.side_effect = RuntimeError("boom-search-7f3a")


def _postgres_down_on_hydration(env: Env) -> None:
    env.serve(1001, 1002)
    env.postgres_error = OperationalError("connection refused")


def _ghost_points(env: Env) -> None:
    # Qdrant finds five points; none of them exists in PostgreSQL any more. Same count on
    # both sides, so the corpus notice, which compares counts, has nothing to say.
    env.qdrant.query_points.return_value = SimpleNamespace(
        points=[SimpleNamespace(id=pk, score=0.9) for pk in range(2001, 2006)]
    )
    env.postgres = {}


def _blank_description(env: Env) -> None:
    demo_item = get_item(1)
    env.item = ModelRequestedItem(
        id=demo_item.id,
        short_description="",
        description="   ",
        quantity=demo_item.quantity,
        unit=demo_item.unit,
        requesting_department=demo_item.requesting_department,
    )
    # A healthy, populated index: if the blank text is searched anyway, it finds neighbours.
    env.serve(1001, 1002, 1003)


@dataclasses.dataclass(frozen=True)
class Cause:
    name: str
    arrange: object
    notice: str
    # Does the failure notice have to say "this is not a verdict"? The blank description is a
    # data problem of the item, not of the search, so the sentence does not apply.
    needs_not_a_verdict: bool = True


CAUSES = (
    Cause("qdrant_refused_cold_cache", _qdrant_refused_cold, QDRANT_DOWN),
    Cause("qdrant_refused_after_healthy_view", _qdrant_refused_warm, QDRANT_DOWN),
    Cause("qdrant_timeout_after_healthy_view", _qdrant_timeout_warm, SEARCH_TIMED_OUT),
    Cause("collection_missing", _collection_missing, INDEX_EMPTY),
    Cause("collection_empty", _collection_empty, INDEX_EMPTY),
    Cause("model_unavailable", _model_unavailable, MODEL_DOWN),
    Cause("index_entirely_outside_the_window", _index_outside_window, WINDOW_NOT_COVERED),
    Cause("unexpected_error_after_healthy_view", _unexpected_error_warm, SEARCH_FAILED),
    Cause("postgres_down_on_hydration", _postgres_down_on_hydration, SEARCH_FAILED),
    Cause("every_point_is_a_ghost", _ghost_points, INDEX_OUT_OF_SYNC),
    Cause("blank_description", _blank_description, BLANK_DESCRIPTION, needs_not_a_verdict=False),
)

by_cause = pytest.mark.parametrize("cause", CAUSES, ids=lambda c: c.name)


# --- Path 0: nothing went wrong and nothing was found --------------------------------------


def test_a_search_that_really_found_nothing_says_so_and_raises_no_alarm(env):
    html = env.open_page()

    assert NONE_FOUND in html
    assert _rows(html) == 0
    for notice in ALL_FAILURE_NOTICES:
        assert notice not in html
    assert "Busca em base parcial" not in html


def test_a_healthy_search_with_candidates_raises_no_alarm_and_no_empty_sentence(env):
    env.serve(1001, 1002, 1003)

    html = env.open_page()

    assert _rows(html) == 3
    assert NONE_FOUND not in html
    for notice in ALL_FAILURE_NOTICES:
        assert notice not in html


# --- Paths 1 to 11: the search did not run, or could not be trusted ------------------------


@by_cause
def test_each_cause_is_told_apart_by_its_own_notice(env, cause):
    cause.arrange(env)

    html = env.open_page()

    assert cause.notice in html


@by_cause
def test_a_search_that_did_not_run_never_claims_that_no_price_exists(env, cause):
    cause.arrange(env)

    html = env.open_page()

    assert NONE_FOUND not in html
    assert NONE_FOUND_CLAIM not in html


@by_cause
def test_a_failure_notice_says_it_is_not_a_verdict(env, cause):
    if not cause.needs_not_a_verdict:
        pytest.skip("data problem of the item, not a failure of the search")
    cause.arrange(env)

    html = env.open_page()

    assert NOT_A_VERDICT in html


def test_a_blank_description_is_never_searched(env):
    _blank_description(env)

    html = env.open_page()

    assert env.model.embedded_queries == []
    assert _rows(html) == 0


def test_a_failed_search_leaves_a_trace_in_the_log(env, caplog):
    _unexpected_error_warm(env)

    with caplog.at_level(logging.WARNING):
        env.open_page()

    assert any(
        record.levelno >= logging.WARNING
        and record.exc_info
        and "boom-search-7f3a" in str(record.exc_info[1])
        for record in caplog.records
    )


# --- Path 12: the structured filter is invisible -------------------------------------------


@pytest.mark.parametrize("with_candidates", [False, True], ids=["no_match", "with_candidates"])
def test_the_page_always_says_which_period_was_searched(env, with_candidates):
    if with_candidates:
        env.serve(1001, 1002)
    start, _ = _window()
    last_indexed_day = _window()[1] - datetime.timedelta(days=1)

    html = env.open_page()

    assert SEARCHED_PERIOD in html
    assert start.strftime("%d/%m/%Y") in html
    assert last_indexed_day.strftime("%d/%m/%Y") in html


# --- Path 13: PNCP price lookup fails after the candidates were found ----------------------


def _pncp_down(monkeypatch, *, hangs: bool = False) -> None:
    monkeypatch.setattr(views, "has_pending_result", lambda public_item: True)
    release = threading.Event()

    def lookup(public_item, timeout=2.0, fetch_fn=None):
        if hangs:
            release.wait(timeout=1.0)
        raise OSError("PNCP unreachable")

    monkeypatch.setattr(views, "fetch_item_results_network", lookup)
    monkeypatch.setattr(views, "PAGE_FETCH_BUDGET_SECONDS", 0.05)


@pytest.mark.parametrize("hangs", [False, True], ids=["pncp_raises", "pncp_hangs_past_budget"])
def test_a_pncp_failure_keeps_every_candidate_on_the_page(env, monkeypatch, hangs):
    env.serve(1001, 1002, awarded=None)
    _pncp_down(monkeypatch, hangs=hangs)

    html = env.open_page()

    assert _rows(html) == 2
    assert NONE_FOUND not in html


@pytest.mark.parametrize("hangs", [False, True], ids=["pncp_raises", "pncp_hangs_past_budget"])
def test_a_pncp_failure_is_told_to_the_officer_with_the_number_of_candidates(
    env, monkeypatch, hangs
):
    env.serve(1001, 1002, awarded=None)
    _pncp_down(monkeypatch, hangs=hangs)

    html = env.open_page()

    assert PRICE_LOOKUP_FAILED in html
    assert "2 candidatos" in html


def test_the_pncp_failure_notice_survives_the_five_minute_failure_memory(env, monkeypatch):
    env.serve(1001, 1002, awarded=None)
    _pncp_down(monkeypatch)
    env.open_page()  # first view: the failures are looked up and remembered

    second = env.open_page()  # second view: nothing is looked up again

    assert PRICE_LOOKUP_FAILED in second
