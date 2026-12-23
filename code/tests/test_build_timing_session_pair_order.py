"""Pair order option of the R3 timing session plan (C43): per-session default, per-pair option."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from django.core.management import CommandError, call_command

FIXTURE_PATH = Path(__file__).parent / "fixtures" / "timing_session_plan_154baba.json"
GOLDEN_SEEDS = ("7", "42", "20241")
PROPERTY_SEEDS = range(60)


def _items_23_and_17() -> list[dict[str, str]]:
    return [
        {"procurement": "PROC-A", "item": f"I{i:02d}", "description": f"Item sintetico A {i:02d}"}
        for i in range(1, 24)
    ] + [
        {"procurement": "PROC-B", "item": f"I{i:02d}", "description": f"Item sintetico B {i:02d}"}
        for i in range(1, 18)
    ]


def _longest_same_condition_run(plan: dict[str, Any]) -> int:
    conditions = [entry["condition"] for entry in plan["items"]]
    longest = 1
    current = 1
    for previous, following in zip(conditions, conditions[1:], strict=False):
        current = current + 1 if following == previous else 1
        longest = max(longest, current)
    return longest


@pytest.mark.parametrize("seed", GOLDEN_SEEDS)
def test_per_pair_keeps_plan_items_byte_for_byte_from_commit_154baba(seed: str):
    from evaluation.battery.timing_session_page import create_timing_session_plan

    golden = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))["seeds"][seed]
    plan = create_timing_session_plan(_items_23_and_17(), seed=int(seed), pair_order="per-pair")

    assert json.dumps(plan["items"], ensure_ascii=False) == json.dumps(
        golden["items"], ensure_ascii=False
    )
    assert plan["blocks_count"] == golden["blocks_count"]
    assert plan["pairs_count"] == golden["pairs_count"]
    assert plan["break_after_pairs"] == golden["break_after_pairs"]


def test_plan_records_the_pair_order_used_and_per_session_is_the_default():
    from evaluation.battery.timing_session_page import create_timing_session_plan

    default_plan = create_timing_session_plan(_items_23_and_17(), seed=42)
    session_plan = create_timing_session_plan(_items_23_and_17(), seed=42, pair_order="per-session")
    per_pair_plan = create_timing_session_plan(_items_23_and_17(), seed=42, pair_order="per-pair")

    assert default_plan == session_plan
    assert default_plan["pair_order"] == "per-session"
    assert per_pair_plan["pair_order"] == "per-pair"


def test_command_without_the_option_uses_one_coin_for_the_session(tmp_path: Path):
    items_path = tmp_path / "itens.json"
    items_path.write_text(json.dumps(_items_23_and_17(), ensure_ascii=False), encoding="utf-8")
    plan_path = tmp_path / "plano.json"

    call_command(
        "build_timing_session_page",
        str(items_path),
        "--plan-output",
        str(plan_path),
        "--output",
        str(tmp_path / "sessao.html"),
    )

    assert json.loads(plan_path.read_text(encoding="utf-8"))["pair_order"] == "per-session"


def test_unknown_pair_order_is_refused():
    from evaluation.battery.timing_session_page import create_timing_session_plan

    with pytest.raises(ValueError, match="pair_order"):
        create_timing_session_plan(_items_23_and_17(), seed=42, pair_order="per-block")


@pytest.mark.parametrize("seed", PROPERTY_SEEDS)
def test_per_session_never_has_more_than_three_same_condition_items_in_a_row(seed: int):
    from evaluation.battery.timing_session_page import create_timing_session_plan

    plan = create_timing_session_plan(_items_23_and_17(), seed=seed, pair_order="per-session")

    assert _longest_same_condition_run(plan) <= 3


@pytest.mark.parametrize("seed", PROPERTY_SEEDS)
def test_per_session_gives_every_pair_the_same_first_condition(seed: int):
    from evaluation.battery.timing_session_page import create_timing_session_plan

    plan = create_timing_session_plan(_items_23_and_17(), seed=seed, pair_order="per-session")

    first_conditions = {pair["blocks"][0]["condition"] for pair in plan["pairs"]}
    assert len(first_conditions) == 1


@pytest.mark.parametrize("seed", PROPERTY_SEEDS[:10])
def test_per_session_changes_only_the_order_not_the_condition_of_each_item(seed: int):
    from evaluation.battery.timing_session_page import create_timing_session_plan

    per_pair = create_timing_session_plan(_items_23_and_17(), seed=seed, pair_order="per-pair")
    per_session = create_timing_session_plan(
        _items_23_and_17(), seed=seed, pair_order="per-session"
    )

    def condition_by_item(plan: dict[str, Any]) -> dict[tuple[str, str], str]:
        return {
            (entry["procurement"], entry["item"]): entry["condition"] for entry in plan["items"]
        }

    assert condition_by_item(per_session) == condition_by_item(per_pair)


def test_command_accepts_pair_order_and_records_it_in_the_plan(tmp_path: Path):
    items_path = tmp_path / "itens.json"
    items_path.write_text(json.dumps(_items_23_and_17(), ensure_ascii=False), encoding="utf-8")
    plan_path = tmp_path / "plano.json"

    call_command(
        "build_timing_session_page",
        str(items_path),
        "--seed",
        "42",
        "--pair-order",
        "per-session",
        "--plan-output",
        str(plan_path),
        "--output",
        str(tmp_path / "sessao.html"),
    )

    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    assert plan["pair_order"] == "per-session"


def test_command_refuses_a_pair_order_outside_the_two_options(tmp_path: Path):
    items_path = tmp_path / "itens.json"
    items_path.write_text(json.dumps(_items_23_and_17(), ensure_ascii=False), encoding="utf-8")

    with pytest.raises(CommandError, match="invalid choice"):
        call_command(
            "build_timing_session_page",
            str(items_path),
            "--pair-order",
            "per-block",
            "--plan-output",
            str(tmp_path / "plano.json"),
            "--output",
            str(tmp_path / "sessao.html"),
        )
