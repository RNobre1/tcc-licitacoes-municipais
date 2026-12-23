"""Daily incremental fetch, PublicItem build, and Qdrant index update (A3)."""

from __future__ import annotations

import argparse
import concurrent.futures
import fcntl
import functools
import json
import math
import os
import re
import signal
import sys
import threading
import time
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from django.conf import settings
from django.core.management.base import CommandError
from django.db import transaction
from django.utils import timezone

import semantic_index
from ingestion.builder import InvalidItemNumberError, build_public_items
from ingestion.client import (
    DEFAULT_PNCP_BASE_URL,
    PncpResponseError,
    TransportCallable,
    fetch_items,
    fetch_publications,
    urllib_transport,
)
from ingestion.management.commands.fetch_pncp import (
    PNCP_TIMEZONE,
    create_retrying_transport,
    validate_request_timeout,
)
from ingestion.models import PublicItem, RawRecord
from ingestion.raw_records import latest_copies
from semantic_index.embedding import (
    EmbeddingModel,
    SentenceTransformerEmbeddingModel,
    collection_name_for_model,
)
from semantic_index.indexing import index_public_items_resumable
from semantic_index.system_model import SYSTEM_EMBEDDING_MODEL

DEFAULT_MODALITIES: tuple[int, ...] = (6, 8, 7)
DEFAULT_CONCURRENCY = 3
MIN_CONCURRENCY = 1
MAX_CONCURRENCY = 8
DEFAULT_RATE_LIMIT = 2.0
DEFAULT_REQUEST_TIMEOUT = 90.0
# The catch-up runs in the daytime and gets more pace than the nightly update, which stays on
# DEFAULT_RATE_LIMIT and DEFAULT_CONCURRENCY.
CATCH_UP_RATE_LIMIT = 6.0
CATCH_UP_CONCURRENCY = 8
DEFAULT_BATCH_SIZE = 256
PURCHASE_BATCH_SIZE = 200
# Statuses of a day that ran to its end without a success; it waits behind the days never tried.
RETRY_STATUSES = frozenset({"failed", "partial_failure"})
NEVER_TRIED = datetime.min.replace(tzinfo=UTC)
_STOP_SIGNALS = (signal.SIGINT, signal.SIGTERM)
_STOP_POLL_SECONDS = 0.05
_BUILD_FAIL_RE = re.compile(r"^Failed building purchase (?P<key>[^\s]+)\s+\((?P<exc>[^)]+)\):")


class StopRequested(Exception):
    """A clean stop was requested while this work was waiting or not started yet."""


class StopFlag:
    """Clean-stop request shared by a daily run: waits wake at once, no new purchase starts."""

    def __init__(self) -> None:
        self._event = threading.Event()
        self.signum: int | None = None

    def request(self, signum: int | None = None) -> None:
        if self.signum is None:
            self.signum = signum
        self._event.set()

    @property
    def requested(self) -> bool:
        return self._event.is_set()

    def raise_if_requested(self) -> None:
        if self._event.is_set():
            raise StopRequested

    def sleep(self, seconds: float) -> None:
        """Sleep up to `seconds`; raise StopRequested as soon as a stop is requested."""
        if self._event.wait(seconds):
            raise StopRequested


class DailyRunError(CommandError):
    """A daily run that cannot finish; `stage` names the step that stopped it."""

    def __init__(self, message: str, *, stage: str) -> None:
        super().__init__(message)
        self.stage = stage


def default_target_date(now: datetime | None = None) -> date:
    """Return yesterday's date in the Brasília (America/Sao_Paulo) timezone."""
    reference = now if now is not None else timezone.now()
    if timezone.is_naive(reference):
        reference = timezone.make_aware(reference, UTC)
    return reference.astimezone(PNCP_TIMEZONE).date() - timedelta(days=1)


def parse_target_date(value: str | date | None) -> date:
    """Parse a target date string (YYYY-MM-DD) or default to yesterday in Brasília."""
    if value is None:
        return default_target_date()
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    raw = str(value).strip()
    if not raw:
        return default_target_date()
    try:
        return datetime.strptime(raw, "%Y-%m-%d").date()
    except ValueError as exc:
        raise CommandError("Date must be in YYYY-MM-DD format") from exc


def validate_rate_limit(value: float | str) -> float:
    """Return the rate limit in requests per second, or refuse a value that is not positive."""
    try:
        rate = float(value)
    except (TypeError, ValueError) as exc:
        raise CommandError("--rate-limit must be a positive number of requests per second") from exc
    if not math.isfinite(rate) or rate <= 0:
        raise CommandError("--rate-limit must be a positive number of requests per second")
    return rate


def validate_concurrency(value: int | str) -> int:
    """Return the number of parallel purchase fetches, or refuse a value out of range."""
    try:
        workers = int(str(value).strip())
    except ValueError as exc:
        raise CommandError(
            f"--concurrency must be an integer from {MIN_CONCURRENCY} to {MAX_CONCURRENCY}"
        ) from exc
    if not MIN_CONCURRENCY <= workers <= MAX_CONCURRENCY:
        raise CommandError(
            f"--concurrency must be an integer from {MIN_CONCURRENCY} to {MAX_CONCURRENCY}"
        )
    return workers


def rate_limit_arg(raw: str) -> float:
    """argparse type for --rate-limit: same rule as validate_rate_limit, argparse-shaped error."""
    try:
        return validate_rate_limit(raw)
    except CommandError as exc:
        raise argparse.ArgumentTypeError(
            "must be a positive number of requests per second"
        ) from exc


