"""Tests for deriving and pinning BM25 parameters across grid, tuning, and measurement."""

from __future__ import annotations

import hashlib
import io
import json
from datetime import date
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

import pytest
from django.core.management import CommandError, call_command

from evaluation.battery.national import run_bm25_grid_tuning, run_national_r1
from evaluation.benchmark import (
    PublicItemSim,
    check_thresholds_note_guard,
    create_dataset_split,
)
from evaluation.management.commands.run_national_benchmark import Command as RunNationalCommand
from evaluation.real_data import resolve_bm25_params
from tests.battery_test_helpers import WhitespaceSpecialTokenizer, build_synthetic_battery


def _make_battery_fixture(tmp_path: Path):
    survey_day = date(2026, 6, 1)
    corpus = [
        PublicItemSim(
            id=1,
            description="caderno escolar brochura 96 folhas",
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
        *(
            [
                PublicItemSim(
                    id=idx,
                    description="material diverso papelaria",
                    unit="UNIDADE",
                    published_on=date(2026, 5, 12),
                    modality=6,
                    price=Decimal("5.00"),
                )
                for idx in range(10, 22)
            ]
        ),
    ]
    queries = [
        {
            "item_id": "rep_1_1",
            "description": "caderno escolar brochura",
            "unit": "UNIDADE",
            "survey_date": survey_day,
            "chosen_prices": [Decimal("12.00")],
            "ground_truth": {1},
        },
        {
            "item_id": "rep_1_2",
            "description": "caneta azul",
            "unit": "UNIDADE",
            "survey_date": survey_day,
            "chosen_prices": [Decimal("2.50")],
            "ground_truth": {2},
        },
    ]
    paths = build_synthetic_battery(corpus, queries, tmp_path)
    return queries, paths


def _manifest_sha256(artifact_path: Path) -> str:
    return hashlib.sha256(Path(f"{artifact_path}.manifest.json").read_bytes()).hexdigest()


def _write_grid_json(
    path: Path,
    *,
    paths: dict[str, Path],
    split: str = "tuning",
    synthetic: bool = False,
    split_hash: str = "split-hash-1",
    k1: float = 0.9,
    b: float = 0.4,
    epsilon: float = 0.3,
    rule: str = "highest_mean_recall_at_10",
    top_n: int | None = 20,
    items_count: int | None = 2,
    descriptions_manifest_sha256: str | None = None,
    items_manifest_sha256: str | None = None,
    queries_manifest_sha256: str | None = "stale-queries-sha",
    include_provenance: bool = True,
) -> str:
    desc_sha = (
        _manifest_sha256(paths["descriptions"])
        if descriptions_manifest_sha256 is None
        else descriptions_manifest_sha256
    )
    items_sha = (
        _manifest_sha256(paths["items_index"])
        if items_manifest_sha256 is None
        else items_manifest_sha256
    )
    payload: dict = {
        "split": split,
        "synthetic": synthetic,
        "split_hash": split_hash,
        "selected": {
            "k1": k1,
            "b": b,
            "epsilon": epsilon,
            "metrics": {"recall_at_10": 0.75, "mrr_at_20": 0.5},
            "tie_sensitivity": {"recall_at_10": 0.0, "mrr_at_20": 0.0, "r2_pool": 0.0},
            "rule": rule,
        },
    }
    if top_n is not None:
        payload["top_n"] = top_n
    if items_count is not None:
        payload["items_count"] = items_count
    if include_provenance:
        prov: dict = {}
        if desc_sha != "__OMIT__":
            prov["descriptions_manifest_sha256"] = desc_sha
        if items_sha != "__OMIT__":
            prov["items_manifest_sha256"] = items_sha
        if queries_manifest_sha256 is not None:
            prov["queries_manifest_sha256"] = queries_manifest_sha256
        payload["provenance"] = prov

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _dataset_stub(
    queries,
    *,
    split_hash: str = "split-hash-1",
    finalist: str | None = None,
    tuning_output_path: Path | None = None,
    tuning_output_data: dict | None = None,
):
    return type(
        "Dataset",
        (),
        {
            "benchmark_items": queries,
            "all_query_items": queries,
            "split_hash": split_hash,
            "finalist": finalist,
            "tuning_output_path": tuning_output_path,
            "tuning_output_data": tuning_output_data,
        },
    )()


def _queries_manifest_stub(queries, paths):
    q_manifest = json.loads(paths["queries_manifest"].read_text(encoding="utf-8"))
    ep_manifest = json.loads(
        Path(f"{paths['queries'].parent / 'empty_passage.jsonl.gz'}.manifest.json").read_text(
            encoding="utf-8"
        )
    )
    return {
        "rows": len(queries),
        "file_sha256": q_manifest["file_sha256"],
        "empty_passage_path": paths["queries"].parent / "empty_passage.jsonl.gz",
        "empty_passage_file_sha256": ep_manifest["file_sha256"],
    }


def _patch_command_io(
    queries,
    paths,
    *,
    split_hash: str = "split-hash-1",
    finalist: str | None = None,
    tuning_output_path: Path | None = None,
    tuning_output_data: dict | None = None,
):
    return (
        patch(
            "evaluation.management.commands.run_national_benchmark.load_real_benchmark_items",
            autospec=True,
            return_value=_dataset_stub(
                queries,
                split_hash=split_hash,
                finalist=finalist,
                tuning_output_path=tuning_output_path,
                tuning_output_data=tuning_output_data,
            ),
        ),
        patch(
            "evaluation.management.commands.run_national_benchmark.write_queries_jsonl_gz",
            autospec=True,
            return_value=_queries_manifest_stub(queries, paths),
        ),
        patch(
            "evaluation.management.commands.run_national_benchmark.load_length_tokenizer",
            autospec=True,
            return_value=WhitespaceSpecialTokenizer(),
        ),
        patch(
            "evaluation.management.commands.run_national_benchmark.check_thresholds_note_guard",
            autospec=True,
            return_value="accepted",
        ),
    )


def test_manual_bm25_flags_default_to_none():
    parser = RunNationalCommand().create_parser("manage.py", "run_national_benchmark")
    parsed = parser.parse_args([])
    assert parsed.bm25_k1 is None
    assert parsed.bm25_b is None
    assert parsed.bm25_epsilon is None
    assert parsed.bm25_grid_output is None


def test_real_tuning_run_without_grid_flag_is_refused(tmp_path: Path):
    queries, paths = _make_battery_fixture(tmp_path / "battery")
    p1, p2, p3, p4 = _patch_command_io(queries, paths)
    with p1, p2, p3, p4, pytest.raises(CommandError, match="bm25-grid-output"):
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
            allow_real_data=True,
            skip_r2=True,
        )


def test_grid_split_hash_mismatch_is_refused(tmp_path: Path):
    queries, paths = _make_battery_fixture(tmp_path / "battery")
    grid_file = tmp_path / "grid.json"
    _write_grid_json(
        grid_file, paths=paths, split="tuning", synthetic=False, split_hash="wrong-hash"
    )

    p1, p2, p3, p4 = _patch_command_io(queries, paths, split_hash="expected-hash")
    with p1, p2, p3, p4, pytest.raises(CommandError, match="split_hash"):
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
            allow_real_data=True,
            skip_r2=True,
        )


def test_grid_split_measurement_is_refused(tmp_path: Path):
    queries, paths = _make_battery_fixture(tmp_path / "battery")
    grid_file = tmp_path / "grid.json"
    _write_grid_json(
        grid_file, paths=paths, split="measurement", synthetic=False, split_hash="split-hash-1"
    )

    p1, p2, p3, p4 = _patch_command_io(queries, paths, split_hash="split-hash-1")
    with p1, p2, p3, p4, pytest.raises(CommandError, match="tuning"):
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
            allow_real_data=True,
            skip_r2=True,
        )


@pytest.mark.parametrize(
    ("allow_real", "grid_synthetic"),
    [
        (True, True),
        (False, False),
    ],
)
def test_grid_synthetic_mismatch_is_refused(tmp_path: Path, allow_real: bool, grid_synthetic: bool):
    queries, paths = _make_battery_fixture(tmp_path / "battery")
    grid_file = tmp_path / "grid.json"
    _write_grid_json(
        grid_file,
        paths=paths,
        split="tuning",
        synthetic=grid_synthetic,
        split_hash="split-hash-1",
    )

    p1, p2, p3, p4 = _patch_command_io(queries, paths, split_hash="split-hash-1")
    with p1, p2, p3, p4, pytest.raises(CommandError, match="synthetic"):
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
            allow_real_data=allow_real,
            skip_r2=True,
        )


