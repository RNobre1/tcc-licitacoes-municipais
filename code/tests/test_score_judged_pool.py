"""Tests for post-judging R1 precision@10 scoring and agreement (Part B)."""

from __future__ import annotations

import itertools
import json
from io import StringIO
from pathlib import Path
from typing import Any

import pytest
from django.core.management import CommandError, call_command

from evaluation.battery.judgment_page import compute_pairs_sha256


def _make_synthetic_key_and_pools(
    tmp_path: Path,
    *,
    rehearsal: bool = False,
    split: str = "measurement",
    include_sample: bool = True,
) -> tuple[Path, Path, Path, dict[str, Any]]:
    """Build a minimal deterministic key JSON + optional pares/pares-amostra hashes."""
    prefix = "REHEARSAL-" if rehearsal else ""
    finalist = "e5"

    # Three items across two reports:
    # - repA_1: corpus_size=12, e5 full=[3 sim, 2 nao] + boundary(slots=5, size=5)
    #   bm25 full=[1 sim, 4 nao_sei] + boundary(slots=5, size=25, sampled=20)
    # - repA_2: corpus_size=7 (<10), no boundary, 7 slots (3 sim, 3 nao, 1 empty=-1)
    # - repB_1: corpus_size=15, e5 full=[10 nao_sei], bm25 full=[8 sim, 2 nao]
    # Note: Let's construct distinct desc_indices cleanly per item.
    pairs_public_full: list[dict[str, str]] = []
    pairs_key: dict[str, dict[str, Any]] = {}
    items_key: dict[str, dict[str, Any]] = {}

    def _add_pair(
        par_num: int,
        item_id: str,
        item_code: str,
        d_idx: int,
        labelled: bool,
        methods_meta: dict[str, Any],
    ) -> str:
        par_id = f"{prefix}P{par_num:04d}"
        pairs_public_full.append(
            {
                "par": par_id,
                "item": item_code,
                "consulta": f"SENSITIVE_QUERY_{item_id}",
                "candidato": f"SENSITIVE_CANDIDATE_{item_id}_{d_idx}",
            }
        )
        pairs_key[par_id] = {
            "item_id": item_id,
            "item_code": item_code,
            "desc_index": d_idx,
            "labelled": labelled,
            "methods": methods_meta,
        }
        return par_id

    # Item 1: repA_1
    ic1 = f"{prefix}I001"
    # desc 0,1,2 -> e5 full sim (cnt=1 each); desc 3,4 -> e5 full nao (cnt=1 each)
    # desc 5,6 (sim), 7,8 (nao), 9 (nao_sei) -> e5 boundary unsampled
    # desc 10 -> bm25 full sim (cnt=1); desc 11,12 -> bm25 full nao_sei (cnt=2 each -> 4 slots)
    # bm25 boundary (slots=5, size=25, sampled=20): 4 sim, 12 nao, 4 nao_sei
    for d in range(0, 5):
        _add_pair(
            d + 1,
            "repA_1",
            ic1,
            d,
            labelled=(d == 0),
            methods_meta={"e5": {"positions": [1, 5], "in_boundary": False, "record_count": 1}},
        )
    for d in range(5, 10):
        _add_pair(
            d + 1,
            "repA_1",
            ic1,
            d,
            labelled=False,
            methods_meta={
                "e5": {
                    "positions": [6, 10],
                    "in_boundary": True,
                    "boundary_slots": 5,
                    "boundary_size": 5,
                    "record_count": 1,
                }
            },
        )
    _add_pair(
        11,
        "repA_1",
        ic1,
        10,
        labelled=True,
        methods_meta={"bm25": {"positions": [1, 1], "in_boundary": False, "record_count": 1}},
    )
    for idx_offset, d in enumerate((11, 12), start=12):
        _add_pair(
            idx_offset,
            "repA_1",
            ic1,
            d,
            labelled=False,
            methods_meta={"bm25": {"positions": [2, 5], "in_boundary": False, "record_count": 2}},
        )
    for idx_offset, (d, rcnt) in enumerate(((13, 4), (14, 12), (15, 4)), start=14):
        _add_pair(
            idx_offset,
            "repA_1",
            ic1,
            d,
            labelled=False,
            methods_meta={
                "bm25": {
                    "positions": [6, 10],
                    "in_boundary": True,
                    "boundary_slots": 5,
                    "boundary_size": 25,
                    "record_count": rcnt,
                }
            },
        )

    items_key["repA_1"] = {
        "survey_date": "2026-06-01",
        "corpus_size": 12,
        "item_code": ic1,
        "methods": {
            "e5": {
                "full_groups": [
                    {
                        "start_pos": 1,
                        "end_pos": 5,
                        "size": 5,
                        "descriptions": [{"desc_index": d, "count": 1} for d in range(5)],
                    }
                ],
                "boundary_group": {
                    "start_pos": 6,
                    "end_pos": 10,
                    "slots": 5,
                    "size": 5,
                    "sampled": False,
                    "chosen_count": 5,
                    "sampled_records": [
                        {"record_id": 100 + d, "desc_index": d} for d in range(5, 10)
                    ],
                },
            },
            "bm25": {
                "full_groups": [
                    {
                        "start_pos": 1,
                        "end_pos": 1,
                        "size": 1,
                        "descriptions": [{"desc_index": 10, "count": 1}],
                    },
                    {
                        "start_pos": 2,
                        "end_pos": 5,
                        "size": 4,
                        "descriptions": [
                            {"desc_index": 11, "count": 2},
                            {"desc_index": 12, "count": 2},
                        ],
                    },
                ],
                "boundary_group": {
                    "start_pos": 6,
                    "end_pos": 10,
                    "slots": 5,
                    "size": 25,
                    "sampled": True,
                    "chosen_count": 20,
                    "sampled_records": (
                        [{"record_id": 200 + i, "desc_index": 13} for i in range(4)]
                        + [{"record_id": 210 + i, "desc_index": 14} for i in range(12)]
                        + [{"record_id": 230 + i, "desc_index": 15} for i in range(4)]
                    ),
                },
            },
        },
    }

    # Item 2: repA_2 (corpus_size=7 < 10, both identical, 1 empty desc_index=-1)
    ic2 = f"{prefix}I002"
    # desc 20,21,22 -> sim; desc 23 -> nao (x3); desc -1 -> empty => total 7
    for idx_offset, (d, rcnt) in enumerate(((20, 1), (21, 1), (22, 1), (23, 3)), start=17):
        _add_pair(
            idx_offset,
            "repA_2",
            ic2,
            d,
            labelled=(d == 20),
            methods_meta={
                "e5": {"positions": [1, 7], "in_boundary": False, "record_count": rcnt},
                "bm25": {"positions": [1, 7], "in_boundary": False, "record_count": rcnt},
            },
        )
    shared_fg_lt10 = [
        {
            "start_pos": 1,
            "end_pos": 7,
            "size": 7,
            "descriptions": [
                {"desc_index": 20, "count": 1},
                {"desc_index": 21, "count": 1},
                {"desc_index": 22, "count": 1},
                {"desc_index": 23, "count": 3},
                {"desc_index": -1, "count": 1},
            ],
        }
    ]
    items_key["repA_2"] = {
        "survey_date": "2026-06-01",
        "corpus_size": 7,
        "item_code": ic2,
        "methods": {
            "e5": {"full_groups": shared_fg_lt10, "boundary_group": None},
            "bm25": {"full_groups": shared_fg_lt10, "boundary_group": None},
        },
    }

    # Item 3: repB_1 (e5 all nao_sei -> 10 records of desc 30; bm25 -> 8 sim + 2 nao -> diff = -0.8)
    ic3 = f"{prefix}I003"
    _add_pair(
        21,
        "repB_1",
        ic3,
        30,
        labelled=False,
        methods_meta={"e5": {"positions": [1, 10], "in_boundary": False, "record_count": 10}},
    )
    _add_pair(
        22,
        "repB_1",
        ic3,
        31,
        labelled=True,
        methods_meta={"bm25": {"positions": [1, 8], "in_boundary": False, "record_count": 8}},
    )
    _add_pair(
        23,
        "repB_1",
        ic3,
        32,
        labelled=False,
        methods_meta={"bm25": {"positions": [9, 10], "in_boundary": False, "record_count": 2}},
    )
    items_key["repB_1"] = {
        "survey_date": "2026-06-01",
        "corpus_size": 15,
        "item_code": ic3,
        "methods": {
            "e5": {
                "full_groups": [
                    {
                        "start_pos": 1,
                        "end_pos": 10,
                        "size": 10,
                        "descriptions": [{"desc_index": 30, "count": 10}],
                    }
                ],
                "boundary_group": None,
            },
            "bm25": {
                "full_groups": [
                    {
                        "start_pos": 1,
                        "end_pos": 8,
                        "size": 8,
                        "descriptions": [{"desc_index": 31, "count": 8}],
                    },
                    {
                        "start_pos": 9,
                        "end_pos": 10,
                        "size": 2,
                        "descriptions": [{"desc_index": 32, "count": 2}],
                    },
                ],
                "boundary_group": None,
            },
        },
    }

    pares_sha256 = compute_pairs_sha256(pairs_public_full)
    pares_path = tmp_path / "pares.json"
    pares_path.write_text(json.dumps(pairs_public_full, indent=2), encoding="utf-8")

    sample_meta: dict[str, Any] | None = None
    pares_amostra_sha256: str | None = None
    amostra_path = tmp_path / "pares-amostra.json"
    if include_sample:
        sample_pairs = [p for p in pairs_public_full if p["item"] in {ic1, ic2}]
        pares_amostra_sha256 = compute_pairs_sha256(sample_pairs)
        amostra_path.write_text(json.dumps(sample_pairs, indent=2), encoding="utf-8")
        sample_meta = {
            "min_pairs": 15,
            "seed": 42,
            "item_ids": ["repA_1", "repA_2"],
            "item_codes": [ic1, ic2],
            "pairs_count": len(sample_pairs),
        }

    key_payload = {
        "rehearsal": rehearsal,
        "split": split,
        "split_hash": "hash-split-fixture",
        "finalist": finalist,
        "methods": [finalist, "bm25"],
        "created_at": "2026-12-06T12:00:00+00:00",
        "provenance": {
            "run_output_sha256": "a" * 64,
            "run_output_file": "run.json",
            "split_hash": "hash-split-fixture",
            "descriptions_file_sha256": "b" * 64,
            "queries_file_sha256": "c" * 64,
            "pares_sha256": pares_sha256,
            "pares_amostra_sha256": pares_amostra_sha256,
            "boundary_seed": 42,
            "order_seed": 42,
            "sample_seed": 42,
            "boundary_cap": 20,
        },
        "empty_descriptions": {
            "total_excluded_records": 2,
            "by_item": {"repA_1": 0, "repA_2": 2, "repB_1": 0},
        },
        "items": items_key,
        "pairs": pairs_key,
        "sample": sample_meta,
        "aggregates": {
            "items_count": 3,
            "pairs_count": len(pairs_key),
        },
    }
    key_path = tmp_path / "chave-nao-abrir.json"
    key_path.write_text(json.dumps(key_payload, indent=2), encoding="utf-8")

    # Author answers matching the comments above
    desc_answer_map = {
        # repA_1
        0: "sim",
        1: "sim",
        2: "sim",
        3: "nao",
        4: "nao",
        5: "sim",
        6: "sim",
        7: "nao",
        8: "nao",
        9: "nao_sei",
        10: "sim",
        11: "nao_sei",
        12: "nao_sei",
        13: "sim",
        14: "nao",
        15: "nao_sei",
        # repA_2
        20: "sim",
        21: "sim",
        22: "sim",
        23: "nao",
        # repB_1
        30: "nao_sei",
        31: "sim",
        32: "nao",
    }
    answers = {
        pid: {
            "r": desc_answer_map[pmeta["desc_index"]],
            "n": f"SENSITIVE_NOTE_DO_NOT_LEAK_{pid}",
        }
        for pid, pmeta in pairs_key.items()
    }
    return (
        key_path,
        pares_path,
        amostra_path,
        {
            "answers": answers,
            "pares_sha256": pares_sha256,
            "pares_amostra_sha256": pares_amostra_sha256,
            "key_payload": key_payload,
        },
    )


