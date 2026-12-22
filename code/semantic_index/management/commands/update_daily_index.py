from django.core.management.base import BaseCommand

from semantic_index.daily_update import (
    StopFlag,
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
            )
        if entry["status"] == "interrupted":
            raise SystemExit(interrupt_exit_code(stop))
