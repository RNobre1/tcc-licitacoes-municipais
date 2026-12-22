"""Synthetic TDD tests for keyword search effort comparison."""

from __future__ import annotations

import hashlib
import itertools
import json
from datetime import date
from decimal import Decimal
from io import StringIO
from pathlib import Path

import numpy as np
import pytest
from django.core.management import CommandError, call_command

import evaluation.battery.keyword_effort as ke
from evaluation.battery.export import write_queries_jsonl_gz
from evaluation.battery.keyword_effort import (
    _build_bm25_full_groups,
    expected_rank_bounds,
    normalize,
    run_keyword_search_effort,
    tokens,
    truncate_groups_at_k,
)
from evaluation.battery.national import _resolve_query_row_map, run_national_r1
from evaluation.benchmark import (
    PublicItemSim,
    compute_expected_recall_at_k_from_groups,
    verify_split_hash,
)
from evaluation.management.commands.measure_keyword_search_effort import (
    Command as MeasureKeywordEffortCommand,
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


def _manifest_sha256(artifact_path: Path) -> str:
    return hashlib.sha256(Path(f"{artifact_path}.manifest.json").read_bytes()).hexdigest()


def _write_grid_json(
    path: Path,
    *,
    paths: dict[str, Path],
    split_hash: str,
    k1: float,
    b: float,
    epsilon: float,
    items_count: int,
    synthetic: bool = False,
    top_n: int = 20,
    rule: str = "highest_mean_recall_at_10",
) -> str:
    payload = {
        "split": "tuning",
        "synthetic": synthetic,
        "split_hash": split_hash,
        "top_n": top_n,
        "items_count": items_count,
        "selected": {
            "k1": k1,
            "b": b,
            "epsilon": epsilon,
            "metrics": {"recall_at_10": 0.5, "mrr_at_20": 0.5},
            "tie_sensitivity": {"recall_at_10": 0.0, "mrr_at_20": 0.0, "r2_pool": 0.0},
            "rule": rule,
        },
        "provenance": {
            "descriptions_manifest_sha256": _manifest_sha256(paths["descriptions"]),
            "items_manifest_sha256": _manifest_sha256(paths["items_index"]),
            "queries_manifest_sha256": _manifest_sha256(paths["queries"]),
        },
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _write_tuning_output_json(
    path: Path,
    *,
    paths: dict[str, Path],
    split_hash: str,
    k1: float,
    b: float,
    epsilon: float,
    items_count: int,
    grid_sha256: str = "a" * 64,
    synthetic: bool = False,
) -> str:
    payload = {
        "split": "tuning",
        "synthetic": synthetic,
        "split_hash": split_hash,
        "items_count": items_count,
        "finalist": "e5",
        "methods": {
            "bm25": {"metrics": {"recall_at_10": 0.4, "mrr_at_20": 0.4}},
            "e5": {"metrics": {"recall_at_10": 0.8, "mrr_at_20": 0.8}},
        },
        "provenance": {
            "descriptions_manifest_sha256": _manifest_sha256(paths["descriptions"]),
            "items_manifest_sha256": _manifest_sha256(paths["items_index"]),
            "bm25_replica": {
                "implementation": "SparseBM25Corpus (rank_bm25==0.2.2)",
                "k1": k1,
                "b": b,
                "epsilon": epsilon,
            },
            "bm25_grid": {
                "file": "national_bm25_tuning_results.json",
                "sha256": grid_sha256,
                "selected": {"k1": k1, "b": b, "epsilon": epsilon},
                "rule": "highest_mean_recall_at_10",
            },
        },
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return hashlib.sha256(path.read_bytes()).hexdigest()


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
        # Inside C(q), matches non-prefix substring "nerar" + "munic" (2 items sharing description!)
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
        # Inside C(q), matches "nerar" only (missing "munic") -> should NOT match "nerar munic"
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
        # Outside C(q): published before the twelve-month window
        PublicItemSim(
            id=6,
            description="Serviço de Funerária Municipal Padrão",
            unit="SERVICO",
            published_on=date(2025, 5, 30),
            modality=6,
            price=Decimal("520.00"),
        ),
        # Extra distinct description in C(q), matches "nerar munic" ("funeraria" contains "nerar")
        PublicItemSim(
            id=8,
            description="Atendimento funeraria municipal completo",
            unit="SERVICO",
            published_on=date(2026, 5, 6),
            modality=6,
            price=Decimal("600.00"),
        ),
    ]

    queries_a = [
        {
            "item_id": "q_sub",
            "short_description": "nerar Munic",
            "description": "nerar Munic",
            "unit": "SERVICO",
            "survey_date": survey_day,
            "chosen_prices": [Decimal("500.00")],
            "ground_truth": {1, 2, 5},  # id=5 outside C(q); ids 1,2 share same matching desc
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
        bm25_k1=2.0,
        bm25_b=0.75,
        bm25_epsilon=0.25,
    )

    q_sub_exact = res_a["per_item"]["q_sub"]["exact"]["name"]
    # Matches ids 1, 2, 8 (3 items across 2 distinct descriptions). ids 5, 6 outside C(q).
    # Ground truth in C(q) = {1, 2}: r=2 items across 1 distinct description! (Kills M02 & M08)
    assert res_a["per_item"]["q_sub"]["R"] == 3
    assert res_a["per_item"]["q_sub"]["relevant_in_cq"] == 2
    assert q_sub_exact["N"] == 3
    assert q_sub_exact["N_distinct_descriptions"] == 2
    assert q_sub_exact["r"] == 2
    assert q_sub_exact["r_distinct_descriptions"] == 1
    assert q_sub_exact["coverage"] == pytest.approx(2 / 3)
    assert q_sub_exact["zero_hit"] is False
    assert q_sub_exact["bounds"] == expected_rank_bounds([(3, 2)])
    assert q_sub_exact["expected_recall_at_10"] == pytest.approx(2 * min(10, 3) / 3 / 3)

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
        bm25_k1=2.0,
        bm25_b=0.75,
        bm25_epsilon=0.25,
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


def test_a5_modality_outside_allowed_in_items_npz_excluded_from_cq(tmp_path: Path):
    """Items with modality=99 physically stored in items.npz must be excluded from C(q) (M34)."""
    survey_day = date(2026, 6, 1)
    corpus = [
        PublicItemSim(
            id=1,
            description="Caneta azul",
            unit="UNIDADE",
            published_on=date(2026, 5, 10),
            modality=6,
            price=Decimal("2.00"),
        ),
        PublicItemSim(
            id=2,
            description="Caderno escolar",
            unit="UNIDADE",
            published_on=date(2026, 5, 10),
            modality=6,
            price=Decimal("10.00"),
        ),
    ]
    queries = [
        {
            "item_id": "q1",
            "short_description": "Caneta",
            "description": "Caneta",
            "unit": "UNIDADE",
            "survey_date": survey_day,
            "chosen_prices": [Decimal("2.00")],
            "ground_truth": {1},
        }
    ]
    paths = build_synthetic_battery(corpus, queries, tmp_path)

    # Inject a modality=99 row referencing description 0 ("Caneta azul") into items.npz & manifest
    with np.load(paths["items_index"], allow_pickle=False) as npz:
        data = {k: npz[k] for k in npz.files}
    np.savez(
        paths["items_index"],
        item_id=np.append(data["item_id"], np.int64(999)),
        description_index=np.append(
            data["description_index"], np.int32(data["description_index"][0])
        ),
        published_on=np.append(data["published_on"], np.int32(data["published_on"][0])),
        modality=np.append(data["modality"], np.int8(99)),
        price=np.append(data["price"], np.float64(2.0)),
        unit=np.append(data["unit"], np.int32(data["unit"][0])),
    )
    items_manifest_path = Path(f"{paths['items_index']}.manifest.json")
    manifest = json.loads(items_manifest_path.read_text(encoding="utf-8"))
    manifest["rows"] = int(manifest["rows"]) + 1
    items_manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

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
        split_hash="h-mod99",
        synthetic=True,
        bm25_k1=2.0,
        bm25_b=0.75,
        bm25_epsilon=0.25,
    )
    assert res["per_item"]["q1"]["exact"]["name"]["N"] == 1


def test_equal_effort_recall_and_null_handling(tmp_path: Path):
    survey_day = date(2026, 6, 1)
    # 6 items in C(q):
    # - 3 matching "caneta": id=1 ("caneta azul", rel), id=2 ("caneta azul"), id=3 ("caneta preta")
    # - 3 unrelated: id=4 ("caderno escolar", rel), id=5 ("material diverso"), id=6 ("material
    # diverso")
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
            description="caneta azul",
            unit="UNIDADE",
            published_on=date(2026, 5, 11),
            modality=6,
            price=Decimal("2.00"),
        ),
        PublicItemSim(
            id=3,
            description="caneta preta",
            unit="UNIDADE",
            published_on=date(2026, 5, 11),
            modality=6,
            price=Decimal("2.00"),
        ),
        PublicItemSim(
            id=4,
            description="caderno escolar",
            unit="UNIDADE",
            published_on=date(2026, 5, 12),
            modality=6,
            price=Decimal("10.00"),
        ),
        PublicItemSim(
            id=5,
            description="material diverso",
            unit="UNIDADE",
            published_on=date(2026, 5, 13),
            modality=6,
            price=Decimal("5.00"),
        ),
        PublicItemSim(
            id=6,
            description="material diverso",
            unit="UNIDADE",
            published_on=date(2026, 5, 14),
            modality=6,
            price=Decimal("5.00"),
        ),
        PublicItemSim(
            id=7,
            description="material diverso",
            unit="UNIDADE",
            published_on=date(2026, 5, 15),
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
            "ground_truth": {1, 4},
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
        bm25_k1=2.0,
        bm25_b=0.75,
        bm25_epsilon=0.25,
    )

    # For it_has_match:
    # - name="caneta" -> N_exact = 3 (N_distinct = 2), R=2, r=1 -> coverage=1/2 != 1/3 (kills M29)
    # - full="caneta azul" -> N_exact = 2 (ids 1, 2)
    assert res["per_item"]["it_has_match"]["exact"]["name"]["coverage"] == pytest.approx(1 / 2)
    # BM25 for "caneta azul" (N=7 docs, df("caneta")=3 < 3.5 -> idf > 0):
    # ids 1,2 tie at rank 1..2 (size=2, rel=1), id=3 at rank 3 (size=1, rel=0),
    # ids 4,5,6,7 tie at 0.0 (size=4, rel=1) -> groups: [(2, 1), (1, 0), (4, 1)].
    bm25_eq_name = res["per_item"]["it_has_match"]["methods"]["bm25"]["recall_at_equal_effort"][
        "name"
    ]
    assert bm25_eq_name == pytest.approx(
        compute_expected_recall_at_k_from_groups([(2, 1), (1, 0), (4, 1)], total_relevant=2, k=3)
    )
    bm25_eq_full = res["per_item"]["it_has_match"]["methods"]["bm25"]["recall_at_equal_effort"][
        "full"
    ]
    assert bm25_eq_full == pytest.approx(0.5)

    # Vector scoring on "caneta azul": first group has 3 items (1, 2, 3), second group has 4 items
    # (4, 5, 6, 7).
    # Distinct descriptions vs items check (kills M46): N_exact(full)=2, N_distinct(full)=1 -> k=2
    # != k=1.
    e5_eq_full = res["per_item"]["it_has_match"]["methods"]["e5"]["recall_at_equal_effort"]["full"]
    assert e5_eq_full == pytest.approx(
        compute_expected_recall_at_k_from_groups([(3, 1), (4, 1)], total_relevant=2, k=2)
    )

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


def test_a5_bm25_and_vector_group_unit_and_zero_span_edge_cases(tmp_path: Path):
    """Exercise duplicate positive/zero BM25 descriptions, middle zero spans, and multi-empty C(q)
    (M04, M05, M42, M44)."""
    survey_day = date(2026, 6, 1)
    # 9 items:
    # - 2 identical top BM25 matches ("caneta azul", one relevant id=1, one non-rel id=2) -> size=2
    # > 1 (M04)
    # - 2 identical lower positive BM25 matches ("caneta preta", non-rel) -> middle zero-rel span
    # size=2 (M42)
    # - 1 distinct positive BM25 match ("caneta verde", rel id=5) -> rank 5
    # - 2 identical unrelated zero-BM25 ("caderno", one non-rel id=6, one rel id=7) -> size=2 > 1
    # (M05)
    # - 2 empty descriptions (id=8 non-rel, id=9 rel) -> empty_count=2 (M44)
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
            description="caneta azul",
            unit="UNIDADE",
            published_on=date(2026, 5, 10),
            modality=6,
            price=Decimal("2.00"),
        ),
        PublicItemSim(
            id=3,
            description="caneta preta",
            unit="UNIDADE",
            published_on=date(2026, 5, 10),
            modality=6,
            price=Decimal("2.00"),
        ),
        PublicItemSim(
            id=4,
            description="caneta preta",
            unit="UNIDADE",
            published_on=date(2026, 5, 10),
            modality=6,
            price=Decimal("2.00"),
        ),
        PublicItemSim(
            id=5,
            description="caneta verde claro",
            unit="UNIDADE",
            published_on=date(2026, 5, 10),
            modality=6,
            price=Decimal("2.00"),
        ),
        PublicItemSim(
            id=6,
            description="caderno",
            unit="UNIDADE",
            published_on=date(2026, 5, 10),
            modality=6,
            price=Decimal("10.00"),
        ),
        PublicItemSim(
            id=7,
            description="caderno",
            unit="UNIDADE",
            published_on=date(2026, 5, 10),
            modality=6,
            price=Decimal("10.00"),
        ),
        PublicItemSim(
            id=8,
            description="",
            unit="UNIDADE",
            published_on=date(2026, 5, 10),
            modality=6,
            price=Decimal("1.00"),
        ),
        PublicItemSim(
            id=9,
            description="",
            unit="UNIDADE",
            published_on=date(2026, 5, 10),
            modality=6,
            price=Decimal("1.00"),
        ),
    ]
    queries = [
        {
            "item_id": "q_edge_1",
            "short_description": "caneta",
            "description": "caneta azul",
            "unit": "UNIDADE",
            "survey_date": survey_day,
            "chosen_prices": [Decimal("2.00")],
            "ground_truth": {1, 5, 7},
        },
        {
            "item_id": "q_edge_empty",
            "short_description": "empty",
            "description": "",
            "unit": "UNIDADE",
            "survey_date": survey_day,
            "chosen_prices": [Decimal("1.00")],
            "ground_truth": {9},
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
        split_hash="h-edge",
        synthetic=True,
        bm25_k1=2.0,
        bm25_b=0.75,
        bm25_epsilon=0.25,
    )
    # q_edge_1: BM25 groups = [(2, 1), (3, 0), (4, 1)] (caneta azul: 2 items rel=1;
    # preta(2)+verde(1)? wait:
    # "caneta verde claro" has len=3 so lower score than "caneta preta" len=2 -> middle zero-span is
    # 2, then (1, 1), then zero-score (4, 1)).
    # Specifically, zero-score block has size 4 (caderno x2 + empty x2) with 1 relevant (id=7)!
    # If nz_size counted descriptions (3 instead of 5), zero_size became 6 -> worst = 11 instead of
    # 9 (M05)!
    # If pos_counts were 1 instead of desc_counts, offset of (1, 1) shifts (M04)!
    # If middle zero_span (2) were 2-1=1, offset of (1, 1) and zero block shifts (M42)!
    bm25_b = res["per_item"]["q_edge_1"]["methods"]["bm25"]["bounds"]
    assert bm25_b == expected_rank_bounds([(2, 1), (2, 0), (1, 1), (4, 1)])

    # q_edge_empty: query "" embeds on axis 3 -> 2 empty descriptions tie at score 1.0 (size=2,
    # rel=1)
    # Expected first position is (2+1)/(1+1)=1.5 and worst=2 (would be 1.0 and 1 if empty_count
    # forced to 1 -> M44).
    e5_b = res["per_item"]["q_edge_empty"]["methods"]["e5"]["bounds"]
    assert e5_b == expected_rank_bounds([(2, 1), (7, 0)])


def test_counterproof_passes_on_exact_match_and_aborts_on_mismatch(tmp_path: Path):
    survey_day = date(2026, 6, 1)
    # Construct corpus where rep_1_2 has a relevant item in rank positions 6..10 (NOT top 5!)
    # so counterproof truncation at k=5 vs k=10 diverges (kills M38).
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
            description="caneta esferografica tinta",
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
        # 5 identical "caneta esferografica azul" non-relevant docs score higher in BM25
        # for "caneta esferografica" (tf/len higher than 3-word "caneta esferografica tinta"),
        # putting id=20 strictly at position 6!
        *[
            PublicItemSim(
                id=idx,
                description="caneta esferografica",
                unit="UNIDADE",
                published_on=date(2026, 5, 11),
                modality=6,
                price=Decimal("2.50"),
            )
            for idx in range(30, 35)
        ],
        *[
            PublicItemSim(
                id=idx,
                description="material diverso",
                unit="UNIDADE",
                published_on=date(2026, 5, 12),
                modality=6,
                price=Decimal("5.00"),
            )
            for idx in range(2, 15)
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
            "description": "caneta esferografica",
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
    # id=20 is ranked strictly at position 6 (behind 5 "caneta esferografica" docs),
    # so top-5 has recall 0.0 while top-10 has recall 0.5 (kills M38 truncation k=5 vs k=10).
    assert r1_res["per_item"]["rep_1_2"]["recall_at_10"]["bm25"] == pytest.approx(
        0.5 + (4 / 15) / 2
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
        bm25_k1=2.0,
        bm25_b=0.75,
        bm25_epsilon=0.25,
        reference_output_path=ref_path,
    )
    cp = effort_res["provenance"]["reference_output"]
    assert cp["passed"] is True
    assert cp["max_abs_diff"] <= 1e-12
    assert set(cp["checked_methods"]) == {"bm25", "e5"}
    assert cp["checked_items"] == 2

    # Tiny floating noise within 1e-12 (5e-13) still passes
    ok_ref = json.loads(ref_path.read_text(encoding="utf-8"))
    ok_ref["per_item"]["rep_1_2"]["recall_at_10"]["bm25"] += 5e-13
    ok_ref_path = tmp_path / "ok_noise_ref.json"
    ok_ref_path.write_text(json.dumps(ok_ref), encoding="utf-8")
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
        bm25_k1=2.0,
        bm25_b=0.75,
        bm25_epsilon=0.25,
        reference_output_path=ok_ref_path,
    )

    # Perturbation of 1e-10 (> 1e-12, < 1e-9) MUST abort (kills M36)
    tol_ref = json.loads(ref_path.read_text(encoding="utf-8"))
    tol_ref["per_item"]["rep_1_1"]["recall_at_10"]["bm25"] += 1e-10
    tol_ref_path = tmp_path / "tol_ref.json"
    tol_ref_path.write_text(json.dumps(tol_ref), encoding="utf-8")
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
            bm25_k1=2.0,
            bm25_b=0.75,
            bm25_epsilon=0.25,
            reference_output_path=tol_ref_path,
        )

    # Perturbation of a NON-first item (eval_idx=1, rep_1_2) MUST abort (kills M40)
    second_ref = json.loads(ref_path.read_text(encoding="utf-8"))
    second_ref["per_item"]["rep_1_2"]["recall_at_10"]["e5"] += 1e-6
    second_ref_path = tmp_path / "second_ref.json"
    second_ref_path.write_text(json.dumps(second_ref), encoding="utf-8")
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
            bm25_k1=2.0,
            bm25_b=0.75,
            bm25_epsilon=0.25,
            reference_output_path=second_ref_path,
        )


