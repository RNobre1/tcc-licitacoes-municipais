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

    e5_tie = ties["methods"]["e5"]["rep_1_1"]
    assert e5_tie["boundary_group"] is not None
    assert e5_tie["boundary_group"]["kind"] == "include"
    assert e5_tie["boundary_group"]["start_pos"] == 3
    assert e5_tie["boundary_group"]["end_pos"] == 10
    assert e5_tie["boundary_group"]["slots"] == 8

    # Reconstruct slots sum == 10 and boundary_group ends at pos 10
    for method in ("bm25", "e5"):
        for qid in ("rep_1_1", "rep_1_2", "rep_1_3"):
            entry = ties["methods"][method][qid]
            full_total = sum(fg["size"] for fg in entry["full_groups"])
            slots = entry["boundary_group"]["slots"] if entry["boundary_group"] else 0
            if entry["boundary_group"] is not None:
                assert entry["boundary_group"]["end_pos"] == 10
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
    from evaluation.battery.judgment_pool import RNG_SCHEME

    assert key["provenance"]["rng_scheme"] == RNG_SCHEME
    assert (
        key["provenance"]["rng_scheme"]
        == "np.random.SeedSequence(seed).spawn(3)[boundary=0, order=1, sample=2]"
        ".generate_state(4, uint32) -> random.Random(int.from_bytes(..., 'little'))"
    )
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


def test_export_judgment_pool_shuffles_candidates_within_item_and_sample_items(tmp_path: Path):
    """P15 (per-item candidate shuffling) and P14 (sample_seed shuffles sample items)."""
    from evaluation.battery.judgment_page import compute_pairs_sha256
    from evaluation.battery.judgment_pool import export_judgment_pool

    survey_day = date(2026, 6, 1)
    # 6 distinct items, each querying a shared term so each item gets >= 10 distinct candidates
    corpus = [
        PublicItemSim(
            id=idx + 1,
            description=f"itemcomum termo{idx:02d}",
            unit="UNIDADE",
            published_on=date(2026, 5, 10),
            modality=6,
            price=Decimal("10.00"),
        )
        for idx in range(12)
    ]
    queries = [
        {
            "item_id": f"rep_cand_{idx + 1}",
            "description": f"itemcomum termo{idx:02d}",
            "unit": "UNIDADE",
            "survey_date": survey_day,
            "chosen_prices": [Decimal("10.00")],
            "ground_truth": {idx + 1},
        }
        for idx in range(6)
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
        split_hash="hash-p15-p14",
        finalist="e5",
        synthetic=True,
        top_n=20,
        seed=42,
        length_tokenizer=WhitespaceSpecialTokenizer(),
        skip_r2=True,
    )
    run_file = tmp_path / "run_p15_p14.json"
    run_file.write_text(json.dumps(run_res), encoding="utf-8")
    gt_by_item = {q["item_id"]: set(q["ground_truth"]) for q in queries}

    def _export(tag: str, order_seed: int, sample_seed: int):
        out_dir = tmp_path / f"out_{tag}"
        k_dir = tmp_path / f"key_{tag}"
        export_judgment_pool(
            run_output_path=run_file,
            descriptions_path=paths["descriptions"],
            items_index_path=paths["items_index"],
            queries_path=paths["queries"],
            output_dir=out_dir,
            key_dir=k_dir,
            ground_truth_by_item=gt_by_item,
            boundary_cap=20,
            boundary_seed=42,
            order_seed=order_seed,
            sample_seed=sample_seed,
            sample_min_pairs=25,
        )
        pares = json.loads((out_dir / "pares.json").read_text(encoding="utf-8"))
        amostra = json.loads((out_dir / "pares-amostra.json").read_text(encoding="utf-8"))
        key = json.loads((k_dir / "chave-nao-abrir.json").read_text(encoding="utf-8"))
        cand_orders: dict[str, list[int]] = {}
        for p_row in pares:
            meta = key["pairs"][p_row["par"]]
            cand_orders.setdefault(meta["item_id"], []).append(meta["desc_index"])
        assert key["provenance"]["pares_sha256"] == compute_pairs_sha256(pares)
        assert key["provenance"]["pares_amostra_sha256"] == compute_pairs_sha256(amostra)
        return cand_orders, key["sample"]["item_ids"], pares, amostra

    cands_101, _s_101, _p_101, _a_101 = _export("o101", order_seed=101, sample_seed=42)
    cands_101_dup, _s_101_dup, _p_101_dup, _a_101_dup = _export(
        "o101_dup", order_seed=101, sample_seed=42
    )
    cands_202, _s_202, _p_202, _a_202 = _export("o202", order_seed=202, sample_seed=42)

    assert len(cands_101["rep_cand_1"]) >= 8
    assert cands_101 == cands_101_dup
    assert cands_101["rep_cand_1"] != sorted(cands_101["rep_cand_1"])
    assert cands_101["rep_cand_1"] != cands_202["rep_cand_1"]

    # P14: changing sample_seed changes sample selection while keeping pares.json identical
    c_sa, samp_a, pares_a, amostra_a = _export("s101", order_seed=42, sample_seed=101)
    c_sb, samp_b, pares_b, amostra_b = _export("s202", order_seed=42, sample_seed=202)
    assert c_sa == c_sb
    assert pares_a == pares_b
    assert samp_a != samp_b
    assert amostra_a != amostra_b


