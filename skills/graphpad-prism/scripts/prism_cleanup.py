#!/usr/bin/env python3
"""Move old output folders to the Recycle Bin (setting ``keep_days``; 0 = never).

Only folders the tools made themselves are touched: direct subfolders of the output folder (and of the default
``renders``) named like ``20261217_021446_c303d2``.  A folder is old when nothing inside it changed for ``keep_days``
days, so a project the user reopened and saved is kept.  Folders go to the Recycle Bin, never deleted for good: on
drives without one (network, USB) nothing is touched.  It runs at most once a day, in the background.

    python prism_cleanup.py          # what would be moved now (nothing is moved)
    python prism_cleanup.py --now    # move them now
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import json
import os
import re
import sys
import threading
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
RENDERS = ROOT / "renders"
NAME = re.compile(r"^\d{8}_\d{6}_[0-9a-f]{6}$")
DAY = 86400.0
_running = threading.Lock()


def _state_file() -> Path:
    import prism_settings

    return prism_settings.path().with_name("cleanup.json")


def _state() -> dict[str, Any]:
    try:
        return json.loads(_state_file().read_text(encoding="utf-8"))
    except Exception:
        return {}


def _is_link(path: Path) -> bool:
    try:
        return path.is_symlink() or bool(os.lstat(path).st_file_attributes & 0x400)  # reparse point: junction
    except (OSError, AttributeError):
        return True


def _newest(folder: Path) -> float:
    newest = folder.stat().st_mtime
    for top, dirs, files in os.walk(folder, followlinks=False):
        for name in dirs + files:
            try:
                newest = max(newest, os.lstat(os.path.join(top, name)).st_mtime)
            except OSError:
                pass
    return newest


def _recycle_bin_drive(folder: Path) -> bool:
    """True for local fixed disks, the only drives where Windows keeps deleted files in the Recycle Bin."""
    if os.name != "nt":
        return False
    root = os.path.splitdrive(str(folder.resolve()))[0]
    if not root or root.startswith("\\\\"):
        return False
    return ctypes.WinDLL("kernel32").GetDriveTypeW(root + "\\") == 3  # DRIVE_FIXED


class _SHFILEOPSTRUCTW(ctypes.Structure):
    _fields_ = [("hwnd", wt.HWND), ("wFunc", wt.UINT), ("pFrom", wt.LPCWSTR), ("pTo", wt.LPCWSTR), ("fFlags", ctypes.c_ushort),
                ("fAnyOperationsAborted", wt.BOOL), ("hNameMappings", ctypes.c_void_p), ("lpszProgressTitle", wt.LPCWSTR)]


def _to_recycle_bin(folder: Path) -> bool:
    op = _SHFILEOPSTRUCTW()
    op.wFunc = 3  # FO_DELETE
    op.pFrom = str(folder) + "\0"  # the structure wants a double-NUL-terminated list
    op.fFlags = 0x40 | 0x10 | 0x4 | 0x400  # ALLOWUNDO | NOCONFIRMATION | SILENT | NOERRORUI
    code = ctypes.WinDLL("shell32").SHFileOperationW(ctypes.byref(op))
    return code == 0 and not op.fAnyOperationsAborted and not folder.exists()


def old_folders(days: int, now: float | None = None) -> list[Path]:
    """The tool-made output folders untouched for *days* days."""
    import prism_settings

    now = time.time() if now is None else now
    bases = {RENDERS}
    chosen = prism_settings.load()["output_folder"]
    if chosen:
        bases.add(Path(chosen))
    out = []
    for base in bases:
        try:
            children = list(base.iterdir())
        except OSError:
            continue
        for child in children:
            if NAME.match(child.name) and child.is_dir() and not _is_link(child):
                try:
                    if now - _newest(child) > days * DAY:
                        out.append(child)
                except OSError:
                    pass
    return sorted(out)


def run(force: bool = False, dry: bool = False) -> dict[str, Any]:
    """Move old output folders to the Recycle Bin if keep_days is set and the last run is a day ago (or *force*)."""
    import prism_settings

    days = int(prism_settings.load().get("keep_days") or 0)
    if not days:
        return {"keep_days": 0, "note": "Cleaning is off (keep_days = 0)."}
    state = _state()
    if not force and not dry and time.time() - float(state.get("time") or 0) < DAY:
        return {"keep_days": days, "skipped": "ran less than a day ago", "last": state}
    if not _running.acquire(blocking=False):
        return {"keep_days": days, "skipped": "already running"}
    try:
        found = old_folders(days)
        result: dict[str, Any] = {"keep_days": days, "time": time.time(), "moved": [], "kept": []}
        for folder in found:
            if dry:
                result["moved"].append(str(folder))
            elif not _recycle_bin_drive(folder):
                result["kept"].append({"folder": str(folder), "why": "no Recycle Bin on this drive"})
            elif _to_recycle_bin(folder):
                result["moved"].append(str(folder))
            else:
                result["kept"].append({"folder": str(folder), "why": "could not be moved (in use?)"})
        if dry:
            result = {"keep_days": days, "would_move": result["moved"]}
        else:
            target = _state_file()
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
        return result
    finally:
        _running.release()


def start() -> None:
    """Run in the background when due; cheap to call before every tool call."""
    try:
        import prism_settings

        if not prism_settings.load().get("keep_days") or time.time() - float(_state().get("time") or 0) < DAY:
            return
    except Exception:
        return
    threading.Thread(target=lambda: _quiet(run), daemon=True, name="cleanup").start()


def _quiet(job: Any) -> None:
    try:
        job()
    except Exception as exc:  # never disturb a tool call
        sys.stderr.write(f"cleanup: {exc}\n")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(run(force=True, dry="--now" not in sys.argv[1:]), ensure_ascii=False, indent=1))
