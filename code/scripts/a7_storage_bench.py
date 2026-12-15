"""Measure how the national Arctic collection could be stored in Qdrant (decision A7).

One scratch directory (`--dir`) holds everything derived from the real battery vectors: a seeded
random sample of items, the exact numpy ground truth and the raw JSON results. None of it is
versioned; the research note only carries aggregates.

Subcommands, in the order they are used:

    sample     draw the item sample and write its vectors, payload and the 231 query vectors
    truth      exact numpy top-100 per query, unfiltered and under two date windows
    build      create one `a7_bench_*` collection, upload the sample, wait for indexing
    search     recall and latency for a grid of search parameters
    exact      Qdrant `exact=True` against the numpy instrument on a few queries
    constrain  restart the bench container under a memory limit and drop the VM page cache
    drop       delete one `a7_bench_*` collection

The container is a dedicated one (`a7-bench-qdrant`, same image as the project, own volume), so
the project's own containers and volumes are never touched.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import httpx
import numpy as np

from scripts.vector_bench_metrics import exact_topk, latency_summary, tie_aware_recall

BATTERY = Path.home() / ".local/share/preparatory-phase-support/battery"
CONTAINER = "a7-bench-qdrant"
REST = "http://127.0.0.1:6343"
GRPC_PORT = 6344
PREFIX = "a7_bench_"
DIM = 768
EPOCH = dt.date(1970, 1, 1)
SEED = 42
TOP = 100
# The system filters on a mandatory 12-month window and on the modality codes 6, 7 and 8.
MODALITIES = [6, 7, 8]
SCENARIOS = {"all": None, "win12": 365, "narrow": 30}

CONFIGS: dict[str, dict[str, Any]] = {
    # Reference: original vectors cached in RAM, no quantization.
    "fp32_ram": {"vectors": {"memory": "cached"}},
    # Candidate (i): original vectors on disk, HNSW graph as the system builds it today.
    "fp32_disk": {"vectors": {"memory": "cold"}},
    # Candidate (ii): scalar int8, quantized vectors pinned in RAM, originals on disk.
    "int8": {
        "vectors": {"memory": "cold"},
        "quantization_config": {"scalar": {"type": "int8", "quantile": 0.99, "memory": "pinned"}},
    },
    # Candidate (iii) and variants. The docs do not sustain 1-bit below ~1000 dimensions.
    "bin1": {
        "vectors": {"memory": "cold"},
        "quantization_config": {"binary": {"encoding": "one_bit", "memory": "pinned"}},
    },
    "bin2": {
        "vectors": {"memory": "cold"},
        "quantization_config": {"binary": {"encoding": "two_bits", "memory": "pinned"}},
    },
    "bin15": {
        "vectors": {"memory": "cold"},
        "quantization_config": {"binary": {"encoding": "one_and_half_bits", "memory": "pinned"}},
    },
    "turbo4": {
        "vectors": {"memory": "cold"},
        "quantization_config": {"turbo": {"bits": "bits4", "memory": "pinned"}},
    },
    "turbo8": {
        "vectors": {"memory": "cold"},
        "quantization_config": {"turbo": {"bits": "bits8", "memory": "pinned"}},
    },
}


def collection_name(config: str, n: int, tag: str = "") -> str:
    return f"{PREFIX}{config}_{n}{tag}"


def payload_index_schemas(variant: str) -> list[tuple[str, Any]]:
    """Payload indexes the system creates on the fields available in the battery metadata."""
    if variant == "none":
        return []
    if variant == "cold":
        return [
            ("published_on", {"type": "datetime", "memory": "cold"}),
            ("modality", {"type": "integer", "memory": "cold"}),
        ]
    return [("published_on", "datetime"), ("modality", "integer")]


def log(message: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {message}", flush=True)


def run(cmd: list[str], check: bool = True) -> str:
    proc = subprocess.run(cmd, capture_output=True, text=True, check=check)
    return proc.stdout


# --------------------------------------------------------------------------------------
# Sample and ground truth
# --------------------------------------------------------------------------------------


def cmd_sample(args: argparse.Namespace) -> None:
    out = Path(args.dir)
    out.mkdir(parents=True, exist_ok=True)
    items = np.load(BATTERY / "items.npz", allow_pickle=False)
    desc_index = items["description_index"]
    n_distinct = int(json.loads((BATTERY / "vectors/arctic/manifest.json").read_text())["rows"])
    # Items with an empty description carry index -1 and have no vector row; leave them out.
    eligible = np.flatnonzero((desc_index >= 0) & (desc_index < n_distinct))
    rng = np.random.default_rng(SEED)
    picked = rng.choice(eligible, size=args.n, replace=False)  # random order, nested prefixes

    manifest = json.loads((BATTERY / "vectors/arctic/manifest.json").read_text())
    chunk_rows = [c["rows"] for c in manifest["chunks"]]
    starts = np.concatenate([[0], np.cumsum(chunk_rows)])
    desc = desc_index[picked].astype(np.int64)
    order = np.argsort(desc, kind="stable")
    sorted_desc = desc[order]
    chunk_of = np.searchsorted(starts, sorted_desc, side="right") - 1

    vectors = np.lib.format.open_memmap(
        out / "sample_vectors.npy", mode="w+", dtype=np.float32, shape=(args.n, DIM)
    )
    log(f"gathering {args.n} vectors from {len(chunk_rows)} chunks")
    for chunk_id in np.unique(chunk_of):
        sel = np.flatnonzero(chunk_of == chunk_id)
        chunk = np.load(
            BATTERY / "vectors/arctic" / manifest["chunks"][int(chunk_id)]["file"], mmap_mode="r"
        )
        rows = sorted_desc[sel] - starts[chunk_id]
        vectors[order[sel]] = chunk[rows]
        del chunk
    vectors.flush()

    np.savez(
        out / "sample_meta.npz",
        item_id=items["item_id"][picked],
        description_index=desc.astype(np.int32),
        published_on=items["published_on"][picked],
        modality=items["modality"][picked],
    )
    queries = np.load(BATTERY / "queries/arctic/chunk-00000.npy")
    np.save(out / "queries.npy", queries.astype(np.float32))

    norms = np.linalg.norm(np.asarray(vectors[:100_000]), axis=1)
    log(f"done; norm range of first 100k rows {norms.min():.6f}..{norms.max():.6f}")


def make_window_ends(pub_days: np.ndarray, n_queries: int) -> dict[str, np.ndarray]:
    """Synthetic per-query window end days, drawn only where the collection has data.

    The collection covers roughly 14 months with a sparse tail, so the dense range is cut at
    the 99.9th percentile of the published day. The 12-month windows need a full year behind
    them; the narrow 30-day windows only need 30 days.
    """
    rng = np.random.default_rng(SEED + 1)
    first_day = int(pub_days.min())
    last_dense = int(np.percentile(pub_days, 99.9))
    return {
        "win12": rng.integers(first_day + 365, last_dense + 1, size=n_queries).astype(np.int32),
        "narrow": rng.integers(first_day + 30, last_dense + 1, size=n_queries).astype(np.int32),
    }


def load_sample(directory: Path, n: int) -> dict[str, Any]:
    vectors = np.load(directory / "sample_vectors.npy", mmap_mode="r")[:n]
    meta = np.load(directory / "sample_meta.npz")
    queries = np.load(directory / "queries.npy")
    return {
        "vectors": vectors,
        "pub": meta["published_on"][:n],
        "modality": meta["modality"][:n],
        "queries": queries,
        "ends": make_window_ends(meta["published_on"], queries.shape[0]),
    }


def scenario_mask_fn(sample: dict[str, Any], scenario: str):
    days = SCENARIOS[scenario]
    if days is None:
        return None
    ends = sample["ends"][scenario][:, None]
    pub = sample["pub"]

    def mask_fn(start: int, stop: int) -> np.ndarray:
        p = pub[start:stop][None, :]
        return (p <= ends) & (p >= ends - days)

    return mask_fn


def cmd_truth(args: argparse.Namespace) -> None:
    directory = Path(args.dir)
    for n in args.n:
        sample = load_sample(directory, n)
        for scenario in SCENARIOS:
            t0 = time.time()
            ids, scores = exact_topk(
                sample["queries"],
                sample["vectors"],
                TOP,
                chunk_rows=100_000,
                mask_fn=scenario_mask_fn(sample, scenario),
            )
            np.savez(directory / f"truth_{n}_{scenario}.npz", ids=ids, scores=scores)
            counts = (ids >= 0).sum(axis=1)
            log(
                f"truth n={n} {scenario}: {time.time() - t0:.0f}s; candidates per query "
                f"min={counts.min()} median={int(np.median(counts))}"
            )


# --------------------------------------------------------------------------------------
# Qdrant helpers
# --------------------------------------------------------------------------------------


def http() -> httpx.Client:
    return httpx.Client(base_url=REST, timeout=600.0)


def process_memory() -> dict[str, float]:
    script = (
        "for p in /proc/[0-9]*; do grep -q '^Name:.qdrant' $p/status 2>/dev/null && "
        "grep -E 'VmRSS|RssAnon|RssFile|VmHWM' $p/status; done; "
        "grep -E '^(anon|file|file_mapped|active_file|inactive_file) ' /sys/fs/cgroup/memory.stat; "
        "echo memory_current $(cat /sys/fs/cgroup/memory.current)"
    )
    text = run(["docker", "exec", CONTAINER, "sh", "-c", script])
    out: dict[str, float] = {}
    for line in text.splitlines():
        parts = line.replace(":", " ").split()
        if len(parts) >= 2:
            value = float(parts[1])
            out[parts[0]] = value * 1024 if parts[0].startswith(("Vm", "Rss")) else value
    return {k: round(v / 2**20, 1) for k, v in out.items()}  # MiB


def disk_usage(collection: str) -> dict[str, float]:
    text = run(
        [
            "docker",
            "exec",
            CONTAINER,
            "sh",
            "-c",
            f"du -sk /qdrant/storage/collections/{collection} | cut -f1; "
            "du -sk /qdrant/storage | cut -f1",
        ]
    )
    coll_kb, total_kb = (float(x) for x in text.split())
    return {
        "collection_mib": round(coll_kb / 1024, 1),
        "storage_total_mib": round(total_kb / 1024, 1),
    }


def component_breakdown(collection: str) -> dict[str, float]:
    """Disk size in MiB per storage component, summed over the segments, plus the WAL."""
    script = (
        f"cd /qdrant/storage/collections/{collection}/0 && "
        "du -sk wal | awk '{print \"wal\", $1}'; "
        'du -sk segments/*/* 2>/dev/null | awk \'{n=split($2,a,"/"); s[a[n]]+=$1} '
        "END {for (k in s) print k, s[k]}'"
    )
    text = run(["docker", "exec", CONTAINER, "sh", "-c", script])
    out: dict[str, float] = {}
    for line in text.splitlines():
        name, kib = line.split()
        out[name] = round(float(kib) / 1024, 1)
    return out


def mac_state() -> dict[str, str]:
    swap = run(["sysctl", "-n", "vm.swapusage"]).strip()
    free = run(["memory_pressure"]).strip().splitlines()[-1]
    return {"swap": swap, "pressure": free}


def collection_info(client: httpx.Client, collection: str) -> dict[str, Any]:
    return client.get(f"/collections/{collection}").json()["result"]


def storage_mib() -> float:
    text = run(["docker", "exec", CONTAINER, "sh", "-c", "du -sk /qdrant/storage | cut -f1"])
    return float(text.split()[0]) / 1024


def wait_green(
    client: httpx.Client, collection: str, expected: int, timeout_s: int, peak: list[float]
) -> float:
    """Block until the collection is green; `peak[0]` keeps the largest storage size seen."""
    start = time.time()
    last_log = 0.0
    while time.time() - start < timeout_s:
        info = collection_info(client, collection)
        peak[0] = max(peak[0], storage_mib())
        if info["status"] == "green" and info["points_count"] >= expected:
            return time.time() - start
        if time.time() - last_log > 60:
            last_log = time.time()
            log(
                f"  waiting: status={info['status']} points={info['points_count']} "
                f"indexed={info.get('indexed_vectors_count')} segments={info['segments_count']}"
            )
        time.sleep(5)
    raise TimeoutError(f"{collection} not green after {timeout_s}s")


def cmd_build(args: argparse.Namespace) -> None:
    from qdrant_client import QdrantClient

    directory = Path(args.dir)
    sample = load_sample(directory, args.n)
    name = collection_name(args.config, args.n, args.tag)
    config = CONFIGS[args.config]
    client = http()
    if client.get(f"/collections/{name}").status_code == 200:
        raise SystemExit(f"{name} already exists; drop it first")

    log(f"Mac before: {mac_state()}")
    body: dict[str, Any] = {"vectors": {"size": DIM, "distance": "Cosine", **config["vectors"]}}
    if "quantization_config" in config:
        body["quantization_config"] = config["quantization_config"]
    response = client.put(f"/collections/{name}", json=body)
    response.raise_for_status()
    for field, schema in payload_index_schemas(args.payload_index):
        client.put(
            f"/collections/{name}/index", json={"field_name": field, "field_schema": schema}
        ).raise_for_status()

    pub_days = sample["pub"]
    modality = sample["modality"]

    def payloads():
        for i in range(args.n):
            yield {
                "published_on": (EPOCH + dt.timedelta(days=int(pub_days[i]))).isoformat(),
                "modality": int(modality[i]),
            }

    grpc = QdrantClient(host="127.0.0.1", grpc_port=GRPC_PORT, prefer_grpc=True, timeout=600)
    t0 = time.time()
    grpc.upload_collection(
        collection_name=name,
        vectors=sample["vectors"],
        payload=payloads(),
        ids=iter(range(args.n)),
        batch_size=256,
        parallel=2,
        wait=False,
    )
    t_upload = time.time() - t0
    log(f"upload returned after {t_upload:.0f}s")
    peak_storage = [0.0]
    t_index = wait_green(client, name, args.n, timeout_s=args.timeout, peak=peak_storage)
    t_total = time.time() - t0
    info = collection_info(client, name)
    result = {
        "config": args.config,
        "n": args.n,
        "collection": name,
        "payload_index": args.payload_index,
        "upload_s": round(t_upload, 1),
        "index_wait_s": round(t_index, 1),
        "load_total_s": round(t_total, 1),
        "segments": info["segments_count"],
        "indexed_vectors": info.get("indexed_vectors_count"),
        "disk": disk_usage(name),
        "disk_components_mib": component_breakdown(name),
        "peak_storage_mib_during_load": round(peak_storage[0], 1),
        "memory_idle_mib": process_memory(),
        "mac": mac_state(),
        "collection_config": info["config"],
    }
    log(json.dumps({k: v for k, v in result.items() if k != "collection_config"}))
    with (directory / "results_build.jsonl").open("a") as fh:
        fh.write(json.dumps(result) + "\n")


# --------------------------------------------------------------------------------------
# Search
# --------------------------------------------------------------------------------------


def build_filter(scenario: str, end_day: int) -> dict[str, Any] | None:
    days = SCENARIOS[scenario]
    if days is None:
        return None
    start = (EPOCH + dt.timedelta(days=int(end_day) - days)).isoformat()
    end = (EPOCH + dt.timedelta(days=int(end_day))).isoformat()
    return {
        "must": [
            {"key": "published_on", "range": {"gte": start, "lte": end}},
            {"key": "modality", "match": {"any": MODALITIES}},
        ]
    }


def query_body(
    vector: np.ndarray,
    limit: int,
    flt: dict[str, Any] | None,
    params: dict[str, Any],
) -> dict[str, Any]:
    body: dict[str, Any] = {
        "query": vector.tolist(),
        "limit": limit,
        "with_payload": False,
        "with_vector": False,
    }
    if flt is not None:
        body["filter"] = flt
    if params:
        body["params"] = params
    return body


def search_pass(
    client: httpx.Client,
    collection: str,
    sample: dict[str, Any],
    scenario: str,
    limit: int,
    params: dict[str, Any],
    query_ids: range | list[int],
) -> tuple[list[list[int]], list[float], list[float]]:
    returned: list[list[int]] = []
    wall_ms: list[float] = []
    server_ms: list[float] = []
    for qi in query_ids:
        end_day = int(sample["ends"][scenario][qi]) if scenario != "all" else 0
        body = query_body(sample["queries"][qi], limit, build_filter(scenario, end_day), params)
        t0 = time.perf_counter()
        response = client.post(f"/collections/{collection}/points/query", json=body)
        wall_ms.append((time.perf_counter() - t0) * 1000)
        response.raise_for_status()
        payload = response.json()
        server_ms.append(payload["time"] * 1000)
        returned.append([int(p["id"]) for p in payload["result"]["points"]])
    return returned, wall_ms, server_ms


def score_recall(
    sample: dict[str, Any],
    truth: dict[str, np.ndarray],
    returned: list[list[int]],
    k: int,
    query_ids: range | list[int],
) -> float:
    recalls = []
    for row, qi in enumerate(query_ids):
        exact_scores = truth["scores"][qi]
        effective_k = int(min(k, (truth["ids"][qi] >= 0).sum()))
        if effective_k == 0:
            continue
        kth = float(exact_scores[effective_k - 1])
        ids = returned[row][:k]
        scores = [float(sample["vectors"][i] @ sample["queries"][qi]) for i in ids] if ids else []
        recalls.append(tie_aware_recall(scores, kth, k=k, effective_k=effective_k))
    return float(np.mean(recalls))


def parse_params(spec: str) -> dict[str, Any]:
    """`ef=128,os=3,rescore=1,ignore=0` to the REST `params` object."""
    out: dict[str, Any] = {}
    quant: dict[str, Any] = {}
    for part in filter(None, spec.split(",")):
        key, value = part.split("=")
        if key == "ef":
            out["hnsw_ef"] = int(value)
        elif key == "os":
            quant["oversampling"] = float(value)
        elif key == "rescore":
            quant["rescore"] = bool(int(value))
        elif key == "ignore":
            quant["ignore"] = bool(int(value))
        elif key == "exact":
            out["exact"] = bool(int(value))
        else:
            raise ValueError(key)
    if quant:
        out["quantization"] = quant
    return out


def cmd_search(args: argparse.Namespace) -> None:
    directory = Path(args.dir)
    sample = load_sample(directory, args.n)
    name = collection_name(args.config, args.n, args.tag)
    client = http()
    n_queries = sample["queries"].shape[0]
    query_ids = range(n_queries)
    truth = {s: dict(np.load(directory / f"truth_{args.n}_{s}.npz")) for s in SCENARIOS}

    for scenario in args.scenarios:
        for spec in args.params:
            params = parse_params(spec)
            row: dict[str, Any] = {
                "config": args.config,
                "n": args.n,
                "scenario": scenario,
                "params": spec,
                "label": args.label,
                "limits": {},
            }
            for limit in args.limits:
                passes = []
                returned_first: list[list[int]] = []
                for pass_no in range(args.passes):
                    returned, wall, server = search_pass(
                        client, name, sample, scenario, limit, params, query_ids
                    )
                    if pass_no == 0:
                        returned_first = returned
                    passes.append(
                        {"wall": latency_summary(wall), "server": latency_summary(server)}
                    )
                row["limits"][str(limit)] = {
                    "recall": score_recall(
                        sample, truth[scenario], returned_first, limit, query_ids
                    ),
                    "first_pass": passes[0],
                    "last_pass": passes[-1],
                }
            row["memory_mib"] = process_memory()
            log(
                f"{args.config} n={args.n} {scenario} [{spec}] "
                + " ".join(
                    f"@{lim}: recall={v['recall']:.4f} p50={v['last_pass']['wall']['p50']:.1f}ms "
                    f"p95={v['last_pass']['wall']['p95']:.1f}ms srv p50="
                    f"{v['last_pass']['server']['p50']:.1f} "
                    f"p95={v['last_pass']['server']['p95']:.1f} "
                    f"(first p50={v['first_pass']['wall']['p50']:.1f})"
                    for lim, v in row["limits"].items()
                )
            )
            with (directory / "results_search.jsonl").open("a") as fh:
                fh.write(json.dumps(row) + "\n")


def cmd_exact(args: argparse.Namespace) -> None:
    """Qdrant brute force (`exact=True`) against the numpy instrument."""
    directory = Path(args.dir)
    sample = load_sample(directory, args.n)
    name = collection_name(args.config, args.n, args.tag)
    client = http()
    truth = dict(np.load(directory / f"truth_{args.n}_{args.scenario}.npz"))
    query_ids = list(range(0, sample["queries"].shape[0], args.stride))
    returned, wall, server = search_pass(
        client, name, sample, args.scenario, 10, {"exact": True}, query_ids
    )
    recall = score_recall(sample, truth, returned, 10, query_ids)
    top1_same = float(
        np.mean([returned[r][0] == truth["ids"][qi][0] for r, qi in enumerate(query_ids)])
    )
    row = {
        "config": args.config,
        "n": args.n,
        "scenario": args.scenario,
        "queries": len(query_ids),
        "recall10_vs_numpy": recall,
        "top1_same_id": top1_same,
        "wall": latency_summary(wall),
        "server": latency_summary(server),
    }
    log(json.dumps(row))
    with (directory / "results_exact.jsonl").open("a") as fh:
        fh.write(json.dumps(row) + "\n")


# --------------------------------------------------------------------------------------
# Container control
# --------------------------------------------------------------------------------------


def drop_vm_page_cache() -> None:
    run(
        [
            "docker", "run", "--rm", "--privileged", "--pid=host", "postgres:18.6",
            "sh", "-c", "sync; echo 3 > /proc/sys/vm/drop_caches",
        ]
    )  # fmt: skip


def container_state() -> dict[str, Any]:
    """Docker's own account of the bench container: status, exit code, OOM flag."""
    fmt = "{{.State.Status}} {{.State.ExitCode}} {{.State.OOMKilled}}"
    status, exit_code, oom_killed = run(["docker", "inspect", "-f", fmt, CONTAINER]).split()
    return {"status": status, "exit_code": int(exit_code), "oom_killed": oom_killed == "true"}


