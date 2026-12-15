from django.core.management.base import BaseCommand, CommandError
from django.core.management.color import no_style
from django.db import connection, transaction

from ingestion.units import canonicalize_unit
from procurement import demo_data
from procurement.models import Procurement, RequestedItem


def reset_procurement_sequences() -> None:
    sql_list = connection.ops.sequence_reset_sql(no_style(), [Procurement, RequestedItem])
    if sql_list:
        with connection.cursor() as cursor:
            for sql in sql_list:
                cursor.execute(sql)


def load_demo_procurements(*, delete: bool = False) -> tuple[int, int]:
    """Load demo procurements and items into the DB, or delete demo rows."""
    with transaction.atomic():
        if delete:
            deleted_count, _ = Procurement.objects.filter(is_demo=True).delete()
            return (deleted_count, 0)

        demo_procs = demo_data.list_procurements()
        demo_proc_ids = [proc.id for proc in demo_procs]
        demo_item_ids = [item.id for proc in demo_procs for item in proc.items]

        conflicting_proc_ids = list(
            Procurement.objects.filter(id__in=demo_proc_ids, is_demo=False)
            .order_by("id")
            .values_list("id", flat=True)
        )
        conflicting_item_ids = list(
            RequestedItem.objects.filter(id__in=demo_item_ids, procurement__is_demo=False)
            .order_by("id")
            .values_list("id", flat=True)
        )
        if conflicting_proc_ids or conflicting_item_ids:
            raise CommandError(
                "Abortado: existem registros reais (is_demo=False) ocupando IDs de demonstração "
                f"(processos={conflicting_proc_ids}, itens={conflicting_item_ids})."
            )

        proc_count = 0
        item_count = 0
        for demo_proc in demo_procs:
            proc, _ = Procurement.objects.update_or_create(
                id=demo_proc.id,
                defaults={
                    "title": demo_proc.title,
                    "is_demo": True,
                },
            )
            proc_count += 1
            for demo_item in demo_proc.items:
                unit_key = canonicalize_unit(demo_item.unit).canonical_key
                if unit_key is None:
                    raise ValueError(f"Demo item unit {demo_item.unit!r} did not canonicalize")
                RequestedItem.objects.update_or_create(
                    id=demo_item.id,
                    defaults={
                        "procurement": proc,
                        "short_description": "",
                        "description": demo_item.description,
                        "quantity": demo_item.quantity,
                        "unit": unit_key,
                        "requesting_department": demo_item.requesting_department,
                    },
                )
                item_count += 1

        reset_procurement_sequences()
        return (proc_count, item_count)


class Command(BaseCommand):
    help = "Load demo procurements and items into the database (or delete them with --delete)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--delete",
            action="store_true",
            help="Remove all procurements marked as is_demo=True and their items.",
        )

    def handle(self, *args, **options):
        delete = bool(options["delete"])
        count_a, count_b = load_demo_procurements(delete=delete)
        if delete:
            self.stdout.write(f"Removed {count_a} demo record(s).")
        else:
            self.stdout.write(f"Loaded {count_a} demo procurement(s) and {count_b} item(s).")
