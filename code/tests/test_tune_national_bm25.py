"""Tests for tune_national_bm25 command and single-source BM25 grid tuning (Part A2)."""

from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

import pytest
from django.core.management import CommandError, call_command

from evaluation.battery.national import (
    BM25_GRID_B,
    BM25_GRID_EPSILON,
    BM25_GRID_K1,
    _select_bm25_grid_winner,
    run_bm25_grid_tuning,
    run_national_r1,
)
from evaluation.benchmark import PublicItemSim
from tests.battery_test_helpers import WhitespaceSpecialTokenizer, build_synthetic_battery


def _make_grid_fixture(tmp_path: Path):
    survey_day = date(2026, 6, 1)
    corpus = [
        PublicItemSim(
            id=1,
            description="caderno escolar brochura 96 folhas",
            unit="UNIDADE",
            published_on=date(2026, 5, 10),
            modality=6,
            price=Decimal("12.00"),
        ),
        PublicItemSim(
            id=2,
            description="caderno universitario capa dura",
            unit="UNIDADE",
            published_on=date(2026, 5, 10),
            modality=6,
            price=Decimal("18.00"),
        ),
        PublicItemSim(
            id=3,
            description="caneta esferografica azul",
            unit="UNIDADE",
            published_on=date(2026, 5, 11),
            modality=6,
            price=Decimal("2.50"),
        ),
        PublicItemSim(
            id=4,
            description="",
            unit="UNIDADE",
            published_on=date(2026, 5, 11),
            modality=6,
            price=Decimal("1.00"),
        ),
        *[
            PublicItemSim(
                id=idx,
                description="material diverso papelaria",
                unit="UNIDADE",
                published_on=date(2026, 5, 12),
                modality=6,
                price=Decimal("5.00"),
            )
            for idx in range(10, 25)
        ],
    ]
    queries = [
        {
            "item_id": "rep_1_1",
            "description": "caderno escolar brochura",
            "unit": "UNIDADE",
            "survey_date": survey_day,
            "chosen_prices": [Decimal("12.00")],
            "ground_truth": {1},
        },
        {
            "item_id": "rep_1_2",
            "description": "caneta azul",
            "unit": "UNIDADE",
            "survey_date": survey_day,
            "chosen_prices": [Decimal("2.50")],
            "ground_truth": {3},
        },
    ]
    paths = build_synthetic_battery(corpus, queries, tmp_path)
    return queries, paths


def test_tune_national_bm25_refuses_measurement_split(tmp_path: Path):
    with pytest.raises(CommandError, match="measurement"):
        call_command(
            "tune_national_bm25",
            split="measurement",
            eval_dir=str(tmp_path),
            allow_real_data=True,
        )


def test_bm25_grid_equivalence_with_run_national_r1_and_provenance(tmp_path: Path):
    assert BM25_GRID_K1 == (0.9, 1.2, 1.5, 2.0)
    assert BM25_GRID_B == (0.4, 0.75, 0.9)
    assert BM25_GRID_EPSILON == 0.25

    queries, paths = _make_grid_fixture(tmp_path)
    grid_res = run_bm25_grid_tuning(
        eval_items=queries,
        all_query_items=queries,
        descriptions_path=paths["descriptions"],
        items_index_path=paths["items_index"],
        queries_manifest_path=paths["queries_manifest"],
        queries_path=paths["queries"],
        split_hash="split-hash-abc",
        synthetic=True,
        top_n=20,
        seed=42,
    )

    assert grid_res["split"] == "tuning"
    assert grid_res["grid"] == {
        "k1": list(BM25_GRID_K1),
        "b": list(BM25_GRID_B),
        "epsilon": BM25_GRID_EPSILON,
    }
    assert len(grid_res["combinations"]) == 12

    combo_by_key = {(c["k1"], c["b"]): c for c in grid_res["combinations"]}
    for check_k1, check_b in ((1.2, 0.4), (1.5, 0.75)):
        r1_res = run_national_r1(
            eval_items=queries,
            all_query_items=queries,
            descriptions_path=paths["descriptions"],
            items_index_path=paths["items_index"],
            model_dirs={"e5": paths["corpus_vectors"]},
            query_dirs={"e5": paths["query_vectors"]},
            empty_dirs={"e5": paths["empty_vectors"]},
            queries_manifest_path=paths["queries_manifest"],
            queries_path=paths["queries"],
            split_name="tuning",
            split_hash="split-hash-abc",
            synthetic=True,
            top_n=20,
            bm25_k1=check_k1,
            bm25_b=check_b,
            bm25_epsilon=BM25_GRID_EPSILON,
            seed=42,
            length_tokenizer=WhitespaceSpecialTokenizer(),
            skip_r2=True,
        )
        bm25_block = r1_res["methods"]["bm25"]
        combo = combo_by_key[(check_k1, check_b)]
        for metric_name, val in bm25_block["metrics"].items():
            assert combo["metrics"][metric_name] == val
        assert combo["tie_sensitivity"] == bm25_block["tie_sensitivity"]

    prov = grid_res["provenance"]
    assert prov["split_hash"] == "split-hash-abc"
    assert prov["descriptions_manifest_sha256"]
    assert prov["items_manifest_sha256"]
    assert prov["queries_manifest_sha256"]
    assert prov["epsilon"] == BM25_GRID_EPSILON
    assert prov["seed"] == 42
    assert prov["timing"]["total_elapsed_seconds"] >= 0.0
    assert grid_res["selected"]["rule"]


