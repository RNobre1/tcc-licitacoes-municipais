"""Envia os carimbos que faltam e completa os que aguardam confirmação. Imprime só contagens."""

from collections import Counter

from django.conf import settings
from django.core.management.base import BaseCommand

from pricing import quotation_map_stamp
from pricing.models import IssuedQuotationMap


class Command(BaseCommand):
    help = "Envia os carimbos de tempo pendentes e consulta os que aguardam confirmação."

    def handle(self, *args, **options):
        if not settings.QUOTATION_MAP_STAMPING_ENABLED:
            self.stdout.write("Envio de carimbos desligado (QUOTATION_MAP_STAMPING_ENABLED).")
            return

        counts: Counter[str] = Counter()
        records = IssuedQuotationMap.objects.select_related("timestamp").defer(
            "canonical_text", "pdf_bytes"
        )
        for record in records.order_by("pk"):
            row = getattr(record, "timestamp", None)
            try:
                if row is None:
                    counts[
                        "enviados" if quotation_map_stamp.submit_proof(record) else "sem_resposta"
                    ] += 1
                elif row.confirmed_at is None:
                    counts[
                        "confirmados" if quotation_map_stamp.upgrade_proof(row) else "aguardando"
                    ] += 1
                else:
                    counts["ja_confirmados"] += 1
            except Exception:  # one document failing must not stop the others; only the count shows
                counts["erros"] += 1

        self.stdout.write(
            f"enviados: {counts['enviados']}, sem resposta: {counts['sem_resposta']}, "
            f"confirmados: {counts['confirmados']}, aguardando: {counts['aguardando']}, "
            f"já confirmados: {counts['ja_confirmados']}, erros: {counts['erros']}"
        )
