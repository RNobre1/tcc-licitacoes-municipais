import concurrent.futures
import functools
import http.client
import json
import math
import re
import threading
import time
import urllib.error
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from ingestion.client import (
    DEFAULT_PNCP_BASE_URL,
    PncpResponseError,
    TransportCallable,
    fetch_item_results,
    fetch_items,
    fetch_publications,
    parse_retry_after,
    urllib_transport,
)
from ingestion.models import RawRecord

ITEM_ENDPOINT_PATTERN = re.compile(
    r"^/api/pncp/v1/orgaos/(?P<cnpj>\d+)/compras/(?P<ano>\d+)/(?P<seq>\d+)/itens$"
)
PNCP_TIMEZONE = ZoneInfo("America/Sao_Paulo")


class RateLimiter:
    """Thread-safe rate limiter enforcing a minimum interval between calls."""

    def __init__(
        self,
        requests_per_second: float = 2.0,
        time_func: Callable[[], float] | None = None,
        sleep_func: Callable[[float], None] | None = None,
    ) -> None:
        self.interval = 1.0 / requests_per_second if requests_per_second > 0 else 0.0
        self.time_func = time_func or time.monotonic
        self.sleep_func = sleep_func or time.sleep
        self._lock = threading.Lock()
        self._last_call: float = 0.0
        self._paused_until: float = 0.0

    def pause(self, duration: float) -> None:
        """Pause all threads sharing this limiter for the given duration in seconds."""
        if not math.isfinite(duration) or duration <= 0:
            return
        with self._lock:
            now = self.time_func()
            self._paused_until = max(self._paused_until, now + duration)

    def wait(self) -> float:
        """Wait if needed for rate limit interval and shared pauses. Returns waited duration."""
        with self._lock:
            now = self.time_func()
            base_time = max(now, self._paused_until)
            if self.interval > 0:
                scheduled_time = (
                    max(base_time, self._last_call + self.interval)
                    if self._last_call > 0
                    else base_time
                )
            else:
                scheduled_time = base_time
            wait_time = scheduled_time - now
            self._last_call = scheduled_time

        if wait_time > 0:
            self.sleep_func(wait_time)
        return max(0.0, wait_time)


