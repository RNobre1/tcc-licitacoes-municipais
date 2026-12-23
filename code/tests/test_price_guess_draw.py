"""Tests for the R3 price guess draw (C33)."""

from __future__ import annotations

import hashlib
import json
import random
from decimal import Decimal
from pathlib import Path

import numpy as np
import pytest
from django.core.management import CommandError, call_command


def _demo_items():
    from evaluation.battery.price_guess_draw import PriceGuessItem

    items: list[PriceGuessItem] = []
    # Stratum A: 14 items (2 will be excluded -> 12 eligible)
    for i in range(1, 15):
        items.append(
            PriceGuessItem(
                item_id=f"REP_A_{i:02d}",
                report_id="REP_A",
                description=f"Demo cleaning item A-{i:02d}",
                unit="UN",
                quantity=str(10 + i),
                chosen_prices=(Decimal("10.00") + i, Decimal("20.00") + i),
            )
        )
    # Stratum B: 21 items (5 will be excluded -> 16 eligible)
    for i in range(1, 22):
        items.append(
            PriceGuessItem(
                item_id=f"REP_B_{i:02d}",
                report_id="REP_B",
                description=f"Demo office item B-{i:02d}",
                unit="CX",
                quantity=str(5 + i),
                chosen_prices=(Decimal("5.00") + i, Decimal("15.00") + i, Decimal("25.00") + i),
            )
        )
    # Stratum C: 2 items (0 excluded -> 2 eligible)
    for i in range(1, 3):
        items.append(
            PriceGuessItem(
                item_id=f"REP_C_{i:02d}",
                report_id="REP_C",
                description=f"Demo miscellaneous item C-{i:02d}",
                unit="KG",
                quantity=str(2 * i),
                chosen_prices=(Decimal("100.00") * i,),
            )
        )
    return items


