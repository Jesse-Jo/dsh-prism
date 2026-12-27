"""Read and change the formatting of native Prism graphs.

This module edits the graph records in a .pzfx project using prism_blob.
The supported fields correspond to Prism 10.1.2. Unknown keys and values
are rejected. Prism opens the updated project for drawing and export.
"""

from __future__ import annotations

import html
import math
import os
import re
import struct
from pathlib import Path
from typing import Any, Iterable

import prism_blob as pb
from prism_blob import Node, Val
from prism_tables import title_xml


class FormatError(ValueError):
    """The requested formatting is unknown, invalid or not possible here."""


UNITS_PER_INCH = 600.0
UNITS_PER_CM = UNITS_PER_INCH / 2.54
ANSI = "mbcs" if os.name == "nt" else "cp1252"

# ---------------------------------------------------------------------------
# names accepted from the caller

COLOR_NAMES = {
    "black": "000000", "white": "ffffff", "red": "ff0000", "green": "008000", "blue": "0000ff",
    "yellow": "ffff00", "orange": "ffa500", "purple": "800080", "magenta": "ff00ff", "cyan": "00ffff",
    "gray": "808080", "grey": "808080", "lightgray": "d3d3d3", "lightgrey": "d3d3d3", "darkgray": "a9a9a9",
    "darkgrey": "a9a9a9", "brown": "a52a2a", "pink": "ffc0cb", "navy": "000080", "teal": "008080",
    "maroon": "800000", "olive": "808000", "lime": "00ff00", "gold": "ffd700", "salmon": "fa8072",
    "coral": "ff7f50", "crimson": "dc143c", "steelblue": "4682b4", "skyblue": "87ceeb", "lightblue": "add8e6",
    "darkblue": "00008b", "darkgreen": "006400", "lightgreen": "90ee90", "darkred": "8b0000",
    "darkorange": "ff8c00", "tomato": "ff6347", "firebrick": "b22222", "royalblue": "4169e1",
    "indigo": "4b0082", "violet": "ee82ee", "orchid": "da70d6", "turquoise": "40e0d0", "beige": "f5f5dc",
    "khaki": "f0e68c", "tan": "d2b48c", "silver": "c0c0c0",
}

SYMBOLS = {
    "none": 0, "square": 1, "triangle": 2, "triangle_down": 3, "diamond": 4, "circle": 5,
    "open_square": 6, "open_triangle": 7, "open_triangle_down": 8, "open_diamond": 9, "open_circle": 10,
    "x": 11, "plus": 12, "asterisk": 13, "dash": 14, "male": 20, "female": 21, "star": 22,
    "circle_dot": 25, "half_circle_1": 26, "half_circle_2": 27, "half_circle_3": 28, "half_circle_4": 29,
}
DASHES = {"solid": 0, "dashed": 1, "dotted": 2, "dash_dot": 3, "dash_dot_dot": 4}
ERROR_STYLES = {"none": 0, "caps": 1, "line": 2, "dotted_band": 3, "solid_band": 4, "narrow_caps": 5}
PATTERNS = {
    "solid": 0, "dots": 1, "fine_checker": 2, "checker": 3, "horizontal": 4, "vertical": 5, "diagonal_up": 6,
    "diagonal_down": 7, "grid": 8, "diagonal_bricks": 9, "thick_diagonal_down": 10, "thick_diagonal_up": 11,
    "thick_vertical": 12, "thick_horizontal": 13, "thick_grid": 14, "thick_crosshatch": 15, "dark_bricks": 16,
    "bricks": 17, "confetti": 18, "weave": 19, "crosshatch": 21,
}
AREA_FILLS = {"none": 0, "below": 1, "above": 2, "to_x_axis": 3, "error_band": 4}
ERROR_DIRECTIONS = {"above": 0, "below": 1, "both": 2}
ERROR_TYPES = {"none": 0, "sd": 1, "sem": 2, "ci95": 3, "range": 4}
CONNECT_STYLES = {
    "none": 0, "straight": 1, "staircase": 2, "staircase_centered": 3,
    "arrow_small": 4, "arrow_medium": 5, "arrow_large": 6,
}
SUMMARIES = {  # column graphs: (error type, median?, geometric?)
    "mean": (0, 0, 0), "mean_sd": (1, 0, 0), "mean_sem": (2, 0, 0), "mean_ci95": (3, 0, 0), "mean_range": (4, 0, 0),
    "geomean": (0, 0, 1), "geomean_ci95": (3, 0, 1), "geomean_geosd": (1, 0, 1),
    "median": (0, 1, 0), "median_ci95": (7, 1, 0), "median_range": (4, 1, 0), "median_iqr": (3, 1, 0),
}
TICK_DIRECTIONS = ("none", "out", "in", "both")
TICK_LENGTHS = {"very_short": 1, "short": 2, "normal": 3, "long": 4, "very_long": 5}
NUMBER_FORMATS = {"decimal": 0, "scientific": 1, "power10": 2, "antilog": 3}
SCALES = {"linear": 0, "log10": 1, "log2": 2}
THOUSANDS = {"none": 0x00, "comma": 0x04, "space": 0x10, "apostrophe": 0x80}
FRAMES = {"none": 0, "offset": 0, "plain": 1, "ticks": 2, "ticks_in": 2}
LABEL_SIDES = ({"none": 0, "above": 1, "below": 2}, {"none": 0, "left": 1, "right": 2}, {"none": 0, "left": 1, "right": 2})

TITLE_KEYS = ("title", "x_title", "y_title", "y2_title")
AXIS_KEYS = {"x_axis": 0, "y_axis": 1, "y2_axis": 2}

_FONT_OPTS = ("font", "size", "bold", "italic", "underline")
_TEXT_OPTS = {"text", *_FONT_OPTS, "color", "background", "show", "rotation"}
_AXIS_OPTS = {
    "min", "max", "interval", "start", "minor_ticks", "scale", "reverse", "tick_direction", "tick_length",
    "number_format", "decimals", "thousands", "prefix", "suffix", "label_angle", "label_position",
    *_FONT_OPTS, "label_color", "color", "thickness", "dash", "show", "scale_bar",
}
_GRAPH_OPTS = {"width_cm", "height_cm", "background", "frame", "grid", "font", "font_size", "text_color", "origin"}
_GRID_OPTS = {"x", "y", "minor_x", "minor_y", "color", "minor_color", "thickness", "minor_thickness", "dash", "minor_dash"}
_DATASET_OPTS = {
    "dataset", "color", "symbol", "symbol_color", "symbol_border_color", "symbol_size", "symbol_border_thickness",
    "line", "line_color", "line_thickness", "line_dash", "fill_color", "border_color", "border_thickness",
    "pattern", "pattern_color", "error", "error_color", "error_thickness", "error_style", "error_direction",
    "summary", "area_fill", "hide", "name",
}
_POINT_OPTS = {"dataset", "row", "symbol", "symbol_size", "color", "fill_color", "border_color", "error_color"}
_SLICE_OPTS = {"slice", "color", "explode"}
_PIE_OPTS = {
    "border", "border_color", "border_thickness", "inner_border", "inner_border_color", "inner_border_thickness",
    "total", "total_prefix", "total_suffix",
}
_HEATMAP_OPTS = {
    "colormap", "low", "middle", "high", "min", "max", "missing_color", "outside_color", "cell_border", "cell_border_color",
    "cell_border_thickness", "border", "border_color", "border_thickness", "values", "values_color", "values_decimals",
    "row_labels", "column_labels", "reverse_rows",
}
#: name: (kind of color scale, number of the scheme, multi-color scale)
COLORMAPS = {
    "single_gradient": (0, 0, 0), "double_gradient": (1, 1, 0), "reverse_rainbow": (3, 3, 0), "rainbow": (3, 4, 0),
    "magma": (0, 5, 1), "inferno": (0, 6, 1), "plasma": (0, 7, 1), "viridis": (0, 8, 1),
}
_LEGEND_OPTS = {*_FONT_OPTS, "color", "background", "position", "arrangement"}
LEGEND_PLACES = (
    "auto", "right", "top", "bottom", "inside_top_left", "inside_top_right", "inside_bottom_left", "inside_bottom_right",
)
#: name: (Windows paper code, width, height) in 1/100 inch, upright
PAPERS = {
    "A3": (8, 1169, 1654), "A4": (9, 827, 1169), "A5": (11, 583, 827), "B4": (12, 1012, 1433), "B5": (13, 717, 1012),
    "Letter": (1, 850, 1100), "Legal": (5, 850, 1400), "Tabloid": (3, 1100, 1700), "Executive": (7, 725, 1050),
}
_PAGE_OPTS = {"paper"}
_ADD_TYPES = {"text", "line", "arrow", "double_arrow", "bracket"}
_ADD_OPTS = {
    "type", "units", "x", "y", "x2", "y2", "text", *_FONT_OPTS, "color", "background", "thickness", "dash",
    "label", "drop", "align", "rotation",
}
TOP_KEYS = {*TITLE_KEYS, *AXIS_KEYS, "graph", "datasets", "points", "slices", "pie", "legend", "heatmap", "add", "page"}


# ---------------------------------------------------------------------------
# small helpers


def _check_keys(obj: Any, allowed: Iterable[str], where: str) -> dict[str, Any]:
    if not isinstance(obj, dict):
        raise FormatError(f"{where} must be an object, got {type(obj).__name__}.")
    allowed = set(allowed)
    unknown = [k for k in obj if k not in allowed]
    if unknown:
        raise FormatError(f"Unknown option(s) {unknown} in {where}. Allowed: {sorted(allowed)}.")
    return obj


def _choice(value: Any, table: "dict[str, Any] | tuple[str, ...]", where: str) -> Any:
    key = re.sub(r"[\s-]+", "_", str(value).strip().lower())
    if key not in table:
        raise FormatError(f"{where} must be one of {list(table)}, got {value!r}.")
    return table[key] if isinstance(table, dict) else key


def _number(value: Any, where: str, lo: float | None = None, hi: float | None = None) -> float:
    try:
        if isinstance(value, bool):
            raise ValueError
        out = float(value)
    except (TypeError, ValueError):
        raise FormatError(f"{where} must be a number, got {value!r}.") from None
    if not math.isfinite(out) or (lo is not None and out < lo) or (hi is not None and out > hi):
        raise FormatError(f"{where} must be between {lo} and {hi}, got {value!r}.")
    return out


def _flag(value: Any, where: str) -> bool:
    if not isinstance(value, bool):
        raise FormatError(f"{where} must be true or false, got {value!r}.")
    return value


def _bits(byte: int, mask: int, on: Any) -> int:
    return byte | mask if on else byte & ~mask & 0xFF


def parse_color(value: Any, where: str = "color") -> bytes:
    """RGBA bytes from '#RRGGBB', '#RRGGBBAA', '#RGB', a name, 'transparent' or [r, g, b(, a)]."""
    if isinstance(value, (list, tuple)) and len(value) in (3, 4):
        if all(isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= 255 for v in value):
            parts = [int(round(v)) for v in value]
            return bytes(parts + [255] if len(parts) == 3 else parts)
    if isinstance(value, str):
        text = re.sub(r"[\s_]+", "", value.lower())
        if text in {"transparent", "none", "clear"}:
            return bytes((255, 255, 255, 0))
        text = COLOR_NAMES.get(text, text.lstrip("#"))
        if re.fullmatch(r"[0-9a-f]{3}", text):
            text = "".join(c * 2 for c in text)
        if re.fullmatch(r"[0-9a-f]{6}", text):
            return bytes.fromhex(text) + b"\xff"
        if re.fullmatch(r"[0-9a-f]{8}", text):
            return bytes.fromhex(text)
    raise FormatError(
        f"{where}: {value!r} is not a color. Use '#RRGGBB', '#RRGGBBAA' (AA = opacity), [r, g, b], "
        f"'transparent' or a name such as {list(COLOR_NAMES)[:8]}."
    )


def color_text(rgba: bytes) -> str:
    if len(rgba) == 4 and rgba[3] == 0:
        return "transparent"
    return "#" + bytes(rgba[:3]).hex() + ("" if len(rgba) < 4 or rgba[3] == 255 else f"{rgba[3]:02x}")


