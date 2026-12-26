#!/usr/bin/env python3
"""Build Prism data tables of every type as plain .pzfx XML.

Prism 10 stores data tables as readable XML, so no template is needed to create
one.  ``build_table`` normalises the caller's JSON, validates it, and returns a
``Table``; ``project_xml`` wraps one or more tables into a data-only project
that Prism opens like any other.

Attribute values (XFormat, YFormat, TableType, ExtTableType) are the ones the
installed Prism 10.1.2 writes and reads.
"""

from __future__ import annotations

import datetime as _dt
import html
import math
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Sequence


class TableError(ValueError):
    """The data do not fit the requested Prism table."""


#: y_format -> (Prism YFormat, subcolumn keys)
Y_FORMATS: dict[str, tuple[str, tuple[str, ...]]] = {
    "sd": ("SD", ("mean", "error")),
    "sem": ("SE", ("mean", "error")),
    "cv": ("CV", ("mean", "error")),
    "sd_n": ("SDN", ("mean", "error", "n")),
    "sem_n": ("SEN", ("mean", "error", "n")),
    "cv_n": ("CVN", ("mean", "error", "n")),
    "low_high": ("low-high", ("mean", "minus", "plus")),
    "upper_lower": ("upper-lower-limits", ("mean", "upper", "lower")),
}
_Y_ALIASES = {
    "se": "sem", "sdn": "sd_n", "semn": "sem_n", "sen": "sem_n", "cvn": "cv_n",
    "mean_sd": "sd", "mean_sem": "sem", "mean_cv": "cv",
    "mean_sd_n": "sd_n", "mean_sem_n": "sem_n", "mean_cv_n": "cv_n",
    "upper_lower_limits": "upper_lower", "limits": "upper_lower", "ci": "upper_lower",
    "plus_minus": "low_high",
}
_KEY_ALIASES = {
    "mean": ("mean", "means", "values", "median"),
    "error": ("error", "errors", "sd", "sem", "se", "cv"),
    "n": ("n", "N", "ns"),
    "upper": ("upper", "high", "hi", "max"),
    "lower": ("lower", "low", "lo", "min"),
    "plus": ("plus", "plus_error", "high_error"),
    "minus": ("minus", "minus_error", "low_error"),
}

TABLE_TYPES = {
    "OneWay": "Column table: {\"groups\":[{\"name\":\"Control\",\"values\":[1,2,3]}]}",
    "XY": "XY table: {\"x\":[0,1],\"y\":[{\"name\":\"A\",\"values\":[[1,2,3],[4,5,6]]}]} (one inner list of replicates per X)",
    "TwoWay": "Grouped table: {\"row_titles\":[\"d1\",\"d2\"],\"groups\":[{\"name\":\"WT\",\"values\":[[1,2],[3,4]]}]} (one inner list of replicates per row)",
    "Contingency": "Contingency table: {\"row_titles\":[\"Drug\",\"Placebo\"],\"groups\":[{\"name\":\"Alive\",\"values\":[30,18]},{\"name\":\"Dead\",\"values\":[5,17]}]} (whole-number counts)",
    "Survival": "Survival table: {\"x\":[5,8,12],\"y\":[{\"name\":\"A\",\"values\":[1,0,1]}]} (1 = event, 0 = censored, null = other group) or {\"groups\":[{\"name\":\"A\",\"times\":[5,8],\"events\":[1,0]}]}",
    "PartsOfWhole": "Parts of whole: {\"categories\":[\"A\",\"B\"],\"values\":[30,70]}",
    "Nested": "Nested table: {\"groups\":[{\"name\":\"Method A\",\"subgroups\":[{\"name\":\"Room 1\",\"values\":[21,26]},{\"name\":\"Room 2\",\"values\":[18,25]}]}]}",
    "MultipleVariables": "Multiple variables table: {\"variables\":[{\"name\":\"Age\",\"values\":[31,45]},{\"name\":\"Sex\",\"values\":[\"F\",\"M\"]}]} (one row per subject)",
}
_TYPE_ALIASES = {
    "oneway": "OneWay", "column": "OneWay", "col": "OneWay", "xy": "XY",
    "twoway": "TwoWay", "grouped": "TwoWay", "group": "TwoWay",
    "contingency": "Contingency", "survival": "Survival", "surv": "Survival",
    "partsofwhole": "PartsOfWhole", "partswhole": "PartsOfWhole", "parts": "PartsOfWhole",
    "pie": "PartsOfWhole", "donut": "PartsOfWhole",
    "nested": "Nested", "multiplevariables": "MultipleVariables", "multivariable": "MultipleVariables",
    "mv": "MultipleVariables", "variables": "MultipleVariables",
}


