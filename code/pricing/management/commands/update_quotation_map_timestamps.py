"""Sends the missing stamps and completes those waiting for confirmation. Prints counts only."""

from collections import Counter

from django.conf import settings
from django.core.management.base import BaseCommand

from pricing import quotation_map_stamp
from pricing.models import IssuedQuotationMap


class Command(BaseCommand):
    help = "Send the pending timestamps and check the ones waiting for confirmation."

    def handle(self, *args, **options):
        if not settings.QUOTATION_MAP_STAMPING_ENABLED:
            self.stdout.write("Stamp sending is off (QUOTATION_MAP_STAMPING_ENABLED).")
            return

        counts: Counter[str] = Counter()
        records = IssuedQuotationMap.objects.select_related("timestamp").defer(
            "canonical_text", "pdf_bytes"
        )
        for record in records.order_by("pk"):
            row = getattr(record, "timestamp", None)
            try:
                if row is None:
                    counts["sent" if quotation_map_stamp.submit_proof(record) else "no_answer"] += 1
                elif row.confirmed_at is None:
                    counts[
                        "confirmed" if quotation_map_stamp.upgrade_proof(row) else "waiting"
                    ] += 1
                else:
                    counts["already_confirmed"] += 1
            except Exception:  # one document failing must not stop the others; only the count shows
                counts["errors"] += 1

        self.stdout.write(
            f"sent: {counts['sent']}, no answer: {counts['no_answer']}, "
            f"confirmed: {counts['confirmed']}, waiting: {counts['waiting']}, "
            f"already confirmed: {counts['already_confirmed']}, errors: {counts['errors']}"
        )
