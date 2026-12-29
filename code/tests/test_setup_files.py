"""The two files a person double-clicks: one turns the Mac on, the other prepares the notebook."""

import os
import re
import signal
import stat
import subprocess
import time
from pathlib import Path

import pytest

DEPLOY_DIR = Path(__file__).resolve().parent.parent / "deploy"
MAC = DEPLOY_DIR / "start-system.command"
WINDOWS = DEPLOY_DIR / "setup-notebook.bat"
CONTAINERS = "preparatory-phase-support-postgres-1 preparatory-phase-support-qdrant-1"
ADDRESS = "https://mac.example.ts.net"

# Every program the Mac file calls, replaced by one that only writes down how it was called.
FAKES = {
    "docker": 'case "$*" in *State.Running*) [ -e "$BOX/database-was-on" ] && echo true;; '
    "inspect*) echo healthy;; esac",
    "tailscale": 'case "$*" in up) [ ! -e "$BOX/no-network" ];; '
    'status) [ -e "$BOX/was-connected" ];; "serve status") [ ! -e "$BOX/was-published" ] '
    '|| echo "|-- / proxy http://127.0.0.1:8000";; esac',
    "open": "",
    "caffeinate": "",
    "pgrep": '[ -e "$BOX/collecting" ]',
    "make": 'if [ -e "$BOX/someone-else" ]; then touch "$BOX/serving"; fi\n'
    'if [ -e "$BOX/broken-server" ]; then echo "porta ocupada"; exit 1; fi\n'
    'touch "$BOX/serving"; trap \'rm -f "$BOX/serving"; exit 0\' TERM\n'
    "while :; do sleep 0.05; done",
    "curl": 'case "$*" in *127.0.0.1*) [ -e "$BOX/serving" ];; *) [ ! -e "$BOX/no-https" ];; esac',
    "uv": "",
    "sleep": "/bin/sleep 0.02",
}


