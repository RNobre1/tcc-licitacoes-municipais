"""Management command to draw the 20 items for the R3 price guess step (C33)."""

import os
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from evaluation.battery.price_guess_draw import (
    DEFAULT_REPORT_PATTERN,
    PRICE_GUESS_EXPECTED_EXCLUSION_COUNT,
    PRICE_GUESS_SAMPLE_SIZE,
    PRICE_GUESS_SEED,
    run_price_guess_draw,
)


class Command(BaseCommand):
    help = (
        "Draw stratified items for the R3 price guess step and write sheet, anchor, and manifest."
    )

    def add_arguments(self, parser):
        default_eval = os.environ.get("EVALUATION_DATA_DIR") or str(
            Path(settings.BASE_DIR).parent / "dados-dominio" / "avaliacao"
        )
        parser.add_argument(
            "--eval-dir",
            type=str,
            default=default_eval,
            help="Evaluation directory containing split, ground truth, reports, and sample pairs.",
        )
        parser.add_argument(
            "--split",
            type=str,
            default=None,
            help="Path to dataset_split.json (default: <eval-dir>/dataset_split.json).",
        )
        parser.add_argument(
            "--ground-truth",
            type=str,
            default=None,
            help=(
                "Path to ground_truth_resolved.json "
                "(default: <eval-dir>/ground_truth_resolved.json)."
            ),
        )
        parser.add_argument(
            "--sample-pairs",
            type=str,
            default=None,
            help=(
                "Path to pares-amostra.json "
                "(default: <eval-dir>/julgamento/pares-amostra.json)."
            ),
        )
        parser.add_argument(
            "--pattern",
            type=str,
            default=DEFAULT_REPORT_PATTERN,
            help=(
                "Glob pattern for quotation report JSONs inside --eval-dir "
                f"(default: {DEFAULT_REPORT_PATTERN})."
            ),
        )
        parser.add_argument(
            "--key",
            type=str,
            default=None,
            help="Optional path to chave-nao-abrir.json to cross-check sample exclusions.",
        )
        parser.add_argument(
            "--output-dir",
            type=str,
            default=None,
            help="Output directory for sheet, anchor, and manifest (default: <eval-dir>/palpites).",
        )
        parser.add_argument(
            "--seed",
            type=int,
            default=PRICE_GUESS_SEED,
            help=f"RNG seed for numpy.random.default_rng (default: {PRICE_GUESS_SEED}).",
        )
        parser.add_argument(
            "--sample-size",
            type=int,
            default=PRICE_GUESS_SAMPLE_SIZE,
            help=f"Total number of items to draw (default: {PRICE_GUESS_SAMPLE_SIZE}).",
        )
        parser.add_argument(
            "--expected-exclusions",
            type=int,
            default=PRICE_GUESS_EXPECTED_EXCLUSION_COUNT,
            help=(
                "Required number of distinct excluded sample items "
                f"(default: {PRICE_GUESS_EXPECTED_EXCLUSION_COUNT})."
            ),
        )

    def handle(self, *args, **options):
        try:
            summary = run_price_guess_draw(
                eval_dir=Path(options["eval_dir"]),
                split_path=Path(options["split"]) if options.get("split") else None,
                ground_truth_path=(
                    Path(options["ground_truth"]) if options.get("ground_truth") else None
                ),
                sample_pairs_path=(
                    Path(options["sample_pairs"]) if options.get("sample_pairs") else None
                ),
                report_pattern=str(options["pattern"]),
                key_path=Path(options["key"]) if options.get("key") else None,
                output_dir=Path(options["output_dir"]) if options.get("output_dir") else None,
                seed=int(options["seed"]),
                sample_size=int(options["sample_size"]),
                expected_exclusion_count=int(options["expected_exclusions"]),
            )
        except ValueError as exc:
            raise CommandError(str(exc)) from exc

        counts_str = ", ".join(
            f"{rep}={cnt}" for rep, cnt in sorted(summary["drawn_counts_by_stratum"].items())
        )
        self.stdout.write(
            f"Drew {sum(summary['drawn_counts_by_stratum'].values())} price-guess items "
            f"(universe={summary['universe_count']}, excluded={summary['excluded_count']}, "
            f"eligible={summary['eligible_count']}, seed={summary['seed']}; {counts_str}). "
            f"Session sheet sha256={summary['session_sheet_sha256']}. "
            f"Written to {summary['output_dir']}."
        )
