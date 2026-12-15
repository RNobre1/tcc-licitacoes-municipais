"""Offline single-file HTML timing session builder and planner (R3)."""

from __future__ import annotations

import hashlib
import html
import json
import os
import random
import re
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

VALID_CONDITIONS: tuple[str, str] = ("system", "current_tool")


def _atomic_write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = Path(f"{path}.tmp")
    tmp_path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp_path, path)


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


def validate_timing_session_input(raw_items: Any) -> list[dict[str, str]]:
    """Validate and extract strictly (process, item, description) from input items."""
    if not isinstance(raw_items, list) or not raw_items:
        raise ValueError("Timing session input must be a non-empty JSON list")

    seen_keys: set[tuple[str, str]] = set()
    counts_by_process: dict[str, int] = {}
    cleaned: list[dict[str, str]] = []

    for idx, entry in enumerate(raw_items):
        if not isinstance(entry, Mapping):
            raise ValueError(f"Input entry {idx} must be a JSON object")

        extracted: dict[str, str] = {}
        for field in ("process", "item", "description"):
            val = entry.get(field)
            if not isinstance(val, str) or not val.strip():
                raise ValueError(f"Input entry {idx} must have a non-empty string {field!r}")
            extracted[field] = val

        key = (extracted["process"], extracted["item"])
        if key in seen_keys:
            raise ValueError(f"Duplicate (process, item) pair in input: {key!r}")
        seen_keys.add(key)

        counts_by_process[extracted["process"]] = counts_by_process.get(extracted["process"], 0) + 1
        cleaned.append(extracted)

    underpopulated = sorted(proc for proc, cnt in counts_by_process.items() if cnt < 2)
    if underpopulated:
        raise ValueError(
            "Every process must have at least 2 items; underpopulated: " + ", ".join(underpopulated)
        )

    return cleaned


