import datetime
import threading
from decimal import Decimal
from io import StringIO

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from ingestion.client import PncpResponseError
from ingestion.models import PublicItem, RawRecord
from pricing import candidates, screening_warmup, views
from pricing.models import PriceSurvey, ScreeningDecision, ScreeningQuery
from procurement.models import Procurement, RequestedItem
from semantic_index.search import ScoredPublicItem
from semantic_index.system_model import SYSTEM_EMBEDDING_MODEL

pytestmark = pytest.mark.django_db


def _unexpected_lookup(public_item, timeout=None, fetch_fn=None):
    pytest.fail(f"unexpected PNCP lookup for public item {public_item.pk}")


def _make_public_item(
    pk: int,
    *,
    pending: bool,
    awarded_unit_price: Decimal | None = None,
) -> PublicItem:
    public_item = PublicItem.objects.create(
        id=pk,
        cnpj="00000000000007",
        year=2026,
        purchase_sequence=100 + pk,
        item_number=1,
        description=f"Candidato sintético {pk}",
        unit="pacote",
        quantity=Decimal("10"),
        estimated_unit_price=Decimal("30.00"),
        awarded_unit_price=awarded_unit_price,
        has_result=True,
        secret_budget=False,
        published_on=datetime.date(2026, 11, 1),
        agency_name=f"Órgão {pk}",
        agency_cnpj="00000000000007",
        state="PA",
        modality=6,
        item_kind="product",
    )
    itens = RawRecord.objects.create(
        endpoint=f"/api/pncp/v1/orgaos/00000000000007/compras/2026/{100 + pk}/itens",
        fetched_at=datetime.datetime(2026, 12, 22, 12, 0, tzinfo=datetime.UTC),
        status_code=200,
        payload=[{"numeroItem": 1, "temResultado": pending}],
    )
    public_item.raw_records.add(itens)
    return public_item


def _awarded_result(price: float) -> RawRecord:
    return RawRecord(
        endpoint="/api/pncp/v1/orgaos/00000000000007/compras/2026/1/itens/1/resultados",
        fetched_at=datetime.datetime(2026, 12, 22, 12, 5, tzinfo=datetime.UTC),
        status_code=200,
        payload=[
            {
                "numeroItem": 1,
                "situacaoCompraItemResultadoNome": "Informado",
                "dataCancelamento": None,
                "valorUnitarioHomologado": price,
            }
        ],
    )


@pytest.fixture(autouse=True)
def _no_pncp_lookup_by_default(monkeypatch):
    monkeypatch.setattr(candidates, "fetch_item_results_network", _unexpected_lookup)


def _make_procurement(title: str = "Processo sintético") -> Procurement:
    return Procurement.objects.create(title=title)


def _make_item(
    procurement: Procurement,
    *,
    short_description: str,
    description: str,
) -> RequestedItem:
    return RequestedItem.objects.create(
        procurement=procurement,
        short_description=short_description,
        description=description,
        quantity=Decimal("10"),
        unit="CAT:PCT",
    )


@pytest.fixture(autouse=True)
def _no_semantic_search_by_default(monkeypatch):
    monkeypatch.setattr(views, "search_function", lambda query, date_window, limit: [])


def test_warm_searches_each_item_with_the_query_window_and_limit_of_the_screen(monkeypatch):
    procurement = _make_procurement()
    first = _make_item(
        procurement,
        short_description="Papel sulfite",
        description="A4 branco, resma com 500 folhas",
    )
    second = _make_item(
        procurement,
        short_description="Caneta",
        description="Caneta esferográfica azul",
    )
    calls = []

    def fake_search(query, date_window, limit):
        calls.append((query, date_window, limit))
        return []

    monkeypatch.setattr(views, "search_function", fake_search)

    call_command("warm_screenings", str(procurement.id), stdout=StringIO())

    window = views.get_screening_date_window()
    assert calls == [
        (views.resolve_screening_query(first, None)[0], window, views.MAX_SCREENING_CANDIDATES),
        (views.resolve_screening_query(second, None)[0], window, views.MAX_SCREENING_CANDIDATES),
    ]


