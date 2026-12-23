import io
import json
import signal
import time
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from ingestion.management.commands.fetch_pncp import create_retrying_transport
from semantic_index.daily_update import (
    CATCH_UP_LISTING_DEADLINE_SECONDS,
    ListingDeadline,
    ListingDeadlineExceeded,
    StopFlag,
    append_daily_log_entry,
    default_daily_log_path,
    pending_daily_days,
    read_daily_index_log,
)
from tests.fake_embedding_model import FakeEmbeddingModel
from tests.test_daily_index_update import _item_payload, _make_memory_qdrant, _pub


@pytest.fixture(autouse=True)
def _isolated_home(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))


@pytest.fixture
def clock_on_21_dec():
    """Brasília 2026-12-21 02:00, so yesterday (the day before) is 2026-12-20."""
    with patch(
        "semantic_index.daily_update.timezone.now",
        return_value=datetime(2026, 12, 21, 5, 0, tzinfo=UTC),
    ):
        yield


def _registry(*entries: tuple[str, str]) -> Path:
    path = default_daily_log_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        json.dumps(
            {
                "target_date": day,
                "status": status,
                # A run that started the morning after the day it covers, as a real night does.
                "started_at": f"{(date.fromisoformat(day) + timedelta(days=1)).isoformat()}"
                "T02:00:00-03:00",
                "counts": {},
                "failures": [],
            }
        )
        for day, status in entries
    ]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def _refuse_network(url: str, params: dict | None = None):
    raise AssertionError(f"no request may be made: {url}")


def _refuse_model():
    raise AssertionError("the embedding model must not load when nothing is pending")


def test_catch_up_with_nothing_pending_exits_zero_without_model_or_network(monkeypatch):
    """D30 item 2: the second nightly run finds nothing pending and returns at once."""
    _registry(("2026-12-19", "success"))
    monkeypatch.setattr("semantic_index.daily_update._load_system_model", _refuse_model)
    out = io.StringIO()

    call_command(
        "catch_up_daily_index",
        "--until",
        "2026-12-19",
        transport=_refuse_network,
        stdout=out,
        stderr=io.StringIO(),
    )

    assert "Catch-up finished: 0 day(s) completed." in out.getvalue()


def test_catch_up_without_any_record_does_nothing_and_exits_zero(monkeypatch):
    """D30 item 2: with no run recorded yet, catch-up has no first day to start from."""
    monkeypatch.setattr("semantic_index.daily_update._load_system_model", _refuse_model)
    out = io.StringIO()

    call_command(
        "catch_up_daily_index",
        "--until",
        "2026-12-20",
        transport=_refuse_network,
        stdout=out,
        stderr=io.StringIO(),
    )

    assert "Catch-up finished: 0 day(s) completed." in out.getvalue()
    assert not default_daily_log_path().exists()


def test_catch_up_list_shows_pending_days_without_running_or_writing():
    log = _registry(
        ("2026-12-17", "success"),
        ("2026-12-18", "success"),
        ("2026-12-19", "interrupted"),
    )
    before = log.read_text(encoding="utf-8")
    out = io.StringIO()

    call_command(
        "catch_up_daily_index",
        "--list",
        "--until",
        "2026-12-20",
        transport=_refuse_network,
        stdout=out,
    )

    text = out.getvalue()
    assert "2026-12-19" in text and "interrupted" in text
    assert "2026-12-20" in text and "none" in text
    assert "2026-12-17" not in text and "2026-12-18" not in text
    assert log.read_text(encoding="utf-8") == before


def test_catch_up_list_defaults_until_to_yesterday_in_brasilia(clock_on_21_dec):
    _registry(("2026-12-19", "success"))
    out = io.StringIO()

    call_command("catch_up_daily_index", "--list", transport=_refuse_network, stdout=out)

    assert "2026-12-20" in out.getvalue()
    assert "2026-12-21" not in out.getvalue()


def test_catch_up_list_without_registry_says_nothing_to_catch_up():
    out = io.StringIO()

    call_command(
        "catch_up_daily_index",
        "--list",
        "--until",
        "2026-12-20",
        transport=_refuse_network,
        stdout=out,
    )

    assert "No daily index runs recorded" in out.getvalue()


def test_catch_up_refuses_until_after_yesterday(clock_on_21_dec):
    with pytest.raises(CommandError, match="--until cannot be after 2026-12-20"):
        call_command(
            "catch_up_daily_index",
            "--list",
            "--until",
            "2026-12-21",
            transport=_refuse_network,
            stdout=io.StringIO(),
        )


ENVELOPE = {"totalPaginas": 1, "numeroPagina": 1, "paginasRestantes": 0}


