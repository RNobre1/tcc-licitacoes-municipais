"""Offline single-file HTML judging page builder from pares*.json (Part A4)."""

from __future__ import annotations

import hashlib
import html
import json
import os
import re
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

PUBLIC_PAIR_KEYS = frozenset({"par", "item", "consulta", "candidato"})


def compute_pairs_sha256(pairs: Sequence[Mapping[str, Any]]) -> str:
    """Compute canonical SHA-256 over the public (par, item, consulta, candidato) array."""
    canonical_rows = [
        {
            "par": str(entry["par"]),
            "item": str(entry["item"]),
            "consulta": str(entry["consulta"]),
            "candidato": str(entry["candidato"]),
        }
        for entry in pairs
    ]
    payload = json.dumps(canonical_rows, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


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


_HTML_TEMPLATE = """<!doctype html>
<html lang="pt-BR"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITLE__</title>
<style>
:root{
  --bg:#fbfaf7;--fg:#1d1d1b;--muted:#6b6a65;--card:#fff;--line:#e2dfd7;
  --sim:#2f7d4f;--nao:#a23b2a;--nao_sei:#8a6d1d;--accent:#2d5b8a;
  --warn-bg:#fff3cd;--warn-fg:#664d03;--warn-line:#ffecb5
}
@media (prefers-color-scheme: dark){
  :root{
    --bg:#171715;--fg:#ecebe6;--muted:#a3a19a;--card:#21211e;--line:#3a3934;
    --sim:#5fb383;--nao:#e07a66;--nao_sei:#d6b45a;--accent:#7fb0e0;
    --warn-bg:#332701;--warn-fg:#ffda6a;--warn-line:#664d03
  }
}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);font:16px/1.5 -apple-system,system-ui,sans-serif}
main{max-width:900px;margin:0 auto;padding:16px}
header{display:flex;flex-wrap:wrap;gap:8px;align-items:center;justify-content:space-between}
header{margin-bottom:12px}
h1{font-size:18px;margin:0}.muted{color:var(--muted);font-size:14px}
.rehearsal-banner{
  background:var(--warn-bg);color:var(--warn-fg);border:1px solid var(--warn-line);
  border-radius:10px;padding:10px 14px;margin:0 0 12px;font-weight:600;font-size:14px
}
.guide{
  background:var(--card);border:1px solid var(--line);border-radius:10px;
  padding:12px 14px;margin:0 0 12px;white-space:pre-wrap;font-size:14px
}
.judge-row{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin:10px 0}
.judge-row label{font-size:14px;color:var(--muted)}
.judge-row input{
  flex:1;min-width:220px;max-width:360px;font:inherit;font-size:14px;
  padding:6px 10px;border-radius:8px;border:1px solid var(--line);
  background:var(--card);color:var(--fg)
}
.q{
  position:sticky;top:0;z-index:5;background:var(--card);border:2px solid var(--accent);
  border-radius:10px;padding:12px 14px;margin:10px 0 16px;
  box-shadow:0 6px 14px rgba(0,0,0,.18)
}
.q .t{max-height:38vh;overflow:auto;white-space:pre-wrap;word-break:break-word}
.q b{display:block;font-size:13px;color:var(--muted);font-weight:600;margin-bottom:4px}
.c{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:12px 14px}
.c{margin:0 0 10px}.c.done{opacity:.78}.c .t{white-space:pre-wrap;word-break:break-word}
.row{display:flex;flex-wrap:wrap;gap:6px;margin-top:10px;align-items:center}
button{
  font:inherit;font-size:14px;padding:6px 12px;border-radius:8px;
  border:1px solid var(--line);background:transparent;color:var(--fg);cursor:pointer
}
button.on.sim{background:var(--sim);border-color:var(--sim);color:#fff}
button.on.nao{background:var(--nao);border-color:var(--nao);color:#fff}
button.on.nao_sei{background:var(--nao_sei);border-color:var(--nao_sei);color:#fff}
input.nota{
  flex:1;min-width:160px;font:inherit;font-size:14px;padding:6px 8px;
  border-radius:8px;border:1px solid var(--line);background:transparent;color:var(--fg)
}
nav{display:flex;flex-wrap:wrap;gap:8px;margin:16px 0;align-items:center}
.pid{font-size:12px;color:var(--muted);margin-bottom:4px}
</style></head><body><main>
<header><h1>__HEADING__</h1><span class="muted" id="prog"></span></header>
__REHEARSAL_BANNER__
<p class="muted" id="question">Para cada candidato:
<i>é o mesmo produto do item, com especificação compatível?</i></p>
__GUIDE_BLOCK__
<div class="judge-row"><label for="judge">Avaliador:</label>
<input type="text" id="judge" placeholder="Nome do avaliador"></div>
<nav><button id="prev">← Item anterior</button><button id="next">Próximo item →</button>
<button id="exp">Exportar respostas</button>
<label class="muted"><input type="file" id="imp" accept=".json" style="max-width:220px">
restaurar</label></nav>
<section id="item"></section>
</main>
<script>
const PAIRS = __DATA__;
const KEY = __STORAGE_KEY__;
const IS_REHEARSAL = __IS_REHEARSAL__;
const POOL_SHA256 = __POOL_SHA256__;
const EXPORT_NAME = __EXPORT_NAME__;
let ans = {};
let judgeName = "";
try { ans = JSON.parse(localStorage.getItem(KEY) || "{}"); } catch (e) { ans = {}; }
try { judgeName = localStorage.getItem(KEY + ":judge") || ""; } catch (e) { judgeName = ""; }
const items = [...new Set(PAIRS.map(p => p.item))];
let cur = 0;
try {
  const savedCur = parseInt(localStorage.getItem(KEY + ":cur") || "0", 10);
  if (!Number.isNaN(savedCur) && items.length > 0) {
    cur = Math.max(0, Math.min(items.length - 1, savedCur));
  }
} catch (e) {}
const judgeInput = document.getElementById("judge");
judgeInput.value = judgeName;
const save = () => {
  try {
    localStorage.setItem(KEY, JSON.stringify(ans));
    localStorage.setItem(KEY + ":cur", String(cur));
    localStorage.setItem(KEY + ":judge", judgeInput.value || "");
  } catch (e) {}
};
judgeInput.addEventListener("input", save);
judgeInput.addEventListener("change", save);
const OPTS = [["sim","Sim"],["nao","Não"],["nao_sei","Não dá para saber"]];
function updateProg(){
  const done = PAIRS.filter(p => ans[p.par] && ans[p.par].r).length;
  document.getElementById("prog").textContent =
    `Item ${cur + 1} de ${items.length} · ${done} de ${PAIRS.length} pares julgados`;
}
function render(){
  const el = document.getElementById("item");
  el.innerHTML = "";
  if (items.length === 0) {
    document.getElementById("prog").textContent = "0 pares";
    return;
  }
  const code = items[cur], ps = PAIRS.filter(p => p.item === code);
  updateProg();
  const q = document.createElement("div"); q.className = "q";
  const qb = document.createElement("b");
  qb.textContent = "Item demandado (" + code + ")"; q.appendChild(qb);
  const qt = document.createElement("div"); qt.className = "t";
  qt.textContent = ps[0].consulta; q.appendChild(qt);
  el.appendChild(q);
  ps.forEach(p => {
    const a = ans[p.par] || {};
    const c = document.createElement("div"); c.className = "c" + (a.r ? " done" : "");
    const id = document.createElement("div"); id.className = "pid";
    id.textContent = p.par; c.appendChild(id);
    const t = document.createElement("div"); t.className = "t";
    t.textContent = p.candidato; c.appendChild(t);
    const row = document.createElement("div"); row.className = "row";
    OPTS.forEach(([v, lab]) => {
      const b = document.createElement("button");
      b.type = "button";
      b.textContent = lab;
      b.className = v + (a.r === v ? " on" : "");
      b.onclick = () => {
        ans[p.par] = {...(ans[p.par] || {}), r: v};
        save();
        row.querySelectorAll("button").forEach(x => x.classList.toggle("on", x === b));
        c.classList.add("done");
        updateProg();
      };
      row.appendChild(b);
    });
    const n = document.createElement("input");
    n.className = "nota";
    n.placeholder = "observação (opcional)";
    n.value = a.n || "";
    const saveNote = () => { ans[p.par] = {...(ans[p.par] || {}), n: n.value}; save(); };
    n.oninput = saveNote;
    n.onchange = saveNote;
    row.appendChild(n);
    c.appendChild(row);
    el.appendChild(c);
  });
  window.scrollTo(0, 0);
}
function goPrev(){ if (cur > 0) { cur--; save(); render(); } }
function goNext(){ if (cur < items.length - 1) { cur++; save(); render(); } }
document.getElementById("prev").onclick = goPrev;
document.getElementById("next").onclick = goNext;
document.addEventListener("keydown", ev => {
  const tag = (ev.target && ev.target.tagName) || "";
  if (tag === "INPUT" || tag === "TEXTAREA") return;
  if (ev.key === "ArrowLeft") goPrev();
  else if (ev.key === "ArrowRight") goNext();
});
document.getElementById("exp").onclick = () => {
  const payload = {
    judge: (judgeInput.value || "").trim(),
    exported_at: new Date().toISOString(),
    rehearsal: IS_REHEARSAL,
    pool_sha256: POOL_SHA256,
    answers: ans
  };
  const blob = new Blob([JSON.stringify(payload, null, 1)], {type: "application/json"});
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = EXPORT_NAME;
  a.click();
};
document.getElementById("imp").onchange = ev => {
  const f = ev.target.files && ev.target.files[0];
  if (!f) return;
  f.text().then(s => {
    const parsed = JSON.parse(s);
    ans = parsed.answers || {};
    if (typeof parsed.judge === "string" && parsed.judge.trim()) {
      judgeInput.value = parsed.judge.trim();
    }
    save();
    render();
  });
};
render();
</script></body></html>
"""


def default_html_output_path(pairs_path: Path) -> Path:
    stem = pairs_path.stem
    if stem == "pares":
        name = "julgamento.html"
    elif stem.startswith("pares-"):
        name = f"julgamento-{stem.removeprefix('pares-')}.html"
    else:
        name = f"{stem}.html"
    return pairs_path.parent / name


def _default_export_filename(pairs_path: Path) -> str:
    stem = pairs_path.stem
    if stem == "pares":
        return "julgamentos-r1.json"
    if stem.startswith("pares-"):
        return f"julgamentos-{stem.removeprefix('pares-')}.json"
    return f"julgamentos-{stem}.json"


def _validate_public_pairs(raw_pairs: Any, pairs_path: Path) -> list[dict[str, str]]:
    if not isinstance(raw_pairs, list) or not raw_pairs:
        raise ValueError(f"Pairs file must be a non-empty JSON array: {pairs_path}")
    validated: list[dict[str, str]] = []
    for idx, entry in enumerate(raw_pairs):
        if not isinstance(entry, dict) or set(entry.keys()) != PUBLIC_PAIR_KEYS:
            raise ValueError(
                f"Entry {idx} in {pairs_path} must contain strictly public keys "
                f"{sorted(PUBLIC_PAIR_KEYS)}"
            )
        validated.append(
            {
                "par": str(entry["par"]),
                "item": str(entry["item"]),
                "consulta": str(entry["consulta"]),
                "candidato": str(entry["candidato"]),
            }
        )
    return validated


def build_judgment_page(
    *,
    pairs_path: Path | str,
    guide_path: Path | str | None = None,
    output_path: Path | str | None = None,
) -> dict[str, Any]:
    """Build single-file offline judging HTML next to `pares*.json`."""
    in_path = Path(pairs_path)
    if not in_path.is_file():
        raise ValueError(f"Pairs JSON file does not exist: {in_path}")

    out_path = Path(output_path) if output_path is not None else default_html_output_path(in_path)
    pairs_dir = in_path.resolve().parent
    html_dir = out_path.resolve().parent
    if (pairs_dir.is_dir() and any(pairs_dir.rglob("chave-nao-abrir.json"))) or (
        html_dir.is_dir() and any(html_dir.rglob("chave-nao-abrir.json"))
    ):
        raise ValueError(
            "Refusing to build judging page when chave-nao-abrir.json is present in or inside "
            "the pairs/page folder; move the key to a separate folder"
        )

    try:
        raw_pairs = json.loads(in_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Invalid pairs JSON file: {in_path}") from exc

    pairs = _validate_public_pairs(raw_pairs, in_path)

    guide_block = ""
    if guide_path is not None:
        g_path = Path(guide_path)
        if not g_path.is_file():
            raise ValueError(f"Guide text file does not exist: {g_path}")
        guide_text = g_path.read_text(encoding="utf-8").strip()
        if guide_text:
            guide_block = (
                f'<section class="guide" id="custom-guide">{html.escape(guide_text)}</section>'
            )

    is_rehearsal = any(
        p["par"].startswith("REHEARSAL-") or p["item"].startswith("REHEARSAL-") for p in pairs
    )
    title = "Julgamento Cego R1 — ENSAIO" if is_rehearsal else "Julgamento Cego R1"
    heading = "Julgamento cego R1 (ENSAIO)" if is_rehearsal else "Julgamento cego R1"
    rehearsal_banner = (
        '<div class="rehearsal-banner">ENSAIO (tuning — não usar para medição)</div>'
        if is_rehearsal
        else ""
    )

    serialized_pairs = _json_for_html_script(pairs)
    pool_sha256 = compute_pairs_sha256(pairs)
    data_hash = pool_sha256[:12]
    storage_key = f"julgamento-r1-{data_hash}"
    export_name = _default_export_filename(in_path)

    replacements = {
        "__TITLE__": html.escape(title),
        "__HEADING__": html.escape(heading),
        "__REHEARSAL_BANNER__": rehearsal_banner,
        "__GUIDE_BLOCK__": guide_block,
        "__DATA__": serialized_pairs,
        "__STORAGE_KEY__": _json_for_html_script(storage_key),
        "__IS_REHEARSAL__": "true" if is_rehearsal else "false",
        "__POOL_SHA256__": _json_for_html_script(pool_sha256),
        "__EXPORT_NAME__": _json_for_html_script(export_name),
    }
    pattern = re.compile("|".join(re.escape(k) for k in replacements))
    rendered = pattern.sub(lambda m: replacements[m.group(0)], _HTML_TEMPLATE)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = Path(f"{out_path}.tmp")
    tmp_path.write_text(rendered, encoding="utf-8")
    os.replace(tmp_path, out_path)

    return {
        "output_path": str(out_path),
        "pairs_count": len(pairs),
        "items_count": len({p["item"] for p in pairs}),
        "rehearsal": is_rehearsal,
        "has_guide": bool(guide_block),
        "pool_sha256": pool_sha256,
    }
