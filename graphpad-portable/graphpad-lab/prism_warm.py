#!/usr/bin/env python3
"""Keep the hidden Prism open between calls.

Starting Prism and closing its start screen costs about 2.5 s, and every script used to start a Prism of its own. With
``idle_seconds`` above 0, the Prism of a finished UI session stays open on the private desktop with no document, and
scripts run inside it through File > Run Script > Open Script File (0.3 s instead of about 2 s). After ``idle_seconds``
without a call it is closed.

Only the MCP server turns this on (setting ``keep_prism_open``); the command line keeps one Prism per step. Anything
unexpected (a message, a left-over document, a timeout) ends the kept Prism, and the step runs as before in a fresh
one, so the result never depends on the kept Prism.

Prism is single-instance only per desktop: a Prism the user starts on their own desktop is a separate program and
never reaches this one (tested). Other server processes see the kept Prism in ``.locks/warm-<pid>.json`` and do not
take it for the user's.
"""

from __future__ import annotations

import atexit
import ctypes
import json
import os
import sys
import threading
import time
from pathlib import Path
from typing import Any

import prism_desktop
import prism_ui as ui

idle_seconds: float = 0.0  # 0: off
_LOCKS = Path(__file__).resolve().parent / ".locks"
_RECORD = _LOCKS / f"warm-{os.getpid()}.json"
_SCRIPT_DIALOG = "GraphPad Prism Script"

_proc: prism_desktop.Process | None = None
_last_used = 0.0
_timer: threading.Timer | None = None
atexit.register(lambda: _RECORD.unlink(missing_ok=True))  # the job object ends the Prism itself
stats = {"started": 0, "reused": 0, "scripts": 0, "fallbacks": 0, "last_problem": None}


def _say(text: str) -> None:
    sys.stderr.write(f"[graphpad-prism-local] kept Prism: {text}\n")
    sys.stderr.flush()


# -- which Prism processes are kept by some server --------------------------------------------------------------------
def kept_pids() -> set[int]:
    """Prism processes kept open by this or another live server process."""
    import prism_lock

    pids: set[int] = set()
    if _proc is not None and _proc.poll() is None:
        pids.add(_proc.pid)
    for record in _LOCKS.glob("warm-*.json"):
        try:
            data = json.loads(record.read_text(encoding="utf-8"))
            owner, prism = int(data["owner"]), int(data["prism"])
        except (OSError, ValueError, KeyError, TypeError):
            continue
        if owner != os.getpid() and prism_lock._pid_alive(owner) and prism_lock._pid_alive(prism):
            pids.add(prism)
        elif owner != os.getpid() and not prism_lock._pid_alive(owner):
            record.unlink(missing_ok=True)
    return pids


def _write_record(pid: int | None) -> None:
    if pid is None:
        _RECORD.unlink(missing_ok=True)
        return
    _LOCKS.mkdir(parents=True, exist_ok=True)
    _RECORD.write_text(json.dumps({"owner": os.getpid(), "prism": pid}), encoding="utf-8")


# -- the kept process ----------------------------------------------------------------------------------------------------
def _empty_main(pid: int) -> int | None:
    """Prism's main window when it holds no document (its title is just the program name)."""
    for h in ui._enum_top():
        if ui._pid(h) == pid and ui._class(h) == "IPMainClass10" and ui._text(h).lower().startswith("graphpad prism"):
            return int(h)
    return None


def _documents(pid: int) -> list[int]:
    return [int(h) for h in ui._enum_top() if ui._pid(h) == pid and ui._class(h) == "IPMainClass10"
            and ui._text(h) and not ui._text(h).lower().startswith("graphpad prism")]


def _tidy(pid: int, wait: float = 0.0) -> bool:
    """Close the start screen and preference warnings; True when nothing else is open."""
    end = time.time() + wait
    while True:
        others = []
        for h in ui.visible_dialogs(pid):
            if ui._is_welcome(h):
                ui._close_welcome(h)
                time.sleep(0.3)
            elif ui._is_prefs_warning(h):
                ui._click_message_ok(h)
                time.sleep(0.2)
            elif ui._text(h) == _SCRIPT_DIALOG:
                ui.user32.PostMessageW(h, 0x0111, 2, 0)  # Close
                time.sleep(0.3)
            else:
                others.append(h)
        if not others and _empty_main(pid) and not _documents(pid):
            return True
        if time.time() >= end:
            return False
        time.sleep(0.2)


