#!/usr/bin/env python3
"""Local GraphPad Prism bridge.

This module does not try to emulate Prism.  It drives the copy of Prism
installed on this machine:

1. pick a Prism template (a .pzt / .pzfx file that already contains a graph),
2. replace the numeric/string data in its data table,
3. open the result in Prism, set the few graph properties Prism exposes to
   scripts, export PNG/PDF/EMF, and save an editable .pzfx project.

The graph and the analyses stay in Prism's proprietary representation.  That
is what makes the output genuinely "GraphPad" rather than a matplotlib lookalike.
"""

from __future__ import annotations

import argparse
import base64
import csv
import html
import json
import math
import os
import re
import shutil
import tempfile
import sys
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Sequence

import prism_graphs as pg
import prism_tables as pt
import prism_job
from prism_lock import prism_lock

VERSION = "0.7.4"

ROOT = Path(__file__).resolve().parent
# Relative paths from the MCP tools resolve against this directory.  The DSH
# bundle sets GP_WORKSPACE to the user's workspace; standalone use defaults to
# the directory that contains graphpad-lab.
WORKSPACE = Path(os.environ.get("GP_WORKSPACE") or ROOT.parent).expanduser().resolve()
GALLERY_DIR = ROOT / "gallery"
TEMPLATE_DIR = ROOT / "templates"
RENDERS_DIR = ROOT / "renders"

_PRISM_EXE_CANDIDATES = [
    r"C:\Program Files\GraphPad\Prism10\prism10_EN.exe",
    r"C:\Program Files\GraphPad\Prism10\prism10_CN.exe",
    r"C:\Program Files\GraphPad\Prism11\prism11_EN.exe",
    r"C:\Program Files\GraphPad\Prism11\prism11_CN.exe",
]

_TABLE_RE = re.compile(r"<Table\b[^>]*>.*?</Table>", re.S)
_YCOL_RE = re.compile(r"<YColumn\b[^>]*>.*?</YColumn>", re.S)
_XCOL_RE = re.compile(r"<XColumn\b[^>]*>.*?</XColumn>", re.S)
_XADV_RE = re.compile(r"<XAdvancedColumn\b[^>]*>.*?</XAdvancedColumn>", re.S)
_ROW_RE = re.compile(r"<RowTitlesColumn\b[^>]*>.*?</RowTitlesColumn>", re.S)


class GraphPadError(RuntimeError):
    """An error that should be shown to the caller verbatim."""


# ---------------------------------------------------------------------------
# small utilities


def _slug(text: str) -> str:
    text = re.sub(r"[^A-Za-z0-9]+", "_", str(text)).strip("_").lower()
    return text or "x"


def _cell(value: Any) -> str:
    """A Prism data cell.  Empty / NaN becomes an empty cell."""
    if value is None:
        return "<d></d>"
    if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
        return "<d></d>"
    if isinstance(value, bool):
        value = int(value)
    if isinstance(value, (int, float)):
        if isinstance(value, float):
            text = format(value, ".10g")
        else:
            text = str(value)
    else:
        text = str(value)
    return "<d>" + html.escape(text) + "</d>"


def _cell_row(values: Sequence[Any]) -> str:
    return "".join(_cell(v) for v in values)


def _num(value: Any) -> float | None:
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        return float(value)
    if isinstance(value, (int, float)):
        if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
            return None
        return float(value)
    try:
        return float(str(value).strip())
    except (TypeError, ValueError):
        return None