def concurrency_arg(raw: str) -> int:
    """argparse type for --concurrency: same rule as validate_concurrency, argparse-shaped error."""
    try:
        return validate_concurrency(raw)
    except CommandError as exc:
        raise argparse.ArgumentTypeError(
            f"must be an integer from {MIN_CONCURRENCY} to {MAX_CONCURRENCY}"
        ) from exc


def request_timeout_arg(raw: str) -> float:
    """argparse type for --request-timeout: same rule as validate_request_timeout."""
    try:
        return validate_request_timeout(raw)
    except CommandError as exc:
        raise argparse.ArgumentTypeError("must be a positive, finite number of seconds") from exc


def add_pacing_arguments(
    parser: argparse.ArgumentParser,
    *,
    rate_limit: float = DEFAULT_RATE_LIMIT,
    concurrency: int = DEFAULT_CONCURRENCY,
) -> None:
    """Add --rate-limit, --concurrency and --request-timeout, shared by every daily command."""
    parser.add_argument(
        "--rate-limit",
        type=rate_limit_arg,
        default=rate_limit,
        help=(
            f"Maximum PNCP requests per second (default: {rate_limit}; must be a positive number)."
        ),
    )
    parser.add_argument(
        "--concurrency",
        type=concurrency_arg,
        default=concurrency,
        help=(
            "Purchases fetched in parallel "
            f"(default: {concurrency}; from {MIN_CONCURRENCY} to {MAX_CONCURRENCY})."
        ),
    )
    parser.add_argument(
        "--request-timeout",
        type=request_timeout_arg,
        default=DEFAULT_REQUEST_TIMEOUT,
        help=(
            "Seconds to wait for each PNCP response before it counts as failed "
            f"(default: {DEFAULT_REQUEST_TIMEOUT:g}; must be a positive number)."
        ),
    )


def default_daily_log_path() -> Path:
    """Return the default out-of-repo JSONL path for nightly index update runs."""
    return Path.home() / ".local" / "state" / "preparatory-phase-support" / "daily_index_runs.jsonl"


DAILY_LOCK_NAME = "daily_index.lock"


@contextmanager
def daily_index_lock() -> Iterator[None]:
    """Hold the lock every writing daily run takes; a second run is refused, not queued.

    The lock is an flock on a file beside the run log. The kernel releases it when the
    holder exits, even when killed, so a crash never leaves a stale lock behind.
    """
    lock_path = default_daily_log_path().parent / DAILY_LOCK_NAME
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with lock_path.open("a") as handle:
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise CommandError(
                f"Another daily index run is already active (lock: {lock_path}). "
                "Wait for it to finish, then run the command again."
            ) from exc
        yield


def resolve_daily_log_path(
    log_file: str | Path | None,
    *,
    repo_root: Path | None = None,
) -> Path:
    """Resolve the nightly log path and ensure it stays outside the repository."""
    default_path = default_daily_log_path()
    state_dir = default_path.parent
    if log_file:
        path_obj = Path(log_file).expanduser()
        if not path_obj.is_absolute():
            path_obj = state_dir / path_obj
    else:
        path_obj = default_path
    resolved = path_obj.resolve()
    root = (repo_root or Path(settings.BASE_DIR).resolve().parent).resolve()
    if resolved.is_relative_to(root):
        raise CommandError(f"Daily index log file must be outside the repository: {resolved}")
    return resolved


def _format_exception_reason(exc: BaseException) -> str:
    """Return exception class name and optional HTTP status without embedding payload text."""
    cls_name = exc.__class__.__name__
    status = getattr(exc, "status", None)
    if isinstance(status, int) and not isinstance(status, bool):
        return f"{cls_name} (HTTP {status})"
    return cls_name


def _chunked(items: Sequence[str], size: int = 2000) -> list[list[str]]:
    return [list(items[i : i + size]) for i in range(0, len(items), size)]


def _item_endpoint(cnpj: str, ano: int, seq: int) -> str:
    return f"/api/pncp/v1/orgaos/{cnpj}/compras/{ano}/{seq}/itens"


def _existing_item_endpoints(candidate_endpoints: Sequence[str]) -> set[str]:
    if not candidate_endpoints:
        return set()
    unique = list(dict.fromkeys(candidate_endpoints))
    found: set[str] = set()
    for chunk in _chunked(unique, 2000):
        found.update(
            RawRecord.objects.filter(endpoint__in=chunk).values_list("endpoint", flat=True)
        )
    return found


def _endpoints_answered_404(endpoints: Sequence[str]) -> set[str]:
    """Items endpoints whose stored record is the 404 sentinel: the PNCP purchase had no items."""
    if not endpoints:
        return set()
    unique = list(dict.fromkeys(endpoints))
    found: set[str] = set()
    for chunk in _chunked(unique, 2000):
        found.update(
            RawRecord.objects.filter(endpoint__in=chunk, status_code=404).values_list(
                "endpoint", flat=True
            )
        )
    return found


def _count_stored_items_for_endpoints(endpoints: Sequence[str]) -> tuple[int, int]:
    """Count deduplicated PNCP items and items with temResultado=True in RawRecord (read-only)."""
    if not endpoints:
        return 0, 0
    unique_eps = list(dict.fromkeys(endpoints))
    by_ep: dict[str, list[RawRecord]] = {}
    for chunk in _chunked(unique_eps, 2000):
        for rec in RawRecord.objects.filter(endpoint__in=chunk, status_code=200).iterator(
            chunk_size=1000
        ):
            by_ep.setdefault(rec.endpoint, []).append(rec)

    total = 0
    with_result = 0
    for recs in by_ep.values():
        for rec in latest_copies(recs):
            if isinstance(rec.payload, list):
                total += len(rec.payload)
                with_result += sum(
                    1
                    for item in rec.payload
                    if isinstance(item, dict) and bool(item.get("temResultado", False))
                )
    return total, with_result