def thickness_units(points: float) -> float:
    """Prism stores 1/4 pt as 3, 1/2 as 6, 1 as 12, then 6 more per point."""
    return 12.0 * points if points <= 1 else 12.0 + 6.0 * (points - 1)


def thickness_points(units: float) -> "float | str":
    if units <= 0:
        return "auto"
    return round(units / 12.0 if units <= 12 else 1 + (units - 12.0) / 6.0, 3)


def thickness_code(points: float) -> int:
    for limit, code in ((0.3, 7), (0.75, 8), (1.5, 9), (2.5, 10), (3.5, 11), (4.5, 12), (5.5, 13)):
        if points < limit:
            return code
    return 14


def _thickness(value: Any, where: str) -> float:
    return _number(value, where, 0.1, 24)


def _name_of(table: dict[str, Any], code: Any) -> Any:
    return next((k for k, v in table.items() if v == code), code)


def _walk(node: Node) -> Iterable[Node]:
    for item in node.walk():
        yield item[1] if isinstance(item, tuple) else item


# ---------------------------------------------------------------------------
# fonts and text


_FONTS: list[str] | None = None


def installed_fonts() -> list[str] | None:
    """Font families known to Windows, or None when they cannot be listed."""
    global _FONTS
    if _FONTS is not None or os.name != "nt":
        return _FONTS
    import ctypes
    import ctypes.wintypes as wt

    gdi, user = ctypes.WinDLL("gdi32"), ctypes.WinDLL("user32")
    found: set[str] = set()

    class LogFont(ctypes.Structure):
        _fields_ = [("nums", ctypes.c_long * 5), ("flags", ctypes.c_ubyte * 8), ("face", ctypes.c_wchar * 32)]

    proto = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.POINTER(LogFont), ctypes.c_void_p, wt.DWORD, wt.LPARAM)

    @proto
    def collect(lf: Any, _metrics: Any, _kind: int, _param: int) -> int:
        if not lf.contents.face.startswith("@"):
            found.add(lf.contents.face)
        return 1

    user.GetDC.restype = ctypes.c_void_p
    user.GetDC.argtypes = [wt.HWND]
    user.ReleaseDC.argtypes = [wt.HWND, ctypes.c_void_p]
    gdi.EnumFontFamiliesExW.argtypes = [ctypes.c_void_p, ctypes.POINTER(LogFont), proto, wt.LPARAM, wt.DWORD]
    dc = user.GetDC(None)
    try:
        query = LogFont()
        query.flags[3] = 1  # DEFAULT_CHARSET
        gdi.EnumFontFamiliesExW(dc, ctypes.byref(query), collect, 0, 0)
    finally:
        user.ReleaseDC(None, dc)
    _FONTS = sorted(found) or None
    return _FONTS


class FontTable:
    """The project's font list; texts refer to fonts by id."""

    def __init__(self, root: Node):
        self.node = next((n for n in _walk(root) if n.tag == 0x06 and n.child(0x07)), None)
        if self.node is None:
            raise FormatError("This project has no font table.")

    def names(self) -> dict[int, str]:
        return {
            n.get("I", 0): bytes(n.data[6:38]).split(b"\0")[0].decode(ANSI, "replace")
            for n in self.node.children(0x07)
        }

    def id_for(self, name: str) -> int:
        wanted = str(name).strip()
        installed = installed_fonts()
        if installed is not None:
            match = next((f for f in installed if f.lower() == wanted.lower()), None)
            if match is None:
                close = [f for f in installed if wanted.lower()[:5] in f.lower()][:8]
                raise FormatError(f"Font {name!r} is not installed on this computer. Similar: {close}.")
            wanted = match
        for key, known in self.names().items():
            if known.lower() == wanted.lower():
                return key
        raw = wanted.encode(ANSI, "replace")
        if len(raw) > 31:
            raise FormatError(f"Font name {name!r} is too long.")
        fonts = self.node.children(0x07)
        new = fonts[0].clone()
        new_id = max(f.get("I", 0) for f in fonts) + 1
        new.put("I", 0, new_id)
        new.data[6:38] = raw.ljust(32, b"\0")
        self.node.kids.insert(self.node.kids.index(fonts[-1]) + 1, new)
        self.node.put("H", 0, self.node.get("H", 0) + 1)
        return new_id


_TAG = re.compile(r"<(/?)(b|i|u|sub|sup)>", re.I)


def parse_markup(text: str) -> list[tuple[str, frozenset[str]]]:
    """Split 'IC<sub>50</sub>' into [('IC', {}), ('50', {'sub'})]."""
    out: list[tuple[str, frozenset[str]]] = []
    active: list[str] = []
    pos = 0
    for m in _TAG.finditer(text):
        if m.start() > pos:
            out.append((text[pos : m.start()], frozenset(active)))
        name = m.group(2).lower()
        if not m.group(1):
            active.append(name)
        elif name in active:
            active.remove(name)
        else:
            raise FormatError(f"Text {text!r}: </{name}> without <{name}>.")
        pos = m.end()
    if active:
        raise FormatError(f"Text {text!r}: <{active[-1]}> is never closed.")
    if pos < len(text):
        out.append((text[pos:], frozenset()))
    return out or [(" ", frozenset())]


def read_text(obj: Node) -> str:
    rec = obj.child(0x2B)
    if rec is None or rec.child(0x2C) is None:
        return ""
    raw, page = bytes(rec.child(0x2C).data), 1252
    if rec.child(0x2D) is not None:
        runs = pb.read_runs(bytes(rec.child(0x2D).data))
        page = runs[0][1].get(10, 1252) if runs else 1252
    twin = obj.child(0x102B)
    if twin is not None and twin.child(0x102C) is not None:
        raw, page = bytes(twin.child(0x102C).data), 65001
    try:
        return raw.decode("utf-8" if page == 65001 else f"cp{page}", "replace")
    except LookupError:
        return raw.decode("latin-1")


def _style_runs(obj: Node) -> list[tuple[int, dict[int, int]]]:
    rec = obj.child(0x2B)
    runs = pb.read_runs(bytes(rec.child(0x2D).data)) if rec is not None and rec.child(0x2D) is not None else []
    if not runs:
        raise FormatError("This text object has no formatting record.")
    return runs


def _store_text(obj: Node, text: str | None, runs: list[tuple[int, dict[int, int]]]) -> None:
    rec = obj.child(0x2B)
    twin = obj.child(0x102B)
    if text is None and twin is not None:
        # The text has a Unicode copy that Prism prefers; rewrite both as one.
        text = read_text(obj)
        runs = [(0, {**runs[0][1], 10: 65001})]
    if text is not None:
        raw = text.encode("utf-8")
        rec.child(0x2C).data[:] = raw
        rec.put("H", 6, len(raw))
        if twin is not None:
            obj.kids.remove(twin)
    rec.child(0x2D).data[:] = pb.write_runs(runs)
    rec.put("H", 2, len(runs))


def _style_attrs(fonts: FontTable, opts: dict[str, Any], where: str) -> tuple[dict[int, int], int, int]:
    """(attributes to set, style bits to set, style bits to clear)."""
    attrs: dict[int, int] = {}
    on = off = 0
    if "font" in opts:
        attrs[0] = fonts.id_for(opts["font"])
    if "size" in opts:
        size = _number(opts["size"], f"{where}.size", 2, 144)
        attrs[1] = int(round(size))
        attrs[9] = int(round(size * 1000))
    if "color" in opts:
        rgba = parse_color(opts["color"], f"{where}.color")
        attrs[4] = rgba[0] | rgba[1] << 8 | rgba[2] << 16
        attrs[8] = struct.unpack("<i", rgba)[0]
    for bit, key in ((1, "bold"), (2, "italic"), (4, "underline")):
        if key in opts:
            if _flag(opts[key], f"{where}.{key}"):
                on |= bit
            else:
                off |= bit
    return attrs, on, off


def set_text(obj: Node, fonts: FontTable, opts: dict[str, Any], where: str) -> None:
    attrs, on, off = _style_attrs(fonts, opts, where)
    runs = _style_runs(obj)

    def styled(base: dict[int, int], tags: frozenset[str] = frozenset()) -> dict[int, int]:
        out = {**base, **attrs}
        bits = (out.get(2, 0) | on) & ~off
        for tag, bit in (("b", 1), ("i", 2), ("u", 4)):
            if tag in tags:
                bits |= bit
        if bits or 2 in out:
            out[2] = bits
        return out

    if "text" in opts:
        base = {k: v for k, v in runs[0][1].items() if k != 7}
        base[10] = 65001
        new, offset, plain = [], 0, ""
        for piece, tags in parse_markup(str(opts["text"]).replace("\r\n", "\r").replace("\n", "\r") or " "):
            run = styled(base, tags)
            if "sub" in tags:
                run[7] = -1
            elif "sup" in tags:
                run[7] = 1
            elif new and new[-1][1].get(7):
                run[7] = 0  # back to the base line
            new.append((offset, run))
            offset += len(piece.encode("utf-8"))
            plain += piece
        _store_text(obj, plain, new)
        obj.child(0x2B).data[9] &= 0xBF  # no longer the automatic title
    elif attrs or on or off:
        _store_text(obj, None, [(start, styled(a)) for start, a in runs])
    if "rotation" in opts:
        tenths = int(round(_number(opts["rotation"], f"{where}.rotation", -360, 360) % 360 * 10))
        node = obj.child(0x31)
        if node is None:
            raise FormatError(f"{where}: this text cannot be rotated.")
        node.put("H", 0, tenths)
        turned = []
        for start, a in _style_runs(obj):
            a = {k: v for k, v in a.items() if k != 6}
            if tenths:
                a[6] = tenths
            turned.append((start, a))
        obj.child(0x2B).child(0x2D).data[:] = pb.write_runs(turned)
        flags = obj.child(0x84)
        if flags is not None:
            flags.data[1] &= 0x7F  # no longer "automatic"
            frame = obj.child(0xDB)
            if frame is not None and len(frame.data) >= 40:
                frame.data[38:40] = flags.data[:2]


# ---------------------------------------------------------------------------
# one graph sheet


