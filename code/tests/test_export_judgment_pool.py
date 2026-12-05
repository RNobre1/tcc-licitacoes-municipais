"""Tests for R1 top-10 tie structure and export_judgment_pool (Part A3)."""

from __future__ import annotations

import itertools
import json
from datetime import date
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

import pytest
from django.core.management import CommandError, call_command

from evaluation.battery.national import run_national_r1
from evaluation.benchmark import PublicItemSim
from tests.battery_test_helpers import (
    KeywordAxisEmbedder,
    WhitespaceSpecialTokenizer,
    build_synthetic_battery,
)


def _build_boundary_fixture(tmp_path: Path, *, num_tied_material: int = 30):
    """Build synthetic fixture with exact, cross-method, empty, and boundary-tied items."""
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
            description="caderno universitario",
            unit="UNIDADE",
            published_on=date(2026, 5, 10),
            modality=6,
            price=Decimal("15.00"),
        ),
        PublicItemSim(
            id=3,
            description="caneta esferografica",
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
            price=Decimal("1.50"),
        ),
        PublicItemSim(
            id=5,
            description="",
            unit="UNIDADE",
            published_on=date(2026, 5, 11),
            modality=6,
            price=Decimal("1.80"),
        ),
        # Shares rare token 'esferografica' with rep_1_2 (BM25 #2), but misses 'caneta' axis in e5
        PublicItemSim(
            id=6,
            description="esferografica azul promocional",
            unit="UNIDADE",
            published_on=date(2026, 5, 11),
            modality=6,
            price=Decimal("2.20"),
        ),
    ]
    # 10 extra 'caneta' items -> e5 has 11 axis-matched docs (id=3 + id=20..29), pushing id=6 out
    for idx in range(20, 30):
        corpus.append(
            PublicItemSim(
                id=idx,
                description=f"caneta hidrocor {idx}",
                unit="UNIDADE",
                published_on=date(2026, 5, 11),
                modality=6,
                price=Decimal("3.00"),
            )
        )
    # Add distinct tied descriptions (all hit same axis in KeywordAxisEmbedder -> tie,
    # and zero-score BM25 tie because none share query words 'caderno'/'caneta'/'esferografica')
    for idx in range(100, 100 + num_tied_material):
        corpus.append(
            PublicItemSim(
                id=idx,
                description=f"grampeador metalico modelo {idx}",
                unit="UNIDADE",
                published_on=date(2026, 5, 12),
                modality=6,
                price=Decimal("20.00"),
            )
        )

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
            "description": "caneta esferografica",
            "unit": "UNIDADE",
            "survey_date": survey_day,
            "chosen_prices": [Decimal("2.50")],
            "ground_truth": {3},
        },
        {
            "item_id": "rep_1_3",
            "description": "caderno",
            "unit": "UNIDADE",
            "survey_date": survey_day,
            "chosen_prices": [Decimal("15.00")],
            "ground_truth": {2},
        },
    ]
    paths = build_synthetic_battery(
        corpus, queries, tmp_path / "battery", embedder=KeywordAxisEmbedder()
    )
    run_res = run_national_r1(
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
        split_hash="hash-meas-pool",
        finalist="e5",
        synthetic=True,
        top_n=20,
        seed=42,
        length_tokenizer=WhitespaceSpecialTokenizer(),
        skip_r2=True,
    )
    return corpus, queries, paths, run_res


def test_r1_top10_ties_recorded_compactly_in_run_output(tmp_path: Path):
    _corpus, _queries, _paths, run_res = _build_boundary_fixture(tmp_path, num_tied_material=30)
    ties = run_res["r1_top10_ties"]
    assert ties["cutoff"] == 10
    assert set(ties["items"].keys()) == {"rep_1_1", "rep_1_2", "rep_1_3"}
    assert set(ties["methods"].keys()) == {"bm25", "e5"}

    # BM25 boundary group at rank 2..10 is the zero-score complement group (compact, not 30 ints)
    bm25_tie = ties["methods"]["bm25"]["rep_1_1"]
    assert len(bm25_tie["full_groups"]) >= 1
    assert bm25_tie["boundary_group"] is not None
    assert bm25_tie["boundary_group"]["kind"] == "complement"
    assert bm25_tie["boundary_group"]["size"] >= 30
    assert len(bm25_tie["boundary_group"]["excluded_desc_indices"]) <= 5

    # Reconstruct slots sum == 10
    for method in ("bm25", "e5"):
        for qid in ("rep_1_1", "rep_1_2", "rep_1_3"):
            entry = ties["methods"][method][qid]
            full_total = sum(fg["size"] for fg in entry["full_groups"])
            slots = entry["boundary_group"]["slots"] if entry["boundary_group"] else 0
            assert full_total + slots == 10


