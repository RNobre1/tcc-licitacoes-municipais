"""Descriptive keyword search effort comparison for the national battery."""

from __future__ import annotations

import copy
import gc
import gzip
import json
import re
import time
import unicodedata
from collections.abc import Iterable, Sequence
from datetime import date, datetime
from pathlib import Path
from typing import Any

import numpy as np

from evaluation.battery.bm25_replica import SparseBM25Corpus, tokenize_bm25
from evaluation.battery.exact_vector import (
    ExactVectorScorer,
    load_query_vectors,
    vectors_provenance_summary,
)
from evaluation.battery.national import (
    _load_descriptions_manifest,
    _load_empty_passage_manifest,
    _load_items_index,
    _resolve_query_row_map,
    _stream_file_sha256,
)
from evaluation.benchmark import (
    ALLOWED_MODALITIES,
    candidate_corpus_mask,
    compose_query_text,
    compute_expected_recall_at_k_from_groups,
)

COUNTERPROOF_TOLERANCE: float = 1e-12

_TOKEN_SPLIT_RE = re.compile(r"[\W_]+")
_DESC_BLOCK_SIZE = 250_000
_MAX_SCORE_BUFFER_BYTES = 1024 * 1024 * 1024  # 1 GiB cap per vector scoring batch


def normalize(text: str) -> str:
    """Apply Unicode NFKD, strip combining marks, and casefold."""
    if not text:
        return ""
    if text.isascii():
        return text.casefold()
    return "".join(
        ch for ch in unicodedata.normalize("NFKD", text) if not unicodedata.combining(ch)
    ).casefold()


def tokens(query: str) -> list[str]:
    """Split normalized query on non-alphanumeric / underscore boundaries, dropping empties."""
    if not query:
        return []
    return [tok for tok in _TOKEN_SPLIT_RE.split(normalize(query)) if tok]


def expected_rank_bounds(
    groups: Iterable[tuple[int, int]],
) -> dict[str, dict[str, float | int]] | None:
    """Compute exact expected/best/worst 1-based positions of first and last relevant items.

    Expects rank-ordered `(group_size, relevant_in_group)` pairs. Returns None if no group
    contains any relevant items (`relevant_in_group > 0`).
    """
    offset = 0
    first_tuple: tuple[int, int, int] | None = None
    last_tuple: tuple[int, int, int] | None = None

    for raw_g, raw_rel in groups:
        if isinstance(raw_g, bool) or not isinstance(raw_g, int):
            raise ValueError(f"Group size must be an integer, got {raw_g!r}")
        if isinstance(raw_rel, bool) or not isinstance(raw_rel, int):
            raise ValueError(f"Relevant count must be an integer, got {raw_rel!r}")
        if raw_g < 0:
            raise ValueError(f"Group size cannot be negative: {raw_g}")
        if raw_rel < 0 or raw_rel > raw_g:
            raise ValueError(f"Invalid relevant count {raw_rel} for group size {raw_g}")

        if raw_rel > 0:
            if first_tuple is None:
                first_tuple = (offset, raw_g, raw_rel)
            last_tuple = (offset, raw_g, raw_rel)
        offset += raw_g

    if first_tuple is None:
        return None
    assert last_tuple is not None

    first_off, first_g, first_rel = first_tuple
    last_off, last_g, last_rel = last_tuple
    return {
        "first": {
            "expected": float(first_off + (first_g + 1) / (first_rel + 1)),
            "best": int(first_off + 1),
            "worst": int(first_off + first_g - first_rel + 1),
        },
        "last": {
            "expected": float(last_off + last_rel * (last_g + 1) / (last_rel + 1)),
            "best": int(last_off + last_rel),
            "worst": int(last_off + last_g),
        },
    }


def truncate_groups_at_k(groups: Iterable[tuple[int, int]], k: int) -> list[tuple[int, int]]:
    """Truncate rank-ordered `(group_size, relevant_in_group)` groups at position cutoff `k`."""
    if k <= 0:
        return []
    truncated: list[tuple[int, int]] = []
    offset = 0
    for raw_g, raw_rel in groups:
        if offset >= k:
            break
        g = int(raw_g)
        rel = int(raw_rel)
        truncated.append((g, rel))
        offset += g
    return truncated


def _compress_groups_from_arrays(
    g_sizes: np.ndarray,
    g_rels: np.ndarray,
) -> list[tuple[int, int]]:
    """Merge consecutive zero-relevance tie groups without altering bounds or expected recall."""
    if g_sizes.size == 0:
        return []
    nz_rel = np.flatnonzero(g_rels > 0)
    if nz_rel.size == 0:
        total = int(np.sum(g_sizes, dtype=np.int64))
        return [(total, 0)] if total > 0 else []

    g_cum = np.cumsum(g_sizes, dtype=np.int64)
    compressed: list[tuple[int, int]] = []
    prev_end = -1
    for pos_raw in nz_rel.tolist():
        pos = int(pos_raw)
        if pos > prev_end + 1:
            prev_cum = int(g_cum[prev_end]) if prev_end >= 0 else 0
            zero_span = int(g_cum[pos - 1]) - prev_cum
            if zero_span > 0:
                compressed.append((zero_span, 0))
        compressed.append((int(g_sizes[pos]), int(g_rels[pos])))
        prev_end = pos

    if prev_end < g_sizes.size - 1:
        tail_span = int(g_cum[-1]) - int(g_cum[prev_end])
        if tail_span > 0:
            compressed.append((tail_span, 0))
    return compressed


def _build_full_groups_from_sorted_scores(
    s_sorted: np.ndarray,
    c_sorted: np.ndarray,
    rel_scores_and_counts: Sequence[tuple[Any, int]],
) -> list[tuple[int, int]]:
    """Group equal descending scores into item-count tie groups with mapped relevance counts."""
    if s_sorted.size == 0:
        return []

    diff = np.empty(s_sorted.size, dtype=bool)
    diff[0] = True
    diff[1:] = s_sorted[1:] != s_sorted[:-1]
    g_starts = np.flatnonzero(diff)
    g_scores = s_sorted[g_starts]
    g_sizes = np.add.reduceat(c_sorted.astype(np.int64, copy=False), g_starts)
    g_rels = np.zeros(g_sizes.size, dtype=np.int64)

    if rel_scores_and_counts:
        neg_g_scores = -g_scores
        for score_val, rel_cnt in rel_scores_and_counts:
            g_idx = int(np.searchsorted(neg_g_scores, -score_val, side="left"))
            if g_idx >= g_scores.size or g_scores[g_idx] != score_val:
                raise RuntimeError(
                    f"Internal ranking error: score {score_val!r} missing from active tie groups"
                )
            g_rels[g_idx] += rel_cnt

    return _compress_groups_from_arrays(g_sizes, g_rels)