def test_warm_every_page_covers_the_next_pages_and_the_awarded_filter(monkeypatch):
    """What the screen can show without the option is the first page only."""
    procurement = _make_procurement()
    _make_item(procurement, short_description="Papel", description="Papel A4 branco")
    pool = [_make_public_item(7000 + n, pending=True) for n in range(30)]
    limits = []

    def search(*, query, date_window, limit):
        limits.append(limit)
        return [ScoredPublicItem(item=item, score=0.9) for item in pool[:limit]]

    monkeypatch.setattr(views, "search_function", search)
    looked_up = []

    def fetch(public_item, timeout=None, fetch_fn=None):
        looked_up.append(public_item.pk)
        return _awarded_result(10.0)

    monkeypatch.setattr(candidates, "fetch_item_results_network", fetch)
    out = StringIO()

    call_command("warm_screenings", str(procurement.id), "--every-page", stdout=out)

    assert limits == [views.MAX_SCREENING_CANDIDATES, views.FILTER_SCAN_CAP]
    assert looked_up == [item.pk for item in pool]
    # A candidate that both searches bring counts once.
    assert "candidates 30  already priced 0  fetched now 30" in out.getvalue()


def test_warm_visits_the_procurements_in_the_order_given(monkeypatch):
    first_procurement = _make_procurement("Processo A")
    second_procurement = _make_procurement("Processo B")
    first = _make_item(first_procurement, short_description="Papel", description="Papel A4")
    second = _make_item(second_procurement, short_description="Caneta", description="Caneta azul")
    queries = []

    def fake_search(query, date_window, limit):
        queries.append(query)
        return []

    monkeypatch.setattr(views, "search_function", fake_search)

    call_command(
        "warm_screenings",
        str(second_procurement.id),
        str(first_procurement.id),
        stdout=StringIO(),
    )

    assert queries == [
        views.resolve_screening_query(second, None)[0],
        views.resolve_screening_query(first, None)[0],
    ]


def _search_returns(monkeypatch, *public_items: PublicItem) -> None:
    results = [ScoredPublicItem(item=public_item, score=0.9) for public_item in public_items]
    monkeypatch.setattr(views, "search_function", lambda query, date_window, limit: results)


def test_warm_stores_the_awarded_price_of_a_pending_candidate_with_a_fifteen_second_lookup(
    monkeypatch,
):
    procurement = _make_procurement()
    _make_item(procurement, short_description="Papel sulfite", description="A4 branco")
    pending = _make_public_item(9101, pending=True)
    _search_returns(monkeypatch, pending)
    lookups = []

    def fake_lookup(public_item, timeout=None, fetch_fn=None):
        lookups.append(
            (public_item.pk, timeout, threading.current_thread() is threading.main_thread())
        )
        return _awarded_result(10.0)

    monkeypatch.setattr(candidates, "fetch_item_results_network", fake_lookup)

    call_command("warm_screenings", str(procurement.id), stdout=StringIO())

    # One lookup at a time on the calling thread: the page budget and its worker pool are not used.
    assert lookups == [(9101, 15.0, True)]
    pending.refresh_from_db()
    assert pending.awarded_unit_price == Decimal("10.00")
    assert candidates.is_fetch_failure_cached(pending) is False


def test_warm_looks_up_a_public_item_shared_by_two_items_only_once(monkeypatch):
    procurement = _make_procurement()
    _make_item(procurement, short_description="Papel sulfite", description="A4 branco")
    _make_item(procurement, short_description="Papel A4", description="Papel A4 branco 75 g")
    shared = _make_public_item(9102, pending=True)
    _search_returns(monkeypatch, shared)
    lookups = []

    def fake_lookup(public_item, timeout=None, fetch_fn=None):
        lookups.append(public_item.pk)
        return _awarded_result(10.0)

    monkeypatch.setattr(candidates, "fetch_item_results_network", fake_lookup)

    call_command("warm_screenings", str(procurement.id), stdout=StringIO())

    assert lookups == [9102]