def test_a1_counterproof_mandatory_and_complete(tmp_path: Path):
    """A1: real runs require reference output with matching split, split_hash, and all methods."""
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
            description="caneta azul",
            unit="UNIDADE",
            published_on=date(2026, 5, 11),
            modality=6,
            price=Decimal("2.50"),
        ),
    ]
    queries = [
        {
            "item_id": "q1",
            "short_description": "caderno",
            "description": "caderno escolar",
            "unit": "UNIDADE",
            "survey_date": survey_day,
            "chosen_prices": [Decimal("12.00")],
            "ground_truth": {1},
        }
    ]
    paths = build_synthetic_battery(corpus, queries, tmp_path / "battery")

    # 1. synthetic=False without reference_output_path refuses
    with pytest.raises(ValueError, match="reference"):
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
            split_hash="h-a1",
            synthetic=False,
            bm25_k1=2.0,
            bm25_b=0.75,
            bm25_epsilon=0.25,
            reference_output_path=None,
        )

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
        split_hash="h-a1",
        synthetic=True,
        top_n=20,
        bm25_k1=2.0,
        bm25_b=0.75,
        bm25_epsilon=0.25,
        n_bootstrap_resamples=10,
        seed=42,
        length_tokenizer=WhitespaceSpecialTokenizer(),
        skip_r2=True,
    )

    # 2. Reference missing 'split' refuses
    no_split = dict(r1_res)
    no_split.pop("split", None)
    no_split_path = tmp_path / "no_split.json"
    no_split_path.write_text(json.dumps(no_split), encoding="utf-8")
    with pytest.raises(ValueError, match="split"):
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
            split_hash="h-a1",
            synthetic=True,
            bm25_k1=2.0,
            bm25_b=0.75,
            bm25_epsilon=0.25,
            reference_output_path=no_split_path,
        )

    # 3. Reference missing or empty 'split_hash' refuses
    for bad_hash_case in (None, ""):
        bad_hash = dict(r1_res)
        if bad_hash_case is None:
            bad_hash.pop("split_hash", None)
        else:
            bad_hash["split_hash"] = bad_hash_case
        bad_hash_path = tmp_path / f"bad_hash_{bad_hash_case}.json"
        bad_hash_path.write_text(json.dumps(bad_hash), encoding="utf-8")
        with pytest.raises(ValueError, match="split_hash"):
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
                split_hash="h-a1",
                synthetic=True,
                bm25_k1=2.0,
                bm25_b=0.75,
                bm25_epsilon=0.25,
                reference_output_path=bad_hash_path,
            )

    # 4. Reference missing a requested method (e.g. e5 missing, or bm25 missing) refuses
    for missing_method in ("e5", "bm25"):
        missing_ref = json.loads(json.dumps(r1_res))
        missing_ref["per_item"]["q1"]["recall_at_10"].pop(missing_method)
        missing_ref_path = tmp_path / f"missing_{missing_method}.json"
        missing_ref_path.write_text(json.dumps(missing_ref), encoding="utf-8")
        with pytest.raises(ValueError, match="method"):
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
                split_hash="h-a1",
                synthetic=True,
                bm25_k1=2.0,
                bm25_b=0.75,
                bm25_epsilon=0.25,
                reference_output_path=missing_ref_path,
            )


