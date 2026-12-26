# format_graph: all options

`changes` (and `format` in `create_graph`) has these sections. Give only what should change.

**Colors**: `"#RRGGBB"`, `"#RRGGBBAA"` (AA = opacity), `[r,g,b]`, a name (`black, steelblue, crimson...`) or `"transparent"`.
**Text**: `<b> <i> <u> <sub> <sup>`, Unicode, `\n` for a new line. **Fonts**: any font installed in Windows. **Sizes and
thicknesses**: points. **Dash**: `solid, dashed, dotted, dash_dot, dash_dot_dot`.

## title, x_title, y_title, y2_title
A string, `false` to hide, or `{text, font, size, bold, italic, underline, color, background, show, rotation}`.

## x_axis, y_axis, y2_axis
| Option | Values |
|---|---|
| `min`, `max` | data values (real values on log axes too) |
| `interval`, `start` | distance of numbered ticks, value of the first one. On log axes in powers: 1 = every decade |
| `minor_ticks` | 0-10 intervals between numbered ticks; 0 = none |
| `scale` | `linear, log10, log2`; a log axis needs min > 0 |
| `reverse` | true, false |
| `tick_direction`, `tick_length` | `none, out, in, both`; `very_short, short, normal, long, very_long` |
| `number_format`, `decimals` | `decimal, scientific, power10, antilog`; 0-9 or `"auto"` |
| `thousands`, `prefix`, `suffix` | `none, comma, space, apostrophe`; up to 9 characters |
| `label_position`, `label_angle` | X: `none, above, below`; Y: `none, left, right`; 0-90 degrees (X) |
| `font, size, bold, italic, underline, label_color` | numbers or category names of the axis |
| `color, thickness, dash` | axis line and ticks |
| `show`, `scale_bar` | hide the X or left Y axis; `scale_bar: true` shows Prism's scale bar instead |

`antilog` is for a linear axis of logarithms: 2 is written as 10². On a log axis use `decimal` or `power10`.
Category axes (column, grouped graphs) have no numbers, so min, max and interval do not apply there.

## graph
`width_cm`, `height_cm` (length of the axes); `background`; `frame`: `none, offset, plain, ticks, ticks_in`;
`grid`: true, false or `{x, y, minor_x, minor_y, color, minor_color, thickness, minor_thickness, dash, minor_dash}`;
`origin`: `automatic` (with negative values the axes cross at 0, inside the graph) or `lower_left`;
`font`, `font_size`, `text_color` for all titles, axis labels and legends together.

## datasets: list
`dataset`: position (1 = first column), name, list of these, or `"all"`.

| Option | Draws |
|---|---|
| `color` | everything of the data set at once; add single colors to override |
| `symbol`, `symbol_size`, `symbol_color`, `symbol_border_color`, `symbol_border_thickness` | shapes: `none, circle, square, triangle, triangle_down, diamond, star, x, plus, asterisk, dash`, and `open_circle, open_square, open_triangle, open_triangle_down, open_diamond`. Size 4 is Prism's usual size |
| `fill_color`, `border_color`, `border_thickness` | bars, boxes, violins, area fill |
| `pattern`, `pattern_color` | `solid, dots, fine_checker, checker, horizontal, vertical, diagonal_up, diagonal_down, grid, crosshatch, bricks, dark_bricks, diagonal_bricks, confetti, weave, thick_horizontal, thick_vertical, thick_diagonal_up, thick_diagonal_down, thick_grid, thick_crosshatch`. Giving only `fill_color` makes a solid fill, and so does `color` inside `create_graph`; with `format_graph`, `color` keeps the pattern |
| `line` | `none, straight, staircase, staircase_centered, arrow_small, arrow_medium, arrow_large` |
| `line_color`, `line_thickness`, `line_dash` | connecting lines and curves; **mean or median line** of scatter and violin plots |
| `error`, `error_style`, `error_direction` | `none, sd, sem, ci95, range`; `none, caps, line, dotted_band, solid_band, narrow_caps`; `above, below, both` |
| `error_color`, `error_thickness` | error bars |
| `summary` | column graphs: `mean, mean_sd, mean_sem, mean_ci95, mean_range, geomean, geomean_ci95, geomean_geosd, median, median_ci95, median_range, median_iqr` |
| `area_fill` | XY graphs: `none, below, above, to_x_axis, error_band`; its color is `fill_color` |
| `hide` | true, false |
| `name` | renames the data set; legend and axis label follow |

