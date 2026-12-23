"""Descriptive summary of the January field test (C40): seeded first condition and geometric means.

The field test describes the time of real price quotations. It never accepts or refutes
anything; R3 stays with the timing session.

Conditions alternate by whole procurement: the first quotation takes the condition drawn with
``draw_first_condition`` and the next ones alternate. The draw maps the generator value 0 to
``system`` and 1 to ``current_tool``.

Time per quotation is wall-clock hours from ``started_at`` to ``closed_at``, divided by the
item count of that procurement. Nights, weekends and pauses are not discounted. Each condition
is summarised by the geometric mean of the per-item hours of its closed quotations, and the
ratio is system over current_tool.

Example log (synthetic; the real log never goes into the repository)::

    {
      "surveys": [
        {"order": 1, "condition": "system", "material_type": "Material", "procurement_id": 7},
        {"order": 2, "condition": "current_tool", "material_type": "Material",
         "started_at": "2026-01-05T08:00:00-03:00",
         "closed_at": "2026-01-05T10:00:00-03:00",
         "item_count": 1, "date_source": "message"}
      ],
      "fixes": []
    }
"""

from __future__ import annotations

import math
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

import numpy as np

from evaluation.battery.timing_session_analysis import VALID_CONDITIONS

# Dates typed in the log. system_record is not typed: the code assigns it from our own price
# survey records. price_bank is the commercial price database; message is the clerk's message.
TYPED_DATE_SOURCES: tuple[str, str] = ("price_bank", "message")
MIN_CLOSED_PER_CONDITION = 2
DRAW_ALGORITHM = f"numpy.random.default_rng(seed).integers({len(VALID_CONDITIONS)}); " + ", ".join(
    f"{index} = {condition}" for index, condition in enumerate(VALID_CONDITIONS)
)

_SURVEY_FIELDS = frozenset(
    {
        "order",
        "condition",
        "material_type",
        "procurement_id",
        "started_at",
        "closed_at",
        "item_count",
        "date_source",
    }
)
_TYPED_DATE_FIELDS = frozenset({"started_at", "closed_at", "item_count", "date_source"})
_FIX_FIELDS = frozenset({"date", "order", "reason"})


@dataclass(frozen=True, slots=True)
class PriceSurveyRecord:
    """Dates and item count of one procurement's price survey, as the database holds them."""

    started_at: datetime | None
    closed_at: datetime | None
    item_count: int


@dataclass(frozen=True, slots=True)
class Survey:
    """One validated quotation of the field test log. ``position`` is its place in the log list."""

    position: int
    order: int
    condition: str
    material_type: str
    item_count: int
    started_at: datetime
    closed_at: datetime | None
    date_source: str


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def draw_first_condition(seed: int, *, drawn_on: date) -> dict[str, Any]:
    """Draw the condition of the first quotation; the others alternate from it."""
    if not _is_int(seed) or seed < 0:
        raise ValueError(f"seed must be a non-negative integer, got {seed!r}")
    rng = np.random.default_rng(seed)
    index = int(rng.integers(len(VALID_CONDITIONS)))
    return {
        "seed": seed,
        "algorithm": DRAW_ALGORITHM,
        "numpy_version": np.__version__,
        "first_condition": VALID_CONDITIONS[index],
        "drawn_on": drawn_on.isoformat(),
    }


def parse_start_condition(raw: object) -> str:
    """Read ``first_condition`` from a draw file."""
    if not isinstance(raw, Mapping):
        raise ValueError("draw file must be a JSON object with a first_condition")
    condition = raw.get("first_condition")
    if condition not in VALID_CONDITIONS:
        raise ValueError(f"first_condition must be one of {VALID_CONDITIONS}")
    return str(condition)


def _where(position: int, entry: Mapping[str, Any]) -> str:
    order = entry.get("order")
    if _is_int(order):
        return f"survey at position {position} (order {order})"
    return f"survey at position {position}"


