"""Refuse access to the machine's real state directory while the test suite runs.

Run logs and locks live under ~/.local/state/preparatory-phase-support. A test that forgets to
isolate HOME would read or overwrite the log of a collection in progress. Once installed, any
open, rename or removal inside that directory raises RealStateBlocked before it happens.

The directory is the one HOME points to at install time, so a test that sets HOME to a temporary
directory is not affected, and a default path computed at import time is still covered.

Known limits: a child process has its own interpreter, so give it its own HOME; a symbolic link
to the directory and the same path in another letter case are not recognized.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

REAL_STATE_DIR = Path.home() / ".local" / "state" / "preparatory-phase-support"

# Position of each path argument in the audit events that touch files.
_PATH_ARGUMENTS = {"open": (0,), "os.rename": (0, 1), "os.remove": (0,), "os.truncate": (0,)}

_installed = False


class RealStateBlocked(RuntimeError):
    """A test tried to use the machine's real state directory."""

    def __init__(self, path: str) -> None:
        super().__init__(
            f"Real state directory refused in tests: {path}. "
            "Set HOME to a temporary directory or pass a path under tmp_path."
        )


def _is_real_state(path: object) -> bool:
    if not isinstance(path, str | bytes):
        return False  # An open file descriptor: its path was already checked when it was opened.
    absolute = os.path.abspath(os.fsdecode(path))
    root = str(REAL_STATE_DIR)
    return absolute == root or absolute.startswith(root + os.sep)


def _refuse_real_state(event: str, args: tuple[object, ...]) -> None:
    # Python also reports every id() call here, so the common case has to return at once.
    if event not in _PATH_ARGUMENTS:
        return
    for position in _PATH_ARGUMENTS[event]:
        path = args[position]
        if _is_real_state(path):
            raise RealStateBlocked(os.fsdecode(path))


def install() -> None:
    """Install the guard once; an audit hook stays until the process ends."""
    global _installed
    if not _installed:
        sys.addaudithook(_refuse_real_state)
        _installed = True