@pytest.fixture
def pauses(monkeypatch) -> list[float]:
    """Record the waits between passes instead of sleeping."""
    recorded: list[float] = []
    monkeypatch.setattr(screening_warmup, "_pause", recorded.append)
    return recorded


def _lookup_that_fails_then_succeeds(failures: int, calls: list[int]):
    def fake_lookup(public_item, timeout=None, fetch_fn=None):
        calls.append(public_item.pk)
        if len(calls) <= failures:
            raise PncpResponseError("PNCP item results request failed with status 503", status=503)
        return _awarded_result(10.0)

    return fake_lookup


def test_warm_retries_a_failed_lookup_in_later_passes_up_to_three_attempts(monkeypatch, pauses):
    procurement = _make_procurement()
    _make_item(procurement, short_description="Papel sulfite", description="A4 branco")
    pending = _make_public_item(9105, pending=True)
    _search_returns(monkeypatch, pending)
    calls: list[int] = []
    monkeypatch.setattr(
        candidates,
        "fetch_item_results_network",
        _lookup_that_fails_then_succeeds(failures=2, calls=calls),
    )

    call_command("warm_screenings", str(procurement.id), stdout=StringIO())

    assert calls == [9105, 9105, 9105]
    assert pauses == [screening_warmup.WARM_RETRY_WAIT_SECONDS] * 2
    pending.refresh_from_db()
    assert pending.awarded_unit_price == Decimal("10.00")


def test_warm_gives_up_after_three_attempts_and_caches_no_failure(monkeypatch, pauses):
    procurement = _make_procurement()
    _make_item(procurement, short_description="Papel sulfite", description="A4 branco")
    pending = _make_public_item(9106, pending=True)
    _search_returns(monkeypatch, pending)
    calls: list[int] = []
    monkeypatch.setattr(
        candidates,
        "fetch_item_results_network",
        _lookup_that_fails_then_succeeds(failures=99, calls=calls),
    )

    with pytest.raises(CommandError, match="still failed after 3 attempts"):
        call_command("warm_screenings", str(procurement.id), stdout=StringIO())

    assert calls == [9106, 9106, 9106]
    assert pauses == [screening_warmup.WARM_RETRY_WAIT_SECONDS] * 2
    pending.refresh_from_db()
    assert pending.awarded_unit_price is None
    assert candidates.is_fetch_failure_cached(pending) is False


def test_warm_retries_only_the_lookups_that_failed(monkeypatch, pauses):
    procurement = _make_procurement()
    _make_item(procurement, short_description="Papel sulfite", description="A4 branco")
    flaky = _make_public_item(9107, pending=True)
    steady = _make_public_item(9108, pending=True)
    _search_returns(monkeypatch, flaky, steady)
    calls: list[int] = []

    def fake_lookup(public_item, timeout=None, fetch_fn=None):
        calls.append(public_item.pk)
        if public_item.pk == 9107 and calls.count(9107) == 1:
            raise PncpResponseError("PNCP item results request failed", status=500)
        return _awarded_result(10.0)

    monkeypatch.setattr(candidates, "fetch_item_results_network", fake_lookup)

    call_command("warm_screenings", str(procurement.id), stdout=StringIO())

    assert calls == [9107, 9108, 9107]
    assert pauses == [screening_warmup.WARM_RETRY_WAIT_SECONDS]