def test_export_judgment_pool_union_dedup_boundary_cap_and_empty_count(tmp_path: Path):
    from evaluation.battery.judgment_pool import export_judgment_pool

    _corpus, queries, paths, run_res = _build_boundary_fixture(tmp_path, num_tied_material=30)
    run_file = tmp_path / "run_measurement.json"
    run_file.write_text(json.dumps(run_res), encoding="utf-8")

    gt_by_item = {q["item_id"]: set(q["ground_truth"]) for q in queries}

    out1 = tmp_path / "pool1"
    res1 = export_judgment_pool(
        run_output_path=run_file,
        descriptions_path=paths["descriptions"],
        items_index_path=paths["items_index"],
        queries_path=paths["queries"],
        output_dir=out1,
        ground_truth_by_item=gt_by_item,
        boundary_seed=101,
        order_seed=202,
        sample_seed=303,
        sample_min_pairs=25,
    )
    assert res1["items_count"] == 3

    pares = json.loads((out1 / "pares.json").read_text(encoding="utf-8"))
    assert not (out1 / "chave-nao-abrir.json").exists()
    key_path1 = tmp_path / "pool1_chave" / "chave-nao-abrir.json"
    key = json.loads(key_path1.read_text(encoding="utf-8"))
    assert key["provenance"]["rng_scheme"] == "SeedSequence(seed).spawn(3)[0|1|2]"
    assert key["provenance"]["boundary_seed"] == 101
    assert key["provenance"]["order_seed"] == 202
    assert key["provenance"]["sample_seed"] == 303

    # Every entry in pares.json holds strictly the 4 public keys and non-empty candidate text
    for p in pares:
        assert set(p.keys()) == {"par", "item", "consulta", "candidato"}
        assert p["candidato"] != ""

    # Deduplication within each item: (item, candidato) is unique
    item_cand_pairs = [(p["item"], p["candidato"]) for p in pares]
    assert len(item_cand_pairs) == len(set(item_cand_pairs))

    # Cross-method union: BM25 surfaces 'esferografica azul promocional' outside e5's top 10
    rep2_code = key["items"]["rep_1_2"]["item_code"]
    bm25_only = [
        p
        for p in pares
        if p["item"] == rep2_code and p["candidato"] == "esferografica azul promocional"
    ]
    assert len(bm25_only) == 1
    bm25_only_meta = key["pairs"][bm25_only[0]["par"]]
    assert "bm25" in bm25_only_meta["methods"]
    assert "e5" not in bm25_only_meta["methods"]

    # Key reconstructs each method's top-10 structure cleanly
    for _item_id, item_key in key["items"].items():
        for method in ("e5", "bm25"):
            m_info = item_key["methods"][method]
            full_total = sum(fg["size"] for fg in m_info["full_groups"])
            bg = m_info["boundary_group"]
            if bg is not None:
                assert full_total + bg["slots"] == 10
                assert len(bg["sampled_records"]) == min(bg["size"], 20)
            else:
                assert full_total == min(10, item_key["corpus_size"])

    # Check labelled flags in key
    for par_id, p_meta in key["pairs"].items():
        if (
            p_meta["item_id"] == "rep_1_1"
            and next(p["candidato"] for p in pares if p["par"] == par_id) == "caderno escolar"
        ):
            assert p_meta["labelled"] is True

    # Reproducibility with same seed, different sample with another boundary_seed
    out1_dup = tmp_path / "pool1_dup"
    export_judgment_pool(
        run_output_path=run_file,
        descriptions_path=paths["descriptions"],
        items_index_path=paths["items_index"],
        queries_path=paths["queries"],
        output_dir=out1_dup,
        ground_truth_by_item=gt_by_item,
        boundary_seed=101,
        order_seed=202,
        sample_seed=303,
        sample_min_pairs=25,
    )
    assert (out1_dup / "pares.json").read_text(encoding="utf-8") == (out1 / "pares.json").read_text(
        encoding="utf-8"
    )

    out2 = tmp_path / "pool2"
    export_judgment_pool(
        run_output_path=run_file,
        descriptions_path=paths["descriptions"],
        items_index_path=paths["items_index"],
        queries_path=paths["queries"],
        output_dir=out2,
        ground_truth_by_item=gt_by_item,
        boundary_seed=999,
        order_seed=202,
        sample_seed=303,
        sample_min_pairs=25,
    )
    pares2 = json.loads((out2 / "pares.json").read_text(encoding="utf-8"))
    assert {p["candidato"] for p in pares2} != {p["candidato"] for p in pares}

    # Sample keeps whole items and identical pair ids
    amostra = json.loads((out1 / "pares-amostra.json").read_text(encoding="utf-8"))
    assert len(amostra) >= 25 or len(key["sample"]["item_ids"]) == 3
    pares_by_par = {p["par"]: p for p in pares}
    for sp in amostra:
        assert set(sp.keys()) == {"par", "item", "consulta", "candidato"}
        assert pares_by_par[sp["par"]] == sp
    sampled_codes = {sp["item"] for sp in amostra}
    expected_from_full = [p for p in pares if p["item"] in sampled_codes]
    assert len(amostra) == len(expected_from_full)

    from evaluation.battery.judgment_page import compute_pairs_sha256

    assert key["provenance"]["pares_sha256"] == compute_pairs_sha256(pares)
    assert key["provenance"]["pares_amostra_sha256"] == compute_pairs_sha256(amostra)
    assert len(key["provenance"]["pares_file_sha256"]) == 64
    assert len(key["provenance"]["pares_amostra_file_sha256"]) == 64


