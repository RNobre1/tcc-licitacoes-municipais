"""Benchmark harness, evaluation metrics and paired statistical tests."""

import hashlib
import json
import math
import random
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import numpy as np
from django.db.models import QuerySet

from evaluation.battery.price_index import price_log_distance
from ingestion.units import normalize_unit
from pricing.ranking import compute_proximity
from semantic_index.embedding import EmbeddingModel

ALLOWED_MODALITIES = (6, 7, 8)


def compose_query_text(
    short_description: str | None,
    description: str | None,
) -> str:
    """Compose evaluation query_text from item short_description and specification.

    Prepend short_description to description separated by a single space when
    short_description is non-empty and not already contained in description
    (case-insensitive).
    """
    item_name = "" if short_description is None else str(short_description).strip()
    specification = "" if description is None else str(description).strip()
    if not item_name:
        return specification
    if not specification:
        return item_name
    if item_name.lower() in specification.lower():
        return specification
    return f"{item_name} {specification}"


def _normalized_candidate_unit(doc: Any) -> str:
    if isinstance(doc, dict):
        norm = doc.get("unit_normalized")
        if norm:
            return str(norm)
        return normalize_unit(doc.get("unit", "UNIDADE"))
    norm = getattr(doc, "unit_normalized", "")
    if norm:
        return str(norm)
    return normalize_unit(getattr(doc, "unit", "UNIDADE"))


def check_collection_coverage(
    model: EmbeddingModel,
    candidate_ids: Sequence[Any],
    client: Any = None,
    batch_size: int = 500,
) -> dict[str, Any]:
    """Count how many C(q) PublicItem IDs exist in the model's Qdrant collection."""
    from semantic_index import get_qdrant_client
    from semantic_index.embedding import collection_name_for_model

    qdrant_client = client if client is not None else get_qdrant_client()
    collection_name = collection_name_for_model(model)

    if not qdrant_client.collection_exists(collection_name):
        raise ValueError(f"Semantic index collection '{collection_name}' does not exist")

    unique_ids = sorted({int(pk) for pk in candidate_ids})
    unique_id_set = set(unique_ids)
    present_ids: set[int] = set()

    for start in range(0, len(unique_ids), batch_size):
        batch = unique_ids[start : start + batch_size]
        records = qdrant_client.retrieve(
            collection_name=collection_name,
            ids=batch,
            with_payload=False,
            with_vectors=False,
        )
        for record in records:
            record_id = int(record.id)
            if record_id in unique_id_set:
                present_ids.add(record_id)

    expected_count = len(unique_ids)
    present_count = len(present_ids)
    missing_count = expected_count - present_count
    coverage_ratio = (present_count / expected_count) if expected_count else 1.0

    return {
        "collection": collection_name,
        "expected_count": expected_count,
        "present_count": present_count,
        "missing_count": missing_count,
        "coverage_ratio": coverage_ratio,
    }


def compute_recall_at_k(ranked_ids: Sequence[Any], ground_truth_ids: set[Any], k: int) -> float:
    """Compute Recall@k for a single item.

    If ground_truth_ids is empty, returns 0.0.
    """
    if not ground_truth_ids or k <= 0:
        return 0.0

    top_k = set(ranked_ids[:k])
    hits = len(top_k.intersection(ground_truth_ids))
    return hits / len(ground_truth_ids)


def compute_success_at_k(ranked_ids: Sequence[Any], ground_truth_ids: set[Any], k: int) -> float:
    """Compute Success@k (1.0 if at least one ground truth item is in top k, else 0.0).

    Descriptive metric only.
    """
    if not ground_truth_ids or k <= 0:
        return 0.0

    top_k = set(ranked_ids[:k])
    return 1.0 if bool(top_k.intersection(ground_truth_ids)) else 0.0


def compute_mrr_at_k(ranked_ids: Sequence[Any], ground_truth_ids: set[Any], k: int = 20) -> float:
    """Compute MRR@k (reciprocal rank of first relevant item in top k).

    If no relevant item is found in top k, returns 0.0.
    """
    if not ground_truth_ids or k <= 0:
        return 0.0

    for rank, item_id in enumerate(ranked_ids[:k], start=1):
        if item_id in ground_truth_ids:
            return 1.0 / rank

    return 0.0


def _extract_doc_id(doc: Any) -> Any:
    if isinstance(doc, dict):
        return doc.get("id")
    if hasattr(doc, "id"):
        return doc.id
    if hasattr(doc, "pk"):
        return doc.pk
    return doc


def group_tied_scored_ids(
    ranked_scored: Sequence[tuple[Any, Any]],
) -> list[tuple[float, list[Any]]]:
    """Group a full (doc_or_id, score) sequence into exact-score tie groups descending."""
    if not ranked_scored:
        return []

    ordered = sorted(
        ((_extract_doc_id(doc), float(score)) for doc, score in ranked_scored),
        key=lambda pair: (-pair[1], pair[0]),
    )
    groups: list[tuple[float, list[Any]]] = []
    current_score = ordered[0][1]
    current_ids: list[Any] = [ordered[0][0]]
    for doc_id, score in ordered[1:]:
        if score == current_score:
            current_ids.append(doc_id)
        else:
            groups.append((current_score, current_ids))
            current_score = score
            current_ids = [doc_id]
    groups.append((current_score, current_ids))
    return groups


def _group_counts_from_ranked_scored(
    ranked_scored: Sequence[tuple[Any, Any]],
    ground_truth_ids: set[Any],
) -> list[tuple[int, int]]:
    groups = group_tied_scored_ids(ranked_scored)
    return [
        (len(group_ids), sum(1 for doc_id in group_ids if doc_id in ground_truth_ids))
        for _score, group_ids in groups
    ]


def compute_expected_recall_at_k_from_groups(
    group_counts: Iterable[tuple[int, int]],
    total_relevant: int,
    k: int,
) -> float:
    """Compute exact expected Recall@k from descending (group_size, relevant_in_group) pairs."""
    if total_relevant <= 0 or k <= 0:
        return 0.0

    expected_hits = 0.0
    offset = 0
    for m, r in group_counts:
        if offset >= k:
            break
        if offset + m <= k:
            expected_hits += float(r)
        else:
            t = k - offset
            expected_hits += r * (t / m)
        offset += m
    return expected_hits / total_relevant


def compute_expected_recall_at_k(
    ranked_scored: Sequence[tuple[Any, Any]],
    ground_truth_ids: set[Any],
    k: int,
) -> float:
    """Compute exact expected Recall@k over uniform random orderings within tied groups."""
    if not ground_truth_ids or k <= 0 or not ranked_scored:
        return 0.0

    group_counts = _group_counts_from_ranked_scored(ranked_scored, ground_truth_ids)
    return compute_expected_recall_at_k_from_groups(group_counts, len(ground_truth_ids), k)


def compute_expected_success_at_k_from_groups(
    group_counts: Iterable[tuple[int, int]],
    total_relevant: int,
    k: int,
) -> float:
    """Compute exact expected Success@k from descending (group_size, relevant_in_group) pairs."""
    if total_relevant <= 0 or k <= 0:
        return 0.0

    offset = 0
    for m, r in group_counts:
        if offset >= k:
            break
        if r > 0:
            if offset + m <= k:
                return 1.0
            t = k - offset
            if r > m - t:
                return 1.0
            prob_no_hit = 1.0
            for i in range(t):
                prob_no_hit *= (m - r - i) / (m - i)
            return 1.0 - prob_no_hit
        offset += m
    return 0.0


def compute_expected_success_at_k(
    ranked_scored: Sequence[tuple[Any, Any]],
    ground_truth_ids: set[Any],
    k: int,
) -> float:
    """Compute exact expected Success@k over uniform random orderings within tied groups."""
    if not ground_truth_ids or k <= 0 or not ranked_scored:
        return 0.0

    group_counts = _group_counts_from_ranked_scored(ranked_scored, ground_truth_ids)
    return compute_expected_success_at_k_from_groups(group_counts, len(ground_truth_ids), k)