def test_spawn_rng_golden_values():
    """Pin exact SeedSequence -> generate_state(4, uint32) -> random.Random golden draws."""
    from evaluation.battery.judgment_pool import _spawn_rng

    assert [_spawn_rng(42, stream_index=i, num_streams=3).random() for i in range(3)] == [
        0.251277700124525,
        0.9954951807212579,
        0.4923216351175639,
    ]


def test_export_judgment_pool_spawns_distinct_stream_indices_when_all_seeds_equal(tmp_path: Path):
    """P01/P02/P03: stream_index {0,1,2} differ even when boundary/order/sample seeds match."""
    from evaluation.battery import judgment_pool as jp

    survey_day = date(2026, 6, 1)
    # 12 queries + 25 tied descriptions so boundary (cap=5), order, and sample all exercise RNG
    corpus = [
        PublicItemSim(
            id=idx + 1,
            description=f"fluxounico grp{(idx % 2):01d} item{idx:02d}",
            unit="UNIDADE",
            published_on=date(2026, 5, 10),
            modality=6,
            price=Decimal("10.00"),
        )
        for idx in range(25)
    ]
    queries = [
        {
            "item_id": f"rep_s_{idx + 1:02d}",
            "description": f"fluxounico grp{(idx % 2):01d}",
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
        split_hash="hash-streams-equal",
        finalist="e5",
        synthetic=True,
        top_n=20,
        seed=42,
        length_tokenizer=WhitespaceSpecialTokenizer(),
        skip_r2=True,
    )
    run_file = tmp_path / "run_streams_eq.json"
    run_file.write_text(json.dumps(run_res), encoding="utf-8")
    gt_by_item = {q["item_id"]: set(q["ground_truth"]) for q in queries}

    spawn_calls: list[tuple[int, int, int]] = []
    orig_spawn = jp._spawn_rng

    def _spy_spawn(seed: int, *, stream_index: int, num_streams: int = 3):
        spawn_calls.append((seed, stream_index, num_streams))
        return orig_spawn(seed, stream_index=stream_index, num_streams=num_streams)

    out_dir = tmp_path / "pairs_eq"
    k_dir = tmp_path / "key_eq"
    with patch.object(jp, "_spawn_rng", side_effect=_spy_spawn):
        jp.export_judgment_pool(
            run_output_path=run_file,
            descriptions_path=paths["descriptions"],
            items_index_path=paths["items_index"],
            queries_path=paths["queries"],
            output_dir=out_dir,
            key_dir=k_dir,
            ground_truth_by_item=gt_by_item,
            boundary_cap=5,
            boundary_seed=42,
            order_seed=42,
            sample_seed=42,
            sample_min_pairs=20,
        )

    assert len(spawn_calls) == 3
    assert set(spawn_calls) == {
        (42, jp.RNG_STREAM_BOUNDARY, jp.RNG_NUM_STREAMS),
        (42, jp.RNG_STREAM_ORDER, jp.RNG_NUM_STREAMS),
        (42, jp.RNG_STREAM_SAMPLE, jp.RNG_NUM_STREAMS),
    }

    distinct_calls: list[tuple[int, int, int]] = []

    def _spy_distinct(seed: int, *, stream_index: int, num_streams: int = jp.RNG_NUM_STREAMS):
        distinct_calls.append((seed, stream_index, num_streams))
        return orig_spawn(seed, stream_index=stream_index, num_streams=num_streams)

    with patch.object(jp, "_spawn_rng", side_effect=_spy_distinct):
        jp.export_judgment_pool(
            run_output_path=run_file,
            descriptions_path=paths["descriptions"],
            items_index_path=paths["items_index"],
            queries_path=paths["queries"],
            output_dir=tmp_path / "pairs_map",
            key_dir=tmp_path / "key_map",
            ground_truth_by_item=gt_by_item,
            boundary_cap=5,
            boundary_seed=101,
            order_seed=202,
            sample_seed=303,
            sample_min_pairs=20,
        )
    assert {seed: idx for seed, idx, _n in distinct_calls} == {
        101: jp.RNG_STREAM_BOUNDARY,
        202: jp.RNG_STREAM_ORDER,
        303: jp.RNG_STREAM_SAMPLE,
    }

    pares = json.loads((out_dir / "pares.json").read_text(encoding="utf-8"))
    key = json.loads((k_dir / "chave-nao-abrir.json").read_text(encoding="utf-8"))

    # Verify exact stream correspondence behaviorally: order != sample when all seeds are 42,
    # and draws match SeedSequence(42).spawn(3)[0/1/2] respectively.
    exp_order_items = sorted(q["item_id"] for q in queries)
    orig_spawn(42, stream_index=1, num_streams=3).shuffle(exp_order_items)
    actual_order_items = list(dict.fromkeys(key["pairs"][p["par"]]["item_id"] for p in pares))
    assert actual_order_items == exp_order_items

    exp_sample_items = sorted(q["item_id"] for q in queries)
    orig_spawn(42, stream_index=2, num_streams=3).shuffle(exp_sample_items)
    assert key["sample"]["item_ids"] == exp_sample_items[: len(key["sample"]["item_ids"])]
    assert key["sample"]["item_ids"] != actual_order_items[: len(key["sample"]["item_ids"])]

    # Boundary draw matches stream_index=0 and differs from stream_index=1 and stream_index=2
    import numpy as np

    with np.load(paths["items_index"], allow_pickle=False) as npz:
        all_item_ids = npz["item_id"]
        all_desc_idx = npz["description_index"]
    raw_bg = run_res["r1_top10_ties"]["methods"]["e5"]["rep_s_01"]["boundary_group"]
    assert raw_bg["kind"] == "include"
    bg_rec_ids = all_item_ids[np.isin(all_desc_idx, raw_bg["desc_indices"])]

    bg = key["items"]["rep_s_01"]["methods"]["e5"]["boundary_group"]
    bg_size = bg["size"]
    assert int(bg_rec_ids.size) == bg_size
    pos0 = sorted(orig_spawn(42, stream_index=0, num_streams=3).sample(range(bg_size), 5))
    pos1 = sorted(orig_spawn(42, stream_index=1, num_streams=3).sample(range(bg_size), 5))
    pos2 = sorted(orig_spawn(42, stream_index=2, num_streams=3).sample(range(bg_size), 5))
    assert pos0 != pos1 and pos0 != pos2 and pos1 != pos2
    actual_rids = [rec["record_id"] for rec in bg["sampled_records"]]
    assert bg["sampled"] is True
    assert actual_rids == [int(bg_rec_ids[p]) for p in pos0]
    assert actual_rids != [int(bg_rec_ids[p]) for p in pos1]
    assert actual_rids != [int(bg_rec_ids[p]) for p in pos2]


def test_export_judgment_pool_refuses_preexisting_key_in_output_dir(tmp_path: Path):
    """P06: refuse export if chave-nao-abrir.json already exists anywhere inside output_dir."""
    from evaluation.battery.judgment_pool import export_judgment_pool

    _corpus, queries, paths, run_res = _build_boundary_fixture(tmp_path, num_tied_material=12)
    run_file = tmp_path / "run_p06.json"
    run_file.write_text(json.dumps(run_res), encoding="utf-8")
    gt_by_item = {q["item_id"]: set(q["ground_truth"]) for q in queries}

    pairs_dir = tmp_path / "pairs_with_key"
    pairs_dir.mkdir()
    direct_key = pairs_dir / "chave-nao-abrir.json"
    direct_key.write_text("{}", encoding="utf-8")

    with pytest.raises(ValueError, match="already exists inside it"):
        export_judgment_pool(
            run_output_path=run_file,
            descriptions_path=paths["descriptions"],
            items_index_path=paths["items_index"],
            queries_path=paths["queries"],
            output_dir=pairs_dir,
            key_dir=tmp_path / "separate_key_dir",
            ground_truth_by_item=gt_by_item,
        )

    # Also refuses nested chave-nao-abrir.json inside output_dir
    direct_key.unlink()
    nested = pairs_dir / "old_run"
    nested.mkdir()
    (nested / "chave-nao-abrir.json").write_text("{}", encoding="utf-8")
    with pytest.raises(ValueError, match="already exists inside it"):
        export_judgment_pool(
            run_output_path=run_file,
            descriptions_path=paths["descriptions"],
            items_index_path=paths["items_index"],
            queries_path=paths["queries"],
            output_dir=pairs_dir,
            key_dir=tmp_path / "separate_key_dir",
            ground_truth_by_item=gt_by_item,
        )


def test_export_judgment_pool_boundary_size_guard_and_exact_cap_sample_edges(tmp_path: Path):
    """P11 (size guard), P12 (size <= cap), P13 (sampled_count >= sample_min_pairs)."""
    from evaluation.battery.judgment_pool import export_judgment_pool

    survey_day = date(2026, 6, 1)
    # 12 tied documents on one topic and 4 identical queries (boundary_group size=12, slots=10).
    corpus = [
        PublicItemSim(
            id=idx + 1,
            description=f"blocotopico d{idx:02d}",
            unit="UNIDADE",
            published_on=date(2026, 5, 10),
            modality=6,
            price=Decimal("10.00"),
        )
        for idx in range(12)
    ]
    queries = [
        {
            "item_id": f"rep_edge_{idx + 1}",
            "description": "blocotopico",
            "unit": "UNIDADE",
            "survey_date": survey_day,
            "chosen_prices": [Decimal("10.00")],
            "ground_truth": {1},
        }
        for idx in range(4)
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
        split_hash="hash-p11-p12-p13",
        finalist="e5",
        synthetic=True,
        top_n=20,
        seed=42,
        length_tokenizer=WhitespaceSpecialTokenizer(),
        skip_r2=True,
    )
    run_file = tmp_path / "run_edges.json"
    run_file.write_text(json.dumps(run_res), encoding="utf-8")
    gt_by_item = {q["item_id"]: set(q["ground_truth"]) for q in queries}

    # P11: boundary group size mismatch raises both above and below actual count
    for delta in (-1, +1):
        tampered = json.loads(json.dumps(run_res))
        tampered["r1_top10_ties"]["methods"]["e5"]["rep_edge_1"]["boundary_group"]["size"] += delta
        bad_run = tmp_path / f"run_bad_{delta}.json"
        bad_run.write_text(json.dumps(tampered), encoding="utf-8")
        with pytest.raises(ValueError, match="Boundary group size mismatch"):
            export_judgment_pool(
                run_output_path=bad_run,
                descriptions_path=paths["descriptions"],
                items_index_path=paths["items_index"],
                queries_path=paths["queries"],
                output_dir=tmp_path / f"bad_out_{delta}",
                key_dir=tmp_path / f"bad_key_{delta}",
                ground_truth_by_item=gt_by_item,
            )

    # P12: exact boundary_cap == 12 (boundary size == 12) -> sampled=False; cap=11 -> sampled=True
    agg_eq = export_judgment_pool(
        run_output_path=run_file,
        descriptions_path=paths["descriptions"],
        items_index_path=paths["items_index"],
        queries_path=paths["queries"],
        output_dir=tmp_path / "out_cap12",
        key_dir=tmp_path / "key_cap12",
        ground_truth_by_item=gt_by_item,
        boundary_cap=12,
        sample_min_pairs=0,
    )
    key_cap12 = json.loads(
        (tmp_path / "key_cap12" / "chave-nao-abrir.json").read_text(encoding="utf-8")
    )
    assert agg_eq["boundary_groups_sampled"] == 0
    assert key_cap12["items"]["rep_edge_1"]["methods"]["e5"]["boundary_group"]["sampled"] is False
    assert (
        len(key_cap12["items"]["rep_edge_1"]["methods"]["e5"]["boundary_group"]["sampled_records"])
        == 12
    )

    agg_lt = export_judgment_pool(
        run_output_path=run_file,
        descriptions_path=paths["descriptions"],
        items_index_path=paths["items_index"],
        queries_path=paths["queries"],
        output_dir=tmp_path / "out_cap11",
        key_dir=tmp_path / "key_cap11",
        ground_truth_by_item=gt_by_item,
        boundary_cap=11,
        sample_min_pairs=0,
    )
    key_cap11 = json.loads(
        (tmp_path / "key_cap11" / "chave-nao-abrir.json").read_text(encoding="utf-8")
    )
    assert agg_lt["boundary_groups_sampled"] > 0
    assert key_cap11["items"]["rep_edge_1"]["methods"]["e5"]["boundary_group"]["sampled"] is True
    assert (
        len(key_cap11["items"]["rep_edge_1"]["methods"]["e5"]["boundary_group"]["sampled_records"])
        == 11
    )

    # P13: every item has 12 pairs -> sample_min_pairs=24 stops at exact 2 items (24 pairs),
    # whereas sample_min_pairs=25 must continue to 3 items (36 pairs).
    agg_s24 = export_judgment_pool(
        run_output_path=run_file,
        descriptions_path=paths["descriptions"],
        items_index_path=paths["items_index"],
        queries_path=paths["queries"],
        output_dir=tmp_path / "out_s24",
        key_dir=tmp_path / "key_s24",
        ground_truth_by_item=gt_by_item,
        boundary_cap=12,
        sample_min_pairs=24,
    )
    assert agg_s24["sample_items_count"] == 2
    assert agg_s24["sample_pairs_count"] == 24

    agg_s25 = export_judgment_pool(
        run_output_path=run_file,
        descriptions_path=paths["descriptions"],
        items_index_path=paths["items_index"],
        queries_path=paths["queries"],
        output_dir=tmp_path / "out_s25",
        key_dir=tmp_path / "key_s25",
        ground_truth_by_item=gt_by_item,
        boundary_cap=12,
        sample_min_pairs=25,
    )
    assert agg_s25["sample_items_count"] == 3
    assert agg_s25["sample_pairs_count"] == 36


def test_r1_top10_ties_boundaries_pos10_pos11_threshold_and_bm25_zero_edge(tmp_path: Path):
    """N10 (start pos 11), N03 (end pos 10), N04 (1000 vs 1001), N08 (BM25 zero pos 10)."""
    import numpy as np

    from evaluation.battery.national import (
        _LARGE_TIE_GROUP_DESC_THRESHOLD,
        _record_top10_scored_group,
    )

    # Direct N10: offset=10 (starts at pos 11) -> ignored, NO boundary_group with slots=0
    ties_n10: dict[str, object] = {"full_groups": [], "boundary_group": None}
    counts_small = np.ones(15, dtype=np.int32)
    _record_top10_scored_group(
        ties_n10,
        offset=10,
        group_size=4,
        group_descs=[10, 11, 12, 13],
        desc_counts=counts_small,
        empty_count=0,
    )
    assert ties_n10["full_groups"] == []
    assert ties_n10["boundary_group"] is None

    # Direct N03: offset=4, group_size=6 (ends exactly at pos 10) -> full_groups, NOT boundary_group
    ties_n03: dict[str, object] = {"full_groups": [], "boundary_group": None}
    _record_top10_scored_group(
        ties_n03,
        offset=4,
        group_size=6,
        group_descs=[4, 5, 6, 7, 8, 9],
        desc_counts=counts_small,
        empty_count=0,
    )
    assert ties_n03["boundary_group"] is None
    assert ties_n03["full_groups"] == [
        {
            "start_pos": 5,
            "end_pos": 10,
            "size": 6,
            "descriptions": [{"desc_index": d, "count": 1} for d in range(4, 10)],
        }
    ]

    # Direct N04: active_descs == _LARGE_TIE_GROUP_DESC_THRESHOLD (1000) -> kind=include,
    # active_descs == _LARGE_TIE_GROUP_DESC_THRESHOLD + 1 (1001) -> kind=complement
    total_descs = _LARGE_TIE_GROUP_DESC_THRESHOLD + 5
    counts_large = np.ones(total_descs, dtype=np.int32)

    ties_1000: dict[str, object] = {"full_groups": [], "boundary_group": None}
    _record_top10_scored_group(
        ties_1000,
        offset=0,
        group_size=_LARGE_TIE_GROUP_DESC_THRESHOLD,
        group_descs=list(range(_LARGE_TIE_GROUP_DESC_THRESHOLD)),
        desc_counts=counts_large,
        empty_count=0,
    )
    assert ties_1000["boundary_group"]["kind"] == "include"
    assert ties_1000["boundary_group"]["start_pos"] == 1
    assert ties_1000["boundary_group"]["end_pos"] == 10
    assert ties_1000["boundary_group"]["slots"] == 10

    ties_1001: dict[str, object] = {"full_groups": [], "boundary_group": None}
    _record_top10_scored_group(
        ties_1001,
        offset=0,
        group_size=_LARGE_TIE_GROUP_DESC_THRESHOLD + 1,
        group_descs=list(range(_LARGE_TIE_GROUP_DESC_THRESHOLD + 1)),
        desc_counts=counts_large,
        empty_count=0,
    )
    assert ties_1001["boundary_group"]["kind"] == "complement"
    assert ties_1001["boundary_group"]["start_pos"] == 1
    assert ties_1001["boundary_group"]["end_pos"] == 10
    assert ties_1001["boundary_group"]["slots"] == 10

    # End-to-end N10 + N03 + N08 via run_national_r1:
    # Query has exact-match group of 4 ("alfa beta gama"), secondary match group of 6 ("alfa beta"),
    # and trailing group starting at pos 11 ("alfa") + filler items (zero BM25 score).
    survey_day = date(2026, 6, 1)
    corpus_pos10 = (
        [
            PublicItemSim(
                id=1 + i,
                description=f"alfa beta gama ex{i}",
                unit="UNIDADE",
                published_on=date(2026, 5, 10),
                modality=6,
                price=Decimal("10.00"),
            )
            for i in range(4)
        ]
        + [
            PublicItemSim(
                id=10 + i,
                description=f"alfa beta sec{i}",
                unit="UNIDADE",
                published_on=date(2026, 5, 10),
                modality=6,
                price=Decimal("10.00"),
            )
            for i in range(6)
        ]
        + [
            PublicItemSim(
                id=20 + i,
                description=f"alfa ter{i}",
                unit="UNIDADE",
                published_on=date(2026, 5, 10),
                modality=6,
                price=Decimal("10.00"),
            )
            for i in range(5)
        ]
    )
    q_pos10 = [
        {
            "item_id": "rep_pos10",
            "description": "alfa beta gama",
            "unit": "UNIDADE",
            "survey_date": survey_day,
            "chosen_prices": [Decimal("10.00")],
            "ground_truth": {1},
        }
    ]

    class _ThreeTierEmbedder:
        name = "three-tier"
        revision = "v1"
        dimension = 3

        def embed_queries(self, texts):
            norm = (1.0**2 + 0.5**2 + 0.25**2) ** 0.5
            vec = [1.0 / norm, 0.5 / norm, 0.25 / norm]
            return [vec for _ in texts]

        def embed_passages(self, texts):
            out = []
            for t in texts:
                if "gama" in t:
                    out.append([1.0, 0.0, 0.0])
                elif "beta" in t:
                    out.append([0.0, 1.0, 0.0])
                else:
                    out.append([0.0, 0.0, 1.0])
            return out

    paths10 = build_synthetic_battery(
        corpus_pos10, q_pos10, tmp_path / "b_pos10", embedder=_ThreeTierEmbedder()
    )
    run_pos10 = run_national_r1(
        eval_items=q_pos10,
        all_query_items=q_pos10,
        descriptions_path=paths10["descriptions"],
        items_index_path=paths10["items_index"],
        model_dirs={"e5": paths10["corpus_vectors"]},
        query_dirs={"e5": paths10["query_vectors"]},
        empty_dirs={"e5": paths10["empty_vectors"]},
        queries_manifest_path=paths10["queries_manifest"],
        queries_path=paths10["queries"],
        split_name="measurement",
        split_hash="hash-n10-n03",
        finalist="e5",
        synthetic=True,
        top_n=20,
        seed=42,
        length_tokenizer=WhitespaceSpecialTokenizer(),
        skip_r2=True,
    )
    for m_name in ("e5", "bm25"):
        m_ties = run_pos10["r1_top10_ties"]["methods"][m_name]["rep_pos10"]
        assert m_ties["boundary_group"] is None
        assert [fg["end_pos"] for fg in m_ties["full_groups"]][-1] == 10
        assert sum(fg["size"] for fg in m_ties["full_groups"]) == 10

    # End-to-end N08 (BM25 zero-score group ending at exact pos 10 vs crossing to pos 11):
    # 3 docs match "rarissimo", 7 score 0 (corpus=10) -> zero group in full_groups
    corpus_n08_eq = [
        PublicItemSim(
            id=1 + i,
            description=f"rarissimo p{i}",
            unit="UNIDADE",
            published_on=date(2026, 5, 10),
            modality=6,
            price=Decimal("10.00"),
        )
        for i in range(3)
    ] + [
        PublicItemSim(
            id=10 + i,
            description=f"neutroz{i}",
            unit="UNIDADE",
            published_on=date(2026, 5, 10),
            modality=6,
            price=Decimal("10.00"),
        )
        for i in range(7)
    ]
    q_n08 = [
        {
            "item_id": "rep_n08",
            "description": "rarissimo",
            "unit": "UNIDADE",
            "survey_date": survey_day,
            "chosen_prices": [Decimal("10.00")],
            "ground_truth": {1},
        }
    ]
    paths_n08_eq = build_synthetic_battery(
        corpus_n08_eq, q_n08, tmp_path / "b_n08_eq", embedder=KeywordAxisEmbedder()
    )
    run_n08_eq = run_national_r1(
        eval_items=q_n08,
        all_query_items=q_n08,
        descriptions_path=paths_n08_eq["descriptions"],
        items_index_path=paths_n08_eq["items_index"],
        model_dirs={"e5": paths_n08_eq["corpus_vectors"]},
        query_dirs={"e5": paths_n08_eq["query_vectors"]},
        empty_dirs={"e5": paths_n08_eq["empty_vectors"]},
        queries_manifest_path=paths_n08_eq["queries_manifest"],
        queries_path=paths_n08_eq["queries"],
        split_name="measurement",
        split_hash="hash-n08-eq",
        finalist="e5",
        synthetic=True,
        top_n=20,
        seed=42,
        length_tokenizer=WhitespaceSpecialTokenizer(),
        skip_r2=True,
    )
    bm_eq_ties = run_n08_eq["r1_top10_ties"]["methods"]["bm25"]["rep_n08"]
    assert bm_eq_ties["boundary_group"] is None
    assert len(bm_eq_ties["full_groups"]) == 2
    assert bm_eq_ties["full_groups"][1]["start_pos"] == 4
    assert bm_eq_ties["full_groups"][1]["end_pos"] == 10
    assert bm_eq_ties["full_groups"][1]["size"] == 7

    # One more zero-score doc (total 11 -> offset + zero_size == 11) crosses into boundary_group
    corpus_n08_gt = corpus_n08_eq + [
        PublicItemSim(
            id=99,
            description="neutroz7",
            unit="UNIDADE",
            published_on=date(2026, 5, 10),
            modality=6,
            price=Decimal("10.00"),
        )
    ]
    paths_n08_gt = build_synthetic_battery(
        corpus_n08_gt, q_n08, tmp_path / "b_n08_gt", embedder=KeywordAxisEmbedder()
    )
    run_n08_gt = run_national_r1(
        eval_items=q_n08,
        all_query_items=q_n08,
        descriptions_path=paths_n08_gt["descriptions"],
        items_index_path=paths_n08_gt["items_index"],
        model_dirs={"e5": paths_n08_gt["corpus_vectors"]},
        query_dirs={"e5": paths_n08_gt["query_vectors"]},
        empty_dirs={"e5": paths_n08_gt["empty_vectors"]},
        queries_manifest_path=paths_n08_gt["queries_manifest"],
        queries_path=paths_n08_gt["queries"],
        split_name="measurement",
        split_hash="hash-n08-gt",
        finalist="e5",
        synthetic=True,
        top_n=20,
        seed=42,
        length_tokenizer=WhitespaceSpecialTokenizer(),
        skip_r2=True,
    )
    bm_gt_ties = run_n08_gt["r1_top10_ties"]["methods"]["bm25"]["rep_n08"]
    assert bm_gt_ties["boundary_group"] is not None
    assert bm_gt_ties["boundary_group"]["kind"] == "complement"
    assert bm_gt_ties["boundary_group"]["slots"] == 7
    assert bm_gt_ties["boundary_group"]["size"] == 8