def test_export_judgment_pool_under_cap_takes_all_and_cq_lt_10(tmp_path: Path):
    from evaluation.battery.judgment_pool import export_judgment_pool

    survey_day = date(2026, 6, 1)
    corpus = [
        PublicItemSim(
            id=idx,
            description=f"produto unico {idx}",
            unit="UNIDADE",
            published_on=date(2026, 5, 10),
            modality=6,
            price=Decimal("10.00"),
        )
        for idx in range(1, 8)
    ] + [
        PublicItemSim(
            id=8,
            description="",
            unit="UNIDADE",
            published_on=date(2026, 5, 10),
            modality=6,
            price=Decimal("10.00"),
        ),
        PublicItemSim(
            id=9,
            description="",
            unit="UNIDADE",
            published_on=date(2026, 5, 10),
            modality=6,
            price=Decimal("10.00"),
        ),
    ]
    queries = [
        {
            "item_id": "rep_small_1",
            "description": "produto unico 1",
            "unit": "UNIDADE",
            "survey_date": survey_day,
            "chosen_prices": [Decimal("10.00")],
            "ground_truth": {1},
        }
    ]
    paths = build_synthetic_battery(corpus, queries, tmp_path / "small")
    run_res = run_national_r1(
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
        split_hash="hash-small",
        finalist="e5",
        synthetic=True,
        top_n=20,
        seed=42,
        length_tokenizer=WhitespaceSpecialTokenizer(),
        skip_r2=True,
    )
    run_file = tmp_path / "run_small.json"
    run_file.write_text(json.dumps(run_res), encoding="utf-8")

    out_dir = tmp_path / "pool_small"
    export_judgment_pool(
        run_output_path=run_file,
        descriptions_path=paths["descriptions"],
        items_index_path=paths["items_index"],
        queries_path=paths["queries"],
        output_dir=out_dir,
        ground_truth_by_item={"rep_small_1": {1}},
        sample_min_pairs=0,
    )
    pares = json.loads((out_dir / "pares.json").read_text(encoding="utf-8"))
    assert not (out_dir / "chave-nao-abrir.json").exists()
    small_key_path = tmp_path / "pool_small_chave" / "chave-nao-abrir.json"
    key = json.loads(small_key_path.read_text(encoding="utf-8"))
    assert len(pares) == 7
    assert key["items"]["rep_small_1"]["corpus_size"] == 9
    # Both empty descriptions are excluded in each method (e5 and bm25 -> 4 excluded slots)
    assert key["empty_descriptions"]["total_excluded_records"] == 4
    assert key["items"]["rep_small_1"]["methods"]["bm25"]["boundary_group"] is None


