"""Use any of Prism's own menu commands and dialogs on a project, hidden.

describe_dialog() reports the real menu, or every control of a dialog with a
stable key.  edit_dialog() runs commands, sets controls by those keys, reads
each one back, saves a copy of the project and exports it.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import re
import shutil
import struct
import tempfile
import time
from pathlib import Path
from typing import Any, Sequence

import graphpad_bridge as gb
import prism_analysis as pa
import prism_project as pp
import prism_ui as ui


class DialogError(RuntimeError):
    """A menu command, dialog or control could not be used as asked."""


SECTIONS = {"data": 619, "results": 620, "graph": 621, "layout": 622, "info": 623}  # Prism 10.1.2; see section_id
CMD_SHEET = 10400  # Prism 10.1.2; see sheet_base


def section_id(key: str) -> int:
    return ui.cmd(f"go {key}")


def sheet_base() -> int:
    """Command of the first sheet in View > Go to Sheet; sheet n is this + n - 1."""
    return ui.cmd("first sheet")

# Commands the menus show only in certain states, by their usual names.
COMMANDS = {
    "format graph": 611, "format axes": 637, "change graph type": 604, "new graph": 657, "new layout": 658,
    "new analysis": 656, "format data table": 3501, "number format": 383, "rename sheet": 613,
    "duplicate sheet": 660, "duplicate family": 661, "pairwise comparisons": 692, "reorder sheets": 609,
    "new data table": 20008, "embedded table": 617, "equalize graph sizes": 713,
}
# Printing, mail, cloud, license, other programs, opening or closing files and
# the user's global preferences are never reached through this tool.
_BLOCKED_TOP = {"file", "window", "help"}
_BLOCKED = re.compile(r"print|e-?mail|cloud|labarchives|powerpoint|word object|excel object|other objects|preferences|audio|equation", re.I)
_BLOCKED_IDS = {*range(100, 200), 627, 681, 682, 683, 212, 691, 3403, 3404, *range(750, 900)}

_U = ctypes.WinDLL("user32")
_U.GetMenu.argtypes = [wt.HWND]
_U.GetMenu.restype = ctypes.c_void_p
_U.GetSubMenu.argtypes = [ctypes.c_void_p, ctypes.c_int]
_U.GetSubMenu.restype = ctypes.c_void_p
_U.GetMenuItemCount.argtypes = [ctypes.c_void_p]
_U.GetMenuItemID.argtypes = [ctypes.c_void_p, ctypes.c_int]
_U.GetMenuItemID.restype = ctypes.c_uint
_U.GetMenuState.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_uint]
_U.GetMenuStringW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_wchar_p, ctypes.c_int, ctypes.c_uint]
_U.SendMessageW.argtypes = [wt.HWND, ctypes.c_uint, ctypes.c_size_t, ctypes.c_ssize_t]
_U.SendMessageW.restype = ctypes.c_ssize_t
_U.FindWindowExW.argtypes = [wt.HWND, wt.HWND, wt.LPCWSTR, wt.LPCWSTR]
_U.FindWindowExW.restype = wt.HWND
_U.IsWindowEnabled.argtypes = [wt.HWND]
_U.IsWindow.argtypes = [wt.HWND]

_WM_SETFOCUS, _WM_KILLFOCUS, _WM_CHAR, _WM_CLEAR, _EM_SETSEL = 0x07, 0x08, 0x102, 0x303, 0xB1
_LB_GETCOUNT, _LB_GETTEXT, _LB_GETTEXTLEN = 0x18B, 0x189, 0x18A
_LB_GETSEL, _LB_SETSEL, _LB_SETCURSEL, _LB_GETCURSEL = 0x187, 0x185, 0x186, 0x188


# ---------------------------------------------------------------------------
# menu


def _menu_rows(main: int, menu: int, path: tuple[str, ...] = ()) -> list[dict[str, Any]]:
    _U.SendMessageW(main, 0x117, menu, 0)  # WM_INITMENUPOPUP: let Prism update the items
    rows = []
    for i in range(max(0, _U.GetMenuItemCount(menu))):
        buf = ctypes.create_unicode_buffer(256)
        _U.GetMenuStringW(menu, i, buf, 256, 0x400)
        name = buf.value.replace("&", "").split("\t")[0].strip()
        if not name:
            continue
        sub = _U.GetSubMenu(menu, i)
        if sub:
            if not path and name.lower() in _BLOCKED_TOP or _BLOCKED.search(name):
                continue
            rows += _menu_rows(main, sub, (*path, name))
            continue
        cid = _U.GetMenuItemID(menu, i)
        if _BLOCKED.search(name) or cid in _BLOCKED_IDS:
            continue
        rows.append({"command": " > ".join((*path, name)), "id": cid, "enabled": not _U.GetMenuState(menu, i, 0x400) & 3})
    return rows


def menu_commands(app: ui.PrismApp) -> list[dict[str, Any]]:
    menu = _U.GetMenu(app.main)
    return _menu_rows(app.main, menu) if menu else []


def _clean(text: Any) -> str:
    return re.sub(r"[^a-z0-9%<>+\-]+", " ", str(text).lower().replace("&", "")).strip()


def command_id(app: ui.PrismApp, command: "str | int") -> int:
    if isinstance(command, int) or str(command).strip().isdigit():
        cid = int(command)
        if cid in _BLOCKED_IDS:
            raise DialogError(f"Command {cid} is not available through this tool (files, printing, web or other programs).")
        return cid
    wanted = _clean(str(command).replace(">", " "))
    last = _clean(str(command).split(">")[-1])
    for name in (wanted, last, last.removesuffix("s")):
        if name in COMMANDS:
            import prism_menu

            return ui.cmd(name) if name in prism_menu.COMMANDS else COMMANDS[name]
    rows = menu_commands(app)
    hits = [r for r in rows if _clean(r["command"].replace(">", " ")) == wanted]
    hits = hits or [r for r in rows if _clean(r["command"].split(" > ")[-1]) == wanted]
    if len({r["id"] for r in hits}) != 1:
        raise DialogError(
            f"{'No' if not hits else 'More than one'} menu command matches {command!r}. "
            f"Common ones: {sorted(COMMANDS)}. Call describe_dialog without 'command' for the full menu."
        )
    if not hits[0]["enabled"]:
        raise DialogError(f"Prism has {hits[0]['command']!r} disabled on this sheet.")
    return hits[0]["id"]


def go_to(app: ui.PrismApp, section: str, sheet: int) -> str:
    """Show sheet number `sheet` of a section and return its title."""
    key = str(section).strip().lower()
    key = {"graphs": "graph", "layouts": "layout", "table": "data"}.get(key, key)
    if key not in SECTIONS:
        raise DialogError(f"section must be one of {sorted(SECTIONS)}, got {section!r}.")
    app.command(section_id(key), 0.8)
    if not 1 <= int(sheet) <= 300:
        raise DialogError("sheet must be 1 or more.")
    top = _U.GetMenu(app.main)
    count = sum(
        1 for r in (_menu_rows(app.main, top) if top else []) if sheet_base() <= r["id"] < sheet_base() + 300
    )
    if count and sheet > count and count > 1:
        raise DialogError(f"The {key} section has {count} sheets, not {sheet}.")
    app.command(sheet_base() + int(sheet) - 1, 0.8)
    return pa._title_sheet(app)


# ---------------------------------------------------------------------------
# controls


def _all_controls(dlg: int) -> list[dict[str, Any]]:
    ox, oy, _, _ = ui._rect(dlg)
    raw = []
    for h in ui._children(dlg):
        if not ui._visible(h):
            continue
        l, t, r, b = ui._rect(h)
        cls = ui._class(h)
        raw.append({
            "h": h, "cls": cls, "id": ui._id(h), "x": l - ox, "y": t - oy, "w": r - l, "b": b - oy, "r": r - ox,
            "text": (ui._edit_text(h) if cls == "Edit" else ui._text(h)).strip(), "on": bool(_U.IsWindowEnabled(h)),
        })
    raw.sort(key=lambda d: (d["y"] // 8, d["x"]))
    labels = [d for d in raw if d["cls"] == "Static" and d["text"]]
    groups = [d for d in raw if "DELIMITER" in d["cls"] and d["text"]]
    groups += [d for d in raw if d["cls"] == "Button" and pa._button_kind(d["h"]) == "button" and d["b"] - d["y"] > 45 and d["text"]]
    group_ids = {id(g) for g in groups}
    out: list[dict[str, Any]] = []
    for d in raw:
        if d["cls"] == "Static" or id(d) in group_ids and d["cls"] == "Button":
            continue
        item: dict[str, Any] = {"h": d["h"], "id": d["id"], "enabled": d["on"], "y": d["y"]}
        label = d["text"]
        if d["cls"] == "Button":
            kind = pa._button_kind(d["h"])
            if not label:  # the check box drawn in front of a section heading
                head = next((g for g in groups if abs(g["y"] - d["y"]) <= 3 and "CHECK" in g["cls"]), None)
                if head is None:
                    continue
                label = head["text"]
            item["kind"] = {"check": "checkbox"}.get(kind, kind)
            if kind != "button":
                item["value"] = bool(pa._button_state(d["h"]))
        elif d["cls"] in ("ComboBox", "Edit", "ListBox", "SECOLBTN", "SESYMBTN", "SysListView32", "SysTreeView32"):
            mid = (d["y"] + d["b"]) / 2
            left = [s for s in labels if s["y"] - 6 <= mid <= s["b"] + 6 and s["x"] < d["x"] and s["r"] <= d["x"] + 25]
            above = [s for s in labels if 0 <= d["y"] - s["b"] <= 14 and s["x"] - 6 <= d["x"] <= s["r"]]
            near = max(left, key=lambda s: s["r"], default=None) or max(above, key=lambda s: s["b"], default=None)
            check = [c for c in raw if c["cls"] == "Button" and c["text"] and c["y"] - 6 <= mid <= c["b"] + 6 and c["x"] < d["x"]]
            button = max(check, key=lambda c: c["x"], default=None)
            if button is not None and (near is None or button["x"] > near["x"]):
                near = button
            label = near["text"] if near else ""
            if d["cls"] == "ComboBox":
                item["kind"] = "combo"
                try:
                    items = ui.combo_items(d["h"])
                    drawn = len(items) > 1 and len(set(items)) == 1  # drawn by Prism: no text, only numbers
                    items = [t if not drawn and t.strip() and t.isprintable() else f"(picture {i})" for i, t in enumerate(items)]
                    at = ui.combo_selected(d["h"])
                except Exception:
                    items, at = [], -1
                item["options"] = items
                item["value"] = items[at] if 0 <= at < len(items) else None
            elif d["cls"] == "Edit":
                item.update(kind="text", value=d["text"])
            elif d["cls"] == "ListBox":
                item.update(kind="list", **_list_state(d["h"]))
            elif d["cls"] == "SysListView32":
                item.update(kind="checklist", **_view_state(d["h"]))
            elif d["cls"] == "SysTreeView32":
                rows = _tree_items(d["h"])
                now = int(_U.SendMessageW(d["h"], 0x110A, 9, 0))
                item.update(kind="tree", options=[t for _, t in rows], value=next((t for i, t in rows if i == now), None))
            else:
                item["kind"] = "color" if d["cls"] == "SECOLBTN" else "symbol"
        else:
            continue
        head = [g for g in groups if g["y"] < d["y"] - 2 and ("DELIMITER" in g["cls"] or g["b"] >= d["b"] - 2 and g["x"] <= d["x"] <= g["r"])]
        group = max(head, key=lambda g: g["y"])["text"] if head else ""
        item["label"] = re.sub(r"\s+", " ", label.replace("&", "")).strip(" :=")
        item["group"] = re.sub(r"\s+", " ", group.replace("&", "")).strip(" :")
        out.append(item)
    # keys: the label, with its section or number added where needed
    names = [c["label"] for c in out]
    for c in out:
        c["key"] = c["label"] or f"#{c['id']}"
        if names.count(c["label"]) > 1 and c["group"]:
            c["key"] = f"{c['group']} / {c['label'] or '#' + str(c['id'])}"
    seen = [c["key"] for c in out]
    for c in out:
        if seen.count(c["key"]) > 1:
            c["key"] += f" #{c['id']}"
    return out


class _LVITEMW(ctypes.Structure):
    _fields_ = [
        ("mask", ctypes.c_uint), ("iItem", ctypes.c_int), ("iSubItem", ctypes.c_int), ("state", ctypes.c_uint),
        ("stateMask", ctypes.c_uint), ("pszText", ctypes.c_void_p), ("cchTextMax", ctypes.c_int), ("iImage", ctypes.c_int),
        ("lParam", ctypes.c_ssize_t), ("rest", ctypes.c_byte * 40),
    ]


class _TVITEMW(ctypes.Structure):
    _fields_ = [
        ("mask", ctypes.c_uint), ("hItem", ctypes.c_void_p), ("state", ctypes.c_uint), ("stateMask", ctypes.c_uint),
        ("pszText", ctypes.c_void_p), ("cchTextMax", ctypes.c_int), ("iImage", ctypes.c_int), ("iSelectedImage", ctypes.c_int),
        ("cChildren", ctypes.c_int), ("lParam", ctypes.c_ssize_t),
    ]


_U.SendMessageW.restype = ctypes.c_ssize_t


def _item_text(h: int, message: int, item: ctypes.Structure, index: int, buf: int, addr: int) -> str:
    remote = pa._remote_for(h)
    remote.write(buf, b"\0\0")
    remote.write(addr, item)
    _U.SendMessageW(h, message, index, addr)
    return remote.read(buf, 1024).decode("utf-16-le", "replace").split("\0")[0]


def _view_state(h: int) -> dict[str, Any]:
    """Rows of a list view; `value` is the rows whose box is checked.

    Prism draws these boxes as pictures: picture 1 is checked, 0 is not.
    """
    remote = pa._remote_for(h)
    buf, addr = remote.alloc(1024), remote.alloc(ctypes.sizeof(_LVITEMW))
    items, chosen = [], []
    for i in range(min(int(_U.SendMessageW(h, 0x1004, 0, 0)), 400)):
        text = _item_text(h, 0x1073, _LVITEMW(mask=1, iItem=i, pszText=buf, cchTextMax=500), i, buf, addr)
        remote.write(addr, _LVITEMW(mask=2, iItem=i))
        _U.SendMessageW(h, 0x104B, 0, addr)
        items.append(text)
        if _LVITEMW.from_buffer_copy(remote.read(addr, ctypes.sizeof(_LVITEMW))).iImage == 1:
            chosen.append(text)
    return {"options": items, "value": chosen}


def _tree_items(h: int) -> list[tuple[int, str]]:
    """(handle, "Parent > Child") of every entry of a tree."""
    remote = pa._remote_for(h)
    buf, addr = remote.alloc(1024), remote.alloc(ctypes.sizeof(_TVITEMW))
    out: list[tuple[int, str]] = []

    def walk(item: int, parents: tuple[str, ...]) -> None:
        while item and len(out) < 600:
            text = _item_text(h, 0x113E, _TVITEMW(mask=1 | 0x10, hItem=item, pszText=buf, cchTextMax=500), 0, buf, addr).strip()
            out.append((item, " > ".join((*parents, text))))
            walk(int(_U.SendMessageW(h, 0x110A, 4, item)), (*parents, text))
            item = int(_U.SendMessageW(h, 0x110A, 1, item))

    walk(int(_U.SendMessageW(h, 0x110A, 0, 0)), ())
    return out


def _list_state(h: int) -> dict[str, Any]:
    items, chosen = [], []
    count = int(_U.SendMessageW(h, _LB_GETCOUNT, 0, 0))
    for i in range(max(0, min(count, 300))):
        buf = ctypes.create_unicode_buffer(max(1, int(_U.SendMessageW(h, _LB_GETTEXTLEN, i, 0))) + 2)
        _U.SendMessageW(h, _LB_GETTEXT, i, ctypes.addressof(buf))
        items.append(buf.value)
        if _U.SendMessageW(h, _LB_GETSEL, i, 0) > 0:
            chosen.append(buf.value)
    return {"options": items, "value": chosen}


def _public(controls: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for c in controls:
        row = {"key": c["key"], "id": c["id"], "kind": c["kind"]}
        if "value" in c:
            row["value"] = c["value"]
        if "options" in c:
            row["options"] = c["options"]
        if not c["enabled"]:
            row["enabled"] = False
        out.append(row)
    return out


def _find(controls: list[dict[str, Any]], key: str) -> dict[str, Any]:
    text = str(key).strip()
    m = re.fullmatch(r"#?(\d+)", text) or re.search(r"#(\d+)$", text)
    hits = [c for c in controls if m and c["id"] == int(m.group(1))] if m else []
    for field in ("key", "label"):
        hits = hits or [c for c in controls if _clean(c[field]) == _clean(text)]
    if len(hits) > 1:
        hits = [c for c in hits if c["enabled"]] or hits
    if len(hits) > 1:  # fields of a parameter table may share a number with OK
        hits = [c for c in hits if c["kind"] != "button"] or hits
    if len(hits) != 1:
        raise DialogError(
            f"{'No' if not hits else 'More than one'} control matches {key!r} on this page. "
            f"Controls: {[c['key'] for c in controls]}"
        )
    if not hits[0]["enabled"]:
        raise DialogError(f"{hits[0]['key']!r} is disabled in the dialog's present state.")
    return hits[0]


def type_text(h: int, value: Any) -> str:
    """Enter text the way a keyboard does; Prism ignores a plain WM_SETTEXT."""
    _U.SendMessageW(h, _WM_SETFOCUS, 0, 0)
    _U.SendMessageW(h, _EM_SETSEL, 0, -1)
    _U.SendMessageW(h, _WM_CLEAR, 0, 0)
    for ch in str(value):
        _U.SendMessageW(h, _WM_CHAR, ord(ch), 1)
    _U.SendMessageW(h, _WM_KILLFOCUS, 0, 0)
    time.sleep(0.15)
    return ui._edit_text(h)


def _same_text(a: str, b: str) -> bool:
    if a.strip() == b.strip():
        return True
    try:
        return abs(float(a) - float(b)) <= 1e-9 * max(1.0, abs(float(b)))
    except ValueError:
        return False


def _picks_graph(dlg: int) -> bool:
    """Whether this dialog offers graph types as pictures."""
    return "graph" in ui._text(dlg).lower() and "format" not in ui._text(dlg).lower() and bool(ui.dialog_icons(dlg))


def _pick_graph_type(dlg: int, value: Any) -> str:
    import prism_graphs as pg

    try:
        return pg._choose_type(dlg, str(value))[0]
    except pg.GraphSpecError as exc:
        raise DialogError(str(exc)) from exc


def set_control(dlg: int, key: str, value: Any) -> dict[str, Any]:
    if _clean(key) == "graph type" and _picks_graph(dlg):
        before = ui.graph_type_label(dlg)
        return {"control": "Graph type", "kind": "picture", "before": before, "after": _pick_graph_type(dlg, value)}
    c = _find(_all_controls(dlg), key)
    h, kind = c["h"], c["kind"]
    log: dict[str, Any] = {"control": c["key"], "kind": kind, "before": c.get("value")}
    if kind in ("color", "symbol"):
        raise DialogError(f"{c['key']!r} opens a palette that cannot be used hidden. Use format_graph for colors and symbols.")
    if kind == "button":
        before = set(_open_dialogs(ui._pid(dlg)))
        pa._press(h)
        time.sleep(0.4)
        new = [d for d in _open_dialogs(ui._pid(dlg)) if d not in before]
        log["opened"] = ui._text(new[0]) if new else None
        return log
    if kind in ("checkbox", "radio"):
        want = pa._want_bool(value)
        if want is None:
            raise DialogError(f"{c['key']!r} takes true or false, got {value!r}.")
        if pa._button_state(h) != want:
            if kind == "radio" and not want:
                raise DialogError(f"{c['key']!r} is a radio button; choose another one instead of clearing it.")
            pa._press(h)
            time.sleep(0.15)
        now = bool(pa._button_state(h))
        ok = now == bool(want)
    elif kind == "combo":
        options = c["options"]
        if isinstance(value, int) and not isinstance(value, bool) and str(value) not in options:
            index = value if 0 <= value < len(options) else None
        else:
            exact = [i for i, o in enumerate(options) if o == str(value)] or [
                i for i, o in enumerate(options) if _clean(o) == _clean(value)
            ] or [i for i, o in enumerate(options) if _clean(value) and _clean(value) in _clean(o)]
            index = exact[0] if len(exact) == 1 else None
        field = _U.FindWindowExW(h, None, "Edit", None)
        if index is None and not field:
            raise DialogError(f"{c['key']!r} has no single option {value!r}. Options: {options}")
        if index is None:  # a list that also takes typed values, such as a font size
            now = type_text(field, value)
            log["after"] = now
            if not _same_text(now, str(value)):
                raise DialogError(f"{c['key']!r} shows {now!r} after typing {value!r}.")
            return log
        if ui.combo_selected(h) != index:
            _U.SendMessageW(h, 0x14E, index, 0)
            _U.SendMessageW(pa._TA.GetParent(h), 0x111, (1 << 16) | (c["id"] & 0xFFFF), h)
            time.sleep(0.3)
        now = options[index] if ui.combo_selected(h) == index else None
        ok = now is not None
    elif kind == "list":
        wanted = value if isinstance(value, list) else [value]
        options = c["options"]
        missing = [v for v in wanted if str(v) not in options]
        if missing:
            raise DialogError(f"{c['key']!r} has no entries {missing}. Entries: {options}")
        _U.SendMessageW(h, _LB_SETSEL, 0, -1)
        for v in wanted:
            i = options.index(str(v))
            if _U.SendMessageW(h, _LB_SETSEL, 1, i) < 0:
                _U.SendMessageW(h, _LB_SETCURSEL, i, 0)
        _U.SendMessageW(pa._TA.GetParent(h), 0x111, (1 << 16) | (c["id"] & 0xFFFF), h)
        time.sleep(0.2)
        now = _list_state(h)["value"]
        ok = sorted(now) == sorted(str(v) for v in wanted)
    elif kind == "checklist":
        options = c["options"]
        wanted = [options[v - 1] if isinstance(v, int) and 1 <= v <= len(options) else str(v) for v in (value if isinstance(value, list) else [value])]
        missing = [v for v in wanted if v not in options]
        if missing:
            raise DialogError(f"{c['key']!r} has no entries {missing}. Entries: {options}")
        remote = pa._remote_for(h)
        addr = remote.alloc(ctypes.sizeof(_LVITEMW))
        _U.SendMessageW(h, _WM_SETFOCUS, 0, 0)
        for i, text in enumerate(options):
            if (text in wanted) != (text in c["value"]):  # select the row, then press the space bar
                for row, on in ((-1, 0), (i, 3)):
                    remote.write(addr, _LVITEMW(mask=8, iItem=row, state=on, stateMask=3))
                    _U.SendMessageW(h, 0x102B, row, addr)
                _U.SendMessageW(h, 0x100, 0x20, 0x390001)
                _U.SendMessageW(h, 0x101, 0x20, 0xC0390001)
                time.sleep(0.1)
        now = _view_state(h)["value"]
        ok = sorted(now) == sorted(wanted)
    elif kind == "tree":
        rows = _tree_items(h)
        hits = [r for r in rows if _clean(r[1]) == _clean(value)] or [r for r in rows if _clean(r[1].split(" > ")[-1]) == _clean(value)]
        hits = hits or [r for r in rows if _clean(value) and _clean(value) in _clean(r[1])]
        if len(hits) != 1:
            raise DialogError(f"{c['key']!r} has {len(hits)} entries matching {value!r}. Entries: {[t for _, t in (hits or rows)]}")
        _U.SendMessageW(h, 0x110B, 9, hits[0][0])
        time.sleep(0.4)
        now = next((t for i, t in rows if i == int(_U.SendMessageW(h, 0x110A, 9, 0))), None)
        ok = now == hits[0][1]
    else:
        now = type_text(h, value)
        ok = _same_text(now, str(value))
    log["after"] = now
    if not ok:
        raise DialogError(f"{c['key']!r} shows {now!r} after setting {value!r}.")
    return log


# ---------------------------------------------------------------------------
# dialogs


def _open_dialogs(pid: int) -> list[int]:
    return [h for h in ui.visible_dialogs(pid) if _U.IsWindow(h)]


def _top_dialog(app: ui.PrismApp) -> int:
    """The dialog that accepts input; those below it are disabled."""
    end = time.time() + 5.0
    while True:
        open_now = app.dialogs()
        for h in open_now:
            if _U.IsWindowEnabled(h):
                return h
        if not open_now or time.time() > end:
            raise DialogError("No Prism dialog is open." if not open_now else "The open dialog does not accept input.")
        time.sleep(0.2)  # the next dialog is being opened; its parent is disabled already


def _answer(dlg: int, yes: bool) -> None:
    """Press the confirming (or declining) button of a message box."""
    buttons = {ui._id(b): b for b in ui.visible_children(dlg, cls="Button") if _U.IsWindowEnabled(b)}
    order = (1, 6, 4, 2, 8) if yes else (2, 7, 1, 8)  # OK, Yes, Retry, Cancel, Close; Cancel, No, OK, Close
    button = next((buttons[i] for i in order if i in buttons), None) or next(iter(buttons.values()), None)
    if button is None:
        pa._TA.PostMessageW(dlg, 0x10, 0, 0)
    else:
        ui.click_center(button)


def _close(app: ui.PrismApp, dlg: int, how: str, timeout: float = 15.0) -> list[dict[str, Any]]:
    """Press OK or Cancel; returns messages Prism showed."""
    ids = {"ok": 1, "cancel": 2}
    messages: list[dict[str, Any]] = []
    if how in ids:
        ui.click_button_id(dlg, ids[how])
    else:
        set_control(dlg, how, True)
    end = time.time() + timeout
    retry = time.time() + 2
    give_up = time.time() + 12  # still waiting for input by then: not calculating
    while time.time() < end:
        time.sleep(0.25)
        if how in ids and time.time() > retry and _U.IsWindow(dlg) and _U.IsWindowEnabled(dlg):
            retry = end  # Windows' own dialogs do not take the synthetic click
            pa._TA.PostMessageW(dlg, 0x111, ids[how], 0)
        if not _U.IsWindow(dlg) or not ui._visible(dlg):
            return messages
        if time.time() > give_up and not _U.IsHungAppWindow(dlg) and _U.IsWindowEnabled(dlg):
            break
        top = next((h for h in app.dialogs() if _U.IsWindowEnabled(h) and h != dlg), None)
        if top is not None:
            info = ui.dialog_summary(top)
            if len(_all_controls(top)) > 4:
                return messages  # a real follow-up dialog, not a message
            messages.append(info)
            if how == "ok":
                text = ui.dialog_message_text(top)
                _answer(top, yes=not pa._looks_like_error(ui._text(top), text))
                time.sleep(0.5)
                if pa._looks_like_error(ui._text(top), text) or (_U.IsWindow(dlg) and ui._visible(dlg) and _U.IsWindowEnabled(dlg)):
                    raise DialogError(f"Prism refused the settings: {text}")
    raise DialogError(
        f"Prism kept the dialog {ui._text(dlg)!r} open after {how!r} without a message. A required choice is probably missing "
        f"(for a curve fit: the equation). Messages: {messages}"
    )


def _tabs(dlg: int) -> tuple[int | None, list[str]]:
    tab = pa._visible_tab_control(dlg)
    return tab, pa.tab_names(tab) if tab else []


def _describe_open(dlg: int) -> dict[str, Any]:
    tab, names = _tabs(dlg)
    out: dict[str, Any] = {"dialog": ui._text(dlg)}
    if not names and len(_all_controls(dlg)) <= 3:  # a message instead of a dialog
        text = ui.dialog_message_text(dlg)
        if text:
            out["message"] = text
    if _picks_graph(dlg):
        import prism_graphs as pg

        now = pg.clean_label(ui.graph_type_label(dlg))
        out["graph_type"] = {"key": "Graph type", "value": now, "options": pg.offered_types(dlg)}
        _pick_graph_type(dlg, now)
    if not names or _picks_graph(dlg):
        out["controls"] = _public(_all_controls(dlg))
        return out
    first = int(_U.SendMessageW(tab, 0x130B, 0, 0))
    out["tabs"] = []
    for i, name in enumerate(names):
        if not pa.select_tab(tab, i):
            out["tabs"].append({"tab": name, "error": "Prism did not open this tab."})
            continue
        time.sleep(0.4)
        out["tabs"].append({"tab": name, "controls": _public(_all_controls(dlg))})
    pa.select_tab(tab, max(first, 0))
    return out


def _run_steps(app: ui.PrismApp, steps: Any) -> list[dict[str, Any]]:
    log: list[dict[str, Any]] = []
    if isinstance(steps, dict):
        steps = [steps]
    for n, step in enumerate(steps or [], 1):
        if not isinstance(step, dict) or set(step) - {"tab", "set", "press", "close"}:
            raise DialogError(f"Step {n} must be an object with 'tab', 'set' {{control: value}}, 'press' [button] or 'close'.")
        dlg = _top_dialog(app)
        if step.get("tab"):
            pa._apply_tab(dlg, str(step["tab"]))
            time.sleep(0.4)
        values = step.get("set") or {}
        if not isinstance(values, dict):
            raise DialogError(f"Step {n}: 'set' must be an object {{control: value}}.")
        for key, value in values.items():
            log.append({"dialog": ui._text(dlg), **({"tab": step["tab"]} if step.get("tab") else {}), **set_control(dlg, key, value)})
        press = step.get("press") or []
        for key in [press] if isinstance(press, str) else press:
            log.append({"dialog": ui._text(dlg), **set_control(_top_dialog(app), key, True)})
        if step.get("close"):
            how = str(step["close"])
            log += [{"message": m} for m in _close(app, _top_dialog(app), how.lower() if how.lower() in ("ok", "cancel") else how)]
    return log


def _work_copy(source: Path, folder: Path) -> Path:
    if not source.is_file():
        raise DialogError(f"Project not found: {source}")
    work = folder / source.name
    shutil.copyfile(source, work)
    return work


def describe_dialog(
    project: "str | Path",
    command: "str | int | None" = None,
    *,
    section: str = "graph",
    sheet: int = 1,
    steps: Any = None,
) -> dict[str, Any]:
    """Controls of one of Prism's dialogs, or the menu when no command is given."""
    source = Path(project).resolve()
    out = gb._alloc_dir(None)
    try:
        with tempfile.TemporaryDirectory(prefix="pzd_", dir=out) as tmp:
            work = _work_copy(source, Path(tmp))
            with ui.PrismApp(str(work), timeout=90.0) as app:
                title = go_to(app, section, sheet)
                result: dict[str, Any] = {"ok": True, "section": section, "sheet": sheet, "sheet_title": title}
                if command is None:
                    result["menu"] = [r for r in menu_commands(app) if r["enabled"] and not sheet_base() <= r["id"] < sheet_base() + 300]
                    result["shortcuts"] = sorted(COMMANDS)
                    return result
                app.command(command_id(app, command), 0.6)
                app.wait_dialog(timeout=15)
                if steps:
                    result["applied"] = _run_steps(app, steps)
                result.update(_describe_open(_top_dialog(app)))
                return result
    finally:
        pa._cleanup_remote()
        try:
            out.rmdir()
        except OSError:
            pass