def _daily_transport(
    *,
    listing_calls: list[date] | None = None,
    unreachable_on: frozenset[date] = frozenset(),
    empty_on: frozenset[date] = frozenset(),
    failing_items_on: frozenset[date] = frozenset(),
    on_item_fetch=None,
):
    """PNCP fake: one purchase per day in modality 6, numbered by its day of December 2026."""

    def transport(url: str, params: dict | None = None):
        params = params or {}
        if "/contratacoes/publicacao" in url:
            day = datetime.strptime(params["dataInicial"], "%Y%m%d").date()
            if params.get("codigoModalidadeContratacao") != 6:
                return 204, None
            if listing_calls is not None:
                listing_calls.append(day)
            if day in unreachable_on:
                raise OSError("PNCP unreachable in this test")
            if day in empty_on:
                return 204, None
            return 200, {
                "data": [_pub(day.day, published_at=f"{day.isoformat()}T09:00:00")],
                "totalRegistros": 1,
                **ENVELOPE,
            }
        seq = int(url.split("/compras/2026/")[1].split("/")[0]) if "/compras/2026/" in url else 0
        day = date(2026, 12, seq) if seq else None
        if url.endswith("/quantidade"):
            return 200, 1
        if url.endswith("/itens"):
            if on_item_fetch is not None:
                on_item_fetch(url)
            if day in failing_items_on:
                return 500, {"message": "boom"}
            return 200, [_item_payload(1, desc=f"DEMO-Item sintetico {seq}", has_result=True)]
        return 404, {}

    return transport


def _log_entries() -> list[dict]:
    return [
        json.loads(line)
        for line in default_daily_log_path().read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def _new_entries(before: int) -> list[dict]:
    return _log_entries()[before:]


@pytest.mark.django_db
def test_catch_up_runs_pending_days_in_order_and_skips_successful_ones(clock_on_21_dec):
    _registry(("2026-12-17", "success"), ("2026-12-18", "interrupted"))
    listing_calls: list[date] = []
    out = io.StringIO()

    call_command(
        "catch_up_daily_index",
        "--until",
        "2026-12-20",
        transport=_daily_transport(listing_calls=listing_calls),
        embedding_model=FakeEmbeddingModel(name="test-a3-model", revision="rev1", dimension=16),
        qdrant_client=_make_memory_qdrant(),
        stdout=out,
        stderr=io.StringIO(),
    )

    assert listing_calls == [date(2026, 12, 18), date(2026, 12, 19), date(2026, 12, 20)]
    new = _new_entries(2)
    assert [e["target_date"] for e in new] == ["2026-12-18", "2026-12-19", "2026-12-20"]
    assert [e["status"] for e in new] == ["success", "success", "success"]
    text = out.getvalue()
    assert text.index("start 2026-12-18") < text.index("end 2026-12-18")
    assert text.index("end 2026-12-18") < text.index("start 2026-12-19")
    assert "end 2026-12-19 status=success purchases=1 items=1" in text


@pytest.mark.django_db
def test_catch_up_stops_after_two_consecutive_days_without_pncp_answer(clock_on_21_dec):
    _registry(("2026-12-16", "success"))
    listing_calls: list[date] = []
    unreachable = frozenset(date(2026, 12, d) for d in range(17, 21))

    with pytest.raises(CommandError, match="PNCP is unreachable") as exc_info:
        call_command(
            "catch_up_daily_index",
            "--until",
            "2026-12-20",
            transport=_daily_transport(listing_calls=listing_calls, unreachable_on=unreachable),
            embedding_model=FakeEmbeddingModel(name="test-a3-model", revision="rev1", dimension=16),
            qdrant_client=_make_memory_qdrant(),
            stdout=io.StringIO(),
            stderr=io.StringIO(),
        )

    assert listing_calls == [date(2026, 12, 17), date(2026, 12, 18)]
    new = _new_entries(1)
    assert [e["target_date"] for e in new] == ["2026-12-17", "2026-12-18"]
    assert all(e["status"] == "failed" for e in new)
    assert "Run the same command later" in str(exc_info.value)


@pytest.mark.django_db
def test_catch_up_day_with_partial_failure_continues_and_is_listed_at_the_end(clock_on_21_dec):
    _registry(("2026-12-17", "success"))
    listing_calls: list[date] = []

    with pytest.raises(CommandError, match="2026-12-18"):
        call_command(
            "catch_up_daily_index",
            "--until",
            "2026-12-20",
            transport=_daily_transport(
                listing_calls=listing_calls,
                failing_items_on=frozenset({date(2026, 12, 18)}),
            ),
            embedding_model=FakeEmbeddingModel(name="test-a3-model", revision="rev1", dimension=16),
            qdrant_client=_make_memory_qdrant(),
            stdout=io.StringIO(),
            stderr=io.StringIO(),
        )

    assert listing_calls == [date(2026, 12, 18), date(2026, 12, 19), date(2026, 12, 20)]
    statuses = {e["target_date"]: e["status"] for e in _new_entries(1)}
    assert statuses == {
        "2026-12-18": "partial_failure",
        "2026-12-19": "success",
        "2026-12-20": "success",
    }


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("empty_days", "expected_loads"),
    [
        (frozenset(), 1),
        (frozenset({date(2026, 12, 18), date(2026, 12, 19)}), 0),
    ],
)
def test_catch_up_loads_system_embedding_model_once_and_only_when_indexing(
    clock_on_21_dec, empty_days, expected_loads
):
    _registry(("2026-12-17", "success"))
    fake_model = FakeEmbeddingModel(name="test-a3-model", revision="rev1", dimension=16)

    with (
        patch(
            "semantic_index.daily_update.SentenceTransformerEmbeddingModel",
            return_value=fake_model,
        ) as model_cls,
        patch("semantic_index.get_qdrant_client", return_value=_make_memory_qdrant()),
    ):
        call_command(
            "catch_up_daily_index",
            "--until",
            "2026-12-19",
            transport=_daily_transport(empty_on=empty_days),
            stdout=io.StringIO(),
            stderr=io.StringIO(),
        )

    assert model_cls.call_count == expected_loads


