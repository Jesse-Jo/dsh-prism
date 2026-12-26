#!/usr/bin/env python3
"""Check the look of a finished graph against the figure rules of journals.

The rules come from the research figure guide of Nature and from Weissgerber et
al. (PLOS Biology 2015); limits that are this tool's own say so.  Settings are
read from the project, sizes and colors from Prism's export.  What only eyes
can judge is asked as questions, next to a good example made with Prism.
"""

from __future__ import annotations

import colorsys
import re
import tempfile
from pathlib import Path
from typing import Any

import graphpad_bridge as gb
import prism_compare as pc
import prism_format as pf
import prism_project as pp
import prism_report

NATURE = "https://research-figure-guide.nature.com/figures/preparing-figures-our-specifications/"
PLOS = "https://doi.org/10.1371/journal.pbio.1002128"
WONG = "https://doi.org/10.1038/nmeth.1618"
EXAMPLES = Path(__file__).resolve().parent / "examples" / "figures"
#: Wong, Nat Methods 8, 441 (2011); yellow is left out because it is weak on white.
PALETTE = ["#0072b2", "#d55e00", "#009e73", "#e69f00", "#56b4e9", "#cc79a7", "#000000"]
WIDE, HIGH = 183.0, 170.0  # mm, the largest figure in Nature
SMALLEST, LARGEST = 5.0, 7.0  # pt, text in Nature
_PLACEHOLDER = re.compile(r"(X ?Title|Y\d? ?Title|Title|Data \d+|Graph \d+)?$", re.I)
#: a unit, a word that is one, or a quantity without a unit
_UNIT = re.compile(r"[(\[%/]|\b(seconds?|minutes?|hours?|days?|weeks?|months?|years?|fold|ratio|relative|normali[sz]ed|log\d*|index|score|number|count|rank)\b", re.I)
_BARS = ("bar", "points_and_bar")

# Machado, Oliveira & Fernandes 2009, severity 1, on linear RGB
_BLIND = {
    "deuteranopia": ((0.367322, 0.860646, -0.227968), (0.280085, 0.672501, 0.047413), (-0.011820, 0.042940, 0.968881)),
    "protanopia": ((0.152286, 1.052583, -0.204868), (0.114503, 0.786281, 0.099216), (-0.003882, -0.048116, 1.051998)),
}


def _rgb(text: "str | None") -> "tuple[int, int, int] | None":
    m = re.fullmatch(r"#([0-9a-f]{2})([0-9a-f]{2})([0-9a-f]{2})", text or "")
    return tuple(int(x, 16) for x in m.groups()) if m else None  # type: ignore[return-value]


_LINEAR = [(c / 255 / 12.92) if c <= 10 else ((c / 255 + 0.055) / 1.055) ** 2.4 for c in range(256)]


def _seen(rgb: tuple[int, int, int], kind: str) -> tuple[int, int, int]:
    """The color as a person with this color blindness sees it."""
    lin = [_LINEAR[c] for c in rgb]
    out = []
    for row in _BLIND[kind]:
        v = min(1.0, max(0.0, sum(a * b for a, b in zip(row, lin))))
        out.append(round(255 * (12.92 * v if v <= 0.0031308 else 1.055 * v ** (1 / 2.4) - 0.055)))
    return tuple(out)  # type: ignore[return-value]


def _hue(rgb: tuple[int, int, int]) -> str:
    h, s, _v = colorsys.rgb_to_hsv(*(c / 255 for c in rgb))
    if s < 0.4:
        return "gray"
    return "red" if h < 12 / 360 or h > 345 / 360 else "green" if 80 / 360 < h < 155 / 360 else "other"


def _contrast(rgb: tuple[int, int, int]) -> float:
    """Contrast against white paper (WCAG)."""
    return 1.05 / (0.2126 * _LINEAR[rgb[0]] + 0.7152 * _LINEAR[rgb[1]] + 0.0722 * _LINEAR[rgb[2]] + 0.05)


def _merge(into: dict[str, Any], more: dict[str, Any]) -> None:
    for key, value in more.items():
        if key == "datasets":
            into.setdefault(key, []).extend(value)
        elif isinstance(value, dict):
            into.setdefault(key, {}).update(value)
        else:
            into[key] = value


class _Findings(list):
    def put(self, level: str, what: str, fix: "dict[str, Any] | None" = None, how: "str | None" = None, rule: "str | None" = None) -> None:
        item: dict[str, Any] = {"level": level, "finding": what}
        for key, value in (("fix", fix), ("how", how), ("rule", rule)):
            if value:
                item[key] = value
        self.append(item)


