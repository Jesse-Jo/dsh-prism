#!/usr/bin/env python3
"""Win32 automation helpers for driving the installed GraphPad Prism.

Prism's public script language can change graph titles and export graphs, but
it cannot create a graph, add an analysis or change graph formatting.  This
module drives Prism's real menus and dialogs through Win32 messages so the
PrismMCP bridge can do those things the way a person would, without ever
showing the Prism window (it runs on a private desktop, see prism_desktop).

PrismApp manages sessions for graph creation and analysis. Standalone
helpers are also available to scripts that import this module.
"""

from __future__ import annotations

import base64
import ctypes
import ctypes.wintypes as wt
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid

import prism_desktop
import prism_job
from pathlib import Path
from typing import Any, Callable, Iterable

if os.name != "nt":
    raise SystemExit("prism_ui is Windows-only")

user32 = ctypes.WinDLL("user32", use_last_error=True)

# Make our window rect / click coordinates physical pixels.  Prism is
# per-monitor DPI aware; on a 125% display a DPI-unaware helper computes
# virtualized rectangles and sent mouse clicks land on the wrong control.
try:
    user32.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
    user32.SetProcessDpiAwarenessContext.restype = wt.BOOL
    user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))  # PER_MONITOR_AWARE_V2
except Exception:
    try:
        ctypes.WinDLL("shcore").SetProcessDpiAwareness(2)
    except Exception:
        try:
            user32.SetProcessDPIAware()
        except Exception:
            pass

EnumWindowsProc = ctypes.WINFUNCTYPE(ctypes.c_bool, wt.HWND, wt.LPARAM)

user32.EnumWindows.argtypes = [EnumWindowsProc, wt.LPARAM]
user32.EnumWindows.restype = wt.BOOL
user32.EnumChildWindows.argtypes = [wt.HWND, EnumWindowsProc, wt.LPARAM]
user32.EnumChildWindows.restype = wt.BOOL
user32.GetWindowTextLengthW.argtypes = [wt.HWND]
user32.GetWindowTextLengthW.restype = ctypes.c_int
user32.GetWindowTextW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
user32.GetClassNameW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
user32.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
user32.GetDlgCtrlID.argtypes = [wt.HWND]
user32.GetDlgCtrlID.restype = ctypes.c_int
user32.IsWindowVisible.argtypes = [wt.HWND]
user32.IsWindowEnabled.argtypes = [wt.HWND]
user32.GetWindowRect.argtypes = [wt.HWND, ctypes.POINTER(wt.RECT)]
user32.PostMessageW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
user32.PostMessageW.restype = wt.BOOL
user32.SendMessageW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
user32.SendMessageW.restype = ctypes.c_ssize_t
user32.GetParent.argtypes = [wt.HWND]
user32.GetParent.restype = wt.HWND
user32.IsWindow.argtypes = [wt.HWND]
user32.IsWindow.restype = wt.BOOL
user32.ShowWindow.argtypes = [wt.HWND, ctypes.c_int]
user32.ShowWindow.restype = wt.BOOL
user32.SetWindowPos.argtypes = [wt.HWND, wt.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.UINT]
user32.SetWindowPos.restype = wt.BOOL

WM_SETTEXT = 0x000C
WM_COMMAND = 0x0111
WM_LBUTTONDOWN = 0x0201
WM_LBUTTONUP = 0x0202
BM_CLICK = 0x00F5
CB_GETCOUNT = 0x0146
CB_GETCURSEL = 0x0147
CB_GETLBTEXT = 0x0148
CB_SETCURSEL = 0x014E
CBN_SELCHANGE = 1


def _text(hwnd: int) -> str:
    n = user32.GetWindowTextLengthW(hwnd)
    if n <= 0:
        return ""
    buf = ctypes.create_unicode_buffer(n + 2)
    user32.GetWindowTextW(hwnd, buf, n + 1)
    return buf.value


def _edit_text(hwnd: int) -> str:
    """Text of an edit control.  GetWindowText cannot read another process's edits."""
    size = int(user32.SendMessageW(hwnd, 0x000E, 0, 0))  # WM_GETTEXTLENGTH
    buf = ctypes.create_unicode_buffer(size + 1)
    user32.SendMessageW(hwnd, 0x000D, size + 1, ctypes.cast(buf, ctypes.c_void_p).value)  # WM_GETTEXT
    return buf.value


def _class(hwnd: int) -> str:
    buf = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, buf, 256)
    return buf.value


def _pid(hwnd: int) -> int:
    p = wt.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(p))
    return int(p.value)


def _id(hwnd: int) -> int:
    return int(user32.GetDlgCtrlID(hwnd))


def _rect(hwnd: int) -> tuple[int, int, int, int]:
    r = wt.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    return r.left, r.top, r.right, r.bottom


def _enum_top() -> list[int]:
    out: list[int] = []

    @EnumWindowsProc
    def cb(hwnd, lparam):
        out.append(int(hwnd))
        return True

    user32.EnumWindows(cb, 0)
    return out


def _children(parent: int) -> list[int]:
    out: list[int] = []

    @EnumWindowsProc
    def cb(hwnd, lparam):
        out.append(int(hwnd))
        return True

    user32.EnumChildWindows(parent, cb, 0)
    return out


def _visible(h: int) -> bool:
    return bool(user32.IsWindowVisible(h))


def find_main(pid: int) -> int | None:
    for h in _enum_top():
        if _pid(h) == pid and _class(h) == "IPMainClass10":
            return h
    return None


def find_dialog(pid: int, title: str) -> int | None:
    for h in _enum_top():
        if _pid(h) == pid and _class(h) == "#32770" and _text(h) == title:
            return h
    return None


def wait_for(fn: Callable[[], int | None], timeout: float = 20.0, interval: float = 0.25) -> int:
    end = time.time() + timeout
    while time.time() < end:
        v = fn()
        if v:
            return v
        time.sleep(interval)
    raise TimeoutError("wait_for timed out")