def _instant(value: object, where: str, field: str) -> datetime:
    if not isinstance(value, str):
        raise ValueError(f"{where}: {field} must be an ISO 8601 string")
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(f"{where}: {field} is not an ISO 8601 instant") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"{where}: {field} has no timezone offset")
    return parsed


def _required_instant(value: object, where: str, field: str) -> datetime:
    if value is None:
        raise ValueError(f"{where}: {field} is required")
    return _instant(value, where, field)


def _optional_instant(value: object, where: str, field: str) -> datetime | None:
    if value is None:
        return None
    return _instant(value, where, field)


def parse_surveys(
    raw: object,
    *,
    lookup: Callable[[int], PriceSurveyRecord | None] | None = None,
) -> list[Survey]:
    """Validate the ``surveys`` list. Every refusal names the quotation by its position.

    A survey given by ``procurement_id`` (condition ``system`` only) takes its dates and item
    count from ``lookup``. Any other survey gives its own dates, item count and date source.
    """
    if not isinstance(raw, list):
        raise ValueError("surveys must be a JSON list")
    if not raw:
        raise ValueError("the field test log has no surveys")

    surveys: list[Survey] = []
    seen_orders: set[int] = set()
    procurement_positions: dict[int, tuple[int, int]] = {}
    for position, entry in enumerate(raw, start=1):
        if not isinstance(entry, Mapping):
            raise ValueError(f"survey at position {position} must be a JSON object")
        where = _where(position, entry)

        unknown = sorted(set(entry) - _SURVEY_FIELDS)
        if unknown:
            raise ValueError(f"{where}: unknown field {unknown[0]!r}")

        order = entry.get("order")
        if not _is_int(order) or order < 1:
            raise ValueError(f"{where}: order must be a positive integer")
        if order in seen_orders:
            raise ValueError(f"{where}: repeated order")
        seen_orders.add(order)

        condition = entry.get("condition")
        if condition not in VALID_CONDITIONS:
            raise ValueError(f"{where}: unknown condition {condition!r}")

        material = entry.get("material_type")
        if not isinstance(material, str) or not material.strip():
            raise ValueError(f"{where}: material_type must be a non-empty string")

        if "procurement_id" in entry:
            if _TYPED_DATE_FIELDS & set(entry):
                raise ValueError(
                    f"{where}: procurement_id and typed dates cannot be given together"
                )
            if condition != "system":
                raise ValueError(f"{where}: procurement_id is only valid for condition 'system'")
            procurement_id = entry["procurement_id"]
            if not _is_int(procurement_id) or procurement_id < 1:
                raise ValueError(f"{where}: procurement_id must be a positive integer")
            if procurement_id in procurement_positions:
                first_position, first_order = procurement_positions[procurement_id]
                raise ValueError(
                    f"{where}: repeats the procurement of survey at position {first_position} "
                    f"(order {first_order}); a procurement is one quotation"
                )
            procurement_positions[procurement_id] = (position, order)
            if lookup is None:
                raise ValueError(f"{where}: no price survey lookup is configured")
            record = lookup(procurement_id)
            if record is None:
                raise ValueError(f"{where}: procurement not found in the price survey records")
            if record.started_at is None:
                raise ValueError(f"{where}: price survey has no started_at")
            if not _is_int(record.item_count) or record.item_count < 1:
                raise ValueError(f"{where}: item_count must be a positive integer")
            started_at = record.started_at
            closed_at = record.closed_at
            item_count = record.item_count
            date_source = "system_record"
        else:
            started_at = _required_instant(entry.get("started_at"), where, "started_at")
            closed_at = _optional_instant(entry.get("closed_at"), where, "closed_at")
            item_count_raw = entry.get("item_count")
            if not _is_int(item_count_raw) or item_count_raw < 1:
                raise ValueError(f"{where}: item_count must be a positive integer")
            date_source_raw = entry.get("date_source")
            if date_source_raw not in TYPED_DATE_SOURCES:
                raise ValueError(
                    f"{where}: date_source must be one of {TYPED_DATE_SOURCES}; "
                    "system_record comes only from the price survey records"
                )
            if condition == "system" and date_source_raw != "message":
                raise ValueError(
                    f"{where}: date_source must be 'message' for a system quotation typed by hand"
                )
            item_count = item_count_raw
            date_source = str(date_source_raw)

        if closed_at is not None and closed_at <= started_at:
            raise ValueError(f"{where}: closed_at is not after started_at")

        surveys.append(
            Survey(
                position=position,
                order=order,
                condition=str(condition),
                material_type=material,
                item_count=item_count,
                started_at=started_at,
                closed_at=closed_at,
                date_source=date_source,
            )
        )
    return surveys


