"""Descriptive summary of the January field test (C40): seeded first condition and geometric means.

The field test describes the time of real price quotations. It never accepts or refutes
anything; R3 stays with the timing session.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

import numpy as np

FIELD_TEST_CONDITIONS: tuple[str, str] = ("system", "current")
DATE_SOURCES: tuple[str, str] = ("price_bank", "message")
MIN_CLOSED_PER_CONDITION = 2
DRAW_ALGORITHM = "numpy.random.default_rng(seed).integers(2); 0 = system, 1 = current"


@dataclass(frozen=True, slots=True)
class PriceBankRecord:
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


def draw_first_condition(seed: int, *, drawn_on: date) -> dict[str, Any]:
    raise NotImplementedError


def parse_start_condition(raw: object) -> str:
    raise NotImplementedError


def parse_surveys(
    raw: object,
    *,
    lookup: Callable[[int], PriceBankRecord | None] | None = None,
) -> list[Survey]:
    raise NotImplementedError


def parse_fixes(raw: object, *, known_orders: Collection[int]) -> list[dict[str, Any]]:
    raise NotImplementedError


def geometric_mean(values: Sequence[float]) -> float:
    raise NotImplementedError


def analyze_field_test(
    surveys: Sequence[Survey],
    *,
    fixes: Sequence[Mapping[str, Any]] = (),
    start_condition: str | None = None,
) -> dict[str, Any]:
    raise NotImplementedError


def render_terminal_lines(result: Mapping[str, Any]) -> list[str]:
    raise NotImplementedError
