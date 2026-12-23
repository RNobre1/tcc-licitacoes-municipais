"""Store the awarded prices of each item's screening candidates before the screen is opened."""

from django.core.management.base import BaseCommand

from pricing import screening_warmup
from procurement.models import RequestedItem


class Command(BaseCommand):
    help = (
        "Store the awarded prices of the screening candidates of each item of the given "
        "procurements, before the screen is opened. Prints counts only."
    )

    def add_arguments(self, parser):
        parser.add_argument("procurement_ids", nargs="+", type=int, metavar="procurement_id")

    def handle(self, *args, **options):
        items = [
            item
            for procurement_id in options["procurement_ids"]
            for item in RequestedItem.objects.filter(procurement_id=procurement_id).order_by("id")
        ]
        screening_warmup.warm_items(items)
