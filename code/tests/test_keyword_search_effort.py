"""Synthetic TDD tests for keyword search effort comparison."""

from __future__ import annotations

import hashlib
import itertools
import json
from datetime import date
from decimal import Decimal
from io import StringIO
from pathlib import Path

import pytest
from django.core.management import CommandError, call_command

from evaluation.battery.keyword_effort import (
    expected_rank_bounds,
    normalize,
    run_keyword_search_effort,
    tokens,
    truncate_groups_at_k,
)
from evaluation.battery.national import run_national_r1
from evaluation.benchmark import (
    PublicItemSim,
    compute_expected_recall_at_k_from_groups,
    verify_split_hash,
)
from evaluation.real_data import load_real_benchmark_items
from ingestion.models import PublicItem
from tests.battery_test_helpers import (
    WhitespaceSpecialTokenizer,
    build_synthetic_battery,
)


def _bruteforce_bounds(groups: list[tuple[int, int]]) -> dict[str, dict[str, float]] | None:
    """Enumerate every within-group permutation and compute exact first/last rank stats."""
    if not any(rel > 0 for _g, rel in groups):
        return None
    group_perms = []
    for g, rel in groups:
        if g == 0:
            group_perms.append([()])
            continue
        labels = [1] * rel + [0] * (g - rel)
        group_perms.append(list(itertools.permutations(labels)))

    first_positions: list[int] = []
    last_positions: list[int] = []
    for combo in itertools.product(*group_perms):
        flat = [bit for part in combo for bit in part]
        rel_pos = [idx + 1 for idx, bit in enumerate(flat) if bit == 1]
        first_positions.append(min(rel_pos))
        last_positions.append(max(rel_pos))

    return {
        "first": {
            "expected": sum(first_positions) / len(first_positions),
            "best": min(first_positions),
            "worst": max(first_positions),
        },
        "last": {
            "expected": sum(last_positions) / len(last_positions),
            "best": min(last_positions),
            "worst": max(last_positions),
        },
    }


def test_expected_rank_bounds_single_and_multiple_groups():
    # Single group (g=5, rel=2): first=(6/3)=2.0 [1..4], last=2*(6/3)=4.0 [2..5]
    assert expected_rank_bounds([(5, 2)]) == {
        "first": {"expected": 2.0, "best": 1, "worst": 4},
        "last": {"expected": 4.0, "best": 2, "worst": 5},
    }

    # Relevant only in first group
    assert expected_rank_bounds([(4, 2), (6, 0), (3, 0)]) == {
        "first": {"expected": 5 / 3, "best": 1, "worst": 3},
        "last": {"expected": 10 / 3, "best": 2, "worst": 4},
    }

    # Relevant only in a later group (offset = 4)
    assert expected_rank_bounds([(4, 0), (5, 2), (3, 0)]) == {
        "first": {"expected": 6.0, "best": 5, "worst": 8},
        "last": {"expected": 8.0, "best": 6, "worst": 9},
    }

    # Several groups with relevant items in group 1 and group 3
    # Group 0: (2, 0), Group 1: (3, 1) offset=2, Group 2: (2, 0), Group 3: (4, 2) offset=7
    bounds = expected_rank_bounds([(2, 0), (3, 1), (2, 0), (4, 2)])
    assert bounds == {
        "first": {"expected": 2 + (3 + 1) / (1 + 1), "best": 3, "worst": 5},
        "last": {"expected": 7 + 2 * (4 + 1) / (2 + 1), "best": 9, "worst": 11},
    }

    # rel == g
    assert expected_rank_bounds([(3, 0), (4, 4), (2, 0)]) == {
        "first": {"expected": 4.0, "best": 4, "worst": 4},
        "last": {"expected": 7.0, "best": 7, "worst": 7},
    }

    # No relevant items -> None
    assert expected_rank_bounds([]) is None
    assert expected_rank_bounds([(5, 0), (3, 0)]) is None
    assert expected_rank_bounds([(0, 0)]) is None

    with pytest.raises(ValueError):
        expected_rank_bounds([(2, 3)])
    with pytest.raises(ValueError):
        expected_rank_bounds([(-1, 0)])


