"""Store the awarded prices of each item's screening candidates before the screen is opened."""

import signal

from django.core.management.base import BaseCommand, CommandError

from ingestion.places import PLACES
from pricing import screening_warmup, views
from procurement.models import Procurement, RequestedItem
from semantic_index.system_model import SYSTEM_EMBEDDING_MODEL


class Command(BaseCommand):
    help = (
        "Store the awarded prices of the screening candidates of each item of the given "
        "procurements, before the screen is opened. Prints counts only."
    )

    def add_arguments(self, parser):
        parser.add_argument("procurement_ids", nargs="+", type=int, metavar="procurement_id")
        parser.add_argument(
            "--every-page",
            action="store_true",
            help=(
                "Also cover the next pages and the awarded-only filter. It looks up about a "
                "hundred candidates for each item instead of twenty, so run it beforehand."
            ),
        )
        parser.add_argument(
            "--place",
            action="append",
            default=[],
            metavar="KEY",
            help=(
                "Also warm the candidates the screen shows with this place on and the "
                "awarded-only or range filter (up to the scan cap). A key of "
                "ingestion.places.PLACES. Repeatable."
            ),
        )

    def handle(self, *args, **options):
        try:
            self._warm(
                options["procurement_ids"],
                every_page=options["every_page"],
                place_keys=options["place"],
            )
        except KeyboardInterrupt:
            # Ctrl+C stops the run with one line and no traceback; a rerun resumes it.
            self.stderr.write(
                "Interrupted. Run the same command again: it fetches only what is still missing."
            )
            raise SystemExit(128 + signal.SIGINT) from None

    def _warm(self, requested_ids, *, every_page, place_keys=()):
        place_keys = list(dict.fromkeys(place_keys))
        unknown_places = [key for key in place_keys if key not in PLACES]
        if unknown_places:
            # Checked before any search, as the procurement ids are.
            raise CommandError(f"place key not found: {', '.join(unknown_places)}")
        procurement_ids = list(dict.fromkeys(requested_ids))
        existing = set(
            Procurement.objects.filter(id__in=procurement_ids).values_list("id", flat=True)
        )
        missing = [
            str(procurement_id)
            for procurement_id in procurement_ids
            if procurement_id not in existing
        ]
        if missing:
            # Checked before any search, so a typo in the list does no partial work.
            raise CommandError(f"procurement id not found: {', '.join(missing)}")
        items = [
            item
            for procurement_id in procurement_ids
            for item in RequestedItem.objects.filter(procurement_id=procurement_id).order_by("id")
        ]
        places = [PLACES[key] for key in place_keys]
        report = screening_warmup.warm_items(items, every_page=every_page, places=places)
        for line in report.lines:
            suffix = "  search failed" if line.search_failed else ""
            place_part = f"  place {line.place}" if line.place else ""
            self.stdout.write(
                f"position {line.position}  item {line.item_id}{place_part}  "
                f"candidates {line.candidates}  "
                f"already priced {line.already_priced}  fetched now {line.fetched_now}  "
                f"no PNCP result {line.no_result}  failed {line.failed}{suffix}"
            )
        totals = report.totals()
        self.stdout.write(
            f"total: candidates {totals['candidates']}  already priced {totals['already_priced']}  "
            f"fetched now {totals['fetched_now']}  no PNCP result {totals['no_result']}  "
            f"failed {totals['failed']}  PNCP requests {report.pncp_requests}  "
            f"distinct public items {report.public_items}"
        )
        corpus = views.get_corpus_info(model=SYSTEM_EMBEDDING_MODEL)
        indexed = "unavailable" if corpus.qdrant_error else str(corpus.indexed_items_count)
        self.stdout.write(f"indexed items: {indexed}  database rows: {corpus.db_items_count}")
        problems = []
        if report.search_failures():
            problems.append(f"{report.search_failures()} item search(es) failed")
        if totals["failed"]:
            problems.append(
                f"{totals['failed']} candidate lookup(s) still failed after "
                f"{screening_warmup.WARM_MAX_ATTEMPTS} attempts"
            )
        if problems:
            raise CommandError(
                "; ".join(problems)
                + ". Run the same command again: it fetches only what is missing."
            )
