"""National-scale R1 and R2 runner combining BM25Okapi replica and ExactVectorScorer."""

from __future__ import annotations

import copy
import gzip
import hashlib
import heapq
import itertools
import json
import time
from collections.abc import Callable, Sequence
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import numpy as np

from evaluation.battery.bm25_replica import BM25DateModel, SparseBM25Corpus, tokenize_bm25
from evaluation.battery.exact_vector import (
    ExactVectorScorer,
    load_query_vectors,
    vectors_provenance_summary,
)
from evaluation.battery.price_index import DatePriceIndex
from evaluation.benchmark import (
    ALLOWED_MODALITIES,
    R2_SIGMAS,
    R2PrefixGroup,
    bootstrap_paired_difference,
    candidate_corpus_mask,
    compute_expected_mrr_at_k_from_groups,
    compute_expected_recall_at_k_from_groups,
    compute_expected_success_at_k_from_groups,
    compute_tie_sensitivity_from_groups,
    evaluate_item_r2,
    evaluate_r1_acceptance,
    permutation_test_paired,
    select_finalist,
    summarize_r2_results,
)

DEFAULT_LENGTH_MODEL = "PORTULAN/serafim-100m-portuguese-pt-sentence-encoder-ir"  # eval-only: R1
DEFAULT_LENGTH_REVISION = "f27c45d197ea6541dd071b1d992ec91776ee76bd"
DEFAULT_LENGTH_THRESHOLD = 128
_LARGE_TIE_GROUP_DESC_THRESHOLD = 1000
_HASH_CHUNK_BYTES = 1024 * 1024

BM25_GRID_K1: tuple[float, ...] = (0.9, 1.2, 1.5, 2.0)
BM25_GRID_B: tuple[float, ...] = (0.4, 0.75, 0.9)
BM25_GRID_EPSILON: float = 0.25
_R1_METRIC_NAMES: tuple[str, ...] = (
    "recall_at_1",
    "recall_at_5",
    "recall_at_10",
    "recall_at_20",
    "mrr_at_20",
    "success_at_10",
)


def load_length_tokenizer(
    model: str = DEFAULT_LENGTH_MODEL,
    revision: str = DEFAULT_LENGTH_REVISION,
) -> Any:
    """Load the tokenizer used to count item description tokens for length strata."""
    from transformers import AutoTokenizer

    return AutoTokenizer.from_pretrained(model, revision=revision)


def is_long_description(
    text: str,
    tokenizer: Any,
    *,
    threshold: int = DEFAULT_LENGTH_THRESHOLD,
) -> bool:
    """Return True if tokenized description (no prefix, no truncation) exceeds threshold."""
    if not text:
        return False
    input_ids = tokenizer(text, add_special_tokens=True)["input_ids"]
    return len(input_ids) > threshold


def _read_descriptions_subset(desc_path: Path, needed_indices: set[int]) -> dict[int, str]:
    if not needed_indices:
        return {}
    texts: dict[int, str] = {}
    remaining = len(needed_indices)
    with gzip.open(desc_path, "rt", encoding="utf-8", newline="\n") as fh:
        for expected_i, line in enumerate(fh):
            if expected_i not in needed_indices:
                continue
            obj = json.loads(line)
            if obj.get("i") != expected_i:
                raise ValueError(
                    f"Descriptions index mismatch at row {expected_i}: got {obj.get('i')!r}"
                )
            texts[expected_i] = str(obj["t"])
            remaining -= 1
            if remaining == 0:
                break
    if len(texts) != len(needed_indices):
        missing = sorted(needed_indices - set(texts.keys()))
        raise ValueError(f"Missing description indices in {desc_path}: {missing[:5]}")
    return texts


def _stream_file_sha256(path: Path, *, chunk_size: int = _HASH_CHUNK_BYTES) -> str:
    """Compute SHA-256 hex digest of a file by streaming raw bytes."""
    hasher = hashlib.sha256()
    with open(path, "rb") as fh:
        while chunk := fh.read(chunk_size):
            hasher.update(chunk)
    return hasher.hexdigest()


def parse_named_dir_specs(specs: Sequence[str], *, flag_name: str) -> dict[str, Path]:
    """Parse repeatable `name=path` CLI arguments into validated `{name: Path}` mapping."""
    parsed: dict[str, Path] = {}
    for raw in specs:
        if "=" not in raw:
            raise ValueError(f"Invalid {flag_name} value '{raw}'; expected name=/path/to/dir")
        name, dir_str = raw.split("=", 1)
        name = name.strip()
        dir_str = dir_str.strip()
        if not name or not dir_str:
            raise ValueError(f"Invalid {flag_name} value '{raw}'; expected non-empty name and path")
        if name == "bm25":
            raise ValueError(f"Method name 'bm25' is reserved for the baseline ({flag_name})")
        if name in parsed:
            raise ValueError(f"Duplicate method name '{name}' passed via {flag_name}")
        dir_path = Path(dir_str)
        if not dir_path.is_dir():
            raise ValueError(f"Directory for '{name}' ({flag_name}) does not exist: {dir_path}")
        parsed[name] = dir_path
    return parsed


def _load_descriptions_manifest(descriptions_path: Path) -> dict[str, Any]:
    if not descriptions_path.is_file():
        raise ValueError(f"Descriptions file does not exist: {descriptions_path}")
    manifest_path = Path(f"{descriptions_path}.manifest.json")
    if not manifest_path.is_file():
        raise ValueError(f"Descriptions manifest does not exist: {manifest_path}")
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Invalid descriptions manifest: {manifest_path}") from exc
    if (
        not isinstance(manifest, dict)
        or isinstance(manifest.get("rows"), bool)
        or not isinstance(manifest.get("rows"), int)
    ):
        raise ValueError(f"Malformed descriptions manifest: {manifest_path}")
    file_sha = manifest.get("file_sha256")
    if not isinstance(file_sha, str) or not file_sha.strip():
        raise ValueError(f"Descriptions manifest missing file_sha256: {manifest_path}")
    actual_sha = _stream_file_sha256(descriptions_path)
    if actual_sha != file_sha:
        raise ValueError(
            f"Descriptions file SHA-256 ({actual_sha}) does not match manifest "
            f"file_sha256 ({file_sha}): {descriptions_path}"
        )
    return manifest


def _load_items_index(
    items_index_path: Path,
    *,
    desc_manifest: dict[str, Any],
) -> tuple[
    dict[str, Any],
    np.ndarray,
    np.ndarray,
    np.ndarray,
    np.ndarray,
    np.ndarray,
    np.ndarray,
    list[str],
]:
    if not items_index_path.is_file():
        raise ValueError(f"Items index file does not exist: {items_index_path}")
    manifest_path = Path(f"{items_index_path}.manifest.json")
    if not manifest_path.is_file():
        raise ValueError(f"Items index manifest does not exist: {manifest_path}")
    try:
        items_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Invalid items index manifest: {manifest_path}") from exc

    if not isinstance(items_manifest, dict):
        raise ValueError(f"Malformed items index manifest: {manifest_path}")

    if items_manifest.get("format") != 2:
        raise ValueError(
            f"Items index manifest {manifest_path} has format {items_manifest.get('format')!r}; "
            "format 2 with 'price', 'unit', and 'unit_vocab' is required for national R2 "
            "evaluation (re-export items.npz with export_public_items_index)"
        )

    raw_vocab = items_manifest.get("unit_vocab")
    if not isinstance(raw_vocab, list) or not all(isinstance(u, str) for u in raw_vocab):
        raise ValueError(
            f"Items index manifest {manifest_path} is missing a valid 'unit_vocab' list "
            "required for national R2 evaluation"
        )
    unit_vocab = list(raw_vocab)

    desc_rows = int(desc_manifest["rows"])
    if items_manifest.get("descriptions_rows") != desc_rows:
        raise ValueError(
            f"Items manifest descriptions_rows ({items_manifest.get('descriptions_rows')}) "
            f"does not match descriptions manifest rows ({desc_rows})"
        )
    if items_manifest.get("descriptions_content_sha256") != desc_manifest.get("content_sha256"):
        raise ValueError(
            "Items manifest descriptions_content_sha256 does not match descriptions manifest"
        )

    with np.load(items_index_path, allow_pickle=False) as npz:
        required_arrays = {
            "item_id",
            "description_index",
            "published_on",
            "modality",
            "price",
            "unit",
        }
        if not required_arrays.issubset(npz.files):
            missing = sorted(required_arrays - set(npz.files))
            raise ValueError(
                f"Items index {items_index_path} missing arrays required for R2 evaluation: "
                f"{missing} (re-export items.npz with export_public_items_index)"
            )
        if not np.issubdtype(npz["price"].dtype, np.floating):
            raise ValueError(
                f"Items index 'price' array must have floating dtype, got {npz['price'].dtype}"
            )
        if not np.issubdtype(npz["unit"].dtype, np.integer):
            raise ValueError(
                f"Items index 'unit' array must have integer dtype, got {npz['unit'].dtype}"
            )
        item_ids = np.asarray(npz["item_id"], dtype=np.int64)
        desc_indices = np.asarray(npz["description_index"], dtype=np.int32)
        pub_days = np.asarray(npz["published_on"], dtype=np.int32)
        modalities = np.asarray(npz["modality"], dtype=np.int8)
        prices = np.asarray(npz["price"], dtype=np.float64)
        unit_codes = np.asarray(npz["unit"], dtype=np.int32)

    expected_rows = int(items_manifest["rows"])
    for name, arr in (
        ("item_id", item_ids),
        ("description_index", desc_indices),
        ("published_on", pub_days),
        ("modality", modalities),
        ("price", prices),
        ("unit", unit_codes),
    ):
        if arr.ndim != 1 or arr.shape[0] != expected_rows:
            raise ValueError(
                f"Items index array '{name}' shape {arr.shape} != expected ({expected_rows},)"
            )

    if item_ids.size > 1 and not bool(np.all(item_ids[:-1] < item_ids[1:])):
        raise ValueError(f"Items index item_id array is not strictly ascending: {items_index_path}")

    if desc_indices.size > 0 and (
        int(desc_indices.min()) < -1 or int(desc_indices.max()) >= desc_rows
    ):
        raise ValueError("Items index contains out-of-range description_index values")

    if unit_codes.size > 0 and (
        int(unit_codes.min()) < 0 or int(unit_codes.max()) >= len(unit_vocab)
    ):
        raise ValueError("Items index contains out-of-range unit codes relative to unit_vocab")

    if prices.size > 0:
        if bool(np.any(np.isinf(prices))):
            raise ValueError("Items index contains infinite price values")
        finite_prices = prices[np.isfinite(prices)]
        if finite_prices.size > 0 and bool(np.any(finite_prices <= 0)):
            raise ValueError("Items index contains non-positive finite price values")

    return (
        items_manifest,
        item_ids,
        desc_indices,
        pub_days,
        modalities,
        prices,
        unit_codes,
        unit_vocab,
    )