@pytest.mark.parametrize(
    "groups",
    [
        [(4, 1)],
        [(4, 2)],
        [(3, 3)],
        [(2, 0), (4, 2)],
        [(3, 1), (2, 0), (3, 2)],
        [(2, 0), (3, 2), (2, 1)],
        [(1, 0), (2, 2), (2, 0)],
    ],
)
def test_expected_rank_bounds_matches_bruteforce_permutations(groups: list[tuple[int, int]]):
    expected = _bruteforce_bounds(groups)
    actual = expected_rank_bounds(groups)
    assert actual is not None and expected is not None
    assert actual["first"]["best"] == expected["first"]["best"]
    assert actual["first"]["worst"] == expected["first"]["worst"]
    assert actual["first"]["expected"] == pytest.approx(expected["first"]["expected"])
    assert actual["last"]["best"] == expected["last"]["best"]
    assert actual["last"]["worst"] == expected["last"]["worst"]
    assert actual["last"]["expected"] == pytest.approx(expected["last"]["expected"])


def test_exact_search_formulas_against_bruteforce_enumeration():
    for n_matches, rel_matches, total_rel in [
        (4, 1, 2),
        (5, 2, 3),
        (6, 3, 5),
        (3, 3, 3),
        (7, 2, 4),
    ]:
        labels = [1] * rel_matches + [0] * (n_matches - rel_matches)
        perms = list(itertools.permutations(labels))
        first_pos = []
        last_pos = []
        r10_vals = []
        k = min(10, n_matches)
        for p in perms:
            hits = [idx + 1 for idx, bit in enumerate(p) if bit == 1]
            first_pos.append(min(hits))
            last_pos.append(max(hits))
            r10_vals.append(sum(p[:k]) / total_rel)

        bounds = expected_rank_bounds([(n_matches, rel_matches)])
        assert bounds is not None
        assert bounds["first"]["expected"] == pytest.approx(sum(first_pos) / len(first_pos))
        assert bounds["first"]["best"] == min(first_pos)
        assert bounds["first"]["worst"] == max(first_pos)
        assert bounds["last"]["expected"] == pytest.approx(sum(last_pos) / len(last_pos))
        assert bounds["last"]["best"] == min(last_pos)
        assert bounds["last"]["worst"] == max(last_pos)

        formula_r10 = rel_matches * min(10, n_matches) / n_matches / total_rel
        assert formula_r10 == pytest.approx(sum(r10_vals) / len(r10_vals))
        assert compute_expected_recall_at_k_from_groups(
            [(n_matches, rel_matches)], total_rel, k=10
        ) == pytest.approx(formula_r10)


def test_normalize_and_tokens():
    assert normalize("Ação/Café Nº 1_TESTE") == "acao/cafe no 1_teste"
    assert normalize("Caneta Esferográfica AZUL") == "caneta esferografica azul"
    assert normalize("Straße") == "strasse"
    assert normalize("") == ""

    assert tokens("Ação/Café Nº 1_TESTE") == ["acao", "cafe", "no", "1", "teste"]
    assert tokens("caneta_azul-0.5mm/preta") == ["caneta", "azul", "0", "5mm", "preta"]
    assert tokens("Papel A4 75g/m²") == ["papel", "a4", "75g", "m2"]
    assert tokens("") == []
    assert tokens("   ---___...///  ") == []