@pytest.mark.django_db
def test_catch_up_max_days_limits_the_days_processed(clock_on_21_dec):
    _registry(("2026-12-16", "success"))
    listing_calls: list[date] = []

    call_command(
        "catch_up_daily_index",
        "--until",
        "2026-12-20",
        "--max-days",
        "2",
        transport=_daily_transport(listing_calls=listing_calls),
        embedding_model=FakeEmbeddingModel(name="test-a3-model", revision="rev1", dimension=16),
        qdrant_client=_make_memory_qdrant(),
        stdout=io.StringIO(),
        stderr=io.StringIO(),
    )

    assert listing_calls == [date(2026, 12, 17), date(2026, 12, 18)]


@pytest.mark.django_db
def test_catch_up_signal_stops_at_clean_point_and_says_how_to_resume(clock_on_21_dec):
    _registry(("2026-12-17", "success"))
    listing_calls: list[date] = []
    out = io.StringIO()

    def on_item_fetch(url: str):
        if "/compras/2026/18/" in url:
            if signal.getsignal(signal.SIGINT) is signal.default_int_handler:
                raise AssertionError("no clean-stop handler installed")
            signal.raise_signal(signal.SIGINT)
            time.sleep(0.5)

    with pytest.raises(SystemExit) as exit_info:
        call_command(
            "catch_up_daily_index",
            "--until",
            "2026-12-20",
            transport=_daily_transport(listing_calls=listing_calls, on_item_fetch=on_item_fetch),
            embedding_model=FakeEmbeddingModel(name="test-a3-model", revision="rev1", dimension=16),
            qdrant_client=_make_memory_qdrant(),
            stdout=out,
            stderr=io.StringIO(),
        )

    assert exit_info.value.code == 130
    assert listing_calls == [date(2026, 12, 18)]
    new = _new_entries(1)
    assert [(e["target_date"], e["status"]) for e in new] == [("2026-12-18", "interrupted")]
    assert "Run the same command again" in out.getvalue()


def test_listing_deadline_cuts_retry_waits_to_the_budget_then_gives_up():
    now = [0.0]
    slept: list[float] = []

    def sleep(seconds: float) -> None:
        slept.append(seconds)
        now[0] += seconds

    attempts: list[int] = []

    def pncp_down(url: str, params: dict | None = None):
        attempts.append(1)
        return 503, {}

    deadline = ListingDeadline(600.0, sleep_func=sleep, clock=lambda: now[0])
    listing = create_retrying_transport(
        base_transport=pncp_down, rate_limit=0, sleep_func=deadline.sleep
    )

    with pytest.raises(ListingDeadlineExceeded):
        listing("https://pncp.invalid/api/consulta/v1/contratacoes/publicacao", {})

    assert slept == [30.0, 60.0, 120.0, 240.0, 150.0]
    assert sum(slept) == 600.0
    assert len(attempts) == 6


@pytest.mark.django_db
def test_catch_up_gives_each_days_publications_list_a_ten_minute_budget(
    clock_on_21_dec, monkeypatch
):
    _registry(("2026-12-16", "success"))
    now = [0.0]
    slept: list[float] = []
    list_calls: list[str] = []

    def sleep(_stop_flag, seconds: float) -> None:
        slept.append(seconds)
        now[0] += seconds

    def pncp_down(url: str, params: dict | None = None, *, timeout=None):
        list_calls.append(url)
        return 503, {}

    monkeypatch.setattr("semantic_index.daily_update.urllib_transport", pncp_down)
    monkeypatch.setattr(StopFlag, "sleep", sleep)
    monkeypatch.setattr(
        "semantic_index.daily_update.time", SimpleNamespace(monotonic=lambda: now[0])
    )

    with pytest.raises(CommandError, match="PNCP is unreachable") as exc_info:
        call_command(
            "catch_up_daily_index",
            "--until",
            "2026-12-19",
            "--rate-limit",
            "1000",
            stdout=io.StringIO(),
            stderr=io.StringIO(),
        )

    assert "Run the same command later" in str(exc_info.value)
    assert len(list_calls) == 2 * 6
    assert abs(sum(slept) - 2 * CATCH_UP_LISTING_DEADLINE_SECONDS) < 1


