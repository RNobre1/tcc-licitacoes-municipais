"""Tests for building weekend day stopwatch pages from plans and R3 byte-identity (C52)."""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from django.core.management import CommandError, call_command

# Pre-change SHA-256 digests captured from unmodified build_timing_session_page.
_R3_FIXED_PLAN_SHA256 = "3590d174dbf9a1f8cee9579e21baf43c94deaed90696c04f6ca40489b99072b9"
_R3_FIXED_HTML_SHA256 = "9a3c07db9c3a2c3af01a48febefec5a93262930bd958021b14c0a8d1936319b7"
_R3_FIXED_REHEARSAL_PLAN_SHA256 = "aa269dd64878a677737a6ce98f9836a01038cb7ab7160065b46035f4b5e714bb"
_R3_FIXED_REHEARSAL_HTML_SHA256 = "1b53974f8f2e3e5f207a8e014e15d2dc25b1c3a8851a9ba29f5f67415777afd3"


def _r3_fixed_items() -> list[dict[str, object]]:
    return [
        {
            "procurement": "PROC-01",
            "item": "I01",
            "description": "Caneta esferografica azul",
            "unit": "UN",
            "quantity": 10,
        },
        {
            "procurement": "PROC-01",
            "item": "I02",
            "description": "Papel sulfite A4 75g",
            "unit": "CX",
            "quantity": 5,
        },
        {
            "procurement": "PROC-01",
            "item": "I03",
            "description": "Grampeador de mesa 26/6",
        },
        {
            "procurement": "PROC-02",
            "item": "I01",
            "description": "Toner impressora laser preto",
        },
        {
            "procurement": "PROC-02",
            "item": "I02",
            "description": "Pasta arquivo morto oficio",
        },
        {
            "procurement": "PROC-02",
            "item": "I03",
            "description": "Fita adesiva transparente 45mm",
        },
    ]


def _make_weekend_items() -> list[dict[str, object]]:
    return [
        {
            "procurement": "PROC-JAN-01",
            "item": f"I{idx:02d}",
            "description": f"Item de teste {idx}",
            "unit": "UN",
            "quantity": idx,
        }
        for idx in range(1, 13)
    ]


def _extract_js_body(html_text: str) -> str:
    match = re.search(r"<script>\n(?P<body>.*)\n</script>", html_text, flags=re.DOTALL)
    assert match is not None
    return match.group("body")


def _node_preamble() -> str:
    return """
const storageMap = new Map();
let fakeEpoch = 1700000000000;
let fakePerf = 1000;

globalThis.Date = class extends Date {
  static now() { return fakeEpoch; }
  constructor(...args) { super(...(args.length ? args : [fakeEpoch])); }
};
globalThis.performance = { now: () => fakePerf };
globalThis.localStorage = {
  getItem: (k) => storageMap.has(k) ? storageMap.get(k) : null,
  setItem: (k, v) => storageMap.set(k, String(v)),
  removeItem: (k) => storageMap.delete(k),
};
globalThis.document = {
  getElementById: () => null,
  addEventListener: () => {},
  createElement: () => ({
    style: {},
    classList: { add: () => {}, toggle: () => {} },
    appendChild: () => {},
    querySelectorAll: () => [],
    addEventListener: () => {},
    click: () => {},
  }),
};
globalThis.window = { scrollTo: () => {}, addEventListener: () => {} };
globalThis.Blob = class { constructor(parts) { this.parts = parts; } };
globalThis.URL = { createObjectURL: () => "blob:mock" };
"""


def test_r3_page_and_plan_remain_byte_identical_after_extension(tmp_path: Path):
    from evaluation.battery.timing_session_page import build_timing_session_page

    in_path = tmp_path / "r3_items.json"
    in_path.write_text(json.dumps(_r3_fixed_items(), ensure_ascii=False), encoding="utf-8")

    for rehearsal, exp_plan_sha, exp_html_sha in (
        (False, _R3_FIXED_PLAN_SHA256, _R3_FIXED_HTML_SHA256),
        (True, _R3_FIXED_REHEARSAL_PLAN_SHA256, _R3_FIXED_REHEARSAL_HTML_SHA256),
    ):
        plan_p = tmp_path / f"plan_{rehearsal}.json"
        html_p = tmp_path / f"sess_{rehearsal}.html"
        build_timing_session_page(
            input_path=in_path,
            plan_output_path=plan_p,
            output_path=html_p,
            seed=42,
            rehearsal=rehearsal,
        )
        assert hashlib.sha256(plan_p.read_bytes()).hexdigest() == exp_plan_sha
        assert hashlib.sha256(html_p.read_bytes()).hexdigest() == exp_html_sha


