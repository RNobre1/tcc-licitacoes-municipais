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

    # S07: key with rehearsal=True and split=measurement -> REFUSE
    bad_key_dir = tmp_path / "bad_rehearsal_meas_key"
    bad_key_dir.mkdir()
    bad_key, _, _, bad_meta = _make_synthetic_key_and_pools(
        bad_key_dir, rehearsal=True, split="measurement"
    )
    j_bad_key = _write_judgment_file(
        tmp_path / "j_for_bad_key.json",
        judge="autor",
        rehearsal=True,
        answers=bad_meta["answers"],
        pool_sha256=bad_meta["pares_sha256"],
    )
    with pytest.raises(ValueError, match="rehearsal=True with split='measurement'"):
        score_judged_pool(key_path=bad_key, judgment_paths=[j_bad_key])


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
    assert sbj["judges"]["autor"]["omitted_items_count"] == 0
    assert sbj["judges"]["servidora"]["omitted_items_count"] == 0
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


def _build_multi_item_flat_key_and_pools(
    tmp_path: Path,
    *,
    items_spec: list[tuple[str, int, int, int, int]],
    rehearsal: bool = False,
) -> tuple[Path, str, str | None, dict[str, Any]]:
    """Build a multi-item key where each item has 10 slots for finalist and 10 slots for bm25.

    items_spec: list of (item_id, fin_sim, fin_nao, bm_sim, bm_nao) summing to 10 per method.
    Pair count per item: 2 (when 1 sim + 1 nao_or_sim) or exact distinct descriptions per slot.
    """
    prefix = "REHEARSAL-" if rehearsal else ""
    pairs_public: list[dict[str, str]] = []
    pairs_key: dict[str, dict[str, Any]] = {}
    items_key: dict[str, dict[str, Any]] = {}
    answers: dict[str, dict[str, str]] = {}

    par_counter = 0
    for idx, (iid, f_sim, f_nao, b_sim, b_nao) in enumerate(items_spec, start=1):
        assert f_sim + f_nao == 10 and b_sim + b_nao == 10
        item_code = f"{prefix}I{idx:03d}"

        def _make_method(
            m_name: str,
            n_sim: int,
            n_nao: int,
            d_base: int,
            *,
            iid: str = iid,
            item_code: str = item_code,
        ) -> dict[str, Any]:
            nonlocal par_counter
            descs: list[dict[str, int]] = []
            for d_off, (cnt, label) in enumerate(((n_sim, "sim"), (n_nao, "nao"))):
                if cnt == 0:
                    continue
                d_idx = d_base + d_off
                par_counter += 1
                pid = f"{prefix}P{par_counter:04d}"
                pairs_public.append(
                    {
                        "par": pid,
                        "item": item_code,
                        "consulta": f"QUERY_{iid}",
                        "candidato": f"CAND_{iid}_{m_name}_{d_idx}",
                    }
                )
                pairs_key[pid] = {
                    "item_id": iid,
                    "item_code": item_code,
                    "desc_index": d_idx,
                    "labelled": False,
                    "methods": {
                        m_name: {"positions": [1, 10], "in_boundary": False, "record_count": cnt}
                    },
                }
                answers[pid] = {"r": label}
                descs.append({"desc_index": d_idx, "count": cnt})
            return {
                "full_groups": [{"start_pos": 1, "end_pos": 10, "size": 10, "descriptions": descs}],
                "boundary_group": None,
            }

        items_key[iid] = {
            "survey_date": "2026-06-01",
            "corpus_size": 10,
            "item_code": item_code,
            "methods": {
                "e5": _make_method("e5", f_sim, f_nao, 0),
                "bm25": _make_method("bm25", b_sim, b_nao, 10),
            },
        }

    pares_sha256 = compute_pairs_sha256(pairs_public)
    sample_item_id = items_spec[0][0]
    sample_code = items_key[sample_item_id]["item_code"]
    sample_pairs = [p for p in pairs_public if p["item"] == sample_code]
    sample_sha = compute_pairs_sha256(sample_pairs)

    key_payload = {
        "rehearsal": rehearsal,
        "split": "tuning" if rehearsal else "measurement",
        "split_hash": "hash-multi",
        "finalist": "e5",
        "methods": ["e5", "bm25"],
        "provenance": {
            "run_output_sha256": "a" * 64,
            "pares_sha256": pares_sha256,
            "pares_amostra_sha256": sample_sha,
        },
        "empty_descriptions": {"total_excluded_records": 0, "by_item": {}},
        "items": items_key,
        "pairs": pairs_key,
        "sample": {
            "min_pairs": len(sample_pairs),
            "seed": 42,
            "item_ids": [sample_item_id],
            "item_codes": [sample_code],
            "pairs_count": len(sample_pairs),
        },
    }
    key_path = tmp_path / "chave-nao-abrir.json"
    key_path.write_text(json.dumps(key_payload), encoding="utf-8")
    return key_path, pares_sha256, sample_sha, answers


def test_score_judged_pool_refuses_missing_pool_hash_unless_explicitly_allowed(tmp_path: Path):
    """PB-F1: pool 2 key + pool 1 judgment without pool_sha256 refuses unless allowed."""
    from evaluation.battery.judgment_score import score_judged_pool

    dir1 = tmp_path / "pool1"
    dir2 = tmp_path / "pool2"
    dir1.mkdir()
    dir2.mkdir()
    _k1, _s1, _a1, meta1 = _make_synthetic_key_and_pools(dir1, rehearsal=False)
    k2, _s2, _a2, meta2 = _make_synthetic_key_and_pools(dir2, rehearsal=False)
    # Give pool 2 a different pares_sha256 even though pair IDs are sequential P0001..P0023
    k2_data = json.loads(k2.read_text(encoding="utf-8"))
    k2_data["provenance"]["pares_sha256"] = "9" * 64
    k2.write_text(json.dumps(k2_data), encoding="utf-8")

    # Pool 1 judgment with pool_sha256 stripped out
    j_no_hash = _write_judgment_file(
        tmp_path / "pool1_stripped.json",
        judge="autor",
        rehearsal=False,
        answers=meta1["answers"],
        pool_sha256=None,
    )
    with pytest.raises(ValueError, match="pool_sha256"):
        score_judged_pool(key_path=k2, judgment_paths=[j_no_hash])

    with pytest.raises(CommandError, match="pool_sha256"):
        call_command("score_judged_pool", key=str(k2), judgments=[str(j_no_hash)])

    # Explicit legacy flag allows scoring hashless judgment export
    out_legacy = tmp_path / "legacy_scored.json"
    call_command(
        "score_judged_pool",
        key=str(k2),
        judgments=[str(j_no_hash)],
        output=str(out_legacy),
        bootstrap_resamples=100,
        permutation_resamples=100,
        allow_missing_pool_hash=True,
    )
    assert out_legacy.is_file()

    # Even with allow_missing_pool_hash=True, an explicit mismatched hash must still refuse
    j_wrong_hash = _write_judgment_file(
        tmp_path / "pool1_wrong_hash.json",
        judge="autor",
        rehearsal=False,
        answers=meta2["answers"],
        pool_sha256=meta1["pares_sha256"],
    )
    with pytest.raises(ValueError, match="pool_sha256"):
        score_judged_pool(
            key_path=k2,
            judgment_paths=[j_wrong_hash],
            allow_missing_pool_hash=True,
        )


