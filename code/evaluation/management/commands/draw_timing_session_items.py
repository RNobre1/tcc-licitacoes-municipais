"""Management command to draw the 40 stratified items for the R3 timing session (C42 / C34)."""

import os
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from evaluation.battery.draw_common import DEFAULT_REPORT_PATTERN
from evaluation.battery.timing_session_draw import (
    TIMING_SESSION_DRAW_SEED,
    TIMING_SESSION_EXPECTED_ELIGIBLE_COUNT,
    TIMING_SESSION_EXPECTED_JUDGED_COUNT,
    TIMING_SESSION_EXPECTED_PRICE_GUESS_COUNT,
    TIMING_SESSION_SAMPLE_SIZE,
    run_timing_session_draw,
)


class Command(BaseCommand):
    help = (
        "Draw stratified measurement items for the R3 timing session and write "
        "itens.json, cadastro.json, and manifesto.json."
    )

    def add_arguments(self, parser):
        default_eval = os.environ.get("EVALUATION_DATA_DIR") or str(
            Path(settings.BASE_DIR).parent / "dados-dominio" / "avaliacao"
        )
        parser.add_argument(
            "--eval-dir",
            type=str,
            default=default_eval,
            help=(
                "Evaluation directory containing split, reports, judged pairs, "
                "and price guess anchor."
            ),
        )
        parser.add_argument(
            "--split",
            type=str,
            default=None,
            help="Path to dataset_split.json (default: <eval-dir>/dataset_split.json).",
        )
        parser.add_argument(
            "--sample-pairs",
            type=str,
            default=None,
            help=(
                "Path to pares-amostra.json (default: <eval-dir>/julgamento/pares-amostra.json)."
            ),
        )
        parser.add_argument(
            "--price-guess-anchor",
            type=str,
            default=None,
            help=(
                "Path to ancora-pontuacao.json "
                "(default: <eval-dir>/palpites/ancora-pontuacao.json)."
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
            "--output-dir",
            type=str,
            default=None,
            help="Output directory for itens.json, cadastro.json, and manifesto.json "
            "(default: <eval-dir>/sessao-tempo).",
        )
        parser.add_argument(
            "--seed",
            type=int,
            default=TIMING_SESSION_DRAW_SEED,
            help=f"RNG seed for numpy.random.default_rng (default: {TIMING_SESSION_DRAW_SEED}).",
        )
        parser.add_argument(
            "--sample-size",
            type=int,
            default=TIMING_SESSION_SAMPLE_SIZE,
            help=f"Total number of items to draw (default: {TIMING_SESSION_SAMPLE_SIZE}).",
        )
        parser.add_argument(
            "--expected-judged-exclusions",
            type=int,
            default=TIMING_SESSION_EXPECTED_JUDGED_COUNT,
            help=(
                "Required number of judged exclusions in measurement_items "
                f"(default: {TIMING_SESSION_EXPECTED_JUDGED_COUNT})."
            ),
        )
        parser.add_argument(
            "--expected-price-guess-exclusions",
            type=int,
            default=TIMING_SESSION_EXPECTED_PRICE_GUESS_COUNT,
            help=(
                "Required number of price guess exclusions in measurement_items "
                f"(default: {TIMING_SESSION_EXPECTED_PRICE_GUESS_COUNT})."
            ),
        )
        parser.add_argument(
            "--expected-eligible",
            type=int,
            default=TIMING_SESSION_EXPECTED_ELIGIBLE_COUNT,
            help=(
                "Required number of eligible measurement items after exclusions "
                f"(default: {TIMING_SESSION_EXPECTED_ELIGIBLE_COUNT})."
            ),
        )
        parser.add_argument(
            "--force",
            action="store_true",
            help=(
                "Overwrite existing itens.json, cadastro.json, and manifesto.json in --output-dir."
            ),
        )

    def handle(self, *args, **options):
        try:
            summary = run_timing_session_draw(
                eval_dir=Path(options["eval_dir"]),
                split_path=Path(options["split"]) if options.get("split") else None,
                sample_pairs_path=(
                    Path(options["sample_pairs"]) if options.get("sample_pairs") else None
                ),
                price_guess_anchor_path=(
                    Path(options["price_guess_anchor"])
                    if options.get("price_guess_anchor")
                    else None
                ),
                report_pattern=str(options["pattern"]),
                output_dir=Path(options["output_dir"]) if options.get("output_dir") else None,
                seed=int(options["seed"]),
                sample_size=int(options["sample_size"]),
                expected_judged_count=int(options["expected_judged_exclusions"]),
                expected_price_guess_count=int(options["expected_price_guess_exclusions"]),
                expected_eligible_count=int(options["expected_eligible"]),
                force=bool(options["force"]),
            )
        except ValueError as exc:
            raise CommandError(str(exc)) from exc

        counts_str = ", ".join(
            f"{label}={cnt}" for label, cnt in sorted(summary["drawn_counts_by_label"].items())
        )
        total_drawn = sum(summary["drawn_counts_by_label"].values())
        self.stdout.write(
            f"Drew {total_drawn} timing-session items "
            f"(universe={summary['universe_count']}, "
            f"excluded_judged={summary['excluded_judged_count']}, "
            f"excluded_price_guess={summary['excluded_price_guess_count']}, "
            f"excluded={summary['excluded_count']}, "
            f"eligible={summary['eligible_count']}, "
            f"seed={summary['seed']}; {counts_str}). "
            f"Items sha256={summary['items_sha256']}. "
            f"Written to {summary['output_dir']}."
        )