def test_build_weekend_pages_from_saturday_and_sunday_plans_and_rehearsal_mode(tmp_path: Path):
    from evaluation.battery.timing_session_page import build_timing_session_page
    from evaluation.battery.weekend_timing_draw import run_weekend_draw

    in_path = tmp_path / "items.json"
    in_path.write_text(json.dumps(_make_weekend_items(), ensure_ascii=False), encoding="utf-8")
    draw_dir = tmp_path / "draw"
    run_weekend_draw(
        input_path=in_path, output_dir=draw_dir, seed=77, first_weekend=True, allow_fewer=True
    )

    sat_plan_path = draw_dir / "plano-sabado.json"
    sun_plan_path = draw_dir / "plano-domingo.json"
    sat_plan_bytes_before = sat_plan_path.read_bytes()
    sat_plan = json.loads(sat_plan_bytes_before.decode("utf-8"))
    sun_plan = json.loads(sun_plan_path.read_text(encoding="utf-8"))

    # Default output filenames next to the plan files via management command
    call_command("build_timing_session_page", plan=str(sat_plan_path))
    call_command("build_timing_session_page", plan=str(sun_plan_path))

    sat_html_path = draw_dir / "sessao-sabado.html"
    sun_html_path = draw_dir / "sessao-domingo.html"
    assert sat_html_path.is_file()
    assert sun_html_path.is_file()
    # Original plan is never overwritten
    assert sat_plan_path.read_bytes() == sat_plan_bytes_before

    sat_html = sat_html_path.read_text(encoding="utf-8")
    sun_html = sun_html_path.read_text(encoding="utf-8")
    assert "Sessão de tempo — Sábado" in sat_html
    assert "Sessão de tempo — Domingo" in sun_html
    assert "const IS_REHEARSAL = false;" in sat_html
    assert "const IS_REHEARSAL = false;" in sun_html
    assert sat_plan["plan_sha256"] in sat_html
    assert sun_plan["plan_sha256"] in sun_html
    assert "sessao-tempo-sabado" in sat_html
    assert "sessao-tempo-domingo" in sun_html

    # Distinct storage keys for Saturday vs Sunday
    sat_key = re.search(r"const STORAGE_KEY = (?P<k>[^;]+);", sat_html)
    sun_key = re.search(r"const STORAGE_KEY = (?P<k>[^;]+);", sun_html)
    assert sat_key and sun_key
    assert sat_key.group("k") != sun_key.group("k")

    # Rehearsal build from normal Saturday plan keeps plano-sabado.json untouched,
    # uses ENSAIO banner, distinct plan_sha256, and distinct STORAGE_KEY.
    reh_html_path = draw_dir / "sessao-sabado-ensaio.html"
    reh_res = build_timing_session_page(
        plan_path=sat_plan_path,
        output_path=reh_html_path,
        rehearsal=True,
    )
    assert sat_plan_path.read_bytes() == sat_plan_bytes_before
    assert reh_res["rehearsal"] is True
    assert reh_res["plan_sha256"] != sat_plan["plan_sha256"]
    reh_html = reh_html_path.read_text(encoding="utf-8")
    assert "ENSAIO" in reh_html
    assert "const IS_REHEARSAL = true;" in reh_html
    reh_key = re.search(r"const STORAGE_KEY = (?P<k>[^;]+);", reh_html)
    assert reh_key is not None
    assert reh_key.group("k") != sat_key.group("k")