def test_score_judged_pool_acceptance_direction_and_cli_reporting(tmp_path: Path):
    """PB-F2: acceptance includes negative/positive/indeterminate direction, printed on CLI."""
    from evaluation.battery.judgment_score import score_judged_pool

    # Negative significant configuration: 12 items with diff in {-0.1, -0.2} (~ -0.167, CI95 < 0)
    neg_spec = [(f"neg_{i}", 5, 5, 7, 3) for i in range(8)] + [
        (f"neg_{i}", 6, 4, 7, 3) for i in range(8, 12)
    ]
    neg_dir = tmp_path / "neg"
    neg_dir.mkdir()
    neg_key, neg_sha, _, neg_ans = _build_multi_item_flat_key_and_pools(
        neg_dir, items_spec=neg_spec
    )
    j_neg = _write_judgment_file(
        neg_dir / "j.json",
        judge="autor",
        rehearsal=False,
        answers=neg_ans,
        pool_sha256=neg_sha,
    )
    out_neg = neg_dir / "out.json"
    buf_neg = StringIO()
    call_command(
        "score_judged_pool",
        key=str(neg_key),
        judgments=[str(j_neg)],
        output=str(out_neg),
        bootstrap_resamples=1000,
        permutation_resamples=500,
        seed=42,
        stdout=buf_neg,
    )
    res_neg = json.loads(out_neg.read_text(encoding="utf-8"))
    acc_neg = res_neg["decisive"]["acceptance"]
    assert acc_neg["diff_mean"] == pytest.approx(-1 / 6, abs=1e-12)
    assert acc_neg["ci_95"][1] < 0.0
    assert acc_neg["outcome"] == "inconclusive"
    assert acc_neg["direction"] == "negative"
    assert "negative" in buf_neg.getvalue()

    # Positive significant configuration: CI95 lower > 0 -> direction == positive
    pos_spec = [(f"pos_{i}", 7, 3, 5, 5) for i in range(8)] + [
        (f"pos_{i}", 7, 3, 6, 4) for i in range(8, 12)
    ]
    pos_dir = tmp_path / "pos"
    pos_dir.mkdir()
    pos_key, pos_sha, _, pos_ans = _build_multi_item_flat_key_and_pools(
        pos_dir, items_spec=pos_spec
    )
    j_pos = _write_judgment_file(
        pos_dir / "j.json",
        judge="autor",
        rehearsal=False,
        answers=pos_ans,
        pool_sha256=pos_sha,
    )
    res_pos = score_judged_pool(
        key_path=pos_key,
        judgment_paths=[j_pos],
        n_bootstrap_resamples=1000,
        n_permutation_resamples=500,
        seed=42,
    )
    assert res_pos["decisive"]["acceptance"]["ci_95"][0] > 0.0
    assert res_pos["decisive"]["acceptance"]["outcome"] == "accepted"
    assert res_pos["decisive"]["acceptance"]["direction"] == "positive"

    # Indeterminate configuration: CI95 straddles 0 -> direction == indeterminate
    ind_spec = [(f"ind_{i}", 7, 3, 5, 5) for i in range(6)] + [
        (f"ind_{i}", 5, 5, 7, 3) for i in range(6, 12)
    ]
    ind_dir = tmp_path / "ind"
    ind_dir.mkdir()
    ind_key, ind_sha, _, ind_ans = _build_multi_item_flat_key_and_pools(
        ind_dir, items_spec=ind_spec
    )
    j_ind = _write_judgment_file(
        ind_dir / "j.json",
        judge="autor",
        rehearsal=False,
        answers=ind_ans,
        pool_sha256=ind_sha,
    )
    res_ind = score_judged_pool(
        key_path=ind_key,
        judgment_paths=[j_ind],
        n_bootstrap_resamples=1000,
        n_permutation_resamples=500,
        seed=42,
    )
    assert res_ind["decisive"]["acceptance"]["ci_95"][0] <= 0.0
    assert res_ind["decisive"]["acceptance"]["ci_95"][1] >= 0.0
    assert res_ind["decisive"]["acceptance"]["direction"] == "indeterminate"

    # S03 & S04: exact zero-diff tie (ci_95 == [0.0, 0.0]) MUST be indeterminate, never neg/pos
    eq_spec = [(f"eq_{i}", 5, 5, 5, 5) for i in range(6)]
    eq_dir = tmp_path / "eq"
    eq_dir.mkdir()
    eq_key, eq_sha, _, eq_ans = _build_multi_item_flat_key_and_pools(eq_dir, items_spec=eq_spec)
    j_eq = _write_judgment_file(
        eq_dir / "j.json",
        judge="autor",
        rehearsal=False,
        answers=eq_ans,
        pool_sha256=eq_sha,
    )
    res_eq = score_judged_pool(
        key_path=eq_key,
        judgment_paths=[j_eq],
        n_bootstrap_resamples=200,
        n_permutation_resamples=200,
        seed=42,
    )
    assert res_eq["decisive"]["acceptance"]["ci_95"] == [0.0, 0.0]
    assert res_eq["decisive"]["acceptance"]["outcome"] == "tie"
    assert res_eq["decisive"]["acceptance"]["direction"] == "indeterminate"