def edit_dialog(
    project: "str | Path",
    actions: Any,
    *,
    section: str = "graph",
    sheet: int = 1,
    out_dir: "str | Path | None" = None,
    basename: str | None = None,
    formats: "Sequence[str] | None" = None,
    png_dpi: int = 300,
    overwrite: bool = False,
) -> dict[str, Any]:
    """Run menu commands with dialog settings, save a copy and export it."""
    source = Path(project).resolve()
    fmts = pp.check_formats(formats, png_dpi)
    if isinstance(actions, dict):
        actions = [actions]
    if not actions or not all(isinstance(a, dict) and "command" in a for a in actions):
        raise DialogError("actions must be a list of {command, steps} objects.")
    out = gb._alloc_dir(out_dir)
    stem = gb._slug(basename or source.stem)
    target = source if overwrite else out / f"{stem}.pzfx"
    if target == source and not overwrite:
        target = out / f"{stem}_edited.pzfx"
    logs = []
    try:
        with tempfile.TemporaryDirectory(prefix="pzd_", dir=out) as tmp:
            work = _work_copy(source, Path(tmp))
            before = work.read_bytes()
            with ui.PrismApp(str(work), timeout=90.0) as app:
                title = go_to(app, section, sheet)
                for action in actions:
                    unknown = set(action) - {"command", "steps", "section", "sheet", "close"}
                    if unknown:
                        raise DialogError(f"Unknown keys {sorted(unknown)} in action. Allowed: command, steps, section, sheet, close.")
                    if "section" in action or "sheet" in action:
                        title = go_to(app, action.get("section", section), int(action.get("sheet", 1)))
                    app.command(command_id(app, action["command"]), 0.6)
                    log: dict[str, Any] = {"command": action["command"], "sheet_title": title}
                    opened = ui.wait_until(lambda: app.dialogs(), timeout=8 if action.get("steps") else 2)
                    if not opened and action.get("steps"):
                        raise DialogError(f"{action['command']!r} opened no dialog on sheet {title!r}.")
                    if opened:
                        shown = _top_dialog(app)
                        text = ui.dialog_message_text(shown) if len(_all_controls(shown)) <= 3 and not _tabs(shown)[1] else ""
                        if text and len(ui.visible_children(shown, cls="Button")) == 1:  # only OK: nothing was done
                            _answer(shown, yes=True)
                            raise DialogError(f"Prism did not run {action['command']!r}: {text}")
                        log["dialog"] = ui._text(_top_dialog(app))
                        log["applied"] = _run_steps(app, action.get("steps"))
                        for _ in range(6):  # confirm whatever is still open, top first
                            if not app.dialogs():
                                break
                            log.setdefault("messages", []).extend(_close(app, _top_dialog(app), "ok"))
                        if app.dialogs():
                            raise DialogError(f"Dialogs are still open: {[ui.dialog_summary(h) for h in app.dialogs()]}")
                    logs.append(log)
                if not app.save(timeout=30.0):
                    raise DialogError("Prism did not save the project.")
                notes = app.compatibility_notes
                app.close()
            changed = work.read_bytes() != before
            shutil.copyfile(work, target)
    finally:
        pa._cleanup_remote()
    result: dict[str, Any] = {"ok": True, "project": str(target), "source_project": str(source), "actions": logs}
    if notes:
        result["warnings"] = list(notes)
    if not changed:
        result.setdefault("warnings", []).append("The project file is unchanged after these commands.")
    if section.startswith(("graph", "layout")) and fmts:
        kind = "layouts" if section.startswith("layout") else "graphs"
        export = pp.export_project(target, **{kind: [int(sheet)]}, out_dir=out, basename=stem, formats=["png", *fmts], png_dpi=100 if "png" not in fmts else png_dpi)
        result["exports"] = export["exports"]
        result["preview"] = next((e["file"] for e in export["exports"] if e["format"] == "png"), None)
    return result