class Graph:
    """A graph page of a project: its records plus its named color table."""

    def __init__(self, project: pb.ProjectFile, sheet: Node):
        self.project = project
        self.sheet = sheet
        self.rect = sheet.child(0x13)
        self.box = sheet.child(0x18)
        if self.rect is None or self.box is None:
            raise FormatError("This page is not a graph.")
        node = next(iter(pb.zval_nodes(sheet)), None)
        if node is None:
            raise FormatError(
                "This graph was saved by an older Prism version and has no color table. Open the project in "
                "Prism 10, save it as .pzfx and try again."
            )
        self.zval = pb.Zval(node)
        self.colors = self.zval.root
        self.fonts = FontTable(project.root)

    @property
    def name(self) -> str:
        return sheet_name(self.sheet)

    def objects(self) -> list[Node]:
        return [k for k in self.box.kids if k.tag == 0x20]

    def object_colors(self, obj: Node) -> Val:
        index = next(i for i, o in enumerate(self.objects()) if o is obj)
        return self.colors["SEDObject_Array"][index]

    def plot_rect(self) -> tuple[int, int, int, int]:
        return self.rect.get("4H", 0)

    def titles(self) -> dict[str, Node]:
        """title / x_title / y_title / y2_title.

        Graphs made by current versions number these texts 0 to 3.  Graphs from
        older files do not, so there they are told apart by axis side (Prism
        keeps the left title before the right one) and by position.
        """
        names = dict(enumerate(TITLE_KEYS))
        fixed = {
            names[o.child(0x2B).get("H", 0)]: o for o in self.objects()
            if o.get("H", 0) == 2 and o.data[28] & 0x30 == 0x30 and o.child(0x2B) and o.child(0x2B).get("H", 0) in names
        }
        flat, upright = [], []
        for i, obj in enumerate(self.objects()):
            if obj.get("H", 0) != 2 or obj.data[28] & 0x30 != 0x30 or obj.child(0x2B) is None:
                continue
            side = obj.child(0x71)
            l, t, r, b = obj.get("4H", 2)
            if side is not None and len(side.data) >= 8 and side.get("I", 4) == 1:
                upright.append((0, i, obj))
            else:
                flat.append(((t + b) / 2, i, obj))
        if len(fixed) == len(flat) + len(upright):
            if "x_title" in fixed and "y_title" in fixed:  # horizontal bars: X is the bottom axis, as for x_axis
                left, _, _, bottom = self.plot_rect()
                xl, _, xr, _ = fixed["x_title"].get("4H", 2)
                _, yt, _, yb = fixed["y_title"].get("4H", 2)
                if (xl + xr) / 2 < left and (yt + yb) / 2 > bottom:
                    fixed["x_title"], fixed["y_title"] = fixed["y_title"], fixed["x_title"]
            return fixed
        out: dict[str, Node] = {}
        for names, group in ((("title", "x_title"), flat), (("y_title", "y2_title"), upright)):
            for name, item in zip(names, sorted(group, key=lambda v: v[:2])):
                out[name] = item[2]
        return out

    def rulers(self) -> list[Node]:
        return self.sheet.children(0x17)

    def segments(self, axis: int) -> int:
        rulers = self.rulers()
        return rulers[axis].get("H", 50) if axis < len(rulers) else 1

    def axis_records(self, axis: int) -> list[Node]:
        out = self.sheet.children(0x25)[axis * 3 : axis * 3 + 3]
        if not out:
            raise FormatError("This graph does not have that axis.")
        return out

    def axis_object(self, axis: int) -> Node | None:
        records = self.axis_records(axis)
        wanted = records[0].get("H", 0) if records else None
        for obj in self.objects():
            ref = obj.child(0x2A)
            if obj.get("H", 0) == 8 and ref is not None and ref.get("H", 0) == wanted:
                return obj
        return None

    def plots(self) -> list[Node]:
        return [o for o in self.objects() if o.get("H", 0) == 9]

    def plot_colors(self, obj: Node) -> Val | None:
        return self.object_colors(obj).get("XYPlot_Map")

    def slices(self) -> tuple[Val, Val] | None:
        for obj in self.plots():
            plot = self.plot_colors(obj)
            parts = plot.get("PCFF_PieSlice_Array") if plot is not None else None
            if parts is not None:
                return plot, parts
        return None

    def legends(self) -> list[Node]:
        return [o for o in self.objects() if o.get("H", 0) == 12]

    def store(self) -> None:
        self.zval.store()


def _sync_frame(obj: Node) -> None:
    """Copy an object's position and flags to its second record, as Prism keeps both."""
    frame = obj.child(0xDB)
    if frame is None or len(frame.data) < 40:
        return
    frame.put("H", 36, obj.get("H", 28))
    flags = obj.child(0x84)
    if flags is not None:
        frame.data[38:40] = flags.data[:2]
    if len(frame.data) >= 210:
        frame.put("12i", 162, *obj.get("12H", 2))


def sheet_name(sheet: Node) -> str:
    node = sheet.child(0x09)
    if node is None:
        return ""
    raw = bytes(node.data).split(b"\0")[0]
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode(ANSI, "replace")


def graph_sheets(project: pb.ProjectFile) -> list[Node]:
    return [n for n in _walk(project.root) if n.tag == 0x12 and n.child(0x13) is not None and n.child(0x18) is not None]


def graph_index(project: pb.ProjectFile, graph: "int | str" = 1) -> int:
    """1-based number of a graph given by number or sheet name."""
    sheets = graph_sheets(project)
    if not sheets:
        raise FormatError("This project has no graph.")
    if isinstance(graph, str) and not graph.strip().isdigit():
        names = [sheet_name(s) for s in sheets]
        hits = [i for i, n in enumerate(names, 1) if n.lower() == graph.strip().lower()]
        if len(hits) != 1:
            raise FormatError(f"No single graph is named {graph!r}. Graphs: {names}.")
        return hits[0]
    index = int(graph)
    if not 1 <= index <= len(sheets):
        raise FormatError(f"graph must be between 1 and {len(sheets)}, got {graph}.")
    return index


def open_graph(project: pb.ProjectFile, graph: "int | str" = 1) -> Graph:
    return Graph(project, graph_sheets(project)[graph_index(project, graph) - 1])


def dataset_names(project: pb.ProjectFile) -> list[list[str]]:
    """Data set titles per data table, in file order."""
    out = []
    for table in re.findall(r"<Table\b.*?</Table>", project.xml, re.S):
        names = []
        for col in re.findall(r"<YColumn\b.*?</YColumn>", table, re.S):
            m = re.search(r"<Title>(.*?)</Title>", col, re.S)
            names.append(html.unescape(re.sub(r"<[^>]+>", "", m.group(1))).strip() if m else "")
        out.append(names)
    return out


def _axis_range(rec: Node) -> tuple[float, float]:
    """Axis limits in data units; a log axis stores exponents."""
    lo, hi = rec.get("2d", 2)
    base = {1: 10.0, 2: 2.0}.get(rec.data[28])
    if base is None:
        return lo, hi
    if max(abs(lo), abs(hi)) > 300:
        raise FormatError("This axis has a range that is not valid for a log scale.")
    return base**lo, base**hi


def _plot_number(obj: Node) -> int:
    """1-based data set position of a plotted data set."""
    head = obj.child(0x28)
    return head.get("H", 0) + 1 if head is not None else 0


def _columns(project: pb.ProjectFile) -> dict[int, tuple[int, int, str]]:
    """Column id -> (data table number, position, title) of every data set."""
    names = dataset_names(project)
    out: dict[int, tuple[int, int, str]] = {}
    body = project.root.child(1)
    table = 0
    for sheet in body.children(0x08) if body is not None else []:
        columns = [c for c in sheet.children(0x0F) if len(c.data) >= 16]
        # info sheets hold 1 in the second number, results sheets 0 in the fourth
        if not columns or any(c.get("I", 4) or c.get("i", 12) != -1 for c in columns) or table >= len(names):
            continue
        titles = names[table]
        table += 1
        if len(columns) >= len(titles) > 0:
            for position, (column, title) in enumerate(zip(columns[-len(titles):], titles), 1):
                out[column.get("I", 0)] = (table, position, title)
    return out


def numbered_plots(g: Graph) -> list[tuple[int, str, Node]]:
    """(number, name, object) of everything plotted: columns by position in their table, then fitted curves."""
    columns = _columns(g.project)
    plots = sorted((o for o in g.plots() if o.child(0x28) is not None), key=_plot_number)
    known = [(columns.get(o.child(0x28).get("H", 4)), o) for o in plots]
    data = [(c, o) for c, o in known if c is not None]
    titles = next(iter(dataset_names(g.project)), [])
    if not data and len(titles) == len(plots) and re.search(r'<Table\b[^>]*TableType="Survival"', g.project.xml):
        return [(i, name, o) for i, (name, o) in enumerate(zip(titles, plots), 1)]  # curves stand for the columns
    if len({c[0] for c, _ in data}) > 1 or len({c for c, _ in data}) < len(data):
        out = [(i, c[2], o) for i, (c, o) in enumerate(data, 1)]
        last = len(out)
    else:
        out = [(c[1], c[2], o) for c, o in data]
        last = len(dataset_names(g.project)[data[0][0][0] - 1]) if data else 0
    curves = [o for c, o in known if c is None]
    return out + [(last + i, f"curve {i}", o) for i, o in enumerate(curves, 1)]


def _plot_records(obj: Node) -> tuple[Node, Node]:
    head = obj.child(0x28)
    body = head.child(0x9C) if head is not None else None
    if body is None or len(body.data) < 301:
        raise FormatError("This data set was stored by an older Prism version and cannot be formatted here.")
    return head, body


def _resolve_datasets(g: Graph, ref: Any, where: str) -> list[Node]:
    plots = g.plots()
    if ref in (None, "all", "*"):
        return plots
    if isinstance(ref, list):
        return [o for r in ref for o in _resolve_datasets(g, r, where)]
    numbered = numbered_plots(g)
    by_number = {n: o for n, _, o in numbered}
    if isinstance(ref, int) and not isinstance(ref, bool):
        if ref not in by_number:
            raise FormatError(f"{where}: data set {ref} is not on this graph. Available: {sorted(by_number)}.")
        return [by_number[ref]]
    hits = [o for _, name, o in numbered if name.lower() == str(ref).strip().lower()]
    if len(hits) == 1:
        return hits
    raise FormatError(
        f"{where}: {len(hits) or 'no'} data sets of this graph are named {ref!r}. Use the position or name of one of "
        f"{[(n, name) for n, name, _ in numbered]}."
    )


# ---------------------------------------------------------------------------
# data sets, points, slices


_ALL_PLOT_COLORS = (
    "symbolcolor", "symbolBorderColor", "connectlinecolor", "errorcolor", "bordercolor", "fillcolor", "BarBoxBordercolor",
)
_PLOT_COLOR_KEYS = {
    "symbol_color": "symbolcolor", "symbol_border_color": "symbolBorderColor", "line_color": "connectlinecolor",
    "fill_color": "fillcolor", "border_color": "BarBoxBordercolor", "pattern_color": "patterncolor",
    "error_color": "errorcolor",
}
#: graph kind in the plot record; floating bars are stored like box plots, 6 is the horizontal column bar
_SHOWN_AS = {0: "xy", 1: "bar", 4: "box", 5: "bar", 6: "bar", 7: "mean_and_error", 8: "before_after", 9: "parts_of_whole", 11: "violin"}
_PLOT_THICKNESS_KEYS = {
    "line_thickness": 261, "border_thickness": 265, "error_thickness": 269, "symbol_border_thickness": 281,
}