class RetryingTransport:
    """Transport wrapper with exponential backoff on 429, 5xx, and network errors."""

    def __init__(
        self,
        base_transport: TransportCallable | None = None,
        max_attempts: int = 10,
        backoff_factor: float | None = None,
        sleep_func: Callable[[float], None] | None = None,
        rate_limiter: RateLimiter | None = None,
        rate_limit_initial_wait: float = 30.0,
        rate_limit_max_wait: float = 600.0,
        rate_limit_max_attempts: int = 10,
        log_func: Callable[[str], None] | None = None,
    ) -> None:
        self.base_transport = base_transport or urllib_transport
        self.max_attempts = max_attempts
        self.rate_limit_initial_wait = rate_limit_initial_wait
        self.rate_limit_max_wait = rate_limit_max_wait
        self.rate_limit_max_attempts = rate_limit_max_attempts
        self.backoff_factor = rate_limit_initial_wait if backoff_factor is None else backoff_factor
        self.sleep_func = sleep_func or time.sleep
        self.rate_limiter = rate_limiter
        self.log_func = log_func
        self._stats_lock = threading.Lock()
        self.backoff_waits_count = 0
        self.backoff_waits_by_reason: dict[str, int] = {
            "429": 0,
            "5xx": 0,
            "network": 0,
        }

    def _sanitize_retry_after(self, value: Any) -> float | None:
        if value is None:
            return None
        try:
            sec = float(value)
        except TypeError, ValueError:
            return None
        if not math.isfinite(sec) or sec <= 0:
            return None
        return min(self.rate_limit_max_wait, sec)

    def _record_backoff(
        self,
        reason_key: str,
        reason_label: str,
        url: str,
        duration: float,
        attempt: int,
        *,
        pause_limiter: bool = False,
    ) -> None:
        with self._stats_lock:
            self.backoff_waits_count += 1
            self.backoff_waits_by_reason[reason_key] = (
                self.backoff_waits_by_reason.get(reason_key, 0) + 1
            )
            if self.log_func is not None:
                self.log_func(
                    f"[backoff] {reason_label} on {url}: "
                    f"waiting {duration:.1f}s (attempt {attempt})"
                )
        if pause_limiter and self.rate_limiter is not None:
            self.rate_limiter.pause(duration)
        if duration > 0:
            self.sleep_func(duration)

    def __call__(self, url: str, params: dict[str, Any] | None = None) -> tuple[int, Any]:
        attempt = 1
        rate_limit_attempt = 1
        rate_limit_backoff_step = 0
        while True:
            if self.rate_limiter is not None:
                self.rate_limiter.wait()

            try:
                status, data = self.base_transport(url, params)
                if status == 429:
                    if rate_limit_attempt >= self.rate_limit_max_attempts:
                        return status, data
                    retry_after = None
                    if isinstance(data, dict):
                        retry_after = self._sanitize_retry_after(data.get("retry_after"))
                        if retry_after is None and "headers" in data:
                            hdrs = data["headers"]
                            if isinstance(hdrs, dict):
                                retry_after = self._sanitize_retry_after(
                                    parse_retry_after(
                                        hdrs.get("retry-after") or hdrs.get("Retry-After")
                                    )
                                )

                    if retry_after is not None:
                        sleep_duration = retry_after
                    else:
                        sleep_duration = min(
                            self.rate_limit_max_wait,
                            self.rate_limit_initial_wait * (2**rate_limit_backoff_step),
                        )
                        rate_limit_backoff_step += 1

                    self._record_backoff(
                        "429",
                        "rate limit (429)",
                        url,
                        sleep_duration,
                        rate_limit_attempt,
                        pause_limiter=True,
                    )
                    rate_limit_attempt += 1
                    continue

                if status < 500 or attempt >= self.max_attempts:
                    return status, data

                retry_after = None
                if isinstance(data, dict) and "headers" in data:
                    hdrs = data["headers"]
                    if isinstance(hdrs, dict):
                        retry_after = self._sanitize_retry_after(
                            parse_retry_after(hdrs.get("retry-after") or hdrs.get("Retry-After"))
                        )

                if retry_after is not None:
                    sleep_duration = retry_after
                else:
                    sleep_duration = min(
                        self.rate_limit_max_wait,
                        self.backoff_factor * (2 ** (attempt - 1)),
                    )

                self._record_backoff(
                    "5xx",
                    f"HTTP {status}",
                    url,
                    sleep_duration,
                    attempt,
                    pause_limiter=False,
                )
                attempt += 1
                continue

            except (
                TimeoutError,
                urllib.error.URLError,
                PncpResponseError,
                OSError,
                http.client.HTTPException,
            ) as exc:
                is_429 = False
                is_5xx = False
                if isinstance(exc, urllib.error.HTTPError):
                    if exc.code == 429:
                        is_429 = True
                    elif exc.code >= 500:
                        is_5xx = True
                    else:
                        raise
                elif isinstance(exc, PncpResponseError):
                    if exc.status == 429:
                        is_429 = True
                    elif exc.status is not None and exc.status >= 500:
                        is_5xx = True
                    else:
                        # Envelope/completeness violation: data integrity failure, fail immediately
                        raise

                if is_429:
                    if rate_limit_attempt >= self.rate_limit_max_attempts:
                        raise
                    retry_after = self._sanitize_retry_after(getattr(exc, "retry_after", None))
                    if retry_after is None and hasattr(exc, "headers") and exc.headers:
                        retry_after = self._sanitize_retry_after(
                            parse_retry_after(
                                exc.headers.get("retry-after") or exc.headers.get("Retry-After")
                            )
                        )
                    if retry_after is not None:
                        sleep_duration = retry_after
                    else:
                        sleep_duration = min(
                            self.rate_limit_max_wait,
                            self.rate_limit_initial_wait * (2**rate_limit_backoff_step),
                        )
                        rate_limit_backoff_step += 1

                    self._record_backoff(
                        "429",
                        "rate limit (429)",
                        url,
                        sleep_duration,
                        rate_limit_attempt,
                        pause_limiter=True,
                    )
                    rate_limit_attempt += 1
                    continue

                if attempt >= self.max_attempts:
                    raise

                sleep_duration = min(
                    self.rate_limit_max_wait,
                    self.backoff_factor * (2 ** (attempt - 1)),
                )
                reason_key = "5xx" if is_5xx else "network"
                self._record_backoff(
                    reason_key,
                    exc.__class__.__name__,
                    url,
                    sleep_duration,
                    attempt,
                    pause_limiter=False,
                )
                attempt += 1