_PRISM_EXE_CANDIDATES = [
    r"C:\Program Files\GraphPad\Prism10\prism10_EN.exe",
    r"C:\Program Files\GraphPad\Prism10\prism10_CN.exe",
    r"C:\Program Files\GraphPad\Prism11\prism11_EN.exe",
    r"C:\Program Files\GraphPad\Prism11\prism11_CN.exe",
]


def prism_executable() -> str:
    import prism_settings

    try:
        return prism_settings.find_prism()
    except prism_settings.SettingsError as exc:
        if prism_settings.load()["prism_exe"]:
            raise RuntimeError(str(exc)) from None
    env = os.environ.get("GP_PRISM_EXE")
    for candidate in ([env] if env else []) + _PRISM_EXE_CANDIDATES:
        if candidate and Path(candidate).is_file():
            return candidate
    for base in (r"C:\Program Files\GraphPad", r"C:\Program Files (x86)\GraphPad"):
        root = Path(base)
        if root.is_dir():
            for exe in sorted(root.rglob("prism*.exe")):
                if exe.name.lower().startswith("prism") and "update" not in exe.name.lower():
                    return str(exe)
    return _PRISM_EXE_CANDIDATES[0]


def _spawn_prism(arguments: str) -> prism_desktop.Process:
    exe = prism_executable()
    # /U: do not check for updates (also avoids network access); /C: do not
    # write the shared Prism preferences file (avoids contention warnings when
    # another Prism instance is running).
    proc = prism_desktop.spawn(f'"{exe}" {arguments}')
    prism_job.bind(proc)
    return proc


def launch(project: str | Path | None = None) -> prism_desktop.Process:
    """Start hidden Prism.

    With a project path Prism opens the file (possibly forwarding into an
    already-running instance, which is why PrismApp does not use this form).
    Without a project path Prism starts an independent new instance.
    """
    if project:
        return _spawn_prism(f'/U /C "{project}"')
    return _spawn_prism("/U /C")


def post_command(hwnd: int, cmd: int) -> None:
    user32.PostMessageW(hwnd, WM_COMMAND, cmd, 0)


def click_center(hwnd: int, wait: float = 0.08) -> None:
    l, t, r, b = _rect(hwnd)
    x, y = (r - l) // 2, (b - t) // 2
    lp = (y << 16) | (x & 0xFFFF)
    user32.PostMessageW(hwnd, WM_LBUTTONDOWN, 1, lp)
    time.sleep(wait)
    user32.PostMessageW(hwnd, WM_LBUTTONUP, 0, lp)


def visible_children(dlg: int, cls: str | None = None, cid: int | None = None) -> list[int]:
    out = []
    for h in _children(dlg):
        if not _visible(h):
            continue
        if cls is not None and _class(h) != cls:
            continue
        if cid is not None and _id(h) != cid:
            continue
        out.append(h)
    return out


def combo_items(h: int) -> list[str]:
    n = user32.SendMessageW(h, CB_GETCOUNT, 0, 0)
    items: list[str] = []
    for i in range(int(n)):
        buf = ctypes.create_unicode_buffer(1024)
        user32.SendMessageW(h, CB_GETLBTEXT, i, ctypes.addressof(buf))
        items.append(buf.value)
    return items


def combo_selected(h: int) -> int:
    return int(user32.SendMessageW(h, CB_GETCURSEL, 0, 0))


def combo_select_by_text(h: int, text: str) -> None:
    items: list[str] = []
    # The dialog populates some combos a moment after it appears.
    for _ in range(20):
        items = combo_items(h)
        if items:
            break
        time.sleep(0.2)
    try:
        idx = items.index(text)
    except ValueError as exc:
        raise ValueError(f"Combo has no item {text!r}; items={items}") from exc
    user32.SendMessageW(h, CB_SETCURSEL, idx, 0)
    parent = user32.GetParent(h)
    user32.SendMessageW(parent, WM_COMMAND, (CBN_SELCHANGE << 16) | (_id(h) & 0xFFFF), h)


def wait_for_combo(dlg: int, cid: int, timeout: float = 12.0) -> int:
    end = time.time() + timeout
    while time.time() < end:
        combo = find_visible(dlg, "ComboBox", cid)
        if combo is not None and combo_items(combo):
            return combo
        time.sleep(0.25)
    raise TimeoutError(f"Combo {cid} was not populated within {timeout}s")


def find_visible(dlg: int, cls: str, cid: int) -> int | None:
    hits = visible_children(dlg, cls=cls, cid=cid)
    return hits[0] if hits else None


def dialog_icons(dlg: int) -> list[int]:
    return visible_children(dlg, cls="SEIconButtonClass")


def graph_type_label(dlg: int) -> str:
    hits = visible_children(dlg, cls="Static", cid=1523)
    return _text(hits[0]) if hits else ""


def select_graph_type(dlg: int, desired_label: str) -> None:
    """Click graph-type thumbnails until the visible label matches."""
    seen: dict[str, int] = {}
    for icon in dialog_icons(dlg):
        click_center(icon)
        time.sleep(0.25)
        label = graph_type_label(dlg)
        seen.setdefault(label, icon)
        if label == desired_label:
            return
    raise ValueError(f"No graph type {desired_label!r}; visible labels: {sorted(seen)}")


def list_graph_types(dlg: int) -> list[str]:
    labels: list[str] = []
    for icon in dialog_icons(dlg):
        click_center(icon)
        time.sleep(0.2)
        label = graph_type_label(dlg)
        if label not in labels:
            labels.append(label)
    return labels


def set_plot(dlg: int, option: str | None) -> None:
    combo = find_visible(dlg, "ComboBox", 1809)
    if combo is None:
        raise RuntimeError("Plot combo not found")
    items = combo_items(combo)
    if option:
        combo_select_by_text(combo, option)
    else:
        # Do not change the default; just verify it exists.
        if combo_selected(combo) < 0:
            raise RuntimeError("No plot option selected")
    time.sleep(0.2)


