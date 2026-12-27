# Multi-panel figures

`create_layout(projects=[a.pzfx, b.pzfx, c.pzfx], columns=3, landscape=true)` merges the projects into a new one and places
all graphs, row by row, on one page. All graphs and data stay editable in it.

- `paper`: `A4`, `Letter`, ... or `[width_cm, height_cm]`; with `landscape` for the direction. Larger paper gives larger panels.
- Prism scales each graph to its cell. Give all graphs the same `width_cm`, `height_cm` and font sizes first, so panels match.
- Panel letters: add them to each graph before, e.g. `{"type":"text","units":"fraction","x":-0.3,"y":1.15,"text":"A","size":16,"bold":true}`.
- Export later with `export_project(project, layouts=[1])`.
- Other arrangements: `edit_dialog` with the command `new layout` (then `export_project(project, layouts=[1])`), and commands of the Arrange menu with `section="layout"`.