def canonical_type(name: Any) -> str:
    key = re.sub(r"[^a-z]+", "", str(name).lower())
    if key not in _TYPE_ALIASES:
        raise TableError(f"Unknown table_type {name!r}. Use one of: {', '.join(TABLE_TYPES)}.")
    return _TYPE_ALIASES[key]


def canonical_y_format(name: Any) -> str | None:
    if name in (None, "", "replicates", "single"):
        return None
    key = re.sub(r"[^a-z]+", "_", str(name).lower()).strip("_")
    key = _Y_ALIASES.get(key, key)
    if key not in Y_FORMATS:
        raise TableError(f"Unknown y_format {name!r}. Use 'replicates' or one of: {', '.join(Y_FORMATS)}.")
    return key


@dataclass
class Table:
    type: str
    title: str = "Data 1"
    y: list[dict[str, Any]] = field(default_factory=list)  # name, subcolumns, sub_names
    x: list[Any] | None = None
    x_name: str = ""
    x_error: list[Any] | None = None
    x_format: str = "none"
    y_format: str | None = None
    row_titles: list[Any] | None = None
    n_sub: int = 1

    @property
    def n_rows(self) -> int:
        sizes = [len(s) for g in self.y for s in g["subcolumns"]]
        sizes += [len(v) for v in (self.x, self.row_titles) if v is not None]
        return max(sizes or [0])


# ---------------------------------------------------------------------------
# cells and titles


def _cell(value: Any, *, allow_text: bool = False, where: str = "") -> Any:
    """Return None, a finite number, an ('excluded', number) pair, or text."""
    if value is None or (isinstance(value, str) and value.strip() == ""):
        return None
    if isinstance(value, dict):
        inner = _cell(value.get("value"), allow_text=allow_text, where=where)
        return ("excluded", inner) if value.get("excluded") and inner is not None else inner
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, (int, float)):
        if not math.isfinite(value):
            return None
        return value
    text = str(value).strip()
    excluded = text.endswith("*")
    number = text[:-1].strip() if excluded else text
    try:
        parsed = float(number)
    except ValueError:
        if allow_text:
            return text
        raise TableError(f"{where or 'Data'}: {value!r} is not a number. Use null for a missing value.") from None
    if not math.isfinite(parsed):
        return None
    return ("excluded", parsed) if excluded else parsed


def _num_text(value: float | int) -> str:
    return str(value) if isinstance(value, int) else repr(float(value)).removesuffix(".0")


def _d(value: Any) -> str:
    if value is None:
        return "<d/>"
    if isinstance(value, tuple):
        return f'<d Excluded="1">{_num_text(value[1])}</d>'
    if isinstance(value, (int, float)):
        return f"<d>{_num_text(value)}</d>"
    return f"<d>{title_xml(value)}</d>"


_INLINE = {"sub": "SUB", "sup": "SUP", "b": "B", "i": "I", "u": "U"}


def title_xml(text: Any) -> str:
    """Escape *text*, keeping <sub>, <sup>, <b>, <i>, <u> as Prism markup."""
    out = html.escape(str(text), quote=False)
    for tag, prism in _INLINE.items():
        out = re.sub(rf"&lt;{tag}&gt;(.*?)&lt;/{tag}&gt;", rf"<{prism}>\1</{prism}>", out, flags=re.I | re.S)
    return out


def _decimals(values: Sequence[Any]) -> int:
    best = 0
    for v in values:
        if isinstance(v, tuple):
            v = v[1]
        if isinstance(v, float):
            t = repr(v)
            if "e" not in t and "." in t and not t.endswith(".0"):
                best = max(best, len(t.split(".")[1]))
    return min(best, 9)


# ---------------------------------------------------------------------------
# normalisation


