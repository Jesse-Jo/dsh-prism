---
name: graphpad-prism
description: Create, format, analyze and export native GraphPad Prism figures and editable .pzfx projects on this Windows computer, by driving the installed Prism through a local CLI. Use when the user asks for GraphPad/Prism graphs, publication figures, statistics or fits computed by Prism, multi-panel layouts, or help with the local Prism tools.
---

# GraphPad Prism through a local CLI

Prism draws the graphs, runs the statistics and exports the figures, hidden. Nothing is drawn or calculated by another
library. Results are editable `.pzfx` projects the user can reopen in Prism. If the CLI cannot find Prism, say so; do not
draw the figure with another library and call it GraphPad.

## Requirements

- Windows with an activated **English** edition of GraphPad Prism (tested with 10.1.2). Set `GP_PRISM_EXE` to the full
  path of `prism.exe` if it is not in a usual place, or choose it once with `prism_settings`.
- Python 3.10 or newer on PATH.
- The user's own Prism must be saved and closed; otherwise commands wait 60 s and stop with `PrismInUse`. Never end that
  process yourself.

## The CLI

`scripts/prism_cli.py`, next to this file, is the only entry point. Run it from the **working directory of the task**
(relative file paths in arguments resolve against it; `GP_WORKSPACE` overrides it). Use its absolute path so the working
directory stays the user's.

```
CLI="<this skill directory>/scripts/prism_cli.py"
python "$CLI" tools                                  # all tool names and descriptions
python "$CLI" schema create_graph                   # exact input schema of one tool
python "$CLI" manual overview                       # operating manual, as Markdown
python "$CLI" prism_status
python "$CLI" list_graph_types --args '{"table_type": "XY"}'
python "$CLI" create_graph --args @args.json        # --args-file args.json and stdin also work
```

One invocation runs one tool. stdout is a single JSON object: `ok`, `tool`, `result`, plus `images` (absolute preview
paths) and `show_user` (a Markdown image line) when there is a preview. Progress lines and tracebacks go to stderr;
an unknown tool, a bad argument or a tool error exits with code 2 and `{"ok": false, "error": ...}`. Allow 120 s per
command, 300 s for a full `create_graph` or an analysis. The CLI serialises calls through a cross-process lock, so
commands that drive Prism never overlap.

## Start

Run `manual overview` once. Read the topic named below before the first use of that part of the skill:

`data` (data shapes), `graphs` (graph types), `formatting` (before `format_graph`), `dialogs` (before `edit_dialog`),
`analyses` / `reporting` (before and after `add_analysis`), `figure_quality` (before a figure is finished), `compare`
(copying a figure), `settings`, `recipes`, `limits`, `troubleshooting`. `manual all` prints every topic. The reference
pages use the shorthand `tool(arg=...)`; that means `--args '{"arg": ...}'`.

## Usual order

1. `list_graph_types` for the data table, then `create_graph` with data, exact names, titles and `format`.
   For a common graph the fast path is `list_templates` then `render_graph` (about 3 s).
2. Look at the preview (`images` or the `show_user` line). Correct with `format_graph` (colors, fonts, axes, symbols,
   texts, brackets).
3. Anything else Prism offers: `describe_dialog`, then `edit_dialog`.
4. Statistics: `add_analysis`; put stars on the graph with `edit_dialog` `[{"command":"pairwise comparisons"}]`.
5. Copying an existing figure: after each round call `compare_figure` with the original picture and the `.pzfx`.
6. Before a figure is finished: `check_figure`; mend what it finds and answer its questions from the picture.
7. Several panels: `create_layout`.

## The answer

Show the user the finished picture: copy the result's `show_user` line (a Markdown image with the full path) into your
reply unchanged, on its own line. Give the paths of the `.pzfx` and the exported files. After every analysis, say which
test was run and why, then give methods, results and figure legend in the style of a paper, using the `report` fields
returned by `add_analysis` (English by default, Chinese or both if configured). Follow the `reporting` topic. Fill in
the open [brackets] from what the user said, or ask. Never change a number.

## Rules

- Report only numbers from Prism's results sheets, with the name of the test Prism ran.
- Read `warnings`; tell the user what Prism did not keep.
- Originals stay unchanged unless the user asks for `overwrite`; `add_analysis` saves into the given project.
- If Prism is open, ask the user to save and close it. Never end the process.
- Change a lasting default only when the user asks for one (`prism_settings`); otherwise use the tool's own arguments.