def test_warm_does_not_look_up_candidates_without_a_pending_result(monkeypatch):
    procurement = _make_procurement()
    _make_item(procurement, short_description="Papel sulfite", description="A4 branco")
    no_result = _make_public_item(9103, pending=False)
    already_priced = _make_public_item(9104, pending=True, awarded_unit_price=Decimal("12.00"))
    _search_returns(monkeypatch, no_result, already_priced)

    call_command("warm_screenings", str(procurement.id), stdout=StringIO())

    # The autouse fixture fails the test on any lookup, so reaching this line is the assertion.
    already_priced.refresh_from_db()
    assert already_priced.awarded_unit_price == Decimal("12.00")


def _search_per_call(monkeypatch, *results_per_call: list[PublicItem]) -> None:
    """Answer the first search with the first list, the second with the second, and so on."""
    answers = iter(results_per_call)

    def fake_search(query, date_window, limit):
        return [ScoredPublicItem(item=public_item, score=0.9) for public_item in next(answers)]

    monkeypatch.setattr(views, "search_function", fake_search)


def _corpus(indexed: int, db_rows: int, *, qdrant_error: bool = False) -> views.CorpusInfo:
    return views.CorpusInfo(
        indexed_items_count=indexed,
        start_date=None,
        end_date=None,
        is_partial=False,
        db_items_count=db_rows,
        qdrant_error=qdrant_error,
    )


def _row(
    position: int,
    item_id: int,
    candidates: int,
    already_priced: int,
    fetched_now: int,
    no_result: int,
    failed: int,
) -> str:
    return (
        f"position {position}  item {item_id}  candidates {candidates}"
        f"  already priced {already_priced}  fetched now {fetched_now}"
        f"  no PNCP result {no_result}  failed {failed}"
    )


@pytest.fixture(autouse=True)
def _corpus_without_qdrant(monkeypatch):
    monkeypatch.setattr(views, "get_corpus_info", lambda **kwargs: _corpus(0, 0))


@pytest.fixture
def two_items_scenario(monkeypatch):
    """Two items: the first has three candidates, the second shares one of them with the first."""
    procurement = _make_procurement()
    first = _make_item(procurement, short_description="Papel sulfite", description="A4 branco")
    second = _make_item(procurement, short_description="Papel A4", description="Papel A4 75 g")
    already = _make_public_item(9201, pending=True, awarded_unit_price=Decimal("12.00"))
    fetched = _make_public_item(9202, pending=True)
    no_result = _make_public_item(9203, pending=False)
    _search_per_call(monkeypatch, [already, fetched, no_result], [fetched])
    monkeypatch.setattr(
        candidates,
        "fetch_item_results_network",
        lambda public_item, timeout=None, fetch_fn=None: _awarded_result(10.0),
    )
    monkeypatch.setattr(views, "get_corpus_info", lambda **kwargs: _corpus(40, 42))
    return procurement, first, second


def test_warm_prints_one_line_per_item_with_its_counts(two_items_scenario):
    procurement, first, second = two_items_scenario
    output = StringIO()

    call_command("warm_screenings", str(procurement.id), stdout=output)

    lines = output.getvalue().splitlines()
    assert _row(1, first.id, 3, 1, 1, 1, 0) in lines
    assert _row(2, second.id, 1, 0, 1, 0, 0) in lines


def test_warm_prints_totals_requests_and_the_indexed_count(two_items_scenario):
    procurement, _first, _second = two_items_scenario
    output = StringIO()

    call_command("warm_screenings", str(procurement.id), stdout=output)

    lines = output.getvalue().splitlines()
    assert (
        "total: candidates 4  already priced 1  fetched now 2  no PNCP result 1  failed 0"
        "  PNCP requests 1  distinct public items 3"
    ) in lines
    assert "indexed items: 40  database rows: 42" in lines


def test_warm_reads_the_corpus_for_the_system_model_without_loading_the_embedding_model(
    monkeypatch, two_items_scenario
):
    procurement, _first, _second = two_items_scenario
    corpus_calls = []

    def spy_corpus_info(**kwargs):
        corpus_calls.append(kwargs)
        return _corpus(40, 42)

    monkeypatch.setattr(views, "get_corpus_info", spy_corpus_info)
    monkeypatch.setattr(
        views,
        "get_embedding_model",
        lambda: pytest.fail("the warm-up must not load the embedding model"),
    )

    call_command("warm_screenings", str(procurement.id), stdout=StringIO())

    assert corpus_calls == [{"model": SYSTEM_EMBEDDING_MODEL}]


