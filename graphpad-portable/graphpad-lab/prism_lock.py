#!/usr/bin/env python3
"""Cross-process lock for everything that drives the installed GraphPad Prism.

Prism is effectively a single-instance application: launching it while another
Prism process is running forwards the project into that process (a new
top-level window) instead of starting an independent process.  Two concurrent
automations therefore end up sharing windows/dialogs.  Every Prism operation in
the bridge (hidden UI automation *and* .pzc script runs) takes this lock so the
operations are serialised even across processes.

The lock is a plain O_EXCL file under graphpad-lab/.locks.  It is re-entrant
inside one process/thread, so nested helpers can acquire it safely.

While it is held, the thread is on Prism's private desktop (prism_desktop).
"""

from __future__ import annotations

import contextlib
import json
import os
import threading
import time
from pathlib import Path
from typing import Iterator

ROOT = Path(__file__).resolve().parent
LOCK_DIR = ROOT / ".locks"
LOCK_FILE = LOCK_DIR / "prism.lock"

_thread_lock = threading.RLock()
_depth = 0
_held_pid: int | None = None


def _pid_alive(pid: int) -> bool:
    """True while *pid* is running.

    Never use ``os.kill(pid, 0)`` for this on Windows: signal 0 is
    CTRL_C_EVENT there, so the "probe" can interrupt the lock owner.
    """
    if pid <= 0:
        return False
    if os.name != "nt":
        try:
            os.kill(pid, 0)
            return True
        except PermissionError:
            return True
        except OSError:
            return False
    import ctypes
    import ctypes.wintypes as wt

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
    k32.OpenProcess.restype = wt.HANDLE
    k32.GetExitCodeProcess.argtypes = [wt.HANDLE, ctypes.POINTER(wt.DWORD)]
    k32.CloseHandle.argtypes = [wt.HANDLE]
    handle = k32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return ctypes.get_last_error() == 5  # access denied: it exists
    try:
        code = wt.DWORD()
        return bool(k32.GetExitCodeProcess(handle, ctypes.byref(code))) and code.value == 259
    finally:
        k32.CloseHandle(handle)


def _read_lock_record(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _acquire_file(timeout: float, poll: float, stale_after: float) -> None:
    LOCK_DIR.mkdir(parents=True, exist_ok=True)
    end = time.time() + timeout
    while True:
        try:
            fd = os.open(str(LOCK_FILE), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            record = _read_lock_record(LOCK_FILE)
            now = time.time()
            stale = False
            if record:
                owner = int(record.get("pid") or 0)
                started = float(record.get("time") or 0)
                if owner == os.getpid():
                    # Same process but outside our re-entrant counter: assume
                    # another thread is running Prism; wait normally.
                    pass
                elif owner and not _pid_alive(owner):
                    stale = True
                elif started and now - started > stale_after:
                    stale = True
            else:
                try:
                    stale = now - LOCK_FILE.stat().st_mtime > stale_after
                except OSError:
                    stale = False
            if stale:
                try:
                    LOCK_FILE.unlink()
                except OSError:
                    pass
                continue
            if now >= end:
                raise TimeoutError(
                    f"Timed out waiting for the Prism lock ({LOCK_FILE}). "
                    "Another Prism operation is still running; retry when it finishes "
                    "or delete the lock file if no Prism automation is active."
                )
            time.sleep(poll)
            continue
        try:
            os.write(fd, json.dumps({"pid": os.getpid(), "time": time.time()}).encode("utf-8"))
        finally:
            os.close(fd)
        return


def _release_file() -> None:
    record = _read_lock_record(LOCK_FILE)
    if record and int(record.get("pid") or 0) != os.getpid():
        return
    try:
        LOCK_FILE.unlink()
    except OSError:
        pass


WAIT_FOR_USER = float(os.environ.get("GP_WAIT_FOR_PRISM", "60"))  # seconds


class PrismInUse(RuntimeError):
    """A Prism the bridge did not start is open: the user's own, or one opened with open_result."""


def wait_for_user_prism(limit: float | None = None, poll: float = 0.5) -> None:
    """Wait until no Prism that this process did not start is running.

    Prism is single-instance: a hidden launch while the user's Prism is open is handed to the user's window. So wait for
    the user to close it, up to *limit* seconds, and never close it ourselves.
    """
    if os.name != "nt":
        return
    import prism_desktop
    import prism_ui
    import prism_warm

    limit = WAIT_FOR_USER if limit is None else limit
    end = time.time() + limit
    told = False
    while True:
        kept = prism_warm.kept_pids()
        others = [p for p in prism_ui.prism_processes() if p["pid"] not in prism_desktop.started and p["pid"] not in kept]
        if not others:
            return
        if not told:
            import sys

            sys.stderr.write(f"Waiting up to {limit:.0f} s for Prism to be closed: {others}\n")
            told = True
        if time.time() >= end:
            detail = ", ".join(f"{p['name']} (pid {p['pid']})" for p in others)
            raise PrismInUse(
                f"Prism is open on the user's screen ({detail}); waited {limit:.0f} s for it to close. Ask the user to save "
                "their work and close Prism, then call again. The tools never close the user's Prism, and they cannot "
                "work beside it: Prism runs only once."
            )
        time.sleep(poll)


@contextlib.contextmanager
def prism_lock(timeout: float = 900.0, poll: float = 0.25, stale_after: float = 1800.0, check_user: bool = True) -> Iterator[None]:
    """Serialise a block that drives Prism (re-entrant within this process).

    check_user=False skips waiting for the user's Prism (closing the kept Prism needs no wait).
    """
    global _depth, _held_pid
    _thread_lock.acquire()
    try:
        if _depth == 0:
            _acquire_file(timeout, poll, stale_after)
            _held_pid = os.getpid()
            try:
                if check_user:
                    wait_for_user_prism()
            except BaseException:
                _release_file()
                _held_pid = None
                raise
        _depth += 1
        try:
            if _depth == 1 and os.name == "nt":
                import prism_desktop

                with prism_desktop.hidden():
                    yield
            else:
                yield
        finally:
            _depth -= 1
            if _depth == 0:
                if _held_pid == os.getpid():
                    _release_file()
                _held_pid = None
    finally:
        _thread_lock.release()
