# Choosing and creating graphs

`list_graph_types(table_type, replicates, summary)` returns the names Prism itself uses. The main ones:

| Table | Graph types |
|---|---|
| OneWay, family Column | Scatter plot; Scatter plot with bar; Before-after; Column bar graph; Column mean, error bars; Column mean, error bars & mean connected; Floating bars (min to max); Box & whiskers; Violin plot |
| XY | Points only; Points & connecting line; Connecting line only; Spikes; Area fill; with replicates or entered errors the same "with error bars" |
| TwoWay, family Grouped | Interleaved, Separated and Superimposed scatter; Interleaved scatter with bars; Interleaved bars; Separated bar graph; Stacked bars; symbols at mean; box & whiskers, violin and low-high (replicates); heat maps (Viridis, Magma, Inferno, Plasma, gray, blue, double gradient, rainbow); three-way graphs (4 or more groups) |
| Contingency | Interleaved bars; Separated bar graph; Stacked bars |
| Survival | Staircase with ticks; Staircase, points, no error bars; Point to point with or without error bars |
| PartsOfWhole | Pie; Donut; Horizontal slices; Vertical slices; 10 x 10 dot plot |
| Nested | Scatter; Scatter with bar; Bar; Low-High; Box & whiskers; Violin |
| MultipleVariables | Bubble Plot |

`plot` picks what is summarized, e.g. `Mean with SD`, `Mean with SEM`, `Median with interquartile range`, `Tukey`. Where
Prism has two lists, join them: `Mean and Error / SEM`. **Prism's default may be the median**, so name the plot when it matters.

Histogram: run the `frequency_distribution` analysis; it adds its own graph. Volcano, ROC, dose-response and other result
graphs also come from analyses; `inspect_project` lists the new graphs.

Not given titles are hidden. Axis ranges are Prism's automatic ones unless `x_limits` / `y_limits` are given.
Other controls of the dialog (bubble plot variables, for example): read them with
`describe_dialog(project, command="new graph", section="data")` and pass them as `dialog_options`.
