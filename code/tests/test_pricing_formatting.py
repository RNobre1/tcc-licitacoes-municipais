import re
from decimal import Decimal
from pathlib import Path

import pytest
from django.template import Context, Template

from pricing.formatting import (
    format_brazilian_decimal,
    format_decimal,
    format_grouped_decimal,
    format_grouped_price,
    format_similarity,
)


@pytest.mark.parametrize(
    "value,expected",
    [
        (Decimal("41.1400"), "41,14"),
        (Decimal("17.55"), "17,55"),
        (Decimal("17.5500"), "17,55"),
        (17.55, "17,55"),
        (Decimal("0.0450"), "0,0450"),
        (Decimal("0.045"), "0,0450"),
        (0.045, "0,0450"),
        (Decimal("0.0005"), "0,0005"),
        (Decimal("0.0001"), "0,0001"),
        (Decimal("50.0000"), "50"),
        (Decimal("28.00"), "28"),
        (Decimal("1000.0000"), "1000"),
        (50, "50"),
        (Decimal("24.80"), "24,80"),
        (Decimal("24.8"), "24,80"),
        (Decimal("25.50"), "25,50"),
        (Decimal("0"), "0"),
        (Decimal("0.0000"), "0"),
        (Decimal("-0.00"), "0"),
        (Decimal("1.23456"), "1,23456"),
        (Decimal("0.00005"), "0,00005"),
        (Decimal("1.23456700"), "1,234567"),
        (Decimal("-24.8"), "-24,80"),
        (None, "—"),
        ("invalid", "invalid"),
        (Decimal("NaN"), "NaN"),
        (Decimal("Infinity"), "Infinity"),
        (float("inf"), "inf"),
    ],
)
def test_format_decimal_rules(value, expected):
    assert format_decimal(value) == expected


def test_format_decimal_never_rounds_many_decimals():
    value = Decimal("12.345678901234567890123456789012")
    assert format_decimal(value) == "12,345678901234567890123456789012"


def test_format_decimal_template_filter():
    tpl = Template("{% load pricing_extras %}{{ val|format_decimal }}")
    assert tpl.render(Context({"val": Decimal("41.1400")})) == "41,14"
    assert tpl.render(Context({"val": Decimal("50.0000")})) == "50"
    assert tpl.render(Context({"val": None})) == "—"


@pytest.mark.parametrize(
    "value,expected",
    [
        (Decimal("1267"), "1.267"),
        (1267, "1.267"),
        (Decimal("1267.5"), "1.267,50"),
        (Decimal("1267.50"), "1.267,50"),
        (Decimal("12345678.9"), "12.345.678,90"),
        (Decimal("1000.0000"), "1.000"),
        (Decimal("999.5"), "999,50"),
        (Decimal("-24800"), "-24.800"),
        (Decimal("1267.12345"), "1.267,12345"),
        (Decimal("0.0450"), "0,0450"),
        (Decimal("0"), "0"),
        (None, "—"),
        ("invalid", "invalid"),
        (Decimal("NaN"), "NaN"),
    ],
)
def test_format_grouped_decimal_groups_only_the_integer_part(value, expected):
    assert format_grouped_decimal(value) == expected


@pytest.mark.parametrize(
    "value,expected",
    [
        (Decimal("27.8512"), "27,8512"),
        (Decimal("0.001"), "0,001"),
        (0.001, "0,001"),
        (Decimal("27.85"), "27,85"),
        (Decimal("28"), "28,00"),
        (1267, "1.267,00"),
        (Decimal("1267.5"), "1.267,50"),
        (Decimal("1000.00"), "1.000,00"),
        (Decimal("1E+3"), "1.000,00"),
        (Decimal("12345678.9"), "12.345.678,90"),
        (Decimal("-1267.5"), "-1.267,50"),
        (None, "—"),
        ("invalid", "invalid"),
        (Decimal("NaN"), "NaN"),
    ],
)
def test_format_grouped_price_keeps_every_digit_with_two_decimals_at_least(value, expected):
    assert format_grouped_price(value) == expected


def test_grouped_price_template_filter_renders_the_same_rule():
    tpl = Template("{% load pricing_extras %}{{ val|grouped_price }}")
    assert tpl.render(Context({"val": Decimal("27.8512")})) == "27,8512"
    assert tpl.render(Context({"val": None})) == "—"


