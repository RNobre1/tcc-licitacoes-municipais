"""Management command to run national-scale R1 and R2 evaluation without changing metrics."""

import hashlib
import json
import os
from decimal import Decimal
from pathlib import Path
from typing import Any

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from evaluation.battery.export import (
    DEFAULT_DESCRIPTIONS_PATH,
    DEFAULT_ITEMS_INDEX_PATH,
    DEFAULT_QUERIES_PATH,
    write_queries_jsonl_gz,
)
from evaluation.battery.national import (
    DEFAULT_LENGTH_MODEL,
    DEFAULT_LENGTH_REVISION,
    DEFAULT_LENGTH_THRESHOLD,
    load_length_tokenizer,
    parse_named_dir_specs,
    run_national_r1,
)
from evaluation.benchmark import check_thresholds_note_guard
from evaluation.real_data import load_real_benchmark_items, resolve_bm25_params


class DecimalEncoder(json.JSONEncoder):
    def default(self, obj: Any) -> Any:
        if isinstance(obj, Decimal):
            return str(obj)
        return super().default(obj)


class Command(BaseCommand):
    help = "Run national-scale R1 and R2 evaluation using BM25Okapi replica and ExactVectorScorer."

    def add_arguments(self, parser):
        default_eval = os.environ.get("EVALUATION_DATA_DIR") or str(
            Path(settings.BASE_DIR).parent / "dados-dominio" / "avaliacao"
        )
        parser.add_argument(
            "--split",
            type=str,
            choices=["tuning", "measurement"],
            default="tuning",
            help="Dataset split to evaluate.",
        )
        parser.add_argument(
            "--thresholds-note",
            type=str,
            default=None,
            help="Path to decision note in TCC/decisões/ defining thresholds.",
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
            "--finalist",
            type=str,
            default=None,
            help="Optional confirmation of pinned finalist method from tuning output.",
        )
        parser.add_argument(
            "--tuning-output",
            type=str,
            default=None,
            help=(
                "Path to national_benchmark_tuning_results.json used to verify pinned finalist "
                "and derive BM25 parameters during measurement."
            ),
        )
        parser.add_argument(
            "--bm25-grid-output",
            type=str,
            default=None,
            help=(
                "Path to tune_national_bm25 output JSON used to derive BM25 parameters on "
                "tuning runs (required with --allow-real-data)."
            ),
        )
        parser.add_argument(
            "--output",
            type=str,
            default=None,
            help="Path to output JSON file.",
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
            "--dry-run",
            action="store_true",
            help=(
                "Verify split, guards, load real items, write queries.jsonl.gz and "
                "empty_passage.jsonl.gz, and stop before scoring."
            ),
        )
        parser.add_argument(
            "--length-model",
            type=str,
            default=DEFAULT_LENGTH_MODEL,
            help=(
                "HuggingFace model identifier used for Serafim length strata "
                f"(default: {DEFAULT_LENGTH_MODEL})."
            ),
        )
        parser.add_argument(
            "--length-revision",
            type=str,
            default=DEFAULT_LENGTH_REVISION,
            help=(f"Revision pin for length tokenizer (default: {DEFAULT_LENGTH_REVISION})."),
        )
        parser.add_argument(
            "--length-threshold",
            type=int,
            default=DEFAULT_LENGTH_THRESHOLD,
            help=(
                "Token count threshold above which a relevant description is classified as long "
                f"(default: {DEFAULT_LENGTH_THRESHOLD})."
            ),
        )
        parser.add_argument("--bm25-k1", type=float, default=None)
        parser.add_argument("--bm25-b", type=float, default=None)
        parser.add_argument(
            "--noise-draws",
            type=int,
            default=200,
            help="Number of log-normal noise draws per item for R2 evaluation (default: 200).",
        )
        parser.add_argument("--bm25-epsilon", type=float, default=None)
        parser.add_argument(
            "--skip-r2",
            action="store_true",
            help=(
                "Skip R2 evaluation (no noise draws, price-only baseline, G(sigma), "
                "or R2 acceptance)."
            ),
        )

    def handle(self, *args, **options):
        split_name = options["split"]
        eval_dir = Path(options["eval_dir"])
        thresholds_note = options["thresholds_note"]
        output_path = options.get("output")
        finalist = options.get("finalist")
        tuning_output = options.get("tuning_output")
        report_pattern = options.get("pattern")
        allow_real_data = options.get("allow_real_data", False)
        top_n = options.get("top_n", 20)
        dry_run = bool(options.get("dry_run", False))
        queries_output = Path(options["queries_output"])
        empty_passage_output = options.get("empty_passage_output")
        descriptions_path = Path(options["descriptions"])
        items_index_path = Path(options["items_index"])

        if split_name == "measurement":
            if not thresholds_note:
                raise CommandError(
                    "Thresholds note must be provided via --thresholds-note for measurement split"
                )
            try:
                check_thresholds_note_guard(Path(thresholds_note))
            except ValueError as exc:
                raise CommandError(str(exc)) from exc
            self.stdout.write(f"Guard passed: verified thresholds note at {thresholds_note}")

        try:
            dataset = load_real_benchmark_items(
                split_name=split_name,
                eval_dir=eval_dir,
                thresholds_note=thresholds_note,
                finalist=finalist,
                tuning_output=tuning_output,
                report_pattern=report_pattern,
                allow_real_data=allow_real_data,
                base_dir=Path(settings.BASE_DIR),
                default_tuning_filename="national_benchmark_tuning_results.json",
                thresholds_guard_fn=check_thresholds_note_guard,
                collect_all_queries=True,
            )
            bm25_params = resolve_bm25_params(
                split_name=split_name,
                split_hash=dataset.split_hash,
                expected_synthetic=not allow_real_data,
                bm25_grid_output=options.get("bm25_grid_output"),
                tuning_data=getattr(dataset, "tuning_output_data", None),
                tuning_path=getattr(dataset, "tuning_output_path", None),
                cli_k1=options.get("bm25_k1"),
                cli_b=options.get("bm25_b"),
                cli_epsilon=options.get("bm25_epsilon"),
                descriptions_path=descriptions_path,
                items_index_path=items_index_path,
                top_n=top_n,
                items_count=len(dataset.benchmark_items),
                require_manifests=not dry_run,
            )
            queries_manifest = write_queries_jsonl_gz(
                dataset.all_query_items,
                queries_output,
                empty_passage_output=empty_passage_output,
                overwrite=True,
            )
        except ValueError as exc:
            raise CommandError(str(exc)) from exc

        if dry_run:
            unchecked_suffix = ""
            if bm25_params.unchecked_manifest_checks:
                unchecked_list = ", ".join(bm25_params.unchecked_manifest_checks)
                unchecked_suffix = f" Unchecked in dry-run (manifest absent): {unchecked_list}."
            self.stdout.write(
                f"Dry-run complete ({split_name}): loaded {len(dataset.benchmark_items)} active "
                f"items; wrote {queries_manifest['rows']} eligible queries to {queries_output} "
                f"and empty passage to {queries_manifest['empty_passage_path']} "
                f"(split SHA-256: {dataset.split_hash}, "
                f"queries SHA-256: {queries_manifest['file_sha256']}, "
                f"empty passage SHA-256: {queries_manifest['empty_passage_file_sha256']})."
                f"{unchecked_suffix}"
            )
            return

        try:
            model_dirs = parse_named_dir_specs(options["model_dir"], flag_name="--model-dir")
            query_dirs = parse_named_dir_specs(options["query_dir"], flag_name="--query-dir")
            empty_dirs = (
                parse_named_dir_specs(options["empty_dir"], flag_name="--empty-dir")
                if options["empty_dir"]
                else None
            )
            if not model_dirs:
                raise ValueError(
                    "At least one --model-dir name=path must be provided unless --dry-run is set"
                )
            if not query_dirs:
                raise ValueError(
                    f"Missing --query-dir for model(s): {', '.join(sorted(model_dirs))}"
                )

            length_model = options["length_model"]
            length_revision = options["length_revision"]
            noise_draws = options["noise_draws"]
            if noise_draws <= 0:
                raise ValueError(f"--noise-draws must be positive, got {noise_draws}")
            length_threshold = options["length_threshold"]
            if length_threshold < 0:
                raise ValueError(f"--length-threshold must be non-negative, got {length_threshold}")
            try:
                length_tokenizer = load_length_tokenizer(
                    model=length_model, revision=length_revision
                )
            except OSError as exc:
                raise CommandError(
                    f"Failed to load length tokenizer '{length_model}' "
                    f"(revision '{length_revision}'): {exc}"
                ) from exc

            results = run_national_r1(
                eval_items=dataset.benchmark_items,
                all_query_items=dataset.all_query_items,
                descriptions_path=descriptions_path,
                items_index_path=items_index_path,
                model_dirs=model_dirs,
                query_dirs=query_dirs,
                empty_dirs=empty_dirs,
                queries_manifest_path=Path(f"{queries_output}.manifest.json"),
                queries_path=queries_output,
                empty_passage_path=queries_manifest["empty_passage_path"],
                split_name=split_name,
                split_hash=dataset.split_hash,
                finalist=dataset.finalist,
                synthetic=not allow_real_data,
                top_n=top_n,
                n_noise_draws=noise_draws,
                bm25_k1=bm25_params.k1,
                bm25_b=bm25_params.b,
                bm25_epsilon=bm25_params.epsilon,
                bm25_grid=bm25_params.bm25_grid,
                length_model=length_model,
                length_revision=length_revision,
                length_threshold=length_threshold,
                length_tokenizer=length_tokenizer,
                skip_r2=bool(options.get("skip_r2", False)),
            )
        except ValueError as exc:
            raise CommandError(str(exc)) from exc

        out_file = (
            Path(output_path)
            if output_path
            else eval_dir / f"national_benchmark_{split_name}_results.json"
        )
        out_file.parent.mkdir(parents=True, exist_ok=True)
        tmp_out = Path(f"{out_file}.tmp")
        tmp_out.write_text(json.dumps(results, indent=2, cls=DecimalEncoder), encoding="utf-8")
        os.replace(tmp_out, out_file)

        output_sha256 = hashlib.sha256(out_file.read_bytes()).hexdigest()
        self.stdout.write(
            f"National {split_name} R1 benchmark (R2 skipped) completed for "
            if options.get("skip_r2")
            else f"National {split_name} R1 and R2 benchmark completed for "
            f"{results['items_count']} items; "
            f"split SHA-256: {dataset.split_hash}. Results written to {out_file.name} "
            f"(output SHA-256: {output_sha256})."
        )
        if split_name == "tuning":
            self.stdout.write(f"resumo SHA-256 do ajuste `{output_sha256}`")
