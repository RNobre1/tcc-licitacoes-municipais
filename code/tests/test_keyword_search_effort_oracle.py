"""Independent pure-Python + rank_bm25 oracle regression tests for keyword search effort."""

from __future__ import annotations

import random
import re
import unicodedata
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from rank_bm25 import BM25Okapi

import evaluation.battery.keyword_effort as ke
from evaluation.battery.bm25_replica import tokenize_bm25
from evaluation.battery.keyword_effort import expected_rank_bounds, run_keyword_search_effort
from evaluation.benchmark import (
    ALLOWED_MODALITIES,
    PublicItemSim,
    compose_query_text,
    compute_expected_recall_at_k_from_groups,
    survey_date_window,
)
from tests.battery_test_helpers import build_synthetic_battery

_WORDS = [
    "Caneta",
    "caneta",
    "esferográfica",
    "azul",
    "Ar-condicionado",
    "12000",
    "BTU",
    "funerária",
    "Funerario",
    "serviço",
    "caderno",
    "papel",
    "A4",
    "75g/m²",
    "pão",
    "de",
    "queijo",
    "ÁGUA",
    "mineral",
    "parafuso",
    "para",
    "caneta_bic",
]

_QUERY_BITS = [
    "caneta",
    "funer",
    "agua",
    "pao",
    "12",
    "a4",
    "ar condicionado",
    "arcondicionado",
    "para",
    "parafuso",
    "queijo",
    "de",
    "mineral água",
    "bic",
    "75g",
    "m2",
    "esferografica",
    "caderno papel",
    "zzz",
    "BTU 12000",
]


def _norm(text: str) -> str:
    return "".join(
        ch for ch in unicodedata.normalize("NFKD", text) if not unicodedata.combining(ch)
    ).casefold()


def _toks(query: str) -> list[str]:
    return [tok for tok in re.split(r"[\W_]+", _norm(query)) if tok]


def _build_case(seed: int, tmp_path: Path):
    rng = random.Random(seed)
    survey = date(2026, 6, 1)
    start, end = survey_date_window(survey)
    distinct = []
    for _ in range(12):
        n_words = rng.randint(1, 4)
        distinct.append(" ".join(rng.choice(_WORDS) for _ in range(n_words)))
    corpus = []
    for pk in range(1, 61):
        desc = "" if rng.random() < 0.06 else rng.choice(distinct)
        roll = rng.random()
        if roll < 0.12:
            pub = end + timedelta(days=rng.randint(1, 20))
        elif roll < 0.24:
            pub = start - timedelta(days=rng.randint(1, 20))
        else:
            pub = start + timedelta(days=rng.randint(0, (end - start).days))
        modality = 99 if rng.random() < 0.08 else rng.choice(ALLOWED_MODALITIES)
        corpus.append(
            PublicItemSim(
                id=pk,
                description=desc,
                unit="UNIDADE",
                published_on=pub,
                modality=modality,
                price=Decimal("5.00"),
            )
        )
    queries = []
    for qi in range(6):
        short = rng.choice(_QUERY_BITS)
        spec = rng.choice(["", "azul", "serviço completo", "de água", "x"])
        gt = set(rng.sample(range(1, 61), rng.randint(1, 8)))
        queries.append(
            {
                "item_id": f"q{qi}",
                "short_description": short,
                "description": compose_query_text(short, spec),
                "unit": "UNIDADE",
                "survey_date": survey,
                "chosen_prices": [Decimal("5.00")],
                "ground_truth": gt,
            }
        )
    paths = build_synthetic_battery(corpus, queries, tmp_path)
    return corpus, queries, paths, (start, end)


def _oracle_exact(corpus, query, window, kind):
    start, end = window
    text = (
        query["short_description"]
        if kind == "name"
        else compose_query_text(query["short_description"], query["description"])
    )
    qt = _toks(text)
    in_cq = [
        it for it in corpus if it.modality in ALLOWED_MODALITIES and start <= it.published_on <= end
    ]
    if not qt:
        return 0, 0, 0, 0
    matched = [it for it in in_cq if it.description and all(t in _norm(it.description) for t in qt)]
    gt = query["ground_truth"]
    n_val = len(matched)
    r_val = sum(1 for it in matched if it.id in gt)
    n_distinct = len({it.description for it in matched})
    r_distinct = len({it.description for it in matched if it.id in gt})
    return n_val, r_val, n_distinct, r_distinct


