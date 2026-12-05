"""Management command to export the blind R1 judgment pool and key (Part A3)."""

import json
import os
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db.models import Q

from evaluation.battery.export import (
    DEFAULT_DESCRIPTIONS_PATH,
    DEFAULT_ITEMS_INDEX_PATH,
    DEFAULT_QUERIES_PATH,
)
from evaluation.battery.judgment_pool import (
    DEFAULT_BOUNDARY_CAP,
    DEFAULT_BOUNDARY_SEED,
    DEFAULT_ORDER_SEED,
    DEFAULT_SAMPLE_MIN_PAIRS,
    DEFAULT_SAMPLE_SEED,
    export_judgment_pool,
)
from ingestion.models import PublicItem


def _resolve_ground_truth_for_items(
    eval_dir: Path, target_item_ids: set[str]
) -> dict[str, set[int]]:
    gt_path = eval_dir / "ground_truth_resolved.json"
    if not gt_path.is_file():
        raise ValueError(f"Ground truth file not found: {gt_path}")
    try:
        gt_data = json.loads(gt_path.read_text(encoding="utf-8"))
        resolved_items = gt_data["resolved_items"]
    except (KeyError, TypeError, json.JSONDecodeError) as exc:
        raise ValueError("The resolved ground-truth file is invalid.") from exc

    keys_by_item: dict[str, set[tuple[str, int, int, int]]] = {}
    for reference, resolved_item in resolved_items.items():
        if not resolved_item.get("found"):
            continue
        report_id, separator, suffix = reference.rpartition("_it")
        if not separator or "_p" not in suffix:
            raise ValueError("The resolved ground-truth file has a malformed item reference.")
        item_number_text = suffix.split("_p", 1)[0]
        try:
            item_number = int(item_number_text)
            pncp_key = (
                str(resolved_item["cnpj"]),
                int(resolved_item["year"]),
                int(resolved_item["purchase_sequence"]),
                int(resolved_item["item_number"]),
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError("The resolved ground-truth file has an invalid PNCP key.") from exc
        item_id = f"{report_id}_{item_number}"
        if item_id in target_item_ids:
            keys_by_item.setdefault(item_id, set()).add(pncp_key)

    missing_items = target_item_ids.difference(keys_by_item)
    if missing_items:
        raise ValueError(
            f"{len(missing_items)} run item(s) have no resolved relevant records in {gt_path}."
        )

    all_keys = set().union(*keys_by_item.values())
    key_query = Q(pk__in=[])
    for cnpj, year, purchase_sequence, item_number in all_keys:
        key_query |= Q(
            cnpj=cnpj,
            year=year,
            purchase_sequence=purchase_sequence,
            item_number=item_number,
        )
    public_items_by_key = {
        (item.cnpj, item.year, item.purchase_sequence, item.item_number): int(item.pk)
        for item in PublicItem.objects.filter(key_query).only(
            "pk", "cnpj", "year", "purchase_sequence", "item_number"
        )
    }
    missing_pks = {
        key for keys in keys_by_item.values() for key in keys if key not in public_items_by_key
    }
    if missing_pks:
        raise ValueError(
            f"{len(missing_pks)} resolved relevant record(s) are absent from PublicItem."
        )

    return {
        item_id: {public_items_by_key[key] for key in keys_by_item[item_id]}
        for item_id in target_item_ids
    }


class Command(BaseCommand):
    help = (
        "Export blind judgment pool (pares.json, pares-amostra.json) to the judge folder and "
        "chave-nao-abrir.json to a separate key folder."
    )

    def add_arguments(self, parser):
        default_eval = os.environ.get("EVALUATION_DATA_DIR") or str(
            Path(settings.BASE_DIR).parent / "dados-dominio" / "avaliacao"
        )
        parser.add_argument(
            "--run-output",
            type=str,
            required=True,
            help="Path to national_benchmark_*_results.json from run_national_benchmark.",
        )
        parser.add_argument(
            "--eval-dir",
            type=str,
            default=default_eval,
            help="Evaluation directory containing ground_truth_resolved.json.",
        )
        parser.add_argument(
            "--output-dir",
            type=str,
            default=None,
            help=(
                "Output directory for pares.json and pares-amostra.json "
                "(default: <eval_dir>/julgamento or <eval_dir>/julgamento_rehearsal)."
            ),
        )
        parser.add_argument(
            "--key-dir",
            type=str,
            default=None,
            help=(
                "Separate directory for chave-nao-abrir.json; must not equal or lie inside "
                "--output-dir (default: <eval_dir>/julgamento_chave, "
                "<eval_dir>/julgamento_rehearsal_chave, or <output-dir>_chave)."
            ),
        )
        parser.add_argument(
            "--rehearsal",
            action="store_true",
            help=(
                "Permit non-measurement run outputs, write to rehearsal dirs, and mark files "
                "as rehearsal."
            ),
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
            "--queries",
            type=str,
            default=str(DEFAULT_QUERIES_PATH),
            help=f"Path to queries.jsonl.gz (default: {DEFAULT_QUERIES_PATH}).",
        )
        parser.add_argument(
            "--boundary-cap",
            type=int,
            default=DEFAULT_BOUNDARY_CAP,
            help=f"Max records kept from a boundary tie group (default: {DEFAULT_BOUNDARY_CAP}).",
        )
        parser.add_argument(
            "--boundary-seed",
            type=int,
            default=DEFAULT_BOUNDARY_SEED,
            help=f"RNG seed for boundary group sampling (default: {DEFAULT_BOUNDARY_SEED}).",
        )
        parser.add_argument(
            "--order-seed",
            type=int,
            default=DEFAULT_ORDER_SEED,
            help=f"RNG seed for item and candidate display order (default: {DEFAULT_ORDER_SEED}).",
        )
        parser.add_argument(
            "--sample-seed",
            type=int,
            default=DEFAULT_SAMPLE_SEED,
            help=(
                "RNG seed for drawing whole items for pares-amostra.json "
                f"(default: {DEFAULT_SAMPLE_SEED})."
            ),
        )
        parser.add_argument(
            "--sample-min-pairs",
            type=int,
            default=DEFAULT_SAMPLE_MIN_PAIRS,
            help=(
                "Minimum pair count for whole-item sample pares-amostra.json; 0 disables "
                f"(default: {DEFAULT_SAMPLE_MIN_PAIRS})."
            ),
        )

    def handle(self, *args, **options):
        run_output_path = Path(options["run_output"])
        eval_dir = Path(options["eval_dir"])
        rehearsal = bool(options.get("rehearsal", False))
        out_dir_opt = options.get("output_dir")
        if out_dir_opt:
            output_dir = Path(out_dir_opt)
        elif rehearsal:
            output_dir = eval_dir / "julgamento_rehearsal"
        else:
            output_dir = eval_dir / "julgamento"

        key_dir_opt = options.get("key_dir")
        if key_dir_opt:
            key_dir = Path(key_dir_opt)
        elif out_dir_opt:
            resolved_out = output_dir.resolve()
            key_dir = resolved_out.parent / f"{resolved_out.name}_chave"
        elif rehearsal:
            key_dir = eval_dir / "julgamento_rehearsal_chave"
        else:
            key_dir = eval_dir / "julgamento_chave"

        if not run_output_path.is_file():
            raise CommandError(f"Run output file does not exist: {run_output_path}")
        try:
            run_data = json.loads(run_output_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise CommandError(f"Invalid run output JSON: {run_output_path}") from exc

        split_name = str(run_data.get("split", ""))
        if split_name == "measurement" and rehearsal:
            raise CommandError(
                "export_judgment_pool refuses --rehearsal when run split is 'measurement' "
                "(measurement runs cannot be exported as rehearsal)."
            )
        if split_name != "measurement" and not rehearsal:
            raise CommandError(
                f"export_judgment_pool refuses split {split_name!r} without --rehearsal "
                "(only 'measurement' split is exported by default)."
            )

        ties_items = (run_data.get("r1_top10_ties") or {}).get("items") or {}
        target_item_ids = {str(k) for k in ties_items}
        if not target_item_ids:
            raise CommandError("Run output JSON does not contain r1_top10_ties.items.")

        try:
            gt_by_item = _resolve_ground_truth_for_items(eval_dir, target_item_ids)
            aggregates = export_judgment_pool(
                run_output_path=run_output_path,
                descriptions_path=Path(options["descriptions"]),
                items_index_path=Path(options["items_index"]),
                queries_path=Path(options["queries"]),
                output_dir=output_dir,
                key_dir=key_dir,
                ground_truth_by_item=gt_by_item,
                rehearsal=rehearsal,
                boundary_cap=int(options["boundary_cap"]),
                boundary_seed=int(options["boundary_seed"]),
                order_seed=int(options["order_seed"]),
                sample_seed=int(options["sample_seed"]),
                sample_min_pairs=int(options["sample_min_pairs"]),
            )
        except ValueError as exc:
            raise CommandError(str(exc)) from exc

        mode_label = "rehearsal" if rehearsal else "measurement"
        self.stdout.write(
            f"Exported {mode_label} blind pool to {output_dir} (key in {key_dir}): "
            f"{aggregates['items_count']} items, {aggregates['pairs_count']} pairs "
            f"(min={aggregates['min_pairs_per_item']}, "
            f"mean={aggregates['mean_pairs_per_item']:.2f}, "
            f"max={aggregates['max_pairs_per_item']} pairs/item), "
            f"boundary_groups_sampled={aggregates['boundary_groups_sampled']}/"
            f"{aggregates['boundary_groups_total']}, "
            f"sample={aggregates['sample_pairs_count']} pairs "
            f"({aggregates['sample_items_count']} items)."
        )