def compute_input_sha256(items: Sequence[Mapping[str, str]]) -> str:
    """Compute canonical SHA-256 over strictly (process, item, description) entries."""
    canonical = [
        {
            "process": entry["process"],
            "item": entry["item"],
            "description": entry["description"],
        }
        for entry in items
    ]
    payload = json.dumps(canonical, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def compute_plan_sha256(plan_payload: Mapping[str, Any]) -> str:
    """Compute canonical SHA-256 over the plan body (excluding plan_sha256 itself)."""
    body = {k: v for k, v in plan_payload.items() if k != "plan_sha256"}
    payload = json.dumps(body, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def split_into_balanced_blocks[T](items: Sequence[T], max_size: int = 5) -> list[list[T]]:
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
) -> dict[str, Any]:
    """Build the seeded R3 timing session plan according to the pre-registered rules."""
    items = validate_timing_session_input(list(raw_items))
    input_sha256 = compute_input_sha256(items)

    by_process: dict[str, list[dict[str, str]]] = {}
    for entry in items:
        by_process.setdefault(entry["process"], []).append(entry)

    rng = random.Random(seed)
    raw_pairs: list[dict[str, Any]] = []

    for proc in sorted(by_process):
        proc_items = sorted(by_process[proc], key=lambda row: row["item"])
        rng.shuffle(proc_items)

        half = len(proc_items) // 2
        sys_items = list(proc_items[:half])
        cur_items = list(proc_items[half : 2 * half])
        if len(proc_items) % 2 == 1:
            if rng.random() < 0.5:
                sys_items.append(proc_items[-1])
            else:
                cur_items.append(proc_items[-1])

        sys_blocks = split_into_balanced_blocks(sys_items, max_size=5)
        cur_blocks = split_into_balanced_blocks(cur_items, max_size=5)
        n_pairs = max(len(sys_blocks), len(cur_blocks))

        for i in range(n_pairs):
            has_sys = i < len(sys_blocks)
            has_cur = i < len(cur_blocks)
            if has_sys and has_cur:
                if rng.random() < 0.5:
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

            raw_pairs.append({"process": proc, "blocks_spec": blocks_spec})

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
                        "process": entry["process"],
                        "item": entry["item"],
                        "description": entry["description"],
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
                "process": raw_pair["process"],
                "blocks": pair_blocks,
                "break_after": (pair_idx % 2 == 0 and pair_idx < pairs_count),
            }
        )

    plan_body: dict[str, Any] = {
        "seed": int(seed),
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
  --break-bg:#e7f3ec;--break-fg:#1c5233;--break-line:#a8d5ba
}
@media (prefers-color-scheme: dark){
  :root{
    --bg:#171715;--fg:#ecebe6;--muted:#a3a19a;--card:#21211e;--line:#3a3934;
    --accent:#7fb0e0;--sys-bg:#192c3e;--sys-fg:#b4d7fa;--sys-line:#2e5578;
    --cur-bg:#2e2819;--cur-fg:#f0d68a;--cur-line:#6e5b2b;
    --ok:#5fb383;--danger:#e07a66;--pause:#d6b45a;
    --warn-bg:#332701;--warn-fg:#ffda6a;--warn-line:#664d03;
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
.key-hint{font-size:13px;opacity:.8;margin-left:4px;font-weight:500}
</style></head><body><main>
<header>
  <h1>__HEADING__</h1>
  <span class="muted" id="progress-summary"></span>
</header>
__REHEARSAL_BANNER__
<div id="mid-pair-warning" class="warn-banner" style="display:none"></div>
<section id="stage"></section>
<div class="footer-bar">
  <div class="controls">
    <button type="button" id="btn-export">Exportar registro</button>
    <label class="muted">Restaurar registro:
      <input type="file" id="inp-import" accept=".json">
    </label>
  </div>
  <span class="muted" id="storage-status"></span>
</div>
</main>
<script>
const PLAN = __PLAN_DATA__;
const PLAN_SHA256 = __PLAN_SHA256__;
const STORAGE_KEY = __STORAGE_KEY__;
const IS_REHEARSAL = __IS_REHEARSAL__;
const EXPORT_NAME = __EXPORT_NAME__;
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
    currentIndex: 0,
    completed: [],
    pendingBreakAfterPair: null,
    current: cloneEmptyCurrent(0)
  };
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
    donePendingEpoch: donePendingEpoch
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
  const completedKeys = new Set(state.completed.map(c => `${c.process}::${c.item}`));
  const startedCurrent = replayCurrentEvents(state.current).status !== "idle";
  const currentItem = PLAN.items[state.currentIndex] || null;
  const byPair = {};
  for (const it of PLAN.items) {
    if (!byPair[it.pair]) byPair[it.pair] = { total: 0, done: 0, started: false };
    byPair[it.pair].total += 1;
    if (completedKeys.has(`${it.process}::${it.item}`)) {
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

function loadState() {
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
    const rawIdx = Number(parsed.currentIndex) || completed.length;
    const idx = Math.max(0, Math.min(PLAN.items.length, rawIdx));
    const hasCurrent = parsed.current && parsed.current.index === idx;
    const obsText = (hasCurrent && typeof parsed.current.observation === "string")
      ? parsed.current.observation
      : "";
    const evList = (hasCurrent && Array.isArray(parsed.current.events))
      ? parsed.current.events
      : [];
    const current = hasCurrent
      ? {
          index: idx,
          bootId: parsed.current.bootId || BOOT_ID,
          events: evList,
          observation: obsText
        }
      : cloneEmptyCurrent(idx);
    const loaded = {
      plan_sha256: PLAN_SHA256,
      currentIndex: idx,
      completed: completed,
      pendingBreakAfterPair: parsed.pendingBreakAfterPair || null,
      current: current
    };
    hydrateCurrentSummary(loaded);
    return loaded;
  } catch (e) {
    hydrateCurrentSummary(initial);
    return initial;
  }
}

function saveState(state) {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify({
      plan_sha256: state.plan_sha256,
      currentIndex: state.currentIndex,
      completed: state.completed,
      pendingBreakAfterPair: state.pendingBreakAfterPair,
      current: state.current
    }));
    const el = document.getElementById("storage-status");
    if (el) el.textContent = "Progresso salvo neste navegador.";
  } catch (e) {
    const el = document.getElementById("storage-status");
    if (el) el.textContent = "Aviso: falha ao salvar no navegador.";
  }
}