def test_grid_descriptions_manifest_sha256_mismatch_is_refused(tmp_path: Path):
    queries, paths = _make_battery_fixture(tmp_path / "battery")
    grid_file = tmp_path / "grid.json"
    _write_grid_json(
        grid_file,
        paths=paths,
        descriptions_manifest_sha256="0" * 64,
    )

    p1, p2, p3, p4 = _patch_command_io(queries, paths, split_hash="split-hash-1")
    with p1, p2, p3, p4, pytest.raises(CommandError, match="descriptions_manifest_sha256"):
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
            allow_real_data=True,
            skip_r2=True,
        )


def test_grid_items_manifest_sha256_mismatch_is_refused(tmp_path: Path):
    queries, paths = _make_battery_fixture(tmp_path / "battery")
    grid_file = tmp_path / "grid.json"
    _write_grid_json(
        grid_file,
        paths=paths,
        items_manifest_sha256="f" * 64,
    )

    p1, p2, p3, p4 = _patch_command_io(queries, paths, split_hash="split-hash-1")
    with p1, p2, p3, p4, pytest.raises(CommandError, match="items_manifest_sha256"):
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
            allow_real_data=True,
            skip_r2=True,
        )


def test_grid_top_n_mismatch_is_refused(tmp_path: Path):
    queries, paths = _make_battery_fixture(tmp_path / "battery")
    grid_file = tmp_path / "grid.json"
    _write_grid_json(grid_file, paths=paths, top_n=10)

    p1, p2, p3, p4 = _patch_command_io(queries, paths, split_hash="split-hash-1")
    with p1, p2, p3, p4, pytest.raises(CommandError, match="top_n"):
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
            top_n=20,
            bm25_grid_output=str(grid_file),
            allow_real_data=True,
            skip_r2=True,
        )


def test_grid_items_count_mismatch_is_refused(tmp_path: Path):
    queries, paths = _make_battery_fixture(tmp_path / "battery")
    grid_file = tmp_path / "grid.json"
    _write_grid_json(grid_file, paths=paths, items_count=99)

    p1, p2, p3, p4 = _patch_command_io(queries, paths, split_hash="split-hash-1")
    with p1, p2, p3, p4, pytest.raises(CommandError, match="items_count"):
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
            allow_real_data=True,
            skip_r2=True,
        )


@pytest.mark.parametrize(
    ("grid_overrides", "match_pattern"),
    [
        ({"include_provenance": False}, "provenance"),
        ({"descriptions_manifest_sha256": "__OMIT__"}, "descriptions_manifest_sha256"),
        ({"items_manifest_sha256": "__OMIT__"}, "items_manifest_sha256"),
        ({"top_n": None}, "top_n"),
        ({"items_count": None}, "items_count"),
        ({"top_n": True}, "top_n"),
        ({"items_count": True}, "items_count"),
    ],
)
def test_grid_missing_or_malformed_stale_guard_fields_is_refused(
    tmp_path: Path, grid_overrides: dict, match_pattern: str
):
    queries, paths = _make_battery_fixture(tmp_path / "battery")
    grid_file = tmp_path / "grid.json"
    _write_grid_json(grid_file, paths=paths, **grid_overrides)

    p1, p2, p3, p4 = _patch_command_io(queries, paths, split_hash="split-hash-1")
    with p1, p2, p3, p4, pytest.raises(CommandError, match=match_pattern):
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
            allow_real_data=True,
            skip_r2=True,
        )


@pytest.mark.parametrize(
    ("cli_kwargs", "flag_label"),
    [
        ({"bm25_k1": 2.0}, "bm25-k1"),
        ({"bm25_b": 0.9}, "bm25-b"),
        ({"bm25_epsilon": 0.1}, "bm25-epsilon"),
    ],
)
def test_conflicting_manual_flags_refused_on_tuning(
    tmp_path: Path, cli_kwargs: dict[str, float], flag_label: str
):
    queries, paths = _make_battery_fixture(tmp_path / "battery")
    grid_file = tmp_path / "grid.json"
    _write_grid_json(
        grid_file,
        paths=paths,
        split="tuning",
        synthetic=False,
        split_hash="split-hash-1",
        k1=0.9,
        b=0.4,
        epsilon=0.3,
    )

    p1, p2, p3, p4 = _patch_command_io(queries, paths, split_hash="split-hash-1")
    with p1, p2, p3, p4, pytest.raises(CommandError, match=flag_label):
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
            allow_real_data=True,
            skip_r2=True,
            **cli_kwargs,
        )


@pytest.mark.parametrize(
    ("cli_kwargs", "flag_label"),
    [
        ({"bm25_k1": 2.0}, "bm25-k1"),
        ({"bm25_b": 0.9}, "bm25-b"),
        ({"bm25_epsilon": 0.1}, "bm25-epsilon"),
    ],
)
def test_conflicting_manual_flags_refused_on_measurement(
    tmp_path: Path, cli_kwargs: dict[str, float], flag_label: str
):
    queries, paths = _make_battery_fixture(tmp_path / "battery")
    tuning_payload = {
        "split": "tuning",
        "synthetic": False,
        "split_hash": "split-hash-1",
        "provenance": {
            "descriptions_manifest_sha256": _manifest_sha256(paths["descriptions"]),
            "items_manifest_sha256": _manifest_sha256(paths["items_index"]),
            "bm25_replica": {
                "implementation": "SparseBM25Corpus (rank_bm25==0.2.2)",
                "k1": 0.9,
                "b": 0.4,
                "epsilon": 0.3,
            },
            "bm25_grid": {
                "file": "national_bm25_tuning_results.json",
                "sha256": "a" * 64,
                "selected": {"k1": 0.9, "b": 0.4, "epsilon": 0.3},
                "rule": "highest_mean_recall_at_10",
            },
        },
    }
    tuning_out = tmp_path / "national_benchmark_tuning_results.json"
    tuning_out.write_text(json.dumps(tuning_payload), encoding="utf-8")
    note_path = tmp_path / "note.md"
    note_path.write_text("accepted", encoding="utf-8")

    p1, p2, p3, p4 = _patch_command_io(
        queries,
        paths,
        split_hash="split-hash-1",
        finalist="e5",
        tuning_output_path=tuning_out,
        tuning_output_data=tuning_payload,
    )
    with p1, p2, p3, p4, pytest.raises(CommandError, match=flag_label):
        call_command(
            "run_national_benchmark",
            split="measurement",
            eval_dir=str(tmp_path),
            thresholds_note=str(note_path),
            tuning_output=str(tuning_out),
            finalist="e5",
            descriptions=str(paths["descriptions"]),
            items_index=str(paths["items_index"]),
            queries_output=str(paths["queries"]),
            model_dir=[f"e5={paths['corpus_vectors']}"],
            query_dir=[f"e5={paths['query_vectors']}"],
            empty_dir=[f"e5={paths['empty_vectors']}"],
            allow_real_data=True,
            skip_r2=True,
            **cli_kwargs,
        )


@pytest.mark.parametrize(
    "provenance_payload",
    [
        {},
        {"bm25_replica": None},
        {"bm25_replica": {"k1": 1.2, "b": 0.4}},
        {"bm25_replica": {"k1": True, "b": 0.4, "epsilon": 0.25}},
        {"bm25_replica": {"k1": "1.2", "b": 0.4, "epsilon": 0.25}},
    ],
)
def test_measurement_refuses_missing_or_malformed_bm25_replica(
    tmp_path: Path, provenance_payload: dict
):
    queries, paths = _make_battery_fixture(tmp_path / "battery")
    tuning_payload = {
        "split": "tuning",
        "synthetic": False,
        "split_hash": "split-hash-1",
        "provenance": provenance_payload,
    }
    tuning_out = tmp_path / "national_benchmark_tuning_results.json"
    tuning_out.write_text(json.dumps(tuning_payload), encoding="utf-8")
    note_path = tmp_path / "note.md"
    note_path.write_text("accepted", encoding="utf-8")

    p1, p2, p3, p4 = _patch_command_io(
        queries,
        paths,
        split_hash="split-hash-1",
        finalist="e5",
        tuning_output_path=tuning_out,
        tuning_output_data=tuning_payload,
    )
    with p1, p2, p3, p4, pytest.raises(CommandError, match="bm25_replica"):
        call_command(
            "run_national_benchmark",
            split="measurement",
            eval_dir=str(tmp_path),
            thresholds_note=str(note_path),
            tuning_output=str(tuning_out),
            finalist="e5",
            descriptions=str(paths["descriptions"]),
            items_index=str(paths["items_index"]),
            queries_output=str(paths["queries"]),
            model_dir=[f"e5={paths['corpus_vectors']}"],
            query_dir=[f"e5={paths['query_vectors']}"],
            empty_dir=[f"e5={paths['empty_vectors']}"],
            allow_real_data=True,
            skip_r2=True,
        )


