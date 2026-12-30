"""Offline single-file HTML timing session builder and planner (R3)."""

from __future__ import annotations

import hashlib
import html
import json
import math
import os
import random
import re
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from evaluation.files import atomic_write_json

VALID_CONDITIONS: tuple[str, str] = ("system", "current_tool")
MAX_BLOCK_ITEMS = 3
# Optional report fields shown with the description once the item starts.
OPTIONAL_ITEM_FIELDS: tuple[str, str] = ("unit", "quantity")
# "per-session" (C43): one coin for the whole session, so blocks always alternate.
# "per-pair": one coin per pair, the rule of the first protocol.
PAIR_ORDERS: tuple[str, str] = ("per-pair", "per-session")
DEFAULT_PAIR_ORDER = "per-session"


def _find_git_repo_root(path: Path) -> Path | None:
    resolved = path.resolve()
    for candidate in (resolved, *resolved.parents):
        if (candidate / ".git").exists():
            return candidate
    return None


def validate_repo_output_privacy(
    output_path: Path, *, label: str = "timing session output"
) -> None:
    resolved = output_path.resolve()
    repo_root = _find_git_repo_root(resolved)
    if repo_root is None:
        return
    allowed_dir = (repo_root / "dados-dominio").resolve()
    if not resolved.is_relative_to(allowed_dir):
        raise ValueError(
            f"Refusing to write {label} inside git repository ({resolved}); "
            "write outside the repository or under dados-dominio/."
        )


