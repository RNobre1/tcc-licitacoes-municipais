"""Tests for Serafim length strata in run_national_r1 and run_national_benchmark."""

from __future__ import annotations

import gzip
import hashlib
import json
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from django.core.management import CommandError, call_command

from evaluation.battery.national import (
    DEFAULT_LENGTH_MODEL,
    DEFAULT_LENGTH_REVISION,
    DEFAULT_LENGTH_THRESHOLD,
    _read_descriptions_subset,
    is_long_description,
    run_national_r1,
)
from evaluation.benchmark import PublicItemSim, create_dataset_split
from tests.battery_test_helpers import WhitespaceSpecialTokenizer, build_synthetic_battery


def test_is_long_description_threshold_and_empty_handling():
    """Boundary at > 128 tokens (no truncation, no prefix) and empty descriptions stay short."""
    tok = WhitespaceSpecialTokenizer()
    at_limit = " ".join(["termo"] * 126)  # 126 words + 2 special tokens = 128
    over_limit = " ".join(["termo"] * 127)  # 127 words + 2 special tokens = 129
    very_long = " ".join(["termo"] * 300)  # must not truncate before counting

    assert is_long_description(at_limit, tok, threshold=128) is False
    assert is_long_description(over_limit, tok, threshold=128) is True
    assert is_long_description(very_long, tok, threshold=301) is True
    assert is_long_description("", tok, threshold=0) is False
    assert tok.calls == [at_limit, over_limit, very_long]


def test_read_descriptions_subset_index_mismatch_raises(tmp_path: Path):
    """_read_descriptions_subset fails closed when line index i mismatches file row index."""
    desc_path = tmp_path / "descriptions.jsonl.gz"
    with gzip.open(desc_path, "wt", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps({"i": 99, "t": "item errado"}) + "\n")

    with pytest.raises(ValueError, match="index mismatch at row 0"):
        _read_descriptions_subset(desc_path, {0})


def test_run_national_r1_requires_length_tokenizer(tmp_path: Path):
    """run_national_r1 requires an explicit length_tokenizer and rejects None."""
    survey_day = date(2026, 6, 1)
    corpus = [
        PublicItemSim(
            id=1,
            description="caneta azul",
            unit="UNIDADE",
            published_on=date(2026, 5, 10),
            modality=6,
            price=Decimal("2.00"),
        ),
    ]
    queries = [
        {
            "item_id": "q_1",
            "description": "caneta azul",
            "survey_date": survey_day,
            "chosen_prices": [Decimal("2.00")],
            "ground_truth": {1},
        },
    ]
    paths = build_synthetic_battery(corpus, queries, tmp_path)
    base_kwargs = dict(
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
    )

    with pytest.raises(TypeError, match="length_tokenizer"):
        run_national_r1(**base_kwargs)

    with pytest.raises(ValueError, match="length_tokenizer"):
        run_national_r1(**base_kwargs, length_tokenizer=None)


@pytest.mark.parametrize("bad_threshold", [-1, True, False, "128", 128.5])
def test_run_national_r1_length_threshold_validation(tmp_path: Path, bad_threshold):
    """run_national_r1 rejects negative, boolean, or non-integer length_threshold values."""
    survey_day = date(2026, 6, 1)
    corpus = [
        PublicItemSim(
            id=1,
            description="caneta azul",
            unit="UNIDADE",
            published_on=date(2026, 5, 10),
            modality=6,
            price=Decimal("2.00"),
        ),
    ]
    queries = [
        {
            "item_id": "q_1",
            "description": "caneta azul",
            "survey_date": survey_day,
            "chosen_prices": [Decimal("2.00")],
            "ground_truth": {1},
        },
    ]
    paths = build_synthetic_battery(corpus, queries, tmp_path)
    with pytest.raises(ValueError, match="length_threshold"):
        run_national_r1(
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
            length_threshold=bad_threshold,
            length_tokenizer=WhitespaceSpecialTokenizer(),
        )


