"""Read-only management command reporting closed supply-unit coverage and R2 tuning proximity."""

from __future__ import annotations

import json
import math
import os
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import numpy as np
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from evaluation.battery.export import DEFAULT_ITEMS_INDEX_PATH
from evaluation.real_data import load_real_benchmark_items
from ingestion.unit_manifest import CATALOG_KEY_SOURCE, PROJECT_KEY_SOURCE
from ingestion.units import canonicalize_unit, normalize_unit, units_equal

PURE_MEASURE_PAIRS: dict[frozenset[str], str] = {
    frozenset({"CAT:G", "CAT:KG"}): "g_kg",
    frozenset({"CAT:ML", "CAT:L"}): "ml_l",
    frozenset({"CAT:DZ", "CAT:UN"}): "dozen_unit",
}


def _manifest_path_for(items_index_path: Path) -> Path:
    return Path(f"{items_index_path}.manifest.json")


def _load_index_manifest(items_index_path: Path) -> dict[str, Any]:
    manifest_path = _manifest_path_for(items_index_path)
    if not manifest_path.is_file():
        raise CommandError(f"Missing items index manifest: {manifest_path}")
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise CommandError(f"Invalid items index manifest {manifest_path}: {exc}") from exc
    vocab = data.get("unit_vocab")
    if not isinstance(vocab, list):
        raise CommandError(f"Items index manifest {manifest_path} is missing 'unit_vocab'.")
    return data


def summarize_unit_vocab_coverage(
    items_index_path: Path,
    *,
    top_k: int = 30,
) -> dict[str, Any]:
    """Compute recognized spelling/item fractions (catalog vs project) and heaviest unknowns."""
    manifest = _load_index_manifest(items_index_path)
    vocab: list[str] = [str(v) for v in manifest["unit_vocab"]]
    if not items_index_path.is_file():
        raise CommandError(f"Missing items index file: {items_index_path}")

    with np.load(items_index_path, allow_pickle=False) as npz:
        if "unit" not in npz.files:
            raise CommandError(f"Items index {items_index_path} is missing 'unit' array.")
        unit_codes = np.asarray(npz["unit"], dtype=np.int64)

    counts = np.bincount(unit_codes, minlength=len(vocab)) if vocab else np.zeros(0, dtype=np.int64)
    total_items = int(counts.sum())
    total_spellings = len(vocab)

    catalog_spellings = 0
    project_spellings = 0
    unrecognized_spellings = 0
    catalog_items = 0
    project_items = 0
    unrecognized_items = 0
    unrecognized_list: list[tuple[int, str]] = []

    for idx, spelling in enumerate(vocab):
        mass = int(counts[idx])
        res = canonicalize_unit(spelling)
        if res.key_source == CATALOG_KEY_SOURCE:
            catalog_spellings += 1
            catalog_items += mass
        elif res.key_source == PROJECT_KEY_SOURCE:
            project_spellings += 1
            project_items += mass
        else:
            unrecognized_spellings += 1
            unrecognized_items += mass
            unrecognized_list.append((mass, spelling))

    recognized_spellings = catalog_spellings + project_spellings
    recognized_items = catalog_items + project_items

    unrecognized_list.sort(key=lambda pair: (-pair[0], pair[1]))
    top_unrecognized = [
        {
            "spelling": spelling,
            "count": mass,
            "share": (mass / total_items) if total_items > 0 else 0.0,
        }
        for mass, spelling in unrecognized_list[:top_k]
    ]

    return {
        "total_spellings": total_spellings,
        "recognized_spellings": recognized_spellings,
        "catalog_recognized_spellings": catalog_spellings,
        "project_recognized_spellings": project_spellings,
        "unrecognized_spellings": unrecognized_spellings,
        "recognized_spelling_fraction": (
            recognized_spellings / total_spellings if total_spellings > 0 else 0.0
        ),
        "catalog_spelling_fraction": (
            catalog_spellings / total_spellings if total_spellings > 0 else 0.0
        ),
        "project_spelling_fraction": (
            project_spellings / total_spellings if total_spellings > 0 else 0.0
        ),
        "total_items": total_items,
        "recognized_items": recognized_items,
        "catalog_recognized_items": catalog_items,
        "project_recognized_items": project_items,
        "unrecognized_items": unrecognized_items,
        "recognized_item_fraction": (recognized_items / total_items if total_items > 0 else 0.0),
        "catalog_item_fraction": (catalog_items / total_items if total_items > 0 else 0.0),
        "project_item_fraction": (project_items / total_items if total_items > 0 else 0.0),
        "unrecognized_item_fraction": (
            unrecognized_items / total_items if total_items > 0 else 0.0
        ),
        "top_unrecognized": top_unrecognized,
    }