def _merge_adjacent_zero_groups(groups: list[tuple[int, int]]) -> list[tuple[int, int]]:
    merged: list[tuple[int, int]] = []
    for g, rel in groups:
        if g <= 0:
            continue
        if rel == 0 and merged and merged[-1][1] == 0:
            merged[-1] = (merged[-1][0] + g, 0)
        else:
            merged.append((g, rel))
    return merged


def _build_bm25_full_groups(
    nz_desc_idx: np.ndarray,
    nz_scores: np.ndarray,
    *,
    desc_counts: np.ndarray,
    corpus_size: int,
    rel_by_desc: dict[int, int],
    total_rel_in_cq: int,
) -> list[tuple[int, int]]:
    """Build exact full-list compressed tie groups across positive, zero, and negative BM25."""
    if corpus_size <= 0:
        return []
    if nz_desc_idx.size == 0:
        return [(int(corpus_size), int(total_rel_in_cq))]

    pos_split = int(np.searchsorted(-nz_scores, 0.0, side="left"))
    neg_start = int(np.searchsorted(-nz_scores, 0.0, side="right"))

    rel_score_by_desc: dict[int, float] = {}
    if rel_by_desc:
        pos_rel_keys = [d for d in rel_by_desc if d >= 0]
        if pos_rel_keys:
            rel_keys = np.asarray(pos_rel_keys, dtype=nz_desc_idx.dtype)
            hit_positions = np.flatnonzero(np.isin(nz_desc_idx, rel_keys))
            for pos in hit_positions.tolist():
                d_rel = int(nz_desc_idx[pos])
                rel_score_by_desc[d_rel] = float(nz_scores[pos])

    groups: list[tuple[int, int]] = []
    if pos_split > 0:
        pos_idx = nz_desc_idx[:pos_split]
        pos_scores = nz_scores[:pos_split]
        pos_counts = desc_counts[pos_idx]
        pos_rels = [
            (rel_score_by_desc[d], cnt)
            for d, cnt in rel_by_desc.items()
            if d in rel_score_by_desc and rel_score_by_desc[d] > 0.0
        ]
        groups.extend(_build_full_groups_from_sorted_scores(pos_scores, pos_counts, pos_rels))

    nz_size = int(np.sum(desc_counts[nz_desc_idx], dtype=np.int64))
    zero_size = int(corpus_size) - nz_size
    if zero_size > 0:
        nz_rel = sum(rel_by_desc[d] for d in rel_score_by_desc)
        zero_rel = int(total_rel_in_cq) - int(nz_rel)
        groups.append((zero_size, zero_rel))

    if neg_start < nz_desc_idx.size:
        neg_idx = nz_desc_idx[neg_start:]
        neg_scores = nz_scores[neg_start:]
        neg_counts = desc_counts[neg_idx]
        neg_rels = [
            (rel_score_by_desc[d], cnt)
            for d, cnt in rel_by_desc.items()
            if d in rel_score_by_desc and rel_score_by_desc[d] < 0.0
        ]
        groups.extend(_build_full_groups_from_sorted_scores(neg_scores, neg_counts, neg_rels))

    return _merge_adjacent_zero_groups(groups)


def _validate_eval_items(eval_items: Sequence[dict[str, Any]]) -> list[date]:
    parsed_dates: list[date] = []
    seen_ids: set[str] = set()
    for item in eval_items:
        item_id = str(item.get("item_id"))
        if not item_id or item_id in seen_ids:
            raise ValueError("eval_items must have unique non-empty item_id values")
        seen_ids.add(item_id)
        s_date = item.get("survey_date")
        if isinstance(s_date, str):
            s_date = datetime.strptime(s_date, "%Y-%m-%d").date()
        elif not isinstance(s_date, date):
            raise ValueError(f"Missing or invalid survey_date at item index {len(parsed_dates)}")
        parsed_dates.append(s_date)
    return parsed_dates


def _load_and_validate_reference_output(
    reference_output_path: Path | str | None,
    *,
    eval_item_ids: Sequence[str],
    all_method_names: Sequence[str],
    split_name: str,
    split_hash: str,
    synthetic: bool,
) -> tuple[Path | None, str | None, dict[str, dict[str, float]], list[str]]:
    if reference_output_path is None:
        if not synthetic:
            raise ValueError(
                "Real execution requires a reference output (--reference-output) for the "
                "equivalence counterproof."
            )
        return None, None, {}, []

    ref_path = Path(reference_output_path)
    if not ref_path.is_file():
        raise ValueError(f"Reference output file does not exist: {ref_path}")

    ref_sha256 = _stream_file_sha256(ref_path)
    try:
        ref_data = json.loads(ref_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"Reference output JSON is invalid: {ref_path}") from exc

    if not isinstance(ref_data, dict):
        raise ValueError(f"Reference output must be a JSON object: {ref_path}")
    if "split" not in ref_data or ref_data["split"] != split_name:
        raise ValueError(
            f"Reference output split ({ref_data.get('split')!r}) != current split ({split_name!r})"
        )
    ref_split_hash = ref_data.get("split_hash")
    if not isinstance(ref_split_hash, str) or not ref_split_hash.strip():
        raise ValueError("Reference output is missing non-empty 'split_hash'.")
    if (split_hash or not synthetic) and ref_split_hash != split_hash:
        raise ValueError(
            "Reference output split_hash does not match the current dataset split hash."
        )

    ref_per_item = ref_data.get("per_item")
    if not isinstance(ref_per_item, dict):
        raise ValueError(f"Reference output is missing 'per_item' mapping: {ref_path}")

    expected_methods = set(all_method_names)
    ref_scores: dict[str, dict[str, float]] = {}

    for idx, item_id in enumerate(eval_item_ids):
        if item_id not in ref_per_item or not isinstance(ref_per_item[item_id], dict):
            raise ValueError(f"Reference output per_item is missing item at index {idx}")
        r10_map = ref_per_item[item_id].get("recall_at_10")
        if not isinstance(r10_map, dict):
            raise ValueError(f"Reference output per_item[{idx}] is missing 'recall_at_10' mapping")
        missing_methods = sorted(expected_methods - set(r10_map.keys()))
        if missing_methods:
            raise ValueError(
                f"Reference output per_item[{idx}] is missing requested method(s): "
                f"{missing_methods}"
            )
        ref_scores[item_id] = {}
        for method in all_method_names:
            val = r10_map[method]
            if isinstance(val, bool) or not isinstance(val, (int, float)):
                raise ValueError(
                    f"Reference recall_at_10 for method '{method}' at index {idx} must be numeric"
                )
            ref_scores[item_id][method] = float(val)

    return ref_path, ref_sha256, ref_scores, list(all_method_names)


