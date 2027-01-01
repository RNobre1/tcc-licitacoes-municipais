import contextlib
import datetime
import logging
import threading
import time
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any
from urllib.parse import urlencode

import httpx
from django.db import connections, transaction
from django.db.models import prefetch_related_objects
from django.http import Http404, HttpResponseBadRequest
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods, require_POST

from ingestion.places import PLACE_GROUPS, STATE_NAMES, Place
from ingestion.unit_manifest import UNIT_MANIFEST
from ingestion.units import pricing_units_match
from pricing.models import (
    ESTIMATION_METHOD_CHOICES,
    ItemEstimation,
    PriceSurvey,
    ScreeningDecision,
    ScreeningDecisionEvent,
    ScreeningPresentation,
    ScreeningQuery,
)
from procurement.forms import (
    LONG_DESCRIPTION_WARNING_MESSAGE,
    get_unit_choices,
    is_long_description,
)
from procurement.links import procurement_detail_url
from procurement.models import RequestedItem
from procurement.repository import get_item, get_procurement, get_procurement_for_item
from semantic_index.query import compose_query_text
from semantic_index.system_model import SYSTEM_EMBEDDING_MODEL

from . import demo_data
from .candidates import (
    ON_DEMAND_FETCH_TIMEOUT_SECONDS,
    Candidate,
    answered_without_price,
    apply_fetched_item_result_record,
    as_candidate,
    candidate_from_public_item,
    fetch_awarded_price_on_demand,
    fetch_item_results_network,
    has_pending_result,
    is_fetch_failure_cached,
    record_fetch_failure,
)
from .estimation import (
    PENDING_REQUIREMENT_LABELS,
    CalculationMemo,
    EstimationMethod,
    PendingRequirement,
    build_calculation_memo,
    eligible_calculation_price,
    requires_justification,
    resolve_estimation_method,
    unit_confirmation_applies,
)
from .formatting import format_decimal
from .money import is_estimate_below_centavo
from .price_age import is_older_than_one_year, resolve_price_age_reference_date
from .ranking import (
    comparability_band,
    compute_proximity,
    format_proximity,
    parse_expected_price,
    rank_candidates,
)
from .screening_audit import change_screening_decision, record_screening_presentation
from .screening_filters import (
    NO_FILTERS,
    SAME_AS_ITEM,
    ScreeningFilters,
    filters_from_presentation,
    read_filters,
    typed_decimal_text,
)
from .search_outcome import (
    NO_AWARDED_MATCH_IN_RANGE_MESSAGE,
    NO_AWARDED_MATCH_MESSAGE,
    NO_KNOWN_MATCH_MESSAGE,
    NO_MATCH_IN_RANGE_MESSAGE,
    NO_MORE_PAGE_RESULTS_MESSAGE,
    NO_QUANTITY_MATCH_MESSAGE,
    NO_UNIT_AND_QUANTITY_MATCH_MESSAGE,
    NO_UNIT_MATCH_MESSAGE,
    ModelUnavailableError,
    SearchOutcome,
    classify_search_exception,
    format_outcome_message,
    format_pncp_failure_notice,
    format_searched_period,
)

logger = logging.getLogger(__name__)

DEFAULT_MODEL = SYSTEM_EMBEDDING_MODEL.name
DEFAULT_REVISION = SYSTEM_EMBEDDING_MODEL.revision
MAX_SCREENING_CANDIDATES = 20
MAX_SCREENING_PAGES = 5
FILTER_SCAN_CAP = 200
MAX_SCREENING_QUERY_LENGTH = 500
ON_DEMAND_FETCH_MAX_WORKERS = 2
PAGE_FETCH_BUDGET_SECONDS = 3.0
_NON_WHITESPACE_C0_TRANS = str.maketrans(
    "", "", "".join(chr(code) for code in range(0x20) if not chr(code).isspace())
)
_ESTIMATION_METHOD_LABELS = dict(ESTIMATION_METHOD_CHOICES)

_EMBEDDING_MODEL: Any = None
_EMBEDDING_MODEL_LOCK = threading.Lock()
_ORIGINAL_FETCH_AWARDED_PRICE_ON_DEMAND = fetch_awarded_price_on_demand


def get_embedding_model():
    """Load the embedding model once per process, lazily, never per request."""
    global _EMBEDDING_MODEL
    if _EMBEDDING_MODEL is None:
        with _EMBEDDING_MODEL_LOCK:
            if _EMBEDDING_MODEL is None:
                from semantic_index.embedding import SentenceTransformerEmbeddingModel

                _EMBEDDING_MODEL = SentenceTransformerEmbeddingModel(
                    **SYSTEM_EMBEDDING_MODEL.sentence_transformer_kwargs()
                )
    return _EMBEDDING_MODEL


# A complete daily collection ends yesterday, and the base stands still during a timing session.
TOLERATED_INDEX_LAG_DAYS = 7


def get_screening_date_window(
    reference_date: datetime.date | None = None,
) -> tuple[datetime.date, datetime.date]:
    """Return the mandatory 12-month date window up to reference_date (RN07)."""
    end_date = reference_date or datetime.date.today()
    try:
        start_date = end_date.replace(year=end_date.year - 1)
    except ValueError:
        start_date = end_date - datetime.timedelta(days=365)
    return (start_date, end_date)


def default_search_function(
    query: str,
    date_window: tuple[datetime.date, datetime.date],
    limit: int = MAX_SCREENING_CANDIDATES,
    place: Place | None = None,
):
    """Execute semantic search against Qdrant and PostgreSQL under structured date window."""
    from semantic_index.search import StructuredFilter, semantic_search

    try:
        model = get_embedding_model()
    except OSError as exc:
        raise ModelUnavailableError(str(exc)) from exc
    structured_filter = StructuredFilter(
        date_window=date_window,
        state=place.states if place else None,
        municipality_codes=place.municipality_codes if place else None,
    )
    return semantic_search(
        model=model,
        query=query,
        structured_filter=structured_filter,
        limit=limit,
    )


search_function = default_search_function


@dataclass(frozen=True)
class CorpusInfo:
    """Metadata about the semantic index corpus and its date coverage."""

    indexed_items_count: int
    start_date: datetime.date | None
    end_date: datetime.date | None
    is_partial: bool
    db_items_count: int = 0
    qdrant_error: bool = False
    empty_index: bool = False
    model_error: bool = False
    db_error: bool = False
    collection_name: str = ""


@dataclass(frozen=True)
class ScreeningSearchResult:
    """Outcome, ranked candidates, and PNCP lookup failure count for one screening search."""

    candidates: list[Any]
    outcome: SearchOutcome
    pncp_failure_count: int = 0
    has_next_page: bool = False
    had_raw_matches: bool = False


@dataclass(frozen=True)
class ItemEstimationSummary:
    """Estimated value and pending requirements for one item on the procurement detail page."""

    estimated_value: Decimal | None
    pending: tuple[PendingRequirement, ...]
    pending_labels: tuple[str, ...]
    calculation_memo: CalculationMemo | None = None
    effective_method: str = ""
    method_source: str = ""
    method_justification: str = ""
    sample_justification: str = ""
    price_count: int = 0


@dataclass(frozen=True)
class ProcurementEstimationSummary:
    """Survey-level and item-level estimation summaries for one procurement."""

    survey_pending: tuple[PendingRequirement, ...]
    survey_pending_labels: tuple[str, ...]
    item_summaries: dict[int, ItemEstimationSummary]
    items: tuple[RequestedItem, ...] = ()


def _corpus_index_cache_key(model: Any = None) -> str:
    from types import SimpleNamespace

    from semantic_index.embedding import collection_name_for_model

    target_model = (
        model or _EMBEDDING_MODEL or SimpleNamespace(name=DEFAULT_MODEL, revision=DEFAULT_REVISION)
    )
    return f"corpus_index_info:{collection_name_for_model(target_model)}"


def _pncp_item_key(public_item: Any) -> Any:
    return public_item.pk if public_item.pk is not None else id(public_item)


def _pncp_item_key_or_none(candidate: Any) -> Any:
    """Key of a public item; a demonstration candidate has none, and nothing to look up."""
    return _pncp_item_key(candidate) if hasattr(candidate, "pk") else None


def _invalidate_corpus_index_cache() -> None:
    from django.core.cache import cache

    with contextlib.suppress(Exception):
        cache.delete(_corpus_index_cache_key())