@pytest.mark.django_db
def test_each_modality_listing_gets_its_own_budget_after_a_slow_first_modality(
    clock_on_21_dec, monkeypatch
):
    """A slow first modality (800 s of items) must not leave the next listing without retries."""
    _registry(("2026-12-16", "success"))
    now = [0.0]
    modality_8_listings: list[int] = []

    def sleep(_stop_flag, seconds: float) -> None:
        now[0] += seconds

    def pncp(url: str, params: dict | None = None, *, timeout=None):
        if "/contratacoes/publicacao" in url:
            modality = (params or {}).get("codigoModalidadeContratacao")
            if modality == 6:
                return 200, {
                    "data": [_pub(17, published_at="2026-12-17T09:00:00")],
                    "totalRegistros": 1,
                    **ENVELOPE,
                }
            if modality == 8:
                modality_8_listings.append(1)
                if len(modality_8_listings) == 1:
                    return 500, {}
            return 204, None
        if url.endswith("/quantidade"):
            return 200, 1
        if url.endswith("/itens"):
            now[0] += 800
            return 200, [_item_payload(1, desc="DEMO-Item sintetico 17", has_result=True)]
        return 404, {}

    monkeypatch.setattr("semantic_index.daily_update.urllib_transport", pncp)
    monkeypatch.setattr(StopFlag, "sleep", sleep)
    monkeypatch.setattr(
        "semantic_index.daily_update.time", SimpleNamespace(monotonic=lambda: now[0])
    )
    monkeypatch.setattr(
        "semantic_index.daily_update.SentenceTransformerEmbeddingModel",
        lambda **_kwargs: FakeEmbeddingModel(name="test-a3-model", revision="rev1", dimension=16),
    )
    monkeypatch.setattr("semantic_index.get_qdrant_client", lambda **_kwargs: _make_memory_qdrant())
    out = io.StringIO()

    call_command(
        "catch_up_daily_index",
        "--until",
        "2026-12-17",
        "--rate-limit",
        "1000",
        stdout=out,
        stderr=io.StringIO(),
    )

    assert len(modality_8_listings) == 2
    new = _new_entries(1)
    assert [(e["target_date"], e["status"]) for e in new] == [("2026-12-17", "success")]
    assert "Catch-up finished: 1 day(s) completed." in out.getvalue()


@pytest.mark.parametrize(
    ("target", "started_at", "expect_pending"),
    [
        # Started on the day it covers: the day was not over, so it is not a success.
        ("2026-12-20", "2026-12-20T10:00:00-03:00", True),
        # A future day can never be a success yet.
        ("2026-12-22", "2026-12-21T10:00:00-03:00", True),
        # Started just after midnight in Brasilia: the covered day was over.
        ("2026-12-20", "2026-12-21T00:30:00-03:00", False),
        # Stored in UTC: 02:30 UTC is 23:30 of the 20th in Brasilia, still the same day.
        ("2026-12-20", "2026-12-21T02:30:00+00:00", True),
        # Stored in UTC: 03:30 UTC is 00:30 of the 21st in Brasilia, after the day ended.
        ("2026-12-20", "2026-12-21T03:30:00+00:00", False),
    ],
)
def test_success_counts_only_when_the_run_started_after_its_day_ended(
    tmp_path, target, started_at, expect_pending
):
    log = tmp_path / "runs.jsonl"
    log.write_text(
        json.dumps(
            {
                "target_date": target,
                "status": "success",
                "started_at": started_at,
                "counts": {},
                "failures": [],
            }
        )
        + "\n",
        encoding="utf-8",
    )

    pending_days = [
        day for day, _status in pending_daily_days(log, until=date.fromisoformat(target))
    ]

    assert (date.fromisoformat(target) in pending_days) is expect_pending


def _no_publications(url: str, params: dict | None = None):
    return 204, None


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("target", "dry_run", "expect_warning"),
    [
        ("2026-12-21", False, True),
        ("2026-12-22", False, True),
        ("2026-12-20", False, False),
        ("2026-12-21", True, False),
    ],
)
def test_update_warns_when_the_day_is_not_finished_yet(
    clock_on_21_dec, target, dry_run, expect_warning
):
    err = io.StringIO()
    args = ["update_daily_index", "--date", target]
    if dry_run:
        args.append("--dry-run")

    call_command(
        *args,
        transport=_no_publications,
        stdout=io.StringIO(),
        stderr=err,
    )

    assert ("will be redone" in err.getvalue()) is expect_warning


@pytest.mark.django_db
def test_max_days_runs_unfinished_days_before_partial_failures(clock_on_21_dec):
    _registry(
        ("2026-12-16", "success"),
        ("2026-12-17", "partial_failure"),
        ("2026-12-18", "interrupted"),
    )
    listing_calls: list[date] = []

    call_command(
        "catch_up_daily_index",
        "--until",
        "2026-12-20",
        "--max-days",
        "2",
        transport=_daily_transport(listing_calls=listing_calls),
        embedding_model=FakeEmbeddingModel(name="test-a3-model", revision="rev1", dimension=16),
        qdrant_client=_make_memory_qdrant(),
        stdout=io.StringIO(),
        stderr=io.StringIO(),
    )

    assert listing_calls == [date(2026, 12, 18), date(2026, 12, 19)]


@pytest.mark.django_db
def test_days_that_failed_before_do_not_keep_a_new_day_from_running(clock_on_21_dec):
    """Two days the PNCP never answers would otherwise stop every night before yesterday runs."""
    _registry(
        ("2026-12-17", "failed"),
        ("2026-12-18", "failed"),
        ("2026-12-19", "success"),
    )
    listing_calls: list[date] = []
    never_answers = frozenset({date(2026, 12, 17), date(2026, 12, 18)})

    with pytest.raises(CommandError, match="PNCP is unreachable"):
        call_command(
            "catch_up_daily_index",
            "--until",
            "2026-12-20",
            transport=_daily_transport(listing_calls=listing_calls, unreachable_on=never_answers),
            embedding_model=FakeEmbeddingModel(name="test-a3-model", revision="rev1", dimension=16),
            qdrant_client=_make_memory_qdrant(),
            stdout=io.StringIO(),
            stderr=io.StringIO(),
        )

    assert listing_calls == [date(2026, 12, 20), date(2026, 12, 17), date(2026, 12, 18)]
    assert [(e["target_date"], e["status"]) for e in _new_entries(3)] == [
        ("2026-12-20", "success"),
        ("2026-12-17", "failed"),
        ("2026-12-18", "failed"),
    ]


