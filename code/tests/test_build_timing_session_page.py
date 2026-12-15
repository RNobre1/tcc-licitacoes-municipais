"""Tests for build_timing_session_page (R3 timing session plan and page)."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from collections import Counter
from pathlib import Path

import pytest
from django.core.management import CommandError, call_command


def _sample_items() -> list[dict[str, str]]:
    return [
        {"process": "PROC-01", "item": "I01", "description": "Caneta esferografica azul"},
        {"process": "PROC-01", "item": "I02", "description": "Papel sulfite A4 75g"},
        {"process": "PROC-01", "item": "I03", "description": "Grampeador de mesa 26/6"},
        {"process": "PROC-02", "item": "I01", "description": "Toner impressora laser preto"},
        {"process": "PROC-02", "item": "I02", "description": "Pasta arquivo morto oficio"},
        {"process": "PROC-02", "item": "I03", "description": "Fita adesiva transparente 45mm"},
        {"process": "PROC-02", "item": "I04", "description": "Etiqueta adesiva branca"},
        {"process": "PROC-03", "item": "I01", "description": "Cafe torrado e moido 500g"},
        {"process": "PROC-03", "item": "I02", "description": "Acucar cristal pacote 5kg"},
        {"process": "PROC-03", "item": "I03", "description": "Copo descartavel 200ml"},
        {"process": "PROC-03", "item": "I04", "description": "Agua mineral garrafao 20L"},
        {"process": "PROC-03", "item": "I05", "description": "Guardanapo de papel 20x20"},
    ]


def test_plan_seeded_determinism_and_uniqueness():
    from evaluation.battery.timing_session_page import create_timing_session_plan

    items = _sample_items()
    plan_a = create_timing_session_plan(items, seed=42)
    plan_b = create_timing_session_plan(items, seed=42)
    plan_c = create_timing_session_plan(items, seed=99)

    assert plan_a["seed"] == 42
    assert plan_a["plan_sha256"] == plan_b["plan_sha256"]
    assert plan_a == plan_b
    assert plan_a["plan_sha256"] != plan_c["plan_sha256"]
    assert plan_a["input_sha256"] == plan_c["input_sha256"]

    # Every input item appears exactly once
    plan_keys = [(entry["process"], entry["item"], entry["description"]) for entry in plan_a["items"]]
    input_keys = [(entry["process"], entry["item"], entry["description"]) for entry in items]
    assert len(plan_keys) == len(input_keys)
    assert set(plan_keys) == set(input_keys)


def test_plan_half_split_per_process_including_odd_n():
    from evaluation.battery.timing_session_page import create_timing_session_plan

    items = [
        {"process": "EVEN-6", "item": f"E{i}", "description": f"Even item {i}"}
        for i in range(1, 7)
    ] + [
        {"process": "ODD-5", "item": f"O{i}", "description": f"Odd item {i}"}
        for i in range(1, 6)
    ]

    plan = create_timing_session_plan(items, seed=7)
    counts: dict[str, Counter[str]] = {}
    for entry in plan["items"]:
        counts.setdefault(entry["process"], Counter())[entry["condition"]] += 1

    assert counts["EVEN-6"]["system"] == 3
    assert counts["EVEN-6"]["current_tool"] == 3
    assert sorted(counts["ODD-5"].values()) == [2, 3]


@pytest.mark.parametrize(
    ("count", "expected_sizes"),
    [
        (7, [4, 3]),
        (10, [5, 5]),
        (11, [4, 4, 3]),
        (3, [3]),
        (1, [1]),
    ],
)
def test_block_sizes_balanced_up_to_five(count: int, expected_sizes: list[int]):
    from evaluation.battery.timing_session_page import (
        create_timing_session_plan,
        split_into_balanced_blocks,
    )

    blocks = split_into_balanced_blocks(list(range(count)), max_size=5)
    assert [len(b) for b in blocks] == expected_sizes
    assert [x for b in blocks for x in b] == list(range(count))

    # Also verify inside a full plan where each condition gets exactly `count` items
    items = [
        {"process": "PROC-X", "item": f"X{i:02d}", "description": f"Desc {i}"}
        for i in range(2 * count)
    ]
    plan = create_timing_session_plan(items, seed=123)
    block_sizes_by_cond: dict[str, list[int]] = {"system": [], "current_tool": []}
    for pair in plan["pairs"]:
        for blk in pair["blocks"]:
            block_sizes_by_cond[blk["condition"]].append(len(blk["items"]))

    assert sorted(block_sizes_by_cond["system"], reverse=True) == expected_sizes
    assert sorted(block_sizes_by_cond["current_tool"], reverse=True) == expected_sizes


def test_pairing_including_unpartnered_block_and_breaks_every_two_pairs():
    from evaluation.battery.timing_session_page import create_timing_session_plan

    # Process A has 11 items -> split 6 and 5 -> 2 blocks (3+3) vs 1 block (5)
    #   -> 1 partnered pair + 1 unpartnered pair
    # Process B has 8 items -> split 4 and 4 -> 1 block vs 1 block -> 1 partnered pair
    # Process C has 12 items -> split 6 and 6 -> 2 blocks (3+3) vs 2 blocks (3+3) -> 2 partnered pairs
    # Total pairs = 5 -> breaks after pairs 2 and 4.
    items = (
        [
            {"process": "PROC-A", "item": f"A{i:02d}", "description": f"Item A{i}"}
            for i in range(11)
        ]
        + [
            {"process": "PROC-B", "item": f"B{i:02d}", "description": f"Item B{i}"}
            for i in range(8)
        ]
        + [
            {"process": "PROC-C", "item": f"C{i:02d}", "description": f"Item C{i}"}
            for i in range(12)
        ]
    )
    plan = create_timing_session_plan(items, seed=42)

    assert plan["pairs_count"] == 5
    assert plan["break_after_pairs"] == [2, 4]

    unpartnered = [p for p in plan["pairs"] if len(p["blocks"]) == 1]
    partnered = [p for p in plan["pairs"] if len(p["blocks"]) == 2]
    assert len(unpartnered) == 1
    assert unpartnered[0]["process"] == "PROC-A"
    assert len(partnered) == 4

    for p in partnered:
        conds = {blk["condition"] for blk in p["blocks"]}
        assert conds == {"system", "current_tool"}

    # Check break_after flags on pairs
    assert [p["pair"] for p in plan["pairs"] if p["break_after"]] == [2, 4]

    # Sequential 1-based pair and block numbers in plan["items"]
    seen_blocks: list[int] = []
    seen_pairs: list[int] = []
    for idx, item in enumerate(plan["items"], start=1):
        assert item["index"] == idx
        seen_blocks.append(item["block"])
        seen_pairs.append(item["pair"])
    assert seen_blocks == sorted(seen_blocks)
    assert seen_pairs == sorted(seen_pairs)
    assert set(seen_pairs) == {1, 2, 3, 4, 5}


def test_plan_never_reads_anything_except_process_item_description(tmp_path: Path):
    from evaluation.battery.timing_session_page import build_timing_session_page

    clean_items = _sample_items()
    noisy_items = [
        {
            **row,
            "secret_hint": f"DO_NOT_READ_{idx}",
            "expected_seconds": 12.5 + idx,
            "ground_truth": ["pncp-1", "pncp-2"],
        }
        for idx, row in enumerate(clean_items)
    ]

    clean_in = tmp_path / "clean.json"
    noisy_in = tmp_path / "noisy.json"
    clean_in.write_text(json.dumps(clean_items, ensure_ascii=False), encoding="utf-8")
    noisy_in.write_text(json.dumps(noisy_items, ensure_ascii=False), encoding="utf-8")

    res_clean = build_timing_session_page(
        input_path=clean_in,
        plan_output_path=tmp_path / "clean_plan.json",
        output_path=tmp_path / "clean.html",
        seed=17,
    )
    res_noisy = build_timing_session_page(
        input_path=noisy_in,
        plan_output_path=tmp_path / "noisy_plan.json",
        output_path=tmp_path / "noisy.html",
        seed=17,
    )

    assert res_clean["plan_sha256"] == res_noisy["plan_sha256"]
    assert res_clean["input_sha256"] == res_noisy["input_sha256"]

    noisy_plan_text = (tmp_path / "noisy_plan.json").read_text(encoding="utf-8")
    noisy_html_text = (tmp_path / "noisy.html").read_text(encoding="utf-8")
    for forbidden in ("secret_hint", "DO_NOT_READ", "expected_seconds", "ground_truth"):
        assert forbidden not in noisy_plan_text
        assert forbidden not in noisy_html_text


@pytest.mark.parametrize(
    "bad_payload",
    [
        [],
        [{"process": "", "item": "I1", "description": "Desc"}],
        [{"process": "P1", "item": "   ", "description": "Desc"}],
        [{"process": "P1", "item": "I1", "description": ""}],
        [
            {"process": "P1", "item": "I1", "description": "A"},
            {"process": "P1", "item": "I1", "description": "B"},
        ],
        [{"process": "P1", "item": "I1", "description": "Only one item"}],
        [
            {"process": "P1", "item": "I1", "description": "A"},
            {"process": "P1", "item": "I2", "description": "B"},
            {"process": "P2", "item": "I1", "description": "Only one in P2"},
        ],
    ],
)
def test_plan_validation_refuses_invalid_inputs(tmp_path: Path, bad_payload):
    from evaluation.battery.timing_session_page import build_timing_session_page

    in_path = tmp_path / "bad.json"
    in_path.write_text(json.dumps(bad_payload, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(ValueError):
        build_timing_session_page(input_path=in_path)


def test_page_safe_embedding_portuguese_labels_no_network_and_rehearsal(tmp_path: Path):
    placeholders = (
        "__TITLE__ __HEADING__ __REHEARSAL_BANNER__ __PLAN_DATA__ "
        "__PLAN_SHA256__ __STORAGE_KEY__ __IS_REHEARSAL__ __EXPORT_NAME__"
    )
    adversarial = [
        {
            "process": "PROC-XSS",
            "item": "I01",
            "description": f"Item <!--<ScRiPt> </script> & > \u2028\u2029 {placeholders}",
        },
        {
            "process": "PROC-XSS",
            "item": "I02",
            "description": "<img src=x onerror=alert(1)> </script> normal",
        },
    ]
    in_path = tmp_path / "items.json"
    in_path.write_text(json.dumps(adversarial, ensure_ascii=False), encoding="utf-8")

    plan_path = tmp_path / "plano.json"
    html_path = tmp_path / "sessao.html"
    call_command(
        "build_timing_session_page",
        str(in_path),
        plan_output=str(plan_path),
        output=str(html_path),
        seed=11,
    )

    assert plan_path.is_file()
    assert html_path.is_file()
    plan_data = json.loads(plan_path.read_text(encoding="utf-8"))
    html_text = html_path.read_text(encoding="utf-8")

    # Zero network fetch / external URLs
    assert "http://" not in html_text
    assert "https://" not in html_text
    assert "fetch(" not in html_text
    assert "XMLHttpRequest" not in html_text
    assert "WebSocket" not in html_text

    # Exactly one <script> and one </script>
    assert len(re.findall(r"<script\b", html_text, flags=re.IGNORECASE)) == 1
    assert len(re.findall(r"</script\b", html_text, flags=re.IGNORECASE)) == 1

    match = re.search(
        r"const PLAN = (?P<data>.*?);\nconst PLAN_SHA256 = ", html_text, flags=re.DOTALL
    )
    assert match is not None
    raw_json_slice = match.group("data")
    assert "<" not in raw_json_slice
    assert ">" not in raw_json_slice
    assert "&" not in raw_json_slice
    assert "\u2028" not in raw_json_slice
    assert "\u2029" not in raw_json_slice

    embedded_plan = json.loads(raw_json_slice)
    assert embedded_plan["plan_sha256"] == plan_data["plan_sha256"]
    descs = {row["item"]: row["description"] for row in embedded_plan["items"]}
    assert descs["I01"] == adversarial[0]["description"]
    assert descs["I02"] == adversarial[1]["description"]

    # Portuguese labels and controls
    for label in (
        "Pesquisar no:",
        "Sistema",
        "banco de preços",
        "Iniciar",
        "Candidato +1",
        "Candidato −1",
        "Pausar",
        "Retomar",
        "Pronto",
        "Sem preço",
        "Desfazer último evento",
        "Observação",
        "Exportar",
        "localStorage",
        "performance.now()",
        "Date.now()",
    ):
        assert label in html_text

    # Normal build must NOT carry ENSAIO banner or rehearsal: true
    assert "ENSAIO" not in html_text
    assert "const IS_REHEARSAL = false;" in html_text

    # Rehearsal build
    reh_html_path = tmp_path / "sessao-ensaio.html"
    reh_plan_path = tmp_path / "plano-ensaio.json"
    call_command(
        "build_timing_session_page",
        input=str(in_path),
        plan_output=str(reh_plan_path),
        output=str(reh_html_path),
        seed=11,
        rehearsal=True,
    )
    reh_html = reh_html_path.read_text(encoding="utf-8")
    assert "ENSAIO" in reh_html
    assert "const IS_REHEARSAL = true;" in reh_html


def test_command_rejects_mismatched_positional_and_flag_input(tmp_path: Path):
    a = tmp_path / "a.json"
    b = tmp_path / "b.json"
    a.write_text("[]", encoding="utf-8")
    b.write_text("[]", encoding="utf-8")
    with pytest.raises(CommandError, match="different paths"):
        call_command("build_timing_session_page", str(a), input=str(b))


@pytest.mark.skipif(shutil.which("node") is None, reason="node runtime not installed")
def test_page_js_state_machine_flow_in_node(tmp_path: Path):
    from evaluation.battery.timing_session_page import build_timing_session_page

    # 12 items -> 3 processes x 4 items -> 3 pairs (includes multi-item pairs and break prompt)
    items = (
        [
            {"process": "P1", "item": f"I{i}", "description": f"Descricao P1 item {i}"}
            for i in range(1, 5)
        ]
        + [
            {"process": "P2", "item": f"I{i}", "description": f"Descricao P2 item {i}"}
            for i in range(1, 5)
        ]
        + [
            {"process": "P3", "item": f"I{i}", "description": f"Descricao P3 item {i}"}
            for i in range(1, 5)
        ]
    )
    in_path = tmp_path / "items.json"
    in_path.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")
    html_path = tmp_path / "sessao.html"
    res = build_timing_session_page(
        input_path=in_path,
        plan_output_path=tmp_path / "plano.json",
        output_path=html_path,
        seed=42,
        rehearsal=False,
    )
    html_text = html_path.read_text(encoding="utf-8")

    # Extract embedded script and run the full interactive sequence in node.
    script_match = re.search(r"<script>\n(?P<body>.*)\n</script>", html_text, flags=re.DOTALL)
    assert script_match is not None
    js_body = script_match.group("body")

    harness = (
        """