def test_warm_prints_no_item_description_and_no_price(two_items_scenario):
    procurement, _first, _second = two_items_scenario
    output = StringIO()

    call_command("warm_screenings", str(procurement.id), stdout=output)

    text = output.getvalue()
    for forbidden in ("Papel", "Candidato", "12.00", "12,00", "10.00", "10,00"):
        assert forbidden not in text


def test_warm_says_the_indexed_count_is_unavailable_when_qdrant_fails(
    monkeypatch, two_items_scenario
):
    procurement, _first, _second = two_items_scenario
    monkeypatch.setattr(
        views,
        "get_corpus_info",
        lambda **kwargs: _corpus(0, 42, qdrant_error=True),
    )
    output = StringIO()

    call_command("warm_screenings", str(procurement.id), stdout=output)

    assert "indexed items: unavailable  database rows: 42" in output.getvalue().splitlines()


def test_warm_records_no_survey_start_no_screening_query_and_no_decision(monkeypatch):
    """The session measures the PNCP use and records the search; the warm-up must not show there."""
    procurement = _make_procurement("Processo sem pesquisa")
    surveyed = _make_procurement("Processo com pesquisa aberta")
    PriceSurvey.objects.create(procurement=surveyed)
    _make_item(procurement, short_description="Papel sulfite", description="A4 branco")
    surveyed_item = _make_item(surveyed, short_description="Caneta", description="Caneta azul")
    pending = _make_public_item(9111, pending=True)
    decided = _make_public_item(9112, pending=True)
    ScreeningDecision.objects.create(
        item=surveyed_item,
        recorded_item_id=surveyed_item.id,
        item_short_description=surveyed_item.short_description,
        item_description=surveyed_item.description,
        candidate_id=decided.pk,
        decision=ScreeningDecision.Decision.REJECT,
    )
    _search_returns(monkeypatch, pending, decided)
    monkeypatch.setattr(
        candidates,
        "fetch_item_results_network",
        lambda public_item, timeout=None, fetch_fn=None: _awarded_result(10.0),
    )
    decisions_before = list(ScreeningDecision.objects.values_list("pk", "decision", "updated_at"))

    call_command(
        "warm_screenings",
        str(procurement.id),
        str(surveyed.id),
        stdout=StringIO(),
    )

    assert not PriceSurvey.objects.filter(procurement=procurement).exists()
    assert PriceSurvey.objects.get(procurement=surveyed).started_at is None
    assert not ScreeningQuery.objects.exists()
    assert (
        list(ScreeningDecision.objects.values_list("pk", "decision", "updated_at"))
        == decisions_before
    )


def test_warm_refuses_a_missing_procurement_before_any_search_or_output(monkeypatch):
    procurement = _make_procurement()
    _make_item(procurement, short_description="Papel sulfite", description="A4 branco")
    searches = []

    def fake_search(query, date_window, limit):
        searches.append(query)
        return []

    monkeypatch.setattr(views, "search_function", fake_search)
    missing_id = procurement.id + 1000
    output = StringIO()

    with pytest.raises(CommandError, match=str(missing_id)):
        call_command("warm_screenings", str(procurement.id), str(missing_id), stdout=output)

    assert searches == []
    assert output.getvalue() == ""


def test_warm_visits_a_procurement_given_twice_only_once(monkeypatch):
    procurement = _make_procurement()
    item = _make_item(procurement, short_description="Papel sulfite", description="A4 branco")
    searches = []

    def fake_search(query, date_window, limit):
        searches.append(query)
        return []

    monkeypatch.setattr(views, "search_function", fake_search)
    output = StringIO()

    call_command("warm_screenings", str(procurement.id), str(procurement.id), stdout=output)

    assert len(searches) == 1
    assert _row(1, item.id, 0, 0, 0, 0, 0) in output.getvalue().splitlines()


