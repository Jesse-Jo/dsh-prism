# GraphPad Prism through MCP: overview

Everything is done by the GraphPad Prism installed on this computer, hidden. Results are real `.pzfx` projects that the
user can open and edit. Nothing is drawn or calculated by another program.

## Which tool

| You want to | Tool |
|---|---|
| Make a graph from data | `create_graph` (any type, about 20 s) |
| Make a common graph quickly | `list_templates`, then `render_graph` (about 3 s) |
| See the graph types and their exact names | `list_graph_types` |
| Change colors, fonts, axes, sizes, data sets, single points; add text, arrows, brackets | `format_graph` |
| See what a project contains and how a graph looks now | `inspect_project` |
| Use any other option of Prism | `describe_dialog`, then `edit_dialog` |
| Run statistics or fit curves | `list_analyses`, then `add_analysis` |
| Combine graphs into one multi-panel page | `create_layout` |
| Check the look of a graph before it is finished | `check_figure` |
| Check a rebuilt figure against the original picture | `compare_figure` |
| Export again in other formats | `export_project` |
| Check the installation | `prism_status` |

## Usual order

1. `list_graph_types` for the table type that fits the data.
2. `create_graph` with data, names from step 1, titles and, if known, `format`.
3. Look at the returned preview image. Correct with `format_graph` on the returned `project`.
   Show the user the finished picture: results with a preview carry `show_user`, a Markdown image with the full path.
   Copy it into your reply unchanged, on its own line. DeepSeek Harness and other clients display it even when you cannot see
   images yourself. Show the final picture, not every intermediate round.
4. For options `format_graph` lacks: `describe_dialog` to read the control names, then `edit_dialog`.
5. `add_analysis` for statistics; put its stars on the graph with `edit_dialog` "pairwise comparisons".
6. Copying an existing figure: `compare_figure` after each round (topic `compare`).
7. `check_figure`: mend what it finds, then answer its questions from the picture (topic `figure_quality`).
8. `create_layout` with the finished projects.
9. Answer in the form of topic `reporting`: files, and for every analysis the methods, results and legend in the selected report language(s)
   (`report` in the result of `add_analysis`).

Each tool returns the path of the project to use next. `format_graph` and `edit_dialog` write a copy, unless
`overwrite` is true; `add_analysis` saves into the given project.

## Rules

- Unknown options, names and values are refused with the list of valid ones. Read the message and correct the call.
- `warnings` in a result name settings Prism did not keep. Tell the user, or try the dialog.
- Look at the preview before saying a figure is finished, and run `check_figure`.
- Never run an analysis silently: say which test was run and why, and show its report in the language(s) returned by `add_analysis`.
- One call runs at a time; calls wait for each other. Allow 120 s per call.
- Prism runs only once, so every tool that needs it waits while the user's own Prism is open (60 s, `GP_WAIT_FOR_PRISM`),
  then stops with `PrismInUse`. Ask the user to save and close Prism, then repeat the call. Never close it yourself.
- Relative paths are taken from the workspace folder shown by `prism_status`. Absolute paths are safest.

Other topics: `data`, `graphs`, `formatting`, `dialogs`, `layouts`, `analyses`, `reporting`, `figure_quality`, `settings`, `recipes`, `compare`, `limits`, `troubleshooting`.
