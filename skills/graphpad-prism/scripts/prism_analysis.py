#!/usr/bin/env python3
"""Native Prism analysis automation (human-style menu + dialog flow).

Prism's script language can export analysis results but cannot create an
analysis.  This module drives the installed Prism the way a person does:

    Analyze menu command -> "Analyze Data" (OK) -> "Parameters: ..." dialog
    (optional option changes) -> OK -> File > Save.

Prism itself performs the statistics and stores the analysis as a native
analysis sheet in the .pzfx project.  Results are then exported to CSV through
a Prism script (``GoTo R, n`` + ``ExportTable``).

All Prism work is hidden, serialised through ``prism_lock`` and confined to a
private Prism instance started by ``prism_ui.PrismApp``.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import json
import os
import re
import time
from pathlib import Path
from typing import Any, Iterable

import prism_ui as ui

# Menu command IDs (Prism 10.1.2 build 324, Analyze menu).  They are Prism
# resource IDs, i.e. exactly what Prism posts when the user clicks the item.
ANALYSIS_COMMANDS: dict[str, int] = {
    "transform": 6011, "transform_concentrations": 6012, "normalize": 6013, "prune_rows": 6014, "remove_baseline": 6015,
    "transpose": 6016, "fraction_of_total": 6017, "identify_outliers": 6018, "extract_and_rearrange": 6019,
    "select_and_transform": 6020, "descriptive_statistics": 6021, "row_statistics": 6022, "correlation": 6023,
    "frequency_distribution": 6024, "normality": 6025, "compare_observed_expected": 6026, "area_under_curve": 6028,
    "pca": 6029, "stack_of_p_values": 6030, "nonlinear_regression": 6032, "interpolate_standard_curve": 6033,
    "simple_linear_regression": 6034, "simple_logistic_regression": 6035, "spline_lowess": 6036, "deming_regression": 6037,
    "multiple_linear_regression": 6038, "multiple_logistic_regression": 6039, "plot_function": 6040, "cox_regression": 6041,
    "t_tests": 6042, "one_sample_t": 6043, "one_way_anova": 6044, "two_way_anova": 6045, "three_way_anova": 6046,
    "multiple_t_tests": 6047, "nested_t_test": 6048, "nested_one_way_anova": 6049, "chi_square": 6050, "bland_altman": 6051,
    "roc_curve": 6052, "kaplan_meier": 6054, "simulate_xy": 6057, "simulate_column": 6058, "simulate_contingency": 6059,
}

#: Human-facing names and aliases; the first is the canonical id.
_ANALYSIS_DEFS: list[dict[str, Any]] = [
    {
        "name": "t_tests",
        "label": "T tests (and Nonparametric Tests)",
        "aliases": ["t_test", "ttest", "t test", "unpaired t test", "paired t test",
                    "mann_whitney", "mann-whitney", "wilcoxon", "welch t test"],
        "table_types": ["OneWay", "XY", "TwoWay", "Nested"],
        "notes": ("Use options to choose Paired/Unpaired, parametric/nonparametric, "
                  "Welch, one/two-tailed, confidence level, P-value style, etc."),
    },
    {
        "name": "one_sample_t",
        "label": "One Sample T and Wilcoxon Test",
        "aliases": ["one_sample_t_test", "one sample t test", "one-sample t test"],
        "table_types": ["OneWay", "XY", "TwoWay"],
    },
    {
        "name": "one_way_anova",
        "label": "One-way ANOVA (and Nonparametric or Mixed)",
        "aliases": ["oneway_anova", "one-way anova", "anova", "anova1", "1-way anova"],
        "table_types": ["OneWay", "XY", "TwoWay"],
        "notes": ("Options can select ordinary vs Brown-Forsythe/Welch, nonparametric, "
                  "repeated measures, and Multiple Comparisons tab."),
    },
    {
        "name": "two_way_anova",
        "label": "Two-way ANOVA (or Mixed Model)",
        "aliases": ["twoway_anova", "two-way anova", "anova2", "2-way anova"],
        "table_types": ["TwoWay"],
    },
    {
        "name": "three_way_anova",
        "label": "Three-way ANOVA (or Mixed Model)",
        "aliases": ["threeway_anova", "three-way anova", "anova3"],
        "table_types": ["TwoWay"],
    },
    {
        "name": "descriptive_statistics",
        "label": "Descriptive Statistics",
        "aliases": ["descriptive", "descriptive stats", "summary statistics"],
        "table_types": ["OneWay", "XY", "TwoWay", "Survival", "PartsOfWhole"],
    },
    {
        "name": "correlation",
        "label": "Correlation",
        "aliases": ["correlation", "pearson", "spearman"],
        "table_types": ["XY", "OneWay"],
    },
    {
        "name": "simple_linear_regression",
        "label": "Simple Linear Regression",
        "aliases": ["linear_regression", "linear regression", "slope"],
        "table_types": ["XY"],
    },
    {
        "name": "nonlinear_regression",
        "label": "Nonlinear Regression (Curve Fit)",
        "aliases": ["nonlinear_regression", "nonlinear regression", "curve_fit", "curve fit", "dose_response"],
        "table_types": ["XY"],
        "notes": "Model choice is made on the Model tab of the Parameters dialog.",
    },
    {
        "name": "simple_logistic_regression",
        "label": "Simple Logistic Regression",
        "aliases": ["logistic regression", "logistic"],
        "table_types": ["XY"],
    },
    {
        "name": "chi_square",
        "label": "Chi-square (and Fisher's Exact) Test",
        "aliases": ["chi_square", "chi-square", "chisquare", "fisher"],
        "table_types": ["Contingency", "PartsOfWhole"],
    },
    {
        "name": "kaplan_meier",
        "label": "Simple survival analysis (Kaplan-Meier)",
        "aliases": ["kaplan_meier", "kaplan-meier", "survival", "logrank", "log-rank"],
        "table_types": ["Survival"],
    },
    {
        "name": "multiple_t_tests",
        "label": "Multiple T Tests (and Nonparametric Tests)",
        "aliases": ["multiple_t_tests", "multiple t tests"],
        "table_types": ["XY", "OneWay"],
    },
    {
        "name": "nested_t_test",
        "label": "Nested T Test",
        "aliases": ["nested_t_test", "nested t test"],
        "table_types": ["Nested"],
    },
    {
        "name": "nested_one_way_anova",
        "label": "Nested One-way ANOVA",
        "aliases": ["nested_oneway_anova", "nested one-way anova"],
        "table_types": ["Nested"],
    },
    {
        "name": "bland_altman",
        "label": "Bland-Altman Method Comparison",
        "aliases": ["bland_altman", "bland-altman"],
        "table_types": ["XY"],
    },
    {
        "name": "roc_curve",
        "label": "ROC Curve",
        "aliases": ["roc", "roc_curve", "roc curve"],
        "table_types": ["XY", "OneWay"],
    },
    {
        "name": "normality",
        "label": "Normality and Lognormality Tests",
        "aliases": ["normality", "normality test", "shapiro"],
        "table_types": ["OneWay", "XY", "TwoWay"],
    },
    {
        "name": "area_under_curve",
        "label": "Area Under Curve",
        "aliases": ["area_under_curve", "auc", "area under curve"],
        "table_types": ["XY"],
    },
    {
        "name": "pca",
        "label": "Principal Component Analysis (PCA)",
        "aliases": ["pca", "principal component analysis"],
        "table_types": ["OneWay", "XY", "TwoWay"],
    },
    {
        "name": "transform",
        "label": "Transform",
        "aliases": ["transform"],
        "table_types": ["OneWay", "XY", "TwoWay", "Survival", "PartsOfWhole"],
    },
    {
        "name": "normalize",
        "label": "Normalize",
        "aliases": ["normalize"],
        "table_types": ["OneWay", "XY", "TwoWay"],
    },
    {
        "name": "row_statistics",
        "label": "Row Statistics",
        "aliases": ["row_statistics", "row statistics"],
        "table_types": ["OneWay", "XY", "TwoWay"],
    },
    {
        "name": "deming_regression",
        "label": "Deming (Model II) Linear Regression",
        "aliases": ["deming", "deming regression"],
        "table_types": ["XY"],
    },
    {
        "name": "multiple_linear_regression",
        "label": "Multiple Linear Regression",
        "aliases": ["multiple_linear_regression", "multiple linear regression"],
        "table_types": ["XY", "OneWay", "TwoWay"],
    },
    {
        "name": "cox_regression",
        "label": "Cox Proportional Hazards Regression",
        "aliases": ["cox", "cox regression", "proportional hazards"],
        "table_types": ["Survival"],
    },
    {
        "name": "interpolate_standard_curve",
        "label": "Interpolate a Standard Curve",
        "aliases": ["interpolate", "standard curve"],
        "table_types": ["XY"],
    },
]


for _name, _label, _aliases, _tables in (
    ("transform_concentrations", "Transform Concentrations (X)", ["log x", "transform x"], ["XY"]),
    ("prune_rows", "Prune Rows", [], ["XY"]),
    ("remove_baseline", "Remove Baseline and Column Math", ["baseline", "column math"], ["OneWay", "XY", "TwoWay"]),
    ("transpose", "Transpose X and Y", [], ["XY", "TwoWay"]),
    ("fraction_of_total", "Fraction of Total", [], ["OneWay", "XY", "TwoWay", "Contingency", "PartsOfWhole"]),
    ("identify_outliers", "Identify Outliers", ["outliers", "rout", "grubbs"], ["OneWay"]),
    ("extract_and_rearrange", "Extract and Rearrange", [], ["MultipleVariables"]),
    ("select_and_transform", "Select and Transform", [], ["MultipleVariables"]),
    ("frequency_distribution", "Frequency Distribution", ["histogram"], ["OneWay", "XY"]),
    ("compare_observed_expected", "Compare Observed Distribution with Expected", ["binomial test", "chi-square goodness of fit"], ["PartsOfWhole"]),
    ("stack_of_p_values", "Analyze a Stack of P Values", ["fdr", "bonferroni"], ["OneWay"]),
    ("spline_lowess", "Fit Spline/LOWESS", ["spline", "lowess", "smooth"], ["XY"]),
    ("multiple_logistic_regression", "Multiple Logistic Regression", [], ["MultipleVariables"]),
    ("plot_function", "Plot a Function", ["function"], ["XY"]),
    ("simulate_xy", "Simulate XY Data", [], ["XY"]),
    ("simulate_column", "Simulate Column Data", [], ["OneWay"]),
    ("simulate_contingency", "Simulate 2x2 Contingency Table", [], ["Contingency"]),
):
    _ANALYSIS_DEFS.append({"name": _name, "label": _label, "aliases": _aliases, "table_types": _tables})
for _row in _ANALYSIS_DEFS:  # tables corrected after trying each analysis in Prism
    _row["table_types"] = {
        "multiple_linear_regression": ["MultipleVariables"], "cox_regression": ["MultipleVariables"], "pca": ["MultipleVariables"],
        "multiple_t_tests": ["TwoWay"], "chi_square": ["Contingency"], "bland_altman": ["OneWay"], "roc_curve": ["OneWay"],
        "correlation": ["XY", "OneWay", "MultipleVariables"], "t_tests": ["OneWay"], "one_way_anova": ["OneWay"], "one_sample_t": ["OneWay"],
    }.get(_row["name"], _row["table_types"])


def _norm(text: object) -> str:
    value = str(text).replace("\xa0", " ").replace("&&", "&")
    return "".join(ch for ch in value.lower() if ch.isalnum())


def list_analyses() -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for row in _ANALYSIS_DEFS:
        out.append(
            {
                "name": row["name"],
                "label": row["label"],
                "aliases": row.get("aliases", []),
                "command": ANALYSIS_COMMANDS.get(row["name"]),
                "table_types": row.get("table_types", []),
                "notes": row.get("notes", ""),
            }
        )
    return out


def resolve_analysis(name: str) -> dict[str, Any]:
    target = _norm(name)
    for row in _ANALYSIS_DEFS:
        candidates = [row["name"], row["label"], *row.get("aliases", [])]
        if any(_norm(c) == target for c in candidates):
            return row
    partial = [
        row
        for row in _ANALYSIS_DEFS
        if target
        and any(target in _norm(c) or _norm(c) in target for c in [row["name"], row["label"], *row.get("aliases", [])])
    ]
    if len(partial) == 1:
        return partial[0]
    names = [row["name"] for row in _ANALYSIS_DEFS]
    raise ValueError(f"Unknown analysis {name!r}. Known analyses: {names}")


# ---------------------------------------------------------------------------
# Generic dialog option automation
#
# options is a list of page specs:
#   [{"tab": "Experimental Design",
#     "buttons": {"Paired": true, "No. Use nonparametric test.": true},
#     "combos": {"1807": "99%"},
#     "edits": {"2602": "4"}}]
# Keys may be control IDs (strings/ints) or, for combos, a nearby Static label.
# ``button_contains`` matches the first enabled button whose caption contains
# the given text (useful for labels that change with other choices).

_TA = ctypes.WinDLL("user32", use_last_error=True)
_KA = ctypes.WinDLL("kernel32", use_last_error=True)
_TA.GetWindowLongW.argtypes = [wt.HWND, ctypes.c_int]
_TA.GetWindowLongW.restype = wt.LONG
_TA.IsWindowEnabled.argtypes = [wt.HWND]
_TA.IsWindowEnabled.restype = wt.BOOL
_TA.SendMessageW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
_TA.SendMessageW.restype = ctypes.c_ssize_t
_TA.PostMessageW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
_TA.PostMessageW.restype = wt.BOOL
_TA.GetParent.argtypes = [wt.HWND]
_TA.GetParent.restype = wt.HWND
_KA.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
_KA.OpenProcess.restype = wt.HANDLE
_KA.VirtualAllocEx.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_size_t, wt.DWORD, wt.DWORD]
_KA.VirtualAllocEx.restype = ctypes.c_void_p
_KA.VirtualFreeEx.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_size_t, wt.DWORD]
_KA.WriteProcessMemory.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
_KA.ReadProcessMemory.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
_KA.CloseHandle.argtypes = [wt.HANDLE]

WM_COMMAND_ = 0x0111
WM_SETTEXT_ = 0x000C
WM_NOTIFY_ = 0x004E
WM_LBUTTONDOWN_ = 0x0201
WM_LBUTTONUP_ = 0x0202
BM_GETCHECK_ = 0x00F0
BM_SETCHECK_ = 0x00F1
BM_CLICK_ = 0x00F5
CB_SETCURSEL_ = 0x014E
CBN_SELCHANGE_ = 1
TCM_FIRST_ = 0x1300
TCM_GETITEMCOUNT_ = TCM_FIRST_ + 4
TCM_GETITEMRECT_ = TCM_FIRST_ + 10
TCM_GETCURSEL_ = TCM_FIRST_ + 11
TCM_SETCURSEL_ = TCM_FIRST_ + 12
TCM_GETITEMW_ = TCM_FIRST_ + 0x3C
TCIF_TEXT_ = 0x1
TCN_SELCHANGE_ = 0xFFFFFDD9
GWL_STYLE_ = -16


class OptionError(ValueError):
    """An analysis-dialog option could not be applied."""


class _Rect(ctypes.Structure):
    _fields_ = [("left", wt.LONG), ("top", wt.LONG), ("right", wt.LONG), ("bottom", wt.LONG)]


class _TCITEMW(ctypes.Structure):
    _fields_ = [
        ("mask", wt.UINT),
        ("dwState", wt.DWORD),
        ("dwStateMask", wt.DWORD),
        ("pszText", ctypes.c_void_p),
        ("cchTextMax", ctypes.c_int),
        ("iImage", ctypes.c_int),
        ("lParam", wt.LPARAM),
    ]


class _NMHDR(ctypes.Structure):
    _fields_ = [("hwndFrom", wt.HWND), ("idFrom", ctypes.c_size_t), ("code", wt.UINT)]


class _Remote:
    def __init__(self, pid: int):
        self.pid = pid
        self.h = _KA.OpenProcess(0x0008 | 0x0010 | 0x0020 | 0x0400, False, pid)
        if not self.h:
            raise OSError(f"OpenProcess failed for pid {pid}: {ctypes.get_last_error()}")
        self.blocks: list[int] = []

    def alloc(self, size: int) -> int:
        addr = _KA.VirtualAllocEx(self.h, None, size, 0x3000, 0x04)
        if not addr:
            raise OSError("VirtualAllocEx failed")
        self.blocks.append(int(addr))
        return int(addr)

    def write(self, addr: int, data: Any) -> None:
        n = ctypes.c_size_t()
        if isinstance(data, ctypes.Structure):
            raw = bytes(data)
        elif isinstance(data, str):
            raw = data.encode("utf-16-le")
        else:
            raw = bytes(data)
        buf = ctypes.create_string_buffer(raw, len(raw))
        _KA.WriteProcessMemory(self.h, addr, ctypes.cast(buf, ctypes.c_void_p), len(raw), ctypes.byref(n))

    def read(self, addr: int, size: int) -> bytes:
        buf = ctypes.create_string_buffer(size)
        n = ctypes.c_size_t()
        _KA.ReadProcessMemory(self.h, addr, buf, size, ctypes.byref(n))
        return buf.raw

    def close(self) -> None:
        for addr in self.blocks:
            _KA.VirtualFreeEx(self.h, addr, 0, 0x8000)
        self.blocks.clear()
        if self.h:
            _KA.CloseHandle(self.h)
            self.h = None


_REMOTE_CACHE: dict[int, _Remote] = {}


def _remote_for(hwnd: int) -> _Remote:
    pid = ui._pid(hwnd)
    if pid not in _REMOTE_CACHE:
        _REMOTE_CACHE[pid] = _Remote(pid)
    return _REMOTE_CACHE[pid]


def _cleanup_remote() -> None:
    for remote in _REMOTE_CACHE.values():
        try:
            remote.close()
        except Exception:
            pass
    _REMOTE_CACHE.clear()


def tab_names(tab: int) -> list[str]:
    remote = _remote_for(tab)
    count = int(_TA.SendMessageW(tab, TCM_GETITEMCOUNT_, 0, 0))
    buf_addr = remote.alloc(1024)
    item_addr = remote.alloc(ctypes.sizeof(_TCITEMW))
    names: list[str] = []
    for i in range(max(0, count)):
        item = _TCITEMW()
        item.mask = TCIF_TEXT_
        item.pszText = buf_addr
        item.cchTextMax = 512
        remote.write(item_addr, item)
        _TA.SendMessageW(tab, TCM_GETITEMW_, i, item_addr)
        raw = remote.read(buf_addr, 1024)
        names.append(raw.decode("utf-16-le", errors="replace").split("\x00")[0])
    return names


def _tab_rect(tab: int, index: int) -> tuple[int, int, int, int]:
    remote = _remote_for(tab)
    addr = remote.alloc(ctypes.sizeof(_Rect))
    _TA.SendMessageW(tab, TCM_GETITEMRECT_, index, addr)
    rect = _Rect.from_buffer_copy(remote.read(addr, ctypes.sizeof(_Rect)))
    return rect.left, rect.top, rect.right, rect.bottom


def select_tab(tab: int, index: int) -> bool:
    if int(_TA.SendMessageW(tab, TCM_GETCURSEL_, 0, 0)) == index:
        return True
    left, top, right, bottom = _tab_rect(tab, index)
    x, y = (left + right) // 2, (top + bottom) // 2
    lp = (y << 16) | (x & 0xFFFF)
    _TA.PostMessageW(tab, WM_LBUTTONDOWN_, 1, lp)
    time.sleep(0.05)
    _TA.PostMessageW(tab, WM_LBUTTONUP_, 0, lp)
    time.sleep(0.35)
    if int(_TA.SendMessageW(tab, TCM_GETCURSEL_, 0, 0)) == index:
        return True
    # Synthetic TCN_SELCHANGE fallback (changes the visible page in most dialogs)
    _TA.SendMessageW(tab, TCM_SETCURSEL_, index, 0)
    remote = _remote_for(tab)
    nm = _NMHDR()
    nm.hwndFrom = tab
    nm.idFrom = ui._id(tab)
    nm.code = TCN_SELCHANGE_
    addr = remote.alloc(ctypes.sizeof(_NMHDR))
    remote.write(addr, nm)
    parent = _TA.GetParent(tab)
    _TA.SendMessageW(parent, WM_NOTIFY_, ui._id(tab), addr)
    time.sleep(0.35)
    return int(_TA.SendMessageW(tab, TCM_GETCURSEL_, 0, 0)) == index


def _all_buttons(dlg: int) -> list[tuple[int, str]]:
    out: list[tuple[int, str]] = []
    for c in ui._children(dlg):
        if ui._class(c) == "Button" and ui._text(c):
            out.append((c, ui._text(c)))
    return out


def _button_kind(hwnd: int) -> str:
    style = int(_TA.GetWindowLongW(hwnd, GWL_STYLE_)) & 0xFFFFFFFF
    low = style & 0xF
    if low in (0x9, 0xB):
        return "radio"
    if low in (0x2, 0x3, 0x5, 0x6, 0xA, 0xC):
        return "check"
    return "button"


def _button_state(hwnd: int) -> int | None:
    if _button_kind(hwnd) in ("radio", "check"):
        return int(_TA.SendMessageW(hwnd, BM_GETCHECK_, 0, 0))
    return None


def _find_button(dlg: int, label: str) -> int | None:
    wanted = _norm(label)
    if not wanted:
        return None
    buttons = _all_buttons(dlg)
    exact = [h for h, t in buttons if _norm(t) == wanted]
    if len(exact) == 1:
        return exact[0]
    if len(exact) > 1:
        visible = [h for h in exact if ui._visible(h)]
        enabled = [h for h in (visible or exact) if _TA.IsWindowEnabled(h)]
        return (enabled or visible or exact)[0]
    partial = [h for h, t in buttons if wanted in _norm(t)]
    if len(partial) == 1:
        return partial[0]
    return None


def _press(hwnd: int) -> None:
    before = _button_state(hwnd)
    ui.click_center(hwnd)
    time.sleep(0.12)
    if before is not None and _button_state(hwnd) == before:
        _TA.SendMessageW(hwnd, BM_CLICK_, 0, 0)
        time.sleep(0.15)


def _want_bool(value: Any) -> int | None:
    if isinstance(value, bool):
        return 1 if value else 0
    text = str(value).strip().lower()
    if text in {"1", "on", "true", "yes", "checked", "check", "select", "click"}:
        return 1
    if text in {"0", "off", "false", "no", "unchecked", "uncheck", "deselect"}:
        return 0
    return None


def _apply_button(dlg: int, label: str, value: Any, *, contains: bool = False) -> dict[str, Any]:
    if contains:
        wanted = _norm(label)
        candidates = [(h, t) for h, t in _all_buttons(dlg) if wanted and wanted in _norm(t)]
        enabled = [(h, t) for h, t in candidates if _TA.IsWindowEnabled(h)]
        visible = [(h, t) for h, t in enabled if ui._visible(h)]
        pool = visible or enabled or candidates
        if not pool:
            raise OptionError(
                f"No button containing {label!r}. Available: {[t for _, t in _all_buttons(dlg)]}"
            )
        hwnd, matched = pool[0]
    else:
        hwnd = _find_button(dlg, label)
        if hwnd is None:
            raise OptionError(
                f"No button labelled {label!r}. Available: {[t for _, t in _all_buttons(dlg)]}"
            )
        matched = ui._text(hwnd)
    if not _TA.IsWindowEnabled(hwnd):
        raise OptionError(f"Button {matched!r} is disabled in this dialog state.")
    kind = _button_kind(hwnd)
    want = _want_bool(value)
    if kind in ("radio", "check") and want is not None:
        before = _button_state(hwnd)
        entry = {"kind": kind, "label": matched, "want": bool(want), "before": before}
        if before == want:
            entry.update({"after": before, "ok": True, "skipped": True})
            return entry
        _press(hwnd)
        after = _button_state(hwnd)
        if after != want:
            _TA.SendMessageW(hwnd, BM_SETCHECK_, want, 0)
            _TA.SendMessageW(_TA.GetParent(hwnd), WM_COMMAND_, ui._id(hwnd) & 0xFFFF, hwnd)
            time.sleep(0.2)
            after = _button_state(hwnd)
        entry["after"] = after
        entry["ok"] = after == want
        if not entry["ok"]:
            raise OptionError(
                f"Button {matched!r} stayed {'checked' if after else 'unchecked'} "
                f"(wanted {'checked' if want else 'unchecked'})."
            )
        return entry
    _press(hwnd)
    return {"kind": kind, "label": matched, "ok": True, "pressed": True}


def _all_combos(dlg: int) -> list[int]:
    return [c for c in ui._children(dlg) if ui._class(c) == "ComboBox"]


def _combo_by_label(dlg: int, label: str) -> int | None:
    wanted = _norm(label)
    statics = [c for c in ui._children(dlg) if ui._class(c) == "Static" and ui._visible(c)]
    anchor = next((s for s in statics if _norm(ui._text(s)) == wanted), None)
    if anchor is None:
        return None
    ar = ui._rect(anchor)
    best: tuple[int, int] | None = None
    for c in _all_combos(dlg):
        if not ui._visible(c):
            continue
        cr = ui._rect(c)
        if abs(cr[1] - ar[1]) <= 20 and cr[0] >= ar[2] - 10:
            dist = cr[0] - ar[2]
            if best is None or dist < best[0]:
                best = (dist, c)
    return best[1] if best else None


def _apply_combo(dlg: int, cid: Any, value: Any) -> dict[str, Any]:
    hwnd = None
    for c in _all_combos(dlg):
        if str(ui._id(c)) == str(cid):
            hwnd = c
            break
    if hwnd is None and not str(cid).isdigit():
        hwnd = _combo_by_label(dlg, str(cid))
    if hwnd is None:
        raise OptionError(
            f"No combo {cid!r}. Available combo controls: {[ui._id(c) for c in _all_combos(dlg)]}"
        )
    if not _TA.IsWindowEnabled(hwnd):
        raise OptionError(f"Combo {cid!r} is disabled in this dialog state.")
    items = ui.combo_items(hwnd)
    target = None
    if isinstance(value, int) and not isinstance(value, bool):
        if 0 <= value < len(items):
            target = value
    else:
        if str(value) in items:
            target = items.index(str(value))
        else:
            wanted = _norm(value)
            matches = [i for i, item in enumerate(items) if wanted and (wanted in _norm(item) or _norm(item) in wanted)]
            if len(matches) == 1:
                target = matches[0]
    if target is None:
        raise OptionError(f"Combo {cid!r} has no item matching {value!r}; items={items}")
    before = ui.combo_selected(hwnd)
    if before != target:
        _TA.SendMessageW(hwnd, CB_SETCURSEL_, target, 0)
        _TA.SendMessageW(_TA.GetParent(hwnd), WM_COMMAND_, (CBN_SELCHANGE_ << 16) | (ui._id(hwnd) & 0xFFFF), hwnd)
        time.sleep(0.35)
    after = ui.combo_selected(hwnd)
    if after != target:
        raise OptionError(f"Combo {cid!r} did not switch to {value!r} (selected {after}).")
    return {"kind": "combo", "cid": ui._id(hwnd), "before": before, "after": after,
            "text": items[after] if 0 <= after < len(items) else None, "ok": True}


def _apply_edit(dlg: int, cid: Any, value: Any) -> dict[str, Any]:
    hwnd = None
    for c in ui._children(dlg):
        if ui._class(c) == "Edit" and str(ui._id(c)) == str(cid):
            hwnd = c
            break
    if hwnd is None:
        raise OptionError(f"No edit control with id {cid}.")
    if not _TA.IsWindowEnabled(hwnd):
        raise OptionError(f"Edit {cid} is disabled in this dialog state.")
    before = ui._edit_text(hwnd)
    import prism_dialog as pd

    after = pd.type_text(hwnd, value)
    if not pd._same_text(after, str(value)):
        raise OptionError(f"Edit {cid} is {after!r} after setting {value!r}.")
    return {"kind": "edit", "cid": ui._id(hwnd), "before": before, "after": after, "ok": True}


def _visible_tab_control(dlg: int) -> int | None:
    tab = ui.find_visible(dlg, "SysTabControl32", 2165)
    if tab is not None:
        return tab
    for c in ui._children(dlg):
        if ui._visible(c) and ui._class(c) == "SysTabControl32":
            return c
    return None


def _apply_tab(dlg: int, name: str) -> dict[str, Any]:
    tab = _visible_tab_control(dlg)
    if tab is None:
        raise OptionError(f"Dialog {ui._text(dlg)!r} has no tab control for tab {name!r}.")
    names = tab_names(tab)
    wanted = _norm(name)
    index = next((i for i, n in enumerate(names) if _norm(n) == wanted), None)
    if index is None:
        index = next((i for i, n in enumerate(names) if wanted and wanted in _norm(n)), None)
    if index is None:
        raise OptionError(f"No tab {name!r}; tabs={names}")
    if not select_tab(tab, index):
        raise OptionError(f"Could not switch to tab {name!r} (index {index}, tabs={names}).")
    time.sleep(0.3)
    return {"kind": "tab", "tab": names[index], "index": index, "ok": True}


def apply_options(dlg: int, options: Any) -> list[dict[str, Any]]:
    """Apply label/ID-based option specs to a Parameters dialog."""
    if options is None:
        return []
    pages: list[dict[str, Any]]
    if isinstance(options, dict):
        if any(k in options for k in ("buttons", "button_contains", "combos", "edits", "edit", "tab", "set", "press")):
            pages = [options]
        else:
            raise OptionError("Unrecognized options object. Use {tab, set: {control: value}, press: [button]}.")
    elif isinstance(options, (list, tuple)):
        pages = []
        for item in options:
            if isinstance(item, dict):
                pages.append(item)
            elif isinstance(item, (list, tuple)) and len(item) == 2:
                pages.append({"tab": item[0], **item[1]})
            else:
                raise OptionError(f"Unrecognized option page {item!r}")
    else:
        raise OptionError("options must be an object or list of page objects.")
    applied: list[dict[str, Any]] = []
    for page in pages:
        tab = page.get("tab")
        if tab:
            applied.append(_apply_tab(dlg, str(tab)))
        for label, value in (page.get("buttons") or {}).items():
            applied.append(_apply_button(dlg, str(label), value))
        contains = page.get("button_contains") or {}
        if isinstance(contains, list):
            contains = dict(contains)
        for label, value in contains.items():
            applied.append(_apply_button(dlg, str(label), value, contains=True))
        for cid, value in (page.get("combos") or {}).items():
            applied.append(_apply_combo(dlg, cid, value))
        edits = page.get("edits") or page.get("edit") or {}
        for cid, value in edits.items():
            applied.append(_apply_edit(dlg, cid, value))
        unknown = set(page) - {"tab", "buttons", "button_contains", "combos", "edits", "edit", "set", "press"}
        if unknown:
            raise OptionError(f"Unknown keys {sorted(unknown)} in options. Use tab, set and press.")
        if page.get("set") or page.get("press"):
            import prism_dialog as pd

            for key, value in (page.get("set") or {}).items():
                applied.append(pd.set_control(dlg, str(key), value))
            press = page.get("press") or []
            for key in [press] if isinstance(press, str) else press:
                applied.append(pd.set_control(dlg, str(key), True))
    return applied


# ---------------------------------------------------------------------------
# Analysis session flow

ERROR_WORDS = (
    "error", "cannot", "can't", "unable", "not valid", "not possible", "invalid",
    "requires", "must ", "failed", "no data", "not enough", "too few",
    "错误", "无法", "不能", "失败", "停止",
)


def _looks_like_error(title: str, text: str) -> bool:
    haystack = f"{title} {text}".lower()
    if title.strip().lower() in {"graphpad prism", "prism"}:
        return any(w in haystack for w in ERROR_WORDS)
    return any(w in haystack for w in ERROR_WORDS)


def _dialog_messages(app: ui.PrismApp) -> list[int]:
    return app.dialogs()


def _click_dialog_ok(hwnd: int) -> None:
    ui.click_button_id(hwnd, 1)


def _pump_prompts(app: ui.PrismApp, *, timeout: float = 3.0, accept: bool = True) -> list[dict[str, Any]]:
    """Dismiss non-error follow-up prompts; return records of all prompts seen."""
    prompts: list[dict[str, Any]] = []
    end = time.time() + timeout
    while time.time() < end:
        app.handle_messages()
        hits = app.dialogs()
        if not hits:
            time.sleep(0.2)
            continue
        h = hits[0]
        text = ui.dialog_message_text(h)
        title = ui._text(h)
        record = ui.dialog_summary(h)
        record["error_like"] = _looks_like_error(title, text)
        if record["error_like"]:
            record["action"] = "reported"
            prompts.append(record)
            return prompts
        if accept:
            clicked = ui._click_message_ok(h)
            record["action"] = "clicked" if clicked else "left_open"
            prompts.append(record)
            if not clicked:
                return prompts
            app.wait_dialog_gone(h, timeout=8.0)
            continue
        prompts.append(record)
        return prompts
    return prompts


def _title_sheet(app: ui.PrismApp) -> str:
    if not app.main:
        return ""
    title = ui._text(app.main)
    for suffix in (" - GraphPad Prism",):
        idx = title.find(suffix)
        if idx > 0:
            title = title[:idx]
    if ":" in title:
        title = title.split(":", 1)[1]
    return title.strip()


def result_sheet_titles(app: ui.PrismApp, max_sheets: int = 24, settle: float = 0.55) -> list[str]:
    """Return the Results-sheet titles Prism cycles through (Results section).

    Uses View > Go to Results (620) and View > Go to Sheet > Next (395), which
    is the same navigation a person uses.  Leaves the Results section active.
    """
    if not app.main:
        return []
    app.command(ui.CMD_GO_RESULTS, settle)
    seen: list[str] = []
    for _ in range(max_sheets):
        title = ui._text(app.main)
        if title in seen:
            break
        seen.append(title)
        app.command(ui.cmd("next sheet"), settle)
    return seen


def _sheet_name_from_title(title: str) -> str:
    value = title
    idx = value.find(" - GraphPad Prism")
    if idx > 0:
        value = value[:idx]
    if ":" in value:
        value = value.split(":", 1)[1]
    return value.strip()


def export_results(
    project: str | Path,
    out_dir: str | Path | None = None,
    *,
    max_sheets: int = 12,
    include_text: bool = True,
    max_chars: int = 12000,
) -> list[dict[str, Any]]:
    """Export every Results sheet of a project to CSV in one Prism script.

    Uses Prism's own ``ForEachSheet`` loop (GoTo R,1; ForEachSheet;
    ExportTable "...R_%N.csv"; Next).  The loop count is the number of
    Results sheets, so Prism exports all of them in one pass.
    """
    import graphpad_bridge as gb

    project_path = Path(project).resolve()
    out = Path(out_dir).resolve() if out_dir else project_path.parent / "analysis"
    out.mkdir(parents=True, exist_ok=True)
    for old in out.glob("R_*.csv"):
        try:
            old.unlink()
        except OSError:
            pass
    pzc = out / "export_results.pzc"
    pattern = str(out / "R_%N.csv")
    lines = [
        f'Open "{project_path}"',
        "GoTo R, 1",
        "ForEachSheet",
        f'ExportTable "{pattern}"',
        "Next",
        "Close",
    ]
    log = gb._run_script(lines, pzc, timeout=40.0)
    if "No Errors" not in log:
        raise RuntimeError(f"Prism result export failed: {log[-800:]}")
    sheets: list[dict[str, Any]] = []
    for n in range(1, int(max_sheets) + 1):
        csv_path = out / f"R_{n}.csv"
        if not csv_path.is_file():
            break
        try:
            text = csv_path.read_text(encoding="utf-8-sig", errors="replace")
        except OSError:
            text = ""
        entry: dict[str, Any] = {
            "sheet": n,
            "csv": str(csv_path),
            "rows": len(text.splitlines()),
            "head": text.splitlines()[:5],
            "log_ok": "No Errors" in log,
        }
        if include_text:
            entry["csv_text"] = text[:max_chars]
            entry["truncated"] = len(text) > max_chars
        sheets.append(entry)
    return sheets


def export_pages(project: Path, sheet: int, out: Path, *, max_pages: int = 8, max_chars: int = 8000) -> list[dict[str, Any]]:
    """Every page (tab) of one results sheet.

    The sheet's plain export holds only the page that Prism shows first; the
    multiple comparisons, for example, are on another one.  The script ends at
    the first page that does not exist.
    """
    import graphpad_bridge as gb

    lines = [f'Open "{project}"']
    files = [out / f"R_{sheet}_page{n}.csv" for n in range(1, max_pages + 1)]
    for n, path in enumerate(files, 1):
        path.unlink(missing_ok=True)
        lines += [f"GoTo R, {sheet}, V{n}", f'ExportTable "{path}"']
    try:
        gb._run_script([*lines, "Close"], out / "export_pages.pzc", timeout=40.0)
    except gb.GraphPadError as exc:
        # "No such view" is the expected end; some sheets end with another error
        if "No such view" not in str(exc) and not files[0].is_file():
            raise
    pages = []
    for n, path in enumerate(files, 1):
        if path.is_file():
            text = path.read_text(encoding="utf-8-sig", errors="replace")
            rows = text.splitlines()
            # a fitted curve is a long list of coordinates: name the file, show the beginning
            curve = len(rows) > 60 and all(re.match(r"-?[\d.]+,", r) for r in rows[20:60])
            limit = 300 if curve else max_chars
            pages.append({"page": n, "csv": str(path), "csv_text": text[:limit], "truncated": len(text) > limit, "_all": text})
    return pages


def _draw_graphs(project: Path) -> None:
    """Let Prism show every graph once and save: only then are fitted curves and new graphs written to the file."""
    import tempfile

    import graphpad_bridge as gb
    import prism_format as pf

    count = len(pf.list_graphs(pf.load(project)))
    if not count:
        return
    with tempfile.TemporaryDirectory(prefix="pza_") as tmp:
        gb._run_script(
            [f'Open "{project}"', *(f"GoTo G, {n}" for n in range(1, count + 1)), f'Save "{project}"', "Close"],
            Path(tmp) / "draw.pzc",
        )


def _add_report(out: dict[str, Any], project: Path, sheet: dict[str, Any], name: str, table: int, datasets: Any) -> None:
    """All pages of the new results sheet, and the text for a paper."""
    import prism_report

    shown = Path(sheet["csv"]).read_text(encoding="utf-8-sig", errors="replace")
    try:
        pages = export_pages(project, sheet["sheet"], Path(sheet["csv"]).parent)
    except gb.GraphPadError as exc:
        pages = []
        out.setdefault("warnings", []).append(f"Only the first page of the results could be read: {exc}")
    texts = [page.pop("_all") for page in pages]
    groups = prism_report.table_groups(project, table) if table else []
    if groups and datasets:
        groups = [groups[int(n) - 1] for n in datasets if 0 < int(n) <= len(groups)]
    out["pages"] = pages
    # the page Prism shows first is the main one
    out["report"] = prism_report.build(
        name, out["result_sheet"], [shown, *(t for t in texts if t != shown)], project, groups=groups, summary=out.get("summary")
    )


def add_analysis(
    project: str | Path,
    analysis: str,
    *,
    options: Any = None,
    export: bool = True,
    out_dir: str | Path | None = None,
    max_results: int = 12,
    timeout: float = 30.0,
    reuse_existing: bool = False,
    table: int = 1,
    section: str = "data",
    datasets: Any = None,
    describe: bool = False,
) -> dict[str, Any]:
    """Run one native Prism analysis on the data table of ``project``.

    ``project`` is a .pzfx file (e.g. the project returned by render_graph or
    create_graph); it is modified in place and saved.  Returns option logs,
    result sheet name and (optionally) exported CSV text for every results
    sheet.  The Prism process is hidden and the whole flow is serialised.

    ``table`` is the number of the sheet to analyze, in the data or (for
    processed data) results ``section``; ``datasets`` limits it to some of its
    columns.  ``describe`` only reads the Parameters dialog and changes nothing.
    """
    import prism_dialog as pd

    project_path = Path(project).resolve()
    if not project_path.is_file():
        raise ValueError(f"Project not found: {project_path}")
    _cleanup_remote()
    meta = resolve_analysis(analysis)
    import prism_menu

    command = prism_menu.analysis(meta["name"])
    out: dict[str, Any] = {
        "ok": False,
        "project": str(project_path),
        "analysis": {"name": meta["name"], "label": meta["label"], "command": command},
        "options_spec": options,
    }
    applied: list[dict[str, Any]] = []
    params = None
    with ui.PrismApp(str(project_path), timeout=90.0) as app:
        # Work on the first data table, like a person clicking the Data sheet.
        pd.go_to(app, section, int(table))
        title_before = _title_sheet(app)
        out["title_before"] = title_before
        app.command(command, 0.2)
        end = time.time() + timeout
        while time.time() < end:
            app.handle_messages()
            hits = app.dialogs()
            if not hits:
                time.sleep(0.2)
                continue
            h = hits[0]
            title = ui._text(h)
            if title == "Analyze Data":
                # The command pre-selects the analysis and all data sets.
                if datasets is not None:
                    out["datasets"] = pd.set_control(h, "#2047", datasets)["after"]
                pd._close(app, h, "ok", timeout=30.0)
                continue
            if title.startswith("Parameters:"):
                params = h
                break
            text = ui.dialog_message_text(h)
            if "preferences file" in text.lower():
                app.handle_messages()
                continue
            if "already performed" in text.lower() or ui.find_visible(h, "Button", 1587) is not None:
                # Repeated analysis prompt: Prism asks whether to make a new
                # Results sheet or change the existing analysis.
                prompt = ui.dialog_summary(h)
                prompt["action"] = "reuse_existing" if reuse_existing else "new_results_sheet"
                out.setdefault("dialogs", []).append(prompt)
                radio = ui.find_visible(h, "Button", 1588 if reuse_existing else 1587)
                if radio is not None and not _button_state(radio):
                    ui.click_center(radio)
                    time.sleep(0.2)
                _click_dialog_ok(h)
                app.wait_dialog_gone(h, timeout=10.0)
                continue
            record = ui.dialog_summary(h)
            record["error_like"] = _looks_like_error(title, text)
            out["unexpected_dialogs"] = [record]
            raise RuntimeError(
                f"Unexpected Prism dialog before the Parameters dialog: {record}"
            )
        if params is None:
            raise TimeoutError(
                "Prism did not show a Parameters dialog for "
                f"{meta['label']!r} within {timeout:g}s."
            )
        out["dialog_title"] = ui._text(params)
        if describe:
            if options:
                out["applied_options"] = apply_options(params, options)
            out.update(pd._describe_open(params))
            out["ok"] = True
            out.pop("options_spec")
            pd._close(app, params, "cancel")
            app.close()
            _cleanup_remote()
            return out
        if options:
            applied = apply_options(params, options)
        out["applied_options"] = applied
        # The dialog's own explanation of what will be performed.
        try:
            out["summary"] = [
                ui._text(c)
                for c in ui._children(params)
                if ui._visible(c)
                and ui._class(c) == "Static"
                and ("Prism will" in ui._text(c) or "Based on" in ui._text(c))
            ]
        except Exception:
            pass
        pd._close(app, params, "ok", timeout=90.0)
        out["prompts"] = _pump_prompts(app, timeout=3.0)
        if any(p.get("error_like") for p in out["prompts"]):
            bad = next(p for p in out["prompts"] if p.get("error_like"))
            raise RuntimeError(f"Prism reported an error: {bad.get('title')}: {bad.get('text')}")
        time.sleep(0.6)
        title_after = _title_sheet(app)
        out["title_after"] = title_after
        if title_after == title_before:
            raise RuntimeError(
                "The analysis command ran but Prism did not switch to a new Results sheet "
                f"(title remained {title_after!r})."
            )
        out["result_sheet"] = title_after
        if not app.save(timeout=30.0):
            raise RuntimeError("Prism did not save the project with the new analysis.")
        if app.compatibility_notes:
            out["warnings"] = app.compatibility_notes
        app.close()
    out["ok"] = True
    try:
        _draw_graphs(Path(project_path))
    except Exception as exc:
        out.setdefault("warnings", []).append(f"The graphs were not redrawn, fitted curves may be missing: {exc}")
    if export:
        try:
            sheets = export_results(
                project_path,
                out_dir,
                max_sheets=int(max_results),
                max_chars=6000,
            )
        except Exception as exc:
            out["export_error"] = f"{type(exc).__name__}: {exc}"
            sheets = []
        out["results"] = sheets
        out["result_sheets"] = len(sheets)
        if sheets:
            out["csv_files"] = [s["csv"] for s in sheets]
            # Results sheets are ordered by creation; a newly added analysis is
            # normally the last sheet in the Results section.
            out["newest_csv"] = sheets[-1]["csv"]
            try:
                _add_report(out, project_path, sheets[-1], meta["name"], int(table) if section == "data" else 0, datasets)
            except Exception as exc:
                out.setdefault("warnings", []).append(f"No report text: {type(exc).__name__}: {exc}. Write it from the results (topic 'reporting').")
    _cleanup_remote()
    return out