const storageMap = new Map();
let fakeEpoch = 1700000000000;
let fakePerf = 1000;

globalThis.Date = class extends Date {
  static now() { return fakeEpoch; }
  constructor(...args) { super(args.length ? args[0] : fakeEpoch); }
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
        + js_body
        + """
const eng = globalThis.__TIMING_ENGINE__;
if (!eng) throw new Error("Missing __TIMING_ENGINE__");

const state = eng.createInitialState();
if (eng.isDescriptionVisible(state)) {
  throw new Error("Description should be hidden before Iniciar");
}
eng.startCurrentItem(state);
if (!eng.isDescriptionVisible(state)) {
  throw new Error("Description should be visible after Iniciar");
}

// Two candidates (+1, +1, -1, +1 -> 2)
fakePerf += 2000; fakeEpoch += 2000;
eng.addCandidate(state, 1);
fakePerf += 1000; fakeEpoch += 1000;
eng.addCandidate(state, 1);
fakePerf += 500; fakeEpoch += 500;
eng.addCandidate(state, -1);
fakePerf += 500; fakeEpoch += 500;
eng.addCandidate(state, 1);
if (state.current.candidates !== 2) {
  throw new Error("Expected 2 candidates, got " + state.current.candidates);
}

// Pause 5000ms and resume
fakePerf += 1000; fakeEpoch += 1000;
eng.pauseCurrentItem(state);
fakePerf += 5000; fakeEpoch += 5000;
eng.resumeCurrentItem(state);

// Undo last event (undo resume -> paused), then resume again after 1000ms
eng.undoLastEvent(state);
if (state.current.status !== "paused") {
  throw new Error("Expected paused after undoing resume");
}
fakePerf += 1000; fakeEpoch += 1000;
eng.resumeCurrentItem(state);

// 2000ms more active, then Pronto -> prices_chosen = 3
fakePerf += 2000; fakeEpoch += 2000;
eng.beginDonePrompt(state);
// Extra 4000ms spent typing prices should NOT count toward active_seconds
fakePerf += 4000; fakeEpoch += 4000;
eng.confirmDone(state, 3, "obs item 1");

if (state.completed.length !== 1) throw new Error("Expected 1 completed item");
const rec0 = state.completed[0];
// Active time: 2000+1000+500+500+1000+2000 = 7000ms = 7.0s; paused = 5000+1000 = 6000ms = 6.0s
if (Math.abs(rec0.active_seconds - 7.0) > 1e-6) {
  throw new Error("Unexpected active_seconds: " + rec0.active_seconds);
}
if (Math.abs(rec0.paused_seconds - 6.0) > 1e-6) {
  throw new Error("Unexpected paused_seconds: " + rec0.paused_seconds);
}
if (rec0.pauses_count !== 1) throw new Error("Unexpected pauses_count: " + rec0.pauses_count);
if (rec0.examined_candidates !== 2) {
  throw new Error("Unexpected candidates: " + rec0.examined_candidates);
}
if (rec0.outcome !== "done" || rec0.prices_chosen !== 3 || rec0.reached_three !== true) {
  throw new Error("Unexpected outcome/prices: " + JSON.stringify(rec0));
}
if (rec0.observation !== "obs item 1") throw new Error("Observation lost");

// Mid-pair warning check
const pair1Count = PLAN.items.filter(x => x.pair === rec0.pair).length;
if (pair1Count > 1 && !eng.isMidPair(state)) {
  throw new Error("Expected mid-pair warning after completing first item of multi-item pair");
}

// Item 1: start, undo start -> idle, start again, Sem preco
eng.startCurrentItem(state);
eng.undoLastEvent(state);
if (state.current.status !== "idle") throw new Error("Expected idle after undoing start");
eng.startCurrentItem(state);
fakePerf += 3500; fakeEpoch += 3500;
eng.markNoPrice(state, "");
const rec1 = state.completed[1];
if (rec1.outcome !== "no_price" || rec1.prices_chosen !== 0 || rec1.reached_three !== false) {
  throw new Error("Unexpected no_price record: " + JSON.stringify(rec1));
}
if (Math.abs(rec1.active_seconds - 3.5) > 1e-6) {
  throw new Error("Unexpected active_seconds for no_price");
}

const exported = eng.buildExportPayload(state);
console.log(JSON.stringify({
  plan_sha256: exported.plan_sha256,
  rehearsal: exported.rehearsal,
  items_count: exported.items.length,
  first: exported.items[0],
  second: exported.items[1],
}));
"""
    )
    proc = subprocess.run(
        ["node", "-e", harness],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"node failed:\nSTDOUT:{proc.stdout}\nSTDERR:{proc.stderr}"
    out = json.loads(proc.stdout.strip())
    assert out["plan_sha256"] == res["plan_sha256"]
    assert out["rehearsal"] is False
    assert out["items_count"] == 2
    assert out["first"]["outcome"] == "done"
    assert out["second"]["outcome"] == "no_price"
