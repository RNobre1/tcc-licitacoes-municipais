import gzip
import hashlib
import json
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pytest


def _write_export(path: Path, rows: list[tuple[int, str]]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with (
        open(path, "wb") as raw_fh,
        gzip.GzipFile(filename="", mode="wb", fileobj=raw_fh, mtime=0) as gz,
    ):
        for idx, text in rows:
            line = json.dumps({"i": idx, "t": text}, ensure_ascii=False) + "\n"
            gz.write(line.encode("utf-8"))
    return path


def _fake_encode(texts: list[str], dim: int = 16, dtype: np.dtype = np.float32) -> np.ndarray:
    rows = []
    for text in texts:
        digest = hashlib.sha256(text.encode("utf-8")).digest()
        raw = np.frombuffer(digest[:dim], dtype=np.uint8).astype(np.float64) - 127.5
        norm = float(np.linalg.norm(raw))
        vec = raw / norm if norm > 0 else np.ones(dim, dtype=np.float64) / np.sqrt(dim)
        rows.append(vec)
    return np.vstack(rows).astype(dtype)


def test_vectors_module_has_no_heavy_or_project_imports():
    script = (
        "import sys; "
        "import evaluation.battery.vectors; "
        "bad = [m for m in ('torch', 'sentence_transformers', 'transformers', 'django') "
        "if m in sys.modules]; "
        "assert not bad, f'unexpected imports: {bad}'"
    )
    proc = subprocess.run(
        [sys.executable, "-c", script],
        cwd=str(Path(__file__).resolve().parent.parent),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr


def test_encode_applies_prefix_and_handles_chunk_boundaries_and_partial_last_chunk(tmp_path: Path):
    from evaluation.battery.vectors import encode_corpus

    in_path = _write_export(tmp_path / "in.jsonl.gz", [(i, f"item {i}") for i in range(7)])
    out_dir = tmp_path / "out"
    seen_texts: list[str] = []

    def recorder(texts: list[str]) -> np.ndarray:
        seen_texts.extend(texts)
        return _fake_encode(texts, dim=12)

    manifest = encode_corpus(
        input_path=in_path,
        output_dir=out_dir,
        model="fake/model",
        revision="abc123",
        prefix="passage: ",
        chunk_rows=3,
        max_seq_length=256,
        encode_fn=recorder,
    )

    assert seen_texts == [f"passage: item {i}" for i in range(7)]

    chunk_files = sorted(p.name for p in out_dir.glob("chunk-*.npy"))
    assert chunk_files == ["chunk-00000.npy", "chunk-00001.npy", "chunk-00002.npy"]

    c0 = np.load(out_dir / "chunk-00000.npy")
    c1 = np.load(out_dir / "chunk-00001.npy")
    c2 = np.load(out_dir / "chunk-00002.npy")
    assert c0.shape == (3, 12) and c0.dtype == np.float32
    assert c1.shape == (3, 12) and c1.dtype == np.float32
    assert c2.shape == (1, 12) and c2.dtype == np.float32
    assert manifest["rows"] == 7
    assert manifest["dim"] == 12


def test_encode_limit_caps_rows_and_chunks(tmp_path: Path):
    from evaluation.battery.vectors import encode_corpus

    in_path = _write_export(tmp_path / "in.jsonl.gz", [(i, f"row {i}") for i in range(10)])
    out_dir = tmp_path / "out"

    manifest = encode_corpus(
        input_path=in_path,
        output_dir=out_dir,
        model="fake/model",
        revision="rev1",
        chunk_rows=4,
        limit=5,
        encode_fn=lambda texts: _fake_encode(texts, dim=8),
    )

    assert manifest["rows"] == 5
    assert manifest["limit"] == 5
    assert [c["file"] for c in manifest["chunks"]] == ["chunk-00000.npy", "chunk-00001.npy"]
    assert np.load(out_dir / "chunk-00000.npy").shape == (4, 8)
    assert np.load(out_dir / "chunk-00001.npy").shape == (1, 8)


def test_encode_resume_skips_existing_chunks_and_ignores_leftover_tmp(tmp_path: Path):
    from evaluation.battery.vectors import encode_corpus

    in_path = _write_export(tmp_path / "in.jsonl.gz", [(i, f"doc {i}") for i in range(7)])
    out_dir = tmp_path / "out"

    encode_corpus(
        input_path=in_path,
        output_dir=out_dir,
        model="fake/model",
        revision="rev1",
        chunk_rows=3,
        encode_fn=lambda texts: _fake_encode(texts, dim=8),
    )

    # Simulate crash during chunk 1 after chunk 0 completed: remove chunk 1 & 2, leave .tmp
    (out_dir / "chunk-00001.npy").unlink()
    (out_dir / "chunk-00002.npy").unlink()
    (out_dir / "manifest.json").unlink()
    leftover_tmp = out_dir / "chunk-00001.npy.tmp"
    leftover_tmp.write_bytes(b"corrupt-partial-bytes")

    calls = 0
    seen_batches: list[list[str]] = []

    def counting_encode(texts: list[str]) -> np.ndarray:
        nonlocal calls
        calls += 1
        seen_batches.append(list(texts))
        return _fake_encode(texts, dim=8)

    manifest = encode_corpus(
        input_path=in_path,
        output_dir=out_dir,
        model="fake/model",
        revision="rev1",
        chunk_rows=3,
        encode_fn=counting_encode,
    )

    assert calls == 2
    assert seen_batches == [["doc 3", "doc 4", "doc 5"], ["doc 6"]]
    assert not leftover_tmp.exists()
    assert manifest["rows"] == 7
    assert len(manifest["chunks"]) == 3


def test_encode_refuses_run_json_mismatch_but_allows_batch_size_and_device_change(tmp_path: Path):
    from evaluation.battery.vectors import encode_corpus

    in_path = _write_export(tmp_path / "in.jsonl.gz", [(i, f"doc {i}") for i in range(4)])
    out_dir = tmp_path / "out"

    encode_corpus(
        input_path=in_path,
        output_dir=out_dir,
        model="fake/model",
        revision="rev1",
        prefix="p: ",
        chunk_rows=2,
        batch_size=64,
        device="cpu",
        encode_fn=lambda texts: _fake_encode(texts, dim=8),
    )

    # Batch-size and device changes must be accepted on resume
    encode_corpus(
        input_path=in_path,
        output_dir=out_dir,
        model="fake/model",
        revision="rev1",
        prefix="p: ",
        chunk_rows=2,
        batch_size=256,
        device="cuda",
        encode_fn=lambda texts: _fake_encode(texts, dim=8),
    )

    # Vector-affecting changes must be refused
    with pytest.raises(ValueError, match="run.json"):
        encode_corpus(
            input_path=in_path,
            output_dir=out_dir,
            model="fake/model",
            revision="rev1",
            prefix="other: ",
            chunk_rows=2,
            encode_fn=lambda texts: _fake_encode(texts, dim=8),
        )


def test_encode_refuses_gap_in_row_ids(tmp_path: Path):
    from evaluation.battery.vectors import encode_corpus

    in_path = _write_export(tmp_path / "gap.jsonl.gz", [(0, "a"), (1, "b"), (3, "c")])
    out_dir = tmp_path / "out"

    with pytest.raises(ValueError, match="gap|expected i=2"):
        encode_corpus(
            input_path=in_path,
            output_dir=out_dir,
            model="fake/model",
            revision="rev1",
            chunk_rows=10,
            encode_fn=lambda texts: _fake_encode(texts, dim=8),
        )


def test_encode_validates_encoder_shape_dim_and_dtype(tmp_path: Path):
    from evaluation.battery.vectors import encode_corpus

    in_path = _write_export(tmp_path / "in.jsonl.gz", [(i, f"doc {i}") for i in range(4)])

    # Wrong row count
    with pytest.raises(ValueError, match="row"):
        encode_corpus(
            input_path=in_path,
            output_dir=tmp_path / "bad_rows",
            model="fake/model",
            revision="rev1",
            chunk_rows=4,
            encode_fn=lambda texts: _fake_encode(texts[:-1], dim=8),
        )

    # Not 2-D
    with pytest.raises(ValueError, match="2-D"):
        encode_corpus(
            input_path=in_path,
            output_dir=tmp_path / "bad_ndim",
            model="fake/model",
            revision="rev1",
            chunk_rows=4,
            encode_fn=lambda texts: np.zeros(len(texts), dtype=np.float32),
        )

    # Float16 refused
    with pytest.raises(ValueError, match="dtype|float16"):
        encode_corpus(
            input_path=in_path,
            output_dir=tmp_path / "bad_dtype",
            model="fake/model",
            revision="rev1",
            chunk_rows=4,
            encode_fn=lambda texts: _fake_encode(texts, dim=8, dtype=np.float16),
        )

    # Dim mismatch between chunks
    call_idx = 0

    def changing_dim(texts: list[str]) -> np.ndarray:
        nonlocal call_idx
        call_idx += 1
        return _fake_encode(texts, dim=8 if call_idx == 1 else 16)

    with pytest.raises(ValueError, match="dim"):
        encode_corpus(
            input_path=in_path,
            output_dir=tmp_path / "bad_dim",
            model="fake/model",
            revision="rev1",
            chunk_rows=2,
            encode_fn=changing_dim,
        )

    # Float64 is accepted and cast to float32
    out_f64 = tmp_path / "ok_f64"
    manifest = encode_corpus(
        input_path=in_path,
        output_dir=out_f64,
        model="fake/model",
        revision="rev1",
        chunk_rows=4,
        encode_fn=lambda texts: _fake_encode(texts, dim=8, dtype=np.float64),
    )
    assert manifest["dtype"] == "float32"
    assert np.load(out_f64 / "chunk-00000.npy").dtype == np.float32


def test_encode_writes_complete_manifest_with_hashes_and_logs(tmp_path: Path):
    from evaluation.battery.vectors import encode_corpus

    in_path = _write_export(tmp_path / "in.jsonl.gz", [(i, f"doc {i}") for i in range(5)])
    out_dir = tmp_path / "out"
    logs: list[str] = []

    manifest = encode_corpus(
        input_path=in_path,
        output_dir=out_dir,
        model="fake/model",
        revision="rev1",
        prefix="passage: ",
        trust_remote_code=True,
        config_kwargs={"unpad_inputs": False},
        max_seq_length=512,
        chunk_rows=3,
        limit=None,
        encode_fn=lambda texts: _fake_encode(texts, dim=10),
        log_fn=logs.append,
    )

    manifest_path = out_dir / "manifest.json"
    run_path = out_dir / "run.json"
    assert manifest_path.is_file()
    assert run_path.is_file()

    disk_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    disk_run = json.loads(run_path.read_text(encoding="utf-8"))
    assert disk_manifest == manifest

    for key in (
        "model",
        "revision",
        "prefix",
        "trust_remote_code",
        "config_kwargs",
        "max_seq_length",
        "chunk_rows",
        "limit",
        "input_sha256",
    ):
        assert disk_manifest[key] == disk_run[key]

    assert disk_manifest["input_sha256"] == hashlib.sha256(in_path.read_bytes()).hexdigest()
    assert disk_manifest["rows"] == 5
    assert disk_manifest["dim"] == 10
    assert disk_manifest["dtype"] == "float32"
    assert disk_manifest["normalized"] is True
    assert isinstance(disk_manifest["encode_seconds"], float)
    assert set(disk_manifest["versions"].keys()) == {
        "python",
        "numpy",
        "torch",
        "sentence_transformers",
        "transformers",
    }
    assert "gpu" in disk_manifest
    for chunk_entry in disk_manifest["chunks"]:
        chunk_bytes = (out_dir / chunk_entry["file"]).read_bytes()
        assert chunk_entry["sha256"] == hashlib.sha256(chunk_bytes).hexdigest()
    assert len(logs) == 2


def test_verify_catches_corrupted_and_missing_chunk(tmp_path: Path):
    from evaluation.battery.vectors import encode_corpus, main, verify_output_dir

    in_path = _write_export(tmp_path / "in.jsonl.gz", [(i, f"doc {i}") for i in range(4)])
    out_dir = tmp_path / "out"
    encode_corpus(
        input_path=in_path,
        output_dir=out_dir,
        model="fake/model",
        revision="rev1",
        chunk_rows=2,
        encode_fn=lambda texts: _fake_encode(texts, dim=8),
    )

    verify_output_dir(out_dir)
    assert main(["verify", str(out_dir)]) == 0

    # Corrupt chunk 1
    chunk_1 = out_dir / "chunk-00001.npy"
    original_bytes = chunk_1.read_bytes()
    chunk_1.write_bytes(b"corrupted" + original_bytes[9:])
    with pytest.raises(ValueError, match="chunk-00001.npy"):
        verify_output_dir(out_dir)
    assert main(["verify", str(out_dir)]) != 0

    # Missing chunk 1
    chunk_1.unlink()
    with pytest.raises(ValueError, match="chunk-00001.npy"):
        verify_output_dir(out_dir)
    assert main(["verify", str(out_dir)]) != 0


def test_compare_identical_and_perturbed_directories(tmp_path: Path, capsys: pytest.CaptureFixture):
    from evaluation.battery.vectors import encode_corpus, main

    in_path = _write_export(tmp_path / "in.jsonl.gz", [(i, f"sample text {i}") for i in range(40)])
    dir_a = tmp_path / "dir_a"
    dir_b = tmp_path / "dir_b"

    encode_corpus(
        input_path=in_path,
        output_dir=dir_a,
        model="fake/model",
        revision="rev1",
        chunk_rows=15,
        encode_fn=lambda texts: _fake_encode(texts, dim=16),
    )
    encode_corpus(
        input_path=in_path,
        output_dir=dir_b,
        model="fake/model",
        revision="rev1",
        chunk_rows=20,
        encode_fn=lambda texts: _fake_encode(texts, dim=16),
    )
    capsys.readouterr()

    exit_ok = main(["compare", str(dir_a), str(dir_b), "--rows", "30"])
    captured = capsys.readouterr()
    report_ok = json.loads(captured.out)
    assert exit_ok == 0
    assert report_ok["max_abs_diff"] == 0.0
    assert report_ok["min_cosine"] == pytest.approx(1.0)
    assert report_ok["mean_top10_overlap"] == 1.0
    assert report_ok["min_top10_overlap"] == 1.0
    assert report_ok["passed"] is True

    # Perturb dir_b substantially so cosine and top-10 overlap drop below thresholds
    rng = np.random.default_rng(123)
    for chunk_file in sorted(dir_b.glob("chunk-*.npy")):
        arr = np.load(chunk_file)
        perturbed = arr + rng.normal(0.0, 0.5, size=arr.shape).astype(np.float32)
        norms = np.linalg.norm(perturbed, axis=1, keepdims=True)
        perturbed = (perturbed / norms).astype(np.float32)
        with open(chunk_file, "wb") as fh:
            np.save(fh, perturbed)

    exit_fail = main(["compare", str(dir_a), str(dir_b), "--rows", "30"])
    captured_fail = capsys.readouterr()
    report_fail = json.loads(captured_fail.out)
    assert exit_fail != 0
    assert report_fail["max_abs_diff"] > 0.01
    assert report_fail["min_cosine"] < 0.9999
    assert report_fail["mean_top10_overlap"] < 0.99
    assert report_fail["passed"] is False


def test_encode_cli_parses_config_kwargs_and_passes_model_options(tmp_path: Path):
    from evaluation.battery.vectors import main

    in_path = _write_export(tmp_path / "in.jsonl.gz", [(i, f"doc {i}") for i in range(3)])
    out_dir = tmp_path / "out_cli"

    with patch(
        "evaluation.battery.vectors.load_sentence_transformer_encoder",
        return_value=(lambda texts: _fake_encode(texts, dim=6), 384),
    ) as mock_loader:
        rc = main(
            [
                "encode",
                "--input",
                str(in_path),
                "--output-dir",
                str(out_dir),
                "--model",
                "Snowflake/snowflake-arctic-embed-m-v2.0",
                "--revision",
                "95c2741480856aa9666782eb4afe11959938017f",
                "--trust-remote-code",
                "--config-kwargs",
                '{"use_memory_efficient_attention": false}',
                "--batch-size",
                "64",
                "--chunk-rows",
                "2",
                "--device",
                "cpu",
                "--limit",
                "3",
            ]
        )

    assert rc == 0
    mock_loader.assert_called_once_with(
        model_id="Snowflake/snowflake-arctic-embed-m-v2.0",
        revision="95c2741480856aa9666782eb4afe11959938017f",
        trust_remote_code=True,
        config_kwargs={"use_memory_efficient_attention": False},
        max_seq_length=None,
        batch_size=64,
        device="cpu",
    )
    manifest = json.loads((out_dir / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["max_seq_length"] == 384
    assert manifest["trust_remote_code"] is True
    assert manifest["config_kwargs"] == {"use_memory_efficient_attention": False}
