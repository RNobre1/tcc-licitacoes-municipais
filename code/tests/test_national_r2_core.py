"""Unit tests for the shared per-item R2 core and national R2 integration/CLI options."""

from __future__ import annotations

import json
import math
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from django.core.management import CommandError, call_command

from evaluation.benchmark import PublicItemSim, create_dataset_split
from tests.battery_test_helpers import WhitespaceSpecialTokenizer, build_synthetic_battery


def test_shared_r2_core_exact_price_only_and_system_tie_stream():
    """Shared evaluate_item_r2 computes exact price-only Recall@10 and keeps tie_rng stream."""
    from evaluation.benchmark import (
        R2FinalistCandidate,
        build_in_memory_price_only_group_provider,
        evaluate_item_r2,
    )

    whole_cq = [PublicItemSim(id=i, price=Decimal("10.00"), unit="UNIDADE") for i in range(1, 16)]
    gt_ids = {1, 15}
    provider = build_in_memory_price_only_group_provider(whole_cq, gt_ids, k=10)
    finalist_groups = [
        (
            0.9,
            [
                R2FinalistCandidate(id=i, price=Decimal("10.00"), unit="unidade")
                for i in range(1, 16)
            ],
        )
    ]

    is_easy, sys_r10, po_r10 = evaluate_item_r2(
        item_id="core_1",
        chosen_prices=[Decimal("10.00")],
        item_unit="UNIDADE",
        ground_truth_ids=gt_ids,
        finalist_score_groups=finalist_groups,
        price_only_group_provider=provider,
        sigmas=(0.0, 0.25),
        n_noise_draws=20,
        seed=42,
        top_n=15,
    )

    assert is_easy is True
    # 2 relevant out of 15 all tied at price 10.0 -> expected Recall@10 = (2 * (10 / 15)) / 2 = 2/3
    assert po_r10[0.0] == pytest.approx(10.0 / 15.0, abs=1e-12)
    assert po_r10[0.25] == pytest.approx(10.0 / 15.0, abs=1e-12)
    assert set(sys_r10.keys()) == {0.0, 0.25}


def test_run_national_r1_computes_r2_fields_and_removes_r2_status(tmp_path: Path):
    """run_national_r1 returns R2 blocks, constants, and omits r2_status."""
    from evaluation.battery.national import run_national_r1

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
            "item_id": "q1",
            "description": "caderno escolar",
            "unit": "UNIDADE",
            "survey_date": survey_day,
            "chosen_prices": [Decimal("12.00")],
            "ground_truth": {1},
        },
        {
            "item_id": "q2",
            "description": "caneta",
            "unit": "UNIDADE",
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
        n_noise_draws=15,
        n_bootstrap_resamples=50,
        seed=42,
        length_tokenizer=WhitespaceSpecialTokenizer(),
    )

    assert "r2_status" not in res
    assert res["constants"]["n_noise_draws"] == 15
    assert res["constants"]["r2_tie_break_seed"] == 42
    assert isinstance(res["r2"], dict)
    assert set(res["r2"].keys()) == {"g_sigma", "price_only_baseline", "easy_items_count"}
    assert set(res["r2"]["g_sigma"].keys()) == {"0.0", "0.1", "0.25", "0.5", "1.0"}
    assert res["r2"]["easy_items_count"] == 2
    assert isinstance(res["r2_acceptance"], dict)
    assert set(res["r2_acceptance"].keys()) == {"accepted", "sigma_025_ci", "hard_gain_ci"}