@pytest.mark.django_db
def test_a_failed_day_is_not_left_behind_by_older_days_pncp_never_answers(clock_on_21_dec):
    """The pass stops at two failed days in a row, so the two that just failed go last."""
    _registry(
        ("2026-12-17", "failed"),
        ("2026-12-18", "failed"),
        ("2026-12-19", "failed"),
    )
    listing_calls: list[date] = []
    never_answers = frozenset({date(2026, 12, 17), date(2026, 12, 18)})

    for _night in range(2):
        with pytest.raises(CommandError, match="PNCP is unreachable"):
            call_command(
                "catch_up_daily_index",
                "--until",
                "2026-12-19",
                transport=_daily_transport(
                    listing_calls=listing_calls, unreachable_on=never_answers
                ),
                embedding_model=FakeEmbeddingModel(
                    name="test-a3-model", revision="rev1", dimension=16
                ),
                qdrant_client=_make_memory_qdrant(),
                stdout=io.StringIO(),
                stderr=io.StringIO(),
            )

    assert listing_calls == [
        date(2026, 12, 17),
        date(2026, 12, 18),
        date(2026, 12, 19),
        date(2026, 12, 17),
        date(2026, 12, 18),
    ]


def test_catch_up_list_shows_new_days_then_retries_by_oldest_attempt(clock_on_21_dec):
    log = _registry(
        ("2026-12-15", "failed"),
        ("2026-12-16", "partial_failure"),
        ("2026-12-17", "failed"),
        ("2026-12-18", "interrupted"),
    )
    append_daily_log_entry(
        log,
        {
            "target_date": "2026-12-15",
            "status": "failed",
            "started_at": "2026-12-20T02:00:00-03:00",
            "counts": {},
            "failures": [],
        },
    )
    out = io.StringIO()

    call_command("catch_up_daily_index", "--list", "--until", "2026-12-20", stdout=out)

    days = [line.split()[0] for line in out.getvalue().splitlines()]
    assert days == [
        "2026-12-18",
        "2026-12-19",
        "2026-12-20",
        "2026-12-16",
        "2026-12-17",
        "2026-12-15",
    ]


def test_a_retry_without_a_readable_start_goes_before_the_other_retries(tmp_path):
    log = tmp_path / "runs.jsonl"
    base = {"status": "failed", "counts": {}, "failures": []}
    append_daily_log_entry(
        log, {**base, "target_date": "2026-12-17", "started_at": "2026-12-18T02:00:00-03:00"}
    )
    append_daily_log_entry(log, {**base, "target_date": "2026-12-18", "started_at": "not a time"})

    pending = pending_daily_days(log, until=date(2026, 12, 18))

    assert [day for day, _status in pending] == [date(2026, 12, 18), date(2026, 12, 17)]


def test_catch_up_list_shows_partial_failures_last(clock_on_21_dec):
    _registry(
        ("2026-12-16", "success"),
        ("2026-12-17", "partial_failure"),
        ("2026-12-18", "interrupted"),
    )
    out = io.StringIO()

    call_command("catch_up_daily_index", "--list", "--until", "2026-12-20", stdout=out)

    days = [line.split()[0] for line in out.getvalue().splitlines()]
    assert days == ["2026-12-18", "2026-12-19", "2026-12-20", "2026-12-17"]


def test_unreadable_log_line_is_skipped_with_its_line_number_and_its_day_stays_pending(tmp_path):
    log = tmp_path / "runs.jsonl"
    success_17 = {
        "target_date": "2026-12-17",
        "status": "success",
        "started_at": "2026-12-18T02:00:00-03:00",
        "counts": {},
        "failures": [],
    }
    log.write_text(
        json.dumps(success_17) + '\n{"target_date": "2026-12-18", "status": "succe',
        encoding="utf-8",
    )
    warnings: list[str] = []

    pending = pending_daily_days(log, until=date(2026, 12, 18), warn=warnings.append)

    assert pending == [(date(2026, 12, 18), None)]
    assert warnings == ["Daily index log line 2 is unreadable and was skipped."]


def test_next_record_starts_on_a_new_line_after_a_cut_short_one(tmp_path):
    log = tmp_path / "runs.jsonl"
    log.write_text('{"target_date": "2026-12-17", "status": "succ', encoding="utf-8")

    append_daily_log_entry(
        log,
        {
            "target_date": "2026-12-18",
            "status": "success",
            "started_at": "2026-12-19T02:00:00-03:00",
            "counts": {},
            "failures": [],
        },
    )

    entries = read_daily_index_log(log, last=0, warn=lambda _message: None)
    assert [entry["target_date"] for entry in entries] == ["2026-12-18"]


@pytest.mark.parametrize("bad_timeout", ["0", "-5", "nan", "inf", "soon"])
def test_catch_up_refuses_a_request_timeout_that_is_not_positive_and_finite(bad_timeout):
    with pytest.raises(CommandError, match="must be a positive, finite number of seconds"):
        call_command(
            "catch_up_daily_index",
            "--until",
            "2026-12-19",
            "--request-timeout",
            bad_timeout,
            stdout=io.StringIO(),
        )