def _write_judgment_file(
    path: Path,
    *,
    judge: str,
    rehearsal: bool,
    answers: dict[str, dict[str, str]],
    pool_sha256: str | None = None,
) -> Path:
    payload: dict[str, Any] = {
        "judge": judge,
        "exported_at": "2026-12-06T15:00:00Z",
        "rehearsal": rehearsal,
        "answers": answers,
    }
    if pool_sha256 is not None:
        payload["pool_sha256"] = pool_sha256
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return path


def test_score_judged_pool_hand_computed_formula_sensitivity_reports_and_privacy(tmp_path: Path):
    """Exact hand-computed P@10, C(q)<10, boundary sampling, nao_sei, and reports."""
    from evaluation.battery.judgment_score import score_judged_pool

    key_path, _pares_path, _amostra_path, meta = _make_synthetic_key_and_pools(tmp_path)
    j_path = _write_judgment_file(
        tmp_path / "j_autor.json",
        judge="autor",
        rehearsal=False,
        answers=meta["answers"],
        pool_sha256=meta["pares_sha256"],
    )

    out_path = tmp_path / "result.json"
    result = score_judged_pool(
        key_path=key_path,
        judgment_paths=[j_path],
        output_path=out_path,
        n_bootstrap_resamples=200,
        n_permutation_resamples=200,
        seed=42,
    )

    assert result["rehearsal"] is False
    assert result["pool_provenance"]["judgments_origin"][0]["origin_source"] == "pool_hash"
    assert result["pool_provenance"]["judgments_origin"][0]["pool_scope"] == "full"
    assert result["pool_diagnostics"]["corpus_lt_10_count"] == 1
    assert result["pool_diagnostics"]["boundary_groups_sampled_by_method"] == {"e5": 0, "bm25": 1}

    per_item = result["decisive"]["per_item"]
    # repA_1: e5 full=3 + 5*(2/5)=5 -> 0.5; bm25 full=1 + 5*(4/20)=2 -> 0.2; diff = +0.3
    assert per_item["repA_1"]["finalist"] == pytest.approx(0.5, abs=1e-12)
    assert per_item["repA_1"]["bm25"] == pytest.approx(0.2, abs=1e-12)
    assert per_item["repA_1"]["diff"] == pytest.approx(0.3, abs=1e-12)

    # repA_2 (corpus_size=7 < 10, divides by 10, empty counts as 0): 0.3, diff=0
    assert per_item["repA_2"]["finalist"] == pytest.approx(0.3, abs=1e-12)
    assert per_item["repA_2"]["bm25"] == pytest.approx(0.3, abs=1e-12)
    assert per_item["repA_2"]["diff"] == pytest.approx(0.0, abs=1e-12)

    # repB_1: e5 = 0.0 (10 nao_sei -> 0), bm25 = 0.8 (8 sim) -> negative diff = -0.8
    assert per_item["repB_1"]["finalist"] == pytest.approx(0.0, abs=1e-12)
    assert per_item["repB_1"]["bm25"] == pytest.approx(0.8, abs=1e-12)
    assert per_item["repB_1"]["diff"] == pytest.approx(-0.8, abs=1e-12)

    # Overall mean P@10 and negative difference reported faithfully
    assert result["decisive"]["mean_p_at_10"]["e5"] == pytest.approx(
        (0.5 + 0.3 + 0.0) / 3, abs=1e-12
    )
    assert result["decisive"]["mean_p_at_10"]["bm25"] == pytest.approx(
        (0.2 + 0.3 + 0.8) / 3, abs=1e-12
    )
    assert result["decisive"]["diff_mean"] == pytest.approx((0.3 + 0.0 - 0.8) / 3, abs=1e-12)
    assert result["decisive"]["acceptance"]["outcome"] == "inconclusive"

    # Sensitivity 1: nao_sei removed (over decided positions only)
    # repA_1: e5 decided = 5 + 5*(4/5) = 9, sim = 5 -> 5/9
    #         bm25 decided = 1 + 5*(16/20) = 5, sim = 2 -> 2/5 = 0.4
    # repA_2: no nao_sei -> both have 7 decided (incl. empty desc_index=-1), sim=3 -> 3/7
    # repB_1: e5 has 10 nao_sei (0 decided -> None/excluded!), bm25 has 10 decided, 8 sim -> 0.8
    nsr = result["sensitivity"]["nao_sei_removed"]
    assert nsr["evaluated_items_by_method"] == {"e5": 2, "bm25": 3}
    assert nsr["paired_items_count"] == 2
    assert nsr["mean_p_at_10"]["e5"] == pytest.approx((5 / 9 + 3 / 7) / 2, abs=1e-12)
    assert nsr["mean_p_at_10"]["bm25"] == pytest.approx((0.4 + 3 / 7 + 0.8) / 3, abs=1e-12)
    assert nsr["diff_mean"] == pytest.approx(((5 / 9 - 0.4) + (3 / 7 - 3 / 7)) / 2, abs=1e-12)

    # Sensitivity 2: precision by distinct description
    # repA_1: e5 10 distinct (5 sim, 4 nao, 1 nao_sei -> 0.5, 5/9 decided);
    #         bm25 6 distinct (2 sim, 1 nao, 3 nao_sei -> 2/6, 2/3 decided)
    # repA_2: 4 distinct (3 sim, 1 nao -> 0.75, 0.75 decided)
    # repB_1: e5 1 distinct nao_sei; bm25 2 distinct (1 sim, 1 nao -> 0.5)
    dd = result["sensitivity"]["distinct_description"]
    assert dd["nao_sei_as_nao"]["mean_precision"]["e5"] == pytest.approx(
        (0.5 + 0.75 + 0.0) / 3, abs=1e-12
    )
    assert dd["nao_sei_as_nao"]["mean_precision"]["bm25"] == pytest.approx(
        (2 / 6 + 0.75 + 0.5) / 3, abs=1e-12
    )
    assert dd["audit_pooled"]["e5"]["sim"] == 8
    assert dd["audit_pooled"]["e5"]["nao"] == 5
    assert dd["audit_pooled"]["e5"]["nao_sei"] == 2
    assert dd["audit_pooled"]["e5"]["precision_over_decided"] == pytest.approx(8 / 13, abs=1e-12)

    # Sensitivity 3: per quotation report
    by_rep = result["sensitivity"]["by_report"]
    assert by_rep["reports_count"] == 2
    assert set(by_rep["reports"].keys()) == {"repA", "repB"}
    assert by_rep["reports"]["repA"]["items_count"] == 2
    assert by_rep["reports"]["repA"]["corpus_lt_10_count"] == 1
    assert by_rep["reports"]["repA"]["mean_p_at_10"]["e5"] == pytest.approx(0.4, abs=1e-12)
    assert by_rep["reports"]["repA"]["mean_p_at_10"]["bm25"] == pytest.approx(0.25, abs=1e-12)
    assert by_rep["reports"]["repB"]["items_count"] == 1
    assert by_rep["reports"]["repB"]["diff_mean"] == pytest.approx(-0.8, abs=1e-12)

    # Control summary
    assert result["pool_diagnostics"]["control_labelled_primary"]["pairs_count"] == 4
    assert result["pool_diagnostics"]["control_labelled_primary"]["sim"] == 4

    # Privacy: zero sensitive query/candidate/note strings anywhere in JSON output
    out_text = out_path.read_text(encoding="utf-8")
    assert "SENSITIVE_QUERY" not in out_text
    assert "SENSITIVE_CANDIDATE" not in out_text
    assert "SENSITIVE_NOTE" not in out_text