def test_export_judgment_pool_command_refuses_tuning_without_rehearsal_and_marks_rehearsal(
    tmp_path: Path,
):
    _corpus, queries, paths, run_res = _build_boundary_fixture(tmp_path, num_tied_material=12)
    run_res["split"] = "tuning"
    run_file = tmp_path / "tuning_run.json"
    run_file.write_text(json.dumps(run_res), encoding="utf-8")

    with pytest.raises(CommandError, match="measurement"):
        call_command(
            "export_judgment_pool",
            run_output=str(run_file),
            eval_dir=str(tmp_path),
            descriptions=str(paths["descriptions"]),
            items_index=str(paths["items_index"]),
            queries=str(paths["queries"]),
        )

    with patch(
        "evaluation.management.commands.export_judgment_pool._resolve_ground_truth_for_items",
        autospec=True,
        return_value={q["item_id"]: set(q["ground_truth"]) for q in queries},
    ):
        call_command(
            "export_judgment_pool",
            run_output=str(run_file),
            eval_dir=str(tmp_path),
            descriptions=str(paths["descriptions"]),
            items_index=str(paths["items_index"]),
            queries=str(paths["queries"]),
            rehearsal=True,
            sample_min_pairs=20,
        )

    rehearsal_dir = tmp_path / "julgamento_rehearsal"
    assert (rehearsal_dir / "pares.json").is_file()
    assert (rehearsal_dir / "pares-amostra.json").is_file()
    rehearsal_key_dir = tmp_path / "julgamento_rehearsal_chave"
    assert not (rehearsal_dir / "chave-nao-abrir.json").exists()
    assert (rehearsal_key_dir / "chave-nao-abrir.json").is_file()

    key = json.loads((rehearsal_key_dir / "chave-nao-abrir.json").read_text(encoding="utf-8"))
    assert key["rehearsal"] is True
    pares = json.loads((rehearsal_dir / "pares.json").read_text(encoding="utf-8"))
    amostra = json.loads((rehearsal_dir / "pares-amostra.json").read_text(encoding="utf-8"))
    for p in [*pares, *amostra]:
        assert set(p.keys()) == {"par", "item", "consulta", "candidato"}
        assert p["par"].startswith("REHEARSAL-")
        assert p["item"].startswith("REHEARSAL-")


def _run_bm25_complement_case(
    tmp_path: Path,
    *,
    corpus: list[PublicItemSim],
    queries: list[dict],
    monkeypatch=None,
    threshold: int | None = None,
):
    import evaluation.battery.national as national_mod
    from evaluation.battery.judgment_pool import export_judgment_pool

    if threshold is not None and monkeypatch is not None:
        monkeypatch.setattr(national_mod, "_LARGE_TIE_GROUP_DESC_THRESHOLD", threshold)

    paths = build_synthetic_battery(
        corpus, queries, tmp_path / "battery", embedder=KeywordAxisEmbedder()
    )
    run_res = run_national_r1(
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
        split_hash="hash-f1",
        finalist="e5",
        synthetic=True,
        top_n=20,
        seed=42,
        length_tokenizer=WhitespaceSpecialTokenizer(),
        skip_r2=True,
    )
    run_file = tmp_path / "run.json"
    run_file.write_text(json.dumps(run_res), encoding="utf-8")
    out_dir = tmp_path / "pairs"
    key_dir = tmp_path / "key"
    gt_by_item = {q["item_id"]: set(q["ground_truth"]) for q in queries}
    export_judgment_pool(
        run_output_path=run_file,
        descriptions_path=paths["descriptions"],
        items_index_path=paths["items_index"],
        queries_path=paths["queries"],
        output_dir=out_dir,
        key_dir=key_dir,
        ground_truth_by_item=gt_by_item,
        sample_min_pairs=0,
    )
    key = json.loads((key_dir / "chave-nao-abrir.json").read_text(encoding="utf-8"))
    return run_res, key


