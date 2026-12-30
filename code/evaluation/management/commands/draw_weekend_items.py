"""Management command to draw weekend items and write Saturday/Sunday plans (C52)."""

from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from evaluation.battery.weekend_timing_draw import WEEKEND_TARGET_SIZE, run_weekend_draw


class Command(BaseCommand):
    help = (
        "Draw up to 20 queue-ordered items, split into balanced groups A and B, and write "
        "Saturday and Sunday timing plans without overwriting existing files."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "input_file",
            nargs="?",
            type=str,
            default=None,
            help="Path to queue-ordered input JSON file (can also be passed via --input).",
        )
        parser.add_argument(
            "--input",
            type=str,
            default=None,
            help="Path to queue-ordered input JSON file.",
        )
        parser.add_argument(
            "--seed",
            type=int,
            required=True,
            help="Non-negative integer RNG seed (required and recorded in the plans).",
        )
        parser.add_argument(
            "--output-dir",
            type=str,
            required=True,
            help="Directory where plano-sabado.json, plano-domingo.json, and summary are written.",
        )
        parser.add_argument(
            "--sample-size",
            type=int,
            default=WEEKEND_TARGET_SIZE,
            help=f"Target number of items to draw (default: {WEEKEND_TARGET_SIZE}).",
        )
        parser.add_argument(
            "--require-full",
            action="store_true",
            default=False,
            help="Refuse if the queue has fewer items than --sample-size.",
        )
        parser.add_argument(
            "--rehearsal",
            action="store_true",
            default=False,
            help="Mark generated plans with rehearsal=true.",
        )

    def handle(self, *args, **options):
        pos_file = options.get("input_file")
        flag_file = options.get("input")
        if pos_file and flag_file and Path(pos_file) != Path(flag_file):
            raise CommandError("Positional input_file and --input refer to different paths.")
        raw_input = flag_file or pos_file
        if not raw_input:
            raise CommandError(
                "Path to input JSON is required (via positional argument or --input)."
            )

        try:
            summary = run_weekend_draw(
                input_path=Path(raw_input),
                output_dir=Path(options["output_dir"]),
                seed=int(options["seed"]),
                sample_size=int(options["sample_size"]),
                require_full=bool(options.get("require_full")),
                rehearsal=bool(options.get("rehearsal")),
            )
        except ValueError as exc:
            raise CommandError(str(exc)) from exc

        self.stdout.write(
            f"Drew {summary['drawn_count']} weekend items (target={summary['target_size']}, "
            f"A={summary['group_a_count']}, B={summary['group_b_count']}, seed={summary['seed']}, "
            f"input_sha256={summary['input_sha256']}). Written to {summary['output_dir']}."
        )