def _lookup_candidates_from_npz(
    items_index_path: Path,
    candidate_ids: set[int],
) -> tuple[list[str], dict[int, tuple[int, float]]]:
    manifest = _load_index_manifest(items_index_path)
    vocab = [str(v) for v in manifest["unit_vocab"]]
    if not candidate_ids:
        return vocab, {}

    with np.load(items_index_path, allow_pickle=False) as npz:
        for req in ("item_id", "unit", "price"):
            if req not in npz.files:
                raise CommandError(f"Items index {items_index_path} is missing '{req}' array.")
        item_ids = np.asarray(npz["item_id"], dtype=np.int64)
        unit_codes = np.asarray(npz["unit"], dtype=np.int32)
        prices = np.asarray(npz["price"], dtype=np.float64)

    wanted = np.array(sorted(candidate_ids), dtype=np.int64)
    mask = np.isin(item_ids, wanted)
    matched_ids = item_ids[mask]
    matched_units = unit_codes[mask]
    matched_prices = prices[mask]
    lookup = {
        int(cid): (int(ucode), float(price))
        for cid, ucode, price in zip(matched_ids, matched_units, matched_prices, strict=True)
    }
    return vocab, lookup


def summarize_tuning_proximity_and_pure_measure_pairs(
    *,
    tuning_output_path: Path,
    items_index_path: Path,
    benchmark_items: Sequence[dict[str, Any]],
    expected_split_hash: str | None = None,
    finalist_override: str | None = None,
    top_n: int = 20,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Compute top-N proximity fraction before/after and pure-measure pair counts on tuning."""
    if not tuning_output_path.is_file():
        raise CommandError(f"Tuning output file does not exist: {tuning_output_path}")
    try:
        tuning_data = json.loads(tuning_output_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise CommandError(f"Invalid tuning output JSON {tuning_output_path}: {exc}") from exc

    if tuning_data.get("split") != "tuning":
        raise CommandError(
            f"Coverage report runs on the tuning split only "
            f"(got split={tuning_data.get('split')!r})."
        )

    if expected_split_hash and tuning_data.get("split_hash") != expected_split_hash:
        raise CommandError("Tuning output split_hash disagrees with frozen dataset split_hash.")

    finalist = finalist_override or tuning_data.get("finalist")
    ranked_by_method = tuning_data.get("ranked_ids_by_method")
    if not isinstance(ranked_by_method, dict) or finalist not in ranked_by_method:
        raise CommandError(f"Tuning output is missing ranked_ids_by_method[{finalist!r}].")

    finalist_rankings: dict[str, list[int]] = ranked_by_method[finalist]
    all_needed_ids: set[int] = set()
    for item in benchmark_items:
        item_id = str(item["item_id"])
        for cid in (finalist_rankings.get(item_id) or [])[:top_n]:
            all_needed_ids.add(int(cid))

    vocab, cand_lookup = _lookup_candidates_from_npz(items_index_path, all_needed_ids)

    total_pairs = 0
    before_defined_pairs = 0
    after_defined_pairs = 0
    item_before_fracs: list[float] = []
    item_after_fracs: list[float] = []

    pure_pair_counts: dict[str, int] = {"g_kg": 0, "ml_l": 0, "dozen_unit": 0}
    pure_pair_priced_counts: dict[str, int] = {"g_kg": 0, "ml_l": 0, "dozen_unit": 0}
    missing_candidate_ids = 0

    for item in benchmark_items:
        item_id = str(item["item_id"])
        item_raw_unit = item.get("unit", "UNIDADE")
        item_norm = normalize_unit(item_raw_unit)
        item_canon = canonicalize_unit(item_raw_unit)
        top_ids = (finalist_rankings.get(item_id) or [])[:top_n]
        if not top_ids:
            continue

        item_before = 0
        item_after = 0
        for raw_cid in top_ids:
            cid = int(raw_cid)
            entry = cand_lookup.get(cid)
            if entry is None:
                missing_candidate_ids += 1
                total_pairs += 1
                continue
            unit_code, cand_price = entry
            cand_spelling = vocab[unit_code]
            has_price = math.isfinite(cand_price) and cand_price > 0.0

            total_pairs += 1
            if has_price and normalize_unit(cand_spelling) == item_norm:
                before_defined_pairs += 1
                item_before += 1
            if has_price and units_equal(cand_spelling, item_norm):
                after_defined_pairs += 1
                item_after += 1

            if not units_equal(cand_spelling, item_norm):
                cand_canon = canonicalize_unit(cand_spelling)
                if item_canon.canonical_key and cand_canon.canonical_key:
                    pair_label = PURE_MEASURE_PAIRS.get(
                        frozenset({item_canon.canonical_key, cand_canon.canonical_key})
                    )
                    if pair_label is not None:
                        pure_pair_counts[pair_label] += 1
                        if has_price:
                            pure_pair_priced_counts[pair_label] += 1

        n_cands = len(top_ids)
        item_before_fracs.append(item_before / n_cands)
        item_after_fracs.append(item_after / n_cands)

    n_items = len(item_before_fracs)
    tuning_summary = {
        "finalist": finalist,
        "top_n": top_n,
        "items_count": n_items,
        "total_pairs": total_pairs,
        "missing_candidate_ids": missing_candidate_ids,
        "before_defined_pairs": before_defined_pairs,
        "after_defined_pairs": after_defined_pairs,
        "before_pair_fraction": (before_defined_pairs / total_pairs if total_pairs > 0 else 0.0),
        "after_pair_fraction": (after_defined_pairs / total_pairs if total_pairs > 0 else 0.0),
        "before_item_mean_fraction": (sum(item_before_fracs) / n_items if n_items > 0 else 0.0),
        "after_item_mean_fraction": (sum(item_after_fracs) / n_items if n_items > 0 else 0.0),
    }
    pure_summary = {
        "total_pairs": sum(pure_pair_counts.values()),
        "priced_pairs": sum(pure_pair_priced_counts.values()),
        "by_pair": pure_pair_counts,
        "priced_by_pair": pure_pair_priced_counts,
    }
    return tuning_summary, pure_summary


class Command(BaseCommand):
    help = (
        "Report closed supply-unit coverage over items.npz/unit_vocab and R2 tuning "
        "top-N proximity before vs after (aggregates only)."
    )

    def add_arguments(self, parser) -> None:
        default_eval = os.environ.get("EVALUATION_DATA_DIR") or str(
            Path(settings.BASE_DIR).parent / "dados-dominio" / "avaliacao"
        )
        parser.add_argument(
            "--tuning-output",
            required=True,
            help="Path to tuning run JSON containing ranked_ids_by_method and finalist.",
        )
        parser.add_argument(
            "--items-index",
            default=str(DEFAULT_ITEMS_INDEX_PATH),
            help=f"Path to items.npz (default: {DEFAULT_ITEMS_INDEX_PATH}).",
        )
        parser.add_argument(
            "--eval-dir",
            default=default_eval,
            help="Evaluation directory containing dataset_split.json, ground truth, and reports.",
        )
        parser.add_argument(
            "--pattern",
            default="parsed_*.json",
            help="Filename glob pattern for parsed quotation report JSON files.",
        )
        parser.add_argument(
            "--thresholds-note",
            default=None,
            help="Optional path to threshold decision note.",
        )
        parser.add_argument(
            "--finalist",
            default=None,
            help="Override finalist key in ranked_ids_by_method (defaults to tuning output).",
        )
        parser.add_argument(
            "-n",
            "--top-n",
            type=int,
            default=20,
            help="Top-N candidate cutoff per item (default: 20).",
        )
        parser.add_argument(
            "--top-unrecognized",
            type=int,
            default=30,
            help="Number of heaviest unrecognized spellings to show (default: 30).",
        )
        parser.add_argument(
            "--output",
            default=None,
            help="Optional destination JSON path for aggregate report (never commit real outputs).",
        )
        parser.add_argument(
            "--allow-real-data",
            "--go-real",
            dest="allow_real_data",
            action="store_true",
            help="Explicitly permit reading evaluation reports for tuning split items.",
        )

    def handle(self, *args, **options) -> None:
        tuning_path = Path(options["tuning_output"])
        items_index_path = Path(options["items_index"])
        eval_dir = Path(options["eval_dir"])

        if not tuning_path.is_file():
            raise CommandError(f"Tuning output file does not exist: {tuning_path}")
        try:
            tuning_preview = json.loads(tuning_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise CommandError(f"Invalid tuning output JSON {tuning_path}: {exc}") from exc
        if tuning_preview.get("split") != "tuning":
            raise CommandError(
                f"Coverage report accepts split='tuning' only "
                f"(got {tuning_preview.get('split')!r})."
            )

        try:
            dataset = load_real_benchmark_items(
                split_name="tuning",
                eval_dir=eval_dir,
                thresholds_note=options.get("thresholds_note"),
                finalist=None,
                tuning_output=None,
                report_pattern=options["pattern"],
                allow_real_data=options["allow_real_data"],
                base_dir=Path(settings.BASE_DIR),
            )
        except ValueError as exc:
            raise CommandError(str(exc)) from exc

        vocab_coverage = summarize_unit_vocab_coverage(
            items_index_path,
            top_k=options["top_unrecognized"],
        )
        tuning_proximity, pure_measure_pairs = summarize_tuning_proximity_and_pure_measure_pairs(
            tuning_output_path=tuning_path,
            items_index_path=items_index_path,
            benchmark_items=dataset.benchmark_items,
            expected_split_hash=dataset.split_hash,
            finalist_override=options.get("finalist"),
            top_n=options["top_n"],
        )

        report = {
            "vocab_coverage": vocab_coverage,
            "tuning_proximity": tuning_proximity,
            "pure_measure_pairs": pure_measure_pairs,
        }

        if options.get("output"):
            out_path = Path(options["output"])
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(
                json.dumps(report, indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )

        vc = vocab_coverage
        tp = tuning_proximity
        pm = pure_measure_pairs
        self.stdout.write("=== Unit Vocabulary Coverage (Aggregates Only) ===")
        self.stdout.write(
            f"Distinct spellings recognized: {vc['recognized_spellings']}/{vc['total_spellings']} "
            f"({100 * vc['recognized_spelling_fraction']:.2f}%) "
            f"[catalog={vc['catalog_recognized_spellings']}, "
            f"project={vc['project_recognized_spellings']}, "
            f"unrecognized={vc['unrecognized_spellings']}]"
        )
        self.stdout.write(
            f"Item mass recognized: {vc['recognized_items']}/{vc['total_items']} "
            f"({100 * vc['recognized_item_fraction']:.2f}%) "
            f"[catalog={100 * vc['catalog_item_fraction']:.2f}%, "
            f"project={100 * vc['project_item_fraction']:.2f}%, "
            f"unrecognized={100 * vc['unrecognized_item_fraction']:.2f}%]"
        )
        self.stdout.write(f"Top {len(vc['top_unrecognized'])} unrecognized spellings:")
        for idx, row in enumerate(vc["top_unrecognized"], 1):
            self.stdout.write(
                f"  {idx:2d}. {row['spelling']!r}: {row['count']} ({100 * row['share']:.3f}%)"
            )
        self.stdout.write("=== Tuning Split Top-N Proximity (Finalist) ===")
        self.stdout.write(
            f"Finalist={tp['finalist']} items={tp['items_count']} top_n={tp['top_n']} "
            f"pairs={tp['total_pairs']}"
        )
        self.stdout.write(
            f"Proximity defined before: item_mean={100 * tp['before_item_mean_fraction']:.2f}% "
            f"({tp['before_defined_pairs']}/{tp['total_pairs']})"
        )
        self.stdout.write(
            f"Proximity defined after:  item_mean={100 * tp['after_item_mean_fraction']:.2f}% "
            f"({tp['after_defined_pairs']}/{tp['total_pairs']})"
        )
        self.stdout.write("=== Pure-Measure Differing Pairs (Top-N) ===")
        self.stdout.write(
            f"Total differing pure-measure pairs: {pm['total_pairs']} "
            f"(priced={pm['priced_pairs']}) -> by_pair={pm['by_pair']}"
        )
