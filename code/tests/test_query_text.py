"""Unit tests for query_text composition (C22) across benchmark and export loaders."""

import json
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from evaluation.benchmark import compose_query_text, create_dataset_split
from evaluation.management.commands.check_bm25_replica import Command as CheckBm25Command
from evaluation.real_data import load_real_benchmark_items


def test_compose_query_text_handles_containment_empty_and_whitespace():
    # Name absent or empty
    assert compose_query_text(None, "Papel sulfite A4 75g") == "Papel sulfite A4 75g"
    assert compose_query_text("", "Papel sulfite A4 75g") == "Papel sulfite A4 75g"
    assert compose_query_text("   ", "Papel sulfite A4 75g") == "Papel sulfite A4 75g"

    # Name already contained in specification (exact and different case, prefix or middle)
    assert compose_query_text("Papel sulfite", "Papel sulfite A4 75g") == "Papel sulfite A4 75g"
    assert (
        compose_query_text("Caneta Azul", "CANETA AZUL esferografica ponta media")
        == "CANETA AZUL esferografica ponta media"
    )
    assert (
        compose_query_text("papel sulfite", "Resma de Papel Sulfite A4 branco")
        == "Resma de Papel Sulfite A4 branco"
    )

    # Name not contained in specification
    assert (
        compose_query_text("Papel Sulfite A4", "Gramatura 75g/m2 resma com 500 folhas")
        == "Papel Sulfite A4 Gramatura 75g/m2 resma com 500 folhas"
    )

    # Empty specification with a name -> name only, no trailing space
    assert compose_query_text("Grampeador metalico", "") == "Grampeador metalico"
    assert compose_query_text("Grampeador metalico", None) == "Grampeador metalico"
    assert compose_query_text("Grampeador metalico", "   ") == "Grampeador metalico"

    # Both empty
    assert compose_query_text("", "") == ""
    assert compose_query_text(None, None) == ""

    # Whitespace around both
    assert (
        compose_query_text("  Lapis Preto  ", "  Grafite HB numero 2  ")
        == "Lapis Preto Grafite HB numero 2"
    )
    assert (
        compose_query_text("  Lapis Preto  ", "  LAPIS PRETO grafite HB  ")
        == "LAPIS PRETO grafite HB"
    )


