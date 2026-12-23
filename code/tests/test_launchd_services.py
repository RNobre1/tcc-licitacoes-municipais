import os
import plistlib
import re
import shutil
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


def test_quotation_map_timestamps_plist_runs_once_a_day_at_seven_thirty():
    """D30 item 3: the timestamp confirmation runs every day at 07:30, after the 06:30 retry."""
    data = _plist("br.dev.rnobre.tcc-quotation-map-timestamps.plist")

    assert data["Label"] == "br.dev.rnobre.tcc-quotation-map-timestamps"
    assert data["ProgramArguments"][-1] == "update_quotation_map_timestamps"
    assert "manage.py" in data["ProgramArguments"]
    assert data["StartCalendarInterval"] == {"Hour": 7, "Minute": 30}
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


def _subsection(section: str, heading: str) -> str:
    start = section.index(heading)
    end = section.find("\n### ", start + len(heading))
    return section[start:] if end == -1 else section[start:end]


def _bash_blocks(text: str) -> list[str]:
    return re.findall(r"```(?:sh|bash)\n(.*?)```", text, re.S)


def _one(blocks: list[str], needle: str) -> str:
    matches = [block for block in blocks if needle in block]
    assert len(matches) == 1, f"expected one block containing {needle!r}, found {len(matches)}"
    return matches[0]


def _fake_tool(bin_dir: Path, name: str, fail_on_arg: str | None = None) -> None:
    lines = ["#!/bin/sh", f'printf \'%s %s\\n\' "{name}" "$*" >> "$FAKE_LOG"']
    if fail_on_arg is not None:
        lines.append(f'if [ "$1" = "{fail_on_arg}" ] && [ -n "$FAKE_FAIL" ]; then exit 113; fi')
    lines.append("exit 0")
    path = bin_dir / name
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    path.chmod(0o755)


needs_zsh = pytest.mark.skipif(
    shutil.which("zsh") is None, reason="the field test runs on macOS, with zsh"
)


def _run_block(work: Path, block: str, *, fail_bootout: bool = False):
    """Run one README block under zsh, with fake launchctl and git on PATH.

    No -e: a pasted block has none, so the block itself must stop when it has to.
    Returns the process, the calls the fakes logged, and the fake HOME used.
    """
    bin_dir = work / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    _fake_tool(bin_dir, "launchctl", fail_on_arg="bootout")
    _fake_tool(bin_dir, "git")
    home = work / "home dir"
    home.mkdir(parents=True, exist_ok=True)
    log = work / "calls.log"
    log.unlink(missing_ok=True)
    script = work / "block.zsh"
    script.write_text(block, encoding="utf-8")
    env = {
        "PATH": f"{bin_dir}:/usr/bin:/bin:/usr/sbin:/sbin",
        "HOME": str(home),
        "FAKE_LOG": str(log),
    }
    if fail_bootout:
        env["FAKE_FAIL"] = "1"
    result = subprocess.run(
        ["zsh", str(script)], env=env, capture_output=True, text=True, timeout=60
    )
    calls = log.read_text(encoding="utf-8").splitlines() if log.exists() else []
    return result, calls, home


def _field_section() -> str:
    return _section(README.read_text(encoding="utf-8"), FIELD_SECTION)


@needs_zsh
def test_readme_field_test_blocks_parse_in_zsh(tmp_path):
    """Guard: every copyable block of the field test section is valid zsh."""
    blocks = _bash_blocks(_field_section())
    assert blocks, "the field test section must hold copyable blocks"

    for index, block in enumerate(blocks):
        script = tmp_path / f"block-{index}.zsh"
        script.write_text(block, encoding="utf-8")
        result = subprocess.run(["zsh", "-n", str(script)], capture_output=True, text=True)
        assert result.returncode == 0, f"block {index} does not parse in zsh: {result.stderr}"


def test_readme_make_targets_cited_in_the_field_section_exist_in_the_makefile():
    """Guard: every `make <target>` the field test section cites is a Makefile target."""
    cited = set(re.findall(r"`make ([\w-]+)`", _field_section()))
    assert cited, "the field test section must cite make targets"
    makefile = (CODE_DIR / "Makefile").read_text(encoding="utf-8")

    for target in sorted(cited):
        assert re.search(rf"^{re.escape(target)}:", makefile, re.M), f"no make {target} target"


@needs_zsh
def test_readme_pinned_checkout_refuses_to_run_while_the_frozen_tag_is_empty(tmp_path):
    """The pinned-checkout block stops before git runs when FROZEN_TAG was not filled in."""
    pinned = _one(_bash_blocks(_subsection(_field_section(), "### Pinned checkout")), "FROZEN_TAG")

    result, calls, _ = _run_block(tmp_path, pinned)

    assert result.returncode != 0
    assert calls == [], "git must not run while FROZEN_TAG is empty"


@needs_zsh
def test_readme_session_stop_disables_then_boots_out_and_start_enables_then_bootstraps(tmp_path):
    """The nightly routine stays off for the session and comes back after it, across logins."""
    uid = os.getuid()
    label = "br.dev.rnobre.tcc-daily-index-update"
    timed = _bash_blocks(_subsection(_field_section(), "### During a timed session"))

    stop, stop_calls, home = _run_block(tmp_path / "stop", _one(timed, "launchctl disable"))
    plist = f"{home}/Library/LaunchAgents/{label}.plist"
    assert stop.returncode == 0, stop.stderr
    assert stop_calls == [
        f"launchctl disable gui/{uid}/{label}",
        f"launchctl bootout gui/{uid} {plist}",
    ]

    start, start_calls, home = _run_block(tmp_path / "start", _one(timed, "launchctl enable"))
    plist = f"{home}/Library/LaunchAgents/{label}.plist"
    assert start.returncode == 0, start.stderr
    assert start_calls == [
        f"launchctl enable gui/{uid}/{label}",
        f"launchctl bootstrap gui/{uid} {plist}",
    ]


@needs_zsh
def test_readme_install_boots_out_before_bootstrap_and_tolerates_a_service_not_loaded(tmp_path):
    """Reinstalling must work when the agents are already loaded or were never loaded."""
    uid = os.getuid()
    install = _bash_blocks(_subsection(_field_section(), "### Installing the three LaunchAgents"))

    result, calls, home = _run_block(
        tmp_path, _one(install, "launchctl bootstrap"), fail_bootout=True
    )

    assert result.returncode == 0, result.stderr
    for name in LAUNCHD_NAMES:
        plist = f"{home}/Library/LaunchAgents/{name}.plist"
        out = calls.index(f"launchctl bootout gui/{uid} {plist}")
        boot = calls.index(f"launchctl bootstrap gui/{uid} {plist}")
        assert out < boot, f"bootout must come before bootstrap for {name}"


@needs_zsh
def test_readme_removal_boots_out_each_agent_and_deletes_its_plist(tmp_path):
    uid = os.getuid()
    install = _bash_blocks(_subsection(_field_section(), "### Installing the three LaunchAgents"))
    work = tmp_path / "remove"
    agents = work / "home dir" / "Library" / "LaunchAgents"
    agents.mkdir(parents=True)
    for name in LAUNCHD_NAMES:
        (agents / f"{name}.plist").write_text("placeholder", encoding="utf-8")

    result, calls, home = _run_block(work, _one(install, 'rm "'))

    assert result.returncode == 0, result.stderr
    assert calls == [
        f"launchctl bootout gui/{uid} {home}/Library/LaunchAgents/{name}.plist"
        for name in LAUNCHD_NAMES
    ]
    assert not any(agents.iterdir())
