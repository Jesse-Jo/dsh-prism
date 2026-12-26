"""Work on existing Prism projects: inspect, format, export.

The changed project is always opened, drawn, saved and exported by Prism, and
read back afterwards, so a change that Prism did not keep is reported.
"""

from __future__ import annotations

import html
import re
import shutil
import tempfile
from pathlib import Path
from typing import Any, Sequence

import graphpad_bridge as gb
import prism_format as pf

EXPORT_FORMATS = ("png", "pdf", "emf", "eps", "tif", "jpg", "bmp", "wmf")


def _tables(xml: str) -> list[dict[str, Any]]:
    out = []
    for i, block in enumerate(re.findall(r"<Table\b.*?</Table>", xml, re.S), 1):
        head = block[: block.index(">") + 1]

        def title(text: str) -> str:
            m = re.search(r"<Title>(.*?)</Title>", text, re.S)
            return html.unescape(re.sub(r"<[^>]+>", "", m.group(1))).strip() if m else ""

        columns = re.findall(r"<YColumn\b.*?</YColumn>", block, re.S)
        out.append({
            "table": i,
            "name": title(block.split("<YColumn")[0].split("<XColumn")[0]),
            "table_type": gb._attr(head, "TableType"),
            "datasets": [title(c) for c in columns],
            "rows": max([len(re.findall(r"<d\b", s)) for c in columns for s in re.findall(r"<Subcolumn>.*?</Subcolumn>|<Subcolumn/>", c, re.S)] or [0]),
        })
    return out


def inspect_project(project: "str | Path", graph: "int | str | None" = None) -> dict[str, Any]:
    """Tables and graphs of a project; with `graph`, that graph's formatting."""
    loaded = pf.load(project)
    out: dict[str, Any] = {
        "project": str(Path(project).resolve()),
        "tables": _tables(loaded.xml),
        "graphs": pf.list_graphs(loaded),
    }
    if graph is not None or len(out["graphs"]) == 1:
        out["format"] = pf.describe(loaded, graph if graph is not None else 1)
    return out


def export_lines(target: Path, fmt: str, dpi: int) -> str:
    return {
        "png": f'ExportPNG "{target}" {dpi}',
        "pdf": f'ExportPDF "{target}" RGB',
        "emf": f'ExportEMF "{target}"',
        "wmf": f'ExportWMF "{target}"',
        "eps": f'ExportEPS "{target}" RGB',
        "tif": f'ExportTIF "{target}" {dpi} RGBhi LZW',
        "jpg": f'ExportJPG "{target}" {dpi}',
        "bmp": f'ExportBMP "{target}" {dpi}',
    }[fmt]


def check_formats(formats: "Sequence[str] | None", dpi: int) -> list[str]:
    out = [str(f).lower().lstrip(".") for f in (formats if formats is not None else ["png"])]
    out = ["tif" if f == "tiff" else "jpg" if f == "jpeg" else f for f in out]
    bad = [f for f in out if f not in EXPORT_FORMATS]
    if bad:
        raise gb.GraphPadError(f"Unsupported export format(s) {bad}. This Prism version exports {list(EXPORT_FORMATS)} (no SVG).")
    if int(dpi) not in (100, 300, 600, 1200):
        raise gb.GraphPadError("png_dpi must be 100, 300, 600 or 1200.")
    return list(dict.fromkeys(out))


def _flat(value: Any, path: str = "") -> dict[str, Any]:
    if isinstance(value, dict):
        out: dict[str, Any] = {}
        for k, v in value.items():
            out.update(_flat(v, f"{path}.{k}" if path else str(k)))
        return out
    if isinstance(value, list):
        out = {}
        for i, v in enumerate(value):
            key = next((f"{k}={v[k]}" for k in ("dataset", "slice") if isinstance(v, dict) and k in v), i + 1)
            out.update(_flat(v, f"{path}[{key}]"))
        return out
    return {path: value}


def _not_kept(before: dict[str, Any], wanted: dict[str, Any], after: dict[str, Any]) -> list[dict[str, Any]]:
    """Settings this call changed that differ once Prism has saved the project."""
    old, want, now = _flat(before), _flat(wanted), _flat(after)
    out = []
    for key, value in want.items():
        if value == old.get(key) or value == now.get(key):
            continue
        section = key.split(".")[0]
        if section.endswith("title") and now.get(f"{section}.show") is False and want.get(f"{section}.show") is False:
            continue  # the style of a hidden title does not matter
        if isinstance(value, float) and isinstance(now.get(key), (int, float)) and abs(value - now[key]) <= 0.03 * max(1, abs(value)):
            continue
        out.append({"setting": key, "requested": value, "after_prism": now.get(key)})
    return out


