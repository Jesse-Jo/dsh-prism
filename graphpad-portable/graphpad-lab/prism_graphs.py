#!/usr/bin/env python3
"""List native graph types and create graphs in Prism.

Prism's script language cannot create a graph.  The bridge therefore writes the
data as a project and lets the installed Prism make the graph in its own hidden
"Create New Graph" dialog, as a person would.  The choice is always made from
what that dialog offers for the actual data, never from the catalog.

``catalog/graph_catalog.json`` only
tells callers beforehand what the dialog offers for each kind of data table.
"""

from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any

import prism_analysis as pa
import prism_tables as pt
import prism_ui as ui

ROOT = Path(__file__).resolve().parent
CATALOG_PATH = ROOT / "catalog" / "graph_catalog.json"
GENERATED_DIR = ROOT / "generated_templates"

FAMILY_COMBO = 1453
PLOT_COMBOS = (1983, 1809)  # what to plot (mean, median...), and with which error


def _g(name: str, values: list[Any]) -> dict[str, Any]:
    return {"name": name, "values": values}


_SUM = {"mean": [4.0, 5.0, 7.0], "error": [0.4, 0.5, 0.6], "n": [4, 4, 4]}
_REP = [[3, 4, 5, 4], [5, 6, 7, 6], [6, 8, 7, 9]]

#: Table layouts and example data for the graph catalog.
LAYOUTS: dict[str, dict[str, Any]] = {
    "oneway": {
        "table_type": "OneWay", "label": "Column table",
        "data": {"groups": [_g("A", [3, 4, 5, 4, 6]), _g("B", [6, 7, 8, 7, 5]), _g("C", [2, 3, 4, 3, 5])]},
    },
    "xy_single": {
        "table_type": "XY", "label": "XY table, one Y value per cell",
        "data": {"x": [1, 2, 3], "y": [_g("A", [3, 5, 6]), _g("B", [2, 3, 5])]},
    },
    "xy_replicates": {
        "table_type": "XY", "label": "XY table with replicates",
        "data": {"x": [1, 2, 3], "y": [_g("A", _REP), _g("B", _REP)]},
    },
    "xy_summary": {
        "table_type": "XY", "label": "XY table of means with entered error values (y_format)",
        "data": {"x": [1, 2, 3], "y_format": "sd_n", "y": [{"name": "A", **_SUM}, {"name": "B", **_SUM}]},
    },
    "twoway_single": {
        "table_type": "TwoWay", "label": "Grouped table, one value per cell",
        "data": {"row_titles": ["r1", "r2", "r3"], "groups": [_g(n, [3, 5, 6]) for n in "ABCD"]},
    },
    "twoway_replicates": {
        "table_type": "TwoWay", "label": "Grouped table with replicates",
        "data": {"row_titles": ["r1", "r2", "r3"], "groups": [_g(n, _REP) for n in "ABCD"]},
    },
    "twoway_summary": {
        "table_type": "TwoWay", "label": "Grouped table of means with entered error values (y_format)",
        "data": {"row_titles": ["r1", "r2", "r3"], "y_format": "sd_n", "groups": [{"name": n, **_SUM} for n in "ABCD"]},
    },
    "contingency": {
        "table_type": "Contingency", "label": "Contingency table",
        "data": {"row_titles": ["Drug", "Placebo"], "groups": [_g("Alive", [30, 18]), _g("Dead", [5, 17])]},
    },
    "survival": {
        "table_type": "Survival", "label": "Survival table",
        "data": {"groups": [
            {"name": "A", "times": [5, 8, 12, 15], "events": [1, 0, 1, 1]},
            {"name": "B", "times": [3, 6, 7, 11], "events": [1, 1, 0, 1]},
        ]},
    },
    "parts_of_whole": {
        "table_type": "PartsOfWhole", "label": "Parts-of-whole table",
        "data": {"categories": ["a", "b", "c"], "values": [20, 30, 50]},
    },
    "nested": {
        "table_type": "Nested", "label": "Nested table",
        "data": {"groups": [
            {"name": "M1", "subgroups": [_g("R1", [21, 26, 22]), _g("R2", [18, 25, 20])]},
            {"name": "M2", "subgroups": [_g("R1", [31, 36, 32]), _g("R2", [28, 35, 30])]},
        ]},
    },
    "multiple_variables": {
        "table_type": "MultipleVariables", "label": "Multiple variables table",
        "data": {"variables": [_g("Age", [31, 45, 50, 62]), _g("Weight", [3, 4, 6, 7]), _g("Dose", [1, 2, 3, 2]), _g("Sex", ["F", "M", "F", "M"])]},
    },
}
_BY_TYPE = {
    "OneWay": "oneway", "Contingency": "contingency", "Survival": "survival", "PartsOfWhole": "parts_of_whole",
    "Nested": "nested", "MultipleVariables": "multiple_variables",
}