def test_a2_full_list_invariants_abort_without_item_id(tmp_path: Path, monkeypatch):
    """A2: full-list group size == |C(q)| and rel sum == relevant_in_cq inside
    _record_and_check_method."""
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
            description="caneta azul",
            unit="UNIDADE",
            published_on=date(2026, 5, 11),
            modality=6,
            price=Decimal("2.50"),
        ),
    ]
    queries = [
        {
            "item_id": "secret_item_id_a2",
            "short_description": "caderno",
            "description": "caderno escolar",
            "unit": "UNIDADE",
            "survey_date": survey_day,
            "chosen_prices": [Decimal("12.00")],
            "ground_truth": {1},
        }
    ]
    paths = build_synthetic_battery(corpus, queries, tmp_path)

    # Wrong size sum: 1 instead of 2
    monkeypatch.setattr(ke, "_build_bm25_full_groups", lambda *_args, **_kwargs: [(1, 1)])
    with pytest.raises(ValueError) as exc_size:
        run_keyword_search_effort(
            eval_items=queries,
            all_query_items=queries,
            descriptions_path=paths["descriptions"],
            items_index_path=paths["items_index"],
            split_name="tuning",
            split_hash="h-a2",
            synthetic=True,
            bm25_k1=2.0,
            bm25_b=0.75,
            bm25_epsilon=0.25,
        )
    assert "secret_item_id_a2" not in str(exc_size.value)

    # Wrong rel sum: 0 instead of 1 (with valid size sum 2)
    monkeypatch.setattr(ke, "_build_bm25_full_groups", lambda *_args, **_kwargs: [(2, 0)])
    with pytest.raises(ValueError) as exc_rel:
        run_keyword_search_effort(
            eval_items=queries,
            all_query_items=queries,
            descriptions_path=paths["descriptions"],
            items_index_path=paths["items_index"],
            split_name="tuning",
            split_hash="h-a2",
            synthetic=True,
            bm25_k1=2.0,
            bm25_b=0.75,
            bm25_epsilon=0.25,
        )
    assert "secret_item_id_a2" not in str(exc_rel.value)