def take() -> tuple[prism_desktop.Process, int] | None:
    """The kept Prism and its empty main window, ready for a new document; None if there is none."""
    global _proc
    if _proc is None:
        return None
    proc, _proc = _proc, None
    if proc.poll() is not None:
        _write_record(None)
        return None
    if not _tidy(proc.pid, wait=3.0):
        stats["last_problem"] = f"not clean before reuse: {[ui.dialog_summary(h) for h in ui.visible_dialogs(proc.pid)]}"
        _end(proc)
        return None
    stats["reused"] += 1
    return proc, int(_empty_main(proc.pid) or 0)


def keep(proc: prism_desktop.Process) -> bool:
    """Keep *proc* (no document open) for the next call. False if keeping is off or it is not clean."""
    global _proc, _last_used
    if idle_seconds <= 0 or proc.poll() is not None:
        return False
    if _proc is not None and _proc is not proc:
        _end(_proc)
    if not _tidy(proc.pid, wait=3.0):
        stats["last_problem"] = "not clean after use"
        return False
    _proc, _last_used = proc, time.time()
    _write_record(proc.pid)
    _arm()
    return True


def _launch() -> tuple[prism_desktop.Process, int] | None:
    running = [p for p in ui.prism_processes() if p["pid"] not in kept_pids()]
    if running:
        return None  # the caller waits for, or reports, the other Prism as before
    ui._drop_own_recovery_copies()
    proc = ui.launch(None)
    end = time.time() + 40
    while time.time() < end and proc.poll() is None:
        if _tidy(proc.pid):
            stats["started"] += 1
            return proc, int(_empty_main(proc.pid) or 0)
        time.sleep(0.2)
    stats["last_problem"] = "a new Prism did not become ready"
    _end(proc)
    return None


def _end(proc: prism_desktop.Process | None) -> None:
    """Exit a kept Prism (it holds no document), or end it if it does not exit."""
    global _proc
    if proc is None:
        return
    if proc is _proc:
        _proc = None
    if proc.poll() is None:
        main = _empty_main(proc.pid)
        if main:
            ui.post_command(main, ui.cmd("exit"))
        end = time.time() + 2
        while time.time() < end and proc.poll() is None:
            for h in ui.visible_dialogs(proc.pid):  # never save anything
                no = ui.find_visible(h, "Button", 7)
                if no is not None:
                    ui.click_center(no)
            time.sleep(0.1)
        if proc.poll() is None:
            proc.kill()
    _write_record(None)


def shutdown() -> None:
    """Close the kept Prism now (under the Prism lock)."""
    from prism_lock import prism_lock

    if _proc is None:
        return
    with prism_lock(check_user=False):
        _end(_proc)


# -- idle timer ----------------------------------------------------------------------------------------------------------
def _arm() -> None:
    global _timer
    if _timer is not None:
        _timer.cancel()
    _timer = threading.Timer(idle_seconds + 0.5, _idle)
    _timer.daemon = True
    _timer.start()


def _idle() -> None:
    from prism_lock import prism_lock

    if _proc is None:
        return
    if time.time() - _last_used < idle_seconds:
        _arm()
        return
    try:
        with prism_lock(timeout=1.0, check_user=False):
            if _proc is not None and time.time() - _last_used >= idle_seconds:
                _end(_proc)
    except TimeoutError:  # a call is running: it keeps the Prism fresh
        pass
    except Exception as exc:  # noqa: BLE001
        _say(f"could not close it: {exc}")


def configure(minutes: float) -> None:
    """Set how long the Prism stays open after a call (0 closes it now and turns this off)."""
    global idle_seconds
    idle_seconds = max(0.0, float(minutes) * 60.0)
    if idle_seconds <= 0 and _proc is not None:
        shutdown()


