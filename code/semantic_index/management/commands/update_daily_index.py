import argparse

from django.core.management.base import BaseCommand

from ingestion.client import DEFAULT_PNCP_BASE_URL
from semantic_index.daily_update import (
    DEFAULT_BATCH_SIZE,
    DEFAULT_MODALITIES,
    run_daily_index_update,
)
from semantic_index.system_model import SYSTEM_EMBEDDING_MODEL

DEFAULT_MODEL = SYSTEM_EMBEDDING_MODEL.name
DEFAULT_REVISION = SYSTEM_EMBEDDING_MODEL.revision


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
            "--model",
            default=DEFAULT_MODEL,
            help=f"Embedding model name on Hugging Face hub (default: {DEFAULT_MODEL})",
        )
        parser.add_argument(
            "--revision",
            default=None,
            help=(
                "Pinned model commit revision from Hugging Face hub "
                f"(default for {DEFAULT_MODEL}: {DEFAULT_REVISION}; "
                "required when --model differs)"
            ),
        )
        parser.add_argument(
            "--uf",
            type=str,
            default=None,
            help="Optional UF state filter (default: national / all UFs).",
        )
        parser.add_argument(
            "--modality",
            nargs="*",
            type=int,
            default=list(DEFAULT_MODALITIES),
            help="PNCP modality ID(s) to include (default: 6 8 7).",
        )
        parser.add_argument(
            "--concurrency",
            type=int,
            default=3,
            help="Concurrent purchase-item fetch workers (1 to 4, default: 3).",
        )
        parser.add_argument(
            "--rate-limit",
            type=float,
            default=2.0,
            help="Max PNCP requests per second (default: 2.0).",
        )
        parser.add_argument(
            "--request-timeout",
            type=float,
            default=30.0,
            help="Timeout per HTTP request in seconds (default: 30.0).",
        )
        parser.add_argument(
            "--base-url",
            type=str,
            default=DEFAULT_PNCP_BASE_URL,
            help=argparse.SUPPRESS,
        )
        parser.add_argument(
            "--refetch-listings",
            action="store_true",
            help="Re-fetch publication listing pages even if stored pages already look complete.",
        )
        parser.add_argument(
            "--batch-size",
            type=int,
            default=DEFAULT_BATCH_SIZE,
            help=f"Batch size for embedding and Qdrant upserts (default: {DEFAULT_BATCH_SIZE}).",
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
        run_daily_index_update(
            target_date_raw=options.get("date"),
            dry_run=bool(options.get("dry_run")),
            model_name=options["model"],
            revision=options.get("revision"),
            uf=options.get("uf"),
            modality=options.get("modality"),
            concurrency=options["concurrency"],
            rate_limit=options["rate_limit"],
            request_timeout=options["request_timeout"],
            base_url=options["base_url"],
            refetch_listings=bool(options.get("refetch_listings")),
            batch_size=options["batch_size"],
            log_file=options.get("log_file"),
            transport=options.get("transport"),
            embedding_model=options.get("embedding_model"),
            qdrant_client=options.get("qdrant_client"),
            stdout_write=self.stdout.write,
            stderr_write=self.stderr.write,
        )