def test_score_judged_pool_requires_primary_judge_when_multiple_full_judges(tmp_path: Path):
    """PB-F3: one full judge auto-selects; >1 full judges refuses without --primary-judge."""
    from evaluation.battery.judgment_score import score_judged_pool

    key_path, _pares, _amostra, meta = _make_synthetic_key_and_pools(tmp_path)
    j_a = _write_judgment_file(
        tmp_path / "j_a.json",
        judge="autor",
        rehearsal=False,
        answers=meta["answers"],
        pool_sha256=meta["pares_sha256"],
    )
    flipped = {
        pid: {"r": "nao" if val["r"] == "sim" else "sim"} for pid, val in meta["answers"].items()
    }
    j_b = _write_judgment_file(
        tmp_path / "j_b.json",
        judge="revisor",
        rehearsal=False,
        answers=flipped,
        pool_sha256=meta["pares_sha256"],
    )

    # Multiple full judges without primary_judge -> refuse clearly
    with pytest.raises(ValueError, match="primary_judge|--primary-judge"):
        score_judged_pool(key_path=key_path, judgment_paths=[j_a, j_b])

    with pytest.raises(CommandError, match="primary-judge"):
        call_command("score_judged_pool", key=str(key_path), judgments=[str(j_a), str(j_b)])

    # With explicit primary_judge, order of files does not change decisive result
    res_ab = score_judged_pool(
        key_path=key_path,
        judgment_paths=[j_a, j_b],
        primary_judge="revisor",
        n_bootstrap_resamples=100,
        n_permutation_resamples=100,
        seed=42,
    )
    res_ba = score_judged_pool(
        key_path=key_path,
        judgment_paths=[j_b, j_a],
        primary_judge="revisor",
        n_bootstrap_resamples=100,
        n_permutation_resamples=100,
        seed=42,
    )
    assert res_ab["primary_judge"] == "revisor"
    assert res_ab["decisive"] == res_ba["decisive"]


def test_score_judged_pool_rejects_unknown_pair_duplicate_judge_and_outside_sample_pair(
    tmp_path: Path,
):
    """M10 (unknown pair ID), M20 (duplicate judge), and M19 (extra pair outside sample)."""
    from evaluation.battery.judgment_score import score_judged_pool

    key_path, _pares, _amostra, meta = _make_synthetic_key_and_pools(tmp_path)

    # M10: unknown pair ID raises ValueError (never KeyError)
    unknown_ans = dict(meta["answers"])
    unknown_ans["P9999"] = {"r": "sim"}
    j_unknown = _write_judgment_file(
        tmp_path / "j_unknown.json",
        judge="autor",
        rehearsal=False,
        answers=unknown_ans,
        pool_sha256=meta["pares_sha256"],
    )
    with pytest.raises(ValueError, match="unknown"):
        score_judged_pool(key_path=key_path, judgment_paths=[j_unknown])

    # M20: duplicate judge name (even with surrounding whitespace) is refused
    j_a1 = _write_judgment_file(
        tmp_path / "j_a1.json",
        judge="autor",
        rehearsal=False,
        answers=meta["answers"],
        pool_sha256=meta["pares_sha256"],
    )
    j_a2 = _write_judgment_file(
        tmp_path / "j_a2.json",
        judge=" autor ",
        rehearsal=False,
        answers=meta["answers"],
        pool_sha256=meta["pares_sha256"],
    )
    with pytest.raises(ValueError, match="Duplicate"):
        score_judged_pool(key_path=key_path, judgment_paths=[j_a1, j_a2])

    # M19: sample export containing a valid key pair outside sample is refused
    sample_item_ids = set(meta["key_payload"]["sample"]["item_ids"])
    outside_pid = next(
        pid
        for pid, pmeta in meta["key_payload"]["pairs"].items()
        if pmeta["item_id"] not in sample_item_ids
    )
    sample_with_extra = {
        pid: dict(meta["answers"][pid])
        for pid, pmeta in meta["key_payload"]["pairs"].items()
        if pmeta["item_id"] in sample_item_ids
    }
    sample_with_extra[outside_pid] = dict(meta["answers"][outside_pid])
    j_extra_sample = _write_judgment_file(
        tmp_path / "j_extra_sample.json",
        judge="servidora",
        rehearsal=False,
        answers=sample_with_extra,
        pool_sha256=meta["pares_amostra_sha256"],
    )
    with pytest.raises(ValueError, match="outside key sample"):
        score_judged_pool(key_path=key_path, judgment_paths=[j_a1, j_extra_sample])


