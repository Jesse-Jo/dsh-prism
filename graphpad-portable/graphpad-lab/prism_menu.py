#!/usr/bin/env python3
"""Menu command ids of the installed Prism, looked up by their menu names.

The bridge sends Prism menu commands by number (WM_COMMAND).  The numbers below are those of Prism 10.1.2; another build
may renumber items when menus change.  So every number is looked up by its menu path in the menu resources of the Prism
program file itself (no Prism has to run; about 0.02 s).  The running Prism cannot be asked instead: a hidden window keeps
its first menu bar, so the menus of graph sheets are never shown there.  Items the file does not have keep the 10.1.2
number, and ``report()`` says which (``prism_status`` shows it).

    python prism_menu.py      # which commands were found, changed or missing in the installed Prism
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import json
import os
import re
import sys
import threading
from typing import Any

# key: (number in Prism 10.1.2, menu paths to look for).  Paths are as in the program file's menus (resource 368 is
# the main menu, 2200 the right-click menus; "&" removed, shortcut text cut off).
COMMANDS: dict[str, tuple[int, tuple[str, ...]]] = {
    "open": (102, ("File > Open...",)),
    "close": (103, ("File > Close",)),
    "save": (104, ("File > Save",)),
    "export": (108, ("File > Export...",)),
    "exit": (110, ("File > Exit Prism",)),
    "merge": (111, ("File > Merge...",)),
    "run script": (616, ("File > Run Script > Open Script File...", "Tools > Run Script...")),
    "go data": (619, ("View > Go to Section > Data",)),
    "go results": (620, ("View > Go to Section > Results",)),
    "go graph": (621, ("View > Go to Section > Graph",)),
    "go layout": (622, ("View > Go to Section > Page Layout",)),
    "go info": (623, ("View > Go to Section > Info",)),
    "next sheet": (395, ("View > Go to Sheet > Next",)),
    "first sheet": (10400, ("View > Go to Sheet > Sheet 1",)),  # sheet n is this + n - 1
    "analyze data": (6009, ("Analyze > Analyze Data...",)),
    "new analysis": (656, ("Insert > New Analysis...",)),
    "new graph": (657, ("Insert > New Graph of Existing Data...",)),
    "new layout": (658, ("Insert > New Layout...",)),
    "new data table": (20008, ("Insert > New Data Table (No Automatic Graph)...",)),
    "duplicate sheet": (660, ("Insert > Duplicate Current Sheet",)),
    "duplicate family": (661, ("Insert > Duplicate Family...",)),
    "pairwise comparisons": (692, ("Insert > Pairwise Comparisons",)),
    "embedded table": (617, ("Insert > Embedded Table...",)),
    "reorder sheets": (609, ("Edit > Reorder Sheets...",)),
    "rename sheet": (613, ("Edit > Rename Sheet(s)...",)),
    "format data table": (3501, ("Change > Format Data Table...",)),
    "number format": (383, ("Change > Number Format...",)),
    "equalize graph sizes": (713, ("Arrange > Equalize Graph Sizes...",)),
    # Graph commands are only in the right-click menu of a graph, under other names.
    "format graph": (611, ("Graph1 > Symbols and Lines...", "Graph > Symbols  Lines...")),
    "format axes": (637, ("Graph > X Axis...",)),
    "change graph type": (604, ("Graph1 > Graph Type...", "Graph > Graph Type...")),
}

# Analyses: the last part of their path under Analyze, as in Prism 10.1.2.  The group above it is ignored, so a moved
# item is still found.
ANALYSES: dict[str, str] = {
    "transform": "Transform", "transform_concentrations": "Transform Concentrations (X)", "normalize": "Normalize",
    "prune_rows": "Prune Rows", "remove_baseline": "Remove Baseline and Column Math", "transpose": "Transpose X and Y",
    "fraction_of_total": "Fraction of Total", "identify_outliers": "Identify Outliers",
    "extract_and_rearrange": "Extract and Rearrange", "select_and_transform": "Select and Transform",
    "descriptive_statistics": "Descriptive Statistics", "row_statistics": "Row Statistics", "correlation": "Correlation",
    "frequency_distribution": "Frequency Distribution", "normality": "Normality and Lognormality Tests",
    "compare_observed_expected": "Compare Observed Distribution with Expected", "area_under_curve": "Area Under Curve",
    "pca": "Principal Component Analysis (PCA)", "stack_of_p_values": "Analyze a Stack of P Values",
    "nonlinear_regression": "Nonlinear Regression (Curve Fit)", "interpolate_standard_curve": "Interpolate a Standard Curve",
    "simple_linear_regression": "Simple Linear Regression", "simple_logistic_regression": "Simple Logistic Regression",
    "spline_lowess": "Fit Spline/LOWESS", "deming_regression": "Deming (Model II) Linear Regression",
    "multiple_linear_regression": "Multiple Linear Regression", "multiple_logistic_regression": "Multiple Logistic Regression",
    "plot_function": "Plot a Function", "cox_regression": "Cox Proportional Hazards Regression",
    "t_tests": "T Tests (and Nonparametric Tests)", "one_sample_t": "One Sample T and Wilcoxon Test",
    "one_way_anova": "One-way ANOVA (and Nonparametric or Mixed)", "two_way_anova": "Two-way ANOVA (or Mixed Model)",
    "three_way_anova": "Three-way ANOVA (or Mixed Model)", "multiple_t_tests": "Multiple T Tests (and Nonparametric Tests)",
    "nested_t_test": "Nested T Test", "nested_one_way_anova": "Nested One-way ANOVA",
    "chi_square": "Chi-square (and Fisher’s Exact) Test", "bland_altman": "Bland-Altman Method Comparison",
    "roc_curve": "ROC Curve", "kaplan_meier": "Simple survival analysis (Kaplan-Meier)", "simulate_xy": "Simulate XY Data",
    "simulate_column": "Simulate Column Data", "simulate_contingency": "Simulate 2x2 Contingency Table",
}

_lock = threading.Lock()
_cache: dict[tuple[str, float], list[tuple[str, int]]] = {}
_used: dict[str, dict[str, Any]] = {}  # what lookups gave, for report()


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", text.lower().replace("’", "'")).strip()


def menu_items(exe: str) -> list[tuple[str, int]]:
    """(path, id) of every item in the menus of *exe*, read from its resources."""
    key = (exe, os.path.getmtime(exe))
    with _lock:
        if key in _cache:
            return _cache[key]
        rows: list[tuple[str, int]] = []
        if os.name == "nt":
            rows = _read(exe)
        _cache[key] = rows
        return rows


def _read(exe: str) -> list[tuple[str, int]]:
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    u32 = ctypes.WinDLL("user32")
    k32.LoadLibraryExW.restype = ctypes.c_void_p
    k32.LoadLibraryExW.argtypes = [wt.LPCWSTR, ctypes.c_void_p, wt.DWORD]
    k32.FreeLibrary.argtypes = [ctypes.c_void_p]
    callback = ctypes.WINFUNCTYPE(wt.BOOL, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)
    k32.EnumResourceNamesW.argtypes = [ctypes.c_void_p, ctypes.c_void_p, callback, ctypes.c_void_p]
    u32.LoadMenuW.restype = ctypes.c_void_p
    u32.LoadMenuW.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    u32.GetSubMenu.restype = ctypes.c_void_p
    u32.GetSubMenu.argtypes = [ctypes.c_void_p, ctypes.c_int]
    u32.GetMenuItemCount.argtypes = [ctypes.c_void_p]
    u32.GetMenuItemID.argtypes = [ctypes.c_void_p, ctypes.c_int]
    u32.GetMenuItemID.restype = ctypes.c_uint
    u32.GetMenuStringW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_wchar_p, ctypes.c_int, ctypes.c_uint]
    u32.DestroyMenu.argtypes = [ctypes.c_void_p]

    module = k32.LoadLibraryExW(exe, None, 0x2 | 0x20)  # as a data file and image resource: nothing runs
    if not module:
        return []
    try:
        names: list[int] = []
        found = callback(lambda _m, _t, name, _l: names.append(name) or True)
        k32.EnumResourceNamesW(module, ctypes.c_void_p(4), found, None)  # RT_MENU

        def walk(menu: int, path: tuple[str, ...]) -> list[tuple[str, int]]:
            out = []
            for i in range(max(0, u32.GetMenuItemCount(menu))):
                buf = ctypes.create_unicode_buffer(256)
                u32.GetMenuStringW(menu, i, buf, 256, 0x400)
                name = buf.value.replace("&", "").split("\t")[0].strip()
                sub = u32.GetSubMenu(menu, i)
                if sub:
                    out += walk(sub, (*path, name))
                elif name:
                    out.append((" > ".join((*path, name)), int(u32.GetMenuItemID(menu, i))))
            return out

        rows: list[tuple[str, int]] = []
        for name in names:
            menu = u32.LoadMenuW(module, ctypes.c_void_p(name))
            if menu:
                rows += walk(menu, ())
                u32.DestroyMenu(menu)
        return rows
    finally:
        k32.FreeLibrary(module)


def _exe() -> str | None:
    try:
        import prism_settings

        return prism_settings.find_prism()
    except Exception:
        return None


def _find(paths: tuple[str, ...], exe: str | None, last_only: bool = False) -> int | None:
    if not exe or not os.path.isfile(exe):
        return None
    wanted = {_norm(p) for p in paths}
    rows = menu_items(exe)
    if last_only:
        ids = {cid for path, cid in rows if path.startswith("Analyze > ") and _norm(path.split(" > ")[-1]) in wanted}
    else:
        ids = {cid for path, cid in rows if _norm(path) in wanted}
    return ids.pop() if len(ids) == 1 else None


def cmd(key: str, exe: str | None = None) -> int:
    """The command id of *key* (a key of COMMANDS) in the installed Prism, or its 10.1.2 number."""
    tested, paths = COMMANDS[key]
    found = _find(paths, exe or _exe())
    _used[key] = {"tested": tested, "found": found}
    return tested if found is None else found


def analysis(name: str, exe: str | None = None) -> int:
    """The Analyze menu command of an analysis (a key of ANALYSES)."""
    import prism_analysis

    tested = int(prism_analysis.ANALYSIS_COMMANDS[name])
    label = ANALYSES.get(name)
    found = _find((label,), exe or _exe(), last_only=True) if label else None
    _used[f"analysis {name}"] = {"tested": tested, "found": found}
    return tested if found is None else found


def report(exe: str | None = None) -> dict[str, Any]:
    """Every command and analysis: changed numbers and items not found (they use the 10.1.2 number)."""
    exe = exe or _exe()
    changed, missing = [], []
    for key in COMMANDS:
        tested, found = COMMANDS[key][0], cmd(key, exe)
        if _used[key]["found"] is None:
            missing.append(key)
        elif found != tested:
            changed.append({"command": key, "prism_10_1_2": tested, "here": found})
    import prism_analysis

    for name in prism_analysis.ANALYSIS_COMMANDS:
        found = analysis(name, exe)
        if _used[f"analysis {name}"]["found"] is None:
            missing.append(f"analysis {name}")
        elif found != prism_analysis.ANALYSIS_COMMANDS[name]:
            changed.append({"command": f"analysis {name}", "prism_10_1_2": prism_analysis.ANALYSIS_COMMANDS[name], "here": found})
    return {
        "source": exe,
        "items_read": len(menu_items(exe)) if exe and os.path.isfile(exe) else 0,
        "changed": changed,
        "not_found": missing,
    }


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(report(sys.argv[1] if len(sys.argv) > 1 else None), indent=1, ensure_ascii=False))
