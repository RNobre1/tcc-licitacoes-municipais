"""Tests for run_national_benchmark --skip-r2 (Part A1)."""

from __future__ import annotations

import hashlib
import json
from datetime import date
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

import pytest
from django.core.management import call_command

import evaluation.battery.national as nat_mod
from evaluation.battery.national import run_national_r1
from evaluation.benchmark import PublicItemSim
from tests.battery_test_helpers import WhitespaceSpecialTokenizer, build_synthetic_battery


def _make_fixture(tmp_path: Path):
    survey_day = date(2026, 6, 1)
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
            id=2,
            description="caneta esferografica azul",
            unit="UNIDADE",
            published_on=date(2026, 5, 11),
            modality=6,
            price=Decimal("2.50"),
        ),
        PublicItemSim(
            id=3,
            description="",
            unit="UNIDADE",
            published_on=date(2026, 5, 12),
            modality=6,
            price=Decimal("3.00"),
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
            for idx in range(10, 22)
        ],
    ]
    queries = [
        {
            "item_id": "rep_1_1",
            "description": "caderno escolar",
            "unit": "UNIDADE",
            "survey_date": survey_day,
            "chosen_prices": [Decimal("12.00")],
            "ground_truth": {1},
        },
        {
            "item_id": "rep_1_2",
            "description": "caneta",
            "unit": "UNIDADE",
            "survey_date": survey_day,
            "chosen_prices": [Decimal("2.50")],
            "ground_truth": {2},
        },
    ]
    paths = build_synthetic_battery(corpus, queries, tmp_path)
    return queries, paths


def test_skip_r2_keeps_all_r1_keys_byte_identical_and_omits_r2(tmp_path: Path):
    queries, paths = _make_fixture(tmp_path)
    common_kwargs = {
        "eval_items": queries,
        "all_query_items": queries,
        "descriptions_path": paths["descriptions"],
        "items_index_path": paths["items_index"],
        "model_dirs": {"e5": paths["corpus_vectors"]},
        "query_dirs": {"e5": paths["query_vectors"]},
        "empty_dirs": {"e5": paths["empty_vectors"]},
        "queries_manifest_path": paths["queries_manifest"],
        "queries_path": paths["queries"],
        "split_name": "tuning",
        "split_hash": "hash-tuning-1",
        "synthetic": True,
        "top_n": 20,
        "n_noise_draws": 15,
        "n_bootstrap_resamples": 40,
        "seed": 42,
        "length_tokenizer": WhitespaceSpecialTokenizer(),
    }

    full_res = run_national_r1(**common_kwargs)
    skip_res = run_national_r1(**common_kwargs, skip_r2=True)

    assert skip_res["r2"] == {"skipped": True}
    assert skip_res["r2_acceptance"] is None

    r1_keys_full = {k: v for k, v in full_res.items() if k not in {"r2", "r2_acceptance"}}
    r1_keys_skip = {k: v for k, v in skip_res.items() if k not in {"r2", "r2_acceptance"}}
    assert set(r1_keys_full.keys()) == set(r1_keys_skip.keys())
    for key in r1_keys_full:
        assert json.dumps(r1_keys_skip[key], sort_keys=True) == json.dumps(
            r1_keys_full[key], sort_keys=True
        ), f"Mismatch on R1 key {key!r}"


