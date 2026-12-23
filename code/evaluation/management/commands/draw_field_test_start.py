"""Management command to draw the condition of the first quotation of the January field test."""

from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Draw the condition of the first field test quotation and write the draw file."

    def add_arguments(self, parser):
        parser.add_argument("--seed", type=int, required=True)
        parser.add_argument("--output", type=str, required=True)

    def handle(self, *args, **options):
        raise NotImplementedError