def test_run_catch_up_refuses_a_bad_request_timeout_before_any_day_runs(tmp_path):
    from semantic_index.daily_update import run_catch_up

    with pytest.raises(CommandError, match="must be a positive, finite number of seconds"):
        run_catch_up(
            until=date(2026, 12, 19),
            log_path=tmp_path / "runs.jsonl",
            stop=StopFlag(),
            stdout_write=lambda _message: None,
            stderr_write=lambda _message: None,
            request_timeout=0.0,
        )


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("cli_args", "expected"),
    [(["--request-timeout", "45"], 45.0), ([], 90.0)],
)
def test_catch_up_sends_the_request_timeout_to_every_pncp_request(
    clock_on_21_dec, monkeypatch, cli_args: list[str], expected: float
):
    _registry(("2026-12-16", "success"))
    timeouts: list[float | None] = []

    def pncp(url, params=None, *, timeout=None):
        timeouts.append(timeout)
        return 204, None

    monkeypatch.setattr("semantic_index.daily_update.urllib_transport", pncp)
    monkeypatch.setattr(
        "semantic_index.daily_update.SentenceTransformerEmbeddingModel",
        lambda **_kwargs: FakeEmbeddingModel(name="test-a3-model", revision="rev1", dimension=16),
    )
    monkeypatch.setattr("semantic_index.get_qdrant_client", lambda **_kwargs: _make_memory_qdrant())

    call_command(
        "catch_up_daily_index",
        "--until",
        "2026-12-17",
        "--rate-limit",
        "1000",
        *cli_args,
        stdout=io.StringIO(),
        stderr=io.StringIO(),
    )

    assert timeouts
    assert set(timeouts) == {expected}


def test_catch_up_defaults_to_six_requests_per_second_and_eight_purchases_in_parallel():
    from semantic_index.management.commands.catch_up_daily_index import Command

    parser = Command().create_parser("manage.py", "catch_up_daily_index")
    assert parser.get_default("rate_limit") == 6.0
    assert parser.get_default("concurrency") == 8


def _no_pace():
    return SimpleNamespace(wait=lambda: None, pause=lambda _seconds: None)


def test_slow_successful_pages_do_not_spend_the_listing_budget(monkeypatch):
    from semantic_index.daily_update import _listing_transport_factory

    now = [0.0]
    slept: list[float] = []
    calls: list[str] = []
    monkeypatch.setattr(
        "semantic_index.daily_update.time", SimpleNamespace(monotonic=lambda: now[0])
    )

    def sleep(seconds: float) -> None:
        slept.append(seconds)
        now[0] += seconds

    def pages(url, params=None, *, timeout=None):
        calls.append(url)
        if len(calls) <= 20:
            now[0] += 40  # 20 pages of 40 s each: 800 s, all answered
            return 200, {"ok": True}
        if len(calls) == 21:
            return 503, {}
        return 200, {"ok": True}

    listing = _listing_transport_factory(
        base_transport=pages,
        rate_limiter=_no_pace(),
        log_func=lambda _message: None,
        sleep_func=sleep,
        budget_seconds=CATCH_UP_LISTING_DEADLINE_SECONDS,
    )()

    for _ in range(20):
        assert listing("https://pncp.invalid/listing", {})[0] == 200
    assert listing("https://pncp.invalid/listing", {})[0] == 200
    assert slept == [30.0]


def test_failed_attempts_that_take_long_still_spend_the_listing_budget(monkeypatch):
    from semantic_index.daily_update import ListingDeadlineExceeded, _listing_transport_factory

    now = [0.0]
    slept: list[float] = []
    attempts: list[str] = []
    monkeypatch.setattr(
        "semantic_index.daily_update.time", SimpleNamespace(monotonic=lambda: now[0])
    )

    def sleep(seconds: float) -> None:
        slept.append(seconds)
        now[0] += seconds

    def pncp_slow_down(url, params=None, *, timeout=None):
        attempts.append(url)
        now[0] += 200  # every failed attempt takes 200 s
        return 503, {}

    listing = _listing_transport_factory(
        base_transport=pncp_slow_down,
        rate_limiter=_no_pace(),
        log_func=lambda _message: None,
        sleep_func=sleep,
        budget_seconds=CATCH_UP_LISTING_DEADLINE_SECONDS,
    )()

    with pytest.raises(ListingDeadlineExceeded):
        listing("https://pncp.invalid/listing", {})

    assert slept == [30.0, 60.0]
    assert len(attempts) == 3


@pytest.mark.django_db
def test_a_listing_request_never_waits_longer_than_the_budget_left(clock_on_21_dec, monkeypatch):
    _registry(("2026-12-16", "success"))
    now = [0.0]
    timeouts: list[float | None] = []

    def sleep(_stop_flag, seconds: float) -> None:
        now[0] += seconds

    def pncp(url, params=None, *, timeout=None):
        timeouts.append(timeout)
        if len(timeouts) == 1:
            now[0] += 500  # the first list attempt fails after 500 s
            return 503, {}
        return 204, None

    monkeypatch.setattr("semantic_index.daily_update.urllib_transport", pncp)
    monkeypatch.setattr(StopFlag, "sleep", sleep)
    monkeypatch.setattr(
        "semantic_index.daily_update.time", SimpleNamespace(monotonic=lambda: now[0])
    )

    call_command(
        "catch_up_daily_index",
        "--until",
        "2026-12-17",
        "--rate-limit",
        "1000",
        stdout=io.StringIO(),
        stderr=io.StringIO(),
    )

    # The retry after the failed 500 s attempt waits 30 s; 70 s of the budget is left for it.
    assert timeouts[:2] == [90.0, 70.0]