def test_score_judged_pool_bootstrap_kappa_resamples_m_items_and_ci90_alpha_10(tmp_path: Path):
    """M13 (cluster bootstrap draws m items) and M14 (CI90 uses alpha=0.10 to drive tie)."""
    from evaluation.battery.judgment_score import _bootstrap_kappa_over_items, score_judged_pool

    # M13: m = 8 items (4 all-agree 2-pair items, 4 all-disagree 2-pair items).
    # Only draw_size == m produces exact Binomial(8, 0.5)/8 bounds [1/8, 7/8] & kappa [-0.75, 0.75].
    agree_mat = [[1, 0, 0], [0, 1, 0], [0, 0, 0]]
    disagree_mat = [[0, 1, 0], [1, 0, 0], [0, 0, 0]]
    raw_ci, kap_ci = _bootstrap_kappa_over_items(
        [agree_mat] * 4 + [disagree_mat] * 4,
        alpha=0.05,
        n_resamples=2000,
        seed=42,
    )
    assert list(raw_ci) == [pytest.approx(0.125, abs=1e-12), pytest.approx(0.875, abs=1e-12)]
    assert list(kap_ci) == [pytest.approx(-0.75, abs=1e-12), pytest.approx(0.75, abs=1e-12)]

    # End-to-end M13 + M14:
    # Build m=16 items: 8 diff=+0.2, 8 diff=-0.2 -> ci_95=[-0.1, 0.1], ci_90=[-0.075, 0.075].
    # Because ci_95 exceeds +-0.08 while ci_90 fits inside +-0.08, outcome MUST be tie (alpha=0.10).
    # First 8 items form the agreement subset (4 agree, 4 disagree).
    m14_spec = [(f"m_{i}", 7, 3, 5, 5) for i in range(8)] + [
        (f"m_{i}", 5, 5, 7, 3) for i in range(8, 16)
    ]
    k_dir = tmp_path / "m13_m14"
    k_dir.mkdir()
    key_path, full_sha, _, full_ans = _build_multi_item_flat_key_and_pools(
        k_dir, items_spec=m14_spec
    )
    key_data = json.loads(key_path.read_text(encoding="utf-8"))

    # Expand sample in key to first 8 items (each item has 4 pairs: 2 e5 + 2 bm25).
    # M13 end-to-end kappa with 8 items: 4 items agree on all pairs, 4 disagree on all pairs.
    first8_ids = [f"m_{i}" for i in range(8)]
    first8_codes = [key_data["items"][iid]["item_code"] for iid in first8_ids]
    pares_sample_rows = [
        {
            "par": pid,
            "item": pmeta["item_code"],
            "consulta": f"QUERY_{pmeta['item_id']}",
            "candidato": f"CAND_{pmeta['item_id']}_{pmeta['desc_index']}",
        }
        for pid, pmeta in key_data["pairs"].items()
        if pmeta["item_id"] in set(first8_ids)
    ]
    sample_sha = compute_pairs_sha256(pares_sample_rows)
    key_data["provenance"]["pares_amostra_sha256"] = sample_sha
    key_data["sample"] = {
        "min_pairs": len(pares_sample_rows),
        "seed": 42,
        "item_ids": first8_ids,
        "item_codes": first8_codes,
        "pairs_count": len(pares_sample_rows),
    }
    key_path.write_text(json.dumps(key_data), encoding="utf-8")

    j_full = _write_judgment_file(
        k_dir / "full.json",
        judge="autor",
        rehearsal=False,
        answers=full_ans,
        pool_sha256=full_sha,
    )
    sample_ans: dict[str, dict[str, str]] = {}
    disagree_set = {f"m_{i}" for i in range(4, 8)}
    for pid, pmeta in key_data["pairs"].items():
        if pmeta["item_id"] not in set(first8_ids):
            continue
        r = full_ans[pid]["r"]
        if pmeta["item_id"] in disagree_set:
            r = "nao" if r == "sim" else "sim"
        sample_ans[pid] = {"r": r}
    j_sample = _write_judgment_file(
        k_dir / "sample.json",
        judge="servidora",
        rehearsal=False,
        answers=sample_ans,
        pool_sha256=sample_sha,
    )

    res = score_judged_pool(
        key_path=key_path,
        judgment_paths=[j_full, j_sample],
        n_bootstrap_resamples=2000,
        n_permutation_resamples=500,
        seed=42,
    )
    # M14: ci_95 straddles outside +-0.08, ci_90 inside +-0.08 -> acceptance == tie
    assert res["decisive"]["ci_95"] == [
        pytest.approx(-0.1, abs=1e-12),
        pytest.approx(0.1, abs=1e-12),
    ]
    assert res["decisive"]["ci_90"] == [
        pytest.approx(-0.075, abs=1e-12),
        pytest.approx(0.075, abs=1e-12),
    ]
    assert res["decisive"]["acceptance"]["ci_90"] == res["decisive"]["ci_90"]
    assert res["decisive"]["acceptance"]["outcome"] == "tie"

    # M13 end-to-end: 8 shared items -> raw CI [0.125, 0.875] (vs 1/7 or 1/9 if m+-1)
    agr = res["agreement"][0]
    assert agr["shared_items_count"] == 8
    assert agr["three_category"]["raw_agreement_ci_95"] == [
        pytest.approx(0.125, abs=1e-12),
        pytest.approx(0.875, abs=1e-12),
    ]