def compute_expected_mrr_at_k_from_groups(
    group_counts: Iterable[tuple[int, int]],
    total_relevant: int,
    k: int = 20,
) -> float:
    """Compute exact expected MRR@k from descending (group_size, relevant_in_group) pairs."""
    if total_relevant <= 0 or k <= 0:
        return 0.0

    offset = 0
    for m, r in group_counts:
        if offset >= k:
            break
        if r > 0:
            t = min(k - offset, m)
            max_j = min(t, m - r + 1)
            expected_rr = 0.0
            prob_first_at_j = r / m
            for j in range(1, max_j + 1):
                expected_rr += prob_first_at_j / (offset + j)
                if j < max_j:
                    prob_first_at_j *= (m - r - (j - 1)) / (m - j)
            return expected_rr
        offset += m
    return 0.0


def compute_expected_mrr_at_k(
    ranked_scored: Sequence[tuple[Any, Any]],
    ground_truth_ids: set[Any],
    k: int = 20,
) -> float:
    """Compute exact expected MRR@k over uniform random orderings within tied groups."""
    if not ground_truth_ids or k <= 0 or not ranked_scored:
        return 0.0

    group_counts = _group_counts_from_ranked_scored(ranked_scored, ground_truth_ids)
    return compute_expected_mrr_at_k_from_groups(group_counts, len(ground_truth_ids), k)


def shuffle_tied_groups(
    ranked_scored: Sequence[tuple[Any, Any]],
    rng: random.Random,
) -> list[tuple[Any, float]]:
    """Shuffle item order strictly within each exact-score tie group."""
    if not ranked_scored:
        return []

    ordered = sorted(
        ((doc, float(score)) for doc, score in ranked_scored),
        key=lambda pair: (-pair[1], _extract_doc_id(pair[0])),
    )
    result: list[tuple[Any, float]] = []
    idx = 0
    n = len(ordered)
    while idx < n:
        end = idx + 1
        current_score = ordered[idx][1]
        while end < n and ordered[end][1] == current_score:
            end += 1
        group = ordered[idx:end]
        if len(group) > 1:
            rng.shuffle(group)
        result.extend(group)
        idx = end
    return result


def compute_tie_sensitivity_from_groups(
    group_counts: Iterable[tuple[int, int]],
    total_relevant: int,
    top_n: int = 20,
) -> dict[str, bool]:
    """Return tie-sensitivity flags from descending (group_size, relevant_in_group) pairs."""
    recall_sensitive = False
    mrr_sensitive = False
    r2_pool_sensitive = False
    found_first_rel_in_20 = False
    limit = max(20, top_n)

    offset = 0
    for m, raw_r in group_counts:
        if offset >= limit:
            break
        r = raw_r if total_relevant > 0 else 0

        if offset < 10 < offset + m and 0 < r < m:
            recall_sensitive = True

        if not found_first_rel_in_20 and offset < 20 and r > 0:
            found_first_rel_in_20 = True
            if m > 1 and r < m:
                mrr_sensitive = True

        if offset < top_n < offset + m:
            r2_pool_sensitive = True

        offset += m

    return {
        "recall_at_10": recall_sensitive,
        "mrr_at_20": mrr_sensitive,
        "r2_pool": r2_pool_sensitive,
    }


def compute_tie_sensitivity(
    ranked_scored: Sequence[tuple[Any, Any]],
    ground_truth_ids: set[Any],
    top_n: int = 20,
) -> dict[str, bool]:
    """Return tie-sensitivity flags for Recall@10, MRR@20, and R2 screening pool."""
    if not ranked_scored:
        return {"recall_at_10": False, "mrr_at_20": False, "r2_pool": False}

    group_counts = _group_counts_from_ranked_scored(ranked_scored, ground_truth_ids)
    return compute_tie_sensitivity_from_groups(group_counts, len(ground_truth_ids), top_n=top_n)


def bootstrap_paired_difference(
    scores_a: Sequence[float],
    scores_b: Sequence[float],
    alpha: float = 0.05,
    n_resamples: int = 10000,
    seed: int = 42,
) -> tuple[float, float, float]:
    """Percentile bootstrap over items for paired difference (A - B).

    Returns (mean_diff, ci_lower, ci_upper) at (1 - alpha) confidence.
    """
    if len(scores_a) != len(scores_b):
        raise ValueError("scores_a and scores_b must have the same length")
    n = len(scores_a)
    if n == 0:
        return 0.0, 0.0, 0.0

    diffs = [a - b for a, b in zip(scores_a, scores_b, strict=False)]
    mean_diff = sum(diffs) / n

    rng = random.Random(seed)
    bootstrap_means: list[float] = []

    for _ in range(n_resamples):
        sample = [diffs[rng.randrange(n)] for _ in range(n)]
        bootstrap_means.append(sum(sample) / n)

    bootstrap_means.sort()
    lower_idx = int((alpha / 2.0) * n_resamples)
    upper_idx = int((1.0 - alpha / 2.0) * n_resamples)
    upper_idx = min(upper_idx, n_resamples - 1)

    ci_lower = bootstrap_means[lower_idx]
    ci_upper = bootstrap_means[upper_idx]

    return mean_diff, ci_lower, ci_upper


def permutation_test_paired(
    scores_a: Sequence[float],
    scores_b: Sequence[float],
    n_resamples: int = 10000,
    seed: int = 42,
) -> float:
    """Two-sided paired permutation test on difference of means."""
    if len(scores_a) != len(scores_b):
        raise ValueError("scores_a and scores_b must have the same length")
    n = len(scores_a)
    if n == 0:
        return 1.0

    diffs = [a - b for a, b in zip(scores_a, scores_b, strict=False)]
    obs_diff = abs(sum(diffs) / n)

    rng = random.Random(seed)
    extreme_count = 0

    for _ in range(n_resamples):
        perm_diff = sum(d if rng.random() < 0.5 else -d for d in diffs) / n
        if abs(perm_diff) >= obs_diff:
            extreme_count += 1

    return (extreme_count + 1) / (n_resamples + 1)


@dataclass(frozen=True)
class DatasetSplit:
    tuning_items: tuple[str, ...]
    measurement_items: tuple[str, ...]
    sha256_hash: str


def _compute_split_hash(tuning_items: Sequence[str], measurement_items: Sequence[str]) -> str:
    content = json.dumps(
        {
            "tuning_items": list(tuning_items),
            "measurement_items": list(measurement_items),
        },
        sort_keys=True,
    )
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def create_dataset_split(
    items: Sequence[dict[str, Any]],
    tuning_fraction: float = 0.4,
    seed: int = 42,
) -> DatasetSplit:
    """Stratified split by report_id and item_kind with fixed seed."""
    groups: dict[tuple[str, str], list[str]] = {}
    for it in items:
        rep = str(it.get("report_id", ""))
        kind = str(it.get("item_kind", ""))
        item_id = str(it.get("item_id", ""))
        groups.setdefault((rep, kind), []).append(item_id)

    rng = random.Random(seed)
    tuning_list: list[str] = []
    measurement_list: list[str] = []

    for key in sorted(groups.keys()):
        item_ids = list(groups[key])
        item_ids.sort()
        rng.shuffle(item_ids)

        n_tune = int(round(len(item_ids) * tuning_fraction))
        tuning_list.extend(item_ids[:n_tune])
        measurement_list.extend(item_ids[n_tune:])

    tuning_list.sort()
    measurement_list.sort()

    sha256_hash = _compute_split_hash(tuning_list, measurement_list)

    return DatasetSplit(
        tuning_items=tuple(tuning_list),
        measurement_items=tuple(measurement_list),
        sha256_hash=sha256_hash,
    )