def test_grouped_decimal_template_filter_and_plain_form_value_stay_apart():
    tpl = Template("{% load pricing_extras %}{{ val|grouped_decimal }}")
    assert tpl.render(Context({"val": Decimal("1267.5")})) == "1.267,50"
    assert tpl.render(Context({"val": None})) == "—"
    # Form fields and hidden inputs keep the plain value, which the parser reads back.
    assert format_decimal(Decimal("1267.5")) == "1267,50"


@pytest.mark.parametrize(
    "value,min_places,expected",
    [
        ("0", 0, "0"),
        ("0", 2, "0,00"),
        ("-0.000000", 2, "-0,00"),
        ("50.0000", 0, "50"),
        ("50.0000", 2, "50,00"),
        ("1267.5", 0, "1.267,5"),
        ("1267.5", 2, "1.267,50"),
        ("1.500000", 2, "1,50"),
        ("27.8512", 2, "27,8512"),
        ("0.001", 2, "0,001"),
        ("0.000001", 0, "0,000001"),
        ("1E+3", 2, "1.000,00"),
        ("-1267", 0, "-1.267"),
        ("12345678901234567890", 0, "12.345.678.901.234.567.890"),
    ],
)
def test_format_brazilian_decimal_keeps_every_digit_and_never_goes_below_min_places(
    value, min_places, expected
):
    assert format_brazilian_decimal(value, min_places=min_places) == expected


def test_the_brazilian_thousands_rule_is_written_only_in_pricing_formatting():
    # The thousands dots and commas are produced by one function; screen and PDF both import it.
    root = Path(__file__).resolve().parents[1]
    rule = re.compile(r"maketrans\(\s*\",\.\"|:,[.}]")
    writers = {
        path.relative_to(root).as_posix()
        for area in ("pricing", "procurement")
        for path in (root / area).rglob("*.py")
        if "tests" not in path.parts and rule.search(path.read_text(encoding="utf-8"))
    }
    assert writers == {"pricing/formatting.py"}


@pytest.mark.parametrize(
    "value,expected",
    [
        (0.89414424, "0,89"),
        (0.895, "0,90"),
        (0.885, "0,89"),
        (0.145, "0,15"),
        (1.0, "1,00"),
        (0.5, "0,50"),
        (0.0, "0,00"),
        (None, "—"),
        (Decimal("0.885"), "0,89"),
        (Decimal("0.895"), "0,90"),
        (Decimal("0.89414424"), "0,89"),
        (Decimal("-0.00"), "0,00"),
        ("invalid", "invalid"),
        (Decimal("NaN"), "NaN"),
        (float("inf"), "inf"),
    ],
)
def test_format_similarity_rules(value, expected):
    assert format_similarity(value) == expected


def test_format_similarity_template_filter():
    tpl = Template("{% load pricing_extras %}{{ val|format_similarity }}")
    assert tpl.render(Context({"val": 0.89414424})) == "0,89"
    assert tpl.render(Context({"val": 0.885})) == "0,89"
    assert tpl.render(Context({"val": 0.895})) == "0,90"
    assert tpl.render(Context({"val": 0.145})) == "0,15"
    assert tpl.render(Context({"val": 0.5})) == "0,50"
    assert tpl.render(Context({"val": 1.0})) == "1,00"
    assert tpl.render(Context({"val": 0.0})) == "0,00"
    assert tpl.render(Context({"val": None})) == "—"


def test_format_partial_corpus_note_treats_half_missing_date_range_as_unavailable():
    import datetime
    from types import SimpleNamespace

    from pricing.formatting import format_partial_corpus_note

    only_start = SimpleNamespace(
        indexed_items_count=1000,
        db_items_count=1000,
        start_date=datetime.date(2026, 1, 1),
        end_date=None,
    )
    assert (
        format_partial_corpus_note(only_start)
        == "Busca em base parcial: o período coberto pelo índice está indisponível."
    )

    only_end_differing = SimpleNamespace(
        indexed_items_count=1000,
        db_items_count=2000,
        start_date=None,
        end_date=datetime.date(2026, 10, 30),
    )
    assert format_partial_corpus_note(only_end_differing) == (
        "Busca em base parcial: o período coberto pelo índice está indisponível, "
        "e o índice tem 1.000 de 2.000 itens do banco."
    )