def test_happy_path_tuning_and_measurement_derive_params_and_provenance(tmp_path: Path):
    queries, paths = _make_battery_fixture(tmp_path / "battery")
    grid_file = tmp_path / "national_bm25_tuning_results.json"
    grid_sha = _write_grid_json(
        grid_file,
        paths=paths,
        split="tuning",
        synthetic=False,
        split_hash="split-hash-1",
        k1=0.9,
        b=0.4,
        epsilon=0.3,
        rule="tie_broken_by_higher_mrr_at_20",
        queries_manifest_sha256="different-queries-sha-ignored",
    )

    tuning_out = tmp_path / "national_benchmark_tuning_results.json"
    p1, p2, p3, p4 = _patch_command_io(queries, paths, split_hash="split-hash-1")
    with (
        p1,
        p2,
        p3,
        p4,
        patch(
            "evaluation.management.commands.run_national_benchmark.run_national_r1",
            autospec=True,
            wraps=run_national_r1,
        ) as spy_r1,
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
            output=str(tuning_out),
            allow_real_data=True,
            skip_r2=True,
        )

    assert spy_r1.call_count == 1
    assert spy_r1.call_args.kwargs["bm25_k1"] == 0.9
    assert spy_r1.call_args.kwargs["bm25_b"] == 0.4
    assert spy_r1.call_args.kwargs["bm25_epsilon"] == 0.3

    tuning_payload = json.loads(tuning_out.read_text(encoding="utf-8"))
    assert tuning_payload["provenance"]["bm25_replica"]["k1"] == 0.9
    assert tuning_payload["provenance"]["bm25_replica"]["b"] == 0.4
    assert tuning_payload["provenance"]["bm25_replica"]["epsilon"] == 0.3
    expected_grid_block = {
        "file": "national_bm25_tuning_results.json",
        "sha256": grid_sha,
        "selected": {"k1": 0.9, "b": 0.4, "epsilon": 0.3},
        "rule": "tie_broken_by_higher_mrr_at_20",
    }
    assert tuning_payload["provenance"]["bm25_grid"] == expected_grid_block

    # Measurement derives BM25 params from tuning_output's provenance.bm25_replica
    # and copies bm25_grid into measurement provenance.
    note_path = tmp_path / "note.md"
    note_path.write_text("accepted", encoding="utf-8")
    meas_out = tmp_path / "national_benchmark_measurement_results.json"

    mp1, mp2, mp3, mp4 = _patch_command_io(
        queries,
        paths,
        split_hash="split-hash-1",
        finalist="e5",
        tuning_output_path=tuning_out,
        tuning_output_data=tuning_payload,
    )
    with (
        mp1,
        mp2,
        mp3,
        mp4,
        patch(
            "evaluation.management.commands.run_national_benchmark.run_national_r1",
            autospec=True,
            wraps=run_national_r1,
        ) as spy_meas_r1,
    ):
        call_command(
            "run_national_benchmark",
            split="measurement",
            eval_dir=str(tmp_path),
            thresholds_note=str(note_path),
            tuning_output=str(tuning_out),
            finalist="e5",
            descriptions=str(paths["descriptions"]),
            items_index=str(paths["items_index"]),
            queries_output=str(paths["queries"]),
            model_dir=[f"e5={paths['corpus_vectors']}"],
            query_dir=[f"e5={paths['query_vectors']}"],
            empty_dir=[f"e5={paths['empty_vectors']}"],
            bm25_k1=0.9,
            bm25_b=0.4,
            bm25_epsilon=0.3,
            output=str(meas_out),
            allow_real_data=True,
            skip_r2=True,
        )

    assert spy_meas_r1.call_count == 1
    assert spy_meas_r1.call_args.kwargs["bm25_k1"] == 0.9
    assert spy_meas_r1.call_args.kwargs["bm25_b"] == 0.4
    assert spy_meas_r1.call_args.kwargs["bm25_epsilon"] == 0.3

    meas_payload = json.loads(meas_out.read_text(encoding="utf-8"))
    assert meas_payload["provenance"]["bm25_replica"]["k1"] == 0.9
    assert meas_payload["provenance"]["bm25_replica"]["b"] == 0.4
    assert meas_payload["provenance"]["bm25_replica"]["epsilon"] == 0.3
    assert meas_payload["provenance"]["bm25_grid"] == expected_grid_block


def test_synthetic_tuning_fallback_uses_default_bm25_params(tmp_path: Path):
    queries, paths = _make_battery_fixture(tmp_path / "battery")
    out_file = tmp_path / "synthetic_tuning.json"

    p1, p2, p3, p4 = _patch_command_io(queries, paths, split_hash="split-hash-1")
    with (
        p1,
        p2,
        p3,
        p4,
        patch(
            "evaluation.management.commands.run_national_benchmark.run_national_r1",
            autospec=True,
            wraps=run_national_r1,
        ) as spy_r1,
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
            output=str(out_file),
            allow_real_data=False,
            skip_r2=True,
        )

    assert spy_r1.call_count == 1
    assert spy_r1.call_args.kwargs["bm25_k1"] == 1.5
    assert spy_r1.call_args.kwargs["bm25_b"] == 0.75
    assert spy_r1.call_args.kwargs["bm25_epsilon"] == 0.25

    payload = json.loads(out_file.read_text(encoding="utf-8"))
    assert payload["provenance"]["bm25_replica"]["k1"] == 1.5
    assert payload["provenance"]["bm25_replica"]["b"] == 0.75
    assert payload["provenance"]["bm25_replica"]["epsilon"] == 0.25
    assert "bm25_grid" not in payload["provenance"]


def test_matching_manual_flags_succeed_on_tuning(tmp_path: Path):
    queries, paths = _make_battery_fixture(tmp_path / "battery")
    grid_file = tmp_path / "grid.json"
    _write_grid_json(
        grid_file,
        paths=paths,
        split="tuning",
        synthetic=False,
        split_hash="split-hash-1",
        k1=1.2,
        b=0.75,
        epsilon=0.25,
    )
    out_file = tmp_path / "tuning.json"

    p1, p2, p3, p4 = _patch_command_io(queries, paths, split_hash="split-hash-1")
    with (
        p1,
        p2,
        p3,
        p4,
        patch(
            "evaluation.management.commands.run_national_benchmark.run_national_r1",
            autospec=True,
            wraps=run_national_r1,
        ) as spy_r1,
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
            bm25_k1=1.2,
            bm25_b=0.75,
            bm25_epsilon=0.25,
            output=str(out_file),
            allow_real_data=True,
            skip_r2=True,
        )

    assert spy_r1.call_args.kwargs["bm25_k1"] == 1.2
    assert spy_r1.call_args.kwargs["bm25_b"] == 0.75
    assert spy_r1.call_args.kwargs["bm25_epsilon"] == 0.25


def test_measurement_without_bm25_grid_in_tuning_output_is_refused_on_real_run(tmp_path: Path):
    queries, paths = _make_battery_fixture(tmp_path / "battery")
    tuning_payload = {
        "split": "tuning",
        "synthetic": False,
        "split_hash": "split-hash-1",
        "provenance": {
            "bm25_replica": {
                "implementation": "SparseBM25Corpus (rank_bm25==0.2.2)",
                "k1": 1.2,
                "b": 0.4,
                "epsilon": 0.25,
            }
        },
    }
    tuning_out = tmp_path / "national_benchmark_tuning_results.json"
    tuning_out.write_text(json.dumps(tuning_payload), encoding="utf-8")
    note_path = tmp_path / "note.md"
    note_path.write_text("accepted", encoding="utf-8")

    mp1, mp2, mp3, mp4 = _patch_command_io(
        queries,
        paths,
        split_hash="split-hash-1",
        finalist="e5",
        tuning_output_path=tuning_out,
        tuning_output_data=tuning_payload,
    )
    with mp1, mp2, mp3, mp4, pytest.raises(CommandError, match="bm25_grid"):
        call_command(
            "run_national_benchmark",
            split="measurement",
            eval_dir=str(tmp_path),
            thresholds_note=str(note_path),
            finalist="e5",
            descriptions=str(paths["descriptions"]),
            items_index=str(paths["items_index"]),
            queries_output=str(paths["queries"]),
            model_dir=[f"e5={paths['corpus_vectors']}"],
            query_dir=[f"e5={paths['query_vectors']}"],
            empty_dir=[f"e5={paths['empty_vectors']}"],
            allow_real_data=True,
            skip_r2=True,
        )


