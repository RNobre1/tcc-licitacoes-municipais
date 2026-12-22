import fcntl
import io
import subprocess
import sys
from pathlib import Path

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from semantic_index.daily_update import DAILY_LOCK_NAME, daily_index_lock, default_daily_log_path
from tests.fake_embedding_model import FakeEmbeddingModel
from tests.test_daily_index_update import _make_memory_qdrant

REFUSAL = "Another daily index run is already active"


@pytest.fixture(autouse=True)
def _isolated_home(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))


def _lock_path() -> Path:
    return default_daily_log_path().parent / DAILY_LOCK_NAME


def _hold_lock_in_this_process():
    _lock_path().parent.mkdir(parents=True, exist_ok=True)
    handle = _lock_path().open("a")
    fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    return handle


def _refuse_network(url: str, params: dict | None = None):
    raise AssertionError(f"no PNCP request expected while the lock is held: {url}")


def _empty_pncp(url: str, params: dict | None = None):
    return 204, None


def _update(**extra):
    return call_command(
        "update_daily_index",
        "--date",
        "2026-12-20",
        stdout=io.StringIO(),
        stderr=io.StringIO(),
        **extra,
    )


def test_update_refuses_to_run_while_another_run_holds_the_lock():
    held = _hold_lock_in_this_process()
    try:
        with pytest.raises(CommandError, match=REFUSAL):
            _update(
                transport=_refuse_network,
                embedding_model=FakeEmbeddingModel(
                    name="test-a3-model", revision="rev1", dimension=16
                ),
                qdrant_client=_make_memory_qdrant(),
            )
    finally:
        held.close()

    assert not default_daily_log_path().exists()


def test_catch_up_refuses_to_run_while_another_run_holds_the_lock():
    held = _hold_lock_in_this_process()
    try:
        with pytest.raises(CommandError, match=REFUSAL):
            call_command(
                "catch_up_daily_index",
                "--until",
                "2026-12-20",
                transport=_refuse_network,
                stdout=io.StringIO(),
                stderr=io.StringIO(),
            )
    finally:
        held.close()


@pytest.mark.django_db
def test_dry_run_is_not_blocked_by_the_lock():
    held = _hold_lock_in_this_process()
    try:
        _update(dry_run=True, transport=_empty_pncp)
    finally:
        held.close()


@pytest.mark.django_db
def test_lock_is_released_after_a_run_so_the_next_run_can_start():
    _update(transport=_empty_pncp)

    with daily_index_lock():
        pass


def test_lock_is_released_when_the_holder_process_is_killed():
    _lock_path().parent.mkdir(parents=True, exist_ok=True)
    holder_script = (
        "import fcntl, sys, time\n"
        "handle = open(sys.argv[1], 'a')\n"
        "fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)\n"
        "print('locked', flush=True)\n"
        "time.sleep(60)\n"
    )
    holder = subprocess.Popen(
        [sys.executable, "-c", holder_script, str(_lock_path())],
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        assert holder.stdout.readline() == "locked\n"
        with pytest.raises(CommandError, match=REFUSAL), daily_index_lock():
            pass
    finally:
        holder.kill()
        holder.wait()
        holder.stdout.close()

    with daily_index_lock():
        pass