def test_run_national_r1_length_strata_rules_and_hand_computed_means(tmp_path: Path):
    """Verify strata assignment rules (C(q), empty, duplicate desc) and exact per-stratum means."""
    survey_day = date(2026, 6, 1)
    # Threshold = 6 tokens -> > 4 whitespace words (with +2 special tokens) is long, <= 4 is short.
    short_caneta = "caneta azul"  # 2 + 2 = 4 <= 6 -> short
    long_caneta = "caneta azul ponta fina retratil escolar"  # 6 + 2 = 8 > 6 -> long
    short_caderno = "caderno capa dura"  # 3 + 2 = 5 <= 6 -> short
    long_outside_cq = (
        "caderno espiral universitario duzentas folhas pautado"  # 6 + 2 = 8 > 6 -> long
    )

    corpus = [
        # Long relevant for q_long (id 1) alongside short relevant (ids 2, 3 sharing description)
        PublicItemSim(
            id=1,
            description=long_caneta,
            unit="UNIDADE",
            published_on=date(2026, 5, 10),
            modality=6,
            price=Decimal("3.00"),
        ),
        PublicItemSim(
            id=2,
            description=short_caneta,
            unit="UNIDADE",
            published_on=date(2026, 5, 11),
            modality=6,
            price=Decimal("2.00"),
        ),
        PublicItemSim(
            id=3,
            description=short_caneta,  # same description as id 2
            unit="UNIDADE",
            published_on=date(2026, 5, 12),
            modality=6,
            price=Decimal("2.10"),
        ),
        # Short relevant for q_short_out_cq (id 10 inside C(q), id 11 outside C(q) date window)
        PublicItemSim(
            id=10,
            description=short_caderno,
            unit="UNIDADE",
            published_on=date(2026, 5, 15),
            modality=6,
            price=Decimal("15.00"),
        ),
        PublicItemSim(
            id=11,
            description=long_outside_cq,
            unit="UNIDADE",
            published_on=date(2024, 1, 1),  # > 366 days before 2026-06-01 -> outside C(q)
            modality=6,
            price=Decimal("20.00"),
        ),
        # Relevant item with empty description inside C(q) for q_empty
        PublicItemSim(
            id=20,
            description="",
            unit="UNIDADE",
            published_on=date(2026, 5, 16),
            modality=6,
            price=Decimal("5.00"),
        ),
        # Non-relevant distractors with empty/other descriptions so empty item ranks outside top 10
        *[
            PublicItemSim(
                id=idx,
                description="borracha branca escolar",
                unit="UNIDADE",
                published_on=date(2026, 5, 18),
                modality=6,
                price=Decimal("1.50"),
            )
            for idx in range(30, 42)
        ],
    ]

    queries = [
        {
            "item_id": "q_long",
            "description": "caneta azul",
            "survey_date": survey_day,
            "chosen_prices": [Decimal("2.00")],
            "ground_truth": {1, 2, 3},
        },
        {
            "item_id": "q_short_out_cq",
            "description": "caderno capa dura",
            "survey_date": survey_day,
            "chosen_prices": [Decimal("15.00")],
            "ground_truth": {10, 11},
        },
        {
            "item_id": "q_empty",
            "description": "item sem match",
            "survey_date": survey_day,
            "chosen_prices": [Decimal("5.00")],
            "ground_truth": {20},
        },
    ]

    paths = build_synthetic_battery(corpus, queries, tmp_path)
    tok = WhitespaceSpecialTokenizer()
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
        length_model="fake/serafim",
        length_revision="rev-1",
        length_threshold=6,
        length_tokenizer=tok,
    )

    # Stratum assignments
    assert res["per_item"]["q_long"]["length_stratum"] == "long"
    assert res["per_item"]["q_short_out_cq"]["length_stratum"] == "short"
    assert res["per_item"]["q_empty"]["length_stratum"] == "short"

    # Distinct descriptions inside C(q) relevant items: {long_caneta, short_caneta, short_caderno}
    # long_outside_cq is outside C(q), "" is empty, and short_caneta appears twice -> tokenized once
    assert sorted(tok.calls) == sorted([long_caneta, short_caneta, short_caderno])
    assert len(tok.calls) == 3

    # Hand computation of per-item Recall@10:
    # C(q) has 17 items (ids 1, 2, 3, 10, 20, and 30..41).
    # - q_long (gt={1, 2, 3}): ids 1, 2, 3 all rank in top 3 for both bm25 and e5 -> 1.0
    # - q_short_out_cq (gt={10, 11}; id 11 outside C(q)): only id 10 in C(q) ranks #1 -> 1/2 = 0.5
    # - q_empty (gt={20}, empty desc):
    #   bm25 gives 0.0 to zero-overlap queries, tying all 17 items in C(q) -> 10/17
    #   e5 puts "item sem match" on axis 2, tying with the 12 "borracha..." docs (12 items), leaving
    #   "empty" at axis 3 below them (ranks 13..17) -> 0.0
    assert res["per_item"]["q_long"]["recall_at_10"]["bm25"] == pytest.approx(1.0)
    assert res["per_item"]["q_short_out_cq"]["recall_at_10"]["bm25"] == pytest.approx(0.5)
    assert res["per_item"]["q_empty"]["recall_at_10"]["bm25"] == pytest.approx(10.0 / 17.0)

    assert res["per_item"]["q_long"]["recall_at_10"]["e5"] == pytest.approx(1.0)
    assert res["per_item"]["q_short_out_cq"]["recall_at_10"]["e5"] == pytest.approx(0.5)
    assert res["per_item"]["q_empty"]["recall_at_10"]["e5"] == pytest.approx(0.0)

    strata = res["length_strata"]
    assert strata["model"] == "fake/serafim"
    assert strata["revision"] == "rev-1"
    assert strata["threshold"] == 6
    assert strata["strata"]["long"]["items_count"] == 1
    assert strata["strata"]["short"]["items_count"] == 2

    assert strata["strata"]["long"]["methods"]["bm25"]["recall_at_10"] == pytest.approx(1.0)
    assert strata["strata"]["long"]["methods"]["e5"]["recall_at_10"] == pytest.approx(1.0)

    expected_short_bm25 = (0.5 + (10.0 / 17.0)) / 2.0
    expected_short_e5 = (0.5 + 0.0) / 2.0
    assert strata["strata"]["short"]["methods"]["bm25"]["recall_at_10"] == pytest.approx(
        expected_short_bm25
    )
    assert strata["strata"]["short"]["methods"]["e5"]["recall_at_10"] == pytest.approx(
        expected_short_e5
    )
    for method in ("bm25", "e5"):
        weighted = (
            strata["strata"]["short"]["items_count"]
            * strata["strata"]["short"]["methods"][method]["recall_at_10"]
            + strata["strata"]["long"]["items_count"]
            * strata["strata"]["long"]["methods"][method]["recall_at_10"]
        ) / res["items_count"]
        assert weighted == pytest.approx(res["methods"][method]["metrics"]["recall_at_10"])