def get_corpus_info(
    client: Any = None,
    model: Any = None,
    reference_date: datetime.date | None = None,
) -> CorpusInfo:
    """Return corpus index metadata read from DB and Qdrant."""
    from django.core.cache import cache

    from ingestion.models import PublicItem

    window_start, window_end = get_screening_date_window(reference_date)

    # Cache PostgreSQL count for 5 minutes to avoid COUNT(*) on every request (N1)
    db_error = False
    db_count = cache.get("corpus_db_items_count")
    if db_count is None:
        try:
            db_count = PublicItem.objects.count()
            cache.set("corpus_db_items_count", db_count, 300)
        except Exception:
            logger.warning("Failed to count PublicItems in PostgreSQL", exc_info=True)
            db_error = True
            db_count = 0

    indexed_count = 0
    qdrant_error = False
    model_error = False
    empty_index = False
    collection_name = ""
    start_date = None
    end_date = None

    if model is None:
        if search_function is default_search_function:
            try:
                model = get_embedding_model()
            except Exception:
                logger.warning("Failed to load embedding model for corpus info", exc_info=True)
                model_error = True
        elif _EMBEDDING_MODEL is not None:
            model = _EMBEDDING_MODEL
        else:
            from collections import namedtuple

            _ModelMeta = namedtuple("_ModelMeta", ["name", "revision"])
            model = _ModelMeta(name=DEFAULT_MODEL, revision=DEFAULT_REVISION)

    if not model_error:
        try:
            from qdrant_client import models as qmodels

            if client is None:
                from semantic_index import get_qdrant_client

                client = get_qdrant_client()

            index_cache_key = _corpus_index_cache_key(model)
            coll_name = index_cache_key.removeprefix("corpus_index_info:")
            collection_name = coll_name
            cached_index_info = cache.get(index_cache_key)
            if cached_index_info is not None:
                indexed_count, start_date, end_date, empty_index = cached_index_info
            else:
                if not client.collection_exists(coll_name):
                    empty_index = True
                else:
                    count_res = client.count(collection_name=coll_name)
                    indexed_count = int(getattr(count_res, "count", 0) or 0)
                    empty_index = indexed_count == 0
                    if not empty_index:
                        # Read the covered range from Qdrant's indexed payloads.
                        asc_points, _ = client.scroll(
                            collection_name=coll_name,
                            limit=1,
                            with_payload=["published_on"],
                            order_by=qmodels.OrderBy(
                                key="published_on", direction=qmodels.Direction.ASC
                            ),
                        )
                        desc_points, _ = client.scroll(
                            collection_name=coll_name,
                            limit=1,
                            with_payload=["published_on"],
                            order_by=qmodels.OrderBy(
                                key="published_on", direction=qmodels.Direction.DESC
                            ),
                        )
                        if asc_points:
                            raw_start = (asc_points[0].payload or {}).get("published_on")
                            if raw_start:
                                start_date = datetime.date.fromisoformat(str(raw_start))
                        if desc_points:
                            raw_end = (desc_points[0].payload or {}).get("published_on")
                            if raw_end:
                                end_date = datetime.date.fromisoformat(str(raw_end))
                        if start_date is None or end_date is None:
                            start_date = None
                            end_date = None

                cache.set(
                    index_cache_key,
                    (indexed_count, start_date, end_date, empty_index),
                    300,
                )
        except Exception:
            logger.warning("Failed to read Qdrant corpus info", exc_info=True)
            qdrant_error = True
            indexed_count = 0
            start_date = None
            end_date = None
            empty_index = False

    if (
        model_error
        or qdrant_error
        or db_error
        or empty_index
        or indexed_count == 0
        or start_date is None
        or end_date is None
    ):
        is_partial = True
    else:
        # The page prints the last day of the base, so a short lag needs no notice of its own.
        tolerated_end = window_end - datetime.timedelta(days=TOLERATED_INDEX_LAG_DAYS)
        if start_date > window_start or end_date < tolerated_end or indexed_count != db_count:
            is_partial = True
        else:
            is_partial = False

    return CorpusInfo(
        indexed_items_count=indexed_count,
        start_date=start_date,
        end_date=end_date,
        is_partial=is_partial,
        db_items_count=db_count,
        qdrant_error=qdrant_error,
        empty_index=empty_index,
        model_error=model_error,
        db_error=db_error,
        collection_name=collection_name,
    )


corpus_info_function = get_corpus_info


def sanitize_screening_query(raw_query: str | None) -> str:
    """Remove non-whitespace C0 control characters and collapse ordinary whitespace."""
    if raw_query is None:
        return ""
    without_controls = str(raw_query).translate(_NON_WHITESPACE_C0_TRANS)
    return " ".join(without_controls.split())


def compose_item_query(item) -> str:
    return sanitize_screening_query(compose_query_text(item.short_description, item.description))


def resolve_screening_query(item, raw_query: str | None) -> tuple[str, bool, bool]:
    """Resolve submitted query or fall back to composed item text; cap only rewrites."""
    item_query = compose_item_query(item)
    cleaned = sanitize_screening_query(raw_query)
    if not cleaned or cleaned == item_query:
        return (item_query, True, False)

    query_truncated = len(cleaned) > MAX_SCREENING_QUERY_LENGTH
    effective = cleaned[:MAX_SCREENING_QUERY_LENGTH].strip() if query_truncated else cleaned
    if not effective:
        return (item_query, True, False)
    return (effective, effective == item_query, query_truncated)


def record_screening_query(item, query_text: str, *, is_item_text: bool) -> None:
    """Record executed screening query when it differs from the item last recorded query."""
    if not query_text:
        return
    last_query = (
        ScreeningQuery.objects.filter(item=item)
        .order_by("-id")
        .values_list("query_text", flat=True)
        .first()
    )
    if last_query != query_text:
        ScreeningQuery.objects.create(
            item=item,
            recorded_item_id=item.id,
            item_short_description=item.short_description,
            item_description=item.description,
            query_text=query_text,
            is_item_text=is_item_text,
        )


def parse_screening_page(raw_page: str | None) -> int:
    """Parse and clamp the requested screening page number to [1, MAX_SCREENING_PAGES]."""
    if not raw_page:
        return 1
    try:
        parsed = int(str(raw_page).strip())
    except ValueError:
        return 1
    return max(1, min(parsed, MAX_SCREENING_PAGES))


RESUMED_PARAM = "resumed"
CARRIED_PARAM = "carried"
FRESH_PARAM = "fresh"


def _resume_url(request, item) -> str | None:
    """Where a bare opening goes: the user's last search of this item, unless it was the plain one.

    Only the user's own presentations count. A stored value that is no longer valid is dropped,
    so a search with nothing left of it opens plain, as the first opening does.
    """
    if not request.user.is_authenticated:
        return None
    last = (
        ScreeningPresentation.objects.filter(item=item, presented_to=request.user)
        .order_by("-id")
        .first()
    )
    if last is None:
        return _carried_url(request, item)
    query = "" if last.is_item_text else sanitize_screening_query(last.query_text)
    expected_price = parse_expected_price(typed_decimal_text(last.expected_price))
    filters = filters_from_presentation(last)
    if not query and expected_price is None and filters == NO_FILTERS:
        return None
    url = _build_screening_url(
        item.id,
        query=query or None,
        is_item_text=not query,
        expected_price=expected_price,
        filters=filters,
        page=1,
    )
    return f"{url}&{RESUMED_PARAM}=1"


def _carried_url(request, item) -> str | None:
    """Where a first opening of an item goes: the awarded-only and place filters of the user's
    latest other item of the same procurement, and nothing else of that search.

    The words, the expected price, the price range, the unit and the quantity belong to the item,
    so they never carry.
    """
    previous = (
        ScreeningPresentation.objects.filter(
            presented_to=request.user, item__procurement_id=item.procurement_id
        )
        .exclude(item=item)
        .order_by("-id")
        .first()
    )
    if previous is None:
        return None
    previous_filters = filters_from_presentation(previous)
    carried = ScreeningFilters(
        awarded_only=previous_filters.awarded_only, place=previous_filters.place
    )
    if carried == NO_FILTERS:
        return None
    url = _build_screening_url(item.id, filters=carried, page=1)
    return f"{url}&{CARRIED_PARAM}=1"


def _place_name(place: Place) -> str:
    """A whole state by its name, as the notice reads it; any other place by its label."""
    if (
        not place.municipality_codes
        and len(place.states) == 1
        and place.key == place.states[0].lower()
    ):
        return STATE_NAMES[place.states[0]]
    return place.label


def _carried_notice(filters: ScreeningFilters) -> str:
    """The notice below the search, naming the filters the item kept from the previous one."""
    parts = []
    if filters.awarded_only:
        parts.append("só homologados")
    if filters.place is not None:
        parts.append(_place_name(filters.place))
    return f"Filtros mantidos do item anterior: {', '.join(parts)}." if parts else ""


def _build_screening_url(
    item_id: int,
    *,
    query: str | None = None,
    is_item_text: bool = True,
    expected_price: Decimal | None = None,
    filters: ScreeningFilters = NO_FILTERS,
    page: int = 1,
) -> str:
    """Build a canonical screening URL preserving active query, price, filters and page.

    A link with nothing to keep means the plain search of the item text. The bare address of the
    screening resumes the last search of the person (`_resume_url`), so the plain link says
    `fresh=1`, as "Começar do zero" does.
    """
    base = reverse("pricing:screening", args=[item_id])
    params: list[tuple[str, str]] = []
    if query and not is_item_text:
        params.append(("query", query))
    if expected_price is not None:
        params.append(("expected_price", format_decimal(expected_price)))
    params.extend(filters.url_params())
    if page > 1:
        params.append(("page", str(page)))
    if not params:
        return f"{base}?{FRESH_PARAM}=1"
    return f"{base}?{urlencode(params, safe=',')}"


def search_screening_results(
    query: str,
    *,
    search_fn: Any = None,
    limit: int = MAX_SCREENING_CANDIDATES,
    max_limit: int = MAX_SCREENING_CANDIDATES,
    place: Place | None = None,
) -> list[Any]:
    """Run the screening semantic search for a composed query under the mandatory date window.

    The screen and the warm-up command both call this, so both ask the same question with the
    same window and the same limit.
    """
    fn = search_fn or search_function
    date_window = get_screening_date_window()
    limit = max(0, min(limit, max_limit))
    # Without a place the call is the one whose results were evaluated.
    inside = {"place": place} if place is not None else {}
    return list(fn(query=query, date_window=date_window, limit=limit, **inside) or [])[:limit]


def screening_pairs(raw_results: list[Any]) -> list[tuple[Any, Any]]:
    """Pair each search result with its score; a bare result gets None as its score."""
    extracted: list[tuple[Any, Any]] = []
    for res in raw_results:
        if hasattr(res, "item") and hasattr(res, "score"):
            extracted.append((res.item, res.score))
        elif isinstance(res, tuple) and len(res) == 2:
            extracted.append((res[0], res[1]))
        else:
            extracted.append((res, None))
    return extracted


