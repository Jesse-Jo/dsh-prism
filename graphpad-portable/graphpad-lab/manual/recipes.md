# Recipes

For the style of a journal figure (sizes, colors, line widths) start from the `changes` in topic `figure_quality`.

**Bar graph with points, SEM and significance**
`create_graph`: `table_type` OneWay, `graph_type` "Scatter plot with bar", `plot` "Mean with SEM", `y_zero` true, `format`
`{"datasets":[{"dataset":1,"color":"#4d4d4d","fill_color":"#d9d9d9"},{"dataset":2,"color":"#c0392b","fill_color":"#e6b0aa"}]}`.
Then `add_analysis` ("t_tests", or "one_way_anova" with `{"tab":"Multiple Comparisons","set":{"Compare the mean of each column with
the mean of every other column.":true}}`), and let Prism draw the brackets from the results:
`edit_dialog` `[{"command":"pairwise comparisons"}]`; run it again with steps for exact P values and thin brackets (topic `dialogs`). Only to place them by hand, use `format_graph` with `add` bracket
(`x` 1, `x2` 2, `y`, `label` "**"). Format the graph before adding the comparisons, or set `y_axis` so that they fit.

**Time course**: XY with replicates, "Points & connecting line with error bars", `plot` "Mean and Error / SEM".

**Dose-response**: XY with doses as x, "Points with error bars", `x_axis` `{"scale":"log10","min":0.1,"max":1000,"number_format":"power10"}`.
For the fit, `add_analysis` "nonlinear_regression"
with an equation that takes X as a concentration, e.g. `[Agonist] vs. response (three parameters)`.

**Survival**: Survival table with times and events, "Staircase with ticks", `y_axis` `{"min":0,"max":100}`.

**Two units in one graph**: make the XY graph, then move a data set to the right axis with `edit_dialog` (see `dialogs`), then
format `y2_axis` and `y2_title`.

**Heat map**: TwoWay table with one value per cell, "Viridis heat map", `heatmap` `{"low":"#2166ac","middle":"white","high":"#b2182b","values":true}`.

**Histogram**: `add_analysis` "frequency_distribution" with `options` `[{"set":{"Graph the results":true}}]` (bin width: see
`describe`), then format the graph it adds (`graph: 2`).

**Horizontal bars**: `edit_dialog` "format graph", tab "Graph Settings", `{"Horizontal": true}`.

**Shaded error band**: see `formatting`, data sets.

**Bubble plot**: MultipleVariables, "Bubble Plot", `dialog_options` `{"X axis variable":"Age","Y axis variable":"Weight","Bubble size (area)":"Dose","Bubble color (group)":"Dose"}`.

**Highlight one point or bar**: `points: [{"dataset":1,"row":3,"color":"red"}]`.

**Same style for several figures**: send the same `changes` to each project with `format_graph`.

**Copy a figure from another program**: match, in this order, graph type, axes length (`width_cm`, `height_cm`), ranges and
intervals, fonts and sizes, colors, symbols and line widths, legend, added texts. Check every round with `compare_figure` (topic `compare`).