def _apply_dataset(g: Graph, spec: dict[str, Any], where: str) -> None:
    _check_keys(spec, _DATASET_OPTS, where)
    if not set(spec) - {"dataset"}:
        raise FormatError(f"{where} changes nothing.")
    for obj in _resolve_datasets(g, spec.get("dataset"), where):
        head, body = _plot_records(obj)
        plot = g.plot_colors(obj)
        if plot is None:
            raise FormatError(f"{where}: this data set has no color table.")
        if "color" in spec:
            rgba = parse_color(spec["color"], f"{where}.color")
            for name in _ALL_PLOT_COLORS:
                plot.set(f"PCFF_Plot::{name}", Val(1, rgba))
        for key, name in _PLOT_COLOR_KEYS.items():
            if key in spec:
                plot.set(f"PCFF_Plot::{name}", Val(1, parse_color(spec[key], f"{where}.{key}")))
        # Bars (spikes) of XY graphs keep their colors in the record itself.
        for key, offset in (("fill_color", 241), ("border_color", 245)):
            if key in spec or "color" in spec:
                body.data[offset : offset + 4] = parse_color(spec.get(key, spec.get("color")), f"{where}.{key}")
        if "symbol" in spec:
            code = _choice(spec["symbol"], SYMBOLS, f"{where}.symbol")
            if 6 <= code <= 10 and "symbol_color" not in spec:
                # "open": the old color goes to the outline, the inside becomes clear
                inside = plot["PCFF_Plot::symbolcolor"].v
                if "symbol_border_color" not in spec and (len(inside) < 4 or inside[3]):
                    plot.set("PCFF_Plot::symbolBorderColor", Val(1, inside))
                plot.set("PCFF_Plot::symbolcolor", Val(1, _CLEAR))
            body.put("I", 109, code)
        if "symbol_size" in spec:
            size = _number(spec["symbol_size"], f"{where}.symbol_size", 0, 72)
            body.put("f", 289, size)
            body.data[81] = min(int(round(size)), 10)
            head.data[62] = min(int(round(size)), 8)
        for key, offset in _PLOT_THICKNESS_KEYS.items():
            if key in spec:
                points = _thickness(spec[key], f"{where}.{key}")
                body.put("f", offset, thickness_units(points))
                if key == "error_thickness":
                    body.data[153] = head.data[122] = thickness_code(points)
        if "line" in spec:
            value = spec["line"]
            if isinstance(value, bool):
                value = "straight" if value else "none"
            body.put("I", 8, _choice(value, CONNECT_STYLES, f"{where}.line"))
        if "line_dash" in spec:
            head.put("H", 66, _choice(spec["line_dash"], DASHES, f"{where}.line_dash"))
        if "pattern" in spec:
            value = spec["pattern"]
            if value in (None, "none") or value is False:
                value = 0
            elif isinstance(value, str) and not value.strip().isdigit():
                value = _choice(value, PATTERNS, f"{where}.pattern")
            body.put("I", 85, int(_number(value, f"{where}.pattern", 0, 21)))
        elif "fill_color" in spec and "pattern_color" not in spec:
            body.put("I", 85, 0)  # a plain color; Prism gives some graph types patterns by itself
        if "error" in spec:
            code = _choice(spec["error"], ERROR_TYPES, f"{where}.error")
            head.put("H", 12, code)
            if code == 0 or head.get("H", 10) == 0:
                head.put("H", 10, int(code != 0))
                body.data[71] = int(code != 0)
        if "error_style" in spec:
            style = _choice(spec["error_style"], ERROR_STYLES, f"{where}.error_style")
            body.data[71] = style
            head.put("H", 10, {0: 0, 1: 1, 5: 1}.get(style, 2))
        if "error_direction" in spec:
            head.put("H", 8, _choice(spec["error_direction"], ERROR_DIRECTIONS, f"{where}.error_direction"))
        if "summary" in spec:
            code, median, geometric = _choice(spec["summary"], SUMMARIES, f"{where}.summary")
            head.put("H", 12, code)
            head.data[59] = _bits(head.data[59], 0x04, median)
            head.data[112] = _bits(head.data[112], 0x20, geometric)
        if "area_fill" in spec:
            value = spec["area_fill"]
            if isinstance(value, bool):
                value = "to_x_axis" if value else "none"
            code = _choice(value, AREA_FILLS, f"{where}.area_fill")
            if code == 4 and body.data[71] not in (3, 4):
                raise FormatError(f"{where}: 'error_band' fills between error bands; also give error_style solid_band or dotted_band.")
            head.data[59] = head.data[59] & ~0x18 & 0xFF | {1: 0x08, 2: 0x18}.get(code, 0)
            body.data[12] = _bits(body.data[12], 0x80, code == 3)
            body.data[13] = _bits(body.data[13], 0x01, code == 4)
        if "hide" in spec:
            body.data[15] = _bits(body.data[15], 0x04, _flag(spec["hide"], f"{where}.hide"))
    if "name" in spec:
        chosen = _resolve_datasets(g, spec.get("dataset"), where)
        if len(chosen) != 1:
            raise FormatError(f"{where}.name can be given for one data set at a time.")
        column = _columns(g.project).get(_plot_records(chosen[0])[0].get("H", 4))
        number, name = next((n, name) for n, name, o in numbered_plots(g) if o is chosen[0])
        if column is None and not name.startswith("curve "):
            column = (1, number, name)  # survival curves
        if column is None:
            raise FormatError(f"{where}: this is a result, not a column of a data table, so it cannot be renamed.")
        _rename_dataset(g.project, column[0], column[1], str(spec["name"]), where)


def _rename_dataset(project: pb.ProjectFile, table: int, number: int, name: str, where: str) -> None:
    """Change a data set's title; legends and category labels follow it."""
    parse_markup(name)  # refuses unbalanced tags
    tables = list(re.finditer(r"<Table\b.*?</Table>", project.xml, re.S))
    if table > len(tables):
        raise FormatError(f"{where}: data table {table} was not found.")
    columns = list(re.finditer(r"<YColumn\b.*?</YColumn>", tables[table - 1].group(0), re.S))
    if number > len(columns):
        raise FormatError(f"{where}: the data table has no data set {number}.")
    column = columns[number - 1]
    old = column.group(0)
    title = f"<Title>{title_xml(name)}</Title>"
    new, count = re.subn(r"<Title>.*?</Title>|<Title\s*/>", lambda _m: title, old, count=1, flags=re.S)
    if not count:
        new = re.sub(r"^(<YColumn\b[^>]*>)", lambda m: m.group(1) + title, old, count=1)
    at = tables[table - 1].start() + column.start()
    project.xml = project.xml[:at] + new + project.xml[at + len(old):]


_POINT_SIZE = 249
_POINT_NAMES = (
    "BarBoxBordercolor", "barcolor", "barfillcolor", "bordercolor", "connectlinecolor", "curvecolor",
    "errorcolor", "fillcolor", "patterncolor", "symbolBorderColor", "symbolcolor",
)
# option -> [(bit in the "individually formatted" mask, color name, byte offset)]
_POINT_COLORS = {
    "color": [(2, "symbolcolor", 165), (17, "fillcolor", 173)],
    "fill_color": [(17, "fillcolor", 173)],
    "border_color": [(4, "BarBoxBordercolor", 205)],
    "error_color": [(10, "errorcolor", 185)],
}


def _blank_point(dataset: int, row: int) -> bytearray:
    rec = bytearray(_POINT_SIZE)
    struct.pack_into("<I3i", rec, 0, 0x17800, dataset, row, -1)
    for offset in (24, 40, 57, 69, 93, 105, 113, 117, 133, 141, 157, 161):
        struct.pack_into("<i", rec, offset, -1)
    rec[145] = 5
    rec[149:153] = rec[0:4]
    return rec


def _point_table(g: Graph, obj: Node, rows: int) -> tuple[Node, list[Val]]:
    """The whole-row point formats of one data set, grown to `rows` rows."""
    dataset = _plot_number(obj) - 1
    node = next(
        (n for n in g.sheet.children(0xAE)
         if n.get("I", 0) == dataset and n.get("I", 8) == _POINT_SIZE and n.get("I", 4) and n.get("i", 24) == -1),
        None,
    )
    index = next(i for i, o in enumerate(g.plots()) if o is obj)  # colors follow the drawing order
    levels = g.colors["PlotWithPoints_Array"][index]
    if not levels.v:
        levels.v.append(Val(6, []))
    colors = levels[0].v
    if node is None:
        node = Node(0xAE, struct.pack("<3I", dataset, 0, _POINT_SIZE), None)
        kids = g.sheet.kids
        kids.insert(next(i for i, k in enumerate(kids) if k.tag in (0xAE, 0x852)), node)
        colors.clear()
    count = node.get("I", 4)
    for row in range(count, rows):
        node.data += _blank_point(dataset, row)
    node.put("I", 4, max(rows, count))
    while len(colors) < node.get("I", 4):
        colors.append(Val(5, [(f"IPPlotPointFmt::{k}", Val(1, bytes(4))) for k in _POINT_NAMES]))
    return node, colors


def _apply_point(g: Graph, spec: dict[str, Any], where: str) -> None:
    _check_keys(spec, _POINT_OPTS, where)
    if "dataset" not in spec or "row" not in spec:
        raise FormatError(f"{where} needs 'dataset' and 'row' (1 = first row of the data table).")
    rows = spec["row"] if isinstance(spec["row"], list) else [spec["row"]]
    for obj in _resolve_datasets(g, spec["dataset"], where):
        for value in rows:
            row = int(_number(value, f"{where}.row", 1, 100000)) - 1
            node, colors = _point_table(g, obj, row + 1)
            at = 12 + row * _POINT_SIZE
            mask = struct.unpack_from("<I", node.data, at)[0]
            for key, slots in _POINT_COLORS.items():
                if key in spec:
                    rgba = parse_color(spec[key], f"{where}.{key}")
                    for bit, name, offset in slots:
                        mask |= 1 << bit
                        node.data[at + offset : at + offset + 4] = rgba
                        colors[row].set(f"IPPlotPointFmt::{name}", Val(1, rgba))
            if "symbol" in spec:
                mask |= 1 << 1
                struct.pack_into("<I", node.data, at + 36, _choice(spec["symbol"], SYMBOLS, f"{where}.symbol"))
            if "symbol_size" in spec:
                mask |= 1 << 3
                struct.pack_into("<f", node.data, at + 229, _number(spec["symbol_size"], f"{where}.symbol_size", 0, 72))
            struct.pack_into("<I", node.data, at, mask)
            node.data[at + 149 : at + 153] = node.data[at : at + 4]


def _apply_slice(g: Graph, spec: dict[str, Any], where: str) -> None:
    _check_keys(spec, _SLICE_OPTS, where)
    if "slice" not in spec or len(spec) < 2:
        raise FormatError(f"{where} needs 'slice' (1 = first row, or 'border' / 'inner_border') and 'color' or 'explode'.")
    found = g.slices()
    if found is None:
        raise FormatError(f"{where}: this graph is not a pie, donut or parts-of-whole graph.")
    plot, parts = found
    if spec["slice"] in ("border", "inner_border"):
        _apply_pie(g, {f"{spec['slice']}_color": spec.get("color")}, where)
        return
    index = int(_number(spec["slice"], f"{where}.slice", 1, len(parts.v))) - 1
    if "color" in spec:
        parts[index].set("PCFF_PieSlice::fillcolor", Val(1, parse_color(spec["color"], f"{where}.color")))
    if "explode" in spec:
        rec = _pie_record(g).children(0xD7)[index]
        rec.data[4] = _bits(rec.data[4], 0x10, _flag(spec["explode"], f"{where}.explode"))


def _pie_record(g: Graph) -> Node:
    for obj in g.plots():
        rec = obj.child(0x28).child(0xD6) if obj.child(0x28) is not None else None
        if rec is not None and len(rec.data) >= 600:
            return rec
    raise FormatError("This graph is not a pie, donut or parts-of-whole graph.")


def _apply_pie(g: Graph, spec: dict[str, Any], where: str) -> None:
    _check_keys(spec, _PIE_OPTS, where)
    rec, found = _pie_record(g), g.slices()
    if found is None:
        raise FormatError(f"{where}: this graph has no slice colors.")
    for key, bit, color, code_at, width_at, auto in (
        ("border", 0x01, "clOuterBorderColor", 40, 592, 0x01), ("inner_border", 0x02, "clInnerBorderColor", 48, 596, 0x02),
    ):
        if f"{key}_color" in spec:
            found[0].set(f"PCFF_PiePlotData::{color}", Val(1, parse_color(spec[f"{key}_color"], f"{where}.{key}_color")))
        if f"{key}_thickness" in spec:
            points = _thickness(spec[f"{key}_thickness"], f"{where}.{key}_thickness")
            rec.data[code_at] = thickness_code(points)
            rec.put("f", width_at, thickness_units(points))
            rec.data[588] &= ~auto & 0xFF
        if {key, f"{key}_color", f"{key}_thickness"} & set(spec):  # a color or width asks for the border
            rec.data[16] = _bits(rec.data[16], bit, _flag(spec.get(key, True), f"{where}.{key}"))
    if "total" in spec:
        rec.data[16] = _bits(rec.data[16], 0x08, _flag(spec["total"], f"{where}.total"))
    for key, offset in (("total_prefix", 56), ("total_suffix", 316)):
        if key in spec:
            raw = str(spec[key]).encode(ANSI, "replace")
            if len(raw) > 60:
                raise FormatError(f"{where}.{key} can have at most 60 characters.")
            rec.data[offset : offset + 61] = raw.ljust(61, b"\0")


def _pie_info(g: Graph) -> dict[str, Any]:
    rec, plot = _pie_record(g), g.slices()[0]
    return {
        "border": bool(rec.data[16] & 1), "border_color": color_text(plot["PCFF_PiePlotData::clOuterBorderColor"].v),
        "border_thickness": thickness_points(rec.get("f", 592)),
        "inner_border": bool(rec.data[16] & 2), "inner_border_color": color_text(plot["PCFF_PiePlotData::clInnerBorderColor"].v),
        "inner_border_thickness": thickness_points(rec.get("f", 596)),
        "total": bool(rec.data[16] & 8),
        "total_prefix": bytes(rec.data[56:316]).split(b"\0")[0].decode(ANSI, "replace"),
        "total_suffix": bytes(rec.data[316:377]).split(b"\0")[0].decode(ANSI, "replace"),
    }


# ---------------------------------------------------------------------------
# axes