def _make_agreement_synthetic_key(tmp_path: Path) -> dict[str, Any]:
    """Build a small 3-item key (s1=6 pairs, s2=7 pairs in sample; ns1=2 pairs outside).

    Pair answers for autor (full) vs servidora (sample):
    - P0001..P0004 (s1): (sim, sim)      [4]
    - P0005..P0006 (s1): (nao, nao)      [2]
    - P0007        (s2): (nao, nao)      [1]
    - P0008        (s2): (nao_sei, nao_sei) [1]
    - P0009        (s2): (sim, nao)      [1]
    - P0010        (s2): (nao, nao_sei)  [1]
    - P0011        (s2): (sim, nao)      [excluded #1]
    - P0012        (s2): (nao, BLANK)    [left blank by servidora]
    - P0013        (s2): (nao_sei, sim)  [excluded #2]
    - P0014..P0015 (ns1): (sim, -), (nao, -) [outside sample]
    """
    pairs_public: list[dict[str, str]] = []
    pairs_key: dict[str, dict[str, Any]] = {}
    autor_answers: dict[str, dict[str, str]] = {}
    serv_complete_answers: dict[str, dict[str, str]] = {}

    def _add(
        num: int,
        iid: str,
        icode: str,
        d_idx: int,
        method: str,
        cnt: int,
        autor_r: str,
        serv_r: str | None,
    ) -> str:
        pid = f"P{num:04d}"
        pairs_public.append(
            {
                "par": pid,
                "item": icode,
                "consulta": f"QUERY_{iid}",
                "candidato": f"CAND_{iid}_{d_idx}",
            }
        )
        pairs_key[pid] = {
            "item_id": iid,
            "item_code": icode,
            "desc_index": d_idx,
            "labelled": False,
            "methods": {method: {"positions": [1, 10], "in_boundary": False, "record_count": cnt}},
        }
        autor_answers[pid] = {"r": autor_r}
        if serv_r is not None:
            serv_complete_answers[pid] = {"r": serv_r}
        return pid

    # s1 (I001): e5 = 4 descs (cnt 4,3,2,1), bm25 = 2 descs (cnt 5,5)
    _add(1, "s1", "I001", 0, "e5", 4, "sim", "sim")
    _add(2, "s1", "I001", 1, "e5", 3, "sim", "sim")
    _add(3, "s1", "I001", 2, "e5", 2, "sim", "sim")
    _add(4, "s1", "I001", 3, "e5", 1, "sim", "sim")
    _add(5, "s1", "I001", 10, "bm25", 5, "nao", "nao")
    _add(6, "s1", "I001", 11, "bm25", 5, "nao", "nao")

    # s2 (I002): e5 = 4 descs (cnt 4,3,2,1), bm25 = 3 descs (cnt 4,3,3)
    _add(7, "s2", "I002", 20, "e5", 4, "nao", "nao")
    _add(8, "s2", "I002", 21, "e5", 3, "nao_sei", "nao_sei")
    _add(9, "s2", "I002", 22, "e5", 2, "sim", "nao")
    _add(10, "s2", "I002", 23, "e5", 1, "nao", "nao_sei")
    _add(11, "s2", "I002", 30, "bm25", 4, "sim", "nao")
    _add(12, "s2", "I002", 31, "bm25", 3, "nao", "nao")
    _add(13, "s2", "I002", 32, "bm25", 3, "nao_sei", "sim")

    # ns1 (I003): e5 = 1 desc (cnt 10), bm25 = 1 desc (cnt 10)
    _add(14, "ns1", "I003", 40, "e5", 10, "sim", None)
    _add(15, "ns1", "I003", 41, "bm25", 10, "nao", None)

    items_key = {
        "s1": {
            "survey_date": "2026-06-01",
            "corpus_size": 10,
            "item_code": "I001",
            "methods": {
                "e5": {
                    "full_groups": [
                        {
                            "start_pos": 1,
                            "end_pos": 10,
                            "size": 10,
                            "descriptions": [
                                {"desc_index": 0, "count": 4},
                                {"desc_index": 1, "count": 3},
                                {"desc_index": 2, "count": 2},
                                {"desc_index": 3, "count": 1},
                            ],
                        }
                    ],
                    "boundary_group": None,
                },
                "bm25": {
                    "full_groups": [
                        {
                            "start_pos": 1,
                            "end_pos": 10,
                            "size": 10,
                            "descriptions": [
                                {"desc_index": 10, "count": 5},
                                {"desc_index": 11, "count": 5},
                            ],
                        }
                    ],
                    "boundary_group": None,
                },
            },
        },
        "s2": {
            "survey_date": "2026-06-01",
            "corpus_size": 10,
            "item_code": "I002",
            "methods": {
                "e5": {
                    "full_groups": [
                        {
                            "start_pos": 1,
                            "end_pos": 10,
                            "size": 10,
                            "descriptions": [
                                {"desc_index": 20, "count": 4},
                                {"desc_index": 21, "count": 3},
                                {"desc_index": 22, "count": 2},
                                {"desc_index": 23, "count": 1},
                            ],
                        }
                    ],
                    "boundary_group": None,
                },
                "bm25": {
                    "full_groups": [
                        {
                            "start_pos": 1,
                            "end_pos": 10,
                            "size": 10,
                            "descriptions": [
                                {"desc_index": 30, "count": 4},
                                {"desc_index": 31, "count": 3},
                                {"desc_index": 32, "count": 3},
                            ],
                        }
                    ],
                    "boundary_group": None,
                },
            },
        },
        "ns1": {
            "survey_date": "2026-06-01",
            "corpus_size": 10,
            "item_code": "I003",
            "methods": {
                "e5": {
                    "full_groups": [
                        {
                            "start_pos": 1,
                            "end_pos": 10,
                            "size": 10,
                            "descriptions": [{"desc_index": 40, "count": 10}],
                        }
                    ],
                    "boundary_group": None,
                },
                "bm25": {
                    "full_groups": [
                        {
                            "start_pos": 1,
                            "end_pos": 10,
                            "size": 10,
                            "descriptions": [{"desc_index": 41, "count": 10}],
                        }
                    ],
                    "boundary_group": None,
                },
            },
        },
    }

    pares_sha = compute_pairs_sha256(pairs_public)
    sample_rows = [p for p in pairs_public if p["item"] in {"I001", "I002"}]
    sample_sha = compute_pairs_sha256(sample_rows)

    key_payload = {
        "rehearsal": False,
        "split": "measurement",
        "split_hash": "hash-agr",
        "finalist": "e5",
        "methods": ["e5", "bm25"],
        "provenance": {
            "run_output_sha256": "a" * 64,
            "pares_sha256": pares_sha,
            "pares_amostra_sha256": sample_sha,
        },
        "empty_descriptions": {"total_excluded_records": 0, "by_item": {}},
        "items": items_key,
        "pairs": pairs_key,
        "sample": {
            "min_pairs": len(sample_rows),
            "seed": 42,
            "item_ids": ["s1", "s2"],
            "item_codes": ["I001", "I002"],
            "pairs_count": len(sample_rows),
        },
    }
    key_path = tmp_path / "chave-nao-abrir.json"
    key_path.write_text(json.dumps(key_payload), encoding="utf-8")

    serv_incomplete_answers = {k: dict(v) for k, v in serv_complete_answers.items() if k != "P0012"}
    return {
        "key_path": key_path,
        "pares_sha256": pares_sha,
        "pares_amostra_sha256": sample_sha,
        "autor_answers": autor_answers,
        "serv_complete_answers": serv_complete_answers,
        "serv_incomplete_answers": serv_incomplete_answers,
    }