def test_a6_definitions_search_space_uses_twelve_month_window(tmp_path: Path):
    """A6: search_space definition describes the twelve-month survey_date_window (no '365 days')."""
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
    ]
    queries = [
        {
            "item_id": "q_a6",
            "short_description": "caderno",
            "description": "caderno",
            "unit": "UNIDADE",
            "survey_date": survey_day,
            "chosen_prices": [Decimal("12.00")],
            "ground_truth": {1},
        }
    ]
    paths = build_synthetic_battery(corpus, queries, tmp_path)
    res = run_keyword_search_effort(
        eval_items=queries,
        all_query_items=queries,
        descriptions_path=paths["descriptions"],
        items_index_path=paths["items_index"],
        split_name="tuning",
        split_hash="h-a6",
        synthetic=True,
        bm25_k1=2.0,
        bm25_b=0.75,
        bm25_epsilon=0.25,
    )
    defn = res["definitions"]["search_space"]
    assert "365 days" not in defn
    assert "twelve months" in defn.lower()
    assert "calendar year" not in defn.lower()
    assert "28" in defn


def test_a7_resolve_query_row_map_reports_count_without_item_id(tmp_path: Path):
    """A7: _resolve_query_row_map reports missing count without leaking item_id."""
    q_path = tmp_path / "queries.jsonl.gz"
    write_queries_jsonl_gz(
        [{"item_id": "existing_1", "description": "caderno"}],
        q_path,
    )
    with pytest.raises(ValueError) as exc_info:
        _resolve_query_row_map(
            [{"item_id": "secret_missing_item"}],
            None,
            Path(f"{q_path}.manifest.json"),
            queries_path=q_path,
        )
    msg = str(exc_info.value)
    assert "1 evaluation item(s)" in msg
    assert "secret_missing_item" not in msg