def _search_pages_after_the_first(
    query: str, *, search_fn: Any, page_size: int, place: Place | None
) -> list[tuple[Any, Any]]:
    """Every page in one list: the first page as it was shown, and then the rest of a wider search.

    Equal descriptions have equal scores, and the index orders a tie differently for each limit.
    With one limit for each page, a price could show up on two pages or on none.
    """
    first = screening_pairs(
        search_screening_results(query, search_fn=search_fn, limit=page_size, place=place)
    )
    if len(first) < page_size:
        return first
    last_page_limit = MAX_SCREENING_PAGES * page_size + 1
    wider = screening_pairs(
        search_screening_results(
            query,
            search_fn=search_fn,
            limit=last_page_limit,
            max_limit=last_page_limit,
            place=place,
        )
    )
    on_first_page = {public_item.id for public_item, _ in first}
    return first + [pair for pair in wider if pair[0].id not in on_first_page]


def _prefetch_and_fetch_pending_prices(
    extracted_chunk: list[tuple[Any, Any]],
    *,
    deadline: float,
) -> set[Any]:
    """Prefetch raw_records and fetch pending PNCP awarded prices within the remaining budget."""
    from ingestion.models import PublicItem

    db_items = [
        public_item
        for public_item, _ in extracted_chunk
        if isinstance(public_item, PublicItem) and not public_item._state.adding
    ]
    if db_items:
        prefetch_related_objects(db_items, "raw_records")

    pncp_failed_keys: set[Any] = set()
    remaining_budget = deadline - time.monotonic()
    # A price PNCP answered without a valid value is not asked again: it keeps its estimate, as it
    # does after the answer, and it is not a failure.
    now = datetime.datetime.now(datetime.UTC)
    using_default_fetch = fetch_awarded_price_on_demand is _ORIGINAL_FETCH_AWARDED_PRICE_ON_DEMAND
    if using_default_fetch:
        pending_items = [
            public_item
            for public_item, _ in extracted_chunk
            if hasattr(public_item, "pk")
            and has_pending_result(public_item)
            and not answered_without_price(public_item, now)
        ]
        items_to_fetch = []
        for public_item in pending_items:
            if is_fetch_failure_cached(public_item) or remaining_budget <= 0:
                pncp_failed_keys.add(_pncp_item_key(public_item))
            else:
                items_to_fetch.append(public_item)

        if items_to_fetch:
            from concurrent.futures import ThreadPoolExecutor, wait

            def _fetch_network_only(public_item):
                try:
                    return fetch_item_results_network(
                        public_item, timeout=ON_DEMAND_FETCH_TIMEOUT_SECONDS
                    )
                finally:
                    connections.close_all()

            executor = ThreadPoolExecutor(
                max_workers=min(ON_DEMAND_FETCH_MAX_WORKERS, len(items_to_fetch))
            )
            future_to_item = {
                executor.submit(_fetch_network_only, public_item): public_item
                for public_item in items_to_fetch
            }
            done, not_done = wait(future_to_item, timeout=max(0.0, deadline - time.monotonic()))
            executor.shutdown(wait=False, cancel_futures=True)

            for future in not_done:
                public_item = future_to_item[future]
                if not future.cancelled():
                    record_fetch_failure(public_item)
                pncp_failed_keys.add(_pncp_item_key(public_item))

            for future in done:
                public_item = future_to_item[future]
                try:
                    record = future.result()
                except httpx.PoolTimeout:
                    pncp_failed_keys.add(_pncp_item_key(public_item))
                except Exception:
                    record_fetch_failure(public_item)
                    pncp_failed_keys.add(_pncp_item_key(public_item))
                else:
                    with contextlib.suppress(Exception):
                        apply_fetched_item_result_record(public_item, record)
    else:
        items_to_fetch = [
            public_item
            for public_item, _ in extracted_chunk
            if hasattr(public_item, "pk") and not answered_without_price(public_item, now)
        ]
        if items_to_fetch and remaining_budget <= 0:
            for public_item in items_to_fetch:
                if has_pending_result(public_item):
                    pncp_failed_keys.add(_pncp_item_key(public_item))
        elif items_to_fetch:
            from concurrent.futures import ThreadPoolExecutor, wait

            def _run_custom_fetch(public_item):
                try:
                    return fetch_awarded_price_on_demand(
                        public_item, timeout=ON_DEMAND_FETCH_TIMEOUT_SECONDS
                    )
                finally:
                    connections.close_all()

            executor = ThreadPoolExecutor(
                max_workers=min(ON_DEMAND_FETCH_MAX_WORKERS, len(items_to_fetch))
            )
            future_to_item = {
                executor.submit(_run_custom_fetch, public_item): public_item
                for public_item in items_to_fetch
            }
            done, not_done = wait(future_to_item, timeout=max(0.0, deadline - time.monotonic()))
            executor.shutdown(wait=False, cancel_futures=True)
            for future in not_done:
                public_item = future_to_item[future]
                if not future.cancelled():
                    record_fetch_failure(public_item)
                if has_pending_result(public_item):
                    pncp_failed_keys.add(_pncp_item_key(public_item))
            for future in done:
                public_item = future_to_item[future]
                if has_pending_result(public_item):
                    try:
                        future.result()
                    except httpx.PoolTimeout:
                        pncp_failed_keys.add(_pncp_item_key(public_item))
                    except Exception:
                        record_fetch_failure(public_item)
                        pncp_failed_keys.add(_pncp_item_key(public_item))
                    else:
                        if is_fetch_failure_cached(public_item):
                            pncp_failed_keys.add(_pncp_item_key(public_item))

    return pncp_failed_keys


def _materialize_candidates(extracted_chunk: list[tuple[Any, Any]], *, item_id: int) -> list[Any]:
    candidates: list[Any] = []
    for public_item, score in extracted_chunk:
        if score is not None:
            candidates.append(
                candidate_from_public_item(public_item, similarity=score, item_id=item_id)
            )
        else:
            candidates.append(public_item)
    return candidates


def run_screening_search(
    item,
    expected_price: Decimal | None = None,
    search_fn: Any = None,
    limit: int = MAX_SCREENING_CANDIDATES,
    query_override: str | None = None,
    *,
    page: int = 1,
    filters: ScreeningFilters = NO_FILTERS,
) -> ScreeningSearchResult:
    """Run screening semantic search, fetch pending PNCP prices, and classify the outcome."""
    if query_override is None:
        query = compose_item_query(item)
    else:
        query = sanitize_screening_query(query_override)
    if not query:
        return ScreeningSearchResult(
            candidates=[],
            outcome=SearchOutcome.BLANK_DESCRIPTION,
            pncp_failure_count=0,
        )

    page = max(1, min(page, MAX_SCREENING_PAGES))
    page_size = max(0, min(limit, MAX_SCREENING_CANDIDATES))
    offset = (page - 1) * page_size

    try:
        if filters.needs_scan:
            extracted = screening_pairs(
                search_screening_results(
                    query,
                    search_fn=search_fn,
                    limit=FILTER_SCAN_CAP,
                    max_limit=FILTER_SCAN_CAP,
                    place=filters.place,
                )
            )
        elif page == 1:
            extracted = screening_pairs(
                search_screening_results(
                    query, search_fn=search_fn, limit=page_size, place=filters.place
                )
            )
        else:
            extracted = _search_pages_after_the_first(
                query, search_fn=search_fn, page_size=page_size, place=filters.place
            )
    except Exception as exc:
        logger.warning(
            "Screening semantic search failed for item %s",
            getattr(item, "id", None),
            exc_info=True,
        )
        _invalidate_corpus_index_cache()
        return ScreeningSearchResult(
            candidates=[],
            outcome=classify_search_exception(exc),
            pncp_failure_count=0,
        )

    had_raw_matches = bool(extracted)
    deadline = time.monotonic() + PAGE_FETCH_BUDGET_SECONDS

    if not filters.needs_scan:
        page_slice = extracted[offset : offset + page_size]
        if page == 1:
            has_next_page = (
                page < MAX_SCREENING_PAGES and page_size > 0 and len(extracted) >= page_size
            )
        else:
            has_next_page = page < MAX_SCREENING_PAGES and len(extracted) > offset + page_size
        pncp_failed_keys = _prefetch_and_fetch_pending_prices(page_slice, deadline=deadline)
        candidates = _materialize_candidates(page_slice, item_id=item.id)
    else:
        # One more than the page needs, to know whether there is a next one.
        needed = offset + page_size + 1
        kept: list[Any] = []
        pncp_failed_keys = set()
        chunk_size = max(1, page_size)
        for chunk_start in range(0, len(extracted), chunk_size):
            # Unit and quantity are on the record: a record that fails them is not asked of PNCP.
            chunk = [
                pair
                for pair in extracted[chunk_start : chunk_start + chunk_size]
                if filters.keeps_unit_and_quantity(pair[0].unit, pair[0].quantity, item.unit)
            ]
            unanswered = _prefetch_and_fetch_pending_prices(chunk, deadline=deadline)
            pncp_failed_keys.update(unanswered)
            # While PNCP does not answer, the estimate of a purchase that has a result decides
            # nothing. When it answers without a valid price, the estimate is the price shown.
            answered = [pair for pair in chunk if _pncp_item_key_or_none(pair[0]) not in unanswered]
            chunk_candidates = _materialize_candidates(answered, item_id=item.id)
            kept.extend(c for c in chunk_candidates if filters.keeps(c, item_unit=item.unit))
            if len(kept) >= needed:
                break
        candidates = kept[offset : offset + page_size]
        has_next_page = page < MAX_SCREENING_PAGES and len(kept) > offset + page_size

    ranked = rank_candidates(candidates, expected_price, item.unit)
    outcome = SearchOutcome.FOUND if ranked else SearchOutcome.NO_MATCH
    return ScreeningSearchResult(
        candidates=ranked,
        outcome=outcome,
        pncp_failure_count=len(pncp_failed_keys),
        has_next_page=has_next_page,
        had_raw_matches=had_raw_matches,
    )