def make_graph(
    project: str | Path,
    *,
    family: str | None = None,
    graph_type: str,
    plot: str | None = None,
    combo_choices: dict[int, str] | None = None,
    button_choices: list[str] | None = None,
    save: bool = True,
    timeout: float = 30.0,
) -> dict[str, Any]:
    """Open `project`, create one graph from its first data table, and save."""
    project = str(project)
    proc = launch(project)
    try:
        main = wait_for(lambda: find_main(proc.pid), timeout=timeout)
        # Give Prism a moment to finish loading the project.
        time.sleep(2.0)
        _handle_recovery_dialog(proc.pid)
        post_command(main, cmd("go data"))
        time.sleep(0.5)
        post_command(main, cmd("new graph"))
        dlg = wait_for(lambda: find_dialog(proc.pid, "Create New Graph"), timeout=timeout)
        time.sleep(0.5)
        if family:
            combo = wait_for_combo(dlg, 1453)
            combo_select_by_text(combo, family)
            time.sleep(0.5)
        labels = list_graph_types(dlg)
        select_graph_type(dlg, graph_type)
        time.sleep(0.3)
        if plot:
            set_plot(dlg, plot)
        for cid, text in (combo_choices or {}).items():
            combo = wait_for_combo(dlg, int(cid))
            combo_select_by_text(combo, text)
            time.sleep(0.25)
        for label in button_choices or []:
            _click_button_by_text(dlg, label)
            time.sleep(0.15)
        ok = find_visible(dlg, "Button", 1)
        if ok is None:
            raise RuntimeError("OK button not found")
        click_center(ok)
        end = time.time() + timeout
        while time.time() < end:
            if find_dialog(proc.pid, "Create New Graph") is None:
                break
            time.sleep(0.25)
        time.sleep(1.0)
        if save:
            before = os.path.getmtime(project)
            post_command(main, cmd("save"))
            end = time.time() + timeout
            while time.time() < end:
                if os.path.getmtime(project) > before:
                    break
                time.sleep(0.25)
            else:
                raise RuntimeError("Project was not saved within timeout")
            time.sleep(0.6)
            post_command(main, cmd("exit"))
            try:
                proc.wait(timeout=8)
            except subprocess.TimeoutExpired:
                pass
        return {"labels": labels, "selected": graph_type, "plot": plot}
    finally:
        if proc.poll() is None:
            try:
                proc.kill()
                proc.wait(timeout=5)
            except Exception:
                pass


def _handle_recovery_dialog(pid: int) -> bool:
    """Dismiss Prism's 'which version of the file' crash-recovery prompt."""
    for h in _enum_top():
        if _pid(h) != pid or _class(h) != "#32770" or _text(h) != "GraphPad Prism":
            continue
        texts = [_text(c) for c in _children(h) if _visible(c)]
        if any("Which version of the file" in t for t in texts):
            for c in _children(h):
                if _visible(c) and _class(c) == "Button" and _text(c).startswith("Manually saved"):
                    click_center(c)
                    break
            time.sleep(0.2)
            for c in _children(h):
                if _visible(c) and _class(c) == "Button" and _id(c) == 1:
                    click_center(c)
                    break
            time.sleep(1.0)
            return True
    return False


def _normalize_button_text(text: str) -> str:
    return text.replace("&", "").strip().lower()


def _click_button_by_text(dlg: int, label: str) -> None:
    target = _normalize_button_text(label)
    for h in visible_children(dlg, cls="Button"):
        if _normalize_button_text(_text(h)) == target:
            click_center(h)
            return
    available = [
        _text(h)
        for h in visible_children(dlg, cls="Button")
        if _text(h)
    ]
    raise ValueError(f"Button {label!r} not found; available buttons: {available}")


# ---------------------------------------------------------------------------
# Session helpers
#
# Command IDs below are Prism 10.1 menu resource IDs.  They are the same IDs
# Prism itself puts in WM_COMMAND when a person clicks the corresponding menu
# item.  All helpers keep Prism hidden; dialogs are driven with window messages
# so no visible window is ever created.

_CMD_KEYS = {
    "CMD_GO_DATA": "go data", "CMD_GO_RESULTS": "go results", "CMD_GO_GRAPH": "go graph", "CMD_NEW_ANALYSIS": "new analysis",
    "CMD_NEW_GRAPH": "new graph", "CMD_NEW_LAYOUT": "new layout", "CMD_SAVE": "save", "CMD_EXIT": "exit",
    "CMD_FORMAT_GRAPH": "format graph", "CMD_CHANGE_GRAPH_TYPE": "change graph type", "CMD_FORMAT_AXES": "format axes",
    "CMD_EXPORT": "export",
}


def cmd(key: str) -> int:
    """Menu command id by name, looked up in the installed Prism (prism_menu)."""
    import prism_menu

    return prism_menu.cmd(key)


def __getattr__(name: str) -> int:
    # Resolve CMD_* against the installed Prism menus.
    if name in _CMD_KEYS:
        return cmd(_CMD_KEYS[name])
    raise AttributeError(name)


def norm_label(text: object) -> str:
    """Case/punctuation-insensitive label key ("Points && line" == "points & line")."""
    value = str(text).replace("\xa0", " ").replace("&&", "&").lower()
    return re.sub(r"[^a-z0-9]+", "", value)


def wait_until(predicate: Callable[[], Any], timeout: float = 15.0, interval: float = 0.2) -> Any:
    end = time.time() + timeout
    while time.time() < end:
        try:
            value = predicate()
        except Exception:
            value = None
        if value:
            return value
        time.sleep(interval)
    return None


def visible_dialogs(pid: int, *, title: str | None = None, title_prefix: str | None = None) -> list[int]:
    out: list[int] = []
    for h in _enum_top():
        if _pid(h) != pid or not _visible(h) or _class(h) != "#32770":
            continue
        text = _text(h)
        if title is not None and text != title:
            continue
        if title_prefix is not None and not text.startswith(title_prefix):
            continue
        out.append(h)
    return out


_TASK_TEXTS: dict[int, str] = {}