def test_matching_semantics_blind_to_ground_truth_and_cq_restriction(tmp_path: Path):
    survey_day = date(2026, 6, 1)
    corpus = [
        # Inside C(q), matches substring "funer" + "munic" (2 items sharing same description!)
        PublicItemSim(
            id=1,
            description="Serviço de Funerária Municipal Padrão",
            unit="SERVICO",
            published_on=date(2026, 5, 1),
            modality=6,
            price=Decimal("500.00"),
        ),
        PublicItemSim(
            id=2,
            description="Serviço de Funerária Municipal Padrão",
            unit="SERVICO",
            published_on=date(2026, 5, 2),
            modality=6,
            price=Decimal("510.00"),
        ),
        # Inside C(q), matches "funer" only (missing "munic") -> should NOT match "funer munic"
        PublicItemSim(
            id=3,
            description="Serviço funerário estadual",
            unit="SERVICO",
            published_on=date(2026, 5, 3),
            modality=6,
            price=Decimal("400.00"),
        ),
        # Inside C(q), empty description -> MUST never match
        PublicItemSim(
            id=4,
            description="",
            unit="SERVICO",
            published_on=date(2026, 5, 4),
            modality=6,
            price=Decimal("100.00"),
        ),
        # Outside C(q): published AFTER survey_day -> MUST NOT match or enter C(q)
        PublicItemSim(
            id=5,
            description="Serviço de Funerária Municipal Padrão",
            unit="SERVICO",
            published_on=date(2026, 6, 2),
            modality=6,
            price=Decimal("520.00"),
        ),
        # Outside C(q): published > 365 days before survey_day
        PublicItemSim(
            id=6,
            description="Serviço de Funerária Municipal Padrão",
            unit="SERVICO",
            published_on=date(2025, 5, 30),
            modality=6,
            price=Decimal("520.00"),
        ),
        # Outside C(q): modality 99 not in ALLOWED_MODALITIES
        PublicItemSim(
            id=7,
            description="Serviço de Funerária Municipal Padrão",
            unit="SERVICO",
            published_on=date(2026, 5, 5),
            modality=99,
            price=Decimal("520.00"),
        ),
        # Extra distinct description in C(q), matches "funer munic"
        PublicItemSim(
            id=8,
            description="Atendimento funerario municipal completo",
            unit="SERVICO",
            published_on=date(2026, 5, 6),
            modality=6,
            price=Decimal("600.00"),
        ),
    ]

    queries_a = [
        {
            "item_id": "q_sub",
            "short_description": "Funer Munic",
            "description": "Funer Munic",
            "unit": "SERVICO",
            "survey_date": survey_day,
            "chosen_prices": [Decimal("500.00")],
            "ground_truth": {1, 5},  # id=5 is outside C(q)! R=2, relevant_in_cq=1
        },
        {
            "item_id": "q_empty",
            "short_description": "---___",
            "description": "---___",
            "unit": "SERVICO",
            "survey_date": survey_day,
            "chosen_prices": [Decimal("100.00")],
            "ground_truth": {4},
        },
    ]
    paths = build_synthetic_battery(corpus, queries_a, tmp_path)

    res_a = run_keyword_search_effort(
        eval_items=queries_a,
        all_query_items=queries_a,
        descriptions_path=paths["descriptions"],
        items_index_path=paths["items_index"],
        model_dirs={"e5": paths["corpus_vectors"]},
        query_dirs={"e5": paths["query_vectors"]},
        empty_dirs={"e5": paths["empty_vectors"]},
        queries_manifest_path=paths["queries_manifest"],
        queries_path=paths["queries"],
        split_name="tuning",
        split_hash="h-match",
        synthetic=True,
    )

    q_sub_exact = res_a["per_item"]["q_sub"]["exact"]["name"]
    # Matches ids 1, 2, 8 (3 items across 2 distinct descriptions). ids 5, 6, 7 are outside C(q).
    assert res_a["per_item"]["q_sub"]["R"] == 2
    assert res_a["per_item"]["q_sub"]["relevant_in_cq"] == 1
    assert q_sub_exact["N"] == 3
    assert q_sub_exact["N_distinct_descriptions"] == 2
    assert q_sub_exact["r"] == 1
    assert q_sub_exact["r_distinct_descriptions"] == 1
    assert q_sub_exact["coverage"] == pytest.approx(0.5)
    assert q_sub_exact["zero_hit"] is False
    assert q_sub_exact["bounds"] == expected_rank_bounds([(3, 1)])
    assert q_sub_exact["expected_recall_at_10"] == pytest.approx(1 * min(10, 3) / 3 / 2)

    # Empty query matches nothing and is counted under empty_query_items
    q_emp_exact = res_a["per_item"]["q_empty"]["exact"]["name"]
    assert q_emp_exact["N"] == 0
    assert q_emp_exact["r"] == 0
    assert q_emp_exact["zero_hit"] is True
    assert q_emp_exact["bounds"] is None
    assert q_emp_exact["expected_recall_at_10"] == 0.0
    assert q_emp_exact["empty_query"] is True
    assert res_a["empty_query_items"] == {"name": 1, "full": 1}

    # Blind to ground truth: replacing ground_truth leaves N and N_distinct_descriptions identical
    queries_b = [
        dict(queries_a[0], ground_truth={3, 4}),
        dict(queries_a[1], ground_truth={1, 2}),
    ]
    res_b = run_keyword_search_effort(
        eval_items=queries_b,
        all_query_items=queries_a,
        descriptions_path=paths["descriptions"],
        items_index_path=paths["items_index"],
        model_dirs={"e5": paths["corpus_vectors"]},
        query_dirs={"e5": paths["query_vectors"]},
        empty_dirs={"e5": paths["empty_vectors"]},
        queries_manifest_path=paths["queries_manifest"],
        queries_path=paths["queries"],
        split_name="tuning",
        split_hash="h-match",
        synthetic=True,
    )
    assert (
        res_b["per_item"]["q_sub"]["exact"]["name"]["N"]
        == res_a["per_item"]["q_sub"]["exact"]["name"]["N"]
    )
    assert (
        res_b["per_item"]["q_sub"]["exact"]["name"]["N_distinct_descriptions"]
        == res_a["per_item"]["q_sub"]["exact"]["name"]["N_distinct_descriptions"]
    )
    assert res_b["per_item"]["q_sub"]["exact"]["name"]["r"] == 0
    assert res_b["per_item"]["q_sub"]["exact"]["name"]["zero_hit"] is True