def get_screening_candidates(
    item,
    expected_price: Decimal | None = None,
    search_fn: Any = None,
    limit: int = MAX_SCREENING_CANDIDATES,
) -> list[Any]:
    """Fetch and rank screening candidates for an item from semantic search."""
    return run_screening_search(
        item,
        expected_price=expected_price,
        search_fn=search_fn,
        limit=limit,
    ).candidates


def resolve_screening_outcome(
    search_outcome: SearchOutcome,
    corpus_info: CorpusInfo | None,
    date_window: tuple[datetime.date, datetime.date],
) -> SearchOutcome:
    """Combine search outcome and corpus metadata; search failures prevail over corpus state."""
    if search_outcome == SearchOutcome.FAILED and corpus_info is not None:
        if corpus_info.model_error:
            return SearchOutcome.MODEL_UNAVAILABLE
        if corpus_info.qdrant_error:
            return SearchOutcome.QDRANT_UNAVAILABLE
        return SearchOutcome.FAILED
    if search_outcome != SearchOutcome.NO_MATCH:
        return search_outcome
    if corpus_info is None:
        return SearchOutcome.NO_MATCH
    if corpus_info.model_error:
        return SearchOutcome.MODEL_UNAVAILABLE
    if corpus_info.qdrant_error:
        return SearchOutcome.QDRANT_UNAVAILABLE
    if corpus_info.db_error:
        return SearchOutcome.FAILED
    if corpus_info.empty_index or (corpus_info.is_partial and corpus_info.indexed_items_count == 0):
        return SearchOutcome.INDEX_EMPTY
    window_start, window_end = date_window
    if (
        corpus_info.start_date is not None
        and corpus_info.end_date is not None
        and (corpus_info.end_date < window_start or corpus_info.start_date > window_end)
    ):
        return SearchOutcome.WINDOW_NOT_COVERED
    return SearchOutcome.NO_MATCH


class EstimatePanel(dict):
    """Estimate panel data dictionary preserving memo and candidate IDs for template agreement."""

    _EXTRA_KEYS = frozenset(
        {
            "counted_candidate_ids",
            "discarded_candidate_ids",
            "flagged_candidate_ids",
            "manually_disregarded_candidate_ids",
            "unit_confirmed_candidate_ids",
            "calculation_memo",
            "estimated_value",
            "estimation_method",
            "estimation_method_label",
            "method_source",
            "survey_method",
            "survey_method_label",
            "item_method",
            "method_justification",
            "method_justification_missing",
            "sample_justification",
            "sample_justification_missing",
            "estimate_below_centavo",
            "estimation_method_choices",
        }
    )

    def __init__(
        self,
        data: dict,
        counted_candidate_ids: set[int] | None = None,
        discarded_candidate_ids: set[int] | None = None,
        flagged_candidate_ids: set[int] | None = None,
        manually_disregarded_candidate_ids: set[int] | None = None,
        calculation_memo: CalculationMemo | None = None,
        *,
        estimated_value: Decimal | None = None,
        estimation_method: str = "",
        estimation_method_label: str = "",
        method_source: str = "",
        survey_method: str = "",
        survey_method_label: str = "",
        item_method: str = "",
        method_justification: str = "",
        method_justification_missing: bool = False,
        sample_justification: str = "",
        sample_justification_missing: bool = False,
        estimate_below_centavo: bool = False,
        estimation_method_choices: list[tuple[str, str]] | None = None,
        unit_confirmed_candidate_ids: set[int] | None = None,
    ):
        super().__init__(data)
        self.unit_confirmed_candidate_ids = (
            unit_confirmed_candidate_ids if unit_confirmed_candidate_ids is not None else set()
        )
        self.counted_candidate_ids = (
            counted_candidate_ids if counted_candidate_ids is not None else set()
        )
        self.discarded_candidate_ids = (
            discarded_candidate_ids if discarded_candidate_ids is not None else set()
        )
        self.flagged_candidate_ids = (
            flagged_candidate_ids if flagged_candidate_ids is not None else set()
        )
        self.manually_disregarded_candidate_ids = (
            manually_disregarded_candidate_ids
            if manually_disregarded_candidate_ids is not None
            else set()
        )
        self.calculation_memo = calculation_memo
        self.estimated_value = estimated_value
        self.estimation_method = estimation_method
        self.estimation_method_label = estimation_method_label
        self.method_source = method_source
        self.survey_method = survey_method
        self.survey_method_label = survey_method_label
        self.item_method = item_method
        self.method_justification = method_justification
        self.method_justification_missing = method_justification_missing
        self.sample_justification = sample_justification
        self.sample_justification_missing = sample_justification_missing
        self.estimate_below_centavo = estimate_below_centavo
        self.estimation_method_choices = (
            list(estimation_method_choices)
            if estimation_method_choices is not None
            else list(ESTIMATION_METHOD_CHOICES)
        )

    def __getitem__(self, item):
        if item in self._EXTRA_KEYS:
            return getattr(self, item)
        return super().__getitem__(item)

    def get(self, key, default=None):
        if key in self._EXTRA_KEYS:
            return getattr(self, key)
        return super().get(key, default)

    def __contains__(self, key):
        if key in self._EXTRA_KEYS:
            return True
        return super().__contains__(key)


EMPTY_PANEL = {
    "mean": None,
    "median": None,
    "min": None,
    "count": 0,
    "requires_justification": False,
}


def _compute_item_estimate_panel(
    item,
    decisions: dict,
    candidates: list[Any],
    *,
    survey_method: str = "",
    item_estimation: ItemEstimation | None = None,
    manual_disregards: dict[int, str] | None = None,
    unit_confirmations: dict[int, tuple[str, str]],
) -> EstimatePanel:
    if item is None:
        return EstimatePanel(
            EMPTY_PANEL,
            counted_candidate_ids=set(),
            calculation_memo=build_calculation_memo([]),
        )

    calculation_candidates = []
    for raw_candidate in candidates:
        candidate = as_candidate(raw_candidate)
        if not isinstance(candidate, Candidate):
            raise TypeError(f"Expected Candidate, got {type(candidate).__name__}")
        calculation_candidates.append(candidate)

    item_method = item_estimation.estimation_method if item_estimation is not None else ""
    method_justification = (
        item_estimation.method_justification if item_estimation is not None else ""
    )
    sample_justification = (
        item_estimation.sample_justification if item_estimation is not None else ""
    )

    effective_method, method_source = resolve_estimation_method(survey_method, item_method)
    effective_method_value = effective_method.value if effective_method is not None else ""
    method_source_value = method_source.value if method_source is not None else ""
    estimation_method_label = _ESTIMATION_METHOD_LABELS.get(effective_method_value, "")
    survey_method_label = _ESTIMATION_METHOD_LABELS.get(survey_method, "")
    method_justification_missing = bool(item_method and not method_justification.strip())

    # Only the confirmations that are the reason why a price counts reach the memo.
    confirmations = {
        c.id: unit_confirmations[c.id]
        for c in calculation_candidates
        if c.id in unit_confirmations
        and unit_confirmation_applies(c, item.unit, unit_confirmations[c.id][0])
    }
    accepted_candidates = [
        c
        for c in calculation_candidates
        if (
            decisions.get(c.id) == ScreeningDecision.Decision.ACCEPT
            and eligible_calculation_price(
                c, item.unit, equivalent_to_unit=confirmations.get(c.id, ("", ""))[0]
            )
            is not None
        )
    ]
    other_unit_ids = {
        c.id for c in accepted_candidates if not pricing_units_match(c.unit, item.unit)
    }
    memo = build_calculation_memo(
        accepted_candidates,
        estimation_method=effective_method,
        method_source=method_source,
        manual_disregards=manual_disregards or {},
        unit_confirmations=confirmations,
    )

    if memo.remaining_count == 0:
        return EstimatePanel(
            EMPTY_PANEL,
            counted_candidate_ids=set(),
            discarded_candidate_ids=memo.discarded_candidate_ids,
            flagged_candidate_ids=memo.flagged_candidate_ids,
            manually_disregarded_candidate_ids=memo.manually_disregarded_candidate_ids,
            calculation_memo=memo,
            estimated_value=None,
            estimation_method=effective_method_value,
            estimation_method_label=estimation_method_label,
            method_source=method_source_value,
            survey_method=survey_method,
            survey_method_label=survey_method_label,
            item_method=item_method,
            method_justification=method_justification,
            method_justification_missing=method_justification_missing,
            sample_justification=sample_justification,
            sample_justification_missing=False,
        )

    remaining_prices = [entry.price for entry in memo.remaining_entries]
    needs_sample_justification = requires_justification(remaining_prices)
    sample_justification_missing = bool(
        needs_sample_justification and not sample_justification.strip()
    )
    return EstimatePanel(
        {
            "mean": memo.mean,
            "median": memo.median,
            "min": memo.min,
            "count": memo.remaining_count,
            "requires_justification": needs_sample_justification,
        },
        counted_candidate_ids=memo.counted_candidate_ids,
        unit_confirmed_candidate_ids=set(memo.counted_candidate_ids) & other_unit_ids,
        discarded_candidate_ids=memo.discarded_candidate_ids,
        flagged_candidate_ids=memo.flagged_candidate_ids,
        manually_disregarded_candidate_ids=memo.manually_disregarded_candidate_ids,
        calculation_memo=memo,
        estimated_value=memo.estimated_value,
        estimation_method=effective_method_value,
        estimation_method_label=estimation_method_label,
        method_source=method_source_value,
        survey_method=survey_method,
        survey_method_label=survey_method_label,
        item_method=item_method,
        method_justification=method_justification,
        method_justification_missing=method_justification_missing,
        sample_justification=sample_justification,
        sample_justification_missing=sample_justification_missing,
        estimate_below_centavo=is_estimate_below_centavo(memo.estimated_value),
    )


