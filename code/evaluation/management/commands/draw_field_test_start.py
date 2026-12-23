"""Management command to draw the condition of the first quotation of the January field test (C40).

The draw is made once, before the field test starts. Later quotations alternate from it, by
whole procurement. The draw file records the seed, the algorithm, the drawn condition and the
date in the organization's timezone. An existing file is never overwritten.
"""

import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from evaluation.battery.field_test_analysis import draw_first_condition
from evaluation.battery.timing_session_page import validate_repo_output_privacy
from pricing.formatting import ORGANIZATION_TIMEZONE


class Command(BaseCommand):
    help = "Draw the condition of the first field test quotation and write the draw file."

    def add_arguments(self, parser):
        parser.add_argument(
            "--seed",
            type=int,
            required=True,
            help="Non-negative integer seed, recorded in the draw file.",
        )
        parser.add_argument(
            "--output",
            type=str,
            required=True,
            help="Draw file to create. An existing file is refused, never overwritten.",
        )

    def handle(self, *args, **options):
        output = Path(options["output"])
        try:
            validate_repo_output_privacy(output, label="field test draw")
            drawn_on = timezone.now().astimezone(ORGANIZATION_TIMEZONE).date()
            draw = draw_first_condition(options["seed"], drawn_on=drawn_on)
        except ValueError as exc:
            raise CommandError(str(exc)) from exc

        if output.exists():
            raise CommandError(f"Refusing to overwrite an existing draw file: {output}")
        output.parent.mkdir(parents=True, exist_ok=True)
        try:
            with output.open("x", encoding="utf-8") as handle:
                handle.write(json.dumps(draw, ensure_ascii=False, indent=2) + "\n")
        except FileExistsError as exc:
            raise CommandError(f"Refusing to overwrite an existing draw file: {output}") from exc

        self.stdout.write(f"First quotation: {draw['first_condition']}. Draw written to {output}.")