def _groups_from_scores(scores_by_item, gt_ids):
    by_score: dict[float, list[int]] = {}
    for item_id, score in scores_by_item:
        by_score.setdefault(round(float(score), 12), []).append(item_id)
    groups = []
    for score in sorted(by_score, reverse=True):
        ids = by_score[score]
        groups.append((len(ids), sum(1 for item_id in ids if item_id in gt_ids)))
    return groups


def _oracle_bm25_groups(corpus, query, window):
    start, end = window
    in_cq = [
        it for it in corpus if it.modality in ALLOWED_MODALITIES and start <= it.published_on <= end
    ]
    docs = [tokenize_bm25(it.description) for it in in_cq]
    bm = BM25Okapi(docs, k1=2.0, b=0.75, epsilon=0.25)
    qtext = compose_query_text(query["short_description"], query["description"])
    scores = bm.get_scores(tokenize_bm25(qtext))
    return _groups_from_scores(
        list(zip((it.id for it in in_cq), scores, strict=True)), query["ground_truth"]
    )


def _axis(text: str) -> int:
    low = text.lower()
    if "caneta" in low:
        return 0
    if "caderno" in low:
        return 1
    if low.strip():
        return 2
    return 3


def _oracle_e5_groups(corpus, query, window):
    start, end = window
    in_cq = [
        it for it in corpus if it.modality in ALLOWED_MODALITIES and start <= it.published_on <= end
    ]
    qa = _axis(query["description"])
    same = [it for it in in_cq if _axis(it.description) == qa]
    diff = [it for it in in_cq if _axis(it.description) != qa]
    gt = query["ground_truth"]
    groups = []
    if same:
        groups.append((len(same), sum(1 for it in same if it.id in gt)))
    if diff:
        groups.append((len(diff), sum(1 for it in diff if it.id in gt)))
    return groups


@pytest.mark.parametrize("block_size", [1, 2, 3, 250_000])
@pytest.mark.parametrize("seed", list(range(25)))
def test_oracle_regression(seed: int, block_size: int, tmp_path: Path, monkeypatch):
    monkeypatch.setattr(ke, "_DESC_BLOCK_SIZE", block_size)
    corpus, queries, paths, window = _build_case(seed, tmp_path)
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
        split_hash="h",
        synthetic=True,
        bm25_k1=2.0,
        bm25_b=0.75,
        bm25_epsilon=0.25,
    )
    for q in queries:
        pi = res["per_item"][q["item_id"]]
        for kind in ("name", "full"):
            n_val, r_val, n_dist, r_dist = _oracle_exact(corpus, q, window, kind)
            ex = pi["exact"][kind]
            assert (
                ex["N"],
                ex["r"],
                ex["N_distinct_descriptions"],
                ex["r_distinct_descriptions"],
            ) == (n_val, r_val, n_dist, r_dist), (seed, block_size, q["item_id"], kind)
            assert ex["bounds"] == (expected_rank_bounds([(n_val, r_val)]) if r_val else None)
        for method, gfun in (("bm25", _oracle_bm25_groups), ("e5", _oracle_e5_groups)):
            groups = gfun(corpus, q, window)
            exp_bounds = expected_rank_bounds(groups)
            got = pi["methods"][method]["bounds"]
            if exp_bounds is None:
                assert got is None
            else:
                for which in ("first", "last"):
                    for fld in ("expected", "best", "worst"):
                        assert got[which][fld] == pytest.approx(exp_bounds[which][fld]), (
                            seed,
                            block_size,
                            q["item_id"],
                            method,
                            which,
                            fld,
                        )
            total_rel = len(q["ground_truth"])
            for kind in ("name", "full"):
                n_val = pi["exact"][kind]["N"]
                eq = pi["methods"][method]["recall_at_equal_effort"][kind]
                if n_val == 0:
                    assert eq is None
                else:
                    assert eq == pytest.approx(
                        compute_expected_recall_at_k_from_groups(groups, total_rel, k=n_val)
                    )