def _task_dialog_text(hwnd: int) -> str:
    """Text of a Windows task dialog, which has no text controls: read through UI Automation."""
    if hwnd not in _TASK_TEXTS:
        script = (
            "[Console]::OutputEncoding=[Text.Encoding]::UTF8;"
            "Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes;"
            f"$e=[Windows.Automation.AutomationElement]::FromHandle([IntPtr]{int(hwnd)});"
            "$e.FindAll('Descendants',[Windows.Automation.Condition]::TrueCondition)|"
            "?{$_.Current.ControlType.ProgrammaticName -eq 'ControlType.Text'}|%{$_.Current.Name}"
        )
        try:
            _code, out, _err = prism_desktop.run(
                ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script], 20
            )
            _TASK_TEXTS[hwnd] = out.decode("utf-8", "replace").strip().replace("\r\n", "\n")
        except (OSError, subprocess.SubprocessError):
            return ""
    return _TASK_TEXTS[hwnd]


def move_dialogs_away(pid: int) -> list[int]:
    """Move the visible dialogs of a process off the screen; returns them."""
    found = []
    for h in _enum_top():
        if _pid(h) != pid or not _visible(h) or not (_class(h) == "#32770" or _class(h).startswith("HwndWrapper")):
            continue
        found.append(h)
        left, top, _right, _bottom = _rect(h)
        if left > -30000 and top > -30000:
            user32.SetWindowPos(h, None, -32000, -32000, 0, 0, 0x0011)  # no size, no z-order, not activated
    return found


def dialog_message_text(hwnd: int) -> str:
    parts: list[str] = []
    for c in _children(hwnd):
        if _visible(c) and _class(c) in ("Static", "SysLink"):
            text = re.sub(r"</?a\b[^>]*>", "", _text(c), flags=re.I).strip()
            if text:
                parts.append(text)
    if not parts and any(_class(c) == "DirectUIHWND" for c in _children(hwnd)):
        return _task_dialog_text(hwnd)
    return "\n".join(parts)


def dialog_summary(hwnd: int) -> dict[str, Any]:
    return {
        "hwnd": int(hwnd),
        "title": _text(hwnd),
        "text": dialog_message_text(hwnd)[:1500],
        "buttons": [
            _text(c)
            for c in _children(hwnd)
            if _visible(c) and _class(c) == "Button" and _text(c)
        ],
    }


def _click_message_ok(hwnd: int) -> bool:
    """Press OK or Yes, by number: the captions depend on the Windows language."""
    buttons = {_id(c): c for c in visible_children(hwnd, cls="Button")}
    button = next((buttons[i] for i in (1, 6, 2) if i in buttons), None)
    if button is None:
        return False
    click_center(button)
    return True


def _drop_own_recovery_copies() -> None:
    """Remove what Prism kept to recover our marked working copies after a crash.

    Prism notes the path of the document in every such folder.  Folders of any
    other document, or without a readable note, are left alone.
    """
    base = Path(os.environ.get("APPDATA", "")) / "GraphPad Software" / "Prism"
    for note in base.glob("*/Data/PRISM.*.bak/backup_info.json"):
        try:
            path = str(json.loads(note.read_text(encoding="utf-8-sig")).get("path", ""))
        except (OSError, ValueError):
            continue
        if _OWN_MARK.search(Path(path).name):
            shutil.rmtree(note.parent, ignore_errors=True)


def _is_prefs_warning(hwnd: int) -> bool:
    if _text(hwnd).strip().lower() not in {"graphpad prism", "prism"}:
        return False
    body = dialog_message_text(hwnd).lower()
    return "preferences file" in body or "prism10.cfg" in body


def _is_temp_folder_prompt(hwnd: int) -> bool:
    """"This file was opened from a temporary folder": Cancel / Save As... / Save."""
    labels = {_normalize_button_text(_text(b)) for b in visible_children(hwnd, cls="Button")}
    return {"save", "save as...", "cancel"} <= labels


def _is_welcome(hwnd: int) -> bool:
    """Prism's start screen.  It may appear many seconds after the main window."""
    title = _text(hwnd).lower()
    return title.startswith("welcome") or ("welcome" in title and "prism" in title)


def _close_welcome(hwnd: int) -> None:
    cancel = find_visible(hwnd, "Button", 2)
    if cancel is not None:
        click_center(cancel)
    else:
        click_button_label(hwnd, "Cancel")


def click_button_label(hwnd: int, label: str) -> None:
    """Click a button whose caption (ignoring & accelerators) matches label."""
    wanted = _normalize_button_text(label)
    for c in visible_children(hwnd, cls="Button"):
        if _normalize_button_text(_text(c)) == wanted:
            click_center(c)
            return
    available = [_text(c) for c in visible_children(hwnd, cls="Button") if _text(c)]
    raise ValueError(f"Button {label!r} not found in {_text(hwnd)!r}; buttons: {available}")


def click_button_id(hwnd: int, cid: int) -> None:
    button = find_visible(hwnd, "Button", cid)
    if button is None:
        raise ValueError(f"Button id {cid} not found in dialog {_text(hwnd)!r}")
    click_center(button)


def combo_select_matching(hwnd: int, text: str) -> str:
    """Select a combo item by normalized label (unique substring accepted)."""
    items: list[str] = []
    for _ in range(25):
        items = combo_items(hwnd)
        if items:
            break
        time.sleep(0.2)
    if not items:
        raise ValueError("Combo box is empty")
    wanted = norm_label(text)
    index = next((i for i, item in enumerate(items) if norm_label(item) == wanted), None)
    if index is None:
        partial = [i for i, item in enumerate(items) if wanted and (wanted in norm_label(item) or norm_label(item) in wanted)]
        if len(partial) == 1:
            index = partial[0]
    if index is None:
        raise ValueError(f"Combo has no item matching {text!r}; items={items}")
    user32.SendMessageW(hwnd, CB_SETCURSEL, index, 0)
    parent = user32.GetParent(hwnd)
    user32.SendMessageW(parent, WM_COMMAND, (CBN_SELCHANGE << 16) | (_id(hwnd) & 0xFFFF), hwnd)
    return items[index]


