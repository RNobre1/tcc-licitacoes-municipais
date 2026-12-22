import argparse

from django.core.management.base import BaseCommand, CommandError

from semantic_index.daily_update import (
    DEFAULT_CONCURRENCY,
    DEFAULT_RATE_LIMIT,
    MAX_CONCURRENCY,
    MIN_CONCURRENCY,
    StopFlag,
    interrupt_exit_code,
    run_daily_index_update,
    stop_on_signals,
    validate_concurrency,
    validate_rate_limit,
)


def _rate_limit_arg(raw: str) -> float:
    try:
        return validate_rate_limit(raw)
    except CommandError as exc:
        raise argparse.ArgumentTypeError(
            "must be a positive number of requests per second"
        ) from exc


def _concurrency_arg(raw: str) -> int:
    try:
        return validate_concurrency(raw)
    except CommandError as exc:
        raise argparse.ArgumentTypeError(
            f"must be an integer from {MIN_CONCURRENCY} to {MAX_CONCURRENCY}"
        ) from exc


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
        parser.add_argument(
            "--rate-limit",
            type=_rate_limit_arg,
            default=DEFAULT_RATE_LIMIT,
            help=(
                "Maximum PNCP requests per second "
                f"(default: {DEFAULT_RATE_LIMIT}; must be a positive number)."
            ),
        )
        parser.add_argument(
            "--concurrency",
            type=_concurrency_arg,
            default=DEFAULT_CONCURRENCY,
            help=(
                "Purchases fetched in parallel "
                f"(default: {DEFAULT_CONCURRENCY}; from {MIN_CONCURRENCY} to {MAX_CONCURRENCY})."
            ),
        )

    def handle(self, *args, **options):
        stop = StopFlag()
        with stop_on_signals(stop):
            entry = run_daily_index_update(
                target_date_raw=options.get("date"),
                dry_run=bool(options.get("dry_run")),
                log_file=options.get("log_file"),
                transport=options.get("transport"),
                embedding_model=options.get("embedding_model"),
                qdrant_client=options.get("qdrant_client"),
                stdout_write=self.stdout.write,
                stderr_write=self.stderr.write,
                stop=stop,
                rate_limit=options.get("rate_limit", DEFAULT_RATE_LIMIT),
                concurrency=options.get("concurrency", DEFAULT_CONCURRENCY),
            )
        if entry["status"] == "interrupted":
            raise SystemExit(interrupt_exit_code(stop))