REQUEST_TIMEOUT_ERROR = "--request-timeout must be a positive, finite number of seconds"


def validate_request_timeout(value: float | str) -> float:
    """Return the per-request timeout in seconds; refuse a value that is not positive and finite."""
    try:
        seconds = float(value)
    except (TypeError, ValueError) as exc:
        raise CommandError(REQUEST_TIMEOUT_ERROR) from exc
    if not math.isfinite(seconds) or seconds <= 0:
        raise CommandError(REQUEST_TIMEOUT_ERROR)
    return seconds


def create_retrying_transport(
    base_transport: TransportCallable | None = None,
    max_attempts: int = 10,
    backoff_factor: float | None = None,
    sleep_func: Callable[[float], None] | None = None,
    rate_limiter: RateLimiter | None = None,
    rate_limit: float = 2.0,
    rate_limit_initial_wait: float = 30.0,
    rate_limit_max_wait: float = 600.0,
    rate_limit_max_attempts: int = 10,
    log_func: Callable[[str], None] | None = None,
) -> RetryingTransport:
    if rate_limiter is None and rate_limit > 0:
        rate_limiter = RateLimiter(requests_per_second=rate_limit, sleep_func=sleep_func)
    return RetryingTransport(
        base_transport=base_transport,
        max_attempts=max_attempts,
        backoff_factor=backoff_factor,
        sleep_func=sleep_func,
        rate_limiter=rate_limiter,
        rate_limit_initial_wait=rate_limit_initial_wait,
        rate_limit_max_wait=rate_limit_max_wait,
        rate_limit_max_attempts=rate_limit_max_attempts,
        log_func=log_func,
    )


@dataclass(slots=True)
class _StoredListingPage:
    order_key: tuple[datetime, int]
    total_paginas: int
    purchase_keys: list[tuple[str, int, int]]
    pub_count: int
    valid: bool


