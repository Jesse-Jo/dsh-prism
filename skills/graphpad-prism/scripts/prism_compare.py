"""Compare a reference picture with a Prism graph, for an agent that rebuilds a figure.

The pictures are read, scaled and put side by side with GDI+, which is part of
Windows.  Nothing here judges the figure: the result is a sheet to look at and a
list of measured differences.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import math
import shutil
import tempfile
from pathlib import Path
from typing import Any

import graphpad_bridge as gb
import prism_format as pf
import prism_project as pp


class CompareError(ValueError):
    """The pictures cannot be compared."""


# ---------------------------------------------------------------------------
# GDI+

_G = ctypes.WinDLL("gdiplus")
_P = ctypes.c_void_p
_I = ctypes.c_int
_F = ctypes.c_float
_PNG = "{557CF406-1A04-11D3-9A73-0000F81EF32E}"
_ARGB = 0x26200A


class _Startup(ctypes.Structure):
    _fields_ = [("version", ctypes.c_uint32), ("callback", _P), ("a", wt.BOOL), ("b", wt.BOOL)]


class _Rect(ctypes.Structure):
    _fields_ = [("x", _I), ("y", _I), ("w", _I), ("h", _I)]


class _RectF(ctypes.Structure):
    _fields_ = [("x", _F), ("y", _F), ("w", _F), ("h", _F)]


class _BitmapData(ctypes.Structure):
    _fields_ = [("w", ctypes.c_uint), ("h", ctypes.c_uint), ("stride", _I), ("format", _I), ("scan", _P), ("reserved", _P)]


for _name, _types in {
    "GdiplusStartup": [ctypes.POINTER(ctypes.c_size_t), ctypes.POINTER(_Startup), _P],
    "GdipCreateBitmapFromFile": [wt.LPCWSTR, ctypes.POINTER(_P)],
    "GdipCreateBitmapFromScan0": [_I, _I, _I, _I, _P, ctypes.POINTER(_P)],
    "GdipGetImageWidth": [_P, ctypes.POINTER(ctypes.c_uint)],
    "GdipGetImageHeight": [_P, ctypes.POINTER(ctypes.c_uint)],
    "GdipGetImageGraphicsContext": [_P, ctypes.POINTER(_P)],
    "GdipGraphicsClear": [_P, ctypes.c_uint32],
    "GdipSetInterpolationMode": [_P, _I],
    "GdipSetPixelOffsetMode": [_P, _I],
    "GdipDrawImageRectRectI": [_P, _P, _I, _I, _I, _I, _I, _I, _I, _I, _I, _P, _P, _P],
    "GdipBitmapLockBits": [_P, ctypes.POINTER(_Rect), ctypes.c_uint, _I, ctypes.POINTER(_BitmapData)],
    "GdipBitmapUnlockBits": [_P, ctypes.POINTER(_BitmapData)],
    "GdipSaveImageToFile": [_P, wt.LPCWSTR, _P, _P],
    "GdipDisposeImage": [_P],
    "GdipDeleteGraphics": [_P],
    "GdipCreateFontFamilyFromName": [wt.LPCWSTR, _P, ctypes.POINTER(_P)],
    "GdipDeleteFontFamily": [_P],
    "GdipCreateFont": [_P, _F, _I, _I, ctypes.POINTER(_P)],
    "GdipDeleteFont": [_P],
    "GdipCreateSolidFill": [ctypes.c_uint32, ctypes.POINTER(_P)],
    "GdipDeleteBrush": [_P],
    "GdipDrawString": [_P, wt.LPCWSTR, _I, _P, ctypes.POINTER(_RectF), _P, _P],
    "GdipFillRectangleI": [_P, _P, _I, _I, _I, _I],
}.items():
    getattr(_G, _name).argtypes = _types
    getattr(_G, _name).restype = ctypes.c_uint32

_started = False


def _check(status: int, what: str) -> None:
    if status:
        raise CompareError(f"{what} failed (GDI+ status {status}).")


def _start() -> None:
    global _started
    if not _started:
        token = ctypes.c_size_t()
        _check(_G.GdiplusStartup(ctypes.byref(token), ctypes.byref(_Startup(1, None, False, False)), None), "Starting GDI+")
        _started = True


class Picture:
    """A bitmap held by GDI+."""

    def __init__(self, handle: _P):
        self.handle = handle
        w, h = ctypes.c_uint(), ctypes.c_uint()
        _G.GdipGetImageWidth(handle, ctypes.byref(w))
        _G.GdipGetImageHeight(handle, ctypes.byref(h))
        self.w, self.h = w.value, h.value

    @classmethod
    def open(cls, path: Path, name: Path) -> "Picture":
        _start()
        handle = _P()
        if _G.GdipCreateBitmapFromFile(str(path), ctypes.byref(handle)) or not handle:
            raise CompareError(f"Cannot read {name} as a picture. Use PNG, JPG, BMP, GIF or TIF (of a PDF or SVG, give a screenshot).")
        return cls(handle)

    @classmethod
    def blank(cls, w: int, h: int) -> "Picture":
        _start()
        handle = _P()
        _check(_G.GdipCreateBitmapFromScan0(w, h, 0, _ARGB, None, ctypes.byref(handle)), "Making a picture")
        out = cls(handle)
        with out.graphics() as g:
            _G.GdipGraphicsClear(g, 0xFFFFFFFF)
        return out

    def graphics(self) -> "_Graphics":
        return _Graphics(self)

    def scaled(self, box: tuple[int, int, int, int], w: int, h: int, smooth: bool = True) -> "Picture":
        out = Picture.blank(max(1, w), max(1, h))
        out.paste(self, box, 0, 0, out.w, out.h, smooth)
        return out

    def paste(self, src: "Picture", box: tuple[int, int, int, int], x: int, y: int, w: int, h: int, smooth: bool = True) -> None:
        l, t, r, b = box
        with self.graphics() as g:
            _G.GdipSetInterpolationMode(g, 7 if smooth else 5)
            _G.GdipSetPixelOffsetMode(g, 4)
            _check(_G.GdipDrawImageRectRectI(g, src.handle, x, y, w, h, l, t, r - l, b - t, 2, None, None, None), "Scaling")

    def text(self, text: str, x: int, y: int, size: int = 15, color: int = 0xFFB00020) -> None:
        family, font, brush = _P(), _P(), _P()
        if _G.GdipCreateFontFamilyFromName("Arial", None, ctypes.byref(family)):
            return  # the sheet is usable without labels
        _G.GdipCreateFont(family, size, 1, 2, ctypes.byref(font))
        _G.GdipCreateSolidFill(color, ctypes.byref(brush))
        with self.graphics() as g:
            _G.GdipDrawString(g, text, -1, font, ctypes.byref(_RectF(x, y, 0, 0)), None, brush)
        _G.GdipDeleteBrush(brush)
        _G.GdipDeleteFont(font)
        _G.GdipDeleteFontFamily(family)

    def fill(self, x: int, y: int, w: int, h: int, color: int) -> None:
        brush = _P()
        _G.GdipCreateSolidFill(color, ctypes.byref(brush))
        with self.graphics() as g:
            _G.GdipFillRectangleI(g, brush, x, y, w, h)
        _G.GdipDeleteBrush(brush)

    def read(self) -> bytes:
        """Pixels as B, G, R, A, without padding."""
        data = _BitmapData()
        _check(_G.GdipBitmapLockBits(self.handle, ctypes.byref(_Rect(0, 0, self.w, self.h)), 1, _ARGB, ctypes.byref(data)), "Reading")
        try:
            return b"".join(ctypes.string_at(data.scan + y * data.stride, self.w * 4) for y in range(self.h))
        finally:
            _G.GdipBitmapUnlockBits(self.handle, ctypes.byref(data))

    def write(self, pixels: bytes) -> None:
        data = _BitmapData()
        _check(_G.GdipBitmapLockBits(self.handle, ctypes.byref(_Rect(0, 0, self.w, self.h)), 2, _ARGB, ctypes.byref(data)), "Writing")
        for y in range(self.h):
            ctypes.memmove(data.scan + y * data.stride, pixels[y * self.w * 4 : (y + 1) * self.w * 4], self.w * 4)
        _G.GdipBitmapUnlockBits(self.handle, ctypes.byref(data))

    def save(self, path: Path) -> None:
        clsid = (ctypes.c_byte * 16)()
        ctypes.windll.ole32.CLSIDFromString(ctypes.c_wchar_p(_PNG), ctypes.byref(clsid))
        _check(_G.GdipSaveImageToFile(self.handle, str(path), ctypes.byref(clsid), None), f"Saving {path}")

    def close(self) -> None:
        if self.handle:
            _G.GdipDisposeImage(self.handle)
            self.handle = None

    def __del__(self) -> None:
        try:
            self.close()
        except Exception:
            pass


class _Graphics:
    def __init__(self, picture: Picture):
        self.picture = picture

    def __enter__(self) -> _P:
        self.handle = _P()
        _check(_G.GdipGetImageGraphicsContext(self.picture.handle, ctypes.byref(self.handle)), "Drawing")
        return self.handle

    def __exit__(self, *_: Any) -> None:
        _G.GdipDeleteGraphics(self.handle)


# ---------------------------------------------------------------------------
# measuring


def _lab(rgb: tuple[int, int, int]) -> tuple[float, float, float]:
    r, g, b = ((c / 255 / 12.92) if c <= 10 else ((c / 255 + 0.055) / 1.055) ** 2.4 for c in rgb)
    xyz = (
        (0.4124 * r + 0.3576 * g + 0.1805 * b) / 0.9505, 0.2126 * r + 0.7152 * g + 0.0722 * b,
        (0.0193 * r + 0.1192 * g + 0.9505 * b) / 1.089,
    )
    x, y, z = (v ** (1 / 3) if v > 0.008856 else 7.787 * v + 16 / 116 for v in xyz)
    return 116 * y - 16, 500 * (x - y), 200 * (y - z)


def _distance(a: tuple[int, int, int], b: tuple[int, int, int]) -> float:
    return math.dist(_lab(a), _lab(b))


def _hex(rgb: tuple[int, int, int]) -> str:
    return "#%02x%02x%02x" % rgb


class _View:
    """A picture on white, at most `limit` pixels wide or high, with its background removed."""

    def __init__(self, picture: Picture, box: tuple[int, int, int, int], limit: int, smooth: bool):
        l, t, r, b = box
        scale = min(1.0, limit / max(r - l, b - t))
        small = picture.scaled(box, round((r - l) * scale), round((b - t) * scale), smooth)
        self.w, self.h, self.scale = small.w, small.h, scale
        raw = small.read()
        self.b, self.g, self.r = raw[0::4], raw[1::4], raw[2::4]
        edge = [*range(self.w), *range((self.h - 1) * self.w, self.h * self.w), *range(0, self.w * self.h, self.w)]
        counts: dict[tuple[int, int, int], int] = {}
        for i in edge:
            key = (self.r[i] >> 3, self.g[i] >> 3, self.b[i] >> 3)
            counts[key] = counts.get(key, 0) + 1
        common = max(counts, key=counts.get)  # type: ignore[arg-type]
        first = next(i for i in edge if (self.r[i] >> 3, self.g[i] >> 3, self.b[i] >> 3) == common)
        self.back = (self.r[first], self.g[first], self.b[first])
        br, bg, bb = self.back
        self.ink = bytes(
            1 if abs(r - br) + abs(g - bg) + abs(b - bb) > 60 else 0 for r, g, b in zip(self.r, self.g, self.b)
        )

    def content(self) -> tuple[int, int, int, int]:
        """Box around everything that is not background."""
        rows = [y for y in range(self.h) if 1 in self.ink[y * self.w : (y + 1) * self.w]]
        if not rows:
            raise CompareError("One of the pictures is empty.")
        cols = [x for x in range(self.w) if 1 in self.ink[x :: self.w]]
        return cols[0], rows[0], cols[-1] + 1, rows[-1] + 1

    def colors(self) -> list[dict[str, Any]]:
        """Colors of even areas, most frequent first; edges are skipped because they are blended."""
        counts: dict[tuple[int, int, int], int] = {}
        r, g, b, w = self.r, self.g, self.b, self.w
        for y in range(self.h - 1):
            for i in range(y * w, (y + 1) * w - 1):
                if not self.ink[i]:
                    continue
                p = (r[i], g[i], b[i])
                for j in (i + 1, i + w):
                    if abs(p[0] - r[j]) + abs(p[1] - g[j]) + abs(p[2] - b[j]) > 12:
                        break
                else:
                    counts[p] = counts.get(p, 0) + 1
        groups: list[list[Any]] = []
        for p, n in sorted(counts.items(), key=lambda kv: -kv[1])[:4000]:
            near = next((x for x in groups if _distance(x[0], p) < 8), None)
            if near is not None:
                near[1] += n
            elif len(groups) < 40:
                groups.append([p, n])
        total = sum(n for _, n in groups) or 1
        return [
            {"color": p, "share": n / total} for p, n in sorted(groups, key=lambda x: -x[1])
            if n / total >= 0.004 and n >= 6
        ][:16]

    def axes(self) -> tuple[int, int, int, int] | None:
        """Plot area: left and right end of the longest dark horizontal line, top and bottom of the longest vertical one."""
        dark = bytes(1 if r + g + b < 330 else 0 for r, g, b in zip(self.r, self.g, self.b))
        ends, places = [], []
        for lines in (
            [dark[y * self.w : (y + 1) * self.w] for y in range(self.h)], [dark[x :: self.w] for x in range(self.w)],
        ):
            runs = []
            for number, line in enumerate(lines):
                at, best = 0, (0, 0)
                for part in line.split(b"\0"):
                    if len(part) > best[1] - best[0]:
                        best = (at, at + len(part))
                    at += len(part) + 1
                runs.append((best[1] - best[0], number, best))
            longest = max(runs)
            same = [n for size, n, _ in runs if size >= 0.95 * longest[0] and abs(n - longest[1]) <= 8]
            ends.append(longest[2])
            places.append((min(same) + max(same) + 1) // 2)  # middle of a thick line
        l, t, r, b = self.content()
        (x0, x1), (y0, y1) = ends
        row, col = places
        if x1 - x0 < 0.25 * (r - l) or y1 - y0 < 0.25 * (b - t):
            return None
        # The first ticks lengthen both lines: the corner is where the axes cross.
        if abs(col - x0) < 0.12 * (x1 - x0):
            x0 = col
        if abs(row - y1) < 0.12 * (y1 - y0):
            y1 = row
        return x0, y0, x1, y1


def _full(picture: Picture, crop: Any, where: str) -> tuple[int, int, int, int]:
    if crop is None:
        return 0, 0, picture.w, picture.h
    if not isinstance(crop, (list, tuple)) or len(crop) != 4:
        raise CompareError(f"{where} must be [left, top, right, bottom] as fractions 0-1 of the picture.")
    l, t, r, b = (float(v) for v in crop)
    if not (0 <= l < r <= 1 and 0 <= t < b <= 1):
        raise CompareError(f"{where} must be fractions with 0 <= left < right <= 1 and 0 <= top < bottom <= 1, got {list(crop)}.")
    return round(l * picture.w), round(t * picture.h), round(r * picture.w), round(b * picture.h)


def _tight(picture: Picture, box: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
    view = _View(picture, box, 900, True)
    l, t, r, b = (v / view.scale for v in view.content())
    return (
        max(box[0], math.floor(box[0] + l)), max(box[1], math.floor(box[1] + t)),
        min(box[2], math.ceil(box[0] + r)), min(box[3], math.ceil(box[1] + b)),
    )


# ---------------------------------------------------------------------------
# the comparison

_PLACES = (
    ("top left", "top center", "top right"), ("middle left", "center", "middle right"),
    ("bottom left", "bottom center", "bottom right"),
)


def _blend(color: tuple[int, int, int], others: list[tuple[int, int, int]]) -> bool:
    """True if a color lies between two others, as the pixels along an edge do."""
    for i, a in enumerate(others):
        for b in others[i + 1 :]:
            line = [q - p for p, q in zip(a, b)]
            size = sum(v * v for v in line)
            if not size:
                continue
            at = sum((c - p) * v for c, p, v in zip(color, a, line)) / size
            if 0.05 < at < 0.95 and math.dist(color, [p + at * v for p, v in zip(a, line)]) < 14:
                return True
    return False


def _match_colors(ref: list[dict[str, Any]], made: list[dict[str, Any]]) -> dict[str, Any]:
    def plain(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        strong = [(255, 255, 255), (0, 0, 0), *(x["color"] for x in items if x["share"] >= 0.03)]
        return [x for x in items if x["share"] >= 0.03 or not _blend(x["color"], [c for c in dict.fromkeys(strong) if c != x["color"]])]

    ref = plain(ref)
    real = {m["color"] for m in plain(made)}
    pairs, missing, used = [], [], set()
    for item in ref:
        best = min(range(len(made)), key=lambda i: _distance(item["color"], made[i]["color"]), default=None)
        gap = _distance(item["color"], made[best]["color"]) if best is not None else 999.0
        entry = {"reference": _hex(item["color"]), "share_percent": round(100 * item["share"], 1)}
        if gap < 20:
            used.add(best)
            pairs.append({**entry, "prism": _hex(made[best]["color"]), "difference": round(gap, 1)})
        else:
            missing.append(entry)
    extra = [
        {"prism": _hex(m["color"]), "share_percent": round(100 * m["share"], 1)} for i, m in enumerate(made)
        if i not in used and m["color"] in real
    ]
    return {"matched": pairs, "only_in_reference": missing, "only_in_prism": extra}


def _grid_ink(view: _View, n: int = 60) -> list[float]:
    """Share of drawn pixels in each cell of an n x n grid."""
    out = []
    for j in range(n):
        y0, y1 = j * view.h // n, max((j + 1) * view.h // n, j * view.h // n + 1)
        rows = [view.ink[y * view.w : (y + 1) * view.w] for y in range(y0, min(y1, view.h))]
        for i in range(n):
            x0 = i * view.w // n
            x1 = max((i + 1) * view.w // n, x0 + 1)
            out.append(sum(sum(row[x0:x1]) for row in rows) / max(1, (x1 - x0) * len(rows)))
    return out


def _regions(ref: _View, made: _View) -> list[dict[str, Any]]:
    """Parts of the figure where one picture has something and the other nothing near it."""
    n = 60
    a, b = _grid_ink(ref, n), _grid_ink(made, n)

    def alone(x: list[float], y: list[float], i: int, j: int) -> bool:
        if x[j * n + i] < 0.08:
            return False
        near = (y[q * n + p] for q in range(max(0, j - 3), min(n, j + 4)) for p in range(max(0, i - 3), min(n, i + 4)))
        return max(near) < 0.04

    out = []
    for row in range(3):
        for col in range(3):
            cells = [(i, j) for j in range(row * 20, row * 20 + 20) for i in range(col * 20, col * 20 + 20)]
            miss = sum(alone(a, b, i, j) for i, j in cells)
            more = sum(alone(b, a, i, j) for i, j in cells)
            if max(miss, more) >= 5:
                out.append({"where": _PLACES[row][col], "only_in_reference": miss, "only_in_prism": more})
    return sorted(out, key=lambda x: -(x["only_in_reference"] + x["only_in_prism"]))[:5]


def _aligned(ref: Picture, rbox: tuple, made: Picture, mbox: tuple, rs: _View, ms: _View, axes: tuple) -> tuple[_View, _View]:
    """Both pictures on pages of one size, with the plot area of Prism laid on that of the reference."""
    a, b = axes if all(axes) else ((0, 0, rs.w, rs.h), (0, 0, ms.w, ms.h))
    fx, fy = (a[2] - a[0]) / (b[2] - b[0]), (a[3] - a[1]) / (b[3] - b[1])
    x, y, w, h = round(a[0] - b[0] * fx), round(a[1] - b[1] * fy), round(ms.w * fx), round(ms.h * fy)
    # what reaches far beyond the reference is cut off; the rest of the page must stay readable
    left, top = min(0, max(x, -rs.w)), min(0, max(y, -rs.h))
    right, bottom = max(rs.w, min(x + w, 2 * rs.w)), max(rs.h, min(y + h, 2 * rs.h))
    out = []
    for pic, box, view, (px, py, pw, ph) in ((ref, rbox, rs, (0, 0, rs.w, rs.h)), (made, mbox, ms, (x, y, w, h))):
        page = Picture.blank(right - left, bottom - top)
        page.fill(0, 0, page.w, page.h, 0xFF000000 | view.back[0] << 16 | view.back[1] << 8 | view.back[2])
        page.paste(pic, box, px - left, py - top, pw, ph)
        out.append(_View(page, (0, 0, page.w, page.h), 10_000, True))
        page.close()
    return out[0], out[1]


def _overlay(ref: _View, made: _View) -> Picture:
    """Reference in red, Prism in blue, both in dark grey."""
    out = Picture.blank(ref.w, ref.h)
    table = (b"\xff\xff\xff\xff", b"\x30\x30\xe0\xff", b"\xe0\x80\x10\xff", b"\x50\x50\x50\xff")
    out.write(b"".join(table[x | y << 1] for x, y in zip(ref.ink, made.ink)))
    return out


def _sheet(ref: Picture, rbox: tuple, made: Picture, mbox: tuple, overlay: "Picture | None") -> Picture:
    cell, height, pad, head = 620, 560, 10, 26
    parts: list[tuple[str, Picture, tuple]] = [("REFERENCE", ref, rbox), ("PRISM", made, mbox)]
    if overlay is not None:
        parts.append(("OVERLAY  red = only reference, blue = only Prism", overlay, (0, 0, overlay.w, overlay.h)))
    sizes = []
    for _, _, (l, t, r, b) in parts:
        scale = min(cell / (r - l), height / (b - t))
        sizes.append((max(1, round((r - l) * scale)), max(1, round((b - t) * scale))))
    tall = max(h for _, h in sizes)
    sheet = Picture.blank(len(parts) * (cell + 2 * pad), tall + head + pad)
    for i, ((name, pic, box), (w, h)) in enumerate(zip(parts, sizes)):
        x = i * (cell + 2 * pad) + pad
        sheet.text(name, x, 5)
        sheet.paste(pic, box, x, head, w, h)
        if i:
            sheet.fill(x - pad, 0, 1, sheet.h, 0xFFBBBBBB)
    return sheet


def _texts(info: dict[str, Any]) -> dict[str, Any]:
    """What the Prism graph says, to be read against the reference."""
    out: dict[str, Any] = {}
    for key in pf.TITLE_KEYS:
        item = info.get(key)
        if item and item.get("show"):
            out[key] = f"{item['text']}  ({item.get('font')} {item.get('size')} pt{', bold' if item.get('bold') else ''}{', italic' if item.get('italic') else ''})"
    for key in pf.AXIS_KEYS:
        axis = info.get(key)
        if axis:
            out[key] = {k: axis[k] for k in ("type", "min", "max", "interval", "scale", "labels") if k in axis}
    if info.get("legend"):
        out["legend"] = [x.get("text") for x in info["legend"]]
    if info.get("datasets"):
        out["datasets"] = [
            {k: d[k] for k in ("dataset", "name", "symbol", "line", "line_dash", "pattern", "error_style", "fill_color", "line_color") if d.get(k) is not None}
            for d in info["datasets"]
        ][:12]
    if info.get("added", {}).get("texts"):
        out["added_texts"] = info["added"]["texts"][:20]
    return out


CHECKLIST = [
    "graph type, orientation, order of groups and data sets",
    "values: heights of bars, positions of points, kind and direction of error bars",
    "every text: spelling, font, size, bold, italic, sub- and superscript",
    "axes: range, tick interval, scale, number format, gaps, frame, grid",
    "colors, patterns, symbols, symbol sizes, line widths and dashes of every data set",
    "legend: entries, order, position; added lines, arrows, significance marks",
]


def compare_figure(
    reference: "str | Path",
    candidate: "str | Path",
    *,
    graph: "int | str" = 1,
    reference_crop: Any = None,
    candidate_crop: Any = None,
    overlay: bool = True,
    out_dir: "str | Path | None" = None,
    basename: str | None = None,
) -> dict[str, Any]:
    """Put a reference picture and a Prism graph side by side and measure how they differ."""
    ref_path, made_path = Path(reference).resolve(), Path(candidate).resolve()
    for path in (ref_path, made_path):
        if not path.is_file():
            raise CompareError(f"File not found: {path}")
    if ref_path.suffix.lower() in (".pzfx", ".prism"):
        raise CompareError("reference must be a picture; give the Prism project as candidate.")
    out = gb._alloc_dir(out_dir)
    stem = gb._slug(basename or f"{made_path.stem}_compare")
    info: dict[str, Any] | None = None
    with tempfile.TemporaryDirectory(prefix="pzc_", dir=out) as tmp:
        ref_file = Path(tmp) / f"r{ref_path.suffix}"  # GDI+ keeps files open and is limited in path length
        shutil.copyfile(ref_path, ref_file)
        if made_path.suffix.lower() == ".pzfx":
            project = pf.load(made_path)
            number = pf.graph_index(project, graph)
            info = pf.describe(project, number)
            done = pp.export_project(made_path, graphs=[number], out_dir=tmp, basename="m", formats=["png"], png_dpi=300)
            made_file = Path(done["exports"][0]["file"])
        else:
            made_file = Path(tmp) / f"m{made_path.suffix}"
            shutil.copyfile(made_path, made_file)
        ref, made = Picture.open(ref_file, ref_path), Picture.open(made_file, made_path)
        try:
            rbox = _full(ref, reference_crop, "reference_crop")
            mbox = _full(made, candidate_crop, "candidate_crop")
            rbox, mbox = _tight(ref, rbox), _tight(made, mbox)
            rv, mv = _View(ref, rbox, 1100, False), _View(made, mbox, 1100, False)  # unblended colors
            colors = _match_colors(rv.colors(), mv.colors())
            rs, ms = _View(ref, rbox, 700, True), _View(made, mbox, 700, True)
            axes = rs.axes(), ms.axes()
            rf, mf = _aligned(ref, rbox, made, mbox, rs, ms, axes)
            regions = _regions(rf, mf)
            sheet = _sheet(ref, rbox, made, mbox, _overlay(rf, mf) if overlay else None)
            target = out / f"{stem}.png"
            sheet.save(target)
        finally:
            ref.close()
            made.close()
    ratio = [round((b[2] - b[0]) / (b[3] - b[1]), 3) for b in (rbox, mbox)]
    proportions: dict[str, Any] = {"reference_width_to_height": ratio[0], "prism_width_to_height": ratio[1]}
    findings = []
    if all(axes):
        shape = [round((a[2] - a[0]) / (a[3] - a[1]), 3) for a in axes]  # type: ignore[index]
        proportions.update(reference_axes_width_to_height=shape[0], prism_axes_width_to_height=shape[1])
        if abs(shape[0] / shape[1] - 1) > 0.06:
            text = f"The plot area of the reference is {shape[0]} times as wide as high, that of Prism {shape[1]}."
            if info:
                height = info["height_cm"]
                text += f" With height_cm {height}, set graph.width_cm to about {round(height * shape[0], 1)}."
            findings.append(text)
    elif abs(ratio[0] / ratio[1] - 1) > 0.08:
        findings.append(f"The drawn area of the reference is {ratio[0]} times as wide as high, that of Prism {ratio[1]}.")
    if colors["only_in_reference"]:
        findings.append("Colors of the reference that Prism does not show: " + ", ".join(c["reference"] for c in colors["only_in_reference"]) + ".")
    if colors["only_in_prism"]:
        findings.append("Colors only in Prism: " + ", ".join(c["prism"] for c in colors["only_in_prism"]) + ".")
    off = [c for c in colors["matched"] if c["difference"] >= 4]
    if off:
        findings.append("Similar but not equal colors (reference -> Prism): " + ", ".join(f"{c['reference']} -> {c['prism']}" for c in off) + ".")
    for key, name in (("only_in_reference", "reference"), ("only_in_prism", "Prism graph")):
        places = [x["where"] for x in regions if x[key] >= 5]
        if places:
            findings.append(f"Something is only in the {name} at: {', '.join(places)} (see the overlay; a moved legend or text counts too).")
    result: dict[str, Any] = {
        "ok": True, "preview": str(target), "findings": findings or ["Nothing large was measured. Small shifts, ranges, texts and values can still differ: look at the picture."],
        "proportions": proportions, "colors": colors, "look_at_the_picture_and_check": CHECKLIST,
        "note": "Texts and data values are not read from the pictures; compare them yourself. Fonts and spacing always differ a little.",
    }
    if info:
        result["prism_graph_says"] = _texts(info)
    return result
