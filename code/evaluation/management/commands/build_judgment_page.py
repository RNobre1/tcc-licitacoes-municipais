"""Command to build a single-file offline judging HTML page from pares*.json (Part A4)."""

from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from evaluation.battery.judgment_page import build_judgment_page


class Command(BaseCommand):
    help = "Build a standalone offline HTML judging page next to pares*.json."

    def add_arguments(self, parser):
        parser.add_argument(
            "pairs_file",
            nargs="?",
            type=str,
            default=None,
            help="Path to pares*.json input file (can also be passed via --input).",
        )
        parser.add_argument(
            "--input",
            type=str,
            default=None,
            help="Path to pares*.json input file.",
        )
        parser.add_argument(
            "--guide",
            type=str,
            default=None,
            help="Optional plain-text judging guide file rendered at the top of the page.",
        )
        parser.add_argument(
            "--output",
            type=str,
            default=None,
            help="Optional output HTML file path (defaults next to input pares*.json).",
        )

    def handle(self, *args, **options):
        pos_file = options.get("pairs_file")
        flag_file = options.get("input")
        if pos_file and flag_file and Path(pos_file) != Path(flag_file):
            raise CommandError("Positional pairs_file and --input refer to different paths.")
        raw_input = flag_file or pos_file
        if not raw_input:
            raise CommandError(
                "Path to pares*.json is required (via positional argument or --input)."
            )

        try:
            summary = build_judgment_page(
                pairs_path=Path(raw_input),
                guide_path=Path(options["guide"]) if options.get("guide") else None,
                output_path=Path(options["output"]) if options.get("output") else None,
            )
        except ValueError as exc:
            raise CommandError(str(exc)) from exc

        self.stdout.write(
            f"Built offline judging page at {summary['output_path']} "
            f"({summary['items_count']} items, {summary['pairs_count']} pairs, "
            f"rehearsal={summary['rehearsal']}, has_guide={summary['has_guide']})."
        )