def test_warm_ends_with_a_command_error_when_a_lookup_still_fails_after_three_attempts(
    monkeypatch, pauses
):
    procurement = _make_procurement()
    item = _make_item(procurement, short_description="Papel sulfite", description="A4 branco")
    pending = _make_public_item(9121, pending=True)
    _search_returns(monkeypatch, pending)
    calls: list[int] = []
    monkeypatch.setattr(
        candidates,
        "fetch_item_results_network",
        _lookup_that_fails_then_succeeds(failures=99, calls=calls),
    )
    output = StringIO()

    with pytest.raises(CommandError, match="still failed after 3 attempts"):
        call_command("warm_screenings", str(procurement.id), stdout=output)

    # The line and the totals are printed before the error ends the command.
    assert _row(1, item.id, 1, 0, 0, 0, 1) in output.getvalue().splitlines()


def test_warm_reports_a_failed_item_search_and_still_visits_the_other_items(monkeypatch):
    procurement = _make_procurement()
    broken = _make_item(procurement, short_description="Papel sulfite", description="A4 branco")
    healthy = _make_item(procurement, short_description="Caneta", description="Caneta azul")
    pending = _make_public_item(9122, pending=True)
    calls: list[str] = []

    def fake_search(query, date_window, limit):
        calls.append(query)
        if len(calls) == 1:
            raise RuntimeError("search backend unavailable")
        return [ScoredPublicItem(item=pending, score=0.9)]

    monkeypatch.setattr(views, "search_function", fake_search)
    monkeypatch.setattr(
        candidates,
        "fetch_item_results_network",
        lambda public_item, timeout=None, fetch_fn=None: _awarded_result(10.0),
    )
    output = StringIO()

    with pytest.raises(CommandError, match="item search"):
        call_command("warm_screenings", str(procurement.id), stdout=output)

    lines = output.getvalue().splitlines()
    assert len(calls) == 2
    assert _row(1, broken.id, 0, 0, 0, 0, 0) + "  search failed" in lines
    assert _row(2, healthy.id, 1, 0, 1, 0, 0) in lines
    pending.refresh_from_db()
    assert pending.awarded_unit_price == Decimal("10.00")


def test_second_run_makes_no_pncp_request_once_the_price_is_stored(monkeypatch):
    procurement = _make_procurement()
    _make_item(procurement, short_description="Papel sulfite", description="A4 branco")
    _make_public_item(9123, pending=True)
    calls: list[int] = []

    def fake_search(query, date_window, limit):
        # A fresh read from the database, as the real search returns it.
        return [ScoredPublicItem(item=PublicItem.objects.get(pk=9123), score=0.9)]

    def fake_lookup(public_item, timeout=None, fetch_fn=None):
        calls.append(public_item.pk)
        return _awarded_result(10.0)

    monkeypatch.setattr(views, "search_function", fake_search)
    monkeypatch.setattr(candidates, "fetch_item_results_network", fake_lookup)
    call_command("warm_screenings", str(procurement.id), stdout=StringIO())
    second = StringIO()

    call_command("warm_screenings", str(procurement.id), stdout=second)

    assert calls == [9123]
    assert (
        "total: candidates 1  already priced 1  fetched now 0  no PNCP result 0  failed 0"
        "  PNCP requests 0  distinct public items 1"
    ) in second.getvalue().splitlines()