def _save_batch(records: Sequence[RawRecord]) -> None:
    """Write one batch of raw records in its own transaction."""
    with transaction.atomic():
        RawRecord.objects.bulk_create(list(records))


def _run_batch(
    executor: concurrent.futures.Executor,
    fetch: Callable[[Any], Any],
    batch: Sequence[Any],
) -> list[Any]:
    """Run one batch to completion, in input order; wakes up regularly so signals are handled."""
    futures = [executor.submit(fetch, entry) for entry in batch]
    while concurrent.futures.wait(futures, timeout=_STOP_POLL_SECONDS).not_done:
        pass
    return [future.result() for future in futures]


@contextmanager
def stop_on_signals(stop: StopFlag) -> Iterator[None]:
    """Turn SIGINT and SIGTERM into a clean-stop request while the block runs (main thread only)."""
    if threading.current_thread() is not threading.main_thread():
        yield
        return
    previous = {signum: signal.getsignal(signum) for signum in _STOP_SIGNALS}
    for signum in _STOP_SIGNALS:
        signal.signal(signum, lambda sig, _frame: stop.request(sig))
    try:
        yield
    finally:
        for signum, handler in previous.items():
            signal.signal(signum, handler if handler is not None else signal.SIG_DFL)


def interrupt_exit_code(stop: StopFlag) -> int:
    """Exit code of an interrupted run: 128 plus the signal number, as shells report it."""
    return 128 + (stop.signum if stop.signum is not None else signal.SIGINT)


def _log_ends_mid_line(log_path: Path) -> bool:
    """True when a previous write was cut short, so the file does not end with a line break."""
    if not log_path.is_file() or log_path.stat().st_size == 0:
        return False
    with log_path.open("rb") as handle:
        handle.seek(-1, os.SEEK_END)
        return handle.read(1) != b"\n"


def append_daily_log_entry(log_path: Path, entry: dict[str, Any]) -> None:
    """Append a single JSONL record for a daily index update run.

    A record starts on a new line even when an earlier write was cut short.
    """
    log_path.parent.mkdir(parents=True, exist_ok=True)
    prefix = "\n" if _log_ends_mid_line(log_path) else ""
    with log_path.open("a", encoding="utf-8") as handle:
        handle.write(prefix + json.dumps(entry, ensure_ascii=False) + "\n")


def _stderr_line(message: str) -> None:
    sys.stderr.write(message + "\n")


def read_daily_index_log(
    log_path: Path,
    *,
    target_date: str | None = None,
    last: int = 1,
    warn: Callable[[str], None] | None = None,
) -> list[dict[str, Any]]:
    """Read recorded daily index update runs from a JSONL file.

    An unreadable line (for example one cut short by a crash) is skipped with a warning that
    names only its line number, so the rest of the history stays usable.
    """
    if not log_path.is_file():
        return []
    report = warn or _stderr_line
    entries: list[dict[str, Any]] = []
    with log_path.open("r", encoding="utf-8") as handle:
        for number, line in enumerate(handle, start=1):
            stripped = line.strip()
            if not stripped:
                continue
            try:
                entry = json.loads(stripped)
            except json.JSONDecodeError:
                entry = None
            if not isinstance(entry, dict):
                report(f"Daily index log line {number} is unreadable and was skipped.")
                continue
            entries.append(entry)
    if target_date is not None:
        entries = [entry for entry in entries if entry.get("target_date") == target_date]
    if last > 0:
        return entries[-last:]
    return entries


def _run_started_at(entry: dict[str, Any]) -> datetime | None:
    """Return when a logged run started, or None if the record has no usable time."""
    started = entry.get("started_at")
    if not isinstance(started, str):
        return None
    try:
        started_at = datetime.fromisoformat(started)
    except ValueError:
        return None
    return None if started_at.tzinfo is None else started_at


def _success_is_final(entry: dict[str, Any]) -> bool:
    """A success counts only if its run started after the day it covers ended in America/Sao_Paulo.

    The start is compared as a local date, not by cutting the stored string: a run stored in
    UTC can carry the next day's date while still being the same day in Brasilia.
    """
    started_at = _run_started_at(entry)
    if started_at is None:
        return False
    covered_day = date.fromisoformat(entry["target_date"])
    return started_at.astimezone(PNCP_TIMEZONE).date() > covered_day


def pending_daily_days(
    log_path: Path,
    *,
    until: date,
    warn: Callable[[str], None] | None = None,
) -> list[tuple[date, str | None]]:
    """Return (day, last status) for each day up to `until` without a final success.

    A day with no record at all counts as pending; the status is None for it. A logged success
    whose run started on or before the day it covers was taken before that day was over, so the
    day stays pending and its status says so.
    """
    last_entry: dict[date, dict[str, Any]] = {}
    for entry in read_daily_index_log(log_path, last=0, warn=warn):
        last_entry[date.fromisoformat(entry["target_date"])] = entry
    if not last_entry:
        return []
    pending: list[tuple[date, str | None]] = []
    day = min(last_entry)
    while day <= until:
        entry = last_entry.get(day)
        if entry is None:
            pending.append((day, None))
        elif entry.get("status") != "success":
            pending.append((day, entry.get("status", "")))
        elif not _success_is_final(entry):
            pending.append((day, "success before the day ended"))
        day += timedelta(days=1)

    # A pass stops after two fatal days in a row, so two days PNCP never answers would keep out
    # every day behind them. Days that never ran or were interrupted therefore come first, in
    # date order, and the retries come after, the one tried longest ago first: a day that has
    # just failed goes to the end of the queue.
    def order(item: tuple[date, str | None]) -> tuple[bool, datetime, date]:
        day, status = item
        if status not in RETRY_STATUSES:
            return False, NEVER_TRIED, day
        return True, _run_started_at(last_entry[day]) or NEVER_TRIED, day

    pending.sort(key=order)
    return pending