def test_score_judged_pool_incomplete_sample_and_excluded_pairs_hand_computed(tmp_path: Path):
    """Agreement uses intersection minus exclusions and preserves decisive."""
    from evaluation.battery.judgment_score import score_judged_pool

    fx = _make_agreement_synthetic_key(tmp_path)
    j_autor = _write_judgment_file(
        tmp_path / "autor.json",
        judge="autor",
        rehearsal=False,
        answers=fx["autor_answers"],
        pool_sha256=fx["pares_sha256"],
    )
    j_serv_full = _write_judgment_file(
        tmp_path / "serv_complete.json",
        judge="servidora",
        rehearsal=False,
        answers=fx["serv_complete_answers"],
        pool_sha256=fx["pares_amostra_sha256"],
    )
    j_serv_inc = _write_judgment_file(
        tmp_path / "serv_incomplete.json",
        judge="servidora",
        rehearsal=False,
        answers=fx["serv_incomplete_answers"],
        pool_sha256=fx["pares_amostra_sha256"],
    )

    # Default (flags off): incomplete sample still refuses with the exact missing-pair error
    with pytest.raises(ValueError, match="missing 1 pair"):
        score_judged_pool(key_path=fx["key_path"], judgment_paths=[j_autor, j_serv_inc])

    # Baseline with complete sample and no exclusions
    res_base = score_judged_pool(
        key_path=fx["key_path"],
        judgment_paths=[j_autor, j_serv_full],
        n_bootstrap_resamples=400,
        n_permutation_resamples=200,
        seed=42,
    )
    assert res_base["constants"]["allow_incomplete_sample"] is False
    assert res_base["constants"]["exclude_agreement_pairs"] == []
    assert res_base["agreement"][0]["excluded_pairs"] == []
    assert res_base["agreement"][0]["missing_sample_pairs"] == {"servidora": []}

    # 1. Incomplete sample (P0012 blank) + 2 excluded pairs (P0011, P0013) -> 10 shared pairs
    res_inc = score_judged_pool(
        key_path=fx["key_path"],
        judgment_paths=[j_autor, j_serv_inc],
        allow_incomplete_sample=True,
        exclude_agreement_pairs=["P0013", "P0011"],
        n_bootstrap_resamples=400,
        n_permutation_resamples=200,
        seed=42,
    )
    assert res_inc["constants"]["allow_incomplete_sample"] is True
    assert res_inc["constants"]["exclude_agreement_pairs"] == ["P0011", "P0013"]

    # Decisive block is byte-identical with and without exclusions / incomplete sample
    assert json.dumps(res_base["decisive"], sort_keys=True).encode("utf-8") == json.dumps(
        res_inc["decisive"], sort_keys=True
    ).encode("utf-8")

    agr = res_inc["agreement"][0]
    assert agr["shared_pairs_count"] == 10
    assert agr["shared_items_count"] == 2
    assert agr["excluded_pairs"] == ["P0011", "P0013"]
    assert agr["missing_sample_pairs"] == {"servidora": ["P0012"]}

    # Hand-computed 3-category on P0001..P0010:
    # [[4, 1, 0], [0, 3, 1], [0, 0, 1]], p_o=0.8, p_e=0.38, kappa=21/31
    t3 = agr["three_category"]
    assert t3["confusion_matrix"] == [[4, 1, 0], [0, 3, 1], [0, 0, 1]]
    assert t3["raw_agreement"] == pytest.approx(0.8, abs=1e-12)
    assert t3["cohens_kappa"] == pytest.approx(21.0 / 31.0, abs=1e-12)
    # s1 agrees 6/6=1.0, s2 agrees 2/4=0.5 -> item-bootstrap raw CI must be [0.5, 1.0]
    # (without excluding P0011 & P0013, {s2, s2} would yield 2/6=1/3).
    assert t3["raw_agreement_ci_95"] == [
        pytest.approx(0.5, abs=1e-12),
        pytest.approx(1.0, abs=1e-12),
    ]
    # {s2, s2} 3-cat matrix [[0,2,0],[0,2,2],[0,0,2]]: p_o=0.5, p_e=3/8 -> kappa=0.2;
    # {s1, s1} 3-cat matrix [[8,0,0],[0,4,0],[0,0,0]]: p_o=1.0, p_e=5/9 -> kappa=1.0.
    assert t3["cohens_kappa_ci_95"] == [
        pytest.approx(0.2, abs=1e-12),
        pytest.approx(1.0, abs=1e-12),
    ]

    # Hand-computed binary sim vs rest on P0001..P0010:
    # [[4, 1], [0, 5]], p_o=0.9, p_e=0.5, kappa=0.8
    b2 = agr["binary_sim_vs_rest"]
    assert b2["confusion_matrix"] == [[4, 1], [0, 5]]
    assert b2["raw_agreement"] == pytest.approx(0.9, abs=1e-12)
    assert b2["cohens_kappa"] == pytest.approx(0.8, abs=1e-12)
    # s1 6/6 = 1.0; s2 binary over P0007..P0010 = 3/4 = 0.75 -> raw CI [0.75, 1.0].
    assert b2["raw_agreement_ci_95"] == [
        pytest.approx(0.75, abs=1e-12),
        pytest.approx(1.0, abs=1e-12),
    ]
    # {s2, s2} binary [[0,2],[0,6]]: p_o=0.75, p_e=(2*0+6*8)/64=0.75 (1-p_e=0.25) -> kappa=0.0;
    # {s1, s1} binary matrix [[8,0],[0,4]]: p_o=1.0, p_e=5/9 -> kappa=1.0.
    assert b2["cohens_kappa_ci_95"] == [
        pytest.approx(0.0, abs=1e-12),
        pytest.approx(1.0, abs=1e-12),
    ]

    # sample_by_judge does not crash on incomplete item s2 (scores complete sample item s1 only)
    assert res_inc["sample_by_judge"]["judges"]["autor"]["items_count"] == 2
    assert res_inc["sample_by_judge"]["judges"]["autor"]["omitted_items_count"] == 0
    assert res_inc["sample_by_judge"]["judges"]["servidora"]["items_count"] == 1
    assert res_inc["sample_by_judge"]["judges"]["servidora"]["omitted_items_count"] == 1

    # 2. Excluded pair that servidora left blank (P0012) + P0011 -> no double counting!
    # Intersection has 12 pairs; excluding {P0011, P0012} drops only P0011 -> 11.
    res_overlap = score_judged_pool(
        key_path=fx["key_path"],
        judgment_paths=[j_autor, j_serv_inc],
        allow_incomplete_sample=True,
        exclude_agreement_pairs=["P0012", "P0011"],
        n_bootstrap_resamples=400,
        n_permutation_resamples=200,
        seed=42,
    )
    agr_ov = res_overlap["agreement"][0]
    assert agr_ov["shared_pairs_count"] == 11
    assert agr_ov["excluded_pairs"] == ["P0011", "P0012"]
    assert agr_ov["missing_sample_pairs"] == {"servidora": ["P0012"]}
    # Adds P0013=(nao_sei, sim):
    # 3x3: [[4,1,0],[0,3,1],[1,0,1]], p_o=8/11, row=[5,4,2], col=[5,4,2], p_e=45/121, kappa=43/76
    assert agr_ov["three_category"]["confusion_matrix"] == [[4, 1, 0], [0, 3, 1], [1, 0, 1]]
    assert agr_ov["three_category"]["raw_agreement"] == pytest.approx(8.0 / 11.0, abs=1e-12)
    assert agr_ov["three_category"]["cohens_kappa"] == pytest.approx(43.0 / 76.0, abs=1e-12)
    # {s2, s2} 3-cat over 5 pairs (P0007..P0010, P0013): p_o=2/5, p_e=9/25 -> kappa=1/16=0.0625
    assert agr_ov["three_category"]["cohens_kappa_ci_95"] == [
        pytest.approx(0.0625, abs=1e-12),
        pytest.approx(1.0, abs=1e-12),
    ]
    # 2x2: [[4,1],[1,5]], p_o=9/11, p_e=61/121, kappa=38/60=19/30
    assert agr_ov["binary_sim_vs_rest"]["confusion_matrix"] == [[4, 1], [1, 5]]
    assert agr_ov["binary_sim_vs_rest"]["raw_agreement"] == pytest.approx(9.0 / 11.0, abs=1e-12)
    assert agr_ov["binary_sim_vs_rest"]["cohens_kappa"] == pytest.approx(19.0 / 30.0, abs=1e-12)
    # {s2, s2} binary over 5 pairs: [[0,1],[1,3]]x2 -> p_o=0.6, p_e=0.68 -> kappa=-0.25
    assert agr_ov["binary_sim_vs_rest"]["raw_agreement_ci_95"] == [
        pytest.approx(0.6, abs=1e-12),
        pytest.approx(1.0, abs=1e-12),
    ]
    assert agr_ov["binary_sim_vs_rest"]["cohens_kappa_ci_95"] == [
        pytest.approx(-0.25, abs=1e-12),
        pytest.approx(1.0, abs=1e-12),
    ]

    # 3. CLI end-to-end with --allow-incomplete-sample and --exclude-agreement-pairs
    cli_base_out = tmp_path / "cli_base.json"
    cli_inc_out = tmp_path / "cli_inc.json"
    call_command(
        "score_judged_pool",
        "--key",
        str(fx["key_path"]),
        "--judgments",
        str(j_autor),
        str(j_serv_full),
        "--output",
        str(cli_base_out),
        "--bootstrap-resamples",
        "400",
        "--permutation-resamples",
        "200",
        "--seed",
        "42",
    )
    call_command(
        "score_judged_pool",
        "--key",
        str(fx["key_path"]),
        "--judgments",
        str(j_autor),
        str(j_serv_inc),
        "--output",
        str(cli_inc_out),
        "--allow-incomplete-sample",
        "--exclude-agreement-pairs",
        "P0013",
        "P0011",
        "--bootstrap-resamples",
        "400",
        "--permutation-resamples",
        "200",
        "--seed",
        "42",
    )
    cli_base = json.loads(cli_base_out.read_text(encoding="utf-8"))
    cli_inc = json.loads(cli_inc_out.read_text(encoding="utf-8"))
    assert json.dumps(cli_base["decisive"], sort_keys=True).encode("utf-8") == json.dumps(
        cli_inc["decisive"], sort_keys=True
    ).encode("utf-8")
    assert cli_inc["constants"]["allow_incomplete_sample"] is True
    assert cli_inc["constants"]["exclude_agreement_pairs"] == ["P0011", "P0013"]
    assert cli_inc["agreement"][0]["shared_pairs_count"] == 10
    assert cli_inc["agreement"][0]["excluded_pairs"] == ["P0011", "P0013"]
    assert cli_inc["agreement"][0]["missing_sample_pairs"] == {"servidora": ["P0012"]}