def test_ctrl_c_during_a_lookup_ends_with_one_line_and_no_traceback(monkeypatch):
    procurement = _make_procurement()
    _make_item(procurement, short_description="Papel sulfite", description="A4 branco")
    pending = _make_public_item(9131, pending=True)
    _search_returns(monkeypatch, pending)

    def interrupted_lookup(public_item, timeout=None, fetch_fn=None):
        raise KeyboardInterrupt

    monkeypatch.setattr(candidates, "fetch_item_results_network", interrupted_lookup)
    errors = StringIO()

    with pytest.raises(SystemExit) as exit_info:
        call_command("warm_screenings", str(procurement.id), stdout=StringIO(), stderr=errors)

    assert exit_info.value.code == 130
    assert errors.getvalue() == (
        "Interrupted. Run the same command again: it fetches only what is still missing.\n"
    )
    pending.refresh_from_db()
    assert pending.awarded_unit_price is None


def test_warm_place_scans_the_place_up_to_the_cap_after_the_plain_search(monkeypatch):
    procurement = _make_procurement()
    item = _make_item(procurement, short_description="Papel", description="Papel A4 branco")
    calls = []

    def fake_search(query, date_window, limit, place=None):
        calls.append((limit, place.key if place is not None else None))
        return []

    monkeypatch.setattr(views, "search_function", fake_search)
    out = StringIO()

    call_command("warm_screenings", str(procurement.id), "--place", "pa-oeste", stdout=out)

    assert calls == [(views.MAX_SCREENING_CANDIDATES, None), (views.FILTER_SCAN_CAP, "pa-oeste")]
    assert f"position 2  item {item.id}  place pa-oeste  candidates 0" in out.getvalue()


def test_warm_without_a_place_prints_no_place_and_searches_as_before(monkeypatch):
    procurement = _make_procurement()
    _make_item(procurement, short_description="Papel", description="Papel A4 branco")
    calls = []

    def fake_search(query, date_window, limit, place=None):
        calls.append((limit, place))
        return []

    monkeypatch.setattr(views, "search_function", fake_search)
    out = StringIO()

    call_command("warm_screenings", str(procurement.id), stdout=out)

    assert calls == [(views.MAX_SCREENING_CANDIDATES, None)]
    assert "place" not in out.getvalue()


def test_warm_place_given_twice_is_visited_once(monkeypatch):
    procurement = _make_procurement()
    _make_item(procurement, short_description="Papel", description="Papel A4 branco")
    calls = []

    def fake_search(query, date_window, limit, place=None):
        if place is not None:
            calls.append(place.key)
        return []

    monkeypatch.setattr(views, "search_function", fake_search)

    call_command(
        "warm_screenings",
        str(procurement.id),
        "--place",
        "pa-oeste",
        "--place",
        "pa-oeste",
        stdout=StringIO(),
    )

    assert calls == ["pa-oeste"]


def test_warm_place_and_plain_searches_look_up_a_shared_candidate_once(monkeypatch):
    procurement = _make_procurement()
    _make_item(procurement, short_description="Papel", description="Papel A4 branco")
    shared = _make_public_item(7100, pending=True)
    monkeypatch.setattr(
        views,
        "search_function",
        lambda query, date_window, limit, place=None: [ScoredPublicItem(item=shared, score=0.9)],
    )
    looked_up = []

    def fetch(public_item, timeout=None, fetch_fn=None):
        looked_up.append(public_item.pk)
        return _awarded_result(10.0)

    monkeypatch.setattr(candidates, "fetch_item_results_network", fetch)

    call_command("warm_screenings", str(procurement.id), "--place", "pa-oeste", stdout=StringIO())

    assert looked_up == [7100]


def test_warm_refuses_an_unknown_place_before_any_search_or_output(monkeypatch):
    procurement = _make_procurement()
    _make_item(procurement, short_description="Papel sulfite", description="A4 branco")
    searches = []

    def fake_search(query, date_window, limit, place=None):
        searches.append(query)
        return []

    monkeypatch.setattr(views, "search_function", fake_search)
    output = StringIO()

    with pytest.raises(CommandError, match="nao-existe"):
        call_command("warm_screenings", str(procurement.id), "--place", "nao-existe", stdout=output)

    assert searches == []
    assert output.getvalue() == ""