def _list(value: Any, what: str) -> list[Any]:
    if not isinstance(value, (list, tuple)):
        raise TableError(f"{what} must be a list.")
    return list(value)


def _series(data: Any, *keys: str, what: str) -> list[dict[str, Any]]:
    if isinstance(data, list):
        items = data
    else:
        items = next((data[k] for k in keys if data.get(k) is not None), None)
    if not isinstance(items, list) or not items:
        raise TableError(f"{what} data need a non-empty {keys[0]!r} list. Example: {TABLE_TYPES[what]}")
    out = []
    for i, item in enumerate(items):
        if isinstance(item, (list, tuple)):
            item = {"values": list(item)}
        if not isinstance(item, dict):
            raise TableError(f"{keys[0]}[{i}] must be an object with 'name' and 'values'.")
        out.append({"name": f"Data Set-{chr(65 + i % 26)}", **item})
    return out


def _y_block(item: dict[str, Any], rows: int | None, y_format: str | None) -> list[list[Any]]:
    """Return subcolumns for one Y data set of an XY or grouped table."""
    name = item.get("name")
    if y_format:
        subs = []
        keys = Y_FORMATS[y_format][1]
        for key in keys:
            raw = next((item[k] for k in _KEY_ALIASES[key] if item.get(k) is not None), None)
            if raw is None:
                raise TableError(f"{name}: y_format {y_format!r} needs {', '.join(keys)}; {key!r} is missing.")
            subs.append([_cell(v, where=f"{name}/{key}") for v in _list(raw, f"{name}/{key}")])
        if len({len(s) for s in subs}) != 1:
            raise TableError(f"{name}: {', '.join(keys)} must have the same length.")
    else:
        if item.get("values") is None and item.get("subcolumns") is not None:
            columns = [_list(c, f"{name}: 'subcolumns'") for c in _list(item["subcolumns"], f"{name}: 'subcolumns'")]
            rows_in = max((len(c) for c in columns), default=0)
            item = {**item, "values": [[c[i] if i < len(c) else None for c in columns] for i in range(rows_in)]}
        values = _list(item.get("values"), f"{name}: 'values'")
        nested = [isinstance(v, (list, tuple)) for v in values]
        if any(nested):
            by_row = [list(v) if isinstance(v, (list, tuple)) else [v] for v in values]
            width = max((len(v) for v in by_row), default=1) or 1
            subs = [[_cell(r[k] if k < len(r) else None, where=str(name)) for r in by_row] for k in range(width)]
        else:
            subs = [[_cell(v, where=str(name)) for v in values]]
    if rows is not None and any(len(s) > rows for s in subs):
        raise TableError(f"{name}: {len(subs[0])} rows of values but only {rows} rows in the table.")
    return subs


def _x_values(data: dict[str, Any]) -> tuple[list[Any], str]:
    raw = _list(data.get("x"), "'x'")
    fmt = str(data.get("x_format") or "").lower()
    if not fmt:
        texts = [v for v in raw if isinstance(v, str) and v.strip()]
        if texts and all(re.fullmatch(r"\d{4}-\d{2}-\d{2}", t.strip()) for t in texts):
            fmt = "date"
        elif texts and all(re.fullmatch(r"\d+:\d{2}(:\d{2}(\.\d+)?)?", t.strip()) for t in texts):
            fmt = "time"
        else:
            fmt = "numbers"
    if fmt in {"numbers", "number", "numeric"}:
        return [_cell(v, where="x") for v in raw], "numbers"
    if fmt == "date":
        out: list[Any] = []
        for v in raw:
            try:
                out.append(None if v in (None, "") else _dt.date.fromisoformat(str(v).strip()))
            except ValueError:
                raise TableError(f"x: {v!r} is not a date. Write dates as YYYY-MM-DD.") from None
        return out, "date"
    if fmt == "time":
        out = []
        for v in raw:
            if v in (None, ""):
                out.append(None)
                continue
            m = re.fullmatch(r"(\d+):(\d{2})(?::(\d{2}(?:\.\d+)?))?", str(v).strip())
            if not m:
                raise TableError(f"x: {v!r} is not an elapsed time. Write times as h:mm:ss.")
            out.append(("time", int(m[1]), int(m[2]), float(m[3] or 0)))
        return out, "time"
    raise TableError(f"Unknown x_format {data.get('x_format')!r}. Use numbers, date or time.")