def test_bm25_grid_selection_and_tie_breaks():
    def _combo(k1: float, b: float, r10: float, mrr: float) -> dict:
        return {
            "k1": k1,
            "b": b,
            "metrics": {
                "recall_at_1": 0.0,
                "recall_at_5": 0.0,
                "recall_at_10": r10,
                "recall_at_20": r10,
                "mrr_at_20": mrr,
                "success_at_10": r10,
            },
            "tie_sensitivity": {"recall_at_10": 0.0, "mrr_at_20": 0.0, "r2_pool": 0.0},
        }

    # 1. Strict highest Recall@10 wins even if another has higher MRR@20
    winner, rule = _select_bm25_grid_winner(
        [
            _combo(1.5, 0.75, r10=0.40, mrr=0.90),
            _combo(2.0, 0.9, r10=0.50, mrr=0.30),
        ]
    )
    assert (winner["k1"], winner["b"]) == (2.0, 0.9)
    assert "recall" in rule

    # 2. Tied Recall@10 broken by higher MRR@20
    winner, rule = _select_bm25_grid_winner(
        [
            _combo(1.5, 0.75, r10=0.50, mrr=0.40),
            _combo(0.9, 0.4, r10=0.50, mrr=0.60),
        ]
    )
    assert (winner["k1"], winner["b"]) == (0.9, 0.4)
    assert "mrr" in rule

    # 3. Tied Recall@10 and MRR@20 broken by smaller |k1 - 1.5|
    winner, rule = _select_bm25_grid_winner(
        [
            _combo(0.9, 0.75, r10=0.50, mrr=0.60),
            _combo(1.2, 0.4, r10=0.50, mrr=0.60),
            _combo(2.0, 0.75, r10=0.50, mrr=0.60),
        ]
    )
    assert (winner["k1"], winner["b"]) == (1.2, 0.4)
    assert "k1" in rule

    # 4. Tied Recall@10, MRR@20, and |k1 - 1.5| broken by smaller |b - 0.75|
    winner, rule = _select_bm25_grid_winner(
        [
            _combo(1.5, 0.4, r10=0.50, mrr=0.60),
            _combo(1.5, 0.9, r10=0.50, mrr=0.60),
        ]
    )
    assert (winner["k1"], winner["b"]) == (1.5, 0.9)
    assert "b" in rule


def test_tune_national_bm25_command_writes_output(tmp_path: Path):
    queries, paths = _make_grid_fixture(tmp_path / "battery")
    out_file = tmp_path / "out" / "national_bm25_tuning_results.json"
    dataset_stub = type(
        "Dataset",
        (),
        {
            "benchmark_items": queries,
            "all_query_items": queries,
            "split_hash": "hash-tune-cmd",
            "finalist": None,
        },
    )()

    with (
        patch(
            "evaluation.management.commands.tune_national_bm25.load_real_benchmark_items",
            autospec=True,
            return_value=dataset_stub,
        ),
        patch(
            "evaluation.management.commands.tune_national_bm25.write_queries_jsonl_gz",
            autospec=True,
            return_value={
                "rows": len(queries),
                "file_sha256": json.loads(paths["queries_manifest"].read_text(encoding="utf-8"))[
                    "file_sha256"
                ],
                "empty_passage_path": paths["queries"].parent / "empty_passage.jsonl.gz",
            },
        ),
    ):
        call_command(
            "tune_national_bm25",
            eval_dir=str(tmp_path),
            descriptions=str(paths["descriptions"]),
            items_index=str(paths["items_index"]),
            queries_output=str(paths["queries"]),
            output=str(out_file),
            allow_real_data=True,
        )

    payload = json.loads(out_file.read_text(encoding="utf-8"))
    assert payload["split"] == "tuning"
    assert len(payload["combinations"]) == 12
    assert payload["selected"]["k1"] in BM25_GRID_K1
    assert payload["selected"]["b"] in BM25_GRID_B