def test_equal_effort_recall_and_null_handling(tmp_path: Path):
    survey_day = date(2026, 6, 1)
    # 5 items in C(q):
    # - 2 matching "caneta": id=1 ("caneta azul", rel), id=2 ("caneta preta")
    # - 3 unrelated ("caderno" / "papel"): id=3 ("caderno escolar", rel), id=4, id=5
    corpus = [
        PublicItemSim(
            id=1,
            description="caneta azul",
            unit="UNIDADE",
            published_on=date(2026, 5, 10),
            modality=6,
            price=Decimal("2.00"),
        ),
        PublicItemSim(
            id=2,
            description="caneta preta",
            unit="UNIDADE",
            published_on=date(2026, 5, 11),
            modality=6,
            price=Decimal("2.00"),
        ),
        PublicItemSim(
            id=3,
            description="caderno escolar",
            unit="UNIDADE",
            published_on=date(2026, 5, 12),
            modality=6,
            price=Decimal("10.00"),
        ),
        PublicItemSim(
            id=4,
            description="material diverso",
            unit="UNIDADE",
            published_on=date(2026, 5, 13),
            modality=6,
            price=Decimal("5.00"),
        ),
        PublicItemSim(
            id=5,
            description="material diverso",
            unit="UNIDADE",
            published_on=date(2026, 5, 14),
            modality=6,
            price=Decimal("5.00"),
        ),
    ]
    queries = [
        {
            "item_id": "it_has_match",
            "short_description": "caneta",
            "description": "caneta azul",
            "unit": "UNIDADE",
            "survey_date": survey_day,
            "chosen_prices": [Decimal("2.00")],
            "ground_truth": {1, 3},
        },
        {
            "item_id": "it_zero_exact",
            "short_description": "inexistente",
            "description": "caneta",
            "unit": "UNIDADE",
            "survey_date": survey_day,
            "chosen_prices": [Decimal("2.00")],
            "ground_truth": {1},
        },
    ]
    paths = build_synthetic_battery(corpus, queries, tmp_path)
    res = run_keyword_search_effort(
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
        split_hash="h-eq",
        synthetic=True,
    )

    # For it_has_match:
    # - name="caneta" -> N_exact = 2 (ids 1, 2)
    # - full="caneta azul" -> N_exact = 1 (id 1)
    # BM25 for "caneta azul": id=1 scores highest (2 terms), id=2 scores second (1 term),
    # ids 3,4,5 tie at 0.0 -> groups: [(1, 1), (1, 0), (3, 1)].
    bm25_eq_name = res["per_item"]["it_has_match"]["methods"]["bm25"]["recall_at_equal_effort"][
        "name"
    ]
    assert bm25_eq_name == pytest.approx(
        compute_expected_recall_at_k_from_groups([(1, 1), (1, 0), (3, 1)], total_relevant=2, k=2)
    )
    bm25_eq_full = res["per_item"]["it_has_match"]["methods"]["bm25"]["recall_at_equal_effort"][
        "full"
    ]
    assert bm25_eq_full == pytest.approx(0.5)

    # For it_zero_exact:
    # - name="inexistente" -> N_exact = 0 -> recall_at_equal_effort["name"] must be None
    assert (
        res["per_item"]["it_zero_exact"]["methods"]["bm25"]["recall_at_equal_effort"]["name"]
        is None
    )
    assert (
        res["per_item"]["it_zero_exact"]["methods"]["e5"]["recall_at_equal_effort"]["name"] is None
    )
    agg_bm25_name = res["aggregates"]["methods"]["bm25"]["recall_at_equal_effort"]["name"]
    assert agg_bm25_name["null_count"] == 1
    assert agg_bm25_name["mean"] == pytest.approx(bm25_eq_name)