def build_estimate_panel(
    item,
    decisions: dict,
    candidates: list[Any],
) -> dict:
    if item is None:
        return _compute_item_estimate_panel(None, {}, [], unit_confirmations={})

    survey_method = ""
    item_estimation = None
    manual_disregards: dict[int, str] = {}
    unit_confirmations: dict[int, tuple[str, str]] = {}
    if isinstance(item, RequestedItem) and item.pk is not None and not item._state.adding:
        price_survey = PriceSurvey.objects.filter(procurement_id=item.procurement_id).first()
        if price_survey is not None:
            survey_method = price_survey.estimation_method
        item_estimation = ItemEstimation.objects.filter(item=item).first()
        manual_disregards = dict(
            ScreeningDecision.objects.filter(
                item=item,
                decision=ScreeningDecision.Decision.ACCEPT,
                manually_disregarded=True,
            ).values_list("candidate_id", "disregard_justification")
        )
        unit_confirmations = {
            candidate_id: (unit, justification)
            for candidate_id, unit, justification in ScreeningDecision.objects.filter(
                item=item, decision=ScreeningDecision.Decision.ACCEPT
            )
            .exclude(equivalent_to_unit="")
            .values_list("candidate_id", "equivalent_to_unit", "unit_equivalence_justification")
        }

    return _compute_item_estimate_panel(
        item,
        decisions,
        candidates,
        survey_method=survey_method,
        item_estimation=item_estimation,
        manual_disregards=manual_disregards,
        unit_confirmations=unit_confirmations,
    )


def summarize_loaded_procurement_estimation(
    items: list[RequestedItem],
    *,
    price_survey: PriceSurvey | None,
    item_estimations: dict[int, ItemEstimation],
    accepted_ids_by_item: dict[int, list[int]],
    manual_disregards_by_item: dict[int, dict[int, str]],
    public_items: dict[int, Any],
    unit_confirmations_by_item: dict[int, dict[int, tuple[str, str]]],
) -> ProcurementEstimationSummary:
    """Compute estimation summary from pre-loaded (or locked) survey/item/decision rows.

    `unit_confirmations_by_item` is required: a price in another unit counts only with its
    confirmation, so a caller that forgets it would show a different calculation.
    """
    survey_method = price_survey.estimation_method if price_survey is not None else ""
    survey_pending: list[PendingRequirement] = []
    if price_survey is None or not price_survey.methodology_justification.strip():
        survey_pending.append(PendingRequirement.METHODOLOGY_JUSTIFICATION_MISSING)
    survey_pending_tuple = tuple(survey_pending)
    survey_pending_labels = tuple(PENDING_REQUIREMENT_LABELS[p] for p in survey_pending_tuple)

    if not items:
        return ProcurementEstimationSummary(
            survey_pending=survey_pending_tuple,
            survey_pending_labels=survey_pending_labels,
            item_summaries={},
            items=(),
        )

    item_summaries: dict[int, ItemEstimationSummary] = {}
    for item in items:
        accepted_ids = accepted_ids_by_item.get(item.id, [])
        panel_candidates, _ = _resolve_accepted_candidates(
            item, accepted_ids, public_items=public_items
        )
        item_decisions = {cid: ScreeningDecision.Decision.ACCEPT for cid in accepted_ids}
        panel = _compute_item_estimate_panel(
            item,
            item_decisions,
            panel_candidates,
            survey_method=survey_method,
            item_estimation=item_estimations.get(item.id),
            manual_disregards=manual_disregards_by_item.get(item.id, {}),
            unit_confirmations=unit_confirmations_by_item.get(item.id, {}),
        )

        pending: list[PendingRequirement] = []
        if not panel["estimation_method"]:
            pending.append(PendingRequirement.METHOD_NOT_CHOSEN)
        if panel["method_justification_missing"]:
            pending.append(PendingRequirement.METHOD_JUSTIFICATION_MISSING)
        if panel["count"] == 0:
            pending.append(PendingRequirement.NO_PRICES_IN_CALCULATION)
        else:
            if panel["sample_justification_missing"]:
                pending.append(PendingRequirement.SAMPLE_JUSTIFICATION_MISSING)
            if panel["estimate_below_centavo"]:
                pending.append(PendingRequirement.ESTIMATE_BELOW_CENTAVO)

        pending_tuple = tuple(pending)
        item_summaries[item.id] = ItemEstimationSummary(
            estimated_value=panel["estimated_value"],
            pending=pending_tuple,
            pending_labels=tuple(PENDING_REQUIREMENT_LABELS[p] for p in pending_tuple),
            calculation_memo=panel["calculation_memo"],
            effective_method=panel["estimation_method"],
            method_source=panel["method_source"],
            method_justification=panel["method_justification"],
            sample_justification=panel["sample_justification"],
            price_count=panel["count"],
        )

    return ProcurementEstimationSummary(
        survey_pending=survey_pending_tuple,
        survey_pending_labels=survey_pending_labels,
        item_summaries=item_summaries,
        items=tuple(items),
    )


@dataclass(frozen=True)
class EstimationRows:
    """Rows the estimation summary reads, each table loaded once."""

    items: list[RequestedItem]
    item_estimations: dict[int, ItemEstimation]
    accepted_ids_by_item: dict[int, list[int]]
    manual_disregards_by_item: dict[int, dict[int, str]]
    public_items: dict[int, Any]
    unit_confirmations_by_item: dict[int, dict[int, tuple[str, str]]]


def load_estimation_rows(procurement, *, lock: bool = False) -> EstimationRows:
    """Read the summary's rows, each table once. With lock, take them FOR UPDATE in RF28 order:
    requested items, item estimations, screening decisions, public items."""
    from ingestion.models import PublicItem

    items_query = procurement.requested_items.order_by("id").prefetch_related(
        "department_quantities"
    )
    items = list(items_query.select_for_update() if lock else items_query)
    if not items:
        return EstimationRows(
            items=[],
            item_estimations={},
            accepted_ids_by_item={},
            manual_disregards_by_item={},
            public_items={},
            unit_confirmations_by_item={},
        )

    item_ids = [item.id for item in items]
    estimations_query = ItemEstimation.objects.filter(item_id__in=item_ids).order_by("pk")
    item_estimations = {
        est.item_id: est
        for est in (estimations_query.select_for_update() if lock else estimations_query)
    }

    decisions_query = ScreeningDecision.objects.filter(
        item_id__in=item_ids,
        decision=ScreeningDecision.Decision.ACCEPT,
    ).order_by("pk")
    if lock:
        decisions_query = decisions_query.select_for_update()
    accepted_ids_by_item: dict[int, list[int]] = {item_id: [] for item_id in item_ids}
    manual_disregards_by_item: dict[int, dict[int, str]] = {item_id: {} for item_id in item_ids}
    unit_confirmations_by_item: dict[int, dict[int, tuple[str, str]]] = {
        item_id: {} for item_id in item_ids
    }
    for (
        row_item_id,
        candidate_id,
        manually_disregarded,
        disregard_justification,
        equivalent_to_unit,
        unit_justification,
    ) in decisions_query.values_list(
        "item_id",
        "candidate_id",
        "manually_disregarded",
        "disregard_justification",
        "equivalent_to_unit",
        "unit_equivalence_justification",
    ):
        accepted_ids_by_item[row_item_id].append(candidate_id)
        if manually_disregarded:
            manual_disregards_by_item[row_item_id][candidate_id] = disregard_justification
        if equivalent_to_unit:
            unit_confirmations_by_item[row_item_id][candidate_id] = (
                equivalent_to_unit,
                unit_justification,
            )
    for accepted_ids in accepted_ids_by_item.values():
        accepted_ids.sort()

    candidate_ids = sorted({cid for ids in accepted_ids_by_item.values() for cid in ids})
    public_items: dict[int, Any] = {}
    if candidate_ids:
        public_query = PublicItem.objects.filter(pk__in=candidate_ids).order_by("pk")
        public_items = {
            pi.pk: pi for pi in (public_query.select_for_update() if lock else public_query)
        }

    return EstimationRows(
        items=items,
        item_estimations=item_estimations,
        accepted_ids_by_item=accepted_ids_by_item,
        manual_disregards_by_item=manual_disregards_by_item,
        public_items=public_items,
        unit_confirmations_by_item=unit_confirmations_by_item,
    )


def summarize_procurement_estimation(
    procurement,
    *,
    price_survey: PriceSurvey | None = None,
) -> ProcurementEstimationSummary:
    """Batch-compute item estimated values and survey/item pending requirements."""
    rows = load_estimation_rows(procurement)
    return summarize_loaded_procurement_estimation(
        rows.items,
        price_survey=price_survey,
        item_estimations=rows.item_estimations,
        accepted_ids_by_item=rows.accepted_ids_by_item,
        manual_disregards_by_item=rows.manual_disregards_by_item,
        public_items=rows.public_items,
        unit_confirmations_by_item=rows.unit_confirmations_by_item,
    )


def can_close_price_survey(
    price_survey: PriceSurvey | None,
    estimation_summary: ProcurementEstimationSummary,
) -> bool:
    """Return whether the survey is started, has items, and has zero pending requirements."""
    return bool(
        price_survey is not None
        and price_survey.started_at is not None
        and estimation_summary.item_summaries
        and not estimation_summary.survey_pending
        and all(not s.pending for s in estimation_summary.item_summaries.values())
    )


def get_item_decisions(item) -> dict[int, str]:
    if item is None:
        return {}
    return dict(ScreeningDecision.objects.filter(item=item).values_list("candidate_id", "decision"))