def test_catch_up_help_says_how_retries_are_ordered_and_when_a_success_counts():
    from semantic_index.management.commands.catch_up_daily_index import Command

    help_text = " ".join(Command.help.split())

    assert "Index, in date order, every day" not in help_text
    assert "the one tried longest ago first" in help_text
    assert "only when it started after its day ended" in help_text


def test_run_catch_up_docstring_says_how_retries_are_ordered():
    from semantic_index.daily_update import run_catch_up

    doc = " ".join(run_catch_up.__doc__.split())

    assert "the one tried longest ago first" in doc


def test_a_long_listing_with_a_429_block_every_ten_pages_still_succeeds(monkeypatch):
    from semantic_index.daily_update import _listing_transport_factory

    now = [0.0]
    answered = [0]
    blocked_at: list[int] = []
    block_until = [0.0]
    monkeypatch.setattr(
        "semantic_index.daily_update.time", SimpleNamespace(monotonic=lambda: now[0])
    )

    def sleep(seconds: float) -> None:
        now[0] += seconds

    too_many = (429, {"error": "Too Many Requests", "retry_after": None, "headers": {}})

    def pages(url, params=None, *, timeout=None):
        if now[0] < block_until[0]:
            return too_many
        if answered[0] > 0 and answered[0] % 10 == 0 and answered[0] not in blocked_at:
            blocked_at.append(answered[0])
            block_until[0] = now[0] + 40  # PNCP keeps refusing for about 40 s after a 429
            return too_many
        answered[0] += 1
        return 200, {"ok": True}

    listing = _listing_transport_factory(
        base_transport=pages,
        rate_limiter=_no_pace(),
        log_func=lambda _message: None,
        sleep_func=sleep,
        budget_seconds=CATCH_UP_LISTING_DEADLINE_SECONDS,
    )()

    statuses = [listing("https://pncp.invalid/listing", {})[0] for _ in range(210)]

    assert statuses == [200] * 210
    assert len(blocked_at) == 20  # 20 blocks x 45 s = 900 s, more than the 600 s budget


def test_a_listing_that_stops_answering_fails_600_seconds_after_its_last_answer(monkeypatch):
    from semantic_index.daily_update import ListingDeadlineExceeded, _listing_transport_factory

    now = [0.0]
    slept: list[float] = []
    calls = [0]
    monkeypatch.setattr(
        "semantic_index.daily_update.time", SimpleNamespace(monotonic=lambda: now[0])
    )

    def sleep(seconds: float) -> None:
        slept.append(seconds)
        now[0] += seconds

    def pages(url, params=None, *, timeout=None):
        calls[0] += 1
        if calls[0] <= 20:
            now[0] += 40  # 20 slow pages that answer: 800 s in all
            return 200, {"ok": True}
        return 503, {}

    listing = _listing_transport_factory(
        base_transport=pages,
        rate_limiter=_no_pace(),
        log_func=lambda _message: None,
        sleep_func=sleep,
        budget_seconds=CATCH_UP_LISTING_DEADLINE_SECONDS,
    )()

    for _ in range(20):
        assert listing("https://pncp.invalid/listing", {})[0] == 200
    with pytest.raises(ListingDeadlineExceeded):
        listing("https://pncp.invalid/listing", {})

    assert sum(slept) == CATCH_UP_LISTING_DEADLINE_SECONDS


def test_listing_deadline_docstring_says_only_the_next_wait_raises():
    doc = " ".join(ListingDeadline.__doc__.split())

    assert "the next wait raises ListingDeadlineExceeded" in doc
    assert "request raises" not in doc


def test_the_first_429_wait_of_a_listing_is_45_seconds_then_follows_the_backoff(monkeypatch):
    from semantic_index.daily_update import _listing_transport_factory

    now = [0.0]
    slept: list[float] = []
    monkeypatch.setattr(
        "semantic_index.daily_update.time", SimpleNamespace(monotonic=lambda: now[0])
    )

    def sleep(seconds: float) -> None:
        slept.append(seconds)
        now[0] += seconds

    def pages(url, params=None, *, timeout=None):
        if now[0] < 100:  # PNCP refuses with 429 until the block ends at 100 s
            return 429, {"error": "Too Many Requests", "retry_after": None, "headers": {}}
        return 200, {"ok": True}

    listing = _listing_transport_factory(
        base_transport=pages,
        rate_limiter=_no_pace(),
        log_func=lambda _message: None,
        sleep_func=sleep,
        budget_seconds=CATCH_UP_LISTING_DEADLINE_SECONDS,
    )()

    assert listing("https://pncp.invalid/listing", {})[0] == 200
    assert slept == [45.0, 90.0]


