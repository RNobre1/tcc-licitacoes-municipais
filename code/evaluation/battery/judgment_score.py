"""Post-judging blind R1 precision@10 scoring, sensitivity, provenance, and agreement (Part B)."""

from __future__ import annotations

import json
import random
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from evaluation.battery.judgment_pool import _atomic_write_json
from evaluation.battery.national import _stream_file_sha256
from evaluation.benchmark import (
    bootstrap_paired_difference,
    evaluate_r1_acceptance,
    permutation_test_paired,
)

VALID_JUDGMENTS = frozenset({"sim", "nao", "nao_sei"})
THREE_CATEGORIES: tuple[str, ...] = ("sim", "nao", "nao_sei")
BINARY_CATEGORIES: tuple[str, ...] = ("sim", "not_sim")
R1_CUTOFF = 10


def compute_cohens_kappa(
    labels_a: Sequence[str],
    labels_b: Sequence[str],
    categories: Sequence[str],
) -> tuple[float, float, list[list[int]]]:
    """Compute raw agreement, Cohen's kappa, and confusion matrix for aligned label lists."""
    n = len(labels_a)
    if n == 0 or n != len(labels_b):
        raise ValueError("labels_a and labels_b must be non-empty and have equal length")

    cat_index = {cat: idx for idx, cat in enumerate(categories)}
    k = len(categories)
    matrix = [[0] * k for _ in range(k)]

    for la, lb in zip(labels_a, labels_b, strict=True):
        if la not in cat_index or lb not in cat_index:
            raise ValueError(f"Unknown label pair ({la!r}, {lb!r}) for categories {categories}")
        matrix[cat_index[la]][cat_index[lb]] += 1

    return _kappa_from_matrix(matrix, n)


def _kappa_from_matrix(
    matrix: Sequence[Sequence[int]],
    total: int,
) -> tuple[float, float, list[list[int]]]:
    k = len(matrix)
    mat_copy = [list(row) for row in matrix]
    diag = sum(mat_copy[i][i] for i in range(k))
    p_o = diag / total
    row_sums = [sum(mat_copy[i]) for i in range(k)]
    col_sums = [sum(mat_copy[r][c] for r in range(k)) for c in range(k)]
    p_e = sum(row_sums[c] * col_sums[c] for c in range(k)) / (total * total)
    if abs(1.0 - p_e) <= 1e-15:
        kappa = 1.0 if abs(1.0 - p_o) <= 1e-15 else 0.0
    else:
        kappa = (p_o - p_e) / (1.0 - p_e)
    return p_o, kappa, mat_copy


def _bootstrap_kappa_over_items(
    item_matrices: Sequence[list[list[int]]],
    *,
    alpha: float = 0.05,
    n_resamples: int = 10000,
    seed: int = 42,
) -> tuple[tuple[float, float], tuple[float, float]]:
    """Bootstrap raw agreement and Cohen's kappa by resampling items (cluster bootstrap)."""
    m = len(item_matrices)
    if m == 0:
        return (0.0, 0.0), (0.0, 0.0)
    k = len(item_matrices[0])
    item_totals = [sum(sum(row) for row in mat) for mat in item_matrices]

    rng = random.Random(seed)
    raw_samples: list[float] = []
    kappa_samples: list[float] = []

    for _ in range(n_resamples):
        agg = [[0] * k for _ in range(k)]
        total = 0
        for _ in range(m):
            pick = rng.randrange(m)
            total += item_totals[pick]
            picked_mat = item_matrices[pick]
            for r in range(k):
                for c in range(k):
                    agg[r][c] += picked_mat[r][c]
        raw_b, kappa_b, _ = _kappa_from_matrix(agg, total)
        raw_samples.append(raw_b)
        kappa_samples.append(kappa_b)

    raw_samples.sort()
    kappa_samples.sort()
    lower_idx = int((alpha / 2.0) * n_resamples)
    upper_idx = min(int((1.0 - alpha / 2.0) * n_resamples), n_resamples - 1)
    return (raw_samples[lower_idx], raw_samples[upper_idx]), (
        kappa_samples[lower_idx],
        kappa_samples[upper_idx],
    )


def _extract_report_id(item_id: str) -> str:
    rep, sep, _suffix = item_id.rpartition("_")
    return rep if sep and rep else item_id