def test_counterproof_passes_on_exact_match_and_aborts_on_mismatch(tmp_path: Path):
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
            id=20,
            description="caneta esferografica",
            unit="UNIDADE",
            published_on=date(2026, 5, 11),
            modality=6,
            price=Decimal("2.50"),
        ),
        PublicItemSim(
            id=21,
            description="",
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
            "short_description": "caderno",
            "description": "caderno escolar",
            "unit": "UNIDADE",
            "survey_date": survey_day,
            "chosen_prices": [Decimal("12.00")],
            "ground_truth": {1, 2},
        },
        {
            "item_id": "rep_1_2",
            "short_description": "caneta",
            "description": "caneta",
            "unit": "UNIDADE",
            "survey_date": survey_day,
            "chosen_prices": [Decimal("2.50")],
            "ground_truth": {20, 21},
        },
    ]
    paths = build_synthetic_battery(corpus, queries, tmp_path / "battery")

    # Sanity check truncate_groups_at_k helper
    assert truncate_groups_at_k([(3, 1), (10, 2), (5, 1)], k=10) == [(3, 1), (10, 2)]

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
        split_hash="h-ref",
        synthetic=True,
        top_n=20,
        bm25_k1=2.0,
        bm25_b=0.75,
        bm25_epsilon=0.25,
        n_bootstrap_resamples=30,
        seed=42,
        length_tokenizer=WhitespaceSpecialTokenizer(),
    )
    ref_path = tmp_path / "ref_r1.json"
    ref_path.write_text(json.dumps(r1_res), encoding="utf-8")

    effort_res = run_keyword_search_effort(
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
        split_hash="h-ref",
        synthetic=True,
        reference_output_path=ref_path,
    )
    cp = effort_res["provenance"]["reference_output"]
    assert cp["passed"] is True
    assert cp["max_abs_diff"] <= 1e-12
    assert set(cp["checked_methods"]) == {"bm25", "e5"}
    assert cp["checked_items"] == 2

    # 1-unit mismatch (perturb rep_1_1 bm25 recall_at_10) must abort before writing output
    bad_ref = json.loads(ref_path.read_text(encoding="utf-8"))
    bad_ref["per_item"]["rep_1_1"]["recall_at_10"]["bm25"] += 1e-6
    bad_ref_path = tmp_path / "bad_ref_r1.json"
    bad_ref_path.write_text(json.dumps(bad_ref), encoding="utf-8")

    with pytest.raises(ValueError, match="Counterproof mismatch"):
        run_keyword_search_effort(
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
            split_hash="h-ref",
            synthetic=True,
            reference_output_path=bad_ref_path,
        )


