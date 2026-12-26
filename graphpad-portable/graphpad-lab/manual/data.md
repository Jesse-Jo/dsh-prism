# Data shapes

Numbers are JSON numbers, a missing value is `null`, an excluded value is a string such as `"12.5*"`. Names may contain `<i> <b> <u>
<sub> <sup>` and any Unicode. Use `data`, or `data_path` with a JSON, CSV or TSV file.

| Prism table | `table_type` | Shape |
|---|---|---|
| Column | `OneWay` | `{"groups":[{"name":"Control","values":[23,45,47]},{"name":"Drug","values":[64,77]}]}` |
| XY | `XY` | `{"x":[1,2,3],"x_name":"Hours","y":[{"name":"A","values":[3,5,6]}]}` |
| XY, replicates | `XY` | `"values":[[3,4,5],[5,6,7],[6,8,7]]`: one inner list per x |
| Grouped | `TwoWay` | `{"row_titles":["Day 1","Day 2"],"groups":[{"name":"WT","values":[[1,2,3],[3,4,5]]}]}`: one inner list per row |
| Contingency | `Contingency` | `{"row_titles":["Drug","Placebo"],"groups":[{"name":"Alive","values":[30,18]},{"name":"Dead","values":[5,17]}]}` |
| Survival | `Survival` | `{"groups":[{"name":"A","times":[5,8,12],"events":[1,0,1]}]}`: 1 = event, 0 = censored |
| Parts of whole | `PartsOfWhole` | `{"categories":["T cells","B cells"],"values":[60,40]}` |
| Nested | `Nested` | `{"groups":[{"name":"Method A","subgroups":[{"name":"Room 1","values":[21,26]},{"name":"Room 2","values":[18,25]}]}]}` |
| Multiple variables | `MultipleVariables` | `{"variables":[{"name":"Age","values":[31,45]},{"name":"Sex","values":["F","M"]}]}` |

Always give `table_type` for Contingency: it has the same shape as a Grouped table.

## Means and errors instead of raw data (XY and TwoWay)

Add `y_format` and give columns instead of `values`:

- `sd`, `sem`, `cv`: `{"name":"A","mean":[4,5],"error":[0.4,0.5]}`
- `sd_n`, `sem_n`, `cv_n`: also `"n":[6,6]`
- `upper_lower`: `"mean"`, `"upper"`, `"lower"` (limits); `low_high`: `"mean"`, `"minus"`, `"plus"` (distances)

Averaged column data: use a `TwoWay` table with one row. Raw values are better whenever they exist.

## X values

Numbers; dates as `"2024-03-01"`; elapsed times as `"1:30:00"`. Horizontal error bars: `"x_error":[...]`. For a log axis of
doses, give the doses themselves and set the axis scale to `log10`; a dose of 0 cannot be shown on it.

`render_graph` accepts only OneWay, XY, TwoWay, Survival and PartsOfWhole raw data.
