"""Load precomputed Arctic battery vectors (plus non-battery PublicItems) into Qdrant."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from django.core.management.base import BaseCommand, CommandError

import semantic_index
from semantic_index.battery_loader import (
    DEFAULT_BATTERY_DIR,
    DEFAULT_POST_LOAD_TIMEOUT_SECONDS,
    DEFAULT_UPDATE_QUEUE_LIMIT,
    SPOT_CHECK_SAMPLE_SIZE,
    BatteryValidationError,
    run_battery_load,
    verify_and_prepare_battery,
    verify_collection_post_load,
)
from semantic_index.embedding import SentenceTransformerEmbeddingModel, collection_name_for_model
from semantic_index.system_model import SYSTEM_EMBEDDING_MODEL


class Command(BaseCommand):
    help = (
        "Preflight and load the precomputed Arctic battery vectors (plus non-battery PublicItems) "
        "into Qdrant over REST."
    )

    def add_arguments(self, parser: Any) -> None:
        parser.add_argument(
            "--battery-dir",
            type=str,
            default=str(DEFAULT_BATTERY_DIR),
            help=(
                "Directory containing battery manifests, items.npz, and chunks "
                f"(default: {DEFAULT_BATTERY_DIR})"
            ),
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help=(
                "Run all preflight, hash-chain, DB consistency, and "
                f"{SPOT_CHECK_SAMPLE_SIZE}-item spot checks without connecting to Qdrant."
            ),
        )
        parser.add_argument(
            "--verify-only",
            action="store_true",
            help=(
                "Skip loading; wait for collection green, verify exact count against DB total "
                "(or --limit), and check 50 DB-sampled points."
            ),
        )
        parser.add_argument(
            "--collection",
            type=str,
            default=None,
            help="Optional collection name override (intended for trial runs only).",
        )
        parser.add_argument(
            "--limit",
            type=int,
            default=None,
            help="Cap the number of PublicItems loaded (intended for trial runs).",
        )
        parser.add_argument(
            "--resume-after-pk",
            type=int,
            default=None,
            help="Resume loading strictly after this PublicItem primary key.",
        )
        parser.add_argument(
            "--batch-size",
            type=int,
            default=500,
            help="REST upsert batch size (default: 500).",
        )
        parser.add_argument(
            "--progress-every",
            type=int,
            default=10_000,
            help="Emit rate, last_pk, and ETA every N loaded points (default: 10000).",
        )
        parser.add_argument(
            "--post-load-timeout",
            type=float,
            default=float(DEFAULT_POST_LOAD_TIMEOUT_SECONDS),
            help=(
                "Maximum seconds to wait for post-load Qdrant indexing to reach green "
                f"(default: {DEFAULT_POST_LOAD_TIMEOUT_SECONDS} = 6h)."
            ),
        )
        parser.add_argument(
            "--update-queue-limit",
            type=int,
            default=DEFAULT_UPDATE_QUEUE_LIMIT,
            help=(
                "Pause loading in a wait loop when Qdrant update_queue.length exceeds this limit "
                f"(default: {DEFAULT_UPDATE_QUEUE_LIMIT})."
            ),
        )

    def _log(self, msg: str) -> None:
        self.stdout.write(msg)
        flush_fn = getattr(self.stdout, "flush", None)
        if callable(flush_fn):
            flush_fn()
        raw_out = getattr(self.stdout, "_out", None)
        raw_flush = getattr(raw_out, "flush", None)
        if callable(raw_flush):
            raw_flush()

    def handle(self, *args: Any, **options: Any) -> None:
        battery_dir = Path(options["battery_dir"])
        dry_run: bool = bool(options["dry_run"])
        verify_only: bool = bool(options["verify_only"])
        collection: str | None = options.get("collection")
        limit: int | None = options.get("limit")
        resume_after_pk: int | None = options.get("resume_after_pk")
        batch_size: int = int(options["batch_size"])
        progress_every: int = int(options["progress_every"])
        post_load_timeout: float = float(options["post_load_timeout"])
        update_queue_limit: int = int(options["update_queue_limit"])

        if dry_run and verify_only:
            raise CommandError("--dry-run and --verify-only cannot be used together.")
        if verify_only and resume_after_pk is not None:
            raise CommandError("--verify-only cannot be combined with --resume-after-pk.")
        if limit is not None and limit <= 0:
            raise CommandError("--limit must be a positive integer.")
        if resume_after_pk is not None and resume_after_pk < 0:
            raise CommandError("--resume-after-pk must be non-negative.")
        if batch_size <= 0:
            raise CommandError("--batch-size must be a positive integer.")
        if progress_every < 0:
            raise CommandError("--progress-every must be non-negative.")
        if post_load_timeout <= 0:
            raise CommandError("--post-load-timeout must be positive.")
        if update_queue_limit < 0:
            raise CommandError("--update-queue-limit must be non-negative.")

        def _load_model() -> SentenceTransformerEmbeddingModel:
            return SentenceTransformerEmbeddingModel(
                **SYSTEM_EMBEDDING_MODEL.sentence_transformer_kwargs()
            )

        try:
            verified, model = verify_and_prepare_battery(
                battery_dir=battery_dir,
                model_loader=_load_model,
                limit=limit,
                resume_after_pk=resume_after_pk,
                log=self._log,
            )
        except (BatteryValidationError, ValueError) as exc:
            raise CommandError(str(exc)) from exc

        if dry_run:
            fresh_expected = verified.db_total_count - verified.battery_rows
            self._log(
                "Dry-run complete: all preflight, hash-chain, DB consistency, and "
                f"{SPOT_CHECK_SAMPLE_SIZE}-item spot checks passed "
                f"(battery_rows={verified.battery_rows}, "
                f"db_total={verified.db_total_count}, fresh_expected={fresh_expected}, "
                f"items.npz_sha256={verified.items_npz_sha256})."
            )
            return

        client = semantic_index.get_qdrant_client(timeout=60)
        try:
            if verify_only:
                target_collection = collection or collection_name_for_model(model)
                self._log(
                    f"Verify-only: collection={target_collection} | "
                    f"items.npz sha256={verified.items_npz_sha256}"
                )
                verify_collection_post_load(
                    verified=verified,
                    model=model,
                    client=client,
                    collection_name=target_collection,
                    limit=limit,
                    post_load_timeout_seconds=post_load_timeout,
                    log=self._log,
                )
                return

            run_battery_load(
                verified=verified,
                model=model,
                client=client,
                collection_name=collection,
                batch_size=batch_size,
                limit=limit,
                resume_after_pk=resume_after_pk,
                progress_every=progress_every,
                update_queue_limit=update_queue_limit,
                post_load_timeout_seconds=post_load_timeout,
                log=self._log,
            )
        except (BatteryValidationError, ValueError) as exc:
            raise CommandError(str(exc)) from exc
