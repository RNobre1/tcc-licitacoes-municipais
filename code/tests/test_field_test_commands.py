"""Tests for the field test commands (C40): draw_field_test_start and analyze_field_test."""

from __future__ import annotations

import json
import math
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from io import StringIO
from pathlib import Path

import pytest
from django.conf import settings
from django.core.management import CommandError, call_command
from django.utils import timezone

from pricing.formatting import ORGANIZATION_TIMEZONE
from pricing.models import PriceSurvey
from procurement.models import Procurement, RequestedItem

pytestmark = pytest.mark.django_db

START = "2026-01-05T08:00:00-03:00"  # Monday, Santarém (UTC-3)
SECRET_TITLE = "Aquisicao sigilosa de veiculos 7731"


def _write_json(path: Path, data: object) -> Path:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def _procurement(title: str, *, started: datetime, closed: datetime, items: int) -> Procurement:
    procurement = Procurement.objects.create(title=title)
    PriceSurvey.objects.create(procurement=procurement, started_at=started, closed_at=closed)
    for index in range(items):
        RequestedItem.objects.create(
            procurement=procurement,
            short_description=f"Item {index}",
            description=f"Descricao do item {index} {title}",
            quantity=Decimal("1"),
            unit="UN",
        )
    return procurement


def _run(*args: str) -> tuple[str, str]:
    out, err = StringIO(), StringIO()
    call_command(*args, stdout=out, stderr=err)
    return out.getvalue(), err.getvalue()


def _keys_anywhere(value: object) -> set[str]:
    if isinstance(value, dict):
        keys = set(value)
        for child in value.values():
            keys |= _keys_anywhere(child)
        return keys
    if isinstance(value, list):
        keys: set[str] = set()
        for child in value:
            keys |= _keys_anywhere(child)
        return keys
    return set()


# --- draw_field_test_start --------------------------------------------------------------------


def test_draw_writes_seed_algorithm_condition_and_date(tmp_path):
    output = tmp_path / "sorteio.json"

    _run("draw_field_test_start", "--seed", "12345", "--output", str(output))

    draw = json.loads(output.read_text(encoding="utf-8"))
    today = timezone.now().astimezone(ORGANIZATION_TIMEZONE).date().isoformat()
    assert set(draw) == {"seed", "algorithm", "numpy_version", "first_condition", "drawn_on"}
    assert draw["seed"] == 12345
    assert draw["first_condition"] in ("system", "current_tool")
    assert draw["drawn_on"] == today


def test_draw_twice_with_the_same_seed_writes_the_same_condition(tmp_path):
    first = tmp_path / "a.json"
    second = tmp_path / "b.json"

    _run("draw_field_test_start", "--seed", "999", "--output", str(first))
    _run("draw_field_test_start", "--seed", "999", "--output", str(second))

    assert (
        json.loads(first.read_text())["first_condition"]
        == (json.loads(second.read_text())["first_condition"])
    )


def test_draw_refuses_to_overwrite_an_existing_file(tmp_path):
    output = tmp_path / "sorteio.json"
    output.write_text("keep me", encoding="utf-8")

    with pytest.raises(CommandError, match="overwrite"):
        _run("draw_field_test_start", "--seed", "1", "--output", str(output))

    assert output.read_text(encoding="utf-8") == "keep me"


def test_draw_refuses_an_output_inside_the_repository(tmp_path):
    output = Path(settings.BASE_DIR) / "field-test-start-refused.json"

    with pytest.raises(CommandError, match="inside git repository"):
        _run("draw_field_test_start", "--seed", "1", "--output", str(output))

    assert not output.exists()


def test_draw_refuses_a_negative_seed(tmp_path):
    with pytest.raises(CommandError, match="seed"):
        _run("draw_field_test_start", "--seed", "-1", "--output", str(tmp_path / "x.json"))


# --- analyze_field_test -----------------------------------------------------------------------