@pytest.mark.django_db
def test_load_real_benchmark_items_composes_query_text_in_both_lists(monkeypatch, tmp_path: Path):
    from django.conf import settings

    from ingestion.models import PublicItem

    repo_root = Path(__file__).resolve().parents[2]
    real_decision = repo_root / "TCC" / "decisões" / "2026-11-24-limiares-de-aceitacao-r1-r2.md"
    project_root = tmp_path / "repo"
    decision_copy = project_root / "TCC" / "decisões" / real_decision.name
    decision_copy.parent.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(settings, "BASE_DIR", project_root / "code")

    eval_dir = tmp_path / "avaliacao"
    eval_dir.mkdir(parents=True, exist_ok=True)

    # 3 items: tuning gets 2 items (with both non-contained and contained), measurement gets 1
    items_for_split = [
        {"item_id": "rep_syn_1", "report_id": "rep_syn", "item_kind": "product"},
        {"item_id": "rep_syn_2", "report_id": "rep_syn", "item_kind": "product"},
        {"item_id": "rep_syn_3", "report_id": "rep_syn", "item_kind": "product"},
    ]
    split = create_dataset_split(items_for_split, tuning_fraction=2 / 3, seed=42)
    assert len(split.tuning_items) == 2
    assert len(split.measurement_items) == 1

    decision_copy.write_text(
        f"---\nstatus: aceita\n---\nresumo SHA-256 `{split.sha256_hash}`\n",
        encoding="utf-8",
    )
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

    for idx, desc in (
        (1, "Papel sulfite A4 75g"),
        (2, "Caneta esferografica azul"),
        (3, "Grampeador metalico 25 folhas"),
    ):
        PublicItem.objects.create(
            cnpj="11111111000111",
            year=2026,
            purchase_sequence=100,
            item_number=idx,
            description=desc,
            unit="UNIDADE",
            quantity=Decimal("1"),
            estimated_unit_price=Decimal("10.00"),
            awarded_unit_price=None,
            secret_budget=False,
            published_on=date(2026, 5, 1),
            agency_name="Prefeitura Ficticia",
            agency_cnpj="11111111000111",
            state="PA",
            modality=6,
            item_kind="product",
        )

    (eval_dir / "ground_truth_resolved.json").write_text(
        json.dumps(
            {
                "resolved_items": {
                    f"rep_syn_it{idx}_p1": {
                        "cnpj": "11111111000111",
                        "year": 2026,
                        "purchase_sequence": 100,
                        "item_number": idx,
                        "found": True,
                        "item_kind": "product",
                    }
                    for idx in (1, 2, 3)
                }
            }
        ),
        encoding="utf-8",
    )

    (eval_dir / "rep_syn.json").write_text(
        json.dumps(
            {
                "report_id": "rep_syn",
                "survey_end": "15/06/2026",
                "items": [
                    {
                        "item_number": 1,
                        "short_description": "  Papel Sulfite A4  ",
                        "description": "  Resma 500 folhas 75g branco  ",
                        "unit": "UNIDADE",
                        "chosen_prices": [{"unit_price": "25.00"}],
                    },
                    {
                        "item_number": 2,
                        "short_description": "Caneta Azul",
                        "description": "CANETA AZUL esferografica 1.0mm",
                        "unit": "UNIDADE",
                        "chosen_prices": [{"unit_price": "2.00"}],
                    },
                    {
                        "item_number": 3,
                        "short_description": "Grampeador de Mesa",
                        "description": "Estrutura metalica para 25 folhas",
                        "unit": "UNIDADE",
                        "chosen_prices": [{"unit_price": "30.00"}],
                    },
                ],
            }
        ),
        encoding="utf-8",
    )

    dataset = load_real_benchmark_items(
        split_name="tuning",
        eval_dir=eval_dir,
        thresholds_note=None,
        finalist=None,
        tuning_output=None,
        report_pattern="rep_*.json",
        allow_real_data=True,
        base_dir=project_root / "code",
        collect_all_queries=True,
    )

    expected_by_id = {
        "rep_syn_1": "Papel Sulfite A4 Resma 500 folhas 75g branco",
        "rep_syn_2": "CANETA AZUL esferografica 1.0mm",
        "rep_syn_3": "Grampeador de Mesa Estrutura metalica para 25 folhas",
    }
    bench_by_id = {it["item_id"]: it["description"] for it in dataset.benchmark_items}
    assert set(bench_by_id.keys()) == set(split.tuning_items)
    for item_id, text in bench_by_id.items():
        assert text == expected_by_id[item_id]

    all_by_id = {it["item_id"]: it["description"] for it in dataset.all_query_items}
    assert all_by_id == expected_by_id


def test_check_bm25_replica_loader_composes_query_text(tmp_path: Path):
    eval_dir = tmp_path / "avaliacao"
    eval_dir.mkdir()
    (eval_dir / "rep_syn.json").write_text(
        json.dumps(
            {
                "report_id": "rep_syn",
                "survey_end": "15/06/2026",
                "items": [
                    {
                        "item_number": 1,
                        "short_description": "Grampeador Metalico",
                        "description": "Capacidade 25 folhas",
                    },
                    {
                        "item_number": 2,
                        "short_description": "Borracha Branca",
                        "description": "BORRACHA BRANCA escolar macia",
                    },
                ],
            }
        ),
        encoding="utf-8",
    )

    queries, default_date = CheckBm25Command()._load_queries_and_default_date(
        eval_dir, "rep_*.json"
    )
    assert default_date == date(2026, 6, 15)
    assert queries == [
        "Grampeador Metalico Capacidade 25 folhas",
        "BORRACHA BRANCA escolar macia",
    ]