def test_score_judged_pool_expected_value_matches_exhaustive_permutation(tmp_path: Path):
    """Expected P@10 over boundary group matches exhaustive permutation of tie orderings."""
    from evaluation.battery.judgment_score import score_judged_pool

    # 6 full slots (4 sim, 2 nao) + boundary group (size 6, s=4: 3 sim, 2 nao, 1 nao_sei).
    # Total top-10 slots = 6 + 4 = 10.
    boundary_labels = ["sim", "sim", "sim", "nao", "nao", "nao_sei"]  # 6 records
    full_labels = ["sim", "sim", "sim", "sim", "nao", "nao"]  # 6 records

    # Exhaustive mean over all 6! = 720 boundary orderings
    total_p10 = 0.0
    perms = list(itertools.permutations(range(6)))
    full_hits = sum(1 for lbl in full_labels if lbl == "sim")
    for perm in perms:
        chosen_top4 = perm[:4]
        bg_hits = sum(1 for idx in chosen_top4 if boundary_labels[idx] == "sim")
        total_p10 += (full_hits + bg_hits) / 10.0
    exhaustive_expected = total_p10 / len(perms)

    pairs_key: dict[str, Any] = {}
    answers: dict[str, dict[str, str]] = {}
    fg_descs: list[dict[str, int]] = []
    for i, lbl in enumerate(full_labels):
        pid = f"P{i + 1:04d}"
        pairs_key[pid] = {
            "item_id": "perm_1",
            "item_code": "I001",
            "desc_index": i,
            "labelled": False,
            "methods": {"e5": {}, "bm25": {}},
        }
        answers[pid] = {"r": lbl}
        fg_descs.append({"desc_index": i, "count": 1})

    bg_records: list[dict[str, int]] = []
    for j, lbl in enumerate(boundary_labels):
        d_idx = 100 + j
        pid = f"P{10 + j:04d}"
        pairs_key[pid] = {
            "item_id": "perm_1",
            "item_code": "I001",
            "desc_index": d_idx,
            "labelled": False,
            "methods": {"e5": {}, "bm25": {}},
        }
        answers[pid] = {"r": lbl}
        bg_records.append({"record_id": 1000 + j, "desc_index": d_idx})

    method_struct = {
        "full_groups": [{"start_pos": 1, "end_pos": 6, "size": 6, "descriptions": fg_descs}],
        "boundary_group": {
            "start_pos": 7,
            "end_pos": 10,
            "slots": 4,
            "size": 6,
            "sampled": False,
            "chosen_count": 6,
            "sampled_records": bg_records,
        },
    }
    key_payload = {
        "rehearsal": False,
        "split": "measurement",
        "split_hash": "h",
        "finalist": "e5",
        "methods": ["e5", "bm25"],
        "provenance": {"run_output_sha256": "x" * 64},
        "empty_descriptions": {"total_excluded_records": 0, "by_item": {"perm_1": 0}},
        "items": {
            "perm_1": {
                "survey_date": "2026-06-01",
                "corpus_size": 12,
                "item_code": "I001",
                "methods": {"e5": method_struct, "bm25": method_struct},
            }
        },
        "pairs": pairs_key,
        "sample": None,
    }
    key_path = tmp_path / "key.json"
    key_path.write_text(json.dumps(key_payload), encoding="utf-8")
    j_path = _write_judgment_file(
        tmp_path / "j.json", judge="autor", rehearsal=False, answers=answers
    )

    res = score_judged_pool(
        key_path=key_path,
        judgment_paths=[j_path],
        n_bootstrap_resamples=50,
        n_permutation_resamples=50,
        seed=42,
    )
    assert res["decisive"]["per_item"]["perm_1"]["finalist"] == pytest.approx(
        exhaustive_expected, abs=1e-12
    )
    assert res["pool_provenance"]["judgments_origin"][0]["origin_source"] == "key_provenance"


