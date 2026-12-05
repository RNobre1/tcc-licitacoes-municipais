"""Blind judgment pool export for R1 precision@10 evaluation (Part A3)."""

from __future__ import annotations

import gzip
import json
import os
import random
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import numpy as np

from evaluation.battery.judgment_page import compute_pairs_sha256
from evaluation.battery.national import (
    _load_descriptions_manifest,
    _load_items_index,
    _read_descriptions_subset,
    _stream_file_sha256,
)
from evaluation.benchmark import ALLOWED_MODALITIES, candidate_corpus_mask

DEFAULT_BOUNDARY_CAP = 20
DEFAULT_BOUNDARY_SEED = 42
DEFAULT_ORDER_SEED = 42
DEFAULT_SAMPLE_SEED = 42
DEFAULT_SAMPLE_MIN_PAIRS = 100
RNG_NUM_STREAMS = 3
RNG_STREAM_BOUNDARY = 0
RNG_STREAM_ORDER = 1
RNG_STREAM_SAMPLE = 2
RNG_STATE_WORDS = 4
RNG_SCHEME = (
    f"np.random.SeedSequence(seed).spawn({RNG_NUM_STREAMS})"
    f"[boundary={RNG_STREAM_BOUNDARY}, order={RNG_STREAM_ORDER}, sample={RNG_STREAM_SAMPLE}]"
    f".generate_state({RNG_STATE_WORDS}, uint32) -> "
    "random.Random(int.from_bytes(..., 'little'))"
)


def _spawn_rng(
    seed: int,
    *,
    stream_index: int,
    num_streams: int = RNG_NUM_STREAMS,
) -> random.Random:
    """Derive an independent RNG stream from `seed` via np.random.SeedSequence."""
    if isinstance(seed, bool) or not isinstance(seed, int) or seed < 0:
        raise ValueError(f"Seed must be a non-negative integer, got {seed!r}")
    child = np.random.SeedSequence(seed).spawn(num_streams)[stream_index]
    child_seed = int.from_bytes(
        child.generate_state(RNG_STATE_WORDS, dtype=np.uint32).tobytes(), "little"
    )
    return random.Random(child_seed)


def _load_verified_queries(
    queries_path: Path,
    *,
    provenance_queries_manifest: dict[str, Any],
) -> dict[str, str]:
    if not queries_path.is_file():
        raise ValueError(f"Queries file does not exist: {queries_path}")
    expected_sha = provenance_queries_manifest.get("file_sha256")
    if not isinstance(expected_sha, str) or not expected_sha.strip():
        raise ValueError("Run output provenance missing queries_manifest file_sha256")
    actual_sha = _stream_file_sha256(queries_path)
    if actual_sha != expected_sha:
        raise ValueError(
            f"Queries file SHA-256 ({actual_sha}) does not match run provenance "
            f"({expected_sha}): {queries_path}"
        )

    item_ids = provenance_queries_manifest.get("item_ids")
    if not isinstance(item_ids, list) or not item_ids:
        raise ValueError("Run output provenance queries_manifest missing item_ids")

    query_texts: dict[str, str] = {}
    with gzip.open(queries_path, "rt", encoding="utf-8", newline="\n") as fh:
        for expected_i, line in enumerate(fh):
            obj = json.loads(line)
            if obj.get("i") != expected_i:
                raise ValueError(
                    f"Queries index mismatch at row {expected_i}: got {obj.get('i')!r}"
                )
            if expected_i >= len(item_ids):
                raise ValueError("Queries file has more rows than provenance queries_manifest")
            query_texts[str(item_ids[expected_i])] = str(obj["t"])

    if len(query_texts) != len(item_ids):
        raise ValueError(
            f"Queries row count ({len(query_texts)}) != manifest item_ids ({len(item_ids)})"
        )
    return query_texts


def _atomic_write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = Path(f"{path}.tmp")
    tmp_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp_path, path)


