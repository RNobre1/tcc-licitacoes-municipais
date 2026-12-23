"""The suite never touches the run logs the machine really uses.

Every check here fails without harm if the guard is gone: files are opened in append mode and
nothing is written, and the renamed and removed file does not exist.
"""

import os
from pathlib import Path

import pytest

from ingestion import builder
from semantic_index.daily_update import default_daily_log_path
from tests.state_guard import REAL_STATE_DIR, RealStateBlocked

MISSING = REAL_STATE_DIR / "file-that-does-not-exist"


def test_guarded_directory_is_the_one_production_code_uses():
    assert default_daily_log_path().parent == REAL_STATE_DIR
    assert builder.DEFAULT_FAILED_PURCHASES_FILE.parent == REAL_STATE_DIR


def test_opening_the_real_run_log_is_refused():
    with pytest.raises(RealStateBlocked, match="Set HOME to a temporary directory"):
        default_daily_log_path().open("a", encoding="utf-8")


def test_reading_the_real_state_directory_is_refused():
    with pytest.raises(RealStateBlocked):
        MISSING.read_text(encoding="utf-8")


def test_renaming_into_or_out_of_the_real_state_directory_is_refused(tmp_path):
    with pytest.raises(RealStateBlocked):
        os.replace(tmp_path / "missing", MISSING)
    with pytest.raises(RealStateBlocked):
        os.replace(MISSING, tmp_path / "target")


def test_removing_a_file_of_the_real_state_directory_is_refused():
    with pytest.raises(RealStateBlocked):
        MISSING.unlink()


def test_truncating_a_file_of_the_real_state_directory_is_refused():
    with pytest.raises(RealStateBlocked):
        os.truncate(MISSING, 0)


def test_the_directory_itself_is_refused():
    """shutil.rmtree opens the directory first, so this is what keeps it from being removed."""
    with pytest.raises(RealStateBlocked):
        os.open(REAL_STATE_DIR, os.O_RDONLY)


def test_an_indirect_path_to_the_real_state_directory_is_refused():
    indirect = f"{REAL_STATE_DIR.parent}/other/../{REAL_STATE_DIR.name}/{MISSING.name}"
    with pytest.raises(RealStateBlocked):
        Path(indirect).read_text(encoding="utf-8")


def test_a_sibling_with_the_same_prefix_is_allowed():
    with pytest.raises(FileNotFoundError):
        Path(f"{REAL_STATE_DIR}-other/file-that-does-not-exist").read_text(encoding="utf-8")


def test_a_temporary_home_is_allowed(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    log = default_daily_log_path()
    log.parent.mkdir(parents=True)

    log.write_text("{}\n", encoding="utf-8")

    assert log.read_text(encoding="utf-8") == "{}\n"