def test_score_judged_pool_coverage_failures_never_count_as_nao(tmp_path: Path):
    """Missing judgment, empty answer, invalid value, or incomplete sample must raise."""
    from evaluation.battery.judgment_score import score_judged_pool

    key_path, _pares, _amostra, meta = _make_synthetic_key_and_pools(tmp_path)

    # 1. Missing one pair
    missing_answers = dict(meta["answers"])
    first_pid = next(iter(missing_answers))
    missing_answers.pop(first_pid)
    j_missing = _write_judgment_file(
        tmp_path / "j_missing.json",
        judge="autor",
        rehearsal=False,
        answers=missing_answers,
        pool_sha256=meta["pares_sha256"],
    )
    with pytest.raises(ValueError, match="missing"):
        score_judged_pool(key_path=key_path, judgment_paths=[j_missing])

    # 2. Blank 'r' / invalid value
    invalid_answers = {k: dict(v) for k, v in meta["answers"].items()}
    invalid_answers[first_pid] = {"r": "talvez"}
    j_invalid = _write_judgment_file(
        tmp_path / "j_invalid.json",
        judge="autor",
        rehearsal=False,
        answers=invalid_answers,
        pool_sha256=meta["pares_sha256"],
    )
    with pytest.raises(ValueError, match="invalid"):
        score_judged_pool(key_path=key_path, judgment_paths=[j_invalid])

    # 3. Sample-only judge missing one sample pair fails even when primary full judge is present
    j_full = _write_judgment_file(
        tmp_path / "j_full.json",
        judge="autor",
        rehearsal=False,
        answers=meta["answers"],
        pool_sha256=meta["pares_sha256"],
    )
    sample_item_ids = set(meta["key_payload"]["sample"]["item_ids"])
    sample_answers = {
        pid: dict(meta["answers"][pid])
        for pid, pmeta in meta["key_payload"]["pairs"].items()
        if pmeta["item_id"] in sample_item_ids
    }
    sample_answers.pop(next(iter(sample_answers)))
    j_bad_sample = _write_judgment_file(
        tmp_path / "j_bad_sample.json",
        judge="servidora",
        rehearsal=False,
        answers=sample_answers,
        pool_sha256=meta["pares_amostra_sha256"],
    )
    with pytest.raises(ValueError, match="missing"):
        score_judged_pool(key_path=key_path, judgment_paths=[j_full, j_bad_sample])

    # 4. Passing ONLY a sample file (without full-pool judge) fails coverage
    sample_complete = {
        pid: dict(meta["answers"][pid])
        for pid, pmeta in meta["key_payload"]["pairs"].items()
        if pmeta["item_id"] in sample_item_ids
    }
    j_only_sample = _write_judgment_file(
        tmp_path / "j_only_sample.json",
        judge="servidora",
        rehearsal=False,
        answers=sample_complete,
        pool_sha256=meta["pares_amostra_sha256"],
    )
    with pytest.raises(ValueError, match="full"):
        score_judged_pool(key_path=key_path, judgment_paths=[j_only_sample])


