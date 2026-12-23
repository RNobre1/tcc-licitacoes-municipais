"""Tests for the field test analysis (C40): seeded first condition and descriptive summary."""

from __future__ import annotations

import json
import math
import textwrap
from datetime import UTC, date, datetime, timedelta

import pytest

from evaluation.battery import field_test_analysis as fta
from evaluation.battery.field_test_analysis import (
    PriceSurveyRecord,
    analyze_field_test,
    draw_first_condition,
    geometric_mean,
    parse_fixes,
    parse_start_condition,
    parse_surveys,
)

START = "2026-01-05T08:00:00-03:00"  # Monday, at Santarém (UTC-3)


def _raw(
    order: int,
    condition: str,
    *,
    hours: float,
    items: int = 1,
    start: str = START,
    source: str = "message",
    material: str = "Material A",
) -> dict:
    """A typed survey whose closing instant is ``hours`` after its start."""
    closed = datetime.fromisoformat(start) + timedelta(hours=hours)
    return {
        "order": order,
        "condition": condition,
        "material_type": material,
        "started_at": start,
        "closed_at": closed.isoformat(),
        "item_count": items,
        "date_source": source,
    }


def _fixture_raw() -> list[dict]:
    # Hand-computed: system per-item hours 1 and 9; current per-item hours 2 and 6.
    # Geometric means: system sqrt(1 * 9) = 3; current sqrt(2 * 6) = sqrt(12).
    # Ratio system/current = 3 / sqrt(12) = sqrt(3) / 2. Arithmetic means: 5 and 4, ratio 1.25.
    return [
        _raw(1, "system", hours=4, items=4),
        _raw(2, "current_tool", hours=2),
        _raw(3, "system", hours=9),
        _raw(4, "current_tool", hours=6),
    ]


def _fixture_surveys():
    return parse_surveys(_fixture_raw())


# --- draw of the first condition -------------------------------------------------------------


class _FakeRng:
    def __init__(self, value: int) -> None:
        self.value = value

    def integers(self, high: int) -> int:
        assert high == 2
        return self.value


def test_draw_records_seed_algorithm_condition_and_date():
    draw = draw_first_condition(12345, drawn_on=date(2026, 1, 5))

    assert draw["seed"] == 12345
    assert draw["algorithm"] == fta.DRAW_ALGORITHM
    assert draw["first_condition"] in ("system", "current_tool")
    assert draw["drawn_on"] == "2026-01-05"
    assert draw["numpy_version"]


def test_draw_maps_generator_value_zero_to_system_and_one_to_current(monkeypatch):
    monkeypatch.setattr(fta.np.random, "default_rng", lambda seed: _FakeRng(0))
    assert draw_first_condition(1, drawn_on=date(2026, 1, 5))["first_condition"] == "system"

    monkeypatch.setattr(fta.np.random, "default_rng", lambda seed: _FakeRng(1))
    assert draw_first_condition(1, drawn_on=date(2026, 1, 5))["first_condition"] == "current_tool"


def test_the_condition_vocabulary_is_imported_from_the_session_not_declared_again():
    from evaluation.battery.timing_session_analysis import VALID_CONDITIONS

    assert fta.VALID_CONDITIONS is VALID_CONDITIONS
    assert VALID_CONDITIONS == ("system", "current_tool")


def test_the_draw_algorithm_text_lists_the_conditions_of_the_tuple():
    from evaluation.battery.timing_session_analysis import VALID_CONDITIONS

    draw = draw_first_condition(7, drawn_on=date(2026, 1, 5))

    assert f"0 = {VALID_CONDITIONS[0]}, 1 = {VALID_CONDITIONS[1]}" in draw["algorithm"]


def test_the_same_seed_draws_the_same_condition():
    first = draw_first_condition(999521271, drawn_on=date(2026, 1, 5))["first_condition"]
    for _ in range(3):
        again = draw_first_condition(999521271, drawn_on=date(2026, 1, 5))
        assert again["first_condition"] == first


@pytest.mark.parametrize("seed", [-1, True, "3", 1.5])
def test_draw_refuses_a_seed_that_is_not_a_non_negative_integer(seed):
    with pytest.raises(ValueError, match="seed"):
        draw_first_condition(seed, drawn_on=date(2026, 1, 5))


