"""Management command to verify the vectorized BM25Okapi replica on a DB sample."""

import json
import os
from datetime import date
from pathlib import Path

import numpy as np
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from evaluation.battery.bm25_replica import compare_bm25_against_reference
from evaluation.benchmark import ALLOWED_MODALITIES, compose_query_text, survey_date_window
from evaluation.parser import parse_date_br
from ingestion.models import PublicItem


class Command(BaseCommand):
    help = "Check SparseBM25Corpus replica against rank_bm25.BM25Okapi on a DB sample."

    def add_arguments(self, parser):
        default_eval = os.environ.get("EVALUATION_DATA_DIR") or str(
            Path(settings.BASE_DIR).parent / "dados-dominio" / "avaliacao"
        )
        parser.add_argument(
            "--sample",
            type=int,
            default=1_000_000,
            help="Number of C(q) items to sample from one survey date (default: 1000000).",
        )
        parser.add_argument(
            "--seed",
            type=int,
            default=42,
            help="Random seed for deterministic sampling (default: 42).",
        )
        parser.add_argument(
            "--survey-date",
            type=str,
            default=None,
            help="Optional YYYY-MM-DD survey date; defaults to first report's survey_end.",
        )
        parser.add_argument(
            "--eval-dir",
            type=str,
            default=default_eval,
            help="Evaluation directory containing parsed quotation reports.",
        )
        parser.add_argument(
            "--pattern",
            type=str,
            default="*Cotacao*.json",
            help="Glob pattern for parsed quotation report JSON files (default: *Cotacao*.json).",
        )
        parser.add_argument("--k1", type=float, default=1.5, help="BM25 k1 parameter.")
        parser.add_argument("--b", type=float, default=0.75, help="BM25 b parameter.")

    def _load_queries_and_default_date(
        self, eval_dir: Path, pattern: str
    ) -> tuple[list[str], date]:
        report_files = sorted(p for p in eval_dir.glob(pattern) if p.is_file())
        if not report_files:
            raise CommandError(f"No parsed report files matched pattern '{pattern}' in {eval_dir}.")

        eligible_ids: set[str] | None = None
        split_file = eval_dir / "dataset_split.json"
        if split_file.is_file():
            split_data = json.loads(split_file.read_text(encoding="utf-8"))
            eligible_ids = {
                str(x)
                for x in (
                    split_data.get("tuning_items", []) + split_data.get("measurement_items", [])
                )
            }

        query_pairs: list[tuple[str, str]] = []
        default_date: date | None = None
        for report_file in report_files:
            data = json.loads(report_file.read_text(encoding="utf-8"))
            report_id = str(data.get("report_id") or report_file.stem)
            survey_date = parse_date_br(data["survey_end"])
            if default_date is None:
                default_date = survey_date
            for item in data["items"]:
                item_id = f"{report_id}_{int(item['item_number'])}"
                if eligible_ids is None or item_id in eligible_ids:
                    query_pairs.append(
                        (
                            item_id,
                            compose_query_text(
                                item.get("short_description"),
                                item.get("description"),
                            ),
                        )
                    )

        if not query_pairs or default_date is None:
            raise CommandError("No query items found in parsed reports.")

        query_pairs.sort(key=lambda pair: pair[0])
        return [text for _id, text in query_pairs], default_date

    def handle(self, *args, **options):
        sample_size = int(options["sample"])
        seed = int(options["seed"])
        if sample_size <= 0:
            raise CommandError("--sample must be positive")

        eval_dir = Path(options["eval_dir"])
        queries, default_date = self._load_queries_and_default_date(eval_dir, options["pattern"])

        if options.get("survey_date"):
            survey_date = date.fromisoformat(options["survey_date"])
        else:
            survey_date = default_date

        start_date, end_date = survey_date_window(survey_date)
        qs = PublicItem.objects.filter(
            published_on__gte=start_date,
            published_on__lte=end_date,
            modality__in=ALLOWED_MODALITIES,
        ).order_by("pk")
        all_pks = np.fromiter(
            qs.values_list("pk", flat=True).iterator(chunk_size=50_000), dtype=np.int64
        )
        total_in_cq = len(all_pks)
        if total_in_cq == 0:
            raise CommandError(f"No C(q) items found in database for survey date {survey_date}.")

        rng = np.random.default_rng(seed)
        if sample_size < total_in_cq:
            chosen_pos = np.sort(rng.choice(total_in_cq, size=sample_size, replace=False))
            chosen_pks = all_pks[chosen_pos].tolist()
        else:
            chosen_pks = all_pks.tolist()

        sampled_ids: list[int] = []
        sampled_descriptions: list[str] = []
        batch_size = 50_000
        for start in range(0, len(chosen_pks), batch_size):
            batch_pks = chosen_pks[start : start + batch_size]
            rows = (
                PublicItem.objects.filter(pk__in=batch_pks)
                .order_by("pk")
                .values_list("pk", "description")
            )
            for pk, desc in rows:
                sampled_ids.append(int(pk))
                sampled_descriptions.append(desc)

        report = compare_bm25_against_reference(
            sampled_ids,
            sampled_descriptions,
            queries,
            k1=float(options["k1"]),
            b=float(options["b"]),
        )
        output = {
            "survey_date": survey_date.isoformat(),
            "cq_total_items": total_in_cq,
            "sample_requested": sample_size,
            "sample_items": report["sample_items"],
            "empty_items": report["empty_items"],
            "distinct_descriptions": report["distinct_descriptions"],
            "queries_count": report["queries_count"],
            "queries_with_negative_idf_terms": report["queries_with_negative_idf_terms"],
            "seed": seed,
            "max_abs_diff": report["max_abs_diff"],
            "max_rel_diff": report["max_rel_diff"],
            "identical_top20_tie_group_count": report["identical_top20_tie_group_count"],
            "identical_top20_tie_group_share": report["identical_top20_tie_group_share"],
        }
        self.stdout.write(json.dumps(output, indent=2))