def test_score_judged_pool_refuses_rehearsal_and_pool_hash_mismatch(tmp_path: Path):
    """Scorer refuses rehearsal, prefix, missing-flag, and pool_sha256 mismatches."""
    from evaluation.battery.judgment_score import score_judged_pool

    meas_dir = tmp_path / "meas"
    reh_dir = tmp_path / "reh"
    meas_dir.mkdir()
    reh_dir.mkdir()

    meas_key, _, _, meas_meta = _make_synthetic_key_and_pools(
        meas_dir, rehearsal=False, split="measurement"
    )
    reh_key, _, _, reh_meta = _make_synthetic_key_and_pools(reh_dir, rehearsal=True, split="tuning")

    # Rehearsal judgment export vs measurement key -> REFUSE
    j_reh = _write_judgment_file(
        tmp_path / "j_reh.json",
        judge="autor",
        rehearsal=True,
        answers=reh_meta["answers"],
        pool_sha256=reh_meta["pares_sha256"],
    )
    with pytest.raises(ValueError, match="rehearsal"):
        score_judged_pool(key_path=meas_key, judgment_paths=[j_reh])

    # Even if rehearsal flag on JSON was tampered to False, REHEARSAL- pair IDs & pool_sha256 refuse
    j_reh_tampered = _write_judgment_file(
        tmp_path / "j_reh_tampered.json",
        judge="autor",
        rehearsal=False,
        answers=reh_meta["answers"],
        pool_sha256=reh_meta["pares_sha256"],
    )
    with pytest.raises(ValueError, match="REHEARSAL-|pool_sha256"):
        score_judged_pool(key_path=meas_key, judgment_paths=[j_reh_tampered])

    # Measurement judgment export vs rehearsal key -> REFUSE
    j_meas = _write_judgment_file(
        tmp_path / "j_meas.json",
        judge="autor",
        rehearsal=False,
        answers=meas_meta["answers"],
        pool_sha256=meas_meta["pares_sha256"],
    )
    with pytest.raises(ValueError, match="rehearsal"):
        score_judged_pool(key_path=reh_key, judgment_paths=[j_meas])

    # Missing boolean rehearsal flag -> REFUSE
    bad_flag_path = tmp_path / "j_no_flag.json"
    bad_flag_path.write_text(
        json.dumps({"judge": "autor", "answers": meas_meta["answers"]}), encoding="utf-8"
    )
    with pytest.raises(ValueError, match="rehearsal"):
        score_judged_pool(key_path=meas_key, judgment_paths=[bad_flag_path])

    # Wrong pool_sha256 -> REFUSE
    j_wrong_hash = _write_judgment_file(
        tmp_path / "j_wrong_hash.json",
        judge="autor",
        rehearsal=False,
        answers=meas_meta["answers"],
        pool_sha256="f" * 64,
    )
    with pytest.raises(ValueError, match="pool_sha256"):
        score_judged_pool(key_path=meas_key, judgment_paths=[j_wrong_hash])


