import gzip
import hashlib
import importlib.metadata
import json
import subprocess
import sys
import time
import zlib
from pathlib import Path
from types import ModuleType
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


def _write_raw_gzip_lines(path: Path, records: list[object]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with (
        open(path, "wb") as raw_fh,
        gzip.GzipFile(filename="", mode="wb", fileobj=raw_fh, mtime=0) as gz,
    ):
        for rec in records:
            line = json.dumps(rec, ensure_ascii=False) + "\n"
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


def _save_npy(path: Path, arr: np.ndarray) -> str:
    with open(path, "wb") as fh:
        np.save(fh, arr)
    return hashlib.sha256(path.read_bytes()).hexdigest()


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
    real_sha0 = hashlib.sha256((out_dir / "chunk-00000.npy").read_bytes()).hexdigest()
    assert manifest["chunks"][0]["sha256"] == real_sha0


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


@pytest.mark.parametrize(
    ("field", "override_value"),
    [
        ("model", "other/model"),
        ("revision", "rev2"),
        ("prefix", "other: "),
        ("trust_remote_code", True),
        ("config_kwargs", {"unpad_inputs": True}),
        ("max_seq_length", 128),
        ("chunk_rows", 3),
        ("limit", 3),
        ("input_sha256", "different_input"),
    ],
)
def test_encode_refuses_every_vector_relevant_run_json_mismatch(
    tmp_path: Path, field: str, override_value: object
):
    from evaluation.battery.vectors import encode_corpus

    in_path = _write_export(tmp_path / "in.jsonl.gz", [(i, f"doc {i}") for i in range(4)])
    out_dir = tmp_path / "out"

    base_kwargs = {
        "input_path": in_path,
        "output_dir": out_dir,
        "model": "fake/model",
        "revision": "rev1",
        "prefix": "p: ",
        "trust_remote_code": False,
        "config_kwargs": None,
        "max_seq_length": 256,
        "chunk_rows": 2,
        "limit": None,
    }
    encode_corpus(**base_kwargs, encode_fn=lambda texts: _fake_encode(texts, dim=8))

    resume_kwargs = dict(base_kwargs)
    if field == "input_sha256":
        other_in = _write_export(
            tmp_path / "in_other.jsonl.gz", [(i, f"changed {i}") for i in range(4)]
        )
        resume_kwargs["input_path"] = other_in
    else:
        resume_kwargs[field] = override_value

    with pytest.raises(ValueError, match="run.json"):
        encode_corpus(**resume_kwargs, encode_fn=lambda texts: _fake_encode(texts, dim=8))


@pytest.mark.parametrize(
    "version_key",
    ["python", "numpy", "torch", "sentence_transformers", "transformers"],
)
def test_encode_stores_versions_in_run_json_and_refuses_mismatch_on_resume(
    tmp_path: Path, version_key: str
):
    from evaluation.battery.vectors import _collect_library_versions, encode_corpus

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

    run_path = out_dir / "run.json"
    run_data = json.loads(run_path.read_text(encoding="utf-8"))
    assert run_data["versions"] == _collect_library_versions()

    run_data["versions"][version_key] = "99.99.99-mismatch"
    run_path.write_text(json.dumps(run_data), encoding="utf-8")
    (out_dir / "chunk-00001.npy").unlink()
    (out_dir / "manifest.json").unlink()

    with pytest.raises(ValueError) as exc_info:
        encode_corpus(
            input_path=in_path,
            output_dir=out_dir,
            model="fake/model",
            revision="rev1",
            chunk_rows=2,
            encode_fn=lambda texts: _fake_encode(texts, dim=8),
        )
    msg = str(exc_info.value)
    assert "run.json" in msg
    assert version_key in msg
    if version_key == "torch":
        assert "restart" in msg.lower()
        assert "install" in msg.lower()


def test_encode_version_refusal_lists_each_differing_field(tmp_path: Path):
    from evaluation.battery.vectors import encode_corpus

    in_path = _write_export(tmp_path / "in.jsonl.gz", [(i, f"doc {i}") for i in range(4)])
    out_dir = tmp_path / "out_multi_ver"

    encode_corpus(
        input_path=in_path,
        output_dir=out_dir,
        model="fake/model",
        revision="rev1",
        chunk_rows=2,
        encode_fn=lambda texts: _fake_encode(texts, dim=8),
    )

    run_path = out_dir / "run.json"
    run_data = json.loads(run_path.read_text(encoding="utf-8"))
    run_data["versions"]["python"] = "3.11.0-old"
    run_data["versions"]["numpy"] = "1.26.0-old"
    run_data["versions"]["transformers"] = "4.0.0-old"
    run_path.write_text(json.dumps(run_data), encoding="utf-8")

    with pytest.raises(ValueError) as exc_info:
        encode_corpus(
            input_path=in_path,
            output_dir=out_dir,
            model="fake/model",
            revision="rev1",
            chunk_rows=2,
            encode_fn=lambda texts: _fake_encode(texts, dim=8),
        )

    msg = str(exc_info.value)
    assert "python: '3.11.0-old'" in msg
    assert "numpy: '1.26.0-old'" in msg
    assert "transformers: '4.0.0-old'" in msg
    assert "torch:" not in msg
    assert "sentence_transformers:" not in msg


def test_package_version_uses_metadata_even_when_module_is_in_sys_modules(
    monkeypatch: pytest.MonkeyPatch,
):
    from evaluation.battery.vectors import _collect_library_versions, _package_version

    real_version = importlib.metadata.version

    def fake_metadata_version(package_name: str) -> str:
        if package_name == "torch":
            return "2.15.0"
        return real_version(package_name)

    monkeypatch.setattr(importlib.metadata, "version", fake_metadata_version)
    monkeypatch.delitem(sys.modules, "torch", raising=False)
    expected = _package_version("torch")
    assert expected == "2.15.0"
    assert _collect_library_versions()["torch"] == expected

    fake_torch = ModuleType("torch")
    fake_torch.__version__ = "2.15.0+cu132"
    monkeypatch.setitem(sys.modules, "torch", fake_torch)

    assert _package_version("torch") == expected
    assert _collect_library_versions()["torch"] == expected
    assert _package_version("nonexistent-battery-pkg") is None


def test_encode_writes_run_json_before_first_chunk(tmp_path: Path):
    from evaluation.battery.vectors import encode_corpus

    in_path = _write_export(tmp_path / "in.jsonl.gz", [(i, f"doc {i}") for i in range(4)])

    # Failure on the very first chunk: run.json is already on disk, no chunk, no manifest
    out_zero = tmp_path / "fail_chunk_0"

    def fail_immediately(texts: list[str]) -> np.ndarray:
        assert (out_zero / "run.json").is_file()
        raise RuntimeError("boom-0")

    with pytest.raises(RuntimeError, match="boom-0"):
        encode_corpus(
            input_path=in_path,
            output_dir=out_zero,
            model="fake/model",
            revision="rev1",
            chunk_rows=2,
            encode_fn=fail_immediately,
        )
    assert (out_zero / "run.json").is_file()
    assert not (out_zero / "chunk-00000.npy").exists()
    assert not (out_zero / "manifest.json").exists()

    # Failure on chunk 1: run.json and chunk-00000.npy exist, no manifest.json
    out_one = tmp_path / "fail_chunk_1"
    calls = 0

    def fail_second(texts: list[str]) -> np.ndarray:
        nonlocal calls
        calls += 1
        if calls == 2:
            raise RuntimeError("boom-1")
        return _fake_encode(texts, dim=8)

    with pytest.raises(RuntimeError, match="boom-1"):
        encode_corpus(
            input_path=in_path,
            output_dir=out_one,
            model="fake/model",
            revision="rev1",
            chunk_rows=2,
            encode_fn=fail_second,
        )
    assert (out_one / "run.json").is_file()
    assert (out_one / "chunk-00000.npy").is_file()
    assert not (out_one / "chunk-00001.npy").exists()
    assert not (out_one / "manifest.json").exists()


def test_encode_resume_refuses_corrupt_or_mismatched_existing_chunk(tmp_path: Path):
    from evaluation.battery.vectors import encode_corpus

    in_path = _write_export(tmp_path / "in.jsonl.gz", [(i, f"doc {i}") for i in range(4)])

    def setup_dir(name: str) -> Path:
        out_dir = tmp_path / name
        encode_corpus(
            input_path=in_path,
            output_dir=out_dir,
            model="fake/model",
            revision="rev1",
            chunk_rows=2,
            encode_fn=lambda texts: _fake_encode(texts, dim=8),
        )
        (out_dir / "manifest.json").unlink()
        return out_dir

    # Wrong row count in chunk 0
    d_rows = setup_dir("bad_resume_rows")
    _save_npy(d_rows / "chunk-00000.npy", _fake_encode(["a"], dim=8))
    with pytest.raises(ValueError, match="row count"):
        encode_corpus(
            input_path=in_path,
            output_dir=d_rows,
            model="fake/model",
            revision="rev1",
            chunk_rows=2,
            encode_fn=lambda texts: _fake_encode(texts, dim=8),
        )

    # float64 dtype in chunk 0
    d_dtype = setup_dir("bad_resume_dtype")
    _save_npy(d_dtype / "chunk-00000.npy", _fake_encode(["a", "b"], dim=8, dtype=np.float64))
    with pytest.raises(ValueError, match="dtype"):
        encode_corpus(
            input_path=in_path,
            output_dir=d_dtype,
            model="fake/model",
            revision="rev1",
            chunk_rows=2,
            encode_fn=lambda texts: _fake_encode(texts, dim=8),
        )

    # 1-D array in chunk 0
    d_ndim = setup_dir("bad_resume_ndim")
    _save_npy(d_ndim / "chunk-00000.npy", np.zeros(2, dtype=np.float32))
    with pytest.raises(ValueError, match="ndim|dtype"):
        encode_corpus(
            input_path=in_path,
            output_dir=d_ndim,
            model="fake/model",
            revision="rev1",
            chunk_rows=2,
            encode_fn=lambda texts: _fake_encode(texts, dim=8),
        )

    # Different dim in chunk 1 vs chunk 0
    d_dim = setup_dir("bad_resume_dim")
    _save_npy(d_dim / "chunk-00001.npy", _fake_encode(["c", "d"], dim=12))
    with pytest.raises(ValueError, match="dim"):
        encode_corpus(
            input_path=in_path,
            output_dir=d_dim,
            model="fake/model",
            revision="rev1",
            chunk_rows=2,
            encode_fn=lambda texts: _fake_encode(texts, dim=8),
        )

    # Truncated .npy file in chunk 0
    d_trunc = setup_dir("bad_resume_trunc")
    raw_bytes = (d_trunc / "chunk-00000.npy").read_bytes()
    (d_trunc / "chunk-00000.npy").write_bytes(raw_bytes[: len(raw_bytes) // 2])
    with pytest.raises(ValueError):
        encode_corpus(
            input_path=in_path,
            output_dir=d_trunc,
            model="fake/model",
            revision="rev1",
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


@pytest.mark.parametrize(
    ("name", "records", "match"),
    [
        ("bool_false_i", [{"i": False, "t": "a"}], "expected i=0"),
        ("bool_true_i", [{"i": 0, "t": "a"}, {"i": True, "t": "b"}], "expected i=1"),
        ("null_t", [{"i": 0, "t": None}], "text must be a string"),
        ("int_t", [{"i": 0, "t": 123}], "text must be a string"),
    ],
)
def test_input_scan_and_encode_loop_refuse_boolean_i_and_null_or_non_string_t(
    tmp_path: Path, name: str, records: list[object], match: str
):
    from evaluation.battery.vectors import _validate_input_file, encode_corpus

    in_path = _write_raw_gzip_lines(tmp_path / f"{name}.jsonl.gz", records)

    # 1. Fail-fast input scan refuses it
    with pytest.raises(ValueError, match=match):
        _validate_input_file(in_path)

    # 2. Encode loop also refuses it even when pre-scan is bypassed
    with pytest.raises(ValueError, match=match):
        encode_corpus(
            input_path=in_path,
            output_dir=tmp_path / f"out_{name}",
            model="fake/model",
            revision="rev1",
            chunk_rows=10,
            encode_fn=lambda texts: _fake_encode(texts, dim=8),
            _input_validated=True,
        )


def test_encode_corrupted_gzip_middle_byte_raises_translated_value_error(tmp_path: Path):
    from evaluation.battery.vectors import encode_corpus

    rows = [(i, f"description line number {i} with payload {i * 7}") for i in range(100)]
    in_path = _write_export(tmp_path / "mid_corrupt.jsonl.gz", rows)
    raw = bytearray(in_path.read_bytes())
    raw[len(raw) // 2] ^= 0xFF
    in_path.write_bytes(bytes(raw))

    # Confirm the raw gzip stream actually fails with zlib/gzip corruption when read directly
    with (
        pytest.raises((zlib.error, EOFError, OSError)),
        gzip.open(in_path, "rt", encoding="utf-8", newline="\n") as fh,
    ):
        fh.read()

    out_dir = tmp_path / "out_mid_corrupt"
    calls = 0

    def spy_encode(texts: list[str]) -> np.ndarray:
        nonlocal calls
        calls += 1
        return _fake_encode(texts, dim=8)

    with pytest.raises(ValueError, match="failed integrity scan"):
        encode_corpus(
            input_path=in_path,
            output_dir=out_dir,
            model="fake/model",
            revision="rev1",
            chunk_rows=20,
            encode_fn=spy_encode,
        )
    assert calls == 0


def test_encode_input_fails_fast_before_encoding_any_chunk(tmp_path: Path):
    from evaluation.battery.vectors import encode_corpus

    # Gap after chunk 0 (row 4 has i=99 with chunk_rows=2): must fail before encoding chunk 0
    gap_in = _write_export(
        tmp_path / "late_gap.jsonl.gz",
        [(0, "a"), (1, "b"), (2, "c"), (3, "d"), (99, "bad")],
    )
    out_gap = tmp_path / "out_gap"
    gap_calls = 0

    def spy_gap(texts: list[str]) -> np.ndarray:
        nonlocal gap_calls
        gap_calls += 1
        return _fake_encode(texts, dim=8)

    with pytest.raises(ValueError, match="gap|expected i=4"):
        encode_corpus(
            input_path=gap_in,
            output_dir=out_gap,
            model="fake/model",
            revision="rev1",
            chunk_rows=2,
            encode_fn=spy_gap,
        )
    assert gap_calls == 0
    assert not (out_gap / "chunk-00000.npy").exists()
    assert not (out_gap / "run.json").exists()

    # Corrupt/truncated gzip tail after chunk 0: must fail before encoding chunk 0
    trunc_in = _write_export(
        tmp_path / "trunc.jsonl.gz",
        [(i, f"text {i}") for i in range(6)],
    )
    raw = trunc_in.read_bytes()
    trunc_in.write_bytes(raw[:-6])
    out_trunc = tmp_path / "out_trunc"
    trunc_calls = 0

    def spy_trunc(texts: list[str]) -> np.ndarray:
        nonlocal trunc_calls
        trunc_calls += 1
        return _fake_encode(texts, dim=8)

    with pytest.raises(ValueError):
        encode_corpus(
            input_path=trunc_in,
            output_dir=out_trunc,
            model="fake/model",
            revision="rev1",
            chunk_rows=2,
            encode_fn=spy_trunc,
        )
    assert trunc_calls == 0
    assert not (out_trunc / "chunk-00000.npy").exists()
    assert not (out_trunc / "run.json").exists()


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


def test_encode_checks_unit_norms_on_every_chunk_in_float32_slices(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    from evaluation.battery.vectors import encode_corpus

    in_path = _write_export(tmp_path / "in.jsonl.gz", [(i, f"doc {i}") for i in range(6)])

    # Norms well off 1.0 on chunk 0 are refused without writing chunk 0
    out_bad = tmp_path / "bad_norm"
    with pytest.raises(ValueError, match="norm"):
        encode_corpus(
            input_path=in_path,
            output_dir=out_bad,
            model="fake/model",
            revision="rev1",
            chunk_rows=2,
            encode_fn=lambda texts: _fake_encode(texts, dim=8) * np.float32(2.0),
        )
    assert not (out_bad / "chunk-00000.npy").exists()

    # Zero vectors are refused
    out_zero = tmp_path / "zero_norm"
    with pytest.raises(ValueError, match="norm"):
        encode_corpus(
            input_path=in_path,
            output_dir=out_zero,
            model="fake/model",
            revision="rev1",
            chunk_rows=2,
            encode_fn=lambda texts: np.zeros((len(texts), 8), dtype=np.float32),
        )
    assert not (out_zero / "chunk-00000.npy").exists()

    # Deviation just outside 1e-3 is refused
    out_just_out = tmp_path / "just_outside"
    with pytest.raises(ValueError, match="norm"):
        encode_corpus(
            input_path=in_path,
            output_dir=out_just_out,
            model="fake/model",
            revision="rev1",
            chunk_rows=2,
            encode_fn=lambda texts: _fake_encode(texts, dim=8) * np.float32(1.002),
        )
    assert not (out_just_out / "chunk-00000.npy").exists()

    # Deviation within 1e-3 is accepted
    out_just_in = tmp_path / "just_inside"
    encode_corpus(
        input_path=in_path,
        output_dir=out_just_in,
        model="fake/model",
        revision="rev1",
        chunk_rows=2,
        encode_fn=lambda texts: _fake_encode(texts, dim=8) * np.float32(1.0005),
    )
    assert (out_just_in / "chunk-00000.npy").is_file()

    # Third chunk with norm 3.0 is refused (and chunk 2 file is not written)
    out_third = tmp_path / "third_chunk_bad"
    chunk_call = 0

    def bad_on_third(texts: list[str]) -> np.ndarray:
        nonlocal chunk_call
        chunk_call += 1
        vecs = _fake_encode(texts, dim=8)
        if chunk_call == 3:
            vecs = vecs * np.float32(3.0)
        return vecs

    with pytest.raises(ValueError, match="norm"):
        encode_corpus(
            input_path=in_path,
            output_dir=out_third,
            model="fake/model",
            revision="rev1",
            chunk_rows=2,
            encode_fn=bad_on_third,
        )
    assert (out_third / "chunk-00000.npy").is_file()
    assert (out_third / "chunk-00001.npy").is_file()
    assert not (out_third / "chunk-00002.npy").exists()

    # Large chunk (>10k rows) is sliced in float32 batches of <=10k rows without full float64 copy
    large_in = _write_export(tmp_path / "large.jsonl.gz", [(i, f"r{i}") for i in range(25_000)])
    seen_slices: list[tuple[int, np.dtype]] = []
    real_norm = np.linalg.norm

    def spy_norm(arr, *args, **kwargs):
        seen_slices.append((arr.shape[0], arr.dtype))
        return real_norm(arr, *args, **kwargs)

    def encode_25k_with_bad_tail(texts: list[str]) -> np.ndarray:
        vecs = np.zeros((len(texts), 4), dtype=np.float32)
        vecs[:, 0] = np.float32(1.0)
        vecs[20_005, 0] = np.float32(3.0)
        return vecs

    monkeypatch.setattr("evaluation.battery.vectors.np.linalg.norm", spy_norm)
    out_large = tmp_path / "large_bad"
    with pytest.raises(ValueError, match="norm"):
        encode_corpus(
            input_path=large_in,
            output_dir=out_large,
            model="fake/model",
            revision="rev1",
            chunk_rows=25_000,
            encode_fn=encode_25k_with_bad_tail,
        )
    assert not (out_large / "chunk-00000.npy").exists()
    assert seen_slices == [
        (10_000, np.dtype("float32")),
        (10_000, np.dtype("float32")),
        (5_000, np.dtype("float32")),
    ]


def test_encode_log_rps_counts_only_rows_encoded_in_current_invocation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    from evaluation.battery.vectors import encode_corpus

    in_path = _write_export(tmp_path / "in.jsonl.gz", [(i, f"doc {i}") for i in range(6)])
    out_dir = tmp_path / "out_rps"

    encode_corpus(
        input_path=in_path,
        output_dir=out_dir,
        model="fake/model",
        revision="rev1",
        chunk_rows=2,
        encode_fn=lambda texts: _fake_encode(texts, dim=8),
    )
    (out_dir / "chunk-00002.npy").unlink()
    (out_dir / "manifest.json").unlink()

    # start_time=100, chunk0=102 (+2s), chunk1=104 (+4s), chunk2=105 (+5s), end=105
    ticks = iter([100.0, 102.0, 104.0, 105.0, 105.0])
    monkeypatch.setattr("evaluation.battery.vectors.time.monotonic", lambda: next(ticks))

    logs: list[str] = []
    encode_corpus(
        input_path=in_path,
        output_dir=out_dir,
        model="fake/model",
        revision="rev1",
        chunk_rows=2,
        encode_fn=lambda texts: _fake_encode(texts, dim=8),
        log_fn=logs.append,
    )

    assert logs == [
        "chunk=0 rows=2 elapsed=2.00s rps=0.0",
        "chunk=1 rows=4 elapsed=4.00s rps=0.0",
        "chunk=2 rows=6 elapsed=5.00s rps=0.4",
    ]


def test_encode_lock_blocks_concurrent_process_releases_on_exit_and_recovers_after_sigkill(
    tmp_path: Path,
):
    from evaluation.battery.vectors import encode_corpus

    in_path = _write_export(tmp_path / "in.jsonl.gz", [(i, f"doc {i}") for i in range(4)])
    out_dir = tmp_path / "locked_out"
    ready_file = tmp_path / "child_ready"
    code_dir = str(Path(__file__).resolve().parent.parent)

    holder_script = (
        "import sys, numpy as np\n"
        "from pathlib import Path\n"
        "from evaluation.battery.vectors import encode_corpus\n"
        "ready = Path(sys.argv[3])\n"
        "def hold(texts):\n"
        "    ready.write_text('locked', encoding='utf-8')\n"
        "    sys.stdin.read()\n"
        "    dim = 8\n"
        "    out = np.ones((len(texts), dim), dtype=np.float32) / np.sqrt(dim)\n"
        "    return out\n"
        "encode_corpus(\n"
        "    input_path=sys.argv[1],\n"
        "    output_dir=sys.argv[2],\n"
        "    model='fake/model',\n"
        "    revision='rev1',\n"
        "    chunk_rows=2,\n"
        "    encode_fn=hold,\n"
        ")\n"
    )
    contender_script = (
        "import sys\n"
        "from evaluation.battery.vectors import encode_corpus\n"
        "try:\n"
        "    encode_corpus(\n"
        "        input_path=sys.argv[1],\n"
        "        output_dir=sys.argv[2],\n"
        "        model='fake/model',\n"
        "        revision='rev1',\n"
        "        chunk_rows=2,\n"
        "        encode_fn=lambda texts: None,\n"
        "    )\n"
        "except ValueError as exc:\n"
        "    print(exc, file=sys.stderr)\n"
        "    raise SystemExit(1)\n"
        "raise SystemExit(0)\n"
    )

    proc = subprocess.Popen(
        [sys.executable, "-c", holder_script, str(in_path), str(out_dir), str(ready_file)],
        cwd=code_dir,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        deadline = time.monotonic() + 10.0
        while not ready_file.exists():
            if proc.poll() is not None:
                raise AssertionError(f"Lock holder exited early: {proc.stderr.read()}")
            if time.monotonic() > deadline:
                raise TimeoutError("Timed out waiting for lock holder subprocess")
            time.sleep(0.02)

        # Bounded timeout ensures this fails immediately if the lock ever becomes blocking
        contender = subprocess.run(
            [sys.executable, "-c", contender_script, str(in_path), str(out_dir)],
            cwd=code_dir,
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        assert contender.returncode != 0
        assert "lock" in contender.stderr.lower()

        assert proc.stdin is not None
        proc.stdin.close()
        out, err = proc.communicate(timeout=10)
        assert proc.returncode == 0, err + out
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()

    # After clean exit, lock is released and another encode succeeds
    encode_corpus(
        input_path=in_path,
        output_dir=out_dir,
        model="fake/model",
        revision="rev1",
        chunk_rows=2,
        encode_fn=lambda texts: _fake_encode(texts, dim=8),
    )

    # Lock is also released if encode_corpus raises an exception
    err_dir = tmp_path / "err_lock_dir"
    with pytest.raises(RuntimeError, match="boom"):
        encode_corpus(
            input_path=in_path,
            output_dir=err_dir,
            model="fake/model",
            revision="rev1",
            chunk_rows=2,
            encode_fn=lambda _texts: (_ for _ in ()).throw(RuntimeError("boom")),
        )
    encode_corpus(
        input_path=in_path,
        output_dir=err_dir,
        model="fake/model",
        revision="rev1",
        chunk_rows=2,
        encode_fn=lambda texts: _fake_encode(texts, dim=8),
    )

    # Stale lock left after SIGKILL must be recovered automatically
    kill_dir = tmp_path / "sigkill_dir"
    kill_ready = tmp_path / "kill_ready"
    proc2 = subprocess.Popen(
        [sys.executable, "-c", holder_script, str(in_path), str(kill_dir), str(kill_ready)],
        cwd=code_dir,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        deadline = time.monotonic() + 10.0
        while not kill_ready.exists():
            if proc2.poll() is not None:
                raise AssertionError(f"Lock holder exited early: {proc2.stderr.read()}")
            if time.monotonic() > deadline:
                raise TimeoutError("Timed out waiting for second lock holder subprocess")
            time.sleep(0.02)
        proc2.kill()
        proc2.wait(timeout=10)
    finally:
        if proc2.poll() is None:
            proc2.kill()
            proc2.wait()

    manifest = encode_corpus(
        input_path=in_path,
        output_dir=kill_dir,
        model="fake/model",
        revision="rev1",
        chunk_rows=2,
        encode_fn=lambda texts: _fake_encode(texts, dim=8),
    )
    assert manifest["rows"] == 4


@pytest.mark.parametrize(
    ("field", "cli_override"),
    [
        ("model", ("--model", "other/model")),
        ("revision", ("--revision", "rev2")),
        ("prefix", ("--prefix", "other: ")),
        ("trust_remote_code", ("--trust-remote-code",)),
        ("config_kwargs", ("--config-kwargs", '{"unpad_inputs": true}')),
        ("max_seq_length", ("--max-seq-length", "128")),
        ("chunk_rows", ("--chunk-rows", "3")),
        ("limit", ("--limit", "3")),
        ("input_sha256", None),
    ],
)
def test_encode_cli_preflight_refuses_every_run_json_field_before_loading_model(
    tmp_path: Path, capsys: pytest.CaptureFixture, field: str, cli_override: tuple[str, ...] | None
):
    from evaluation.battery.vectors import main

    in_path = _write_export(tmp_path / "in.jsonl.gz", [(i, f"doc {i}") for i in range(4)])
    other_in = _write_export(tmp_path / "other.jsonl.gz", [(i, f"other {i}") for i in range(4)])
    out_dir = tmp_path / "out_preflight"

    base_flags: dict[str, list[str]] = {
        "input": ["--input", str(in_path)],
        "output": ["--output-dir", str(out_dir)],
        "model": ["--model", "fake/model"],
        "revision": ["--revision", "rev1"],
        "prefix": ["--prefix", "p: "],
        "trust_remote_code": [],
        "config_kwargs": [],
        "max_seq_length": ["--max-seq-length", "256"],
        "chunk_rows": ["--chunk-rows", "2"],
        "limit": [],
    }

    with patch(
        "evaluation.battery.vectors.load_sentence_transformer_encoder",
        return_value=(lambda texts: _fake_encode(texts, dim=8), 256),
    ):
        rc_init = main(["encode", *[arg for parts in base_flags.values() for arg in parts]])
    assert rc_init == 0
    capsys.readouterr()

    resume_flags = {k: list(v) for k, v in base_flags.items()}
    if field == "input_sha256":
        resume_flags["input"] = ["--input", str(other_in)]
    else:
        assert cli_override is not None
        resume_flags[field] = list(cli_override)

    with patch(
        "evaluation.battery.vectors.load_sentence_transformer_encoder",
        side_effect=AssertionError("model load should not run on run.json mismatch"),
    ) as mock_loader:
        rc_resume = main(["encode", *[arg for parts in resume_flags.values() for arg in parts]])

    assert rc_resume != 0
    assert mock_loader.call_count == 0
    err = capsys.readouterr().err
    assert "run.json" in err
    assert field in err


def test_encode_cli_resume_without_max_seq_length_accepts_model_value_in_run_json(tmp_path: Path):
    from evaluation.battery.vectors import main

    in_path = _write_export(tmp_path / "in.jsonl.gz", [(i, f"doc {i}") for i in range(4)])
    out_dir = tmp_path / "out_resume_default_msl"
    argv = [
        "encode",
        "--input",
        str(in_path),
        "--output-dir",
        str(out_dir),
        "--model",
        "fake/model",
        "--revision",
        "rev1",
        "--chunk-rows",
        "2",
    ]

    with patch(
        "evaluation.battery.vectors.load_sentence_transformer_encoder",
        return_value=(lambda texts: _fake_encode(texts, dim=8), 384),
    ):
        assert main(argv) == 0

    (out_dir / "chunk-00001.npy").unlink()
    (out_dir / "manifest.json").unlink()

    calls = 0

    def spy_encode(texts: list[str]) -> np.ndarray:
        nonlocal calls
        calls += 1
        return _fake_encode(texts, dim=8)

    with patch(
        "evaluation.battery.vectors.load_sentence_transformer_encoder",
        return_value=(spy_encode, 384),
    ):
        assert main(argv) == 0

    assert calls == 1
    manifest = json.loads((out_dir / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["max_seq_length"] == 384


def test_encode_cli_validates_cheap_guards_before_loading_model(
    tmp_path: Path, capsys: pytest.CaptureFixture
):
    from evaluation.battery.vectors import encode_corpus, main

    in_path = _write_export(tmp_path / "in.jsonl.gz", [(i, f"doc {i}") for i in range(4)])
    code_dir = str(Path(__file__).resolve().parent.parent)

    with patch(
        "evaluation.battery.vectors.load_sentence_transformer_encoder",
        side_effect=AssertionError("model load should not run on invalid preflight"),
    ) as mock_loader:
        # 1. Empty revision fails before model load
        rc_rev = main(
            [
                "encode",
                "--input",
                str(in_path),
                "--output-dir",
                str(tmp_path / "empty_rev"),
                "--model",
                "fake/model",
                "--revision",
                "   ",
            ]
        )
        assert rc_rev != 0
        assert mock_loader.call_count == 0
        assert "revision" in capsys.readouterr().err.lower()

        # 2. Version mismatch in run.json fails before model load
        ver_dir = tmp_path / "ver_mismatch_dir"
        encode_corpus(
            input_path=in_path,
            output_dir=ver_dir,
            model="fake/model",
            revision="rev1",
            chunk_rows=2,
            encode_fn=lambda texts: _fake_encode(texts, dim=8),
        )
        run_data = json.loads((ver_dir / "run.json").read_text(encoding="utf-8"))
        run_data["versions"]["torch"] = "0.0.1-old"
        (ver_dir / "run.json").write_text(json.dumps(run_data), encoding="utf-8")

        rc_ver = main(
            [
                "encode",
                "--input",
                str(in_path),
                "--output-dir",
                str(ver_dir),
                "--model",
                "fake/model",
                "--revision",
                "rev1",
                "--chunk-rows",
                "2",
            ]
        )
        assert rc_ver != 0
        assert mock_loader.call_count == 0
        err_ver = capsys.readouterr().err
        assert "torch" in err_ver
        assert "restart" in err_ver.lower()

        # 3. Corrupt input fails before model load
        bad_in = _write_export(tmp_path / "bad.jsonl.gz", [(0, "ok"), (2, "gap")])
        rc_bad_in = main(
            [
                "encode",
                "--input",
                str(bad_in),
                "--output-dir",
                str(tmp_path / "bad_in_out"),
                "--model",
                "fake/model",
                "--revision",
                "rev1",
            ]
        )
        assert rc_bad_in != 0
        assert mock_loader.call_count == 0
        capsys.readouterr()

    # 4. Concurrent lock fails before model load (run in subprocess with timeout so blocking fails)
    lock_dir = tmp_path / "cli_locked"
    lock_dir.mkdir()
    ready_file = tmp_path / "cli_lock_ready"
    locker_script = (
        "import fcntl, sys\n"
        "from pathlib import Path\n"
        "fh = open(sys.argv[1], 'a+')\n"
        "fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)\n"
        "Path(sys.argv[2]).write_text('ok', encoding='utf-8')\n"
        "sys.stdin.read()\n"
    )
    cli_probe_script = (
        "import sys\n"
        "from unittest.mock import patch\n"
        "from evaluation.battery.vectors import main\n"
        "with patch(\n"
        "    'evaluation.battery.vectors.load_sentence_transformer_encoder',\n"
        "    side_effect=AssertionError('model load should not run while locked'),\n"
        "):\n"
        "    raise SystemExit(main(sys.argv[1:]))\n"
    )
    proc = subprocess.Popen(
        [sys.executable, "-c", locker_script, str(lock_dir / ".encode.lock"), str(ready_file)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        deadline = time.monotonic() + 10.0
        while not ready_file.exists():
            if proc.poll() is not None:
                raise AssertionError(proc.stderr.read())
            if time.monotonic() > deadline:
                raise TimeoutError("Timed out waiting for lock")
            time.sleep(0.02)

        probe = subprocess.run(
            [
                sys.executable,
                "-c",
                cli_probe_script,
                "encode",
                "--input",
                str(in_path),
                "--output-dir",
                str(lock_dir),
                "--model",
                "fake/model",
                "--revision",
                "rev1",
            ],
            cwd=code_dir,
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        assert probe.returncode != 0
        assert "lock" in probe.stderr.lower()
    finally:
        if proc.stdin is not None:
            proc.stdin.close()
        proc.kill()
        proc.wait(timeout=10)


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
        "versions",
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


def test_verify_catches_corrupted_missing_and_metadata_mismatches(tmp_path: Path):
    from evaluation.battery.vectors import encode_corpus, main, verify_output_dir

    in_path = _write_export(tmp_path / "in.jsonl.gz", [(i, f"doc {i}") for i in range(4)])

    def make_valid_dir(name: str) -> Path:
        out_dir = tmp_path / name
        encode_corpus(
            input_path=in_path,
            output_dir=out_dir,
            model="fake/model",
            revision="rev1",
            chunk_rows=2,
            encode_fn=lambda texts: _fake_encode(texts, dim=8),
        )
        return out_dir

    # Missing manifest.json
    d_missing_manifest = make_valid_dir("missing_manifest")
    (d_missing_manifest / "manifest.json").unlink()
    with pytest.raises(ValueError, match="Missing manifest.json"):
        verify_output_dir(d_missing_manifest)
    assert main(["verify", str(d_missing_manifest)]) != 0

    # Wrong dtype with matching sha256 in manifest (exercises dtype guard directly)
    d_bad_dtype = make_valid_dir("verify_bad_dtype")
    manifest = json.loads((d_bad_dtype / "manifest.json").read_text(encoding="utf-8"))
    manifest["chunks"][0]["sha256"] = _save_npy(
        d_bad_dtype / "chunk-00000.npy", _fake_encode(["a", "b"], dim=8, dtype=np.float64)
    )
    (d_bad_dtype / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(ValueError, match="Dtype mismatch.*chunk-00000.npy"):
        verify_output_dir(d_bad_dtype)

    # Wrong shape with matching sha256 in manifest (exercises shape guard directly)
    d_bad_shape = make_valid_dir("verify_bad_shape")
    manifest = json.loads((d_bad_shape / "manifest.json").read_text(encoding="utf-8"))
    manifest["chunks"][0]["sha256"] = _save_npy(
        d_bad_shape / "chunk-00000.npy", _fake_encode(["a", "b"], dim=4)
    )
    (d_bad_shape / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(ValueError, match="Shape mismatch.*chunk-00000.npy"):
        verify_output_dir(d_bad_shape)

    # Row sum differs from manifest["rows"] (with valid chunks & sha256s)
    d_bad_sum = make_valid_dir("verify_bad_sum")
    manifest = json.loads((d_bad_sum / "manifest.json").read_text(encoding="utf-8"))
    manifest["rows"] = 999
    (d_bad_sum / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(ValueError, match="Total chunk rows"):
        verify_output_dir(d_bad_sum)

    # Corrupted and missing chunk
    out_dir = make_valid_dir("valid_then_corrupt")
    verify_output_dir(out_dir)
    assert main(["verify", str(out_dir)]) == 0

    chunk_1 = out_dir / "chunk-00001.npy"
    original_bytes = chunk_1.read_bytes()
    chunk_1.write_bytes(b"corrupted" + original_bytes[9:])
    with pytest.raises(ValueError, match="chunk-00001.npy"):
        verify_output_dir(out_dir)
    assert main(["verify", str(out_dir)]) != 0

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


def test_compare_circle_antipode_exact_overlap_max_abs_diff_and_gate_semantics(tmp_path: Path):
    from evaluation.battery.vectors import compare_output_dirs, main

    angles = np.linspace(0, 2 * np.pi, 20, endpoint=False) + 1e-3 * np.arange(20)
    pts_a = np.stack([np.cos(angles), np.sin(angles)], axis=1).astype(np.float32)
    pts_b = pts_a.copy()
    pts_b[0] = -pts_b[0]

    dir_a = tmp_path / "circle_a"
    dir_b = tmp_path / "circle_b"
    dir_a.mkdir()
    dir_b.mkdir()
    _save_npy(dir_a / "chunk-00000.npy", pts_a)
    _save_npy(dir_b / "chunk-00000.npy", pts_b)

    report = compare_output_dirs(dir_a, dir_b, rows=20, min_cosine=-1.0, min_overlap=0.86)
    assert report["mean_top10_overlap"] == pytest.approx(0.87, abs=1e-12)
    assert report["min_top10_overlap"] == pytest.approx(0.10, abs=1e-12)
    # Passes using mean_top10_overlap (0.87) even though min_top10_overlap is 0.10 < 0.86
    assert report["passed"] is True

    # Negative differences only: max_abs_diff must still be positive (absolute value)
    neg_a = tmp_path / "neg_a"
    neg_b = tmp_path / "neg_b"
    neg_a.mkdir()
    neg_b.mkdir()
    base = np.tile(np.array([[0.6, 0.8]], dtype=np.float32), (12, 1))
    shifted = np.tile(np.array([[0.8, 0.8]], dtype=np.float32), (12, 1))
    _save_npy(neg_a / "chunk-00000.npy", base)
    _save_npy(neg_b / "chunk-00000.npy", shifted)
    neg_report = compare_output_dirs(neg_a, neg_b, rows=12)
    assert neg_report["max_abs_diff"] == pytest.approx(0.2, abs=1e-6)

    # Gate checks: min_cosine (not mean) AND mean_overlap, with >= boundary
    gate_a = tmp_path / "gate_a"
    gate_b = tmp_path / "gate_b"
    gate_a.mkdir()
    gate_b.mkdir()
    vecs_a = np.eye(15, dtype=np.float32)
    vecs_b = vecs_a.copy()
    # Rotate only row 0 slightly (angle 0.1 rad -> cos ~0.995, while mean cosine is ~0.9997)
    theta = 0.1
    vecs_b[0, 0] = np.float32(np.cos(theta))
    vecs_b[0, 1] = np.float32(np.sin(theta))
    _save_npy(gate_a / "chunk-00000.npy", vecs_a)
    _save_npy(gate_b / "chunk-00000.npy", vecs_b)

    exact = compare_output_dirs(gate_a, gate_b, rows=15, min_cosine=0.0, min_overlap=0.0)
    exact_min_cos = exact["min_cosine"]
    exact_mean_ov = exact["mean_top10_overlap"]
    assert exact_min_cos < 0.996

    # Exact boundary on both -> passes
    assert (
        main(
            [
                "compare",
                str(gate_a),
                str(gate_b),
                "--rows",
                "15",
                "--min-cosine",
                repr(exact_min_cos),
                "--min-overlap",
                repr(exact_mean_ov),
            ]
        )
        == 0
    )
    # min_cosine passes, mean_overlap fails -> fails (AND, not OR)
    assert (
        main(
            [
                "compare",
                str(gate_a),
                str(gate_b),
                "--rows",
                "15",
                "--min-cosine",
                repr(exact_min_cos),
                "--min-overlap",
                repr(exact_mean_ov + 1e-4),
            ]
        )
        != 0
    )
    # min_cosine fails (though mean cosine ~0.9997 > 0.999), mean_overlap passes -> fails
    assert (
        main(
            [
                "compare",
                str(gate_a),
                str(gate_b),
                "--rows",
                "15",
                "--min-cosine",
                "0.999",
                "--min-overlap",
                repr(exact_mean_ov),
            ]
        )
        != 0
    )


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