def test_multidate_strata_and_interleaved_eval_order(tmp_path: Path):
    """Strata preserve eval_items index order across multiple dates and enforce C(q) windows."""
    long_1 = "caneta azul ponta fina retratil escolar"  # 8 tokens > 6
    long_3 = "caderno espiral universitario duzentas folhas pautado"  # 8 tokens > 6
    short = "borracha branca"

    def _item(item_id: int, text: str, pub_date: date) -> PublicItemSim:
        return PublicItemSim(
            id=item_id,
            description=text,
            unit="UNIDADE",
            published_on=pub_date,
            modality=6,
            price=Decimal("2.00"),
        )

    corpus = [
        _item(1, long_1, date(2025, 7, 1)),  # inside dA window, outside dB window
        _item(2, "caneta azul", date(2026, 9, 1)),  # inside dB, outside dA
        _item(3, long_3, date(2026, 9, 2)),  # inside dB, outside dA
        _item(4, short, date(2026, 1, 15)),  # inside both
        _item(5, "lapis preto", date(2026, 2, 1)),  # inside both
    ]
    d_a, d_b = date(2026, 6, 1), date(2026, 12, 1)

    def _q(item_id: str, survey_day: date, gt: set[int]) -> dict:
        return {
            "item_id": item_id,
            "description": "caneta azul",
            "survey_date": survey_day,
            "chosen_prices": [Decimal("2.00")],
            "ground_truth": gt,
        }

    # Interleaved dates across eval_items (dB, dA, dB, dA)
    queries = [
        _q("qb", d_b, {1, 2}),  # id 1 is outside dB window -> short
        _q("qa", d_a, {1}),  # id 1 is inside dA window -> long
        _q("qc", d_b, {3}),  # id 3 is inside dB window -> long
        _q("qd", d_a, {3, 4}),  # id 3 is outside dA window -> short
    ]
    paths = build_synthetic_battery(corpus, queries, tmp_path)
    tok = WhitespaceSpecialTokenizer()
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
        length_model="fake/m",
        length_revision="r",
        length_threshold=6,
        length_tokenizer=tok,
    )
    got = {k: v["length_stratum"] for k, v in res["per_item"].items()}
    assert got == {"qb": "short", "qa": "long", "qc": "long", "qd": "short"}

    strata = res["length_strata"]["strata"]
    assert (strata["short"]["items_count"], strata["long"]["items_count"]) == (2, 2)
    per_item = res["per_item"]
    for method in ("bm25", "e5"):
        short_mean = (
            per_item["qb"]["recall_at_10"][method] + per_item["qd"]["recall_at_10"][method]
        ) / 2
        long_mean = (
            per_item["qa"]["recall_at_10"][method] + per_item["qc"]["recall_at_10"][method]
        ) / 2
        assert strata["short"]["methods"][method]["recall_at_10"] == pytest.approx(short_mean)
        assert strata["long"]["methods"][method]["recall_at_10"] == pytest.approx(long_mean)
        overall = sum(per_item[k]["recall_at_10"][method] for k in per_item) / 4
        assert overall == pytest.approx(res["methods"][method]["metrics"]["recall_at_10"])