def test_a8_positions_among_hits_includes_expected_best_worst_mean_and_median(tmp_path: Path):
    """A8: positions_among_hits carries mean and median for expected, best, and worst."""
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
    ]
    queries = [
        {
            "item_id": "q1",
            "short_description": "caneta",
            "description": "caneta azul",
            "unit": "UNIDADE",
            "survey_date": survey_day,
            "chosen_prices": [Decimal("2.00")],
            "ground_truth": {1, 2},
        },
        {
            "item_id": "q2",
            "short_description": "caderno",
            "description": "caderno escolar",
            "unit": "UNIDADE",
            "survey_date": survey_day,
            "chosen_prices": [Decimal("10.00")],
            "ground_truth": {3},
        },
    ]
    paths = build_synthetic_battery(corpus, queries, tmp_path)
    res = run_keyword_search_effort(
        eval_items=queries,
        all_query_items=queries,
        descriptions_path=paths["descriptions"],
        items_index_path=paths["items_index"],
        split_name="tuning",
        split_hash="h-a8",
        synthetic=True,
        bm25_k1=2.0,
        bm25_b=0.75,
        bm25_epsilon=0.25,
    )

    exact_pos = res["aggregates"]["exact"]["name"]["positions_among_hits"]
    bm25_pos = res["aggregates"]["methods"]["bm25"]["positions_among_hits"]
    for pos_block in (exact_pos, bm25_pos):
        assert pos_block is not None
        assert set(pos_block.keys()) == {"first", "last"}
        for end_name in ("first", "last"):
            assert set(pos_block[end_name].keys()) == {"expected", "best", "worst"}
            for stat_kind in ("expected", "best", "worst"):
                assert set(pos_block[end_name][stat_kind].keys()) == {"mean", "median"}

    # Exact name for q1: [(2, 2)] -> first expected=1.0, best=1, worst=1; last expected=2.0, best=2,
    # worst=2
    # Exact name for q2: [(1, 1)] -> first expected=1.0, best=1, worst=1; last expected=1.0, best=1,
    # worst=1
    assert exact_pos["last"]["expected"]["mean"] == pytest.approx(1.5)
    assert exact_pos["last"]["best"]["mean"] == pytest.approx(1.5)
    assert exact_pos["last"]["worst"]["mean"] == pytest.approx(1.5)
    assert exact_pos["last"]["worst"]["median"] == pytest.approx(1.5)