def _build_demo_eval_dir(base_dir: Path, *, shuffle_reports: bool = False) -> Path:
    eval_dir = base_dir / "eval"
    julgamento_dir = eval_dir / "julgamento"
    julgamento_dir.mkdir(parents=True, exist_ok=True)

    # Demo universe: 37 items across 3 quotation reports
    reports_spec = [
        ("Demo_Cotacao_A", 14, "Cleaning", "UN", Decimal("10.00")),
        ("Demo_Cotacao_B", 21, "Office", "CX", Decimal("5.00")),
        ("Demo_Cotacao_C", 2, "Misc", "KG", Decimal("50.00")),
    ]

    all_item_ids: list[str] = []
    gt_resolved: dict[str, dict] = {}
    demo_targets: list[tuple[str, str]] = []

    for rep_id, count, label, unit, base_price in reports_spec:
        report_items = []
        for idx in range(1, count + 1):
            item_id = f"{rep_id}_{idx}"
            all_item_ids.append(item_id)
            short_desc = f"Item {label} {idx:02d}"
            spec_desc = f"Demo specification {idx:02d}"
            report_items.append(
                {
                    "item_number": idx,
                    "short_description": short_desc,
                    "description": spec_desc,
                    "unit": unit,
                    "quantity": str(idx * 3),
                    "chosen_prices": [
                        {"unit_price": str(base_price + idx)},
                        {"unit_price": str(base_price * 2 + idx)},
                    ],
                }
            )
            gt_resolved[f"{rep_id}_it{idx}_p1"] = {
                "cnpj": "00000000000100",
                "year": 2026,
                "purchase_sequence": 1,
                "item_number": idx,
                "found": True,
            }
            if (rep_id.endswith("_A") and idx in (2, 10)) or (
                rep_id.endswith("_B") and idx in (1, 7, 12, 18, 21)
            ):
                demo_targets.append((item_id, f"{short_desc} {spec_desc}"))

        if shuffle_reports:
            random.Random(123).shuffle(report_items)
        report_payload = {
            "report_id": rep_id,
            "items": report_items,
        }
        (eval_dir / f"{rep_id}.json").write_text(
            json.dumps(report_payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    tuning_items = sorted(all_item_ids[:15])
    measurement_items = sorted(all_item_ids[15:])
    split_hash = hashlib.sha256(
        json.dumps(
            {"tuning_items": tuning_items, "measurement_items": measurement_items},
            sort_keys=True,
        ).encode("utf-8")
    ).hexdigest()
    split_payload = {
        "total_eligible_items": len(all_item_ids),
        "tuning_count": len(tuning_items),
        "measurement_count": len(measurement_items),
        "sha256_hash": split_hash,
        "tuning_items": tuning_items,
        "measurement_items": measurement_items,
    }
    (eval_dir / "dataset_split.json").write_text(
        json.dumps(split_payload, indent=2), encoding="utf-8"
    )
    (eval_dir / "ground_truth_resolved.json").write_text(
        json.dumps(
            {"summary": {"resolved_records": len(gt_resolved)}, "resolved_items": gt_resolved}
        ),
        encoding="utf-8",
    )

    demo_pairs = []
    pair_num = 1
    ordered_targets = list(reversed(demo_targets)) if shuffle_reports else demo_targets
    for item_idx, (_iid, query) in enumerate(ordered_targets, start=1):
        code = f"I{item_idx:03d}"
        for cand_i in range(2):
            demo_pairs.append(
                {
                    "par": f"P{pair_num:04d}",
                    "item": code,
                    "consulta": query,
                    "candidato": f"Candidate text {pair_num}-{cand_i}",
                }
            )
            pair_num += 1
    (julgamento_dir / "pares-amostra.json").write_text(
        json.dumps(demo_pairs, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return eval_dir


@pytest.mark.parametrize(
    ("chosen", "expected_hex"),
    [
        # Golden float.hex() outputs extracted from benchmark.py at commit 462be7d
        ([Decimal("12.34")], "0x1.8ae147ae147adp+3"),
        ([Decimal("10.50"), Decimal("15.75"), Decimal("22.30")], "0x1.ee655b88c5fcap+3"),
        (
            [Decimal("0"), Decimal("-3.5"), Decimal("10.00"), Decimal("40.00"), Decimal("20.00")],
            "0x1.3ffffffffffffp+4",
        ),
        ([Decimal("7.50"), Decimal("7.50"), Decimal("7.50")], "0x1.dffffffffffffp+2"),
        ([float("nan"), 8.0, 32.0], "0x1.fffffffffffffp+3"),
        ([float("inf"), 10.0], "inf"),
        ([Decimal("Infinity"), Decimal("10.0")], "inf"),
        ([Decimal("1e400"), Decimal("10.0")], "inf"),
    ],
)
def test_compute_geometric_mean_anchor_matches_462be7d_golden_hex(chosen, expected_hex):
    from evaluation.benchmark import compute_geometric_mean_anchor, generate_anchor_prices

    anchor = compute_geometric_mean_anchor(chosen)
    zero_sigma = generate_anchor_prices(chosen, sigmas=[0.0], n_draws=1, seed=42)[0.0][0]
    assert anchor.hex() == expected_hex
    assert zero_sigma.hex() == expected_hex


def test_geometric_mean_anchor_and_evaluate_item_r2_none_and_empty_semantics():
    from evaluation.benchmark import (
        compute_geometric_mean_anchor,
        evaluate_item_r2,
        generate_anchor_prices,
    )

    with pytest.raises(ValueError, match="positive price"):
        compute_geometric_mean_anchor([])
    with pytest.raises(ValueError, match="positive price"):
        compute_geometric_mean_anchor([Decimal("0"), Decimal("-5.00"), float("nan")])

    # generate_anchor_prices (and compute_geometric_mean_anchor) never skipped None at 462be7d
    with pytest.raises(TypeError):
        compute_geometric_mean_anchor([None, Decimal("10.00")])  # type: ignore[list-item]
    with pytest.raises(TypeError):
        generate_anchor_prices([None, Decimal("10.00")], sigmas=[0.0], n_draws=1, seed=42)  # type: ignore[list-item]

    # evaluate_item_r2 filters None first and uses the same positive-price definition for the anchor
    recorded_geo_anchors: list[float] = []

    def provider(anchor: float) -> list[tuple[int, int]]:
        recorded_geo_anchors.append(anchor)
        return [(1, 0)]

    r2_res = evaluate_item_r2(
        item_id="DEMO_ITEM_NONE",
        chosen_prices=[None, Decimal("10.50"), Decimal("15.75"), Decimal("22.30")],  # type: ignore[list-item]
        item_unit="UN",
        ground_truth_ids={1},
        finalist_score_groups=[],
        price_only_group_provider=provider,
        sigmas=[0.0],
        n_noise_draws=1,
        seed=42,
    )
    assert recorded_geo_anchors[0].hex() == "0x1.ee655b88c5fcap+3"
    assert r2_res.system_r10[0.0] == 0.0

    # Golden evaluate_item_r2 with inf and NaN (hex anchors extracted from commit 462be7d)
    for inf_prices in ([float("inf"), Decimal("10.0")], [Decimal("Infinity"), Decimal("10.0")]):
        inf_anchors: list[float] = []
        inf_res = evaluate_item_r2(
            item_id="DEMO_INF",
            chosen_prices=inf_prices,
            item_unit="UN",
            ground_truth_ids={1},
            finalist_score_groups=[],
            price_only_group_provider=lambda a, buf=inf_anchors: buf.append(a) or [(1, 1)],
            sigmas=[0.0, 0.25],
            n_noise_draws=2,
            seed=42,
        )
        assert [a.hex() for a in inf_anchors] == ["inf", "inf", "inf", "inf", "inf"]
        assert inf_res.price_only_r10 == {0.0: 1.0, 0.25: 1.0}
        assert inf_res.is_easy is True

    nan_anchors: list[float] = []
    nan_res = evaluate_item_r2(
        item_id="DEMO_nan_with_valid",
        chosen_prices=[float("nan"), Decimal("8.0"), Decimal("32.0")],
        item_unit="UN",
        ground_truth_ids={1},
        finalist_score_groups=[],
        price_only_group_provider=lambda a: nan_anchors.append(a) or [(1, 1)],
        sigmas=[0.0, 0.25],
        n_noise_draws=2,
        seed=42,
    )
    assert [a.hex() for a in nan_anchors] == [
        "0x1.fffffffffffffp+3",
        "0x1.fffffffffffffp+3",
        "0x1.db5089fc976ebp+3",
        "0x1.fffffffffffffp+3",
        "0x1.e98efeaf201a1p+3",
    ]
    assert nan_res.price_only_r10 == {0.0: 1.0, 0.25: 1.0}
    assert nan_res.is_easy is True

    with pytest.raises(ValueError, match="no positive chosen price"):
        evaluate_item_r2(
            item_id="DEMO_NAN_ONLY",
            chosen_prices=[float("nan")],
            item_unit="UN",
            ground_truth_ids={1},
            finalist_score_groups=[],
            price_only_group_provider=lambda _a: [(1, 0)],
            sigmas=[0.0],
            n_noise_draws=1,
            seed=42,
        )


def test_hamilton_apportionment_proportional_and_tie_break():
    from evaluation.battery.price_guess_draw import apportion_hamilton

    # Standard largest-remainder apportionment (synthetic proportions)
    alloc = apportion_hamilton({"R1": 94, "R2": 129, "R3": 1}, total_size=20)
    assert alloc == {"R1": 8, "R2": 12, "R3": 0}
    assert sum(alloc.values()) == 20

    # Equal remainders: ties broken by ascending report_id regardless of input dict order
    tie_two = apportion_hamilton({"R_BETA": 10, "R_ALPHA": 10}, total_size=1)
    assert tie_two == {"R_ALPHA": 1, "R_BETA": 0}

    tie_three = apportion_hamilton({"R_C": 5, "R_B": 5, "R_A": 5}, total_size=5)
    assert tie_three == {"R_A": 2, "R_B": 2, "R_C": 1}

    # Exact division with zero remainder
    exact = apportion_hamilton({"R_B": 20, "R_A": 10}, total_size=3)
    assert exact == {"R_A": 1, "R_B": 2}


def test_hamilton_apportionment_validation_errors():
    from evaluation.battery.price_guess_draw import apportion_hamilton

    with pytest.raises(ValueError, match="non-negative"):
        apportion_hamilton({"R1": 10}, total_size=-1)
    with pytest.raises(ValueError, match="non-empty"):
        apportion_hamilton({}, total_size=5)
    with pytest.raises(ValueError, match="exceeds"):
        apportion_hamilton({"R1": 3, "R2": 4}, total_size=10)
    with pytest.raises(ValueError, match="non-negative integer"):
        apportion_hamilton({"R1": -2, "R2": 10}, total_size=5)
    with pytest.raises(ValueError, match="non-negative integer"):
        apportion_hamilton({"R1": True, "R2": 10}, total_size=5)


def test_draw_price_guess_items_exclusion_determinism_and_order_independence():
    from evaluation.battery.price_guess_draw import PRICE_GUESS_SEED, draw_price_guess_items
    from evaluation.benchmark import compute_geometric_mean_anchor

    items = _demo_items()
    items_by_id = {it.item_id: it for it in items}
    excluded = [
        "REP_A_02",
        "REP_A_10",
        "REP_B_01",
        "REP_B_07",
        "REP_B_12",
        "REP_B_18",
        "REP_B_21",
    ]

    res_a = draw_price_guess_items(
        items,
        excluded_item_ids=excluded,
        sample_size=10,
        seed=PRICE_GUESS_SEED,
        expected_exclusion_count=7,
    )
    res_b = draw_price_guess_items(
        items,
        excluded_item_ids=excluded,
        sample_size=10,
        seed=PRICE_GUESS_SEED,
        expected_exclusion_count=7,
    )
    assert res_a == res_b

    # Input-order independence (both items and excluded_item_ids shuffled)
    rng = random.Random(999)
    shuffled_items = list(items)
    rng.shuffle(shuffled_items)
    shuffled_excluded = list(reversed(excluded))
    res_shuffled = draw_price_guess_items(
        shuffled_items,
        excluded_item_ids=shuffled_excluded,
        sample_size=10,
        seed=PRICE_GUESS_SEED,
        expected_exclusion_count=7,
    )
    assert res_shuffled == res_a

    # Different seed produces a different draw
    res_other_seed = draw_price_guess_items(
        items,
        excluded_item_ids=excluded,
        sample_size=10,
        seed=PRICE_GUESS_SEED + 1,
        expected_exclusion_count=7,
    )
    assert res_other_seed["scoring_anchor"] != res_a["scoring_anchor"]

    # Eligible counts: 12, 16, 2 -> total 30. Sample 10: 4.0, 5.333, 0.667 -> 4, 5, 1
    assert res_a["universe_count"] == 37
    assert res_a["excluded_count"] == 7
    assert res_a["eligible_count"] == 30
    assert res_a["eligible_counts_by_stratum"] == {"REP_A": 12, "REP_B": 16, "REP_C": 2}
    assert res_a["drawn_counts_by_stratum"] == {"REP_A": 4, "REP_B": 5, "REP_C": 1}
    assert sum(res_a["drawn_counts_by_stratum"].values()) == 10

    sheet = res_a["session_sheet"]
    anchors = res_a["scoring_anchor"]
    assert len(sheet) == 10
    assert len(anchors) == 10

    drawn_ids = [row["item_id"] for row in anchors]
    assert len(set(drawn_ids)) == 10
    assert set(drawn_ids).isdisjoint(set(excluded))

    for idx, (sheet_row, anchor_row) in enumerate(zip(sheet, anchors, strict=True), start=1):
        assert set(sheet_row.keys()) == {"order", "description", "unit", "quantity"}
        assert sheet_row["order"] == idx
        assert set(anchor_row.keys()) == {
            "order",
            "item_id",
            "report_id",
            "geometric_mean_anchor",
        }
        assert anchor_row["order"] == idx

        src = items_by_id[anchor_row["item_id"]]
        assert sheet_row["description"] == src.description
        assert sheet_row["unit"] == src.unit
        assert sheet_row["quantity"] == src.quantity
        assert anchor_row["report_id"] == src.report_id
        assert anchor_row["geometric_mean_anchor"] == pytest.approx(
            compute_geometric_mean_anchor(src.chosen_prices), rel=1e-12
        )


def test_draw_price_guess_items_errors_on_bad_exclusion_or_missing_stratum():
    from evaluation.battery.price_guess_draw import PriceGuessItem, draw_price_guess_items

    items = _demo_items()
    valid_excluded = [
        "REP_A_02",
        "REP_A_10",
        "REP_B_01",
        "REP_B_07",
        "REP_B_12",
        "REP_B_18",
        "REP_B_21",
    ]

    # Exclusion count does not match expected 7
    with pytest.raises(ValueError, match="Expected exactly 7"):
        draw_price_guess_items(
            items,
            excluded_item_ids=valid_excluded[:6],
            sample_size=10,
            expected_exclusion_count=7,
        )

    # Excluded item not in universe
    with pytest.raises(ValueError, match="not in universe"):
        draw_price_guess_items(
            items,
            excluded_item_ids=[*valid_excluded[:6], "UNKNOWN_ITEM_99"],
            sample_size=10,
            expected_exclusion_count=7,
        )

    # Missing report_id (missing stratum)
    bad_stratum_items = [
        *items[:-1],
        PriceGuessItem(
            item_id="REP_C_02",
            report_id="   ",
            description="Missing stratum",
            unit="KG",
            quantity="4",
            chosen_prices=(Decimal("10.00"),),
        ),
    ]
    with pytest.raises(ValueError, match="report_id"):
        draw_price_guess_items(
            bad_stratum_items,
            excluded_item_ids=valid_excluded,
            sample_size=10,
            expected_exclusion_count=7,
        )

    # Duplicate item_id
    dup_items = [*items, items[0]]
    with pytest.raises(ValueError, match="Duplicate item_id"):
        draw_price_guess_items(
            dup_items,
            excluded_item_ids=valid_excluded,
            sample_size=10,
            expected_exclusion_count=7,
        )


def test_run_price_guess_draw_command_writes_artifacts_and_manifest(tmp_path: Path, capsys):
    eval_a = _build_demo_eval_dir(tmp_path / "run_a", shuffle_reports=False)
    eval_b = _build_demo_eval_dir(tmp_path / "run_b", shuffle_reports=True)
    out_a = eval_a / "palpites"
    out_b = eval_b / "palpites"

    call_command(
        "draw_price_guess_items",
        eval_dir=str(eval_a),
        output_dir=str(out_a),
        sample_size=10,
    )
    stdout_text = capsys.readouterr().out
    assert "Demo specification" not in stdout_text
    assert "Demo_Cotacao_A_" not in stdout_text

    call_command(
        "draw_price_guess_items",
        eval_dir=str(eval_b),
        output_dir=str(out_b),
        sample_size=10,
    )

    sheet_a = json.loads((out_a / "folha-sessao.json").read_text(encoding="utf-8"))
    sheet_b = json.loads((out_b / "folha-sessao.json").read_text(encoding="utf-8"))
    anchor_a = json.loads((out_a / "ancora-pontuacao.json").read_text(encoding="utf-8"))
    anchor_b = json.loads((out_b / "ancora-pontuacao.json").read_text(encoding="utf-8"))
    manifest_a = json.loads((out_a / "manifesto.json").read_text(encoding="utf-8"))

    assert sheet_a == sheet_b
    assert anchor_a == anchor_b
    assert len(sheet_a) == 10
    assert len(anchor_a) == 10
    assert manifest_a["seed"] == 263795206
    assert manifest_a["universe_count"] == 37
    assert manifest_a["excluded_count"] == 7
    assert manifest_a["eligible_count"] == 30
    assert sum(manifest_a["drawn_counts_by_stratum"].values()) == 10
    assert len(manifest_a["excluded_item_ids"]) == 7
    assert manifest_a["code_version"]["git_commit"]
    assert "key" not in manifest_a["input_files"]

    from evaluation.battery.price_guess_draw import DEFAULT_REPORT_PATTERN

    assert DEFAULT_REPORT_PATTERN == "*Cotacao*.json"

    # Verify SHA-256 digests recorded in manifest match actual files
    expected_sheet_sha = hashlib.sha256((out_a / "folha-sessao.json").read_bytes()).hexdigest()
    expected_anchor_sha = hashlib.sha256((out_a / "ancora-pontuacao.json").read_bytes()).hexdigest()
    assert manifest_a["output_files"]["session_sheet"]["sha256"] == expected_sheet_sha
    assert manifest_a["output_files"]["scoring_anchor"]["sha256"] == expected_anchor_sha
    assert (
        manifest_a["input_files"]["dataset_split"]["sha256"]
        == hashlib.sha256((eval_a / "dataset_split.json").read_bytes()).hexdigest()
    )
    assert (
        manifest_a["input_files"]["ground_truth_resolved"]["sha256"]
        == hashlib.sha256((eval_a / "ground_truth_resolved.json").read_bytes()).hexdigest()
    )
    assert (
        manifest_a["input_files"]["sample_pairs"]["sha256"]
        == hashlib.sha256((eval_a / "julgamento" / "pares-amostra.json").read_bytes()).hexdigest()
    )


def test_run_price_guess_draw_refuses_bad_split_missing_stratum_bad_exclusion_and_repo_path(
    tmp_path: Path,
):
    from evaluation.battery.price_guess_draw import run_price_guess_draw

    # 1. Refuses output inside git repository outside dados-dominio/
    eval_dir = _build_demo_eval_dir(tmp_path / "base")
    fake_repo = tmp_path / "repo"
    (fake_repo / ".git").mkdir(parents=True)
    with pytest.raises(CommandError, match="git repository|dados-dominio"):
        call_command(
            "draw_price_guess_items",
            eval_dir=str(eval_dir),
            output_dir=str(fake_repo / "code" / "palpites"),
            sample_size=10,
        )

    # Allows inside dados-dominio/ of a git repo
    allowed_out = fake_repo / "dados-dominio" / "avaliacao" / "palpites"
    call_command(
        "draw_price_guess_items",
        eval_dir=str(eval_dir),
        output_dir=str(allowed_out),
        sample_size=10,
    )
    assert (allowed_out / "folha-sessao.json").is_file()

    # 2. Missing stratum in ground_truth_resolved.json
    bad_gt_dir = _build_demo_eval_dir(tmp_path / "bad_gt")
    gt_path = bad_gt_dir / "ground_truth_resolved.json"
    gt_data = json.loads(gt_path.read_text(encoding="utf-8"))
    gt_data["resolved_items"].pop("Demo_Cotacao_C_it1_p1")
    gt_path.write_text(json.dumps(gt_data), encoding="utf-8")
    with pytest.raises(ValueError, match="missing.*ground truth|stratum"):
        run_price_guess_draw(
            eval_dir=bad_gt_dir, output_dir=bad_gt_dir / "palpites", sample_size=10
        )

    # 3. Sample pairs resolving to != 7 distinct items
    bad_exc_dir = _build_demo_eval_dir(tmp_path / "bad_exc")
    pa_path = bad_exc_dir / "julgamento" / "pares-amostra.json"
    pa_data = json.loads(pa_path.read_text(encoding="utf-8"))
    pa_data = [row for row in pa_data if row["item"] != "I001"]
    pa_path.write_text(json.dumps(pa_data), encoding="utf-8")
    with pytest.raises(ValueError, match="Expected exactly 7"):
        run_price_guess_draw(
            eval_dir=bad_exc_dir, output_dir=bad_exc_dir / "palpites", sample_size=10
        )

    # 4. Tampered split hash
    bad_split_dir = _build_demo_eval_dir(tmp_path / "bad_split")
    split_path = bad_split_dir / "dataset_split.json"
    split_data = json.loads(split_path.read_text(encoding="utf-8"))
    split_data["sha256_hash"] = "0" * 64
    split_path.write_text(json.dumps(split_data), encoding="utf-8")
    with pytest.raises(ValueError, match="SHA-256"):
        run_price_guess_draw(
            eval_dir=bad_split_dir, output_dir=bad_split_dir / "palpites", sample_size=10
        )


def test_draw_price_guess_items_golden_default_sample_size_and_full_stratum_quota():
    from evaluation.battery.price_guess_draw import draw_price_guess_items

    items = _demo_items()
    items_by_id = {it.item_id: it for it in items}
    excluded = [
        "REP_A_02",
        "REP_A_10",
        "REP_B_01",
        "REP_B_07",
        "REP_B_12",
        "REP_B_18",
        "REP_B_21",
    ]

    # Default sample_size=20 and seed=PRICE_GUESS_SEED (golden order across strata)
    golden_ids = [
        "REP_A_09",
        "REP_A_05",
        "REP_B_19",
        "REP_A_01",
        "REP_A_13",
        "REP_B_13",
        "REP_B_02",
        "REP_B_05",
        "REP_A_07",
        "REP_B_20",
        "REP_A_12",
        "REP_B_15",
        "REP_B_10",
        "REP_B_08",
        "REP_B_09",
        "REP_A_04",
        "REP_B_16",
        "REP_C_02",
        "REP_A_03",
        "REP_B_06",
    ]
    res = draw_price_guess_items(items, excluded_item_ids=excluded)
    assert res["sample_size"] == 20
    assert [row["item_id"] for row in res["scoring_anchor"]] == golden_ids
    assert [row["description"] for row in res["session_sheet"]] == [
        items_by_id[iid].description for iid in golden_ids
    ]

    # Quota equal to stratum size for every stratum (catches replace=True mutation)
    full_quota_res = draw_price_guess_items(
        items,
        excluded_item_ids=excluded,
        sample_size=30,
    )
    drawn_full_ids = [row["item_id"] for row in full_quota_res["scoring_anchor"]]
    assert len(drawn_full_ids) == 30
    assert len(set(drawn_full_ids)) == 30
    expected_eligible = {it.item_id for it in items} - set(excluded)
    assert set(drawn_full_ids) == expected_eligible


def test_draw_price_guess_items_anchor_failure_names_item_id():
    from evaluation.battery.price_guess_draw import PriceGuessItem, draw_price_guess_items

    items = _demo_items()
    valid_excluded = [
        "REP_A_02",
        "REP_A_10",
        "REP_B_01",
        "REP_B_07",
        "REP_B_12",
        "REP_B_18",
        "REP_B_21",
    ]
    bad_price_items = [
        *items[:-1],
        PriceGuessItem(
            item_id="REP_C_02",
            report_id="REP_C",
            description="Demo no positive price item",
            unit="KG",
            quantity="4",
            chosen_prices=(Decimal("0.00"),),
        ),
    ]
    with pytest.raises(ValueError, match="REP_C_02"):
        draw_price_guess_items(bad_price_items, excluded_item_ids=valid_excluded, sample_size=10)


def test_run_price_guess_draw_default_sample_size_and_quotation_reports_manifest(tmp_path: Path):
    eval_dir = _build_demo_eval_dir(tmp_path / "default_size")
    out_dir = eval_dir / "palpites"

    # Call command without sample_size to exercise default sample_size=20
    call_command(
        "draw_price_guess_items",
        eval_dir=str(eval_dir),
        output_dir=str(out_dir),
    )

    sheet = json.loads((out_dir / "folha-sessao.json").read_text(encoding="utf-8"))
    anchor = json.loads((out_dir / "ancora-pontuacao.json").read_text(encoding="utf-8"))
    manifest = json.loads((out_dir / "manifesto.json").read_text(encoding="utf-8"))
    assert len(sheet) == 20
    assert len(anchor) == 20
    assert manifest["sample_size"] == 20
    assert sum(manifest["drawn_counts_by_stratum"].values()) == 20

    expected_reports = []
    for rep_id in ("Demo_Cotacao_A", "Demo_Cotacao_B", "Demo_Cotacao_C"):
        rep_path = eval_dir / f"{rep_id}.json"
        expected_reports.append(
            {
                "report_id": rep_id,
                "file": rep_path.name,
                "sha256": hashlib.sha256(rep_path.read_bytes()).hexdigest(),
            }
        )
    assert manifest["input_files"]["quotation_reports"] == expected_reports
    assert manifest["numpy_version"] == np.__version__
    assert manifest["rng_bit_generator"] == type(np.random.default_rng().bit_generator).__name__
    assert manifest["rng_calls"] == [
        {
            "step": "stratum_choice",
            "report_id": "Demo_Cotacao_A",
            "method": "choice",
            "population_size": 12,
            "size": 8,
            "replace": False,
        },
        {
            "step": "stratum_choice",
            "report_id": "Demo_Cotacao_B",
            "method": "choice",
            "population_size": 16,
            "size": 11,
            "replace": False,
        },
        {
            "step": "stratum_choice",
            "report_id": "Demo_Cotacao_C",
            "method": "choice",
            "population_size": 2,
            "size": 1,
            "replace": False,
        },
        {
            "step": "sheet_order",
            "method": "permutation",
            "size": 20,
        },
    ]


def test_run_price_guess_draw_additional_error_branches(tmp_path: Path):
    from evaluation.battery.price_guess_draw import run_price_guess_draw

    # 1. Ambiguous query match in sample exclusions (two items share description)
    amb_dir = _build_demo_eval_dir(tmp_path / "ambiguous_excl")
    rep_a_path = amb_dir / "Demo_Cotacao_A.json"
    rep_a_data = json.loads(rep_a_path.read_text(encoding="utf-8"))
    # Copy item 2 query description onto item 3 so sample query matches 2 universe items
    rep_a_data["items"][2]["short_description"] = rep_a_data["items"][1]["short_description"]
    rep_a_data["items"][2]["description"] = rep_a_data["items"][1]["description"]
    rep_a_path.write_text(json.dumps(rep_a_data, indent=2), encoding="utf-8")
    with pytest.raises(ValueError, match="ambiguously"):
        run_price_guess_draw(eval_dir=amb_dir, output_dir=amb_dir / "palpites")

    # 2. Inconsistent consulta for the same sample item code
    inc_dir = _build_demo_eval_dir(tmp_path / "inconsistent_query")
    pa_path = inc_dir / "julgamento" / "pares-amostra.json"
    pa_data = json.loads(pa_path.read_text(encoding="utf-8"))
    pa_data[1]["consulta"] = "Different query for same sample item code"
    pa_path.write_text(json.dumps(pa_data, indent=2), encoding="utf-8")
    with pytest.raises(ValueError, match="inconsistent"):
        run_price_guess_draw(eval_dir=inc_dir, output_dir=inc_dir / "palpites")

    # 3. Overlap between tuning_items and measurement_items in dataset_split.json
    ov_dir = _build_demo_eval_dir(tmp_path / "overlap_split")
    sp_path = ov_dir / "dataset_split.json"
    sp_data = json.loads(sp_path.read_text(encoding="utf-8"))
    sp_data["measurement_items"].append(sp_data["tuning_items"][0])
    sp_data["sha256_hash"] = hashlib.sha256(
        json.dumps(
            {
                "tuning_items": sp_data["tuning_items"],
                "measurement_items": sp_data["measurement_items"],
            },
            sort_keys=True,
        ).encode("utf-8")
    ).hexdigest()
    sp_path.write_text(json.dumps(sp_data, indent=2), encoding="utf-8")
    with pytest.raises(ValueError, match="overlap"):
        run_price_guess_draw(eval_dir=ov_dir, output_dir=ov_dir / "palpites")

    # 4. Duplicate report_id across quotation report files
    dup_rep_dir = _build_demo_eval_dir(tmp_path / "dup_report_id")
    rep_b_copy = json.loads((dup_rep_dir / "Demo_Cotacao_B.json").read_text(encoding="utf-8"))
    rep_b_copy["report_id"] = "Demo_Cotacao_A"
    (dup_rep_dir / "Demo_Cotacao_B_dup.json").write_text(
        json.dumps(rep_b_copy, indent=2), encoding="utf-8"
    )
    with pytest.raises(ValueError, match="Duplicate quotation report_id"):
        run_price_guess_draw(eval_dir=dup_rep_dir, output_dir=dup_rep_dir / "palpites")

    # 5. Item present in split and ground truth, but missing from quotation report
    miss_rep_dir = _build_demo_eval_dir(tmp_path / "missing_report_item")
    rep_c_path = miss_rep_dir / "Demo_Cotacao_C.json"
    rep_c_data = json.loads(rep_c_path.read_text(encoding="utf-8"))
    rep_c_data["items"] = [it for it in rep_c_data["items"] if it["item_number"] != 2]
    rep_c_path.write_text(json.dumps(rep_c_data, indent=2), encoding="utf-8")
    with pytest.raises(ValueError, match="missing from quotation report"):
        run_price_guess_draw(eval_dir=miss_rep_dir, output_dir=miss_rep_dir / "palpites")


def test_i1_price_guess_draw_common_errors_omit_identifiers(tmp_path: Path):
    from evaluation.battery.price_guess_draw import run_price_guess_draw

    sentinels = ("Demo_Cotacao_A", "Demo_Cotacao_B", "Demo_Cotacao_C", "I001", "I002")

    # 1. Duplicate report_id across quotation report files (via draw_common.load_quotation_reports)
    dup_rep_dir = _build_demo_eval_dir(tmp_path / "pg_dup_rep")
    rep_b_copy = json.loads((dup_rep_dir / "Demo_Cotacao_B.json").read_text(encoding="utf-8"))
    rep_b_copy["report_id"] = "Demo_Cotacao_A"
    (dup_rep_dir / "Demo_Cotacao_B_dup.json").write_text(
        json.dumps(rep_b_copy, indent=2), encoding="utf-8"
    )
    with pytest.raises(ValueError, match="Duplicate quotation report_id") as exc:
        run_price_guess_draw(eval_dir=dup_rep_dir, output_dir=dup_rep_dir / "palpites")
    for s in sentinels:
        assert s not in str(exc.value), f"Sentinel {s!r} leaked in: {exc.value!r}"

    # 2. Ambiguous query match in draw_common.resolve_sample_exclusions
    amb_dir = _build_demo_eval_dir(tmp_path / "pg_amb")
    rep_a_path = amb_dir / "Demo_Cotacao_A.json"
    rep_a_data = json.loads(rep_a_path.read_text(encoding="utf-8"))
    rep_a_data["items"][2]["short_description"] = rep_a_data["items"][1]["short_description"]
    rep_a_data["items"][2]["description"] = rep_a_data["items"][1]["description"]
    rep_a_path.write_text(json.dumps(rep_a_data, indent=2), encoding="utf-8")
    with pytest.raises(ValueError, match="ambiguously") as exc:
        run_price_guess_draw(eval_dir=amb_dir, output_dir=amb_dir / "palpites")
    for s in sentinels:
        assert s not in str(exc.value), f"Sentinel {s!r} leaked in: {exc.value!r}"

    # 3. Inconsistent consulta in draw_common.resolve_sample_exclusions
    inc_dir = _build_demo_eval_dir(tmp_path / "pg_inc")
    pa_path = inc_dir / "julgamento" / "pares-amostra.json"
    pa_data = json.loads(pa_path.read_text(encoding="utf-8"))
    pa_data[1]["consulta"] = "Different query for same sample item code"
    pa_path.write_text(json.dumps(pa_data, indent=2), encoding="utf-8")
    with pytest.raises(ValueError, match="inconsistent") as exc:
        run_price_guess_draw(eval_dir=inc_dir, output_dir=inc_dir / "palpites")
    for s in sentinels:
        assert s not in str(exc.value), f"Sentinel {s!r} leaked in: {exc.value!r}"

    # 4. Duplicate item_number in quotation report via draw_common.load_quotation_reports
    dup_num_dir = _build_demo_eval_dir(tmp_path / "pg_dup_num")
    rep_c_path = dup_num_dir / "Demo_Cotacao_C.json"
    rep_c_data = json.loads(rep_c_path.read_text(encoding="utf-8"))
    rep_c_data["items"][1]["item_number"] = 1
    rep_c_path.write_text(json.dumps(rep_c_data, indent=2), encoding="utf-8")
    with pytest.raises(ValueError, match="2nd item.*3rd quotation report") as exc:
        run_price_guess_draw(eval_dir=dup_num_dir, output_dir=dup_num_dir / "palpites")
    for s in sentinels:
        assert s not in str(exc.value), f"Sentinel {s!r} leaked in: {exc.value!r}"