def catch_up_until(raw: str | date | None) -> date:
    """Return the last day a catch-up may index: yesterday in Brasília unless an earlier date."""
    yesterday = default_target_date()
    if raw is None:
        return yesterday
    day = parse_target_date(raw)
    if day > yesterday:
        raise CommandError(
            f"--until cannot be after {yesterday.isoformat()} "
            "(the day before today in America/Sao_Paulo)"
        )
    return day


def format_daily_log_entry(entry: dict[str, Any]) -> str:
    """Format a nightly log entry into a concise human-readable report."""
    counts = entry.get("counts") or {}
    failures = entry.get("failures") or []
    lines = [
        f"Target date: {entry.get('target_date')}",
        f"Status: {entry.get('status')}",
        f"Started at: {entry.get('started_at')}",
        f"Finished at: {entry.get('finished_at')}",
        f"Duration: {entry.get('duration_seconds')}s",
        f"Collection: {entry.get('collection_name')}",
        (
            f"Purchases: seen={counts.get('publications_seen', 0)}, "
            f"fetched={counts.get('purchases_fetched', 0)}, "
            f"skipped={counts.get('purchases_skipped', 0)}, "
            f"failed={counts.get('purchases_failed', 0)}"
        ),
        (f"Purchases without items (PNCP 404): {counts.get('purchases_without_items_404', 'n/a')}"),
        (
            f"Items: fetched={counts.get('items_fetched', 0)}, "
            f"with_result={counts.get('items_with_result', 0)}, "
            f"built={counts.get('items_built', 0)}, "
            f"in_slice={counts.get('items_in_slice', 0)}, "
            f"build_failed_purchases={counts.get('build_failed_purchases', 0)}"
        ),
        f"Points indexed: {counts.get('points_indexed', 0)}",
        f"Points skipped (already indexed): {counts.get('points_skipped', 0)}",
    ]
    invalid_purchases = entry.get("invalid_purchases") or []
    if not invalid_purchases:
        lines.append("Invalid purchases: none")
    else:
        lines.append(f"Invalid purchases ({len(invalid_purchases)}), not counted as failures:")
        for idx, invalid in enumerate(invalid_purchases, start=1):
            lines.append(f"  {idx}. {invalid.get('pncp_key')}: {invalid.get('reason')}")
    if not failures:
        lines.append("Failures: none")
    else:
        lines.append(f"Failures ({len(failures)}):")
        for idx, failure in enumerate(failures, start=1):
            key_info = failure.get("pncp_key") or failure.get("control") or "slice"
            lines.append(f"  {idx}. [{failure.get('stage')}] {key_info}: {failure.get('reason')}")
    return "\n".join(lines)


class ListingDeadlineExceeded(Exception):
    """The publications list kept failing until its time budget ran out."""


class ListingDeadline:
    """Time budget for one publications list call: failure time since the last answer.

    Retry waits and failed requests are charged to it. Every answered request (2xx) gives the
    whole budget back, so a long list that keeps answering, with rate-limit blocks along the
    way, never runs out, while a PNCP that stops answering fails the day once the budget is
    spent, counted from its last answer. A wait is cut to the budget left, and once the budget
    is spent the next wait raises ListingDeadlineExceeded, so an outage fails the day instead of
    retrying for an hour.
    """

    def __init__(
        self,
        seconds: float,
        *,
        sleep_func: Callable[[float], None],
        clock: Callable[[], float] | None = None,
    ) -> None:
        self._seconds = seconds
        self._sleep_func = sleep_func
        self.clock: Callable[[], float] = clock if clock is not None else time.monotonic
        self._spent = 0.0

    @property
    def remaining(self) -> float:
        return max(0.0, self._seconds - self._spent)

    def charge(self, seconds: float) -> None:
        self._spent += seconds

    def reset(self) -> None:
        """An answered request gives the whole budget back."""
        self._spent = 0.0

    def ensure_budget(self) -> None:
        if self.remaining <= 0:
            raise ListingDeadlineExceeded("publications list still failing after its time budget")

    def sleep(self, seconds: float) -> None:
        self.ensure_budget()
        wait = min(seconds, self.remaining)
        self._sleep_func(wait)
        self.charge(wait)


MIN_LISTING_REQUEST_TIMEOUT = 1.0
# PNCP keeps refusing for 31 to 41 s after a 429 (measured with a probe every 10 s), so a 30 s
# first wait lands inside the block and costs a second wait; 45 s clears it in one.
LISTING_RATE_LIMIT_INITIAL_WAIT = 45.0
LISTING_SERVER_ERROR_BACKOFF = 30.0


class _BudgetedRequest:
    """One listing call's requests: each timeout is capped by the budget left, a failed request
    charges its duration to the budget, and an answered one gives the budget back."""

    def __init__(
        self,
        *,
        base_transport: TransportCallable,
        request_timeout: float,
        deadline: ListingDeadline,
    ) -> None:
        self._base_transport = base_transport
        self._request_timeout = request_timeout
        self._deadline = deadline

    def __call__(self, url: str, params: dict[str, Any] | None = None) -> tuple[int, Any]:
        # The retry after a wait cut to the budget still gets one short request, so a PNCP that
        # came back during that wait is asked; the floor keeps that request's timeout above zero.
        timeout = max(
            min(self._request_timeout, self._deadline.remaining),
            MIN_LISTING_REQUEST_TIMEOUT,
        )
        started = self._deadline.clock()
        answered = False
        try:
            status, data = self._base_transport(url, params, timeout=timeout)
            answered = 200 <= status < 300
            return status, data
        finally:
            if answered:
                self._deadline.reset()
            else:
                self._deadline.charge(self._deadline.clock() - started)


