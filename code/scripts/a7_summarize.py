"""Turn the raw JSONL of `a7_storage_bench` into Markdown tables of aggregates.

    python -m scripts.a7_summarize --dir <scratch> [--n 1000000] [--scenario win12]

The raw rows stay in the scratch directory; only these aggregates go into the research note.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

MIB = 1024 * 1024


def read_rows(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def build_table(rows: list[dict[str, Any]], n: int | None) -> str:
    lines = [
        "| Config | Pontos | Envio (s) | Indexação (s) | Carga total (s) | Disco (MiB) | B/ponto "
        "| Pico de disco na carga (MiB) | RSS anônimo ocioso (MiB) | Pico RSS na carga (MiB) |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for row in rows:
        if n is not None and row["n"] != n:
            continue
        mem = row["memory_idle_mib"]
        disk = row["disk"]["collection_mib"]
        variant = row.get("payload_index", "default")
        suffix = "" if variant == "default" else f" ({variant})"
        lines.append(
            f"| {row['config']}{suffix} "
            f"| {row['n']:,} | {row['upload_s']:.0f} | {row['index_wait_s']:.0f} "
            f"| {row['load_total_s']:.0f} | {disk:,.0f} | {disk * MIB / row['n']:,.0f} "
            f"| {row.get('peak_storage_mib_during_load', float('nan')):,.0f} "
            f"| {mem.get('RssAnon', float('nan')):,.0f} | {mem.get('VmHWM', float('nan')):,.0f} |"
        )
    return "\n".join(lines)


def search_table(
    rows: list[dict[str, Any]], n: int, scenario: str, label: str | None = None
) -> str:
    lines = [
        "| Config | Parâmetros | R@10 | R@100 | Servidor p50/p95 @10 (ms) "
        "| Servidor p50/p95 @100 (ms) | Cliente p50 @10 (ms) | 1ª passada p50 @10 (ms) |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for row in rows:
        if row["n"] != n or row["scenario"] != scenario:
            continue
        if label != "*" and (row.get("label") or None) != label:
            continue
        lim10, lim100 = row["limits"]["10"], row["limits"]["100"]
        s10, s100 = lim10["last_pass"]["server"], lim100["last_pass"]["server"]
        lines.append(
            f"| {row['config']} | {row['params'] or 'padrão'} | {lim10['recall']:.4f} "
            f"| {lim100['recall']:.4f} | {s10['p50']:.1f} / {s10['p95']:.1f} "
            f"| {s100['p50']:.1f} / {s100['p95']:.1f} "
            f"| {lim10['last_pass']['wall']['p50']:.1f} "
            f"| {lim10['first_pass']['server']['p50']:.1f} |"
        )
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dir", required=True)
    parser.add_argument("--n", type=int, default=None)
    parser.add_argument("--scenario", default=None)
    parser.add_argument("--label", default=None)
    args = parser.parse_args()
    directory = Path(args.dir)

    print(build_table(read_rows(directory / "results_build.jsonl"), args.n))
    search_rows = read_rows(directory / "results_search.jsonl")
    sizes = [args.n] if args.n else sorted({r["n"] for r in search_rows})
    scenarios = [args.scenario] if args.scenario else ["all", "win12", "narrow"]
    for n in sizes:
        for scenario in scenarios:
            print(f"\n### n={n:,}, cenário {scenario}\n")
            print(search_table(search_rows, n, scenario, args.label))


if __name__ == "__main__":
    main()