def _resolve_accepted_candidates(
    item,
    accepted_ids: list[int],
    *,
    current_candidates: list[Any] | None = None,
    public_items: dict[int, Any] | None = None,
) -> tuple[list[Candidate], int]:
    from ingestion.models import PublicItem

    current_by_id = {c.id: c for c in (current_candidates or [])}
    if public_items is None:
        missing_ids = [aid for aid in accepted_ids if aid not in current_by_id]
        public_items = (
            {
                pi.pk: pi
                for pi in PublicItem.objects.filter(pk__in=missing_ids).prefetch_related(
                    "raw_records"
                )
            }
            if missing_ids
            else {}
        )

    panel_candidates: list[Candidate] = []
    out_of_list_accepted_count = 0
    for accepted_id in accepted_ids:
        if accepted_id in current_by_id:
            panel_candidates.append(as_candidate(current_by_id[accepted_id]))
            continue

        public_item = public_items.get(accepted_id)
        if public_item is not None:
            panel_candidates.append(candidate_from_public_item(public_item, item_id=item.id))
            out_of_list_accepted_count += 1
            continue

        demo_candidate = demo_data.get_candidate(accepted_id)
        if demo_candidate is not None and demo_candidate.item_id == item.id:
            panel_candidates.append(as_candidate(demo_candidate))
            out_of_list_accepted_count += 1

    return panel_candidates, out_of_list_accepted_count


def _load_accepted_candidates(
    item,
    current_candidates: list[Any] | None = None,
    *,
    item_decisions: dict[int, str] | None = None,
) -> tuple[dict[int, str], list[Candidate], int]:
    if item_decisions is None:
        item_decisions = get_item_decisions(item)

    accepted_ids = sorted(
        accepted_id
        for accepted_id, value in item_decisions.items()
        if value == ScreeningDecision.Decision.ACCEPT
    )
    panel_candidates, out_of_list_accepted_count = _resolve_accepted_candidates(
        item, accepted_ids, current_candidates=current_candidates
    )
    return item_decisions, panel_candidates, out_of_list_accepted_count


def build_item_estimate_panel(
    item,
    current_candidates: list[Any] | None = None,
    *,
    item_decisions: dict[int, str] | None = None,
) -> tuple[dict, int]:
    """Build the estimate panel from all accepted candidates of an item."""
    if item is None:
        return build_estimate_panel(None, {}, candidates=[]), 0

    item_decisions, panel_candidates, out_of_list_accepted_count = _load_accepted_candidates(
        item, current_candidates=current_candidates, item_decisions=item_decisions
    )
    estimate = build_estimate_panel(item, item_decisions, candidates=panel_candidates)
    return estimate, out_of_list_accepted_count


def _fetch_awarded_price_within_page_budget(public_item: Any) -> None:
    """Apply the PNCP awarded price only if the lookup ends within the page budget.

    Only the network lookup runs on the worker thread. The page thread applies an answer that
    arrives in time; a late one is recorded as a failure, so nothing is written after the
    response leaves and a second click does not open another lookup.
    """
    from concurrent.futures import ThreadPoolExecutor, wait

    if not has_pending_result(public_item) or is_fetch_failure_cached(public_item):
        return

    def _fetch_network_only() -> Any:
        try:
            return fetch_item_results_network(public_item, timeout=ON_DEMAND_FETCH_TIMEOUT_SECONDS)
        finally:
            connections.close_all()

    executor = ThreadPoolExecutor(max_workers=1)
    future = executor.submit(_fetch_network_only)
    done, _ = wait([future], timeout=PAGE_FETCH_BUDGET_SECONDS)
    executor.shutdown(wait=False, cancel_futures=True)
    if not done:
        record_fetch_failure(public_item)
        return
    try:
        record = future.result()
    except httpx.PoolTimeout:
        # Local connection-pool contention is not a PNCP outage; retry on next open.
        return
    except Exception:
        record_fetch_failure(public_item)
        return
    with contextlib.suppress(Exception):
        apply_fetched_item_result_record(public_item, record)


def _read_clock() -> int:
    """Microseconds, which a JavaScript number still holds exactly."""
    return time.time_ns() // 1000


def _render_panel_answer(request, template: str, context: dict[str, Any], *, read_at: int):
    """Render an answer that repaints the calculation panel, with the instant its data was read.

    Answers can reach the browser out of order. `read_at` is taken after the change is committed and
    before the panel is computed, so the answer with the highest one includes all the others, and
    `static/js/panel_updates.js` ignores what arrives late.
    """
    response = render(request, template, context)
    response["X-Read-At"] = str(read_at)
    return response


@require_POST
def decide(request, candidate_id):
    from ingestion.models import PublicItem

    item_id_raw = request.POST.get("item_id")
    if item_id_raw is not None and item_id_raw != "":
        try:
            requested_item_id = int(item_id_raw)
        except ValueError as exc:
            raise Http404("Item not found") from exc
    else:
        requested_item_id = None

    pi = PublicItem.objects.filter(pk=candidate_id).prefetch_related("raw_records").first()
    if pi is not None:
        candidate = candidate_from_public_item(pi, item_id=requested_item_id)
    else:
        candidate = demo_data.get_candidate(candidate_id)

    if candidate is None:
        raise Http404("Candidate not found")

    decision = request.POST.get("decision")
    if decision not in ScreeningDecision.Decision.values:
        return HttpResponseBadRequest(b"Invalid decision")

    item_id = (
        requested_item_id if requested_item_id is not None else getattr(candidate, "item_id", None)
    )
    if item_id is None:
        return HttpResponseBadRequest(b"Requested item is required")

    item = get_item(item_id)
    if item is None:
        raise Http404("Item not found")
    item_unit = item.unit

    if pi is not None:
        _fetch_awarded_price_within_page_budget(pi)
        candidate = candidate_from_public_item(pi, item_id=item_id)

    change_screening_decision(
        item=item, candidate_id=candidate_id, action=decision, decided_by=request.user
    )
    read_at = _read_clock()

    expected_price = parse_expected_price(request.POST.get("expected_price"))
    item_query = compose_item_query(item)
    cleaned_query = sanitize_screening_query(request.POST.get("query"))
    is_item_text = not cleaned_query or cleaned_query == item_query
    current_query = item_query if is_item_text else cleaned_query
    cand_price = getattr(candidate, "price", None)
    prox = (
        compute_proximity(cand_price, expected_price, candidate.unit, item_unit)
        if cand_price is not None
        else None
    )
    proximity = format_proximity(cand_price, expected_price, prox, candidate.unit, item_unit)

    item_decisions, accepted_candidates, _ = _load_accepted_candidates(
        item, current_candidates=[candidate]
    )
    estimate = build_estimate_panel(item, item_decisions, candidates=accepted_candidates)
    oob_candidates = [c for c in accepted_candidates if c.id != candidate.id]
    survey = PriceSurvey.objects.filter(procurement_id=item.procurement_id).first()
    price_age_ref_date = resolve_price_age_reference_date(survey)
    result_date = getattr(candidate, "result_date", None)
    old_contract_date = (
        result_date if is_older_than_one_year(result_date, price_age_ref_date) else None
    )

    return _render_panel_answer(
        request,
        "pricing/_candidate_decision.html",
        {
            "candidate": candidate,
            "decision": decision,
            "proximity": proximity,
            "expected_price": expected_price,
            "current_query": current_query,
            "is_item_text": is_item_text,
            "item_unit": item_unit,
            "item_id": item.id,
            "estimate": estimate,
            "oob_estimate": estimate,
            "oob_candidates": oob_candidates,
            "oob_old_contract_date": old_contract_date,
            "out_of_list": request.POST.get("out_of_list") == "1",
            "answer_unit_row": True,
            "unit_form": False,
            "focus_unit": True,
        },
        read_at=read_at,
    )