def _stop_checked(
    transport: Callable[..., tuple[int, Any]], stop_flag: StopFlag
) -> Callable[..., tuple[int, Any]]:
    """Refuse to send a request once a stop was requested: the check runs before every request,
    retries included, so a stop is seen even when PNCP answers slowly and no wait happens."""

    def checked(url: str, params: dict[str, Any] | None = None, **kwargs: Any) -> tuple[int, Any]:
        stop_flag.raise_if_requested()
        return transport(url, params, **kwargs)

    return checked


def _listing_transport_factory(
    *,
    base_transport: TransportCallable,
    rate_limiter: Any,
    log_func: Callable[[str], None],
    sleep_func: Callable[[float], None],
    budget_seconds: float,
    request_timeout: float = DEFAULT_REQUEST_TIMEOUT,
) -> Callable[[], TransportCallable]:
    """Return a factory whose transports each start a fresh budget: one budget per listing call."""

    def make_listing_transport() -> TransportCallable:
        deadline = ListingDeadline(budget_seconds, sleep_func=sleep_func)
        budgeted = _BudgetedRequest(
            base_transport=base_transport,
            request_timeout=request_timeout,
            deadline=deadline,
        )
        return create_retrying_transport(
            base_transport=budgeted,
            rate_limiter=rate_limiter,
            log_func=log_func,
            sleep_func=deadline.sleep,
            rate_limit_initial_wait=LISTING_RATE_LIMIT_INITIAL_WAIT,
            backoff_factor=LISTING_SERVER_ERROR_BACKOFF,
        )

    return make_listing_transport


def _load_system_model() -> EmbeddingModel:
    return SentenceTransformerEmbeddingModel(**SYSTEM_EMBEDDING_MODEL.sentence_transformer_kwargs())


class SystemModelOnce:
    """Loads the system embedding model on first call and hands the same instance to later days."""

    def __init__(self) -> None:
        self._model: EmbeddingModel | None = None

    def __call__(self) -> EmbeddingModel:
        if self._model is None:
            self._model = _load_system_model()
        return self._model