def verify_split_hash(
    tuning_items: Sequence[str],
    measurement_items: Sequence[str],
    expected_hash: str,
) -> bool:
    """Verify SHA-256 hash of dataset split items."""
    computed = _compute_split_hash(tuning_items, measurement_items)
    return computed == expected_hash


def check_thresholds_note_guard(
    note_path: Path | str,
    split_hash: str | None = None,
    repo_root: Path | None = None,
    tuning_output_hash: str | None = None,
) -> str:
    """Check that thresholds decision note exists, is valid, and matches pinned hashes.

    Requirements:
    1. Regular file, not a directory.
    2. Resides strictly under repo's TCC/decisões/ (no symlink escape).
    3. Not empty.
    4. Has status: aceita.
    5. If split_hash provided, hash is present in the note.
    6. If tuning_output_hash provided, 'resumo SHA-256 do ajuste `<sha256>`' matches it.
    """
    path = Path(note_path).resolve()
    if not path.exists():
        raise ValueError(f"Thresholds note file does not exist: {note_path}")
    if not path.is_file():
        raise ValueError(f"Thresholds note must be a regular file, not a directory: {note_path}")

    import re

    from django.conf import settings

    root = (repo_root or Path(settings.BASE_DIR).parent).resolve()
    decisoes_dir = (root / "TCC" / "decisões").resolve()

    try:
        path.relative_to(decisoes_dir)
    except ValueError:
        raise ValueError(
            f"Thresholds note must reside under repository's TCC/decisões/: {note_path}"
        ) from None

    content = path.read_text(encoding="utf-8")
    if not content.strip():
        raise ValueError(f"Thresholds note is empty: {note_path}")

    if not re.search(r"^status:\s*aceita\s*$", content, re.MULTILINE | re.IGNORECASE):
        raise ValueError(f"Thresholds note must have 'status: aceita': {note_path}")

    if split_hash is not None and split_hash.lower() not in content.lower():
        raise ValueError(
            f"Split SHA-256 hash {split_hash} was not found recorded in decision note: {note_path}"
        )

    if tuning_output_hash is not None:
        tuning_matches = re.findall(
            r"resumo\s+SHA-256\s+do\s+ajuste\s*:?\s*`?([0-9a-f]{64})`?",
            content,
            re.IGNORECASE,
        )
        if not tuning_matches:
            raise ValueError(
                "Tuning output SHA-256 line ('resumo SHA-256 do ajuste `<sha256>`') was not "
                f"found recorded in decision note: {note_path}"
            )
        expected_tuning_hash = tuning_output_hash.lower()
        mismatched = [
            match.lower() for match in tuning_matches if match.lower() != expected_tuning_hash
        ]
        if mismatched:
            raise ValueError(
                f"All 'resumo SHA-256 do ajuste' lines in decision note {note_path} must match "
                f"expected {expected_tuning_hash}; found mismatching hash(es): "
                f"{', '.join(mismatched)}"
            )

    return content


@dataclass(frozen=True)
class PriceCandidateSim:
    id: int
    price: Decimal
    similarity: float
    unit: str = "UNIDADE"


@dataclass(slots=True)
class _MutablePriceCandidate:
    id: int
    price: Decimal
    similarity: float
    unit: str = "UNIDADE"
    proximity_defined: bool = False


R2_SIGMAS: tuple[float, ...] = (0.0, 0.1, 0.25, 0.5, 1.0)


@dataclass(frozen=True, slots=True)
class R2FinalistCandidate:
    id: Any
    price: Decimal | None
    unit: str = "unidade"


@dataclass(frozen=True, slots=True, weakref_slot=True)
class R2PrefixGroup:
    score: float
    ids: np.ndarray | Sequence[Any]
    prices: np.ndarray | Sequence[Decimal | float | None]
    units: np.ndarray | Sequence[Any]
    unit_vocab: Sequence[str] = ()


@dataclass(frozen=True, slots=True)
class R2ItemResult:
    is_easy: bool
    system_r10: dict[float, float]
    price_only_r10: dict[float, float]
    no_anchor_r10: float
    proximity_defined_fraction: float | None


def _default_rank_rf23(
    candidates: Sequence[Any],
    anchor: Decimal | float | None = None,
    unit: str = "UNIDADE",
) -> list[Any]:
    from pricing.ranking import rank_candidates

    expected_price = Decimal(str(anchor)) if anchor is not None else None
    return rank_candidates(
        candidates,
        expected_price=expected_price,
        item_unit=normalize_unit(unit),
    )


def build_in_memory_price_only_group_provider(
    candidates: Sequence[Any],
    ground_truth_ids: set[Any],
    *,
    k: int = 10,
) -> Callable[[float], list[tuple[int, int]]]:
    """Build an in-memory price-only tie-group provider over C(q) candidates."""
    scored_items: list[tuple[float | None, int]] = []
    for candidate in candidates:
        c_id = _extract_doc_id(candidate)
        p = getattr(candidate, "price", None)
        p_val = float(p) if p is not None else 0.0
        finite_pos = p_val if p_val > 0 and math.isfinite(p_val) else None
        scored_items.append((finite_pos, 1 if c_id in ground_truth_ids else 0))

    def _provider(anchor: float) -> list[tuple[int, int]]:
        anchor_f = float(anchor)
        if not math.isfinite(anchor_f) or anchor_f <= 0:
            raise ValueError("Anchor price must be positive")
        distances = [
            (
                price_log_distance(p_val, anchor_f) if p_val is not None else float("inf"),
                is_rel,
            )
            for p_val, is_rel in scored_items
        ]
        distances.sort(key=lambda pair: pair[0])

        groups: list[tuple[int, int]] = []
        offset = 0
        idx = 0
        n = len(distances)
        while idx < n and offset < k:
            cur_dist = distances[idx][0]
            end = idx + 1
            rel_sum = distances[idx][1]
            while end < n and distances[end][0] == cur_dist:
                rel_sum += distances[end][1]
                end += 1
            group_size = end - idx
            groups.append((group_size, rel_sum))
            offset += group_size
            idx = end
        return groups

    return _provider