def test_export_judgment_pool_bm25_large_tie_complement_with_empty_descriptions(tmp_path: Path):
    survey_day = date(2026, 6, 1)
    corpus = [
        PublicItemSim(
            id=idx + 1,
            description=f"loteitem tok{idx:04d}",
            unit="UNIDADE",
            published_on=date(2026, 5, 10),
            modality=6,
            price=Decimal("10.00"),
        )
        for idx in range(1100)
    ] + [
        PublicItemSim(
            id=2001,
            description="",
            unit="UNIDADE",
            published_on=date(2026, 5, 10),
            modality=6,
            price=Decimal("10.00"),
        ),
        PublicItemSim(
            id=2002,
            description="",
            unit="UNIDADE",
            published_on=date(2026, 5, 10),
            modality=6,
            price=Decimal("10.00"),
        ),
    ]
    queries = [
        {
            "item_id": "rep_large_1",
            "description": "loteitem",
            "unit": "UNIDADE",
            "survey_date": survey_day,
            "chosen_prices": [Decimal("10.00")],
            "ground_truth": {1},
        }
    ]
    run_res, key = _run_bm25_complement_case(tmp_path, corpus=corpus, queries=queries)
    run_bg = run_res["r1_top10_ties"]["methods"]["bm25"]["rep_large_1"]["boundary_group"]
    exp_bg = key["items"]["rep_large_1"]["methods"]["bm25"]["boundary_group"]
    assert run_bg["kind"] == "complement"
    assert exp_bg["start_pos"] == run_bg["start_pos"]
    assert exp_bg["end_pos"] == run_bg["end_pos"]
    assert exp_bg["slots"] == run_bg["slots"]
    assert exp_bg["size"] == run_bg["size"] == 1100
    assert all(rec["desc_index"] != -1 for rec in exp_bg["sampled_records"])


@pytest.mark.parametrize("score_sign", ["positive", "zero", "negative"])
def test_export_judgment_pool_bm25_low_threshold_complement_positive_zero_negative(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    score_sign: str,
):
    survey_day = date(2026, 6, 1)
    if score_sign == "positive":
        corpus = [
            PublicItemSim(
                id=idx + 1,
                description=f"comumalvo pos{idx:02d}",
                unit="UNIDADE",
                published_on=date(2026, 5, 10),
                modality=6,
                price=Decimal("10.00"),
            )
            for idx in range(12)
        ] + [
            PublicItemSim(
                id=100 + idx,
                description="filler neutro",
                unit="UNIDADE",
                published_on=date(2026, 5, 10),
                modality=6,
                price=Decimal("10.00"),
            )
            for idx in range(20)
        ]
        q_desc = "comumalvo"
        expected_size = 12
        empty_allowed = False
    elif score_sign == "zero":
        corpus = [
            PublicItemSim(
                id=1,
                description="raroalvo",
                unit="UNIDADE",
                published_on=date(2026, 5, 10),
                modality=6,
                price=Decimal("10.00"),
            )
        ] + [
            PublicItemSim(
                id=10 + idx,
                description=f"neutro{idx:02d}",
                unit="UNIDADE",
                published_on=date(2026, 5, 10),
                modality=6,
                price=Decimal("10.00"),
            )
            for idx in range(12)
        ]
        q_desc = "raroalvo"
        expected_size = 14
        empty_allowed = True
    else:
        terms = ("t0", "t1", "t2", "t3", "t4", "t5")
        combos = list(itertools.combinations(terms, 4))
        t0_combos = [c for c in combos if "t0" in c]
        other_combos = [c for c in combos if "t0" not in c]
        corpus = [
            PublicItemSim(
                id=idx + 1,
                description=" ".join(c),
                unit="UNIDADE",
                published_on=date(2026, 5, 10),
                modality=6,
                price=Decimal("10.00"),
            )
            for idx, c in enumerate(t0_combos + other_combos)
        ]
        q_desc = "t0"
        expected_size = 10
        empty_allowed = False

    corpus.extend(
        [
            PublicItemSim(
                id=9001,
                description="",
                unit="UNIDADE",
                published_on=date(2026, 5, 10),
                modality=6,
                price=Decimal("10.00"),
            ),
            PublicItemSim(
                id=9002,
                description="",
                unit="UNIDADE",
                published_on=date(2026, 5, 10),
                modality=6,
                price=Decimal("10.00"),
            ),
        ]
    )
    queries = [
        {
            "item_id": "rep_sign_1",
            "description": q_desc,
            "unit": "UNIDADE",
            "survey_date": survey_day,
            "chosen_prices": [Decimal("10.00")],
            "ground_truth": {1},
        }
    ]
    run_res, key = _run_bm25_complement_case(
        tmp_path,
        corpus=corpus,
        queries=queries,
        monkeypatch=monkeypatch,
        threshold=2,
    )
    run_bg = run_res["r1_top10_ties"]["methods"]["bm25"]["rep_sign_1"]["boundary_group"]
    exp_bg = key["items"]["rep_sign_1"]["methods"]["bm25"]["boundary_group"]
    assert run_bg["kind"] == "complement"
    assert exp_bg["start_pos"] == run_bg["start_pos"]
    assert exp_bg["end_pos"] == run_bg["end_pos"]
    assert exp_bg["slots"] == run_bg["slots"]
    assert exp_bg["size"] == run_bg["size"] == expected_size
    if not empty_allowed:
        assert all(rec["desc_index"] != -1 for rec in exp_bg["sampled_records"])