def _clean_num(value: Any) -> Any:
    """Keep numbers as compact strings and other values as text."""
    if value is None:
        return None
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, (int, float)):
        return value
    if isinstance(value, str):
        stripped = value.strip()
        if stripped == "":
            return None
        try:
            if re.fullmatch(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?", stripped):
                f = float(stripped)
                return int(f) if f.is_integer() and "e" not in stripped.lower() and "." not in stripped else f
        except ValueError:
            pass
        return value
    return value


def _resolve_prism() -> str:
    import prism_settings

    try:
        return prism_settings.find_prism()
    except prism_settings.SettingsError as exc:
        raise GraphPadError(str(exc)) from None


def _builtin_template_roots() -> list[Path]:
    roots: list[Path] = []
    seen: set[Path] = set()
    for exe in _PRISM_EXE_CANDIDATES:
        p = Path(exe)
        if p.exists():
            portfolio = p.parent / "Portfolio"
            resolved = portfolio.resolve()
            if portfolio.is_dir() and resolved not in seen:
                seen.add(resolved)
                roots.append(portfolio)
    # A different install path was used (settings or GP_PRISM_EXE).
    try:
        env = _resolve_prism()
    except GraphPadError:
        env = None
    if env:
        portfolio = Path(env).parent / "Portfolio"
        resolved = portfolio.resolve()
        if portfolio.is_dir() and resolved not in seen:
            seen.add(resolved)
            roots.append(portfolio)
    return roots


def _all_template_paths() -> list[Path]:
    paths: list[Path] = []
    seen: set[Path] = set()

    def add(p: Path) -> None:
        key = p.resolve()
        if key not in seen:
            seen.add(key)
            paths.append(p)

    for root in _builtin_template_roots():
        for p in sorted(root.rglob("*.pzt")):
            add(p)
    if TEMPLATE_DIR.is_dir():
        for p in sorted(TEMPLATE_DIR.rglob("*.pzt")):
            add(p)
        for p in sorted(TEMPLATE_DIR.rglob("*.pzfx")):
            add(p)
    # Native graph-type templates created on demand by prism_graphs.py.
    if pg.GENERATED_DIR.is_dir():
        for p in sorted(pg.GENERATED_DIR.glob("*.pzfx")):
            add(p)
    return paths


def preview_path(template_id: str) -> Path:
    """Where the preview picture of a template is kept."""
    return GALLERY_DIR / f"{template_id}.png"


# ---------------------------------------------------------------------------
# template metadata


@dataclass
class TableInfo:
    index: int
    id: str
    table_type: str
    x_format: str
    y_format: str
    n_y: int
    n_rows: int
    n_subcolumns: int


@dataclass
class TemplateInfo:
    id: str
    title: str
    path: Path
    source: str
    table_type: str
    table_count: int
    tables: list[TableInfo] = field(default_factory=list)
    preview: str | None = None
    gallery_ok: bool | None = None
    notes: str = ""


def _attr(tag: str, name: str, default: str = "") -> str:
    m = re.search(rf'\b{re.escape(name)}="([^"]*)"', tag)
    return m.group(1) if m else default


def _set_attr(tag: str, name: str, value: str) -> str:
    if re.search(rf'\b{re.escape(name)}="[^"]*"', tag):
        return re.sub(rf'\b{re.escape(name)}="[^"]*"', f'{name}="{value}"', tag, count=1)
    return tag[:-1].rstrip() + f' {name}="{value}">'


def _subcolumn_values(block: str) -> list[list[str]]:
    subs = re.findall(r"<Subcolumn>(.*?)</Subcolumn>", block, re.S)
    result: list[list[str]] = []
    for sub in subs:
        result.append(re.findall(r"<d>(.*?)</d>", sub, re.S))
    return result


def _count_data_cells(block: str) -> int:
    return len(re.findall(r"<d>(.*?)</d>", block, re.S))


def parse_template(path: str | Path) -> TemplateInfo:
    path = Path(path)
    text = path.read_text(encoding="utf-8-sig")
    tables: list[TableInfo] = []
    for i, m in enumerate(_TABLE_RE.finditer(text), start=1):
        block = m.group(0)
        start_tag = block[: block.find(">") + 1]
        ycols = _YCOL_RE.findall(block)
        n_sub = 1
        if ycols:
            counts = re.findall(r'\bSubcolumns="(\d+)"', ycols[0])
            n_sub = int(counts[0]) if counts else len(_subcolumn_values(ycols[0])) or 1
        rows = 0
        if ycols:
            rows = max((len(s) for s in _subcolumn_values(ycols[0])), default=0)
        xcols = _XCOL_RE.findall(block)
        if xcols:
            xsub = _subcolumn_values(xcols[0])
            rows = max(rows, max((len(s) for s in xsub), default=0))
        tables.append(
            TableInfo(
                index=i,
                id=_attr(start_tag, "ID"),
                table_type=_attr(start_tag, "TableType"),
                x_format=_attr(start_tag, "XFormat"),
                y_format=_attr(start_tag, "YFormat"),
                n_y=len(ycols),
                n_rows=rows,
                n_subcolumns=n_sub,
            )
        )
    first_type = tables[0].table_type if tables else ""
    if TEMPLATE_DIR in path.parents:
        source = "custom"
    elif pg.GENERATED_DIR in path.parents or ROOT in path.parents and "generated_templates" in path.parts:
        source = "generated"
    else:
        source = "builtin"
    return TemplateInfo(
        id=_slug(path.stem),
        title=path.stem,
        path=path,
        source=source,
        table_type=first_type,
        table_count=len(tables),
        tables=tables,
    )


_CURATED_NOTES: dict[str, str] = {
    "clean_column_scatter_sd": "Recommended. One-way column data: individual values, mean +/- SD; graph and axis titles are configurable.",
    "clean_column_scatter_sem": "Recommended. One-way column data: individual values, mean +/- SEM.",
    "clean_column_bar_sd": "Recommended. One-way column data: bars, individual points, mean +/- SD (Y axis starts at zero).",
    "clean_column_bar_sem": "Recommended. One-way column data: bars, individual points, mean +/- SEM (Y axis starts at zero).",
    "clean_column_points": "Recommended. One-way column data: individual points only, no summary line or error bars.",
    "clean_column_median_iqr": "Recommended. One-way column data: individual values with median and interquartile range.",
    "clean_xy_points_sd": "Recommended. XY data: mean points with SD error bars and legend.",
    "clean_xy_points_sem": "Recommended. XY data: mean points with SEM error bars and legend.",
    "clean_xy_line_sd": "Recommended. XY data: mean points joined by lines, with SD error bars.",
    "clean_grouped_bar_sd": "Recommended. Two-way data: grouped bars with individual points and mean +/- SD.",
    "clean_grouped_bar_sem": "Recommended. Two-way data: grouped bars with individual points and mean +/- SEM.",
    "clean_grouped_scatter_sd": "Recommended. Two-way data: grouped scatter with mean +/- SD, no bars.",
    "clean_grouped_separated_bar_sd": "Two-way data in a separated (not interleaved) bar layout.",
    "clean_survival": "Recommended. Survival data (X = time, Y = event 1/0 per group); Kaplan-Meier percent survival axis 0-100.",
    "clean_pie": "Parts-of-whole pie chart. Prism's default pie style may not display a graph title; categories come from row titles.",
    "clean_donut": "Parts-of-whole donut chart. Prism's default style may not display a graph title.",
    "scatter_plot_with_bars": "Column groups; bars + individual points. One-way table.",
    "geometric_mean": "Column groups; geometric mean style. One-way table.",
    "before_after": "Matched before/after column data; six columns in the stock example.",
    "box_and_whiskers_graph": "Column groups; box-and-whiskers. One-way table.",
    "line_between_groups": "Column groups with lines between groups. One-way table.",
    "rainbow_scatter": "Grouped data with coloured scatter. Two-way table.",
    "points_and_grouped_bars": "Grouped bars with points. Two-way table.",
    "dose_response_curves": "XY scatter with error bars (dose-response demo). Two Y data sets.",
    "confidence_bands": "XY data with fitted curve and confidence bands.",
    "area_fills": "XY multiple data sets drawn as area fills.",
    "left_and_right_y_axes": "XY with left and right Y axes.",
    "replicates_with_connected_means": "XY replicate values connected by mean lines.",
    "volcano_plot": "Volcano-style two-way/XY project (usually needs its own processed table).",
    "pie_chart": "Parts-of-whole pie chart; categories are row titles, values in column A.",
    "donut_plot": "Parts-of-whole donut chart.",
    "insert_a_picture": "Survival table and graph (despite the template name).",
    "column_scatter": "Column scatter; this stock template also carries stats tables.",
    "qc_graph": "Column groups on a QC-style graph; check for built-in reference lines.",
    "grid_lines": "No data table in the template; graph-only demo.",
    "theoretical_curves": "No data table in the template; graph-only demo.",
}


def list_templates(
    table_type: str | None = None,
    query: str | None = None,
    *,
    include_builtin: bool = True,
    include_generated: bool = False,
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for path in _all_template_paths():
        try:
            info = parse_template(path)
        except Exception:
            continue
        if not include_builtin and info.source == "builtin":
            continue
        if not include_generated and info.source == "generated":
            continue
        if table_type and info.table_type.lower() != table_type.lower():
            continue
        if query:
            hay = f"{info.id} {info.title} {info.table_type} {_CURATED_NOTES.get(info.id, '')}".lower()
            if query.lower() not in hay:
                continue
        picture = preview_path(info.id)
        row = {
            "id": info.id,
            "title": info.title,
            "source": info.source,
            "table_type": info.table_type,
            "table_count": info.table_count,
            "tables": [
                {
                    "index": t.index,
                    "id": t.id,
                    "type": t.table_type,
                    "y_columns": t.n_y,
                    "rows": t.n_rows,
                    "subcolumns": t.n_subcolumns,
                }
                for t in info.tables
            ],
            "path": str(info.path),
            "preview": str(picture) if picture.is_file() else None,
            "notes": _CURATED_NOTES.get(info.id, ""),
            "recommended": info.id.startswith("clean_") or info.source == "custom",
        }
        rows.append(row)
    rows.sort(key=lambda r: (r["source"] == "builtin", r["title"].lower()))
    return rows


def resolve_template(spec: str) -> TemplateInfo:
    p = Path(spec).expanduser()
    if p.is_file():
        return parse_template(p)
    candidates: list[TemplateInfo] = []
    for path in _all_template_paths():
        try:
            info = parse_template(path)
        except Exception:
            continue
        if spec.lower() in {info.id.lower(), info.title.lower(), path.name.lower(), path.stem.lower()}:
            candidates.append(info)
    if not candidates:
        # A forgiving substring match, only when unambiguous.
        for path in _all_template_paths():
            if spec.lower() in path.stem.lower():
                try:
                    candidates.append(parse_template(path))
                except Exception:
                    pass
        candidates = candidates[:1]
    if not candidates:
        raise GraphPadError(
            f"No template matched {spec!r}. Run list_templates to see available "
            "Prism templates. You can also pass a full path to a .pzt/.pzfx file."
        )
    # Prefer an exact id/title match, then custom over builtin.
    exact = [c for c in candidates if spec.lower() in {c.id.lower(), c.title.lower()}]
    chosen = (exact or candidates)[0]
    return chosen


# ---------------------------------------------------------------------------
# data replacement


@dataclass
class PreparedData:
    y: list[dict[str, Any]]  # name, subcolumns (list[list[Any]])
    x: list[Any] | None = None
    x_name: str | None = None
    row_titles: list[Any] | None = None
    n_rows: int = 0
    n_sub: int = 1


def _as_groups(data: dict[str, Any], kind: str) -> list[dict[str, Any]]:
    groups = data.get("groups")
    if groups is None and isinstance(data, list):
        groups = [{"name": f"Group {i + 1}", "values": g} for i, g in enumerate(data)]
    if not isinstance(groups, list) or not groups:
        raise GraphPadError(
            f"{kind} data needs a non-empty 'groups' list. Example: "
            '{"groups":[{"name":"Control","values":[1,2,3]},{"name":"Treated","values":[4,5]}]}'
        )
    out: list[dict[str, Any]] = []
    for i, g in enumerate(groups):
        if isinstance(g, (list, tuple)):
            out.append({"name": f"Group {i + 1}", "values": list(g)})
        elif isinstance(g, dict):
            if "values" not in g and "subcolumns" not in g:
                raise GraphPadError(f"Group {i + 1} has neither 'values' nor 'subcolumns'.")
            out.append(g)
        else:
            raise GraphPadError(f"Group {i + 1} must be an object or a list.")
    return out


def _rows_to_subcolumns(group: dict[str, Any], n_rows: int | None = None) -> tuple[list[list[Any]], int]:
    """Return (subcolumns, max_row_count) for XY/TwoWay style groups.

    Accepted forms:
      {"name":"A", "values":[1, 2, 3]}                  -> one subcolumn
      {"name":"A", "values":[[1,2], [3,4]]}             -> replicates per row
      {"name":"A", "subcolumns":[[1,2,3],[4,5,6]]}      -> explicit subcolumns
    """
    if "subcolumns" in group:
        raw_subs = group["subcolumns"]
        if not isinstance(raw_subs, list) or not raw_subs:
            raise GraphPadError(f"Group {group.get('name', '')!r} has empty subcolumns.")
        subs: list[list[Any]] = [list(s) if isinstance(s, (list, tuple)) else [s] for s in raw_subs]
        rows = max(len(s) for s in subs)
        if n_rows is not None:
            rows = max(rows, n_rows)
        for s in subs:
            s.extend([None] * (rows - len(s)))
        return subs, rows

    values = group.get("values", [])
    if not isinstance(values, list):
        raise GraphPadError(f"Group {group.get('name', '')!r}: 'values' must be a list.")
    # Flatten into rows -> subcolumns.
    rows_raw: list[list[Any]] = []
    for v in values:
        if isinstance(v, (list, tuple)):
            rows_raw.append(list(v))
        else:
            rows_raw.append([v])
    rows = max(len(rows_raw), n_rows or 0)
    n_sub = max((len(r) for r in rows_raw), default=1)
    n_sub = max(n_sub, 1)
    subs = [[None] * rows for _ in range(n_sub)]
    for r, row in enumerate(rows_raw):
        for j, v in enumerate(row):
            subs[j][r] = v
    return subs, rows


def _flat_values(group: dict[str, Any]) -> list[Any]:
    if "values" not in group:
        raise GraphPadError(f"Group {group.get('name', '')!r} needs a flat 'values' list.")
    values = group["values"]
    if not isinstance(values, list):
        raise GraphPadError(f"Group {group.get('name', '')!r}: 'values' must be a list.")
    out: list[Any] = []
    for v in values:
        if isinstance(v, (list, tuple)):
            raise GraphPadError(
                f"Group {group.get('name', '')!r}: nested values are not supported for column tables; "
                "stack all replicates in the flat list."
            )
        out.append(_clean_num(v))
    return out


def prepare_data(table_type: str, data: dict[str, Any] | list[Any]) -> PreparedData:
    if isinstance(data, list):
        data = {"groups": data}
    if not isinstance(data, dict):
        raise GraphPadError("Data must be a JSON object.")
    t = table_type.lower()

    if t == "oneway":
        groups = _as_groups(data, "One-way")
        y = [{"name": str(g.get("name", f"Group {i + 1}")), "subcolumns": [_flat_values(g)]} for i, g in enumerate(groups)]
        rows = max((len(s["subcolumns"][0]) for s in y), default=0)
        row_titles = data.get("row_titles")
        if row_titles is not None:
            if not isinstance(row_titles, list):
                raise GraphPadError("'row_titles' must be a list.")
            row_titles = [_clean_num(v) for v in row_titles]
        prepare = PreparedData(y=y, row_titles=row_titles, n_rows=rows, n_sub=1)
        return prepare

    if t in {"xy", "survival"}:
        x = data.get("x")
        if not isinstance(x, list) or not x:
            raise GraphPadError(
                "XY/Survival data needs an 'x' list. Example: "
                '{"x":[0,1,2],"y":[{"name":"Control","values":[1,2,3]}]}'
            )
        # XY/Survival data commonly names the data sets "y"; also accept
        # "groups" so the schema stays uniform.
        raw_groups = data.get("y")
        if raw_groups is None:
            raw_groups = data.get("groups")
        if raw_groups is None:
            raw_groups = data if isinstance(data, list) else None
        groups = _as_groups({"groups": raw_groups} if raw_groups is not None else {}, "XY")
        y: list[dict[str, Any]] = []
        rows = len(x)
        subcolumns: list[list[list[Any]]] = []
        for i, g in enumerate(groups):
            subs, nrows = _rows_to_subcolumns(g)
            rows = max(rows, nrows)
            subcolumns.append(subs)
            y.append({"name": str(g.get("name", f"Data {i + 1}")), "subcolumns": subs})
        n_sub = max((len(s) for s in subcolumns), default=1)
        for item in y:
            while len(item["subcolumns"]) < n_sub:
                item["subcolumns"].append([None] * rows)
            for s in item["subcolumns"]:
                s.extend([None] * (rows - len(s)))
        x_values = [_clean_num(v) for v in x] + [None] * (rows - len(x))
        p = PreparedData(y=y, x=x_values, x_name=data.get("x_name"), n_rows=rows, n_sub=n_sub)
        return p

    if t == "twoway":
        row_titles = data.get("row_titles")
        if row_titles is None:
            row_titles = data.get("rows")
        if not isinstance(row_titles, list) or not row_titles:
            raise GraphPadError(
                "Two-way data needs a non-empty 'row_titles' list. Example: "
                '{"row_titles":["Wk 0","Wk 1"],"groups":[{"name":"Placebo","values":[1,2]}]}'
            )
        groups = _as_groups(data, "Two-way")
        rows = len(row_titles)
        y = []
        n_sub = 1
        for i, g in enumerate(groups):
            subs, nrows = _rows_to_subcolumns(g, n_rows=rows)
            if nrows > rows:
                row_titles = list(row_titles) + [""] * (nrows - rows)
                rows = nrows
            n_sub = max(n_sub, len(subs))
            y.append({"name": str(g.get("name", f"Group {i + 1}")), "subcolumns": subs})
        for item in y:
            while len(item["subcolumns"]) < n_sub:
                item["subcolumns"].append([None] * rows)
            for s in item["subcolumns"]:
                s.extend([None] * (rows - len(s)))
        p = PreparedData(
            y=y,
            row_titles=[_clean_num(v) for v in row_titles],
            n_rows=rows,
            n_sub=n_sub,
        )
        return p

    if t == "partsofwhole":
        categories = data.get("categories")
        if categories is None:
            categories = data.get("row_titles")
        if not isinstance(categories, list) or not categories:
            raise GraphPadError(
                "Parts-of-whole data needs 'categories' (row labels) and 'values'. Example: "
                '{"categories":["A","B","C"],"values":[10,20,30]}'
            )
        values = data.get("values")
        if values is None and "groups" in data:
            groups = _as_groups(data, "Parts of whole")
            values = groups[0].get("values")
        if not isinstance(values, list):
            raise GraphPadError("Parts-of-whole data needs a 'values' list.")
        rows = len(categories)
        if len(values) != rows:
            raise GraphPadError("'categories' and 'values' must have the same length for a pie/donut chart.")
        p = PreparedData(
            y=[{"name": "", "subcolumns": [[_clean_num(v) for v in values]]}],
            row_titles=[_clean_num(v) for v in categories],
            n_rows=rows,
            n_sub=1,
        )
        return p

    raise GraphPadError(
        f"Data replacement for Prism table type {table_type!r} is not implemented. "
        "Supported table types: OneWay, XY, TwoWay, Survival, PartsOfWhole."
    )


def _ycol_xml(title: str, subcolumns: Sequence[Sequence[Any]], width: int = 120, decimals: int = 6) -> str:
    safe_title = html.escape(str(title))
    out = [
        f'<YColumn Width="{width}" Decimals="{decimals}" Subcolumns="{len(subcolumns)}">',
        f"<Title>{safe_title}</Title>",
    ]
    for vals in subcolumns:
        out.append("<Subcolumn>")
        out.extend(_cell(v) for v in vals)
        out.append("</Subcolumn>")
    out.append("</YColumn>")
    return "".join(out)


def _xcol_xml(tag: str, attrs: str, title: str, values: Sequence[Any]) -> str:
    opening = f"<{tag}{attrs}>"
    return (
        opening
        + f"<Title>{html.escape(str(title))}</Title>"
        + "<Subcolumn>"
        + "".join(_cell(v) for v in values)
        + "</Subcolumn>"
        + f"</{tag}>"
    )


def _set_row_titles(block: str, table_xml: str, values: Sequence[Any] | None) -> str:
    if values is None:
        return table_xml
    m = _ROW_RE.search(block)
    if not m:
        raise GraphPadError("This template has no column for row titles. Leave row_titles out, or use create_graph.")
    row_block = m.group(0)
    start = row_block[: row_block.find(">") + 1]
    new_row = start + "<Subcolumn>" + "".join(_cell(v) for v in values) + "</Subcolumn></RowTitlesColumn>"
    return table_xml[: m.start()] + new_row + table_xml[m.end() :]


def inject_data(
    template_path: str | Path,
    data: dict[str, Any] | list[Any],
    table_index: int = 1,
    *,
    x_name_override: str | None = None,
) -> tuple[str, dict[str, Any]]:
    """Return (new XML text, info) with data table `table_index` replaced."""
    path = Path(template_path)
    text = path.read_text(encoding="utf-8-sig")
    tables = list(_TABLE_RE.finditer(text))
    if not tables:
        raise GraphPadError(f"Template {path} contains no Prism data table.")
    if table_index < 1 or table_index > len(tables):
        raise GraphPadError(f"table {table_index} does not exist in {path.name} (it has {len(tables)}).")

    table_match = tables[table_index - 1]
    table_xml = table_match.group(0)
    start_tag = table_xml[: table_xml.find(">") + 1]
    ttype = _attr(start_tag, "TableType")
    prepared = prepare_data(ttype, data)

    # Update the table start tag for replicate-aware templates.
    new_start = start_tag
    yfmt = _attr(start_tag, "YFormat")
    if prepared.n_sub > 1 and yfmt.lower() in {"replicates", "single", ""}:
        if yfmt.lower() == "single":
            new_start = _set_attr(new_start, "YFormat", "replicates")
        new_start = _set_attr(new_start, "Replicates", str(prepared.n_sub))
    elif yfmt.lower() == "replicates" and _attr(start_tag, "Replicates"):
        new_start = _set_attr(new_start, "Replicates", str(prepared.n_sub))
    if new_start != start_tag:
        table_xml = new_start + table_xml[len(start_tag) :]
        start_tag = new_start

    # Row titles (categories for pie, row labels for two-way).
    rows = prepared.row_titles
    if rows is not None:
        table_xml = _set_row_titles(table_match.group(0), table_xml, rows)

    # X columns (XY / Survival).  Both the legacy and the advanced column are
    # stored in .pzfx files; keep them in sync.
    if prepared.x is not None:
        x_title_value = prepared.x_name if prepared.x_name is not None else x_name_override
        mask = _XCOL_RE.search(table_xml)
        if mask:
            block = mask.group(0)
            start = block[: block.find(">") + 1]
            attrs = start[len("<XColumn") : -1]
            title = x_title_value if x_title_value is not None else _attr(block, "Title", "")
            title_m = re.search(r"<Title>(.*?)</Title>", block, re.S)
            if title_m and x_title_value is None:
                title = html.unescape(title_m.group(1))
            new_block = _xcol_xml("XColumn", attrs, title, prepared.x)
            table_xml = table_xml[: mask.start()] + new_block + table_xml[mask.end() :]
        mask = _XADV_RE.search(table_xml)
        if mask:
            block = mask.group(0)
            start = block[: block.find(">") + 1]
            attrs = start[len("<XAdvancedColumn") : -1]
            title = x_title_value if x_title_value is not None else _attr(block, "Title", "")
            title_m = re.search(r"<Title>(.*?)</Title>", block, re.S)
            if title_m and x_title_value is None:
                title = html.unescape(title_m.group(1))
            new_block = _xcol_xml("XAdvancedColumn", attrs, title, prepared.x)
            table_xml = table_xml[: mask.start()] + new_block + table_xml[mask.end() :]

    # Replace Y columns in-place.  The template's graph is keyed to the table
    # and plots all data sets, so the number of columns can follow the data.
    new_y = "".join(_ycol_xml(g["name"], g["subcolumns"], width=120, decimals=6) for g in prepared.y)
    spans = list(_YCOL_RE.finditer(table_xml))
    if spans:
        table_xml = (
            table_xml[: spans[0].start()] + "\n" + new_y + "\n" + table_xml[spans[-1].end() :]
        )
    else:
        closing = table_xml.rfind("</Table>")
        if closing < 0:
            raise GraphPadError("Malformed template: missing </Table>.")
        table_xml = table_xml[:closing] + "\n" + new_y + "\n" + table_xml[closing:]

    new_text = text[: table_match.start()] + table_xml + text[table_match.end() :]
    info = {
        "template": str(path),
        "table": table_index,
        "table_type": ttype,
        "x_format": _attr(start_tag, "XFormat"),
        "y_format": _attr(start_tag, "YFormat"),
        "rows": prepared.n_rows,
        "datasets": len(prepared.y),
        "subcolumns": prepared.n_sub,
        "x_values": len(prepared.x) if prepared.x is not None else None,
    }
    return new_text, info


# ---------------------------------------------------------------------------
# rendering through the installed Prism


def _script_text(value: str) -> str:
    # A title in a Prism script is a double-quoted string.  Straight quotes only.
    # %s, %d and the like are fields (sheet name, date); any other % is literal.
    value = str(value).replace("\r", " ").replace("\n", " ")
    # Prism scripts are encoded with the system ANSI code page.  The micro sign
    # U+00B5 is not in GBK, while Greek small mu U+03BC is, so normalise it.
    value = value.replace("\u00b5", "\u03bc")
    if re.search(r"%[A-Za-z]", value):
        raise GraphPadError(
            f"In {value!r} Prism would replace '%' and the letter after it by a field such as the date. Put a space between "
            "them, or set this title with format_graph."
        )
    return value.replace('"', "'")


def _alloc_dir(out_dir: str | Path | None = None) -> Path:
    if out_dir:
        d = Path(out_dir).expanduser().resolve()
    else:
        import prism_settings

        base = Path(prism_settings.load()["output_folder"] or RENDERS_DIR)
        d = base / (time.strftime("%Y%m%d_%H%M%S") + "_" + uuid.uuid4().hex[:6])
    d.mkdir(parents=True, exist_ok=True)
    if not out_dir:
        _NEW_DIRS.append(d)
    return d


_NEW_DIRS: list[Path] = []


def drop_empty_dirs() -> None:
    """Remove the output folders of a failed call that stayed empty."""
    while _NEW_DIRS:
        try:
            _NEW_DIRS.pop().rmdir()  # fails if there is something in it
        except OSError:
            pass


def _format_number(value: float) -> str:
    if value == 0:
        return "0"
    return format(value, ".8g")


def _auto_range(values: Iterable[Any], *, include_zero: bool = False) -> tuple[float, float] | None:
    nums = [n for n in (_num(v) for v in values) if n is not None]
    if not nums:
        return None
    lo, hi = min(nums), max(nums)
    if include_zero:
        lo = min(lo, 0.0)
        hi = max(hi, 0.0)
    if lo == hi:
        pad = max(abs(lo) * 0.1, 1.0 if lo == 0 else abs(lo) * 0.05)
        lo, hi = lo - pad, hi + pad
    else:
        pad = (hi - lo) * 0.05
        lo -= pad
        hi += pad
    return lo, hi


def _all_y_values(prepared: PreparedData) -> list[Any]:
    vals: list[Any] = []
    for g in prepared.y:
        for s in g["subcolumns"]:
            vals.extend(s)
    return vals


def _run_script(lines: Sequence[str], script_path: Path, timeout: float = 120.0) -> str:
    exe = _resolve_prism()
    script_text = "\r\n".join(lines) + "\r\n"
    # Prism's script parser on this installation reads ANSI/GBK text, not
    # UTF-8: Chinese titles came out as mojibake when the script was UTF-8.
    # Write in the system ANSI code page by default, with an override for
    # testing UTF-16/UTF-8.
    # Use the Windows ANSI code page explicitly.  Under PYTHONUTF8=1,
    # locale.getpreferredencoding(False) reports "utf-8" even though Prism
    # still parses scripts with the system ANSI code page (GBK here).
    encoding = os.environ.get("GP_SCRIPT_ENCODING") or ("mbcs" if os.name == "nt" else "utf-8")
    if encoding.lower().replace("_", "-") in {"utf-16", "utf-16-le", "utf16", "utf16le"}:
        script_bytes = b"\xff\xfe" + script_text.encode("utf-16-le")
    else:
        try:
            script_bytes = script_text.encode(encoding)
        except UnicodeEncodeError:
            # Keep the script runnable even if the title contains a symbol the
            # local ANSI code page cannot represent.
            script_bytes = script_text.encode(encoding, errors="replace")
    script_path.write_bytes(script_bytes)
    log_path = script_path.with_suffix(".log")
    try:
        log_path.unlink()
    except OSError:
        pass
    # Prism's command line switch is literally `@"<path>"`.  Passing a Python
    # argument list makes the Windows runtime escape those quotes as \" which
    # Prism then fails to parse ("Unable to open file").  Pass the raw command
    # line instead.
    cmdline = f'"{exe}" /U /C @"{script_path}"'
    with prism_lock():
        import prism_warm

        kept_log = prism_warm.run_script(script_path, timeout)
        if kept_log is not None:
            return kept_log
        proc = pg.ui.prism_desktop.spawn(cmdline)
        prism_job.bind(proc)
        try:
            end = time.time() + timeout
            marker_seen = False
            asked: dict[int, float] = {}
            while time.time() < end:
                for dialog in pg.ui.move_dialogs_away(proc.pid):  # nobody answers it: a script has no user
                    if time.time() - asked.setdefault(dialog, time.time()) > 4:
                        raise GraphPadError(f"Prism stopped with a message: {pg.ui.dialog_message_text(dialog) or pg.ui._text(dialog)}")
                if log_path.exists():
                    try:
                        partial = log_path.read_text(encoding="utf-8", errors="replace")
                    except Exception:
                        partial = ""
                    if "No Errors" in partial or "PROBLEM!" in partial or "ERROR!" in partial:
                        marker_seen = True
                        # Give Prism a brief moment to exit by itself; a
                        # script-mode process normally exits immediately.
                        for _ in range(25):
                            if proc.poll() is not None:
                                break
                            time.sleep(0.1)
                        break
                if proc.poll() is not None:
                    break
                time.sleep(0.12)
            if proc.poll() is None and not marker_seen:
                raise GraphPadError(f"Prism did not finish within {timeout:g}s: {script_path}")
        finally:
            if proc.poll() is None:
                try:
                    proc.kill()
                    proc.wait(timeout=5)
                except Exception:
                    pass
    log = log_path.read_text(encoding="utf-8", errors="replace") if log_path.exists() else ""
    if "No Errors" not in log:
        raise GraphPadError(f"Prism script failed. Log ({log_path}):\n{log[-2000:]}")
    return log


def render_graph(
    template: str,
    data: dict[str, Any] | list[Any] | None = None,
    *,
    data_path: str | Path | None = None,
    csv_mode: str | None = None,
    graph: int = 1,
    table: int = 1,
    title: str | None = None,
    x_title: str | None = None,
    y_title: str | None = None,
    y2_title: str | None = None,
    x_limits: Sequence[float] | None = None,
    y_limits: Sequence[float] | None = None,
    y2_limits: Sequence[float] | None = None,
    auto_limits: bool = True,
    y_zero: bool | None = None,
    clear_titles: bool = True,
    formats: Sequence[str] | None = None,
    out_dir: str | Path | None = None,
    basename: str | None = None,
    png_dpi: int = 600,
    preview: bool = True,
    color_scheme: str | None = None,
    timeout: float = 120.0,
) -> dict[str, Any]:
    """Render data through an installed Prism graph template.

    Returns a JSON-serialisable result with project/export paths and an
    optional `preview_base64` (a small PNG to show inline).
    """
    info = resolve_template(template)
    if data is None and data_path is None:
        raise GraphPadError("Provide either 'data' or 'data_path'.")
    if data is None:
        data = load_data_file(data_path, csv_mode=csv_mode)

    if not isinstance(graph, int) or graph < 1:
        raise GraphPadError("'graph' must be a positive integer (1 = first graph sheet).")
    if not isinstance(table, int) or table < 1:
        raise GraphPadError("'table' must be a positive integer (1 = first data table).")
    import prism_project as pp

    formats = pp.check_formats(formats or ["png", "pdf"], png_dpi)

    out = _alloc_dir(out_dir)
    stem = _slug(basename or f"{info.id}_graph{graph}")
    project_path = out / f"{stem}.pzfx"
    preview_path = out / "preview.png"

    x_name_override = None
    if isinstance(data, dict) and data.get("x_name") is None:
        if x_title is not None:
            x_name_override = x_title
        elif clear_titles:
            x_name_override = ""

    xml, data_info = inject_data(
        info.path,
        data,
        table_index=table,
        x_name_override=x_name_override,
    )
    project_path.write_text(xml, encoding="utf-8")

    lines = [f'Open "{project_path}"', f"GoTo G, {graph}"]
    # Data values are inserted before Prism sees the file, so no recalculation
    # command is needed for data tables; analyses recalculate automatically.

    table_type = data_info["table_type"].lower()
    is_parts = table_type == "partsofwhole"
    is_survival = table_type == "survival"
    is_bar = bool(re.search(r"(^|_)bars?(_|$)", info.id.lower()))
    auto_zero = bool(y_zero) if y_zero is not None else is_bar

    def effective_title(value: str | None, *, force_clear: bool = True) -> str | None:
        # Prism ignores SetGraphTitle ""/SetAxisTitle X ""; a single space
        # blanks the text while keeping the (already enabled) title object.
        if value is None:
            return " " if clear_titles and force_clear else None
        if isinstance(value, str) and value.strip() == "" and force_clear:
            return " "
        return value

    # Titles.  A missing title clears the template's example label by default.
    graph_title = effective_title(title)
    if graph_title is not None:
        lines.append(f'SetGraphTitle "{_script_text(graph_title)}"')
    if not is_parts:
        x_value = effective_title(x_title)
        if x_value is not None:
            lines.append(f'SetAxisTitle X "{_script_text(x_value)}"')
        y_value = effective_title(y_title)
        if y_value is not None:
            lines.append(f'SetAxisTitle Y "{_script_text(y_value)}"')
    # Only touch Y2 when the caller explicitly supplies its title, because
    # most templates have no right-hand axis.
    if y2_title is not None:
        y2_value = " " if y2_title.strip() == "" else y2_title
        lines.append(f'SetAxisTitle Y2 "{_script_text(y2_value)}"')

    # Axis limits.  Fixed template ranges are a common reason for apparently
    # empty graphs, so with auto_limits we move each numeric axis to the data.
    prepared = prepare_data(data_info["table_type"], data)

    def add_limits(axis: str, lim: Sequence[float] | None, values: Iterable[Any] | None, *, zero: bool = False) -> None:
        if lim is not None:
            if len(lim) != 2:
                raise GraphPadError(f"{axis}_limits must be [minimum, maximum].")
            lo, hi = float(lim[0]), float(lim[1])
        elif auto_limits and values is not None:
            ran = _auto_range(values, include_zero=zero)
            if ran is None:
                return
            lo, hi = ran
        else:
            return
        if not (math.isfinite(lo) and math.isfinite(hi)) or lo >= hi:
            raise GraphPadError(f"{axis}_limits must be finite with minimum < maximum (got {lo}, {hi}).")
        lines.append(f"SetAxisLimits {axis} bottom {_format_number(lo)}")
        lines.append(f"SetAxisLimits {axis} top {_format_number(hi)}")

    if not is_parts:
        y_values = None if (is_survival and y_limits is None) else _all_y_values(prepared)
        add_limits("Y", y_limits, y_values, zero=auto_zero)
        if y2_limits is not None:
            add_limits("Y2", y2_limits, None)
        if table_type in {"xy", "survival"} and prepared.x:
            add_limits("X", x_limits, prepared.x)

    if color_scheme:
        lines.append(f'ApplyColorScheme "{_script_text(color_scheme)}"')

    export_paths: dict[str, str] = {}
    if preview:
        lines.append(f'ExportPNG "{preview_path}" 100')
    for fmt in formats:
        target = out / f"{stem}.{fmt}"
        lines.append(pp.export_lines(target, fmt, int(png_dpi)))
        export_paths[fmt] = str(target)
    lines.append(f'Save "{project_path}"')
    lines.append("Close")

    script_path = out / f"{stem}.pzc"
    log = _run_script(lines, script_path, timeout=timeout)
    files = [str(project_path)]
    for p in export_paths.values():
        if Path(p).exists():
            files.append(p)
    if preview and preview_path.exists():
        files.append(str(preview_path))

    # Persist a small provenance record next to the outputs.
    result = {
        "ok": True,
        "template": {"id": info.id, "path": str(info.path), "source": info.source},
        "data": data_info,
        "graph": graph,
        "project": str(project_path),
        "exports": export_paths,
        "preview": str(preview_path) if preview_path.exists() else None,
        "files": files,
        "script": str(script_path),
        "script_log": log.strip(),
        "titles": {"title": title, "x": x_title, "y": y_title, "y2": y2_title},
        "limits": {
            "x": list(x_limits) if x_limits is not None else None,
            "y": list(y_limits) if y_limits is not None else None,
            "y2": list(y2_limits) if y2_limits is not None else None,
        },
    }
    (out / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return result


def describe_graph_types(
    table_type: str,
    *,
    replicates: bool = False,
    summary: bool = False,
    family: str | None = None,
) -> dict[str, Any]:
    """Families, graph types and plot options Prism offers for one kind of table."""
    try:
        out = pg.describe_layout(pg.layout_key(table_type, replicates=replicates, summary=summary))
    except (pg.GraphSpecError, pt.TableError) as exc:
        raise GraphPadError(str(exc)) from exc
    if family:
        wanted = pg.ui.norm_label(family)
        hits = [f for f in out["families"] if pg.ui.norm_label(f["family"]) == wanted]
        hits = hits or [f for f in out["families"] if wanted and wanted in pg.ui.norm_label(f["family"])]
        if not hits:
            raise GraphPadError(f"No graph family {family!r}. Families: {[f['family'] for f in out['families']]}")
        out["families"] = hits
    out["data_example"] = pt.TABLE_TYPES[out["table_type"]]
    return out


def create_graph(
    data: dict[str, Any] | list[Any] | None = None,
    *,
    data_path: str | Path | None = None,
    csv_mode: str | None = None,
    table_type: str | None = None,
    family: str | None = None,
    graph_type: str | None = None,
    plot: str | None = None,
    options: dict[str, Any] | None = None,
    changes: dict[str, Any] | None = None,
    title: str | None = None,
    x_title: str | None = None,
    y_title: str | None = None,
    y2_title: str | None = None,
    x_limits: Sequence[float] | None = None,
    y_limits: Sequence[float] | None = None,
    y2_limits: Sequence[float] | None = None,
    y_zero: bool | None = None,
    clear_titles: bool = True,
    color_scheme: str | None = None,
    formats: Sequence[str] = ("png", "pdf"),
    out_dir: str | Path | None = None,
    basename: str | None = None,
    png_dpi: int = 600,
    preview: bool = True,
) -> dict[str, Any]:
    """Write the data as a project, let Prism make the graph, format and export it."""
    import prism_project as pp

    if data is None and data_path is not None:
        data = load_data_file(data_path, csv_mode=csv_mode)
    if data is None:
        raise GraphPadError("create_graph needs 'data' or 'data_path'.")
    fmts = pp.check_formats(formats, png_dpi)
    try:
        kind = table_type if table_type and str(table_type).strip() else pt.infer_type(data)
        if not table_type and kind == "XY" and pg.ui.norm_label(family or "") == "survival":
            kind = "Survival"
        table = pt.build_table(kind, data)
    except pt.TableError as exc:
        raise GraphPadError(str(exc)) from exc
    out = _alloc_dir(out_dir)
    stem = _slug(basename or title or f"{table.type}_{graph_type or 'graph'}")
    project = out / f"{stem}.pzfx"

    fmt: dict[str, Any] = {k: (dict(v) if isinstance(v, dict) else v) for k, v in (changes or {}).items()}

    def merge(section: str, values: dict[str, Any]) -> None:
        old = fmt.get(section)
        if isinstance(old, (str, bool, int, float)):
            old = {"show": old} if isinstance(old, bool) else {"text": str(old)}
        fmt[section] = {**values, **(old or {})}

    with tempfile.TemporaryDirectory(prefix="pzc_", dir=out) as tmp:
        work = pt.write_project([table], Path(tmp) / f"{stem}.pzfx")
        try:
            with pg.ui.PrismApp(str(work), timeout=90.0) as app:
                chosen = pg.make_graph(app, family=family, graph_type=graph_type, plot=plot, options=options)
                if not app.save(timeout=30.0):
                    raise GraphPadError("Prism did not save the new graph.")
                notes = app.compatibility_notes
                app.close()
        except pg.GraphSpecError as exc:
            raise GraphPadError(str(exc)) from exc
        finally:
            pg.pa._cleanup_remote()
        if color_scheme:
            _run_script(
                [f'Open "{work}"', "GoTo G, 1", f'ApplyColorScheme "{_script_text(color_scheme)}"', f'Save "{work}"', "Close"],
                Path(tmp) / "scheme.pzc",
            )
        now = pp.inspect_project(work, 1)["format"]
        for key, text in (("title", title), ("x_title", x_title), ("y_title", y_title), ("y2_title", y2_title)):
            if key not in now:
                if text and str(text).strip():
                    raise GraphPadError(f"This graph has no {key}.")
                continue
            if text is not None and str(text).strip():
                merge(key, {"text": text})
            elif (text is not None or clear_titles) and now[key]["show"] and key not in (changes or {}):
                merge(key, {"show": False})
        for key, limits in (("x_axis", x_limits), ("y_axis", y_limits), ("y2_axis", y2_limits)):
            if limits is not None:
                if len(limits) != 2:
                    raise GraphPadError(f"{key[:-5]}_limits must be [minimum, maximum].")
                merge(key, {"min": limits[0], "max": limits[1]})
        if y_zero and y_limits is None and now.get("y_axis", {}).get("type") == "numbers":
            merge("y_axis", {"min": 0})
        if "heatmap" in now:  # Prism numbers rows and columns; show the given names
            fmt["heatmap"] = {
                **({"row_labels": "titles"} if table.row_titles and any(table.row_titles) else {}),
                "column_labels": "titles", **(fmt.get("heatmap") or {}),
            }
        if fmt.get("datasets"):  # some graph types start with patterns; a given color means a plain one
            items = fmt["datasets"] if isinstance(fmt["datasets"], list) else [fmt["datasets"]]
            fmt["datasets"] = [
                {**d, "pattern": "solid"} if isinstance(d, dict) and "color" in d and not {"pattern", "pattern_color"} & set(d) else d
                for d in items
            ]
        if fmt:
            done = pp.format_graph(work, fmt, out_dir=out, basename=stem, formats=fmts, png_dpi=png_dpi, preview=preview)
        else:
            shutil.copyfile(work, project)
            made = pp.export_project(project, out_dir=out, basename=stem, formats=fmts, png_dpi=png_dpi)["exports"] if fmts else []
            shown = pp.export_project(project, out_dir=out, basename="preview", formats=["png"], png_dpi=100)["exports"] if preview else []
            done = {
                "project": str(project), "exports": {e["format"]: e["file"] for e in made},
                "preview": shown[0]["file"] if shown else None, "format": pp.inspect_project(project, 1)["format"],
            }
    result = {
        "ok": True,
        "project": done["project"],
        "graph": 1,
        "graph_spec": {"table_type": table.type, "layout": pg.layout_for_table(table), **chosen},
        "data": {"table_type": table.type, "rows": table.n_rows, "datasets": [g["name"] for g in table.y], "subcolumns": table.n_sub},
        "exports": done["exports"],
        "preview": done["preview"],
        "files": [done["project"], *done["exports"].values()],
        "format": done["format"],
    }
    if notes or done.get("warnings"):
        result["warnings"] = [*notes, *(done.get("warnings") or [])]
    (out / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return result


# ---------------------------------------------------------------------------
# CSV / JSON input


def load_data_file(path: str | Path, *, csv_mode: str | None = None) -> dict[str, Any]:
    p = Path(path).expanduser()
    if not p.is_file():
        raise GraphPadError(f"Data file not found: {p}")
    if p.suffix.lower() == ".json":
        obj = json.loads(p.read_text(encoding="utf-8-sig"))
        if not isinstance(obj, (dict, list)):
            raise GraphPadError("JSON data must be an object or a list.")
        return obj  # type: ignore[return-value]
    if p.suffix.lower() not in {".csv", ".tsv", ".txt"}:
        raise GraphPadError("Data files must be .json, .csv, .tsv or .txt.")

    delimiter = "\t" if p.suffix.lower() == ".tsv" else ","
    with p.open("r", encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.reader(fh, delimiter=delimiter))
    rows = [r for r in rows if any(str(c).strip() for c in r)]
    if len(rows) < 2:
        raise GraphPadError("CSV needs a header row and at least one data row.")
    header = [c.strip() for c in rows[0]]
    body = rows[1:]
    mode = (csv_mode or "").lower()

    if mode in {"xy", "x_y"} or (not mode and header and header[0].lower() in {"x", "time", "dose"} and len(header) >= 2):
        x_name = header[0] or "X"
        datasets = []
        for j, name in enumerate(header[1:], start=1):
            vals = []
            for row in body:
                if j >= len(row) or row[j].strip() == "":
                    vals.append(None)
                else:
                    v = _clean_num(row[j])
                    vals.append(v)
            if any(v is not None for v in vals):
                datasets.append({"name": name or f"Data {j}", "values": vals})
        x = [_clean_num(r[0]) if r and r[0].strip() else None for r in body]
        return {"x": x, "x_name": x_name, "y": datasets}

    if mode in {"two_way", "twoway"}:
        if len(header) < 2:
            raise GraphPadError("Two-way CSV needs a row-label column and at least one data column.")
        row_titles = [r[0] for r in body]
        groups = []
        for j, name in enumerate(header[1:], start=1):
            vals = []
            for row in body:
                vals.append(_clean_num(row[j]) if j < len(row) and row[j].strip() != "" else None)
            groups.append({"name": name, "values": vals})
        return {"row_titles": row_titles, "groups": groups}

    # Column-table CSV: each column is one group.
    groups = []
    for j, name in enumerate(header):
        vals = []
        for row in body:
            if j < len(row) and row[j].strip() != "":
                vals.append(_clean_num(row[j]))
        groups.append({"name": name or f"Group {j + 1}", "values": vals})
    return {"groups": groups}


def data_from_analysis(description: str = "") -> dict[str, Any]:
    """A tiny example used by --demo."""
    return {
        "groups": [
            {"name": "Control", "values": [23, 45, 47, 54, 54, 55, 67]},
            {"name": "Treated", "values": [64, 77, 85, 87, 89, 97, 98]},
            {"name": "Treated + antagonist", "values": [39, 45, 49, 51, 55, 64, 65]},
        ]
    }


# ---------------------------------------------------------------------------
# CLI


def _cmd_list(args: argparse.Namespace) -> int:
    rows = list_templates(table_type=args.type, query=args.query, include_builtin=not args.custom_only)
    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=2))
    else:
        print(f"{len(rows)} template(s):")
        for r in rows:
            extra = "  [preview]" if r.get("preview") else ""
            print(f"  {r['id']:<42} {r['table_type']:<14} {r['source']:<8}{extra}")
    return 0


def _cmd_render(args: argparse.Namespace) -> int:
    data = load_data_file(args.data, csv_mode=args.csv_mode) if args.data else data_from_analysis()
    result = render_graph(
        args.template,
        data,
        graph=args.graph,
        table=args.table,
        title=args.title,
        x_title=args.x_title,
        y_title=args.y_title,
        x_limits=args.x_limits,
        y_limits=args.y_limits,
        y_zero=args.y_zero,
        clear_titles=not args.keep_template_titles,
        formats=args.formats.split(","),
        out_dir=args.out_dir,
        basename=args.basename,
        png_dpi=args.png_dpi,
        preview=not args.no_preview,
        color_scheme=args.color_scheme,
    )
    print(json.dumps({k: v for k, v in result.items() if k != "script_log"}, ensure_ascii=False, indent=2))
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    # The bundled Python on this machine uses the system GBK code page for
    # stdout, while graph titles may contain µ, β, ° or Chinese text.
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    p_list = sub.add_parser("list", help="list available Prism graph templates")
    p_list.add_argument("--type", help="filter by Prism table type (OneWay, XY, TwoWay, ...)")
    p_list.add_argument("--query", help="substring search in id/title/notes")
    p_list.add_argument("--custom-only", action="store_true", help="only templates under graphpad-lab/templates")
    p_list.add_argument("--json", action="store_true")
    p_list.set_defaults(func=_cmd_list)

    p_render = sub.add_parser("render", help="fill a template and export through Prism")
    p_render.add_argument("template", help="template id, title, or a .pzt/.pzfx path")
    p_render.add_argument("--data", help="CSV/TSV/JSON data file (omit for a built-in demo)")
    p_render.add_argument("--csv-mode", choices=["column", "xy", "two_way"], help="interpretation for CSV input")
    p_render.add_argument("--graph", type=int, default=1, help="graph sheet number (1-based)")
    p_render.add_argument("--table", type=int, default=1, help="data table number (1-based)")
    p_render.add_argument("--title", help='graph title; pass "" to clear')
    p_render.add_argument("--x-title")
    p_render.add_argument("--y-title")
    p_render.add_argument("--x-limits", nargs=2, type=float, metavar=("MIN", "MAX"))
    p_render.add_argument("--y-limits", nargs=2, type=float, metavar=("MIN", "MAX"))
    yzero = p_render.add_mutually_exclusive_group()
    yzero.add_argument("--y-zero", dest="y_zero", action="store_const", const=True, default=None,
                       help="force the auto Y range to include zero")
    yzero.add_argument("--no-y-zero", dest="y_zero", action="store_const", const=False,
                       help="do not anchor the auto Y range at zero")
    p_render.add_argument("--keep-template-titles", action="store_true",
                          help="keep the template's own titles where the caller omits one")
    p_render.add_argument("--formats", default="png,pdf", help="comma list: png,pdf,emf,eps,tif")
    p_render.add_argument("--out-dir")
    p_render.add_argument("--basename")
    p_render.add_argument("--png-dpi", type=int, default=600)
    p_render.add_argument("--no-preview", action="store_true")
    p_render.add_argument("--color-scheme")
    p_render.set_defaults(func=_cmd_render)

    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except GraphPadError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