def _setup_real_loader_fixture(tmp_path: Path):
    """Create minimal DB rows + eval_dir files + synthetic battery for CLI & real_data tests."""
    p1 = PublicItem.objects.create(
        cnpj="11111111000111",
        year=2026,
        purchase_sequence=1,
        item_number=1,
        description="Caneta esferografica azul",
        unit="UNIDADE",
        quantity=Decimal("1"),
        published_on=date(2026, 5, 10),
        modality=6,
        estimated_unit_price=Decimal("2.50"),
        awarded_unit_price=Decimal("2.40"),
    )
    p2 = PublicItem.objects.create(
        cnpj="11111111000111",
        year=2026,
        purchase_sequence=1,
        item_number=2,
        description="Caderno universitario 96 folhas",
        unit="UNIDADE",
        quantity=Decimal("1"),
        published_on=date(2026, 5, 11),
        modality=6,
        estimated_unit_price=Decimal("15.00"),
        awarded_unit_price=Decimal("14.50"),
    )
    p3 = PublicItem.objects.create(
        cnpj="11111111000111",
        year=2026,
        purchase_sequence=1,
        item_number=3,
        description="Material diverso escritorio",
        unit="UNIDADE",
        quantity=Decimal("1"),
        published_on=date(2026, 5, 12),
        modality=6,
        estimated_unit_price=Decimal("5.00"),
        awarded_unit_price=Decimal("5.00"),
    )

    eval_dir = tmp_path / "eval_dir"
    eval_dir.mkdir(parents=True, exist_ok=True)
    tuning_ids = ["repA_1"]
    measurement_ids = ["repA_2"]
    split_hash = hashlib.sha256(
        json.dumps(
            {"tuning_items": tuning_ids, "measurement_items": measurement_ids},
            sort_keys=True,
        ).encode("utf-8")
    ).hexdigest()
    assert verify_split_hash(tuning_ids, measurement_ids, split_hash)
    (eval_dir / "dataset_split.json").write_text(
        json.dumps(
            {
                "tuning_items": tuning_ids,
                "measurement_items": measurement_ids,
                "sha256_hash": split_hash,
            }
        ),
        encoding="utf-8",
    )
    (eval_dir / "ground_truth_resolved.json").write_text(
        json.dumps(
            {
                "resolved_items": {
                    "repA_it1_p1": {
                        "found": True,
                        "cnpj": p1.cnpj,
                        "year": p1.year,
                        "purchase_sequence": p1.purchase_sequence,
                        "item_number": p1.item_number,
                    },
                    "repA_it2_p1": {
                        "found": True,
                        "cnpj": p2.cnpj,
                        "year": p2.year,
                        "purchase_sequence": p2.purchase_sequence,
                        "item_number": p2.item_number,
                    },
                }
            }
        ),
        encoding="utf-8",
    )
    (eval_dir / "repA_Cotacao.json").write_text(
        json.dumps(
            {
                "report_id": "repA",
                "survey_end": "01/06/2026",
                "items": [
                    {
                        "item_number": 1,
                        "short_description": "Caneta",
                        "description": "esferografica azul",
                        "unit": "UNIDADE",
                        "chosen_prices": [{"unit_price": "2.40"}],
                    },
                    {
                        "item_number": 2,
                        "short_description": "Caderno",
                        "description": "universitario 96 folhas",
                        "unit": "UNIDADE",
                        "chosen_prices": [{"unit_price": "14.50"}],
                    },
                ],
            }
        ),
        encoding="utf-8",
    )

    corpus = [
        PublicItemSim(
            id=p1.pk,
            description=p1.description,
            unit=p1.unit,
            published_on=p1.published_on,
            modality=p1.modality,
            price=Decimal("2.40"),
        ),
        PublicItemSim(
            id=p2.pk,
            description=p2.description,
            unit=p2.unit,
            published_on=p2.published_on,
            modality=p2.modality,
            price=Decimal("14.50"),
        ),
        PublicItemSim(
            id=p3.pk,
            description=p3.description,
            unit=p3.unit,
            published_on=p3.published_on,
            modality=p3.modality,
            price=Decimal("5.00"),
        ),
    ]
    all_queries = [
        {
            "item_id": "repA_1",
            "short_description": "Caneta",
            "description": "Caneta esferografica azul",
            "unit": "UNIDADE",
            "survey_date": date(2026, 6, 1),
            "chosen_prices": [Decimal("2.40")],
            "ground_truth": {p1.pk},
        },
        {
            "item_id": "repA_2",
            "short_description": "Caderno",
            "description": "Caderno universitario 96 folhas",
            "unit": "UNIDADE",
            "survey_date": date(2026, 6, 1),
            "chosen_prices": [Decimal("14.50")],
            "ground_truth": {p2.pk},
        },
    ]
    paths = build_synthetic_battery(corpus, all_queries, tmp_path / "battery")
    return eval_dir, split_hash, all_queries, paths