def screening(request, item_id):
    """Render item price screening; caches fetched PNCP RawRecords and awarded prices on GET."""
    item = get_item(item_id)
    if item is None:
        raise Http404("Item not found")
    if not request.GET:
        resume = _resume_url(request, item)
        if resume is not None:
            return redirect(resume)

    procurement = get_procurement_for_item(item_id)
    price_survey = PriceSurvey.record_started(procurement) if procurement is not None else None

    raw_expected_price = request.GET.get("expected_price")
    expected_price = parse_expected_price(raw_expected_price)
    expected_price_ignored = bool(
        raw_expected_price and raw_expected_price.strip() and expected_price is None
    )

    current_query, is_item_text, query_truncated = resolve_screening_query(
        item, request.GET.get("query")
    )
    long_description_warning = (
        LONG_DESCRIPTION_WARNING_MESSAGE
        if is_item_text and is_long_description(item.description)
        else None
    )

    current_page = parse_screening_page(request.GET.get("page"))
    filters, price_range_problem, quantity_range_problem = read_filters(request.GET)
    start_position = (current_page - 1) * MAX_SCREENING_CANDIDATES + 1

    date_window = get_screening_date_window()

    search_result = run_screening_search(
        item,
        expected_price=expected_price,
        search_fn=search_function,
        limit=MAX_SCREENING_CANDIDATES,
        query_override=current_query,
        page=current_page,
        filters=filters,
    )
    record_screening_query(item, current_query, is_item_text=is_item_text)
    candidates = search_result.candidates

    decisions = get_item_decisions(item)
    _, panel_candidates, out_of_list_accepted_count = _load_accepted_candidates(
        item, current_candidates=candidates, item_decisions=decisions
    )
    estimate = build_estimate_panel(item, decisions, candidates=panel_candidates)
    current_candidate_ids = {c.id for c in candidates}
    out_of_list_candidates = [c for c in panel_candidates if c.id not in current_candidate_ids]

    proximities = {
        candidate.id: format_proximity(
            candidate.price,
            expected_price,
            compute_proximity(candidate.price, expected_price, candidate.unit, item.unit),
            candidate.unit,
            item.unit,
        )
        for candidate in candidates
    }
    age_reference_date = resolve_price_age_reference_date(price_survey)
    old_contract_dates = {
        candidate.id: candidate.result_date
        for candidate in (*candidates, *out_of_list_candidates)
        if getattr(candidate, "result_date", None) is not None
        and is_older_than_one_year(candidate.result_date, age_reference_date)
    }

    if corpus_info_function is not get_corpus_info or search_function is default_search_function:
        corpus_info = corpus_info_function()
    else:
        corpus_info = None

    outcome = resolve_screening_outcome(search_result.outcome, corpus_info, date_window)
    indexed = corpus_info.indexed_items_count if corpus_info else 0
    db_count = corpus_info.db_items_count if corpus_info else 0
    index_range = (
        (corpus_info.start_date, corpus_info.end_date)
        if corpus_info and corpus_info.start_date and corpus_info.end_date
        else None
    )
    searched_period = format_searched_period(
        date_window,
        index_range,
        candidate_count=len(candidates),
        start_position=start_position,
        awarded_only=filters.awarded_only,
        in_range=filters.by_range,
        place_label=filters.place.label if filters.place else "",
    )
    outcome_message = format_outcome_message(
        outcome,
        indexed=indexed,
        db_count=db_count,
        date_window=date_window,
        index_range=index_range,
    )
    if outcome == SearchOutcome.NO_MATCH and not candidates and search_result.had_raw_matches:
        if current_page > 1:
            outcome_message = NO_MORE_PAGE_RESULTS_MESSAGE
        elif filters.needs_scan and search_result.pncp_failure_count:
            outcome_message = NO_KNOWN_MATCH_MESSAGE
        elif filters.by_unit or filters.by_quantity:
            outcome_message = _unit_or_quantity_message(filters)
        elif filters.by_range:
            outcome_message = (
                NO_AWARDED_MATCH_IN_RANGE_MESSAGE
                if filters.awarded_only
                else NO_MATCH_IN_RANGE_MESSAGE
            )
        elif filters.awarded_only:
            outcome_message = NO_AWARDED_MATCH_MESSAGE
    pncp_notice = format_pncp_failure_notice(
        search_result.pncp_failure_count, filtered=filters.needs_scan
    )
    show_partial_corpus_note = bool(
        corpus_info
        and corpus_info.is_partial
        and not corpus_info.model_error
        and not corpus_info.qdrant_error
        and not corpus_info.db_error
        and not corpus_info.empty_index
        and corpus_info.indexed_items_count > 0
        and outcome in (SearchOutcome.FOUND, SearchOutcome.NO_MATCH)
    )
    record_screening_presentation(
        item=item,
        user=request.user,
        query_text=current_query,
        is_item_text=is_item_text,
        expected_price=expected_price,
        date_window=date_window,
        corpus_info=corpus_info,
        outcome=outcome,
        pncp_failure_count=search_result.pncp_failure_count,
        candidates=candidates,
        proximities=proximities,
        partial_corpus_warned=show_partial_corpus_note,
        start_position=start_position,
        filters=filters,
    )

    has_previous_page = current_page > 1
    has_next_page = search_result.has_next_page
    previous_page_url = (
        _build_screening_url(
            item.id,
            query=current_query,
            is_item_text=is_item_text,
            expected_price=expected_price,
            filters=filters,
            page=current_page - 1,
        )
        if has_previous_page
        else ""
    )
    next_page_url = (
        _build_screening_url(
            item.id,
            query=current_query,
            is_item_text=is_item_text,
            expected_price=expected_price,
            filters=filters,
            page=current_page + 1,
        )
        if has_next_page
        else ""
    )
    query_reset_url = _build_screening_url(
        item.id,
        expected_price=expected_price,
        filters=filters,
    )

    item_ids = [sibling.id for sibling in procurement.items] if procurement is not None else []

    return render(
        request,
        "pricing/screening.html",
        {
            "procurement": procurement,
            "item": item,
            "item_number": item_ids.index(item.id) + 1 if item.id in item_ids else None,
            "item_total": len(item_ids),
            "item_id": item.id,
            "candidates": candidates,
            "decisions": decisions,
            "proximities": proximities,
            "old_contract_dates": old_contract_dates,
            "expected_price": expected_price,
            "expected_price_ignored": expected_price_ignored,
            "current_query": current_query,
            "is_item_text": is_item_text,
            "query_truncated": query_truncated,
            "long_description_warning": long_description_warning,
            "estimate": estimate,
            "out_of_list_accepted_count": out_of_list_accepted_count,
            "out_of_list_candidates": out_of_list_candidates,
            "corpus_info": corpus_info,
            "searched_period": searched_period,
            "search_outcome": outcome,
            "outcome_message": outcome_message,
            "pncp_notice": pncp_notice,
            "show_partial_corpus_note": show_partial_corpus_note,
            "current_page": current_page,
            "has_previous_page": has_previous_page,
            "has_next_page": has_next_page,
            "previous_page_url": previous_page_url,
            "next_page_url": next_page_url,
            "awarded_only": filters.awarded_only,
            "filters": filters,
            "place_groups": PLACE_GROUPS,
            "unit_choices": _unit_choices(item),
            "low_band_candidate_id": next(
                (c.id for c in candidates if comparability_band(c.similarity) == "low"), None
            ),
            "price_range_problem": price_range_problem,
            "quantity_range_problem": quantity_range_problem,
            "query_reset_url": query_reset_url,
            "resumed": request.GET.get(RESUMED_PARAM) == "1",
            "carried_notice": (
                _carried_notice(filters) if request.GET.get(CARRIED_PARAM) == "1" else ""
            ),
            "fresh_search_url": f"{reverse('pricing:screening', args=[item.id])}?{FRESH_PARAM}=1",
        },
    )


def _unit_choices(item) -> list[tuple[str, str]]:
    """Options of the unit select: any unit, the unit of the item, then the item form units."""
    spec = UNIT_MANIFEST.get(item.unit)
    item_unit = spec.display_name.capitalize() if spec is not None else ""
    same_as_item = f"Igual à do item ({item_unit})" if item_unit else "Igual à do item"
    return [("", "Qualquer unidade"), (SAME_AS_ITEM, same_as_item), *get_unit_choices()]


def _unit_or_quantity_message(filters: ScreeningFilters) -> str:
    """The empty-list message, naming the unit and quantity filters that were on."""
    if filters.by_unit and filters.by_quantity:
        return NO_UNIT_AND_QUANTITY_MATCH_MESSAGE
    if filters.by_unit:
        return NO_UNIT_MATCH_MESSAGE
    return NO_QUANTITY_MATCH_MESSAGE


def _is_known_method(estimation_method: str) -> bool:
    return estimation_method in {"", *(method.value for method in EstimationMethod)}


def _record_survey_form(request, procurement) -> PriceSurvey:
    return PriceSurvey.record(
        procurement=procurement,
        estimation_method=request.POST.get("estimation_method", ""),
        methodology_justification=(request.POST.get("methodology_justification") or "").strip(),
    )


@require_POST
def survey(request, procurement_id: int):
    """Save procurement-wide estimation method and free-text methodology justification."""
    procurement = get_procurement(procurement_id)
    if procurement is None:
        raise Http404("Procurement not found")

    if not _is_known_method(request.POST.get("estimation_method", "")):
        return HttpResponseBadRequest(b"Invalid estimation method")
    _record_survey_form(request, procurement)
    return redirect(procurement_detail_url(procurement.id, "price-survey"))


def render_refusal(request, procurement, *, heading: str, reasons: Sequence[str]):
    """Answer a refused action with a page that gives the reasons and the way back."""
    return render(
        request,
        "pricing/refusal.html",
        {"procurement": procurement, "heading": heading, "reasons": reasons},
        status=400,
    )


@require_POST
def close_survey(request, procurement_id: int):
    """Close a procurement price survey when eligible; idempotent if already closed.

    The button shares the form with the method and its justification, so closing saves them first:
    a survey is never closed with a method other than the one on the page.
    """
    from pricing.issuance import NOT_CLOSED, issue_blockers

    procurement = get_procurement(procurement_id)
    if procurement is None:
        raise Http404("Procurement not found")
    if not _is_known_method(request.POST.get("estimation_method", "")):
        return HttpResponseBadRequest(b"Invalid estimation method")

    reasons: list[str] | None = None
    with transaction.atomic():
        price_survey = (
            PriceSurvey.objects.select_for_update().filter(procurement=procurement).first()
        )
        if price_survey is not None and price_survey.closed_at is not None:
            return redirect(procurement_detail_url(procurement.id, "price-survey"))
        if price_survey is not None and "methodology_justification" in request.POST:
            price_survey = _record_survey_form(request, procurement)

        estimation_summary = summarize_procurement_estimation(
            procurement, price_survey=price_survey
        )
        if not can_close_price_survey(price_survey, estimation_summary):
            reasons = [
                reason
                for reason in issue_blockers(price_survey, estimation_summary)
                if reason != NOT_CLOSED
            ]
            transaction.set_rollback(True)
        else:
            PriceSurvey.close(procurement)
    if reasons is not None:
        # Rendered after the block: a transaction marked for rollback cannot run the page's queries.
        return render_refusal(
            request, procurement, heading="A pesquisa não foi encerrada", reasons=reasons
        )
    return redirect(procurement_detail_url(procurement.id, "price-survey"))