def build_table(table_type: str, data: Any, *, title: str | None = None) -> Table:
    kind = canonical_type(table_type)
    if not isinstance(data, (dict, list)):
        raise TableError(f"Data for a {kind} table must be an object. Example: {TABLE_TYPES[kind]}")
    d: dict[str, Any] = data if isinstance(data, dict) else {"groups": data}
    t = Table(type=kind, title=str(title or d.get("table_title") or "Data 1"))
    t.y_format = canonical_y_format(d.get("y_format"))
    if t.y_format and kind not in {"XY", "TwoWay"}:
        raise TableError(f"y_format {d['y_format']!r} exists only in XY and TwoWay tables. "
                         "For averaged column data use a TwoWay table with one row.")

    if kind == "OneWay":
        for g in _series(d, "groups", "y", what=kind):
            vals = [_cell(v, where=str(g["name"])) for v in _list(g.get("values"), f"{g['name']}: 'values'")]
            t.y.append({"name": g["name"], "subcolumns": [vals]})
        if d.get("row_titles"):
            t.row_titles = _list(d["row_titles"], "row_titles")
    elif kind == "MultipleVariables":
        for g in _series(d, "variables", "groups", what=kind):
            vals = [_cell(v, allow_text=True) for v in _list(g.get("values"), f"{g['name']}: 'values'")]
            t.y.append({"name": g["name"], "subcolumns": [vals]})
    elif kind in {"XY", "Survival"}:
        groups = d.get("groups")
        if kind == "Survival" and groups and isinstance(groups[0], dict) and "times" in groups[0]:
            t.x, t.x_format = [], "numbers"
            total = sum(len(g["times"]) for g in groups)
            at = 0
            for i, g in enumerate(groups):
                times = _list(g["times"], "times")
                events = _list(g.get("events", [1] * len(times)), "events")
                if len(times) != len(events):
                    raise TableError(f"{g.get('name')}: 'times' and 'events' must have the same length.")
                t.x += [_cell(v, where="times") for v in times]
                col = [None] * total
                col[at : at + len(events)] = [_cell(v, where="events") for v in events]
                at += len(events)
                t.y.append({"name": g.get("name", f"Group {i + 1}"), "subcolumns": [col]})
        else:
            if d.get("x") is None:
                raise TableError(f"{kind} data need an 'x' list. Example: {TABLE_TYPES[kind]}")
            t.x, t.x_format = _x_values(d)
            if d.get("x_error") is not None:
                if t.x_format != "numbers":
                    raise TableError("x_error needs numeric X values.")
                t.x_error = [_cell(v, where="x_error") for v in _list(d["x_error"], "x_error")]
                t.x_format = "error"
            for g in _series(d, "y", "groups", what=kind):
                t.y.append({"name": g["name"], "subcolumns": _y_block(g, len(t.x), t.y_format)})
            if d.get("row_titles"):
                t.row_titles = _list(d["row_titles"], "row_titles")
        if kind == "Survival":
            for g in t.y:
                if len(g["subcolumns"]) != 1:
                    raise TableError("Survival data take one event code per subject, not replicates.")
                if any(v not in (None, 0, 1) for v in g["subcolumns"][0]):
                    raise TableError(f"{g['name']}: survival codes must be 1 (event), 0 (censored) or null.")
        t.x_name = str(d.get("x_name") or "")
    elif kind in {"TwoWay", "Contingency"}:
        rows = d.get("row_titles", d.get("rows"))
        groups = _series(d, "groups", "y", what=kind)
        if rows is None and kind == "TwoWay" and t.y_format:
            rows = [""] * len(_y_block(groups[0], None, t.y_format)[0])
        if rows is None:
            raise TableError(f"{kind} data need 'row_titles'. Example: {TABLE_TYPES[kind]}")
        t.row_titles = _list(rows, "row_titles")
        for g in groups:
            subs = _y_block(g, len(t.row_titles), t.y_format)
            if kind == "Contingency":
                if len(subs) != 1 or any(
                    v is not None and (not isinstance(v, (int, float)) or v < 0 or float(v) != int(v)) for v in subs[0]
                ):
                    raise TableError(f"{g['name']}: contingency tables hold one non-negative whole number per cell.")
            t.y.append({"name": g["name"], "subcolumns": subs})
    elif kind == "Nested":
        for g in _series(d, "groups", what=kind):
            subs = g.get("subgroups")
            if not isinstance(subs, list) or not subs:
                raise TableError(f"{g['name']}: nested data need 'subgroups'. Example: {TABLE_TYPES[kind]}")
            subs = [s if isinstance(s, dict) else {"values": s} for s in subs]
            t.y.append({
                "name": g["name"],
                "sub_names": [str(s.get("name", "")) for s in subs],
                "subcolumns": [[_cell(v, where=str(g["name"])) for v in _list(s.get("values"), "subgroup values")] for s in subs],
            })
    elif kind == "PartsOfWhole":
        cats = d.get("categories", d.get("row_titles"))
        vals = d.get("values")
        if vals is None and d.get("groups"):
            vals = d["groups"][0].get("values")
        if not isinstance(cats, list) or not isinstance(vals, list) or not cats or len(cats) != len(vals):
            raise TableError(f"Parts-of-whole data need 'categories' and 'values' of the same length. Example: {TABLE_TYPES[kind]}")
        t.row_titles = list(cats)
        t.y = [{"name": str(d.get("name") or "A"), "subcolumns": [[_cell(v, where="values") for v in vals]]}]

    if not any(v is not None for g in t.y for s in g["subcolumns"] for v in s):
        raise TableError("The table holds no numeric value.")
    t.n_sub = max(len(g["subcolumns"]) for g in t.y)
    for g in t.y:
        while len(g["subcolumns"]) < t.n_sub:
            g["subcolumns"].append([])
            if "sub_names" in g:
                g["sub_names"].append("")
    if len(t.y) > 1024:
        raise TableError("Prism allows at most 1024 data sets per table.")
    return t