def select_graph_type_matching(dlg: int, target: str) -> str:
    """Click graph-type thumbnails until the visible label matches target."""
    icons = dialog_icons(dlg)
    seen: dict[str, int] = {}
    for icon in icons:
        click_center(icon)
        time.sleep(0.22)
        label = graph_type_label(dlg)
        if label:
            seen.setdefault(label, icon)
        if norm_label(label) == norm_label(target):
            return label
    raise ValueError(f"No graph type {target!r}; visible labels: {sorted(seen)}")


def open_create_graph_dialog(app: "PrismApp", timeout: float = 25.0) -> int:
    app.command(cmd("go data"), 0.45)
    app.command(cmd("new graph"), 0.45)
    dlg = app.wait_dialog(title_prefix="Create New Graph", timeout=timeout)
    time.sleep(0.45)
    return dlg


class _PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wt.DWORD),
        ("cntUsage", wt.DWORD),
        ("th32ProcessID", wt.DWORD),
        ("th32DefaultHeapID", ctypes.c_void_p),
        ("th32ModuleID", wt.DWORD),
        ("cntThreads", wt.DWORD),
        ("th32ParentProcessID", wt.DWORD),
        ("pcPriClassBase", wt.LONG),
        ("dwFlags", wt.DWORD),
        ("szExeFile", wt.WCHAR * 260),
    ]


def prism_processes() -> list[dict[str, Any]]:
    """Return running Prism instances using a Toolhelp process snapshot."""
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateToolhelp32Snapshot.argtypes = [wt.DWORD, wt.DWORD]
    k32.CreateToolhelp32Snapshot.restype = wt.HANDLE
    k32.Process32FirstW.argtypes = [wt.HANDLE, ctypes.POINTER(_PROCESSENTRY32W)]
    k32.Process32FirstW.restype = wt.BOOL
    k32.Process32NextW.argtypes = [wt.HANDLE, ctypes.POINTER(_PROCESSENTRY32W)]
    k32.Process32NextW.restype = wt.BOOL
    k32.CloseHandle.argtypes = [wt.HANDLE]
    snap = k32.CreateToolhelp32Snapshot(0x00000002, 0)
    if not snap or snap == wt.HANDLE(-1).value:
        return []
    found: list[dict[str, Any]] = []
    try:
        entry = _PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(_PROCESSENTRY32W)
        if k32.Process32FirstW(snap, ctypes.byref(entry)):
            while True:
                name = str(entry.szExeFile)
                lower = name.lower()
                if lower.startswith("prism") and lower.endswith(".exe") and "update" not in lower:
                    found.append({"pid": int(entry.th32ProcessID), "name": name})
                if not k32.Process32NextW(snap, ctypes.byref(entry)):
                    break
    finally:
        k32.CloseHandle(snap)
    return found


_CHECKER_SCRIPT = """
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding $false
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes
$A = [System.Windows.Automation.AutomationElement]
$T = [System.Windows.Automation.TreeScope]::Descendants
$w = $A::FromHandle([IntPtr]%d)
$row = New-Object System.Windows.Automation.PropertyCondition $A::ControlTypeProperty, ([System.Windows.Automation.ControlType]::DataItem)
$txt = New-Object System.Windows.Automation.PropertyCondition $A::ControlTypeProperty, ([System.Windows.Automation.ControlType]::Text)
foreach ($r in $w.FindAll($T, $row)) { foreach ($line in $r.FindAll($T, $txt)) { [Console]::WriteLine($line.Current.Name) } }
$id = New-Object System.Windows.Automation.PropertyCondition $A::AutomationIdProperty, '_additionalButton'
$b = $w.FindFirst($T, $id)
$b.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern).Invoke()
"""


def _accept_compatibility(hwnd: int) -> list[str]:
    """Press "Save in Old Prism (.pzfx) Format"; returns the listed limitations.

    This one window is not made of ordinary controls, so it is read and
    answered through Windows' accessibility interface.
    """
    code = base64.b64encode((_CHECKER_SCRIPT % hwnd).encode("utf-16-le")).decode("ascii")
    failed, out, err = prism_desktop.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-EncodedCommand", code], 40
    )
    if failed:
        raise RuntimeError("Prism's Compatibility Checker could not be answered: " + err.decode("utf-8", "replace")[-400:])
    return [line.strip() for line in out.decode("utf-8", "replace").splitlines() if line.strip()]


#: Working copies carry this mark, so that a copy Prism recovers after a crash
#: can be told from the user's own documents and dropped without asking.
_OWN_MARK = re.compile(r"~pz[0-9a-f]{8}\.pz", re.I)