def test_build_from_plan_refuses_tampered_mutually_exclusive_or_rehearsal_without_flag(
    tmp_path: Path,
):
    from evaluation.battery.timing_session_page import build_timing_session_page
    from evaluation.battery.weekend_timing_draw import run_weekend_draw

    in_path = tmp_path / "items.json"
    in_path.write_text(json.dumps(_make_weekend_items(), ensure_ascii=False), encoding="utf-8")
    draw_dir = tmp_path / "draw"
    run_weekend_draw(
        input_path=in_path, output_dir=draw_dir, seed=77, first_weekend=True, allow_fewer=True
    )
    sat_plan_path = draw_dir / "plano-sabado.json"

    # Mutually exclusive input + plan
    with pytest.raises(ValueError, match="both"):
        build_timing_session_page(input_path=in_path, plan_path=sat_plan_path)
    with pytest.raises(CommandError, match="both"):
        call_command("build_timing_session_page", input=str(in_path), plan=str(sat_plan_path))
    with pytest.raises(CommandError, match="required"):
        call_command("build_timing_session_page")

    # Tampered plan refused
    tampered = json.loads(sat_plan_path.read_text(encoding="utf-8"))
    tampered["items"][0]["condition"] = (
        "system" if tampered["items"][0]["condition"] == "current_tool" else "current_tool"
    )
    tampered_path = tmp_path / "tampered.json"
    tampered_path.write_text(json.dumps(tampered, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(ValueError, match="plan_sha256"):
        build_timing_session_page(plan_path=tampered_path, output_path=tmp_path / "out.html")

    # Rehearsal plan refused without --rehearsal
    reh_draw = tmp_path / "reh_draw"
    run_weekend_draw(
        input_path=in_path,
        output_dir=reh_draw,
        seed=77,
        first_weekend=True,
        allow_fewer=True,
        rehearsal=True,
    )
    with pytest.raises(ValueError, match="rehearsal"):
        build_timing_session_page(
            plan_path=reh_draw / "plano-sabado.json",
            output_path=tmp_path / "out_reh.html",
            rehearsal=False,
        )


@pytest.mark.skipif(shutil.which("node") is None, reason="node runtime not installed")
def test_weekend_page_js_clock_pause_undo_export_and_rehearsal_work_in_node(tmp_path: Path):
    from evaluation.battery.timing_session_page import build_timing_session_page
    from evaluation.battery.weekend_timing_draw import run_weekend_draw

    in_path = tmp_path / "items.json"
    in_path.write_text(json.dumps(_make_weekend_items(), ensure_ascii=False), encoding="utf-8")
    draw_dir = tmp_path / "draw"
    run_weekend_draw(
        input_path=in_path, output_dir=draw_dir, seed=88, first_weekend=True, allow_fewer=True
    )

    sat_plan = json.loads((draw_dir / "plano-sabado.json").read_text(encoding="utf-8"))
    sat_html_path = tmp_path / "sabado.html"
    build_timing_session_page(
        plan_path=draw_dir / "plano-sabado.json",
        output_path=sat_html_path,
    )

    js_body = _extract_js_body(sat_html_path.read_text(encoding="utf-8"))
    harness = (
        _node_preamble()
        + js_body
        + """
const eng = globalThis.__TIMING_ENGINE__;
const state = eng.createInitialState();
eng.startCurrentItem(state);
fakePerf += 3000; fakeEpoch += 3000;
eng.pauseCurrentItem(state);
fakePerf += 4000; fakeEpoch += 4000;
eng.resumeCurrentItem(state);
fakePerf += 2000; fakeEpoch += 2000;
eng.beginDonePrompt(state);
const rec = eng.confirmDone(state, 3, "obs");
const badActive = !rec || Math.abs(rec.active_seconds - 5.0) > 1e-6;
const badPaused = !rec || Math.abs(rec.paused_seconds - 4.0) > 1e-6;
if (badActive || badPaused) {
  throw new Error("Unexpected timing record: " + JSON.stringify(rec));
}
const exp = eng.recordExport(state, new Date("2027-01-16T15:00:00Z"));
if (exp.rehearsal !== false || exp.items.length !== 1) {
  throw new Error("Unexpected export payload: " + JSON.stringify(exp));
}
const fname = eng.formatExportFilename(new Date(2027, 0, 16, 10, 30));
if (!fname.startsWith("sessao-tempo-sabado-")) {
  throw new Error("Unexpected export filename: " + fname);
}
console.log(JSON.stringify({ plan_sha256: exp.plan_sha256, count: PLAN.items.length }));
"""
    )
    proc = subprocess.run(
        ["node", "-e", harness],
        capture_output=True,
        text=True,
        check=True,
    )
    out = json.loads(proc.stdout.strip())
    assert out["plan_sha256"] == sat_plan["plan_sha256"]
    assert out["count"] == 12