def test_start_condition_is_read_from_the_draw_file():
    assert parse_start_condition({"first_condition": "current_tool", "seed": 1}) == "current_tool"


@pytest.mark.parametrize("raw", [{"first_condition": "current"}, {}, "current_tool"])
def test_start_condition_refuses_anything_but_a_known_condition(raw):
    with pytest.raises(ValueError, match="first_condition"):
        parse_start_condition(raw)


# --- geometric mean, ratio and per-item time (hand-computed) ---------------------------------


def test_geometric_mean_and_ratio_match_hand_computed_values():
    result = analyze_field_test(_fixture_surveys(), start_condition="system")

    system = result["summary"]["system"]
    current = result["summary"]["current_tool"]
    assert system["closed_count"] == 2
    assert system["geometric_mean_hours_per_item"] == pytest.approx(3.0)
    assert current["geometric_mean_hours_per_item"] == pytest.approx(math.sqrt(12))
    assert result["summary"]["ratio_system_over_current_tool"] == pytest.approx(math.sqrt(3) / 2)
    assert result["summary"]["ratio_reason"] is None


def test_arithmetic_mean_would_reverse_the_comparison_of_the_conditions():
    result = analyze_field_test(_fixture_surveys(), start_condition="system")
    per_item = {p["order"]: p["hours_per_item"] for p in result["points"]}

    arithmetic_system = (per_item[1] + per_item[3]) / 2
    arithmetic_current = (per_item[2] + per_item[4]) / 2
    assert arithmetic_system > arithmetic_current  # the arithmetic mean says system is slower
    assert result["summary"]["ratio_system_over_current_tool"] < 1  # the geometric mean says faster


def test_geometric_mean_of_known_values():
    assert geometric_mean([2.0, 8.0]) == pytest.approx(4.0)
    assert geometric_mean([5.0]) == pytest.approx(5.0)


@pytest.mark.parametrize("values", [[], [0.0, 1.0], [-1.0, 2.0], [float("nan")]])
def test_geometric_mean_refuses_empty_or_non_positive_values(values):
    with pytest.raises(ValueError):
        geometric_mean(values)


def test_per_item_time_divides_elapsed_hours_by_item_count():
    first = analyze_field_test(_fixture_surveys(), start_condition="system")["points"][0]

    assert first["item_count"] == 4
    assert first["elapsed_hours"] == pytest.approx(4.0)
    assert first["hours_per_item"] == pytest.approx(1.0)  # 4 h / 4 items, not 4 h


def test_elapsed_time_is_wall_clock_over_nights_and_weekends():
    # Friday 18:00 to Monday 09:00 is 6 h + 24 h + 24 h + 9 h = 63 h; nothing is discounted.
    surveys = parse_surveys([_raw(1, "system", hours=63, start="2026-01-02T18:00:00-03:00")])

    point = analyze_field_test(surveys)["points"][0]

    assert point["elapsed_hours"] == pytest.approx(63.0)


def test_each_end_keeps_its_own_offset():
    raw = {
        "order": 1,
        "condition": "system",
        "material_type": "Material A",
        "started_at": "2026-01-05T08:00:00-03:00",  # 11:00 UTC
        "closed_at": "2026-01-05T12:00:00+00:00",  # 12:00 UTC
        "item_count": 1,
        "date_source": "message",
    }

    point = analyze_field_test(parse_surveys([raw]))["points"][0]

    assert point["elapsed_hours"] == pytest.approx(1.0)  # naive wall clock would give 4.0


# --- summary rules ---------------------------------------------------------------------------


def test_a_condition_with_fewer_than_two_closed_quotations_gets_no_summary_and_no_ratio():
    surveys = parse_surveys(
        [
            _raw(1, "system", hours=4, items=4),
            _raw(2, "current_tool", hours=2),
            _raw(3, "current_tool", hours=6),
        ]
    )

    result = analyze_field_test(surveys, start_condition="system")

    assert len(result["points"]) == 3
    system = result["summary"]["system"]
    assert system["closed_count"] == 1
    assert system["geometric_mean_hours_per_item"] is None
    assert "at least 2" in system["reason"]
    assert result["summary"]["current_tool"]["geometric_mean_hours_per_item"] == pytest.approx(
        math.sqrt(12)
    )
    assert result["summary"]["ratio_system_over_current_tool"] is None
    assert result["summary"]["ratio_reason"]