def test_a9_bm25_full_groups_vectorized_lookup_matches_reference():
    """A9: vectorized rel lookup in _build_bm25_full_groups handles pos/zero/neg/empty (-1)
    identically."""
    nz_desc_idx = np.array([3, 1, 5, 2], dtype=np.int32)
    nz_scores = np.array([2.5, 2.5, 1.0, -0.4], dtype=np.float64)
    desc_counts = np.array(
        [4, 2, 3, 1, 5, 2], dtype=np.int32
    )  # zero block has desc 0 (4), desc 4 (5), empty (2) = 11
    corpus_size = 2 + 1 + 4 + 5 + 3 + 2  # + empty(2) = 19? Wait: desc_counts.sum()=17 + empty(2)=19
    corpus_size = int(np.sum(desc_counts)) + 2
    rel_by_desc = {
        3: 1,
        0: 2,
        -1: 1,
        2: 1,
    }  # pos rel=1 (at score 2.5), zero rel=3 (desc 0 + empty), neg rel=1
    groups = _build_bm25_full_groups(
        nz_desc_idx,
        nz_scores,
        desc_counts=desc_counts,
        corpus_size=corpus_size,
        rel_by_desc=rel_by_desc,
        total_rel_in_cq=5,
    )
    assert groups == [(3, 1), (2, 0), (11, 3), (3, 1)]
    assert sum(g for g, _ in groups) == corpus_size
    assert sum(r for _, r in groups) == 5

    # Also test uint32-compatible non-negative nz_desc_idx with -1 sentinel in rel_by_desc
    groups_uint = _build_bm25_full_groups(
        nz_desc_idx.astype(np.uint32),
        nz_scores,
        desc_counts=desc_counts,
        corpus_size=corpus_size,
        rel_by_desc=rel_by_desc,
        total_rel_in_cq=5,
    )
    assert groups_uint == groups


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

    tuning_out_path = eval_dir / "national_benchmark_tuning_results.json"
    tuning_sha = _write_tuning_output_json(
        tuning_out_path,
        paths=paths,
        split_hash=split_hash,
        k1=2.0,
        b=0.75,
        epsilon=0.25,
        items_count=1,
        synthetic=False,
    )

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
            reference_output=str(ref_path),
            output=str(tmp_path / "refused.json"),
        )

    # 2. A1: Refusal WITH --allow-real-data when --reference-output is missing
    with pytest.raises(CommandError, match="reference-output"):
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
            allow_real_data=True,
            output=str(tmp_path / "refused_no_ref.json"),
        )

    # 3. Direct load_real_benchmark_items works for measurement WITHOUT thresholds_note or finalist
    dataset = load_real_benchmark_items(
        split_name="measurement",
        eval_dir=eval_dir,
        thresholds_note=None,
        finalist=None,
        tuning_output=None,
        report_pattern="*Cotacao*.json",
        allow_real_data=True,
        base_dir=tmp_path,
        default_tuning_filename="national_benchmark_tuning_results.json",
        require_thresholds_and_finalist=False,
        collect_all_queries=True,
    )
    assert dataset.benchmark_items[0]["item_id"] == "repA_2"
    assert dataset.benchmark_items[0]["short_description"] == "Caderno"
    assert dataset.benchmark_items[0]["description"] == "Caderno universitario 96 folhas"
    assert dataset.tuning_output_path == tuning_out_path.resolve()

    # 4. Run CLI with counterproof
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
    assert payload["provenance"]["bm25_params_source"]["sha256"] == tuning_sha

    # 5. Counterproof abort via CLI must NOT write --output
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
def test_a3_bm25_params_from_grid_and_tuning_and_no_manual_defaults(tmp_path: Path):
    """A3: remove DEFAULT_EFFORT_BM25_* & manual flags; derive BM25 params from grid/tuning."""
    assert not hasattr(ke, "DEFAULT_EFFORT_BM25_K1")
    assert not hasattr(ke, "DEFAULT_EFFORT_BM25_B")
    assert not hasattr(ke, "DEFAULT_EFFORT_BM25_EPSILON")

    parser = MeasureKeywordEffortCommand().create_parser(
        "manage.py", "measure_keyword_search_effort"
    )
    opt_names = set(parser._option_string_actions.keys())
    assert "--bm25-k1" not in opt_names
    assert "--bm25-b" not in opt_names
    assert "--bm25-epsilon" not in opt_names
    assert "--bm25-grid-output" in opt_names
    assert "--tuning-output" in opt_names

    # Build a synthetic corpus where k1=1.5 (p_rel rank 2) and k1=2.0 (p_rel rank 1) flip BM25
    # ranking!
    p_rel = PublicItem.objects.create(
        cnpj="22222222000122",
        year=2026,
        purchase_sequence=1,
        item_number=1,
        description="alfa alfa alfa",
        unit="UNIDADE",
        quantity=Decimal("1"),
        published_on=date(2026, 5, 10),
        modality=6,
        estimated_unit_price=Decimal("2.00"),
        awarded_unit_price=Decimal("2.00"),
    )
    corpus = [
        PublicItemSim(
            id=p_rel.pk,
            description="alfa alfa alfa",
            unit="UNIDADE",
            published_on=date(2026, 5, 10),
            modality=6,
            price=Decimal("2.00"),
        ),
        PublicItemSim(
            id=p_rel.pk + 1,
            description="alfa beta x1 x2",
            unit="UNIDADE",
            published_on=date(2026, 5, 10),
            modality=6,
            price=Decimal("2.00"),
        ),
        PublicItemSim(
            id=p_rel.pk + 2,
            description="beta b0",
            unit="UNIDADE",
            published_on=date(2026, 5, 10),
            modality=6,
            price=Decimal("2.00"),
        ),
        PublicItemSim(
            id=p_rel.pk + 3,
            description="gama omega f0",
            unit="UNIDADE",
            published_on=date(2026, 5, 10),
            modality=6,
            price=Decimal("2.00"),
        ),
        PublicItemSim(
            id=p_rel.pk + 4,
            description="gama omega f1",
            unit="UNIDADE",
            published_on=date(2026, 5, 10),
            modality=6,
            price=Decimal("2.00"),
        ),
    ]
    eval_dir = tmp_path / "eval_a3"
    eval_dir.mkdir(parents=True, exist_ok=True)
    tuning_ids = ["repB_1"]
    measurement_ids = ["repB_2"]
    split_hash = hashlib.sha256(
        json.dumps(
            {"tuning_items": tuning_ids, "measurement_items": measurement_ids},
            sort_keys=True,
        ).encode("utf-8")
    ).hexdigest()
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
                    "repB_it1_p1": {
                        "found": True,
                        "cnpj": p_rel.cnpj,
                        "year": p_rel.year,
                        "purchase_sequence": p_rel.purchase_sequence,
                        "item_number": p_rel.item_number,
                    },
                    "repB_it2_p1": {
                        "found": True,
                        "cnpj": p_rel.cnpj,
                        "year": p_rel.year,
                        "purchase_sequence": p_rel.purchase_sequence,
                        "item_number": p_rel.item_number,
                    },
                }
            }
        ),
        encoding="utf-8",
    )
    (eval_dir / "repB_Cotacao.json").write_text(
        json.dumps(
            {
                "report_id": "repB",
                "survey_end": "01/06/2026",
                "items": [
                    {
                        "item_number": 1,
                        "short_description": "alfa",
                        "description": "beta",
                        "unit": "UNIDADE",
                        "chosen_prices": [{"unit_price": "2.00"}],
                    },
                    {
                        "item_number": 2,
                        "short_description": "alfa",
                        "description": "beta",
                        "unit": "UNIDADE",
                        "chosen_prices": [{"unit_price": "2.00"}],
                    },
                ],
            }
        ),
        encoding="utf-8",
    )
    all_queries = [
        {
            "item_id": "repB_1",
            "short_description": "alfa",
            "description": "alfa beta",
            "unit": "UNIDADE",
            "survey_date": date(2026, 6, 1),
            "chosen_prices": [Decimal("2.00")],
            "ground_truth": {p_rel.pk},
        },
        {
            "item_id": "repB_2",
            "short_description": "alfa",
            "description": "alfa beta",
            "unit": "UNIDADE",
            "survey_date": date(2026, 6, 1),
            "chosen_prices": [Decimal("2.00")],
            "ground_truth": {p_rel.pk},
        },
    ]
    paths = build_synthetic_battery(corpus, all_queries, tmp_path / "bat_a3")

    # Direct run_keyword_search_effort must fail without explicit bm25_k1/b/epsilon
    with pytest.raises(TypeError):
        run_keyword_search_effort(  # type: ignore[call-arg]
            eval_items=[all_queries[0]],
            all_query_items=all_queries,
            descriptions_path=paths["descriptions"],
            items_index_path=paths["items_index"],
            split_name="tuning",
            split_hash=split_hash,
            synthetic=True,
        )

    # Grid selecting k1=1.5 makes CLI tuning run use 1.5 (rank 2 -> first.expected == 2.0)
    grid_15 = tmp_path / "grid_15.json"
    grid_15_sha = _write_grid_json(
        grid_15, paths=paths, split_hash=split_hash, k1=1.5, b=0.75, epsilon=0.25, items_count=1
    )
    r1_15 = run_national_r1(
        eval_items=[all_queries[0]],
        all_query_items=all_queries,
        descriptions_path=paths["descriptions"],
        items_index_path=paths["items_index"],
        model_dirs={"e5": paths["corpus_vectors"]},
        query_dirs={"e5": paths["query_vectors"]},
        empty_dirs={"e5": paths["empty_vectors"]},
        queries_manifest_path=paths["queries_manifest"],
        queries_path=paths["queries"],
        split_name="tuning",
        split_hash=split_hash,
        synthetic=True,
        top_n=20,
        bm25_k1=1.5,
        bm25_b=0.75,
        bm25_epsilon=0.25,
        n_bootstrap_resamples=10,
        seed=42,
        length_tokenizer=WhitespaceSpecialTokenizer(),
        skip_r2=True,
    )
    ref_15 = tmp_path / "ref_15.json"
    ref_15.write_text(json.dumps(r1_15), encoding="utf-8")

    out_15 = tmp_path / "out_15.json"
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
        bm25_grid_output=str(grid_15),
        reference_output=str(ref_15),
        allow_real_data=True,
        output=str(out_15),
    )
    p_15 = json.loads(out_15.read_text(encoding="utf-8"))
    assert p_15["provenance"]["bm25_replica"]["k1"] == 1.5
    assert p_15["provenance"]["bm25_grid"]["sha256"] == grid_15_sha
    assert p_15["provenance"]["bm25_params_source"]["sha256"] == grid_15_sha
    assert p_15["per_item"]["repB_1"]["methods"]["bm25"]["bounds"]["first"][
        "expected"
    ] == pytest.approx(2.0)

    # Grid selecting k1=2.0 makes CLI tuning run use 2.0 (rank 1 -> first.expected == 1.0)
    grid_20 = tmp_path / "grid_20.json"
    grid_20_sha = _write_grid_json(
        grid_20, paths=paths, split_hash=split_hash, k1=2.0, b=0.75, epsilon=0.25, items_count=1
    )
    r1_20 = run_national_r1(
        eval_items=[all_queries[0]],
        all_query_items=all_queries,
        descriptions_path=paths["descriptions"],
        items_index_path=paths["items_index"],
        model_dirs={"e5": paths["corpus_vectors"]},
        query_dirs={"e5": paths["query_vectors"]},
        empty_dirs={"e5": paths["empty_vectors"]},
        queries_manifest_path=paths["queries_manifest"],
        queries_path=paths["queries"],
        split_name="tuning",
        split_hash=split_hash,
        synthetic=True,
        top_n=20,
        bm25_k1=2.0,
        bm25_b=0.75,
        bm25_epsilon=0.25,
        n_bootstrap_resamples=10,
        seed=42,
        length_tokenizer=WhitespaceSpecialTokenizer(),
        skip_r2=True,
    )
    ref_20 = tmp_path / "ref_20.json"
    ref_20.write_text(json.dumps(r1_20), encoding="utf-8")

    out_20 = tmp_path / "out_20.json"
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
        bm25_grid_output=str(grid_20),
        reference_output=str(ref_20),
        allow_real_data=True,
        output=str(out_20),
    )
    p_20 = json.loads(out_20.read_text(encoding="utf-8"))
    assert p_20["provenance"]["bm25_replica"]["k1"] == 2.0
    assert p_20["provenance"]["bm25_grid"]["sha256"] == grid_20_sha
    assert p_20["provenance"]["bm25_params_source"]["sha256"] == grid_20_sha
    assert p_20["per_item"]["repB_1"]["methods"]["bm25"]["bounds"]["first"][
        "expected"
    ] == pytest.approx(1.0)

    # Measurement derives k1=1.5 from explicit --tuning-output (no thresholds note/finalist)
    tuning_15 = eval_dir / "custom_tuning_15.json"
    tuning_15_sha = _write_tuning_output_json(
        tuning_15,
        paths=paths,
        split_hash=split_hash,
        k1=1.5,
        b=0.75,
        epsilon=0.25,
        items_count=1,
        grid_sha256=grid_15_sha,
        synthetic=False,
    )
    r1_meas_15 = run_national_r1(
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
        bm25_k1=1.5,
        bm25_b=0.75,
        bm25_epsilon=0.25,
        n_bootstrap_resamples=10,
        seed=42,
        length_tokenizer=WhitespaceSpecialTokenizer(),
        skip_r2=True,
    )
    ref_meas_15 = tmp_path / "ref_meas_15.json"
    ref_meas_15.write_text(json.dumps(r1_meas_15), encoding="utf-8")

    out_meas_15 = tmp_path / "out_meas_15.json"
    call_command(
        "measure_keyword_search_effort",
        split="measurement",
        eval_dir=str(eval_dir),
        pattern="*Cotacao*.json",
        descriptions=str(paths["descriptions"]),
        items_index=str(paths["items_index"]),
        queries_output=str(paths["queries"]),
        tuning_output=str(tuning_15),
        model_dir=[f"e5={paths['corpus_vectors']}"],
        query_dir=[f"e5={paths['query_vectors']}"],
        empty_dir=[f"e5={paths['empty_vectors']}"],
        reference_output=str(ref_meas_15),
        allow_real_data=True,
        output=str(out_meas_15),
    )
    pm_15 = json.loads(out_meas_15.read_text(encoding="utf-8"))
    assert pm_15["provenance"]["bm25_replica"]["k1"] == 1.5
    assert pm_15["provenance"]["bm25_params_source"]["sha256"] == tuning_15_sha
    assert pm_15["per_item"]["repB_2"]["methods"]["bm25"]["bounds"]["first"][
        "expected"
    ] == pytest.approx(2.0)