def test_synthetic_measurement_without_bm25_grid_omits_grid_block(tmp_path: Path):
    queries, paths = _make_battery_fixture(tmp_path / "battery")
    tuning_payload = {
        "split": "tuning",
        "synthetic": True,
        "split_hash": "split-hash-1",
        "provenance": {
            "bm25_replica": {
                "implementation": "SparseBM25Corpus (rank_bm25==0.2.2)",
                "k1": 1.2,
                "b": 0.4,
                "epsilon": 0.25,
            }
        },
    }
    tuning_out = tmp_path / "national_benchmark_tuning_results.json"
    tuning_out.write_text(json.dumps(tuning_payload), encoding="utf-8")
    note_path = tmp_path / "note.md"
    note_path.write_text("accepted", encoding="utf-8")
    meas_out = tmp_path / "meas_synth.json"

    mp1, mp2, mp3, mp4 = _patch_command_io(
        queries,
        paths,
        split_hash="split-hash-1",
        finalist="e5",
        tuning_output_path=tuning_out,
        tuning_output_data=tuning_payload,
    )
    with (
        mp1,
        mp2,
        mp3,
        mp4,
        patch(
            "evaluation.management.commands.run_national_benchmark.run_national_r1",
            autospec=True,
            wraps=run_national_r1,
        ) as spy_r1,
    ):
        call_command(
            "run_national_benchmark",
            split="measurement",
            eval_dir=str(tmp_path),
            thresholds_note=str(note_path),
            finalist="e5",
            descriptions=str(paths["descriptions"]),
            items_index=str(paths["items_index"]),
            queries_output=str(paths["queries"]),
            model_dir=[f"e5={paths['corpus_vectors']}"],
            query_dir=[f"e5={paths['query_vectors']}"],
            empty_dir=[f"e5={paths['empty_vectors']}"],
            output=str(meas_out),
            allow_real_data=False,
            skip_r2=True,
        )

    assert spy_r1.call_args.kwargs["bm25_k1"] == 1.2
    assert spy_r1.call_args.kwargs["bm25_b"] == 0.4
    assert spy_r1.call_args.kwargs["bm25_epsilon"] == 0.25
    meas_payload = json.loads(meas_out.read_text(encoding="utf-8"))
    assert "bm25_grid" not in meas_payload["provenance"]


@pytest.mark.parametrize(
    ("bm25_grid_payload", "allow_real"),
    [
        (
            {
                "file": "g.json",
                "sha256": "a" * 64,
                "selected": {"k1": 9.0, "b": 0.4, "epsilon": 0.25},
                "rule": "highest_mean_recall_at_10",
            },
            True,
        ),
        (
            {
                "file": "g.json",
                "sha256": "a" * 64,
                "selected": {"k1": 1.2, "b": 0.9, "epsilon": 0.25},
                "rule": "highest_mean_recall_at_10",
            },
            True,
        ),
        (
            {
                "file": "g.json",
                "sha256": "a" * 64,
                "selected": {"k1": 1.2, "b": 0.4, "epsilon": 0.1},
                "rule": "highest_mean_recall_at_10",
            },
            True,
        ),
        (
            {
                "file": "g.json",
                "sha256": "a" * 64,
                "selected": {"k1": 9.0, "b": 0.4, "epsilon": 0.25},
                "rule": "highest_mean_recall_at_10",
            },
            False,
        ),
        ({"file": "g.json", "sha256": "a" * 64}, True),
        ({"file": "g.json", "sha256": "a" * 64, "selected": None}, True),
        ({"file": "g.json", "sha256": "a" * 64, "selected": {"k1": 1.2, "b": 0.4}}, True),
        (
            {
                "file": "g.json",
                "sha256": "a" * 64,
                "selected": {"k1": True, "b": 0.4, "epsilon": 0.25},
            },
            True,
        ),
    ],
)
def test_measurement_refuses_bm25_replica_mismatch_with_grid_selected(
    tmp_path: Path, bm25_grid_payload: dict, allow_real: bool
):
    queries, paths = _make_battery_fixture(tmp_path / "battery")
    tuning_payload = {
        "split": "tuning",
        "synthetic": not allow_real,
        "split_hash": "split-hash-1",
        "provenance": {
            "bm25_replica": {
                "implementation": "SparseBM25Corpus (rank_bm25==0.2.2)",
                "k1": 1.2,
                "b": 0.4,
                "epsilon": 0.25,
            },
            "bm25_grid": bm25_grid_payload,
        },
    }
    tuning_out = tmp_path / "national_benchmark_tuning_results.json"
    tuning_out.write_text(json.dumps(tuning_payload), encoding="utf-8")
    note_path = tmp_path / "note.md"
    note_path.write_text("accepted", encoding="utf-8")

    mp1, mp2, mp3, mp4 = _patch_command_io(
        queries,
        paths,
        split_hash="split-hash-1",
        finalist="e5",
        tuning_output_path=tuning_out,
        tuning_output_data=tuning_payload,
    )
    with mp1, mp2, mp3, mp4, pytest.raises(CommandError, match="bm25_grid|selected"):
        call_command(
            "run_national_benchmark",
            split="measurement",
            eval_dir=str(tmp_path),
            thresholds_note=str(note_path),
            finalist="e5",
            descriptions=str(paths["descriptions"]),
            items_index=str(paths["items_index"]),
            queries_output=str(paths["queries"]),
            model_dir=[f"e5={paths['corpus_vectors']}"],
            query_dir=[f"e5={paths['query_vectors']}"],
            empty_dir=[f"e5={paths['empty_vectors']}"],
            allow_real_data=allow_real,
            skip_r2=True,
        )


def test_bm25_grid_output_flag_refused_on_measurement(tmp_path: Path):
    queries, paths = _make_battery_fixture(tmp_path / "battery")
    grid_file = tmp_path / "grid.json"
    _write_grid_json(
        grid_file, paths=paths, split="tuning", synthetic=False, split_hash="split-hash-1"
    )
    note_path = tmp_path / "note.md"
    note_path.write_text("accepted", encoding="utf-8")

    mp1, mp2, mp3, mp4 = _patch_command_io(queries, paths, split_hash="split-hash-1", finalist="e5")
    with mp1, mp2, mp3, mp4, pytest.raises(CommandError, match="measurement"):
        call_command(
            "run_national_benchmark",
            split="measurement",
            eval_dir=str(tmp_path),
            thresholds_note=str(note_path),
            finalist="e5",
            bm25_grid_output=str(grid_file),
            descriptions=str(paths["descriptions"]),
            items_index=str(paths["items_index"]),
            queries_output=str(paths["queries"]),
            model_dir=[f"e5={paths['corpus_vectors']}"],
            query_dir=[f"e5={paths['query_vectors']}"],
            empty_dir=[f"e5={paths['empty_vectors']}"],
            allow_real_data=True,
            skip_r2=True,
        )