def _load_key(key_path: Path) -> tuple[dict[str, Any], str]:
    if not key_path.is_file():
        raise ValueError(f"Key file does not exist: {key_path}")
    key_sha256 = _stream_file_sha256(key_path)
    try:
        key_data = json.loads(key_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Invalid key JSON file: {key_path}") from exc

    if not isinstance(key_data, dict):
        raise ValueError(f"Key JSON must be an object: {key_path}")
    if not isinstance(key_data.get("rehearsal"), bool):
        raise ValueError("Key JSON missing boolean 'rehearsal' origin flag")

    items = key_data.get("items")
    pairs = key_data.get("pairs")
    if not isinstance(items, dict) or not items:
        raise ValueError("Key JSON has missing or empty 'items'")
    if not isinstance(pairs, dict) or not pairs:
        raise ValueError("Key JSON has missing or empty 'pairs'")

    finalist = key_data.get("finalist")
    methods = key_data.get("methods")
    if not isinstance(finalist, str) or not finalist or finalist == "bm25":
        raise ValueError(f"Key JSON has invalid 'finalist': {finalist!r}")
    if not isinstance(methods, list) or finalist not in methods or "bm25" not in methods:
        raise ValueError("Key JSON 'methods' must include finalist and 'bm25'")

    key_rehearsal = key_data["rehearsal"]
    if key_rehearsal and key_data.get("split") == "measurement":
        raise ValueError(
            "Key JSON has rehearsal=True with split='measurement'; refusing inconsistent key"
        )
    if not key_rehearsal and any(str(pid).startswith("REHEARSAL-") for pid in pairs):
        raise ValueError(
            "Key JSON has rehearsal=False but contains REHEARSAL- pair IDs; "
            "refusing inconsistent key"
        )

    return key_data, key_sha256


def _load_and_validate_judgments(
    judgment_paths: Sequence[Path | str],
    *,
    key_data: dict[str, Any],
    allow_missing_pool_hash: bool = False,
    allow_incomplete_sample: bool = False,
) -> list[dict[str, Any]]:
    if not judgment_paths:
        raise ValueError("At least one judgment export file is required")

    key_rehearsal: bool = key_data["rehearsal"]
    key_prov: dict[str, Any] = key_data.get("provenance") or {}
    expected_full_sha = key_prov.get("pares_sha256")
    expected_sample_sha = key_prov.get("pares_amostra_sha256")
    pairs: dict[str, dict[str, Any]] = key_data["pairs"]
    all_pair_ids = set(pairs.keys())
    all_item_ids = set(key_data["items"].keys())
    sample_meta = key_data.get("sample")
    sample_item_ids: set[str] = (
        {str(iid) for iid in sample_meta.get("item_ids", [])}
        if isinstance(sample_meta, dict) and sample_meta.get("item_ids")
        else set()
    )
    sample_pair_ids = {pid for pid, pmeta in pairs.items() if pmeta["item_id"] in sample_item_ids}

    loaded: list[dict[str, Any]] = []
    seen_judges: set[str] = set()

    for raw_path in judgment_paths:
        j_path = Path(raw_path)
        if not j_path.is_file():
            raise ValueError(f"Judgment file does not exist: {j_path}")
        try:
            raw = json.loads(j_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ValueError(f"Invalid judgment JSON file: {j_path}") from exc

        if not isinstance(raw, dict):
            raise ValueError(f"Judgment JSON must be an object: {j_path}")

        judge = raw.get("judge")
        if not isinstance(judge, str) or not judge.strip():
            raise ValueError(f"Judgment export missing non-empty 'judge' name: {j_path.name}")
        judge_name = judge.strip()
        if judge_name in seen_judges:
            raise ValueError(f"Duplicate judge name {judge_name!r} across judgment exports")
        seen_judges.add(judge_name)

        j_rehearsal = raw.get("rehearsal")
        if not isinstance(j_rehearsal, bool):
            raise ValueError(
                f"Judgment export {j_path.name} missing boolean 'rehearsal' origin flag"
            )
        if j_rehearsal != key_rehearsal:
            raise ValueError(
                f"Refusing to score: judgment {j_path.name!r} has rehearsal={j_rehearsal} "
                f"while key has rehearsal={key_rehearsal}"
            )

        answers_raw = raw.get("answers")
        if not isinstance(answers_raw, dict):
            raise ValueError(f"Judgment export {j_path.name} missing 'answers' object")

        if not key_rehearsal and any(str(pid).startswith("REHEARSAL-") for pid in answers_raw):
            raise ValueError(
                f"Refusing to score: judgment {j_path.name!r} contains REHEARSAL- pair IDs "
                "against a measurement key"
            )
        if key_rehearsal and all(str(pid).startswith("REHEARSAL-") for pid in pairs):
            non_reh = [pid for pid in answers_raw if not str(pid).startswith("REHEARSAL-")]
            if non_reh:
                raise ValueError(
                    f"Refusing to score: judgment {j_path.name!r} contains non-rehearsal pair IDs "
                    "against a rehearsal key"
                )

        pool_sha256 = raw.get("pool_sha256")
        if pool_sha256 is not None and not isinstance(pool_sha256, str):
            raise ValueError(f"Judgment export {j_path.name} has non-string 'pool_sha256'")
        pool_sha256_str = pool_sha256.strip() if isinstance(pool_sha256, str) else ""

        origin_source = "key_provenance"
        hash_matched_scope: str | None = None
        has_key_pool_hashes = bool(expected_full_sha or expected_sample_sha)
        if expected_full_sha and not pool_sha256_str and not allow_missing_pool_hash:
            raise ValueError(
                f"Refusing to score: judgment {j_path.name!r} is missing 'pool_sha256' "
                "(required when key provenance carries pares_sha256; pass "
                "--allow-missing-pool-hash only for legacy files without a pool hash)"
            )
        if pool_sha256_str and has_key_pool_hashes:
            if expected_full_sha and pool_sha256_str == expected_full_sha:
                origin_source = "pool_hash"
                hash_matched_scope = "full"
            elif expected_sample_sha and pool_sha256_str == expected_sample_sha:
                origin_source = "pool_hash"
                hash_matched_scope = "sample"
            else:
                raise ValueError(
                    f"Refusing to score: pool_sha256 ({pool_sha256_str}) in {j_path.name!r} "
                    "does not match key provenance pares_sha256 or pares_amostra_sha256"
                )

        unknown_pairs = set(answers_raw.keys()) - all_pair_ids
        if unknown_pairs:
            raise ValueError(
                f"Judgment export {j_path.name} contains {len(unknown_pairs)} unknown pair ID(s) "
                "not in key"
            )

        clean_answers: dict[str, str] = {}
        invalid_pairs: list[str] = []
        for pid, entry in answers_raw.items():
            if not isinstance(entry, dict):
                invalid_pairs.append(str(pid))
                continue
            r_val = entry.get("r")
            if not isinstance(r_val, str) or r_val not in VALID_JUDGMENTS:
                invalid_pairs.append(str(pid))
                continue
            clean_answers[str(pid)] = r_val

        if invalid_pairs:
            sample_bad = ", ".join(sorted(invalid_pairs)[:5])
            raise ValueError(
                f"Judgment export {j_path.name} has {len(invalid_pairs)} invalid/empty answer(s) "
                f"(valid: {sorted(VALID_JUDGMENTS)}; examples: {sample_bad})"
            )

        answered_items = {pairs[pid]["item_id"] for pid in clean_answers}
        loaded.append(
            {
                "judge": judge_name,
                "file": j_path.name,
                "rehearsal": j_rehearsal,
                "pool_sha256": pool_sha256_str or None,
                "origin_source": origin_source,
                "hash_matched_scope": hash_matched_scope,
                "exported_at": raw.get("exported_at"),
                "answers": clean_answers,
                "answered_items": answered_items,
            }
        )

    # Assign scopes ("full" vs "sample") and enforce strict coverage
    has_other_full = any(
        entry["hash_matched_scope"] == "full"
        or (entry["hash_matched_scope"] is None and set(entry["answers"].keys()) == all_pair_ids)
        for entry in loaded
    )
    sample_is_strict_subset = bool(sample_item_ids) and sample_item_ids < all_item_ids

    full_judges: list[dict[str, Any]] = []
    for entry in loaded:
        if entry["hash_matched_scope"] == "sample" and expected_sample_sha != expected_full_sha:
            scope = "sample"
        elif entry["hash_matched_scope"] == "full":
            scope = "full"
        elif (
            len(loaded) >= 2
            and has_other_full
            and sample_is_strict_subset
            and entry["answered_items"]
            and entry["answered_items"].issubset(sample_item_ids)
        ):
            scope = "sample"
        else:
            scope = "full"

        entry["pool_scope"] = scope
        if scope == "sample":
            if not sample_pair_ids:
                raise ValueError(
                    f"Judgment {entry['judge']!r} targets sample pool, but key has no sample"
                )
            missing = sorted(sample_pair_ids - set(entry["answers"].keys()))
            if missing and not allow_incomplete_sample:
                raise ValueError(
                    f"Sample judgment {entry['judge']!r} is missing {len(missing)} pair(s) "
                    "from sample"
                )
            if not entry["answers"]:
                raise ValueError(f"Sample judgment {entry['judge']!r} answered zero pairs")
            extra = set(entry["answers"].keys()) - sample_pair_ids
            if extra:
                raise ValueError(
                    f"Sample judgment {entry['judge']!r} contains {len(extra)} pair(s) outside "
                    "key sample"
                )
            entry["missing_sample_pairs"] = missing
        else:
            missing_full = all_pair_ids - set(entry["answers"].keys())
            if missing_full:
                raise ValueError(
                    f"Full-pool judgment {entry['judge']!r} is missing {len(missing_full)} pair(s)"
                )
            entry["missing_sample_pairs"] = []
            full_judges.append(entry)

    if not full_judges:
        raise ValueError(
            "At least one complete full-pool judgment export covering all pairs is required"
        )

    return loaded


def _score_item_method_position(
    *,
    item_id: str,
    method_struct: dict[str, Any],
    desc_to_par: dict[tuple[str, int], str],
    answers: dict[str, str],
) -> dict[str, Any]:
    sim_full = 0
    decided_full = 0
    nao_sei_full = 0
    full_slots = 0

    for fg in method_struct["full_groups"]:
        fg_size = int(fg["size"])
        fg_descs = fg["descriptions"]
        if sum(int(d["count"]) for d in fg_descs) != fg_size:
            raise ValueError(f"Full-group description counts do not sum to size for {item_id}")
        full_slots += fg_size
        for d_entry in fg_descs:
            d_idx = int(d_entry["desc_index"])
            cnt = int(d_entry["count"])
            if cnt == 0:
                continue
            if d_idx == -1:
                decided_full += cnt
            else:
                par_id = desc_to_par[(item_id, d_idx)]
                r_val = answers[par_id]
                if r_val == "sim":
                    sim_full += cnt
                    decided_full += cnt
                elif r_val == "nao":
                    decided_full += cnt
                else:
                    nao_sei_full += cnt

    bg = method_struct.get("boundary_group")
    if bg is not None:
        s = int(bg["slots"])
        sampled_records = bg["sampled_records"]
        n_chosen = len(sampled_records)
        if s > 0 and n_chosen == 0:
            raise ValueError(f"Boundary group has slots={s} but zero sampled_records for {item_id}")
        bg_sim = 0
        bg_decided = 0
        bg_nao_sei = 0
        for rec in sampled_records:
            d_idx = int(rec["desc_index"])
            if d_idx == -1:
                bg_decided += 1
            else:
                par_id = desc_to_par[(item_id, d_idx)]
                r_val = answers[par_id]
                if r_val == "sim":
                    bg_sim += 1
                    bg_decided += 1
                elif r_val == "nao":
                    bg_decided += 1
                else:
                    bg_nao_sei += 1
        expected_sim = sim_full + s * (bg_sim / n_chosen)
        expected_decided = decided_full + s * (bg_decided / n_chosen)
        expected_nao_sei = nao_sei_full + s * (bg_nao_sei / n_chosen)
        total_slots = full_slots + s
        bg_sampled = bool(bg.get("sampled", False))
    else:
        expected_sim = float(sim_full)
        expected_decided = float(decided_full)
        expected_nao_sei = float(nao_sei_full)
        total_slots = full_slots
        bg_sampled = False

    p_at_10 = expected_sim / float(R1_CUTOFF)
    decided_p_at_10: float | None = (
        (expected_sim / expected_decided) if expected_decided > 0.0 else None
    )
    indecision_frac = (expected_nao_sei / total_slots) if total_slots > 0 else 0.0
    return {
        "p_at_10": p_at_10,
        "decided_p_at_10": decided_p_at_10,
        "expected_sim": expected_sim,
        "expected_decided": expected_decided,
        "expected_nao_sei": expected_nao_sei,
        "indecision_position_fraction": indecision_frac,
        "boundary_sampled": bg_sampled,
    }


def _compute_paired_contrast(
    fin_scores: Sequence[float],
    bm_scores: Sequence[float],
    *,
    n_bootstrap_resamples: int,
    n_permutation_resamples: int,
    seed: int,
) -> dict[str, Any]:
    if len(fin_scores) != len(bm_scores):
        raise ValueError("Paired method score sequences must match in length")
    if not fin_scores:
        return {
            "items_count": 0,
            "mean_fin": None,
            "mean_bm25": None,
            "diff_mean": None,
            "ci_95": None,
            "ci_90": None,
            "permutation_p_value": None,
            "acceptance": None,
        }

    mean_fin = sum(fin_scores) / len(fin_scores)
    mean_bm = sum(bm_scores) / len(bm_scores)
    diff_mean, ci95_l, ci95_u = bootstrap_paired_difference(
        fin_scores,
        bm_scores,
        alpha=0.05,
        n_resamples=n_bootstrap_resamples,
        seed=seed,
    )
    _d, ci90_l, ci90_u = bootstrap_paired_difference(
        fin_scores,
        bm_scores,
        alpha=0.10,
        n_resamples=n_bootstrap_resamples,
        seed=seed,
    )
    p_value = permutation_test_paired(
        fin_scores,
        bm_scores,
        n_resamples=n_permutation_resamples,
        seed=seed,
    )
    acceptance = evaluate_r1_acceptance(diff_mean, ci95_l, ci95_u, ci90_l, ci90_u)
    if ci95_u < 0.0:
        direction = "negative"
    elif ci95_l > 0.0:
        direction = "positive"
    else:
        direction = "indeterminate"
    return {
        "items_count": len(fin_scores),
        "mean_fin": mean_fin,
        "mean_bm25": mean_bm,
        "diff_mean": diff_mean,
        "ci_95": [ci95_l, ci95_u],
        "ci_90": [ci90_l, ci90_u],
        "permutation_p_value": p_value,
        "acceptance": {
            "outcome": acceptance["outcome"],
            "direction": direction,
            "diff_mean": acceptance["diff_mean"],
            "ci_95": list(acceptance["ci_95"]),
            "ci_90": list(acceptance["ci_90"]),
        },
    }


def _score_items_subset_for_judge(
    *,
    item_ids: Sequence[str],
    key_items: dict[str, dict[str, Any]],
    desc_to_par: dict[tuple[str, int], str],
    answers: dict[str, str],
    finalist: str,
    n_bootstrap_resamples: int,
    n_permutation_resamples: int,
    seed: int,
) -> dict[str, Any]:
    fin_scores: list[float] = []
    bm_scores: list[float] = []
    per_item: dict[str, dict[str, Any]] = {}
    corpus_lt_10 = 0

    for iid in item_ids:
        item_meta = key_items[iid]
        c_size = int(item_meta["corpus_size"])
        if c_size < R1_CUTOFF:
            corpus_lt_10 += 1
        fin_res = _score_item_method_position(
            item_id=iid,
            method_struct=item_meta["methods"][finalist],
            desc_to_par=desc_to_par,
            answers=answers,
        )
        bm_res = _score_item_method_position(
            item_id=iid,
            method_struct=item_meta["methods"]["bm25"],
            desc_to_par=desc_to_par,
            answers=answers,
        )
        fin_p = fin_res["p_at_10"]
        bm_p = bm_res["p_at_10"]
        fin_scores.append(fin_p)
        bm_scores.append(bm_p)
        per_item[iid] = {
            "item_code": item_meta.get("item_code", ""),
            "report_id": _extract_report_id(iid),
            "corpus_size": c_size,
            "finalist": fin_p,
            "bm25": bm_p,
            "diff": fin_p - bm_p,
            "_fin_detail": fin_res,
            "_bm_detail": bm_res,
        }

    stats = _compute_paired_contrast(
        fin_scores,
        bm_scores,
        n_bootstrap_resamples=n_bootstrap_resamples,
        n_permutation_resamples=n_permutation_resamples,
        seed=seed,
    )
    return {
        "items_count": len(item_ids),
        "corpus_lt_10_count": corpus_lt_10,
        "mean_p_at_10": {
            finalist: stats["mean_fin"],
            "bm25": stats["mean_bm25"],
        },
        "diff_mean": stats["diff_mean"],
        "ci_95": stats["ci_95"],
        "ci_90": stats["ci_90"],
        "permutation_p_value": stats["permutation_p_value"],
        "acceptance": stats["acceptance"],
        "per_item": per_item,
    }


def _compute_agreement_pair(
    *,
    judge_a_entry: dict[str, Any],
    judge_b_entry: dict[str, Any],
    pairs: dict[str, dict[str, Any]],
    key_items: dict[str, dict[str, Any]],
    desc_to_par: dict[tuple[str, int], str],
    finalist: str,
    excluded_pairs: Sequence[str] = (),
    n_bootstrap_resamples: int,
    n_permutation_resamples: int,
    seed: int,
) -> dict[str, Any]:
    ans_a: dict[str, str] = judge_a_entry["answers"]
    ans_b: dict[str, str] = judge_b_entry["answers"]
    excluded_set = set(excluded_pairs)
    excluded_sorted = sorted(excluded_set)
    raw_shared_pairs = set(ans_a.keys()) & set(ans_b.keys())
    overlap_items = sorted({pairs[pid]["item_id"] for pid in raw_shared_pairs})
    shared_pairs = sorted(raw_shared_pairs - excluded_set)
    if not shared_pairs:
        raise ValueError(
            f"Judges {judge_a_entry['judge']!r} and {judge_b_entry['judge']!r} have no "
            "overlapping judged pairs"
        )

    pairs_by_item: dict[str, list[str]] = {}
    for pid in shared_pairs:
        iid = pairs[pid]["item_id"]
        pairs_by_item.setdefault(iid, []).append(pid)
    shared_items = sorted(pairs_by_item.keys())

    all_a_3: list[str] = []
    all_b_3: list[str] = []
    all_a_2: list[str] = []
    all_b_2: list[str] = []
    item_mats_3: list[list[list[int]]] = []
    item_mats_2: list[list[list[int]]] = []

    for iid in shared_items:
        pids = pairs_by_item[iid]
        la_3 = [ans_a[pid] for pid in pids]
        lb_3 = [ans_b[pid] for pid in pids]
        la_2 = ["sim" if x == "sim" else "not_sim" for x in la_3]
        lb_2 = ["sim" if x == "sim" else "not_sim" for x in lb_3]
        all_a_3.extend(la_3)
        all_b_3.extend(lb_3)
        all_a_2.extend(la_2)
        all_b_2.extend(lb_2)
        _, _, mat3 = compute_cohens_kappa(la_3, lb_3, THREE_CATEGORIES)
        _, _, mat2 = compute_cohens_kappa(la_2, lb_2, BINARY_CATEGORIES)
        item_mats_3.append(mat3)
        item_mats_2.append(mat2)

    raw_3, kappa_3, mat_3 = compute_cohens_kappa(all_a_3, all_b_3, THREE_CATEGORIES)
    raw_3_ci, kappa_3_ci = _bootstrap_kappa_over_items(
        item_mats_3,
        alpha=0.05,
        n_resamples=n_bootstrap_resamples,
        seed=seed,
    )
    raw_2, kappa_2, mat_2 = compute_cohens_kappa(all_a_2, all_b_2, BINARY_CATEGORIES)
    raw_2_ci, kappa_2_ci = _bootstrap_kappa_over_items(
        item_mats_2,
        alpha=0.05,
        n_resamples=n_bootstrap_resamples,
        seed=seed,
    )

    overlap_p_at_10: dict[str, Any] = {}
    for entry in (judge_a_entry, judge_b_entry):
        # Only score P@10 on overlap items (before exclusions) where this judge answered all
        # pairs of the item in key["pairs"].
        full_item_set = sorted(
            iid
            for iid in overlap_items
            if all(
                pid in entry["answers"] for pid, pmeta in pairs.items() if pmeta["item_id"] == iid
            )
        )
        sub = _score_items_subset_for_judge(
            item_ids=full_item_set,
            key_items=key_items,
            desc_to_par=desc_to_par,
            answers=entry["answers"],
            finalist=finalist,
            n_bootstrap_resamples=n_bootstrap_resamples,
            n_permutation_resamples=n_permutation_resamples,
            seed=seed,
        )
        overlap_p_at_10[entry["judge"]] = {
            "items_count": sub["items_count"],
            "mean_p_at_10": sub["mean_p_at_10"],
            "diff_mean": sub["diff_mean"],
            "ci_95": sub["ci_95"],
            "ci_90": sub["ci_90"],
            "permutation_p_value": sub["permutation_p_value"],
        }

    missing_sample_pairs = {
        entry["judge"]: sorted(entry.get("missing_sample_pairs", []))
        for entry in (judge_a_entry, judge_b_entry)
        if entry["pool_scope"] == "sample"
    }

    return {
        "judge_a": judge_a_entry["judge"],
        "judge_b": judge_b_entry["judge"],
        "shared_pairs_count": len(shared_pairs),
        "shared_items_count": len(shared_items),
        "excluded_pairs": excluded_sorted,
        "missing_sample_pairs": missing_sample_pairs,
        "three_category": {
            "categories": list(THREE_CATEGORIES),
            "confusion_matrix": mat_3,
            "raw_agreement": raw_3,
            "raw_agreement_ci_95": list(raw_3_ci),
            "cohens_kappa": kappa_3,
            "cohens_kappa_ci_95": list(kappa_3_ci),
        },
        "binary_sim_vs_rest": {
            "categories": list(BINARY_CATEGORIES),
            "confusion_matrix": mat_2,
            "raw_agreement": raw_2,
            "raw_agreement_ci_95": list(raw_2_ci),
            "cohens_kappa": kappa_2,
            "cohens_kappa_ci_95": list(kappa_2_ci),
        },
        "overlap_p_at_10_by_judge": overlap_p_at_10,
    }


def score_judged_pool(
    *,
    key_path: Path | str,
    judgment_paths: Sequence[Path | str],
    output_path: Path | str | None = None,
    primary_judge: str | None = None,
    allow_missing_pool_hash: bool = False,
    allow_incomplete_sample: bool = False,
    exclude_agreement_pairs: Sequence[str] | None = None,
    n_bootstrap_resamples: int = 10000,
    n_permutation_resamples: int = 10000,
    seed: int = 42,
) -> dict[str, Any]:
    """Score blind R1 top-10 judgments against `chave-nao-abrir.json`."""
    if n_bootstrap_resamples <= 0:
        raise ValueError(f"n_bootstrap_resamples must be positive, got {n_bootstrap_resamples}")
    if n_permutation_resamples <= 0:
        raise ValueError(f"n_permutation_resamples must be positive, got {n_permutation_resamples}")

    k_path = Path(key_path)
    key_data, key_sha256 = _load_key(k_path)

    all_pair_ids = set(key_data["pairs"].keys())
    raw_excluded = [str(pid) for pid in (exclude_agreement_pairs or ())]
    unknown_excluded = sorted(set(raw_excluded) - all_pair_ids)
    if unknown_excluded:
        sample_unknown = ", ".join(unknown_excluded[:5])
        raise ValueError(
            f"Unknown pair ID(s) in exclude_agreement_pairs not in key: {sample_unknown}"
        )
    excluded_pairs_sorted = sorted(set(raw_excluded))

    loaded_judgments = _load_and_validate_judgments(
        judgment_paths,
        key_data=key_data,
        allow_missing_pool_hash=allow_missing_pool_hash,
        allow_incomplete_sample=allow_incomplete_sample,
    )

    full_judges = [j for j in loaded_judgments if j["pool_scope"] == "full"]
    if primary_judge is not None:
        matched = [j for j in full_judges if j["judge"] == primary_judge]
        if not matched:
            raise ValueError(
                f"--primary-judge {primary_judge!r} must name one of the full-pool judges: "
                f"{[j['judge'] for j in full_judges]}"
            )
        primary_entry = matched[0]
    elif len(full_judges) == 1:
        primary_entry = full_judges[0]
    else:
        raise ValueError(
            f"Multiple full-pool judges supplied ({[j['judge'] for j in full_judges]}); "
            "pass primary_judge / --primary-judge NAME to select the decisive judge."
        )

    key_items: dict[str, dict[str, Any]] = key_data["items"]
    pairs: dict[str, dict[str, Any]] = key_data["pairs"]
    finalist = str(key_data["finalist"])
    items_sorted = sorted(key_items.keys())

    desc_to_par: dict[tuple[str, int], str] = {}
    pairs_by_item: dict[str, list[str]] = {iid: [] for iid in items_sorted}
    for pid, pmeta in pairs.items():
        iid = str(pmeta["item_id"])
        d_idx = int(pmeta["desc_index"])
        key_tuple = (iid, d_idx)
        if key_tuple in desc_to_par:
            raise ValueError(f"Duplicate (item_id, desc_index) in key pairs: {key_tuple}")
        desc_to_par[key_tuple] = pid
        if iid in pairs_by_item:
            pairs_by_item[iid].append(pid)

    primary_ans: dict[str, str] = primary_entry["answers"]
    primary_sub = _score_items_subset_for_judge(
        item_ids=items_sorted,
        key_items=key_items,
        desc_to_par=desc_to_par,
        answers=primary_ans,
        finalist=finalist,
        n_bootstrap_resamples=n_bootstrap_resamples,
        n_permutation_resamples=n_permutation_resamples,
        seed=seed,
    )

    per_item_public: dict[str, dict[str, Any]] = {}
    fin_decided_all: list[float] = []
    bm_decided_all: list[float] = []
    fin_decided_paired: list[float] = []
    bm_decided_paired: list[float] = []
    excluded_all_nao_sei: list[str] = []
    fin_indec_fracs: list[float] = []
    bm_indec_fracs: list[float] = []

    bg_sampled_counts = {finalist: 0, "bm25": 0}
    items_with_bg_sampled = 0

    for iid in items_sorted:
        row = primary_sub["per_item"][iid]
        fin_det = row.pop("_fin_detail")
        bm_det = row.pop("_bm_detail")
        per_item_public[iid] = row

        if fin_det["boundary_sampled"]:
            bg_sampled_counts[finalist] += 1
        if bm_det["boundary_sampled"]:
            bg_sampled_counts["bm25"] += 1
        if fin_det["boundary_sampled"] or bm_det["boundary_sampled"]:
            items_with_bg_sampled += 1

        fin_indec_fracs.append(fin_det["indecision_position_fraction"])
        bm_indec_fracs.append(bm_det["indecision_position_fraction"])

        if fin_det["decided_p_at_10"] is not None:
            fin_decided_all.append(fin_det["decided_p_at_10"])
        if bm_det["decided_p_at_10"] is not None:
            bm_decided_all.append(bm_det["decided_p_at_10"])
        if fin_det["decided_p_at_10"] is not None and bm_det["decided_p_at_10"] is not None:
            fin_decided_paired.append(fin_det["decided_p_at_10"])
            bm_decided_paired.append(bm_det["decided_p_at_10"])
        else:
            excluded_all_nao_sei.append(iid)

    nsr_stats = _compute_paired_contrast(
        fin_decided_paired,
        bm_decided_paired,
        n_bootstrap_resamples=n_bootstrap_resamples,
        n_permutation_resamples=n_permutation_resamples,
        seed=seed,
    )
    nao_sei_removed_block = {
        "metric": "expected_p_at_10_over_decided_positions",
        "items_total": len(items_sorted),
        "evaluated_items_by_method": {
            finalist: len(fin_decided_all),
            "bm25": len(bm_decided_all),
        },
        "paired_items_count": len(fin_decided_paired),
        "excluded_all_nao_sei_items": excluded_all_nao_sei,
        "indecision_position_fraction": {
            finalist: (sum(fin_indec_fracs) / len(fin_indec_fracs)) if fin_indec_fracs else 0.0,
            "bm25": (sum(bm_indec_fracs) / len(bm_indec_fracs)) if bm_indec_fracs else 0.0,
        },
        "mean_p_at_10": {
            finalist: (sum(fin_decided_all) / len(fin_decided_all)) if fin_decided_all else None,
            "bm25": (sum(bm_decided_all) / len(bm_decided_all)) if bm_decided_all else None,
        },
        "diff_mean": nsr_stats["diff_mean"],
        "ci_95": nsr_stats["ci_95"],
        "ci_90": nsr_stats["ci_90"],
        "permutation_p_value": nsr_stats["permutation_p_value"],
        "acceptance": nsr_stats["acceptance"],
    }

    # Sensitivity 2: Precision by distinct description (as in audit)
    dd_all_paired_fin: list[float] = []
    dd_all_paired_bm: list[float] = []
    dd_dec_paired_fin: list[float] = []
    dd_dec_paired_bm: list[float] = []
    dd_all_fin_vals: list[float] = []
    dd_all_bm_vals: list[float] = []
    dd_dec_fin_vals: list[float] = []
    dd_dec_bm_vals: list[float] = []
    pooled_counts = {
        finalist: {"sim": 0, "nao": 0, "nao_sei": 0, "total": 0},
        "bm25": {"sim": 0, "nao": 0, "nao_sei": 0, "total": 0},
    }

    for iid in items_sorted:
        item_pids = pairs_by_item[iid]
        item_all: dict[str, float | None] = {}
        item_dec: dict[str, float | None] = {}
        for m_name in (finalist, "bm25"):
            m_pids = [pid for pid in item_pids if m_name in (pairs[pid].get("methods") or {})]
            c_sim = sum(1 for pid in m_pids if primary_ans[pid] == "sim")
            c_nao = sum(1 for pid in m_pids if primary_ans[pid] == "nao")
            c_ns = sum(1 for pid in m_pids if primary_ans[pid] == "nao_sei")
            c_tot = len(m_pids)
            c_dec = c_sim + c_nao
            pooled_counts[m_name]["sim"] += c_sim
            pooled_counts[m_name]["nao"] += c_nao
            pooled_counts[m_name]["nao_sei"] += c_ns
            pooled_counts[m_name]["total"] += c_tot
            item_all[m_name] = (c_sim / c_tot) if c_tot > 0 else None
            item_dec[m_name] = (c_sim / c_dec) if c_dec > 0 else None

        if item_all[finalist] is not None:
            dd_all_fin_vals.append(item_all[finalist])  # type: ignore[arg-type]
        if item_all["bm25"] is not None:
            dd_all_bm_vals.append(item_all["bm25"])  # type: ignore[arg-type]
        if item_all[finalist] is not None and item_all["bm25"] is not None:
            dd_all_paired_fin.append(item_all[finalist])  # type: ignore[arg-type]
            dd_all_paired_bm.append(item_all["bm25"])  # type: ignore[arg-type]

        if item_dec[finalist] is not None:
            dd_dec_fin_vals.append(item_dec[finalist])  # type: ignore[arg-type]
        if item_dec["bm25"] is not None:
            dd_dec_bm_vals.append(item_dec["bm25"])  # type: ignore[arg-type]
        if item_dec[finalist] is not None and item_dec["bm25"] is not None:
            dd_dec_paired_fin.append(item_dec[finalist])  # type: ignore[arg-type]
            dd_dec_paired_bm.append(item_dec["bm25"])  # type: ignore[arg-type]

    dd_all_stats = _compute_paired_contrast(
        dd_all_paired_fin,
        dd_all_paired_bm,
        n_bootstrap_resamples=n_bootstrap_resamples,
        n_permutation_resamples=n_permutation_resamples,
        seed=seed,
    )
    dd_dec_stats = _compute_paired_contrast(
        dd_dec_paired_fin,
        dd_dec_paired_bm,
        n_bootstrap_resamples=n_bootstrap_resamples,
        n_permutation_resamples=n_permutation_resamples,
        seed=seed,
    )
    audit_pooled: dict[str, dict[str, Any]] = {}
    for m_name in (finalist, "bm25"):
        pc = pooled_counts[m_name]
        dec_n = pc["sim"] + pc["nao"]
        audit_pooled[m_name] = {
            "total_pairs": pc["total"],
            "sim": pc["sim"],
            "nao": pc["nao"],
            "nao_sei": pc["nao_sei"],
            "precision_over_all": (pc["sim"] / pc["total"]) if pc["total"] > 0 else None,
            "precision_over_decided": (pc["sim"] / dec_n) if dec_n > 0 else None,
            "indecision_fraction": (pc["nao_sei"] / pc["total"]) if pc["total"] > 0 else None,
        }

    distinct_description_block = {
        "metric": "precision_over_distinct_judged_descriptions_per_item_and_method",
        "nao_sei_as_nao": {
            "evaluated_items_by_method": {
                finalist: len(dd_all_fin_vals),
                "bm25": len(dd_all_bm_vals),
            },
            "paired_items_count": len(dd_all_paired_fin),
            "mean_precision": {
                finalist: (sum(dd_all_fin_vals) / len(dd_all_fin_vals))
                if dd_all_fin_vals
                else None,
                "bm25": (sum(dd_all_bm_vals) / len(dd_all_bm_vals)) if dd_all_bm_vals else None,
            },
            "diff_mean": dd_all_stats["diff_mean"],
            "ci_95": dd_all_stats["ci_95"],
            "ci_90": dd_all_stats["ci_90"],
            "permutation_p_value": dd_all_stats["permutation_p_value"],
            "acceptance": dd_all_stats["acceptance"],
        },
        "nao_sei_removed": {
            "evaluated_items_by_method": {
                finalist: len(dd_dec_fin_vals),
                "bm25": len(dd_dec_bm_vals),
            },
            "paired_items_count": len(dd_dec_paired_fin),
            "mean_precision": {
                finalist: (sum(dd_dec_fin_vals) / len(dd_dec_fin_vals))
                if dd_dec_fin_vals
                else None,
                "bm25": (sum(dd_dec_bm_vals) / len(dd_dec_bm_vals)) if dd_dec_bm_vals else None,
            },
            "diff_mean": dd_dec_stats["diff_mean"],
            "ci_95": dd_dec_stats["ci_95"],
            "ci_90": dd_dec_stats["ci_90"],
            "permutation_p_value": dd_dec_stats["permutation_p_value"],
            "acceptance": dd_dec_stats["acceptance"],
        },
        "audit_pooled": audit_pooled,
    }

    # Sensitivity 3: Per quotation report
    items_by_report: dict[str, list[dict[str, Any]]] = {}
    for iid in items_sorted:
        row = per_item_public[iid]
        items_by_report.setdefault(row["report_id"], []).append(row)

    reports_out: dict[str, dict[str, Any]] = {}
    rep_fin_means: list[float] = []
    rep_bm_means: list[float] = []
    for rep_id in sorted(items_by_report):
        rows = items_by_report[rep_id]
        n_rep = len(rows)
        m_fin = sum(r["finalist"] for r in rows) / n_rep
        m_bm = sum(r["bm25"] for r in rows) / n_rep
        lt10_rep = sum(1 for r in rows if r["corpus_size"] < R1_CUTOFF)
        reports_out[rep_id] = {
            "items_count": n_rep,
            "corpus_lt_10_count": lt10_rep,
            "mean_p_at_10": {finalist: m_fin, "bm25": m_bm},
            "diff_mean": m_fin - m_bm,
        }
        rep_fin_means.append(m_fin)
        rep_bm_means.append(m_bm)

    rep_macro_stats = _compute_paired_contrast(
        rep_fin_means,
        rep_bm_means,
        n_bootstrap_resamples=n_bootstrap_resamples,
        n_permutation_resamples=n_permutation_resamples,
        seed=seed,
    )
    by_report_block = {
        "reports_count": len(reports_out),
        "macro_mean_p_at_10": {
            finalist: rep_macro_stats["mean_fin"],
            "bm25": rep_macro_stats["mean_bm25"],
        },
        "macro_diff_mean": rep_macro_stats["diff_mean"],
        "macro_ci_95": rep_macro_stats["ci_95"],
        "macro_ci_90": rep_macro_stats["ci_90"],
        "macro_permutation_p_value": rep_macro_stats["permutation_p_value"],
        "macro_acceptance": rep_macro_stats["acceptance"],
        "reports": reports_out,
    }

    # Diagnostics: answer counts & control (labelled) pairs on primary judge
    ans_counts = {"sim": 0, "nao": 0, "nao_sei": 0}
    ctrl_counts = {"sim": 0, "nao": 0, "nao_sei": 0}
    for pid, r_val in primary_ans.items():
        ans_counts[r_val] += 1
        if pairs[pid].get("labelled"):
            ctrl_counts[r_val] += 1
    ctrl_total = sum(ctrl_counts.values())
    ctrl_decided = ctrl_counts["sim"] + ctrl_counts["nao"]

    # Multiple full judges (if >1 full judge supplied)
    per_full_judge: dict[str, Any] = {}
    for entry in full_judges:
        sub = (
            primary_sub
            if entry["judge"] == primary_entry["judge"]
            else _score_items_subset_for_judge(
                item_ids=items_sorted,
                key_items=key_items,
                desc_to_par=desc_to_par,
                answers=entry["answers"],
                finalist=finalist,
                n_bootstrap_resamples=n_bootstrap_resamples,
                n_permutation_resamples=n_permutation_resamples,
                seed=seed,
            )
        )
        per_full_judge[entry["judge"]] = {
            "items_count": sub["items_count"],
            "mean_p_at_10": sub["mean_p_at_10"],
            "diff_mean": sub["diff_mean"],
            "ci_95": sub["ci_95"],
            "ci_90": sub["ci_90"],
            "permutation_p_value": sub["permutation_p_value"],
            "acceptance": sub["acceptance"],
        }

    # Sample P@10 under each judge (skipping items where a judge left any pair blank)
    sample_block: dict[str, Any] | None = None
    sample_meta = key_data.get("sample")
    if isinstance(sample_meta, dict) and sample_meta.get("item_ids"):
        sample_item_ids = [str(iid) for iid in sample_meta["item_ids"]]
        sample_judges_out: dict[str, Any] = {}
        for entry in loaded_judgments:
            judge_sample_items = [
                iid
                for iid in sample_item_ids
                if all(pid in entry["answers"] for pid in pairs_by_item.get(iid, []))
            ]
            sub = _score_items_subset_for_judge(
                item_ids=judge_sample_items,
                key_items=key_items,
                desc_to_par=desc_to_par,
                answers=entry["answers"],
                finalist=finalist,
                n_bootstrap_resamples=n_bootstrap_resamples,
                n_permutation_resamples=n_permutation_resamples,
                seed=seed,
            )
            sample_judges_out[entry["judge"]] = {
                "items_count": sub["items_count"],
                "omitted_items_count": len(sample_item_ids) - sub["items_count"],
                "mean_p_at_10": sub["mean_p_at_10"],
                "diff_mean": sub["diff_mean"],
                "ci_95": sub["ci_95"],
                "ci_90": sub["ci_90"],
                "permutation_p_value": sub["permutation_p_value"],
                "acceptance": sub["acceptance"],
            }
        sample_block = {
            "sample_items_count": len(sample_item_ids),
            "sample_pairs_count": int(sample_meta.get("pairs_count", 0)),
            "judges": sample_judges_out,
        }

    # Pairwise inter-judge agreement
    agreements: list[dict[str, Any]] = []
    for i in range(len(loaded_judgments)):
        for j in range(i + 1, len(loaded_judgments)):
            agreements.append(
                _compute_agreement_pair(
                    judge_a_entry=loaded_judgments[i],
                    judge_b_entry=loaded_judgments[j],
                    pairs=pairs,
                    key_items=key_items,
                    desc_to_par=desc_to_par,
                    finalist=finalist,
                    excluded_pairs=excluded_pairs_sorted,
                    n_bootstrap_resamples=n_bootstrap_resamples,
                    n_permutation_resamples=n_permutation_resamples,
                    seed=seed,
                )
            )

    empty_desc_block = key_data.get("empty_descriptions") or {}
    result: dict[str, Any] = {
        "schema_version": 1,
        "rehearsal": bool(key_data["rehearsal"]),
        "split": str(key_data.get("split", "")),
        "split_hash": str(key_data.get("split_hash", "")),
        "finalist": finalist,
        "methods": list(key_data["methods"]),
        "primary_judge": primary_entry["judge"],
        "constants": {
            "cutoff": R1_CUTOFF,
            "n_bootstrap_resamples": n_bootstrap_resamples,
            "n_permutation_resamples": n_permutation_resamples,
            "seed": seed,
            "c11_accept_ci95_lower": 0.05,
            "c11_tie_ci90_bound": 0.08,
            "allow_incomplete_sample": bool(allow_incomplete_sample),
            "exclude_agreement_pairs": excluded_pairs_sorted,
        },
        "pool_provenance": {
            "rehearsal": bool(key_data["rehearsal"]),
            "split": str(key_data.get("split", "")),
            "split_hash": str(key_data.get("split_hash", "")),
            "key_sha256": key_sha256,
            "key_file": k_path.name,
            "key_provenance": dict(key_data.get("provenance") or {}),
            "judgments_origin": [
                {
                    "judge": entry["judge"],
                    "file": entry["file"],
                    "rehearsal": entry["rehearsal"],
                    "pool_sha256": entry["pool_sha256"],
                    "pool_scope": entry["pool_scope"],
                    "origin_source": entry["origin_source"],
                    "exported_at": entry["exported_at"],
                    "pairs_judged_count": len(entry["answers"]),
                    "items_judged_count": len(entry["answered_items"]),
                }
                for entry in loaded_judgments
            ],
        },
        "pool_diagnostics": {
            "items_count": len(items_sorted),
            "pairs_count": len(pairs),
            "corpus_lt_10_count": primary_sub["corpus_lt_10_count"],
            "empty_descriptions_total_records": int(
                empty_desc_block.get("total_excluded_records", 0)
            ),
            "boundary_groups_sampled_by_method": bg_sampled_counts,
            "items_with_any_boundary_sampling": items_with_bg_sampled,
            "answer_counts_primary": ans_counts,
            "control_labelled_primary": {
                "pairs_count": ctrl_total,
                "sim": ctrl_counts["sim"],
                "nao": ctrl_counts["nao"],
                "nao_sei": ctrl_counts["nao_sei"],
                "sim_over_all": (ctrl_counts["sim"] / ctrl_total) if ctrl_total > 0 else None,
                "sim_over_decided": (ctrl_counts["sim"] / ctrl_decided)
                if ctrl_decided > 0
                else None,
            },
        },
        "decisive": {
            "judge": primary_entry["judge"],
            "metric": "expected_p_at_10_by_position",
            "nao_sei_policy": "counts_as_nao",
            "items_count": primary_sub["items_count"],
            "mean_p_at_10": primary_sub["mean_p_at_10"],
            "diff_mean": primary_sub["diff_mean"],
            "ci_95": primary_sub["ci_95"],
            "ci_90": primary_sub["ci_90"],
            "permutation_p_value": primary_sub["permutation_p_value"],
            "acceptance": primary_sub["acceptance"],
            "per_item": per_item_public,
        },
        "sensitivity": {
            "nao_sei_removed": nao_sei_removed_block,
            "distinct_description": distinct_description_block,
            "by_report": by_report_block,
        },
        "per_full_judge": per_full_judge,
        "sample_by_judge": sample_block,
        "agreement": agreements,
    }

    if output_path is not None:
        _atomic_write_json(Path(output_path), result)

    return result