def test_an_open_quotation_is_listed_and_left_out_of_the_averages():
    raw = _fixture_raw()
    raw.append(
        {
            "order": 5,
            "condition": "current_tool",
            "material_type": "Material A",
            "started_at": START,
            "item_count": 2,
            "date_source": "message",
        }
    )

    result = analyze_field_test(parse_surveys(raw), start_condition="system")

    open_point = result["points"][4]
    assert open_point["order"] == 5
    assert open_point["status"] == "open"
    assert open_point["elapsed_hours"] is None
    assert open_point["hours_per_item"] is None
    assert result["summary"]["current_tool"]["closed_count"] == 2
    assert result["summary"]["current_tool"]["geometric_mean_hours_per_item"] == pytest.approx(
        math.sqrt(12)
    )
    assert any("order 5" in w and "open" in w for w in result["warnings"])


def test_system_dates_come_from_the_price_survey_and_current_dates_from_the_log():
    calls: list[int] = []

    def lookup(procurement_id: int) -> PriceSurveyRecord:
        calls.append(procurement_id)
        return PriceSurveyRecord(
            started_at=datetime(2026, 1, 5, 11, 0, tzinfo=UTC),
            closed_at=datetime(2026, 1, 5, 15, 0, tzinfo=UTC),
            item_count=4,
        )

    raw = [
        {"order": 1, "condition": "system", "material_type": "Material A", "procurement_id": 42},
        _raw(2, "current_tool", hours=2),
    ]

    result = analyze_field_test(parse_surveys(raw, lookup=lookup), start_condition="system")

    system_point, current_point = result["points"]
    assert calls == [42]
    assert system_point["date_source"] == "system_record"
    assert system_point["item_count"] == 4
    assert system_point["hours_per_item"] == pytest.approx(1.0)  # 4 h over the 4 requested items
    assert current_point["date_source"] == "message"
    assert current_point["hours_per_item"] == pytest.approx(2.0)


# --- protocol deviations are reported, and the count goes on ---------------------------------


def test_a_broken_alternation_is_pointed_at_and_the_count_goes_on():
    surveys = parse_surveys(
        [
            _raw(1, "system", hours=4, items=4),
            _raw(2, "system", hours=5),
            _raw(3, "current_tool", hours=2),
            _raw(4, "current_tool", hours=6),
        ]
    )

    result = analyze_field_test(surveys, start_condition="system")

    assert any("order 2" in w and "alternation" in w for w in result["warnings"])
    assert any("order 4" in w and "alternation" in w for w in result["warnings"])
    assert result["summary"]["system"]["closed_count"] == 2
    assert result["summary"]["ratio_system_over_current_tool"] is not None


def test_a_start_different_from_the_draw_is_pointed_at_and_the_count_goes_on():
    result = analyze_field_test(_fixture_surveys(), start_condition="current_tool")

    assert any("order 1" in w and "draw" in w for w in result["warnings"])
    assert result["start"] == {"first_condition": "current_tool"}
    assert result["summary"]["ratio_system_over_current_tool"] == pytest.approx(math.sqrt(3) / 2)


def test_a_missing_draw_is_reported_as_not_checked():
    result = analyze_field_test(_fixture_surveys())

    assert result["start"] is None
    assert any("not checked" in w for w in result["warnings"])


def test_fixes_are_reported_next_to_the_numbers_without_changing_them():
    fixes = parse_fixes(
        [{"date": "2026-01-10", "order": 2, "reason": "price bank showed a stale date"}],
        known_orders={1, 2, 3, 4},
    )

    with_fixes = analyze_field_test(_fixture_surveys(), fixes=fixes, start_condition="system")
    without = analyze_field_test(_fixture_surveys(), start_condition="system")

    assert with_fixes["fixes"] == [
        {"date": "2026-01-10", "order": 2, "reason": "price bank showed a stale date"}
    ]
    assert with_fixes["summary"] == without["summary"]
    assert with_fixes["points"] == without["points"]