def _compute_positions_summary(
    bounds_list: Sequence[dict[str, dict[str, float | int]] | None],
) -> tuple[int, dict[str, dict[str, dict[str, float]]] | None]:
    hits = [b for b in bounds_list if b is not None]
    if not hits:
        return 0, None
    summary: dict[str, dict[str, dict[str, float]]] = {}
    for end_key in ("first", "last"):
        end_summary: dict[str, dict[str, float]] = {}
        for stat_key in ("expected", "best", "worst"):
            vals = np.array([float(b[end_key][stat_key]) for b in hits], dtype=np.float64)
            end_summary[stat_key] = {
                "mean": float(np.mean(vals)),
                "median": float(np.median(vals)),
            }
        summary[end_key] = end_summary
    return len(hits), summary


def _build_definitions_block(
    *,
    bm25_k1: float,
    bm25_b: float,
    bm25_epsilon: float,
) -> dict[str, Any]:
    return {
        "unit": "public item (one price line)",
        "search_space": (
            "C(q): twelve months up to survey_date (survey_date_window: start = same day one "
            "year earlier, Feb 29 mapped to Feb 28; start <= published_on <= survey_date) and "
            "allowed modalities"
        ),
        "queries": {
            "name": "eval item short_description",
            "full": "compose_query_text(short_description, description)",
        },
        "normalization": "Unicode NFKD, drop combining marks, casefold()",
        "tokenization": (
            "re.split(r'[\\W_]+', normalize(q)) dropping empty strings; no stopwords, no stemming"
        ),
        "matching": (
            "every query token is a substring of normalize(description); empty descriptions never "
            "match; zero-token queries match nothing; matching never reads ground truth"
        ),
        "exact_metrics": {
            "N": "matching C(q) items",
            "r": "ground-truth items among matching C(q) items",
            "coverage": "r / R",
            "zero_hit": "r == 0",
            "first_relevant": "expected=(N+1)/(r+1), best=1, worst=N-r+1 (for r >= 1)",
            "last_relevant": "expected=r*(N+1)/(r+1), best=r, worst=N (for r >= 1)",
            "expected_recall_at_10": "r * min(10, N) / N / R (0.0 when N == 0)",
        },
        "full_list_ranking": (
            "all C(q) items ranked descending by score with equal scores forming tie groups "
            "and expected_rank_bounds(groups) over group sizes and relevance counts"
        ),
        "bm25": {"k1": bm25_k1, "b": bm25_b, "epsilon": bm25_epsilon},
        "equal_effort_recall": (
            "compute_expected_recall_at_k_from_groups(groups, R, k=N_exact[query]); "
            "null when N_exact == 0"
        ),
        "counterproof": {
            "rule": (
                "compute_expected_recall_at_k_from_groups("
                "truncate_groups_at_k(groups, 10), R, k=10)"
            ),
            "tolerance": COUNTERPROOF_TOLERANCE,
        },
    }