def test_score_judged_pool_incomplete_sample_and_excluded_pairs_validation_errors(tmp_path: Path):
    """Error on unknown excluded ID, zero-pair sample, outside-sample answer, or incomplete full."""
    from evaluation.battery.judgment_score import score_judged_pool

    fx = _make_agreement_synthetic_key(tmp_path)
    j_autor = _write_judgment_file(
        tmp_path / "autor.json",
        judge="autor",
        rehearsal=False,
        answers=fx["autor_answers"],
        pool_sha256=fx["pares_sha256"],
    )
    j_serv_inc = _write_judgment_file(
        tmp_path / "serv_inc.json",
        judge="servidora",
        rehearsal=False,
        answers=fx["serv_incomplete_answers"],
        pool_sha256=fx["pares_amostra_sha256"],
    )

    # 1. Excluded pair ID not in key -> error (Python API & CLI)
    with pytest.raises(ValueError, match="P9999"):
        score_judged_pool(
            key_path=fx["key_path"],
            judgment_paths=[j_autor, j_serv_inc],
            allow_incomplete_sample=True,
            exclude_agreement_pairs=["P9999"],
        )
    with pytest.raises(CommandError, match="P9999"):
        call_command(
            "score_judged_pool",
            "--key",
            str(fx["key_path"]),
            "--judgments",
            str(j_autor),
            str(j_serv_inc),
            "--allow-incomplete-sample",
            "--exclude-agreement-pairs",
            "P9999",
        )

    # 2. Sample judge answered zero pairs -> still errors even with --allow-incomplete-sample
    j_serv_empty = _write_judgment_file(
        tmp_path / "serv_empty.json",
        judge="servidora",
        rehearsal=False,
        answers={},
        pool_sha256=fx["pares_amostra_sha256"],
    )
    with pytest.raises(ValueError, match="zero"):
        score_judged_pool(
            key_path=fx["key_path"],
            judgment_paths=[j_autor, j_serv_empty],
            allow_incomplete_sample=True,
        )
    with pytest.raises(CommandError, match="zero"):
        call_command(
            "score_judged_pool",
            "--key",
            str(fx["key_path"]),
            "--judgments",
            str(j_autor),
            str(j_serv_empty),
            "--allow-incomplete-sample",
        )

    # 3. Sample judge with an answer outside the sample -> still errors when incomplete allowed
    outside_ans = dict(fx["serv_incomplete_answers"])
    outside_ans["P0014"] = {"r": "sim"}
    j_serv_outside = _write_judgment_file(
        tmp_path / "serv_outside.json",
        judge="servidora",
        rehearsal=False,
        answers=outside_ans,
        pool_sha256=fx["pares_amostra_sha256"],
    )
    with pytest.raises(ValueError, match="outside key sample"):
        score_judged_pool(
            key_path=fx["key_path"],
            judgment_paths=[j_autor, j_serv_outside],
            allow_incomplete_sample=True,
        )

    # 4. Full-pool judge missing a pair -> still errors even with --allow-incomplete-sample
    autor_missing = {k: dict(v) for k, v in fx["autor_answers"].items() if k != "P0015"}
    j_autor_missing = _write_judgment_file(
        tmp_path / "autor_missing.json",
        judge="autor",
        rehearsal=False,
        answers=autor_missing,
        pool_sha256=fx["pares_sha256"],
    )
    with pytest.raises(ValueError, match="Full-pool judgment.*missing"):
        score_judged_pool(
            key_path=fx["key_path"],
            judgment_paths=[j_autor_missing, j_serv_inc],
            allow_incomplete_sample=True,
        )