@pytest.mark.django_db
def test_measure_keyword_search_effort_command_schema_measurement_refusal_and_privacy(
    tmp_path: Path,
):
    eval_dir, split_hash, all_queries, paths = _setup_real_loader_fixture(tmp_path)

    # 1. Refusal without --allow-real-data
    with pytest.raises(CommandError, match="allow-real-data"):
        call_command(
            "measure_keyword_search_effort",
            split="measurement",
            eval_dir=str(eval_dir),
            pattern="*Cotacao*.json",
            descriptions=str(paths["descriptions"]),
            items_index=str(paths["items_index"]),
            queries_output=str(paths["queries"]),
            model_dir=[f"e5={paths['corpus_vectors']}"],
            query_dir=[f"e5={paths['query_vectors']}"],
            empty_dir=[f"e5={paths['empty_vectors']}"],
            output=str(tmp_path / "refused.json"),
        )

    # 2. Direct load_real_benchmark_items works for measurement WITHOUT thresholds_note or finalist
    dataset = load_real_benchmark_items(
        split_name="measurement",
        eval_dir=eval_dir,
        thresholds_note=None,
        finalist=None,
        tuning_output=None,
        report_pattern="*Cotacao*.json",
        allow_real_data=True,
        base_dir=tmp_path,
        require_thresholds_and_finalist=False,
        collect_all_queries=True,
    )
    assert dataset.benchmark_items[0]["item_id"] == "repA_2"
    assert dataset.benchmark_items[0]["short_description"] == "Caderno"
    assert dataset.benchmark_items[0]["description"] == "Caderno universitario 96 folhas"

    # 3. Build a real matching R1 reference output for measurement and run CLI with counterproof
    r1_meas = run_national_r1(
        eval_items=[all_queries[1]],
        all_query_items=all_queries,
        descriptions_path=paths["descriptions"],
        items_index_path=paths["items_index"],
        model_dirs={"e5": paths["corpus_vectors"]},
        query_dirs={"e5": paths["query_vectors"]},
        empty_dirs={"e5": paths["empty_vectors"]},
        queries_manifest_path=paths["queries_manifest"],
        queries_path=paths["queries"],
        split_name="measurement",
        split_hash=split_hash,
        finalist="e5",
        synthetic=True,
        top_n=20,
        bm25_k1=2.0,
        bm25_b=0.75,
        bm25_epsilon=0.25,
        n_bootstrap_resamples=20,
        seed=42,
        length_tokenizer=WhitespaceSpecialTokenizer(),
        skip_r2=True,
    )
    ref_path = tmp_path / "meas_r1.json"
    ref_path.write_text(json.dumps(r1_meas), encoding="utf-8")

    out_path = tmp_path / "out" / "effort_meas.json"
    stdout_buf = StringIO()
    call_command(
        "measure_keyword_search_effort",
        split="measurement",
        eval_dir=str(eval_dir),
        pattern="*Cotacao*.json",
        descriptions=str(paths["descriptions"]),
        items_index=str(paths["items_index"]),
        queries_output=str(paths["queries"]),
        model_dir=[f"e5={paths['corpus_vectors']}"],
        query_dir=[f"e5={paths['query_vectors']}"],
        empty_dir=[f"e5={paths['empty_vectors']}"],
        reference_output=str(ref_path),
        allow_real_data=True,
        output=str(out_path),
        stdout=stdout_buf,
    )

    out_text = stdout_buf.getvalue()
    # Never print descriptions or item ids
    for secret in (
        "Caneta",
        "Caderno",
        "esferografica",
        "universitario",
        "diverso",
        "repA_1",
        "repA_2",
    ):
        assert secret not in out_text

    payload = json.loads(out_path.read_text(encoding="utf-8"))
    assert {
        "split",
        "split_hash",
        "items_count",
        "empty_query_items",
        "definitions",
        "per_item",
        "aggregates",
        "provenance",
    }.issubset(payload.keys())
    assert payload["split"] == "measurement"
    assert payload["split_hash"] == split_hash
    assert payload["items_count"] == 1
    assert list(payload["per_item"].keys()) == ["repA_2"]
    item_entry = payload["per_item"]["repA_2"]
    assert set(item_entry["exact"].keys()) == {"name", "full"}
    assert set(item_entry["methods"].keys()) == {"bm25", "e5"}
    assert set(payload["aggregates"]["exact"].keys()) == {"name", "full"}
    assert set(payload["aggregates"]["exact"]["name"]["N"].keys()) == {
        "min",
        "q25",
        "median",
        "q75",
        "max",
    }
    assert set(payload["aggregates"]["methods"].keys()) == {"bm25", "e5"}
    assert payload["provenance"]["reference_output"]["passed"] is True

    # 4. Counterproof abort via CLI must NOT write --output
    bad_ref = json.loads(ref_path.read_text(encoding="utf-8"))
    bad_ref["per_item"]["repA_2"]["recall_at_10"]["e5"] = 0.0
    bad_ref_path = tmp_path / "bad_meas_r1.json"
    bad_ref_path.write_text(json.dumps(bad_ref), encoding="utf-8")
    aborted_out = tmp_path / "out" / "should_not_exist.json"
    with pytest.raises(CommandError, match="Counterproof mismatch"):
        call_command(
            "measure_keyword_search_effort",
            split="measurement",
            eval_dir=str(eval_dir),
            pattern="*Cotacao*.json",
            descriptions=str(paths["descriptions"]),
            items_index=str(paths["items_index"]),
            queries_output=str(paths["queries"]),
            model_dir=[f"e5={paths['corpus_vectors']}"],
            query_dir=[f"e5={paths['query_vectors']}"],
            empty_dir=[f"e5={paths['empty_vectors']}"],
            reference_output=str(bad_ref_path),
            allow_real_data=True,
            output=str(aborted_out),
        )
    assert not aborted_out.exists()


