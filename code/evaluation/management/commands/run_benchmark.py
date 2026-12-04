"""Management command to run evaluation benchmarks."""

import hashlib
import json
import os
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from evaluation.benchmark import (
    BenchmarkOrchestrator,
    BM25SearchMethod,
    FakeDeterministicEmbeddingModel,
    PublicItemSim,
    SemanticSearchMethod,
    check_thresholds_note_guard,
    create_dataset_split,
)
from evaluation.real_data import load_real_benchmark_items, resolve_measurement_finalist


class DecimalEncoder(json.JSONEncoder):
    def default(self, obj: Any) -> Any:
        if isinstance(obj, Decimal):
            return str(obj)
        return super().default(obj)


class Command(BaseCommand):
    help = "Run search benchmark against evaluation set."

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
            help="Evaluation directory containing JSON files.",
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
            help=(
                "Optional confirmation of pinned finalist method from tuning output "
                "(must match benchmark_tuning_results.json)."
            ),
        )
        parser.add_argument(
            "--tuning-output",
            type=str,
            default=None,
            help=(
                "Path to benchmark_tuning_results.json used to verify pinned finalist during "
                "measurement (defaults to <eval-dir>/benchmark_tuning_results.json)."
            ),
        )
        parser.add_argument(
            "--output",
            type=str,
            default=None,
            help="Path to output JSON file.",
        )
        parser.add_argument(
            "--synthetic",
            action="store_true",
            help="Run benchmark over synthetic demo data.",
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
            help=(
                "Depth of screening page: number of top candidates per method to "
                "reorder with anchor (default: 20)."
            ),
        )

    def _resolve_measurement_finalist(
        self,
        eval_dir: Path,
        tuning_output: str | None,
        split_hash: str,
        cli_finalist: str | None,
        expected_synthetic: bool,
        expected_items_count: int,
        thresholds_note: Path,
    ) -> str:
        try:
            return resolve_measurement_finalist(
                eval_dir=eval_dir,
                tuning_output=tuning_output,
                split_hash=split_hash,
                cli_finalist=cli_finalist,
                expected_synthetic=expected_synthetic,
                expected_items_count=expected_items_count,
                thresholds_note=thresholds_note,
                thresholds_guard_fn=check_thresholds_note_guard,
            )
        except ValueError as exc:
            raise CommandError(str(exc)) from exc

    def handle(self, *args, **options):
        split_name = options["split"]
        eval_dir = Path(options["eval_dir"])
        thresholds_note = options["thresholds_note"]
        output_path = options.get("output")
        finalist = options.get("finalist")
        tuning_output = options.get("tuning_output")
        report_pattern = options.get("pattern")
        synthetic = options["synthetic"]
        allow_real_data = options.get("allow_real_data", False)
        top_n = options.get("top_n", 20)

        # Enforce code guard for measurement split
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

        if synthetic:
            self._handle_synthetic(
                split_name,
                eval_dir=eval_dir,
                output_path=output_path,
                finalist=finalist,
                tuning_output=tuning_output,
                thresholds_note=thresholds_note,
                top_n=top_n,
            )
        else:
            self._handle_real(
                split_name,
                eval_dir,
                output_path,
                thresholds_note,
                finalist,
                tuning_output=tuning_output,
                report_pattern=report_pattern,
                allow_real_data=allow_real_data,
                top_n=top_n,
            )

    def _handle_synthetic(
        self,
        split_name: str,
        eval_dir: Path,
        output_path: str | None,
        finalist: str | None,
        tuning_output: str | None = None,
        thresholds_note: str | None = None,
        top_n: int = 20,
    ):
        self.stdout.write(f"Running benchmark on synthetic data ({split_name} split)...")

        synthetic_corpus = [
            PublicItemSim(
                id=1,
                description="Papel Sulfite A4 75g",
                price=Decimal("25.0"),
                unit="UNIDADE",
                published_on=date(2026, 5, 1),
                modality=6,
            ),
            PublicItemSim(
                id=2,
                description="Caneta Esferográfica Azul 1.0mm",
                price=Decimal("1.5"),
                unit="UNIDADE",
                published_on=date(2026, 5, 1),
                modality=6,
            ),
            PublicItemSim(
                id=3,
                description="Papel A4 Reciclado 500 folhas",
                price=Decimal("22.0"),
                unit="UNIDADE",
                published_on=date(2026, 5, 1),
                modality=6,
            ),
            PublicItemSim(
                id=4,
                description="Lápis Preto Grafite HB",
                price=Decimal("0.8"),
                unit="UNIDADE",
                published_on=date(2026, 5, 1),
                modality=6,
            ),
            PublicItemSim(
                id=5,
                description="Borracha Branca Escolar",
                price=Decimal("1.0"),
                unit="UNIDADE",
                published_on=date(2026, 5, 1),
                modality=6,
            ),
        ]

        synthetic_items = [
            {
                "item_id": "syn_1",
                "report_id": "rep_demo",
                "item_kind": "product",
                "description": "Papel sulfite A4 resma branca",
                "ground_truth": {1, 3},
                "chosen_prices": [Decimal("25.0")],
                "unit": "UNIDADE",
                "survey_date": date(2026, 6, 1),
            },
            {
                "item_id": "syn_2",
                "report_id": "rep_demo",
                "item_kind": "product",
                "description": "Caneta azul ponta média",
                "ground_truth": {2},
                "chosen_prices": [Decimal("1.5")],
                "unit": "UNIDADE",
                "survey_date": date(2026, 6, 1),
            },
        ]

        split = create_dataset_split(synthetic_items, tuning_fraction=0.5, seed=42)
        active_ids = (
            set(split.tuning_items) if split_name == "tuning" else set(split.measurement_items)
        )
        if split_name == "measurement":
            if not thresholds_note:
                raise CommandError(
                    "Thresholds note must be provided via --thresholds-note for measurement split"
                )
            finalist = self._resolve_measurement_finalist(
                eval_dir=eval_dir,
                tuning_output=tuning_output,
                split_hash=split.sha256_hash,
                cli_finalist=finalist,
                expected_synthetic=True,
                expected_items_count=len(split.tuning_items),
                thresholds_note=Path(thresholds_note),
            )

        bm25 = BM25SearchMethod(name="bm25")
        semantic = SemanticSearchMethod(model=FakeDeterministicEmbeddingModel(), name="semantic")

        orch = BenchmarkOrchestrator(
            n_noise_draws=200, n_bootstrap_resamples=10000, seed=42, top_n=top_n
        )
        results = orch.run_benchmark(
            items=synthetic_items,
            corpus=synthetic_corpus,
            split_name=split_name,
            active_item_ids=active_ids,
            finalist=finalist,
            candidate_methods=[semantic],
            baseline_method=bm25,
            synthetic=True,
            top_n=top_n,
        )
        results["split_hash"] = split.sha256_hash

        if output_path:
            out_file = Path(output_path)
            out_file.parent.mkdir(parents=True, exist_ok=True)
            out_file.write_text(json.dumps(results, indent=2, cls=DecimalEncoder), encoding="utf-8")
            output_sha256 = hashlib.sha256(out_file.read_bytes()).hexdigest()
            self.stdout.write(
                f"Synthetic benchmark completed. Results written to {out_file} "
                f"(SHA-256: {output_sha256})"
            )
            if split_name == "tuning":
                self.stdout.write(f"resumo SHA-256 do ajuste `{output_sha256}`")
        else:
            self.stdout.write("Synthetic benchmark completed successfully.")

    def _handle_real(
        self,
        split_name: str,
        eval_dir: Path,
        output_path: str | None,
        thresholds_note: str | None,
        finalist: str | None,
        tuning_output: str | None,
        report_pattern: str | None,
        allow_real_data: bool,
        top_n: int = 20,
    ):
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
                thresholds_guard_fn=check_thresholds_note_guard,
                collect_all_queries=False,
            )
        except ValueError as exc:
            raise CommandError(str(exc)) from exc

        from ingestion.models import PublicItem
        from pricing.views import get_embedding_model

        semantic_method = SemanticSearchMethod(model=get_embedding_model(), name="semantic")
        orchestrator = BenchmarkOrchestrator(
            n_noise_draws=200, n_bootstrap_resamples=10000, seed=42, top_n=top_n
        )
        try:
            results = orchestrator.run_benchmark(
                items=dataset.benchmark_items,
                corpus=PublicItem.objects.all(),
                split_name=split_name,
                active_item_ids=dataset.active_item_ids,
                finalist=dataset.finalist,
                candidate_methods=[semantic_method],
                baseline_method=BM25SearchMethod(name="bm25"),
                synthetic=False,
                top_n=top_n,
            )
        except ValueError as exc:
            raise CommandError(str(exc)) from exc
        results["split_hash"] = dataset.split_hash

        out_file = (
            Path(output_path) if output_path else eval_dir / f"benchmark_{split_name}_results.json"
        )
        out_file.parent.mkdir(parents=True, exist_ok=True)
        out_file.write_text(json.dumps(results, indent=2, cls=DecimalEncoder), encoding="utf-8")
        output_sha256 = hashlib.sha256(out_file.read_bytes()).hexdigest()
        self.stdout.write(
            f"Real {split_name} benchmark completed for {results['items_count']} items; "
            f"split SHA-256: {dataset.split_hash}. Results written to {out_file.name} "
            f"(output SHA-256: {output_sha256})."
        )
        if split_name == "tuning":
            self.stdout.write(f"resumo SHA-256 do ajuste `{output_sha256}`")