def test_real_grid_output_with_rewritten_queries_passes_tuning_guard(tmp_path: Path):
    queries, paths = _make_battery_fixture(tmp_path / "battery")
    grid_res = run_bm25_grid_tuning(
        eval_items=queries,
        all_query_items=queries,
        descriptions_path=paths["descriptions"],
        items_index_path=paths["items_index"],
        queries_manifest_path=paths["queries_manifest"],
        queries_path=paths["queries"],
        split_hash="split-hash-1",
        synthetic=False,
        top_n=20,
        seed=42,
    )
    # Rewriting queries changes queries_manifest_sha256; stale-grid guard must ignore it.
    grid_res["provenance"]["queries_manifest_sha256"] = "rewritten-queries-sha"
    grid_file = tmp_path / "national_bm25_tuning_results.json"
    grid_file.write_text(json.dumps(grid_res, indent=2), encoding="utf-8")

    tuning_out = tmp_path / "tuning.json"
    p1, p2, p3, p4 = _patch_command_io(queries, paths, split_hash="split-hash-1")
    with (
        p1,
        p2,
        p3,
        p4,
        patch(
            "evaluation.management.commands.run_national_benchmark.run_national_r1",
            autospec=True,
            wraps=run_national_r1,
        ) as spy_r1,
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
            output=str(tuning_out),
            allow_real_data=True,
            skip_r2=True,
        )

    sel = grid_res["selected"]
    assert spy_r1.call_args.kwargs["bm25_k1"] == sel["k1"]
    assert spy_r1.call_args.kwargs["bm25_b"] == sel["b"]
    assert spy_r1.call_args.kwargs["bm25_epsilon"] == sel["epsilon"]
    payload = json.loads(tuning_out.read_text(encoding="utf-8"))
    assert payload["provenance"]["descriptions_manifest_sha256"] == _manifest_sha256(
        paths["descriptions"]
    )
    assert payload["provenance"]["items_manifest_sha256"] == _manifest_sha256(paths["items_index"])


def test_resolve_bm25_params_measurement_uses_passed_tuning_data_not_disk(tmp_path: Path):
    """N2: resolve_bm25_params uses passed verified tuning_data and never re-reads disk."""
    _queries, paths = _make_battery_fixture(tmp_path / "battery")
    desc_sha = _manifest_sha256(paths["descriptions"])
    items_sha = _manifest_sha256(paths["items_index"])

    with pytest.raises(ValueError, match="verified tuning"):
        resolve_bm25_params(
            split_name="measurement",
            split_hash="split-hash-1",
            expected_synthetic=False,
            tuning_data=None,
        )

    stale_disk = tmp_path / "national_benchmark_tuning_results.json"
    stale_disk.write_text(
        json.dumps(
            {
                "split": "tuning",
                "synthetic": False,
                "split_hash": "split-hash-1",
                "provenance": {
                    "descriptions_manifest_sha256": desc_sha,
                    "items_manifest_sha256": items_sha,
                    "bm25_replica": {"k1": 2.0, "b": 0.9, "epsilon": 0.25},
                    "bm25_grid": {
                        "file": "g.json",
                        "sha256": "b" * 64,
                        "selected": {"k1": 2.0, "b": 0.9, "epsilon": 0.25},
                        "rule": "highest_mean_recall_at_10",
                    },
                },
            }
        ),
        encoding="utf-8",
    )
    verified_data = {
        "split": "tuning",
        "synthetic": False,
        "split_hash": "split-hash-1",
        "provenance": {
            "descriptions_manifest_sha256": desc_sha,
            "items_manifest_sha256": items_sha,
            "bm25_replica": {"k1": 0.9, "b": 0.4, "epsilon": 0.3},
            "bm25_grid": {
                "file": "g_explicit.json",
                "sha256": "a" * 64,
                "selected": {"k1": 0.9, "b": 0.4, "epsilon": 0.3},
                "rule": "highest_mean_recall_at_10",
            },
        },
    }
    resolved = resolve_bm25_params(
        split_name="measurement",
        split_hash="split-hash-1",
        expected_synthetic=False,
        tuning_data=verified_data,
        tuning_path=stale_disk,
        descriptions_path=paths["descriptions"],
        items_index_path=paths["items_index"],
    )
    assert resolved.k1 == 0.9
    assert resolved.b == 0.4
    assert resolved.epsilon == 0.3
    assert resolved.bm25_grid == verified_data["provenance"]["bm25_grid"]


@pytest.mark.django_db
def test_measurement_uses_explicit_non_default_tuning_output_not_default_file(
    monkeypatch, tmp_path: Path
):
    """N2: Explicit non-default --tuning-output drives finalist SHA guard and BM25 params."""
    from ingestion.models import PublicItem

    survey_day = date(2026, 6, 1)
    corpus = [
        PublicItemSim(
            id=1,
            description="caderno escolar brochura 96 folhas",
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
        *(
            PublicItemSim(
                id=idx,
                description="material diverso papelaria",
                unit="UNIDADE",
                published_on=date(2026, 5, 12),
                modality=6,
                price=Decimal("5.00"),
            )
            for idx in range(10, 22)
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
            "description": "caderno escolar brochura",
            "unit": "UNIDADE",
            "survey_date": survey_day,
            "chosen_prices": [Decimal("12.00")],
            "ground_truth": {1},
        },
        {
            "item_id": "rep1_2",
            "description": "caneta azul",
            "unit": "UNIDADE",
            "survey_date": survey_day,
            "chosen_prices": [Decimal("2.50")],
            "ground_truth": {2},
        },
    ]
    paths = build_synthetic_battery(corpus, queries, tmp_path / "battery")

    eval_dir = tmp_path / "avaliacao"
    eval_dir.mkdir()
    split = create_dataset_split(queries, tuning_fraction=0.5, seed=42)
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

    def _tuning_payload(*, k1: float, b: float, epsilon: float, grid_file: str) -> dict:
        return {
            "split": "tuning",
            "synthetic": False,
            "split_hash": split.sha256_hash,
            "items_count": len(split.tuning_items),
            "finalist": "e5",
            "methods": {
                "bm25": {"metrics": {"recall_at_10": 0.5, "mrr_at_20": 0.5}},
                "e5": {"metrics": {"recall_at_10": 1.0, "mrr_at_20": 1.0}},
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
                    "file": grid_file,
                    "sha256": hashlib.sha256(grid_file.encode("utf-8")).hexdigest(),
                    "selected": {"k1": k1, "b": b, "epsilon": epsilon},
                    "rule": "highest_mean_recall_at_10",
                },
            },
        }

    # Default file holds k1=2.0; explicit non-default file holds k1=0.9.
    default_tuning = eval_dir / "national_benchmark_tuning_results.json"
    default_tuning.write_text(
        json.dumps(_tuning_payload(k1=2.0, b=0.9, epsilon=0.25, grid_file="default_grid.json")),
        encoding="utf-8",
    )
    custom_payload = _tuning_payload(k1=0.9, b=0.4, epsilon=0.3, grid_file="custom_grid.json")
    custom_tuning = eval_dir / "custom_pinned_tuning.json"
    custom_tuning.write_text(json.dumps(custom_payload), encoding="utf-8")
    custom_sha = hashlib.sha256(custom_tuning.read_bytes()).hexdigest()

    decisoes_dir = tmp_path / "TCC" / "decisões"
    decisoes_dir.mkdir(parents=True)
    note_path = decisoes_dir / "limiares.md"
    note_path.write_text(
        (
            "---\nstatus: aceita\n---\n"
            f"split: `{split.sha256_hash}`\n"
            f"resumo SHA-256 do ajuste `{custom_sha}`\n"
        ),
        encoding="utf-8",
    )

    guard_calls: list[tuple[str | None, str | None]] = []

    def _spy_note_guard(p, split_hash=None, tuning_output_hash=None):
        guard_calls.append((split_hash, tuning_output_hash))
        return check_thresholds_note_guard(
            p,
            split_hash=split_hash,
            repo_root=tmp_path,
            tuning_output_hash=tuning_output_hash,
        )

    monkeypatch.setattr(
        "evaluation.management.commands.run_national_benchmark.check_thresholds_note_guard",
        _spy_note_guard,
    )
    monkeypatch.setattr(
        "evaluation.management.commands.run_national_benchmark.load_length_tokenizer",
        lambda *, model, revision: WhitespaceSpecialTokenizer(),
    )

    meas_out = eval_dir / "meas_custom.json"
    with patch(
        "evaluation.management.commands.run_national_benchmark.run_national_r1",
        autospec=True,
        wraps=run_national_r1,
    ) as spy_r1:
        call_command(
            "run_national_benchmark",
            split="measurement",
            eval_dir=str(eval_dir),
            pattern="report_*.json",
            thresholds_note=str(note_path),
            tuning_output=str(custom_tuning),
            finalist="e5",
            descriptions=str(paths["descriptions"]),
            items_index=str(paths["items_index"]),
            queries_output=str(paths["queries"]),
            model_dir=[f"e5={paths['corpus_vectors']}"],
            query_dir=[f"e5={paths['query_vectors']}"],
            empty_dir=[f"e5={paths['empty_vectors']}"],
            output=str(meas_out),
            allow_real_data=True,
            skip_r2=True,
        )

    assert (split.sha256_hash, custom_sha) in guard_calls
    assert spy_r1.call_count == 1
    assert spy_r1.call_args.kwargs["bm25_k1"] == 0.9
    assert spy_r1.call_args.kwargs["bm25_b"] == 0.4
    assert spy_r1.call_args.kwargs["bm25_epsilon"] == 0.3

    meas_payload = json.loads(meas_out.read_text(encoding="utf-8"))
    assert meas_payload["provenance"]["bm25_replica"]["k1"] == 0.9
    assert meas_payload["provenance"]["bm25_grid"] == custom_payload["provenance"]["bm25_grid"]