class PrismApp:
    """A hidden Prism project window, plus dialog helpers.

    Prism works on a marked copy beside the project; ``save`` copies it back.

    Prism is effectively single-instance.  If any Prism process is already
    running, launching with a project forwards that project into the existing
    process as a new top-level window and the launched process exits.  We
    therefore identify *our* window by the project filename (new window only)
    and never kill a process we do not own.  The whole session holds the
    cross-process Prism lock.
    """

    def __init__(
        self,
        project: str | Path,
        *,
        timeout: float = 40.0,
        load_timeout: float = 25.0,
        wait_existing_timeout: float = 8.0,
    ) -> None:
        self.target = Path(project).resolve()
        self.project = str(self.target.with_name(f"{self.target.stem}~pz{uuid.uuid4().hex[:8]}{self.target.suffix}"))
        self.project_name = Path(self.project).name.lower()
        self.timeout = timeout
        self.load_timeout = load_timeout
        self.wait_existing_timeout = wait_existing_timeout
        self.proc: prism_desktop.Process | None = None
        self.main: int | None = None
        self.pid: int | None = None
        self.spawned_pid: int | None = None
        self.owned = False
        self.dismissed_messages: list[dict[str, Any]] = []
        #: what Prism said would be limited in a .pzfx file when saving
        self.compatibility_notes: list[str] = []
        self._lock_cm: Any = None
        self._finished = False
        self._welcome_closed = False
        self.foreign_documents: list[str] = []
        self._watcher: threading.Thread | None = None
        self._watcher_stop = threading.Event()

    # -- hidden-dialog watcher -------------------------------------------
    # Prism's modal dialogs (Welcome, File Open, Create New Graph, Analyze
    # Data, Parameters, Format Graph, ...) are separate top-level windows and
    # are painted even when the main IPMainClass10 window is SW_HIDE.  The
    # private desktop keeps them out of sight.  The watcher, which moves every
    # dialog of our Prism process off-screen as soon as it appears, remains
    # for systems that refuse that desktop.  All our interaction
    # is message-based, so an off-screen dialog remains fully drivable.
    def _watch_dialogs(self) -> None:
        prism_desktop.enter_thread()
        while not self._watcher_stop.is_set():
            try:
                pid = self.pid
                if pid:
                    move_dialogs_away(pid)
            except Exception:
                pass
            time.sleep(0.03)

    def _start_watcher(self) -> None:
        self._watcher_stop.clear()
        self._watcher = threading.Thread(
            target=self._watch_dialogs, name="prism-hidden-dialog-watch", daemon=True
        )
        self._watcher.start()

    def _stop_watcher(self) -> None:
        self._watcher_stop.set()
        watcher = self._watcher
        self._watcher = None
        if watcher is not None:
            try:
                watcher.join(timeout=1.0)
            except Exception:
                pass

    # -- window discovery -------------------------------------------------
    @staticmethod
    def _main_windows() -> list[int]:
        return [h for h in _enum_top() if _class(h) == "IPMainClass10"]

    def _matches_project(self, hwnd: int) -> bool:
        title = _text(hwnd).lower()
        name = self.project_name
        if not title.startswith(name):
            return False
        rest = title[len(name):]
        return not rest or rest[0] in {":", " ", "-"}

    def _window_for_project(self, existing: set[int]) -> int | None:
        fresh = [h for h in self._main_windows() if h not in existing and self._matches_project(h)]
        if fresh:
            return fresh[0]
        return None

    def _note_foreign_documents(self) -> None:
        """Remember documents Prism recovered itself: they may be the user's."""
        self.foreign_documents = []
        for h in self._main_windows():
            if _pid(h) != self.pid or int(h) == self.main:
                continue
            title = _text(h)
            if title and not _OWN_MARK.search(title) and not re.match(r"(?i)project\s*\d* - graphpad prism", title):
                self.foreign_documents.append(title.split(" - GraphPad Prism")[0])

    def _dismiss_welcome(self, timeout: float = 8.0) -> bool:
        end = time.time() + timeout
        while time.time() < end:
            self.handle_messages()
            if self._welcome_closed:
                return True
            time.sleep(0.2)
        return False

    def _open_project(self, timeout: float = 30.0) -> None:
        """File > Open, fill the file-name edit (id 1148) and click Open."""
        # After a crash Prism reopens recovered documents by itself, possibly
        # under the same file name.  Those windows are not the project we open.
        recovered = {int(h) for h in self._main_windows() if _pid(h) == self.pid and self._matches_project(h)}
        self.command(cmd("open"), 0.3)
        fd = None
        end = time.time() + timeout
        while time.time() < end:
            self.handle_messages()
            for h in self.dialogs():
                if _is_prefs_warning(h):
                    continue
                if find_visible(h, "Edit", 1148) is not None:
                    fd = h
                    break
            if fd is not None:
                break
            time.sleep(0.2)
        if fd is None:
            raise TimeoutError(
                "Prism's Open dialog did not appear. Visible dialogs: "
                f"{[dialog_summary(h) for h in self.dialogs()]}"
            )
        # The shell dialog clears the file name while it is still loading its
        # folder view, so fill it in again whenever the dialog is still open.
        buf = ctypes.create_unicode_buffer(self.project)
        next_try = 0.0
        end = time.time() + timeout
        while time.time() < end:
            self.handle_messages()
            if user32.IsWindow(fd) and _visible(fd):
                if time.time() >= next_try:
                    edit = find_visible(fd, "Edit", 1148)
                    open_button = find_visible(fd, "Button", 1)
                    if edit is not None and open_button is not None:
                        user32.SendMessageW(edit, WM_SETTEXT, 0, ctypes.cast(buf, ctypes.c_void_p).value)
                        time.sleep(0.25)
                        if _edit_text(edit) == self.project:
                            click_center(open_button)
                    next_try = time.time() + 2.0
                time.sleep(0.2)
                continue
            for h in self._main_windows():
                if _pid(h) == self.pid and int(h) not in recovered and self._matches_project(h):
                    self.main = int(h)
                    self._note_foreign_documents()
                    # Allow the first sheet to load. Prism 10.1.2 omits the sheet name from the window title.
                    time.sleep(0.4)
                    return
            unknown = self.unknown_dialogs()
            if unknown:
                raise RuntimeError(
                    f"Prism showed a dialog while opening {self.project_name}: {unknown}"
                )
            time.sleep(0.2)
        if recovered:
            raise RuntimeError(
                f"Prism still holds an unsaved, crash-recovered version of {self.project_name}. "
                "Open Prism, save or discard that document, close Prism and try again."
            )
        raise TimeoutError(
            f"Prism did not open {self.project_name} within {timeout:g}s. "
            f"Visible dialogs: {[dialog_summary(h) for h in self.dialogs()]}"
        )

    def start(self) -> "PrismApp":
        from prism_lock import prism_lock

        self._lock_cm = prism_lock()
        self._lock_cm.__enter__()
        ok = False
        try:
            shutil.copyfile(self.target, self.project)
            # Launch Prism *without* a file argument.  Passing a file path while
            # another Prism instance is running only forwards the file into
            # that instance, where our WM_COMMAND automation could fight with
            # the user's other project windows.  Starting the program itself
            # creates an independent instance (Prism supports two); we then
            # open the project through Prism's own Open dialog.
            # Prism 10 on this machine does NOT start a second instance: a
            # launch while any Prism is running injects its welcome dialog into
            # the existing process (even with no file argument).  Require that
            # no Prism is running so we always own a clean hidden instance.
            import prism_warm

            kept = prism_warm.take()
            if kept is not None:  # the Prism kept open after the last call, with no document
                self.proc, self.main = kept
                self.spawned_pid = self.pid = int(self.proc.pid)
                self.owned = True
                self._start_watcher()
                self._open_project(timeout=self.load_timeout + 10.0)
                self.handle_messages()
                ok = True
                return self
            wait_end = time.time() + self.wait_existing_timeout
            while True:
                running = [p for p in prism_processes() if p["pid"] not in prism_warm.kept_pids()]
                if not running:
                    break
                if time.time() >= wait_end:
                    detail = ", ".join(f"{p['name']} (pid {p['pid']})" for p in running)
                    raise RuntimeError(
                        "Prism is already running: "
                        f"{detail}. Close all Prism windows (or wait for the other "
                        "Prism operation to finish) and retry; Prism 10 does not run "
                        "an independent second instance here."
                    )
                time.sleep(0.25)
            _drop_own_recovery_copies()
            self.proc = launch(None)
            self.spawned_pid = int(self.proc.pid)
            self.pid = self.spawned_pid
            self._start_watcher()
            end = time.time() + self.timeout
            while time.time() < end:
                mains = [h for h in self._main_windows() if _pid(h) == self.pid]
                if mains:
                    self.main = int(mains[0])
                    break
                if self.proc.poll() is not None:
                    break
                time.sleep(0.2)
            if self.main is None:
                raise RuntimeError(
                    "Prism did not start an independent hidden instance. Close any extra "
                    "Prism windows (Prism allows at most two instances) and retry."
                )
            self.owned = True
            try:
                user32.ShowWindow(self.main, 0)  # SW_HIDE
            except Exception:
                pass
            self._dismiss_welcome(timeout=8.0)
            self._open_project(timeout=self.load_timeout + 10.0)
            self.handle_messages()
            ok = True
            return self
        finally:
            if not ok:
                self._force_cleanup()
                self._release_lock()

    def __enter__(self) -> "PrismApp":
        return self.start()

    def __exit__(self, exc_type, exc, tb) -> None:
        if not self._finished:
            self.close(keep=exc_type is None)

    def alive(self) -> bool:
        return bool(self.main is not None and user32.IsWindow(self.main))

    def command(self, cmd: int, wait: float = 0.4) -> None:
        if self.main is None:
            raise RuntimeError("Prism main window is not available")
        post_command(self.main, cmd)
        if wait:
            time.sleep(wait)

    def dialogs(self, *, prefix: str | None = None) -> list[int]:
        if self.pid is None:
            return []
        return visible_dialogs(self.pid, title_prefix=prefix)

    def wait_dialog(self, *, title: str | None = None, title_prefix: str | None = None, timeout: float = 20.0) -> int:
        end = time.time() + timeout
        while time.time() < end:
            self.handle_messages()
            hits = self.dialogs(prefix=title_prefix)
            for h in hits:
                if title is not None and _text(h) != title:
                    continue
                return h
            time.sleep(0.2)
        raise TimeoutError(
            f"Dialog {title or title_prefix!r} did not appear within {timeout:g}s; "
            f"visible dialogs: {[dialog_summary(h) for h in self.dialogs()]}"
        )

    def handle_messages(self) -> list[dict[str, Any]]:
        """Dismiss Prism's non-fatal preference-file warning(s), record them."""
        dismissed: list[dict[str, Any]] = []
        if self.pid is None:
            return dismissed
        for h in list(self.dialogs()):
            if _is_prefs_warning(h):
                summary = dialog_summary(h)
                if _click_message_ok(h):
                    summary["dismissed"] = True
                    dismissed.append(summary)
                    self.dismissed_messages.append(summary)
                    time.sleep(0.25)
            elif _is_welcome(h):
                _close_welcome(h)
                self._welcome_closed = True
                time.sleep(0.4)
        return dismissed

    def wait_dialog_gone(self, hwnd: int, timeout: float = 15.0) -> None:
        end = time.time() + timeout
        while time.time() < end:
            self.handle_messages()
            if not user32.IsWindow(hwnd) or not _visible(hwnd):
                return
            time.sleep(0.2)
        raise TimeoutError(f"Dialog {_text(hwnd)!r} did not close within {timeout:g}s")

    def unknown_dialogs(self) -> list[dict[str, Any]]:
        return [dialog_summary(h) for h in self.dialogs() if not _is_prefs_warning(h) and not _is_welcome(h)]

    def save(self, timeout: float = 30.0) -> bool:
        """Send File > Save and wait until Prism writes the project file."""
        if self.main is None:
            raise RuntimeError("Prism main window is not available")
        path = Path(self.project)
        before = path.stat().st_mtime_ns if path.exists() else 0
        post_command(self.main, cmd("save"))
        end = time.time() + timeout
        while time.time() < end:
            self.handle_messages()
            for h in _enum_top():
                if _pid(h) == self.pid and _visible(h) and _class(h).startswith("HwndWrapper") and "Compatibility" in _text(h):
                    self.compatibility_notes += _accept_compatibility(h)
                    end = time.time() + timeout
            if path.exists():
                if path.stat().st_mtime_ns != before:
                    time.sleep(0.45)
                    shutil.copyfile(path, self.target)
                    return True
            for h in self.dialogs():
                if _is_temp_folder_prompt(h):
                    click_button_label(h, "Save")
                    time.sleep(0.4)
            unknown = [d for d in self.unknown_dialogs() if not _is_temp_folder_prompt(d["hwnd"])]
            if unknown:
                raise RuntimeError(f"Prism needs attention while saving: {unknown}")
            time.sleep(0.2)
        raise TimeoutError(f"Prism did not save {path} within {timeout:g}s")

    def _cancel_dialogs(self) -> None:
        """An open dialog blocks Prism's Exit, so cancel what is still open."""
        for _ in range(4):
            open_dialogs = self.dialogs()
            if not open_dialogs:
                return
            for h in reversed(open_dialogs):
                user32.PostMessageW(h, 0x0111, 2, 0)  # WM_COMMAND, IDCANCEL
            time.sleep(0.3)

    def _decline_save_prompt(self) -> bool:
        """If Prism asks whether to save on close, choose not to save.

        "Discard All" is never chosen while Prism holds documents that we did
        not open (crash-recovered work that may be the user's).
        """
        for h in self.dialogs():
            if _is_prefs_warning(h):
                continue
            # Windows' own message boxes are in the language of Windows, so go
            # by the number of the No button (7) and by our file name.
            no = find_visible(h, "Button", 7)
            if no is not None and _OWN_MARK.search(dialog_message_text(h)):
                click_center(no)
                time.sleep(0.25)
                return True
            for c in visible_children(h, cls="Button"):
                label = _normalize_button_text(_text(c)).replace("\u2019", "'")
                whole_app = label.startswith("don't save.")
                if label in {"no", "don't save", "不保存", "否"} or whole_app:
                    if whole_app and self.foreign_documents:
                        return False
                    click_center(c)
                    time.sleep(0.25)
                    return True
        return False

    def _close_our_window(self, timeout: float = 10.0, keep: bool = False) -> None:
        hwnd = self.main
        if hwnd is None or not user32.IsWindow(hwnd):
            return
        self._cancel_dialogs()
        # With foreign recovered documents present, close only our document and
        # then end the process: Prism offers those documents again next time.
        only_ours = not self.foreign_documents
        if keep and self.owned and only_ours and self.proc is not None and self._keep_open(hwnd, timeout):
            return
        post_command(hwnd, cmd("exit") if self.owned and only_ours else cmd("close"))
        end = time.time() + timeout
        while time.time() < end:
            self.handle_messages()
            self._decline_save_prompt()
            if self.owned and only_ours:
                if self.proc is None or self.proc.poll() is not None:
                    return
            elif not user32.IsWindow(hwnd) or not self._matches_project(hwnd):
                break
            time.sleep(0.1)
        if self.owned and self.proc is not None and self.proc.poll() is None:
            try:
                self.proc.kill()
                self.proc.wait(timeout=5)
            except Exception:
                pass

    def _keep_open(self, hwnd: int, timeout: float) -> bool:
        """Close only our document and leave Prism open for the next call (prism_warm). False: exit as usual."""
        import prism_warm

        if prism_warm.idle_seconds <= 0:
            return False
        post_command(hwnd, cmd("close"))
        end = time.time() + timeout
        while time.time() < end:
            self.handle_messages()
            self._decline_save_prompt()
            if not user32.IsWindow(hwnd) or not self._matches_project(hwnd):
                break
            time.sleep(0.1)
        else:
            return False
        if prism_warm.keep(self.proc):
            return True
        prism_warm._end(self.proc)
        return True

    def _force_cleanup(self) -> None:
        """Best-effort cleanup that never kills a process we do not own."""
        try:
            if self.main is not None and user32.IsWindow(self.main):
                if self.owned and self.proc is not None and self.proc.poll() is None:
                    self.proc.kill()
                else:
                    # forwarded project window: close only our window; do not kill
                    post_command(self.main, cmd("close"))
                    time.sleep(0.3)
            elif self.owned and self.proc is not None and self.proc.poll() is None:
                self.proc.kill()
        except Exception:
            pass

    def _release_lock(self) -> None:
        self._stop_watcher()
        for _ in range(10):  # Prism may hold the file a moment longer
            try:
                Path(self.project).unlink(missing_ok=True)
                break
            except OSError:
                time.sleep(0.2)
        if self._lock_cm is not None:
            cm = self._lock_cm
            self._lock_cm = None
            try:
                cm.__exit__(None, None, None)
            except Exception:
                pass

    def close(self, *, save: bool = False, timeout: float = 10.0, keep: bool = True) -> None:
        """Optionally save, close our project window, release the lock.

        keep: leave Prism open without a document when prism_warm is on (never after a failure).
        """
        if self._finished:
            return
        try:
            if self.main is not None and user32.IsWindow(self.main):
                if save:
                    self.save()
                self._close_our_window(timeout=timeout, keep=keep)
        finally:
            self._finished = True
            self._release_lock()

    def kill(self) -> None:
        if self._finished:
            return
        try:
            self._force_cleanup()
        finally:
            self._finished = True
            self._release_lock()