def run_daily_index_update(
    *,
    target_date_raw: str | date | None = None,
    dry_run: bool = False,
    log_file: str | Path | None = None,
    transport: TransportCallable | None = None,
    embedding_model: EmbeddingModel | None = None,
    qdrant_client: Any = None,
    stdout_write: Callable[[str], None] | None = None,
    stderr_write: Callable[[str], None] | None = None,
    stop: StopFlag | None = None,
    rate_limit: float = DEFAULT_RATE_LIMIT,
    concurrency: int = DEFAULT_CONCURRENCY,
    model_loader: Callable[[], EmbeddingModel] | None = None,
    listing_deadline_seconds: float | None = None,
    request_timeout: float = DEFAULT_REQUEST_TIMEOUT,
) -> dict[str, Any]:
    """Execute one daily PNCP fetch, PublicItem build, and Qdrant index update for a date slice."""
    out = stdout_write or (lambda _msg: None)
    err_out = stderr_write or (lambda _msg: None)
    stop_flag = stop if stop is not None else StopFlag()

    target_dt = parse_target_date(target_date_raw)
    rate = validate_rate_limit(rate_limit)
    workers = validate_concurrency(concurrency)
    timeout_seconds = validate_request_timeout(request_timeout)
    modalities = list(DEFAULT_MODALITIES)
    resolved_log_path = resolve_daily_log_path(log_file)

    active_transport = transport
    listing_factory: Callable[[], TransportCallable] | None = None
    if active_transport is None:
        base_transport = _stop_checked(
            functools.partial(urllib_transport, timeout=timeout_seconds), stop_flag
        )
        active_transport = create_retrying_transport(
            base_transport=base_transport,
            rate_limit=rate,
            log_func=out,
            sleep_func=stop_flag.sleep,
        )
        if listing_deadline_seconds is not None:
            # Same rate limiter, so listing and item requests share one pace; only the time spent
            # failing is bounded, and each listing call gets its own budget.
            listing_factory = _listing_transport_factory(
                base_transport=_stop_checked(urllib_transport, stop_flag),
                rate_limiter=active_transport.rate_limiter,
                log_func=out,
                sleep_func=stop_flag.sleep,
                budget_seconds=listing_deadline_seconds,
                request_timeout=timeout_seconds,
            )
    elif hasattr(active_transport, "log_func") and active_transport.log_func is None:
        active_transport.log_func = out

    active_model_spec = embedding_model if embedding_model is not None else SYSTEM_EMBEDDING_MODEL
    collection_name = collection_name_for_model(active_model_spec)

    started_at = timezone.now().astimezone(PNCP_TIMEZONE)
    start_mono = time.monotonic()

    publications_seen = 0
    purchases_fetched = 0
    purchases_skipped = 0
    purchases_failed = 0
    purchases_without_items_404 = 0
    items_fetched = 0
    items_with_result = 0
    items_built = 0
    build_failed_purchases = 0
    items_in_slice = 0
    points_indexed = 0
    points_skipped = 0
    failures: list[dict[str, Any]] = []
    # Purchases with an invalid numeroItem: isolated like failures, but they do not make the day
    # partial. Only the exception class decides which list a build error goes to.
    invalid_purchases: list[dict[str, Any]] = []
    fatal_error: BaseException | None = None
    interrupted = False

    day_str = target_dt.strftime("%Y%m%d")
    day_dash = target_dt.isoformat()
    if not dry_run and target_dt >= timezone.now().astimezone(PNCP_TIMEZONE).date():
        err_out(
            f"{day_dash} is today or later in America/Sao_Paulo, so it is not finished: "
            "this run will be redone by the next catch-up."
        )

    out(
        f"Running daily index update for {day_dash} (modalities={modalities}, dry_run={dry_run})..."
    )

    try:
        day_pub_records: list[RawRecord] = []

        # Stage 1: Fetch PNCP publications and items for target_dt
        for mod in modalities:
            if stop_flag.requested:
                break
            pub_params: dict[str, Any] = {
                "dataInicial": day_str,
                "dataFinal": day_str,
                "codigoModalidadeContratacao": mod,
            }

            listing_transport = (
                listing_factory() if listing_factory is not None else active_transport
            )
            try:
                pub_records = fetch_publications(
                    params=pub_params,
                    transport=listing_transport,
                    base_url=DEFAULT_PNCP_BASE_URL,
                    save=not dry_run,
                )
            except StopRequested:
                break
            except Exception as exc:
                reason = _format_exception_reason(exc)
                err_out(f"Failed to fetch publications for modality {mod}: {reason}")
                failures.append(
                    {
                        "stage": "fetch_publications",
                        "pncp_key": None,
                        "control": f"{day_dash}/modality-{mod}",
                        "reason": reason,
                    }
                )
                fatal_error = DailyRunError(
                    f"Failed to fetch publications from PNCP ({reason})",
                    stage="fetch_publications",
                )
                raise fatal_error from exc

            day_pub_records.extend(pub_records)

            all_publications: list[dict[str, Any]] = []
            for pub_record in pub_records:
                data = pub_record.payload.get("data", [])
                if isinstance(data, list):
                    all_publications.extend(data)

            publications_seen += len(all_publications)

            candidate_endpoints: list[str] = []
            parsed_pubs: list[tuple[tuple[str, int, int], str, dict[str, Any]]] = []
            seen_in_mod: set[tuple[str, int, int]] = set()
            mod_failed = 0
            mod_skipped = 0
            mod_fetched = 0

            for pub in all_publications:
                orgao = pub.get("orgaoEntidade") or {}
                cnpj = orgao.get("cnpj") if isinstance(orgao, dict) else None
                ano = pub.get("anoCompra")
                sequencial = pub.get("sequencialCompra")
                controle = pub.get("numeroControlePNCP", "unknown")

                if not cnpj or not ano or sequencial is None:
                    err_out(f"Skipping publication with missing identification: {controle}")
                    purchases_failed += 1
                    mod_failed += 1
                    failures.append(
                        {
                            "stage": "fetch_items",
                            "pncp_key": None,
                            "control": str(controle),
                            "reason": "Missing identification",
                        }
                    )
                    continue

                pkey = (str(cnpj), int(ano), int(sequencial))
                if pkey in seen_in_mod:
                    mod_skipped += 1
                    purchases_skipped += 1
                    continue
                seen_in_mod.add(pkey)
                candidate_endpoints.append(_item_endpoint(*pkey))
                parsed_pubs.append((pkey, str(controle), pub))

            existing_eps = _existing_item_endpoints(candidate_endpoints)
            already_stored_eps: list[str] = []
            pending_pubs: list[tuple[str, int, int, str]] = []

            for pkey, controle, _pub in parsed_pubs:
                ep = _item_endpoint(*pkey)
                if ep in existing_eps:
                    mod_skipped += 1
                    purchases_skipped += 1
                    already_stored_eps.append(ep)
                else:
                    pending_pubs.append((pkey[0], pkey[1], pkey[2], controle))

            if already_stored_eps:
                purchases_without_items_404 += len(_endpoints_answered_404(already_stored_eps))

            if dry_run and already_stored_eps:
                stored_cnt, stored_with_res = _count_stored_items_for_endpoints(already_stored_eps)
                items_fetched += stored_cnt
                items_with_result += stored_with_res

            def _fetch_single(entry: tuple[str, int, int, str]):
                c, a, s, ctrl = entry
                try:
                    stop_flag.raise_if_requested()
                    it_records = fetch_items(
                        cnpj=c,
                        ano=a,
                        sequencial=s,
                        transport=active_transport,
                        base_url=DEFAULT_PNCP_BASE_URL,
                        save=False,
                    )
                    it_count = sum(
                        len(r.payload) for r in it_records if isinstance(r.payload, list)
                    )
                    res_count = sum(
                        1
                        for r in it_records
                        if isinstance(r.payload, list)
                        for item in r.payload
                        if isinstance(item, dict) and bool(item.get("temResultado", False))
                    )
                    return (c, a, s, it_records, it_count, res_count, None, ctrl, False)
                except StopRequested as exc:
                    return (c, a, s, [], 0, 0, exc, ctrl, False)
                except PncpResponseError as exc:
                    return (c, a, s, [], 0, 0, exc, ctrl, exc.status == 404)
                except Exception as exc:
                    return (c, a, s, [], 0, 0, exc, ctrl, False)

            for batch_start in range(0, len(pending_pubs), PURCHASE_BATCH_SIZE):
                if stop_flag.requested:
                    break
                batch = pending_pubs[batch_start : batch_start + PURCHASE_BATCH_SIZE]
                with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as executor:
                    results = _run_batch(executor, _fetch_single, batch)

                records_to_save: list[RawRecord] = []
                for c, a, s, it_recs, it_cnt, res_cnt, err, ctrl, is_404 in results:
                    if isinstance(err, StopRequested):
                        continue
                    if err is not None:
                        reason = _format_exception_reason(err)
                        err_out(f"Skipping publication {ctrl} due to items error: {reason}")
                        purchases_failed += 1
                        mod_failed += 1
                        failures.append(
                            {
                                "stage": "fetch_items",
                                "pncp_key": f"{c}/{a}/{s}",
                                "control": ctrl,
                                "reason": reason,
                            }
                        )
                        if is_404:
                            purchases_without_items_404 += 1
                        if is_404 and not dry_run:
                            records_to_save.append(
                                RawRecord(
                                    endpoint=_item_endpoint(c, a, s),
                                    params={},
                                    fetched_at=timezone.now(),
                                    payload={"status": 404, "error": reason},
                                    status_code=404,
                                )
                            )
                    else:
                        if not dry_run:
                            records_to_save.extend(it_recs)
                        items_fetched += it_cnt
                        items_with_result += res_cnt
                        purchases_fetched += 1
                        mod_fetched += 1

                if records_to_save and not dry_run:
                    _save_batch(records_to_save)

            out(
                f"[{day_dash} modality {mod}] seen: {len(all_publications)}, "
                f"fetched: {mod_fetched}, skipped: {mod_skipped}, failed: {mod_failed}"
            )

        if stop_flag.requested:
            interrupted = True
        elif dry_run:
            items_in_slice = items_fetched
        else:
            # Stage 2: Build PublicItem records strictly for target_dt
            def _on_build_error(msg: str, exc: Exception) -> None:
                if isinstance(exc, InvalidItemNumberError):
                    err_out(f"Invalid purchase {exc.pncp_key}: {exc}")
                    invalid_purchases.append({"pncp_key": exc.pncp_key, "reason": str(exc)})
                    return
                match = _BUILD_FAIL_RE.match(msg)
                if match:
                    key = match.group("key")
                    reason = match.group("exc")
                    err_out(f"Failed building purchase {key}: {reason}")
                    failures.append(
                        {
                            "stage": "build_public_items",
                            "pncp_key": key,
                            "control": None,
                            "reason": reason,
                        }
                    )
                else:
                    err_out("Failed building purchase in daily slice")
                    failures.append(
                        {
                            "stage": "build_public_items",
                            "pncp_key": None,
                            "control": None,
                            "reason": "BuildError",
                        }
                    )

            try:
                build_res = build_public_items(
                    start=target_dt,
                    end=target_dt,
                    failed_purchases_file=None,
                    on_error=_on_build_error,
                    pub_records=day_pub_records,
                    include_results=False,
                )
            except Exception as exc:
                reason = _format_exception_reason(exc)
                err_out(f"Failed to build public items: {reason}")
                failures.append(
                    {
                        "stage": "build_public_items",
                        "pncp_key": None,
                        "control": None,
                        "reason": reason,
                    }
                )
                fatal_error = DailyRunError(
                    f"Failed to build public items ({reason})", stage="build_public_items"
                )
                raise fatal_error from exc

            items_built = build_res.built_count
            build_failed_purchases = build_res.failed_count - len(invalid_purchases)

            # Stage 3: Index ONLY target_dt's PublicItem slice in Qdrant
            items_qs = PublicItem.objects.filter(published_on=target_dt).order_by("pk")
            items_in_slice = items_qs.count()
            items_with_result = items_qs.filter(has_result=True).count()

            if stop_flag.requested:
                interrupted = True
            elif items_in_slice > 0:
                try:
                    model = embedding_model
                    if model is None:
                        model = (model_loader or _load_system_model)()

                    client = (
                        qdrant_client
                        if qdrant_client is not None
                        else semantic_index.get_qdrant_client(timeout=60)
                    )
                    outcome = index_public_items_resumable(
                        model=model,
                        items=items_qs,
                        client=client,
                        batch_size=DEFAULT_BATCH_SIZE,
                        should_stop=lambda: stop_flag.requested,
                        skip_unchanged=True,
                    )
                    points_indexed = outcome.indexed
                    points_skipped = outcome.skipped
                    if outcome.interrupted:
                        interrupted = True
                except Exception as exc:
                    reason = _format_exception_reason(exc)
                    err_out(f"Failed to index public items into Qdrant: {reason}")
                    failures.append(
                        {
                            "stage": "index_public_items",
                            "pncp_key": None,
                            "control": None,
                            "reason": reason,
                        }
                    )
                    fatal_error = DailyRunError(
                        f"Failed to index public items into Qdrant ({reason})",
                        stage="index_public_items",
                    )
                    raise fatal_error from exc
    except BaseException as exc:
        if fatal_error is None:
            reason = _format_exception_reason(exc)
            err_out(f"Unexpected daily index update failure: {reason}")
            failures.append(
                {
                    "stage": "unexpected",
                    "pncp_key": None,
                    "control": None,
                    "reason": reason,
                }
            )
            fatal_error = exc
        raise
    finally:
        finished_at = timezone.now().astimezone(PNCP_TIMEZONE)
        duration_seconds = round(time.monotonic() - start_mono, 2)
        if fatal_error is not None:
            status = "failed"
        elif interrupted:
            status = "interrupted"
        elif failures or (invalid_purchases and items_built == 0):
            # Invalid purchases that built nothing are most likely an upstream format change:
            # the day stays open, so the next run retries it instead of closing it empty.
            status = "partial_failure"
        else:
            status = "success"

        log_entry: dict[str, Any] = {
            "target_date": day_dash,
            "started_at": started_at.isoformat(),
            "finished_at": finished_at.isoformat(),
            "duration_seconds": duration_seconds,
            "status": status,
            "modalities": modalities,
            "collection_name": collection_name,
            "counts": {
                "publications_seen": publications_seen,
                "purchases_fetched": purchases_fetched,
                "purchases_skipped": purchases_skipped,
                "purchases_failed": purchases_failed,
                "items_fetched": items_fetched,
                "items_with_result": items_with_result,
                "items_built": items_built,
                "build_failed_purchases": build_failed_purchases,
                "purchases_invalid": len(invalid_purchases),
                "items_in_slice": items_in_slice,
                "points_indexed": points_indexed,
                "points_skipped": points_skipped,
                "purchases_without_items_404": purchases_without_items_404,
            },
            "failures": failures,
            "invalid_purchases": invalid_purchases,
        }
        if not dry_run:
            try:
                append_daily_log_entry(resolved_log_path, log_entry)
            except Exception as log_exc:
                if fatal_error is None:
                    raise
                err_out(f"Failed to write daily index log: {_format_exception_reason(log_exc)}")

    out("\n--- Daily Index Update Summary ---")
    if dry_run:
        out("Dry run: no database or Qdrant writes performed.")
    out(f"Target date: {day_dash}")
    out(f"Publications: {publications_seen}")
    out(
        f"Purchases: fetched={purchases_fetched}, skipped={purchases_skipped}, "
        f"failed={purchases_failed}"
    )
    if dry_run:
        out(f"Items fetched/stored: {items_fetched}")
        out(f"Items with result (temResultado=True): {items_with_result}")
        out("Built items: n/a (dry run)")
    else:
        out(f"Items in slice: {items_in_slice}")
        out(f"Items with result (temResultado=True): {items_with_result}")
        out(f"Built items: {items_built}")
    out(f"Points indexed: {points_indexed}")
    out(f"Points skipped (already indexed): {points_skipped}")
    out(f"Purchases without items (PNCP 404): {purchases_without_items_404}")
    out(f"Failures: {len(failures)}")
    out(f"Invalid purchases: {len(invalid_purchases)}")
    for invalid in invalid_purchases:
        out(f"  {invalid['pncp_key']}: {invalid['reason']}")
    out(f"Elapsed: {duration_seconds:.2f}s")

    if interrupted:
        out("Run interrupted before the day finished. Run the same command again to resume.")
        return log_entry

    return log_entry