def parse_fixes(raw: object, *, known_orders: Collection[int]) -> list[dict[str, Any]]:
    """Validate blocking corrections (C38): each names a date, a known order and a reason."""
    if not isinstance(raw, list):
        raise ValueError("fixes must be a JSON list")
    fixes: list[dict[str, Any]] = []
    for position, entry in enumerate(raw, start=1):
        label = f"fix at position {position}"
        if not isinstance(entry, Mapping):
            raise ValueError(f"{label} must be a JSON object")
        unknown = sorted(set(entry) - _FIX_FIELDS)
        if unknown:
            raise ValueError(f"{label}: unknown field {unknown[0]!r}")

        date_raw = entry.get("date")
        try:
            fix_date = date.fromisoformat(date_raw) if isinstance(date_raw, str) else None
        except ValueError:
            fix_date = None
        if fix_date is None:
            raise ValueError(f"{label}: date must be an ISO date (YYYY-MM-DD)")

        order = entry.get("order")
        if not _is_int(order) or order not in known_orders:
            raise ValueError(f"{label}: order does not name a quotation of the log")

        reason = entry.get("reason")
        if not isinstance(reason, str) or not reason.strip():
            raise ValueError(f"{label}: reason must be a non-empty string")

        fixes.append({"date": fix_date.isoformat(), "order": order, "reason": reason})
    return fixes


def geometric_mean(values: Sequence[float]) -> float:
    if not values:
        raise ValueError("geometric mean needs at least one value")
    for value in values:
        if not math.isfinite(value) or value <= 0:
            raise ValueError(f"geometric mean needs finite positive values, got {value!r}")
    return math.exp(math.fsum(math.log(value) for value in values) / len(values))


