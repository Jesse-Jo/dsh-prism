# GraphPad Prism through the local `graphpad` MCP server

Use this skill for GraphPad/Prism graphs, publication figures, statistics computed by Prism, or editable `.pzfx` projects.

The server drives the GraphPad Prism 10 installed on this machine, hidden. Prism draws, calculates, and exports locally. The MCP client may forward tool results and previews to a model provider. If the `graphpad` tools are missing, say that the MCP server is not connected; do not draw the figure with another library
and call it GraphPad.

## Start

Call `prism_manual` (no arguments) once: it explains the tools and lists the topics `data`, `graphs`, `formatting`, `dialogs`,
`layouts`, `analyses`, `reporting`, `figure_quality`, `settings`, `recipes`, `compare`, `limits`, `troubleshooting`. Read the topic before using a tool for the first time.

## Usual order

1. `list_graph_types` for the data table, then `create_graph` with data, exact names, titles and `format`.
2. Look at the preview. Correct with `format_graph` (colors, fonts, axes, symbols, texts, brackets).
   Show the user the finished picture by copying the result's `show_user` line (a Markdown image) into your reply unchanged.
3. Anything else Prism offers: `describe_dialog`, then `edit_dialog`.
4. Statistics: `add_analysis`; put stars on the graph with `edit_dialog` `[{"command":"pairwise comparisons"}]`.
5. Copying an existing figure: after each round call `compare_figure` with the original picture and the `.pzfx`.
6. Before a figure is finished: `check_figure`; mend what it finds and answer its questions from the picture.
7. Several panels: `create_layout`.

## The answer

After every analysis, show in the chat which test was run and why, and then methods, results and figure legend in the style of a paper,
using the report fields returned by `add_analysis` (English by default, Chinese or both if configured). Follow `prism_manual` topic `reporting`. Fill the open [brackets] from
what the user said, or ask. Never change a number.

## Rules

- Report only numbers from Prism's results sheets, with the name of the test Prism ran.
- Read `warnings`; tell the user what Prism did not keep.
- If Prism is open, ask the user to save and close it. Never end the process.
- Originals stay unchanged unless the user asks for `overwrite`; `add_analysis` saves into the given project.
- Give the user the paths of the `.pzfx` and the exported files.