def test_skip_r2_does_not_call_r2_or_price_only_and_keeps_chosen_price_check(
    monkeypatch, tmp_path: Path
):
    queries, paths = _make_fixture(tmp_path)

    monkeypatch.setattr(
        nat_mod,
        "evaluate_item_r2",
        lambda *a, **kw: pytest.fail("evaluate_item_r2 must not be called when skip_r2=True"),
    )
    monkeypatch.setattr(
        nat_mod,
        "summarize_r2_results",
        lambda *a, **kw: pytest.fail("summarize_r2_results must not be called when skip_r2=True"),
    )
    monkeypatch.setattr(
        nat_mod.DatePriceIndex,
        "from_prices",
        staticmethod(
            lambda *a, **kw: pytest.fail("DatePriceIndex must not be built when skip_r2=True")
        ),
    )

    res = run_national_r1(
        eval_items=queries,
        all_query_items=queries,
        descriptions_path=paths["descriptions"],
        items_index_path=paths["items_index"],
        model_dirs={"e5": paths["corpus_vectors"]},
        query_dirs={"e5": paths["query_vectors"]},
        empty_dirs={"e5": paths["empty_vectors"]},
        queries_manifest_path=paths["queries_manifest"],
        queries_path=paths["queries"],
        split_name="measurement",
        split_hash="hash-meas-1",
        finalist="e5",
        synthetic=True,
        top_n=20,
        n_noise_draws=15,
        n_bootstrap_resamples=40,
        seed=42,
        length_tokenizer=WhitespaceSpecialTokenizer(),
        skip_r2=True,
    )
    assert res["r2"] == {"skipped": True}
    assert res["r2_acceptance"] is None

    bad_queries = [dict(queries[0], chosen_prices=[]), queries[1]]
    with pytest.raises(ValueError, match="no chosen price"):
        run_national_r1(
            eval_items=bad_queries,
            all_query_items=bad_queries,
            descriptions_path=paths["descriptions"],
            items_index_path=paths["items_index"],
            model_dirs={"e5": paths["corpus_vectors"]},
            query_dirs={"e5": paths["query_vectors"]},
            empty_dirs={"e5": paths["empty_vectors"]},
            queries_manifest_path=paths["queries_manifest"],
            queries_path=paths["queries"],
            split_name="tuning",
            split_hash="hash-bad",
            synthetic=True,
            length_tokenizer=WhitespaceSpecialTokenizer(),
            skip_r2=True,
        )


def test_run_national_benchmark_command_skip_r2_flag(tmp_path: Path):
    queries, paths = _make_fixture(tmp_path / "battery")
    out_file = tmp_path / "out" / "results.json"
    grid_file = tmp_path / "grid.json"
    grid_file.write_text(
        json.dumps(
            {
                "split": "tuning",
                "synthetic": False,
                "split_hash": "hash-cmd-1",
                "top_n": 20,
                "items_count": len(queries),
                "provenance": {
                    "descriptions_manifest_sha256": hashlib.sha256(
                        Path(f"{paths['descriptions']}.manifest.json").read_bytes()
                    ).hexdigest(),
                    "items_manifest_sha256": hashlib.sha256(
                        Path(f"{paths['items_index']}.manifest.json").read_bytes()
                    ).hexdigest(),
                },
                "selected": {
                    "k1": 1.5,
                    "b": 0.75,
                    "epsilon": 0.25,
                    "rule": "highest_mean_recall_at_10",
                },
            }
        ),
        encoding="utf-8",
    )
    dataset_stub = type(
        "Dataset",
        (),
        {
            "benchmark_items": queries,
            "all_query_items": queries,
            "split_hash": "hash-cmd-1",
            "finalist": "e5",
        },
    )()

    with (
        patch(
            "evaluation.management.commands.run_national_benchmark.load_real_benchmark_items",
            autospec=True,
            return_value=dataset_stub,
        ),
        patch(
            "evaluation.management.commands.run_national_benchmark.load_length_tokenizer",
            autospec=True,
            return_value=WhitespaceSpecialTokenizer(),
        ),
        patch(
            "evaluation.management.commands.run_national_benchmark.write_queries_jsonl_gz",
            autospec=True,
            return_value={
                "rows": len(queries),
                "file_sha256": json.loads(paths["queries_manifest"].read_text(encoding="utf-8"))[
                    "file_sha256"
                ],
                "empty_passage_path": paths["queries"].parent / "empty_passage.jsonl.gz",
                "empty_passage_file_sha256": json.loads(
                    Path(
                        f"{paths['queries'].parent / 'empty_passage.jsonl.gz'}.manifest.json"
                    ).read_text(encoding="utf-8")
                )["file_sha256"],
            },
        ),
    ):
        call_command(
            "run_national_benchmark",
            split="tuning",
            eval_dir=str(tmp_path),
            descriptions=str(paths["descriptions"]),
            items_index=str(paths["items_index"]),
            queries_output=str(paths["queries"]),
            model_dir=[f"e5={paths['corpus_vectors']}"],
            query_dir=[f"e5={paths['query_vectors']}"],
            empty_dir=[f"e5={paths['empty_vectors']}"],
            bm25_grid_output=str(grid_file),
            output=str(out_file),
            allow_real_data=True,
            skip_r2=True,
        )

    payload = json.loads(out_file.read_text(encoding="utf-8"))
    assert payload["r2"] == {"skipped": True}
    assert payload["r2_acceptance"] is None
    assert payload["finalist"] == "e5"