def test_score_judged_pool_kappa_hand_computed_tables_and_item_bootstrap(tmp_path: Path):
    """Exact 3x3 & 2x2 kappa, item-level bootstrap CI, and sample P@10 per judge."""
    from evaluation.battery.judgment_score import compute_cohens_kappa, score_judged_pool

    # Hand-computed 3x3 table (10 pairs: 4 s/s, 3 n/n, 1 ns/ns, 1 s/n, 1 n/ns)
    # p_o=0.8; rows=[5,4,1], cols=[4,4,2]; p_e=(20+16+2)/100=0.38; kappa=21/31
    obs_a = ["sim"] * 4 + ["nao"] * 3 + ["nao_sei"] + ["sim", "nao"]
    obs_b = ["sim"] * 4 + ["nao"] * 3 + ["nao_sei"] + ["nao", "nao_sei"]
    raw_3, kappa_3, mat_3 = compute_cohens_kappa(obs_a, obs_b, ("sim", "nao", "nao_sei"))
    assert raw_3 == pytest.approx(0.8, abs=1e-12)
    assert kappa_3 == pytest.approx(21.0 / 31.0, abs=1e-12)
    assert mat_3 == [[4, 1, 0], [0, 3, 1], [0, 0, 1]]

    # Binary sim vs rest: p_o=0.9, p_e=(5*4+5*6)/100=0.5 -> kappa=0.8
    bin_a = ["sim" if x == "sim" else "not_sim" for x in obs_a]
    bin_b = ["sim" if x == "sim" else "not_sim" for x in obs_b]
    raw_2, kappa_2, mat_2 = compute_cohens_kappa(bin_a, bin_b, ("sim", "not_sim"))
    assert raw_2 == pytest.approx(0.9, abs=1e-12)
    assert kappa_2 == pytest.approx(0.8, abs=1e-12)
    assert mat_2 == [[4, 1], [0, 5]]

    # End-to-end 2-judge scoring (autor = full pool, servidora = sample repA_1 + repA_2)
    # repA_1 has 16 pairs, repA_2 has 4 pairs -> cluster bootstrap resamples ITEMS,
    # so picking {repA_1, repA_1} vs {repA_2, repA_2} vs mixed produces distinct cluster CIs.
    key_path, _pares, _amostra, meta = _make_synthetic_key_and_pools(tmp_path)
    j_autor = _write_judgment_file(
        tmp_path / "autor.json",
        judge="autor",
        rehearsal=False,
        answers=meta["answers"],
        pool_sha256=meta["pares_sha256"],
    )

    sample_item_ids = set(meta["key_payload"]["sample"]["item_ids"])
    # servidora agrees on repA_1 (except 1 pair), flips all 4 pairs on repA_2
    serv_answers: dict[str, dict[str, str]] = {}
    for pid, pmeta in meta["key_payload"]["pairs"].items():
        if pmeta["item_id"] not in sample_item_ids:
            continue
        base_r = meta["answers"][pid]["r"]
        if pmeta["item_id"] == "repA_1":
            # Flip 1 pair (desc_index 0: sim -> nao)
            serv_answers[pid] = {"r": "nao" if pmeta["desc_index"] == 0 else base_r}
        else:
            # repA_2: invert sim <-> nao on all 4 pairs
            serv_answers[pid] = {"r": "nao" if base_r == "sim" else "sim"}

    j_serv = _write_judgment_file(
        tmp_path / "servidora.json",
        judge="servidora",
        rehearsal=False,
        answers=serv_answers,
        pool_sha256=meta["pares_amostra_sha256"],
    )

    res1 = score_judged_pool(
        key_path=key_path,
        judgment_paths=[j_autor, j_serv],
        n_bootstrap_resamples=500,
        n_permutation_resamples=200,
        seed=42,
    )
    res1_dup = score_judged_pool(
        key_path=key_path,
        judgment_paths=[j_autor, j_serv],
        n_bootstrap_resamples=500,
        n_permutation_resamples=200,
        seed=42,
    )
    assert res1["agreement"] == res1_dup["agreement"]
    assert len(res1["agreement"]) == 1
    agr = res1["agreement"][0]
    assert agr["judge_a"] == "autor"
    assert agr["judge_b"] == "servidora"
    assert agr["shared_items_count"] == 2
    assert agr["shared_pairs_count"] == 20

    # Because repA_1 has 15/16 agreement (raw=0.9375) and repA_2 has 0/4 agreement (raw=0.0):
    # Item-level bootstrap hits raw_agreement=0.0 when sampling {repA_2, repA_2},
    # whereas pair-level bootstrap would NEVER hit 0.0!
    assert agr["three_category"]["raw_agreement"] == pytest.approx(15 / 20, abs=1e-12)
    assert agr["three_category"]["raw_agreement_ci_95"][0] == pytest.approx(0.0, abs=1e-12)
    assert agr["three_category"]["cohens_kappa_ci_95"][0] < agr["three_category"]["cohens_kappa"]

    # Sample P@10 per method under each judge
    sbj = res1["sample_by_judge"]
    assert sbj["sample_items_count"] == 2
    assert sbj["sample_pairs_count"] == 20
    # Under autor on [repA_1, repA_2]: e5=(0.5+0.3)/2=0.4; bm25=(0.2+0.3)/2=0.25
    assert sbj["judges"]["autor"]["mean_p_at_10"]["e5"] == pytest.approx(0.4, abs=1e-12)
    assert sbj["judges"]["autor"]["mean_p_at_10"]["bm25"] == pytest.approx(0.25, abs=1e-12)
    # Under servidora on [repA_1, repA_2]:
    # repA_1: desc 0 flipped sim->nao => e5 = 0.4, bm25 = 0.2
    # repA_2: sim<->nao flips 3x1 and 1x3 => both e5 and bm25 remain 0.3
    assert sbj["judges"]["servidora"]["mean_p_at_10"]["e5"] == pytest.approx(
        (0.4 + 0.3) / 2, abs=1e-12
    )
    assert sbj["judges"]["servidora"]["mean_p_at_10"]["bm25"] == pytest.approx(
        (0.2 + 0.3) / 2, abs=1e-12
    )