CATCH_UP_MAX_CONSECUTIVE_FATAL_DAYS = 2
# Total time the publications list may keep retrying for one day during a PNCP outage.
CATCH_UP_LISTING_DEADLINE_SECONDS = 600.0


@dataclass
class CatchUpResult:
    """What one catch-up pass did; the command turns it into messages and an exit code."""

    entries: list[dict[str, Any]] = field(default_factory=list)
    partial_days: list[str] = field(default_factory=list)
    fatal_days: list[str] = field(default_factory=list)
    fatal_stages: list[str] = field(default_factory=list)
    gave_up: bool = False
    interrupted: bool = False


def _clock_stamp() -> str:
    return timezone.now().astimezone(PNCP_TIMEZONE).strftime("%Y-%m-%d %H:%M:%S")


def run_catch_up(
    *,
    until: date,
    log_path: Path,
    stop: StopFlag,
    stdout_write: Callable[[str], None],
    stderr_write: Callable[[str], None],
    max_days: int | None = None,
    transport: TransportCallable | None = None,
    embedding_model: EmbeddingModel | None = None,
    qdrant_client: Any = None,
    rate_limit: float = CATCH_UP_RATE_LIMIT,
    concurrency: int = CATCH_UP_CONCURRENCY,
    request_timeout: float = DEFAULT_REQUEST_TIMEOUT,
) -> CatchUpResult:
    """Run each pending day up to `until`, one daily run per day.

    Days that never ran come first, in date order; then the days to retry (failed or with
    partial failures), the one tried longest ago first.
    Stops at a signal, or after CATCH_UP_MAX_CONSECUTIVE_FATAL_DAYS failed days in a row.
    A day that ends with partial failures does not stop the pass; it is reported at the end.
    """
    request_timeout = validate_request_timeout(request_timeout)
    pending = [day for day, _status in pending_daily_days(log_path, until=until, warn=stderr_write)]
    if max_days is not None:
        pending = pending[:max_days]
    model_loader = SystemModelOnce()
    result = CatchUpResult()

    for day in pending:
        if stop.requested:
            result.interrupted = True
            break
        stdout_write(f"{_clock_stamp()} start {day.isoformat()}")
        try:
            entry = run_daily_index_update(
                target_date_raw=day,
                log_file=log_path,
                transport=transport,
                embedding_model=embedding_model,
                qdrant_client=qdrant_client,
                stdout_write=stdout_write,
                stderr_write=stderr_write,
                stop=stop,
                rate_limit=rate_limit,
                concurrency=concurrency,
                model_loader=model_loader,
                listing_deadline_seconds=CATCH_UP_LISTING_DEADLINE_SECONDS,
                request_timeout=request_timeout,
            )
        except Exception as exc:
            stage = getattr(exc, "stage", "unexpected")
            stdout_write(f"{_clock_stamp()} end {day.isoformat()} status=failed stage={stage}")
            result.fatal_days.append(day.isoformat())
            result.fatal_stages.append(stage)
            if len(result.fatal_days) >= CATCH_UP_MAX_CONSECUTIVE_FATAL_DAYS:
                result.gave_up = True
                break
            continue

        result.fatal_days.clear()
        result.fatal_stages.clear()
        result.entries.append(entry)
        counts = entry["counts"]
        stdout_write(
            f"{_clock_stamp()} end {day.isoformat()} status={entry['status']} "
            f"purchases={counts['purchases_fetched']} items={counts['items_fetched']} "
            f"duration={entry['duration_seconds']:.2f}s"
        )
        if entry["status"] == "partial_failure":
            result.partial_days.append(day.isoformat())
        if entry["status"] == "interrupted" or stop.requested:
            result.interrupted = True
            break
    return result