def test_dry_run_real_tuning_without_grid_output_is_refused(tmp_path: Path):
    """N3: --dry-run on a real tuning run must refuse when --bm25-grid-output is missing."""
    queries, paths = _make_battery_fixture(tmp_path / "battery")
    queries_out = tmp_path / "dry" / "queries.jsonl.gz"

    p1, _p2, p3, p4 = _patch_command_io(queries, paths)
    with p1, p3, p4, pytest.raises(CommandError, match="bm25-grid-output"):
        call_command(
            "run_national_benchmark",
            split="tuning",
            eval_dir=str(tmp_path),
            descriptions=str(tmp_path / "absent" / "descriptions.jsonl.gz"),
            items_index=str(tmp_path / "absent" / "items.npz"),
            queries_output=str(queries_out),
            allow_real_data=True,
            dry_run=True,
        )
    assert not queries_out.exists()


def test_dry_run_conflicting_manual_flag_is_refused(tmp_path: Path):
    """N3: --dry-run must refuse conflicting manual BM25 flags on tuning and measurement."""
    queries, paths = _make_battery_fixture(tmp_path / "battery")
    grid_file = tmp_path / "grid.json"
    _write_grid_json(
        grid_file,
        paths=paths,
        split="tuning",
        synthetic=False,
        split_hash="split-hash-1",
        k1=0.9,
        b=0.4,
        epsilon=0.3,
    )
    queries_out = tmp_path / "dry" / "queries.jsonl.gz"

    p1, _p2, p3, p4 = _patch_command_io(queries, paths, split_hash="split-hash-1")
    with p1, p3, p4, pytest.raises(CommandError, match="bm25-k1"):
        call_command(
            "run_national_benchmark",
            split="tuning",
            eval_dir=str(tmp_path),
            descriptions=str(paths["descriptions"]),
            items_index=str(paths["items_index"]),
            queries_output=str(queries_out),
            bm25_grid_output=str(grid_file),
            bm25_k1=2.0,
            allow_real_data=True,
            dry_run=True,
        )

    tuning_payload = {
        "split": "tuning",
        "synthetic": False,
        "split_hash": "split-hash-1",
        "provenance": {
            "descriptions_manifest_sha256": _manifest_sha256(paths["descriptions"]),
            "items_manifest_sha256": _manifest_sha256(paths["items_index"]),
            "bm25_replica": {"k1": 0.9, "b": 0.4, "epsilon": 0.3},
            "bm25_grid": {
                "file": "grid.json",
                "sha256": "a" * 64,
                "selected": {"k1": 0.9, "b": 0.4, "epsilon": 0.3},
                "rule": "highest_mean_recall_at_10",
            },
        },
    }
    tuning_out = tmp_path / "national_benchmark_tuning_results.json"
    tuning_out.write_text(json.dumps(tuning_payload), encoding="utf-8")
    note_path = tmp_path / "note.md"
    note_path.write_text("accepted", encoding="utf-8")

    mp1, _mp2, mp3, mp4 = _patch_command_io(
        queries,
        paths,
        split_hash="split-hash-1",
        finalist="e5",
        tuning_output_path=tuning_out,
        tuning_output_data=tuning_payload,
    )
    with mp1, mp3, mp4, pytest.raises(CommandError, match="bm25-k1"):
        call_command(
            "run_national_benchmark",
            split="measurement",
            eval_dir=str(tmp_path),
            thresholds_note=str(note_path),
            tuning_output=str(tuning_out),
            finalist="e5",
            descriptions=str(tmp_path / "absent" / "descriptions.jsonl.gz"),
            items_index=str(tmp_path / "absent" / "items.npz"),
            queries_output=str(queries_out),
            bm25_k1=2.0,
            allow_real_data=True,
            dry_run=True,
        )


def test_dry_run_tuning_checks_manifests_when_present_and_reports_when_absent(tmp_path: Path):
    """N3: --dry-run verifies existing manifests, and clearly reports absent ones."""
    queries, paths = _make_battery_fixture(tmp_path / "battery")

    # 1. Manifest present and stale -> dry-run refuses
    stale_grid = tmp_path / "stale_grid.json"
    _write_grid_json(stale_grid, paths=paths, descriptions_manifest_sha256="0" * 64)
    p1, p2, p3, p4 = _patch_command_io(queries, paths, split_hash="split-hash-1")
    with p1, p2, p3, p4, pytest.raises(CommandError, match="descriptions_manifest_sha256"):
        call_command(
            "run_national_benchmark",
            split="tuning",
            eval_dir=str(tmp_path),
            descriptions=str(paths["descriptions"]),
            items_index=str(paths["items_index"]),
            queries_output=str(paths["queries"]),
            bm25_grid_output=str(stale_grid),
            allow_real_data=True,
            dry_run=True,
        )

    # 2. Both manifests absent -> dry-run passes non-manifest checks and reports unchecked fields
    good_grid = tmp_path / "good_grid.json"
    _write_grid_json(good_grid, paths=paths)
    stdout_both_absent = io.StringIO()
    p1, p2, p3, p4 = _patch_command_io(queries, paths, split_hash="split-hash-1")
    with p1, p2, p3, p4:
        call_command(
            "run_national_benchmark",
            split="tuning",
            eval_dir=str(tmp_path),
            descriptions=str(tmp_path / "absent" / "descriptions.jsonl.gz"),
            items_index=str(tmp_path / "absent" / "items.npz"),
            queries_output=str(paths["queries"]),
            bm25_grid_output=str(good_grid),
            allow_real_data=True,
            dry_run=True,
            stdout=stdout_both_absent,
        )
    out_text = stdout_both_absent.getvalue()
    assert "unchecked" in out_text.lower()
    assert "descriptions_manifest_sha256" in out_text
    assert "items_manifest_sha256" in out_text

    # 3. Only descriptions manifest present (verified), items manifest absent -> reports only items
    stdout_items_absent = io.StringIO()
    p1, p2, p3, p4 = _patch_command_io(queries, paths, split_hash="split-hash-1")
    with p1, p2, p3, p4:
        call_command(
            "run_national_benchmark",
            split="tuning",
            eval_dir=str(tmp_path),
            descriptions=str(paths["descriptions"]),
            items_index=str(tmp_path / "absent" / "items.npz"),
            queries_output=str(paths["queries"]),
            bm25_grid_output=str(good_grid),
            allow_real_data=True,
            dry_run=True,
            stdout=stdout_items_absent,
        )
    out_items_text = stdout_items_absent.getvalue()
    assert "items_manifest_sha256" in out_items_text
    assert "descriptions_manifest_sha256" not in out_items_text


def _make_measurement_tuning_payload(
    *,
    paths: dict[str, Path],
    synthetic: bool = False,
    split_hash: str = "split-hash-1",
    k1: float = 0.9,
    b: float = 0.4,
    epsilon: float = 0.3,
    descriptions_manifest_sha256: object = "__DEFAULT__",
    items_manifest_sha256: object = "__DEFAULT__",
) -> dict:
    prov: dict = {
        "bm25_replica": {
            "implementation": "SparseBM25Corpus (rank_bm25==0.2.2)",
            "k1": k1,
            "b": b,
            "epsilon": epsilon,
        },
        "bm25_grid": {
            "file": "national_bm25_tuning_results.json",
            "sha256": "a" * 64,
            "selected": {"k1": k1, "b": b, "epsilon": epsilon},
            "rule": "highest_mean_recall_at_10",
        },
    }
    desc_sha = (
        _manifest_sha256(paths["descriptions"])
        if descriptions_manifest_sha256 == "__DEFAULT__"
        else descriptions_manifest_sha256
    )
    items_sha = (
        _manifest_sha256(paths["items_index"])
        if items_manifest_sha256 == "__DEFAULT__"
        else items_manifest_sha256
    )
    if desc_sha != "__OMIT__":
        prov["descriptions_manifest_sha256"] = desc_sha
    if items_sha != "__OMIT__":
        prov["items_manifest_sha256"] = items_sha
    return {
        "split": "tuning",
        "synthetic": synthetic,
        "split_hash": split_hash,
        "provenance": prov,
    }