@pytest.mark.django_db
def test_a4_queries_reuse_verifies_deterministic_sha256_and_refuses_stale(tmp_path: Path):
    """A4: existing queries.jsonl.gz with stale text and identical item_id must be refused without
    overwriting."""
    eval_dir, split_hash, all_queries, paths = _setup_real_loader_fixture(tmp_path)
    grid_file = eval_dir / "national_bm25_tuning_results.json"
    _write_grid_json(
        grid_file, paths=paths, split_hash=split_hash, k1=2.0, b=0.75, epsilon=0.25, items_count=1
    )
    r1_tun = run_national_r1(
        eval_items=[all_queries[0]],
        all_query_items=all_queries,
        descriptions_path=paths["descriptions"],
        items_index_path=paths["items_index"],
        model_dirs={"e5": paths["corpus_vectors"]},
        query_dirs={"e5": paths["query_vectors"]},
        empty_dirs={"e5": paths["empty_vectors"]},
        queries_manifest_path=paths["queries_manifest"],
        queries_path=paths["queries"],
        split_name="tuning",
        split_hash=split_hash,
        synthetic=True,
        top_n=20,
        bm25_k1=2.0,
        bm25_b=0.75,
        bm25_epsilon=0.25,
        n_bootstrap_resamples=10,
        seed=42,
        length_tokenizer=WhitespaceSpecialTokenizer(),
        skip_r2=True,
    )
    ref_path = tmp_path / "ref_tun.json"
    ref_path.write_text(json.dumps(r1_tun), encoding="utf-8")

    # Overwrite queries.jsonl.gz with OLD text for the SAME item_ids
    stale_queries = [
        {"item_id": "repA_1", "description": "Texto antigo que ja mudou"},
        {"item_id": "repA_2", "description": "Caderno universitario 96 folhas"},
    ]
    write_queries_jsonl_gz(stale_queries, paths["queries"], overwrite=True)
    stale_bytes = paths["queries"].read_bytes()

    with pytest.raises(CommandError, match="SHA-256"):
        call_command(
            "measure_keyword_search_effort",
            split="tuning",
            eval_dir=str(eval_dir),
            pattern="*Cotacao*.json",
            descriptions=str(paths["descriptions"]),
            items_index=str(paths["items_index"]),
            queries_output=str(paths["queries"]),
            bm25_grid_output=str(grid_file),
            reference_output=str(ref_path),
            allow_real_data=True,
            output=str(tmp_path / "should_not_write.json"),
        )
    # Must NOT silently overwrite existing file
    assert paths["queries"].read_bytes() == stale_bytes

    # Half-present queries pair (file exists without manifest) must also refuse without overwriting
    paths["queries_manifest"].unlink()
    with pytest.raises(CommandError, match="manifest"):
        call_command(
            "measure_keyword_search_effort",
            split="tuning",
            eval_dir=str(eval_dir),
            pattern="*Cotacao*.json",
            descriptions=str(paths["descriptions"]),
            items_index=str(paths["items_index"]),
            queries_output=str(paths["queries"]),
            bm25_grid_output=str(grid_file),
            reference_output=str(ref_path),
            allow_real_data=True,
            output=str(tmp_path / "should_not_write2.json"),
        )
    assert paths["queries"].read_bytes() == stale_bytes


