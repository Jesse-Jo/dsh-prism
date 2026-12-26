# What this Prism version cannot do

Not in Prism 10.1 at all, so do not promise them: SVG export; true 3-D graphs; maps; network, Sankey or chord diagrams; polar or
radar plots; ridgeline plots; contour plots; gradients inside bars; hexagonal bins. Closest native choices: stacked bars for Sankey-like flows, heat map for density, several graphs on a layout
for facets. Points colored by a continuous value, with color bar: "Bubble Plot" from a Multiple variables table.

In Prism, but not editable on the graph itself:

- Data values, data set names and row names are changed in the data table (`format_graph` `name`, or make the graph again).
- The order of categories is the order of columns or rows in the data table.
- Histogram bins, curve shapes and survival steps come from the analysis. Change its parameters, not the graph.
- The automatic distribution of points in a column scatter (three styles) can be chosen, single points cannot be moved.
- Titles of bubble plots and of graphs made from results (histogram) are rewritten by Prism whenever the project opens.
  `format_graph` then hides them and puts text objects in their place, with a warning. Set the axes length and range in the
  same call or before, because text objects do not move with the axes.
- Legend entries show the data set names.

Limits of these tools:

- Color and symbol palettes inside Prism's dialogs cannot be used (use `format_graph`).
- Graphs saved by Prism versions before 8 must be opened and saved once in Prism 10.
- Embedded Office objects, equations, printing and cloud functions are not available.
