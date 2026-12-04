"""Standalone vector encoding, verification, and comparison CLI."""

from __future__ import annotations

import argparse
import contextlib
import errno
import fcntl
import gzip
import hashlib
import importlib.metadata
import json
import os
import re
import subprocess
import sys
import time
import zlib
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np

_CHUNK_FILE_RE = re.compile(r"^chunk-\d{5}\.npy$")
_NORM_CHECK_SLICE_ROWS = 10_000


def _sha256_file(path: Path) -> str:
    hasher = hashlib.sha256()
    with open(path, "rb") as fh:
        while True:
            block = fh.read(1024 * 1024)
            if not block:
                break
            hasher.update(block)
    return hasher.hexdigest()


def _write_json_atomic(path: Path, payload: dict[str, Any]) -> None:
    tmp_path = Path(f"{path}.tmp")
    tmp_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp_path, path)


def _package_version(package_name: str, module_name: str | None = None) -> str | None:
    mod_key = module_name or package_name.replace("-", "_")
    loaded = sys.modules.get(mod_key)
    if loaded is not None:
        version = getattr(loaded, "__version__", None)
        if isinstance(version, str):
            return version
    try:
        return importlib.metadata.version(package_name)
    except importlib.metadata.PackageNotFoundError:
        return None


def _collect_library_versions() -> dict[str, str | None]:
    return {
        "python": sys.version.split()[0],
        "numpy": np.__version__,
        "torch": _package_version("torch"),
        "sentence_transformers": _package_version("sentence-transformers", "sentence_transformers"),
        "transformers": _package_version("transformers"),
    }


def _build_run_config(
    *,
    model: str,
    revision: str,
    prefix: str,
    trust_remote_code: bool,
    config_kwargs: dict[str, Any] | None,
    max_seq_length: int | None,
    chunk_rows: int,
    limit: int | None,
    input_sha256: str,
    versions: dict[str, str | None],
) -> dict[str, Any]:
    return {
        "model": model,
        "revision": revision,
        "prefix": prefix,
        "trust_remote_code": bool(trust_remote_code),
        "config_kwargs": config_kwargs,
        "max_seq_length": max_seq_length,
        "chunk_rows": chunk_rows,
        "limit": limit,
        "input_sha256": input_sha256,
        "versions": versions,
    }


def _detect_gpu_name() -> str | None:
    try:
        proc = subprocess.run(
            ["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"],
            capture_output=True,
            text=True,
            check=False,
        )
    except FileNotFoundError:
        return None
    if proc.returncode != 0:
        return None
    lines = [line.strip() for line in proc.stdout.splitlines() if line.strip()]
    return lines[0] if lines else None


def _default_log(message: str) -> None:
    print(message, flush=True)


@contextlib.contextmanager
def _output_dir_lock(out_dir: Path):
    lock_path = out_dir / ".encode.lock"
    with open(lock_path, "a+", encoding="utf-8") as fh:
        try:
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            if exc.errno in (errno.EACCES, errno.EAGAIN, errno.EWOULDBLOCK):
                raise ValueError(
                    f"Output directory is locked by another running encode process ({lock_path})"
                ) from exc
            raise
        fh.seek(0)
        fh.truncate()
        fh.write(f"{os.getpid()}\n")
        fh.flush()
        try:
            yield lock_path
        finally:
            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)


def _validate_encode_params(
    *,
    input_path: Path | str,
    revision: str,
    batch_size: int,
    chunk_rows: int,
    limit: int | None,
    max_seq_length: int | None,
) -> Path:
    if not revision or not revision.strip():
        raise ValueError("--revision must be a non-empty string")
    if batch_size <= 0:
        raise ValueError("--batch-size must be positive")
    if chunk_rows <= 0:
        raise ValueError("--chunk-rows must be positive")
    if limit is not None and limit <= 0:
        raise ValueError("--limit must be positive")
    if max_seq_length is not None and max_seq_length <= 0:
        raise ValueError("--max-seq-length must be positive")

    in_path = Path(input_path)
    if not in_path.is_file():
        raise ValueError(f"Input file does not exist: {in_path}")
    return in_path