def cmd_constrain(args: argparse.Namespace) -> None:
    """Restart the bench container under a memory limit with a cold VM page cache.

    Records whether the container came back; when it did not, Docker's exit code and
    OOM flag say why (137 + OOMKilled = the cgroup limit killed it).
    """
    limit = args.limit
    run(["docker", "update", "--memory", limit, "--memory-swap", limit, CONTAINER])
    run(["docker", "stop", "-t", "30", CONTAINER])
    drop_vm_page_cache()
    t0 = time.time()
    run(["docker", "start", CONTAINER])
    client = http()
    result: dict[str, Any] = {"limit": limit, "started": False}
    for _ in range(180):
        state = container_state()
        if state["status"] != "running":
            result.update(state)
            break
        try:
            if client.get("/readyz").status_code == 200:
                result["started"] = True
                break
        except httpx.HTTPError:
            pass
        time.sleep(1)
    result["ready_s"] = round(time.time() - t0, 1)
    if result["started"]:
        result["memory_mib"] = process_memory()
    log(json.dumps(result))
    with (Path(args.dir) / "results_constrain.jsonl").open("a") as fh:
        fh.write(json.dumps(result) + "\n")


def cmd_drop(args: argparse.Namespace) -> None:
    name = collection_name(args.config, args.n, args.tag)
    http().delete(f"/collections/{name}").raise_for_status()
    log(f"dropped {name}")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--dir", required=True, help="scratch directory (not versioned)")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("sample")
    p.add_argument("--n", type=int, default=2_000_000)
    p.set_defaults(func=cmd_sample)

    p = sub.add_parser("truth")
    p.add_argument("--n", type=int, nargs="+", default=[1_000_000, 2_000_000])
    p.set_defaults(func=cmd_truth)

    p = sub.add_parser("build")
    p.add_argument("--config", choices=sorted(CONFIGS), required=True)
    p.add_argument("--n", type=int, required=True)
    p.add_argument("--timeout", type=int, default=7200)
    p.add_argument("--tag", default="", help="suffix of the collection name, for variants")
    p.add_argument(
        "--payload-index", default="default", choices=["default", "none", "cold"],
        help="payload index placement used for the memory anatomy experiment",
    )  # fmt: skip
    p.set_defaults(func=cmd_build)

    p = sub.add_parser("search")
    p.add_argument("--config", choices=sorted(CONFIGS), required=True)
    p.add_argument("--n", type=int, required=True)
    p.add_argument("--scenarios", nargs="+", default=["all"], choices=sorted(SCENARIOS))
    p.add_argument("--params", nargs="+", default=[""], help="e.g. ef=128,os=3,rescore=1")
    p.add_argument("--limits", type=int, nargs="+", default=[10, 100])
    p.add_argument("--passes", type=int, default=3)
    p.add_argument("--label", default="warm")
    p.add_argument("--tag", default="")
    p.set_defaults(func=cmd_search)

    p = sub.add_parser("exact")
    p.add_argument("--config", choices=sorted(CONFIGS), required=True)
    p.add_argument("--n", type=int, required=True)
    p.add_argument("--scenario", default="all", choices=sorted(SCENARIOS))
    p.add_argument("--stride", type=int, default=12)
    p.add_argument("--tag", default="")
    p.set_defaults(func=cmd_exact)

    p = sub.add_parser("constrain")
    p.add_argument("--limit", required=True, help="docker memory limit, e.g. 1g")
    p.set_defaults(func=cmd_constrain)

    p = sub.add_parser("drop")
    p.add_argument("--config", choices=sorted(CONFIGS), required=True)
    p.add_argument("--n", type=int, required=True)
    p.add_argument("--tag", default="")
    p.set_defaults(func=cmd_drop)

    args = parser.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    sys.exit(main())
