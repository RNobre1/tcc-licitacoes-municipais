"""Django management command for descriptive keyword search effort comparison."""

from __future__ import annotations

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
from evaluation.battery.keyword_effort import (
    DEFAULT_EFFORT_BM25_B,
    DEFAULT_EFFORT_BM25_EPSILON,
    DEFAULT_EFFORT_BM25_K1,
    run_keyword_search_effort,
)
from evaluation.battery.national import parse_named_dir_specs
from evaluation.real_data import load_real_benchmark_items


class Command(BaseCommand):
    help = (
        "Measure descriptive keyword search effort (exact name/full word search vs full-list BM25 "
        "and dense embedding models) over C(q). Descriptive only (no acceptance test); the "
        "measurement split requires no thresholds note and no finalist because the judgment key is "
        "already open."
    )

    def add_arguments(self, parser):
        default_eval = os.environ.get("EVALUATION_DATA_DIR") or str(
            Path(settings.BASE_DIR).parent / "dados-dominio" / "avaliacao"
        )
        parser.add_argument(
            "--split",
            type=str,
            choices=["tuning", "measurement"],
            default="tuning",
            help=(
                "Dataset split to evaluate (verified with the split hash guard; measurement needs "
                "no thresholds note and no finalist)."
            ),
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
            "--queries",
            dest="queries_output",
            type=str,
            default=str(DEFAULT_QUERIES_PATH),
            help=f"Path to eligible queries gzip JSONL (default: {DEFAULT_QUERIES_PATH}).",
        )
        parser.add_argument(
            "--empty-passage-output",
            type=str,
            default=None,
            help=(
                "Optional path to one-row empty_passage.jsonl.gz "
                "(defaults to empty_passage.jsonl.gz next to --queries-output)."
            ),
        )
        parser.add_argument(
            "--model-dir",
            action="append",
            default=[],
            help="Repeatable name=/path/to/corpus_vectors_dir pair.",
        )
        parser.add_argument(
            "--query-dir",
            action="append",
            default=[],
            help="Repeatable name=/path/to/query_vectors_dir pair.",
        )
        parser.add_argument(
            "--empty-dir",
            action="append",
            default=[],
            help="Repeatable name=/path/to/empty_passage_vectors_dir pair.",
        )
        parser.add_argument(
            "--reference-output",
            type=str,
            default=None,
            help=(
                "Optional path to stored run_national_benchmark JSON output used as an "
                "equivalence counterproof on per_item recall_at_10."
            ),
        )
        parser.add_argument(
            "--allow-real-data",
            "--go-real",
            dest="allow_real_data",
            action="store_true",
            help="Explicitly permit execution on real evaluation data.",
        )
        parser.add_argument(
            "--output",
            type=str,
            default=None,
            help="Path to output JSON file.",
        )
        parser.add_argument("--bm25-k1", type=float, default=DEFAULT_EFFORT_BM25_K1)
        parser.add_argument("--bm25-b", type=float, default=DEFAULT_EFFORT_BM25_B)
        parser.add_argument("--bm25-epsilon", type=float, default=DEFAULT_EFFORT_BM25_EPSILON)

    def handle(self, *args, **options):
        split_name = str(options["split"])
        eval_dir = Path(options["eval_dir"])
        report_pattern = options.get("pattern")
        allow_real_data = bool(options.get("allow_real_data", False))
        output_path = options.get("output")
        queries_output = Path(options["queries_output"])
        empty_passage_output = options.get("empty_passage_output")
        descriptions_path = Path(options["descriptions"])
        items_index_path = Path(options["items_index"])
        reference_output = options.get("reference_output")

        try:
            dataset = load_real_benchmark_items(
                split_name=split_name,
                eval_dir=eval_dir,
                thresholds_note=None,
                finalist=None,
                tuning_output=None,
                report_pattern=report_pattern,
                allow_real_data=allow_real_data,
                base_dir=Path(settings.BASE_DIR),
                default_tuning_filename="national_benchmark_tuning_results.json",
                collect_all_queries=True,
                require_thresholds_and_finalist=False,
            )

            queries_manifest_path = Path(f"{queries_output}.manifest.json")
            if not queries_output.is_file() or not queries_manifest_path.is_file():
                queries_manifest = write_queries_jsonl_gz(
                    dataset.all_query_items,
                    queries_output,
                    empty_passage_output=empty_passage_output,
                    overwrite=True,
                )
                resolved_empty_passage = queries_manifest["empty_passage_path"]
            else:
                resolved_empty_passage = (
                    Path(empty_passage_output)
                    if empty_passage_output is not None
                    else queries_output.parent / "empty_passage.jsonl.gz"
                )

            model_dirs = parse_named_dir_specs(options["model_dir"], flag_name="--model-dir")
            query_dirs = parse_named_dir_specs(options["query_dir"], flag_name="--query-dir")
            empty_dirs = (
                parse_named_dir_specs(options["empty_dir"], flag_name="--empty-dir")
                if options["empty_dir"]
                else None
            )

            results = run_keyword_search_effort(
                eval_items=dataset.benchmark_items,
                all_query_items=dataset.all_query_items,
                descriptions_path=descriptions_path,
                items_index_path=items_index_path,
                model_dirs=model_dirs,
                query_dirs=query_dirs,
                empty_dirs=empty_dirs,
                queries_manifest_path=queries_manifest_path,
                queries_path=queries_output,
                empty_passage_path=resolved_empty_passage,
                split_name=split_name,
                split_hash=dataset.split_hash,
                synthetic=not allow_real_data,
                bm25_k1=float(options["bm25_k1"]),
                bm25_b=float(options["bm25_b"]),
                bm25_epsilon=float(options["bm25_epsilon"]),
                reference_output_path=reference_output,
            )
        except ValueError as exc:
            raise CommandError(str(exc)) from exc

        out_file = (
            Path(output_path)
            if output_path
            else eval_dir / f"keyword_search_effort_{split_name}_results.json"
        )
        out_file.parent.mkdir(parents=True, exist_ok=True)
        tmp_out = Path(f"{out_file}.tmp")
        tmp_out.write_text(json.dumps(results, indent=2), encoding="utf-8")
        os.replace(tmp_out, out_file)

        output_sha256 = hashlib.sha256(out_file.read_bytes()).hexdigest()
        eq_empty = results["empty_query_items"]
        self.stdout.write(
            f"Keyword search effort ({split_name}) completed for {results['items_count']} items "
            f"(empty queries: name={eq_empty['name']}, full={eq_empty['full']}; "
            f"split SHA-256: {dataset.split_hash}). Results written to {out_file.name} "
            f"(output SHA-256: {output_sha256})."
        )