def format_graph(
    project: "str | Path",
    changes: dict[str, Any],
    *,
    graph: "int | str" = 1,
    out_dir: "str | Path | None" = None,
    basename: str | None = None,
    formats: "Sequence[str] | None" = None,
    png_dpi: int = 300,
    preview: bool = True,
    overwrite: bool = False,
    timeout: float = 120.0,
) -> dict[str, Any]:
    """Apply formatting changes to one graph and let Prism redraw it."""
    source = Path(project).resolve()
    fmts = check_formats(formats, png_dpi)
    loaded = pf.load(source)
    number = pf.graph_index(loaded, graph)
    before = pf.describe(loaded, number)
    pf.apply_changes(loaded, number, changes)
    wanted = pf.describe(loaded, number)
    out = gb._alloc_dir(out_dir)
    stem = gb._slug(basename or source.stem)
    target = source if overwrite else out / f"{stem}.pzfx"
    if target == source and not overwrite:
        target = out / f"{stem}_formatted.pzfx"
    with tempfile.TemporaryDirectory(prefix="pzf_", dir=out) as tmp:
        work = Path(tmp) / f"{stem}.pzfx"
        loaded.save(work)
        exports = {f: out / f"{stem}.{f}" for f in fmts}
        picture = out / "preview.png"
        for old in [*exports.values(), picture]:
            old.unlink(missing_ok=True)
        lines = [f'Open "{work}"', f"GoTo G, {number}"]
        if preview:
            lines.append(export_lines(picture, "png", 100))
        lines += [export_lines(p, f, int(png_dpi)) for f, p in exports.items()]
        lines += [f'Save "{work}"', "Close"]
        gb._run_script(lines, Path(tmp) / "format.pzc", timeout=timeout)
        drawn = pf.load(work)
        after = pf.describe(drawn, number)
        replaced = [
            k for k in pf.TITLE_KEYS
            if wanted.get(k, {}).get("show") and after.get(k) and wanted[k]["text"] != before.get(k, {}).get("text")
        ]
        if all(wanted[k]["text"] == after[k]["text"] for k in replaced):
            replaced = []
        if replaced:  # if one is rewritten, the others follow the next time the project is opened
            for key in replaced:
                pf.title_as_text(drawn, number, key, wanted[key])
            drawn.save(work)
            gb._run_script(lines, Path(tmp) / "format2.pzc", timeout=timeout)
            after = pf.describe(pf.load(work), number)
        missing = [str(p) for p in exports.values() if not p.is_file()]
        if missing:
            raise gb.GraphPadError(f"Prism reported success but did not write {missing}.")
        shutil.copyfile(work, target)
    result = {
        "ok": True,
        "project": str(target),
        "source_project": str(source),
        "graph": number,
        "exports": {f: str(p) for f, p in exports.items()},
        "preview": str(picture) if preview and picture.is_file() else None,
        "format": after,
    }
    lost = [x for x in _not_kept(before, wanted, after) if x["setting"].split(".")[0] not in replaced]
    if replaced:
        result.setdefault("warnings", []).append(
            f"Prism rewrites {', '.join(replaced)} of this kind of graph whenever it opens the project. The automatic "
            "title was hidden and a text object with your text was put in its place; it can be edited in Prism."
        )
    if lost:
        result.setdefault("warnings", []).append({
            "message": "Prism kept different values for these settings (it derives some of them itself).",
            "settings": lost,
        })
    return result


def save_as_prism(project: "str | Path", target: Path) -> Path:
    """Save a copy in the .prism format of Prism 10 and later; an existing file is never replaced."""
    stem, n = target.stem, 1
    while target.exists():
        n += 1
        target = target.with_name(f"{stem}_{n}.prism")
    with tempfile.TemporaryDirectory(prefix="pzs_", dir=target.parent) as tmp:
        work = Path(tmp) / "work.pzfx"
        shutil.copyfile(project, work)
        gb._run_script([f'Open "{work}"', f'Save "{target}"', "Close"], Path(tmp) / "save.pzc", timeout=120.0)
    if not target.is_file():
        raise gb.GraphPadError(f"Prism reported success but did not write {target}.")
    return target


def export_project(
    project: "str | Path",
    *,
    graphs: "Sequence[int | str] | int | str | None" = None,
    layouts: "Sequence[int] | None" = None,
    out_dir: "str | Path | None" = None,
    basename: str | None = None,
    formats: "Sequence[str] | None" = None,
    png_dpi: int = 300,
    timeout: float = 180.0,
) -> dict[str, Any]:
    """Export graphs and layouts of an existing project without changing it."""
    source = Path(project).resolve()
    fmts = check_formats(formats, png_dpi)
    if not source.is_file():
        raise gb.GraphPadError(f"Project not found: {source}")
    if isinstance(graphs, (int, str)):
        graphs = [graphs]
    if graphs is None and not layouts:
        graphs = [g["graph"] for g in pf.list_graphs(pf.load(source))]
    pages: list[tuple[str, int]] = []
    if graphs:
        loaded = pf.load(source)
        pages += [("graph", pf.graph_index(loaded, g)) for g in graphs]
    pages += [("layout", int(n)) for n in layouts or []]
    if not pages:
        raise gb.GraphPadError("This project has no graph or layout to export.")
    out = gb._alloc_dir(out_dir)
    stem = gb._slug(basename or source.stem)
    files: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory(prefix="pzx_", dir=out) as tmp:
        work = Path(tmp) / source.name
        shutil.copyfile(source, work)
        lines = [f'Open "{work}"']
        for kind, n in pages:
            lines.append(f"GoTo {'G' if kind == 'graph' else 'L'}, {n}")
            for f in fmts:
                name = stem if len(pages) == 1 else f"{stem}_{kind}{n}"
                target = out / f"{name}.{f}"
                target.unlink(missing_ok=True)
                lines.append(export_lines(target, f, int(png_dpi)))
                files.append({kind: n, "format": f, "file": str(target)})
        lines.append("Close")
        gb._run_script(lines, Path(tmp) / "export.pzc", timeout=timeout)
    missing = [f["file"] for f in files if not Path(f["file"]).is_file()]
    if missing:
        raise gb.GraphPadError(f"Prism reported success but did not write {missing}.")
    return {"ok": True, "project": str(source), "exports": files}