@pytest.fixture
def mac(tmp_path):
    """A copy of the checkout with the Mac file in it, and the fake programs first in PATH."""
    code = tmp_path / "repo with spaces" / "code"
    (code / "deploy").mkdir(parents=True)
    pages = code.parent / "dados-dominio/avaliacao/sessao-tempo"
    session = pages / "pagina-por-sessao/sessao.html"
    practice = pages / "ensaio/ensaio.html"
    for page in (session, practice):
        page.parent.mkdir(parents=True)
        page.write_text("")
    (code / ".env").write_text(f"SECRET_KEY=do-not-print\nCSRF_TRUSTED_ORIGINS={ADDRESS}\n")
    script = code / "deploy" / MAC.name
    script.write_bytes(MAC.read_bytes())
    box = tmp_path / "box"
    box.mkdir()
    for name, body in FAKES.items():
        fake = box / name
        fake.write_text(f'#!/bin/bash\necho "{name} $*" >> "$BOX/calls"\n{body}\n')
        fake.chmod(0o755)

    def run(answers="", *, faults=(), interrupt=False):
        for fault in faults:
            (box / fault).touch()
        env = {
            "BOX": str(box),
            "HOME": str(tmp_path),
            "PATH": f"{box}:{os.environ['PATH']}",
        }
        process = subprocess.Popen(
            ["/bin/bash", str(script)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            env=env,
            text=True,
            start_new_session=True,
        )
        if interrupt:
            deadline = time.monotonic() + 15
            while not (box / "ready").exists() and time.monotonic() < deadline:
                calls = (box / "calls").read_text() if (box / "calls").exists() else ""
                if f"curl -fsS -o /dev/null --max-time 10 {ADDRESS}" in calls:
                    break
                time.sleep(0.05)
            time.sleep(0.3)
            os.kill(process.pid, signal.SIGINT)
        output, _ = process.communicate(answers, timeout=30)
        calls = (box / "calls").read_text().splitlines() if (box / "calls").exists() else []
        return process.returncode, output, calls

    run.box = box
    run.session = session
    run.practice = practice
    return run


def test_the_mac_file_opens_with_a_double_click():
    assert MAC.stat().st_mode & stat.S_IXUSR
    assert MAC.read_text(encoding="utf-8").startswith("#!/bin/bash\n")


def test_it_turns_on_the_database_the_network_and_the_server_and_opens_the_stopwatch(mac):
    code, output, calls = mac("\n1\ns\n")

    assert code == 0, output
    order = [
        *(f"docker start {name}" for name in CONTAINERS.split()),
        "tailscale up",
        "tailscale serve --bg 8000",
        "make serve",
        f"curl -fsS -o /dev/null --max-time 10 {ADDRESS}/accounts/login/",
        f"open -a Google Chrome {mac.session}",
    ]
    positions = [calls.index(call) for call in order]
    assert positions == sorted(positions)
    assert ADDRESS in output
    assert "do-not-print" not in output


def test_the_practice_stopwatch_has_its_own_choice(mac):
    """Opening the wrong page would record the practice as the session, or the other way round."""
    code, output, calls = mac("2\ns\n")

    assert [call for call in calls if call.startswith("open -a Google")] == [
        f"open -a Google Chrome {mac.practice}"
    ]


def test_a_stopwatch_page_that_is_missing_is_not_opened(mac):
    mac.session.unlink()

    code, output, calls = mac("1\ns\n")

    assert "não encontrei" in output
    assert not [call for call in calls if call.startswith("open -a Google")]


def test_leaving_stops_the_server_and_only_the_two_containers_of_this_project(mac):
    code, output, calls = mac("\n")

    assert code == 0, output
    assert not (mac.box / "serving").exists()
    # Other projects run in the same Docker, and `down` or a volume command would touch the data.
    docker = [call for call in calls if call.startswith("docker ")]
    assert docker[-1] == f"docker stop -t 180 {CONTAINERS}"
    assert not [call for call in docker if re.search(r"compose|down|volume|rm|prune|kill", call)]
    assert all(CONTAINERS.split()[0] in c or "qdrant-1" in c or c == "docker info" for c in docker)


def test_leaving_turns_off_the_network_it_turned_on(mac):
    """A published port left behind would show whatever listens on it next."""
    code, output, calls = mac("s\n")

    assert calls.index("make serve") < calls.index("tailscale serve --https=443 off")
    assert calls.index("tailscale serve --https=443 off") < calls.index("tailscale down")


def test_leaving_keeps_what_was_already_on(mac):
    """A collection or another terminal may be using the database at that moment."""
    code, output, calls = mac("s\n", faults=["database-was-on", "was-connected", "was-published"])

    assert code == 0, output
    assert not (mac.box / "serving").exists()
    assert not [call for call in calls if call.startswith("docker stop")]
    assert "tailscale down" not in calls
    assert "tailscale serve --https=443 off" not in calls
    assert "continua ligado" in output


def test_a_second_window_does_not_open_while_the_first_one_starts(mac, tmp_path):
    first = subprocess.Popen(["/bin/bash", "-c", "sleep 30; true # start-system.command"])
    lock = tmp_path / "Library/Logs/tcc-system.pid"
    lock.parent.mkdir(parents=True)
    lock.write_text(f"{first.pid}\n")
    try:
        code, output, calls = mac("\n")
    finally:
        first.kill()

    assert code == 0
    assert "outra janela" in output
    assert "make serve" not in calls
    assert lock.read_text() == f"{first.pid}\n"


def test_a_lock_left_by_a_window_that_is_gone_is_ignored(mac, tmp_path):
    lock = tmp_path / "Library/Logs/tcc-system.pid"
    lock.parent.mkdir(parents=True)
    lock.write_text("999999\n")

    code, output, calls = mac("s\n")

    assert code == 0, output
    assert "make serve" in calls
    assert not lock.exists()


def test_the_answer_of_someone_else_is_not_taken_for_its_own_server(mac):
    code, output, calls = mac("\n", faults=["broken-server", "someone-else"])

    assert code == 1
    assert "Tudo no ar" not in output
    assert "porta ocupada" in output


def test_closing_the_window_also_stops_everything(mac):
    code, output, calls = mac(interrupt=True)

    assert not (mac.box / "serving").exists(), output
    assert f"docker stop -t 180 {CONTAINERS}" in calls


def test_it_refuses_to_start_while_the_price_base_is_being_updated(mac):
    code, output, calls = mac("\n", faults=["collecting"])

    assert code == 1
    assert "atualizada" in output
    assert "make serve" not in calls
    assert "continua ligado" not in output
    # The collection is using the database.
    assert not [call for call in calls if call.startswith("docker stop")]


def test_a_server_that_does_not_start_shows_why(mac):
    code, output, calls = mac("\n", faults=["broken-server"])

    assert code == 1
    assert "porta ocupada" in output


def test_a_second_double_click_does_not_start_a_second_server(mac):
    (mac.box / "serving").touch()

    code, output, calls = mac("\n")

    assert code == 0
    assert "já está no ar" in output
    assert "make serve" not in calls
    assert not [call for call in calls if call.startswith("docker stop")]


def test_the_system_still_works_on_the_mac_when_the_private_network_does_not_answer(mac):
    code, output, calls = mac("\n", faults=["no-https"])

    assert code == 0
    assert "notebook não vai abrir" in output


def test_a_network_that_does_not_connect_stops_before_the_server(mac):
    code, output, calls = mac("\n", faults=["no-network"])

    assert code == 1
    assert "Tailscale" in output
    assert "make serve" not in calls


def test_it_creates_the_account_and_the_password_is_typed_by_her(mac):
    code, output, calls = mac("3\nMaria Silva\n3\nmaria\n\n")

    assert code == 0, output
    assert "sem espaço" in output
    assert "8 caracteres ou mais" in output
    account = [call for call in calls if call.startswith("uv ")]
    assert len([call for call in account if "changepassword" in call]) == 1
    assert account[-1].endswith("manage.py changepassword maria")


def test_the_windows_file_is_one_file_that_cmd_and_powershell_can_read():
    raw = WINDOWS.read_bytes()

    # cmd.exe misreads labels and blocks without CRLF, and a BOM would break the first line.
    assert raw.count(b"\n") == raw.count(b"\r\n") > 50
    assert not raw.startswith(b"\xef\xbb\xbf")
    head, _, body = raw.decode("utf-8").partition("#--- PowerShell ---\r\n")
    assert head.startswith("@echo off\r\n")
    assert head.rstrip().endswith("exit /b %RESULT%")
    # Windows PowerShell reads the whole file as UTF-8 by itself; cmd only sees plain ASCII.
    assert head.isascii()
    assert "Pesquisa de preços" in body


def test_the_windows_file_carries_no_address_no_key_and_checks_who_signed_the_installer():
    text = WINDOWS.read_text(encoding="utf-8")

    # The repository is public: the file finds the Mac by itself after it joins the network.
    assert ".ts.net" not in text
    assert "tskey" not in text
    assert "https://pkgs.tailscale.com/stable/" in text
    assert "Get-AuthenticodeSignature" in text
    assert "Tailscale Inc." in text
    assert "--unattended" in text
    # An unexpected error also ends in Portuguese and says what to do.
    assert re.search(r"^trap \{ Stop-Setup", text, re.M)