def test_export_judgment_pool_order_and_sample_streams_independent(tmp_path: Path):
    from evaluation.battery.judgment_pool import export_judgment_pool

    survey_day = date(2026, 6, 1)
    corpus = [
        PublicItemSim(
            id=idx + 1,
            description=f"produtoalpha termo{idx:02d}",
            unit="UNIDADE",
            published_on=date(2026, 5, 10),
            modality=6,
            price=Decimal("10.00"),
        )
        for idx in range(12)
    ]
    queries = [
        {
            "item_id": f"rep_stream_{idx + 1}",
            "description": f"produtoalpha termo{idx:02d}",
            "unit": "UNIDADE",
            "survey_date": survey_day,
            "chosen_prices": [Decimal("10.00")],
            "ground_truth": {idx + 1},
        }
        for idx in range(12)
    ]
    paths = build_synthetic_battery(
        corpus, queries, tmp_path / "battery", embedder=KeywordAxisEmbedder()
    )
    run_res = run_national_r1(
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
        split_hash="hash-streams",
        finalist="e5",
        synthetic=True,
        top_n=20,
        seed=42,
        length_tokenizer=WhitespaceSpecialTokenizer(),
        skip_r2=True,
    )
    run_file = tmp_path / "run_streams.json"
    run_file.write_text(json.dumps(run_res), encoding="utf-8")
    gt_by_item = {q["item_id"]: set(q["ground_truth"]) for q in queries}

    def _run_export(tag: str, order_seed: int, sample_seed: int):
        out_dir = tmp_path / f"pairs_{tag}"
        k_dir = tmp_path / f"key_{tag}"
        export_judgment_pool(
            run_output_path=run_file,
            descriptions_path=paths["descriptions"],
            items_index_path=paths["items_index"],
            queries_path=paths["queries"],
            output_dir=out_dir,
            key_dir=k_dir,
            ground_truth_by_item=gt_by_item,
            order_seed=order_seed,
            sample_seed=sample_seed,
            sample_min_pairs=4,
        )
        pares = json.loads((out_dir / "pares.json").read_text(encoding="utf-8"))
        key = json.loads((k_dir / "chave-nao-abrir.json").read_text(encoding="utf-8"))
        display_order = list(dict.fromkeys(key["pairs"][p["par"]]["item_id"] for p in pares))
        return display_order, key["sample"]["item_ids"]

    order_same, sample_same = _run_export("same", order_seed=42, sample_seed=42)
    assert sample_same != order_same[: len(sample_same)]

    order_a, sample_a = _run_export("a", order_seed=101, sample_seed=42)
    order_b, sample_b = _run_export("b", order_seed=202, sample_seed=42)
    assert order_a != order_b
    assert sample_a == sample_b