def evaluate_item_r2(
    *,
    item_id: str,
    chosen_prices: Sequence[Decimal | float],
    item_unit: str | None,
    ground_truth_ids: set[Any],
    finalist_score_groups: Sequence[R2PrefixGroup | tuple[float, Sequence[R2FinalistCandidate]]],
    price_only_group_provider: Callable[[float], list[tuple[int, int]]] | None = None,
    precomputed_po: tuple[bool, dict[float, float]] | None = None,
    sigmas: Sequence[float] = R2_SIGMAS,
    n_noise_draws: int = 200,
    seed: int = 42,
    top_n: int = 20,
    rank_rf23_fn: Callable[..., list[Any]] | None = None,
) -> R2ItemResult:
    """Shared per-item R2 core used by both BenchmarkOrchestrator and national runner."""
    if n_noise_draws <= 0:
        raise ValueError(f"n_noise_draws must be positive, got {n_noise_draws}")
    if precomputed_po is None and price_only_group_provider is None:
        raise ValueError("Either price_only_group_provider or precomputed_po must be provided")
    valid_prices = _positive_float_prices(chosen_prices, skip_none=True)
    if not valid_prices:
        raise ValueError(f"Item {item_id} has no positive chosen price for R2 anchor")

    sigma_list = [float(s) for s in sigmas]
    norm_unit = normalize_unit(item_unit)
    active_rank_rf23 = rank_rf23_fn if rank_rf23_fn is not None else _default_rank_rf23

    anchors_by_sigma = generate_anchor_prices(
        valid_prices,
        sigmas=sigma_list,
        n_draws=n_noise_draws,
        seed=seed,
        item_id=item_id,
    )

    total_relevant = len(ground_truth_ids)
    if precomputed_po is not None:
        is_easy, precomputed_po_means = precomputed_po
    else:
        assert price_only_group_provider is not None
        geo_anchor = compute_geometric_mean_anchor(valid_prices)
        geo_groups = price_only_group_provider(geo_anchor)
        is_easy = compute_expected_success_at_k_from_groups(geo_groups, total_relevant, k=10) > 0.0
        precomputed_po_means = {}

    prefix_groups: list[R2PrefixGroup | tuple[float, list[R2FinalistCandidate]]] = []
    prefix_count = 0
    for group in finalist_score_groups:
        if prefix_count >= top_n:
            break
        if isinstance(group, R2PrefixGroup):
            g_len = len(group.ids)
            if g_len == 0:
                continue
            prefix_groups.append(group)
            prefix_count += g_len
        else:
            g_score, g_members = group
            sorted_members = sorted(g_members, key=lambda c: c.id)
            prefix_groups.append((float(g_score), sorted_members))
            prefix_count += len(sorted_members)

    sys_candidate_pool: dict[Any, _MutablePriceCandidate] = {}
    tie_rng = random.Random(derive_item_seed(seed, f"tie:{item_id}"))
    sys_recalls_by_sigma: dict[float, list[float]] = {s: [] for s in sigma_list}
    no_anchor_recalls: list[float] = []
    draw_prox_fractions: list[float] = []
    po_recalls_by_sigma: dict[float, list[float]] = (
        {s: [] for s in sigma_list} if precomputed_po is None else {}
    )

    for draw_idx in range(n_noise_draws):
        selected_top: list[tuple[R2PrefixGroup | list[R2FinalistCandidate], float, int]] = []
        for grp in prefix_groups:
            if len(selected_top) >= top_n:
                break
            if isinstance(grp, R2PrefixGroup):
                g_score = grp.score
                g_len = len(grp.ids)
                container: R2PrefixGroup | list[R2FinalistCandidate] = grp
            else:
                g_score, g_members = grp
                g_len = len(g_members)
                container = g_members
            needed = top_n - len(selected_top)
            if g_len <= needed:
                picked_indices = list(range(g_len))
                tie_rng.shuffle(picked_indices)
            else:
                picked_indices = tie_rng.sample(range(g_len), needed)
            for pos in picked_indices:
                selected_top.append((container, g_score, pos))

        sys_ranks = list(range(len(selected_top)))
        tie_rng.shuffle(sys_ranks)
        sys_draw_candidates: list[_MutablePriceCandidate] = []
        sys_id_map: list[Any] = [None] * len(selected_top)
        defined_count = 0
        for rank_pos, (container, score, pos) in zip(sys_ranks, selected_top, strict=True):
            if isinstance(container, R2PrefixGroup):
                raw_id = container.ids[pos]
                member_id = int(raw_id) if isinstance(raw_id, np.integer) else raw_id
                raw_price = container.prices[pos]
                raw_unit = container.units[pos]
                member_unit = (
                    container.unit_vocab[int(raw_unit)] if container.unit_vocab else str(raw_unit)
                )
            else:
                member = container[pos]
                member_id = member.id
                raw_price = member.price
                member_unit = member.unit

            cand_obj = sys_candidate_pool.get(member_id)
            if cand_obj is None:
                if isinstance(raw_price, Decimal):
                    p_dec = raw_price if float(raw_price) > 0 else Decimal("0")
                elif raw_price is not None:
                    p_f = float(raw_price)
                    p_dec = Decimal(str(p_f)) if math.isfinite(p_f) and p_f > 0 else Decimal("0")
                else:
                    p_dec = Decimal("0")
                is_prox_defined = (
                    compute_proximity(p_dec, Decimal("1"), member_unit, norm_unit) is not None
                )
                cand_obj = _MutablePriceCandidate(
                    id=rank_pos,
                    price=p_dec,
                    similarity=score,
                    unit=member_unit,
                    proximity_defined=is_prox_defined,
                )
                sys_candidate_pool[member_id] = cand_obj
            else:
                cand_obj.id = rank_pos
                cand_obj.similarity = score
            if cand_obj.proximity_defined:
                defined_count += 1
            sys_id_map[rank_pos] = member_id
            sys_draw_candidates.append(cand_obj)

        if sys_draw_candidates:
            draw_prox_fractions.append(defined_count / len(sys_draw_candidates))

        for s in sigma_list:
            a = anchors_by_sigma[s][draw_idx]
            ranked_sys = active_rank_rf23(
                sys_draw_candidates,
                anchor=Decimal(str(round(a, 4))),
                unit=norm_unit,
            )
            sys_real_ids = [sys_id_map[c.id] for c in ranked_sys]
            sys_recalls_by_sigma[s].append(
                compute_recall_at_k(sys_real_ids, ground_truth_ids, k=10)
            )
            if precomputed_po is None:
                assert price_only_group_provider is not None
                po_groups = price_only_group_provider(a)
                po_recalls_by_sigma[s].append(
                    compute_expected_recall_at_k_from_groups(po_groups, total_relevant, k=10)
                )

        ranked_no_anchor = active_rank_rf23(
            sys_draw_candidates,
            anchor=None,
            unit=norm_unit,
        )
        no_anchor_real_ids = [sys_id_map[c.id] for c in ranked_no_anchor]
        no_anchor_recalls.append(compute_recall_at_k(no_anchor_real_ids, ground_truth_ids, k=10))

    sys_means = {s: sum(vals) / len(vals) for s, vals in sys_recalls_by_sigma.items()}
    no_anchor_mean = sum(no_anchor_recalls) / len(no_anchor_recalls)
    proximity_defined_fraction: float | None = (
        sum(draw_prox_fractions) / len(draw_prox_fractions) if draw_prox_fractions else None
    )
    po_means = (
        dict(precomputed_po_means)
        if precomputed_po is not None
        else {s: sum(vals) / len(vals) for s, vals in po_recalls_by_sigma.items()}
    )
    return R2ItemResult(
        is_easy=is_easy,
        system_r10=sys_means,
        price_only_r10=po_means,
        no_anchor_r10=no_anchor_mean,
        proximity_defined_fraction=proximity_defined_fraction,
    )