def run_keyword_search_effort(
    *,
    eval_items: Sequence[dict[str, Any]],
    all_query_items: Sequence[dict[str, Any]],
    descriptions_path: Path | str,
    items_index_path: Path | str,
    model_dirs: dict[str, Path | str] | None = None,
    query_dirs: dict[str, Path | str] | None = None,
    empty_dirs: dict[str, Path | str] | None = None,
    queries_manifest_path: Path | str | None = None,
    queries_path: Path | str | None = None,
    empty_passage_path: Path | str | None = None,
    split_name: str = "tuning",
    split_hash: str = "",
    synthetic: bool = False,
    bm25_k1: float,
    bm25_b: float,
    bm25_epsilon: float,
    bm25_grid: dict[str, Any] | None = None,
    bm25_params_source: dict[str, Any] | None = None,
    reference_output_path: Path | str | None = None,
) -> dict[str, Any]:
    """Compute simulated keyword search effort and full-list BM25/dense model bounds."""
    t_start = time.perf_counter()

    if not eval_items:
        raise ValueError(f"No items available to evaluate for split: {split_name}")
    if split_name not in {"tuning", "measurement"}:
        raise ValueError(f"Unsupported benchmark split: {split_name}")

    active_model_dirs = dict(model_dirs or {})
    active_query_dirs = dict(query_dirs or {})
    if set(active_model_dirs.keys()) != set(active_query_dirs.keys()):
        raise ValueError(
            f"--model-dir names {sorted(active_model_dirs)} do not match "
            f"--query-dir names {sorted(active_query_dirs)}"
        )
    if empty_dirs is not None and set(empty_dirs.keys()) != set(active_model_dirs.keys()):
        raise ValueError(
            f"--model-dir names {sorted(active_model_dirs)} do not match "
            f"--empty-dir names {sorted(empty_dirs)}"
        )
    if "bm25" in active_model_dirs:
        raise ValueError("The baseline method ('bm25') cannot also be a candidate model")

    candidate_names = list(active_model_dirs.keys())
    all_method_names = ["bm25", *candidate_names]
    parsed_survey_dates = _validate_eval_items(eval_items)
    eval_item_ids = [str(item["item_id"]) for item in eval_items]
    n_eval = len(eval_items)

    ref_path, ref_sha256, ref_recall_scores, ref_checked_methods = (
        _load_and_validate_reference_output(
            reference_output_path,
            eval_item_ids=eval_item_ids,
            all_method_names=all_method_names,
            split_name=split_name,
            split_hash=split_hash,
            synthetic=synthetic,
        )
    )
    ref_checked_set = set(ref_checked_methods)

    desc_path = Path(descriptions_path)
    items_path = Path(items_index_path)
    q_manifest_path = Path(queries_manifest_path) if queries_manifest_path is not None else None
    q_path = Path(queries_path) if queries_path is not None else None

    desc_manifest = _load_descriptions_manifest(desc_path)
    (
        items_manifest,
        item_ids,
        item_desc_indices,
        item_pub_days,
        item_modalities,
        item_prices,
        item_unit_codes,
        unit_vocab,
    ) = _load_items_index(items_path, desc_manifest=desc_manifest)
    del item_prices, item_unit_codes, unit_vocab

    desc_manifest_sha256 = _stream_file_sha256(Path(f"{desc_path}.manifest.json"))
    items_manifest_sha256 = _stream_file_sha256(Path(f"{items_path}.manifest.json"))
    num_descriptions = int(desc_manifest["rows"])

    has_empty_items = bool(np.any(item_desc_indices == -1))
    if candidate_names and has_empty_items and empty_dirs is None:
        raise ValueError(
            "Items index contains empty descriptions (description_index == -1); "
            "--empty-dir must be provided for every candidate model"
        )

    queries_manifest: dict[str, Any] | None = None
    queries_manifest_sha256: str | None = None
    empty_passage_manifest: dict[str, Any] | None = None
    empty_passage_manifest_sha256: str | None = None
    query_row_map: dict[str, int] = {}

    scorers: dict[str, ExactVectorScorer] = {}
    query_vectors_by_model: dict[str, np.ndarray] = {}
    query_manifests_by_model: dict[str, dict[str, Any]] = {}
    corpus_manifest_shas: dict[str, str] = {}
    query_manifest_shas: dict[str, str] = {}
    empty_manifest_shas: dict[str, str | None] = {}

    if candidate_names or q_manifest_path is not None:
        query_row_map, queries_manifest = _resolve_query_row_map(
            eval_items, all_query_items, q_manifest_path, queries_path=q_path
        )
        assert q_manifest_path is not None
        queries_manifest_sha256 = _stream_file_sha256(q_manifest_path)

        has_ep_in_queries_manifest = isinstance(
            queries_manifest.get("empty_passage_file_sha256"), str
        ) and bool(queries_manifest["empty_passage_file_sha256"].strip())
        if empty_dirs is not None or empty_passage_path is not None or has_ep_in_queries_manifest:
            resolved_ep_arg = Path(empty_passage_path) if empty_passage_path is not None else None
            empty_passage_manifest = _load_empty_passage_manifest(
                resolved_ep_arg,
                queries_manifest=queries_manifest,
                queries_manifest_path=q_manifest_path,
            )
            ep_file_path = (
                resolved_ep_arg
                if resolved_ep_arg is not None
                else q_manifest_path.parent / "empty_passage.jsonl.gz"
            )
            ep_manifest_path = Path(f"{ep_file_path}.manifest.json")
            if ep_manifest_path.is_file():
                empty_passage_manifest_sha256 = _stream_file_sha256(ep_manifest_path)

        expected_desc_sha = str(desc_manifest["file_sha256"])
        expected_q_sha = str(queries_manifest["file_sha256"])

        for name in candidate_names:
            empty_dir = empty_dirs[name] if empty_dirs is not None else None
            scorer = ExactVectorScorer(
                active_model_dirs[name], name=name, empty_vectors_dir=empty_dir
            )
            if scorer.rows != num_descriptions:
                raise ValueError(
                    f"Vector directory '{name}' rows ({scorer.rows}) != "
                    f"descriptions rows ({num_descriptions})"
                )
            corpus_input_sha = scorer.manifest.get("input_sha256")
            if not isinstance(corpus_input_sha, str) or not corpus_input_sha.strip():
                raise ValueError(f"Corpus vectors manifest for '{name}' is missing input_sha256")
            if corpus_input_sha != expected_desc_sha:
                raise ValueError(
                    f"Corpus vectors input_sha256 for '{name}' ({corpus_input_sha}) does not "
                    f"match descriptions file_sha256 ({expected_desc_sha})"
                )

            q_vecs, q_manifest = load_query_vectors(
                active_query_dirs[name], expected_dim=scorer.dim
            )
            if q_manifest.get("model") != scorer.manifest.get("model") or q_manifest.get(
                "revision"
            ) != scorer.manifest.get("revision"):
                raise ValueError(
                    f"Model/revision mismatch for '{name}' between corpus and query vectors"
                )
            if q_vecs.shape[0] != len(query_row_map):
                raise ValueError(
                    f"Query vector rows ({q_vecs.shape[0]}) for '{name}' != "
                    f"expected queries ({len(query_row_map)})"
                )
            query_input_sha = q_manifest.get("input_sha256")
            if not isinstance(query_input_sha, str) or not query_input_sha.strip():
                raise ValueError(f"Query vectors manifest for '{name}' is missing input_sha256")
            if query_input_sha != expected_q_sha:
                raise ValueError(
                    f"Query vectors input_sha256 for '{name}' ({query_input_sha}) does not "
                    f"match queries file_sha256 ({expected_q_sha})"
                )

            if scorer.empty_manifest is not None:
                assert empty_passage_manifest is not None
                expected_ep_sha = str(empty_passage_manifest["file_sha256"])
                empty_input_sha = scorer.empty_manifest.get("input_sha256")
                if not isinstance(empty_input_sha, str) or not empty_input_sha.strip():
                    raise ValueError(
                        f"Empty passage vectors manifest for '{name}' is missing input_sha256"
                    )
                if empty_input_sha != expected_ep_sha:
                    raise ValueError(
                        f"Empty passage vectors input_sha256 for '{name}' ({empty_input_sha}) "
                        f"does not match empty passage file_sha256 ({expected_ep_sha})"
                    )

            scorers[name] = scorer
            query_vectors_by_model[name] = q_vecs
            query_manifests_by_model[name] = q_manifest
            corpus_manifest_shas[name] = _stream_file_sha256(
                Path(active_model_dirs[name]) / "manifest.json"
            )
            query_manifest_shas[name] = _stream_file_sha256(
                Path(active_query_dirs[name]) / "manifest.json"
            )
            empty_manifest_shas[name] = (
                _stream_file_sha256(Path(empty_dir) / "manifest.json")
                if empty_dir is not None
                else None
            )

    # Group eval item indices by survey_date
    eval_indices_by_date: dict[date, list[int]] = {}
    for eval_idx, s_date in enumerate(parsed_survey_dates):
        eval_indices_by_date.setdefault(s_date, []).append(eval_idx)
    sorted_dates = sorted(eval_indices_by_date)

    # Precompute C(q) ground-truth mappings once per date (never passed to matching)
    date_gt_rel_maps: dict[date, list[tuple[dict[int, int], int, int]]] = {}
    eval_R: list[int] = [0] * n_eval
    eval_relevant_in_cq: list[int] = [0] * n_eval
    eval_corpus_sizes: list[int] = [0] * n_eval

    for s_date in sorted_dates:
        date_eval_indices = eval_indices_by_date[s_date]
        mask_date = candidate_corpus_mask(
            item_pub_days,
            item_modalities,
            s_date,
            allowed_modalities=ALLOWED_MODALITIES,
        )
        date_cq_size = int(np.count_nonzero(mask_date))
        if date_cq_size <= 0:
            raise ValueError(f"Empty candidate corpus C(q) for survey date {s_date.isoformat()}")

        rel_maps_for_date: list[tuple[dict[int, int], int, int]] = []
        for eval_idx in date_eval_indices:
            gt_ids = set(eval_items[eval_idx].get("ground_truth", set()))
            rel_by_desc: dict[int, int] = {}
            for gt_pk in gt_ids:
                pk_int = int(gt_pk)
                pos = int(np.searchsorted(item_ids, pk_int))
                if pos < item_ids.size and int(item_ids[pos]) == pk_int and bool(mask_date[pos]):
                    d_idx = int(item_desc_indices[pos])
                    rel_by_desc[d_idx] = rel_by_desc.get(d_idx, 0) + 1
            rel_in_cq = sum(rel_by_desc.values())
            total_rel = len(gt_ids)
            eval_R[eval_idx] = total_rel
            eval_relevant_in_cq[eval_idx] = rel_in_cq
            eval_corpus_sizes[eval_idx] = date_cq_size
            rel_maps_for_date.append((rel_by_desc, rel_in_cq, total_rel))
        date_gt_rel_maps[s_date] = rel_maps_for_date

    # ------------------------------------------------------------------
    # Phase 1: Exact keyword search (name and full queries), 1 scan of descriptions.jsonl.gz
    # ------------------------------------------------------------------
    t_desc_start = time.perf_counter()
    query_tokens_by_eval: list[dict[str, list[str]]] = []
    full_query_texts: list[str] = []
    unique_tokens: set[str] = set()
    empty_query_items = {"name": 0, "full": 0}

    for item in eval_items:
        raw_short = (
            "" if item.get("short_description") is None else str(item.get("short_description"))
        )
        raw_full = compose_query_text(item.get("short_description"), item.get("description"))
        full_query_texts.append(raw_full)

        tok_name = list(dict.fromkeys(tokens(raw_short)))
        tok_full = list(dict.fromkeys(tokens(raw_full)))
        if not tok_name:
            empty_query_items["name"] += 1
        if not tok_full:
            empty_query_items["full"] += 1
        query_tokens_by_eval.append({"name": tok_name, "full": tok_full})
        unique_tokens.update(tok_name)
        unique_tokens.update(tok_full)

    compiled_token_patterns: dict[str, re.Pattern[bytes]] = {
        tok: re.compile(re.escape(tok.encode("utf-8"))) for tok in sorted(unique_tokens)
    }

    exact_N: dict[str, list[int]] = {"name": [0] * n_eval, "full": [0] * n_eval}
    exact_N_distinct: dict[str, list[int]] = {"name": [0] * n_eval, "full": [0] * n_eval}
    exact_r: dict[str, list[int]] = {"name": [0] * n_eval, "full": [0] * n_eval}
    exact_r_distinct: dict[str, list[int]] = {"name": [0] * n_eval, "full": [0] * n_eval}

    def _compute_token_masks_for_block(
        norm_bytes_list: list[bytes],
        non_empty_block: np.ndarray,
    ) -> dict[str, np.ndarray]:
        block_len = len(norm_bytes_list)
        if block_len == 0 or not compiled_token_patterns:
            return {}
        joined = b"\x00".join(norm_bytes_list) + b"\x00"
        lengths = np.fromiter((len(b) for b in norm_bytes_list), dtype=np.int64, count=block_len)
        ends = np.cumsum(lengths + 1, dtype=np.int64)

        tok_masks: dict[str, np.ndarray] = {}
        for tok, pat in compiled_token_patterns.items():
            mask = np.zeros(block_len, dtype=bool)
            pos_arr = np.fromiter((m.start() for m in pat.finditer(joined)), dtype=np.int64)
            if pos_arr.size > 0:
                row_idx = np.searchsorted(ends, pos_arr, side="right")
                mask[row_idx] = True
                mask &= non_empty_block
            tok_masks[tok] = mask
        return tok_masks

    def _match_query_block(
        q_toks: Sequence[str],
        tok_masks: dict[str, np.ndarray],
        non_empty_block: np.ndarray,
    ) -> np.ndarray | None:
        # Purely query + descriptions; never accesses ground truth.
        if not q_toks:
            return None
        matched = tok_masks[q_toks[0]].copy()
        for tok in q_toks[1:]:
            matched &= tok_masks[tok]
            if not np.any(matched):
                return None
        matched &= non_empty_block
        return matched if np.any(matched) else None

    if num_descriptions > 0:
        block_raw: list[bytes] = []
        block_non_empty: list[bool] = []
        b_start = 0

        def _flush_block() -> None:
            nonlocal b_start
            block_len = len(block_raw)
            if block_len == 0:
                return
            b_end = b_start + block_len
            non_empty_arr = np.array(block_non_empty, dtype=bool)
            tok_masks = _compute_token_masks_for_block(block_raw, non_empty_arr)

            # Match each (eval_idx, query_kind) once per block without touching ground truth
            matched_masks_for_block: list[tuple[np.ndarray | None, np.ndarray | None]] = [
                (
                    _match_query_block(query_tokens_by_eval[i]["name"], tok_masks, non_empty_arr),
                    _match_query_block(query_tokens_by_eval[i]["full"], tok_masks, non_empty_arr),
                )
                for i in range(n_eval)
            ]

            block_item_mask = (item_desc_indices >= b_start) & (item_desc_indices < b_end)
            b_desc = item_desc_indices[block_item_mask] - b_start
            b_pub = item_pub_days[block_item_mask]
            b_mod = item_modalities[block_item_mask]

            for s_date in sorted_dates:
                date_cq_mask = candidate_corpus_mask(
                    b_pub, b_mod, s_date, allowed_modalities=ALLOWED_MODALITIES
                )
                block_desc_counts = np.bincount(b_desc[date_cq_mask], minlength=block_len).astype(
                    np.int32
                )
                active_desc_mask = block_desc_counts > 0

                rel_maps = date_gt_rel_maps[s_date]
                for local_idx, eval_idx in enumerate(eval_indices_by_date[s_date]):
                    rel_by_desc = rel_maps[local_idx][0]
                    rel_in_block = [
                        (d - b_start, cnt) for d, cnt in rel_by_desc.items() if b_start <= d < b_end
                    ]
                    for q_slot, q_kind in enumerate(("name", "full")):
                        matched = matched_masks_for_block[eval_idx][q_slot]
                        if matched is None:
                            continue
                        exact_N[q_kind][eval_idx] += int(
                            np.sum(block_desc_counts[matched], dtype=np.int64)
                        )
                        exact_N_distinct[q_kind][eval_idx] += int(
                            np.count_nonzero(matched & active_desc_mask)
                        )
                        if rel_in_block:
                            for rel_offset, rel_cnt in rel_in_block:
                                if matched[rel_offset]:
                                    exact_r[q_kind][eval_idx] += rel_cnt
                                    exact_r_distinct[q_kind][eval_idx] += 1

            block_raw.clear()
            block_non_empty.clear()
            b_start = b_end

        with gzip.open(desc_path, "rt", encoding="utf-8", newline="\n") as fh:
            seen_rows = 0
            for expected_i, line in enumerate(fh):
                obj = json.loads(line)
                if obj.get("i") != expected_i:
                    raise ValueError(
                        f"Descriptions index mismatch at row {expected_i}: got {obj.get('i')!r}"
                    )
                raw_text = str(obj["t"])
                is_non_empty = raw_text != ""
                norm_bytes = (
                    normalize(raw_text).replace("\x00", " ").encode("utf-8")
                    if is_non_empty
                    else b""
                )
                block_raw.append(norm_bytes)
                block_non_empty.append(is_non_empty)
                seen_rows += 1
                if len(block_raw) >= _DESC_BLOCK_SIZE:
                    _flush_block()
            _flush_block()
            if seen_rows != num_descriptions:
                raise ValueError(
                    f"Loaded descriptions rows ({seen_rows}) != manifest rows ({num_descriptions})"
                )

    t_desc_seconds = time.perf_counter() - t_desc_start

    per_item_exact: list[dict[str, dict[str, Any]]] = [{} for _ in range(n_eval)]
    for eval_idx in range(n_eval):
        total_rel = eval_R[eval_idx]
        for q_kind in ("name", "full"):
            n_val = exact_N[q_kind][eval_idx]
            r_val = exact_r[q_kind][eval_idx]
            bounds = expected_rank_bounds([(n_val, r_val)])
            coverage = (r_val / total_rel) if total_rel > 0 else 0.0
            r10 = (
                (r_val * min(10, n_val) / n_val / total_rel)
                if (n_val > 0 and total_rel > 0)
                else 0.0
            )
            per_item_exact[eval_idx][q_kind] = {
                "N": n_val,
                "r": r_val,
                "coverage": coverage,
                "zero_hit": r_val == 0,
                "bounds": bounds,
                "expected_recall_at_10": r10,
                "N_distinct_descriptions": exact_N_distinct[q_kind][eval_idx],
                "r_distinct_descriptions": exact_r_distinct[q_kind][eval_idx],
                "empty_query": len(query_tokens_by_eval[eval_idx][q_kind]) == 0,
            }

    # ------------------------------------------------------------------
    # Phase 2: Full-list BM25 metrics + counterproof
    # ------------------------------------------------------------------
    t_bm25_start = time.perf_counter()
    per_item_methods: list[dict[str, dict[str, Any]]] = [{} for _ in range(n_eval)]
    counterproof_max_diff = 0.0
    counterproof_checks = 0

    def _record_and_check_method(
        *,
        method: str,
        eval_idx: int,
        groups: list[tuple[int, int]],
    ) -> None:
        nonlocal counterproof_max_diff, counterproof_checks
        total_rel = eval_R[eval_idx]
        group_size_sum = 0
        group_rel_sum = 0
        for g, rel in groups:
            group_size_sum += int(g)
            group_rel_sum += int(rel)
        expected_cq_size = eval_corpus_sizes[eval_idx]
        if group_size_sum != expected_cq_size:
            raise ValueError(
                f"Full-list groups size sum ({group_size_sum}) != |C(q)| ({expected_cq_size}) "
                f"at item index {eval_idx} for method '{method}'"
            )
        expected_rel_in_cq = eval_relevant_in_cq[eval_idx]
        if group_rel_sum != expected_rel_in_cq:
            raise ValueError(
                f"Full-list groups relevant sum ({group_rel_sum}) != relevant_in_cq "
                f"({expected_rel_in_cq}) at item index {eval_idx} for method '{method}'"
            )

        bounds = expected_rank_bounds(groups)
        eq_recall: dict[str, float | None] = {}
        for q_kind in ("name", "full"):
            n_exact = per_item_exact[eval_idx][q_kind]["N"]
            if n_exact == 0:
                eq_recall[q_kind] = None
            else:
                eq_recall[q_kind] = compute_expected_recall_at_k_from_groups(
                    groups, total_rel, k=n_exact
                )
        per_item_methods[eval_idx][method] = {
            "bounds": bounds,
            "recall_at_equal_effort": eq_recall,
        }

        if ref_path is not None and method in ref_checked_set:
            item_id = eval_item_ids[eval_idx]
            ref_r10 = ref_recall_scores[item_id][method]
            truncated = truncate_groups_at_k(groups, 10)
            pred_r10 = compute_expected_recall_at_k_from_groups(truncated, total_rel, k=10)
            diff = abs(pred_r10 - ref_r10)
            counterproof_checks += 1
            if diff > counterproof_max_diff:
                counterproof_max_diff = diff
            if diff > COUNTERPROOF_TOLERANCE:
                raise ValueError(
                    f"Counterproof mismatch at item index {eval_idx} for method '{method}': "
                    f"full_list_at_10={pred_r10!r}, reference={ref_r10!r}, "
                    f"diff={diff!r} > {COUNTERPROOF_TOLERANCE}"
                )

    bm25_corpus = SparseBM25Corpus.from_jsonl_gz(desc_path)
    if bm25_corpus.num_descriptions != num_descriptions:
        raise ValueError(
            f"Loaded BM25 descriptions ({bm25_corpus.num_descriptions}) != "
            f"manifest rows ({num_descriptions})"
        )

    for s_date in sorted_dates:
        date_eval_indices = eval_indices_by_date[s_date]
        mask_date = candidate_corpus_mask(
            item_pub_days,
            item_modalities,
            s_date,
            allowed_modalities=ALLOWED_MODALITIES,
        )
        cq_desc_idx = item_desc_indices[mask_date]
        corpus_size = int(cq_desc_idx.size)
        non_empty_mask = cq_desc_idx >= 0
        empty_count = int(np.count_nonzero(~non_empty_mask))
        desc_counts = np.bincount(cq_desc_idx[non_empty_mask], minlength=num_descriptions).astype(
            np.int32
        )
        del mask_date, cq_desc_idx, non_empty_mask

        date_query_terms = {
            tok
            for eval_idx in date_eval_indices
            for tok in tokenize_bm25(full_query_texts[eval_idx])
        }
        date_model = bm25_corpus.build_date_model(
            desc_counts,
            empty_count=empty_count,
            k1=bm25_k1,
            b=bm25_b,
            epsilon=bm25_epsilon,
            query_terms=date_query_terms,
        )
        rel_maps = date_gt_rel_maps[s_date]
        for local_idx, eval_idx in enumerate(date_eval_indices):
            rel_by_desc, total_rel_in_cq, _total_rel = rel_maps[local_idx]
            nz_desc_idx, nz_scores = date_model.score_nonzero_descriptions(
                full_query_texts[eval_idx]
            )
            groups = _build_bm25_full_groups(
                nz_desc_idx,
                nz_scores,
                desc_counts=desc_counts,
                corpus_size=corpus_size,
                rel_by_desc=rel_by_desc,
                total_rel_in_cq=total_rel_in_cq,
            )
            _record_and_check_method(method="bm25", eval_idx=eval_idx, groups=groups)
        del date_model, desc_counts

    del bm25_corpus
    gc.collect()
    t_bm25_seconds = time.perf_counter() - t_bm25_start

    # ------------------------------------------------------------------
    # Phase 3: Full-list dense vector model metrics + counterproof
    # ------------------------------------------------------------------
    t_vectors_start = time.perf_counter()
    for name in candidate_names:
        scorer = scorers[name]
        q_vecs_all = query_vectors_by_model[name]
        batch_cap = max(1, _MAX_SCORE_BUFFER_BYTES // (4 * max(1, num_descriptions)))

        for s_date in sorted_dates:
            date_eval_indices = eval_indices_by_date[s_date]
            mask_date = candidate_corpus_mask(
                item_pub_days,
                item_modalities,
                s_date,
                allowed_modalities=ALLOWED_MODALITIES,
            )
            cq_desc_idx = item_desc_indices[mask_date]
            non_empty_mask = cq_desc_idx >= 0
            empty_count = int(np.count_nonzero(~non_empty_mask))
            desc_counts = np.bincount(
                cq_desc_idx[non_empty_mask], minlength=num_descriptions
            ).astype(np.int32)
            del mask_date, cq_desc_idx, non_empty_mask

            active_desc = np.flatnonzero(desc_counts > 0)
            active_counts = desc_counts[active_desc].astype(np.int64, copy=False)
            if empty_count > 0:
                c_all = np.append(active_counts, np.int64(empty_count))
            else:
                c_all = active_counts

            rel_maps = date_gt_rel_maps[s_date]
            n_date = len(date_eval_indices)

            for batch_start in range(0, n_date, batch_cap):
                batch_end = min(n_date, batch_start + batch_cap)
                batch_indices = date_eval_indices[batch_start:batch_end]
                batch_q_rows = [query_row_map[eval_item_ids[idx]] for idx in batch_indices]
                batch_q_f32 = np.asarray(q_vecs_all[batch_q_rows], dtype=np.float32)

                b_size = len(batch_indices)
                score_buf = np.empty((b_size, num_descriptions), dtype=np.float32)
                empty_scores = np.zeros(b_size, dtype=np.float32)

                offset = 0
                for chunk_path, chunk_rows in scorer._chunk_specs:
                    chunk_arr = np.load(chunk_path, mmap_mode="r")
                    if empty_count > 0 and offset == 0:
                        assert scorer.empty_vector is not None
                        combined = np.vstack([chunk_arr, scorer.empty_vector[None, :]])
                        del chunk_arr
                        full_scores = np.matmul(batch_q_f32, combined.T)
                        del combined
                        score_buf[:, offset : offset + chunk_rows] = full_scores[:, :chunk_rows]
                        empty_scores[:] = full_scores[:, chunk_rows]
                        del full_scores
                    else:
                        score_buf[:, offset : offset + chunk_rows] = np.matmul(
                            batch_q_f32, chunk_arr.T
                        )
                        del chunk_arr
                    offset += chunk_rows

                for b_idx, local_offset in enumerate(range(batch_start, batch_end)):
                    eval_idx = date_eval_indices[local_offset]
                    rel_by_desc = rel_maps[local_offset][0]
                    q_row_scores = score_buf[b_idx]
                    s_active = q_row_scores[active_desc]
                    if empty_count > 0:
                        e_score = np.float32(empty_scores[b_idx])
                        s_all = np.append(s_active, e_score)
                    else:
                        e_score = np.float32(0.0)
                        s_all = s_active

                    order = np.argsort(-s_all, kind="stable")
                    s_sorted = s_all[order]
                    c_sorted = c_all[order]
                    rel_scores_and_counts = [
                        (e_score if d_rel == -1 else q_row_scores[d_rel], cnt)
                        for d_rel, cnt in rel_by_desc.items()
                    ]
                    groups = _build_full_groups_from_sorted_scores(
                        s_sorted, c_sorted, rel_scores_and_counts
                    )
                    _record_and_check_method(method=name, eval_idx=eval_idx, groups=groups)

                del score_buf, empty_scores, batch_q_f32
            del desc_counts, active_desc, active_counts, c_all

    t_vectors_seconds = time.perf_counter() - t_vectors_start

    # ------------------------------------------------------------------
    # Build per_item, aggregates, provenance
    # ------------------------------------------------------------------
    per_item: dict[str, dict[str, Any]] = {}
    for eval_idx, item_id in enumerate(eval_item_ids):
        per_item[item_id] = {
            "R": eval_R[eval_idx],
            "relevant_in_cq": eval_relevant_in_cq[eval_idx],
            "exact": per_item_exact[eval_idx],
            "methods": per_item_methods[eval_idx],
        }

    agg_exact: dict[str, dict[str, Any]] = {}
    for q_kind in ("name", "full"):
        n_vals = np.array([per_item_exact[i][q_kind]["N"] for i in range(n_eval)], dtype=np.float64)
        q0, q25, q50, q75, q100 = np.quantile(n_vals, [0.0, 0.25, 0.5, 0.75, 1.0]).tolist()
        coverages = [per_item_exact[i][q_kind]["coverage"] for i in range(n_eval)]
        zero_hit_count = sum(1 for i in range(n_eval) if per_item_exact[i][q_kind]["zero_hit"])
        hits_count, pos_summary = _compute_positions_summary(
            [per_item_exact[i][q_kind]["bounds"] for i in range(n_eval)]
        )
        agg_exact[q_kind] = {
            "N": {
                "min": int(q0),
                "q25": float(q25),
                "median": float(q50),
                "q75": float(q75),
                "max": int(q100),
            },
            "mean_coverage": float(np.mean(coverages)),
            "zero_hit_count": zero_hit_count,
            "zero_hit_fraction": zero_hit_count / n_eval,
            "hits_count": hits_count,
            "empty_query_items": empty_query_items[q_kind],
            "positions_among_hits": pos_summary,
        }

    agg_methods: dict[str, dict[str, Any]] = {}
    for method in all_method_names:
        hits_count, pos_summary = _compute_positions_summary(
            [per_item_methods[i][method]["bounds"] for i in range(n_eval)]
        )
        eq_agg: dict[str, dict[str, Any]] = {}
        for q_kind in ("name", "full"):
            vals = [
                per_item_methods[i][method]["recall_at_equal_effort"][q_kind] for i in range(n_eval)
            ]
            non_null = [float(v) for v in vals if v is not None]
            eq_agg[q_kind] = {
                "mean": float(np.mean(non_null)) if non_null else None,
                "non_null_count": len(non_null),
                "null_count": len(vals) - len(non_null),
            }
        agg_methods[method] = {
            "hits_count": hits_count,
            "positions_among_hits": pos_summary,
            "recall_at_equal_effort": eq_agg,
        }

    t_total = time.perf_counter() - t_start
    provenance: dict[str, Any] = {
        "descriptions_manifest": desc_manifest,
        "descriptions_manifest_sha256": desc_manifest_sha256,
        "items_manifest": items_manifest,
        "items_manifest_sha256": items_manifest_sha256,
        "queries_manifest": queries_manifest,
        "queries_manifest_sha256": queries_manifest_sha256,
        "empty_passage_manifest": empty_passage_manifest,
        "empty_passage_manifest_sha256": empty_passage_manifest_sha256,
        "bm25_replica": {
            "implementation": "SparseBM25Corpus (rank_bm25==0.2.2)",
            "k1": float(bm25_k1),
            "b": float(bm25_b),
            "epsilon": float(bm25_epsilon),
        },
        "bm25_grid": copy.deepcopy(bm25_grid) if bm25_grid is not None else None,
        "bm25_params_source": (
            copy.deepcopy(bm25_params_source) if bm25_params_source is not None else None
        ),
        "vectors": {
            name: {
                "corpus": scorers[name].provenance(),
                "corpus_manifest_sha256": corpus_manifest_shas[name],
                "queries": vectors_provenance_summary(query_manifests_by_model[name]),
                "query_manifest_sha256": query_manifest_shas[name],
                "empty_manifest_sha256": empty_manifest_shas[name],
            }
            for name in candidate_names
        },
        "reference_output": (
            {
                "path": str(ref_path),
                "file_sha256": ref_sha256,
                "checked_items": n_eval,
                "checked_methods": ref_checked_methods,
                "max_abs_diff": counterproof_max_diff,
                "tolerance": COUNTERPROOF_TOLERANCE,
                "passed": bool(
                    ref_checked_methods == all_method_names
                    and counterproof_checks == n_eval * len(all_method_names)
                ),
            }
            if ref_path is not None
            else None
        ),
        "timing": {
            "total_seconds": t_total,
            "descriptions_scan_seconds": t_desc_seconds,
            "bm25_seconds": t_bm25_seconds,
            "vectors_seconds": t_vectors_seconds,
        },
    }

    return {
        "split": split_name,
        "split_hash": split_hash,
        "synthetic": synthetic,
        "items_count": n_eval,
        "empty_query_items": empty_query_items,
        "definitions": _build_definitions_block(
            bm25_k1=float(bm25_k1),
            bm25_b=float(bm25_b),
            bm25_epsilon=float(bm25_epsilon),
        ),
        "per_item": per_item,
        "aggregates": {
            "exact": agg_exact,
            "methods": agg_methods,
        },
        "provenance": provenance,
    }
