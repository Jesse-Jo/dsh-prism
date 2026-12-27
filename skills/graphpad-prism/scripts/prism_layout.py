"""Combine projects and arrange their graphs on a native Prism layout page."""

from __future__ import annotations

import ctypes
import math
import shutil
import tempfile
import time
from pathlib import Path
from typing import Any, Sequence

import graphpad_bridge as gb
import prism_analysis as pa
import prism_dialog as pd
import prism_format as pf
import prism_project as pp
import prism_ui as ui

CMD_MERGE = 111


def _merge(app: ui.PrismApp, path: Path, timeout: float = 40.0) -> None:
    """File > Merge: append another project's sheets to the open one."""
    app.command(ui.cmd("merge"), 0.5)
    box = ui.wait_until(
        lambda: next((h for h in app.dialogs() if ui.find_visible(h, "Edit", 1148) is not None), None), timeout=20
    )
    if not box:
        raise pd.DialogError("Prism's Merge dialog did not appear.")
    buf = ctypes.create_unicode_buffer(str(path))
    end, next_try = time.time() + timeout, 0.0
    while time.time() < end:
        if not pd._U.IsWindow(box) or not ui._visible(box):
            time.sleep(1.0)
            rest = app.dialogs()
            if rest:
                info = ui.dialog_summary(rest[0])
                raise pd.DialogError(f"Prism asked something while merging {path.name}: {info}")
            return
        if time.time() >= next_try:  # the shell clears the name while it loads the folder
            edit, button = ui.find_visible(box, "Edit", 1148), ui.find_visible(box, "Button", 1)
            if edit is not None and button is not None:
                ui.user32.SendMessageW(edit, ui.WM_SETTEXT, 0, ctypes.cast(buf, ctypes.c_void_p).value)
                time.sleep(0.25)
                if ui._edit_text(edit) == str(path):
                    ui.click_center(button)
            next_try = time.time() + 2.0
        time.sleep(0.2)
    raise pd.DialogError(f"Prism did not merge {path.name} within {timeout:g}s.")


def create_layout(
    projects: "Sequence[str | Path] | str | Path",
    *,
    columns: int | None = None,
    rows: int | None = None,
    landscape: bool = False,
    paper: "str | list[float] | None" = None,
    out_dir: "str | Path | None" = None,
    basename: str | None = None,
    formats: "Sequence[str] | None" = None,
    png_dpi: int = 300,
) -> dict[str, Any]:
    """Merge the projects and put all their graphs on one layout page, in order."""
    if isinstance(projects, (str, Path)):
        projects = [projects]
    sources = [Path(p).resolve() for p in projects]
    if not sources:
        raise gb.GraphPadError("Give at least one project.")
    counts = [len(pf.list_graphs(pf.load(p))) for p in sources]
    total = sum(counts)
    if not total:
        raise gb.GraphPadError("These projects contain no graph.")
    if columns is None:
        columns = math.ceil(total / rows) if rows else math.ceil(math.sqrt(total))
    rows = rows or math.ceil(total / columns)
    if not (1 <= columns <= 12 and 1 <= rows <= 12) or columns * rows < total:
        raise gb.GraphPadError(f"{total} graphs do not fit on {columns} columns x {rows} rows (each at most 12).")
    fmts = pp.check_formats(formats, png_dpi)
    out = gb._alloc_dir(out_dir)
    stem = gb._slug(basename or "layout")
    target = out / f"{stem}.pzfx"
    if target in sources:
        target = out / f"{stem}_combined.pzfx"
    try:
        with tempfile.TemporaryDirectory(prefix="pzl_", dir=out) as tmp:
            copies = []
            for i, source in enumerate(sources):
                folder = Path(tmp) / str(i)
                folder.mkdir()
                copies.append(Path(shutil.copyfile(source, folder / (f"{stem}.pzfx" if i == 0 else source.name))))
            if paper is not None:
                first = pf.load(copies[0])
                pf.set_paper(first, paper, "paper")
                first.save(copies[0])
            with ui.PrismApp(str(copies[0]), timeout=90.0) as app:
                for other in copies[1:]:
                    _merge(app, other)
                pd.go_to(app, "graph", 1)
                app.command(ui.cmd("new layout"), 0.6)
                dlg = app.wait_dialog(timeout=15)
                for key, value in (
                    ("Landscape" if landscape else "Portrait", True), ("#2106", True), ("#1496", str(columns)),
                    ("across by", str(rows)), ("Fill the layout with graphs, starting with", True),
                ):
                    pd.set_control(dlg, key, value)
                # Prism names the two lists "columns across by rows down"
                pd._close(app, dlg, "ok")
                time.sleep(0.8)
                if app.dialogs():
                    raise pd.DialogError(f"Prism left a dialog open: {ui.dialog_summary(app.dialogs()[0])}")
                title = pa._title_sheet(app)
                if not app.save(timeout=30.0):
                    raise pd.DialogError("Prism did not save the combined project.")
                app.close()
            graphs = pf.list_graphs(pf.load(copies[0]))
            shutil.copyfile(copies[0], target)
    finally:
        pa._cleanup_remote()
    if len(graphs) != total:
        raise gb.GraphPadError(f"The combined project has {len(graphs)} graphs instead of {total}.")
    export = pp.export_project(target, layouts=[1], out_dir=out, basename=stem, formats=fmts, png_dpi=png_dpi) if fmts else {"exports": []}
    preview = pp.export_project(target, layouts=[1], out_dir=out, basename="preview", formats=["png"], png_dpi=100)
    return {
        "ok": True, "project": str(target), "paper": pf.paper(pf.load(target)), "layout": 1, "layout_title": title, "columns": columns, "rows": rows,
        "graphs": graphs, "exports": export["exports"], "preview": preview["exports"][0]["file"],
    }