def test_run_national_r1_empty_long_stratum(tmp_path: Path):
    """When no item falls in long stratum, count is 0 and recall_at_10 is None (null)."""
    survey_day = date(2026, 6, 1)
    corpus = [
        PublicItemSim(
            id=1,
            description="caneta azul",
            unit="UNIDADE",
            published_on=date(2026, 5, 10),
            modality=6,
            price=Decimal("2.00"),
        ),
    ]
    queries = [
        {
            "item_id": "q_1",
            "description": "caneta azul",
            "survey_date": survey_day,
            "chosen_prices": [Decimal("2.00")],
            "ground_truth": {1},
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
        length_threshold=128,
        length_tokenizer=WhitespaceSpecialTokenizer(),
    )
    assert res["length_strata"]["strata"]["short"]["items_count"] == 1
    assert res["length_strata"]["strata"]["long"]["items_count"] == 0
    assert res["length_strata"]["strata"]["long"]["methods"]["bm25"]["recall_at_10"] is None
    assert res["length_strata"]["strata"]["long"]["methods"]["e5"]["recall_at_10"] is None


def _setup_cli_fixture(monkeypatch, tmp_path: Path):
    from ingestion.models import PublicItem

    survey_day = date(2026, 6, 1)
    long_desc = " ".join(["caneta"] * 6)
    corpus = [
        PublicItemSim(
            id=1,
            description=long_desc,
            unit="UNIDADE",
            published_on=date(2026, 5, 10),
            modality=6,
            price=Decimal("2.00"),
        ),
        PublicItemSim(
            id=2,
            description="caderno azul",
            unit="UNIDADE",
            published_on=date(2026, 5, 11),
            modality=6,
            price=Decimal("10.00"),
        ),
    ]
    for it in corpus:
        PublicItem.objects.create(
            cnpj="11111111000111",
            year=2026,
            purchase_sequence=100,
            item_number=it.id,
            pk=it.id,
            description=it.description,
            unit=it.unit,
            quantity=Decimal("1"),
            estimated_unit_price=it.price,
            awarded_unit_price=None,
            secret_budget=False,
            published_on=it.published_on,
            agency_name="Prefeitura Ficticia",
            agency_cnpj="11111111000111",
            state="PA",
            modality=it.modality,
            item_kind="product",
        )

    queries = [
        {
            "item_id": "rep1_1",
            "report_id": "rep1",
            "description": "caneta",
            "unit": "UNIDADE",
            "survey_date": survey_day,
            "chosen_prices": [Decimal("2.00")],
            "ground_truth": {1},
        },
        {
            "item_id": "rep1_2",
            "report_id": "rep1",
            "description": "caderno azul",
            "unit": "UNIDADE",
            "survey_date": survey_day,
            "chosen_prices": [Decimal("10.00")],
            "ground_truth": {2},
        },
    ]

    eval_dir = tmp_path / "avaliacao"
    eval_dir.mkdir()
    split = create_dataset_split(queries, tuning_fraction=1.0, seed=42)
    (eval_dir / "dataset_split.json").write_text(
        json.dumps(
            {
                "tuning_items": list(split.tuning_items),
                "measurement_items": list(split.measurement_items),
                "sha256_hash": split.sha256_hash,
            }
        ),
        encoding="utf-8",
    )
    resolved_items = {}
    for q in queries:
        rep_id, it_num_str = q["item_id"].rsplit("_", 1)
        for gt_idx, gt_id in enumerate(sorted(q["ground_truth"]), start=1):
            resolved_items[f"{rep_id}_it{it_num_str}_p{gt_idx}"] = {
                "cnpj": "11111111000111",
                "year": 2026,
                "purchase_sequence": 100,
                "item_number": gt_id,
                "found": True,
                "item_kind": "product",
            }
    (eval_dir / "ground_truth_resolved.json").write_text(
        json.dumps({"resolved_items": resolved_items}), encoding="utf-8"
    )
    (eval_dir / "report_rep1.json").write_text(
        json.dumps(
            {
                "report_id": "rep1",
                "survey_end": survey_day.strftime("%d/%m/%Y"),
                "items": [
                    {
                        "item_number": int(q["item_id"].rsplit("_", 1)[1]),
                        "description": q["description"],
                        "unit": q["unit"],
                        "chosen_prices": [{"unit_price": str(p)} for p in q["chosen_prices"]],
                    }
                    for q in queries
                ],
            }
        ),
        encoding="utf-8",
    )

    battery_dir = tmp_path / "battery"
    paths = build_synthetic_battery(corpus, queries, battery_dir)
    grid_file = eval_dir / "national_bm25_tuning_results.json"
    grid_file.write_text(
        json.dumps(
            {
                "split": "tuning",
                "synthetic": False,
                "split_hash": split.sha256_hash,
                "top_n": 20,
                "items_count": len(split.tuning_items),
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
    paths["bm25_grid"] = grid_file

    note_path = tmp_path / "synthetic-thresholds.md"
    note_path.write_text("---\nstatus: aceita\n---\n", encoding="utf-8")
    monkeypatch.setattr(
        "evaluation.management.commands.run_national_benchmark.check_thresholds_note_guard",
        lambda _p, split_hash=None, tuning_output_hash=None: "synthetic note",
    )
    return eval_dir, note_path, paths


@pytest.mark.django_db
def test_run_national_benchmark_cli_length_flags_and_no_dry_run_load(monkeypatch, tmp_path: Path):
    """CLI exposes --length-* flags, skips tokenizer in --dry-run, passes it when scoring."""
    from transformers import AutoTokenizer

    eval_dir, note_path, paths = _setup_cli_fixture(monkeypatch, tmp_path)

    loader_calls: list[tuple[str, str | None]] = []
    fake_tok = WhitespaceSpecialTokenizer()

    def _fake_from_pretrained(model_name: str, *, revision: str | None = None):
        loader_calls.append((model_name, revision))
        return fake_tok

    monkeypatch.setattr(AutoTokenizer, "from_pretrained", staticmethod(_fake_from_pretrained))

    # 1. --dry-run must NOT call AutoTokenizer.from_pretrained
    call_command(
        "run_national_benchmark",
        split="tuning",
        eval_dir=str(eval_dir),
        pattern="report_*.json",
        thresholds_note=str(note_path),
        bm25_grid_output=str(paths["bm25_grid"]),
        descriptions=str(paths["descriptions"]),
        items_index=str(paths["items_index"]),
        queries_output=str(tmp_path / "dry" / "queries.jsonl.gz"),
        allow_real_data=True,
        dry_run=True,
    )
    assert loader_calls == []

    # 2. Scoring with defaults uses DEFAULT_LENGTH_MODEL/REVISION/THRESHOLD
    out_default = eval_dir / "out_default.json"
    call_command(
        "run_national_benchmark",
        split="tuning",
        eval_dir=str(eval_dir),
        pattern="report_*.json",
        thresholds_note=str(note_path),
        bm25_grid_output=str(paths["bm25_grid"]),
        descriptions=str(paths["descriptions"]),
        items_index=str(paths["items_index"]),
        queries_output=str(paths["queries"]),
        model_dir=[f"e5={paths['corpus_vectors']}"],
        query_dir=[f"e5={paths['query_vectors']}"],
        empty_dir=[f"e5={paths['empty_vectors']}"],
        output=str(out_default),
        allow_real_data=True,
    )
    assert loader_calls == [(DEFAULT_LENGTH_MODEL, DEFAULT_LENGTH_REVISION)]
    default_data = json.loads(out_default.read_text(encoding="utf-8"))
    assert default_data["length_strata"]["model"] == DEFAULT_LENGTH_MODEL
    assert default_data["length_strata"]["revision"] == DEFAULT_LENGTH_REVISION
    assert default_data["length_strata"]["threshold"] == DEFAULT_LENGTH_THRESHOLD

    # 3. Scoring with custom flags overrides model, revision, threshold
    loader_calls.clear()
    out_custom = eval_dir / "out_custom.json"
    call_command(
        "run_national_benchmark",
        split="tuning",
        eval_dir=str(eval_dir),
        pattern="report_*.json",
        thresholds_note=str(note_path),
        bm25_grid_output=str(paths["bm25_grid"]),
        descriptions=str(paths["descriptions"]),
        items_index=str(paths["items_index"]),
        queries_output=str(paths["queries"]),
        model_dir=[f"e5={paths['corpus_vectors']}"],
        query_dir=[f"e5={paths['query_vectors']}"],
        empty_dir=[f"e5={paths['empty_vectors']}"],
        length_model="custom/model",
        length_revision="abc123",
        length_threshold=6,
        output=str(out_custom),
        allow_real_data=True,
    )
    assert loader_calls == [("custom/model", "abc123")]
    custom_data = json.loads(out_custom.read_text(encoding="utf-8"))
    assert custom_data["length_strata"]["model"] == "custom/model"
    assert custom_data["length_strata"]["revision"] == "abc123"
    assert custom_data["length_strata"]["threshold"] == 6
    assert custom_data["per_item"]["rep1_1"]["length_stratum"] == "long"
    assert custom_data["per_item"]["rep1_2"]["length_stratum"] == "short"
    assert custom_data["length_strata"]["strata"]["long"]["items_count"] == 1
    assert custom_data["length_strata"]["strata"]["short"]["items_count"] == 1


@pytest.mark.django_db
def test_run_national_benchmark_cli_length_threshold_validation(monkeypatch, tmp_path: Path):
    """CLI turns negative --length-threshold into CommandError without loading tokenizer."""
    eval_dir, note_path, paths = _setup_cli_fixture(monkeypatch, tmp_path)

    with pytest.raises(CommandError, match="--length-threshold"):
        call_command(
            "run_national_benchmark",
            split="tuning",
            eval_dir=str(eval_dir),
            pattern="report_*.json",
            thresholds_note=str(note_path),
            descriptions=str(paths["descriptions"]),
            items_index=str(paths["items_index"]),
            queries_output=str(paths["queries"]),
            model_dir=[f"e5={paths['corpus_vectors']}"],
            query_dir=[f"e5={paths['query_vectors']}"],
            empty_dir=[f"e5={paths['empty_vectors']}"],
            bm25_grid_output=str(paths["bm25_grid"]),
            length_threshold=-1,
            allow_real_data=True,
        )


@pytest.mark.django_db
def test_run_national_benchmark_tokenizer_load_error_raises_command_error(
    monkeypatch, tmp_path: Path
):
    """OSError from load_length_tokenizer is turned into CommandError with a clear message."""
    eval_dir, note_path, paths = _setup_cli_fixture(monkeypatch, tmp_path)

    def _fail_loader(*, model: str, revision: str):
        raise OSError("revision not cached and offline")

    monkeypatch.setattr(
        "evaluation.management.commands.run_national_benchmark.load_length_tokenizer",
        _fail_loader,
    )

    with pytest.raises(CommandError, match="Failed to load length tokenizer"):
        call_command(
            "run_national_benchmark",
            split="tuning",
            eval_dir=str(eval_dir),
            pattern="report_*.json",
            thresholds_note=str(note_path),
            descriptions=str(paths["descriptions"]),
            items_index=str(paths["items_index"]),
            queries_output=str(paths["queries"]),
            model_dir=[f"e5={paths['corpus_vectors']}"],
            query_dir=[f"e5={paths['query_vectors']}"],
            empty_dir=[f"e5={paths['empty_vectors']}"],
            bm25_grid_output=str(paths["bm25_grid"]),
            length_model="bad/model",
            length_revision="bad-rev",
            allow_real_data=True,
        )