@pytest.mark.django_db
def test_run_national_benchmark_exposes_noise_draws_cli_option(monkeypatch, tmp_path: Path):
    """CLI exposes --noise-draws (default 200) and forwards it into constants.n_noise_draws."""
    from ingestion.models import PublicItem

    corpus = [
        PublicItemSim(
            id=idx,
            description="caderno azul" if idx == 1 else f"item diverso {idx}",
            unit="UNIDADE",
            published_on=date(2026, 5, 10),
            modality=6,
            price=Decimal("10.00") if idx == 1 else Decimal("50.00"),
        )
        for idx in range(1, 15)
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
            "description": "caderno azul",
            "unit": "UNIDADE",
            "survey_date": date(2026, 6, 1),
            "chosen_prices": [Decimal("10.00")],
            "ground_truth": {1},
        },
        {
            "item_id": "rep1_2",
            "description": "caderno azul",
            "unit": "UNIDADE",
            "survey_date": date(2026, 6, 1),
            "chosen_prices": [Decimal("10.00")],
            "ground_truth": {1},
        },
        {
            "item_id": "rep2_1",
            "description": "caderno azul",
            "unit": "UNIDADE",
            "survey_date": date(2026, 6, 1),
            "chosen_prices": [Decimal("10.00")],
            "ground_truth": {1},
        },
    ]

    split = create_dataset_split(queries, tuning_fraction=0.67, seed=42)
    eval_dir = tmp_path / "eval"
    eval_dir.mkdir()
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
    by_report: dict[str, dict] = {}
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
        rep = by_report.setdefault(
            rep_id,
            {
                "report_id": rep_id,
                "survey_end": q["survey_date"].strftime("%d/%m/%Y"),
                "items": [],
            },
        )
        rep["items"].append(
            {
                "item_number": int(it_num_str),
                "description": q["description"],
                "unit": q["unit"],
                "chosen_prices": [{"unit_price": str(p)} for p in q["chosen_prices"]],
            }
        )
    (eval_dir / "ground_truth_resolved.json").write_text(
        json.dumps({"resolved_items": resolved_items}), encoding="utf-8"
    )
    for rep_id, payload in by_report.items():
        (eval_dir / f"report_{rep_id}.json").write_text(json.dumps(payload), encoding="utf-8")

    note_path = tmp_path / "synthetic-thresholds.md"
    note_path.write_text("---\nstatus: aceita\n---\n", encoding="utf-8")

    monkeypatch.setattr(
        "evaluation.management.commands.run_national_benchmark.load_length_tokenizer",
        lambda *, model, revision: WhitespaceSpecialTokenizer(),
    )
    monkeypatch.setattr(
        "evaluation.management.commands.run_national_benchmark.check_thresholds_note_guard",
        lambda _p, split_hash=None, tuning_output_hash=None: "synthetic note",
    )

    paths = build_synthetic_battery(corpus, queries, tmp_path / "battery")
    out_file = eval_dir / "tuning_r2.json"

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
        output=str(out_file),
        noise_draws=12,
        allow_real_data=True,
    )
    data = json.loads(out_file.read_text(encoding="utf-8"))
    assert data["constants"]["n_noise_draws"] == 12
    assert "r2_status" not in data

    with pytest.raises(CommandError, match="noise-draws"):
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
            noise_draws=0,
            allow_real_data=True,
        )


def test_price_log_distance_single_source_and_scan_guard():
    """Rounded log distance has one defining module in code/evaluation/ and no literal copies."""
    import re

    import evaluation.benchmark as benchmark_mod
    from evaluation.battery import price_index
    from evaluation.battery.price_index import PRICE_LOG_DISTANCE_DECIMALS, price_log_distance

    assert PRICE_LOG_DISTANCE_DECIMALS == 9
    assert price_log_distance(12.5, 10.0) == round(abs(math.log(12.5 / 10.0)), 9)

    # Oracles live in tests/r2_reference_oracles.py, no longer in production benchmark module
    assert not hasattr(benchmark_mod, "rank_by_price_only")
    assert not hasattr(benchmark_mod, "classify_easy_hard_items")

    eval_root = Path(price_index.__file__).resolve().parent.parent
    defining_path = Path(price_index.__file__).resolve()
    pattern = re.compile(r"round\s*\(\s*abs\s*\(\s*(?:math\.)?log\b")

    offenders: list[str] = []
    defining_hits = 0
    for py_file in sorted(eval_root.rglob("*.py")):
        matches = pattern.findall(py_file.read_text(encoding="utf-8"))
        if py_file.resolve() == defining_path:
            defining_hits = len(matches)
        elif matches:
            offenders.append(str(py_file.relative_to(eval_root)))

    assert defining_hits == 1
    assert offenders == []