@pytest.mark.parametrize("missing_artifact", ["descriptions", "items_index"])
def test_non_dry_run_refuses_missing_manifest(tmp_path: Path, missing_artifact: str):
    """N-A: non-dry tuning run must refuse when descriptions or items manifest is absent."""
    queries, paths = _make_battery_fixture(tmp_path / "battery")
    grid_file = tmp_path / "grid.json"
    _write_grid_json(grid_file, paths=paths)

    no_manifest_desc = tmp_path / "no_manifest_descriptions.jsonl.gz"
    no_manifest_desc.write_bytes(b"")
    no_manifest_items = tmp_path / "no_manifest_items.npz"
    no_manifest_items.write_bytes(b"")

    desc_arg = no_manifest_desc if missing_artifact == "descriptions" else paths["descriptions"]
    items_arg = no_manifest_items if missing_artifact == "items_index" else paths["items_index"]

    p1, p2, p3, p4 = _patch_command_io(queries, paths, split_hash="split-hash-1")
    with (
        p1,
        p2,
        p3,
        p4,
        patch(
            "evaluation.management.commands.run_national_benchmark.run_national_r1",
            autospec=True,
            return_value={"items_count": len(queries)},
        ) as spy_r1,
        pytest.raises(CommandError, match="manifest does not exist"),
    ):
        call_command(
            "run_national_benchmark",
            split="tuning",
            eval_dir=str(tmp_path),
            descriptions=str(desc_arg),
            items_index=str(items_arg),
            queries_output=str(paths["queries"]),
            model_dir=[f"e5={paths['corpus_vectors']}"],
            query_dir=[f"e5={paths['query_vectors']}"],
            empty_dir=[f"e5={paths['empty_vectors']}"],
            bm25_grid_output=str(grid_file),
            allow_real_data=True,
            dry_run=False,
            skip_r2=True,
        )
    spy_r1.assert_not_called()


@pytest.mark.parametrize("missing_artifact", ["descriptions", "items_index"])
def test_non_dry_run_measurement_refuses_missing_manifest(tmp_path: Path, missing_artifact: str):
    """N-A + measurement: non-dry measurement run refuses when manifest is absent."""
    queries, paths = _make_battery_fixture(tmp_path / "battery")
    tuning_payload = _make_measurement_tuning_payload(paths=paths)
    tuning_out = tmp_path / "national_benchmark_tuning_results.json"
    tuning_out.write_text(json.dumps(tuning_payload), encoding="utf-8")
    note_path = tmp_path / "note.md"
    note_path.write_text("accepted", encoding="utf-8")

    no_manifest_desc = tmp_path / "no_manifest_descriptions.jsonl.gz"
    no_manifest_desc.write_bytes(b"")
    no_manifest_items = tmp_path / "no_manifest_items.npz"
    no_manifest_items.write_bytes(b"")

    desc_arg = no_manifest_desc if missing_artifact == "descriptions" else paths["descriptions"]
    items_arg = no_manifest_items if missing_artifact == "items_index" else paths["items_index"]

    mp1, mp2, mp3, mp4 = _patch_command_io(
        queries,
        paths,
        split_hash="split-hash-1",
        finalist="e5",
        tuning_output_path=tuning_out,
        tuning_output_data=tuning_payload,
    )
    with (
        mp1,
        mp2,
        mp3,
        mp4,
        patch(
            "evaluation.management.commands.run_national_benchmark.run_national_r1",
            autospec=True,
            return_value={"items_count": len(queries)},
        ) as spy_r1,
        pytest.raises(CommandError, match="manifest does not exist"),
    ):
        call_command(
            "run_national_benchmark",
            split="measurement",
            eval_dir=str(tmp_path),
            thresholds_note=str(note_path),
            tuning_output=str(tuning_out),
            finalist="e5",
            descriptions=str(desc_arg),
            items_index=str(items_arg),
            queries_output=str(paths["queries"]),
            model_dir=[f"e5={paths['corpus_vectors']}"],
            query_dir=[f"e5={paths['query_vectors']}"],
            empty_dir=[f"e5={paths['empty_vectors']}"],
            allow_real_data=True,
            dry_run=False,
            skip_r2=True,
        )
    spy_r1.assert_not_called()


def test_resolve_bm25_params_require_manifests_refuses_none_paths_and_missing_files(tmp_path: Path):
    """N-A: resolve_bm25_params(require_manifests=True) refuses None paths and missing manifests."""
    _queries, paths = _make_battery_fixture(tmp_path / "battery")
    grid_file = tmp_path / "grid.json"
    _write_grid_json(grid_file, paths=paths)
    tuning_payload = _make_measurement_tuning_payload(paths=paths)

    no_manifest_desc = tmp_path / "no_manifest_descriptions.jsonl.gz"
    no_manifest_desc.write_bytes(b"")
    no_manifest_items = tmp_path / "no_manifest_items.npz"
    no_manifest_items.write_bytes(b"")

    for kwargs in (
        {
            "split_name": "tuning",
            "bm25_grid_output": str(grid_file),
            "top_n": 20,
            "items_count": 2,
        },
        {
            "split_name": "measurement",
            "tuning_data": tuning_payload,
        },
    ):
        with pytest.raises(ValueError, match="descriptions_path and items_index_path"):
            resolve_bm25_params(
                split_hash="split-hash-1",
                expected_synthetic=False,
                descriptions_path=None,
                items_index_path=paths["items_index"],
                require_manifests=True,
                **kwargs,
            )
        with pytest.raises(ValueError, match="descriptions_path and items_index_path"):
            resolve_bm25_params(
                split_hash="split-hash-1",
                expected_synthetic=False,
                descriptions_path=paths["descriptions"],
                items_index_path=None,
                require_manifests=True,
                **kwargs,
            )
        with pytest.raises(ValueError, match="Descriptions manifest does not exist"):
            resolve_bm25_params(
                split_hash="split-hash-1",
                expected_synthetic=False,
                descriptions_path=no_manifest_desc,
                items_index_path=paths["items_index"],
                require_manifests=True,
                **kwargs,
            )
        with pytest.raises(ValueError, match="Items index manifest does not exist"):
            resolve_bm25_params(
                split_hash="split-hash-1",
                expected_synthetic=False,
                descriptions_path=paths["descriptions"],
                items_index_path=no_manifest_items,
                require_manifests=True,
                **kwargs,
            )


def test_measurement_descriptions_manifest_sha256_mismatch_is_refused(tmp_path: Path):
    queries, paths = _make_battery_fixture(tmp_path / "battery")
    tuning_payload = _make_measurement_tuning_payload(
        paths=paths, descriptions_manifest_sha256="0" * 64
    )
    tuning_out = tmp_path / "national_benchmark_tuning_results.json"
    tuning_out.write_text(json.dumps(tuning_payload), encoding="utf-8")
    note_path = tmp_path / "note.md"
    note_path.write_text("accepted", encoding="utf-8")

    mp1, mp2, mp3, mp4 = _patch_command_io(
        queries,
        paths,
        split_hash="split-hash-1",
        finalist="e5",
        tuning_output_path=tuning_out,
        tuning_output_data=tuning_payload,
    )
    with mp1, mp2, mp3, mp4, pytest.raises(CommandError, match="descriptions_manifest_sha256"):
        call_command(
            "run_national_benchmark",
            split="measurement",
            eval_dir=str(tmp_path),
            thresholds_note=str(note_path),
            tuning_output=str(tuning_out),
            finalist="e5",
            descriptions=str(paths["descriptions"]),
            items_index=str(paths["items_index"]),
            queries_output=str(paths["queries"]),
            model_dir=[f"e5={paths['corpus_vectors']}"],
            query_dir=[f"e5={paths['query_vectors']}"],
            empty_dir=[f"e5={paths['empty_vectors']}"],
            allow_real_data=True,
            skip_r2=True,
        )


