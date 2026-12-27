# GraphPad Prism through the CLI: overview

Everything is done by the GraphPad Prism installed on this computer, hidden. Results are real `.pzfx` projects that the
user can open and edit. Nothing is drawn or calculated by another program.

The skill's `scripts/prism_cli.py` is the only entry point. Run one tool per invocation:

```
python scripts/prism_cli.py <tool> --args '{"key": value}'
python scripts/prism_cli.py tools               # names and descriptions
python scripts/prism_cli.py schema <tool>       # exact input schema
python scripts/prism_cli.py manual <topic>      # one of these reference pages
```

stdout is one JSON object (`ok`, `tool`, `result`, and often `images` and `show_user`); progress goes to stderr and an
error exits with code 2. Long argument objects can go into a file: `--args @args.json`, `--args-file args.json`, or a JSON
object on stdin. The other reference pages use the shorthand `tool(arg=...)`; that means `--args '{"arg": ...}'`.

## Which tool

| You want to | Command |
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
3. Look at the returned preview image (a path in `images`, or the file your agent can open). Correct with `format_graph`
   on the returned `project`. Show the user the finished picture: results with a preview carry `show_user`, a Markdown
   image with the full path. Copy it into your reply unchanged, on its own line. Show the final picture, not every
   intermediate round.
4. For options `format_graph` lacks: `describe_dialog` to read the control names, then `edit_dialog`.
5. `add_analysis` for statistics; put its stars on the graph with `edit_dialog` "pairwise comparisons".
6. Copying an existing figure: `compare_figure` after each round (topic `compare`).
7. `check_figure`: mend what it finds, then answer its questions from the picture (topic `figure_quality`).
8. `create_layout` with the finished projects.
9. Answer in the form of topic `reporting`: files, and for every analysis the methods, results and legend in the selected
   report language(s) (`report` in the result of `add_analysis`).

Each result returns the path of the project to use next. `format_graph` and `edit_dialog` write a copy, unless
`overwrite` is true; `add_analysis` saves into the given project.

## Rules

- Unknown options, names and values are refused with the list of valid ones. Read the message and correct the call.
- `warnings` in a result name settings Prism did not keep. Tell the user, or try the dialog.
- Look at the preview before saying a figure is finished, and run `check_figure`.
- Never run an analysis silently: say which test was run and why, and show its report in the language(s) returned by
  `add_analysis`.
- One call at a time: a cross-process lock serialises commands that drive Prism, so calls wait for each other. Allow
  120 s per call, 300 s for a full `create_graph` or an analysis.
- Prism runs only once, so every tool that needs it waits while the user's own Prism is open (60 s, `GP_WAIT_FOR_PRISM`),
  then stops with `PrismInUse`. Ask the user to save and close Prism, then repeat the call. Never close it yourself.
- Relative paths are taken from the working directory of the command (`GP_WORKSPACE` overrides it). Absolute paths are
  safest.

Other topics: `data`, `graphs`, `formatting`, `dialogs`, `layouts`, `analyses`, `reporting`, `figure_quality`, `settings`,
`recipes`, `compare`, `limits`, `troubleshooting`.