class GraphSpecError(ValueError):
    """The requested graph does not exist in Prism for these data."""


def clean_label(text: str) -> str:
    """A dialog label as a person reads it."""
    return re.sub(r"\s+", " ", str(text).replace("&&", "&").replace("\xa0", " ")).strip()


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", clean_label(text).lower().replace("&", " and ")).strip("_")


def layout_for_table(table: pt.Table) -> str:
    if table.type in _BY_TYPE:
        return _BY_TYPE[table.type]
    return layout_key(table.type, replicates=table.n_sub > 1, summary=bool(table.y_format))


def layout_key(table_type: str, *, replicates: bool = False, summary: bool = False) -> str:
    kind = pt.canonical_type(table_type)
    if kind in _BY_TYPE:
        return _BY_TYPE[kind]
    return f"{'xy' if kind == 'XY' else 'twoway'}_{'summary' if summary else 'replicates' if replicates else 'single'}"


# ---------------------------------------------------------------------------
# catalog


def load_catalog() -> dict[str, Any]:
    try:
        catalog = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        catalog = {}
    if not catalog.get("layouts"):
        raise GraphSpecError(f"The graph catalog {CATALOG_PATH} is missing. Download PrismMCP again.")
    return catalog


def describe_layout(layout: str) -> dict[str, Any]:
    entry = (load_catalog().get("layouts") or {}).get(layout)
    if not entry:
        raise GraphSpecError(f"The graph catalog has no entry for {layout!r}. Download PrismMCP again.")
    return {
        "layout": layout,
        "table_type": entry["table_type"],
        "label": LAYOUTS[layout]["label"],
        "families": entry["families"],
    }


def catalog_meta() -> dict[str, Any]:
    try:
        data = load_catalog()
    except GraphSpecError as exc:
        return {"error": str(exc)}
    return {
        "prism_version": data.get("prism_version"),
        "generated_at": data.get("generated_at"),
        "layouts": sorted(data["layouts"]),
        "graph_types": sum(len(f["graph_types"]) for e in data["layouts"].values() for f in e["families"]),
        "path": str(CATALOG_PATH),
    }


def list_generated_templates() -> list[str]:
    return sorted(str(p) for p in GENERATED_DIR.glob("*.pzfx")) if GENERATED_DIR.is_dir() else []


# ---------------------------------------------------------------------------
# the Create New Graph dialog


def _tab_list(dlg: int) -> tuple[int | None, list[str]]:
    tab = ui.find_visible(dlg, "SysTabControl32", 2165)
    return (tab, pa.tab_names(tab)) if tab is not None else (None, [""])


def _open_tab(tab: int | None, index: int) -> None:
    if tab is not None:
        pa.select_tab(tab, index)
        time.sleep(0.35)


def plot_choices(dlg: int) -> list[dict[str, Any]]:
    """Contents of the summary lists that belong to the chosen graph type."""
    out = []
    for cid in PLOT_COMBOS:
        combo = ui.find_visible(dlg, "ComboBox", cid)
        if combo is None:
            continue
        items = ui.wait_until(lambda c=combo: ui.combo_items(c), timeout=2.0) or []
        at = ui.combo_selected(combo)
        if items:
            out.append({"id": cid, "items": [clean_label(i) for i in items], "default": clean_label(items[at]) if 0 <= at < len(items) else None})
    return out


def probe_dialog(dlg: int) -> list[dict[str, Any]]:
    """Everything the open Create New Graph dialog offers, by family and tab."""
    combo = ui.wait_for_combo(dlg, FAMILY_COMBO, timeout=15.0)
    families = []
    for family in list(ui.combo_items(combo)):
        ui.combo_select_matching(combo, family)
        time.sleep(0.6)
        types, seen = [], set()
        tab, names = _tab_list(dlg)
        for i, name in enumerate(names):
            _open_tab(tab, i)
            for icon in ui.dialog_icons(dlg):
                ui.click_center(icon)
                time.sleep(0.25)
                label = clean_label(ui.graph_type_label(dlg))
                if not label or (label, name) in seen:
                    continue
                seen.add((label, name))
                entry: dict[str, Any] = {"graph_type": label}
                if name:
                    entry["tab"] = clean_label(name)
                choices = plot_choices(dlg)
                if choices:
                    entry["plot_options"] = choices[-1]["items"]
                    entry["default_plot"] = choices[-1]["default"]
                    if len(choices) > 1:
                        entry["plot_kinds"] = choices[0]["items"]
                        entry["default_plot_kind"] = choices[0]["default"]
                types.append(entry)
        if types:
            families.append({"family": family, "graph_types": types})
    return families