# ---------------------------------------------------------------------------
# XML


def _sub(values: Sequence[Any], rows: int) -> str:
    return "<Subcolumn>" + "".join(_d(v) for v in list(values) + [None] * (rows - len(values))) + "</Subcolumn>\n"


def _x_xml(t: Table, rows: int) -> str:
    assert t.x is not None
    title = f"<Title>{title_xml(t.x_name)}</Title>\n"
    if t.x_format == "date":
        first = next((v for v in t.x if v is not None), None)
        plain = [None if v is None else (v - first).days for v in t.x]
        months = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
        adv = [None if v is None else f"{v.day}-{months[v.month - 1]}-{v.year}" for v in t.x]
    elif t.x_format == "time":
        plain = [None if v is None else v[1] * 60 + v[2] + v[3] / 60 for v in t.x]
        adv = [None if v is None else f"{v[1]}:{v[2]:02d}:{v[3]:06.3f}" for v in t.x]
    else:
        plain = adv = list(t.x)
    subs, adv_subs = [plain], [adv]
    if t.x_error is not None:
        subs.append(t.x_error)
        adv_subs.append(t.x_error)
    dec = _decimals([v for s in subs for v in s if v is not None])
    body = "".join(_sub(s, rows) for s in subs)
    adv_body = "".join(_sub(s, rows) for s in adv_subs)
    width = 81 * len(subs)
    return (
        f'<XColumn Width="{width}" Subcolumns="{len(subs)}" Decimals="{dec}">\n{title}{body}</XColumn>\n'
        f'<XAdvancedColumn Version="1" Width="{width}" Decimals="{dec}" Subcolumns="{len(subs)}">\n{title}{adv_body}</XAdvancedColumn>\n'
    )