def _apply_heatmap(g: Graph, spec: dict[str, Any], where: str) -> None:
    _check_keys(spec, _HEATMAP_OPTS, where)
    body = g.sheet.child(0xF4)
    if body is None:
        raise FormatError("This graph is not a heat map.")
    scale, scheme = body.child(0xF5), body.child(0xFE)
    name = spec.get("colormap")
    if name is None and {"low", "middle", "high"} & set(spec):
        name = "double_gradient" if "middle" in spec or struct.unpack_from("<I", scale.data, 12)[0] == 1 else "single_gradient"
    if name is not None:
        kind, number, many = _choice(name, COLORMAPS, f"{where}.colormap")
        if {"low", "middle", "high"} & set(spec) and number > 1:
            raise FormatError(f"{where}: low, middle and high need the colormap single_gradient or double_gradient.")
        if "middle" in spec and number != 1:
            raise FormatError(f"{where}.middle needs the colormap double_gradient.")
        scale.put("I", 12, kind)
        scale.put("I", 16, many)
        scheme.put("I", 4, kind)
        scheme.put("I", 8, number)
    for key, offset in (("missing_color", 20), ("outside_color", 24), ("middle", 28), ("low", 32), ("high", 36)):
        if key in spec:
            scale.data[offset : offset + 4] = parse_color(spec[key], f"{where}.{key}")
    for key, offset, auto in (("min", 28, 0x40), ("max", 36, 0x80)):
        if key in spec:
            if spec[key] == "auto":
                body.data[12] |= auto
                continue
            value = _number(spec[key], f"{where}.{key}")
            body.data[12] &= 0xFF ^ auto
            body.put("d", offset, value)
            body.put("d", offset + 24, value)
    if not body.get("d", 28) < body.get("d", 36):
        raise FormatError(f"{where}: min must be below max.")
    for key, bit in (("cell_border", 0x02), ("border", 0x01), ("values", 0x20)):
        if key in spec:
            body.data[12] = _bits(body.data[12], bit, _flag(spec[key], f"{where}.{key}"))
    for prefix, color_at, code_at, auto in (("cell_border", 96, 100, 1), ("border", 140, 144, 2)):
        if f"{prefix}_color" in spec:
            body.data[color_at : color_at + 4] = parse_color(spec[f"{prefix}_color"], f"{where}.{prefix}_color")
        if f"{prefix}_thickness" in spec:
            body.put("I", code_at, thickness_code(_thickness(spec[f"{prefix}_thickness"], f"{where}.{prefix}_thickness")))
            body.data[168] &= 0xFF ^ auto
    if "values_color" in spec:
        body.data[14] &= 0xFF ^ 0x08
        body.data[104:108] = parse_color(spec["values_color"], f"{where}.values_color")
    if "values_decimals" in spec:
        auto = spec["values_decimals"] == "auto"
        body.put("i", 128, -1 if auto else int(_number(spec["values_decimals"], f"{where}.values_decimals", 0, 9)))
    if "reverse_rows" in spec:
        body.data[80] = _bits(body.data[80], 0x02, _flag(spec["reverse_rows"], f"{where}.reverse_rows"))
    axes = g.sheet.children(0x25)
    if "row_labels" in spec:
        names = _choice(spec["row_labels"], {"titles": 0x02, "numbers": 0}, f"{where}.row_labels")
        axes[3].data[27] = _bits(axes[3].data[27], 0x02, names)
    if "column_labels" in spec:
        names = _choice(spec["column_labels"], {"titles": 0x08, "letters": 0}, f"{where}.column_labels")
        axes[0].child(0x88).data[0] = _bits(axes[0].child(0x88).data[0], 0x08, names)


def _heatmap_info(g: Graph) -> dict[str, Any]:
    body = g.sheet.child(0xF4)
    scale, scheme = body.child(0xF5), body.child(0xFE)
    axes = g.sheet.children(0x25)
    flags = body.data[12]
    out = {
        "colormap": next((n for n, v in COLORMAPS.items() if v[1] == scheme.get("I", 8)), "categorical"),
        "min": body.get("d", 28), "max": body.get("d", 36), "outside_color": color_text(scale.data[24:28]),
        "missing_color": color_text(scale.data[20:24]), "cell_border": bool(flags & 2), "border": bool(flags & 1),
        "values": bool(flags & 0x20), "row_labels": "titles" if axes[3].data[27] & 2 else "numbers",
        "column_labels": "titles" if axes[0].child(0x88).data[0] & 8 else "letters",
        "cell_border_color": color_text(body.data[96:100]), "border_color": color_text(body.data[140:144]),
        "values_color": color_text(body.data[104:108]), "values_decimals": "auto" if body.get("i", 128) < 0 else body.get("i", 128),
        "reverse_rows": bool(body.data[80] & 2),
    }
    if scheme.get("I", 8) < 2:
        out.update(low=color_text(scale.data[32:36]), high=color_text(scale.data[36:40]))
        if scheme.get("I", 8) == 1:
            out["middle"] = color_text(scale.data[28:32])
    return out


def _nice_interval(span: float) -> float:
    step = 10.0 ** math.floor(math.log10(span / 2))
    return next(step * m for m in (5, 2, 1) if span / (step * m) >= 2 or m == 1)


def _apply_axis(g: Graph, axis: int, spec: dict[str, Any], where: str) -> None:
    _check_keys(spec, _AXIS_OPTS, where)
    recs = g.axis_records(axis)
    main = recs[0]
    extra = main.child(0xAD)
    setup = g.sheet.children(0xA5)[axis]  # which ticks are set by the user
    obj = g.axis_object(axis)
    if obj is None and axis == 2:
        raise FormatError(f"{where}: nothing is plotted on a right Y axis. Use edit_dialog (Format Graph, 'Right Y axis') first.")
    numeric = {"min", "max", "interval", "start", "minor_ticks", "scale", "number_format", "decimals", "thousands",
               "prefix", "suffix"} & set(spec)
    if numeric and main.child(0x27) is not None:
        raise FormatError(f"{where}: this axis shows categories, not numbers, so {sorted(numeric)} do not apply.")

    if {"scale", "min", "max"} & set(spec):
        if g.segments(axis) > 1:
            raise FormatError(f"{where}: this axis has a gap; set the range of each part with edit_dialog.")
        old = main.data[28]
        code = _choice(spec["scale"], SCALES, f"{where}.scale") if "scale" in spec else old
        if code not in SCALES.values():
            raise FormatError(f"{where}: the range of this kind of scale can only be set with edit_dialog.")
        lo, hi = _axis_range(main)
        lo = _number(spec["min"], f"{where}.min") if "min" in spec else lo
        hi = _number(spec["max"], f"{where}.max") if "max" in spec else hi
        if not lo < hi:
            raise FormatError(f"{where}: min must be below max (got {lo:g} and {hi:g}).")
        if code:
            if lo <= 0:
                raise FormatError(f"{where}: a log axis needs a minimum above 0; give 'min' (now {lo:g}) with 'scale'.")
            log = math.log10 if code == 1 else math.log2
            lo, hi = round(log(lo), 12), round(log(hi), 12)
        if code != old:
            for rec in recs:
                rec.data[28] = code
                rec.data[26] = _bits(rec.data[26], 0x20, code)
                rec.put("H", 52, 9 if code == 1 else 0)
            if extra is not None:
                extra.data[29] &= 0xFE  # minor ticks chosen, not automatic
            main.put("d", 54, 1.0 if code else _nice_interval(hi - lo))
            main.put("d", 62, 0.0)
            g.rulers()[axis].put("H", 46, code)
            if len(setup.data) > 66:
                setup.data[64] = setup.data[66] = code
        ruler = g.rulers()[axis]
        ruler.put("2d", 16, lo, hi)
        ruler.put("d", 32, lo)
        ruler.data[40] |= 0x0C  # range set by the user, not automatic
        setup.data[4] |= 0x0C
        main.put("2d", 2, lo, hi)
        main.put("d", 70, lo)
    if "interval" in spec:
        main.put("d", 54, _number(spec["interval"], f"{where}.interval", 1e-300))
        setup.data[6] |= 0x01
    if "start" in spec:
        main.put("d", 62, _number(spec["start"], f"{where}.start"))
        setup.data[6] |= 0x08
    if "minor_ticks" in spec:
        main.put("H", 52, int(_number(spec["minor_ticks"], f"{where}.minor_ticks", 0, 10)))
        if extra is not None:
            extra.data[29] &= 0xFE
    if "reverse" in spec:
        on = _flag(spec["reverse"], f"{where}.reverse")
        for rec in recs:
            rec.put("H", 82, int(on))
        main.put("d", 70, main.get("d", 10 if on else 2))
    if "tick_direction" in spec:
        name = _choice(spec["tick_direction"], TICK_DIRECTIONS, f"{where}.tick_direction")
        outside = (2, 1, 2)[axis]  # 1 = up/left, 2 = down/right
        code = {"none": 0, "both": 3, "out": outside, "in": 3 - outside}[name]
        for rec in recs:
            rec.put("H", 78, code)
    if "tick_length" in spec:
        code = _choice(spec["tick_length"], TICK_LENGTHS, f"{where}.tick_length")
        rec = obj.child(0x22) if obj is not None else None
        if rec is None:
            raise FormatError(f"{where}: the axis is hidden, so its ticks cannot be formatted.")
        rec.data[0] = rec.data[8] = code
        rec.put("f", 16, float(code))
    if "number_format" in spec:
        code = _choice(spec["number_format"], NUMBER_FORMATS, f"{where}.number_format")
        for rec in recs:
            rec.put("H", 84, code)
            rec.data[88] = _bits(rec.data[88], 0x08, code == 3)
    if "decimals" in spec:
        auto = spec["decimals"] == "auto"
        for rec in recs:
            rec.data[27] = _bits(rec.data[27], 0x04, not auto)
            if not auto:
                rec.put("H", 86, int(_number(spec["decimals"], f"{where}.decimals", 0, 9)))
    if "thousands" in spec:
        code = _choice(spec["thousands"], THOUSANDS, f"{where}.thousands")
        for rec in recs:
            node = rec.child(0x88)
            if node is not None:
                node.data[0] = node.data[0] & ~0x94 & 0xFF | code
    for key, offset in (("prefix", 112), ("suffix", 102)):
        if key in spec:
            raw = str(spec[key]).encode(ANSI, "replace")
            if len(raw) > 9:
                raise FormatError(f"{where}.{key} can have at most 9 characters.")
            for rec in recs:
                rec.data[offset : offset + 10] = raw.ljust(10, b"\0")
    if "label_angle" in spec:
        angle = int(_number(spec["label_angle"], f"{where}.label_angle", 0, 90))
        for rec in recs:
            node = rec.child(0x77)
            if node is None:
                if angle:
                    raise FormatError(f"{where}: the labels of this axis cannot be angled.")
                continue
            node.put("I", 0, angle)
            rec.data[26] = rec.data[26] & 0x3F | (0 if angle == 0 else 0x40 if angle == 90 else 0x80)
            placing = rec.child(0xAD)
            if placing is not None and len(placing.data) >= 40:
                placing.data[29] &= ~0x04 & 0xFF  # placement chosen by the user
                placing.data[39] = int(angle == 90)
        g.rect.data[29] = _bits(g.rect.data[29], 0x04, 0 < angle < 90)
    if "label_position" in spec:
        code = _choice(spec["label_position"], LABEL_SIDES[axis], f"{where}.label_position")
        for rec in recs:
            rec.put("H", 80, code)
            placing = rec.child(0xAD)
            if placing is not None:
                placing.data[29] &= 0xFB  # placement chosen by the user
    font = {k: spec[k] for k in _FONT_OPTS if k in spec}
    if font:
        attrs, on, off = _style_attrs(g.fonts, font, where)
        for rec in recs:
            if 0 in attrs:
                rec.put("H", 34, attrs[0])
            if 9 in attrs:
                rec.put("H", 38, attrs[1])
                font_size = rec.child(0xAD)
                if font_size is not None:
                    font_size.put("f", 33, attrs[9] / 1000.0)
            rec.data[42] = (rec.data[42] | on) & ~off & 0xFF
    if "label_color" in spec:
        rgba = parse_color(spec["label_color"], f"{where}.label_color")
        for segment in g.colors["IPGAxis_Array"][axis].v:
            segment.set("IPGAxSeg::textcolor", Val(1, rgba))
    if {"color", "thickness", "dash"} & set(spec):
        line = obj.child(0x23) if obj is not None else None
        if line is None:
            raise FormatError(f"{where}: the axis is hidden, so its line cannot be formatted.")
        if "color" in spec:
            g.object_colors(obj).set("PCFF_LineStyle::linecolor", Val(1, parse_color(spec["color"], f"{where}.color")))
        if "thickness" in spec:
            points = _thickness(spec["thickness"], f"{where}.thickness")
            line.data[0] = line.data[14] = thickness_code(points)
            line.put("f", 22, thickness_units(points))
            extra = g.axis_records(axis)[0].child(0xAD)
            if extra is not None:
                extra.data[29] &= ~0x02 & 0xFF  # no longer "Auto (1 pt)"
        if "dash" in spec:
            line.put("H", 2, _choice(spec["dash"], DASHES, f"{where}.dash"))
    if "show" in spec:
        if axis == 2:
            raise FormatError(f"{where}.show is available for the X and the left Y axis only.")
        shown = _flag(spec["show"], f"{where}.show")
        g.rect.data[29] = _bits(g.rect.data[29], (0x28, 0x50)[axis], not shown)
        bar = _scale_bar(g, axis)
        if shown:
            if bar is not None:
                _remove_object(g, bar)
        else:
            if bar is None:
                bar = _new_scale_bar(g, axis)
            visible = _flag(spec.get("scale_bar", False), f"{where}.scale_bar")
            g.object_colors(bar).set("PCFF_LineStyle::linecolor", Val(1, _BLACK if visible else _CLEAR))
    elif "scale_bar" in spec:
        bar = _scale_bar(g, axis) if axis < 2 else None
        if bar is None:
            raise FormatError(f"{where}: a scale bar replaces a hidden axis; give it together with 'show': false.")
        visible = _flag(spec["scale_bar"], f"{where}.scale_bar")
        g.object_colors(bar).set("PCFF_LineStyle::linecolor", Val(1, _BLACK if visible else _CLEAR))