def offered_types(dlg: int) -> list[str]:
    """Graph types of the chosen family, over all tabs."""
    out: list[str] = []
    tab, names = _tab_list(dlg)
    for i, _ in enumerate(names):
        _open_tab(tab, i)
        out += [t for t in map(clean_label, ui.list_graph_types(dlg)) if t and t not in out]
    return out


def _choose_type(dlg: int, graph_type: str) -> tuple[str, str]:
    """Click the wanted graph type, looking through all tabs."""
    wanted = ui.norm_label(graph_type)
    offered: list[tuple[int, str, str]] = []
    tab, names = _tab_list(dlg)
    for i, name in enumerate(names):
        _open_tab(tab, i)
        for icon in ui.dialog_icons(dlg):
            ui.click_center(icon)
            time.sleep(0.25)
            label = clean_label(ui.graph_type_label(dlg))
            if ui.norm_label(label) == wanted:
                return label, clean_label(name)
            if label:
                offered.append((i, clean_label(name), label))
    near = [o for o in offered if wanted and (wanted in ui.norm_label(o[2]) or ui.norm_label(o[2]) in wanted)]
    if len({o[2] for o in near}) == 1:
        _open_tab(tab, near[0][0])
        ui.select_graph_type_matching(dlg, near[0][2])
        return near[0][2], near[0][1]
    raise GraphSpecError(
        f"Prism offers no graph type {graph_type!r} for these data in this family. Offered: "
        f"{list(dict.fromkeys(o[2] for o in offered)) or 'nothing'}."
    )


def _choose_plot(dlg: int, plot: str) -> list[str]:
    """Pick 'Mean with SEM', or 'Median and Error / Range' for two lists."""
    chosen = []
    for part in [p.strip() for p in str(plot).split("/") if p.strip()]:
        choices = plot_choices(dlg)
        wanted = ui.norm_label(part)
        hit = next(((c["id"], i) for c in choices for i in c["items"] if ui.norm_label(i) == wanted), None)
        if hit is None:
            near = [(c["id"], i) for c in choices for i in c["items"] if wanted and wanted in ui.norm_label(i)]
            hit = near[0] if len(near) == 1 else None
        if hit is None:
            raise GraphSpecError(
                f"Plot option {part!r} is not offered for this graph type. "
                f"Options: {[i for c in choices for i in c['items']] or 'none, omit plot'}."
            )
        combo = ui.find_visible(dlg, "ComboBox", hit[0])
        ui.combo_select_matching(combo, hit[1])
        time.sleep(0.35)
        if clean_label(ui.combo_items(combo)[ui.combo_selected(combo)]) != hit[1]:
            raise GraphSpecError(f"Prism did not accept the plot option {hit[1]!r}.")
        chosen.append(hit[1])
    return chosen


def make_graph(
    app: ui.PrismApp, *, family: str | None, graph_type: str | None, plot: str | None = None, options: "dict[str, Any] | None" = None,
) -> dict[str, Any]:
    """Create one graph of the first data table in an open project."""
    dlg = ui.open_create_graph_dialog(app, timeout=30.0)
    combo = ui.wait_for_combo(dlg, FAMILY_COMBO, timeout=15.0)
    if family:
        try:
            ui.combo_select_matching(combo, family)
        except ValueError as exc:
            raise GraphSpecError(f"Unknown graph family {family!r}: {exc}") from None
        time.sleep(0.6)
    chosen: dict[str, Any] = {"family": ui.combo_items(combo)[ui.combo_selected(combo)]}
    if graph_type:
        chosen["graph_type"], tab = _choose_type(dlg, graph_type)
        if tab:
            chosen["tab"] = tab
    else:
        if not ui.dialog_icons(dlg):
            raise GraphSpecError(f"Prism offers no {chosen['family']} graph for these data.")
        chosen["graph_type"] = clean_label(ui.graph_type_label(dlg))
    if plot:
        _choose_plot(dlg, plot)
    now = []
    for c in plot_choices(dlg):
        now.append(c["default"])
    chosen["plot"] = " / ".join(p for p in now if p) or None
    import prism_dialog as pd

    if options:
        chosen["options"] = [pd.set_control(dlg, key, value) for key, value in options.items()]
    try:
        messages = pd._close(app, dlg, "ok", timeout=40.0)
    except pd.DialogError as exc:
        raise GraphSpecError(str(exc)) from exc
    if messages:
        chosen["messages"] = [m.get("text") for m in messages]
    time.sleep(0.6)
    unknown = app.unknown_dialogs()
    if unknown:
        raise GraphSpecError(f"Prism asked something unexpected while creating the graph: {unknown}")
    return chosen