def test_score_judged_pool_cli_command_and_no_descriptions_in_stdout(tmp_path: Path):
    """CLI score_judged_pool runs cleanly, writes JSON, and prints aggregates only."""
    key_path, _pares, _amostra, meta = _make_synthetic_key_and_pools(tmp_path)
    j_path = _write_judgment_file(
        tmp_path / "autor.json",
        judge="autor",
        rehearsal=False,
        answers=meta["answers"],
        pool_sha256=meta["pares_sha256"],
    )
    out_file = tmp_path / "cli_scored.json"
    stdout_buf = StringIO()

    call_command(
        "score_judged_pool",
        key=str(key_path),
        judgments=[str(j_path)],
        output=str(out_file),
        bootstrap_resamples=100,
        permutation_resamples=100,
        seed=42,
        stdout=stdout_buf,
    )

    assert out_file.is_file()
    out_text = out_file.read_text(encoding="utf-8")
    stdout_text = stdout_buf.getvalue()
    assert "SENSITIVE_QUERY" not in stdout_text
    assert "SENSITIVE_CANDIDATE" not in stdout_text
    assert "SENSITIVE_NOTE" not in stdout_text
    assert "SENSITIVE_NOTE" not in out_text
    assert "items=3" in stdout_text or "3 items" in stdout_text
    data = json.loads(out_text)
    assert data["primary_judge"] == "autor"

    # Refuses rehearsal mismatch on CLI with CommandError
    reh_dir = tmp_path / "reh_cli"
    reh_dir.mkdir()
    reh_key, _, _, _ = _make_synthetic_key_and_pools(reh_dir, rehearsal=True, split="tuning")
    with pytest.raises(CommandError, match="rehearsal"):
        call_command("score_judged_pool", key=str(reh_key), judgments=[str(j_path)])