def test_partial_corpus_note_tag_output_is_not_safe_and_is_autoescaped():
    import datetime
    from types import SimpleNamespace

    from django.utils.safestring import SafeData

    from pricing.templatetags.pricing_extras import partial_corpus_note

    class RawHtmlDate:
        def __format__(self, spec: str) -> str:
            return "<script>alert(1)</script>"

    normal_info = SimpleNamespace(
        indexed_items_count=10,
        db_items_count=20,
        start_date=datetime.date(2026, 1, 1),
        end_date=datetime.date(2026, 10, 30),
    )
    raw_result = partial_corpus_note(normal_info)
    assert not isinstance(raw_result, SafeData)

    malicious_info = SimpleNamespace(
        indexed_items_count=10,
        db_items_count=10,
        start_date=RawHtmlDate(),
        end_date=RawHtmlDate(),
    )
    tpl = Template("{% load pricing_extras %}{% partial_corpus_note info %}")
    rendered = tpl.render(Context({"info": malicious_info}))
    assert "<script>" not in rendered
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in rendered


def test_format_survey_instant_converts_utc_to_organization_timezone_and_rolls_dates():
    import datetime
    from zoneinfo import ZoneInfo

    from ingestion.management.commands.fetch_pncp import PNCP_TIMEZONE
    from pricing import formatting

    assert isinstance(formatting.ORGANIZATION_TIMEZONE, ZoneInfo)
    assert formatting.ORGANIZATION_TIMEZONE.key == "America/Santarem"
    assert formatting.ORGANIZATION_TIMEZONE_LABEL == "hora legal do Pará"
    assert isinstance(PNCP_TIMEZONE, ZoneInfo)
    assert PNCP_TIMEZONE.key == "America/Sao_Paulo"

    afternoon_utc = datetime.datetime(2026, 12, 22, 18, 42, tzinfo=datetime.UTC)
    assert (
        formatting.format_survey_instant(afternoon_utc)
        == "22/12/2026, às 15h42 (hora legal do Pará, UTC\u22123)"
    )

    previous_day_utc = datetime.datetime(2026, 12, 23, 1, 30, tzinfo=datetime.UTC)
    assert (
        formatting.format_survey_instant(previous_day_utc)
        == "22/12/2026, às 22h30 (hora legal do Pará, UTC\u22123)"
    )

    year_rollover_utc = datetime.datetime(2027, 1, 1, 1, 30, tzinfo=datetime.UTC)
    assert (
        formatting.format_survey_instant(year_rollover_utc)
        == "31/12/2026, às 22h30 (hora legal do Pará, UTC\u22123)"
    )


def test_format_survey_instant_computes_dynamic_fractional_offset_from_tzdb(monkeypatch):
    import datetime
    from zoneinfo import ZoneInfo

    from pricing import formatting

    dt_winter = datetime.datetime(2026, 12, 22, 18, 42, tzinfo=datetime.UTC)
    monkeypatch.setattr(formatting, "ORGANIZATION_TIMEZONE", ZoneInfo("America/St_Johns"))
    assert (
        formatting.format_survey_instant(dt_winter)
        == "22/12/2026, às 15h12 (hora legal do Pará, UTC\u22123:30)"
    )

    dt_summer = datetime.datetime(2026, 7, 15, 18, 42, tzinfo=datetime.UTC)
    assert (
        formatting.format_survey_instant(dt_summer)
        == "15/07/2026, às 16h12 (hora legal do Pará, UTC\u22122:30)"
    )

    monkeypatch.setattr(formatting, "ORGANIZATION_TIMEZONE", ZoneInfo("Asia/Kolkata"))
    assert (
        formatting.format_survey_instant(dt_winter)
        == "23/12/2026, às 00h12 (hora legal do Pará, UTC+5:30)"
    )


def test_format_survey_instant_template_filter():
    import datetime

    dt = datetime.datetime(2026, 12, 22, 18, 42, tzinfo=datetime.UTC)
    tpl = Template("{% load pricing_extras %}{{ val|format_survey_instant }}")
    assert (
        tpl.render(Context({"val": dt})) == "22/12/2026, às 15h42 (hora legal do Pará, UTC\u22123)"
    )
    assert tpl.render(Context({"val": None})) == "—"