# Prism replaces a hidden axis by a scale bar, a line it creates by itself.

def _scale_bar(g: Graph, axis: int) -> Node | None:
    flag = (0x10, 0x20)[axis]
    return next((o for o in g.objects() if o.get("H", 0) == 3 and o.data[29] & flag), None)


def _new_scale_bar(g: Graph, axis: int) -> Node:
    l, t, r, b = g.plot_rect()
    y = b + 450
    end = (l + (r - l) // 3, y) if axis == 0 else (l, y - (b - t) // 3)
    obj = _line_object([(l, y), end] if axis == 0 else [end, (l, y)], 1, 0, 0, False)
    obj.put("2H", 26, 2 * axis, (0x1000, 0x2000)[axis])
    _sync_frame(obj)
    _add_object(g, obj)
    return obj


def _remove_object(g: Graph, obj: Node) -> None:
    index = next(i for i, o in enumerate(g.objects()) if o is obj)
    g.box.kids.remove(obj)
    g.box.put("H", 4, g.box.get("H", 4) - 1)
    del g.colors["SEDObject_Array"].v[index]


# ---------------------------------------------------------------------------
# whole graph and titles


def _set_grid(g: Graph, grid: Any, where: str) -> None:
    if isinstance(grid, bool):
        grid = {"x": grid, "y": grid}
    _check_keys(grid, _GRID_OPTS, where)
    records = g.sheet.children(0xA4)
    if len(records) < 2:
        raise FormatError(f"{where}: this graph has no grid.")
    for i, prefix in enumerate(("", "minor_")):
        rec = records[i]
        for key, offset in (("x", 16), ("y", 18)):
            if prefix + key in grid:
                rec.put("H", offset, int(_flag(grid[prefix + key], f"{where}.{prefix}{key}")))
        if prefix + "thickness" in grid:
            points = _thickness(grid[prefix + "thickness"], f"{where}.{prefix}thickness")
            rec.put("H", 4, thickness_code(points))
            rec.put("H", 20, thickness_code(points))
            rec.put("f", 24, thickness_units(points))
        if prefix + "dash" in grid:
            rec.put("H", 8, _choice(grid[prefix + "dash"], DASHES, f"{where}.{prefix}dash"))
        if prefix + "color" in grid:
            g.colors["PCFF_GridLine_Array"].v[i] = Val(1, parse_color(grid[prefix + "color"], f"{where}.{prefix}color"))
    if g.rect.data[30] == 0 and any(rec.get("H", 16) or rec.get("H", 18) for rec in records[:2]):
        g.rect.data[30] = 3


def _set_frame(g: Graph, name: str, where: str) -> None:
    code = _choice(name, FRAMES, where)
    if g.rect.data[30] != 3 or code:  # 3 = grid without frame
        g.rect.data[30] = code
    g.rect.data[47] = _bits(g.rect.data[47], 0x08, name == "ticks_in")
    g.rect.data[28] = _bits(g.rect.data[28], 0x02, name == "offset")
    style = g.sheet.child(0xA3)
    if style is None:
        raise FormatError(f"{where}: this graph has no frame record.")
    style.put("H", 8, code)
    for i, rec in enumerate(g.sheet.children(0x25)):
        if i % 3 == 0:
            rec.put("H", 32, 120 if name == "offset" else 0)
            mirror = rec.child(0x88)
            if mirror is not None:
                mirror.data[0] = _bits(mirror.data[0], 0x02, code)


def _set_size(g: Graph, spec: dict[str, Any], where: str) -> None:
    l, t, r, b = g.plot_rect()
    for key, axes in (("width_cm", (0,)), ("height_cm", (1, 2))):
        if key not in spec:
            continue
        size = int(round(_number(spec[key], f"{where}.{key}", 0.5, 60) * UNITS_PER_CM))
        if key == "width_cm":
            r = l + size
        else:
            t = max(b - size, 300)
            b = t + size
        rulers = g.rulers()
        for axis in axes:
            if axis < len(rulers):
                rulers[axis].put("H", 42, size)
            for rec in g.axis_records(axis):
                old = rec.get("H", 30)
                rec.put("H", 30, size)
                for label in rec.children(0x27) if old else []:  # places of the category labels
                    label.put("2H", 0, *(int(round(v * size / old)) for v in label.get("2H", 0)))
    g.rect.put("4H", 0, l, t, r, b)
    shape = g.sheet.child(0x9E)
    if shape is not None and len(shape.data) > 94:
        shape.data[94] = 0  # shape chosen by the user


def _apply_graph(g: Graph, spec: dict[str, Any], where: str) -> None:
    _check_keys(spec, _GRAPH_OPTS, where)
    if "background" in spec:
        g.colors.set("PCFF_Graph::bkgndcolor", Val(1, parse_color(spec["background"], f"{where}.background")))
    if "frame" in spec:
        _set_frame(g, re.sub(r"[\s-]+", "_", str(spec["frame"]).strip().lower()), f"{where}.frame")
    if "origin" in spec:
        code = _choice(spec["origin"], {"automatic": 0x00, "lower_left": 0x10}, f"{where}.origin")
        for ruler, setup in zip(g.rulers(), g.sheet.children(0xA5)):
            ruler.data[40] = ruler.data[40] & 0x0F | code
            setup.data[4] = setup.data[4] & 0x0F | code
            setup.data[6] &= 0xF9
    if "width_cm" in spec or "height_cm" in spec:
        _set_size(g, spec, where)
    if "grid" in spec:
        _set_grid(g, spec["grid"], f"{where}.grid")
    common = {new: spec[old] for old, new in (("font", "font"), ("font_size", "size"), ("text_color", "color")) if old in spec}
    if common:
        for obj in [*g.titles().values(), *g.legends()]:
            set_text(obj, g.fonts, common, where)
        numbers = {("label_color" if k == "color" else k): v for k, v in common.items()}
        for axis in range(3):
            if g.axis_object(axis) is not None:
                _apply_axis(g, axis, numbers, where)


def _apply_title(g: Graph, key: str, value: Any) -> None:
    if value is None or isinstance(value, bool):
        spec: Any = {"show": bool(value)}
    elif isinstance(value, (str, int, float)):
        spec = {"text": value}
    else:
        spec = value
    _check_keys(spec, _TEXT_OPTS, key)
    obj = g.titles().get(key)
    if obj is None:
        raise FormatError(f"This graph has no {key}.")
    if str(spec.get("text", "")).strip() and "show" not in spec:
        spec = {**spec, "show": True}
    set_text(obj, g.fonts, spec, key)
    if "background" in spec:
        g.object_colors(obj).set("PCFF_FillStyle::fillcolor", Val(1, parse_color(spec["background"], f"{key}.background")))
    if "show" in spec and _flag(spec["show"], f"{key}.show") != _title_shown(obj):
        obj.data[28], obj.data[29] = (0x30, 0x01) if spec["show"] else (0x32, 0x03)
        frame = obj.child(0xDB)
        if frame is not None and len(frame.data) >= 40:
            frame.data[36:38] = obj.data[28:30]
        for plot in g.plots():  # parts-of-whole graphs keep their own switch
            pie = plot.child(0x28).child(0xD6) if plot.child(0x28) is not None else None
            if pie is not None and key == "title":
                pie.data[16] = _bits(pie.data[16], 0x04, spec["show"])
        if key == "title" and g.sheet.child(0xF4) is not None:  # and so do heat maps
            g.sheet.child(0xF4).data[12] = _bits(g.sheet.child(0xF4).data[12], 0x04, spec["show"])


def _title_shown(obj: Node) -> bool:
    return obj.data[29] & 0x02 == 0


# ---------------------------------------------------------------------------
# added objects


def _position(g: Graph, x: Any, y: Any, units: str, where: str) -> tuple[int, int]:
    """Page position of a point given in data values, cm or fractions of the plot area."""
    l, t, r, b = g.plot_rect()
    fx, fy = _number(x, f"{where}.x"), _number(y, f"{where}.y")
    if units == "cm":
        return int(round(l + fx * UNITS_PER_CM)), int(round(b - fy * UNITS_PER_CM))
    if units == "fraction":
        return int(round(l + fx * (r - l))), int(round(b - fy * (b - t)))
    if max(g.segments(0), g.segments(1)) > 1:
        raise FormatError(f"{where}: on a graph with an axis gap, give positions in cm or fraction.")

    def along(axis: int, value: float, length: int) -> float:
        rec = g.axis_records(axis)[0]
        labels = rec.children(0x27)
        if labels:  # categories: 1 is the middle of the first one
            middle = [n.get("H", 0) + n.get("H", 2) / 2 for n in labels]
            if len(middle) == 1:
                return middle[0] + (value - 1) * labels[0].get("H", 2)
            low = min(max(int(math.floor(value)) - 1, 0), len(middle) - 2)
            return middle[low] + (value - 1 - low) * (middle[low + 1] - middle[low])
        lo, hi = _axis_range(rec)
        if rec.data[28]:
            if value <= 0:
                raise FormatError(f"{where}: positions on a log axis must be above 0.")
            value, lo, hi = math.log10(value), math.log10(lo), math.log10(hi)
        if hi == lo:
            raise FormatError(f"{where}: the axis range is unknown; give positions in cm or fraction.")
        part = (value - lo) / (hi - lo)
        return (1 - part if rec.get("H", 82) else part) * length

    return int(round(l + along(0, fx, r - l))), int(round(b - along(1, fy, b - t)))


def _line_object(points: list[tuple[int, int]], thickness: float, dash: int, ends: int, bracket: bool) -> Node:
    """A line, arrow or bracket, laid out like those in Prism's own Portfolio files."""
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    if min(xs) < 0 or min(ys) < 0 or max(*xs, *ys) > 60000:
        raise FormatError("An added object lies outside the page.")
    box = (min(xs), min(ys), max(xs), max(ys))
    obj = Node(0x20, bytes(30), [])
    obj.put("5H", 0, 3, max(box[0] - 72, 0), max(box[1] - 72, 0), box[2] + 72, box[3] + 72)
    obj.put("8H", 10, *box, *box)
    obj.put("2H", 26, 0 if bracket else 1, 0x0004)
    code = thickness_code(thickness)
    style = Node(0x23, bytes(26), None)
    style.put("2H", 0, code, dash)
    style.put("2H", 8, ends, 1)
    style.put("H", 14, code)
    style.put("H", 18, 1)
    style.put("f", 22, thickness_units(thickness))
    shape = Node(0xD8, struct.pack("<8I", 2, 0, 0, int(bracket), int(bracket), 2 * int(bracket), len(points), ends), [])
    for i, (x, y) in enumerate(points):
        shape.kids.append(Node(0xD9, struct.pack("<4I4B", 2, x, y, 0, i, 4, 0, 0), None))
    obj.kids += [
        Node(0x84, bytes(2), None),
        Node(0xDB, struct.pack("<I3i5I", 11, 0, 0, -1, 1, 1, 1, 1, 1) + bytes(174), None),
        style,
        shape,
        Node(0x78, bytes(24), None),
        Node(0xA9, struct.pack("<Ii2I4H", 4, -1, 0, 0, 1, 0, 1, 0) + bytes(20), None),
    ]
    _sync_frame(obj)
    return obj


def _text_object(g: Graph, x: int, y: int, spec: dict[str, Any], where: str) -> Node:
    """A free text, made from the graph's own title object."""
    titles = g.titles()
    source = titles.get("title") or next(iter(titles.values()), None)
    if source is None:
        raise FormatError(f"{where}: this graph has no text object to copy.")
    obj = source.clone()
    obj.kids = [k for k in obj.kids if k.tag not in (0x71, 0x20C5, 0x102B)]
    obj.put("2H", 26, 0, 0)
    for tag in (0x84, 0x31, 0x2F, 0x30):
        node = obj.child(tag)
        if node is not None:
            node.data[:] = bytes(len(node.data))
    rec = obj.child(0x2B)
    ids = [o.child(0x2B).get("H", 0) for o in g.objects() if o.child(0x2B) is not None]
    number = 1 + max(*ids, 8)
    rec.put("H", 0, number)
    frame = obj.child(0xDB)
    if frame is not None and len(frame.data) >= 210:
        frame.data[40:136] = bytes(96)
        frame.put("2i", 154, 0, number)
    base = {k: v for k, v in _style_runs(obj)[0][1].items() if k in (0, 1, 9, 10)}
    _store_text(obj, " ", [(0, base)])
    style = {"size": 10, **{k: spec[k] for k in (*_FONT_OPTS, "color") if k in spec}}
    turn = {"rotation": spec["rotation"]} if spec.get("rotation") else {}
    set_text(obj, g.fonts, {**style, "text": spec["text"], **turn}, where)
    # Prism recomputes the size when it draws; it keeps the position.
    size = float(style["size"])
    lines = read_text(obj).split("\r")
    width = max(sum(1.0 if ord(c) > 0x2E7F else 0.56 for c in line) for line in lines) * size * UNITS_PER_INCH / 72
    height = len(lines) * size * 1.15 * UNITS_PER_INCH / 72
    if turn and abs(math.sin(math.radians(float(spec["rotation"])))) > 0.7:  # upright
        width, height = height, width
    shift = {"left": 0.0, "center": 0.5, "right": 1.0}.get(str(spec.get("align", "center")).lower())
    if shift is None:
        raise FormatError(f"{where}.align must be left, center or right.")
    left, top = max(0.0, x - shift * width), max(0.0, y - height / 2)
    box = [int(round(v)) for v in (left, top, left + width, top + height)]
    obj.put("4H", 2, max(box[0] - 60, 0), max(box[1] - 60, 0), box[2] + 60, box[3] + 60)
    obj.put("4H", 10, max(box[0] - 24, 0), max(box[1] - 24, 0), box[2] + 24, box[3] + 24)
    obj.put("4H", 18, *box)
    _sync_frame(obj)
    return obj


_CLEAR = bytes((255, 255, 255, 0))
_BLACK = bytes((0, 0, 0, 255))


def _add_object(g: Graph, obj: Node, line: bytes = _BLACK, fill: bytes = _CLEAR) -> None:
    if obj.get("H", 0) == 3:  # lines are numbered
        number = sum(1 for o in g.objects() if o.get("H", 0) == 3)
        obj.child(0xDB).put("I", 4, number)
        obj.child(0xD8).put("I", 4, number)
    last = max(i for i, k in enumerate(g.box.kids) if k.tag == 0x20)
    g.box.kids.insert(last + 1, obj)
    g.box.put("H", 4, g.box.get("H", 4) + 1)
    g.colors["SEDObject_Array"].v.append(
        Val(5, [
            ("PCFF_BorderStyle::bordercolor", Val(1, _BLACK)),
            ("PCFF_FillStyle::fillcolor", Val(1, fill)),
            ("PCFF_FillStyle::patterncolor", Val(1, _BLACK)),
            ("PCFF_FillStyle::symbolcolor", Val(1, _BLACK)),
            ("PCFF_LineStyle::linecolor", Val(1, line)),
        ])
    )


def _apply_add(g: Graph, spec: dict[str, Any], where: str) -> None:
    _check_keys(spec, _ADD_OPTS, where)
    kind = str(spec.get("type", "")).strip().lower()
    if kind not in _ADD_TYPES:
        raise FormatError(f"{where}.type must be one of {sorted(_ADD_TYPES)}, got {spec.get('type')!r}.")
    units = str(spec.get("units", "data")).strip().lower()
    if units not in ("data", "cm", "fraction"):
        raise FormatError(f"{where}.units must be data, cm or fraction.")
    need = {"text": ("x", "y", "text"), "bracket": ("x", "x2", "y")}.get(kind, ("x", "y", "x2", "y2"))
    missing = [k for k in need if k not in spec]
    if missing:
        raise FormatError(f"{where}: a {kind} also needs {missing}.")
    x, y = _position(g, spec["x"], spec["y"], units, where)
    if kind == "text":
        fill = parse_color(spec["background"], f"{where}.background") if "background" in spec else _CLEAR
        _add_object(g, _text_object(g, x, y, spec, where), fill=fill)
        return
    color = parse_color(spec.get("color", "black"), f"{where}.color")
    thickness = _thickness(spec.get("thickness", 1), f"{where}.thickness")
    dash = _choice(spec.get("dash", "solid"), DASHES, f"{where}.dash")
    if kind != "bracket":
        x2, y2 = _position(g, spec["x2"], spec["y2"], units, where)
        ends = {"line": 0, "arrow": 1, "double_arrow": 3}[kind]
        _add_object(g, _line_object([(x, y), (x2, y2)], thickness, dash, ends, False), line=color)
        return
    x2, _ = _position(g, spec["x2"], spec["y"], units, where)
    x, x2 = sorted((x, x2))
    drop = int(round(_number(spec.get("drop", 0.15), f"{where}.drop", 0, 10) * UNITS_PER_CM))
    _add_object(g, _line_object([(x, y + drop), (x2, y + drop), ((x + x2) // 2, y)], thickness, dash, 0, True), line=color)
    if spec.get("label"):
        style = {k: v for k, v in spec.items() if k in (*_FONT_OPTS, "color")}
        height = float(style.get("size", 10)) * UNITS_PER_INCH / 72
        # Asterisks sit in the upper half of their line.
        lift = 0.25 if set(str(spec["label"])) <= {"*"} else 0.65
        label = _text_object(g, (x + x2) // 2, int(y - height * lift), {**style, "text": spec["label"]}, where)
        _add_object(g, label)


def _legend_placed(obj: Node) -> bool:
    node = obj.child(0x84)
    return node is not None and not (node.data[0] & 0x08 or node.data[1] & 0x20)  # the other bits say where the text is from


def _legend_sizes(g: Graph) -> list[float]:
    """Text size of each legend entry."""
    return [float(_text_info(o, {}).get("size", 10)) for o in g.legends()]


def _place_legend(g: Graph, position: Any, arrangement: Any, old_sizes: list[float]) -> None:
    """Move the legend entries; Prism keeps one object per data set."""
    items = g.legends()
    where = "legend.position"
    if isinstance(position, str):
        place = re.sub(r"[\s-]+", "_", position.strip().lower())
        if place not in LEGEND_PLACES:
            raise FormatError(f"{where}: {position!r} is not one of {list(LEGEND_PLACES)} or {{x, y, units}}.")
    elif isinstance(position, dict):
        _check_keys(position, {"x", "y", "units"}, where)
        if "x" not in position or "y" not in position:
            raise FormatError(f"{where} needs x and y, the upper left corner of the legend.")
        place = "point"
    elif position is None:
        place = "keep"
    else:
        raise FormatError(f"{where} must be a name or {{x, y, units}}.")
    if place == "auto":
        if arrangement is not None:
            raise FormatError("legend.arrangement needs a position other than 'auto'.")
        for obj in items:
            obj.child(0x84).data[0] |= 0x08
            _sync_frame(obj)
        return
    way = _choice(arrangement, {"vertical": 0, "horizontal": 1}, "legend.arrangement") if arrangement is not None else (
        1 if place in ("top", "bottom") else 0)
    sizes = []
    for obj, old, new in zip(items, old_sizes, _legend_sizes(g)):
        l, t, r, b = obj.get("4H", 10)
        sizes.append(((r - l) * new / old, (b - t) * new / old))
    gap = 0.25 * UNITS_PER_CM
    if way:
        width, height = sum(w for w, _ in sizes) + gap * (len(sizes) - 1), max(h for _, h in sizes)
    else:
        width, height = max(w for w, _ in sizes), sum(h for _, h in sizes)
    l, t, r, b = g.plot_rect()
    edge = 0.2 * UNITS_PER_CM
    middle = (l + r - width) / 2
    titles = {k: o for k, o in g.titles().items() if _title_shown(o)}
    if place == "point":
        x, y = _position(g, position["x"], position["y"], str(position.get("units", "data")).lower(), where)
    elif place == "keep":
        x, y = items[0].get("2H", 10)
    elif place == "right":
        x, y = r + 4 * edge, t
    elif place == "top":
        x, y = middle, min([t, *(o.get("H", 12) for k, o in titles.items() if k == "title")]) - edge - height
    elif place == "bottom":
        below = [o.get("H", 16) for k, o in titles.items() if k == "x_title"]
        axis = g.axis_object(0)
        if axis is not None:
            below.append(axis.get("H", 16))
        x, y = middle, max([b, *below]) + edge
    else:
        x = l + edge if place.endswith("left") else r - edge - width
        y = t + edge if "top" in place else b - edge - height
    x, y = max(x, 0.0), max(y, 0.0)
    if x + width > 60000 or y + height > 60000:
        raise FormatError(f"{where} lies outside the page.")
    for obj, (w, h) in zip(items, sizes):
        box = list(obj.get("12H", 2))
        dx, dy = x - box[4], y - box[5]
        obj.put("12H", 2, *(max(0, int(round(v + (dy if i % 2 else dx)))) for i, v in enumerate(box)))
        flags = obj.child(0x84).data
        flags[0], flags[1] = flags[0] & 0xF7, flags[1] & 0xDF
        _sync_frame(obj)
        if way:
            x += w + gap
        else:
            y += h


def _paper_record(project: pb.ProjectFile) -> Node | None:
    """The project's page size; all graphs and layouts share it."""
    return next((n for n in _walk(project.root) if n.tag == 0x03 and len(n.data or b"") >= 56), None)


def paper(project: pb.ProjectFile) -> "str | list[float] | None":
    """Name of the paper, or [width, height] in cm."""
    rec = _paper_record(project)
    if rec is None:
        return None
    w, h = sorted(v / 6 for v in rec.get("2I", 0))
    for name, (_, pw, ph) in PAPERS.items():
        if abs(w - pw) <= 2 and abs(h - ph) <= 2:
            return name
    return [round(w * 0.0254, 1), round(h * 0.0254, 1)]


def set_paper(project: pb.ProjectFile, value: Any, where: str = "page.paper") -> None:
    """Set the page size of the project; layouts keep being upright or landscape."""
    rec = _paper_record(project)
    if rec is None:
        raise FormatError("This project holds no page size. Open and save it in Prism 10 first.")
    if isinstance(value, str):
        name = next((n for n in PAPERS if n.lower() == value.strip().lower()), None)
        if name is None:
            raise FormatError(f"{where}: {value!r} is not one of {list(PAPERS)} or [width_cm, height_cm].")
        code, w, h = PAPERS[name]
    elif isinstance(value, (list, tuple)) and len(value) == 2:
        w, h = sorted(int(round(_number(v, where, 11, 90) / 0.0254)) for v in value)
        code = 256  # user-defined
    else:
        raise FormatError(f"{where} must be one of {list(PAPERS)} or [width_cm, height_cm].")
    rec.put("2I", 0, w * 6, h * 6)
    rec.put("2I", 8, w, h)
    rec.put("4H", 48, 1, 0, 0, code)


def title_as_text(project: pb.ProjectFile, graph: "int | str", key: str, wanted: dict[str, Any]) -> None:
    """Hide a title that Prism keeps rewriting and put a text object in its place.

    Titles of graphs made from results (histograms) and of bubble plots are
    written anew whenever the project is opened.
    """
    g = open_graph(project, graph)
    title = g.titles()[key]
    l, t, r, b = title.get("4H", 18)
    x, y = (l + r) // 2, (t + b) // 2
    for obj in [o for o in g.objects() if o.get("H", 0) == 2 and o.data[28] & 0x30 != 0x30]:
        ol, ot, or_, ob = obj.get("4H", 18)
        if abs((ol + or_) / 2 - x) < 0.5 * UNITS_PER_CM and abs((ot + ob) / 2 - y) < 0.5 * UNITS_PER_CM:
            _remove_object(g, obj)  # the text of an earlier call
    spec = {k: wanted[k] for k in (*_FONT_OPTS, "color") if wanted.get(k) is not None}
    spec["text"] = wanted.get("text") or " "
    side = title.child(0x71)
    if side is not None and len(side.data) >= 8 and side.get("I", 4) == 1:
        spec["rotation"] = 270 if key == "y2_title" else 90
    obj = _text_object(g, x, y, spec, key)
    _apply_title(g, key, False)
    _add_object(g, obj)
    g.store()


# ---------------------------------------------------------------------------
# public entry points


def apply_changes(project: pb.ProjectFile, graph: "int | str", changes: dict[str, Any]) -> None:
    """Apply one change set to a loaded project."""
    _check_keys(changes, TOP_KEYS, "changes")
    if not changes:
        raise FormatError(f"'changes' is empty. Sections: {sorted(TOP_KEYS)}.")
    if "page" in changes:
        set_paper(project, _check_keys(changes["page"], _PAGE_OPTS, "page").get("paper"))
    g = open_graph(project, graph)
    legend_sizes = _legend_sizes(g)
    if "graph" in changes:
        _apply_graph(g, changes["graph"], "graph")
    for key in TITLE_KEYS:
        if key in changes:
            _apply_title(g, key, changes[key])
    for key, axis in AXIS_KEYS.items():
        if key in changes:
            _apply_axis(g, axis, changes[key], key)
    if "heatmap" in changes:
        _apply_heatmap(g, changes["heatmap"], "heatmap")
    if "legend" in changes:
        spec = _check_keys(changes["legend"], _LEGEND_OPTS, "legend")
        legends = g.legends()
        if not legends:
            raise FormatError("This graph shows no legend. Turn it on with edit_dialog (Format Graph, 'Show legend').")
        for obj in legends:
            set_text(obj, g.fonts, spec, "legend")
            if "background" in spec:
                g.object_colors(obj).set(
                    "PCFF_FillStyle::fillcolor", Val(1, parse_color(spec["background"], "legend.background"))
                )
    if "pie" in changes:
        _apply_pie(g, changes["pie"], "pie")
    for section, handler in (
        ("datasets", _apply_dataset), ("points", _apply_point), ("slices", _apply_slice), ("add", _apply_add),
    ):
        if section in changes:
            items = changes[section] if isinstance(changes[section], list) else [changes[section]]
            for i, item in enumerate(items):
                handler(g, item, f"{section}[{i}]")
    spec = changes.get("legend") or {}
    if "position" in spec or "arrangement" in spec:  # last, when the plot area and the texts are settled
        _place_legend(g, spec.get("position"), spec.get("arrangement"), legend_sizes)
    g.store()


def _text_info(obj: Node, fonts: dict[int, str]) -> dict[str, Any]:
    try:
        attrs = _style_runs(obj)[0][1]
    except FormatError:
        return {"text": read_text(obj)}
    out = {
        "text": read_text(obj),
        "font": fonts.get(attrs.get(0, 0), "Arial"),
        "size": round(attrs[9] / 1000, 2) if 9 in attrs else attrs.get(1, 10),  # 10 pt is not stored
    }
    for bit, key in ((1, "bold"), (2, "italic"), (4, "underline")):
        if attrs.get(2, 0) & bit:
            out[key] = True
    if 8 in attrs:
        out["color"] = color_text(struct.pack("<i", attrs[8]))
    return out


def _axis_info(g: Graph, axis: int, obj: Node, fonts: dict[int, str]) -> dict[str, Any]:
    rec = g.axis_records(axis)[0]
    numbers = rec.child(0x27) is None
    out: dict[str, Any] = {"type": "numbers" if numbers else "categories"}
    if numbers:
        try:
            lo, hi = _axis_range(rec)
        except FormatError:
            lo = hi = None
        out.update(
            min=lo, max=hi, interval=rec.get("d", 54), minor_ticks=rec.get("H", 52),
            scale=_name_of(SCALES, rec.data[28]), number_format=_name_of(NUMBER_FORMATS, rec.get("H", 84)),
            reverse=bool(rec.get("H", 82)), parts=g.segments(axis),
        )
    extra = rec.child(0xAD)
    size = extra.get("f", 33) if extra is not None and len(extra.data) >= 37 else 0
    out.update(
        font=fonts.get(rec.get("H", 34), "Arial"),
        size=round(size, 2) if size > 0 else rec.get("H", 38),
        bold=bool(rec.data[42] & 1),
        label_color=color_text(g.colors["IPGAxis_Array"][axis][0]["IPGAxSeg::textcolor"].v),
    )
    line = obj.child(0x23)
    if line is not None:
        out["thickness"] = thickness_points(line.get("f", 22))
        out["dash"] = _name_of(DASHES, line.get("H", 2))
    out["color"] = color_text(g.object_colors(obj)["PCFF_LineStyle::linecolor"].v)
    if axis < 2:
        out["show"] = not g.rect.data[29] & (0x20, 0x40)[axis]
    return out


def _shown_as(body: Node) -> str:
    """Appearance of a data set, as far as it was identified in Prism's own graph types."""
    kind = body.data[67]
    if kind == 3:  # column scatter; a bar may be drawn behind the points
        return "points_and_bar" if body.data[15] & 0x10 else "points"
    if kind == 1 and not body.data[66]:
        return "symbols"  # grouped graphs: symbols or lines at the mean are stored like bars, without a bar color
    return _SHOWN_AS.get(kind, f"type {kind}")


def _dataset_info(g: Graph, obj: Node, number: int, name: str) -> dict[str, Any]:
    plot = g.plot_colors(obj)
    try:
        head, body = _plot_records(obj)
    except FormatError as exc:
        return {"dataset": number, "error": str(exc)}

    def color(key: str) -> str | None:
        value = plot.get(f"PCFF_Plot::{key}")
        return color_text(value.v) if value is not None else None

    size = body.get("f", 289)
    return {
        "dataset": number,
        "name": name,
        "hidden": bool(body.data[15] & 0x04),
        "shown_as": _shown_as(body),
        "symbol": _name_of(SYMBOLS, body.get("I", 109)),
        "symbol_size": "auto" if size < 0 else round(size, 2),
        "line": _name_of(CONNECT_STYLES, body.get("I", 8)),
        "line_thickness": thickness_points(body.get("f", 261)),
        "line_dash": _name_of(DASHES, head.get("H", 66)),
        "pattern": _name_of({**PATTERNS, "solid": 20} if body.get("I", 85) == 20 else PATTERNS, body.get("I", 85)),
        "area_fill": _name_of(AREA_FILLS, 4 if body.data[13] & 1 else 3 if body.data[12] & 0x80
                              else {0x08: 1, 0x18: 2}.get(head.data[59] & 0x18, 0)),
        "border_thickness": thickness_points(body.get("f", 265)),
        "error_style": _name_of(ERROR_STYLES, body.data[71]),
        "error_direction": _name_of(ERROR_DIRECTIONS, head.get("H", 8)),
        "error_thickness": thickness_points(body.get("f", 269)),
        **{key: color(name) for key, name in _PLOT_COLOR_KEYS.items()},
        "legend": bool(head.data[58] & 0x02),
    }


def describe(project: pb.ProjectFile, graph: "int | str" = 1) -> dict[str, Any]:
    """Current formatting of one graph, in the words format_graph accepts."""
    index = graph_index(project, graph)
    g = open_graph(project, index)
    fonts = g.fonts.names()
    l, t, r, b = g.plot_rect()
    out: dict[str, Any] = {
        "graph": index,
        "name": g.name,
        "width_cm": round((r - l) / UNITS_PER_CM, 2),
        "height_cm": round((b - t) / UNITS_PER_CM, 2),
        "background": color_text(g.colors["PCFF_Graph::bkgndcolor"].v),
        "page": {"paper": paper(project)},
        "frame": {0: "none", 1: "plain", 2: "ticks", 3: "none"}.get(g.rect.data[30], g.rect.data[30]),
    }
    grids = g.sheet.children(0xA4)
    if len(grids) >= 2:
        shown = g.rect.data[30] != 0
        out["grid"] = {
            prefix + key: shown and bool(rec.get("H", offset))
            for prefix, rec in zip(("", "minor_"), grids) for key, offset in (("x", 16), ("y", 18))
        }
    for name, obj in g.titles().items():
        out[name] = {**_text_info(obj, fonts), "show": _title_shown(obj)}
    slices = g.slices()
    if slices is not None:
        out["slices"] = [
            {"slice": i, "color": color_text(s["PCFF_PieSlice::fillcolor"].v)} for i, s in enumerate(slices[1].v, 1)
        ]
        try:
            out["pie"] = _pie_info(g)
        except (FormatError, KeyError):
            pass
    else:
        for key, axis in AXIS_KEYS.items():
            obj = g.axis_object(axis)
            if obj is not None:
                out[key] = _axis_info(g, axis, obj, fonts)
        out["datasets"] = [_dataset_info(g, o, n, name) for n, name, o in numbered_plots(g) if g.plot_colors(o)]
    if g.sheet.child(0xF4) is not None:
        out["heatmap"] = _heatmap_info(g)
        out.pop("datasets", None)
    if g.legends():
        out["legend"] = [_text_info(o, fonts) for o in g.legends()]
        x, y = g.legends()[0].get("2H", 10)
        out["legend_position"] = (
            {"x": round((x - l) / UNITS_PER_CM, 2), "y": round((b - y) / UNITS_PER_CM, 2), "units": "cm"}
            if _legend_placed(g.legends()[0]) else "auto"
        )
    added = [_text_info(o, fonts) for o in g.objects() if o.get("H", 0) == 2 and o.data[28] & 0x30 != 0x30]
    texts = [t["text"] for t in added]
    lines = sum(1 for o in g.objects() if o.get("H", 0) == 3 and not o.data[29] & 0x30)
    if texts or lines:
        out["added"] = {"texts": texts, "text_sizes": [t.get("size") for t in added], "lines_arrows_brackets": lines}
    return out


def list_graphs(project: pb.ProjectFile) -> list[dict[str, Any]]:
    return [{"graph": i, "name": sheet_name(s)} for i, s in enumerate(graph_sheets(project), 1)]


def load(path: "str | Path") -> pb.ProjectFile:
    target = Path(path)
    if not target.is_file():
        raise FormatError(f"Project not found: {target}")
    try:
        return pb.ProjectFile(target)
    except pb.BlobError as exc:
        raise FormatError(str(exc)) from exc