def find_complete_listing_counts(
    start_dt: date,
    end_dt: date,
    modalities: Sequence[int],
    uf: str | None,
    existing_purchases: set[tuple[str, int, int]] | Callable[[], set[tuple[str, int, int]]],
) -> dict[tuple[str, int], int]:
    """Return seen publication counts for completely stored (YYYYMMDD, modality) slices."""
    start_str = start_dt.strftime("%Y%m%d")
    end_str = end_dt.strftime("%Y%m%d")
    mod_set = set(modalities)
    target_uf = uf or None

    pages_by_slice: dict[tuple[str, int], dict[int, _StoredListingPage]] = {}
    listing_qs = (
        RawRecord.objects.filter(
            endpoint="/api/consulta/v1/contratacoes/publicacao",
            status_code=200,
        )
        .values_list("id", "fetched_at", "params", "payload")
        .iterator(chunk_size=200)
    )
    for rec_id, fetched_at, params, payload in listing_qs:
        if not isinstance(params, dict) or not isinstance(payload, dict):
            continue
        day_init = params.get("dataInicial")
        day_end = params.get("dataFinal")
        if not isinstance(day_init, str) or day_init != day_end:
            continue
        if not (start_str <= day_init <= end_str):
            continue
        if (params.get("uf") or None) != target_uf:
            continue
        mod_raw = params.get("codigoModalidadeContratacao")
        if isinstance(mod_raw, bool) or mod_raw is None:
            continue
        try:
            mod = int(mod_raw)
        except TypeError, ValueError:
            continue
        if mod not in mod_set:
            continue

        pagina = params.get("pagina", payload.get("numeroPagina"))
        total_paginas = payload.get("totalPaginas")
        if (
            not isinstance(pagina, int)
            or isinstance(pagina, bool)
            or pagina < 1
            or not isinstance(total_paginas, int)
            or isinstance(total_paginas, bool)
            or total_paginas < 1
        ):
            continue

        data = payload.get("data")
        purchase_keys: list[tuple[str, int, int]] = []
        valid = isinstance(data, list)
        pub_count = len(data) if valid else 0
        if valid:
            for pub in data:
                if not isinstance(pub, dict):
                    valid = False
                    break
                orgao = pub.get("orgaoEntidade")
                cnpj = orgao.get("cnpj") if isinstance(orgao, dict) else None
                ano = pub.get("anoCompra")
                seq = pub.get("sequencialCompra")
                if not cnpj or not ano or seq is None:
                    valid = False
                    break
                try:
                    purchase_keys.append((str(cnpj), int(ano), int(seq)))
                except TypeError, ValueError:
                    valid = False
                    break

        slice_key = (day_init, mod)
        pages = pages_by_slice.setdefault(slice_key, {})
        order_key = (fetched_at, rec_id)
        prev = pages.get(pagina)
        if prev is None or order_key > prev.order_key:
            pages[pagina] = _StoredListingPage(
                order_key=order_key,
                total_paginas=total_paginas,
                purchase_keys=purchase_keys,
                pub_count=pub_count,
                valid=valid,
            )

    if not pages_by_slice:
        return {}

    known_purchases = existing_purchases() if callable(existing_purchases) else existing_purchases
    complete: dict[tuple[str, int], int] = {}
    for slice_key, pages in pages_by_slice.items():
        page_1 = pages.get(1)
        if page_1 is None or not page_1.valid:
            continue
        day_dt = datetime.strptime(slice_key[0], "%Y%m%d").date()
        next_day = day_dt + timedelta(days=1)
        day_end_brt = datetime(
            next_day.year,
            next_day.month,
            next_day.day,
            0,
            0,
            tzinfo=PNCP_TIMEZONE,
        )
        total_pages = page_1.total_paginas
        is_complete = True
        seen_count = 0
        for p_num in range(1, total_pages + 1):
            page = pages.get(p_num)
            if page is None or not page.valid or page.total_paginas != total_pages:
                is_complete = False
                break
            page_fetched_at = page.order_key[0]
            if timezone.is_naive(page_fetched_at):
                page_fetched_at = timezone.make_aware(page_fetched_at, UTC)
            if page_fetched_at < day_end_brt:
                is_complete = False
                break
            if any(pk not in known_purchases for pk in page.purchase_keys):
                is_complete = False
                break
            seen_count += page.pub_count
        if is_complete:
            complete[slice_key] = seen_count

    return complete