@require_POST
def item_method(request, item_id: int):
    """Save or reset item-level estimation method override and return OOB estimate panel."""
    item = get_item(item_id)
    if item is None:
        raise Http404("Item not found")

    action = request.POST.get("action", "")
    if action == "reset":
        ItemEstimation.record_method(
            item=item,
            estimation_method="",
            method_justification="",
        )
    else:
        estimation_method = request.POST.get("estimation_method", "")
        valid_methods = {"", *(m.value for m in EstimationMethod)}
        if estimation_method not in valid_methods:
            return HttpResponseBadRequest(b"Invalid estimation method")

        method_justification = (
            ""
            if estimation_method == ""
            else (request.POST.get("method_justification") or "").strip()
        )
        ItemEstimation.record_method(
            item=item,
            estimation_method=estimation_method,
            method_justification=method_justification,
        )

    read_at = _read_clock()
    # The criterion of the method decides which prices count, so every stamp may change.
    decisions, accepted_candidates, _ = _load_accepted_candidates(item, current_candidates=None)
    return _render_panel_answer(
        request,
        "pricing/_item_method_oob.html",
        {
            "estimate": build_estimate_panel(item, decisions, candidates=accepted_candidates),
            "item_id": item.id,
            "item_unit": item.unit,
            "oob_candidates": accepted_candidates,
        },
        read_at=read_at,
    )


@require_POST
def sample_justification(request, item_id: int):
    """Save item-level sample justification (< 3 prices) and return OOB estimate panel."""
    item = get_item(item_id)
    if item is None:
        raise Http404("Item not found")

    justification = (request.POST.get("sample_justification") or "").strip()
    ItemEstimation.record_sample_justification(
        item=item,
        sample_justification=justification,
    )
    read_at = _read_clock()
    estimate, _ = build_item_estimate_panel(item)
    return _render_panel_answer(
        request,
        "pricing/_estimate_panel.html",
        {
            "estimate": estimate,
            "item_id": item.id,
            "hx_swap_oob": True,
        },
        read_at=read_at,
    )


@require_POST
def disregard(request, item_id: int, candidate_id: int):
    """Manually disregard or restore an accepted candidate and return OOB fragments."""
    from ingestion.models import PublicItem

    item = get_item(item_id)
    if item is None:
        raise Http404("Item not found")

    pi = PublicItem.objects.filter(pk=candidate_id).prefetch_related("raw_records").first()
    if pi is not None:
        candidate = candidate_from_public_item(pi, item_id=item.id)
    else:
        raw_demo = demo_data.get_candidate(candidate_id)
        candidate = as_candidate(raw_demo) if raw_demo is not None else None

    if candidate is None:
        raise Http404("Candidate not found")

    if request.POST.get("action") == "restore":
        try:
            change_screening_decision(
                item=item,
                candidate_id=candidate_id,
                action=ScreeningDecisionEvent.Action.RESTORE,
                decided_by=request.user,
            )
        except ValueError as exc:
            return HttpResponseBadRequest(str(exc).encode())
    else:
        justification = (request.POST.get("justification") or "").strip()
        if not justification:
            return HttpResponseBadRequest(b"Disregard justification is required")
        item_decisions, accepted_candidates, _ = _load_accepted_candidates(
            item, current_candidates=[candidate]
        )
        current_estimate = build_estimate_panel(
            item, item_decisions, candidates=accepted_candidates
        )
        if candidate_id not in current_estimate["flagged_candidate_ids"]:
            return HttpResponseBadRequest(b"Only flagged prices can be manually disregarded.")
        try:
            change_screening_decision(
                item=item,
                candidate_id=candidate_id,
                action=ScreeningDecisionEvent.Action.DISREGARD,
                decided_by=request.user,
                justification=justification,
            )
        except ValueError as exc:
            return HttpResponseBadRequest(str(exc).encode())

    read_at = _read_clock()
    item_decisions, accepted_candidates, _ = _load_accepted_candidates(
        item, current_candidates=[candidate]
    )
    expected_price = parse_expected_price(request.POST.get("expected_price"))
    item_query = compose_item_query(item)
    cleaned_query = sanitize_screening_query(request.POST.get("query"))
    is_item_text = not cleaned_query or cleaned_query == item_query
    current_query = item_query if is_item_text else cleaned_query
    cand_price = getattr(candidate, "price", None)
    prox = (
        compute_proximity(cand_price, expected_price, candidate.unit, item.unit)
        if cand_price is not None
        else None
    )
    proximity = format_proximity(cand_price, expected_price, prox, candidate.unit, item.unit)

    estimate = build_estimate_panel(item, item_decisions, candidates=accepted_candidates)

    return _render_panel_answer(
        request,
        "pricing/_disregard_oob.html",
        {
            "candidate": candidate,
            "decision": item_decisions.get(candidate_id, ScreeningDecision.Decision.ACCEPT),
            "proximity": proximity,
            "expected_price": expected_price,
            "current_query": current_query,
            "is_item_text": is_item_text,
            "item_unit": item.unit,
            "item_id": item.id,
            "estimate": estimate,
            "oob_candidates": [c for c in accepted_candidates if c.id != candidate_id],
        },
        read_at=read_at,
    )


UNIT_JUSTIFICATION_REQUIRED = "Escreva por que é equivalente."


def _render_unit_row(
    request,
    item,
    candidate,
    *,
    out_of_list: bool,
    unit_form: bool,
    unit_error: str = "",
):
    """The unit row of one accepted price, with the form open or the warning, as it is shown."""
    item_decisions, accepted_candidates, _ = _load_accepted_candidates(
        item, current_candidates=[candidate]
    )
    return render(
        request,
        "pricing/_unit_row.html",
        {
            "candidate": candidate,
            "item_id": item.id,
            "item_unit": item.unit,
            "estimate": build_estimate_panel(item, item_decisions, candidates=accepted_candidates),
            "out_of_list": out_of_list,
            "decision": ScreeningDecision.Decision.ACCEPT,
            "unit_form": unit_form,
            "unit_error": unit_error,
            "focus_unit": True,
        },
    )


@require_http_methods(["GET", "POST"])
def unit_equivalence(request, item_id: int, candidate_id: int):
    """The unit block of an accepted price in another unit, and the answer to its buttons.

    GET returns the block: the warning, or the form when it opens, and the warning again when the
    form is cancelled (`fechar=1`). POST confirms or withdraws the unit, and answers with the
    decision cell and the block, as `decide` does.
    """
    from ingestion.models import PublicItem

    item = get_item(item_id)
    if item is None:
        raise Http404("Item not found")

    pi = PublicItem.objects.filter(pk=candidate_id).prefetch_related("raw_records").first()
    if pi is not None:
        candidate = candidate_from_public_item(pi, item_id=item.id)
    else:
        raw_demo = demo_data.get_candidate(candidate_id)
        candidate = as_candidate(raw_demo) if raw_demo is not None else None
    if candidate is None:
        raise Http404("Candidate not found")

    if request.method == "GET":
        out_of_list = request.GET.get("out_of_list") == "1"
        opens = request.GET.get("fechar") != "1"
        return _render_unit_row(request, item, candidate, out_of_list=out_of_list, unit_form=opens)

    out_of_list = request.POST.get("out_of_list") == "1"
    action = request.POST.get("action")
    if action == "confirm_unit":
        event_action = ScreeningDecisionEvent.Action.CONFIRM_UNIT
        justification = (request.POST.get("justification") or "").strip()
        if not justification:
            # The form stays open with the reason. The answer goes to the block, not to the cell:
            # the page only swaps a 2xx answer, so the target is set by the answer itself.
            response = _render_unit_row(
                request,
                item,
                candidate,
                out_of_list=out_of_list,
                unit_form=True,
                unit_error=UNIT_JUSTIFICATION_REQUIRED,
            )
            prefix = "out-of-list-" if out_of_list else ""
            response["HX-Retarget"] = f"#{prefix}candidate-{candidate_id}-unit-row"
            response["HX-Reswap"] = "outerHTML"
            return response
    elif action == "withdraw_unit":
        event_action = ScreeningDecisionEvent.Action.WITHDRAW_UNIT
        justification = ""
    else:
        return HttpResponseBadRequest(b"Invalid unit action")
    try:
        change_screening_decision(
            item=item,
            candidate_id=candidate_id,
            action=event_action,
            decided_by=request.user,
            justification=justification,
        )
    except ValueError:
        return HttpResponseBadRequest("Este preço não pode mudar de unidade agora.".encode())

    read_at = _read_clock()
    item_decisions, accepted_candidates, _ = _load_accepted_candidates(
        item, current_candidates=[candidate]
    )
    estimate = build_estimate_panel(item, item_decisions, candidates=accepted_candidates)
    oob_candidates = [c for c in accepted_candidates if c.id != candidate.id]
    survey = PriceSurvey.objects.filter(procurement_id=item.procurement_id).first()
    price_age_ref_date = resolve_price_age_reference_date(survey)
    result_date = getattr(candidate, "result_date", None)
    old_contract_date = (
        result_date if is_older_than_one_year(result_date, price_age_ref_date) else None
    )
    expected_price = parse_expected_price(request.POST.get("expected_price"))
    item_query = compose_item_query(item)
    cleaned_query = sanitize_screening_query(request.POST.get("query"))
    is_item_text = not cleaned_query or cleaned_query == item_query
    current_query = item_query if is_item_text else cleaned_query

    return _render_panel_answer(
        request,
        "pricing/_candidate_decision.html",
        {
            "candidate": candidate,
            "decision": ScreeningDecision.Decision.ACCEPT,
            "proximity": None,
            "expected_price": expected_price,
            "current_query": current_query,
            "is_item_text": is_item_text,
            "item_unit": item.unit,
            "item_id": item.id,
            "estimate": estimate,
            "oob_estimate": estimate,
            "oob_candidates": oob_candidates,
            "oob_old_contract_date": old_contract_date,
            "out_of_list": out_of_list,
            "answer_unit_row": True,
            "unit_form": False,
            "focus_unit": action == "withdraw_unit",
            "focus_withdraw": action == "confirm_unit",
        },
        read_at=read_at,
    )