@pytest.fixture
def field_test_data(tmp_path):
    """Two system procurements (price survey records) and two current quotations, hand-computed.

    system: 4 h over 4 items = 1 h/item and 9 h over 1 item = 9 h/item, geometric mean 3.
    current: 2 h over 1 item = 2 h/item and 6 h over 1 item = 6 h/item, geometric mean sqrt(12).
    ratio system/current = sqrt(3) / 2.
    """
    procurement_a = _procurement(
        SECRET_TITLE,
        started=datetime(2026, 1, 5, 11, 0, tzinfo=UTC),
        closed=datetime(2026, 1, 5, 15, 0, tzinfo=UTC),
        items=4,
    )
    procurement_b = _procurement(
        "Outro processo confidencial",
        started=datetime(2026, 1, 5, 11, 0, tzinfo=UTC),
        closed=datetime(2026, 1, 5, 20, 0, tzinfo=UTC),
        items=1,
    )
    start = datetime.fromisoformat(START)
    log = {
        "surveys": [
            {
                "order": 1,
                "condition": "system",
                "material_type": "Material A",
                "procurement_id": procurement_a.id,
            },
            {
                "order": 2,
                "condition": "current_tool",
                "material_type": "Material A",
                "started_at": START,
                "closed_at": (start + timedelta(hours=2)).isoformat(),
                "item_count": 1,
                "date_source": "message",
            },
            {
                "order": 3,
                "condition": "system",
                "material_type": "Material B",
                "procurement_id": procurement_b.id,
            },
            {
                "order": 4,
                "condition": "current_tool",
                "material_type": "Material B",
                "started_at": START,
                "closed_at": (start + timedelta(hours=6)).isoformat(),
                "item_count": 1,
                "date_source": "price_bank",
            },
        ],
        "fixes": [],
    }
    log_path = _write_json(tmp_path / "registro.json", log)
    start_path = _write_json(
        tmp_path / "sorteio.json",
        {"seed": 1, "first_condition": "system", "drawn_on": "2026-01-05"},
    )
    return {"log": log_path, "start": start_path, "tmp": tmp_path}


def test_analyze_uses_price_survey_dates_for_system_and_the_log_for_current(field_test_data):
    output = field_test_data["tmp"] / "analise.json"

    stdout, _ = _run(
        "analyze_field_test",
        "--log",
        str(field_test_data["log"]),
        "--start",
        str(field_test_data["start"]),
        "--output",
        str(output),
    )

    result = json.loads(output.read_text(encoding="utf-8"))
    points = result["points"]
    assert [p["date_source"] for p in points] == [
        "system_record",
        "message",
        "system_record",
        "price_bank",
    ]
    assert points[0]["hours_per_item"] == pytest.approx(1.0)
    assert points[2]["hours_per_item"] == pytest.approx(9.0)
    assert result["summary"]["system"]["geometric_mean_hours_per_item"] == pytest.approx(3.0)
    assert result["summary"]["current_tool"]["geometric_mean_hours_per_item"] == pytest.approx(
        math.sqrt(12)
    )
    assert result["summary"]["ratio_system_over_current_tool"] == pytest.approx(math.sqrt(3) / 2)
    assert result["warnings"] == []
    assert "ratio system/current_tool: 0.8660" in stdout


def test_analyze_never_writes_titles_identifiers_or_descriptions(field_test_data):
    output = field_test_data["tmp"] / "analise.json"

    stdout, _ = _run(
        "analyze_field_test",
        "--log",
        str(field_test_data["log"]),
        "--start",
        str(field_test_data["start"]),
        "--output",
        str(output),
    )

    text = output.read_text(encoding="utf-8")
    assert SECRET_TITLE not in text
    assert SECRET_TITLE not in stdout
    assert "procurement_id" not in _keys_anywhere(json.loads(text))
    assert "Descricao do item" not in text


def test_analyze_output_bytes_are_the_same_on_every_run(field_test_data):
    first = field_test_data["tmp"] / "a.json"
    second = field_test_data["tmp"] / "b.json"
    args = ["--log", str(field_test_data["log"]), "--start", str(field_test_data["start"])]

    _run("analyze_field_test", *args, "--output", str(first))
    _run("analyze_field_test", *args, "--output", str(second))

    assert first.read_bytes() == second.read_bytes()


def test_analyze_without_output_prints_the_table_and_writes_nothing(field_test_data):
    before = sorted(p.name for p in field_test_data["tmp"].iterdir())

    stdout, _ = _run(
        "analyze_field_test",
        "--log",
        str(field_test_data["log"]),
        "--start",
        str(field_test_data["start"]),
    )

    assert "geometric mean" in stdout
    assert "ratio system/current_tool" in stdout
    assert sorted(p.name for p in field_test_data["tmp"].iterdir()) == before


def test_analyze_reports_a_wrong_start_and_a_broken_alternation_without_failing(tmp_path):
    first = _procurement(
        "Processo qualquer",
        started=datetime(2026, 1, 5, 11, 0, tzinfo=UTC),
        closed=datetime(2026, 1, 5, 15, 0, tzinfo=UTC),
        items=2,
    )
    second = _procurement(
        "Outro processo qualquer",
        started=datetime(2026, 1, 5, 11, 0, tzinfo=UTC),
        closed=datetime(2026, 1, 5, 15, 0, tzinfo=UTC),
        items=2,
    )
    log = _write_json(
        tmp_path / "registro.json",
        {
            "surveys": [
                {
                    "order": 1,
                    "condition": "system",
                    "material_type": "M",
                    "procurement_id": first.id,
                },
                {
                    "order": 2,
                    "condition": "system",
                    "material_type": "M",
                    "procurement_id": second.id,
                },
            ]
        },
    )
    start = _write_json(tmp_path / "sorteio.json", {"first_condition": "current_tool"})
    output = tmp_path / "analise.json"

    stdout, _ = _run(
        "analyze_field_test", "--log", str(log), "--start", str(start), "--output", str(output)
    )

    warnings = json.loads(output.read_text(encoding="utf-8"))["warnings"]
    assert any("order 1" in w and "draw" in w for w in warnings)
    assert any("order 2" in w and "alternation" in w for w in warnings)
    assert "alternation broken at order 2" in stdout