def test_export_judgment_pool_separates_key_dir_and_refuses_overlap(tmp_path: Path):
    from evaluation.battery.judgment_pool import export_judgment_pool

    _corpus, queries, paths, run_res = _build_boundary_fixture(tmp_path, num_tied_material=12)
    run_file = tmp_path / "run_n2.json"
    run_file.write_text(json.dumps(run_res), encoding="utf-8")
    gt_by_item = {q["item_id"]: set(q["ground_truth"]) for q in queries}

    pairs_dir = tmp_path / "judge_folder"
    export_judgment_pool(
        run_output_path=run_file,
        descriptions_path=paths["descriptions"],
        items_index_path=paths["items_index"],
        queries_path=paths["queries"],
        output_dir=pairs_dir,
        ground_truth_by_item=gt_by_item,
        sample_min_pairs=10,
    )
    assert (pairs_dir / "pares.json").is_file()
    assert not (pairs_dir / "chave-nao-abrir.json").exists()
    assert (tmp_path / "judge_folder_chave" / "chave-nao-abrir.json").is_file()

    # Refuses equal folder
    with pytest.raises(ValueError, match="key_dir|separate"):
        export_judgment_pool(
            run_output_path=run_file,
            descriptions_path=paths["descriptions"],
            items_index_path=paths["items_index"],
            queries_path=paths["queries"],
            output_dir=pairs_dir,
            key_dir=pairs_dir,
            ground_truth_by_item=gt_by_item,
        )

    # Refuses nested subfolder inside pairs folder
    with pytest.raises(ValueError, match="key_dir|separate"):
        export_judgment_pool(
            run_output_path=run_file,
            descriptions_path=paths["descriptions"],
            items_index_path=paths["items_index"],
            queries_path=paths["queries"],
            output_dir=pairs_dir,
            key_dir=pairs_dir / "sub",
            ground_truth_by_item=gt_by_item,
        )

    # CLI refuses equal and nested --key-dir
    with patch(
        "evaluation.management.commands.export_judgment_pool._resolve_ground_truth_for_items",
        autospec=True,
        return_value=gt_by_item,
    ):
        with pytest.raises(CommandError, match="key_dir|separate"):
            call_command(
                "export_judgment_pool",
                run_output=str(run_file),
                eval_dir=str(tmp_path),
                descriptions=str(paths["descriptions"]),
                items_index=str(paths["items_index"]),
                queries=str(paths["queries"]),
                output_dir=str(pairs_dir),
                key_dir=str(pairs_dir),
            )
        with pytest.raises(CommandError, match="key_dir|separate"):
            call_command(
                "export_judgment_pool",
                run_output=str(run_file),
                eval_dir=str(tmp_path),
                descriptions=str(paths["descriptions"]),
                items_index=str(paths["items_index"]),
                queries=str(paths["queries"]),
                output_dir=str(pairs_dir),
                key_dir=str(pairs_dir / "nested"),
            )


def test_export_judgment_pool_refuses_rehearsal_on_measurement_split(tmp_path: Path):
    from evaluation.battery.judgment_pool import export_judgment_pool

    _corpus, queries, paths, run_res = _build_boundary_fixture(tmp_path, num_tied_material=12)
    assert run_res["split"] == "measurement"
    run_file = tmp_path / "measurement_run.json"
    run_file.write_text(json.dumps(run_res), encoding="utf-8")
    gt_by_item = {q["item_id"]: set(q["ground_truth"]) for q in queries}

    with pytest.raises(ValueError, match="measurement"):
        export_judgment_pool(
            run_output_path=run_file,
            descriptions_path=paths["descriptions"],
            items_index_path=paths["items_index"],
            queries_path=paths["queries"],
            output_dir=tmp_path / "reh_out",
            key_dir=tmp_path / "reh_key",
            ground_truth_by_item=gt_by_item,
            rehearsal=True,
        )

    with (
        patch(
            "evaluation.management.commands.export_judgment_pool._resolve_ground_truth_for_items",
            autospec=True,
            return_value=gt_by_item,
        ),
        pytest.raises(CommandError, match="measurement"),
    ):
        call_command(
            "export_judgment_pool",
            run_output=str(run_file),
            eval_dir=str(tmp_path),
            descriptions=str(paths["descriptions"]),
            items_index=str(paths["items_index"]),
            queries=str(paths["queries"]),
            rehearsal=True,
        )
