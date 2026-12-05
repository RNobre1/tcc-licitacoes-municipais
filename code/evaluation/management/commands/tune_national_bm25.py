"""Management command to run tuning-only BM25 parameter grid search on the national battery."""

import hashlib
import json
import os
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from evaluation.battery.export import (
    DEFAULT_DESCRIPTIONS_PATH,
    DEFAULT_ITEMS_INDEX_PATH,
    DEFAULT_QUERIES_PATH,
    write_queries_jsonl_gz,
)
from evaluation.battery.national import (
    BM25_GRID_B,
    BM25_GRID_EPSILON,
    BM25_GRID_K1,
    run_bm25_grid_tuning,
)
from evaluation.benchmark import check_thresholds_note_guard
from evaluation.real_data import load_real_benchmark_items


class Command(BaseCommand):
    help = "Run BM25 R1 grid search over (k1, b) on the tuning split only."

    def add_arguments(self, parser):
        default_eval = os.environ.get("EVALUATION_DATA_DIR") or str(
            Path(settings.BASE_DIR).parent / "dados-dominio" / "avaliacao"
        )
        parser.add_argument(
            "--split",
            type=str,
            default="tuning",
            help="Dataset split (tuning only; measurement is refused).",
        )
        parser.add_argument(
            "--eval-dir",
            type=str,
            default=default_eval,
            help="Evaluation directory containing split, ground truth, and report JSON files.",
        )
        parser.add_argument(
            "--pattern",
            type=str,
            default=None,
            help="Explicit filename glob pattern for parsed quotation report JSON files.",
        )
        parser.add_argument(
            "--output",
            type=str,
            default=None,
            help=(
                "Path to output JSON file (default: <eval_dir>/national_bm25_tuning_results.json)."
            ),
        )
        parser.add_argument(
            "--allow-real-data",
            "--go-real",
            dest="allow_real_data",
            action="store_true",
            help="Explicitly permit real benchmark execution.",
        )
        parser.add_argument(
            "-n",
            "--top-n",
            dest="top_n",
            type=int,
            default=20,
            help="Screening page depth (default: 20).",
        )
        parser.add_argument(
            "--descriptions",
            type=str,
            default=str(DEFAULT_DESCRIPTIONS_PATH),
            help=f"Path to descriptions.jsonl.gz (default: {DEFAULT_DESCRIPTIONS_PATH}).",
        )
        parser.add_argument(
            "--items-index",
            type=str,
            default=str(DEFAULT_ITEMS_INDEX_PATH),
            help=f"Path to items.npz (default: {DEFAULT_ITEMS_INDEX_PATH}).",
        )
        parser.add_argument(
            "--queries-output",
            type=str,
            default=str(DEFAULT_QUERIES_PATH),
            help=f"Path to write eligible queries gzip JSONL (default: {DEFAULT_QUERIES_PATH}).",
        )
        parser.add_argument(
            "--empty-passage-output",
            type=str,
            default=None,
            help=(
                "Optional path to write one-row empty_passage.jsonl.gz "
                "(defaults to empty_passage.jsonl.gz next to --queries-output)."
            ),
        )
        parser.add_argument(
            "--bm25-epsilon",
            type=float,
            default=BM25_GRID_EPSILON,
            help=f"BM25 epsilon floor parameter (default: {BM25_GRID_EPSILON}).",
        )
        parser.add_argument(
            "--seed",
            type=int,
            default=42,
            help="Seed recorded in provenance (default: 42).",
        )

    def handle(self, *args, **options):
        split_name = str(options["split"])
        if split_name != "tuning":
            raise CommandError(
                f"tune_national_bm25 refuses --split {split_name}; BM25 grid tuning is tuning-only."
            )

        eval_dir = Path(options["eval_dir"])
        output_path = options.get("output")
        report_pattern = options.get("pattern")
        allow_real_data = bool(options.get("allow_real_data", False))
        top_n = int(options.get("top_n", 20))
        queries_output = Path(options["queries_output"])
        empty_passage_output = options.get("empty_passage_output")
        bm25_epsilon = float(options.get("bm25_epsilon", BM25_GRID_EPSILON))
        seed = int(options.get("seed", 42))

        try:
            dataset = load_real_benchmark_items(
                split_name="tuning",
                eval_dir=eval_dir,
                thresholds_note=None,
                finalist=None,
                tuning_output=None,
                report_pattern=report_pattern,
                allow_real_data=allow_real_data,
                base_dir=Path(settings.BASE_DIR),
                default_tuning_filename="national_benchmark_tuning_results.json",
                thresholds_guard_fn=check_thresholds_note_guard,
                collect_all_queries=True,
            )
            write_queries_jsonl_gz(
                dataset.all_query_items,
                queries_output,
                empty_passage_output=empty_passage_output,
                overwrite=True,
            )
            results = run_bm25_grid_tuning(
                eval_items=dataset.benchmark_items,
                all_query_items=dataset.all_query_items,
                descriptions_path=Path(options["descriptions"]),
                items_index_path=Path(options["items_index"]),
                queries_manifest_path=Path(f"{queries_output}.manifest.json"),
                queries_path=queries_output,
                split_hash=dataset.split_hash,
                synthetic=False,
                top_n=top_n,
                bm25_k1_values=BM25_GRID_K1,
                bm25_b_values=BM25_GRID_B,
                bm25_epsilon=bm25_epsilon,
                seed=seed,
            )
        except ValueError as exc:
            raise CommandError(str(exc)) from exc

        out_file = (
            Path(output_path) if output_path else eval_dir / "national_bm25_tuning_results.json"
        )
        out_file.parent.mkdir(parents=True, exist_ok=True)
        tmp_out = Path(f"{out_file}.tmp")
        tmp_out.write_text(json.dumps(results, indent=2), encoding="utf-8")
        os.replace(tmp_out, out_file)

        output_sha256 = hashlib.sha256(out_file.read_bytes()).hexdigest()
        sel = results["selected"]
        self.stdout.write(
            f"BM25 grid tuning completed ({len(results['combinations'])} combinations, "
            f"{results['items_count']} items). Selected k1={sel['k1']}, b={sel['b']} "
            f"(Recall@10={sel['metrics']['recall_at_10']:.4f}, "
            f"MRR@20={sel['metrics']['mrr_at_20']:.4f}, rule={sel['rule']}). "
            f"Output written to {out_file.name} (SHA-256: {output_sha256})."
        )
