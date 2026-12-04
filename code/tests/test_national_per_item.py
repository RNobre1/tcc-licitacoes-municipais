"""Tests for per-item expected Recall@10 output in run_national_r1."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from evaluation.battery.national import run_national_r1
from evaluation.benchmark import PublicItemSim
from tests.battery_test_helpers import WhitespaceSpecialTokenizer, build_synthetic_battery


def test_run_national_r1_returns_per_item_expected_recall_at_10(tmp_path: Path):
    """run_national_r1 records expected recall_at_10 per evaluation item and method."""
    survey_day = date(2026, 6, 1)

    # For rep_1_1 ("caderno escolar", gt={1, 2}):
    # - Item 1 hits rank 1 for both BM25 and e5.
    # - Items 2..16 ("material diverso") and item 20 ("caneta esferografica") tie at 0.0 score
    #   for both BM25 and e5 (16 tied items across ranks 2..17, 9 slots left in top-10).
    #   Expected Recall@10 = (1 + 9/16) / 2 = 0.78125.
    # For rep_1_2 ("caneta", gt={20}):
    # - Item 20 hits rank 1 for both BM25 and e5 -> Recall@10 = 1.0.
    corpus = [
        PublicItemSim(
            id=1,
            description="caderno escolar",
            unit="UNIDADE",
            published_on=date(2026, 5, 10),
            modality=6,
            price=Decimal("12.00"),
        ),
        PublicItemSim(
            id=20,
            description="caneta esferografica",
            unit="UNIDADE",
            published_on=date(2026, 5, 11),
            modality=6,
            price=Decimal("2.50"),
        ),
        *[
            PublicItemSim(
                id=idx,
                description="material diverso",
                unit="UNIDADE",
                published_on=date(2026, 5, 12),
                modality=6,
                price=Decimal("5.00"),
            )
            for idx in range(2, 17)
        ],
    ]
    queries = [
        {
            "item_id": "rep_1_1",
            "description": "caderno escolar",
            "survey_date": survey_day,
            "chosen_prices": [Decimal("12.00")],
            "ground_truth": {1, 2},
        },
        {
            "item_id": "rep_1_2",
            "description": "caneta",
            "survey_date": survey_day,
            "chosen_prices": [Decimal("2.50")],
            "ground_truth": {20},
        },
    ]

    paths = build_synthetic_battery(corpus, queries, tmp_path)
    res = run_national_r1(
        eval_items=queries,
        all_query_items=queries,
        descriptions_path=paths["descriptions"],
        items_index_path=paths["items_index"],
        model_dirs={"e5": paths["corpus_vectors"]},
        query_dirs={"e5": paths["query_vectors"]},
        empty_dirs={"e5": paths["empty_vectors"]},
        queries_manifest_path=paths["queries_manifest"],
        split_name="tuning",
        split_hash="h",
        synthetic=True,
        top_n=20,
        n_bootstrap_resamples=50,
        seed=42,
        length_tokenizer=WhitespaceSpecialTokenizer(),
    )

    expected_existing_keys = {
        "split",
        "synthetic",
        "items_count",
        "top_n",
        "n",
        "finalist",
        "split_hash",
        "index_coverage",
        "tie_sensitivity",
        "methods",
        "constants",
        "r1_acceptance",
        "r2_acceptance",
        "r2",
        "ranked_ids_by_method",
        "provenance",
    }
    assert expected_existing_keys.issubset(res.keys())
    assert "r2_status" not in res
    assert res["r2"] is not None

    assert "per_item" in res
    assert list(res["per_item"].keys()) == ["rep_1_1", "rep_1_2"]

    assert set(res["per_item"]["rep_1_1"]["recall_at_10"].keys()) == {"bm25", "e5"}
    assert set(res["per_item"]["rep_1_2"]["recall_at_10"].keys()) == {"bm25", "e5"}

    assert res["per_item"]["rep_1_1"]["recall_at_10"]["bm25"] == pytest.approx(0.78125)
    assert res["per_item"]["rep_1_1"]["recall_at_10"]["e5"] == pytest.approx(0.78125)
    assert res["per_item"]["rep_1_2"]["recall_at_10"]["bm25"] == pytest.approx(1.0)
    assert res["per_item"]["rep_1_2"]["recall_at_10"]["e5"] == pytest.approx(1.0)

    for method in ("bm25", "e5"):
        mean_r10 = (
            sum(res["per_item"][qid]["recall_at_10"][method] for qid in ("rep_1_1", "rep_1_2"))
            / 2.0
        )
        assert mean_r10 == pytest.approx(res["methods"][method]["metrics"]["recall_at_10"])
