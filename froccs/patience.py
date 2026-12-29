"""
Stop GNOME's "… is not responding" question for programs that load slowly.

GNOME asks each window for a sign of life and shows the question after 5
seconds without an answer. Autodesk Fusion loads its add-ins on the thread
that should answer, so it's silent for up to 20 seconds although nothing is
wrong. The limit is one setting for the whole desktop
(org.gnome.mutter check-alive-timeout), so it is only raised while such a
program runs, and put back afterwards.
"""
from __future__ import annotations

import fcntl
import re
import shutil
import signal
import subprocess
import sys
import time

from . import core
from .paths import DATA_DIR

SCHEMA, KEY = "org.gnome.mutter", "check-alive-timeout"
PATIENT_MS = 60_000
_SAVED = DATA_DIR / "run" / "check-alive-timeout"     # the user's own value
_LOCK = DATA_DIR / "run" / "patience.lock"


def _get() -> int | None:
    if not shutil.which("gsettings"):
        return None
    r = subprocess.run(["gsettings", "get", SCHEMA, KEY], capture_output=True, text=True)
    m = re.search(r"(\d+)\s*$", r.stdout)
    return int(m.group(1)) if r.returncode == 0 and m else None     # None: not GNOME


def _set(ms: int) -> None:
    subprocess.run(["gsettings", "set", SCHEMA, KEY, str(ms)], capture_output=True)


def _restore() -> None:
    try:
        original = int(_SAVED.read_text())
    except (OSError, ValueError):
        return
    if _get() == PATIENT_MS:                   # not if the user changed it meanwhile
        _set(original)
    _SAVED.unlink(missing_ok=True)


def _patient_app_running() -> bool:
    return any(a.patient and core.foreground_programs(a.prefix) for a in core.load_apps())


def _try_lock(f) -> bool:
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except BlockingIOError:
        return False


def clean_up() -> None:
    """Put the setting back if a watcher was killed, e.g. by a power cut."""
    if not _SAVED.exists():
        return
    with open(_LOCK, "w") as f:
        if _try_lock(f):
            _restore()


def start(app: core.App) -> None:
    """Called at each launch; the watcher runs next to the program."""
    if app.patient and shutil.which("gsettings"):
        subprocess.Popen(["sh", "-c", f"exec {core.launcher_command()} patience"],
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)


def watch(start_timeout: float = 90, poll: float = 3) -> int:
    """Raise the limit, wait until no such program runs, put it back."""
    _LOCK.parent.mkdir(parents=True, exist_ok=True)
    with open(_LOCK, "w") as f:
        if not _try_lock(f):
            return 0                           # another watcher covers all programs
        _restore()                             # left over from a killed watcher
        original = _get()
        if original is None or original == 0 or original >= PATIENT_MS:
            return 0                           # not GNOME, or already patient
        for sig in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):    # e.g. logging out
            signal.signal(sig, lambda *_a: sys.exit(0))               # -> finally
        _SAVED.write_text(str(original))
        try:
            _set(PATIENT_MS)
            end = time.monotonic() + start_timeout
            while not _patient_app_running() and time.monotonic() < end:
                time.sleep(poll)
            while _patient_app_running():
                time.sleep(poll)
        finally:
            _restore()
    return 0