def table_xml(t: Table, table_id: str = "Table0") -> str:
    attrs = [f'ID="{table_id}"', f'XFormat="{t.x_format}"']
    ptype, ext = t.type, ""
    if t.type in {"XY", "TwoWay", "PartsOfWhole", "Nested"}:
        if t.y_format:
            attrs.append(f'YFormat="{Y_FORMATS[t.y_format][0]}"')
        else:
            attrs.append(f'YFormat="replicates" Replicates="{t.n_sub}"')
    if t.type == "Nested":
        ptype, ext = "TwoWay", ' ExtTableType="Nested"'
    elif t.type == "MultipleVariables":
        ptype, ext = "OneWay", ' ExtTableType="MultipleVariables"'
    attrs.append(f'TableType="{ptype}"{ext} EVFormat="AsteriskAfterNumber"')
    rows = t.n_rows
    out = [f"<Table {' '.join(attrs)}>\n<Title>{title_xml(t.title)}</Title>\n"]
    if t.row_titles is not None:
        cells = "".join("<d/>" if v in (None, "") else f"<d>{title_xml(v)}</d>" for v in t.row_titles)
        cells += "<d/>" * (rows - len(t.row_titles))
        out.append(f'<RowTitlesColumn Width="120">\n<Subcolumn>{cells}</Subcolumn>\n</RowTitlesColumn>\n')
    if t.x is not None:
        out.append(_x_xml(t, rows))
    if t.type == "Nested":
        out.append('<SubColumnTitles OwnSet="1">\n')
        for k in range(t.n_sub):
            cells = "".join(f"<d>{title_xml(g['sub_names'][k])}</d>" if g["sub_names"][k] else "<d/>" for g in t.y)
            out.append(f"<Subcolumn>{cells}</Subcolumn>\n")
        out.append("</SubColumnTitles>\n")
    for g in t.y:
        flat = [v for s in g["subcolumns"] for v in s]
        extra = ""
        if t.type == "MultipleVariables":
            numbers = sum(isinstance(v, (int, float, tuple)) for v in flat)
            texts = sum(isinstance(v, str) for v in flat)
            mv = "Categorical" if texts else "Continues"
            extra = f' MVType="{mv}" statDecimals="0" statNumbers="{numbers}" statTexts="{texts}"'
        out.append(f'<YColumn Width="{81 * t.n_sub}" Decimals="{_decimals(flat)}" Subcolumns="{t.n_sub}"{extra}>\n')
        out.append(f"<Title>{title_xml(g['name'])}</Title>\n")
        out.extend(_sub(s, rows) for s in g["subcolumns"])
        out.append("</YColumn>\n")
    out.append("</Table>\n")
    return "".join(out)


def project_xml(tables: "Sequence[Table]") -> str:
    """A complete data-only project (no graph yet)."""
    refs = "".join(f'<Ref ID="Table{i}"{" Selected=" + chr(34) + "1" + chr(34) if i == 0 else ""}/>\n' for i in range(len(tables)))
    stamp = _dt.datetime.now().astimezone().replace(microsecond=0).isoformat()
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n<GraphPadPrismFile PrismXMLVersion="5.00">\n<Created>\n'
        f'<OriginalVersion CreatedByProgram="GraphPad Prism" CreatedByVersion="10.1.2.324" Login="" DateTime="{stamp}"/>\n'
        f'</Created>\n<InfoSequence>\n</InfoSequence>\n<TableSequence Selected="1">\n{refs}</TableSequence>\n'
        + "".join(table_xml(t, f"Table{i}") for i, t in enumerate(tables))
        + "</GraphPadPrismFile>\n"
    )


def write_project(tables: "Sequence[Table]", path: "str | Path") -> Path:
    target = Path(path)
    target.write_text(project_xml(tables), encoding="utf-8", newline="\n")
    return target


def infer_type(data: Any) -> str:
    if isinstance(data, list):
        return "OneWay"
    if not isinstance(data, dict):
        raise TableError("Data must be a JSON object or a list of groups.")
    if data.get("variables") is not None:
        return "MultipleVariables"
    if data.get("categories") is not None:
        return "PartsOfWhole"
    groups = data.get("groups")
    first = groups[0] if isinstance(groups, list) and groups and isinstance(groups[0], dict) else {}
    if "subgroups" in first:
        return "Nested"
    if "times" in first:
        return "Survival"
    if data.get("x") is not None:
        return "XY"
    if data.get("row_titles") is not None or data.get("rows") is not None or data.get("y_format"):
        return "TwoWay"
    if groups is not None:
        return "OneWay"
    raise TableError("Could not infer the table type. Pass table_type: " + ", ".join(TABLE_TYPES))