def _json_for_html_script(value: Any) -> str:
    """Serialize JSON safely for direct embedding inside an HTML <script> block."""
    return (
        json.dumps(value, ensure_ascii=False)
        .replace("&", "\\u0026")
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


def _optional_item_value(entry: Mapping[str, Any], field: str, idx: int) -> Any:
    """Return an optional unit or quantity verbatim; refuse it when present but unusable."""
    value = entry[field]
    if field == "unit":
        valid = isinstance(value, str) and value != "" and not value.isspace()
    else:
        valid = (isinstance(value, str) and value.strip() != "") or (
            isinstance(value, int | float) and not isinstance(value, bool) and math.isfinite(value)
        )
    if not valid:
        raise ValueError(f"Input entry {idx} has an invalid {field!r}")
    return value


def validate_timing_session_input(raw_items: Any) -> list[dict[str, Any]]:
    """Validate and extract (procurement, item, description) and optional unit/quantity."""
    if not isinstance(raw_items, list) or not raw_items:
        raise ValueError("Timing session input must be a non-empty JSON list")

    seen_keys: set[tuple[str, str]] = set()
    counts_by_procurement: dict[str, int] = {}
    cleaned: list[dict[str, Any]] = []

    for idx, entry in enumerate(raw_items):
        if not isinstance(entry, Mapping):
            raise ValueError(f"Input entry {idx} must be a JSON object")

        extracted: dict[str, Any] = {}
        for field in ("procurement", "item", "description"):
            val = entry.get(field)
            if not isinstance(val, str) or not val.strip():
                raise ValueError(f"Input entry {idx} must have a non-empty string {field!r}")
            extracted[field] = val
        for field in OPTIONAL_ITEM_FIELDS:
            if field in entry:
                extracted[field] = _optional_item_value(entry, field, idx)

        key = (extracted["procurement"], extracted["item"])
        if key in seen_keys:
            raise ValueError(f"Duplicate (procurement, item) pair in input: {key!r}")
        seen_keys.add(key)

        proc = extracted["procurement"]
        counts_by_procurement[proc] = counts_by_procurement.get(proc, 0) + 1
        cleaned.append(extracted)

    underpopulated = sorted(proc for proc, cnt in counts_by_procurement.items() if cnt < 2)
    if underpopulated:
        raise ValueError(
            "Every procurement must have at least 2 items; underpopulated: "
            + ", ".join(underpopulated)
        )

    return cleaned


def _present_item_fields(entry: Mapping[str, Any]) -> dict[str, Any]:
    """Return the optional fields the input actually carries, so absent ones keep old hashes."""
    return {field: entry[field] for field in OPTIONAL_ITEM_FIELDS if field in entry}


def compute_input_sha256(items: Sequence[Mapping[str, Any]]) -> str:
    """Compute canonical permutation-invariant SHA-256 over the input items."""
    canonical = sorted(
        (
            {
                "procurement": entry["procurement"],
                "item": entry["item"],
                "description": entry["description"],
                **_present_item_fields(entry),
            }
            for entry in items
        ),
        key=lambda row: (row["procurement"], row["item"]),
    )
    payload = json.dumps(canonical, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def compute_plan_sha256(plan_payload: Mapping[str, Any]) -> str:
    """Compute canonical SHA-256 over the plan body (excluding plan_sha256 itself)."""
    body = {k: v for k, v in plan_payload.items() if k != "plan_sha256"}
    payload = json.dumps(body, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def split_into_balanced_blocks[T](
    items: Sequence[T], max_size: int = MAX_BLOCK_ITEMS
) -> list[list[T]]:
    """Split a sequence into blocks of at most `max_size` with sizes as equal as possible."""
    if max_size <= 0:
        raise ValueError(f"max_size must be positive, got {max_size}")
    total = len(items)
    if total == 0:
        return []
    num_blocks = (total + max_size - 1) // max_size
    base_size = total // num_blocks
    remainder = total % num_blocks
    blocks: list[list[T]] = []
    offset = 0
    for block_idx in range(num_blocks):
        size = base_size + (1 if block_idx < remainder else 0)
        blocks.append(list(items[offset : offset + size]))
        offset += size
    return blocks


def create_timing_session_plan(
    raw_items: Sequence[Mapping[str, Any]],
    *,
    seed: int = 42,
    rehearsal: bool = False,
    pair_order: str = DEFAULT_PAIR_ORDER,
) -> dict[str, Any]:
    """Build the seeded R3 timing session plan according to the pre-registered rules."""
    if pair_order not in PAIR_ORDERS:
        raise ValueError(f"pair_order must be one of {', '.join(PAIR_ORDERS)}, got {pair_order!r}")
    items = validate_timing_session_input(list(raw_items))
    input_sha256 = compute_input_sha256(items)

    by_procurement: dict[str, list[dict[str, Any]]] = {}
    for entry in items:
        by_procurement.setdefault(entry["procurement"], []).append(entry)

    rng = random.Random(seed)
    # Kept apart from rng so both pair orders draw the same pairs for the same seed.
    session_system_first = random.Random(f"timing-session-pair-order:{seed}").random() < 0.5
    raw_pairs: list[dict[str, Any]] = []

    for proc in sorted(by_procurement):
        proc_items = sorted(by_procurement[proc], key=lambda row: row["item"])
        rng.shuffle(proc_items)

        half = len(proc_items) // 2
        sys_items = list(proc_items[:half])
        cur_items = list(proc_items[half : 2 * half])
        if len(proc_items) % 2 == 1:
            if rng.random() < 0.5:
                sys_items.append(proc_items[-1])
            else:
                cur_items.append(proc_items[-1])

        sys_blocks = split_into_balanced_blocks(sys_items, max_size=MAX_BLOCK_ITEMS)
        cur_blocks = split_into_balanced_blocks(cur_items, max_size=MAX_BLOCK_ITEMS)
        n_pairs = max(len(sys_blocks), len(cur_blocks))

        for i in range(n_pairs):
            has_sys = i < len(sys_blocks)
            has_cur = i < len(cur_blocks)
            if has_sys and has_cur:
                pair_coin_system_first = rng.random() < 0.5  # drawn in both orders
                system_first = (
                    session_system_first if pair_order == "per-session" else pair_coin_system_first
                )
                if system_first:
                    blocks_spec = [
                        ("system", sys_blocks[i]),
                        ("current_tool", cur_blocks[i]),
                    ]
                else:
                    blocks_spec = [
                        ("current_tool", cur_blocks[i]),
                        ("system", sys_blocks[i]),
                    ]
            elif has_sys:
                blocks_spec = [("system", sys_blocks[i])]
            else:
                blocks_spec = [("current_tool", cur_blocks[i])]

            raw_pairs.append({"procurement": proc, "blocks_spec": blocks_spec})

    rng.shuffle(raw_pairs)

    pairs_count = len(raw_pairs)
    break_after_pairs = [p for p in range(2, pairs_count, 2)]

    plan_items: list[dict[str, Any]] = []
    plan_pairs: list[dict[str, Any]] = []
    block_counter = 0
    item_counter = 0

    for pair_idx, raw_pair in enumerate(raw_pairs, start=1):
        pair_blocks: list[dict[str, Any]] = []
        for cond, blk_items in raw_pair["blocks_spec"]:
            block_counter += 1
            blk_item_ids: list[str] = []
            for entry in blk_items:
                item_counter += 1
                plan_items.append(
                    {
                        "index": item_counter,
                        "procurement": entry["procurement"],
                        "item": entry["item"],
                        "description": entry["description"],
                        **_present_item_fields(entry),
                        "condition": cond,
                        "block": block_counter,
                        "pair": pair_idx,
                    }
                )
                blk_item_ids.append(entry["item"])
            pair_blocks.append(
                {
                    "block": block_counter,
                    "condition": cond,
                    "items": blk_item_ids,
                }
            )

        plan_pairs.append(
            {
                "pair": pair_idx,
                "procurement": raw_pair["procurement"],
                "blocks": pair_blocks,
                "break_after": (pair_idx % 2 == 0 and pair_idx < pairs_count),
            }
        )

    plan_body: dict[str, Any] = {
        "seed": int(seed),
        "rehearsal": bool(rehearsal),
        "pair_order": pair_order,
        "input_sha256": input_sha256,
        "items_count": len(plan_items),
        "blocks_count": block_counter,
        "pairs_count": pairs_count,
        "break_after_pairs": break_after_pairs,
        "items": plan_items,
        "pairs": plan_pairs,
    }
    plan_sha256 = compute_plan_sha256(plan_body)
    return {**plan_body, "plan_sha256": plan_sha256}


_HTML_TEMPLATE = """<!doctype html>
<html lang="pt-BR"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITLE__</title>
<style>
:root{
  --bg:#fbfaf7;--fg:#1d1d1b;--muted:#6b6a65;--card:#fff;--line:#e2dfd7;
  --accent:#2d5b8a;--sys-bg:#e8f2fc;--sys-fg:#15436e;--sys-line:#9ec5eb;
  --cur-bg:#f4efe2;--cur-fg:#5b4311;--cur-line:#dcc894;
  --ok:#2f7d4f;--danger:#a23b2a;--pause:#8a6d1d;
  --warn-bg:#fff3cd;--warn-fg:#664d03;--warn-line:#ffecb5;
  --err-bg:#fbeaea;--err-fg:#7f1d1d;--err-line:#e6b8b8;
  --break-bg:#e7f3ec;--break-fg:#1c5233;--break-line:#a8d5ba
}
@media (prefers-color-scheme: dark){
  :root{
    --bg:#171715;--fg:#ecebe6;--muted:#a3a19a;--card:#21211e;--line:#3a3934;
    --accent:#7fb0e0;--sys-bg:#192c3e;--sys-fg:#b4d7fa;--sys-line:#2e5578;
    --cur-bg:#2e2819;--cur-fg:#f0d68a;--cur-line:#6e5b2b;
    --ok:#5fb383;--danger:#e07a66;--pause:#d6b45a;
    --warn-bg:#332701;--warn-fg:#ffda6a;--warn-line:#664d03;
    --err-bg:#3b1616;--err-fg:#f5b7b1;--err-line:#78281f;
    --break-bg:#193223;--break-fg:#9be0b7;--break-line:#2d5e41
  }
}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);font:18px/1.5 -apple-system,system-ui,sans-serif}
main{max-width:920px;margin:0 auto;padding:20px}
header{
  display:flex;flex-wrap:wrap;gap:10px;align-items:center;
  justify-content:space-between;margin-bottom:14px
}
h1{font-size:22px;margin:0}
.muted{color:var(--muted);font-size:15px}
.rehearsal-banner{
  background:var(--warn-bg);color:var(--warn-fg);border:2px solid var(--warn-line);
  border-radius:10px;padding:12px 16px;margin:0 0 14px;font-weight:700;font-size:16px
}
.warn-banner{
  background:var(--warn-bg);color:var(--warn-fg);border:1px solid var(--warn-line);
  border-radius:10px;padding:12px 16px;margin:14px 0;font-weight:600;font-size:15px
}
.err-banner{
  background:var(--err-bg);color:var(--err-fg);border:2px solid var(--err-line);
  border-radius:10px;padding:12px 16px;margin:14px 0;font-weight:700;font-size:15px
}
.break-card{
  background:var(--break-bg);color:var(--break-fg);border:2px solid var(--break-line);
  border-radius:12px;padding:22px;margin:16px 0
}
.break-card h2{margin:0 0 8px;font-size:22px}
.card{
  background:var(--card);border:1px solid var(--line);border-radius:12px;
  padding:18px;margin-bottom:16px
}
.pos{font-size:16px;font-weight:600;color:var(--muted);margin-bottom:6px}
.proc{font-size:16px;margin-bottom:12px}
.tool-banner{
  border-radius:10px;padding:14px 18px;margin:10px 0 16px;
  font-size:22px;border:2px solid transparent
}
.tool-banner.system{background:var(--sys-bg);color:var(--sys-fg);border-color:var(--sys-line)}
.tool-banner.current_tool{background:var(--cur-bg);color:var(--cur-fg);border-color:var(--cur-line)}
.desc-box{
  background:var(--bg);border:1px solid var(--line);border-radius:10px;
  padding:16px;font-size:20px;line-height:1.5;white-space:pre-wrap;word-break:break-word;
  min-height:92px;margin:12px 0
}
.desc-hidden{color:var(--muted);font-style:italic;font-size:17px}
.desc-meta{margin-top:12px;font-size:17px;color:var(--muted)}
.desc-meta strong{color:var(--fg);font-weight:600}
.metrics-row{
  display:flex;flex-wrap:wrap;gap:16px;align-items:center;justify-content:space-between;
  margin:14px 0;padding:12px 14px;border-radius:10px;
  border:1px solid var(--line);background:var(--bg)
}
.timer-val{font-size:28px;font-weight:700;font-variant-numeric:tabular-nums}
.cand-val{font-size:24px;font-weight:700;font-variant-numeric:tabular-nums}
.status-pill{
  display:inline-block;padding:4px 10px;border-radius:999px;font-size:14px;font-weight:700;
  border:1px solid var(--line)
}
.status-pill.paused{background:var(--warn-bg);color:var(--warn-fg);border-color:var(--warn-line)}
.controls{display:flex;flex-wrap:wrap;gap:10px;margin:14px 0}
button{
  font:inherit;font-size:17px;font-weight:600;min-height:52px;padding:12px 18px;
  border-radius:10px;border:1px solid var(--line);
  background:var(--card);color:var(--fg);cursor:pointer
}
button:disabled{opacity:.42;cursor:not-allowed}
button.primary{background:var(--accent);border-color:var(--accent);color:#fff}
button.ok{background:var(--ok);border-color:var(--ok);color:#fff}
button.warn{background:var(--pause);border-color:var(--pause);color:#fff}
button.danger{background:var(--danger);border-color:var(--danger);color:#fff}
.prices-prompt{
  border:2px solid var(--ok);border-radius:12px;padding:16px;margin:14px 0;background:var(--bg)
}
.prices-prompt.danger{border-color:var(--danger)}
.prices-prompt label{display:block;font-weight:700;margin-bottom:10px;font-size:18px}
.prices-quick{display:flex;flex-wrap:wrap;gap:8px;margin-bottom:12px}
.prices-input-row{display:flex;flex-wrap:wrap;gap:10px;align-items:center}
input[type="number"],textarea{
  font:inherit;font-size:17px;padding:10px 12px;border-radius:10px;
  border:1px solid var(--line);background:var(--card);color:var(--fg)
}
textarea{width:100%;min-height:64px;resize:vertical}
.obs-block{margin-top:14px}
.obs-block label{display:block;font-size:15px;color:var(--muted);margin-bottom:6px}
.footer-bar{
  display:flex;flex-wrap:wrap;gap:10px;align-items:center;
  justify-content:space-between;margin-top:16px
}
.status-col{display:flex;flex-direction:column;gap:4px;align-items:flex-end}
.key-hint{font-size:13px;opacity:.8;margin-left:4px;font-weight:500}
</style></head><body><main>
<header>
  <h1>__HEADING__</h1>
  <span class="muted" id="progress-summary"></span>
</header>
__REHEARSAL_BANNER__
<div id="tab-lock-banner" class="err-banner" style="display:none"></div>
<div id="gap-notice-banner" class="warn-banner" style="display:none"></div>
<div id="import-error-banner" class="err-banner" style="display:none"></div>
<div id="mid-pair-warning" class="warn-banner" style="display:none"></div>
<section id="stage"></section>
<div class="footer-bar">
  <div class="controls">
    <button type="button" id="btn-export">Exportar registro</button>
    <label class="muted">Restaurar registro:
      <input type="file" id="inp-import" accept=".json">
    </label>
  </div>
  <div class="status-col">
    <span class="muted" id="export-status"></span>
    <span class="muted" id="storage-status"></span>
  </div>
</div>
</main>
<script>
const PLAN = __PLAN_DATA__;
const PLAN_SHA256 = __PLAN_SHA256__;
const STORAGE_KEY = __STORAGE_KEY__;
const IS_REHEARSAL = __IS_REHEARSAL__;
const EXPORT_PREFIX = __EXPORT_PREFIX__;
const CLOSED_GAP_THRESHOLD_MS = 60000;
const BOOT_ID = `${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;

function cloneEmptyCurrent(index) {
  return {
    index: index,
    bootId: BOOT_ID,
    events: [],
    observation: ""
  };
}

function createInitialState() {
  return {
    plan_sha256: PLAN_SHA256,
    storageVersion: 0,
    tabLocked: false,
    lockReason: null,
    gapNotice: null,
    importError: null,
    lastExport: null,
    lastAliveEpochMs: null,
    lastAlivePerfMs: null,
    lastAliveBootId: null,
    currentIndex: 0,
    completed: [],
    pendingBreakAfterPair: null,
    current: cloneEmptyCurrent(0)
  };
}

function formatGapReadable(ms) {
  const totalSec = Math.max(0, Math.round(ms / 1000));
  const mins = Math.floor(totalSec / 60);
  const secs = totalSec % 60;
  if (mins >= 60) {
    const hours = Math.floor(mins / 60);
    const remMins = mins % 60;
    return `${hours} h ${remMins} min`;
  }
  if (mins > 0) return `${mins} min ${secs} s`;
  return `${secs} s`;
}

function replayCurrentEvents(current, nowPerf, nowEpoch) {
  const events = (current && Array.isArray(current.events)) ? current.events : [];
  let status = "idle";
  let candidates = 0;
  let pausesCount = 0;
  let pausedMs = 0;
  let activeMs = 0;
  let startPerf = null;
  let startEpoch = null;
  let pauseStartPerf = null;
  let pauseStartEpoch = null;
  let donePendingPerf = null;
  let donePendingEpoch = null;
  let noPricePendingPerf = null;
  let noPricePendingEpoch = null;
  let prevBootId = null;
  let prevPerf = null;
  let prevEpoch = null;

  for (let i = 0; i < events.length; i++) {
    const ev = events[i];
    const evPerf = Number(ev.perf_ms);
    const evEpoch = Number(ev.epoch_ms);
    const sameBoot = (prevBootId === null || ev.boot_id === prevBootId);

    const deltaFromPrev = () => {
      if (prevPerf === null) return 0;
      if (sameBoot && evPerf >= prevPerf) return evPerf - prevPerf;
      return Math.max(0, evEpoch - prevEpoch);
    };

    if (ev.type === "start") {
      status = "running";
      startPerf = evPerf;
      startEpoch = evEpoch;
      prevBootId = ev.boot_id || null;
      prevPerf = evPerf;
      prevEpoch = evEpoch;
      continue;
    }

    if (ev.type === "closed_gap") {
      if (status === "running" && prevPerf !== null) {
        let preGapActive = 0;
        const fromEpoch = Number(ev.gap_from_epoch_ms);
        const fromPerf = Number(ev.gap_from_perf_ms);
        const fromBoot = ev.gap_from_boot_id || null;
        if (
          Number.isFinite(fromPerf) &&
          (prevBootId === null || fromBoot === prevBootId) &&
          fromPerf >= prevPerf
        ) {
          preGapActive = fromPerf - prevPerf;
        } else if (Number.isFinite(fromEpoch)) {
          preGapActive = Math.max(0, fromEpoch - prevEpoch);
        }
        activeMs += preGapActive;
      }
      const gapDelta = Number.isFinite(Number(ev.gap_ms))
        ? Math.max(0, Number(ev.gap_ms))
        : Math.max(0, evEpoch - (prevEpoch !== null ? prevEpoch : evEpoch));
      pausedMs += gapDelta;
      pausesCount += 1;
      status = "running";
      prevBootId = ev.boot_id || prevBootId;
      prevPerf = evPerf;
      prevEpoch = evEpoch;
      continue;
    }

    if (ev.type === "suspended_gap") {
      const gapDelta = Number.isFinite(Number(ev.gap_ms)) ? Math.max(0, Number(ev.gap_ms)) : 0;
      if (status === "running" && prevPerf !== null) {
        if (sameBoot && evPerf >= prevPerf) {
          activeMs += (evPerf - prevPerf);
        } else {
          activeMs += Math.max(0, (evEpoch - prevEpoch) - gapDelta);
        }
      }
      pausedMs += gapDelta;
      pausesCount += 1;
      status = "running";
      prevBootId = ev.boot_id || prevBootId;
      prevPerf = evPerf;
      prevEpoch = evEpoch;
      continue;
    }

    if (status === "running") {
      activeMs += deltaFromPrev();
    } else if (status === "paused") {
      pausedMs += deltaFromPrev();
    }

    if (ev.type === "candidate_add") {
      candidates += 1;
    } else if (ev.type === "candidate_sub") {
      candidates = Math.max(0, candidates - 1);
    } else if (ev.type === "pause") {
      if (status === "running") {
        status = "paused";
        pausesCount += 1;
        pauseStartPerf = evPerf;
        pauseStartEpoch = evEpoch;
      }
    } else if (ev.type === "resume") {
      if (status === "paused") {
        status = "running";
        pauseStartPerf = null;
        pauseStartEpoch = null;
      }
    } else if (ev.type === "done_pending") {
      status = "confirming_prices";
      donePendingPerf = evPerf;
      donePendingEpoch = evEpoch;
      pauseStartPerf = null;
      pauseStartEpoch = null;
    } else if (ev.type === "no_price_pending") {
      status = "confirming_no_price";
      noPricePendingPerf = evPerf;
      noPricePendingEpoch = evEpoch;
      pauseStartPerf = null;
      pauseStartEpoch = null;
    }

    prevBootId = ev.boot_id || prevBootId;
    prevPerf = evPerf;
    prevEpoch = evEpoch;
  }

  let liveActiveMs = activeMs;
  let livePausedMs = pausedMs;
  if (nowPerf !== undefined && nowEpoch !== undefined && prevPerf !== null) {
    const tailDelta = (prevBootId === BOOT_ID && nowPerf >= prevPerf)
      ? (nowPerf - prevPerf)
      : Math.max(0, nowEpoch - prevEpoch);
    if (status === "running") {
      liveActiveMs += tailDelta;
    } else if (status === "paused") {
      livePausedMs += tailDelta;
    }
  }

  return {
    status: status,
    candidates: candidates,
    pausesCount: pausesCount,
    pausedMs: livePausedMs,
    activeMs: liveActiveMs,
    startPerf: startPerf,
    startEpoch: startEpoch,
    pauseStartPerf: pauseStartPerf,
    pauseStartEpoch: pauseStartEpoch,
    donePendingPerf: donePendingPerf,
    donePendingEpoch: donePendingEpoch,
    noPricePendingPerf: noPricePendingPerf,
    noPricePendingEpoch: noPricePendingEpoch
  };
}

function hydrateCurrentSummary(state) {
  const summary = replayCurrentEvents(state.current);
  state.current.status = summary.status;
  state.current.candidates = summary.candidates;
  state.current.pausesCount = summary.pausesCount;
  return summary;
}

function isDescriptionVisible(state) {
  if (state.pendingBreakAfterPair !== null) return false;
  if (state.currentIndex >= PLAN.items.length) return false;
  const summary = replayCurrentEvents(state.current);
  return summary.status !== "idle";
}

function isMidPair(state) {
  return getActiveMidPairNumber(state) !== null;
}

function getActiveMidPairNumber(state) {
  if (state.completed.length >= PLAN.items.length) return null;
  const completedKeys = new Set(state.completed.map(c => `${c.procurement}::${c.item}`));
  const startedCurrent = replayCurrentEvents(state.current).status !== "idle";
  const currentItem = PLAN.items[state.currentIndex] || null;
  const byPair = {};
  for (const it of PLAN.items) {
    if (!byPair[it.pair]) byPair[it.pair] = { total: 0, done: 0, started: false };
    byPair[it.pair].total += 1;
    if (completedKeys.has(`${it.procurement}::${it.item}`)) {
      byPair[it.pair].done += 1;
    } else if (startedCurrent && currentItem && currentItem.pair === it.pair) {
      byPair[it.pair].started = true;
    }
  }
  for (const pairId of Object.keys(byPair)) {
    const info = byPair[pairId];
    if ((info.done > 0 || info.started) && info.done < info.total) {
      return Number(pairId);
    }
  }
  return null;
}

function loadState(nowPerfArg, nowEpochArg) {
  const nowPerf = nowPerfArg !== undefined ? nowPerfArg : performance.now();
  const nowEpoch = nowEpochArg !== undefined ? nowEpochArg : Date.now();
  const initial = createInitialState();
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) {
      hydrateCurrentSummary(initial);
      return initial;
    }
    const parsed = JSON.parse(raw);
    if (!parsed || parsed.plan_sha256 !== PLAN_SHA256) {
      hydrateCurrentSummary(initial);
      return initial;
    }
    const completed = Array.isArray(parsed.completed) ? parsed.completed : [];
    const rawIdx = Number(parsed.currentIndex);
    const idx = Number.isFinite(rawIdx)
      ? Math.max(0, Math.min(PLAN.items.length, rawIdx))
      : completed.length;
    const hasCurrent = parsed.current && parsed.current.index === idx;
    const obsText = (hasCurrent && typeof parsed.current.observation === "string")
      ? parsed.current.observation
      : "";
    const evList = (hasCurrent && Array.isArray(parsed.current.events))
      ? parsed.current.events.map(ev => ({ ...ev }))
      : [];
    const savedGapNotice = (hasCurrent && typeof parsed.current.gapNotice === "string")
      ? parsed.current.gapNotice
      : null;
    const current = hasCurrent
      ? {
          index: idx,
          bootId: parsed.current.bootId || BOOT_ID,
          events: evList,
          observation: obsText,
          gapNotice: savedGapNotice
        }
      : cloneEmptyCurrent(idx);
    const rawAliveEpoch = Number(parsed.last_alive_epoch_ms);
    const rawAlivePerf = Number(parsed.last_alive_perf_ms);
    const loaded = {
      plan_sha256: PLAN_SHA256,
      storageVersion: Number(parsed.version) || 0,
      tabLocked: false,
      lockReason: null,
      gapNotice: savedGapNotice,
      importError: null,
      lastExport: parsed.lastExport || null,
      lastAliveEpochMs: Number.isFinite(rawAliveEpoch) ? rawAliveEpoch : null,
      lastAlivePerfMs: Number.isFinite(rawAlivePerf) ? rawAlivePerf : null,
      lastAliveBootId:
        typeof parsed.last_alive_boot_id === "string" ? parsed.last_alive_boot_id : null,
      currentIndex: idx,
      completed: completed,
      pendingBreakAfterPair: parsed.pendingBreakAfterPair || null,
      current: current
    };

    const preSummary = hydrateCurrentSummary(loaded);
    if (preSummary.status === "running" && loaded.current.events.length > 0) {
      const lastEv = loaded.current.events[loaded.current.events.length - 1];
      const hasAliveBeat =
        loaded.lastAliveEpochMs !== null && loaded.lastAliveEpochMs >= Number(lastEv.epoch_ms);
      const gapFromEpoch = hasAliveBeat ? loaded.lastAliveEpochMs : Number(lastEv.epoch_ms);
      const gapFromPerf =
        (hasAliveBeat && loaded.lastAlivePerfMs !== null)
          ? loaded.lastAlivePerfMs
          : Number(lastEv.perf_ms);
      const gapFromBootId =
        (hasAliveBeat && loaded.lastAliveBootId)
          ? loaded.lastAliveBootId
          : (lastEv.boot_id || null);
      const gapMs = Math.max(0, nowEpoch - gapFromEpoch);
      if (gapMs > CLOSED_GAP_THRESHOLD_MS) {
        loaded.current.events.push({
          type: "closed_gap",
          epoch_ms: nowEpoch,
          perf_ms: nowPerf,
          boot_id: BOOT_ID,
          gap_ms: gapMs,
          gap_from_epoch_ms: gapFromEpoch,
          gap_from_perf_ms: gapFromPerf,
          gap_from_boot_id: gapFromBootId,
          system_locked: true
        });
        loaded.gapNotice =
          `Aviso: página reaberta após ${formatGapReadable(gapMs)} (acima de 60 s); ` +
          "esse intervalo foi registrado como pausa.";
        loaded.current.gapNotice = loaded.gapNotice;
        loaded.lastAliveEpochMs = nowEpoch;
        loaded.lastAlivePerfMs = nowPerf;
        loaded.lastAliveBootId = BOOT_ID;
        hydrateCurrentSummary(loaded);
        saveState(loaded);
        return loaded;
      }
    }

    loaded.lastAliveEpochMs = nowEpoch;
    loaded.lastAlivePerfMs = nowPerf;
    loaded.lastAliveBootId = BOOT_ID;
    hydrateCurrentSummary(loaded);
    return loaded;
  } catch (e) {
    hydrateCurrentSummary(initial);
    return initial;
  }
}

function saveState(state) {
  if (state.tabLocked) {
    return false;
  }
  try {
    const existingRaw = localStorage.getItem(STORAGE_KEY);
    if (existingRaw) {
      const existing = JSON.parse(existingRaw);
      const existingVer = Number(existing && existing.version) || 0;
      if (existingVer !== (Number(state.storageVersion) || 0)) {
        state.tabLocked = true;
        state.lockReason = "Esta sessão foi alterada em outra aba; recarregue";
        const el = document.getElementById("storage-status");
        if (el) el.textContent = state.lockReason;
        return false;
      }
    }
    if (!Number.isFinite(Number(state.lastAliveEpochMs))) {
      state.lastAliveEpochMs = Date.now();
      state.lastAlivePerfMs = performance.now();
      state.lastAliveBootId = BOOT_ID;
    }
    const nextVersion = (Number(state.storageVersion) || 0) + 1;
    localStorage.setItem(STORAGE_KEY, JSON.stringify({
      version: nextVersion,
      plan_sha256: state.plan_sha256,
      lastExport: state.lastExport || null,
      last_alive_epoch_ms: state.lastAliveEpochMs,
      last_alive_perf_ms: state.lastAlivePerfMs,
      last_alive_boot_id: state.lastAliveBootId,
      currentIndex: state.currentIndex,
      completed: state.completed,
      pendingBreakAfterPair: state.pendingBreakAfterPair,
      current: state.current
    }));
    state.storageVersion = nextVersion;
    const el = document.getElementById("storage-status");
    if (el) el.textContent = "Progresso salvo neste navegador.";
    return true;
  } catch (e) {
    const el = document.getElementById("storage-status");
    if (el) el.textContent = "Aviso: falha ao salvar no navegador.";
    return false;
  }
}

function recordHeartbeat(state, nowPerfArg, nowEpochArg) {
  if (!state || state.tabLocked) {
    return { ok: false, locked: true, gapDetected: false };
  }
  const nowPerf = nowPerfArg !== undefined ? Number(nowPerfArg) : performance.now();
  const nowEpoch = nowEpochArg !== undefined ? Number(nowEpochArg) : Date.now();
  const summary = hydrateCurrentSummary(state);

  if (
    summary.status === "running" &&
    state.lastAliveEpochMs !== null &&
    Number.isFinite(Number(state.lastAliveEpochMs)) &&
    state.lastAliveBootId === BOOT_ID &&
    state.lastAlivePerfMs !== null &&
    Number.isFinite(Number(state.lastAlivePerfMs))
  ) {
    const prevEpoch = Number(state.lastAliveEpochMs);
    const prevPerf = Number(state.lastAlivePerfMs);
    const deltaEpoch = Math.max(0, nowEpoch - prevEpoch);
    const deltaPerf = Math.max(0, nowPerf - prevPerf);
    const gapMs = deltaEpoch - deltaPerf;
    if (gapMs > CLOSED_GAP_THRESHOLD_MS) {
      const snap = _snapshotForRollback(state);
      state.current.events.push({
        type: "suspended_gap",
        epoch_ms: nowEpoch,
        perf_ms: nowPerf,
        boot_id: BOOT_ID,
        gap_ms: gapMs,
        delta_epoch_ms: deltaEpoch,
        delta_perf_ms: deltaPerf,
        gap_from_epoch_ms: prevEpoch,
        gap_from_perf_ms: prevPerf,
        gap_from_boot_id: BOOT_ID,
        system_locked: true
      });
      state.gapNotice =
        `Aviso: suspensão de ${formatGapReadable(gapMs)} (acima de 60 s); ` +
        "esse intervalo foi registrado como pausa.";
      state.current.gapNotice = state.gapNotice;
      state.lastAliveEpochMs = nowEpoch;
      state.lastAlivePerfMs = nowPerf;
      state.lastAliveBootId = BOOT_ID;
      hydrateCurrentSummary(state);
      if (!saveState(state)) {
        _restoreRollback(state, snap);
        return { ok: false, locked: Boolean(state.tabLocked), gapDetected: false };
      }
      return { ok: true, locked: false, gapDetected: true, gapMs: gapMs };
    }
  }

  state.lastAliveEpochMs = nowEpoch;
  state.lastAlivePerfMs = nowPerf;
  state.lastAliveBootId = BOOT_ID;
  try {
    const existingRaw = localStorage.getItem(STORAGE_KEY);
    if (existingRaw) {
      const existing = JSON.parse(existingRaw);
      const existingVer = Number(existing && existing.version) || 0;
      if (existingVer !== (Number(state.storageVersion) || 0)) {
        state.tabLocked = true;
        state.lockReason = "Esta sessão foi alterada em outra aba; recarregue";
        return { ok: false, locked: true, gapDetected: false };
      }
      existing.last_alive_epoch_ms = nowEpoch;
      existing.last_alive_perf_ms = nowPerf;
      existing.last_alive_boot_id = BOOT_ID;
      localStorage.setItem(STORAGE_KEY, JSON.stringify(existing));
    }
  } catch (e) {
    // Ignore storage error during periodic heartbeat
  }
  return { ok: true, locked: false, gapDetected: false };
}

function _snapshotForRollback(state) {
  return JSON.stringify({
    currentIndex: state.currentIndex,
    completed: state.completed,
    pendingBreakAfterPair: state.pendingBreakAfterPair,
    current: state.current,
    lastExport: state.lastExport,
    gapNotice: state.gapNotice,
    lastAliveEpochMs: state.lastAliveEpochMs,
    lastAlivePerfMs: state.lastAlivePerfMs,
    lastAliveBootId: state.lastAliveBootId
  });
}

function _restoreRollback(state, snapRaw) {
  const snap = JSON.parse(snapRaw);
  state.currentIndex = snap.currentIndex;
  state.completed = snap.completed;
  state.pendingBreakAfterPair = snap.pendingBreakAfterPair;
  state.current = snap.current;
  state.lastExport = snap.lastExport;
  state.gapNotice = snap.gapNotice;
  state.lastAliveEpochMs = snap.lastAliveEpochMs;
  state.lastAlivePerfMs = snap.lastAlivePerfMs;
  state.lastAliveBootId = snap.lastAliveBootId;
  hydrateCurrentSummary(state);
}

function handleStorageEvent(state, ev) {
  if (!ev || (ev.key !== null && ev.key !== STORAGE_KEY)) return false;
  if (ev.newValue === null) return false;
  try {
    const parsed = JSON.parse(ev.newValue);
    const newVer = Number(parsed && parsed.version) || 0;
    if (newVer !== (Number(state.storageVersion) || 0)) {
      state.tabLocked = true;
      state.lockReason = "Esta sessão foi alterada em outra aba; recarregue";
      return true;
    }
  } catch (e) {
    state.tabLocked = true;
    state.lockReason = "Esta sessão foi alterada em outra aba; recarregue";
    return true;
  }
  return false;
}

function nowStamp(state) {
  const ts = { epoch_ms: Date.now(), perf_ms: performance.now(), boot_id: BOOT_ID };
  if (state) {
    state.lastAliveEpochMs = ts.epoch_ms;
    state.lastAlivePerfMs = ts.perf_ms;
    state.lastAliveBootId = ts.boot_id;
  }
  return ts;
}

function startCurrentItem(state) {
  if (state.tabLocked) return false;
  if (state.pendingBreakAfterPair !== null) return false;
  if (state.currentIndex >= PLAN.items.length) return false;
  const summary = hydrateCurrentSummary(state);
  if (summary.status !== "idle") return false;
  const snap = _snapshotForRollback(state);
  const ts = nowStamp(state);
  state.current.events.push({
    type: "start",
    epoch_ms: ts.epoch_ms,
    perf_ms: ts.perf_ms,
    boot_id: ts.boot_id,
    description_shown_at_ms: ts.epoch_ms,
    description_shown_perf_ms: ts.perf_ms
  });
  hydrateCurrentSummary(state);
  if (!saveState(state)) {
    _restoreRollback(state, snap);
    return false;
  }
  return true;
}

function addCandidate(state, delta) {
  if (state.tabLocked) return false;
  const summary = hydrateCurrentSummary(state);
  if (summary.status !== "running") return false;
  if (delta < 0 && summary.candidates <= 0) return false;
  const snap = _snapshotForRollback(state);
  const ts = nowStamp(state);
  const nextCount = Math.max(0, summary.candidates + (delta >= 0 ? 1 : -1));
  state.current.events.push({
    type: delta >= 0 ? "candidate_add" : "candidate_sub",
    epoch_ms: ts.epoch_ms,
    perf_ms: ts.perf_ms,
    boot_id: ts.boot_id,
    count: nextCount
  });
  hydrateCurrentSummary(state);
  if (!saveState(state)) {
    _restoreRollback(state, snap);
    return false;
  }
  return true;
}

function pauseCurrentItem(state) {
  if (state.tabLocked) return false;
  const summary = hydrateCurrentSummary(state);
  if (summary.status !== "running") return false;
  const snap = _snapshotForRollback(state);
  const ts = nowStamp(state);
  state.current.events.push({
    type: "pause",
    epoch_ms: ts.epoch_ms,
    perf_ms: ts.perf_ms,
    boot_id: ts.boot_id
  });
  hydrateCurrentSummary(state);
  if (!saveState(state)) {
    _restoreRollback(state, snap);
    return false;
  }
  return true;
}

function resumeCurrentItem(state) {
  if (state.tabLocked) return false;
  const summary = hydrateCurrentSummary(state);
  if (summary.status !== "paused") return false;
  const snap = _snapshotForRollback(state);
  const ts = nowStamp(state);
  state.current.events.push({
    type: "resume",
    epoch_ms: ts.epoch_ms,
    perf_ms: ts.perf_ms,
    boot_id: ts.boot_id
  });
  hydrateCurrentSummary(state);
  if (!saveState(state)) {
    _restoreRollback(state, snap);
    return false;
  }
  return true;
}

function beginDonePrompt(state) {
  if (state.tabLocked) return false;
  const summary = hydrateCurrentSummary(state);
  if (summary.status !== "running" && summary.status !== "paused") return false;
  const snap = _snapshotForRollback(state);
  const ts = nowStamp(state);
  state.current.events.push({
    type: "done_pending",
    epoch_ms: ts.epoch_ms,
    perf_ms: ts.perf_ms,
    boot_id: ts.boot_id
  });
  hydrateCurrentSummary(state);
  if (!saveState(state)) {
    _restoreRollback(state, snap);
    return false;
  }
  return true;
}

function beginNoPricePrompt(state) {
  if (state.tabLocked) return false;
  const summary = hydrateCurrentSummary(state);
  if (summary.status !== "running" && summary.status !== "paused") return false;
  const snap = _snapshotForRollback(state);
  const ts = nowStamp(state);
  state.current.events.push({
    type: "no_price_pending",
    epoch_ms: ts.epoch_ms,
    perf_ms: ts.perf_ms,
    boot_id: ts.boot_id
  });
  hydrateCurrentSummary(state);
  if (!saveState(state)) {
    _restoreRollback(state, snap);
    return false;
  }
  return true;
}

function _finalizeCurrentItem(state, outcome, pricesChosen, observation) {
  if (state.tabLocked) return null;
  const planItem = PLAN.items[state.currentIndex];
  const obs = typeof observation === "string" ? observation : (state.current.observation || "");
  const ts = nowStamp(state);

  let refPerf = ts.perf_ms;
  let refEpoch = ts.epoch_ms;
  const preSummary = replayCurrentEvents(state.current);
  if (outcome === "done" && preSummary.donePendingPerf !== null) {
    refPerf = preSummary.donePendingPerf;
    refEpoch = preSummary.donePendingEpoch;
  } else if (outcome === "no_price" && preSummary.noPricePendingPerf !== null) {
    refPerf = preSummary.noPricePendingPerf;
    refEpoch = preSummary.noPricePendingEpoch;
  }

  const finalSummary = replayCurrentEvents(state.current, refPerf, refEpoch);
  const eventsCopy = state.current.events.map(ev => {
    const clean = { ...ev };
    delete clean.boot_id;
    delete clean.gap_from_boot_id;
    return clean;
  });
  eventsCopy.push({
    type: outcome === "done" ? "done" : "no_price",
    epoch_ms: ts.epoch_ms,
    perf_ms: ts.perf_ms,
    prices_chosen: pricesChosen
  });

  const record = {
    procurement: planItem.procurement,
    item: planItem.item,
    condition: planItem.condition,
    block: planItem.block,
    pair: planItem.pair,
    events: eventsCopy,
    active_seconds: Number((finalSummary.activeMs / 1000).toFixed(6)),
    examined_candidates: finalSummary.candidates,
    outcome: outcome,
    prices_chosen: pricesChosen,
    reached_three: pricesChosen >= 3,
    pauses_count: finalSummary.pausesCount,
    paused_seconds: Number((finalSummary.pausedMs / 1000).toFixed(6)),
    observation: obs
  };

  const snap = _snapshotForRollback(state);
  state.completed.push(record);
  const justCompletedPair = planItem.pair;
  const nextIdx = state.currentIndex + 1;
  state.currentIndex = nextIdx;
  state.current = cloneEmptyCurrent(nextIdx);
  state.gapNotice = null;
  if (
    nextIdx < PLAN.items.length &&
    PLAN.items[nextIdx].pair !== justCompletedPair &&
    Array.isArray(PLAN.break_after_pairs) &&
    PLAN.break_after_pairs.includes(justCompletedPair)
  ) {
    state.pendingBreakAfterPair = justCompletedPair;
  }
  hydrateCurrentSummary(state);
  if (!saveState(state)) {
    _restoreRollback(state, snap);
    return null;
  }
  return record;
}

function parseNonNegativeIntInput(rawVal) {
  if (typeof rawVal === "number") {
    return Number.isInteger(rawVal) && rawVal >= 0 ? rawVal : null;
  }
  if (typeof rawVal === "string") {
    const trimmed = rawVal.trim();
    if (!/^\\d+$/.test(trimmed)) return null;
    const parsed = Number(trimmed);
    return Number.isSafeInteger(parsed) && parsed >= 0 ? parsed : null;
  }
  return null;
}

function confirmDone(state, pricesChosenRaw, observation) {
  if (state.tabLocked) return null;
  const summary = hydrateCurrentSummary(state);
  if (summary.status !== "confirming_prices") return null;
  const pricesChosen = parseNonNegativeIntInput(pricesChosenRaw);
  if (pricesChosen === null) return null;
  return _finalizeCurrentItem(state, "done", pricesChosen, observation);
}

function confirmNoPrice(state, observation) {
  if (state.tabLocked) return null;
  const summary = hydrateCurrentSummary(state);
  if (summary.status !== "confirming_no_price") return null;
  return _finalizeCurrentItem(state, "no_price", 0, observation);
}

function undoLastEvent(state) {
  if (state.tabLocked) return false;
  if (state.pendingBreakAfterPair !== null) return false;
  if (!state.current || !Array.isArray(state.current.events) || state.current.events.length === 0) {
    return false;
  }
  const top = state.current.events[state.current.events.length - 1];
  if (top && (top.type === "closed_gap" || top.type === "suspended_gap" || top.system_locked)) {
    return false;
  }
  const snap = _snapshotForRollback(state);
  nowStamp(state);
  state.current.events.pop();
  hydrateCurrentSummary(state);
  if (!saveState(state)) {
    _restoreRollback(state, snap);
    return false;
  }
  return true;
}

function continueAfterBreak(state) {
  if (state.tabLocked) return false;
  if (state.pendingBreakAfterPair === null) return false;
  const snap = _snapshotForRollback(state);
  state.pendingBreakAfterPair = null;
  hydrateCurrentSummary(state);
  if (!saveState(state)) {
    _restoreRollback(state, snap);
    return false;
  }
  return true;
}

function handleKeydown(state, ev) {
  if (!ev || state.tabLocked) return false;
  const tag = (ev.target && ev.target.tagName) || "";
  if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return false;
  if (ev.metaKey || ev.ctrlKey || ev.altKey || ev.repeat) return false;

  const key = String(ev.key || "");
  if (key === "+" || key === "=") {
    return addCandidate(state, 1);
  }
  if (key === "-" || key === "_") {
    return addCandidate(state, -1);
  }
  if (key.toLowerCase() === "p") {
    const s = replayCurrentEvents(state.current).status;
    if (s === "running") return pauseCurrentItem(state);
    if (s === "paused") return resumeCurrentItem(state);
  }
  return false;
}

function _pad2(n) {
  return String(n).padStart(2, "0");
}

function formatExportFilename(dateArg) {
  const d = dateArg instanceof Date ? dateArg : new Date();
  const y = d.getFullYear();
  const m = _pad2(d.getMonth() + 1);
  const day = _pad2(d.getDate());
  const hh = _pad2(d.getHours());
  const mm = _pad2(d.getMinutes());
  return `${EXPORT_PREFIX}-${y}${m}${day}-${hh}${mm}.json`;
}

function buildExportPayload(state, dateArg) {
  const d = dateArg instanceof Date ? dateArg : new Date();
  return {
    plan_sha256: PLAN_SHA256,
    exported_at: d.toISOString(),
    rehearsal: IS_REHEARSAL,
    items: state.completed
  };
}

function recordExport(state, dateArg) {
  const d = dateArg instanceof Date ? dateArg : new Date();
  const payload = buildExportPayload(state, d);
  const hhmm = `${_pad2(d.getHours())}:${_pad2(d.getMinutes())}`;
  state.lastExport = {
    hhmm: hhmm,
    count: state.completed.length,
    exported_at: payload.exported_at
  };
  if (!state.tabLocked) {
    saveState(state);
  }
  return payload;
}

function hasUnexportedItems(state) {
  const exportedCount = state.lastExport ? (Number(state.lastExport.count) || 0) : 0;
  return state.completed.length > exportedCount;
}

function importExportPayload(state, rawText) {
  if (state.tabLocked) {
    return { ok: false, error: state.lockReason || "Aba bloqueada; recarregue." };
  }
  const curSummary = replayCurrentEvents(state.current);
  const hasCurEvents = Boolean(
    state.current && Array.isArray(state.current.events) && state.current.events.length > 0
  );
  if (curSummary.status !== "idle" || hasCurEvents) {
    const err = "Erro ao restaurar: conclua ou desfaça o item em andamento antes de restaurar.";
    state.importError = err;
    return { ok: false, error: err };
  }
  let parsed;
  try {
    parsed = JSON.parse(rawText);
  } catch (e) {
    const err = "Erro ao restaurar: arquivo inválido (não é um JSON válido).";
    state.importError = err;
    return { ok: false, error: err };
  }

  if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
    const err = "Erro ao restaurar: o arquivo JSON deve conter um objeto de registro.";
    state.importError = err;
    return { ok: false, error: err };
  }

  if (parsed.plan_sha256 !== PLAN_SHA256) {
    const err = "Erro ao restaurar: arquivo pertence a outro plano (plan_sha256 incompatível).";
    state.importError = err;
    return { ok: false, error: err };
  }

  if (typeof parsed.rehearsal !== "boolean" || parsed.rehearsal !== IS_REHEARSAL) {
    const err = IS_REHEARSAL
      ? "Erro ao restaurar: arquivo da sessão real não pode ser restaurado na página de ENSAIO."
      : "Erro ao restaurar: arquivo de ENSAIO não pode ser restaurado na sessão real.";
    state.importError = err;
    return { ok: false, error: err };
  }

  if (!Array.isArray(parsed.items)) {
    const err = "Erro ao restaurar: lista 'items' ausente no arquivo.";
    state.importError = err;
    return { ok: false, error: err };
  }

  const planKeys = new Map();
  for (let i = 0; i < PLAN.items.length; i++) {
    const it = PLAN.items[i];
    planKeys.set(`${it.procurement}::${it.item}`, i);
  }

  const importedByKey = new Map();
  for (let idx = 0; idx < parsed.items.length; idx++) {
    const row = parsed.items[idx];
    if (!row || typeof row !== "object") {
      const err = `Erro ao restaurar: item ${idx + 1} malformado.`;
      state.importError = err;
      return { ok: false, error: err };
    }
    const key = `${row.procurement}::${row.item}`;
    if (!planKeys.has(key)) {
      const err = `Erro ao restaurar: item ${key} não pertence ao plano desta sessão.`;
      state.importError = err;
      return { ok: false, error: err };
    }
    if (importedByKey.has(key)) {
      const err = `Erro ao restaurar: item duplicado no arquivo (${key}).`;
      state.importError = err;
      return { ok: false, error: err };
    }
    importedByKey.set(key, row);
  }

  const completed = [];
  let firstMissingIdx = null;
  for (let i = 0; i < PLAN.items.length; i++) {
    const it = PLAN.items[i];
    const key = `${it.procurement}::${it.item}`;
    if (importedByKey.has(key)) {
      if (firstMissingIdx !== null) {
        const missingItem = PLAN.items[firstMissingIdx];
        const err =
          `Erro ao restaurar: o registro possui lacuna — falta a posição ${firstMissingIdx + 1} ` +
          `(${missingItem.procurement} / ${missingItem.item}).`;
        state.importError = err;
        return { ok: false, error: err };
      }
      completed.push(importedByKey.get(key));
    } else if (firstMissingIdx === null) {
      firstMissingIdx = i;
    }
  }

  if (completed.length < state.completed.length) {
    const err =
      `Erro ao restaurar: o arquivo possui ${completed.length} itens, menos do que o progresso ` +
      `atual (${state.completed.length}). Progresso mais novo não pode ser substituído.`;
    state.importError = err;
    return { ok: false, error: err };
  }

  const snap = _snapshotForRollback(state);
  state.currentIndex = completed.length;
  state.completed = completed;
  state.pendingBreakAfterPair = null;
  state.current = cloneEmptyCurrent(completed.length);
  state.gapNotice = null;
  state.importError = null;
  hydrateCurrentSummary(state);
  if (!saveState(state)) {
    _restoreRollback(state, snap);
    return { ok: false, error: state.lockReason || "Falha ao salvar restauração." };
  }
  return { ok: true, itemsCount: completed.length };
}

globalThis.__TIMING_ENGINE__ = {
  createInitialState,
  loadState,
  saveState,
  replayCurrentEvents,
  isDescriptionVisible,
  isMidPair,
  getActiveMidPairNumber,
  startCurrentItem,
  addCandidate,
  pauseCurrentItem,
  resumeCurrentItem,
  beginDonePrompt,
  confirmDone,
  beginNoPricePrompt,
  confirmNoPrice,
  undoLastEvent,
  continueAfterBreak,
  handleKeydown,
  handleStorageEvent,
  recordHeartbeat,
  stopTimers: () => {
    if (typeof stopHeartbeatLoop === "function") stopHeartbeatLoop();
    if (typeof tickHandle !== "undefined" && tickHandle !== null) {
      clearInterval(tickHandle);
      tickHandle = null;
    }
  },
  formatExportFilename,
  recordExport,
  hasUnexportedItems,
  importExportPayload,
  buildExportPayload
};

function formatDuration(ms) {
  const totalTenths = Math.max(0, Math.floor(ms / 100));
  const tenths = totalTenths % 10;
  const totalSec = Math.floor(totalTenths / 10);
  const mins = Math.floor(totalSec / 60);
  const secs = totalSec % 60;
  return `${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}.${tenths}`;
}

let appState = loadState();
let tickHandle = null;
let heartbeatHandle = null;

function stopHeartbeatLoop() {
  if (heartbeatHandle !== null) {
    clearInterval(heartbeatHandle);
    heartbeatHandle = null;
  }
}

function runHeartbeatAndSyncUI() {
  const res = recordHeartbeat(appState);
  if (res.locked || res.gapDetected) {
    if (res.locked) stopHeartbeatLoop();
    render();
  }
}

function updateLiveTimers() {
  const timerEl = document.getElementById("live-timer");
  const pauseEl = document.getElementById("live-paused");
  if (!timerEl) return;
  const s = replayCurrentEvents(appState.current, performance.now(), Date.now());
  timerEl.textContent = formatDuration(s.activeMs);
  if (pauseEl) {
    pauseEl.textContent = formatDuration(s.pausedMs);
  }
}

function updateBanners() {
  const lockEl = document.getElementById("tab-lock-banner");
  if (lockEl) {
    if (appState.tabLocked && appState.lockReason) {
      lockEl.style.display = "block";
      lockEl.textContent = appState.lockReason;
    } else {
      lockEl.style.display = "none";
      lockEl.textContent = "";
    }
  }

  const gapEl = document.getElementById("gap-notice-banner");
  if (gapEl) {
    if (appState.gapNotice) {
      gapEl.style.display = "block";
      gapEl.textContent = appState.gapNotice;
    } else {
      gapEl.style.display = "none";
      gapEl.textContent = "";
    }
  }

  const impErrEl = document.getElementById("import-error-banner");
  if (impErrEl) {
    if (appState.importError) {
      impErrEl.style.display = "block";
      impErrEl.textContent = appState.importError;
    } else {
      impErrEl.style.display = "none";
      impErrEl.textContent = "";
    }
  }

  const warnEl = document.getElementById("mid-pair-warning");
  if (warnEl) {
    const pairNum = getActiveMidPairNumber(appState);
    if (pairNum !== null) {
      warnEl.style.display = "block";
      warnEl.textContent =
        `Aviso: par ${pairNum} em andamento. ` +
        "Um par não deve ser dividido entre dias — conclua o par antes de encerrar.";
    } else {
      warnEl.style.display = "none";
      warnEl.textContent = "";
    }
  }

  const expStatusEl = document.getElementById("export-status");
  if (expStatusEl) {
    if (appState.lastExport) {
      expStatusEl.textContent =
        `último export às ${appState.lastExport.hhmm}, ${appState.lastExport.count} itens`;
    } else {
      expStatusEl.textContent = "Nenhum export realizado nesta sessão.";
    }
  }
}

function makeMetricBox(label, id, initialText, cls) {
  const wrap = document.createElement("div");
  const lbl = document.createElement("div");
  lbl.className = "muted";
  lbl.textContent = label;
  const val = document.createElement("div");
  val.className = cls;
  val.id = id;
  val.textContent = initialText;
  wrap.appendChild(lbl);
  wrap.appendChild(val);
  return wrap;
}

function render() {
  const stage = document.getElementById("stage");
  const prog = document.getElementById("progress-summary");
  if (!stage || !prog) return;

  prog.textContent = `${appState.completed.length} de ${PLAN.items.length} itens concluídos`;
  updateBanners();
  stage.innerHTML = "";

  const impInput = document.getElementById("inp-import");
  if (impInput) impInput.disabled = Boolean(appState.tabLocked);
  const expBtnEl = document.getElementById("btn-export");
  if (expBtnEl) expBtnEl.disabled = Boolean(appState.tabLocked);
  if (appState.tabLocked) stopHeartbeatLoop();

  if (tickHandle !== null) {
    clearInterval(tickHandle);
    tickHandle = null;
  }

  if (appState.pendingBreakAfterPair !== null) {
    const br = document.createElement("div");
    br.className = "break-card";
    const h2 = document.createElement("h2");
    h2.textContent = "Hora da pausa";
    const p = document.createElement("p");
    p.textContent =
      `Par ${appState.pendingBreakAfterPair} concluído (pausa programada a cada 2 pares). ` +
      "Faça uma pausa antes de seguir para o próximo par.";
    br.appendChild(h2);
    br.appendChild(p);
    if (hasUnexportedItems(appState)) {
      const rem = document.createElement("div");
      rem.className = "warn-banner";
      rem.textContent =
        "Lembrete: há itens concluídos desde o último export. " +
        "Exporte o registro antes de interromper para a pausa.";
      br.appendChild(rem);
    }
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "primary";
    btn.id = "btn-break-continue";
    btn.disabled = Boolean(appState.tabLocked);
    btn.textContent = "Continuar após a pausa";
    btn.onclick = () => {
      continueAfterBreak(appState);
      render();
    };
    br.appendChild(btn);
    stage.appendChild(br);
    return;
  }

  if (appState.currentIndex >= PLAN.items.length) {
    const doneCard = document.createElement("div");
    doneCard.className = "card";
    const h2 = document.createElement("h2");
    h2.textContent = "Sessão concluída";
    const p = document.createElement("p");
    p.textContent =
      `Todos os ${PLAN.items.length} itens do plano foram registrados. ` +
      'Clique em "Exportar registro" abaixo para baixar o arquivo JSON.';
    doneCard.appendChild(h2);
    doneCard.appendChild(p);
    if (hasUnexportedItems(appState)) {
      const rem = document.createElement("div");
      rem.className = "warn-banner";
      rem.textContent =
        "Lembrete: existem itens concluídos ainda não exportados. " +
        'Clique em "Exportar registro" antes de fechar a página.';
      doneCard.appendChild(rem);
    }
    stage.appendChild(doneCard);
    return;
  }

  const item = PLAN.items[appState.currentIndex];
  const summary = replayCurrentEvents(appState.current, performance.now(), Date.now());
  const status = summary.status;
  const locked = Boolean(appState.tabLocked);

  const card = document.createElement("div");
  card.className = "card";

  const posEl = document.createElement("div");
  posEl.className = "pos";
  posEl.textContent =
    `item ${item.index} de ${PLAN.items.length}, bloco ${item.block}, par ${item.pair}`;
  card.appendChild(posEl);

  const procEl = document.createElement("div");
  procEl.className = "proc";
  procEl.textContent = `Processo: ${item.procurement} · Item ${item.item}`;
  card.appendChild(procEl);

  const toolEl = document.createElement("div");
  toolEl.className = `tool-banner ${item.condition}`;
  const toolLabel = item.condition === "system" ? "Sistema" : "banco de preços";
  const prefixSpan = document.createElement("span");
  prefixSpan.textContent = "Pesquisar no: ";
  const strongTool = document.createElement("strong");
  strongTool.textContent = toolLabel;
  toolEl.appendChild(prefixSpan);
  toolEl.appendChild(strongTool);
  card.appendChild(toolEl);

  const descBox = document.createElement("div");
  descBox.className = "desc-box";
  if (status === "idle") {
    const hiddenSpan = document.createElement("span");
    hiddenSpan.className = "desc-hidden";
    hiddenSpan.textContent = "Descrição oculta até clicar em Iniciar.";
    descBox.appendChild(hiddenSpan);
  } else {
    const descText = document.createElement("div");
    descText.textContent = item.description;
    descBox.appendChild(descText);
    if (item.unit !== undefined || item.quantity !== undefined) {
      const metaEl = document.createElement("div");
      metaEl.className = "desc-meta";
      if (item.unit !== undefined) {
        metaEl.appendChild(document.createTextNode("Unidade: "));
        const unitVal = document.createElement("strong");
        unitVal.textContent = String(item.unit);
        metaEl.appendChild(unitVal);
      }
      if (item.quantity !== undefined) {
        if (item.unit !== undefined) metaEl.appendChild(document.createTextNode(" · "));
        metaEl.appendChild(document.createTextNode("Quantidade: "));
        const qtyVal = document.createElement("strong");
        qtyVal.textContent = String(item.quantity);
        metaEl.appendChild(qtyVal);
      }
      descBox.appendChild(metaEl);
    }
  }
  card.appendChild(descBox);

  const metricsRow = document.createElement("div");
  metricsRow.className = "metrics-row";
  metricsRow.appendChild(
    makeMetricBox("Tempo ativo", "live-timer", formatDuration(summary.activeMs), "timer-val")
  );
  metricsRow.appendChild(
    makeMetricBox(
      `Tempo pausado (${summary.pausesCount})`,
      "live-paused",
      formatDuration(summary.pausedMs),
      "cand-val"
    )
  );
  metricsRow.appendChild(
    makeMetricBox("Candidatos examinados", "cand-count", String(summary.candidates), "cand-val")
  );

  const statusPill = document.createElement("span");
  statusPill.className = `status-pill${status === "paused" ? " paused" : ""}`;
  const statusLabels = {
    idle: "Aguardando início",
    running: "Cronômetro ativo",
    paused: "Em pausa",
    confirming_prices: "Informar preços escolhidos",
    confirming_no_price: "Confirmar sem preço"
  };
  statusPill.textContent = statusLabels[status] || status;
  metricsRow.appendChild(statusPill);
  card.appendChild(metricsRow);

  const controls = document.createElement("div");
  controls.className = "controls";

  const mkBtn = (id, label, hint, cls, disabled, onClick) => {
    const b = document.createElement("button");
    b.type = "button";
    b.id = id;
    if (cls) b.className = cls;
    b.disabled = Boolean(locked || disabled);
    b.appendChild(document.createTextNode(label));
    if (hint) {
      const sp = document.createElement("span");
      sp.className = "key-hint";
      sp.textContent = `[${hint}]`;
      b.appendChild(sp);
    }
    b.onclick = onClick;
    return b;
  };

  if (status === "idle") {
    controls.appendChild(mkBtn("btn-start", "Iniciar", "", "primary", false, () => {
      startCurrentItem(appState);
      render();
    }));
  }

  controls.appendChild(mkBtn("btn-cand-add", "Candidato +1", "+", "", status !== "running", () => {
    addCandidate(appState, 1);
    render();
  }));

  const canSub = status === "running" && summary.candidates > 0;
  controls.appendChild(
    mkBtn("btn-cand-sub", "Candidato −1", "-", "", !canSub, () => {
      addCandidate(appState, -1);
      render();
    })
  );

  if (status === "paused") {
    controls.appendChild(mkBtn("btn-resume", "Retomar", "P", "warn", false, () => {
      resumeCurrentItem(appState);
      render();
    }));
  } else {
    controls.appendChild(mkBtn("btn-pause", "Pausar", "P", "warn", status !== "running", () => {
      pauseCurrentItem(appState);
      render();
    }));
  }

  const canFinish = status === "running" || status === "paused";
  controls.appendChild(
    mkBtn("btn-done", "Pronto", "", "ok", !canFinish, () => {
      beginDonePrompt(appState);
      render();
    })
  );

  controls.appendChild(
    mkBtn("btn-no-price", "Sem preço", "", "danger", !canFinish, () => {
      beginNoPricePrompt(appState);
      render();
    })
  );

  const lastEv = (appState.current.events && appState.current.events.length > 0)
    ? appState.current.events[appState.current.events.length - 1]
    : null;
  const canUndo = Boolean(
    lastEv &&
    lastEv.type !== "closed_gap" &&
    lastEv.type !== "suspended_gap" &&
    !lastEv.system_locked
  );
  controls.appendChild(
    mkBtn("btn-undo", "Desfazer último evento", "", "", !canUndo, () => {
      undoLastEvent(appState);
      render();
    })
  );

  card.appendChild(controls);

  if (status === "confirming_prices") {
    const promptBox = document.createElement("div");
    promptBox.className = "prices-prompt";
    const lbl = document.createElement("label");
    lbl.setAttribute("for", "prices-input");
    lbl.textContent = "Quantos preços ela escolheu? (inteiro ≥ 0)";
    promptBox.appendChild(lbl);

    const inRow = document.createElement("div");
    inRow.className = "prices-input-row";
    const numIn = document.createElement("input");
    numIn.type = "number";
    numIn.id = "prices-input";
    numIn.min = "0";
    numIn.step = "1";
    numIn.value = "";
    numIn.placeholder = "0 ou mais";
    numIn.disabled = locked;

    const errNote = document.createElement("div");
    errNote.className = "muted";
    errNote.style.color = "var(--danger)";
    errNote.style.marginTop = "8px";

    const quickRow = document.createElement("div");
    quickRow.className = "prices-quick";
    for (let n = 0; n <= 5; n++) {
      const qb = document.createElement("button");
      qb.type = "button";
      qb.disabled = locked;
      qb.textContent = String(n);
      qb.onclick = () => {
        numIn.value = String(n);
        errNote.textContent = "";
      };
      quickRow.appendChild(qb);
    }
    promptBox.appendChild(quickRow);

    const confirmBtn = document.createElement("button");
    confirmBtn.type = "button";
    confirmBtn.id = "btn-confirm-prices";
    confirmBtn.className = "ok";
    confirmBtn.disabled = locked;
    confirmBtn.textContent = "Confirmar preços";
    confirmBtn.onclick = () => {
      const rec = confirmDone(appState, numIn.value, appState.current.observation);
      if (!rec) {
        if (!appState.tabLocked) {
          errNote.textContent = "Informe um número inteiro ≥ 0 antes de confirmar.";
        }
        if (appState.tabLocked) render();
        return;
      }
      render();
    };
    const cancelBtn = document.createElement("button");
    cancelBtn.type = "button";
    cancelBtn.id = "btn-cancel-prices";
    cancelBtn.disabled = locked;
    cancelBtn.textContent = "Cancelar";
    cancelBtn.onclick = () => {
      undoLastEvent(appState);
      render();
    };
    inRow.appendChild(numIn);
    inRow.appendChild(confirmBtn);
    inRow.appendChild(cancelBtn);
    promptBox.appendChild(inRow);
    promptBox.appendChild(errNote);
    card.appendChild(promptBox);
  }

  if (status === "confirming_no_price") {
    const promptBox = document.createElement("div");
    promptBox.className = "prices-prompt danger";
    const lbl = document.createElement("label");
    lbl.textContent = "Confirmar que não encontrou preço utilizável para este item?";
    promptBox.appendChild(lbl);

    const btnRow = document.createElement("div");
    btnRow.className = "controls";
    const confirmBtn = document.createElement("button");
    confirmBtn.type = "button";
    confirmBtn.id = "btn-confirm-no-price";
    confirmBtn.className = "danger";
    confirmBtn.disabled = locked;
    confirmBtn.textContent = "Confirmar sem preço";
    confirmBtn.onclick = () => {
      confirmNoPrice(appState, appState.current.observation);
      render();
    };
    const cancelBtn = document.createElement("button");
    cancelBtn.type = "button";
    cancelBtn.id = "btn-cancel-no-price";
    cancelBtn.disabled = locked;
    cancelBtn.textContent = "Cancelar";
    cancelBtn.onclick = () => {
      undoLastEvent(appState);
      render();
    };
    btnRow.appendChild(confirmBtn);
    btnRow.appendChild(cancelBtn);
    promptBox.appendChild(btnRow);
    card.appendChild(promptBox);
  }

  const obsBlock = document.createElement("div");
  obsBlock.className = "obs-block";
  const obsLbl = document.createElement("label");
  obsLbl.setAttribute("for", "obs-input");
  obsLbl.textContent = "Observação do item (opcional):";
  const obsIn = document.createElement("textarea");
  obsIn.id = "obs-input";
  obsIn.placeholder = "Observação (opcional)";
  obsIn.value = appState.current.observation || "";
  obsIn.disabled = locked;
  const syncObs = () => {
    appState.current.observation = obsIn.value;
    if (!saveState(appState)) render();
  };
  obsIn.oninput = syncObs;
  obsIn.onchange = syncObs;
  obsBlock.appendChild(obsLbl);
  obsBlock.appendChild(obsIn);
  card.appendChild(obsBlock);

  stage.appendChild(card);

  if (status === "running" || status === "paused") {
    tickHandle = setInterval(updateLiveTimers, 100);
  }
}

document.addEventListener("keydown", ev => {
  if (handleKeydown(appState, ev)) render();
});

window.addEventListener("storage", ev => {
  if (handleStorageEvent(appState, ev)) render();
});

const expBtn = document.getElementById("btn-export");
if (expBtn) {
  expBtn.onclick = () => {
    if (appState.tabLocked) return;
    const now = new Date();
    const payload = recordExport(appState, now);
    updateBanners();
    const blob = new Blob([JSON.stringify(payload, null, 2)], { type: "application/json" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = formatExportFilename(now);
    a.click();
    render();
  };
}

const impInput = document.getElementById("inp-import");
if (impInput) {
  impInput.onchange = ev => {
    const f = ev.target.files && ev.target.files[0];
    if (!f) return;
    f.text().then(txt => {
      importExportPayload(appState, txt);
      impInput.value = "";
      render();
    });
  };
}

window.addEventListener("beforeunload", ev => {
  if (isMidPair(appState)) {
    ev.preventDefault();
    ev.returnValue = "";
  }
});

if (
  typeof document !== "undefined" &&
  document.getElementById("stage") &&
  document.getElementById("progress-summary")
) {
  heartbeatHandle = setInterval(runHeartbeatAndSyncUI, 5000);
  window.addEventListener("pagehide", runHeartbeatAndSyncUI);
  document.addEventListener("visibilitychange", runHeartbeatAndSyncUI);
}

render();
</script></body></html>
"""


def default_plan_output_path(input_path: Path, *, rehearsal: bool = False) -> Path:
    name = "plano-ensaio.json" if rehearsal else "plano.json"
    return input_path.parent / name


def default_html_output_path(input_path: Path, *, rehearsal: bool = False) -> Path:
    name = "sessao-ensaio.html" if rehearsal else "sessao.html"
    return input_path.parent / name


def _load_and_validate_existing_plan(plan_path: Path) -> dict[str, Any]:
    """Load and verify an existing session or weekend day plan JSON."""
    if not plan_path.is_file():
        raise ValueError(f"Plan JSON file does not exist: {plan_path}")
    try:
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"Invalid plan JSON file: {plan_path}") from exc

    if not isinstance(plan, dict) or not isinstance(plan.get("items"), list) or not plan["items"]:
        raise ValueError(f"Plan JSON missing non-empty 'items': {plan_path}")

    plan_sha256 = plan.get("plan_sha256")
    if not isinstance(plan_sha256, str) or not plan_sha256.strip():
        raise ValueError(f"Plan JSON missing 'plan_sha256': {plan_path}")
    expected_sha = compute_plan_sha256(plan)
    if plan_sha256 != expected_sha:
        raise ValueError(
            f"Plan file {plan_path.name} failed plan_sha256 integrity check "
            f"(stored={plan_sha256}, computed={expected_sha})"
        )

    if not isinstance(plan.get("rehearsal"), bool):
        raise ValueError(f"Plan JSON missing boolean 'rehearsal': {plan_path}")

    weekend_day = plan.get("weekend_day")
    if weekend_day is not None and weekend_day not in ("saturday", "sunday"):
        raise ValueError(f"Plan JSON has invalid 'weekend_day': {weekend_day!r}")

    for idx, entry in enumerate(plan["items"]):
        if not isinstance(entry, dict):
            raise ValueError(f"Malformed item {idx} in plan: {plan_path}")
        for field in ("procurement", "item", "description"):
            val = entry.get(field)
            if not isinstance(val, str) or not val.strip():
                raise ValueError(f"Plan item {idx} missing non-empty string {field!r}")
        if entry.get("condition") not in VALID_CONDITIONS:
            raise ValueError(f"Plan item {idx} has invalid condition: {entry.get('condition')!r}")
        for int_field in ("index", "block", "pair"):
            val = entry.get(int_field)
            if isinstance(val, bool) or not isinstance(val, int) or val < 1:
                raise ValueError(f"Plan item {idx} has invalid {int_field!r}: {val!r}")

    return plan


def _render_timing_page_html(
    *,
    plan: Mapping[str, Any],
    plan_sha256: str,
    title: str,
    heading: str,
    rehearsal_banner: str,
    storage_key: str,
    export_prefix: str,
    rehearsal: bool,
) -> str:
    replacements = {
        "__TITLE__": html.escape(title),
        "__HEADING__": html.escape(heading),
        "__REHEARSAL_BANNER__": rehearsal_banner,
        "__PLAN_DATA__": _json_for_html_script(plan),
        "__PLAN_SHA256__": _json_for_html_script(plan_sha256),
        "__STORAGE_KEY__": _json_for_html_script(storage_key),
        "__IS_REHEARSAL__": "true" if rehearsal else "false",
        "__EXPORT_PREFIX__": _json_for_html_script(export_prefix),
    }
    pattern = re.compile("|".join(re.escape(k) for k in replacements))
    return pattern.sub(lambda m: replacements[m.group(0)], _HTML_TEMPLATE)


def build_timing_session_page(
    *,
    input_path: Path | str | None = None,
    plan_path: Path | str | None = None,
    plan_output_path: Path | str | None = None,
    output_path: Path | str | None = None,
    seed: int = 42,
    rehearsal: bool = False,
    pair_order: str = DEFAULT_PAIR_ORDER,
) -> dict[str, Any]:
    """Generate or load a session plan JSON, then build the offline HTML stopwatch page."""
    if input_path is not None and plan_path is not None:
        raise ValueError("Pass either input_path or plan_path, not both.")
    if input_path is None and plan_path is None:
        raise ValueError("Either input_path or plan_path is required.")

    if plan_path is not None:
        p_path = Path(plan_path)
        plan = _load_and_validate_existing_plan(p_path)
        plan_rehearsal = bool(plan["rehearsal"])
        if plan_rehearsal and not rehearsal:
            raise ValueError(
                f"Plan {p_path.name} is marked rehearsal=true; pass rehearsal=True / --rehearsal."
            )
        effective_rehearsal = bool(rehearsal) or plan_rehearsal
        if effective_rehearsal and not plan_rehearsal:
            render_plan = {k: v for k, v in plan.items() if k != "plan_sha256"}
            render_plan["rehearsal"] = True
            render_plan["plan_sha256"] = compute_plan_sha256(render_plan)
        else:
            render_plan = dict(plan)

        weekend_day = render_plan.get("weekend_day")
        if weekend_day == "saturday":
            day_slug = "sabado"
            day_label = "Sábado"
        elif weekend_day == "sunday":
            day_slug = "domingo"
            day_label = "Domingo"
        else:
            day_slug = None
            day_label = None

        if output_path is not None:
            out_html = Path(output_path)
        elif day_slug is not None:
            out_html = p_path.parent / (
                f"sessao-{day_slug}-ensaio.html"
                if effective_rehearsal
                else f"sessao-{day_slug}.html"
            )
        else:
            out_html = p_path.parent / (
                "sessao-ensaio.html" if effective_rehearsal else "sessao.html"
            )

        write_plan = False
        if plan_output_path is not None:
            out_plan = Path(plan_output_path)
            if out_plan.resolve() == p_path.resolve() and effective_rehearsal != plan_rehearsal:
                raise ValueError(
                    "Refusing to overwrite original plan file when building a rehearsal page."
                )
            write_plan = out_plan.resolve() != p_path.resolve()
        elif effective_rehearsal and not plan_rehearsal:
            out_plan = out_html.parent / f"{p_path.stem}-ensaio.json"
            write_plan = True
        else:
            out_plan = p_path

        validate_repo_output_privacy(out_html, label="timing session page")
        if write_plan:
            validate_repo_output_privacy(out_plan, label="timing session plan")
            atomic_write_json(out_plan, render_plan)

        plan_sha256 = str(render_plan["plan_sha256"])
        if day_slug is not None and day_label is not None:
            mode_tag = f"{day_slug}-ensaio" if effective_rehearsal else day_slug
            storage_key = f"timing-session-{mode_tag}-{plan_sha256[:12]}"
            export_prefix = (
                f"sessao-tempo-{day_slug}-ensaio"
                if effective_rehearsal
                else f"sessao-tempo-{day_slug}"
            )
            title = (
                f"Sessão de Tempo — {day_label} — ENSAIO"
                if effective_rehearsal
                else f"Sessão de Tempo — {day_label}"
            )
            heading = (
                f"Sessão de tempo — {day_label} (ENSAIO)"
                if effective_rehearsal
                else f"Sessão de tempo — {day_label}"
            )
            rehearsal_banner = (
                '<div class="rehearsal-banner">ENSAIO (treino — não usar para análise)</div>'
                if effective_rehearsal
                else ""
            )
        else:
            mode_tag = "ensaio" if effective_rehearsal else "r3"
            storage_key = f"timing-session-{mode_tag}-{plan_sha256[:12]}"
            export_prefix = "sessao-tempo-ensaio" if effective_rehearsal else "sessao-tempo-r3"
            title = "Sessão de Tempo R3 — ENSAIO" if effective_rehearsal else "Sessão de Tempo R3"
            heading = "Sessão de tempo R3 (ENSAIO)" if effective_rehearsal else "Sessão de tempo R3"
            rehearsal_banner = (
                '<div class="rehearsal-banner">ENSAIO (treino — não usar para análise R3)</div>'
                if effective_rehearsal
                else ""
            )

        rendered = _render_timing_page_html(
            plan=render_plan,
            plan_sha256=plan_sha256,
            title=title,
            heading=heading,
            rehearsal_banner=rehearsal_banner,
            storage_key=storage_key,
            export_prefix=export_prefix,
            rehearsal=effective_rehearsal,
        )
        out_html.parent.mkdir(parents=True, exist_ok=True)
        tmp_html = Path(f"{out_html}.tmp")
        tmp_html.write_text(rendered, encoding="utf-8")
        os.replace(tmp_html, out_html)

        return {
            "plan_output_path": str(out_plan),
            "output_path": str(out_html),
            "seed": int(render_plan["seed"]),
            "rehearsal": effective_rehearsal,
            "weekend_day": weekend_day,
            "pair_order": render_plan.get("pair_order", DEFAULT_PAIR_ORDER),
            "items_count": render_plan["items_count"],
            "blocks_count": render_plan["blocks_count"],
            "pairs_count": render_plan["pairs_count"],
            "input_sha256": render_plan["input_sha256"],
            "plan_sha256": plan_sha256,
        }

    in_path = Path(input_path)
    if not in_path.is_file():
        raise ValueError(f"Input JSON file does not exist: {in_path}")

    try:
        raw_items = json.loads(in_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Invalid timing session input JSON file: {in_path}") from exc

    plan = create_timing_session_plan(
        raw_items, seed=seed, rehearsal=rehearsal, pair_order=pair_order
    )

    out_html = (
        Path(output_path)
        if output_path is not None
        else default_html_output_path(in_path, rehearsal=rehearsal)
    )
    out_plan = (
        Path(plan_output_path)
        if plan_output_path is not None
        else (out_html.parent / ("plano-ensaio.json" if rehearsal else "plano.json"))
    )

    validate_repo_output_privacy(out_html, label="timing session page")
    validate_repo_output_privacy(out_plan, label="timing session plan")

    # Write the plan file before building the page.
    atomic_write_json(out_plan, plan)

    plan_sha256 = plan["plan_sha256"]
    mode_tag = "ensaio" if rehearsal else "r3"
    storage_key = f"timing-session-{mode_tag}-{plan_sha256[:12]}"
    export_prefix = "sessao-tempo-ensaio" if rehearsal else "sessao-tempo-r3"

    title = "Sessão de Tempo R3 — ENSAIO" if rehearsal else "Sessão de Tempo R3"
    heading = "Sessão de tempo R3 (ENSAIO)" if rehearsal else "Sessão de tempo R3"
    rehearsal_banner = (
        '<div class="rehearsal-banner">ENSAIO (treino — não usar para análise R3)</div>'
        if rehearsal
        else ""
    )

    rendered = _render_timing_page_html(
        plan=plan,
        plan_sha256=plan_sha256,
        title=title,
        heading=heading,
        rehearsal_banner=rehearsal_banner,
        storage_key=storage_key,
        export_prefix=export_prefix,
        rehearsal=rehearsal,
    )

    out_html.parent.mkdir(parents=True, exist_ok=True)
    tmp_html = Path(f"{out_html}.tmp")
    tmp_html.write_text(rendered, encoding="utf-8")
    os.replace(tmp_html, out_html)

    return {
        "plan_output_path": str(out_plan),
        "output_path": str(out_html),
        "seed": int(seed),
        "rehearsal": bool(rehearsal),
        "pair_order": plan["pair_order"],
        "items_count": plan["items_count"],
        "blocks_count": plan["blocks_count"],
        "pairs_count": plan["pairs_count"],
        "input_sha256": plan["input_sha256"],
        "plan_sha256": plan_sha256,
    }
