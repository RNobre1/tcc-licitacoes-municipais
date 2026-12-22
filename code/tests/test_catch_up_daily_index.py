import io
import json
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from semantic_index.daily_update import default_daily_log_path


@pytest.fixture(autouse=True)
def _isolated_home(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))


@pytest.fixture
def clock_on_21_dec():
    """Brasília 2026-12-21 02:00, so yesterday (the day before) is 2026-12-20."""
    with patch(
        "semantic_index.daily_update.timezone.now",
        return_value=datetime(2026, 12, 21, 5, 0, tzinfo=UTC),
    ):
        yield


def _registry(*entries: tuple[str, str]) -> Path:
    path = default_daily_log_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        json.dumps({"target_date": day, "status": status, "counts": {}, "failures": []})
        for day, status in entries
    ]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def _refuse_network(url: str, params: dict | None = None):
    raise AssertionError(f"no request may be made: {url}")


def test_catch_up_list_shows_pending_days_without_running_or_writing():
    log = _registry(
        ("2026-12-17", "success"),
        ("2026-12-18", "success"),
        ("2026-12-19", "interrupted"),
    )
    before = log.read_text(encoding="utf-8")
    out = io.StringIO()

    call_command(
        "catch_up_daily_index",
        "--list",
        "--until",
        "2026-12-20",
        transport=_refuse_network,
        stdout=out,
    )

    text = out.getvalue()
    assert "2026-12-19" in text and "interrupted" in text
    assert "2026-12-20" in text and "none" in text
    assert "2026-12-17" not in text and "2026-12-18" not in text
    assert log.read_text(encoding="utf-8") == before


def test_catch_up_list_defaults_until_to_yesterday_in_brasilia(clock_on_21_dec):
    _registry(("2026-12-19", "success"))
    out = io.StringIO()

    call_command("catch_up_daily_index", "--list", transport=_refuse_network, stdout=out)

    assert "2026-12-20" in out.getvalue()
    assert "2026-12-21" not in out.getvalue()


def test_catch_up_list_without_registry_says_nothing_to_catch_up():
    out = io.StringIO()

    call_command(
        "catch_up_daily_index",
        "--list",
        "--until",
        "2026-12-20",
        transport=_refuse_network,
        stdout=out,
    )

    assert "No daily index runs recorded" in out.getvalue()


def test_catch_up_refuses_until_after_yesterday(clock_on_21_dec):
    with pytest.raises(CommandError, match="--until cannot be after 2026-12-20"):
        call_command(
            "catch_up_daily_index",
            "--list",
            "--until",
            "2026-12-21",
            transport=_refuse_network,
            stdout=io.StringIO(),
        )