def _texts(d: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    """Every text that is shown, with the key that format_graph uses for it."""
    out = [(k, d[k]) for k in ("title", "x_title", "y_title", "y2_title", "x_axis", "y_axis", "y2_axis") if k in d and d[k].get("show")]
    if d.get("legend") and (not d.get("datasets") or any(s.get("legend") for s in d["datasets"])):
        out.append(("legend", d["legend"][0]))
    return out


def _check_texts(d: dict[str, Any], f: _Findings) -> None:
    texts = [(k, t) for k, t in _texts(d) if "size" in t]
    small = {k: {"size": 6} for k, t in texts if t["size"] < SMALLEST}
    if small:
        f.put("must", f"Text below {SMALLEST:g} pt at the exported size: {', '.join(small)}.", small, rule=NATURE)
    large = {k: {"size": 7 if k.endswith("title") else 6} for k, t in texts if t["size"] > LARGEST}
    if large:
        sizes = ", ".join(f"{k} {next(t['size'] for n, t in texts if n == k):g}" for k in large)
        f.put(
            "consider", f"Text larger than the {SMALLEST:g}-{LARGEST:g} pt of a printed journal figure (pt: {sizes}). Right for slides; for a paper, set it together with the width of the graph.",
            large, rule=NATURE,
        )
    added = d.get("added") or {}
    sizes = [s for s in added.get("text_sizes", []) if isinstance(s, (int, float))]
    if sizes and (max(sizes) > LARGEST or min(sizes) < SMALLEST):
        f.put(
            "consider", f"Added texts (P values, asterisks, notes) are {min(sizes):g}-{max(sizes):g} pt; Nature prints {SMALLEST:g}-{LARGEST:g} pt.",
            how="Brackets from Prism's 'pairwise comparisons': run that command again with steps (topic 'dialogs') for 6 pt and 1/2 pt lines. Own texts: give 'size' in 'add'.", rule=NATURE,
        )
    if any("✱" in t or "*" in t for t in added.get("texts", [])):
        f.put("consider", "Asterisks are shown instead of P values.", how="Exact P values say more; if asterisks stay, explain them in the legend.", rule=NATURE)
    fonts = {t.get("font", "Arial") for _, t in texts}
    if len(fonts) > 1 or not fonts <= {"Arial", "Helvetica"}:
        f.put("should", f"Fonts in use: {', '.join(sorted(fonts))}. Use Arial or Helvetica everywhere.", {k: {"font": "Arial"} for k, _ in texts}, rule=NATURE)
    colored = [k for k, t in texts if (c := _rgb(t.get("color") or t.get("label_color"))) and max(c) - min(c) > 30]
    if colored:
        f.put("consider" if "y2_title" in colored or "y2_axis" in colored else "should", f"Colored text: {', '.join(colored)}. Use black; show the color with a key.", {k: {"label_color" if k.endswith("axis") else "color": "black"} for k in colored}, rule=NATURE)


def _check_axes(d: dict[str, Any], f: _Findings, kinds: set[str]) -> None:
    for key in ("x", "y"):
        axis, title = d.get(f"{key}_axis"), d.get(f"{key}_title") or {}
        if not axis or not axis.get("show"):
            continue
        text = str(title.get("text") or "").strip()
        if title.get("show") and _PLACEHOLDER.match(text):
            f.put("must", f"The {key.upper()} axis title is a placeholder ({text!r}).", how=f"Set {key}_title to the variable and its unit in parentheses, or hide it if the category names say everything.", rule=NATURE)
        elif axis.get("type") == "numbers" and (not title.get("show") or not text):
            stand_in = bool((d.get("added") or {}).get("texts"))  # titles of histograms are text objects
            f.put("consider" if stand_in else "must", f"The {key.upper()} axis has numbers but no title" + (" (unless an added text stands for it)." if stand_in else "."), how=f"Set {key}_title to the variable and its unit in parentheses.", rule=NATURE)
        elif axis.get("type") == "numbers" and not _UNIT.search(text):
            f.put("consider", f"The {key.upper()} axis title {text!r} names no unit.", how="Add the unit in parentheses; leave it if the value has none (a ratio, a score, log values).", rule=NATURE)
        size = axis.get("thickness")
        if isinstance(size, (int, float)) and not 0.25 <= size <= 1.5:
            f.put("should", f"The {key.upper()} axis line is {size:g} pt.", {f"{key}_axis": {"thickness": 0.5}}, rule="0.25-1.5 pt is this tool's own limit")
        low, high, step = axis.get("min"), axis.get("max"), axis.get("interval")
        if all(isinstance(v, (int, float)) for v in (low, high, step)) and step > 0 and axis.get("scale") == "linear":
            count = round((high - low) / step) + 1
            room = d["height_cm"] / max(1, count - 1) / 0.0353  # pt between two labels of the Y axis
            if kinds & set(_BARS) and low > 0:
                low = 0  # as the next finding asks
            nice = next(m * 10.0 ** e for e in range(-12, 15) for m in (1, 2, 5) if (high - low) / (m * 10.0 ** e) <= 7)
            if key == "y" and count > 2 and room < 1.15 * (axis.get("size") or 10):
                f.put("must", f"The {count} labels of the Y axis run into each other.", {"y_axis": {"interval": nice}})
            elif count > 10:
                f.put("consider", f"The {key.upper()} axis has {count} labels.", {f"{key}_axis": {"interval": nice}}, how="4 to 7 labels are easy to read.", rule="this tool's own limit")
    if kinds & set(_BARS):
        for key in ("x_axis", "y_axis"):  # horizontal bars have their values on X
            axis = d.get(key) or {}
            if axis.get("type") == "numbers" and axis.get("scale") == "linear" and isinstance(axis.get("min"), (int, float)) and axis["min"] > 0:
                f.put("must", f"Bars start at {axis['min']:g}, not at 0, which exaggerates differences.", {key: {"min": 0}}, rule=PLOS)
    title = d.get("title") or {}
    if title.get("show") and _PLACEHOLDER.match(str(title.get("text") or "").strip()):
        f.put("must", f"The graph title is Prism's default ({title.get('text')!r}).", {"title": {"show": False}})
    if d.get("frame") not in ("none", None):
        f.put("consider", "The graph has a frame. Left and bottom axis alone are lighter.", {"graph": {"frame": "none"}}, rule="this tool's own taste")
    if any((d.get("grid") or {}).values()):
        f.put("should", "The graph has gridlines.", {"graph": {"grid": False}}, rule=NATURE)
    back = _rgb(d.get("background"))
    if back and back != (255, 255, 255):
        f.put("should", "The background is colored.", {"graph": {"background": "white"}}, rule=NATURE)


def _main_color(s: dict[str, Any]) -> "tuple[str, tuple[int, int, int]] | None":
    """The color a data set is recognized by, and the format_graph key that sets it."""
    kind = s.get("shown_as")
    if kind in ("bar", "box", "violin"):
        keys = ["fill_color", "symbol_color", "border_color"]
    elif s.get("line") not in ("none", None) and s.get("symbol") == "none":
        keys = ["line_color"]
    else:
        keys = ["symbol_color", "symbol_border_color", "line_color"]
    for key in keys:
        color = _rgb(s.get(key))
        if color and not (key != keys[-1] and color == (255, 255, 255)):
            return key, color
    return None


def _check_data(d: dict[str, Any], f: _Findings, kinds: set[str], groups: list[tuple[str, int]], column: bool) -> None:
    sets = [s for s in d.get("datasets", []) if "error" not in s and not s.get("hidden") and not str(s.get("name", "")).startswith("curve ")]
    filled = [s for s in sets if s.get("shown_as") in (*_BARS, "box", "violin")]
    patterned = [s["dataset"] for s in filled if s.get("pattern") != "solid"]
    if patterned:
        f.put("should", "Bars or boxes are filled with patterns.", {"datasets": [{"dataset": n, "pattern": "solid"} for n in patterned]}, rule=NATURE)
    colors = [(s, *c) for s in sets if (c := _main_color(s))]
    pale = [s["dataset"] for s, key, rgb in colors if key in ("line_color", "symbol_color", "symbol_border_color") and _contrast(rgb) < 1.6]
    if pale:
        f.put("should", f"Very light points or lines on white: data set {', '.join(map(str, pale))}.", how="Choose a darker color.", rule="contrast below 1.6, this tool's own limit")
    same, blind = [], []
    for i, (s, _, a) in enumerate(colors):
        for t, _, b in colors[i + 1:]:
            other = s.get("shown_as") not in (*_BARS, "box", "violin") and s.get("symbol") != t.get("symbol") and "none" not in (s.get("symbol"), t.get("symbol"))
            pair, gap = f"{s['name']} / {t['name']}", pc._distance(a, b)
            if gap < 8:
                if not column and not other:
                    same.append(pair)
            elif gap > 20 and min(pc._distance(_seen(a, k), _seen(b, k)) for k in _BLIND) < 11:
                blind.append(pair)
    recolor, how = None, "Split the graph, or use shades of one color for related groups."
    if len(colors) <= len(PALETTE):
        recolor, how = {"datasets": []}, None
        for (s, _, _), c in zip(colors, PALETTE):
            if s.get("shown_as") == "points_and_bar":  # keep the fill, or the points vanish in it
                recolor["datasets"].append({"dataset": s["dataset"], "symbol_color": c, "symbol_border_color": c, "border_color": c})
                how = "Give the bars a light fill_color that goes with the points."
            else:
                recolor["datasets"].append({"dataset": s["dataset"], "color": c})
    garish = [
        f"{s['name']} / {t['name']}" for s, _, a in colors for t, _, b in colors if _hue(a) == "red" and _hue(b) == "green"
        and f"{s['name']} / {t['name']}" not in blind and f"{t['name']} / {s['name']}" not in blind
    ]
    if garish:
        f.put("should", f"Red beside green: {'; '.join(garish)}.", recolor, how, NATURE)
    if same:
        f.put("must", f"Data sets that look the same: {'; '.join(same)}.", recolor, how, WONG)
    if blind:
        f.put("consider" if column else "must", f"Colors that color-blind readers cannot tell apart: {'; '.join(blind)}.", recolor, how, WONG)
    drawn = {str(s.get("name")) for s in sets}
    n = max((c for _, c in groups), default=0) if drawn <= {g for g, _ in groups} else 0  # not a graph of results
    if column and kinds & {"bar", "mean_and_error"} and 1 < n <= 20:
        f.put(
            "should", f"Only a summary is drawn; the up to {n} values of each group are hidden.",
            how="Show every value: create_graph with graph_type 'Scatter with bar (bars plus points)' (or 'Scatter', 'Box & whiskers' with all points), or tab 'Appearance' of Format Graph.", rule=PLOS,
        )
    if len(sets) > 1 and not column and d.get("legend") is not None and not any(s.get("legend") for s in sets):
        f.put("must", "Several data sets, but no legend.", {"datasets": [{"dataset": "all", "legend": True}]}, "Or write the names next to the curves with 'add' texts.")
    if len(sets) == 1 and any(s.get("legend") for s in sets) and d.get("legend"):
        f.put("consider", "One data set does not need a legend.", {"datasets": [{"dataset": "all", "legend": False}]})
    if len(sets) > 7 and not column:
        f.put("consider", f"{len(sets)} data sets in one graph are hard to tell apart.", how="Split the graph into panels, or gray out all but the important ones.")


def _blind_picture(view: "pc._View", kind: str) -> "pc.Picture":
    cache: dict[tuple[int, int, int], bytes] = {}
    out = bytearray()
    for rgb in zip(view.r, view.g, view.b):
        pixel = cache.get(rgb)
        if pixel is None:
            r, g, b = _seen(rgb, kind)
            pixel = cache[rgb] = bytes((b, g, r, 255))
        out += pixel
    picture = pc.Picture.blank(view.w, view.h)
    picture.write(bytes(out))
    return picture


def _sheet(picture: "pc.Picture", width_mm: float, target: Path) -> None:
    """The graph large, at about its printed size on a screen, and as a color-blind reader sees it."""
    full = (0, 0, picture.w, picture.h)
    big = pc._View(picture, full, 760, True)
    right = pc._View(picture, full, 380, True)
    print_w = max(60, min(380, round(width_mm / 25.4 * 110)))
    print_h = round(print_w * picture.h / picture.w)
    sheet = pc.Picture.blank(big.w + 420, max(big.h, right.h + print_h + 50) + 50)
    try:
        sheet.text("Graph", 10, 8, 14, 0xFF606060)
        sheet.paste(picture, full, 10, 34, big.w, big.h)
        x = big.w + 30
        sheet.text("Color-blind view (deuteranopia)", x, 8, 14, 0xFF606060)
        blind = _blind_picture(right, "deuteranopia")
        sheet.paste(blind, (0, 0, blind.w, blind.h), x, 34, blind.w, blind.h)
        blind.close()
        y = 34 + right.h + 14
        sheet.text("About the printed size", x, y, 14, 0xFF606060)
        sheet.paste(picture, full, x, y + 24, print_w, print_h)
        sheet.save(target)
    finally:
        sheet.close()


_QUESTIONS = [
    "Does any text touch or cover another text, a line, a point or an error bar?",
    "Are all axis labels, titles and legend entries complete, and is every category name readable?",
    "Is the main message visible within a few seconds, and does the order of the groups help it?",
    "Do error bars, brackets and asterisks stand clear of the data, and do they match the statistics?",
    "Can the text still be read in the small picture 'About the printed size'?",
    "Are the groups still different in the color-blind view?",
]


def _example(kinds: set[str], d: dict[str, Any], table: str) -> "Path | None":
    if "heatmap" in d or "slices" in d:
        return None
    if table == "Survival":
        name = "survival"
    elif table == "TwoWay":
        name = "grouped"
    elif table == "XY":
        name = "dose_response" if (d.get("x_axis") or {}).get("scale") != "linear" or any(str(s.get("name", "")).startswith("curve") for s in d.get("datasets", [])) else "time_course"
    elif table == "OneWay":
        name = "column"
    else:
        return None
    path = EXAMPLES / f"{name}.png"
    return path if path.is_file() else None


def check_figure(
    project: "str | Path", *, graph: "int | str" = 1, out_dir: "str | Path | None" = None, basename: "str | None" = None, example: bool = True
) -> dict[str, Any]:
    """Findings about the look of a graph, the changes that mend them, and a picture to look at."""
    source = Path(project).resolve()
    if not source.is_file() or source.suffix.lower() != ".pzfx":
        raise gb.GraphPadError(f"check_figure needs an existing .pzfx project, not {source}")
    loaded = pf.load(source)
    number = pf.graph_index(loaded, graph)
    d = pf.describe(loaded, number)
    text = source.read_text(encoding="utf-8-sig", errors="replace")
    tables = re.findall(r'<(?:Huge)?Table [^>]*TableType="(\w+)"', text)
    table = tables[0] if tables else ""
    groups = prism_report.table_groups(source) if len(tables) == 1 else []  # else unknown which table is drawn
    sets = [s for s in d.get("datasets", []) if not s.get("hidden")]
    kinds = {s.get("shown_as") for s in sets} - {None}
    f = _Findings()
    out = gb._alloc_dir(out_dir)
    sheet = out / f"{gb._slug(basename or source.stem + '_check')}.png"
    with tempfile.TemporaryDirectory(prefix="pzk_", dir=out) as tmp:
        done = pp.export_project(source, graphs=[number], out_dir=tmp, basename="g", formats=["png"], png_dpi=300)
        picture = pc.Picture.open(Path(done["exports"][0]["file"]), source)
        try:
            width, height = (round(v / 300 * 25.4, 1) for v in (picture.w, picture.h))
            _sheet(picture, width, sheet)
        finally:
            picture.close()
    if width > WIDE or height > HIGH:
        f.put("should", f"The graph is {width:g} x {height:g} mm; the largest figure in Nature is {WIDE:g} x {HIGH:g} mm.", how="Lower graph.width_cm / height_cm.", rule=NATURE)
    _check_texts(d, f)
    if "slices" not in d and "heatmap" not in d:
        _check_axes(d, f, kinds)
    if d.get("heatmap") and re.search("rainbow|jet", str(d["heatmap"].get("colormap")), re.I):
        f.put("should", "A rainbow color scale distorts the values.", {"heatmap": {"colormap": "viridis"}}, rule=NATURE)
    _check_data(d, f, kinds, groups, table == "OneWay")
    f.sort(key=lambda x: ("must", "should", "consider").index(x["level"]))
    changes: dict[str, Any] = {}
    for item in f:
        if item["level"] != "consider" and "fix" in item:
            _merge(changes, item["fix"])
    result: dict[str, Any] = {
        "preview": str(sheet), "graph": number, "size_mm": [width, height], "fits_column_89_mm": width <= 89,
        "findings": list(f), "open": sum(x["level"] != "consider" for x in f),
    }
    if changes:
        result["suggested_changes"] = changes
    picture_of = _example(kinds, d, table) if example else None
    if picture_of:
        result["example"] = str(picture_of)
    result["look_at_the_picture"] = _QUESTIONS
    result["note"] = (
        "Mend every 'must' and 'should' (format_graph with suggested_changes, or 'how'), unless the user wanted it so; decide each 'consider'. "
        "Then answer the questions from the picture yourself and check again. No finding does not mean that the figure is good."
    )
    return result