function nowStamp() {
  return { epoch_ms: Date.now(), perf_ms: performance.now(), boot_id: BOOT_ID };
}

function startCurrentItem(state) {
  if (state.pendingBreakAfterPair !== null) return false;
  if (state.currentIndex >= PLAN.items.length) return false;
  const summary = hydrateCurrentSummary(state);
  if (summary.status !== "idle") return false;
  const ts = nowStamp();
  state.current.events.push({
    type: "start",
    epoch_ms: ts.epoch_ms,
    perf_ms: ts.perf_ms,
    boot_id: ts.boot_id,
    description_shown_at_ms: ts.epoch_ms,
    description_shown_perf_ms: ts.perf_ms
  });
  hydrateCurrentSummary(state);
  saveState(state);
  return true;
}

function addCandidate(state, delta) {
  const summary = hydrateCurrentSummary(state);
  if (summary.status !== "running") return false;
  if (delta < 0 && summary.candidates <= 0) return false;
  const ts = nowStamp();
  const nextCount = Math.max(0, summary.candidates + (delta >= 0 ? 1 : -1));
  state.current.events.push({
    type: delta >= 0 ? "candidate_add" : "candidate_sub",
    epoch_ms: ts.epoch_ms,
    perf_ms: ts.perf_ms,
    boot_id: ts.boot_id,
    count: nextCount
  });
  hydrateCurrentSummary(state);
  saveState(state);
  return true;
}

function pauseCurrentItem(state) {
  const summary = hydrateCurrentSummary(state);
  if (summary.status !== "running") return false;
  const ts = nowStamp();
  state.current.events.push({
    type: "pause",
    epoch_ms: ts.epoch_ms,
    perf_ms: ts.perf_ms,
    boot_id: ts.boot_id
  });
  hydrateCurrentSummary(state);
  saveState(state);
  return true;
}

function resumeCurrentItem(state) {
  const summary = hydrateCurrentSummary(state);
  if (summary.status !== "paused") return false;
  const ts = nowStamp();
  state.current.events.push({
    type: "resume",
    epoch_ms: ts.epoch_ms,
    perf_ms: ts.perf_ms,
    boot_id: ts.boot_id
  });
  hydrateCurrentSummary(state);
  saveState(state);
  return true;
}

function beginDonePrompt(state) {
  const summary = hydrateCurrentSummary(state);
  if (summary.status !== "running" && summary.status !== "paused") return false;
  const ts = nowStamp();
  state.current.events.push({
    type: "done_pending",
    epoch_ms: ts.epoch_ms,
    perf_ms: ts.perf_ms,
    boot_id: ts.boot_id
  });
  hydrateCurrentSummary(state);
  saveState(state);
  return true;
}