@pytest.mark.django_db
def test_command_help_and_tuning_split_and_default_real_loader_guard(tmp_path: Path):
    from evaluation.management.commands.measure_keyword_search_effort import Command

    help_text = Command().create_parser("manage.py", "measure_keyword_search_effort").format_help()
    assert "no thresholds note" in help_text.lower()
    assert "no finalist" in help_text.lower()

    eval_dir, split_hash, _all_queries, paths = _setup_real_loader_fixture(tmp_path)

    # Default load_real_benchmark_items still requires thresholds note & finalist
    with pytest.raises(ValueError):
        load_real_benchmark_items(
            split_name="measurement",
            eval_dir=eval_dir,
            thresholds_note=None,
            finalist=None,
            tuning_output=None,
            report_pattern="*Cotacao*.json",
            allow_real_data=True,
            base_dir=tmp_path,
        )

    out_tuning = tmp_path / "out_tuning.json"
    call_command(
        "measure_keyword_search_effort",
        split="tuning",
        eval_dir=str(eval_dir),
        pattern="*Cotacao*.json",
        descriptions=str(paths["descriptions"]),
        items_index=str(paths["items_index"]),
        queries_output=str(paths["queries"]),
        model_dir=[f"e5={paths['corpus_vectors']}"],
        query_dir=[f"e5={paths['query_vectors']}"],
        empty_dir=[f"e5={paths['empty_vectors']}"],
        allow_real_data=True,
        output=str(out_tuning),
    )
    payload = json.loads(out_tuning.read_text(encoding="utf-8"))
    assert payload["split"] == "tuning"
    assert payload["split_hash"] == split_hash
    assert list(payload["per_item"].keys()) == ["repA_1"]