def _resolve_query_row_map(
    eval_items: Sequence[dict[str, Any]],
    all_query_items: Sequence[dict[str, Any]] | None,
    queries_manifest_path: Path | None,
    queries_path: Path | None = None,
) -> tuple[dict[str, int], dict[str, Any]]:
    del all_query_items
    if queries_manifest_path is None:
        raise ValueError("Queries manifest path is required to verify query vector alignment")
    if not queries_manifest_path.is_file():
        raise ValueError(f"Queries manifest does not exist: {queries_manifest_path}")
    try:
        queries_manifest = json.loads(queries_manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Invalid queries manifest: {queries_manifest_path}") from exc
    if not isinstance(queries_manifest, dict) or not isinstance(
        queries_manifest.get("item_ids"), list
    ):
        raise ValueError(f"Malformed queries manifest: {queries_manifest_path}")
    q_file_sha = queries_manifest.get("file_sha256")
    if not isinstance(q_file_sha, str) or not q_file_sha.strip():
        raise ValueError(f"Queries manifest missing file_sha256: {queries_manifest_path}")

    if queries_path is not None:
        resolved_q_path = queries_path
    elif queries_manifest_path.name.endswith(".manifest.json"):
        resolved_q_path = Path(str(queries_manifest_path).removesuffix(".manifest.json"))
    else:
        raise ValueError(
            f"Queries file path cannot be inferred from manifest {queries_manifest_path}; "
            "pass queries_path explicitly"
        )
    if not resolved_q_path.is_file():
        raise ValueError(f"Queries file does not exist: {resolved_q_path}")
    actual_q_sha = _stream_file_sha256(resolved_q_path)
    if actual_q_sha != q_file_sha:
        raise ValueError(
            f"Queries file SHA-256 ({actual_q_sha}) does not match manifest "
            f"file_sha256 ({q_file_sha}): {resolved_q_path}"
        )

    ordered_ids = [str(x) for x in queries_manifest["item_ids"]]

    if len(set(ordered_ids)) != len(ordered_ids):
        raise ValueError("Duplicate item_id values in query ordering")

    row_map = {item_id: idx for idx, item_id in enumerate(ordered_ids)}
    missing_count = sum(1 for item in eval_items if str(item["item_id"]) not in row_map)
    if missing_count > 0:
        raise ValueError(f"{missing_count} evaluation item(s) are missing from queries index")
    return row_map, queries_manifest


def _load_empty_passage_manifest(
    empty_passage_path: Path | None,
    *,
    queries_manifest: dict[str, Any],
    queries_manifest_path: Path,
) -> dict[str, Any]:
    if empty_passage_path is not None:
        resolved_ep_path = empty_passage_path
    elif (
        isinstance(queries_manifest.get("empty_passage_path"), str)
        and queries_manifest["empty_passage_path"].strip()
    ):
        resolved_ep_path = Path(queries_manifest["empty_passage_path"])
    else:
        resolved_ep_path = queries_manifest_path.parent / "empty_passage.jsonl.gz"

    ep_manifest_path = Path(f"{resolved_ep_path}.manifest.json")
    if not ep_manifest_path.is_file():
        raise ValueError(f"Missing empty passage manifest: {ep_manifest_path}")
    try:
        ep_manifest = json.loads(ep_manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Invalid empty passage manifest: {ep_manifest_path}") from exc
    if not isinstance(ep_manifest, dict):
        raise ValueError(f"Malformed empty passage manifest: {ep_manifest_path}")
    ep_file_sha = ep_manifest.get("file_sha256")
    if not isinstance(ep_file_sha, str) or not ep_file_sha.strip():
        raise ValueError(f"Empty passage manifest missing file_sha256: {ep_manifest_path}")
    expected_from_queries = queries_manifest.get("empty_passage_file_sha256")
    if (
        isinstance(expected_from_queries, str)
        and expected_from_queries.strip()
        and expected_from_queries != ep_file_sha
    ):
        raise ValueError(
            "Empty passage manifest file_sha256 does not match queries manifest "
            "empty_passage_file_sha256"
        )
    if not resolved_ep_path.is_file():
        raise ValueError(f"Empty passage file does not exist: {resolved_ep_path}")
    actual_ep_sha = _stream_file_sha256(resolved_ep_path)
    if actual_ep_sha != ep_file_sha:
        raise ValueError(
            f"Empty passage file SHA-256 ({actual_ep_sha}) does not match manifest "
            f"file_sha256 ({ep_file_sha}): {resolved_ep_path}"
        )
    return ep_manifest


def _top_ids_for_desc_group(
    group_descs: list[int],
    remaining: int,
    *,
    cq_item_ids: np.ndarray,
    cq_desc_idx: np.ndarray,
    cq_ids_by_desc: np.ndarray,
    desc_indptr: np.ndarray,
    cq_ids_empty: np.ndarray,
) -> list[int]:
    if remaining <= 0 or not group_descs:
        return []

    def _slice_for_desc(d: int) -> np.ndarray:
        if d == -1:
            return cq_ids_empty[:remaining]
        start = int(desc_indptr[d])
        end = min(int(desc_indptr[d + 1]), start + remaining)
        return cq_ids_by_desc[start:end]

    if len(group_descs) == 1:
        return _slice_for_desc(group_descs[0]).astype(int).tolist()
    if len(group_descs) > _LARGE_TIE_GROUP_DESC_THRESHOLD:
        wanted = set(group_descs)
        out: list[int] = []
        for item_pk, d_idx in zip(cq_item_ids, cq_desc_idx, strict=True):
            if int(d_idx) in wanted:
                out.append(int(item_pk))
                if len(out) >= remaining:
                    break
        return out

    slices = [_slice_for_desc(d).astype(int).tolist() for d in group_descs]
    return list(itertools.islice(heapq.merge(*slices), remaining))


def _top_ids_for_complement_group(
    excluded_descs: set[int],
    remaining: int,
    *,
    cq_item_ids: np.ndarray,
    cq_desc_idx: np.ndarray,
) -> list[int]:
    if remaining <= 0:
        return []
    out: list[int] = []
    for item_pk, d_idx in zip(cq_item_ids, cq_desc_idx, strict=True):
        if int(d_idx) not in excluded_descs:
            out.append(int(item_pk))
            if len(out) >= remaining:
                break
    return out


def _record_top10_scored_group(
    top10_ties_out: dict[str, Any] | None,
    *,
    offset: int,
    group_size: int,
    group_descs: Sequence[int],
    desc_counts: np.ndarray,
    empty_count: int,
) -> None:
    if top10_ties_out is None or offset >= 10 or group_size <= 0:
        return
    active_descs = sorted(
        (
            (int(d), int(empty_count if d == -1 else desc_counts[d]))
            for d in group_descs
            if (empty_count if d == -1 else int(desc_counts[d])) > 0
        ),
        key=lambda pair: pair[0],
    )
    if offset + group_size <= 10:
        top10_ties_out["full_groups"].append(
            {
                "start_pos": offset + 1,
                "end_pos": offset + group_size,
                "size": group_size,
                "descriptions": [{"desc_index": d, "count": c} for d, c in active_descs],
            }
        )
    else:
        slots = 10 - offset
        if len(active_descs) <= _LARGE_TIE_GROUP_DESC_THRESHOLD:
            top10_ties_out["boundary_group"] = {
                "start_pos": offset + 1,
                "end_pos": 10,
                "slots": slots,
                "size": group_size,
                "kind": "include",
                "desc_indices": [d for d, _c in active_descs],
            }
        else:
            active_all = set(np.flatnonzero(desc_counts > 0).tolist())
            if empty_count > 0:
                active_all.add(-1)
            group_set = {d for d, _c in active_descs}
            excluded = sorted(active_all - group_set)
            if len(excluded) < len(active_descs):
                top10_ties_out["boundary_group"] = {
                    "start_pos": offset + 1,
                    "end_pos": 10,
                    "slots": slots,
                    "size": group_size,
                    "kind": "complement",
                    "excluded_desc_indices": excluded,
                }
            else:
                top10_ties_out["boundary_group"] = {
                    "start_pos": offset + 1,
                    "end_pos": 10,
                    "slots": slots,
                    "size": group_size,
                    "kind": "include",
                    "desc_indices": [d for d, _c in active_descs],
                }


def _build_r2_prefix_for_desc_group(
    score: float,
    group_descs: list[int],
    *,
    cq_ids_by_desc: np.ndarray,
    cq_prices_by_desc: np.ndarray,
    cq_units_by_desc: np.ndarray,
    desc_indptr: np.ndarray,
    cq_ids_empty: np.ndarray,
    cq_prices_empty: np.ndarray,
    cq_units_empty: np.ndarray,
    unit_vocab: Sequence[str],
) -> R2PrefixGroup:
    def _slice_triple(d: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        if d == -1:
            return cq_ids_empty, cq_prices_empty, cq_units_empty
        start = int(desc_indptr[d])
        end = int(desc_indptr[d + 1])
        return (
            cq_ids_by_desc[start:end],
            cq_prices_by_desc[start:end],
            cq_units_by_desc[start:end],
        )

    if not group_descs:
        return R2PrefixGroup(
            score=score,
            ids=np.empty(0, dtype=np.int64),
            prices=np.empty(0, dtype=np.float64),
            units=np.empty(0, dtype=np.int32),
            unit_vocab=unit_vocab,
        )
    if len(group_descs) == 1:
        ids_arr, prices_arr, units_arr = _slice_triple(group_descs[0])
    else:
        triples = [_slice_triple(d) for d in group_descs]
        ids_arr = np.concatenate([t[0] for t in triples])
        prices_arr = np.concatenate([t[1] for t in triples])
        units_arr = np.concatenate([t[2] for t in triples])
        sort_idx = np.argsort(ids_arr, kind="mergesort")
        ids_arr = ids_arr[sort_idx]
        prices_arr = prices_arr[sort_idx]
        units_arr = units_arr[sort_idx]

    return R2PrefixGroup(
        score=score,
        ids=ids_arr,
        prices=prices_arr,
        units=units_arr,
        unit_vocab=unit_vocab,
    )


def _build_groups_and_top_ids_from_scored_descriptions(
    desc_indices: np.ndarray,
    scores: np.ndarray,
    *,
    desc_counts: np.ndarray,
    empty_count: int,
    rel_by_desc: dict[int, int],
    cq_item_ids: np.ndarray,
    cq_desc_idx: np.ndarray,
    cq_ids_by_desc: np.ndarray,
    desc_indptr: np.ndarray,
    cq_ids_empty: np.ndarray,
    top_n: int,
    collect_r2_prefix: bool = False,
    cq_prices_by_desc: np.ndarray | None = None,
    cq_units_by_desc: np.ndarray | None = None,
    cq_prices_empty: np.ndarray | None = None,
    cq_units_empty: np.ndarray | None = None,
    unit_vocab: Sequence[str] = (),
    top10_ties_out: dict[str, Any] | None = None,
) -> tuple[list[tuple[int, int]], list[int], list[R2PrefixGroup]]:
    limit = max(20, top_n)
    groups: list[tuple[int, int]] = []
    top_ids: list[int] = []
    r2_prefix: list[R2PrefixGroup] = []
    offset = 0
    n = len(desc_indices)
    idx = 0

    while idx < n and (offset < limit or len(top_ids) < top_n):
        cur_score = float(scores[idx])
        end = idx + 1
        while end < n and float(scores[end]) == cur_score:
            end += 1

        group_descs = [int(desc_indices[pos]) for pos in range(idx, end)]
        group_size = sum(empty_count if d == -1 else int(desc_counts[d]) for d in group_descs)
        group_rel = sum(rel_by_desc.get(d, 0) for d in group_descs)

        if offset < limit:
            groups.append((group_size, group_rel))
        _record_top10_scored_group(
            top10_ties_out,
            offset=offset,
            group_size=group_size,
            group_descs=group_descs,
            desc_counts=desc_counts,
            empty_count=empty_count,
        )

        if collect_r2_prefix and offset < top_n and group_size > 0:
            assert cq_prices_by_desc is not None and cq_units_by_desc is not None
            assert cq_prices_empty is not None and cq_units_empty is not None
            r2_prefix.append(
                _build_r2_prefix_for_desc_group(
                    cur_score,
                    group_descs,
                    cq_ids_by_desc=cq_ids_by_desc,
                    cq_prices_by_desc=cq_prices_by_desc,
                    cq_units_by_desc=cq_units_by_desc,
                    desc_indptr=desc_indptr,
                    cq_ids_empty=cq_ids_empty,
                    cq_prices_empty=cq_prices_empty,
                    cq_units_empty=cq_units_empty,
                    unit_vocab=unit_vocab,
                )
            )

        offset += group_size

        if len(top_ids) < top_n:
            top_ids.extend(
                _top_ids_for_desc_group(
                    group_descs,
                    top_n - len(top_ids),
                    cq_item_ids=cq_item_ids,
                    cq_desc_idx=cq_desc_idx,
                    cq_ids_by_desc=cq_ids_by_desc,
                    desc_indptr=desc_indptr,
                    cq_ids_empty=cq_ids_empty,
                )
            )
        idx = end

    return groups, top_ids, r2_prefix


def _build_bm25_groups_and_top_ids(
    date_model: BM25DateModel,
    query_text: str,
    *,
    desc_counts: np.ndarray,
    corpus_size: int,
    rel_by_desc: dict[int, int],
    total_rel_in_cq: int,
    cq_item_ids: np.ndarray,
    cq_desc_idx: np.ndarray,
    cq_ids_by_desc: np.ndarray,
    desc_indptr: np.ndarray,
    cq_ids_empty: np.ndarray,
    top_n: int,
    top10_ties_out: dict[str, Any] | None = None,
) -> tuple[list[tuple[int, int]], list[int]]:
    nz_desc_idx, nz_scores = date_model.score_nonzero_descriptions(query_text)
    limit = max(20, top_n)
    groups: list[tuple[int, int]] = []
    top_ids: list[int] = []
    offset = 0

    # Partition non-zero scores into positive (> 0) and negative (< 0)
    pos_split = int(np.searchsorted(-nz_scores, 0.0, side="left")) if nz_scores.size else 0
    neg_start = int(np.searchsorted(-nz_scores, 0.0, side="right")) if nz_scores.size else 0

    def _consume_slice(slice_idx: np.ndarray, slice_scores: np.ndarray) -> None:
        nonlocal offset
        m = len(slice_idx)
        pos = 0
        while pos < m and (offset < limit or len(top_ids) < top_n):
            cur_score = float(slice_scores[pos])
            end = pos + 1
            while end < m and float(slice_scores[end]) == cur_score:
                end += 1

            group_descs = [int(slice_idx[p]) for p in range(pos, end)]
            group_size = sum(int(desc_counts[d]) for d in group_descs)
            group_rel = sum(rel_by_desc.get(d, 0) for d in group_descs)

            if offset < limit:
                groups.append((group_size, group_rel))
            _record_top10_scored_group(
                top10_ties_out,
                offset=offset,
                group_size=group_size,
                group_descs=group_descs,
                desc_counts=desc_counts,
                empty_count=int(cq_ids_empty.size),
            )
            offset += group_size

            if len(top_ids) < top_n:
                top_ids.extend(
                    _top_ids_for_desc_group(
                        group_descs,
                        top_n - len(top_ids),
                        cq_item_ids=cq_item_ids,
                        cq_desc_idx=cq_desc_idx,
                        cq_ids_by_desc=cq_ids_by_desc,
                        desc_indptr=desc_indptr,
                        cq_ids_empty=cq_ids_empty,
                    )
                )
            pos = end

    # 1. Positive scores
    if pos_split > 0:
        _consume_slice(nz_desc_idx[:pos_split], nz_scores[:pos_split])

    # 2. Zero-score group (all active descriptions not in nz_desc_idx, including empty -1 items)
    if offset < limit or len(top_ids) < top_n:
        nz_size = sum(int(desc_counts[int(d)]) for d in nz_desc_idx)
        zero_size = corpus_size - nz_size
        if zero_size > 0:
            nz_rel = sum(rel_by_desc.get(int(d), 0) for d in nz_desc_idx)
            zero_rel = total_rel_in_cq - nz_rel
            if offset < limit:
                groups.append((zero_size, zero_rel))
            if top10_ties_out is not None and offset < 10:
                nz_set_for_ties = {int(d) for d in nz_desc_idx}
                if offset + zero_size <= 10:
                    zero_counts: dict[int, int] = {}
                    for d_raw in cq_desc_idx:
                        d_int = int(d_raw)
                        if d_int not in nz_set_for_ties:
                            zero_counts[d_int] = zero_counts.get(d_int, 0) + 1
                    top10_ties_out["full_groups"].append(
                        {
                            "start_pos": offset + 1,
                            "end_pos": offset + zero_size,
                            "size": zero_size,
                            "descriptions": [
                                {"desc_index": d_k, "count": zero_counts[d_k]}
                                for d_k in sorted(zero_counts)
                            ],
                        }
                    )
                else:
                    top10_ties_out["boundary_group"] = {
                        "start_pos": offset + 1,
                        "end_pos": 10,
                        "slots": 10 - offset,
                        "size": zero_size,
                        "kind": "complement",
                        "excluded_desc_indices": sorted(nz_set_for_ties),
                    }
            offset += zero_size
            if len(top_ids) < top_n:
                nz_set = {int(d) for d in nz_desc_idx}
                top_ids.extend(
                    _top_ids_for_complement_group(
                        nz_set,
                        top_n - len(top_ids),
                        cq_item_ids=cq_item_ids,
                        cq_desc_idx=cq_desc_idx,
                    )
                )

    # 3. Negative scores (only reachable if average_idf < 0 on degenerate corpora)
    if neg_start < len(nz_desc_idx) and (offset < limit or len(top_ids) < top_n):
        _consume_slice(nz_desc_idx[neg_start:], nz_scores[neg_start:])

    return groups, top_ids


def _validate_eval_items_and_dates(
    eval_items: Sequence[dict[str, Any]],
) -> tuple[list[date], list[list[Any]]]:
    parsed_survey_dates: list[date] = []
    chosen_prices_by_item: list[list[Any]] = []
    missing_price_count = 0
    for item in eval_items:
        item_id = str(item.get("item_id"))
        s_date = item.get("survey_date")
        if isinstance(s_date, str):
            s_date = datetime.strptime(s_date, "%Y-%m-%d").date()
        elif s_date is None:
            raise ValueError(f"Item {item_id} is missing survey_date")
        parsed_survey_dates.append(s_date)

        raw_prices = item.get("chosen_prices") or []
        valid_prices = [p for p in raw_prices if p is not None and float(p) > 0]
        if not valid_prices:
            missing_price_count += 1
        chosen_prices_by_item.append(valid_prices)
    if missing_price_count > 0:
        raise ValueError(f"{missing_price_count} item(s) have no chosen price for the R2 anchor")
    return parsed_survey_dates, chosen_prices_by_item


def _compute_r1_item_metrics(
    group_counts: list[tuple[int, int]],
    total_relevant: int,
    *,
    top_n: int,
) -> tuple[dict[str, float], dict[str, bool]]:
    metrics = {
        "recall_at_1": compute_expected_recall_at_k_from_groups(group_counts, total_relevant, k=1),
        "recall_at_5": compute_expected_recall_at_k_from_groups(group_counts, total_relevant, k=5),
        "recall_at_10": compute_expected_recall_at_k_from_groups(
            group_counts, total_relevant, k=10
        ),
        "recall_at_20": compute_expected_recall_at_k_from_groups(
            group_counts, total_relevant, k=20
        ),
        "mrr_at_20": compute_expected_mrr_at_k_from_groups(group_counts, total_relevant, k=20),
        "success_at_10": compute_expected_success_at_k_from_groups(
            group_counts, total_relevant, k=10
        ),
    }
    tie_sensitivity = compute_tie_sensitivity_from_groups(group_counts, total_relevant, top_n=top_n)
    return metrics, tie_sensitivity


def _evaluate_bm25_date_items(
    *,
    bm25_corpus: SparseBM25Corpus,
    eval_items: Sequence[dict[str, Any]],
    date_eval_indices: Sequence[int],
    desc_counts: np.ndarray,
    empty_count: int,
    corpus_size: int,
    date_rel_maps: Sequence[tuple[dict[int, int], int, int]],
    cq_item_ids: np.ndarray,
    cq_desc_idx: np.ndarray,
    cq_ids_by_desc: np.ndarray,
    desc_indptr: np.ndarray,
    cq_ids_empty: np.ndarray,
    bm25_k1: float,
    bm25_b: float,
    bm25_epsilon: float,
    date_query_terms: set[str],
    top_n: int,
    top10_ties_by_item: dict[str, dict[str, Any]] | None = None,
) -> list[tuple[int, str, list[tuple[int, int]], list[int], int]]:
    """Single-source BM25 R1 evaluation for all queries on one survey_date."""
    bm25_date_model = bm25_corpus.build_date_model(
        desc_counts,
        empty_count=empty_count,
        k1=bm25_k1,
        b=bm25_b,
        epsilon=bm25_epsilon,
        query_terms=date_query_terms,
    )
    results: list[tuple[int, str, list[tuple[int, int]], list[int], int]] = []
    for local_idx, eval_idx in enumerate(date_eval_indices):
        item = eval_items[eval_idx]
        item_id = str(item["item_id"])
        rel_by_desc, total_rel_in_cq, total_relevant = date_rel_maps[local_idx]
        tie_entry: dict[str, Any] | None = (
            {"full_groups": [], "boundary_group": None} if top10_ties_by_item is not None else None
        )
        group_counts, top_ids = _build_bm25_groups_and_top_ids(
            bm25_date_model,
            str(item.get("description", "")),
            desc_counts=desc_counts,
            corpus_size=corpus_size,
            rel_by_desc=rel_by_desc,
            total_rel_in_cq=total_rel_in_cq,
            cq_item_ids=cq_item_ids,
            cq_desc_idx=cq_desc_idx,
            cq_ids_by_desc=cq_ids_by_desc,
            desc_indptr=desc_indptr,
            cq_ids_empty=cq_ids_empty,
            top_n=top_n,
            top10_ties_out=tie_entry,
        )
        if top10_ties_by_item is not None and tie_entry is not None:
            top10_ties_by_item[item_id] = tie_entry
        results.append((eval_idx, item_id, group_counts, top_ids, total_relevant))
    del bm25_date_model
    return results


def run_national_r1(
    *,
    eval_items: Sequence[dict[str, Any]],
    descriptions_path: Path | str,
    items_index_path: Path | str,
    model_dirs: dict[str, Path | str],
    query_dirs: dict[str, Path | str],
    empty_dirs: dict[str, Path | str] | None = None,
    all_query_items: Sequence[dict[str, Any]] | None = None,
    queries_manifest_path: Path | str | None = None,
    queries_path: Path | str | None = None,
    empty_passage_path: Path | str | None = None,
    split_name: str = "tuning",
    split_hash: str = "",
    finalist: str | None = None,
    synthetic: bool = False,
    top_n: int = 20,
    bm25_k1: float = 1.5,
    bm25_b: float = 0.75,
    bm25_epsilon: float = 0.25,
    bm25_grid: dict[str, Any] | None = None,
    n_noise_draws: int = 200,
    n_bootstrap_resamples: int = 10000,
    seed: int = 42,
    length_tokenizer: Any,
    length_model: str = DEFAULT_LENGTH_MODEL,
    length_revision: str = DEFAULT_LENGTH_REVISION,
    length_threshold: int = DEFAULT_LENGTH_THRESHOLD,
    skip_r2: bool = False,
) -> dict[str, Any]:
    """Run national-scale R1 and R2 without changing metrics or exposing labels."""
    if isinstance(n_noise_draws, bool) or not isinstance(n_noise_draws, int) or n_noise_draws <= 0:
        raise ValueError(f"n_noise_draws must be a positive integer, got {n_noise_draws!r}")
    if length_tokenizer is None:
        raise ValueError("length_tokenizer is required")
    if (
        isinstance(length_threshold, bool)
        or not isinstance(length_threshold, int)
        or length_threshold < 0
    ):
        raise ValueError(
            f"length_threshold must be a non-negative integer, got {length_threshold!r}"
        )
    if not eval_items:
        raise ValueError(f"No items available to evaluate for split: {split_name}")
    if split_name not in {"tuning", "measurement"}:
        raise ValueError(f"Unsupported benchmark split: {split_name}")
    if not model_dirs:
        raise ValueError("At least one candidate --model-dir must be provided")
    if set(model_dirs.keys()) != set(query_dirs.keys()):
        raise ValueError(
            f"--model-dir names {sorted(model_dirs)} do not match "
            f"--query-dir names {sorted(query_dirs)}"
        )
    if empty_dirs is not None and set(empty_dirs.keys()) != set(model_dirs.keys()):
        raise ValueError(
            f"--model-dir names {sorted(model_dirs)} do not match "
            f"--empty-dir names {sorted(empty_dirs)}"
        )
    if "bm25" in model_dirs:
        raise ValueError("The baseline method ('bm25') cannot also be a candidate model")

    candidate_names = list(model_dirs.keys())
    all_method_names = ["bm25", *candidate_names]
    if split_name == "measurement":
        if not finalist:
            raise ValueError("Finalist must be provided for measurement split")
        if finalist == "bm25":
            raise ValueError("Finalist cannot be the baseline method (bm25)")
        if finalist not in candidate_names:
            raise ValueError(f"Finalist '{finalist}' is not among provided model directories")

    # Validate survey_date and chosen_prices upfront matching BenchmarkOrchestrator
    parsed_survey_dates, chosen_prices_by_item = _validate_eval_items_and_dates(eval_items)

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
    desc_manifest_sha256 = _stream_file_sha256(Path(f"{desc_path}.manifest.json"))
    items_manifest_sha256 = _stream_file_sha256(Path(f"{items_path}.manifest.json"))
    num_descriptions = int(desc_manifest["rows"])

    has_empty_items = bool(np.any(item_desc_indices == -1))
    if has_empty_items and empty_dirs is None:
        raise ValueError(
            "Items index contains empty descriptions (description_index == -1); "
            "--empty-dir must be provided for every candidate model"
        )

    query_row_map, queries_manifest = _resolve_query_row_map(
        eval_items, all_query_items, q_manifest_path, queries_path=q_path
    )
    assert q_manifest_path is not None
    empty_passage_manifest: dict[str, Any] | None = None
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

    scorers: dict[str, ExactVectorScorer] = {}
    query_vectors_by_model: dict[str, np.ndarray] = {}
    query_manifests_by_model: dict[str, dict[str, Any]] = {}
    expected_desc_sha = str(desc_manifest["file_sha256"])
    expected_q_sha = str(queries_manifest["file_sha256"])

    for name in candidate_names:
        empty_dir = empty_dirs[name] if empty_dirs is not None else None
        scorer = ExactVectorScorer(model_dirs[name], name=name, empty_vectors_dir=empty_dir)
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

        q_vecs, q_manifest = load_query_vectors(query_dirs[name], expected_dim=scorer.dim)
        if q_manifest.get("model") != scorer.manifest.get("model") or q_manifest.get(
            "revision"
        ) != scorer.manifest.get("revision"):
            raise ValueError(
                f"Model/revision mismatch for '{name}' between corpus and query vectors: "
                f"{scorer.manifest.get('model')}@{scorer.manifest.get('revision')} vs "
                f"{q_manifest.get('model')}@{q_manifest.get('revision')}"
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

    bm25_corpus = SparseBM25Corpus.from_jsonl_gz(desc_path)
    if bm25_corpus.num_descriptions != num_descriptions:
        raise ValueError(
            f"Loaded BM25 descriptions ({bm25_corpus.num_descriptions}) != "
            f"manifest rows ({num_descriptions})"
        )

    # Group eval item indices by survey_date while keeping results ordered as eval_items
    eval_indices_by_date: dict[date, list[int]] = {}
    for eval_idx, s_date in enumerate(parsed_survey_dates):
        eval_indices_by_date.setdefault(s_date, []).append(eval_idx)

    metric_names = (
        "recall_at_1",
        "recall_at_5",
        "recall_at_10",
        "recall_at_20",
        "mrr_at_20",
        "success_at_10",
    )
    n_eval = len(eval_items)
    method_item_metrics: dict[str, dict[str, list[float]]] = {
        m: {k: [0.0] * n_eval for k in metric_names} for m in all_method_names
    }
    method_tie_counts: dict[str, dict[str, int]] = {
        m: {"recall_at_10": 0, "mrr_at_20": 0, "r2_pool": 0} for m in all_method_names
    }
    ranked_ids_by_method: dict[str, dict[str, list[int]]] = {m: {} for m in all_method_names}
    top10_ties_items: dict[str, dict[str, Any]] = {}
    top10_ties_by_method: dict[str, dict[str, Any]] = {m: {} for m in all_method_names}
    sigmas = list(R2_SIGMAS)
    r2_target_methods = candidate_names if split_name == "tuning" else [str(finalist)]
    is_easy_by_item: list[bool] = [] if skip_r2 else [False] * n_eval
    po_means_by_item: list[dict[float, float] | None] = [] if skip_r2 else [None] * n_eval
    sys_r10_by_method: dict[str, list[dict[float, float]]] = (
        {} if skip_r2 else {m: [{} for _ in range(n_eval)] for m in r2_target_methods}
    )
    no_anchor_r10_by_method: dict[str, list[float]] = (
        {} if skip_r2 else {m: [0.0] * n_eval for m in r2_target_methods}
    )
    prox_frac_by_method: dict[str, list[float | None]] = (
        {} if skip_r2 else {m: [None] * n_eval for m in r2_target_methods}
    )
    empty_descriptions_in_c_q: dict[str, int] = {}
    eval_rel_desc_indices: list[set[int]] = [set() for _ in range(n_eval)]

    union_cq_mask = np.zeros(item_ids.shape[0], dtype=bool)
    top_depth = max(20, top_n)

    for s_date in sorted(eval_indices_by_date):
        date_eval_indices = eval_indices_by_date[s_date]
        mask_date = candidate_corpus_mask(
            item_pub_days,
            item_modalities,
            s_date,
            allowed_modalities=ALLOWED_MODALITIES,
        )
        union_cq_mask |= mask_date

        cq_item_ids = item_ids[mask_date]
        cq_desc_idx = item_desc_indices[mask_date]
        cq_prices = item_prices[mask_date]
        cq_units = item_unit_codes[mask_date]
        corpus_size = int(cq_item_ids.size)
        if corpus_size <= 0:
            raise ValueError(f"Empty candidate corpus C(q) for survey date {s_date.isoformat()}")
        for eval_idx in date_eval_indices:
            top10_ties_items[str(eval_items[eval_idx]["item_id"])] = {
                "survey_date": s_date.isoformat(),
                "corpus_size": corpus_size,
            }

        date_price_index: DatePriceIndex | None = (
            None if skip_r2 else DatePriceIndex.from_prices(cq_prices)
        )

        non_empty_mask = cq_desc_idx >= 0
        empty_count = int(np.count_nonzero(~non_empty_mask))
        empty_descriptions_in_c_q[s_date.isoformat()] = empty_count
        cq_ids_empty = cq_item_ids[~non_empty_mask]
        cq_prices_empty = cq_prices[~non_empty_mask]
        cq_units_empty = cq_units[~non_empty_mask]

        cq_non_empty_ids = cq_item_ids[non_empty_mask]
        cq_non_empty_desc = cq_desc_idx[non_empty_mask]
        desc_counts = np.bincount(cq_non_empty_desc, minlength=num_descriptions).astype(np.int32)
        order = np.argsort(cq_non_empty_desc, kind="stable")
        cq_ids_by_desc = cq_non_empty_ids[order]
        cq_prices_by_desc = cq_prices[non_empty_mask][order]
        cq_units_by_desc = cq_units[non_empty_mask][order]
        del order, cq_non_empty_ids, cq_non_empty_desc, cq_prices, cq_units
        desc_indptr = np.zeros(num_descriptions + 1, dtype=np.int64)
        np.cumsum(desc_counts, out=desc_indptr[1:])

        date_query_terms = {
            tok
            for eval_idx in date_eval_indices
            for tok in tokenize_bm25(str(eval_items[eval_idx].get("description", "")))
        }

        # Precompute ground-truth description map for each query on this date
        date_rel_maps: list[tuple[dict[int, int], int, int]] = []
        date_gt_ids: list[set[Any]] = []
        date_po_providers: list[Callable[[float], list[tuple[int, int]]] | None] = []
        date_query_rows: list[int] = []
        if not skip_r2:
            assert date_price_index is not None
        for eval_idx in date_eval_indices:
            item = eval_items[eval_idx]
            item_id = str(item["item_id"])
            date_query_rows.append(query_row_map[item_id])
            gt_ids = set(item.get("ground_truth", set()))
            rel_by_desc: dict[int, int] = {}
            gt_prices_in_cq: list[float] = []
            for gt_pk in gt_ids:
                pk_int = int(gt_pk)
                pos = int(np.searchsorted(item_ids, pk_int))
                if pos < item_ids.size and int(item_ids[pos]) == pk_int and bool(mask_date[pos]):
                    d = int(item_desc_indices[pos])
                    rel_by_desc[d] = rel_by_desc.get(d, 0) + 1
                    if not skip_r2:
                        gt_prices_in_cq.append(float(item_prices[pos]))
            eval_rel_desc_indices[eval_idx] = {d for d in rel_by_desc if d >= 0}
            if not skip_r2:
                assert date_price_index is not None
                date_gt_ids.append(gt_ids)
                date_po_providers.append(date_price_index.build_query_provider(gt_prices_in_cq))
            date_rel_maps.append((rel_by_desc, sum(rel_by_desc.values()), len(gt_ids)))

        def _record_item_metrics(
            method_name: str,
            eval_idx: int,
            item_id: str,
            group_counts: list[tuple[int, int]],
            top_ids: list[int],
            total_relevant: int,
        ) -> None:
            ranked_ids_by_method[method_name][item_id] = top_ids
            item_metrics, sens = _compute_r1_item_metrics(group_counts, total_relevant, top_n=top_n)
            for metric_name, score_val in item_metrics.items():
                method_item_metrics[method_name][metric_name][eval_idx] = score_val
            for key in ("recall_at_10", "mrr_at_20", "r2_pool"):
                if sens[key]:
                    method_tie_counts[method_name][key] += 1

        # Score BM25 baseline (single-source R1 path)
        for eval_idx, item_id, group_counts, top_ids, total_relevant in _evaluate_bm25_date_items(
            bm25_corpus=bm25_corpus,
            eval_items=eval_items,
            date_eval_indices=date_eval_indices,
            desc_counts=desc_counts,
            empty_count=empty_count,
            corpus_size=corpus_size,
            date_rel_maps=date_rel_maps,
            cq_item_ids=cq_item_ids,
            cq_desc_idx=cq_desc_idx,
            cq_ids_by_desc=cq_ids_by_desc,
            desc_indptr=desc_indptr,
            cq_ids_empty=cq_ids_empty,
            bm25_k1=bm25_k1,
            bm25_b=bm25_b,
            bm25_epsilon=bm25_epsilon,
            date_query_terms=date_query_terms,
            top_n=top_n,
            top10_ties_by_item=top10_ties_by_method["bm25"],
        ):
            _record_item_metrics("bm25", eval_idx, item_id, group_counts, top_ids, total_relevant)

        # Score each ExactVectorScorer in one chunked scan per date
        n_date_queries = len(date_eval_indices)
        shared_desc_counts = [desc_counts] * n_date_queries
        shared_empty_counts = [empty_count] * n_date_queries
        for name in candidate_names:
            collect_prefix = (not skip_r2) and (split_name == "tuning" or name == finalist)
            date_q_vecs = query_vectors_by_model[name][date_query_rows]
            ranked_descs = scorers[name].rank_top_descriptions(
                date_q_vecs,
                shared_desc_counts,
                empty_counts_per_query=shared_empty_counts,
                top_depth=top_depth,
            )
            for local_idx, (kept_desc_idx, kept_scores) in enumerate(ranked_descs):
                eval_idx = date_eval_indices[local_idx]
                item_id = str(eval_items[eval_idx]["item_id"])
                rel_by_desc, _total_rel_in_cq, total_relevant = date_rel_maps[local_idx]
                cand_tie_entry: dict[str, Any] = {"full_groups": [], "boundary_group": None}
                group_counts, top_ids, r2_prefix = (
                    _build_groups_and_top_ids_from_scored_descriptions(
                        kept_desc_idx,
                        kept_scores,
                        desc_counts=desc_counts,
                        empty_count=empty_count,
                        rel_by_desc=rel_by_desc,
                        cq_item_ids=cq_item_ids,
                        cq_desc_idx=cq_desc_idx,
                        cq_ids_by_desc=cq_ids_by_desc,
                        desc_indptr=desc_indptr,
                        cq_ids_empty=cq_ids_empty,
                        top_n=top_n,
                        collect_r2_prefix=collect_prefix,
                        cq_prices_by_desc=cq_prices_by_desc,
                        cq_units_by_desc=cq_units_by_desc,
                        cq_prices_empty=cq_prices_empty,
                        cq_units_empty=cq_units_empty,
                        unit_vocab=unit_vocab,
                        top10_ties_out=cand_tie_entry,
                    )
                )
                top10_ties_by_method[name][item_id] = cand_tie_entry
                if collect_prefix:
                    item = eval_items[eval_idx]
                    cached_po = po_means_by_item[eval_idx]
                    po_provider = None
                    precomputed_po = None
                    if cached_po is None:
                        po_provider = date_po_providers[local_idx]
                        date_po_providers[local_idx] = None
                    else:
                        precomputed_po = (is_easy_by_item[eval_idx], cached_po)
                    item_r2 = evaluate_item_r2(
                        item_id=item_id,
                        chosen_prices=chosen_prices_by_item[eval_idx],
                        item_unit=item.get("unit", "UNIDADE"),
                        ground_truth_ids=date_gt_ids[local_idx],
                        finalist_score_groups=r2_prefix,
                        price_only_group_provider=po_provider,
                        precomputed_po=precomputed_po,
                        sigmas=sigmas,
                        n_noise_draws=n_noise_draws,
                        seed=seed,
                        top_n=top_n,
                    )
                    del r2_prefix, po_provider
                    if cached_po is None:
                        is_easy_by_item[eval_idx] = item_r2.is_easy
                        po_means_by_item[eval_idx] = item_r2.price_only_r10
                    sys_r10_by_method[name][eval_idx] = item_r2.system_r10
                    no_anchor_r10_by_method[name][eval_idx] = item_r2.no_anchor_r10
                    prox_frac_by_method[name][eval_idx] = item_r2.proximity_defined_fraction
                _record_item_metrics(name, eval_idx, item_id, group_counts, top_ids, total_relevant)
            del ranked_descs, date_q_vecs
            if collect_prefix and date_price_index is not None:
                date_po_providers.clear()
                date_price_index = None

        del (
            cq_ids_by_desc,
            cq_prices_by_desc,
            cq_units_by_desc,
            cq_item_ids,
            cq_desc_idx,
            cq_ids_empty,
            cq_prices_empty,
            cq_units_empty,
            desc_indptr,
            desc_counts,
            date_po_providers,
            date_price_index,
            date_gt_ids,
            date_rel_maps,
        )

    method_summary_metrics: dict[str, dict[str, float]] = {}
    method_tie_sensitivity: dict[str, dict[str, float]] = {}
    for m in all_method_names:
        method_summary_metrics[m] = {
            metric: sum(scores) / len(scores) if scores else 0.0
            for metric, scores in method_item_metrics[m].items()
        }
        method_tie_sensitivity[m] = {
            key: count / n_eval for key, count in method_tie_counts[m].items()
        }

    if split_name == "tuning":
        candidate_metrics = {m: method_summary_metrics[m] for m in candidate_names}
        active_finalist = select_finalist(candidate_metrics, baseline_name="bm25")
    else:
        assert finalist is not None
        active_finalist = finalist

    fin_r10 = method_item_metrics[active_finalist]["recall_at_10"]
    bm_r10 = method_item_metrics["bm25"]["recall_at_10"]
    diff_mean, ci_95_l, ci_95_u = bootstrap_paired_difference(
        fin_r10,
        bm_r10,
        alpha=0.05,
        n_resamples=n_bootstrap_resamples,
        seed=seed,
    )
    _, ci_90_l, ci_90_u = bootstrap_paired_difference(
        fin_r10,
        bm_r10,
        alpha=0.10,
        n_resamples=n_bootstrap_resamples,
        seed=seed,
    )
    p_val = permutation_test_paired(
        fin_r10,
        bm_r10,
        n_resamples=n_bootstrap_resamples,
        seed=seed,
    )
    r1_acceptance = evaluate_r1_acceptance(diff_mean, ci_95_l, ci_95_u, ci_90_l, ci_90_u)
    r1_acceptance["p_value"] = p_val

    r2_acceptance: dict[str, Any] | None
    r2_block: dict[str, Any]
    if skip_r2:
        r2_acceptance = None
        r2_block = {"skipped": True}
    else:
        fin_sys_r2 = sys_r10_by_method[active_finalist]
        fin_no_anchor_r10 = no_anchor_r10_by_method[active_finalist]
        fin_prox_frac = prox_frac_by_method[active_finalist]
        item_system_r10: dict[float, list[float]] = {s: [] for s in sigmas}
        item_po_r10: dict[float, list[float]] = {s: [] for s in sigmas}
        easy_items_count = 0
        hard_indices: list[int] = []

        for eval_idx in range(n_eval):
            if is_easy_by_item[eval_idx]:
                easy_items_count += 1
            else:
                hard_indices.append(eval_idx)
            sys_means = fin_sys_r2[eval_idx]
            po_means = po_means_by_item[eval_idx]
            assert po_means is not None
            for s in sigmas:
                item_system_r10[s].append(sys_means[s])
                item_po_r10[s].append(po_means[s])
        del (
            sys_r10_by_method,
            no_anchor_r10_by_method,
            prox_frac_by_method,
            po_means_by_item,
            is_easy_by_item,
        )

        r2_acceptance, r2_block = summarize_r2_results(
            sigmas=sigmas,
            item_system_r10=item_system_r10,
            item_po_r10=item_po_r10,
            item_no_anchor_r10=fin_no_anchor_r10,
            item_proximity_defined_fractions=fin_prox_frac,
            easy_items_count=easy_items_count,
            hard_indices=hard_indices,
            fin_r10=fin_r10,
            bm_r10=bm_r10,
            r1_acceptance=r1_acceptance,
            n_items=n_eval,
            n_bootstrap_resamples=n_bootstrap_resamples,
            seed=seed,
        )

    union_cq_desc = item_desc_indices[union_cq_mask]
    union_cq_count = int(union_cq_desc.size)
    index_coverage: dict[str, dict[str, Any]] = {}
    for name in candidate_names:
        scorer = scorers[name]
        non_empty_present = (union_cq_desc >= 0) & (union_cq_desc < scorer.rows)
        empty_present = (union_cq_desc == -1) & (scorer.empty_vector is not None)
        present_count = int(np.count_nonzero(non_empty_present | empty_present))
        missing_count = union_cq_count - present_count
        if missing_count > 0:
            raise ValueError(
                f"Vector index coverage incomplete for '{name}': {missing_count} missing item(s)"
            )
        coverage_ratio = (present_count / union_cq_count) if union_cq_count > 0 else 0.0
        index_coverage[name] = {
            "collection": scorer.vectors_dir.name,
            "expected_count": union_cq_count,
            "present_count": present_count,
            "missing_count": missing_count,
            "coverage_ratio": coverage_ratio,
        }
    del union_cq_desc

    provenance: dict[str, Any] = {
        "vectors": {
            name: {
                "corpus": scorers[name].provenance(),
                "queries": vectors_provenance_summary(query_manifests_by_model[name]),
            }
            for name in candidate_names
        },
        "items_manifest": items_manifest,
        "descriptions_manifest": desc_manifest,
        "descriptions_manifest_sha256": desc_manifest_sha256,
        "items_manifest_sha256": items_manifest_sha256,
        "empty_description_handling": (
            "Option 1: empty descriptions preserved in C(q) with description_index=-1; "
            "BM25 assigns doc_len=0 and score=0.0; semantic scores via dot(query_vector, "
            "document-prefixed empty_passage_vector)"
        ),
        "empty_descriptions_in_c_q": empty_descriptions_in_c_q,
        "bm25_replica": {
            "implementation": "SparseBM25Corpus (rank_bm25==0.2.2)",
            "k1": bm25_k1,
            "b": bm25_b,
            "epsilon": bm25_epsilon,
        },
    }
    if bm25_grid is not None:
        provenance["bm25_grid"] = copy.deepcopy(bm25_grid)
    provenance["queries_manifest"] = queries_manifest
    if empty_passage_manifest is not None:
        provenance["empty_passage_manifest"] = empty_passage_manifest

    needed_desc_indices: set[int] = set().union(*eval_rel_desc_indices)
    is_long_by_desc: dict[int, bool] = {}
    if needed_desc_indices:
        needed_texts = _read_descriptions_subset(desc_path, needed_desc_indices)
        is_long_by_desc = {
            desc_idx: is_long_description(desc_text, length_tokenizer, threshold=length_threshold)
            for desc_idx, desc_text in needed_texts.items()
        }

    item_strata = [
        "long"
        if any(is_long_by_desc.get(d, False) for d in eval_rel_desc_indices[eval_idx])
        else "short"
        for eval_idx in range(n_eval)
    ]

    per_item: dict[str, dict[str, Any]] = {}
    for eval_idx, item in enumerate(eval_items):
        item_id = str(item["item_id"])
        per_item[item_id] = {
            "recall_at_10": {
                m: float(method_item_metrics[m]["recall_at_10"][eval_idx]) for m in all_method_names
            },
            "length_stratum": item_strata[eval_idx],
        }

    length_strata: dict[str, Any] = {
        "model": length_model,
        "revision": length_revision,
        "threshold": length_threshold,
        "strata": {},
    }
    for stratum in ("short", "long"):
        indices = [idx for idx, s in enumerate(item_strata) if s == stratum]
        length_strata["strata"][stratum] = {
            "items_count": len(indices),
            "methods": {
                m: {
                    "recall_at_10": (
                        sum(method_item_metrics[m]["recall_at_10"][idx] for idx in indices)
                        / len(indices)
                        if indices
                        else None
                    )
                }
                for m in all_method_names
            },
        }

    return {
        "split": split_name,
        "synthetic": synthetic,
        "items_count": n_eval,
        "top_n": top_n,
        "n": top_n,
        "finalist": active_finalist,
        "split_hash": split_hash,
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
            "n_noise_draws": n_noise_draws,
            "n_bootstrap_resamples": n_bootstrap_resamples,
            "seed": seed,
            "r2_tie_break_seed": seed,
            "top_n": top_n,
            "n": top_n,
        },
        "r1_acceptance": r1_acceptance,
        "r2_acceptance": r2_acceptance,
        "r2": r2_block,
        "ranked_ids_by_method": ranked_ids_by_method,
        "r1_top10_ties": {
            "cutoff": 10,
            "items": {
                str(item["item_id"]): top10_ties_items[str(item["item_id"])] for item in eval_items
            },
            "methods": top10_ties_by_method,
        },
        "per_item": per_item,
        "length_strata": length_strata,
        "provenance": provenance,
    }


def _select_bm25_grid_winner(
    combinations: Sequence[dict[str, Any]],
) -> tuple[dict[str, Any], str]:
    """Select the BM25 grid winner by Recall@10, then MRR@20, then |k1 - 1.5|, then |b - 0.75|."""
    if not combinations:
        raise ValueError("Cannot select winner from empty BM25 grid combinations")

    best_r10 = max(float(c["metrics"]["recall_at_10"]) for c in combinations)
    r10_top = [c for c in combinations if float(c["metrics"]["recall_at_10"]) == best_r10]
    if len(r10_top) == 1:
        return r10_top[0], "highest_mean_recall_at_10"

    best_mrr = max(float(c["metrics"]["mrr_at_20"]) for c in r10_top)
    mrr_top = [c for c in r10_top if float(c["metrics"]["mrr_at_20"]) == best_mrr]
    if len(mrr_top) == 1:
        return mrr_top[0], "tie_broken_by_higher_mrr_at_20"

    min_k1_dist = min(abs(float(c["k1"]) - 1.5) for c in mrr_top)
    k1_top = [c for c in mrr_top if abs(float(c["k1"]) - 1.5) == min_k1_dist]
    if len(k1_top) == 1:
        return k1_top[0], "tie_broken_by_smaller_abs_k1_minus_1.5"

    min_b_dist = min(abs(float(c["b"]) - 0.75) for c in k1_top)
    b_top = [c for c in k1_top if abs(float(c["b"]) - 0.75) == min_b_dist]
    return b_top[0], "tie_broken_by_smaller_abs_b_minus_0.75"


def run_bm25_grid_tuning(
    *,
    eval_items: Sequence[dict[str, Any]],
    descriptions_path: Path | str,
    items_index_path: Path | str,
    queries_manifest_path: Path | str,
    all_query_items: Sequence[dict[str, Any]] | None = None,
    queries_path: Path | str | None = None,
    split_hash: str = "",
    synthetic: bool = False,
    top_n: int = 20,
    bm25_k1_values: Sequence[float] = BM25_GRID_K1,
    bm25_b_values: Sequence[float] = BM25_GRID_B,
    bm25_epsilon: float = BM25_GRID_EPSILON,
    seed: int = 42,
) -> dict[str, Any]:
    """Run BM25 R1 tuning grid over (k1, b) on the tuning split using the shared BM25 R1 path."""
    if not eval_items:
        raise ValueError("No items available to evaluate for tuning split")
    if not bm25_k1_values or not bm25_b_values:
        raise ValueError("BM25 grid parameter lists cannot be empty")

    started_at = datetime.now(UTC).isoformat()
    t0 = time.perf_counter()

    parsed_survey_dates, _chosen_prices_by_item = _validate_eval_items_and_dates(eval_items)

    desc_path = Path(descriptions_path)
    items_path = Path(items_index_path)
    q_manifest_path = Path(queries_manifest_path)
    q_path = Path(queries_path) if queries_path is not None else None

    desc_manifest = _load_descriptions_manifest(desc_path)
    (
        items_manifest,
        item_ids,
        item_desc_indices,
        item_pub_days,
        item_modalities,
        _item_prices,
        _item_unit_codes,
        _unit_vocab,
    ) = _load_items_index(items_path, desc_manifest=desc_manifest)
    num_descriptions = int(desc_manifest["rows"])

    _query_row_map, queries_manifest = _resolve_query_row_map(
        eval_items, all_query_items, q_manifest_path, queries_path=q_path
    )

    desc_manifest_sha256 = _stream_file_sha256(Path(f"{desc_path}.manifest.json"))
    items_manifest_sha256 = _stream_file_sha256(Path(f"{items_path}.manifest.json"))
    queries_manifest_sha256 = _stream_file_sha256(q_manifest_path)

    bm25_corpus = SparseBM25Corpus.from_jsonl_gz(desc_path)
    if bm25_corpus.num_descriptions != num_descriptions:
        raise ValueError(
            f"Loaded BM25 descriptions ({bm25_corpus.num_descriptions}) != "
            f"manifest rows ({num_descriptions})"
        )

    eval_indices_by_date: dict[date, list[int]] = {}
    for eval_idx, s_date in enumerate(parsed_survey_dates):
        eval_indices_by_date.setdefault(s_date, []).append(eval_idx)

    param_grid = [(float(k1), float(b)) for k1 in bm25_k1_values for b in bm25_b_values]
    n_eval = len(eval_items)

    item_metrics_by_combo: dict[tuple[float, float], dict[str, list[float]]] = {
        params: {k: [0.0] * n_eval for k in _R1_METRIC_NAMES} for params in param_grid
    }
    tie_counts_by_combo: dict[tuple[float, float], dict[str, int]] = {
        params: {"recall_at_10": 0, "mrr_at_20": 0, "r2_pool": 0} for params in param_grid
    }
    elapsed_by_combo: dict[tuple[float, float], float] = {params: 0.0 for params in param_grid}

    for s_date in sorted(eval_indices_by_date):
        date_eval_indices = eval_indices_by_date[s_date]
        mask_date = candidate_corpus_mask(
            item_pub_days,
            item_modalities,
            s_date,
            allowed_modalities=ALLOWED_MODALITIES,
        )
        cq_item_ids = item_ids[mask_date]
        cq_desc_idx = item_desc_indices[mask_date]
        corpus_size = int(cq_item_ids.size)
        if corpus_size <= 0:
            raise ValueError(f"Empty candidate corpus C(q) for survey date {s_date.isoformat()}")

        non_empty_mask = cq_desc_idx >= 0
        empty_count = int(np.count_nonzero(~non_empty_mask))
        cq_ids_empty = cq_item_ids[~non_empty_mask]
        cq_non_empty_ids = cq_item_ids[non_empty_mask]
        cq_non_empty_desc = cq_desc_idx[non_empty_mask]
        desc_counts = np.bincount(cq_non_empty_desc, minlength=num_descriptions).astype(np.int32)
        order = np.argsort(cq_non_empty_desc, kind="stable")
        cq_ids_by_desc = cq_non_empty_ids[order]
        del order, cq_non_empty_ids, cq_non_empty_desc
        desc_indptr = np.zeros(num_descriptions + 1, dtype=np.int64)
        np.cumsum(desc_counts, out=desc_indptr[1:])

        date_query_terms = {
            tok
            for eval_idx in date_eval_indices
            for tok in tokenize_bm25(str(eval_items[eval_idx].get("description", "")))
        }

        date_rel_maps: list[tuple[dict[int, int], int, int]] = []
        for eval_idx in date_eval_indices:
            gt_ids = set(eval_items[eval_idx].get("ground_truth", set()))
            rel_by_desc: dict[int, int] = {}
            for gt_pk in gt_ids:
                pk_int = int(gt_pk)
                pos = int(np.searchsorted(item_ids, pk_int))
                if pos < item_ids.size and int(item_ids[pos]) == pk_int and bool(mask_date[pos]):
                    d = int(item_desc_indices[pos])
                    rel_by_desc[d] = rel_by_desc.get(d, 0) + 1
            date_rel_maps.append((rel_by_desc, sum(rel_by_desc.values()), len(gt_ids)))

        for k1_val, b_val in param_grid:
            combo_t0 = time.perf_counter()
            for (
                eval_idx,
                _item_id,
                group_counts,
                _top_ids,
                total_relevant,
            ) in _evaluate_bm25_date_items(
                bm25_corpus=bm25_corpus,
                eval_items=eval_items,
                date_eval_indices=date_eval_indices,
                desc_counts=desc_counts,
                empty_count=empty_count,
                corpus_size=corpus_size,
                date_rel_maps=date_rel_maps,
                cq_item_ids=cq_item_ids,
                cq_desc_idx=cq_desc_idx,
                cq_ids_by_desc=cq_ids_by_desc,
                desc_indptr=desc_indptr,
                cq_ids_empty=cq_ids_empty,
                bm25_k1=k1_val,
                bm25_b=b_val,
                bm25_epsilon=bm25_epsilon,
                date_query_terms=date_query_terms,
                top_n=top_n,
            ):
                item_metrics, sens = _compute_r1_item_metrics(
                    group_counts, total_relevant, top_n=top_n
                )
                for metric_name, score_val in item_metrics.items():
                    item_metrics_by_combo[(k1_val, b_val)][metric_name][eval_idx] = score_val
                for key in ("recall_at_10", "mrr_at_20", "r2_pool"):
                    if sens[key]:
                        tie_counts_by_combo[(k1_val, b_val)][key] += 1
            elapsed_by_combo[(k1_val, b_val)] += time.perf_counter() - combo_t0

    combinations: list[dict[str, Any]] = []
    for k1_val, b_val in param_grid:
        params = (k1_val, b_val)
        summary_metrics = {
            metric: sum(scores) / len(scores) if scores else 0.0
            for metric, scores in item_metrics_by_combo[params].items()
        }
        tie_sens = {key: count / n_eval for key, count in tie_counts_by_combo[params].items()}
        combinations.append(
            {
                "k1": k1_val,
                "b": b_val,
                "epsilon": bm25_epsilon,
                "metrics": summary_metrics,
                "tie_sensitivity": tie_sens,
                "elapsed_seconds": elapsed_by_combo[params],
            }
        )

    winner, selection_rule = _select_bm25_grid_winner(combinations)
    total_elapsed = time.perf_counter() - t0
    finished_at = datetime.now(UTC).isoformat()

    return {
        "split": "tuning",
        "synthetic": synthetic,
        "items_count": n_eval,
        "top_n": top_n,
        "split_hash": split_hash,
        "grid": {
            "k1": [float(x) for x in bm25_k1_values],
            "b": [float(x) for x in bm25_b_values],
            "epsilon": float(bm25_epsilon),
        },
        "combinations": combinations,
        "selected": {
            "k1": winner["k1"],
            "b": winner["b"],
            "epsilon": winner["epsilon"],
            "metrics": winner["metrics"],
            "tie_sensitivity": winner["tie_sensitivity"],
            "rule": selection_rule,
        },
        "provenance": {
            "split_hash": split_hash,
            "descriptions_manifest_sha256": desc_manifest_sha256,
            "items_manifest_sha256": items_manifest_sha256,
            "queries_manifest_sha256": queries_manifest_sha256,
            "descriptions_manifest": desc_manifest,
            "items_manifest": items_manifest,
            "queries_manifest": queries_manifest,
            "epsilon": float(bm25_epsilon),
            "seed": seed,
            "timing": {
                "started_at": started_at,
                "finished_at": finished_at,
                "total_elapsed_seconds": total_elapsed,
            },
        },
    }