def summarize_r2_results(
    *,
    sigmas: Sequence[float],
    item_system_r10: dict[float, list[float]],
    item_po_r10: dict[float, list[float]],
    item_no_anchor_r10: Sequence[float],
    item_proximity_defined_fractions: Sequence[float | None],
    easy_items_count: int,
    hard_indices: Sequence[int],
    fin_r10: Sequence[float],
    bm_r10: Sequence[float],
    r1_acceptance: dict[str, Any],
    n_items: int,
    n_bootstrap_resamples: int,
    seed: int,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Aggregate per-item R2 metrics into r2_acceptance and r2 summary dicts."""
    mean_no_anchor = sum(item_no_anchor_r10) / n_items
    valid_proximity_fractions = [
        frac for frac in item_proximity_defined_fractions if frac is not None
    ]
    mean_proximity_defined: float | None = (
        sum(valid_proximity_fractions) / len(valid_proximity_fractions)
        if valid_proximity_fractions
        else None
    )
    g_sigma: dict[str, float] = {}
    gain_over_price_only_sigma: dict[str, float] = {}
    system_recall_at_10: dict[str, float] = {}
    for s in sigmas:
        mean_sys = sum(item_system_r10[s]) / n_items
        mean_po = sum(item_po_r10[s]) / n_items
        g_sigma[str(s)] = round(mean_sys - mean_no_anchor, 4)
        gain_over_price_only_sigma[str(s)] = round(mean_sys - mean_po, 4)
        system_recall_at_10[str(s)] = mean_sys

    sigma_025_ci = bootstrap_paired_difference(
        item_system_r10[0.25],
        item_po_r10[0.25],
        alpha=0.05,
        n_resamples=n_bootstrap_resamples,
        seed=seed,
    )

    if hard_indices:
        hard_fin = [fin_r10[i] for i in hard_indices]
        hard_bm = [bm_r10[i] for i in hard_indices]
        hard_gain_ci = bootstrap_paired_difference(
            hard_fin,
            hard_bm,
            alpha=0.05,
            n_resamples=n_bootstrap_resamples,
            seed=seed,
        )
    else:
        hard_gain_ci = (0.0, 0.0, 0.0)

    r2_accepted = evaluate_r2_acceptance(r1_acceptance, sigma_025_ci, hard_gain_ci)
    r2_acceptance = {
        "accepted": r2_accepted,
        "sigma_025_ci": list(sigma_025_ci),
        "hard_gain_ci": list(hard_gain_ci),
    }
    price_only_baseline = sum(item_po_r10[0.25]) / n_items
    r2_block = {
        "g_sigma": g_sigma,
        "gain_over_price_only_sigma": gain_over_price_only_sigma,
        "system_recall_at_10": system_recall_at_10,
        "system_no_anchor_recall_at_10": mean_no_anchor,
        "proximity_defined_fraction": mean_proximity_defined,
        "definitions": {
            "r2_schema": 2,
            "g_sigma": (
                "mean(system_recall_at_10(sigma) - system_no_anchor_recall_at_10), "
                "rounded to 4 decimals"
            ),
            "gain_over_price_only_sigma": (
                "mean(system_recall_at_10(sigma) - price_only_recall_at_10(sigma)), "
                "rounded to 4 decimals"
            ),
            "proximity_defined_fraction": (
                "Mean over items of the mean over draws of the fraction of top-N candidates "
                "with defined proximity; excludes items with no candidates and is null when every "
                "item has none."
            ),
        },
        "price_only_baseline": price_only_baseline,
        "easy_items_count": easy_items_count,
    }
    return r2_acceptance, r2_block


def derive_item_seed(base_seed: int, item_id: str | int) -> int:
    """Derive deterministic item seed from base seed and item id."""
    h = hashlib.sha256(f"{base_seed}:{item_id}".encode()).hexdigest()
    return int(h[:8], 16)


def _positive_float_prices(
    chosen_prices: Sequence[Decimal | float],
    *,
    skip_none: bool = False,
) -> list[float]:
    return [float(p) for p in chosen_prices if (not skip_none or p is not None) and float(p) > 0]


def _mean_log_chosen_price(chosen_prices: Sequence[Decimal | float]) -> float:
    valid_prices = _positive_float_prices(chosen_prices)
    if not valid_prices:
        raise ValueError("At least one positive price required")
    return sum(math.log(p) for p in valid_prices) / len(valid_prices)


def compute_geometric_mean_anchor(chosen_prices: Sequence[Decimal | float]) -> float:
    """Compute the R2 geometric-mean anchor exp(mean(ln(p))) from positive chosen prices."""
    return math.exp(_mean_log_chosen_price(chosen_prices))


def generate_anchor_prices(
    chosen_prices: Sequence[Decimal | float],
    sigmas: Sequence[float],
    n_draws: int = 200,
    seed: int = 42,
    item_id: str | int | None = None,
) -> dict[float, list[float]]:
    """Generate anchor prices using log-normal noise.

    Anchor = exp(mean(ln(p)) + sigma * Z), with Z ~ N(0, 1).
    Reuses the same Z across levels for each draw.
    sigma = 0 is labeled 'upper bound (oracle)'.
    """
    mean_ln = _mean_log_chosen_price(chosen_prices)

    effective_seed = derive_item_seed(seed, item_id) if item_id is not None else seed
    rng = random.Random(effective_seed)
    z_draws = [rng.gauss(0.0, 1.0) for _ in range(n_draws)]

    anchors_by_sigma: dict[float, list[float]] = {}
    for sigma in sigmas:
        sigma_val = float(sigma)
        anchors_by_sigma[sigma_val] = [math.exp(mean_ln + sigma_val * z) for z in z_draws]

    return anchors_by_sigma


def evaluate_r1_acceptance(
    diff_mean: float,
    ci_95_lower: float,
    ci_95_upper: float,
    ci_90_lower: float,
    ci_90_upper: float,
) -> dict[str, Any]:
    """Evaluate R1 acceptance rules.

    - Accept if lower bound of 95% CI of paired difference > 0.05.
    - Declare a tie only if 90% CI lies entirely within (-0.08, +0.08).
    - Otherwise call it inconclusive.
    """
    if ci_95_lower > 0.05:
        outcome = "accepted"
    elif ci_90_lower > -0.08 and ci_90_upper < 0.08:
        outcome = "tie"
    else:
        outcome = "inconclusive"

    return {
        "outcome": outcome,
        "diff_mean": diff_mean,
        "ci_95": (ci_95_lower, ci_95_upper),
        "ci_90": (ci_90_lower, ci_90_upper),
    }


def evaluate_r2_acceptance(
    r1_result: dict[str, Any],
    sigma_025_ci: tuple[float, float, float],
    hard_gain_ci: tuple[float, float, float],
) -> bool:
    """Evaluate R2 acceptance rules.

    Accepted when all three hold:
    (a) R1 is accepted;
    (b) at sigma=0.25, system beats price-only with lower 95% CI > 0;
    (c) finalist gain over BM25 persists on hard items with lower 95% CI > 0.
    """
    if r1_result.get("outcome") != "accepted":
        return False
    if sigma_025_ci[1] <= 0:
        return False
    return hard_gain_ci[1] > 0


def resolve_candidate_price(
    item: Any,
    prefer_awarded: bool = True,
) -> Decimal | None:
    """Resolve candidate item price for R2 anchor and price-only ranking.

    The candidate price is the awarded price when stored and positive,
    otherwise the estimated price when positive.
    Secret-budget items have no price, and a price of zero is never a price.
    Note: The specific price metric used in measured R2 remains configurable.
    """
    if getattr(item, "secret_budget", False):
        return None

    awarded = getattr(item, "awarded_unit_price", None)
    estimated = getattr(item, "estimated_unit_price", None)

    if prefer_awarded:
        if awarded is not None and awarded > Decimal("0"):
            return awarded
        if estimated is not None and estimated > Decimal("0"):
            return estimated
    else:
        if estimated is not None and estimated > Decimal("0"):
            return estimated
        if awarded is not None and awarded > Decimal("0"):
            return awarded
    return None


@dataclass(frozen=True)
class PublicItemSim:
    id: Any
    description: str = ""
    published_on: Any = None
    modality: int | None = None
    state: str = ""
    awarded_unit_price: Decimal | None = None
    estimated_unit_price: Decimal | None = None
    secret_budget: bool = False
    unit: str = "UNIDADE"
    price: Decimal | None = None


_EPOCH_DATE = date(1970, 1, 1)


def survey_date_window(survey_date: date) -> tuple[date, date]:
    """Return inclusive (start_date, end_date) for C(q) with 29 Feb -> 28 Feb fallback."""
    try:
        start_date = survey_date.replace(year=survey_date.year - 1)
    except ValueError:
        start_date = survey_date.replace(year=survey_date.year - 1, day=28)
    return start_date, survey_date


def candidate_corpus_mask(
    published_on_days: np.ndarray,
    modality: np.ndarray,
    survey_date: date,
    allowed_modalities: tuple[int, ...] = ALLOWED_MODALITIES,
) -> np.ndarray:
    """Return boolean mask of items belonging to C(q) for a given survey date."""
    start_date, end_date = survey_date_window(survey_date)
    start_days = (start_date - _EPOCH_DATE).days
    end_days = (end_date - _EPOCH_DATE).days
    date_mask = (published_on_days >= start_days) & (published_on_days <= end_days)
    if not allowed_modalities:
        return np.zeros(len(published_on_days), dtype=bool)
    mod_mask = np.zeros(len(modality), dtype=bool)
    for mod in allowed_modalities:
        mod_mask |= modality == mod
    return date_mask & mod_mask


def filter_candidate_corpus(
    items: Iterable[Any],
    survey_date: date,
    allowed_modalities: tuple[int, ...] = ALLOWED_MODALITIES,
) -> list[Any]:
    """Filter candidate items to define C(q).

    RN07 window: 12 months up to survey date (report date).
    Allowed modalities: 6, 7, 8 (all states included).
    """
    start_date, _ = survey_date_window(survey_date)

    filtered = []
    for it in items:
        if isinstance(it, dict):
            pub = it.get("published_on")
            mod = it.get("modality")
        else:
            pub = getattr(it, "published_on", None)
            mod = getattr(it, "modality", None)
        if pub is None or mod is None:
            continue
        if start_date <= pub <= survey_date and mod in allowed_modalities:
            filtered.append(it)
    return filtered


def select_finalist(
    method_tuning_metrics: dict[str, dict[str, float]],
    baseline_name: str = "bm25",
) -> str:
    """Select the finalist method based on highest Recall@10, ties broken by MRR@20.

    BM25 is the baseline and cannot be chosen as a finalist candidate.
    """
    if not method_tuning_metrics:
        raise ValueError("Cannot select finalist from empty metrics")
    eligible = {k: v for k, v in method_tuning_metrics.items() if k != baseline_name}
    if not eligible:
        raise ValueError(
            f"No eligible candidate methods to select finalist ({baseline_name} is baseline)"
        )
    sorted_methods = sorted(eligible.keys())
    return max(
        sorted_methods,
        key=lambda m: (
            eligible[m].get("recall_at_10", 0.0),
            eligible[m].get("mrr_at_20", 0.0),
        ),
    )


class FakeDeterministicEmbeddingModel:
    """Deterministic fake embedding model for tests without external dependencies.

    The model does not have access to evaluation labels.
    """

    name: str = "fake-embed"
    revision: str = "v1"
    dimension: int = 8

    def embed_queries(self, queries: Sequence[str]) -> list[list[float]]:
        vectors = []
        for text in queries:
            vector = [0.0] * self.dimension
            for word in text.lower().split():
                index = sum(ord(character) for character in word) % self.dimension
                vector[index] += 1.0
            norm = math.sqrt(sum(value * value for value in vector))
            vectors.append([value / norm for value in vector] if norm else vector)
        return vectors

    def embed_passages(self, passages: Sequence[str]) -> list[list[float]]:
        return self.embed_queries(passages)


class BM25SearchMethod:
    """Baseline keyword search using BM25Okapi over candidate corpus."""

    def __init__(self, name: str = "bm25", k1: float = 1.5, b: float = 0.75):
        self.name = name
        self.k1 = k1
        self.b = b

    def rank(
        self,
        query: str,
        candidates: Sequence[Any],
    ) -> list[tuple[Any, float]]:
        if not candidates:
            return []

        from rank_bm25 import BM25Okapi

        descriptions = [
            candidate.get("description", "")
            if isinstance(candidate, dict)
            else getattr(candidate, "description", "")
            for candidate in candidates
        ]
        corpus_tokens = [
            [token.lower() for token in description.split() if token.strip()]
            for description in descriptions
        ]
        model = BM25Okapi(corpus_tokens, k1=self.k1, b=self.b)
        query_tokens = [token.lower() for token in query.split() if token.strip()]
        scores = model.get_scores(query_tokens)

        ranked = sorted(
            zip(candidates, scores, strict=False),
            key=lambda x: (
                x[1],
                -getattr(x[0], "id", x[0].get("id", 0) if isinstance(x[0], dict) else 0),
            ),
            reverse=True,
        )
        return [(doc, float(score)) for doc, score in ranked]


class SemanticSearchMethod:
    """Rank candidates with semantic_index vectors, without access to evaluation labels."""

    def __init__(self, model: EmbeddingModel, name: str = "semantic", client: Any = None):
        self.name = name
        self.model = model
        self.client = client

    def rank(
        self,
        query: str,
        candidates: Sequence[Any],
    ) -> list[tuple[Any, float]]:
        if not candidates:
            return []

        from ingestion.models import PublicItem

        if all(isinstance(candidate, PublicItem) for candidate in candidates):
            from semantic_index.search import StructuredFilter, semantic_search

            dates = [candidate.published_on for candidate in candidates]
            date_window = (min(dates), max(dates))
            search_limit = len(candidates) + 20
            scored_items = semantic_search(
                self.model,
                query,
                structured_filter=StructuredFilter(
                    date_window=date_window,
                    modality=list(ALLOWED_MODALITIES),
                ),
                limit=search_limit,
                client=self.client,
                exact=True,
            )
            candidates_by_id = {candidate.pk: candidate for candidate in candidates}
            return [
                (candidates_by_id[result.item.pk], float(result.score))
                for result in scored_items
                if result.item.pk in candidates_by_id
                and candidates_by_id[result.item.pk].modality in ALLOWED_MODALITIES
            ]

        query_vectors = self.model.embed_queries([query])
        if not query_vectors:
            return []
        query_vec = query_vectors[0]
        passages = [
            candidate.get("description", "")
            if isinstance(candidate, dict)
            else getattr(candidate, "description", "")
            for candidate in candidates
        ]
        passage_vecs = self.model.embed_passages(passages)

        query_norm = math.sqrt(sum(value * value for value in query_vec))
        scores = []
        for passage_vec in passage_vecs:
            dot_product = sum(
                query_value * passage_value
                for query_value, passage_value in zip(query_vec, passage_vec, strict=False)
            )
            passage_norm = math.sqrt(sum(value * value for value in passage_vec))
            if query_norm == 0.0 or passage_norm == 0.0:
                scores.append(0.0)
            else:
                scores.append(dot_product / (query_norm * passage_norm))

        ranked = sorted(
            zip(candidates, scores, strict=False),
            key=lambda x: (
                x[1],
                -getattr(x[0], "id", x[0].get("id", 0) if isinstance(x[0], dict) else 0),
            ),
            reverse=True,
        )
        return ranked


class BenchmarkOrchestrator:
    """Orchestrates search benchmark evaluation, finalist selection, and R2 RF23 ranking."""

    def __init__(
        self,
        n_noise_draws: int = 200,
        n_bootstrap_resamples: int = 10000,
        seed: int = 42,
        top_n: int = 20,
    ) -> None:
        self.n_noise_draws = n_noise_draws
        self.n_bootstrap_resamples = n_bootstrap_resamples
        self.seed = seed
        self.top_n = top_n

    def rank_with_rf23(
        self,
        candidates: Sequence[Any],
        anchor: Decimal | float | None = None,
        unit: str = "UNIDADE",
    ) -> list[Any]:
        """Rank candidates using RF23 proximity rules via pricing.ranking.rank_candidates."""
        from pricing.ranking import rank_candidates

        expected_price = Decimal(str(anchor)) if anchor is not None else None
        return rank_candidates(
            candidates,
            expected_price=expected_price,
            item_unit=normalize_unit(unit),
        )

    def run_benchmark(
        self,
        items: Sequence[dict[str, Any]],
        corpus: Sequence[Any] | QuerySet[Any],
        split_name: str = "tuning",
        active_item_ids: set[str] | None = None,
        finalist: str | None = None,
        candidate_methods: Sequence[Any] | None = None,
        baseline_method: Any | None = None,
        synthetic: bool = False,
        top_n: int | None = None,
        n: int | None = None,
        include_full_rankings: bool = False,
    ) -> dict[str, Any]:
        effective_top_n = n if n is not None else (top_n if top_n is not None else self.top_n)
        """Run benchmark over items, applying per-item C(q), evaluating R1 and R2."""
        if candidate_methods is None or len(candidate_methods) == 0:
            raise ValueError(
                "At least one candidate search method must be provided to BenchmarkOrchestrator"
            )

        if baseline_method is None:
            baseline_method = BM25SearchMethod()

        baseline_name = baseline_method.name
        candidate_names = [m.name for m in candidate_methods]
        if baseline_name in candidate_names:
            raise ValueError("The baseline method cannot also be a finalist candidate")
        if len(set(candidate_names)) != len(candidate_names):
            raise ValueError("Candidate search method names must be unique")
        if split_name not in {"tuning", "measurement"}:
            raise ValueError(f"Unsupported benchmark split: {split_name}")
        if split_name == "measurement":
            if not finalist:
                raise ValueError(
                    "Finalist must be provided for measurement split, read from tuning output"
                )
            if finalist == baseline_name:
                raise ValueError(f"Finalist cannot be the baseline method ({baseline_name})")
            if finalist not in candidate_names:
                raise ValueError(f"Finalist '{finalist}' is not among provided candidate methods")

        if active_item_ids is not None:
            eval_items = [it for it in items if str(it.get("item_id")) in active_item_ids]
        else:
            eval_items = list(items)

        if not eval_items:
            raise ValueError(f"No items available to evaluate for split: {split_name}")

        # Validate survey_date and chosen_prices upfront before running retrieval/measurement
        parsed_survey_dates: dict[str, date] = {}
        missing_price_count = 0
        for item in eval_items:
            item_id = str(item.get("item_id"))
            s_date = item.get("survey_date")
            if isinstance(s_date, str):
                from datetime import datetime

                s_date = datetime.strptime(s_date, "%Y-%m-%d").date()
            elif s_date is None:
                raise ValueError(f"Item {item_id} is missing survey_date")
            parsed_survey_dates[item_id] = s_date

            raw_prices = item.get("chosen_prices") or []
            if not [p for p in raw_prices if p is not None and float(p) > 0]:
                missing_price_count += 1

        if missing_price_count > 0:
            raise ValueError(
                f"{missing_price_count} item(s) have no chosen price for the R2 anchor"
            )

        all_methods = [baseline_method] + list(candidate_methods)
        all_method_names = [m.name for m in all_methods]

        # Build per-item candidate corpus C(q) first
        c_q_by_item: dict[str, list[Any]] = {}
        whole_c_q_by_item: dict[str, list[PriceCandidateSim]] = {}

        for item in eval_items:
            item_id = str(item.get("item_id"))
            s_date = parsed_survey_dates[item_id]

            source_corpus = corpus
            if hasattr(corpus, "model") and corpus.model.__name__ == "PublicItem":
                source_corpus = (
                    corpus.filter(
                        published_on__gte=s_date - timedelta(days=366),
                        published_on__lte=s_date,
                        modality__in=ALLOWED_MODALITIES,
                    )
                    .only(
                        "pk",
                        "description",
                        "unit",
                        "unit_normalized",
                        "published_on",
                        "modality",
                        "state",
                        "awarded_unit_price",
                        "estimated_unit_price",
                        "secret_budget",
                    )
                    .iterator()
                )
            c_q_corpus = list(
                filter_candidate_corpus(
                    source_corpus,
                    survey_date=s_date,
                    allowed_modalities=ALLOWED_MODALITIES,
                )
            )
            c_q_by_item[item_id] = c_q_corpus

            # Price-only baseline ranks whole C(q)
            whole_cq_sim = []
            for doc in c_q_corpus:
                d_id = getattr(
                    doc,
                    "id",
                    getattr(doc, "pk", doc.get("id") if isinstance(doc, dict) else None),
                )
                p_val = doc.get("price") if isinstance(doc, dict) else getattr(doc, "price", None)
                if p_val is None:
                    p_val = resolve_candidate_price(doc)
                p_dec = Decimal(str(p_val)) if p_val is not None else Decimal("0")
                d_unit = _normalized_candidate_unit(doc)
                whole_cq_sim.append(
                    PriceCandidateSim(
                        id=d_id,
                        price=p_dec,
                        similarity=0.0,
                        unit=d_unit,
                    )
                )
            whole_cq_sim.sort(key=lambda c: c.id)
            whole_c_q_by_item[item_id] = whole_cq_sim

        # N4: Verify vector index coverage of C(q) IDs before measuring
        index_coverage: dict[str, dict[str, Any]] = {}
        is_queryset_corpus = hasattr(corpus, "model") and corpus.model.__name__ == "PublicItem"
        has_public_items = is_queryset_corpus
        if not has_public_items:
            all_docs = [doc for c_q in c_q_by_item.values() for doc in c_q]
            if all_docs:
                from ingestion.models import PublicItem

                has_public_items = all(isinstance(doc, PublicItem) for doc in all_docs)

        if has_public_items:
            all_c_q_ids = sorted(
                {
                    getattr(doc, "pk", getattr(doc, "id", None))
                    for c_q in c_q_by_item.values()
                    for doc in c_q
                    if getattr(doc, "pk", getattr(doc, "id", None)) is not None
                }
            )
            for method in all_methods:
                model = getattr(method, "model", None)
                if model is not None:
                    coverage = check_collection_coverage(
                        model,
                        all_c_q_ids,
                        client=getattr(method, "client", None),
                    )
                    if coverage["missing_count"] > 0:
                        raise ValueError(
                            f"Incomplete semantic index coverage for '{method.name}' in "
                            f"collection '{coverage['collection']}': "
                            f"{coverage['present_count']}/{coverage['expected_count']} C(q) IDs "
                            f"present ({coverage['missing_count']} missing)"
                        )
                    index_coverage[method.name] = coverage
        else:
            all_c_q_ids_mem = {
                getattr(
                    doc,
                    "id",
                    getattr(doc, "pk", doc.get("id") if isinstance(doc, dict) else None),
                )
                for c_q in c_q_by_item.values()
                for doc in c_q
            }
            for method in all_methods:
                if getattr(method, "model", None) is not None:
                    index_coverage[method.name] = {
                        "collection": "in_memory",
                        "expected_count": len(all_c_q_ids_mem),
                        "present_count": len(all_c_q_ids_mem),
                        "missing_count": 0,
                        "coverage_ratio": 1.0,
                    }

        # Full rankings (preserving exact scores for tie groups) and top-N IDs by method
        full_ranked_by_method: dict[str, dict[str, list[tuple[Any, float]]]] = {
            m: {} for m in all_method_names
        }
        ranked_ids_by_method: dict[str, dict[str, list[Any]]] = {m: {} for m in all_method_names}
        full_ranked_groups_by_method: dict[str, dict[str, list[tuple[float, list[Any]]]]] | None = (
            {m: {} for m in all_method_names} if include_full_rankings else None
        )

        for item in eval_items:
            item_id = str(item.get("item_id"))
            item_desc = str(item.get("description", ""))
            c_q_corpus = c_q_by_item[item_id]

            for method in all_methods:
                ranked_pairs = method.rank(query=item_desc, candidates=c_q_corpus)
                full_pairs = sorted(
                    ((doc, float(score)) for doc, score in ranked_pairs),
                    key=lambda pair: (-pair[1], _extract_doc_id(pair[0])),
                )
                full_ranked_by_method[method.name][item_id] = full_pairs
                top_pairs = full_pairs[:effective_top_n]
                ranked_ids_by_method[method.name][item_id] = [
                    _extract_doc_id(doc) for doc, _score in top_pairs
                ]
                if full_ranked_groups_by_method is not None:
                    full_ranked_groups_by_method[method.name][item_id] = group_tied_scored_ids(
                        full_pairs
                    )

        # Compute expected descriptive metrics & tie sensitivity per method over FULL ranked lists
        method_item_metrics: dict[str, dict[str, list[float]]] = {
            m: {
                "recall_at_1": [],
                "recall_at_5": [],
                "recall_at_10": [],
                "recall_at_20": [],
                "mrr_at_20": [],
                "success_at_10": [],
            }
            for m in all_method_names
        }
        method_tie_counts: dict[str, dict[str, int]] = {
            m: {"recall_at_10": 0, "mrr_at_20": 0, "r2_pool": 0} for m in all_method_names
        }

        for item in eval_items:
            item_id = str(item.get("item_id"))
            gt_ids = set(item.get("ground_truth", set()))
            for m in all_method_names:
                full_pairs = full_ranked_by_method[m][item_id]
                method_item_metrics[m]["recall_at_1"].append(
                    compute_expected_recall_at_k(full_pairs, gt_ids, k=1)
                )
                method_item_metrics[m]["recall_at_5"].append(
                    compute_expected_recall_at_k(full_pairs, gt_ids, k=5)
                )
                method_item_metrics[m]["recall_at_10"].append(
                    compute_expected_recall_at_k(full_pairs, gt_ids, k=10)
                )
                method_item_metrics[m]["recall_at_20"].append(
                    compute_expected_recall_at_k(full_pairs, gt_ids, k=20)
                )
                method_item_metrics[m]["mrr_at_20"].append(
                    compute_expected_mrr_at_k(full_pairs, gt_ids, k=20)
                )
                method_item_metrics[m]["success_at_10"].append(
                    compute_expected_success_at_k(full_pairs, gt_ids, k=10)
                )
                sens = compute_tie_sensitivity(full_pairs, gt_ids, top_n=effective_top_n)
                for key in ("recall_at_10", "mrr_at_20", "r2_pool"):
                    if sens[key]:
                        method_tie_counts[m][key] += 1

        method_summary_metrics: dict[str, dict[str, float]] = {}
        method_tie_sensitivity: dict[str, dict[str, float]] = {}
        for m in all_method_names:
            method_summary_metrics[m] = {
                metric: sum(scores) / len(scores) if scores else 0.0
                for metric, scores in method_item_metrics[m].items()
            }
            method_tie_sensitivity[m] = {
                key: count / len(eval_items) for key, count in method_tie_counts[m].items()
            }

        # Finalist selection / pinning
        if split_name == "tuning":
            candidate_metrics = {m: method_summary_metrics[m] for m in candidate_names}
            active_finalist = select_finalist(candidate_metrics, baseline_name=baseline_name)
        else:
            active_finalist = finalist

        # R1 Confirmatory Contrast (Finalist vs Baseline)
        fin_r10 = method_item_metrics[active_finalist]["recall_at_10"]
        bm_r10 = method_item_metrics[baseline_name]["recall_at_10"]
        diff_mean, ci_95_l, ci_95_u = bootstrap_paired_difference(
            fin_r10, bm_r10, alpha=0.05, n_resamples=self.n_bootstrap_resamples, seed=self.seed
        )
        _, ci_90_l, ci_90_u = bootstrap_paired_difference(
            fin_r10, bm_r10, alpha=0.10, n_resamples=self.n_bootstrap_resamples, seed=self.seed
        )
        p_val = permutation_test_paired(
            fin_r10, bm_r10, n_resamples=self.n_bootstrap_resamples, seed=self.seed
        )
        r1_acceptance = evaluate_r1_acceptance(diff_mean, ci_95_l, ci_95_u, ci_90_l, ci_90_u)
        r1_acceptance["p_value"] = p_val

        # R2 Simulation across sigmas using shared per-item core
        sigmas = list(R2_SIGMAS)
        item_system_r10: dict[float, list[float]] = {s: [] for s in sigmas}
        item_po_r10: dict[float, list[float]] = {s: [] for s in sigmas}
        item_no_anchor_r10: list[float] = []
        item_proximity_defined_fractions: list[float | None] = []
        easy_items_count = 0
        hard_indices: list[int] = []

        active_full_rankings = full_ranked_by_method.get(active_finalist, {})

        for idx, item in enumerate(eval_items):
            item_id = str(item.get("item_id"))
            chosen_prices = [p for p in item["chosen_prices"] if p is not None and float(p) > 0]
            gt_ids = set(item.get("ground_truth", set()))
            full_pairs = active_full_rankings.get(item_id, [])
            whole_cq = whole_c_q_by_item.get(item_id, [])

            finalist_prefix_groups: list[tuple[float, list[R2FinalistCandidate]]] = []
            if full_pairs:
                prefix_count = 0
                pos = 0
                n_pairs = len(full_pairs)
                while pos < n_pairs and prefix_count < effective_top_n:
                    g_score = full_pairs[pos][1]
                    end = pos + 1
                    while end < n_pairs and full_pairs[end][1] == g_score:
                        end += 1
                    g_members: list[R2FinalistCandidate] = []
                    for doc, _ in full_pairs[pos:end]:
                        d_id = _extract_doc_id(doc)
                        p_val = (
                            doc.get("price")
                            if isinstance(doc, dict)
                            else getattr(doc, "price", None)
                        )
                        if p_val is None:
                            p_val = resolve_candidate_price(doc)
                        p_dec = Decimal(str(p_val)) if p_val is not None else Decimal("0")
                        g_members.append(
                            R2FinalistCandidate(
                                id=d_id,
                                price=p_dec,
                                unit=_normalized_candidate_unit(doc),
                            )
                        )
                    g_members.sort(key=lambda cand: cand.id)
                    finalist_prefix_groups.append((g_score, g_members))
                    prefix_count += len(g_members)
                    pos = end

            po_provider = build_in_memory_price_only_group_provider(whole_cq, gt_ids, k=10)
            item_r2 = evaluate_item_r2(
                item_id=item_id,
                chosen_prices=chosen_prices,
                item_unit=item.get("unit", "UNIDADE"),
                ground_truth_ids=gt_ids,
                finalist_score_groups=finalist_prefix_groups,
                price_only_group_provider=po_provider,
                sigmas=sigmas,
                n_noise_draws=self.n_noise_draws,
                seed=self.seed,
                top_n=effective_top_n,
                rank_rf23_fn=self.rank_with_rf23,
            )
            if item_r2.is_easy:
                easy_items_count += 1
            else:
                hard_indices.append(idx)

            for s in sigmas:
                item_system_r10[s].append(item_r2.system_r10[s])
                item_po_r10[s].append(item_r2.price_only_r10[s])
            item_no_anchor_r10.append(item_r2.no_anchor_r10)
            item_proximity_defined_fractions.append(item_r2.proximity_defined_fraction)

        r2_acceptance, r2_block = summarize_r2_results(
            sigmas=sigmas,
            item_system_r10=item_system_r10,
            item_po_r10=item_po_r10,
            item_no_anchor_r10=item_no_anchor_r10,
            item_proximity_defined_fractions=item_proximity_defined_fractions,
            easy_items_count=easy_items_count,
            hard_indices=hard_indices,
            fin_r10=fin_r10,
            bm_r10=bm_r10,
            r1_acceptance=r1_acceptance,
            n_items=len(eval_items),
            n_bootstrap_resamples=self.n_bootstrap_resamples,
            seed=self.seed,
        )

        result: dict[str, Any] = {
            "split": split_name,
            "synthetic": synthetic,
            "items_count": len(eval_items),
            "top_n": effective_top_n,
            "n": effective_top_n,
            "finalist": active_finalist,
            "index_coverage": index_coverage,
            "tie_sensitivity": method_tie_sensitivity[active_finalist],
            "methods": {
                m: {
                    "metrics": method_summary_metrics[m],
                    "tie_sensitivity": method_tie_sensitivity[m],
                }
                for m in all_method_names
            },
            "constants": {
                "n_noise_draws": self.n_noise_draws,
                "n_bootstrap_resamples": self.n_bootstrap_resamples,
                "seed": self.seed,
                "r2_tie_break_seed": self.seed,
                "top_n": effective_top_n,
                "n": effective_top_n,
            },
            "r1_acceptance": r1_acceptance,
            "r2_acceptance": r2_acceptance,
            "r2": r2_block,
            "ranked_ids_by_method": ranked_ids_by_method,
        }
        if full_ranked_groups_by_method is not None:
            result["full_ranked_groups_by_method"] = full_ranked_groups_by_method
        return result