def test_a_5xx_wait_of_a_listing_stays_at_30_seconds(monkeypatch):
    from semantic_index.daily_update import _listing_transport_factory

    now = [0.0]
    slept: list[float] = []
    calls = [0]
    monkeypatch.setattr(
        "semantic_index.daily_update.time", SimpleNamespace(monotonic=lambda: now[0])
    )

    def sleep(seconds: float) -> None:
        slept.append(seconds)
        now[0] += seconds

    def pages(url, params=None, *, timeout=None):
        calls[0] += 1
        return (503, {}) if calls[0] == 1 else (200, {"ok": True})

    listing = _listing_transport_factory(
        base_transport=pages,
        rate_limiter=_no_pace(),
        log_func=lambda _message: None,
        sleep_func=sleep,
        budget_seconds=CATCH_UP_LISTING_DEADLINE_SECONDS,
    )()

    assert listing("https://pncp.invalid/listing", {})[0] == 200
    assert slept == [30.0]


def test_the_last_request_after_a_wait_cut_to_zero_asks_for_one_second(monkeypatch):
    from semantic_index.daily_update import _listing_transport_factory

    now = [0.0]
    timeouts: list[float | None] = []
    slept: list[float] = []
    monkeypatch.setattr(
        "semantic_index.daily_update.time", SimpleNamespace(monotonic=lambda: now[0])
    )

    def sleep(seconds: float) -> None:
        slept.append(seconds)
        now[0] += seconds

    def pages(url, params=None, *, timeout=None):
        timeouts.append(timeout)
        if len(timeouts) == 1:
            now[0] += 599.5  # the first attempt fails after 599.5 s: half a second is left
            return 503, {}
        return 200, {"ok": True}

    listing = _listing_transport_factory(
        base_transport=pages,
        rate_limiter=_no_pace(),
        log_func=lambda _message: None,
        sleep_func=sleep,
        budget_seconds=CATCH_UP_LISTING_DEADLINE_SECONDS,
    )()

    assert listing("https://pncp.invalid/listing", {})[0] == 200
    assert slept == [0.5]
    assert timeouts == [90.0, 1.0]


def test_a_4xx_answer_spends_the_listing_budget(monkeypatch):
    from semantic_index.daily_update import ListingDeadlineExceeded, _listing_transport_factory

    now = [0.0]
    slept: list[float] = []
    calls: list[int] = []
    monkeypatch.setattr(
        "semantic_index.daily_update.time", SimpleNamespace(monotonic=lambda: now[0])
    )

    def sleep(seconds: float) -> None:
        slept.append(seconds)
        now[0] += seconds

    def pages(url, params=None, *, timeout=None):
        calls.append(1)
        if len(calls) == 1:
            now[0] += 599  # a slow 404 that takes 599 s; PNCP does not retry a 4xx
            return 404, {}
        return 503, {}

    listing = _listing_transport_factory(
        base_transport=pages,
        rate_limiter=_no_pace(),
        log_func=lambda _message: None,
        sleep_func=sleep,
        budget_seconds=CATCH_UP_LISTING_DEADLINE_SECONDS,
    )()

    assert listing("https://pncp.invalid/listing", {})[0] == 404
    with pytest.raises(ListingDeadlineExceeded):
        listing("https://pncp.invalid/listing", {})

    assert slept == [1.0]


@pytest.mark.django_db
@pytest.mark.parametrize(("cli_args", "expected"), [([], 8), (["--concurrency", "2"], 2)])
def test_catch_up_concurrency_reaches_the_purchase_pool(
    clock_on_21_dec, monkeypatch, cli_args: list[str], expected: int
):
    import concurrent.futures

    import semantic_index.daily_update as daily_update
    from tests.test_daily_index_update import _bulk_transport

    _registry(("2026-12-19", "success"))
    bulk = _bulk_transport(1)
    real_run = daily_update.run_daily_index_update
    real_pool = concurrent.futures.ThreadPoolExecutor
    seen_runs: list[int] = []
    seen_pools: list[int | None] = []

    class SpyPool(real_pool):
        def __init__(self, max_workers=None, *args, **kwargs):
            seen_pools.append(max_workers)
            super().__init__(max_workers, *args, **kwargs)

    def spy_run(**kwargs):
        seen_runs.append(kwargs["concurrency"])
        return real_run(**kwargs)

    monkeypatch.setattr(
        "semantic_index.daily_update.urllib_transport",
        lambda url, params=None, *, timeout=None: bulk(url, params),
    )
    monkeypatch.setattr("semantic_index.daily_update.run_daily_index_update", spy_run)
    monkeypatch.setattr(concurrent.futures, "ThreadPoolExecutor", SpyPool)
    monkeypatch.setattr(
        "semantic_index.daily_update.SentenceTransformerEmbeddingModel",
        lambda **_kwargs: FakeEmbeddingModel(name="test-a3-model", revision="rev1", dimension=16),
    )
    monkeypatch.setattr("semantic_index.get_qdrant_client", lambda **_kwargs: _make_memory_qdrant())

    call_command(
        "catch_up_daily_index",
        "--until",
        "2026-12-20",
        "--rate-limit",
        "1000",
        *cli_args,
        stdout=io.StringIO(),
        stderr=io.StringIO(),
    )

    assert seen_runs == [expected]
    assert seen_pools == [expected]