function _finalizeCurrentItem(state, outcome, pricesChosen, observation) {
  const planItem = PLAN.items[state.currentIndex];
  const obs = typeof observation === "string" ? observation : (state.current.observation || "");
  const ts = nowStamp();

  let refPerf = ts.perf_ms;
  let refEpoch = ts.epoch_ms;
  const preSummary = replayCurrentEvents(state.current);
  if (outcome === "done" && preSummary.donePendingPerf !== null) {
    refPerf = preSummary.donePendingPerf;
    refEpoch = preSummary.donePendingEpoch;
  }

  const finalSummary = replayCurrentEvents(state.current, refPerf, refEpoch);
  const eventsCopy = state.current.events.map(ev => {
    const clean = { ...ev };
    delete clean.boot_id;
    return clean;
  });
  eventsCopy.push({
    type: outcome === "done" ? "done" : "no_price",
    epoch_ms: ts.epoch_ms,
    perf_ms: ts.perf_ms,
    prices_chosen: pricesChosen
  });

  const record = {
    process: planItem.process,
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

  state.completed.push(record);
  const justCompletedPair = planItem.pair;
  const nextIdx = state.currentIndex + 1;
  state.currentIndex = nextIdx;
  state.current = cloneEmptyCurrent(nextIdx);
  if (
    nextIdx < PLAN.items.length &&
    PLAN.items[nextIdx].pair !== justCompletedPair &&
    Array.isArray(PLAN.break_after_pairs) &&
    PLAN.break_after_pairs.includes(justCompletedPair)
  ) {
    state.pendingBreakAfterPair = justCompletedPair;
  }
  hydrateCurrentSummary(state);
  saveState(state);
  return record;
}

function confirmDone(state, pricesChosenRaw, observation) {
  const summary = hydrateCurrentSummary(state);
  if (summary.status !== "confirming_prices") return null;
  const pricesChosen = Math.floor(Number(pricesChosenRaw));
  if (!Number.isFinite(pricesChosen) || pricesChosen < 0) return null;
  return _finalizeCurrentItem(state, "done", pricesChosen, observation);
}

function markNoPrice(state, observation) {
  const summary = hydrateCurrentSummary(state);
  if (summary.status !== "running" && summary.status !== "paused") return null;
  return _finalizeCurrentItem(state, "no_price", 0, observation);
}

function undoLastEvent(state) {
  if (state.pendingBreakAfterPair !== null) return false;
  if (!state.current || !Array.isArray(state.current.events) || state.current.events.length === 0) {
    return false;
  }
  state.current.events.pop();
  hydrateCurrentSummary(state);
  saveState(state);
  return true;
}

function continueAfterBreak(state) {
  if (state.pendingBreakAfterPair === null) return false;
  state.pendingBreakAfterPair = null;
  hydrateCurrentSummary(state);
  saveState(state);
  return true;
}

function buildExportPayload(state) {
  return {
    plan_sha256: PLAN_SHA256,
    exported_at: new Date().toISOString(),
    rehearsal: IS_REHEARSAL,
    items: state.completed
  };
}

globalThis.__TIMING_ENGINE__ = {
  createInitialState,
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
  markNoPrice,
  undoLastEvent,
  continueAfterBreak,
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

function updateWarningBanner() {
  const warnEl = document.getElementById("mid-pair-warning");
  if (!warnEl) return;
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
  updateWarningBanner();
  stage.innerHTML = "";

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
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "primary";
    btn.id = "btn-break-continue";
    btn.textContent = "Continuar após a pausa";
    btn.onclick = () => {
      continueAfterBreak(appState);
      render();
    };
    br.appendChild(h2);
    br.appendChild(p);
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
    stage.appendChild(doneCard);
    return;
  }

  const item = PLAN.items[appState.currentIndex];
  const summary = replayCurrentEvents(appState.current, performance.now(), Date.now());
  const status = summary.status;

  const card = document.createElement("div");
  card.className = "card";

  const posEl = document.createElement("div");
  posEl.className = "pos";
  posEl.textContent =
    `item ${item.index} de ${PLAN.items.length}, bloco ${item.block}, par ${item.pair}`;
  card.appendChild(posEl);

  const procEl = document.createElement("div");
  procEl.className = "proc";
  procEl.textContent = `Processo: ${item.process} · Item ${item.item}`;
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
    descBox.textContent = item.description;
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
    confirming_prices: "Informar preços escolhidos"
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
    b.disabled = Boolean(disabled);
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
    controls.appendChild(mkBtn("btn-start", "Iniciar", "I", "primary", false, () => {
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
    mkBtn("btn-done", "Pronto", "F", "ok", !canFinish, () => {
      beginDonePrompt(appState);
      render();
    })
  );

  controls.appendChild(
    mkBtn("btn-no-price", "Sem preço", "S", "danger", !canFinish, () => {
      markNoPrice(appState, appState.current.observation);
      render();
    })
  );

  const hasEvents = Boolean(appState.current.events && appState.current.events.length > 0);
  controls.appendChild(
    mkBtn("btn-undo", "Desfazer último evento", "Z", "", !hasEvents, () => {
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

    const quickRow = document.createElement("div");
    quickRow.className = "prices-quick";
    for (let n = 0; n <= 5; n++) {
      const qb = document.createElement("button");
      qb.type = "button";
      qb.textContent = String(n);
      qb.onclick = () => {
        confirmDone(appState, n, appState.current.observation);
        render();
      };
      quickRow.appendChild(qb);
    }
    promptBox.appendChild(quickRow);

    const inRow = document.createElement("div");
    inRow.className = "prices-input-row";
    const numIn = document.createElement("input");
    numIn.type = "number";
    numIn.id = "prices-input";
    numIn.min = "0";
    numIn.step = "1";
    numIn.value = "3";
    const confirmBtn = document.createElement("button");
    confirmBtn.type = "button";
    confirmBtn.id = "btn-confirm-prices";
    confirmBtn.className = "ok";
    confirmBtn.textContent = "Confirmar preços";
    confirmBtn.onclick = () => {
      const val = Number(numIn.value);
      if (!Number.isInteger(val) || val < 0) return;
      confirmDone(appState, val, appState.current.observation);
      render();
    };
    const cancelBtn = document.createElement("button");
    cancelBtn.type = "button";
    cancelBtn.textContent = "Cancelar";
    cancelBtn.onclick = () => {
      undoLastEvent(appState);
      render();
    };
    inRow.appendChild(numIn);
    inRow.appendChild(confirmBtn);
    inRow.appendChild(cancelBtn);
    promptBox.appendChild(inRow);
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
  const syncObs = () => {
    appState.current.observation = obsIn.value;
    saveState(appState);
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
  const tag = (ev.target && ev.target.tagName) || "";
  if (tag === "INPUT" || tag === "TEXTAREA") return;
  const k = ev.key.toLowerCase();
  if (k === "i") {
    if (startCurrentItem(appState)) render();
  } else if (ev.key === "+" || ev.key === "=") {
    if (addCandidate(appState, 1)) render();
  } else if (ev.key === "-" || ev.key === "_") {
    if (addCandidate(appState, -1)) render();
  } else if (k === "p") {
    const s = replayCurrentEvents(appState.current).status;
    if (s === "running" && pauseCurrentItem(appState)) render();
    else if (s === "paused" && resumeCurrentItem(appState)) render();
  } else if (k === "f") {
    if (beginDonePrompt(appState)) render();
  } else if (k === "s") {
    if (markNoPrice(appState, appState.current.observation)) render();
  } else if (k === "z") {
    if (undoLastEvent(appState)) render();
  }
});

const expBtn = document.getElementById("btn-export");
if (expBtn) {
  expBtn.onclick = () => {
    updateWarningBanner();
    const payload = buildExportPayload(appState);
    const blob = new Blob([JSON.stringify(payload, null, 2)], { type: "application/json" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = EXPORT_NAME;
    a.click();
  };
}

const impInput = document.getElementById("inp-import");
if (impInput) {
  impInput.onchange = ev => {
    const f = ev.target.files && ev.target.files[0];
    if (!f) return;
    f.text().then(txt => {
      const parsed = JSON.parse(txt);
      if (!parsed || parsed.plan_sha256 !== PLAN_SHA256 || !Array.isArray(parsed.items)) {
        return;
      }
      const importedByKey = new Map();
      for (const row of parsed.items) {
        importedByKey.set(`${row.process}::${row.item}`, row);
      }
      const completed = [];
      let nextIdx = 0;
      for (let i = 0; i < PLAN.items.length; i++) {
        const it = PLAN.items[i];
        const key = `${it.process}::${it.item}`;
        if (importedByKey.has(key)) {
          completed.push(importedByKey.get(key));
          nextIdx = i + 1;
        } else {
          break;
        }
      }
      appState = {
        plan_sha256: PLAN_SHA256,
        currentIndex: nextIdx,
        completed: completed,
        pendingBreakAfterPair: null,
        current: cloneEmptyCurrent(nextIdx)
      };
      hydrateCurrentSummary(appState);
      saveState(appState);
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

render();
</script></body></html>
"""


def default_plan_output_path(input_path: Path, *, rehearsal: bool = False) -> Path:
    name = "plano-ensaio.json" if rehearsal else "plano.json"
    return input_path.parent / name


def default_html_output_path(input_path: Path, *, rehearsal: bool = False) -> Path:
    name = "sessao-ensaio.html" if rehearsal else "sessao.html"
    return input_path.parent / name


def build_timing_session_page(
    *,
    input_path: Path | str,
    plan_output_path: Path | str | None = None,
    output_path: Path | str | None = None,
    seed: int = 42,
    rehearsal: bool = False,
) -> dict[str, Any]:
    """Generate and write the seeded timing session plan JSON, then build the offline HTML page."""
    in_path = Path(input_path)
    if not in_path.is_file():
        raise ValueError(f"Input JSON file does not exist: {in_path}")

    try:
        raw_items = json.loads(in_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Invalid timing session input JSON file: {in_path}") from exc

    plan = create_timing_session_plan(raw_items, seed=seed)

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

    # Write the plan file before building the page.
    _atomic_write_json(out_plan, plan)

    plan_sha256 = plan["plan_sha256"]
    storage_key = f"timing-session-r3-{plan_sha256[:12]}"
    export_name = "sessao-tempo-ensaio.json" if rehearsal else "sessao-tempo-r3.json"

    title = "Sessão de Tempo R3 — ENSAIO" if rehearsal else "Sessão de Tempo R3"
    heading = "Sessão de tempo R3 (ENSAIO)" if rehearsal else "Sessão de tempo R3"
    rehearsal_banner = (
        '<div class="rehearsal-banner">ENSAIO (treino — não usar para análise R3)</div>'
        if rehearsal
        else ""
    )

    replacements = {
        "__TITLE__": html.escape(title),
        "__HEADING__": html.escape(heading),
        "__REHEARSAL_BANNER__": rehearsal_banner,
        "__PLAN_DATA__": _json_for_html_script(plan),
        "__PLAN_SHA256__": _json_for_html_script(plan_sha256),
        "__STORAGE_KEY__": _json_for_html_script(storage_key),
        "__IS_REHEARSAL__": "true" if rehearsal else "false",
        "__EXPORT_NAME__": _json_for_html_script(export_name),
    }
    pattern = re.compile("|".join(re.escape(k) for k in replacements))
    rendered = pattern.sub(lambda m: replacements[m.group(0)], _HTML_TEMPLATE)

    out_html.parent.mkdir(parents=True, exist_ok=True)
    tmp_html = Path(f"{out_html}.tmp")
    tmp_html.write_text(rendered, encoding="utf-8")
    os.replace(tmp_html, out_html)

    return {
        "plan_output_path": str(out_plan),
        "output_path": str(out_html),
        "seed": int(seed),
        "rehearsal": bool(rehearsal),
        "items_count": plan["items_count"],
        "blocks_count": plan["blocks_count"],
        "pairs_count": plan["pairs_count"],
        "input_sha256": plan["input_sha256"],
        "plan_sha256": plan_sha256,
    }