def analyze_field_test(
    surveys: Sequence[Survey],
    *,
    fixes: Sequence[Mapping[str, Any]] = (),
    start_condition: str | None = None,
) -> dict[str, Any]:
    """Compute the points, the summary and the warnings. Protocol deviations never stop it."""
    if not surveys:
        raise ValueError("the field test log has no surveys")
    ordered = sorted(surveys, key=lambda survey: survey.order)
    warnings: list[str] = []

    points: list[dict[str, Any]] = []
    for survey in ordered:
        if survey.closed_at is None:
            status = "open"
            elapsed_hours: float | None = None
            hours_per_item: float | None = None
            warnings.append(
                f"quotation of order {survey.order} is open and is left out of the averages"
            )
        else:
            status = "closed"
            elapsed_hours = (survey.closed_at - survey.started_at).total_seconds() / 3600
            hours_per_item = elapsed_hours / survey.item_count
        points.append(
            {
                "order": survey.order,
                "condition": survey.condition,
                "material_type": survey.material_type,
                "item_count": survey.item_count,
                "status": status,
                "elapsed_hours": elapsed_hours,
                "hours_per_item": hours_per_item,
                "date_source": survey.date_source,
            }
        )

    for previous, current in zip(ordered, ordered[1:], strict=False):
        if previous.condition == current.condition:
            warnings.append(
                f"alternation broken at order {current.order}: "
                f"same condition as order {previous.order}"
            )

    orders = [survey.order for survey in ordered]
    if orders[0] != 1:
        warnings.append(f"log starts at order {orders[0]}, not 1")
    missing = sorted(set(range(orders[0], orders[-1] + 1)) - set(orders))
    if missing:
        warnings.append(
            "orders missing from the log: " + ", ".join(str(order) for order in missing)
        )

    if start_condition is None:
        warnings.append("draw not given: the starting condition is not checked")
    elif ordered[0].condition != start_condition:
        warnings.append(
            f"start differs from the draw: order {ordered[0].order} is {ordered[0].condition}, "
            f"the draw says {start_condition}"
        )

    summary: dict[str, Any] = {}
    for condition in VALID_CONDITIONS:
        values = [
            point["hours_per_item"]
            for point in points
            if point["condition"] == condition and point["status"] == "closed"
        ]
        if len(values) < MIN_CLOSED_PER_CONDITION:
            summary[condition] = {
                "closed_count": len(values),
                "geometric_mean_hours_per_item": None,
                "reason": (
                    f"{len(values)} closed quotation(s); at least {MIN_CLOSED_PER_CONDITION} "
                    "are needed"
                ),
            }
        else:
            summary[condition] = {
                "closed_count": len(values),
                "geometric_mean_hours_per_item": geometric_mean(values),
                "reason": None,
            }

    system_mean = summary["system"]["geometric_mean_hours_per_item"]
    current_mean = summary["current_tool"]["geometric_mean_hours_per_item"]
    if system_mean is None or current_mean is None:
        summary["ratio_system_over_current_tool"] = None
        summary["ratio_reason"] = (
            f"needs at least {MIN_CLOSED_PER_CONDITION} closed quotations in each condition"
        )
    else:
        summary["ratio_system_over_current_tool"] = system_mean / current_mean
        summary["ratio_reason"] = None

    return {
        "start": None if start_condition is None else {"first_condition": start_condition},
        "points": points,
        "summary": summary,
        "fixes": [dict(fix) for fix in fixes],
        "warnings": warnings,
    }


def _fmt_hours(value: float | None) -> str:
    return "-" if value is None else f"{value:.2f}"


def render_terminal_lines(result: Mapping[str, Any]) -> list[str]:
    """Short human table for the terminal. It shows no identifier, title, description or price."""
    lines = [
        f"{'order':>5}  {'condition':<9}  {'items':>5}  {'elapsed h':>10}  "
        f"{'h/item':>8}  {'status':<6}  {'date source':<11}  material"
    ]
    for point in result["points"]:
        lines.append(
            f"{point['order']:>5}  {point['condition']:<9}  {point['item_count']:>5}  "
            f"{_fmt_hours(point['elapsed_hours']):>10}  "
            f"{_fmt_hours(point['hours_per_item']):>8}  {point['status']:<6}  "
            f"{point['date_source']:<11}  {point['material_type']}"
        )

    summary = result["summary"]
    for condition in VALID_CONDITIONS:
        entry = summary[condition]
        mean = entry["geometric_mean_hours_per_item"]
        if mean is None:
            lines.append(f"{condition}: no summary ({entry['reason']})")
        else:
            lines.append(
                f"{condition}: geometric mean {mean:.2f} h/item over {entry['closed_count']} closed"
            )
    ratio = summary["ratio_system_over_current_tool"]
    if ratio is None:
        lines.append(f"ratio system/current_tool: none ({summary['ratio_reason']})")
    else:
        lines.append(f"ratio system/current_tool: {ratio:.4f}")

    for fix in result["fixes"]:
        lines.append(f"fix {fix['date']} order {fix['order']}: {fix['reason']}")
    for warning in result["warnings"]:
        lines.append(f"warning: {warning}")
    return lines
