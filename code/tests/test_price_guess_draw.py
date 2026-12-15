"""Tests for the R3 price guess draw (C33)."""

from __future__ import annotations

import random
from decimal import Decimal

import pytest


def _synthetic_items():
    from evaluation.battery.price_guess_draw import PriceGuessItem

    items: list[PriceGuessItem] = []
    # Stratum A: 14 items (2 will be excluded -> 12 eligible)
    for i in range(1, 15):
        items.append(
            PriceGuessItem(
                item_id=f"REP_A_{i:02d}",
                report_id="REP_A",
                description=f"Synthetic cleaning item A-{i:02d}",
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
                description=f"Synthetic office item B-{i:02d}",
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
                description=f"Synthetic miscellaneous item C-{i:02d}",
                unit="KG",
                quantity=str(2 * i),
                chosen_prices=(Decimal("100.00") * i,),
            )
        )
    return items


def test_compute_geometric_mean_anchor_matches_r2_zero_sigma():
    from evaluation.benchmark import compute_geometric_mean_anchor, generate_anchor_prices

    chosen = [Decimal("10.00"), Decimal("40.00"), Decimal("20.00")]
    anchor = compute_geometric_mean_anchor(chosen)
    expected = generate_anchor_prices(chosen, sigmas=[0.0], n_draws=1, seed=42)[0.0][0]
    assert anchor == pytest.approx(expected, rel=1e-12)
    assert anchor == pytest.approx(20.0, rel=1e-12)

    with pytest.raises(ValueError, match="positive price"):
        compute_geometric_mean_anchor([])
    with pytest.raises(ValueError, match="positive price"):
        compute_geometric_mean_anchor([Decimal("0"), Decimal("-5.00")])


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

    items = _synthetic_items()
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

    items = _synthetic_items()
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