def test_measurement_items_manifest_sha256_mismatch_is_refused(tmp_path: Path):
    queries, paths = _make_battery_fixture(tmp_path / "battery")
    tuning_payload = _make_measurement_tuning_payload(paths=paths, items_manifest_sha256="f" * 64)
    tuning_out = tmp_path / "national_benchmark_tuning_results.json"
    tuning_out.write_text(json.dumps(tuning_payload), encoding="utf-8")
    note_path = tmp_path / "note.md"
    note_path.write_text("accepted", encoding="utf-8")

    mp1, mp2, mp3, mp4 = _patch_command_io(
        queries,
        paths,
        split_hash="split-hash-1",
        finalist="e5",
        tuning_output_path=tuning_out,
        tuning_output_data=tuning_payload,
    )
    with mp1, mp2, mp3, mp4, pytest.raises(CommandError, match="items_manifest_sha256"):
        call_command(
            "run_national_benchmark",
            split="measurement",
            eval_dir=str(tmp_path),
            thresholds_note=str(note_path),
            tuning_output=str(tuning_out),
            finalist="e5",
            descriptions=str(paths["descriptions"]),
            items_index=str(paths["items_index"]),
            queries_output=str(paths["queries"]),
            model_dir=[f"e5={paths['corpus_vectors']}"],
            query_dir=[f"e5={paths['query_vectors']}"],
            empty_dir=[f"e5={paths['empty_vectors']}"],
            allow_real_data=True,
            skip_r2=True,
        )


@pytest.mark.parametrize(
    ("field_name", "bad_value"),
    [
        ("descriptions_manifest_sha256", "__OMIT__"),
        ("descriptions_manifest_sha256", None),
        ("descriptions_manifest_sha256", ""),
        ("descriptions_manifest_sha256", 123),
        ("items_manifest_sha256", "__OMIT__"),
        ("items_manifest_sha256", None),
        ("items_manifest_sha256", ""),
        ("items_manifest_sha256", True),
    ],
)
def test_measurement_real_run_refuses_missing_or_malformed_manifest_sha256(
    tmp_path: Path, field_name: str, bad_value: object
):
    queries, paths = _make_battery_fixture(tmp_path / "battery")
    tuning_payload = _make_measurement_tuning_payload(
        paths=paths,
        **{field_name: bad_value},
    )
    tuning_out = tmp_path / "national_benchmark_tuning_results.json"
    tuning_out.write_text(json.dumps(tuning_payload), encoding="utf-8")
    note_path = tmp_path / "note.md"
    note_path.write_text("accepted", encoding="utf-8")

    mp1, mp2, mp3, mp4 = _patch_command_io(
        queries,
        paths,
        split_hash="split-hash-1",
        finalist="e5",
        tuning_output_path=tuning_out,
        tuning_output_data=tuning_payload,
    )
    with mp1, mp2, mp3, mp4, pytest.raises(CommandError, match=field_name):
        call_command(
            "run_national_benchmark",
            split="measurement",
            eval_dir=str(tmp_path),
            thresholds_note=str(note_path),
            tuning_output=str(tuning_out),
            finalist="e5",
            descriptions=str(paths["descriptions"]),
            items_index=str(paths["items_index"]),
            queries_output=str(paths["queries"]),
            model_dir=[f"e5={paths['corpus_vectors']}"],
            query_dir=[f"e5={paths['query_vectors']}"],
            empty_dir=[f"e5={paths['empty_vectors']}"],
            allow_real_data=True,
            skip_r2=True,
        )


def test_dry_run_measurement_checks_manifests_when_present_and_reports_when_absent(tmp_path: Path):
    """Dry-run on measurement verifies existing manifests and reports absent ones as unchecked."""
    queries, paths = _make_battery_fixture(tmp_path / "battery")
    note_path = tmp_path / "note.md"
    note_path.write_text("accepted", encoding="utf-8")

    # 1. Present and mismatched descriptions manifest -> dry-run refuses
    stale_desc_tuning = _make_measurement_tuning_payload(
        paths=paths, descriptions_manifest_sha256="0" * 64
    )
    stale_desc_file = tmp_path / "stale_desc_tuning.json"
    stale_desc_file.write_text(json.dumps(stale_desc_tuning), encoding="utf-8")
    mp1, mp2, mp3, mp4 = _patch_command_io(
        queries,
        paths,
        split_hash="split-hash-1",
        finalist="e5",
        tuning_output_path=stale_desc_file,
        tuning_output_data=stale_desc_tuning,
    )
    with mp1, mp2, mp3, mp4, pytest.raises(CommandError, match="descriptions_manifest_sha256"):
        call_command(
            "run_national_benchmark",
            split="measurement",
            eval_dir=str(tmp_path),
            thresholds_note=str(note_path),
            tuning_output=str(stale_desc_file),
            finalist="e5",
            descriptions=str(paths["descriptions"]),
            items_index=str(paths["items_index"]),
            queries_output=str(paths["queries"]),
            allow_real_data=True,
            dry_run=True,
        )

    # 2. Present and mismatched items manifest -> dry-run refuses
    stale_items_tuning = _make_measurement_tuning_payload(
        paths=paths, items_manifest_sha256="f" * 64
    )
    stale_items_file = tmp_path / "stale_items_tuning.json"
    stale_items_file.write_text(json.dumps(stale_items_tuning), encoding="utf-8")
    mp1, mp2, mp3, mp4 = _patch_command_io(
        queries,
        paths,
        split_hash="split-hash-1",
        finalist="e5",
        tuning_output_path=stale_items_file,
        tuning_output_data=stale_items_tuning,
    )
    with mp1, mp2, mp3, mp4, pytest.raises(CommandError, match="items_manifest_sha256"):
        call_command(
            "run_national_benchmark",
            split="measurement",
            eval_dir=str(tmp_path),
            thresholds_note=str(note_path),
            tuning_output=str(stale_items_file),
            finalist="e5",
            descriptions=str(paths["descriptions"]),
            items_index=str(paths["items_index"]),
            queries_output=str(paths["queries"]),
            allow_real_data=True,
            dry_run=True,
        )

    # 3. Both manifests absent -> dry-run passes and lists both as unchecked
    good_tuning = _make_measurement_tuning_payload(paths=paths)
    good_tuning_file = tmp_path / "good_tuning.json"
    good_tuning_file.write_text(json.dumps(good_tuning), encoding="utf-8")
    stdout_both_absent = io.StringIO()
    mp1, mp2, mp3, mp4 = _patch_command_io(
        queries,
        paths,
        split_hash="split-hash-1",
        finalist="e5",
        tuning_output_path=good_tuning_file,
        tuning_output_data=good_tuning,
    )
    with mp1, mp2, mp3, mp4:
        call_command(
            "run_national_benchmark",
            split="measurement",
            eval_dir=str(tmp_path),
            thresholds_note=str(note_path),
            tuning_output=str(good_tuning_file),
            finalist="e5",
            descriptions=str(tmp_path / "absent" / "descriptions.jsonl.gz"),
            items_index=str(tmp_path / "absent" / "items.npz"),
            queries_output=str(paths["queries"]),
            allow_real_data=True,
            dry_run=True,
            stdout=stdout_both_absent,
        )
    out_text = stdout_both_absent.getvalue()
    assert "unchecked" in out_text.lower()
    assert "descriptions_manifest_sha256" in out_text
    assert "items_manifest_sha256" in out_text

    # 4. Only descriptions manifest present (verified), items absent -> reports only items
    stdout_items_absent = io.StringIO()
    mp1, mp2, mp3, mp4 = _patch_command_io(
        queries,
        paths,
        split_hash="split-hash-1",
        finalist="e5",
        tuning_output_path=good_tuning_file,
        tuning_output_data=good_tuning,
    )
    with mp1, mp2, mp3, mp4:
        call_command(
            "run_national_benchmark",
            split="measurement",
            eval_dir=str(tmp_path),
            thresholds_note=str(note_path),
            tuning_output=str(good_tuning_file),
            finalist="e5",
            descriptions=str(paths["descriptions"]),
            items_index=str(tmp_path / "absent" / "items.npz"),
            queries_output=str(paths["queries"]),
            allow_real_data=True,
            dry_run=True,
            stdout=stdout_items_absent,
        )
    out_items_text = stdout_items_absent.getvalue()
    assert "items_manifest_sha256" in out_items_text
    assert "descriptions_manifest_sha256" not in out_items_text