def test_the_same_log_gives_the_same_json_text():
    first = json.dumps(analyze_field_test(_fixture_surveys(), start_condition="system"))
    second = json.dumps(analyze_field_test(_fixture_surveys(), start_condition="system"))

    assert first == second


# --- validation: every refusal names the quotation by position, never by identifier ----------


def _with_bad_second_entry(bad: dict, *, lookup=None) -> None:
    parse_surveys([_raw(1, "system", hours=1), bad], lookup=lookup)


@pytest.mark.parametrize(
    ("bad", "fragment"),
    [
        (_raw(2, "current_tool", hours=-1), "not after"),
        (_raw(2, "current_tool", hours=0), "not after"),
        (_raw(2, "current_tool", hours=1, items=0), "item_count"),
        (_raw(2, "current", hours=1), "condition"),  # the old spelling is refused
        (_raw(1, "current_tool", hours=1), "repeated"),
        (_raw(2, "current_tool", hours=1, start="2026-01-05T08:00:00"), "offset"),
        (_raw(2, "current_tool", hours=1, source="whatsapp"), "date_source"),
        (
            {k: v for k, v in _raw(2, "current_tool", hours=1).items() if k != "material_type"},
            "material_type",
        ),
        (
            {**_raw(2, "current_tool", hours=1), "closed": "2026-01-05T09:00:00-03:00"},
            "unknown field",
        ),
        (
            {
                "order": 2,
                "condition": "current_tool",
                "material_type": "M",
                "item_count": 1,
                "started_at": START,
                "date_source": "message",
                "closed_at": "2026-01-05T09:00:00-03:00",
                "procurement_id": 42,
            },
            "cannot be given together",
        ),
        (
            {"order": 2, "condition": "current_tool", "material_type": "M", "procurement_id": 42},
            "only valid for condition 'system'",
        ),
    ],
)
def test_invalid_survey_is_refused_with_its_position(bad, fragment):
    def lookup(_pid: int) -> PriceSurveyRecord:
        return PriceSurveyRecord(
            started_at=datetime(2026, 1, 5, 11, 0, tzinfo=UTC),
            closed_at=datetime(2026, 1, 5, 12, 0, tzinfo=UTC),
            item_count=1,
        )

    with pytest.raises(ValueError, match="position 2") as excinfo:
        _with_bad_second_entry(bad, lookup=lookup)
    assert fragment in str(excinfo.value)


def test_a_procurement_missing_from_the_price_survey_records_is_refused_without_its_identifier():
    bad = {"order": 2, "condition": "system", "material_type": "M", "procurement_id": 987654321}

    with pytest.raises(ValueError, match="position 2") as excinfo:
        _with_bad_second_entry(bad, lookup=lambda _pid: None)

    assert "not found" in str(excinfo.value)
    assert "987654321" not in str(excinfo.value)


def test_a_price_survey_without_a_start_is_refused():
    bad = {"order": 2, "condition": "system", "material_type": "M", "procurement_id": 42}

    with pytest.raises(ValueError, match="position 2") as excinfo:
        _with_bad_second_entry(bad, lookup=lambda _pid: PriceSurveyRecord(None, None, 4))

    assert "no started_at" in str(excinfo.value)


def test_a_log_without_surveys_is_refused():
    with pytest.raises(ValueError, match="no surveys"):
        parse_surveys([])


@pytest.mark.parametrize(
    ("raw", "fragment"),
    [
        ([{"date": "2026-01-10", "order": 9, "reason": "x"}], "order"),
        ([{"date": "2026-13-01", "order": 2, "reason": "x"}], "date"),
        ([{"date": "2026-01-10", "order": 2, "reason": "  "}], "reason"),
        ([{"date": "2026-01-10", "order": 2}], "reason"),
    ],
)
def test_a_fix_must_name_a_known_order_a_date_and_a_reason(raw, fragment):
    with pytest.raises(ValueError, match=fragment):
        parse_fixes(raw, known_orders={1, 2, 3, 4})


def _typed_system(source: str) -> dict:
    raw = _raw(1, "system", hours=1)
    raw["date_source"] = source
    return raw


