"""Management command to generate the R3 or weekend timing session offline HTML page."""

from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from evaluation.battery.timing_session_page import (
    DEFAULT_PAIR_ORDER,
    PAIR_ORDERS,
    build_timing_session_page,
)


class Command(BaseCommand):
    help = (
        "Generate a seeded R3 timing session plan and standalone offline HTML page, "
        "or build an offline HTML page from an existing day plan JSON (--plan)."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "input_file",
            nargs="?",
            type=str,
            default=None,
            help="Path to input items JSON file (can also be passed via --input).",
        )
        parser.add_argument(
            "--input",
            type=str,
            default=None,
            help="Path to input items JSON file.",
        )
        parser.add_argument(
            "--plan",
            type=str,
            default=None,
            help="Path to an existing day plan JSON file (e.g. plano-sabado.json).",
        )
        parser.add_argument(
            "--seed",
            type=int,
            default=42,
            help="RNG seed for condition assignment, pairing, and pair order (default: 42).",
        )
        parser.add_argument(
            "--pair-order",
            choices=PAIR_ORDERS,
            default=DEFAULT_PAIR_ORDER,
            help=(
                "per-session (default): one coin for the whole session, so every pair starts with "
                "the same condition. When every block has a pair (as with 23 and 17 items), no "
                "more than three items of one condition follow each other; an unpaired block can "
                "make a longer run. per-pair: one coin per pair for the order of its two blocks."
            ),
        )
        parser.add_argument(
            "--plan-output",
            type=str,
            default=None,
            help="Output path for the plan JSON file.",
        )
        parser.add_argument(
            "--output",
            type=str,
            default=None,
            help="Output path for the offline HTML page.",
        )
        parser.add_argument(
            "--rehearsal",
            action="store_true",
            default=False,
            help="Build a rehearsal page with ENSAIO banner and rehearsal=true in exports.",
        )

    def handle(self, *args, **options):
        pos_file = options.get("input_file")
        flag_file = options.get("input")
        plan_file = options.get("plan")
        if pos_file and flag_file and Path(pos_file) != Path(flag_file):
            raise CommandError("Positional input_file and --input refer to different paths.")
        raw_input = flag_file or pos_file
        if raw_input and plan_file:
            raise CommandError("Pass either input items (--input) or --plan, not both.")
        if not raw_input and not plan_file:
            raise CommandError(
                "Path to input items JSON (--input) or an existing plan JSON (--plan) is required."
            )

        plan_out = Path(options["plan_output"]) if options.get("plan_output") else None
        html_out = Path(options["output"]) if options.get("output") else None

        try:
            if plan_file:
                summary = build_timing_session_page(
                    plan_path=Path(plan_file),
                    plan_output_path=plan_out,
                    output_path=html_out,
                    rehearsal=bool(options.get("rehearsal")),
                )
            else:
                summary = build_timing_session_page(
                    input_path=Path(raw_input),
                    plan_output_path=plan_out,
                    output_path=html_out,
                    seed=int(options["seed"]),
                    rehearsal=bool(options.get("rehearsal")),
                    pair_order=options["pair_order"],
                )
        except ValueError as exc:
            raise CommandError(str(exc)) from exc

        label = f"weekend ({summary['weekend_day']})" if summary.get("weekend_day") else "R3"
        self.stdout.write(
            f"Built {label} timing session plan at {summary['plan_output_path']} and page at "
            f"{summary['output_path']} ({summary['items_count']} items, "
            f"{summary['blocks_count']} blocks, {summary['pairs_count']} pairs, "
            f"seed={summary['seed']}, pair_order={summary['pair_order']}, "
            f"rehearsal={summary['rehearsal']}, "
            f"plan_sha256={summary['plan_sha256']})."
        )