Fitted curves are data sets of their own, named `"curve 1"`, `"curve 2"`, ... in the order of the analyzed columns; format their
line with `line_color`, `line_thickness`, `line_dash`. Shaded error band: `{"error_style":"solid_band","error_direction":"both",
"error_color":"#1f77b400","area_fill":"error_band","fill_color":"#1f77b440"}`.

The first data set lies in front on XY graphs. `color` also fills bars; use `"fill_color":"#1f77b480"` so points stay visible.

## points: list
One point, bar or row of points: `{dataset, row, symbol, symbol_size, color, fill_color, border_color, error_color}`;
`row` is a number or list, 1 = first row of the data table.

## slices: list, pie
Pie, donut and the other parts-of-whole graphs: `slices` `[{"slice": 1, "color": "#1f77b4", "explode": true}]` and `pie`
`{border, border_color, border_thickness, inner_border, inner_border_color, inner_border_thickness, total, total_prefix,
total_suffix}`. `inner_border` draws the lines between slices; `total: false` removes "Total=100". Percentages or values in the
legend, donut hole, diameter: `edit_dialog` "format graph".

## heatmap
| Option | Values |
|---|---|
| `colormap` | `viridis, magma, inferno, plasma, rainbow, reverse_rainbow, single_gradient, double_gradient` |
| `low`, `high`, `middle` | colors of your own; `middle` makes a double gradient |
| `min`, `max` | data values at the ends of the scale, or `"auto"` |
| `missing_color`, `outside_color` | empty cells; cells outside min-max |
| `values`, `values_color`, `values_decimals` | number in each cell |
| `cell_border`, `cell_border_color`, `cell_border_thickness` | lines between cells |
| `border`, `border_color`, `border_thickness` | line around the map |
| `row_labels`, `column_labels` | `titles` or `numbers` / `letters` |
| `reverse_rows` | true, false |

Cells stay square, so `height_cm` follows `width_cm`, unless the shape is set to Custom in the dialog. Label fonts: `x_axis`, `y_axis`.
The color scale legend (position, ticks) is on the Legend tab of `edit_dialog` "format graph".

## legend
`{font, size, bold, italic, underline, color, background, position, arrangement}`. Show or hide it with `edit_dialog` ("Show legend").

`position`: `auto` (Prism's own place), `right`, `top`, `bottom` (outside the axes), `inside_top_left`, `inside_top_right`,
`inside_bottom_left`, `inside_bottom_right`, or `{"x":.., "y":.., "units":"data|cm|fraction"}` for its upper left corner.
`arrangement`: `vertical` or `horizontal` (default for `top` and `bottom`). Example: `"legend": {"position": "top"}`.
An inside legend has no free space of its own: look at the preview for overlaps. After changing the size of the graph, give the position again.
The entries follow the order of the data sets. Below 9 pt Prism draws the color boxes very flat; on bars with borders they look black.

## page
`{"paper": "A4"}`: `A3, A4, A5, B4, B5, Letter, Legal, Tabloid, Executive` or `[width_cm, height_cm]` (11 to 90 cm). It is the page
of the whole project, for printing and layouts; exported graphs are always cropped to the drawing. For layouts give `paper` to `create_layout`.

## add: list
| `type` | Needs | Optional |
|---|---|---|
| `text` | `x, y, text` | `font, size, color, bold, italic, background, align` (left, center, right) |
| `line, arrow, double_arrow` | `x, y, x2, y2` (tip at x2, y2) | `color, thickness, dash` |
| `bracket` | `x, x2, y` | `label` (`"***"`, `"ns"`, `"p = 0.01"`), `drop` (foot length, cm), `size, color, thickness` |

`units`: `data` (default; on category axes 1 = first category, 1.5 = between first and second), `cm` from the lower left
corner of the axes, or `fraction` (0-1 of the axes; values outside 0-1 lie outside, e.g. x -0.25, y 1.1 for a panel letter).
In grouped graphs a category is the whole row; single bars lie left and right of its number.

## Example

```json
{"title": {"text": "IC<sub>50</sub> of <i>X</i>", "size": 14, "bold": true},
 "y_axis": {"min": 0, "max": 120, "interval": 20, "minor_ticks": 0},
 "graph": {"width_cm": 6, "height_cm": 5, "font": "Arial"},
 "datasets": [{"dataset": "Control", "color": "#4d4d4d", "fill_color": "#cccccc"},
              {"dataset": "Drug", "color": "#c0392b", "fill_color": "#c0392b60"}],
 "add": [{"type": "bracket", "x": 1, "x2": 2, "y": 110, "label": "***"}]}
```