def _validate_input_file(in_path: Path) -> int:
    expected_i = 0
    try:
        with gzip.open(in_path, "rt", encoding="utf-8", newline="\n") as fh:
            for line in fh:
                obj = json.loads(line)
                if not isinstance(obj, dict):
                    raise ValueError(f"Input row {expected_i} must be a JSON object")
                row_id = obj.get("i")
                if type(row_id) is not int or row_id != expected_i:
                    raise ValueError(
                        f"Input row id gap or mismatch: expected i={expected_i}, got {row_id!r}"
                    )
                text = obj.get("t")
                if not isinstance(text, str):
                    raise ValueError(f"Input row {expected_i} text must be a string")
                expected_i += 1
    except (EOFError, OSError, zlib.error, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(
            f"Input file {in_path} failed integrity scan at row {expected_i}: {exc}"
        ) from exc

    if expected_i == 0:
        raise ValueError("Input file contains 0 rows")
    return expected_i


def load_sentence_transformer_encoder(
    *,
    model_id: str,
    revision: str,
    trust_remote_code: bool = False,
    config_kwargs: dict[str, Any] | None = None,
    max_seq_length: int | None = None,
    batch_size: int = 128,
    device: str | None = None,
) -> tuple[Callable[[list[str]], np.ndarray], int | None]:
    """Load SentenceTransformer and return an encode callable plus resolved max_seq_length."""
    from sentence_transformers import SentenceTransformer

    kwargs: dict[str, Any] = {
        "revision": revision,
        "trust_remote_code": trust_remote_code,
    }
    if config_kwargs is not None:
        kwargs["config_kwargs"] = config_kwargs
    if device is not None:
        kwargs["device"] = device

    model = SentenceTransformer(model_id, **kwargs)
    if max_seq_length is not None:
        model.max_seq_length = max_seq_length

    resolved_max_seq = getattr(model, "max_seq_length", None)
    if resolved_max_seq is not None:
        resolved_max_seq = int(resolved_max_seq)

    def _encode(texts: list[str]) -> np.ndarray:
        return model.encode(
            texts,
            batch_size=batch_size,
            normalize_embeddings=True,
            convert_to_numpy=True,
            show_progress_bar=False,
        )

    return _encode, resolved_max_seq


def _validate_run_json(
    run_path: Path,
    expected: dict[str, Any],
    *,
    skip_keys: frozenset[str] = frozenset(),
) -> None:
    if not run_path.is_file():
        return
    try:
        existing = json.loads(run_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Existing run.json is unreadable: {run_path}") from exc
    if not isinstance(existing, dict):
        raise ValueError(f"Existing run.json must be a JSON object: {run_path}")

    diffs = [
        key
        for key, value in expected.items()
        if key not in skip_keys and existing.get(key) != value
    ]
    if diffs:
        details = ""
        if "versions" in diffs:
            old_versions = existing.get("versions")
            new_versions = expected.get("versions")
            if isinstance(old_versions, dict) and isinstance(new_versions, dict):
                ver_diffs = [
                    f"{k}: {old_versions.get(k)!r} -> {new_versions.get(k)!r}"
                    for k in sorted(set(old_versions) | set(new_versions))
                    if old_versions.get(k) != new_versions.get(k)
                ]
                details = (
                    f" ({'; '.join(ver_diffs)}). "
                    "Either restart that model from zero in a fresh output directory "
                    "or install the recorded build."
                )
            else:
                details = (
                    " (missing or invalid versions). "
                    "Either restart that model from zero in a fresh output directory "
                    "or install the recorded build."
                )
        raise ValueError(
            f"Existing run.json does not match current arguments for field(s): "
            f"{', '.join(diffs)}{details}"
        )


def _validate_and_cast_chunk(
    vectors: Any,
    expected_rows: int,
    expected_dim: int | None,
) -> np.ndarray:
    if not isinstance(vectors, np.ndarray):
        raise ValueError(f"Encoder output must be a numpy.ndarray, got {type(vectors).__name__}")
    if vectors.ndim != 2:
        raise ValueError(f"Encoder output must be 2-D, got {vectors.ndim}-D")
    if vectors.shape[0] != expected_rows:
        raise ValueError(
            f"Encoder output row count mismatch: expected {expected_rows}, got {vectors.shape[0]}"
        )
    if vectors.shape[1] <= 0:
        raise ValueError("Encoder output embedding dimension must be positive")
    if expected_dim is not None and int(vectors.shape[1]) != expected_dim:
        raise ValueError(
            f"Encoder output dim mismatch: expected {expected_dim}, got {vectors.shape[1]}"
        )

    if vectors.dtype == np.float32:
        return vectors
    if vectors.dtype == np.float64:
        return vectors.astype(np.float32)
    raise ValueError(
        f"Unsupported encoder output dtype {vectors.dtype}; expected float32 or float64"
    )


def _validate_chunk_norms(
    vectors: np.ndarray,
    *,
    chunk_idx: int,
    slice_rows: int = _NORM_CHECK_SLICE_ROWS,
    tol: float = 1e-3,
) -> None:
    for start in range(0, vectors.shape[0], slice_rows):
        chunk_slice = vectors[start : start + slice_rows]
        norms = np.linalg.norm(chunk_slice, axis=1)
        if not (np.all(np.isfinite(norms)) and np.all(np.abs(norms - 1.0) <= tol)):
            max_dev = float(np.max(np.abs(norms - 1.0))) if norms.size else float("nan")
            raise ValueError(
                f"Chunk {chunk_idx} norms must be within {tol:g} of 1.0 "
                f"(max deviation: {max_dev:.6g})"
            )


def encode_corpus(
    *,
    input_path: Path | str,
    output_dir: Path | str,
    model: str,
    revision: str,
    encode_fn: Callable[[list[str]], np.ndarray],
    prefix: str = "",
    trust_remote_code: bool = False,
    config_kwargs: dict[str, Any] | None = None,
    max_seq_length: int | None = None,
    batch_size: int = 128,
    chunk_rows: int = 100_000,
    device: str | None = None,
    limit: int | None = None,
    log_fn: Callable[[str], None] | None = None,
    _lock_held: bool = False,
    _input_validated: bool = False,
    _input_sha256: str | None = None,
) -> dict[str, Any]:
    """Stream gzip JSONL descriptions and encode them into atomic float32 numpy chunks."""
    in_path = _validate_encode_params(
        input_path=input_path,
        revision=revision,
        batch_size=batch_size,
        chunk_rows=chunk_rows,
        limit=limit,
        max_seq_length=max_seq_length,
    )

    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    logger = log_fn if log_fn is not None else _default_log
    _ = (batch_size, device)

    lock_ctx = contextlib.nullcontext() if _lock_held else _output_dir_lock(out_dir)
    with lock_ctx:
        input_sha256 = _input_sha256 if _input_sha256 is not None else _sha256_file(in_path)
        versions = _collect_library_versions()
        run_config = _build_run_config(
            model=model,
            revision=revision,
            prefix=prefix,
            trust_remote_code=bool(trust_remote_code),
            config_kwargs=config_kwargs,
            max_seq_length=max_seq_length,
            chunk_rows=chunk_rows,
            limit=limit,
            input_sha256=input_sha256,
            versions=versions,
        )

        run_path = out_dir / "run.json"
        if run_path.is_file():
            _validate_run_json(run_path, run_config)

        if not _input_validated:
            _validate_input_file(in_path)

        if not run_path.is_file():
            _write_json_atomic(run_path, run_config)

        start_time = time.monotonic()
        expected_i = 0
        chunk_idx = 0
        total_rows = 0
        encoded_rows = 0
        dim: int | None = None
        chunks_meta: list[dict[str, Any]] = []

        with gzip.open(in_path, "rt", encoding="utf-8", newline="\n") as fh:
            eof = False
            while not eof:
                if limit is not None and total_rows >= limit:
                    break

                chunk_path = out_dir / f"chunk-{chunk_idx:05d}.npy"
                chunk_exists = chunk_path.is_file()
                chunk_texts: list[str] = []
                rows_in_chunk = 0

                max_for_chunk = chunk_rows
                if limit is not None:
                    max_for_chunk = min(max_for_chunk, limit - total_rows)

                while rows_in_chunk < max_for_chunk:
                    line = fh.readline()
                    if not line:
                        eof = True
                        break
                    obj = json.loads(line)
                    if not isinstance(obj, dict):
                        raise ValueError(f"Input row {expected_i} must be a JSON object")
                    row_id = obj.get("i")
                    if type(row_id) is not int or row_id != expected_i:
                        raise ValueError(
                            f"Input row id gap or mismatch: expected i={expected_i}, got {row_id!r}"
                        )
                    text = obj.get("t")
                    if not isinstance(text, str):
                        raise ValueError(f"Input row {expected_i} text must be a string")
                    expected_i += 1
                    rows_in_chunk += 1
                    if not chunk_exists:
                        chunk_texts.append(f"{prefix}{text}")

                if rows_in_chunk == 0:
                    break

                total_rows += rows_in_chunk

                if chunk_exists:
                    existing_arr = np.load(chunk_path, mmap_mode="r")
                    if existing_arr.ndim != 2 or existing_arr.dtype != np.float32:
                        raise ValueError(
                            f"Existing chunk {chunk_path.name} has invalid dtype/ndim: "
                            f"{existing_arr.dtype}, {existing_arr.ndim}-D"
                        )
                    if existing_arr.shape[0] != rows_in_chunk:
                        raise ValueError(
                            f"Existing chunk {chunk_path.name} row count mismatch: "
                            f"expected {rows_in_chunk}, got {existing_arr.shape[0]}"
                        )
                    if existing_arr.shape[1] <= 0:
                        raise ValueError(f"Existing chunk {chunk_path.name} has invalid dim")
                    if dim is None:
                        dim = int(existing_arr.shape[1])
                    elif int(existing_arr.shape[1]) != dim:
                        raise ValueError(
                            f"Existing chunk {chunk_path.name} dim mismatch: "
                            f"expected {dim}, got {existing_arr.shape[1]}"
                        )
                    chunk_sha256 = _sha256_file(chunk_path)
                else:
                    raw_vectors = encode_fn(chunk_texts)
                    vectors = _validate_and_cast_chunk(raw_vectors, rows_in_chunk, dim)
                    _validate_chunk_norms(vectors, chunk_idx=chunk_idx)
                    if dim is None:
                        dim = int(vectors.shape[1])

                    tmp_chunk_path = out_dir / f"chunk-{chunk_idx:05d}.npy.tmp"
                    with open(tmp_chunk_path, "wb") as chunk_fh:
                        np.save(chunk_fh, vectors)
                        chunk_fh.flush()
                    os.replace(tmp_chunk_path, chunk_path)
                    chunk_sha256 = _sha256_file(chunk_path)
                    encoded_rows += rows_in_chunk

                chunks_meta.append(
                    {
                        "file": chunk_path.name,
                        "rows": rows_in_chunk,
                        "sha256": chunk_sha256,
                    }
                )

                elapsed = time.monotonic() - start_time
                rps = encoded_rows / elapsed if elapsed > 0 else 0.0
                logger(f"chunk={chunk_idx} rows={total_rows} elapsed={elapsed:.2f}s rps={rps:.1f}")
                chunk_idx += 1

        if total_rows == 0 or dim is None:
            raise ValueError("Input file contains 0 rows")

        total_elapsed = time.monotonic() - start_time
        manifest: dict[str, Any] = {
            **run_config,
            "rows": total_rows,
            "dim": dim,
            "dtype": "float32",
            "normalized": True,
            "chunks": chunks_meta,
            "encode_seconds": round(total_elapsed, 6),
            "gpu": _detect_gpu_name(),
        }
        _write_json_atomic(out_dir / "manifest.json", manifest)
        return manifest


def verify_output_dir(output_dir: Path | str) -> dict[str, Any]:
    """Verify chunk sha256 hashes, shapes, dtypes, and row sum against manifest.json."""
    out_dir = Path(output_dir)
    manifest_path = out_dir / "manifest.json"
    if not manifest_path.is_file():
        raise ValueError(f"Missing manifest.json in {out_dir}")

    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Invalid manifest.json in {out_dir}") from exc

    expected_rows = manifest.get("rows")
    expected_dim = manifest.get("dim")
    chunks = manifest.get("chunks")
    if (
        not isinstance(expected_rows, int)
        or not isinstance(expected_dim, int)
        or not isinstance(chunks, list)
    ):
        raise ValueError(f"Malformed manifest.json fields in {out_dir}")

    sum_rows = 0
    for entry in chunks:
        name = entry.get("file")
        chunk_rows = entry.get("rows")
        chunk_sha = entry.get("sha256")
        if (
            not isinstance(name, str)
            or not isinstance(chunk_rows, int)
            or not isinstance(chunk_sha, str)
        ):
            raise ValueError(f"Malformed chunk entry in manifest.json: {entry!r}")

        chunk_path = out_dir / name
        if not chunk_path.is_file():
            raise ValueError(f"Missing chunk file: {name}")

        actual_sha = _sha256_file(chunk_path)
        if actual_sha != chunk_sha:
            raise ValueError(
                f"SHA-256 mismatch for chunk {name}: expected {chunk_sha}, got {actual_sha}"
            )

        arr = np.load(chunk_path, mmap_mode="r")
        if arr.dtype != np.float32:
            raise ValueError(f"Dtype mismatch for chunk {name}: expected float32, got {arr.dtype}")
        if arr.ndim != 2 or arr.shape != (chunk_rows, expected_dim):
            raise ValueError(
                f"Shape mismatch for chunk {name}: expected {(chunk_rows, expected_dim)}, "
                f"got {arr.shape}"
            )
        sum_rows += chunk_rows

    if sum_rows != expected_rows:
        raise ValueError(f"Total chunk rows {sum_rows} != manifest rows {expected_rows}")

    return manifest


def _load_first_n_rows(output_dir: Path, n_rows: int) -> np.ndarray:
    manifest_path = output_dir / "manifest.json"
    if manifest_path.is_file():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        chunk_names = [entry["file"] for entry in manifest["chunks"]]
    else:
        chunk_names = sorted(
            p.name for p in output_dir.iterdir() if p.is_file() and _CHUNK_FILE_RE.match(p.name)
        )

    if not chunk_names:
        raise ValueError(f"No chunk files found in {output_dir}")

    parts: list[np.ndarray] = []
    collected = 0
    for name in chunk_names:
        if collected >= n_rows:
            break
        arr = np.load(output_dir / name, mmap_mode="r")
        take = min(n_rows - collected, arr.shape[0])
        parts.append(np.asarray(arr[:take], dtype=np.float64))
        collected += take

    if collected < n_rows:
        raise ValueError(f"Directory {output_dir} has only {collected} rows; requested {n_rows}")

    return np.vstack(parts)


def compare_output_dirs(
    dir_a: Path | str,
    dir_b: Path | str,
    *,
    rows: int = 1000,
    min_cosine: float = 0.9999,
    min_overlap: float = 0.99,
) -> dict[str, Any]:
    """Compare the first N vectors of two directories on diff, cosine, and top-10 overlap."""
    if rows <= 10:
        raise ValueError("--rows must be greater than 10 to compute top-10 neighbor overlap")

    vec_a = _load_first_n_rows(Path(dir_a), rows)
    vec_b = _load_first_n_rows(Path(dir_b), rows)
    if vec_a.shape != vec_b.shape:
        raise ValueError(f"Shape mismatch between directories: {vec_a.shape} vs {vec_b.shape}")

    max_abs_diff = float(np.max(np.abs(vec_a - vec_b)))

    norms_a = np.linalg.norm(vec_a, axis=1)
    norms_b = np.linalg.norm(vec_b, axis=1)
    denom = norms_a * norms_b
    dots = np.sum(vec_a * vec_b, axis=1)
    cosines = np.where(denom > 0.0, dots / denom, 0.0)
    row_min_cosine = float(np.min(cosines))

    sim_a = vec_a @ vec_a.T
    np.fill_diagonal(sim_a, -np.inf)
    top_a = np.argsort(-sim_a, axis=1, kind="stable")[:, :10]

    sim_b = vec_b @ vec_b.T
    np.fill_diagonal(sim_b, -np.inf)
    top_b = np.argsort(-sim_b, axis=1, kind="stable")[:, :10]

    overlaps = [
        len(set(top_a[idx].tolist()) & set(top_b[idx].tolist())) / 10.0 for idx in range(rows)
    ]
    mean_overlap = float(np.mean(overlaps))
    min_row_overlap = float(np.min(overlaps))

    passed = (row_min_cosine >= min_cosine) and (mean_overlap >= min_overlap)
    return {
        "rows": rows,
        "max_abs_diff": max_abs_diff,
        "min_cosine": row_min_cosine,
        "mean_top10_overlap": mean_overlap,
        "min_top10_overlap": min_row_overlap,
        "min_cosine_threshold": min_cosine,
        "min_overlap_threshold": min_overlap,
        "passed": passed,
    }


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Encode, verify, and compare battery vectors.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    enc = subparsers.add_parser("encode", help="Encode descriptions gzip JSONL into npy chunks.")
    enc.add_argument("--input", required=True, help="Input gzip JSONL file.")
    enc.add_argument(
        "--output-dir", required=True, help="Output directory for chunks and metadata."
    )
    enc.add_argument("--model", required=True, help="Hugging Face model id.")
    enc.add_argument("--revision", required=True, help="Pinned model commit revision.")
    enc.add_argument("--prefix", default="", help="Prefix prepended to every text.")
    enc.add_argument(
        "--trust-remote-code", action="store_true", help="Pass trust_remote_code=True."
    )
    enc.add_argument("--config-kwargs", default=None, help="JSON object passed as config_kwargs.")
    enc.add_argument(
        "--max-seq-length", type=int, default=None, help="Override model.max_seq_length."
    )
    enc.add_argument("--batch-size", type=int, default=128, help="Batch size (default: 128).")
    enc.add_argument(
        "--chunk-rows", type=int, default=100_000, help="Rows per chunk (default: 100000)."
    )
    enc.add_argument("--device", default=None, help="Device string passed to SentenceTransformer.")
    enc.add_argument("--limit", type=int, default=None, help="Encode only the first N rows.")

    ver = subparsers.add_parser("verify", help="Verify chunks against manifest.json.")
    ver.add_argument("dir", help="Output directory to verify.")

    cmp_p = subparsers.add_parser("compare", help="Compare the first N rows of two output dirs.")
    cmp_p.add_argument("dir_a", help="First vector output directory.")
    cmp_p.add_argument("dir_b", help="Second vector output directory.")
    cmp_p.add_argument(
        "--rows", type=int, default=1000, help="Number of rows to compare (default: 1000)."
    )
    cmp_p.add_argument(
        "--min-cosine", type=float, default=0.9999, help="Minimum cosine gate (default: 0.9999)."
    )
    cmp_p.add_argument(
        "--min-overlap",
        type=float,
        default=0.99,
        help="Minimum mean top-10 overlap gate (default: 0.99).",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.command == "encode":
        try:
            config_kwargs: dict[str, Any] | None = None
            if args.config_kwargs is not None:
                parsed_kwargs = json.loads(args.config_kwargs)
                if not isinstance(parsed_kwargs, dict):
                    raise ValueError("--config-kwargs must decode to a JSON object")
                config_kwargs = parsed_kwargs

            in_path = _validate_encode_params(
                input_path=args.input,
                revision=args.revision,
                batch_size=args.batch_size,
                chunk_rows=args.chunk_rows,
                limit=args.limit,
                max_seq_length=args.max_seq_length,
            )
            out_dir = Path(args.output_dir)
            out_dir.mkdir(parents=True, exist_ok=True)

            with _output_dir_lock(out_dir):
                input_sha256 = _sha256_file(in_path)
                preflight_config = _build_run_config(
                    model=args.model,
                    revision=args.revision,
                    prefix=args.prefix,
                    trust_remote_code=bool(args.trust_remote_code),
                    config_kwargs=config_kwargs,
                    max_seq_length=args.max_seq_length,
                    chunk_rows=args.chunk_rows,
                    limit=args.limit,
                    input_sha256=input_sha256,
                    versions=_collect_library_versions(),
                )
                skip_keys = (
                    frozenset({"max_seq_length"}) if args.max_seq_length is None else frozenset()
                )
                run_path = out_dir / "run.json"
                if run_path.is_file():
                    _validate_run_json(run_path, preflight_config, skip_keys=skip_keys)

                _validate_input_file(in_path)

                encode_fn, resolved_max_seq = load_sentence_transformer_encoder(
                    model_id=args.model,
                    revision=args.revision,
                    trust_remote_code=args.trust_remote_code,
                    config_kwargs=config_kwargs,
                    max_seq_length=args.max_seq_length,
                    batch_size=args.batch_size,
                    device=args.device,
                )
                encode_corpus(
                    input_path=in_path,
                    output_dir=out_dir,
                    model=args.model,
                    revision=args.revision,
                    encode_fn=encode_fn,
                    prefix=args.prefix,
                    trust_remote_code=args.trust_remote_code,
                    config_kwargs=config_kwargs,
                    max_seq_length=resolved_max_seq,
                    batch_size=args.batch_size,
                    chunk_rows=args.chunk_rows,
                    device=args.device,
                    limit=args.limit,
                    _lock_held=True,
                    _input_validated=True,
                    _input_sha256=input_sha256,
                )
        except (ValueError, json.JSONDecodeError) as exc:
            print(f"Encode failed: {exc}", file=sys.stderr)
            return 1
        return 0

    if args.command == "verify":
        try:
            manifest = verify_output_dir(args.dir)
        except ValueError as exc:
            print(f"Verification failed: {exc}", file=sys.stderr)
            return 1
        print(
            json.dumps(
                {"verified": True, "rows": manifest["rows"], "chunks": len(manifest["chunks"])}
            )
        )
        return 0

    if args.command == "compare":
        report = compare_output_dirs(
            args.dir_a,
            args.dir_b,
            rows=args.rows,
            min_cosine=args.min_cosine,
            min_overlap=args.min_overlap,
        )
        print(json.dumps(report, indent=2))
        return 0 if report["passed"] else 1

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
