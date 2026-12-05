"""Tests for deriving and pinning BM25 parameters across grid, tuning, and measurement."""

from __future__ import annotations

import hashlib
import json
from datetime import date
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

import pytest
from django.core.management import CommandError, call_command

from evaluation.battery.national import run_bm25_grid_tuning, run_national_r1
from evaluation.benchmark import PublicItemSim
from evaluation.management.commands.run_national_benchmark import Command as RunNationalCommand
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


def _dataset_stub(queries, *, split_hash: str = "split-hash-1", finalist: str | None = None):
    return type(
        "Dataset",
        (),
        {
            "benchmark_items": queries,
            "all_query_items": queries,
            "split_hash": split_hash,
            "finalist": finalist,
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
    queries, paths, *, split_hash: str = "split-hash-1", finalist: str | None = None
):
    return (
        patch(
            "evaluation.management.commands.run_national_benchmark.load_real_benchmark_items",
            autospec=True,
            return_value=_dataset_stub(queries, split_hash=split_hash, finalist=finalist),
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
    tuning_out = tmp_path / "national_benchmark_tuning_results.json"
    tuning_out.write_text(
        json.dumps(
            {
                "split": "tuning",
                "synthetic": False,
                "split_hash": "split-hash-1",
                "provenance": {
                    "bm25_replica": {
                        "implementation": "SparseBM25Corpus (rank_bm25==0.2.2)",
                        "k1": 0.9,
                        "b": 0.4,
                        "epsilon": 0.3,
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    note_path = tmp_path / "note.md"
    note_path.write_text("accepted", encoding="utf-8")

    p1, p2, p3, p4 = _patch_command_io(queries, paths, split_hash="split-hash-1", finalist="e5")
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
    tuning_out = tmp_path / "national_benchmark_tuning_results.json"
    tuning_out.write_text(
        json.dumps(
            {
                "split": "tuning",
                "synthetic": False,
                "split_hash": "split-hash-1",
                "provenance": provenance_payload,
            }
        ),
        encoding="utf-8",
    )
    note_path = tmp_path / "note.md"
    note_path.write_text("accepted", encoding="utf-8")

    p1, p2, p3, p4 = _patch_command_io(queries, paths, split_hash="split-hash-1", finalist="e5")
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

    mp1, mp2, mp3, mp4 = _patch_command_io(queries, paths, split_hash="split-hash-1", finalist="e5")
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


def test_measurement_without_bm25_grid_in_tuning_output_omits_grid_block(tmp_path: Path):
    queries, paths = _make_battery_fixture(tmp_path / "battery")
    tuning_out = tmp_path / "national_benchmark_tuning_results.json"
    tuning_out.write_text(
        json.dumps(
            {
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
        ),
        encoding="utf-8",
    )
    note_path = tmp_path / "note.md"
    note_path.write_text("accepted", encoding="utf-8")
    meas_out = tmp_path / "meas.json"

    mp1, mp2, mp3, mp4 = _patch_command_io(queries, paths, split_hash="split-hash-1", finalist="e5")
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
            allow_real_data=True,
            skip_r2=True,
        )

    assert spy_r1.call_args.kwargs["bm25_k1"] == 1.2
    assert spy_r1.call_args.kwargs["bm25_b"] == 0.4
    assert spy_r1.call_args.kwargs["bm25_epsilon"] == 0.25
    meas_payload = json.loads(meas_out.read_text(encoding="utf-8"))
    assert "bm25_grid" not in meas_payload["provenance"]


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