def test_analyze_refuses_an_unknown_procurement_with_its_position_only(tmp_path):
    log = _write_json(
        tmp_path / "registro.json",
        {
            "surveys": [
                {
                    "order": 1,
                    "condition": "system",
                    "material_type": "M",
                    "procurement_id": 987654321,
                }
            ]
        },
    )

    with pytest.raises(CommandError, match="position 1") as excinfo:
        _run("analyze_field_test", "--log", str(log))

    assert "not found" in str(excinfo.value)
    assert "987654321" not in str(excinfo.value)


def test_analyze_refuses_a_procurement_with_no_items_with_its_position(tmp_path):
    procurement = _procurement(
        "Sem itens",
        started=datetime(2026, 1, 5, 11, 0, tzinfo=UTC),
        closed=datetime(2026, 1, 5, 15, 0, tzinfo=UTC),
        items=0,
    )
    log = _write_json(
        tmp_path / "registro.json",
        {
            "surveys": [
                {
                    "order": 1,
                    "condition": "system",
                    "material_type": "M",
                    "procurement_id": procurement.id,
                }
            ]
        },
    )

    with pytest.raises(CommandError, match="position 1.*item_count"):
        _run("analyze_field_test", "--log", str(log))


def test_analyze_refuses_procurement_id_together_with_typed_dates(tmp_path):
    log = _write_json(
        tmp_path / "registro.json",
        {
            "surveys": [
                {
                    "order": 1,
                    "condition": "system",
                    "material_type": "M",
                    "procurement_id": 1,
                    "started_at": START,
                    "item_count": 1,
                    "date_source": "message",
                }
            ]
        },
    )

    with pytest.raises(CommandError, match="cannot be given together"):
        _run("analyze_field_test", "--log", str(log))


def test_analyze_refuses_an_output_inside_the_repository(field_test_data):
    output = Path(settings.BASE_DIR) / "field-test-analysis-refused.json"

    with pytest.raises(CommandError, match="inside git repository"):
        _run(
            "analyze_field_test",
            "--log",
            str(field_test_data["log"]),
            "--start",
            str(field_test_data["start"]),
            "--output",
            str(output),
        )

    assert not output.exists()


def test_analyze_refuses_a_draw_file_without_a_first_condition(field_test_data, tmp_path):
    bad_start = _write_json(tmp_path / "sem-condicao.json", {"seed": 1})

    with pytest.raises(CommandError, match="first_condition"):
        _run("analyze_field_test", "--log", str(field_test_data["log"]), "--start", str(bad_start))


def test_analyze_refuses_a_fix_for_an_order_that_is_not_in_the_log(field_test_data, tmp_path):
    data = json.loads(field_test_data["log"].read_text(encoding="utf-8"))
    data["fixes"] = [{"date": "2026-01-10", "order": 99, "reason": "x"}]
    log = _write_json(tmp_path / "com-correcao.json", data)

    with pytest.raises(CommandError, match="order"):
        _run("analyze_field_test", "--log", str(log))


def test_analyze_refuses_an_unknown_top_level_field(field_test_data, tmp_path):
    data = json.loads(field_test_data["log"].read_text(encoding="utf-8"))
    data["fix"] = []  # a misspelled "fixes" would otherwise be dropped without a word
    log = _write_json(tmp_path / "com-erro-de-digitacao.json", data)

    with pytest.raises(CommandError, match="unknown top-level field"):
        _run("analyze_field_test", "--log", str(log))


def test_analyze_refuses_a_procurement_listed_twice_with_both_positions(field_test_data, tmp_path):
    data = json.loads(field_test_data["log"].read_text(encoding="utf-8"))
    repeated = dict(data["surveys"][0], order=5)  # the same procurement as position 1
    data["surveys"].append(repeated)
    log = _write_json(tmp_path / "repetido.json", data)

    with pytest.raises(CommandError, match="position 5") as excinfo:
        _run("analyze_field_test", "--log", str(log))

    assert "position 1" in str(excinfo.value)
