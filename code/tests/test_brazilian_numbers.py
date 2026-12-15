from decimal import Decimal

import pytest

from config.numbers import parse_brazilian_decimal
from pricing.formatting import format_decimal


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("1.500", Decimal("1500")),
        ("10.000", Decimal("10000")),
        ("1.234,50", Decimal("1234.50")),
        ("1234,50", Decimal("1234.50")),
        ("1,5", Decimal("1.5")),
        ("100", Decimal("100")),
        ("  1.234,50  ", Decimal("1234.50")),
        ("0", Decimal("0")),
        ("0,0050", Decimal("0.0050")),
        ("0,500", Decimal("0.5")),
        ("007", Decimal("7")),
        ("01,5", Decimal("1.5")),
    ],
)
def test_parse_brazilian_decimal_accepts_valid_inputs(raw, expected):
    assert parse_brazilian_decimal(raw) == expected


@pytest.mark.parametrize(
    "raw",
    [
        None,
        "",
        "   ",
        True,
        False,
        "0.500",
        "00.500",
        "000.001",
        "1.5",
        "27.00",
        "1.50",
        "1.2345",
        "1,2,3",
        ",5",
        "1.234.5",
        "1234.50",
        "100,",
        "-10",
        "+10",
        "1e5",
        "Infinity",
        "NaN",
        "1 500",
        "abc",
    ],
)
def test_parse_brazilian_decimal_refuses_ambiguous_or_invalid_inputs(raw):
    assert parse_brazilian_decimal(raw) is None


@pytest.mark.parametrize(
    "value",
    [
        Decimal("0.0001"),
        Decimal("0.005"),
        Decimal("0.50"),
        Decimal("1.5"),
        Decimal("12.50"),
        Decimal("25.00"),
        Decimal("100"),
        Decimal("1000"),
        Decimal("1234.50"),
        Decimal("1500.0000"),
        Decimal("10000"),
        Decimal("999999999.99"),
    ],
)
def test_format_decimal_round_trips_through_parse_brazilian_decimal(value):
    displayed = format_decimal(value)
    assert parse_brazilian_decimal(displayed) == value