def export_judgment_pool(
    *,
    run_output_path: Path | str,
    descriptions_path: Path | str,
    items_index_path: Path | str,
    queries_path: Path | str,
    output_dir: Path | str,
    key_dir: Path | str | None = None,
    ground_truth_by_item: dict[str, set[int]],
    rehearsal: bool = False,
    boundary_cap: int = DEFAULT_BOUNDARY_CAP,
    boundary_seed: int = DEFAULT_BOUNDARY_SEED,
    order_seed: int = DEFAULT_ORDER_SEED,
    sample_seed: int = DEFAULT_SAMPLE_SEED,
    sample_min_pairs: int = DEFAULT_SAMPLE_MIN_PAIRS,
) -> dict[str, Any]:
    """Export blind pool (`pares.json`) + sample to `output_dir`, and key to `key_dir`."""
    if boundary_cap <= 0:
        raise ValueError(f"boundary_cap must be positive, got {boundary_cap}")
    if sample_min_pairs < 0:
        raise ValueError(f"sample_min_pairs must be non-negative, got {sample_min_pairs}")

    out_path = Path(output_dir).resolve()
    resolved_key_dir = (
        Path(key_dir).resolve()
        if key_dir is not None
        else out_path.parent / f"{out_path.name}_chave"
    )
    if resolved_key_dir == out_path or resolved_key_dir.is_relative_to(out_path):
        raise ValueError(
            f"Refusing to write key_dir ({resolved_key_dir}) equal to or inside pairs/page "
            f"folder ({out_path}); key must be stored in a separate folder"
        )
    if out_path.is_dir() and any(out_path.rglob("chave-nao-abrir.json")):
        raise ValueError(
            f"Refusing to export pairs into {out_path} because a chave-nao-abrir.json file "
            "already exists inside it"
        )

    boundary_rng = _spawn_rng(
        boundary_seed, stream_index=RNG_STREAM_BOUNDARY, num_streams=RNG_NUM_STREAMS
    )
    order_rng = _spawn_rng(order_seed, stream_index=RNG_STREAM_ORDER, num_streams=RNG_NUM_STREAMS)
    sample_rng = _spawn_rng(
        sample_seed, stream_index=RNG_STREAM_SAMPLE, num_streams=RNG_NUM_STREAMS
    )

    run_path = Path(run_output_path)
    if not run_path.is_file():
        raise ValueError(f"Run output file does not exist: {run_path}")
    run_output_sha256 = _stream_file_sha256(run_path)
    try:
        run_data = json.loads(run_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Invalid run output JSON: {run_path}") from exc

    split_name = str(run_data.get("split", ""))
    if split_name == "measurement" and rehearsal:
        raise ValueError(
            "Refusing --rehearsal when run split is 'measurement' "
            "(measurement runs cannot be marked or exported as rehearsal)"
        )
    if split_name != "measurement" and not rehearsal:
        raise ValueError(
            f"Refusing to export judgment pool for split {split_name!r} (expected 'measurement' "
            "unless --rehearsal is set)"
        )

    ties_block = run_data.get("r1_top10_ties")
    if not isinstance(ties_block, dict):
        raise ValueError("Run output JSON is missing 'r1_top10_ties' required for pool export")
    ties_items = ties_block.get("items")
    ties_methods = ties_block.get("methods")
    if not isinstance(ties_items, dict) or not isinstance(ties_methods, dict) or not ties_items:
        raise ValueError("Run output JSON has malformed or empty 'r1_top10_ties'")

    finalist = str(run_data.get("finalist") or "")
    if not finalist or finalist == "bm25":
        raise ValueError(f"Invalid finalist in run output: {finalist!r}")
    target_methods = [finalist, "bm25"]
    for m in target_methods:
        if m not in ties_methods:
            raise ValueError(f"Method {m!r} missing from 'r1_top10_ties.methods'")

    provenance = run_data.get("provenance") or {}
    desc_prov = provenance.get("descriptions_manifest") or {}
    items_prov = provenance.get("items_manifest") or {}
    queries_prov = provenance.get("queries_manifest") or {}

    desc_path = Path(descriptions_path)
    desc_manifest = _load_descriptions_manifest(desc_path)
    if desc_prov.get("file_sha256") and desc_manifest["file_sha256"] != desc_prov["file_sha256"]:
        raise ValueError(
            "Descriptions SHA-256 does not match run output provenance descriptions_manifest"
        )

    items_path = Path(items_index_path)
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
    if items_prov.get("rows") is not None and int(items_manifest["rows"]) != int(
        items_prov["rows"]
    ):
        raise ValueError("Items index row count does not match run output provenance")

    query_texts = _load_verified_queries(
        Path(queries_path), provenance_queries_manifest=queries_prov
    )

    missing_gt = set(ties_items.keys()) - set(ground_truth_by_item.keys())
    if missing_gt:
        raise ValueError(
            f"{len(missing_gt)} item(s) in run output are missing from ground_truth_by_item"
        )

    # Group items by survey_date for efficient C(q) masking
    items_by_date: dict[date, list[str]] = {}
    for item_id in sorted(ties_items.keys()):
        s_date = date.fromisoformat(str(ties_items[item_id]["survey_date"]))
        items_by_date.setdefault(s_date, []).append(item_id)

    gt_desc_indices_by_item: dict[str, set[int]] = {}
    items_key: dict[str, dict[str, Any]] = {}
    item_pool_descs: dict[str, set[int]] = {}
    pair_method_info_by_item: dict[str, dict[int, dict[str, dict[str, Any]]]] = {}
    empty_excluded_by_item: dict[str, int] = {}
    total_empty_excluded = 0
    boundary_groups_total = 0
    boundary_groups_sampled = 0

    for s_date in sorted(items_by_date):
        mask_date = candidate_corpus_mask(
            item_pub_days,
            item_modalities,
            s_date,
            allowed_modalities=ALLOWED_MODALITIES,
        )
        cq_item_ids = item_ids[mask_date]
        cq_desc_idx = item_desc_indices[mask_date]
        cq_corpus_size = int(cq_item_ids.size)

        for item_id in items_by_date[s_date]:
            if item_id not in query_texts:
                raise ValueError(f"Query text missing for item {item_id!r}")
            expected_size = int(ties_items[item_id]["corpus_size"])
            if cq_corpus_size != expected_size:
                raise ValueError(
                    f"C(q) size mismatch for {item_id}: got {cq_corpus_size}, "
                    f"run recorded {expected_size}"
                )

            gt_pks = ground_truth_by_item[item_id]
            gt_descs: set[int] = set()
            for gt_pk in gt_pks:
                pk_int = int(gt_pk)
                pos = int(np.searchsorted(item_ids, pk_int))
                if pos < item_ids.size and int(item_ids[pos]) == pk_int and bool(mask_date[pos]):
                    d = int(item_desc_indices[pos])
                    if d >= 0:
                        gt_descs.add(d)
            gt_desc_indices_by_item[item_id] = gt_descs

            pool_descs: set[int] = set()
            method_desc_map: dict[int, dict[str, dict[str, Any]]] = {}
            methods_key: dict[str, dict[str, Any]] = {}
            item_empty_excluded = 0

            for method_name in target_methods:
                m_tie = ties_methods[method_name].get(item_id)
                if m_tie is None:
                    raise ValueError(f"Item {item_id!r} missing from ties for {method_name!r}")

                full_groups_key: list[dict[str, Any]] = []
                for fg in m_tie["full_groups"]:
                    fg_descs: list[dict[str, int]] = []
                    for d_entry in fg["descriptions"]:
                        d_idx = int(d_entry["desc_index"])
                        cnt = int(d_entry["count"])
                        fg_descs.append({"desc_index": d_idx, "count": cnt})
                        if d_idx == -1:
                            item_empty_excluded += cnt
                        elif cnt > 0:
                            pool_descs.add(d_idx)
                            method_desc_map.setdefault(d_idx, {})[method_name] = {
                                "positions": [int(fg["start_pos"]), int(fg["end_pos"])],
                                "in_boundary": False,
                                "record_count": cnt,
                            }
                    full_groups_key.append(
                        {
                            "start_pos": int(fg["start_pos"]),
                            "end_pos": int(fg["end_pos"]),
                            "size": int(fg["size"]),
                            "descriptions": fg_descs,
                        }
                    )

                raw_bg = m_tie["boundary_group"]
                bg_key: dict[str, Any] | None = None
                if raw_bg is not None:
                    boundary_groups_total += 1
                    kind = raw_bg["kind"]
                    if kind == "include":
                        wanted = np.array(raw_bg["desc_indices"], dtype=np.int32)
                        in_bg_mask = (
                            np.isin(cq_desc_idx, wanted)
                            if wanted.size > 0
                            else np.zeros(cq_corpus_size, dtype=bool)
                        )
                    elif kind == "complement":
                        excluded = np.array(raw_bg["excluded_desc_indices"], dtype=np.int32)
                        in_bg_mask = (
                            ~np.isin(cq_desc_idx, excluded)
                            if excluded.size > 0
                            else np.ones(cq_corpus_size, dtype=bool)
                        )
                    else:
                        raise ValueError(f"Unsupported boundary group kind {kind!r}")

                    bg_rec_ids = cq_item_ids[in_bg_mask]
                    bg_rec_descs = cq_desc_idx[in_bg_mask]
                    expected_bg_size = int(raw_bg["size"])
                    if int(bg_rec_ids.size) != expected_bg_size:
                        raise ValueError(
                            f"Boundary group size mismatch for {item_id}/{method_name}: "
                            f"got {bg_rec_ids.size}, expected {expected_bg_size}"
                        )

                    if expected_bg_size <= boundary_cap:
                        chosen_positions = list(range(expected_bg_size))
                        was_sampled = False
                    else:
                        chosen_positions = sorted(
                            boundary_rng.sample(range(expected_bg_size), boundary_cap)
                        )
                        was_sampled = True
                        boundary_groups_sampled += 1

                    sampled_records: list[dict[str, int]] = []
                    chosen_desc_counts: dict[int, int] = {}
                    for pos_i in chosen_positions:
                        rid = int(bg_rec_ids[pos_i])
                        d_idx = int(bg_rec_descs[pos_i])
                        sampled_records.append({"record_id": rid, "desc_index": d_idx})
                        if d_idx == -1:
                            item_empty_excluded += 1
                        else:
                            chosen_desc_counts[d_idx] = chosen_desc_counts.get(d_idx, 0) + 1

                    for d_idx, cnt in chosen_desc_counts.items():
                        pool_descs.add(d_idx)
                        method_desc_map.setdefault(d_idx, {})[method_name] = {
                            "positions": [int(raw_bg["start_pos"]), int(raw_bg["end_pos"])],
                            "in_boundary": True,
                            "boundary_slots": int(raw_bg["slots"]),
                            "boundary_size": expected_bg_size,
                            "record_count": cnt,
                        }

                    bg_key = {
                        "start_pos": int(raw_bg["start_pos"]),
                        "end_pos": int(raw_bg["end_pos"]),
                        "slots": int(raw_bg["slots"]),
                        "size": expected_bg_size,
                        "sampled": was_sampled,
                        "chosen_count": len(sampled_records),
                        "sampled_records": sampled_records,
                    }

                methods_key[method_name] = {
                    "full_groups": full_groups_key,
                    "boundary_group": bg_key,
                }

            total_empty_excluded += item_empty_excluded
            empty_excluded_by_item[item_id] = item_empty_excluded
            item_pool_descs[item_id] = pool_descs
            pair_method_info_by_item[item_id] = method_desc_map
            items_key[item_id] = {
                "survey_date": s_date.isoformat(),
                "corpus_size": cq_corpus_size,
                "methods": methods_key,
            }

        del cq_item_ids, cq_desc_idx

    needed_desc_indices = set().union(*item_pool_descs.values()) if item_pool_descs else set()
    desc_texts = _read_descriptions_subset(desc_path, needed_desc_indices)

    # Randomize item order and candidate order inside each item
    shuffled_item_ids = sorted(ties_items.keys())
    order_rng.shuffle(shuffled_item_ids)

    code_prefix = "REHEARSAL-" if rehearsal else ""
    item_width = max(3, len(str(len(shuffled_item_ids))))
    total_pairs_est = sum(len(item_pool_descs[iid]) for iid in shuffled_item_ids)
    pair_width = max(4, len(str(total_pairs_est)))

    pares: list[dict[str, str]] = []
    pairs_key: dict[str, dict[str, Any]] = {}
    item_code_by_id: dict[str, str] = {}
    pares_by_item: dict[str, list[dict[str, str]]] = {}

    pair_counter = 0
    for item_pos, item_id in enumerate(shuffled_item_ids, start=1):
        item_code = f"{code_prefix}I{item_pos:0{item_width}d}"
        item_code_by_id[item_id] = item_code
        items_key[item_id]["item_code"] = item_code

        cand_descs = sorted(item_pool_descs[item_id])
        order_rng.shuffle(cand_descs)

        item_pares: list[dict[str, str]] = []
        gt_descs = gt_desc_indices_by_item[item_id]
        method_map = pair_method_info_by_item[item_id]
        query_text = query_texts[item_id]

        for d_idx in cand_descs:
            pair_counter += 1
            par_id = f"{code_prefix}P{pair_counter:0{pair_width}d}"
            public_pair = {
                "par": par_id,
                "item": item_code,
                "consulta": query_text,
                "candidato": desc_texts[d_idx],
            }
            pares.append(public_pair)
            item_pares.append(public_pair)
            pairs_key[par_id] = {
                "item_id": item_id,
                "item_code": item_code,
                "desc_index": d_idx,
                "labelled": d_idx in gt_descs,
                "methods": method_map[d_idx],
            }
        pares_by_item[item_id] = item_pares

    out_path.mkdir(parents=True, exist_ok=True)
    pares_path = out_path / "pares.json"
    _atomic_write_json(pares_path, pares)
    pares_sha256 = compute_pairs_sha256(pares)
    pares_file_sha256 = _stream_file_sha256(pares_path)

    sample_meta: dict[str, Any] | None = None
    pares_amostra_sha256: str | None = None
    pares_amostra_file_sha256: str | None = None
    if sample_min_pairs > 0:
        sample_pool_items = sorted(ties_items.keys())
        sample_rng.shuffle(sample_pool_items)
        sampled_item_ids: list[str] = []
        sampled_count = 0
        for iid in sample_pool_items:
            sampled_item_ids.append(iid)
            sampled_count += len(pares_by_item[iid])
            if sampled_count >= sample_min_pairs:
                break
        sampled_set = set(sampled_item_ids)
        # Preserve pares.json relative order and exact pair/item dicts
        sample_pares = [
            p for iid in shuffled_item_ids if iid in sampled_set for p in pares_by_item[iid]
        ]
        amostra_path = out_path / "pares-amostra.json"
        _atomic_write_json(amostra_path, sample_pares)
        pares_amostra_sha256 = compute_pairs_sha256(sample_pares)
        pares_amostra_file_sha256 = _stream_file_sha256(amostra_path)
        sample_meta = {
            "min_pairs": sample_min_pairs,
            "seed": sample_seed,
            "item_ids": sampled_item_ids,
            "item_codes": [item_code_by_id[iid] for iid in sampled_item_ids],
            "pairs_count": len(sample_pares),
        }

    pair_counts = [len(pares_by_item[iid]) for iid in shuffled_item_ids]
    aggregates = {
        "items_count": len(shuffled_item_ids),
        "pairs_count": len(pares),
        "min_pairs_per_item": min(pair_counts) if pair_counts else 0,
        "max_pairs_per_item": max(pair_counts) if pair_counts else 0,
        "mean_pairs_per_item": (len(pares) / len(shuffled_item_ids)) if shuffled_item_ids else 0.0,
        "boundary_groups_total": boundary_groups_total,
        "boundary_groups_sampled": boundary_groups_sampled,
        "sample_items_count": len(sample_meta["item_ids"]) if sample_meta else 0,
        "sample_pairs_count": sample_meta["pairs_count"] if sample_meta else 0,
    }

    key_payload = {
        "rehearsal": bool(rehearsal),
        "split": split_name,
        "split_hash": run_data.get("split_hash", ""),
        "finalist": finalist,
        "methods": target_methods,
        "created_at": datetime.now(UTC).isoformat(),
        "provenance": {
            "run_output_sha256": run_output_sha256,
            "run_output_file": run_path.name,
            "split_hash": run_data.get("split_hash", ""),
            "descriptions_file_sha256": desc_manifest["file_sha256"],
            "queries_file_sha256": queries_prov.get("file_sha256", ""),
            "pares_sha256": pares_sha256,
            "pares_file_sha256": pares_file_sha256,
            "pares_amostra_sha256": pares_amostra_sha256,
            "pares_amostra_file_sha256": pares_amostra_file_sha256,
            "rng_scheme": RNG_SCHEME,
            "boundary_seed": boundary_seed,
            "order_seed": order_seed,
            "sample_seed": sample_seed,
            "boundary_cap": boundary_cap,
        },
        "empty_descriptions": {
            "total_excluded_records": total_empty_excluded,
            "by_item": empty_excluded_by_item,
        },
        "items": items_key,
        "pairs": pairs_key,
        "sample": sample_meta,
        "aggregates": aggregates,
    }
    resolved_key_dir.mkdir(parents=True, exist_ok=True)
    _atomic_write_json(resolved_key_dir / "chave-nao-abrir.json", key_payload)

    if rehearsal:
        (out_path / "REHEARSAL.txt").write_text(
            "ENSAIO DE REVISAO (tuning split) - NAO USAR COMO MEDICAO FINAL.\n",
            encoding="utf-8",
        )

    return aggregates
