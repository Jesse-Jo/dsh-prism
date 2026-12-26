# Is the figure good enough?

Call `check_figure(project, graph)` before you give a figure to the user. It returns

- `findings`: `must` (wrong or misleading), `should` (against a journal's rules), `consider` (your decision). Each has a `fix` (changes for
  `format_graph`) or says `how`; `rule` names the source, or says that the limit is this tool's own.
- `suggested_changes`: the fixes of all `must` and `should` in one object for `format_graph`.
- a picture: the graph, the graph as a color-blind reader sees it, and the graph at about its printed size.
- a good example of the same kind (made-up data), to compare with.
- `look_at_the_picture`: questions that no program can answer. **You** answer them from the picture.

Work in this order: 1. `check_figure`. 2. `format_graph` with `suggested_changes` and your answers to the `how`s. 3. Look at the picture and
answer every question. 4. Repeat until nothing is left but `consider`s you decided against; name those to the user. Two or three rounds are
enough. What the user asked for goes before these rules: if they want gridlines, they get gridlines.

`findings: []` means only that the measured points are in order. Never say "publication ready" without having looked.

## What top journals ask for

From the figure guide of Nature (https://research-figure-guide.nature.com), if not marked otherwise:

| Point | Rule |
|---|---|
| Width | 89 mm for one column, 183 mm for two; at most 170 mm high |
| Text | 5-7 pt at the final size, Arial or Helvetica, black; panel letters 8 pt bold lower case |
| Axes | lines with ticks; titles say what is shown, with the unit in parentheses: "Time (h)" |
| Bars | start at 0; with few values show every value, not only bar and error (Weissgerber et al., PLOS Biology 2015, https://doi.org/10.1371/journal.pbio.1002128) |
| Avoid | background gridlines, patterns, colored text, shadows, decoration, text over text or over the data |
| Colors | no red against green, no rainbow scales; safe colors (Wong, Nature Methods 2011, https://doi.org/10.1038/nmeth.1618): `#000000 #E69F00 #56B4E9 #009E73 #F0E442 #0072B2 #D55E00 #CC79A7` |
| Files | PDF or EPS (`formats: ["pdf"]`); text stays text |

Other journals differ: if the user names one, follow its author guidelines. For slides and posters larger text is right; ignore the
"larger than" finding.

## A style to start from

Every example was made with these `changes` (`format_graph`, or `format` in `create_graph`); put in your own texts, ranges and colors:

```json
{"graph": {"width_cm": 5, "height_cm": 4, "font": "Arial", "grid": false, "frame": "none"},
 "title": {"show": false},
 "x_axis": {"size": 6, "bold": false, "thickness": 0.5}, "y_axis": {"size": 6, "bold": false, "thickness": 0.5, "min": 0},
 "x_title": {"text": "Time (h)", "size": 7, "bold": false}, "y_title": {"text": "Relative mRNA level", "size": 7, "bold": false},
 "legend": {"size": 6, "bold": false},
 "datasets": [{"dataset": 1, "color": "#4d4d4d", "symbol": "circle", "symbol_size": 3, "line_thickness": 1, "error_thickness": 0.75},
              {"dataset": 2, "color": "#d55e00", "symbol": "square", "symbol_size": 3, "line_thickness": 1, "error_thickness": 0.75}]}
```

- **Groups compared** (`column.png`): "Scatter plot with bar", points and outline in a strong color, the bar in a light shade of it, black
  error bars. The control is gray; one color per treatment. Exact P values at 6 pt
  with 1/2 pt brackets from `pairwise comparisons` (topic `dialogs`).
- **Two factors** (`grouped.png`): "Interleaved scatter with bars"; the x axis carries one factor, the color the other.
- **Course over time** (`time_course.png`): different symbols *and* colors, so that the graph also works in gray.
- **Dose and response** (`dose_response.png`): log axis, points with error bars and the fitted curve in the same color, no line between points.
- **Survival** (`survival.png`): staircase with ticks, y axis 0-100 %.

## Common faults

`examples/figures/bad_column.png` shows the data of `column.png` with: an axis that starts at 8, bars without the values, patterns, red beside
green, gridlines, a colored background, tiny labels, two fonts, and Prism's default titles.

Others, which only the eye finds: names that touch each other (turn them with `x_axis.label_angle`, shorten them, or widen the graph); a
legend over the data (`legend_position`); brackets that cross error bars (raise `y_axis.max`); too many digits; groups in an order without
meaning; the important group in the palest color; five panels with five styles (send the same `changes` to each).