def test_a_hand_typed_system_quotation_accepts_only_the_message_as_its_date_source():
    assert parse_surveys([_typed_system("message")])[0].date_source == "message"

    with pytest.raises(ValueError, match="date_source must be 'message'"):
        parse_surveys([_typed_system("price_bank")])


def test_a_hand_typed_current_quotation_accepts_the_commercial_bank_or_the_message():
    for source in ("price_bank", "message"):
        survey = parse_surveys([_raw(1, "current_tool", hours=1, source=source)])[0]
        assert survey.date_source == source


def test_the_system_record_source_is_assigned_only_by_the_code():
    with pytest.raises(ValueError, match="date_source"):
        parse_surveys([_raw(1, "current_tool", hours=1, source="system_record")])
    with pytest.raises(ValueError, match="date_source"):
        parse_surveys([_typed_system("system_record")])


def test_a_procurement_listed_twice_is_refused_with_both_positions():
    def lookup(_pid: int) -> PriceSurveyRecord:
        return PriceSurveyRecord(
            started_at=datetime(2026, 1, 5, 11, 0, tzinfo=UTC),
            closed_at=datetime(2026, 1, 5, 15, 0, tzinfo=UTC),
            item_count=2,
        )

    raw = [
        {"order": 1, "condition": "system", "material_type": "M", "procurement_id": 987654},
        {"order": 2, "condition": "system", "material_type": "M", "procurement_id": 987654},
    ]

    with pytest.raises(ValueError, match="position 2") as excinfo:
        parse_surveys(raw, lookup=lookup)

    assert "position 1" in str(excinfo.value)
    assert "987654" not in str(excinfo.value)


def test_an_order_gap_is_pointed_out_and_the_count_goes_on():
    surveys = parse_surveys(
        [
            _raw(1, "system", hours=4, items=4),
            _raw(2, "current_tool", hours=2),
            _raw(4, "system", hours=9),
            _raw(5, "current_tool", hours=6),
        ]
    )

    result = analyze_field_test(surveys, start_condition="system")

    assert any("orders missing from the log: 3" in w for w in result["warnings"])
    assert result["summary"]["ratio_system_over_current_tool"] == pytest.approx(math.sqrt(3) / 2)


def test_a_log_that_does_not_start_at_order_one_is_pointed_out():
    surveys = parse_surveys(
        [
            _raw(2, "system", hours=9),
            _raw(3, "current_tool", hours=2),
            _raw(4, "system", hours=4, items=4),
            _raw(5, "current_tool", hours=6),
        ]
    )

    result = analyze_field_test(surveys, start_condition="system")

    assert any("log starts at order 2, not 1" in w for w in result["warnings"])
    assert result["summary"]["ratio_system_over_current_tool"] is not None


def test_a_complete_log_from_order_one_has_no_order_warning():
    result = analyze_field_test(_fixture_surveys(), start_condition="system")

    assert not any(
        "missing from the log" in w or "starts at order" in w for w in result["warnings"]
    )


def _docstring_example() -> dict:
    """Extract the JSON example from the module docstring, so it cannot go stale."""
    _, marker, rest = (fta.__doc__ or "").partition("Example log")
    assert marker, "the module docstring has no example log"
    block = rest.split("::", 1)[1]
    body: list[str] = []
    for line in block.splitlines():
        if not line.strip():
            if body:
                body.append("")
            continue
        if not line.startswith("    "):
            break
        body.append(line)
    return json.loads(textwrap.dedent("\n".join(body)))


def test_the_docstring_example_is_a_valid_log_that_the_analysis_accepts():
    raw = _docstring_example()
    surveys = parse_surveys(
        raw["surveys"],
        lookup=lambda _pid: PriceSurveyRecord(
            started_at=datetime(2026, 1, 5, 11, 0, tzinfo=UTC),
            closed_at=datetime(2026, 1, 5, 15, 0, tzinfo=UTC),
            item_count=4,
        ),
    )

    result = analyze_field_test(
        surveys,
        fixes=parse_fixes(raw["fixes"], known_orders={survey.order for survey in surveys}),
        start_condition="system",
    )

    assert [point["order"] for point in result["points"]] == [1, 2]
    assert result["warnings"] == []