# -- scripts -------------------------------------------------------------------------------------------------------------
def run_script(script_path: Path, timeout: float) -> str | None:
    """Run a written script inside the kept Prism; the log text, or None to run it the usual way.

    Must be called with the Prism lock held (the calling thread is on the private desktop).
    """
    global _last_used
    if idle_seconds <= 0:
        return None
    ready = take() or _launch()
    if ready is None:
        return None
    proc, main = ready
    log_path = script_path.with_suffix(".log")
    try:
        log = _run_in(proc, main, script_path, log_path, timeout)
    except Exception as exc:  # noqa: BLE001
        stats["fallbacks"] += 1
        stats["last_problem"] = f"script: {exc}"
        _say(f"{exc}; running the script in a fresh Prism")
        _end(proc)
        log_path.unlink(missing_ok=True)
        return None
    stats["scripts"] += 1
    if not keep(proc):
        _end(proc)
    _last_used = time.time()
    return log


def _run_in(proc: prism_desktop.Process, main: int, script: Path, log_path: Path, timeout: float) -> str:
    log_path.unlink(missing_ok=True)
    ui.post_command(main, ui.cmd("run script"))
    end = time.time() + 15
    dialog = None
    while dialog is None:
        dialog = next((h for h in ui.visible_dialogs(proc.pid) if ui.find_visible(h, "Edit", 1148) is not None), None)
        if time.time() > end:
            raise TimeoutError("the Open Script dialog did not appear")
        time.sleep(0.05)
    buf = ctypes.create_unicode_buffer(str(script))
    runner = None
    next_try = 0.0
    end = time.time() + 15
    while runner is None:
        if ui.user32.IsWindow(dialog) and ui._visible(dialog) and time.time() >= next_try:
            edit, ok = ui.find_visible(dialog, "Edit", 1148), ui.find_visible(dialog, "Button", 1)
            if edit is not None and ok is not None:
                ui.user32.SendMessageW(edit, ui.WM_SETTEXT, 0, ctypes.cast(buf, ctypes.c_void_p).value)
                time.sleep(0.1)
                if ui._edit_text(edit) == str(script):
                    ui.click_center(ok)
            next_try = time.time() + 2.0
        runner = next((h for h in ui.visible_dialogs(proc.pid) if ui._text(h) == _SCRIPT_DIALOG), None)
        if time.time() > end:
            raise TimeoutError("the script dialog did not appear")
        time.sleep(0.05)
    run = ui.find_visible(runner, "Button", 1)
    if run is None:
        raise RuntimeError("the script dialog has no Run button")
    ui.click_center(run)
    end = time.time() + timeout
    while True:
        if log_path.exists():
            try:
                text = log_path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                text = ""
            if "No Errors" in text or "PROBLEM!" in text or "ERROR!" in text:
                break
        for h in ui.visible_dialogs(proc.pid):
            if h != runner and not ui._is_prefs_warning(h) and not ui._is_welcome(h):
                raise RuntimeError(f"Prism showed a message: {ui.dialog_message_text(h) or ui._text(h)}")
        if proc.poll() is not None:
            raise RuntimeError("Prism ended")
        if time.time() > end:
            raise TimeoutError(f"the script did not finish within {timeout:g}s")
        time.sleep(0.05)
    # A script that stops on an error (export_pages stops at the first missing page on purpose) gives the same log
    # as in a fresh Prism; the caller reads it.
    if ui.user32.IsWindow(runner):
        ui.user32.PostMessageW(runner, 0x0111, 2, 0)  # Close
    # The script window holds the script file open; the caller deletes its folder right after this returns.
    end = time.time() + 5
    while time.time() < end:
        if not ui.user32.IsWindow(runner) or not ui._visible(runner):
            try:
                os.replace(script, script)  # fails while Prism holds the file
                break
            except OSError:
                pass
        time.sleep(0.05)
    else:
        raise RuntimeError("Prism kept the script file open")
    for doc in _documents(proc.pid):  # a script without Close leaves its document open
        ui.post_command(doc, ui.cmd("close"))
    if not _tidy(proc.pid, wait=5.0):
        raise RuntimeError(f"Prism did not return to an empty window: {[ui.dialog_summary(h) for h in ui.visible_dialogs(proc.pid)]}")
    return text


def status() -> dict[str, Any]:
    return {"minutes": idle_seconds / 60.0, "open": _proc is not None and _proc.poll() is None, **stats}