def test_score_judged_pool_excluding_all_pairs_of_item_preserves_overlap_p_at_10(tmp_path: Path):
    """Excluding every shared pair of an item removes it from kappa only, not overlap P@10."""
    from evaluation.battery.judgment_score import score_judged_pool

    fx = _make_agreement_synthetic_key(tmp_path)
    j_autor = _write_judgment_file(
        tmp_path / "autor.json",
        judge="autor",
        rehearsal=False,
        answers=fx["autor_answers"],
        pool_sha256=fx["pares_sha256"],
    )
    j_serv_full = _write_judgment_file(
        tmp_path / "serv_complete.json",
        judge="servidora",
        rehearsal=False,
        answers=fx["serv_complete_answers"],
        pool_sha256=fx["pares_amostra_sha256"],
    )
    j_serv_inc = _write_judgment_file(
        tmp_path / "serv_incomplete.json",
        judge="servidora",
        rehearsal=False,
        answers=fx["serv_incomplete_answers"],
        pool_sha256=fx["pares_amostra_sha256"],
    )

    res_base = score_judged_pool(
        key_path=fx["key_path"],
        judgment_paths=[j_autor, j_serv_full],
        n_bootstrap_resamples=200,
        n_permutation_resamples=100,
        seed=42,
    )
    assert res_base["agreement"][0]["overlap_p_at_10_by_judge"]["autor"]["items_count"] == 2
    assert res_base["agreement"][0]["overlap_p_at_10_by_judge"]["servidora"]["items_count"] == 2

    # Exclude every pair of s2 (P0007..P0013): agreement drops to s1 only, overlap P@10 stays 2.
    res_excl_s2 = score_judged_pool(
        key_path=fx["key_path"],
        judgment_paths=[j_autor, j_serv_full],
        exclude_agreement_pairs=[f"P{n:04d}" for n in range(7, 14)],
        n_bootstrap_resamples=200,
        n_permutation_resamples=100,
        seed=42,
    )
    agr_excl = res_excl_s2["agreement"][0]
    assert agr_excl["shared_items_count"] == 1
    assert agr_excl["shared_pairs_count"] == 6
    assert agr_excl["overlap_p_at_10_by_judge"]["autor"]["items_count"] == 2
    assert agr_excl["overlap_p_at_10_by_judge"]["servidora"]["items_count"] == 2
    assert (
        agr_excl["overlap_p_at_10_by_judge"]
        == res_base["agreement"][0]["overlap_p_at_10_by_judge"]
    )

    # Incomplete sample where all shared pairs of s2 (P0007..P0011, P0013) are excluded:
    # autor still scores s1 and s2 (items_count == 2); servidora scores s1 (items_count == 1).
    res_inc_base = score_judged_pool(
        key_path=fx["key_path"],
        judgment_paths=[j_autor, j_serv_inc],
        allow_incomplete_sample=True,
        n_bootstrap_resamples=200,
        n_permutation_resamples=100,
        seed=42,
    )
    res_inc_excl = score_judged_pool(
        key_path=fx["key_path"],
        judgment_paths=[j_autor, j_serv_inc],
        allow_incomplete_sample=True,
        exclude_agreement_pairs=["P0007", "P0008", "P0009", "P0010", "P0011", "P0013"],
        n_bootstrap_resamples=200,
        n_permutation_resamples=100,
        seed=42,
    )
    assert res_inc_excl["agreement"][0]["shared_items_count"] == 1
    assert (
        res_inc_excl["agreement"][0]["overlap_p_at_10_by_judge"]
        == res_inc_base["agreement"][0]["overlap_p_at_10_by_judge"]
    )
    assert res_inc_excl["agreement"][0]["overlap_p_at_10_by_judge"]["autor"]["items_count"] == 2
    assert res_inc_excl["agreement"][0]["overlap_p_at_10_by_judge"]["servidora"]["items_count"] == 1


def test_score_judged_pool_deduplicates_repeated_excluded_pairs(tmp_path: Path):
    """Repeated pair IDs in exclude_agreement_pairs are deduplicated cleanly (API and CLI)."""
    from evaluation.battery.judgment_score import score_judged_pool

    fx = _make_agreement_synthetic_key(tmp_path)
    j_autor = _write_judgment_file(
        tmp_path / "autor.json",
        judge="autor",
        rehearsal=False,
        answers=fx["autor_answers"],
        pool_sha256=fx["pares_sha256"],
    )
    j_serv_inc = _write_judgment_file(
        tmp_path / "serv_incomplete.json",
        judge="servidora",
        rehearsal=False,
        answers=fx["serv_incomplete_answers"],
        pool_sha256=fx["pares_amostra_sha256"],
    )

    res_unique = score_judged_pool(
        key_path=fx["key_path"],
        judgment_paths=[j_autor, j_serv_inc],
        allow_incomplete_sample=True,
        exclude_agreement_pairs=["P0013", "P0011"],
        n_bootstrap_resamples=400,
        n_permutation_resamples=200,
        seed=42,
    )
    res_dup = score_judged_pool(
        key_path=fx["key_path"],
        judgment_paths=[j_autor, j_serv_inc],
        allow_incomplete_sample=True,
        exclude_agreement_pairs=["P0013", "P0011", "P0013", "P0011"],
        n_bootstrap_resamples=400,
        n_permutation_resamples=200,
        seed=42,
    )
    assert res_dup["constants"]["exclude_agreement_pairs"] == ["P0011", "P0013"]
    assert res_dup["agreement"][0]["excluded_pairs"] == ["P0011", "P0013"]
    assert res_dup["agreement"][0]["shared_pairs_count"] == 10
    assert res_dup["agreement"][0] == res_unique["agreement"][0]

    cli_out = tmp_path / "cli_dup.json"
    call_command(
        "score_judged_pool",
        "--key",
        str(fx["key_path"]),
        "--judgments",
        str(j_autor),
        str(j_serv_inc),
        "--output",
        str(cli_out),
        "--allow-incomplete-sample",
        "--exclude-agreement-pairs",
        "P0013",
        "P0011",
        "P0013",
        "--bootstrap-resamples",
        "400",
        "--permutation-resamples",
        "200",
        "--seed",
        "42",
    )
    cli_data = json.loads(cli_out.read_text(encoding="utf-8"))
    assert cli_data["constants"]["exclude_agreement_pairs"] == ["P0011", "P0013"]
    assert cli_data["agreement"][0]["excluded_pairs"] == ["P0011", "P0013"]
    assert cli_data["agreement"][0] == res_unique["agreement"][0]