@pytest.mark.django_db
def test_command_help_and_tuning_split_and_default_real_loader_guard(tmp_path: Path):
    help_text = (
        MeasureKeywordEffortCommand()
        .create_parser("manage.py", "measure_keyword_search_effort")
        .format_help()
    )
    assert "no thresholds note" in help_text.lower()
    assert "no finalist" in help_text.lower()

    eval_dir, split_hash, all_queries, paths = _setup_real_loader_fixture(tmp_path)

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

    grid_file = eval_dir / "national_bm25_tuning_results.json"
    _write_grid_json(
        grid_file, paths=paths, split_hash=split_hash, k1=2.0, b=0.75, epsilon=0.25, items_count=1
    )
    r1_tun = run_national_r1(
        eval_items=[all_queries[0]],
        all_query_items=all_queries,
        descriptions_path=paths["descriptions"],
        items_index_path=paths["items_index"],
        model_dirs={"e5": paths["corpus_vectors"]},
        query_dirs={"e5": paths["query_vectors"]},
        empty_dirs={"e5": paths["empty_vectors"]},
        queries_manifest_path=paths["queries_manifest"],
        queries_path=paths["queries"],
        split_name="tuning",
        split_hash=split_hash,
        synthetic=True,
        top_n=20,
        bm25_k1=2.0,
        bm25_b=0.75,
        bm25_epsilon=0.25,
        n_bootstrap_resamples=10,
        seed=42,
        length_tokenizer=WhitespaceSpecialTokenizer(),
        skip_r2=True,
    )
    ref_tun = tmp_path / "ref_tun.json"
    ref_tun.write_text(json.dumps(r1_tun), encoding="utf-8")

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
        bm25_grid_output=str(grid_file),
        reference_output=str(ref_tun),
        allow_real_data=True,
        output=str(out_tuning),
    )
    payload = json.loads(out_tuning.read_text(encoding="utf-8"))
    assert payload["split"] == "tuning"
    assert payload["split_hash"] == split_hash
    assert list(payload["per_item"].keys()) == ["repA_1"]
