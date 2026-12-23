import os
import plistlib
import re
import socket
import subprocess
import sys
from pathlib import Path

import pytest
from django.test import Client

CODE_DIR = Path(__file__).resolve().parent.parent
DEPLOY_DIR = CODE_DIR / "deploy"
LAUNCHD_PATH = "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"


def _plist(name: str) -> dict:
    path = DEPLOY_DIR / name
    assert path.is_file(), f"Missing launchd plist at {path}"
    return plistlib.loads(path.read_bytes())


def test_quotation_map_timestamps_plist_runs_once_a_day_at_six_thirty():
    """D30 item 3: the timestamp confirmation runs every day at 06:30."""
    data = _plist("br.dev.rnobre.tcc-quotation-map-timestamps.plist")

    assert data["Label"] == "br.dev.rnobre.tcc-quotation-map-timestamps"
    assert data["ProgramArguments"][-1] == "update_quotation_map_timestamps"
    assert "manage.py" in data["ProgramArguments"]
    assert data["StartCalendarInterval"] == {"Hour": 6, "Minute": 30}
    assert data["RunAtLoad"] is False
    assert data["WorkingDirectory"] == "/REPLACE_WITH_PATH_TO_REPO/code"
    assert data["StandardOutPath"].startswith("/REPLACE_WITH_HOME/Library/Logs/")
    assert data["StandardErrorPath"].startswith("/REPLACE_WITH_HOME/Library/Logs/")


def test_server_plist_starts_at_load_restarts_on_exit_and_keeps_the_mac_awake():
    """D30 item 4: the server comes back alone after a reboot or a crash."""
    data = _plist("br.dev.rnobre.tcc-server.plist")

    assert data["Label"] == "br.dev.rnobre.tcc-server"
    assert data["RunAtLoad"] is True
    assert data["KeepAlive"] is True
    assert data["ThrottleInterval"] == 30
    assert "StartCalendarInterval" not in data
    assert data["ProgramArguments"] == [
        "/usr/bin/caffeinate",
        "-is",
        "/opt/homebrew/bin/uv",
        "run",
        "--env-file",
        ".env",
        "python",
        "-m",
        "config.server",
    ]
    assert data["WorkingDirectory"] == "/REPLACE_WITH_PATH_TO_REPO/code"
    assert data["EnvironmentVariables"]["PATH"] == LAUNCHD_PATH
    assert data["EnvironmentVariables"]["PYTHONUNBUFFERED"] == "1"


def _closed_local_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


_START_WITHOUT_SERVING = """
import waitress

waitress.serve = lambda app, **options: print("serving", options["port"], flush=True)

import config.server

config.server.main()
"""


def test_server_starts_as_launchd_runs_it_without_django_settings_module_and_no_database():
    """D30 item 4: start as the plist runs it, with the database port closed.

    The plist sets no DJANGO_SETTINGS_MODULE, and the server must come up without the database.
    """
    env = {key: value for key, value in os.environ.items() if key != "DJANGO_SETTINGS_MODULE"}
    env["DEBUG"] = "False"
    env["APP_PORT"] = "8000"
    env["DATABASE_PORT"] = str(_closed_local_port())

    result = subprocess.run(
        [sys.executable, "-c", _START_WITHOUT_SERVING],
        cwd=CODE_DIR,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )

    assert result.returncode == 0, result.stderr[-2000:]
    assert "serving 8000" in result.stdout


@pytest.mark.enforce_login
def test_first_page_answers_without_the_database_for_an_anonymous_visitor():
    """D30 item 4 guard: an anonymous first page needs no database (pytest-django blocks it)."""
    client = Client()

    home = client.get("/")
    login = client.get("/accounts/login/")

    assert home.status_code == 302
    assert home["Location"].startswith("/accounts/login/")
    assert login.status_code == 200


README = CODE_DIR / "README.md"
FIELD_SECTION = "## Running the field test from a Mac"
LAUNCHD_NAMES = [
    "br.dev.rnobre.tcc-daily-index-update",
    "br.dev.rnobre.tcc-quotation-map-timestamps",
    "br.dev.rnobre.tcc-server",
]


def _section(text: str, heading: str) -> str:
    start = text.index(heading)
    end = text.find("\n## ", start + len(heading))
    return text[start:] if end == -1 else text[start:end]


def test_readme_field_test_section_covers_the_mac_steps():
    """D30 item 6: the section names every step the field test depends on."""
    section = _section(README.read_text(encoding="utf-8"), FIELD_SECTION)

    for phrase in [
        "plutil -lint",
        "launchctl bootstrap",
        "launchctl print",
        "launchctl bootout",
        "br.dev.rnobre.tcc-server.plist",
        "br.dev.rnobre.tcc-quotation-map-timestamps.plist",
        "git worktree add",
        "chmod 600",
        "uv sync --frozen",
        "collectstatic",
        "migrate",
        "catch_up_daily_index",
        "02:00 and 05:00",
        "update_quotation_map_timestamps",
        "FileVault",
        "orbctl config set app.start_at_login true",
        "caffeinate -s",
        "make up",
        "uv run --env-file .env python -m pytest",
        "DYLD_",
    ]:
        assert phrase in section, f"field test section must mention {phrase!r}"


def test_readme_copy_command_writes_three_plists_even_with_spaces_in_the_path(tmp_path):
    """D30 item 6: the README sed command works when the checkout path contains spaces."""
    readme = README.read_text(encoding="utf-8")
    blocks = re.findall(r"```(?:sh|bash)\n(.*?)```", _section(readme, FIELD_SECTION), re.S)
    copy_blocks = [block for block in blocks if 'REPO_CODE="' in block]
    assert len(copy_blocks) == 1, "one copy block with REPO_CODE=... must exist"
    script = copy_blocks[0]
    assert "launchctl" not in script, "the copy block must not load anything"
    example = "/Users/you/Documents/My Projects/field-test/tcc/code"
    assert example in script

    checkout = tmp_path / "My Projects" / "tcc checkout" / "code"
    home = tmp_path / "home dir"
    home.mkdir()
    env = {**os.environ, "HOME": str(home)}
    subprocess.run(
        ["bash", "-c", script.replace(example, str(checkout))],
        cwd=CODE_DIR,
        env=env,
        check=True,
        capture_output=True,
        text=True,
    )

    for name in LAUNCHD_NAMES:
        target = home / "Library" / "LaunchAgents" / f"{name}.plist"
        data = plistlib.loads(target.read_bytes())
        assert data["Label"] == name
        assert data["WorkingDirectory"] == str(checkout)
        assert data["StandardOutPath"].startswith(str(home / "Library" / "Logs"))
        assert "REPLACE_WITH" not in target.read_text(encoding="utf-8")
