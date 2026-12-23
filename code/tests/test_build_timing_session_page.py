"""Tests for build_timing_session_page (R3 timing session plan and page)."""

from __future__ import annotations

import json
import random
import re
import shutil
import subprocess
from collections import Counter
from pathlib import Path

import pytest
from django.core.management import CommandError, call_command


def _sample_items() -> list[dict[str, str]]:
    return [
        {"procurement": "PROC-01", "item": "I01", "description": "Caneta esferografica azul"},
        {"procurement": "PROC-01", "item": "I02", "description": "Papel sulfite A4 75g"},
        {"procurement": "PROC-01", "item": "I03", "description": "Grampeador de mesa 26/6"},
        {"procurement": "PROC-02", "item": "I01", "description": "Toner impressora laser preto"},
        {"procurement": "PROC-02", "item": "I02", "description": "Pasta arquivo morto oficio"},
        {"procurement": "PROC-02", "item": "I03", "description": "Fita adesiva transparente 45mm"},
        {"procurement": "PROC-02", "item": "I04", "description": "Etiqueta adesiva branca"},
        {"procurement": "PROC-03", "item": "I01", "description": "Cafe torrado e moido 500g"},
        {"procurement": "PROC-03", "item": "I02", "description": "Acucar cristal pacote 5kg"},
        {"procurement": "PROC-03", "item": "I03", "description": "Copo descartavel 200ml"},
        {"procurement": "PROC-03", "item": "I04", "description": "Agua mineral garrafao 20L"},
        {"procurement": "PROC-03", "item": "I05", "description": "Guardanapo de papel 20x20"},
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


def test_plan_seeded_determinism_permutation_invariance_and_hashes():
    from evaluation.battery.timing_session_page import create_timing_session_plan

    items = _sample_items()
    plan_a = create_timing_session_plan(items, seed=42)
    plan_b = create_timing_session_plan(items, seed=42)
    plan_c = create_timing_session_plan(items, seed=99)

    assert plan_a["seed"] == 42
    assert plan_a["rehearsal"] is False
    assert plan_a["plan_sha256"] == plan_b["plan_sha256"]
    assert plan_a == plan_b
    # P10: changing seed must change plan_sha256
    assert plan_a["plan_sha256"] != plan_c["plan_sha256"]
    assert plan_a["input_sha256"] == plan_c["input_sha256"]

    # P6 & P7 & M4: permuting items and procurements gives identical plan and hashes
    reversed_items = list(reversed(items))
    interleaved = [items[i] for i in range(0, len(items), 2)] + [
        items[i] for i in range(1, len(items), 2)
    ]
    plan_rev = create_timing_session_plan(reversed_items, seed=42)
    plan_int = create_timing_session_plan(interleaved, seed=42)
    assert plan_rev["input_sha256"] == plan_a["input_sha256"]
    assert plan_rev["plan_sha256"] == plan_a["plan_sha256"]
    assert plan_rev == plan_a
    assert plan_int == plan_a

    # P9: changing a description changes input_sha256 (and plan_sha256)
    edited = [dict(row) for row in items]
    edited[0]["description"] = "Caneta esferografica preta"
    plan_edited = create_timing_session_plan(edited, seed=42)
    assert plan_edited["input_sha256"] != plan_a["input_sha256"]
    assert plan_edited["plan_sha256"] != plan_a["plan_sha256"]

    # Every input item appears exactly once, keyed by procurement (never 'process')
    for entry in plan_a["items"]:
        assert "process" not in entry
        assert "procurement" in entry
    for pair in plan_a["pairs"]:
        assert "process" not in pair
        assert "procurement" in pair

    plan_keys = [
        (entry["procurement"], entry["item"], entry["description"]) for entry in plan_a["items"]
    ]
    input_keys = [(entry["procurement"], entry["item"], entry["description"]) for entry in items]
    assert len(plan_keys) == len(input_keys)
    assert set(plan_keys) == set(input_keys)


def test_p10_identical_plan_layout_with_different_seeds_has_distinct_plan_sha256():
    """P10: even on 2 items where two seeds yield identical layout, plan_sha256 must differ."""
    from evaluation.battery.timing_session_page import create_timing_session_plan

    minimal = [
        {"procurement": "P1", "item": "I1", "description": "Item A"},
        {"procurement": "P1", "item": "I2", "description": "Item B"},
    ]
    plan_ref = create_timing_session_plan(minimal, seed=1)
    matching_other = None
    for candidate_seed in range(2, 100):
        candidate = create_timing_session_plan(minimal, seed=candidate_seed)
        if candidate["items"] == plan_ref["items"] and candidate["pairs"] == plan_ref["pairs"]:
            matching_other = candidate
            break

    assert matching_other is not None, "Expected to find a second seed with identical 2-item layout"
    assert matching_other["seed"] != plan_ref["seed"]
    assert matching_other["plan_sha256"] != plan_ref["plan_sha256"]


def test_plan_half_split_per_procurement_including_odd_n():
    from evaluation.battery.timing_session_page import create_timing_session_plan

    items = [
        {"procurement": "EVEN-6", "item": f"E{i}", "description": f"Even item {i}"}
        for i in range(1, 7)
    ] + [
        {"procurement": "ODD-5", "item": f"O{i}", "description": f"Odd item {i}"}
        for i in range(1, 6)
    ]

    plan = create_timing_session_plan(items, seed=7)
    counts: dict[str, Counter[str]] = {}
    for entry in plan["items"]:
        counts.setdefault(entry["procurement"], Counter())[entry["condition"]] += 1

    assert counts["EVEN-6"]["system"] == 3
    assert counts["EVEN-6"]["current_tool"] == 3
    assert sorted(counts["ODD-5"].values()) == [2, 3]


def test_plan_randomness_odd_coin_pair_shuffle_and_in_pair_order_across_seeds():
    from evaluation.battery.timing_session_page import create_timing_session_plan

    items = (
        [
            {"procurement": "P1", "item": f"A{i}", "description": f"Desc A{i}"}
            for i in range(1, 4)  # odd n=3 -> 2/1 split
        ]
        + [
            {"procurement": "P2", "item": f"B{i}", "description": f"Desc B{i}"}
            for i in range(1, 5)  # n=4 -> partnered pair
        ]
        + [
            {"procurement": "P3", "item": f"C{i}", "description": f"Desc C{i}"}
            for i in range(1, 5)  # n=4 -> partnered pair
        ]
    )

    p1_odd_sys_counts: set[int] = set()
    pair_procurement_orders: set[tuple[str, ...]] = set()
    in_pair_orders: set[tuple[str, ...]] = set()

    for seed in range(1, 41):
        plan = create_timing_session_plan(items, seed=seed)
        p1_sys = sum(
            1 for it in plan["items"] if it["procurement"] == "P1" and it["condition"] == "system"
        )
        p1_odd_sys_counts.add(p1_sys)
        pair_procurement_orders.add(tuple(p["procurement"] for p in plan["pairs"]))
        for p in plan["pairs"]:
            if len(p["blocks"]) == 2:
                in_pair_orders.add(tuple(b["condition"] for b in p["blocks"]))

    # P2: odd item hits both conditions (P1 has 2 system or 1 system)
    assert p1_odd_sys_counts == {1, 2}
    # P4: pairs shuffled across procurements (more than one order observed)
    assert len(pair_procurement_orders) > 1
    # P5: condition order inside pairs varies between both orientations
    assert in_pair_orders == {("system", "current_tool"), ("current_tool", "system")}


@pytest.mark.parametrize(
    ("count", "expected_sizes"),
    [
        (7, [3, 2, 2]),
        (6, [3, 3]),
        (5, [3, 2]),
        (4, [2, 2]),
        (3, [3]),
        (1, [1]),
    ],
)
def test_block_sizes_balanced_up_to_max_block_items(count: int, expected_sizes: list[int]):
    from evaluation.battery.timing_session_page import (
        MAX_BLOCK_ITEMS,
        create_timing_session_plan,
        split_into_balanced_blocks,
    )

    assert MAX_BLOCK_ITEMS == 3
    blocks = split_into_balanced_blocks(list(range(count)))
    assert [len(b) for b in blocks] == expected_sizes
    assert [x for b in blocks for x in b] == list(range(count))

    items = [
        {"procurement": "PROC-X", "item": f"X{i:02d}", "description": f"Desc {i}"}
        for i in range(2 * count)
    ]
    plan = create_timing_session_plan(items, seed=123)
    block_sizes_by_cond: dict[str, list[int]] = {"system": [], "current_tool": []}
    for pair in plan["pairs"]:
        for blk in pair["blocks"]:
            block_sizes_by_cond[blk["condition"]].append(len(blk["items"]))

    assert sorted(block_sizes_by_cond["system"], reverse=True) == expected_sizes
    assert sorted(block_sizes_by_cond["current_tool"], reverse=True) == expected_sizes


def test_plan_for_23_and_17_items_two_procurements_has_14_blocks_7_pairs_and_3_breaks():
    from evaluation.battery.timing_session_page import create_timing_session_plan

    items = [
        {"procurement": "Processo 1", "item": f"P1-{i:02d}", "description": f"Item 1-{i}"}
        for i in range(1, 24)
    ] + [
        {"procurement": "Processo 2", "item": f"P2-{i:02d}", "description": f"Item 2-{i}"}
        for i in range(1, 18)
    ]

    for seed in (1, 42, 99):
        plan = create_timing_session_plan(items, seed=seed)
        assert plan["items_count"] == 40
        assert plan["blocks_count"] == 14
        assert plan["pairs_count"] == 7
        assert plan["break_after_pairs"] == [2, 4, 6]

        for pair in plan["pairs"]:
            for blk in pair["blocks"]:
                assert 1 <= len(blk["items"]) <= 3

        cond_counts: dict[str, dict[str, int]] = {
            "Processo 1": {"system": 0, "current_tool": 0},
            "Processo 2": {"system": 0, "current_tool": 0},
        }
        for entry in plan["items"]:
            cond_counts[entry["procurement"]][entry["condition"]] += 1

        assert sorted(cond_counts["Processo 1"].values()) == [11, 12]
        assert sorted(cond_counts["Processo 2"].values()) == [8, 9]


def test_block_size_and_balance_property_for_arbitrary_valid_inputs():
    from evaluation.battery.timing_session_page import (
        MAX_BLOCK_ITEMS,
        create_timing_session_plan,
    )

    rng = random.Random(20261222)
    configs = [
        [2],
        [3],
        [23, 17],
        [2, 7, 13, 20],
        *[sorted(rng.choices(range(2, 26), k=rng.randint(1, 5))) for _ in range(15)],
    ]
    for cfg_idx, counts in enumerate(configs):
        items = [
            {
                "procurement": f"PROC-{p_idx}",
                "item": f"I{i:03d}",
                "description": f"Desc {p_idx}-{i}",
            }
            for p_idx, count in enumerate(counts, start=1)
            for i in range(1, count + 1)
        ]
        plan = create_timing_session_plan(items, seed=100 + cfg_idx)
        by_cell_sizes: dict[tuple[str, str], list[int]] = {}
        for pair in plan["pairs"]:
            for blk in pair["blocks"]:
                size = len(blk["items"])
                assert 1 <= size <= MAX_BLOCK_ITEMS
                by_cell_sizes.setdefault((pair["procurement"], blk["condition"]), []).append(size)

        for sizes in by_cell_sizes.values():
            assert max(sizes) - min(sizes) <= 1

        # Breaks occur every 2 pairs => at most 4 * MAX_BLOCK_ITEMS (12) items between breaks
        items_since_break = 0
        for pair in plan["pairs"]:
            items_since_break += sum(len(blk["items"]) for blk in pair["blocks"])
            assert items_since_break <= 4 * MAX_BLOCK_ITEMS
            if pair["break_after"]:
                items_since_break = 0


def test_pairing_including_unpartnered_block_and_breaks_every_two_pairs():
    from evaluation.battery.timing_session_page import create_timing_session_plan

    items = (
        [
            {"procurement": "PROC-A", "item": f"A{i:02d}", "description": f"Item A{i}"}
            for i in range(7)
        ]
        + [
            {"procurement": "PROC-B", "item": f"B{i:02d}", "description": f"Item B{i}"}
            for i in range(10)
        ]
        + [
            {"procurement": "PROC-C", "item": f"C{i:02d}", "description": f"Item C{i}"}
            for i in range(6)
        ]
    )
    plan = create_timing_session_plan(items, seed=42)

    assert plan["pairs_count"] == 5
    assert plan["break_after_pairs"] == [2, 4]

    unpartnered = [p for p in plan["pairs"] if len(p["blocks"]) == 1]
    partnered = [p for p in plan["pairs"] if len(p["blocks"]) == 2]
    assert len(unpartnered) == 1
    assert unpartnered[0]["procurement"] == "PROC-A"
    assert len(partnered) == 4

    for p in partnered:
        conds = {blk["condition"] for blk in p["blocks"]}
        assert conds == {"system", "current_tool"}

    assert [p["pair"] for p in plan["pairs"] if p["break_after"]] == [2, 4]

    seen_blocks: list[int] = []
    seen_pairs: list[int] = []
    for idx, item in enumerate(plan["items"], start=1):
        assert item["index"] == idx
        seen_blocks.append(item["block"])
        seen_pairs.append(item["pair"])
    assert seen_blocks == sorted(seen_blocks)
    assert seen_pairs == sorted(seen_pairs)
    assert set(seen_pairs) == {1, 2, 3, 4, 5}


def test_plan_never_reads_anything_except_procurement_item_description(tmp_path: Path):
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
        [{"procurement": "", "item": "I1", "description": "Desc"}],
        [{"procurement": "P1", "item": "   ", "description": "Desc"}],
        [{"procurement": "P1", "item": "I1", "description": ""}],
        [{"process": "P1", "item": "I1", "description": "Wrong key name"}],
        [
            {"procurement": "P1", "item": "I1", "description": "A"},
            {"procurement": "P1", "item": "I1", "description": "B"},
        ],
        [{"procurement": "P1", "item": "I1", "description": "Only one item"}],
        [
            {"procurement": "P1", "item": "I1", "description": "A"},
            {"procurement": "P1", "item": "I2", "description": "B"},
            {"procurement": "P2", "item": "I1", "description": "Only one in P2"},
        ],
    ],
)
def test_plan_validation_refuses_invalid_inputs(tmp_path: Path, bad_payload):
    from evaluation.battery.timing_session_page import build_timing_session_page

    in_path = tmp_path / "bad.json"
    in_path.write_text(json.dumps(bad_payload, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(ValueError):
        build_timing_session_page(input_path=in_path)


def test_n3_build_refuses_output_or_plan_output_inside_git_repo_except_dados_dominio(
    tmp_path: Path,
):
    """N3: build_timing_session_page refuses git repo outputs outside dados-dominio."""
    from evaluation.battery.timing_session_page import build_timing_session_page

    in_path = tmp_path / "items.json"
    in_path.write_text(
        json.dumps(
            [
                {"procurement": "P1", "item": "I1", "description": "SEGREDO_DESC_1"},
                {"procurement": "P1", "item": "I2", "description": "SEGREDO_DESC_2"},
            ],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    fake_repo = tmp_path / "repo_dir"
    (fake_repo / ".git").mkdir(parents=True)

    bad_html = fake_repo / "code" / "sessao.html"
    ok_plan = tmp_path / "ok_plano.json"
    with pytest.raises(ValueError, match="git repository|dados-dominio"):
        build_timing_session_page(
            input_path=in_path,
            plan_output_path=ok_plan,
            output_path=bad_html,
        )
    assert not bad_html.exists()
    assert not ok_plan.exists()

    bad_plan = fake_repo / "code" / "plano.json"
    ok_html = tmp_path / "ok_sessao.html"
    with pytest.raises(ValueError, match="git repository|dados-dominio"):
        build_timing_session_page(
            input_path=in_path,
            plan_output_path=bad_plan,
            output_path=ok_html,
        )
    assert not bad_plan.exists()
    assert not ok_html.exists()

    # Worktree .git file detection as well
    wt_repo = tmp_path / "wt_repo"
    wt_repo.mkdir()
    (wt_repo / ".git").write_text("gitdir: /some/worktree\n", encoding="utf-8")
    with pytest.raises(CommandError, match="git repository|dados-dominio"):
        call_command(
            "build_timing_session_page",
            str(in_path),
            output=str(wt_repo / "sessao.html"),
            plan_output=str(tmp_path / "wt_plano.json"),
        )

    # Allowed inside dados-dominio/ under git repo
    allowed_dir = fake_repo / "dados-dominio" / "r3"
    res = build_timing_session_page(
        input_path=in_path,
        plan_output_path=allowed_dir / "plano.json",
        output_path=allowed_dir / "sessao.html",
    )
    assert Path(res["plan_output_path"]).is_file()
    assert Path(res["output_path"]).is_file()


def test_page_safe_embedding_distinct_rehearsal_identity_and_labels(tmp_path: Path):
    placeholders = (
        "__TITLE__ __HEADING__ __REHEARSAL_BANNER__ __PLAN_DATA__ "
        "__PLAN_SHA256__ __STORAGE_KEY__ __IS_REHEARSAL__ __EXPORT_PREFIX__"
    )
    adversarial = [
        {
            "procurement": "PROC-XSS",
            "item": "I01",
            "description": f"Item <!--<ScRiPt> </script> & > \u2028\u2029 {placeholders}",
        },
        {
            "procurement": "PROC-XSS",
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
    assert embedded_plan["rehearsal"] is False

    # Portuguese labels and controls (including B2/B4/M2 + N1/N4 listeners)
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
        "Esta sessão foi alterada em outra aba; recarregue",
        "último export às",
        "last_alive_epoch_ms",
        "pagehide",
        "visibilitychange",
    ):
        assert label in html_text

    # Normal build must NOT carry ENSAIO banner or rehearsal: true
    assert "ENSAIO (treino" not in html_text
    assert "Sessão de tempo R3 (ENSAIO)" not in html_text
    assert "const IS_REHEARSAL = false;" in html_text
    # Prices field must NOT default to "3" (L6)
    assert 'numIn.value = "3"' not in html_text

    # B1 / J9: Rehearsal build on exact same input & seed has distinct plan_sha256 and STORAGE_KEY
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
    reh_plan = json.loads(reh_plan_path.read_text(encoding="utf-8"))
    reh_html = reh_html_path.read_text(encoding="utf-8")
    assert reh_plan["rehearsal"] is True
    assert reh_plan["plan_sha256"] != plan_data["plan_sha256"]

    real_key = re.search(r"const STORAGE_KEY = (?P<k>[^;]+);", html_text)
    reh_key = re.search(r"const STORAGE_KEY = (?P<k>[^;]+);", reh_html)
    assert real_key is not None and reh_key is not None
    assert real_key.group("k") != reh_key.group("k")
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

    items = (
        [
            {"procurement": "P1", "item": f"I{i}", "description": f"Descricao P1 item {i}"}
            for i in range(1, 5)
        ]
        + [
            {"procurement": "P2", "item": f"I{i}", "description": f"Descricao P2 item {i}"}
            for i in range(1, 5)
        ]
        + [
            {"procurement": "P3", "item": f"I{i}", "description": f"Descricao P3 item {i}"}
            for i in range(1, 5)
        ]
    )
    in_path = tmp_path / "items.json"
    in_path.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")
    html_path = tmp_path / "sessao.html"
    reh_html_path = tmp_path / "sessao-ensaio.html"
    res = build_timing_session_page(
        input_path=in_path,
        plan_output_path=tmp_path / "plano.json",
        output_path=html_path,
        seed=42,
        rehearsal=False,
    )
    build_timing_session_page(
        input_path=in_path,
        plan_output_path=tmp_path / "plano-ensaio.json",
        output_path=reh_html_path,
        seed=42,
        rehearsal=True,
    )

    js_body = _extract_js_body(html_path.read_text(encoding="utf-8"))
    reh_js_body = _extract_js_body(reh_html_path.read_text(encoding="utf-8"))

    # Run main interactive + B2 + B3 + B4 + M1 + M2 tests on real page JS
    harness = (
        _node_preamble()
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

// B2: Keyboard modifiers and repeat MUST be ignored; terminal keys f/s must have no shortcut
if (eng.handleKeydown(state, { key: "s", metaKey: true })) {
  throw new Error("Cmd+S must not act");
}
if (eng.handleKeydown(state, { key: "S", ctrlKey: true })) {
  throw new Error("Ctrl+S must not act");
}
if (eng.handleKeydown(state, { key: "p", ctrlKey: true })) {
  throw new Error("Ctrl+P must not pause");
}
if (eng.handleKeydown(state, { key: "=", metaKey: true })) {
  throw new Error("Cmd+= must not add candidate");
}
if (eng.handleKeydown(state, { key: "+", repeat: true })) {
  throw new Error("Repeated + must not add candidate");
}
if (eng.handleKeydown(state, { key: "f" }) || eng.handleKeydown(state, { key: "s" })) {
  throw new Error("Pronto and Sem preco must not have keyboard shortcuts");
}
if (state.current.status !== "running" || state.current.candidates !== 0) {
  throw new Error("Filtered keydowns mutated state");
}

// Allowed filtered shortcuts: +, -, p
fakePerf += 2000; fakeEpoch += 2000;
if (!eng.handleKeydown(state, { key: "+" })) throw new Error("+ shortcut failed");
fakePerf += 1000; fakeEpoch += 1000;
eng.addCandidate(state, 1);
fakePerf += 500; fakeEpoch += 500;
if (!eng.handleKeydown(state, { key: "-" })) throw new Error("- shortcut failed");
fakePerf += 500; fakeEpoch += 500;
eng.addCandidate(state, 1);
if (state.current.candidates !== 2) {
  throw new Error("Expected 2 candidates, got " + state.current.candidates);
}

// Pause via 'p' shortcut, resume after 5s, undo resume, wait 1s, resume via 'p'
fakePerf += 1000; fakeEpoch += 1000;
if (!eng.handleKeydown(state, { key: "p" })) throw new Error("p pause failed");
fakePerf += 5000; fakeEpoch += 5000;
if (!eng.handleKeydown(state, { key: "p" })) throw new Error("p resume failed");
eng.undoLastEvent(state);
if (state.current.status !== "paused") {
  throw new Error("Expected paused after undoing resume");
}
fakePerf += 1000; fakeEpoch += 1000;
eng.resumeCurrentItem(state);

// 2000ms active, then Pronto -> reject empty/invalid, confirm 2 (reached_three false!)
fakePerf += 2000; fakeEpoch += 2000;
eng.beginDonePrompt(state);
fakePerf += 4000; fakeEpoch += 4000;
if (eng.confirmDone(state, "", "x") !== null) throw new Error("Empty price must be rejected");
if (eng.confirmDone(state, -1, "x") !== null) throw new Error("Negative price must be rejected");
if (eng.confirmDone(state, 2.5, "x") !== null) throw new Error("Fractional price must be rejected");
eng.confirmDone(state, 2, "obs item 1");

if (state.completed.length !== 1) throw new Error("Expected 1 completed item");
const rec0 = state.completed[0];
// Active time: 2000+1000+500+500+1000+2000 = 7000ms = 7.0s; paused = 6000ms = 6.0s
if (Math.abs(rec0.active_seconds - 7.0) > 1e-6) {
  throw new Error("Unexpected active_seconds: " + rec0.active_seconds);
}
if (Math.abs(rec0.paused_seconds - 6.0) > 1e-6) {
  throw new Error("Unexpected paused_seconds: " + rec0.paused_seconds);
}
if (rec0.examined_candidates !== 2) {
  throw new Error("Unexpected candidates: " + rec0.examined_candidates);
}
// J10: prices_chosen=2 -> reached_three MUST be false
if (rec0.outcome !== "done" || rec0.prices_chosen !== 2 || rec0.reached_three !== false) {
  throw new Error("Expected reached_three=false for prices_chosen=2: " + JSON.stringify(rec0));
}
if ("process" in rec0 || !("procurement" in rec0)) {
  throw new Error("Expected procurement key instead of process");
}

// Mid-pair check
const pair1Count = PLAN.items.filter(x => x.pair === rec0.pair).length;
if (pair1Count > 1 && !eng.isMidPair(state)) {
  throw new Error("Expected mid-pair warning");
}

// B2: Two-step Sem preco: beginNoPricePrompt -> Cancel returns to running without losing time!
eng.startCurrentItem(state);
fakePerf += 3000; fakeEpoch += 3000;
if (!eng.beginNoPricePrompt(state)) throw new Error("beginNoPricePrompt failed");
if (state.current.status !== "confirming_no_price") {
  throw new Error("Expected confirming_no_price, got " + state.current.status);
}
// Cancelling returns to running without dropping elapsed active time
fakePerf += 2000; fakeEpoch += 2000;
eng.undoLastEvent(state);
if (state.current.status !== "running") {
  throw new Error("Expected running after cancelling Sem preco");
}
// Confirms only on second step; post-prompt wait does not count
fakePerf += 500; fakeEpoch += 500;
eng.beginNoPricePrompt(state);
fakePerf += 9000; fakeEpoch += 9000;
const rec1 = eng.confirmNoPrice(state, "nao achou");
if (!rec1 || rec1.outcome !== "no_price" || rec1.prices_chosen !== 0) {
  throw new Error("Unexpected no_price record: " + JSON.stringify(rec1));
}
// 3000 + 2000 + 500 = 5500ms = 5.5s (the 9000ms confirmation wait excluded)
if (Math.abs(rec1.active_seconds - 5.5) > 1e-6) {
  throw new Error("Unexpected active_seconds for no_price: " + rec1.active_seconds);
}

// Complete item 2 with prices_chosen=3 (reached_three === true!)
eng.startCurrentItem(state);
fakePerf += 1000; fakeEpoch += 1000;
eng.beginDonePrompt(state);
eng.confirmDone(state, 3, "");
if (state.completed[2].reached_three !== true) {
  throw new Error("Expected reached_three=true for prices_chosen=3");
}

// M2: Filename with YYYYMMDD-HHMM and unexported tracking
const fnReal = eng.formatExportFilename(new Date(2027, 0, 10, 14, 5, 0));
if (fnReal !== "sessao-tempo-r3-20270110-1405.json") {
  throw new Error("Unexpected filename: " + fnReal);
}
if (!eng.hasUnexportedItems(state)) throw new Error("Expected unexported items before export");
const expPayload = eng.recordExport(state, new Date(2027, 0, 10, 14, 5, 0));
if (eng.hasUnexportedItems(state)) {
  throw new Error("Expected no unexported items right after export");
}
if (!state.lastExport || state.lastExport.hhmm !== "14:05" || state.lastExport.count !== 3) {
  throw new Error("Unexpected lastExport: " + JSON.stringify(state.lastExport));
}

// M1: Import errors (invalid JSON, wrong plan, wrong rehearsal, gap, older than current progress)
const badJson = eng.importExportPayload(state, "{not-json");
if (badJson.ok || !badJson.error) throw new Error("Should refuse invalid JSON");

const wrongReh = eng.importExportPayload(state, JSON.stringify({
  plan_sha256: PLAN_SHA256, rehearsal: true, items: expPayload.items
}));
if (wrongReh.ok || !wrongReh.error.includes("ENSAIO")) {
  throw new Error("Refuse mismatched rehearsal message: " + JSON.stringify(wrongReh));
}

const wrongPlan = eng.importExportPayload(state, JSON.stringify({
  plan_sha256: "f".repeat(64), rehearsal: false, items: expPayload.items
}));
if (wrongPlan.ok || !wrongPlan.error.includes("plano")) {
  throw new Error("Should refuse wrong plan");
}

const gapImport = eng.importExportPayload(state, JSON.stringify({
  plan_sha256: PLAN_SHA256, rehearsal: false, items: [expPayload.items[0], expPayload.items[2]]
}));
if (gapImport.ok || !gapImport.error.includes("2")) {
  throw new Error("Should refuse gap and name missing position 2: " + JSON.stringify(gapImport));
}

const olderImport = eng.importExportPayload(state, JSON.stringify({
  plan_sha256: PLAN_SHA256, rehearsal: false, items: [expPayload.items[0]]
}));
if (olderImport.ok || !olderImport.error) {
  throw new Error("Should refuse older export with fewer items than current progress (3)");
}

// B4: Two tabs (version check + storage event lock)
const tabA = eng.loadState(fakePerf, fakeEpoch);
const tabB = eng.loadState(fakePerf, fakeEpoch);
// Tab A advances by completing item 3
eng.startCurrentItem(tabA);
fakePerf += 1500; fakeEpoch += 1500;
eng.beginDonePrompt(tabA);
eng.confirmDone(tabA, 3, "");
const storedAfterA = JSON.parse(storageMap.get(STORAGE_KEY));
if (storedAfterA.items_count && storedAfterA.completed.length !== 4) {
  throw new Error("Expected 4 completed in storage");
}
// Tab B still has old version; trying to start an item MUST be refused without overwriting storage
const wroteStale = eng.startCurrentItem(tabB);
if (wroteStale || !tabB.tabLocked) {
  throw new Error("Stale tabB write must be refused and lock tabB");
}
const storedCheck = JSON.parse(storageMap.get(STORAGE_KEY));
if (storedCheck.completed.length !== 4) {
  throw new Error("Stale tabB overwrote newer storage!");
}
if (!String(tabB.lockReason || "").includes("Esta sessão foi alterada em outra aba; recarregue")) {
  throw new Error("Unexpected lockReason: " + tabB.lockReason);
}

// Storage event listener test on fresh tabC
const tabC = eng.loadState(fakePerf, fakeEpoch);
eng.startCurrentItem(tabA);
eng.handleStorageEvent(tabC, { key: STORAGE_KEY, newValue: storageMap.get(STORAGE_KEY) });
if (!tabC.tabLocked || eng.addCandidate(tabC, 1)) {
  throw new Error("Storage event must lock tabC and block further mutations");
}

console.log(JSON.stringify({
  plan_sha256: expPayload.plan_sha256,
  rehearsal: expPayload.rehearsal,
  items_count: expPayload.items.length,
  rec0_r3: rec0.reached_three,
  rec2_r3: state.completed[2].reached_three,
}));
"""
    )
    proc = subprocess.run(["node", "-e", harness], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"node failed:\nSTDOUT:{proc.stdout}\nSTDERR:{proc.stderr}"
    out = json.loads(proc.stdout.strip())
    assert out["plan_sha256"] == res["plan_sha256"]
    assert out["rehearsal"] is False
    assert out["items_count"] == 3
    assert out["rec0_r3"] is False
    assert out["rec2_r3"] is True

    # J8: Rehearsal page export must stamp rehearsal: true
    reh_harness = (
        _node_preamble()
        + reh_js_body
        + """
const eng = globalThis.__TIMING_ENGINE__;
const s = eng.createInitialState();
const exp = eng.buildExportPayload(s);
if (exp.rehearsal !== true) throw new Error("Rehearsal export must have rehearsal=true");
const fn = eng.formatExportFilename(new Date(2027, 0, 10, 9, 30, 0));
if (fn !== "sessao-tempo-ensaio-20270110-0930.json") {
  throw new Error("Unexpected rehearsal filename: " + fn);
}
"""
    )
    proc_reh = subprocess.run(
        ["node", "-e", reh_harness], capture_output=True, text=True, check=False
    )
    assert proc_reh.returncode == 0, (
        f"node rehearsal failed:\nSTDOUT:{proc_reh.stdout}\nSTDERR:{proc_reh.stderr}"
    )


@pytest.mark.skipif(shutil.which("node") is None, reason="node runtime not installed")
def test_page_js_reloads_between_boots_short_vs_long_gap_in_node(tmp_path: Path):
    """Test same-boot perf delta, short cross-boot gap <=60s (J5/J6/J11), and long gap >60s (B3)."""
    from evaluation.battery.timing_session_page import build_timing_session_page

    items = [
        {"procurement": "P1", "item": f"I{i}", "description": f"Item {i}"} for i in range(1, 5)
    ]
    in_path = tmp_path / "items.json"
    in_path.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")
    html_path = tmp_path / "sessao.html"
    build_timing_session_page(
        input_path=in_path,
        plan_output_path=tmp_path / "plano.json",
        output_path=html_path,
        seed=42,
    )
    js_body = _extract_js_body(html_path.read_text(encoding="utf-8"))

    # Helper script runs Boot 1, serializes localStorage, then Boot 2 loads from that localStorage
    # with a fresh module evaluation (new BOOT_ID!) and tests short vs long gap + tail.
    boot1_harness = (
        _node_preamble()
        + js_body
        + """
const eng = globalThis.__TIMING_ENGINE__;
const s1 = eng.createInitialState();
eng.startCurrentItem(s1);
// Same-boot: advance perf by 4000ms while advancing epoch by 1000ms (proves same-boot uses perf_ms)
fakePerf += 4000; fakeEpoch += 1000;
eng.addCandidate(s1, 1);
console.log(JSON.stringify({
  key: STORAGE_KEY,
  raw: storageMap.get(STORAGE_KEY),
  lastEpoch: fakeEpoch,
  lastPerf: fakePerf,
}));
"""
    )
    p1 = subprocess.run(["node", "-e", boot1_harness], capture_output=True, text=True, check=False)
    assert p1.returncode == 0, p1.stderr
    boot1_out = json.loads(p1.stdout.strip())

    # Boot 2A: Short gap (30s <= 60s), with new perf_ms > old perf_ms (kills fixed BOOT_ID J11!)
    # and active tail after reload (kills J5 and J6).
    boot2_short = (
        _node_preamble()
        + f"""
storageMap.set({json.dumps(boot1_out["key"])}, {json.dumps(boot1_out["raw"])});
fakeEpoch = {boot1_out["lastEpoch"]} + 30000;
fakePerf = {boot1_out["lastPerf"]} + 2500;
"""
        + js_body
        + """
const eng = globalThis.__TIMING_ENGINE__;
const s2 = eng.loadState(fakePerf, fakeEpoch);
if (s2.gapNotice) throw new Error("Short 30s gap must not trigger long-gap pause notice");
if (s2.current.events.some(ev => ev.type === "closed_gap")) {
  throw new Error("Short 30s gap must not emit closed_gap");
}
// Tail work after reload: 7000ms active (cross-boot live tail before any new event kills J6!)
fakePerf += 7000; fakeEpoch += 7000;
const liveSummary = eng.replayCurrentEvents(s2.current, fakePerf, fakeEpoch);
if (Math.abs(liveSummary.activeMs - 41000) > 1e-3) {
  throw new Error("Expected 41000ms cross-boot live tail (J6), got " + liveSummary.activeMs);
}
eng.beginDonePrompt(s2);
const rec = eng.confirmDone(s2, 3, "");
// Active = 4000ms (boot 1) + 30000ms (short cross-boot gap) + 7000ms (boot 2 tail) = 41.0s
if (Math.abs(rec.active_seconds - 41.0) > 1e-4) {
  throw new Error("Expected 41.0s active (J5/J6/J11), got " + rec.active_seconds);
}
"""
    )
    p2_short = subprocess.run(
        ["node", "-e", boot2_short], capture_output=True, text=True, check=False
    )
    assert p2_short.returncode == 0, f"short reload failed:\n{p2_short.stdout}\n{p2_short.stderr}"

    # Boot 2B: Long gap (72000s = 20h > 60s) -> recorded as closed_gap pause + visible notice!
    boot2_long = (
        _node_preamble()
        + f"""
storageMap.set({json.dumps(boot1_out["key"])}, {json.dumps(boot1_out["raw"])});
fakeEpoch = {boot1_out["lastEpoch"]} + 72000000;
fakePerf = 500;
"""
        + js_body
        + """
const eng = globalThis.__TIMING_ENGINE__;
const s2 = eng.loadState(fakePerf, fakeEpoch);
if (!s2.gapNotice || !s2.gapNotice.includes("pausa")) {
  throw new Error("Expected visible gapNotice warning on >60s reopen: " + s2.gapNotice);
}
if (!s2.current.events.some(ev => ev.type === "closed_gap")) {
  throw new Error("Expected closed_gap event on >60s reopen");
}
// Undo must NOT undo system closed_gap pause back into active time
if (eng.undoLastEvent(s2)) {
  throw new Error("Undo must not remove closed_gap");
}
// Continue active work for 5000ms after reopening
fakePerf += 5000; fakeEpoch += 5000;
eng.beginDonePrompt(s2);
const rec = eng.confirmDone(s2, 3, "");
// Active = 4.0s (boot 1) + 5.0s (after reopen) = 9.0s; 72000s went into paused_seconds!
if (Math.abs(rec.active_seconds - 9.0) > 1e-4) {
  throw new Error("Closed gap leaked into active_seconds: " + rec.active_seconds);
}
if (Math.abs(rec.paused_seconds - 72000.0) > 1e-3) {
  throw new Error("Closed gap missing from paused_seconds: " + rec.paused_seconds);
}
"""
    )
    p2_long = subprocess.run(
        ["node", "-e", boot2_long], capture_output=True, text=True, check=False
    )
    assert p2_long.returncode == 0, f"long reload failed:\n{p2_long.stdout}\n{p2_long.stderr}"


@pytest.mark.skipif(shutil.which("node") is None, reason="node runtime not installed")
def test_n1_heartbeat_79s_silent_alive_reload_counts_active_while_20h_closed_is_pause(
    tmp_path: Path,
):
    """N1: closed gap starts from last_alive_epoch_ms, not last event epoch_ms."""
    from evaluation.battery.timing_session_page import build_timing_session_page

    items = [
        {"procurement": "P1", "item": f"I{i}", "description": f"Item {i}"} for i in range(1, 5)
    ]
    in_path = tmp_path / "items.json"
    in_path.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")
    html_path = tmp_path / "sessao.html"
    build_timing_session_page(
        input_path=in_path,
        plan_output_path=tmp_path / "plano.json",
        output_path=html_path,
        seed=42,
    )
    js_body = _extract_js_body(html_path.read_text(encoding="utf-8"))

    # Boot 1: clerk starts item, silent & alive for 79s (5s heartbeats + pagehide)
    boot1_alive = (
        _node_preamble()
        + js_body
        + """
const eng = globalThis.__TIMING_ENGINE__;
if (typeof eng.recordHeartbeat !== "function") {
  throw new Error("Missing recordHeartbeat in __TIMING_ENGINE__");
}
const s1 = eng.createInitialState();
eng.startCurrentItem(s1);
for (let k = 0; k < 15; k++) {
  fakePerf += 5000;
  fakeEpoch += 5000;
  const beat = eng.recordHeartbeat(s1, fakePerf, fakeEpoch);
  if (beat && beat.gapDetected) throw new Error("5s heartbeat should not trigger suspension");
}
// Remaining 4s before pagehide (total 79s silent & alive without clicks)
fakePerf += 4000;
fakeEpoch += 4000;
eng.recordHeartbeat(s1, fakePerf, fakeEpoch);
const stored = JSON.parse(storageMap.get(STORAGE_KEY));
if (stored.last_alive_epoch_ms !== fakeEpoch) {
  throw new Error("Missing last_alive_epoch_ms: " + stored.last_alive_epoch_ms);
}
console.log(JSON.stringify({
  key: STORAGE_KEY,
  raw: storageMap.get(STORAGE_KEY),
  aliveEpoch: fakeEpoch,
}));
"""
    )
    p1 = subprocess.run(["node", "-e", boot1_alive], capture_output=True, text=True, check=False)
    assert p1.returncode == 0, f"boot1 alive failed:\n{p1.stdout}\n{p1.stderr}"
    b1 = json.loads(p1.stdout.strip())

    # Reload 5s after last_alive_epoch_ms (84s after start event, but only 5s closed -> ALL active!)
    boot2_short_reload = (
        _node_preamble()
        + f"""
storageMap.set({json.dumps(b1["key"])}, {json.dumps(b1["raw"])});
fakeEpoch = {b1["aliveEpoch"]} + 5000;
fakePerf = 200;
"""
        + js_body
        + """
const eng = globalThis.__TIMING_ENGINE__;
const s2 = eng.loadState(fakePerf, fakeEpoch);
if (s2.gapNotice) throw new Error("79s alive + 5s reload must NOT produce gapNotice");
if (s2.current.events.some(ev => ev.type === "closed_gap")) {
  throw new Error("79s alive + 5s reload must NOT emit closed_gap");
}
eng.beginDonePrompt(s2);
const rec = eng.confirmDone(s2, 3, "");
if (Math.abs(rec.active_seconds - 84.0) > 1e-4) {
  throw new Error("Expected full 84.0s active (79s alive + 5s reload), got " + rec.active_seconds);
}
if (rec.paused_seconds !== 0) {
  throw new Error("Expected 0 paused_seconds, got " + rec.paused_seconds);
}
"""
    )
    p2_short = subprocess.run(
        ["node", "-e", boot2_short_reload], capture_output=True, text=True, check=False
    )
    assert p2_short.returncode == 0, (
        f"79s alive reload failed:\n{p2_short.stdout}\n{p2_short.stderr}"
    )

    # Closed for 20h after last_alive_epoch_ms -> 79s active, 20h pause!
    boot2_20h_closed = (
        _node_preamble()
        + f"""
storageMap.set({json.dumps(b1["key"])}, {json.dumps(b1["raw"])});
fakeEpoch = {b1["aliveEpoch"]} + 72000000;
fakePerf = 200;
"""
        + js_body
        + """
const eng = globalThis.__TIMING_ENGINE__;
const s2 = eng.loadState(fakePerf, fakeEpoch);
if (!s2.gapNotice || !s2.gapNotice.includes("pausa")) {
  throw new Error("Expected visible pause notice on 20h closed gap");
}
if (!s2.current.events.some(ev => ev.type === "closed_gap")) {
  throw new Error("Expected closed_gap event on 20h closed gap");
}
fakePerf += 6000; fakeEpoch += 6000;
eng.beginDonePrompt(s2);
const rec = eng.confirmDone(s2, 3, "");
// 79s alive before close + 6s after reopen = 85s active; 72000s closed = pause
if (Math.abs(rec.active_seconds - 85.0) > 1e-4) {
  throw new Error("Expected 85.0s active (79s before close + 6s after), got " + rec.active_seconds);
}
if (Math.abs(rec.paused_seconds - 72000.0) > 1e-3) {
  throw new Error("Expected 72000.0s paused for 20h closed gap, got " + rec.paused_seconds);
}
"""
    )
    p2_20h = subprocess.run(
        ["node", "-e", boot2_20h_closed], capture_output=True, text=True, check=False
    )
    assert p2_20h.returncode == 0, f"20h closed reload failed:\n{p2_20h.stdout}\n{p2_20h.stderr}"


@pytest.mark.skipif(shutil.which("node") is None, reason="node runtime not installed")
def test_throttled_background_tab_3min_heartbeats_counts_full_active_without_suspended_gap(
    tmp_path: Path,
):
    """Throttled background tab: epoch and perf advance 3 min together -> NO suspended_gap."""
    from evaluation.battery.timing_session_page import build_timing_session_page

    items = [
        {"procurement": "P1", "item": f"I{i}", "description": f"Item {i}"} for i in range(1, 5)
    ]
    in_path = tmp_path / "items.json"
    in_path.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")
    html_path = tmp_path / "sessao.html"
    build_timing_session_page(
        input_path=in_path,
        plan_output_path=tmp_path / "plano.json",
        output_path=html_path,
        seed=42,
    )
    js_body = _extract_js_body(html_path.read_text(encoding="utf-8"))

    harness = (
        _node_preamble()
        + js_body
        + """
const eng = globalThis.__TIMING_ENGINE__;
const s = eng.createInitialState();
eng.startCurrentItem(s);

// Clerk works in another window; Chrome throttles background timers to 3 min per heartbeat.
// Both Date.now() and performance.now() advance 180000ms (3 min) on each heartbeat.
for (let k = 0; k < 3; k++) {
  fakeEpoch += 180000;
  fakePerf += 180000;
  const beatRes = eng.recordHeartbeat(s, fakePerf, fakeEpoch);
  if (beatRes && beatRes.gapDetected) {
    throw new Error("Throttled 3-min heartbeat must NOT trigger suspended_gap (beat " + k + ")");
  }
}
if (s.gapNotice) {
  throw new Error("Throttled tab must NOT produce gapNotice: " + s.gapNotice);
}
if (s.current.events.some(ev => ev.type === "suspended_gap")) {
  throw new Error("Throttled tab must NOT emit suspended_gap");
}

eng.beginDonePrompt(s);
const rec = eng.confirmDone(s, 3, "");
if (Math.abs(rec.active_seconds - 540.0) > 1e-4) {
  throw new Error("Expected full 540.0s active (3x3min), got " + rec.active_seconds);
}
if (rec.paused_seconds !== 0 || rec.pauses_count !== 0) {
  throw new Error("Expected zero pauses for throttled tab, got " + JSON.stringify(rec));
}
"""
    )
    proc = subprocess.run(["node", "-e", harness], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, (
        f"throttled tab failed:\nSTDOUT:{proc.stdout}\nSTDERR:{proc.stderr}"
    )


@pytest.mark.skipif(shutil.which("node") is None, reason="node runtime not installed")
def test_suspended_gap_clock_divergence_2h_epoch_vs_5s_perf_in_node(tmp_path: Path):
    """Sleeping machine: Date.now() jumps 2h while perf advances 5s -> suspended_gap."""
    from evaluation.battery.timing_session_page import build_timing_session_page

    items = [
        {"procurement": "P1", "item": f"I{i}", "description": f"Item {i}"} for i in range(1, 5)
    ]
    in_path = tmp_path / "items.json"
    in_path.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")
    html_path = tmp_path / "sessao.html"
    build_timing_session_page(
        input_path=in_path,
        plan_output_path=tmp_path / "plano.json",
        output_path=html_path,
        seed=42,
    )
    js_body = _extract_js_body(html_path.read_text(encoding="utf-8"))

    harness = (
        _node_preamble()
        + js_body
        + """
const eng = globalThis.__TIMING_ENGINE__;
const s = eng.createInitialState();
eng.startCurrentItem(s);
// 5s normal work before sleep
fakePerf += 5000; fakeEpoch += 5000;
eng.recordHeartbeat(s, fakePerf, fakeEpoch);

// Simulate machine sleep: Date.now() +2h (7200000ms), performance.now() +5s (5000ms)
fakeEpoch += 7200000;
fakePerf += 5000;
const beatRes = eng.recordHeartbeat(s, fakePerf, fakeEpoch);
if (!beatRes || !beatRes.gapDetected) {
  throw new Error("Expected gapDetected when deltaEpoch - deltaPerf > 60s");
}
const expectedGapMs = 7200000 - 5000;
if (Math.abs(beatRes.gapMs - expectedGapMs) > 1e-3) {
  throw new Error("Expected gapMs=" + expectedGapMs + ", got " + beatRes.gapMs);
}
if (!s.gapNotice || !s.gapNotice.includes("pausa")) {
  throw new Error("Expected visible pause gapNotice, got " + s.gapNotice);
}
const susp = s.current.events.find(ev => ev.type === "suspended_gap");
if (!susp || Math.abs(susp.gap_ms - expectedGapMs) > 1e-3) {
  throw new Error("Bad suspended_gap gap_ms: " + JSON.stringify(susp));
}
if (eng.undoLastEvent(s)) {
  throw new Error("Undo must not remove suspended_gap");
}

// 3s more active work after waking up
fakePerf += 3000; fakeEpoch += 3000;
const live = eng.replayCurrentEvents(s.current, fakePerf, fakeEpoch);
// Active time from performance.now(): 5s + 5s + 3s = 13s (excludes 7195s sleep)
if (Math.abs(live.activeMs - 13000) > 1e-3) {
  throw new Error("Expected live activeMs=13000ms (from performance.now()), got " + live.activeMs);
}
eng.beginDonePrompt(s);
const rec = eng.confirmDone(s, 3, "");
if (Math.abs(rec.active_seconds - 13.0) > 1e-4) {
  throw new Error("Expected active_seconds=13.0, got " + rec.active_seconds);
}
if (Math.abs(rec.paused_seconds - 7195.0) > 1e-3) {
  throw new Error("Expected paused_seconds=7195.0 (2h - 5s), got " + rec.paused_seconds);
}
if (rec.pauses_count !== 1) {
  throw new Error("Expected pauses_count=1, got " + rec.pauses_count);
}
"""
    )
    proc = subprocess.run(["node", "-e", harness], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, (
        f"suspended_gap failed:\nSTDOUT:{proc.stdout}\nSTDERR:{proc.stderr}"
    )


@pytest.mark.skipif(shutil.which("node") is None, reason="node runtime not installed")
def test_n4_n6_n8_import_in_progress_locked_export_button_and_confirm_no_price_guard(
    tmp_path: Path,
):
    """N4 active import refusal, N6 locked #btn-export disable, and N8 confirmNoPrice guard."""
    from evaluation.battery.timing_session_page import build_timing_session_page

    items = [
        {"procurement": "P1", "item": f"I{i}", "description": f"Item {i}"} for i in range(1, 5)
    ]
    in_path = tmp_path / "items.json"
    in_path.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")
    html_path = tmp_path / "sessao.html"
    build_timing_session_page(
        input_path=in_path,
        plan_output_path=tmp_path / "plano.json",
        output_path=html_path,
        seed=42,
    )
    js_body = _extract_js_body(html_path.read_text(encoding="utf-8"))

    harness = (
        """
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

const mkMockEl = (id) => ({
  id,
  style: {},
  disabled: false,
  textContent: "",
  innerHTML: "",
  value: "",
  className: "",
  onclick: null,
  oninput: null,
  onchange: null,
  classList: { add: () => {}, toggle: () => {} },
  appendChild: () => {},
  setAttribute: () => {},
  querySelectorAll: () => [],
  addEventListener: () => {},
  click: () => {},
});
const domEls = new Map([
  ["stage", mkMockEl("stage")],
  ["progress-summary", mkMockEl("progress-summary")],
  ["btn-export", mkMockEl("btn-export")],
  ["inp-import", mkMockEl("inp-import")],
  ["tab-lock-banner", mkMockEl("tab-lock-banner")],
  ["gap-notice-banner", mkMockEl("gap-notice-banner")],
  ["import-error-banner", mkMockEl("import-error-banner")],
  ["mid-pair-warning", mkMockEl("mid-pair-warning")],
  ["export-status", mkMockEl("export-status")],
  ["storage-status", mkMockEl("storage-status")],
]);

globalThis.document = {
  getElementById: (id) => domEls.get(id) || null,
  addEventListener: () => {},
  createTextNode: (t) => ({ nodeValue: t }),
  createElement: (tag) => mkMockEl(tag),
};
globalThis.window = { scrollTo: () => {}, addEventListener: () => {} };
globalThis.Blob = class { constructor(parts) { this.parts = parts; } };
globalThis.URL = { createObjectURL: () => "blob:mock" };
"""
        + js_body
        + """
const eng = globalThis.__TIMING_ENGINE__;

// N8: confirmNoPrice must return null when status !== 'confirming_no_price'
const sN8 = eng.createInitialState();
if (eng.confirmNoPrice(sN8, "idle") !== null) throw new Error("N8: rejected in idle");
eng.startCurrentItem(sN8);
if (eng.confirmNoPrice(sN8, "running") !== null) throw new Error("N8: rejected in running");
eng.pauseCurrentItem(sN8);
if (eng.confirmNoPrice(sN8, "paused") !== null) throw new Error("N8: rejected in paused");
eng.beginDonePrompt(sN8);
if (eng.confirmNoPrice(sN8, "confirming_prices") !== null) {
  throw new Error("N8: rejected in confirming_prices");
}
if (sN8.completed.length !== 0 || sN8.currentIndex !== 0) {
  throw new Error("N8: guard calls must not finalize or advance");
}

// Prepare a valid 1-item export for N4 tests
storageMap.clear();
const sBuild = eng.createInitialState();
eng.startCurrentItem(sBuild);
fakePerf += 2000; fakeEpoch += 2000;
eng.beginDonePrompt(sBuild);
eng.confirmDone(sBuild, 3, "");
const validExportJson = JSON.stringify(eng.buildExportPayload(sBuild));
storageMap.clear();

// N4: Refuse import when current item is in progress
const sN4 = eng.createInitialState();
eng.startCurrentItem(sN4);
fakePerf += 1500; fakeEpoch += 1500;
const storageBefore = storageMap.get(STORAGE_KEY);
const msgN4 = "conclua ou desfaça o item em andamento antes de restaurar";
const resRunning = eng.importExportPayload(sN4, validExportJson);
if (resRunning.ok || !resRunning.error || !resRunning.error.includes(msgN4)) {
  throw new Error("N4 running refusal mismatch: " + JSON.stringify(resRunning));
}
if (
  sN4.completed.length !== 0 ||
  sN4.current.events.length !== 1 ||
  storageMap.get(STORAGE_KEY) !== storageBefore
) {
  throw new Error("N4 running altered state/storage on refusal!");
}

eng.pauseCurrentItem(sN4);
const resPaused = eng.importExportPayload(sN4, validExportJson);
if (resPaused.ok || !resPaused.error.includes(msgN4)) {
  throw new Error("N4 paused refusal mismatch: " + JSON.stringify(resPaused));
}

eng.beginDonePrompt(sN4);
const resDonePending = eng.importExportPayload(sN4, validExportJson);
if (resDonePending.ok || !resDonePending.error.includes(msgN4)) {
  throw new Error("N4 confirming_prices refusal mismatch: " + JSON.stringify(resDonePending));
}
eng.undoLastEvent(sN4);

eng.beginNoPricePrompt(sN4);
const resNoPricePending = eng.importExportPayload(sN4, validExportJson);
if (resNoPricePending.ok || !resNoPricePending.error.includes(msgN4)) {
  throw new Error("N4 confirming_no_price refusal mismatch: " + JSON.stringify(resNoPricePending));
}

// N6: Disable #btn-export when tab is locked and ignore clicks
const mockExpBtn = domEls.get("btn-export");
if (mockExpBtn.disabled !== false) throw new Error("Expected #btn-export initially enabled");
appState.tabLocked = true;
appState.lockReason = "Esta sessão foi alterada em outra aba; recarregue";
render();
if (mockExpBtn.disabled !== true) {
  throw new Error("N6: Expected #btn-export.disabled === true on locked tab");
}
const exportBefore = appState.lastExport;
if (typeof mockExpBtn.onclick === "function") {
  mockExpBtn.onclick();
}
if (appState.lastExport !== exportBefore) {
  throw new Error("N6: Clicked locked export button still mutated lastExport");
}
"""
    )
    # Note: stop any heartbeat interval if created during render() before exiting
    proc = subprocess.run(["node", "-e", harness], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"N4/N6/N8 failed:\nSTDOUT:{proc.stdout}\nSTDERR:{proc.stderr}"


@pytest.mark.skipif(shutil.which("node") is None, reason="node runtime not installed")
def test_o4_record_heartbeat_ignores_sleep_when_paused_or_confirming_prices(tmp_path: Path):
    """O4: 2h sleep in recordHeartbeat while paused or confirming_prices never triggers gap."""
    from evaluation.battery.timing_session_page import build_timing_session_page

    items = [
        {"procurement": "P1", "item": f"I{i}", "description": f"Item {i}"} for i in range(1, 5)
    ]
    in_path = tmp_path / "items.json"
    in_path.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")
    html_path = tmp_path / "sessao.html"
    build_timing_session_page(
        input_path=in_path,
        plan_output_path=tmp_path / "plano.json",
        output_path=html_path,
        seed=42,
    )
    js_body = _extract_js_body(html_path.read_text(encoding="utf-8"))

    harness = (
        _node_preamble()
        + js_body
        + """
const eng = globalThis.__TIMING_ENGINE__;
const s = eng.createInitialState();
eng.startCurrentItem(s);
fakePerf += 5000; fakeEpoch += 5000;
eng.pauseCurrentItem(s);
if (s.current.status !== "paused") throw new Error("Expected paused status");

// Simulate 2h sleep while paused (Date.now() +2h, performance.now() +5s)
fakeEpoch += 7200000;
fakePerf += 5000;
const beatPaused = eng.recordHeartbeat(s, fakePerf, fakeEpoch);
if (beatPaused && beatPaused.gapDetected) {
  throw new Error("O4: paused item must not trigger suspended_gap");
}
if (s.current.events.some(ev => ev.type === "suspended_gap")) {
  throw new Error("O4: paused item emitted suspended_gap");
}
if (s.gapNotice !== null) {
  throw new Error("O4: paused item set gapNotice: " + s.gapNotice);
}
if (s.current.status !== "paused") {
  throw new Error("O4: paused status changed to " + s.current.status);
}

// Open prices prompt (done_pending -> confirming_prices), then simulate 2h sleep
eng.beginDonePrompt(s);
if (s.current.status !== "confirming_prices") {
  throw new Error("Expected confirming_prices status, got " + s.current.status);
}
fakeEpoch += 7200000;
fakePerf += 5000;
const beatPrompt = eng.recordHeartbeat(s, fakePerf, fakeEpoch);
if (beatPrompt && beatPrompt.gapDetected) {
  throw new Error("O4: confirming_prices must not trigger suspended_gap");
}
if (s.current.events.some(ev => ev.type === "suspended_gap")) {
  throw new Error("O4: confirming_prices emitted suspended_gap");
}
if (s.gapNotice !== null) {
  throw new Error("O4: confirming_prices set gapNotice: " + s.gapNotice);
}
if (s.current.status !== "confirming_prices") {
  throw new Error("O4: confirming_prices status changed to " + s.current.status);
}

const rec = eng.confirmDone(s, 3, "");
if (!rec || Math.abs(rec.active_seconds - 5.0) > 1e-4) {
  throw new Error("O4: unexpected active_seconds: " + JSON.stringify(rec));
}
if (Math.abs(rec.paused_seconds - 5.0) > 1e-4 || rec.pauses_count !== 1) {
  throw new Error("O4: unexpected pause summary: " + JSON.stringify(rec));
}
"""
    )
    proc = subprocess.run(["node", "-e", harness], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"O4 failed:\nSTDOUT:{proc.stdout}\nSTDERR:{proc.stderr}"


@pytest.mark.skipif(shutil.which("node") is None, reason="node runtime not installed")
def test_o1_o20_exact_60000ms_vs_60001ms_threshold_for_closed_and_suspended_gaps(
    tmp_path: Path,
):
    """O1/O20: 60000 ms exact never creates a gap; 60001 ms does, for both gap types."""
    from evaluation.battery.timing_session_page import build_timing_session_page

    items = [
        {"procurement": "P1", "item": f"I{i}", "description": f"Item {i}"} for i in range(1, 5)
    ]
    in_path = tmp_path / "items.json"
    in_path.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")
    html_path = tmp_path / "sessao.html"
    build_timing_session_page(
        input_path=in_path,
        plan_output_path=tmp_path / "plano.json",
        output_path=html_path,
        seed=42,
    )
    js_body = _extract_js_body(html_path.read_text(encoding="utf-8"))

    # Part A: suspended_gap boundary at deltaEpoch - deltaPerf === 60000 vs 60001
    susp_harness = (
        _node_preamble()
        + js_body
        + """
const eng = globalThis.__TIMING_ENGINE__;
const s = eng.createInitialState();
eng.startCurrentItem(s);
fakePerf += 2000; fakeEpoch += 2000;
eng.recordHeartbeat(s, fakePerf, fakeEpoch);

// Exact 60000 ms clock divergence -> must NOT emit suspended_gap
fakePerf += 5000;
fakeEpoch += 65000;
const beatExact = eng.recordHeartbeat(s, fakePerf, fakeEpoch);
if (beatExact && beatExact.gapDetected) {
  throw new Error("O1/O20: 60000 ms divergence must NOT trigger suspended_gap");
}
if (s.current.events.some(ev => ev.type === "suspended_gap") || s.gapNotice !== null) {
  throw new Error("O1/O20: 60000 ms divergence mutated events or gapNotice");
}

// 60001 ms clock divergence -> MUST emit suspended_gap
fakePerf += 5000;
fakeEpoch += 65001;
const beatOver = eng.recordHeartbeat(s, fakePerf, fakeEpoch);
if (!beatOver || !beatOver.gapDetected || Math.abs(beatOver.gapMs - 60001) > 1e-3) {
  throw new Error("O1/O20: 60001 ms expected suspended_gap: " + JSON.stringify(beatOver));
}
if (!s.current.events.some(ev => ev.type === "suspended_gap") || !s.gapNotice) {
  throw new Error("O1/O20: missing suspended_gap event or notice at 60001 ms");
}
"""
    )
    p_susp = subprocess.run(
        ["node", "-e", susp_harness], capture_output=True, text=True, check=False
    )
    assert p_susp.returncode == 0, (
        f"suspended_gap boundary failed:\nSTDOUT:{p_susp.stdout}\nSTDERR:{p_susp.stderr}"
    )

    # Part B: closed_gap boundary at nowEpoch - last_alive_epoch_ms === 60000 vs 60001
    boot1 = (
        _node_preamble()
        + js_body
        + """
const eng = globalThis.__TIMING_ENGINE__;
const s = eng.createInitialState();
eng.startCurrentItem(s);
fakePerf += 3000; fakeEpoch += 3000;
eng.recordHeartbeat(s, fakePerf, fakeEpoch);
console.log(JSON.stringify({
  key: STORAGE_KEY,
  raw: storageMap.get(STORAGE_KEY),
  aliveEpoch: fakeEpoch,
}));
"""
    )
    p_b1 = subprocess.run(["node", "-e", boot1], capture_output=True, text=True, check=False)
    assert p_b1.returncode == 0, p_b1.stderr
    b1 = json.loads(p_b1.stdout.strip())

    boot2_exact = (
        _node_preamble()
        + f"""
storageMap.set({json.dumps(b1["key"])}, {json.dumps(b1["raw"])});
fakeEpoch = {b1["aliveEpoch"]} + 60000;
fakePerf = 200;
"""
        + js_body
        + """
const eng = globalThis.__TIMING_ENGINE__;
const s2 = eng.loadState(fakePerf, fakeEpoch);
if (s2.gapNotice !== null || s2.current.events.some(ev => ev.type === "closed_gap")) {
  throw new Error("O1/O20: 60000 ms closed gap must NOT trigger closed_gap");
}
"""
    )
    p_b2_exact = subprocess.run(
        ["node", "-e", boot2_exact], capture_output=True, text=True, check=False
    )
    assert p_b2_exact.returncode == 0, (
        f"closed_gap 60000ms failed:\nSTDOUT:{p_b2_exact.stdout}\nSTDERR:{p_b2_exact.stderr}"
    )

    boot2_over = (
        _node_preamble()
        + f"""
storageMap.set({json.dumps(b1["key"])}, {json.dumps(b1["raw"])});
fakeEpoch = {b1["aliveEpoch"]} + 60001;
fakePerf = 200;
"""
        + js_body
        + """
const eng = globalThis.__TIMING_ENGINE__;
const s2 = eng.loadState(fakePerf, fakeEpoch);
const closedEv = s2.current.events.find(ev => ev.type === "closed_gap");
if (!closedEv || closedEv.gap_ms !== 60001 || !s2.gapNotice) {
  throw new Error("O1/O20: 60001 ms expected closed_gap: " + JSON.stringify(closedEv));
}
"""
    )
    p_b2_over = subprocess.run(
        ["node", "-e", boot2_over], capture_output=True, text=True, check=False
    )
    assert p_b2_over.returncode == 0, (
        f"closed_gap 60001ms failed:\nSTDOUT:{p_b2_over.stdout}\nSTDERR:{p_b2_over.stderr}"
    )


def test_d3_optional_unit_and_quantity_embedded_escaped_and_backward_compatible(tmp_path: Path):
    from evaluation.battery.timing_session_page import (
        build_timing_session_page,
        create_timing_session_plan,
    )

    # Without unit/quantity still works and does not add those keys
    plain_plan = create_timing_session_plan(_sample_items(), seed=42)
    assert all("unit" not in entry and "quantity" not in entry for entry in plain_plan["items"])

    # With raw report unit & quantity (including HTML injection tokens)
    items_with_meta = [
        {
            "procurement": "P1",
            "item": "1",
            "description": "Luva de procedimento",
            "unit": "Caixa com 100",
            "quantity": "12.5",
        },
        {
            "procurement": "P1",
            "item": "2",
            "description": "Agulha descartavel",
            "unit": "</script><img src=x onerror=alert(1)> & __TITLE__",
            "quantity": 250,
        },
        {
            "procurement": "P2",
            "item": "1",
            "description": "Seringa 10ml",
            "unit": "UN",
            "quantity": 0.5,
        },
        {
            "procurement": "P2",
            "item": "2",
            "description": "Item sem unidade nem quantidade",
        },
    ]
    in_path = tmp_path / "items_meta.json"
    in_path.write_text(json.dumps(items_with_meta, ensure_ascii=False), encoding="utf-8")
    plan_path = tmp_path / "plano.json"
    html_path = tmp_path / "sessao.html"

    res = build_timing_session_page(
        input_path=in_path,
        plan_output_path=plan_path,
        output_path=html_path,
        seed=42,
    )
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    html_text = html_path.read_text(encoding="utf-8")

    # Single <script> tag and escaped PLAN payload
    assert len(re.findall(r"<script\b", html_text, flags=re.IGNORECASE)) == 1
    assert len(re.findall(r"</script\b", html_text, flags=re.IGNORECASE)) == 1
    match = re.search(
        r"const PLAN = (?P<data>.*?);\nconst PLAN_SHA256 = ", html_text, flags=re.DOTALL
    )
    assert match is not None
    raw_slice = match.group("data")
    assert "<" not in raw_slice
    assert ">" not in raw_slice
    assert "&" not in raw_slice

    by_key = {(it["procurement"], it["item"]): it for it in plan["items"]}
    assert by_key[("P1", "1")]["unit"] == "Caixa com 100"
    assert by_key[("P1", "1")]["quantity"] == "12.5"
    assert by_key[("P1", "2")]["unit"] == "</script><img src=x onerror=alert(1)> & __TITLE__"
    assert by_key[("P1", "2")]["quantity"] == 250
    assert by_key[("P2", "1")]["quantity"] == 0.5
    assert "unit" not in by_key[("P2", "2")]
    assert "quantity" not in by_key[("P2", "2")]

    # Changing unit changes input_sha256 and plan_sha256
    modified = [dict(row) for row in items_with_meta]
    modified[0]["unit"] = "Caixa com 50"
    mod_plan = create_timing_session_plan(modified, seed=42)
    assert mod_plan["input_sha256"] != res["input_sha256"]
    assert mod_plan["plan_sha256"] != res["plan_sha256"]

    # Invalid explicit unit or quantity is refused
    for bad_meta in (
        {"unit": "   "},
        {"unit": 123},
        {"quantity": "   "},
        {"quantity": True},
    ):
        bad_list = [{**items_with_meta[0], **bad_meta}, items_with_meta[1]]
        with pytest.raises(ValueError):
            create_timing_session_plan(bad_list, seed=42)


@pytest.mark.skipif(shutil.which("node") is None, reason="node runtime not installed")
def test_d3_page_renders_unit_and_quantity_only_after_iniciar_for_both_conditions_in_node(
    tmp_path: Path,
):
    from evaluation.battery.timing_session_page import build_timing_session_page

    # Build a 4-item P1 session (2 system, 2 current_tool) + 2-item P2 (one without unit/quantity)
    items = [
        {
            "procurement": "Processo 1",
            "item": str(i),
            "description": f"Especificacao item {i}",
            "unit": "Caixa com 100" if i != 2 else "<script>XSS</script> & Caixa",
            "quantity": f"{i * 7}",
        }
        for i in range(1, 5)
    ] + [
        {
            "procurement": "Processo 2",
            "item": "1",
            "description": "Especificacao P2 com meta",
            "unit": "Rolo 50m",
            "quantity": 3,
        },
        {
            "procurement": "Processo 2",
            "item": "2",
            "description": "Especificacao P2 sem meta",
        },
    ]
    in_path = tmp_path / "items_d3_dom.json"
    in_path.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")
    html_path = tmp_path / "sessao.html"
    build_timing_session_page(
        input_path=in_path,
        plan_output_path=tmp_path / "plano.json",
        output_path=html_path,
        seed=42,
    )
    js_body = _extract_js_body(html_path.read_text(encoding="utf-8"))

    dom_harness = (
        """
const storageMap = new Map();
let fakeEpoch = 1700000000000;
let fakePerf = 1000;
globalThis.setInterval = () => 0;
globalThis.clearInterval = () => {};
globalThis.Date = class extends Date {
  static now() { return fakeEpoch; }
  constructor(...args) { super(...(args.length ? args : [fakeEpoch])); }
};
globalThis.performance = { now: () => fakePerf };
globalThis.localStorage = {
  getItem: k => storageMap.has(k) ? storageMap.get(k) : null,
  setItem: (k, v) => storageMap.set(k, String(v)),
  removeItem: k => storageMap.delete(k),
};
function mkEl(tag) {
  const el = {
    tagName: tag.toUpperCase(),
    id: "",
    className: "",
    style: {},
    children: [],
    _text: "",
    _innerHTML: "",
    attributes: {},
    classList: { add: () => {}, toggle: () => {} },
    setAttribute(k, v) { this.attributes[k] = String(v); },
    appendChild(child) { this.children.push(child); return child; },
    querySelectorAll: () => [],
    addEventListener: () => {},
    click: () => {},
  };
  Object.defineProperty(el, "textContent", {
    get() {
      if (this.children.length > 0) {
        return this.children.map(c => c.textContent).join(" ");
      }
      return this._text;
    },
    set(v) {
      this.children = [];
      this._text = String(v ?? "");
    },
  });
  Object.defineProperty(el, "innerHTML", {
    get() { return this._innerHTML; },
    set(v) {
      if (v === "") {
        this.children = [];
        this._text = "";
      }
      this._innerHTML = String(v);
    },
  });
  return el;
}
const elementsById = {
  "stage": mkEl("section"),
  "progress-summary": mkEl("span"),
  "tab-lock-banner": mkEl("div"),
  "gap-notice-banner": mkEl("div"),
  "import-error-banner": mkEl("div"),
  "mid-pair-warning": mkEl("div"),
  "btn-export": mkEl("button"),
  "export-status": mkEl("span"),
  "storage-status": mkEl("span"),
};
globalThis.document = {
  getElementById: id => elementsById[id] || null,
  addEventListener: () => {},
  createElement: mkEl,
  createTextNode: text => ({ textContent: String(text ?? ""), children: [] }),
};
globalThis.window = { scrollTo: () => {}, addEventListener: () => {} };
globalThis.Blob = class { constructor(parts) { this.parts = parts; } };
globalThis.URL = { createObjectURL: () => "blob:mock" };
"""
        + js_body
        + "\nconst INPUT_ROWS = "
        + json.dumps(items, ensure_ascii=False)
        + ";\n"
        + """
const qtyToken = q => new RegExp(
  "(?<![0-9.,])" + String(q).replace(/[.]/g, "\\.") + "(?![0-9.,])"
);
"""
        + """
const eng = globalThis.__TIMING_ENGINE__;
function findDescBox(root) {
  if (root.className === "desc-box") return root;
  for (const c of root.children || []) {
    const found = findDescBox(c);
    if (found) return found;
  }
  return null;
}

const seenConditions = new Set();
const stageEl = elementsById["stage"];
for (let i = 0; i < PLAN.items.length; i++) {
  // Expected unit and quantity come from the input rows, not from the plan.
  const planRef = PLAN.items[i];
  const row = INPUT_ROWS.find(
    r => r.procurement === planRef.procurement && r.item === planRef.item
  );
  const planItem = { ...planRef, unit: row.unit, quantity: row.quantity };
  seenConditions.add(planItem.condition);

  // Idle (before Iniciar): desc-box must hide description, unit, and quantity
  const idleBox = findDescBox(stageEl);
  if (!idleBox) throw new Error("Missing desc-box in idle state");
  const idleTxt = idleBox.textContent;
  if (!idleTxt.includes("Descrição oculta")) {
    throw new Error("Expected hidden placeholder before Iniciar, got: " + idleTxt);
  }
  if (
    idleTxt.includes(planItem.description) ||
    (planItem.unit !== undefined && idleTxt.includes(planItem.unit)) ||
    (planItem.quantity !== undefined && idleTxt.includes(String(planItem.quantity)))
  ) {
    throw new Error("Metadata leaked before Iniciar: " + idleTxt);
  }

  // Click Iniciar: description, unit, and quantity all appear together for BOTH conditions
  const startBtn = (function findBtn(el) {
    if (el.id === "btn-start") return el;
    for (const c of el.children || []) { const f = findBtn(c); if (f) return f; }
    return null;
  })(stageEl);
  if (!startBtn) throw new Error("Missing btn-start");
  startBtn.onclick();

  const shownBox = findDescBox(stageEl);
  const shownTxt = shownBox.textContent;
  if (!shownTxt.includes(planItem.description)) {
    throw new Error("Missing description after Iniciar: " + shownTxt);
  }
  if (planItem.unit !== undefined && !shownTxt.includes(planItem.unit)) {
    throw new Error("Missing unit after Iniciar (" + planItem.condition + "): " + shownTxt);
  }
  if (planItem.quantity !== undefined && !qtyToken(planItem.quantity).test(shownTxt)) {
    throw new Error("Missing quantity after Iniciar (" + planItem.condition + "): " + shownTxt);
  }
  const noUnit = planItem.unit === undefined;
  if (noUnit && (shownTxt.includes("undefined") || shownTxt.includes("Unidade:"))) {
    throw new Error("Unexpected unit label for item without unit: " + shownTxt);
  }
  if (shownBox._innerHTML !== "") {
    throw new Error("Expected textContent-only escaping, got innerHTML: " + shownBox._innerHTML);
  }

  // Advance to next item via UI handlers
  const btnDone = (function findBtn(el) {
    if (el.id === "btn-done") return el;
    for (const c of el.children || []) { const f = findBtn(c); if (f) return f; }
    return null;
  })(stageEl);
  btnDone.onclick();
  const numIn = (function findIn(el) {
    if (el.id === "prices-input") return el;
    for (const c of el.children || []) { const f = findIn(c); if (f) return f; }
    return null;
  })(stageEl);
  numIn.value = "3";
  const btnConfirm = (function findBtn(el) {
    if (el.id === "btn-confirm-prices") return el;
    for (const c of el.children || []) { const f = findBtn(c); if (f) return f; }
    return null;
  })(stageEl);
  btnConfirm.onclick();
}
if (!seenConditions.has("system") || !seenConditions.has("current_tool")) {
  throw new Error("Expected both conditions in session");
}
"""
    )
    proc = subprocess.run(["node", "-e", dom_harness], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"node failed:\nSTDOUT:{proc.stdout}\nSTDERR:{proc.stderr}"