if __name__ == "__main__":
    import argparse

    p = argparse.ArgumentParser()
    p.add_argument("project")
    p.add_argument("--family")
    p.add_argument("--list-types", action="store_true")
    p.add_argument("--graph-type")
    p.add_argument("--plot")
    args = p.parse_args()
    if args.list_types:
        proc = launch(args.project)
        try:
            main = wait_for(lambda: find_main(proc.pid))
            time.sleep(2)
            _handle_recovery_dialog(proc.pid)
            post_command(main, cmd("go data"))
            time.sleep(0.5)
            post_command(main, cmd("new graph"))
            dlg = wait_for(lambda: find_dialog(proc.pid, "Create New Graph"))
            time.sleep(0.5)
            if args.family:
                combo = wait_for_combo(dlg, 1453)
                combo_select_by_text(combo, args.family)
                time.sleep(0.5)
            print("Graph types:", list_graph_types(dlg))
            if args.plot:
                select_graph_type(dlg, args.plot)
                for cid in (1983, 1809):
                    try:
                        combo = wait_for_combo(dlg, cid, timeout=4)
                    except TimeoutError:
                        combo = None
                    if combo:
                        for _ in range(10):
                            items = combo_items(combo)
                            if items:
                                break
                            time.sleep(0.2)
                        print(f"Combo {cid}:", items, "selected", combo_selected(combo))
            cancel = find_visible(dlg, "Button", 2)
            if cancel:
                click_center(cancel)
        finally:
            time.sleep(0.2)
            proc.kill()
    else:
        print(make_graph(args.project, family=args.family, graph_type=args.graph_type, plot=args.plot))
