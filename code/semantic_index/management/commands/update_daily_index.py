from contextlib import nullcontext

from django.core.management.base import BaseCommand, CommandError

from semantic_index.daily_update import (
    DEFAULT_CONCURRENCY,
    DEFAULT_RATE_LIMIT,
    DEFAULT_REQUEST_TIMEOUT,
    StopFlag,
    add_pacing_arguments,
    daily_index_lock,
    interrupt_exit_code,
    run_daily_index_update,
    stop_on_signals,
)


class Command(BaseCommand):
    help = (
        "Fetch one day's PNCP publications and items, build PublicItem records for that slice, "
        "and index only that slice into Qdrant."
    )
    stealth_options = ("transport", "embedding_model", "qdrant_client")

    def add_arguments(self, parser):
        parser.add_argument(
            "--date",
            type=str,
            default=None,
            help=(
                "Target publication date (YYYY-MM-DD). Defaults to yesterday in America/Sao_Paulo."
            ),
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help=("Fetch and count the daily slice without writing to PostgreSQL, Qdrant, or log."),
        )
        parser.add_argument(
            "--log-file",
            type=str,
            default=None,
            help=(
                "Optional path for the nightly JSONL run log "
                "(must be outside the repository; default: "
                "~/.local/state/preparatory-phase-support/daily_index_runs.jsonl)."
            ),
        )
        add_pacing_arguments(parser)

    def handle(self, *args, **options):
        dry_run = bool(options.get("dry_run"))
        stop = StopFlag()
        lock = nullcontext() if dry_run else daily_index_lock()
        with lock, stop_on_signals(stop):
            entry = run_daily_index_update(
                target_date_raw=options.get("date"),
                dry_run=dry_run,
                log_file=options.get("log_file"),
                transport=options.get("transport"),
                embedding_model=options.get("embedding_model"),
                qdrant_client=options.get("qdrant_client"),
                stdout_write=self.stdout.write,
                stderr_write=self.stderr.write,
                stop=stop,
                rate_limit=options.get("rate_limit", DEFAULT_RATE_LIMIT),
                concurrency=options.get("concurrency", DEFAULT_CONCURRENCY),
                request_timeout=options.get("request_timeout", DEFAULT_REQUEST_TIMEOUT),
            )
        if entry["status"] == "interrupted":
            raise SystemExit(interrupt_exit_code(stop))
        if entry["status"] == "partial_failure" and entry["failures"]:
            raise CommandError(
                f"update_daily_index completed with {len(entry['failures'])} failure(s)"
            )
        if entry["status"] == "partial_failure":
            raise CommandError(
                "update_daily_index built no item and "
                f"{len(entry['invalid_purchases'])} purchase(s) had an invalid numeroItem; "
                "the day stays open for the next run"
            )
