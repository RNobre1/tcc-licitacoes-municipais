"""Management command to describe the January field test log (C40)."""

from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Describe the January field test quotations: points, geometric means and ratio."

    def add_arguments(self, parser):
        parser.add_argument("--log", type=str, required=True)
        parser.add_argument("--start", type=str, default=None)
        parser.add_argument("--output", type=str, default=None)

    def handle(self, *args, **options):
        raise NotImplementedError