class Command(BaseCommand):
    help = "Fetch public procurement publications and items from PNCP API."
    stealth_options = ("transport",)

    def add_arguments(self, parser):
        parser.add_argument(
            "--start",
            required=True,
            help="Start date in YYYY-MM-DD format",
        )
        parser.add_argument(
            "--end",
            required=True,
            help="End date in YYYY-MM-DD format",
        )
        parser.add_argument(
            "--uf",
            default=None,
            help="Federative Unit code (default: None for all states / national search)",
        )
        parser.add_argument(
            "--modality",
            nargs="*",
            default=[6, 8, 7],
            help="Procurement modality code(s), e.g. 6 8 7 (default: 6 8 7)",
        )
        parser.add_argument(
            "--concurrency",
            type=int,
            default=3,
            help="Number of concurrent item-fetching threads (1 to 4, default: 3)",
        )
        parser.add_argument(
            "--rate-limit",
            type=float,
            default=2.0,
            help="Maximum requests per second across all threads (default: 2.0, <=0 to disable)",
        )
        parser.add_argument(
            "--request-timeout",
            type=float,
            default=30.0,
            help="Seconds to wait for each PNCP response before retrying (default: 30.0)",
        )
        parser.add_argument(
            "--base-url",
            default=DEFAULT_PNCP_BASE_URL,
            help="Base URL for PNCP API",
        )
        parser.add_argument(
            "--with-results",
            action="store_true",
            default=False,
            help=(
                "Fetch item results for items with temResultado=True "
                "(purchases already stored in DB are skipped on resumption)"
            ),
        )
        default_failed_file = (
            Path.home()
            / ".local"
            / "state"
            / "preparatory-phase-support"
            / "fetch_failed_purchases.jsonl"
        )
        parser.add_argument(
            "--failed-purchases-file",
            default=str(default_failed_file),
            help="Path to JSONL file to write failed purchase records",
        )
        parser.add_argument(
            "--refetch-listings",
            action="store_true",
            default=False,
            help="Refetch publication listing pages even for completely stored days",
        )

    def handle(self, *args, **options):
        start_str = options["start"]
        end_str = options["end"]

        try:
            start_dt = datetime.strptime(start_str, "%Y-%m-%d").date()
            end_dt = datetime.strptime(end_str, "%Y-%m-%d").date()
        except ValueError as exc:
            raise CommandError("Dates must be in YYYY-MM-DD format") from exc

        if start_dt > end_dt:
            raise CommandError("Start date cannot be after end date")

        uf = options.get("uf")
        raw_mod = options.get("modality")
        if raw_mod is None:
            modalities = [6, 8, 7]
        elif isinstance(raw_mod, int):
            modalities = [raw_mod]
        elif isinstance(raw_mod, str):
            modalities = [int(p) for p in raw_mod.replace(",", " ").split()]
        elif isinstance(raw_mod, list):
            modalities = []
            for item in raw_mod:
                if isinstance(item, int):
                    modalities.append(item)
                elif isinstance(item, str):
                    for part in item.replace(",", " ").split():
                        modalities.append(int(part))
            if not modalities:
                modalities = [6, 8, 7]
        else:
            modalities = [6, 8, 7]

        concurrency = max(1, min(4, int(options.get("concurrency") or 3)))
        base_url = options.get("base_url", DEFAULT_PNCP_BASE_URL)
        with_results = bool(options.get("with_results"))
        refetch_listings = bool(options.get("refetch_listings"))
        rate_limit_opt = options.get("rate_limit")
        rate_limit = float(rate_limit_opt) if rate_limit_opt is not None else 2.0
        request_timeout_opt = options.get("request_timeout")
        request_timeout = validate_request_timeout(
            request_timeout_opt if request_timeout_opt is not None else 30.0
        )
        transport = options.get("transport")
        if transport is None:
            transport = create_retrying_transport(
                base_transport=functools.partial(urllib_transport, timeout=request_timeout),
                rate_limit=rate_limit,
                log_func=self.stdout.write,
            )
        elif hasattr(transport, "log_func") and transport.log_func is None:
            transport.log_func = self.stdout.write

        state_dir = Path.home() / ".local" / "state" / "preparatory-phase-support"
        repo_root = Path(settings.BASE_DIR).resolve().parent
        failed_purchases_path = options.get("failed_purchases_file")
        if failed_purchases_path:
            path_obj = Path(failed_purchases_path).expanduser()
            if not path_obj.is_absolute():
                path_obj = state_dir / path_obj
        else:
            path_obj = state_dir / "fetch_failed_purchases.jsonl"
        resolved_failed_path = path_obj.resolve()
        if resolved_failed_path.is_relative_to(repo_root):
            raise CommandError(
                f"Failed purchases file must be outside the repository: {resolved_failed_path}"
            )
        resolved_failed_path.parent.mkdir(parents=True, exist_ok=True)
        failed_file = resolved_failed_path.open("a", encoding="utf-8")

        start_time = time.monotonic()

        self.stdout.write(
            f"Fetching PNCP publications from {start_str} to {end_str} "
            f"(UF={uf or 'ALL'}, modalities={modalities}, concurrency={concurrency})..."
        )

        existing_purchases: set[tuple[str, int, int]] | None = None

        def _get_existing_purchases() -> set[tuple[str, int, int]]:
            nonlocal existing_purchases
            if existing_purchases is None:
                existing_purchases = set()
                for ep in (
                    RawRecord.objects.filter(endpoint__startswith="/api/pncp/v1/orgaos/")
                    .filter(endpoint__endswith="/itens")
                    .values_list("endpoint", flat=True)
                    .iterator(chunk_size=2000)
                ):
                    m = ITEM_ENDPOINT_PATTERN.match(ep)
                    if m:
                        existing_purchases.add(
                            (m.group("cnpj"), int(m.group("ano")), int(m.group("seq")))
                        )
            return existing_purchases

        publications_count = 0
        item_pages_count = 0
        items_count = 0
        results_count = 0
        skipped_already_stored = 0
        failures_count = 0

        try:
            complete_listings = (
                {}
                if refetch_listings
                else find_complete_listing_counts(
                    start_dt, end_dt, modalities, uf, _get_existing_purchases
                )
            )
            # Walk day by day
            current_dt = start_dt
            while current_dt <= end_dt:
                day_str = current_dt.strftime("%Y%m%d")
                day_dash = current_dt.strftime("%Y-%m-%d")

                for mod in modalities:
                    if (day_str, mod) in complete_listings:
                        mod_seen = complete_listings[(day_str, mod)]
                        publications_count += mod_seen
                        skipped_already_stored += mod_seen
                        self.stdout.write(
                            f"[{day_dash} modality {mod}] seen: {mod_seen}, "
                            f"fetched: 0, skipped: {mod_seen}, failed: 0 (complete)"
                        )
                        continue

                    pub_params: dict[str, Any] = {
                        "dataInicial": day_str,
                        "dataFinal": day_str,
                        "codigoModalidadeContratacao": mod,
                    }
                    if uf:
                        pub_params["uf"] = uf

                    try:
                        pub_records = fetch_publications(
                            params=pub_params,
                            transport=transport,
                            base_url=base_url,
                            save=True,
                        )
                    except Exception as exc:
                        raise CommandError(
                            f"Failed to fetch publications from PNCP: {exc}"
                        ) from exc

                    all_publications: list[dict[str, Any]] = []
                    for pub_record in pub_records:
                        data = pub_record.payload.get("data", [])
                        if isinstance(data, list):
                            all_publications.extend(data)

                    publications_count += len(all_publications)

                    mod_seen = len(all_publications)
                    mod_fetched = 0
                    mod_skipped = 0
                    mod_failed = 0

                    pubs_to_fetch: list[dict[str, Any]] = []
                    seen_purchase_keys: set[tuple[str, int, int]] = set()
                    for pub in all_publications:
                        cnpj = pub.get("orgaoEntidade", {}).get("cnpj")
                        ano = pub.get("anoCompra")
                        sequencial = pub.get("sequencialCompra")
                        controle = pub.get("numeroControlePNCP", "unknown")

                        if not cnpj or not ano or sequencial is None:
                            self.stderr.write(
                                f"Skipping publication with missing identification: {controle}"
                            )
                            failures_count += 1
                            mod_failed += 1
                            if failed_file:
                                failed_rec = {
                                    "timestamp": timezone.now().isoformat(),
                                    "purchase_key": [
                                        str(cnpj or ""),
                                        int(ano or 0),
                                        int(sequencial or 0),
                                    ],
                                    "control": controle,
                                    "error": "Missing identification",
                                }
                                failed_file.write(json.dumps(failed_rec) + "\n")
                                failed_file.flush()
                            continue

                        purchase_key = (str(cnpj), int(ano), int(sequencial))
                        if purchase_key in _get_existing_purchases():
                            skipped_already_stored += 1
                            mod_skipped += 1
                            continue
                        if purchase_key in seen_purchase_keys:
                            mod_skipped += 1
                            continue

                        seen_purchase_keys.add(purchase_key)
                        pubs_to_fetch.append(pub)

                    # Fetch items for pending publications using worker pool
                    def _fetch_single_pub(pub_data: dict[str, Any]):
                        c = str(pub_data.get("orgaoEntidade", {}).get("cnpj"))
                        a = int(pub_data.get("anoCompra"))
                        s = int(pub_data.get("sequencialCompra"))
                        ctrl = pub_data.get("numeroControlePNCP", f"{c}/{a}/{s}")

                        try:
                            it_records = fetch_items(
                                cnpj=c,
                                ano=a,
                                sequencial=s,
                                transport=transport,
                                base_url=base_url,
                                save=False,
                            )
                            it_count = sum(
                                len(r.payload) for r in it_records if isinstance(r.payload, list)
                            )

                            res_recs: list[RawRecord] = []
                            if with_results:
                                items_for_pub: list[dict[str, Any]] = []
                                for r in it_records:
                                    if isinstance(r.payload, list):
                                        items_for_pub.extend(r.payload)
                                for it in items_for_pub:
                                    if it.get("temResultado") is True:
                                        num_it = it.get("numeroItem")
                                        if num_it is not None:
                                            res_rec = fetch_item_results(
                                                cnpj=c,
                                                ano=a,
                                                sequencial=s,
                                                numero_item=int(num_it),
                                                transport=transport,
                                                base_url=base_url,
                                                save=False,
                                            )
                                            res_recs.append(res_rec)

                            return (c, a, s, it_records, it_count, res_recs, None, ctrl, False)
                        except PncpResponseError as exc:
                            is_404 = exc.status == 404
                            return (c, a, s, [], 0, [], exc, ctrl, is_404)
                        except Exception as exc:
                            return (c, a, s, [], 0, [], exc, ctrl, False)

                    if pubs_to_fetch:
                        if concurrency == 1:
                            results = [_fetch_single_pub(p) for p in pubs_to_fetch]
                        else:
                            with concurrent.futures.ThreadPoolExecutor(
                                max_workers=concurrency
                            ) as executor:
                                results = list(executor.map(_fetch_single_pub, pubs_to_fetch))

                        records_to_save: list[RawRecord] = []
                        for c, a, s, it_recs, it_cnt, res_recs, err, ctrl, is_404 in results:
                            if err is not None:
                                self.stderr.write(
                                    f"Skipping publication {ctrl} due to items error: {err}"
                                )
                                failures_count += 1
                                mod_failed += 1
                                if is_404:
                                    rec_404 = RawRecord(
                                        endpoint=f"/api/pncp/v1/orgaos/{c}/compras/{a}/{s}/itens",
                                        params={},
                                        fetched_at=timezone.now(),
                                        payload={
                                            "status": 404,
                                            "message": str(err),
                                        },
                                        status_code=404,
                                    )
                                    records_to_save.append(rec_404)
                                    _get_existing_purchases().add((c, a, s))
                                if failed_file:
                                    failed_rec = {
                                        "timestamp": timezone.now().isoformat(),
                                        "purchase_key": [str(c), int(a), int(s)],
                                        "control": ctrl,
                                        "error": str(err),
                                    }
                                    failed_file.write(json.dumps(failed_rec) + "\n")
                                    failed_file.flush()
                            else:
                                records_to_save.extend(it_recs)
                                records_to_save.extend(res_recs)
                                _get_existing_purchases().add((c, a, s))
                                item_pages_count += len(it_recs)
                                items_count += it_cnt
                                results_count += len(res_recs)
                                mod_fetched += 1

                        if records_to_save:
                            with transaction.atomic():
                                RawRecord.objects.bulk_create(records_to_save)

                    self.stdout.write(
                        f"[{day_dash} modality {mod}] seen: {mod_seen}, "
                        f"fetched: {mod_fetched}, skipped: {mod_skipped}, failed: {mod_failed}"
                    )

                current_dt += timedelta(days=1)
        finally:
            if failed_file is not None:
                failed_file.close()

        elapsed = time.monotonic() - start_time
        backoff_waits = getattr(transport, "backoff_waits_count", 0)
        by_reason = getattr(transport, "backoff_waits_by_reason", None)
        if by_reason and backoff_waits > 0:
            breakdown = ", ".join(f"{k}: {v}" for k, v in by_reason.items() if v > 0)
            backoff_line = f"Backoff waits: {backoff_waits} ({breakdown})"
        else:
            backoff_line = f"Backoff waits: {backoff_waits}"

        self.stdout.write("\n--- Ingestion Summary ---")
        self.stdout.write(f"Publications: {publications_count}")
        self.stdout.write(f"Item pages: {item_pages_count}")
        self.stdout.write(f"Items: {items_count}")
        self.stdout.write(f"Skipped already stored: {skipped_already_stored}")
        if with_results:
            self.stdout.write(f"Item results: {results_count}")
        self.stdout.write(f"Failures: {failures_count}")
        self.stdout.write(backoff_line)
        self.stdout.write(f"Elapsed: {elapsed:.2f}s")

        if failures_count > 0:
            raise CommandError(f"fetch_pncp completed with {failures_count} failure(s)")
