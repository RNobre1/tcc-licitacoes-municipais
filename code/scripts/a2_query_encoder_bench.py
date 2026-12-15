"""Measure the paths for encoding a query with Arctic-embed-M v2.0 (decision A2).

Every path is judged by two numbers: the latency of encoding ONE query on this machine, and the
cosine between the vector produced here and the vector already recorded by the battery for the
same query (the 231 consultas of the C22). The battery encoded them with `transformers` 4.57.1,
so a path is only equivalent if the cosine stays at or above 0.9999 for every query.

The interpreter decides the path, not a flag:

    python -m scripts.a2_query_encoder_bench encode ...          # whatever is installed
    PYTHONPATH=<arctic-lib> python -m scripts.a2_query_encoder_bench encode ...   # 4.x

Subcommands:

    encode   load the model in this process, then encode the queries one at a time
    worker   long-lived process: read one JSON text per stdin line, answer one vector per line
    ipc      parent side of the separate-process path: spawn a worker with another PYTHONPATH,
             then time each round trip; `--one-shot` times a fresh process per query instead

Only aggregates leave the machine; the query texts are read from the battery and never printed.
"""

from __future__ import annotations

import argparse
import gzip
import json
import os
import resource
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np

from scripts.vector_bench_metrics import latency_summary

BATTERY = Path.home() / ".local/share/preparatory-phase-support/battery"
ARCTIC_REPO = "Snowflake/snowflake-arctic-embed-m-v2.0"
ARCTIC_REVISION = "95c2741480856aa9666782eb4afe11959938017f"
ARCTIC_PREFIX = "query: "
# The same switches the battery used (see queries/arctic/manifest.json).
ARCTIC_CONFIG_KWARGS = {"use_memory_efficient_attention": False, "unpad_inputs": False}
ARCTIC_MAX_SEQ = 8192
COSINE_FLOOR = 0.9999


def read_queries() -> list[str]:
    with gzip.open(BATTERY / "queries.jsonl.gz", "rt", encoding="utf-8") as fh:
        rows = [json.loads(line) for line in fh]
    rows.sort(key=lambda r: r["i"])
    return [r["t"] for r in rows]


def recorded_vectors(model_key: str = "arctic") -> np.ndarray:
    return np.load(BATTERY / f"queries/{model_key}/chunk-00000.npy")


def load_model(args: argparse.Namespace):
    from sentence_transformers import SentenceTransformer

    kwargs: dict[str, Any] = {"trust_remote_code": True, "device": args.device}
    if args.model_dir:
        source = args.model_dir
    else:
        source = args.repo
        kwargs["revision"] = args.revision
    if args.config_kwargs:
        kwargs["config_kwargs"] = json.loads(args.config_kwargs)
    model = SentenceTransformer(source, **kwargs)
    if args.max_seq:
        model.max_seq_length = args.max_seq
    return model


def library_versions() -> dict[str, str]:
    import importlib.metadata as md

    out = {"python": sys.version.split()[0]}
    for name in ("torch", "transformers", "sentence-transformers", "huggingface-hub", "tokenizers"):
        try:
            out[name] = md.version(name)
        except md.PackageNotFoundError:
            out[name] = "-"
    return out


def cosine_rows(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    a = a / np.linalg.norm(a, axis=1, keepdims=True)
    b = b / np.linalg.norm(b, axis=1, keepdims=True)
    return (a * b).sum(axis=1)


def peak_rss_mib() -> float:
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return round(peak / (2**20 if sys.platform == "darwin" else 2**10), 1)


def cmd_encode(args: argparse.Namespace) -> None:
    texts = read_queries()
    reference = recorded_vectors(args.reference)
    t0 = time.perf_counter()
    import sentence_transformers  # noqa: F401  (import cost belongs to the cold start)

    t_import = time.perf_counter() - t0
    t0 = time.perf_counter()
    model = load_model(args)
    t_load = time.perf_counter() - t0

    prefix = args.prefix
    for text in texts[:3]:  # warm-up: kernel compilation, allocator, first MPS graph
        model.encode([prefix + text], normalize_embeddings=True)

    vectors = np.empty((len(texts), reference.shape[1]), dtype=np.float32)
    times_ms: list[float] = []
    for i, text in enumerate(texts):
        t0 = time.perf_counter()
        vec = model.encode([prefix + text], normalize_embeddings=True)
        times_ms.append((time.perf_counter() - t0) * 1000)
        vectors[i] = vec[0]

    cos = cosine_rows(vectors, reference)
    result = {
        "label": args.label,
        "device": args.device,
        "versions": library_versions(),
        "import_s": round(t_import, 2),
        "load_s": round(t_load, 2),
        "latency_ms": latency_summary(times_ms),
        "cosine_min": float(cos.min()),
        "cosine_mean": float(cos.mean()),
        "cosine_below_floor": int((cos < COSINE_FLOOR).sum()),
        "queries": len(texts),
        "peak_rss_mib": peak_rss_mib(),
    }
    print(json.dumps(result), flush=True)
    if args.out:
        with Path(args.out).open("a") as fh:
            fh.write(json.dumps(result) + "\n")


def cmd_worker(args: argparse.Namespace) -> None:
    model = load_model(args)
    model.encode([args.prefix + "warm"], normalize_embeddings=True)
    sys.stdout.write("ready\n")
    sys.stdout.flush()
    for line in sys.stdin:
        text = json.loads(line)["text"]
        vec = model.encode([args.prefix + text], normalize_embeddings=True)[0]
        sys.stdout.write(json.dumps(vec.tolist()) + "\n")
        sys.stdout.flush()


def worker_command(args: argparse.Namespace) -> list[str]:
    cmd = [
        sys.executable, "-m", "scripts.a2_query_encoder_bench", "worker",
        "--device", args.device, "--prefix", args.prefix,
        "--max-seq", str(args.max_seq), "--repo", args.repo, "--revision", args.revision,
    ]  # fmt: skip
    if args.config_kwargs:
        cmd += ["--config-kwargs", args.config_kwargs]
    return cmd


def cmd_ipc(args: argparse.Namespace) -> None:
    texts = read_queries()
    reference = recorded_vectors(args.reference)
    env = dict(os.environ)
    env["PYTHONPATH"] = f"{args.worker_pythonpath}{os.pathsep}{os.getcwd()}"
    cmd = worker_command(args)

    if args.one_shot:
        # A fresh process per query: what "call the encoder as a subprocess" costs without a pool.
        samples_ms: list[float] = []
        vectors: list[list[float]] = []
        for text in texts[: args.one_shot_queries]:
            t0 = time.perf_counter()
            proc = subprocess.Popen(
                cmd, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True
            )
            assert proc.stdin and proc.stdout
            proc.stdout.readline()  # "ready"
            proc.stdin.write(json.dumps({"text": text}) + "\n")
            proc.stdin.flush()
            vectors.append(json.loads(proc.stdout.readline()))
            samples_ms.append((time.perf_counter() - t0) * 1000)
            proc.stdin.close()
            proc.wait()
        n = len(vectors)
        cos = cosine_rows(np.array(vectors, dtype=np.float32), reference[:n])
        result = {
            "label": args.label,
            "mode": "one-shot process per query",
            "device": args.device,
            "latency_ms": latency_summary(samples_ms),
            "cosine_min": float(cos.min()),
            "queries": n,
        }
    else:
        t0 = time.perf_counter()
        proc = subprocess.Popen(
            cmd, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True
        )
        assert proc.stdin and proc.stdout
        proc.stdout.readline()
        t_ready = time.perf_counter() - t0
        samples_ms = []
        vectors = []
        for text in texts:
            t0 = time.perf_counter()
            proc.stdin.write(json.dumps({"text": text}) + "\n")
            proc.stdin.flush()
            vectors.append(json.loads(proc.stdout.readline()))
            samples_ms.append((time.perf_counter() - t0) * 1000)
        proc.stdin.close()
        proc.wait()
        cos = cosine_rows(np.array(vectors, dtype=np.float32), reference)
        result = {
            "label": args.label,
            "mode": "persistent worker, JSON lines over a pipe",
            "device": args.device,
            "worker_ready_s": round(t_ready, 2),
            "latency_ms": latency_summary(samples_ms),
            "cosine_min": float(cos.min()),
            "cosine_mean": float(cos.mean()),
            "cosine_below_floor": int((cos < COSINE_FLOOR).sum()),
            "queries": len(texts),
        }
    print(json.dumps(result), flush=True)
    if args.out:
        with Path(args.out).open("a") as fh:
            fh.write(json.dumps(result) + "\n")


def add_model_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--repo", default=ARCTIC_REPO)
    p.add_argument("--revision", default=ARCTIC_REVISION)
    p.add_argument("--model-dir", default=None, help="local copy (patched code) instead of repo")
    p.add_argument("--device", default="cpu", choices=["cpu", "mps"])
    p.add_argument("--prefix", default=ARCTIC_PREFIX)
    p.add_argument("--max-seq", type=int, default=ARCTIC_MAX_SEQ)
    p.add_argument("--config-kwargs", default=json.dumps(ARCTIC_CONFIG_KWARGS))


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("encode")
    add_model_args(p)
    p.add_argument("--label", required=True)
    p.add_argument("--reference", default="arctic", help="recorded query vectors to compare with")
    p.add_argument("--out", default=None)
    p.set_defaults(func=cmd_encode)

    p = sub.add_parser("worker")
    add_model_args(p)
    p.set_defaults(func=cmd_worker)

    p = sub.add_parser("ipc")
    add_model_args(p)
    p.add_argument("--label", required=True)
    p.add_argument("--reference", default="arctic")
    p.add_argument("--worker-pythonpath", required=True, help="PYTHONPATH of the worker (4.x)")
    p.add_argument("--one-shot", action="store_true")
    p.add_argument("--one-shot-queries", type=int, default=5)
    p.add_argument("--out", default=None)
    p.set_defaults(func=cmd_ipc)

    args = parser.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
