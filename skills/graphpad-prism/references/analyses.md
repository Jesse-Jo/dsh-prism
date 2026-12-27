# Statistics and curve fits

`list_analyses` names the analyses with their table types. `add_analysis(project, analysis)` runs one in Prism, saves it in the
project and returns

- `pages`: every page of the new results sheet as CSV text. The first page is the main result; multiple comparisons after ANOVA, numbers
  at risk, curve coordinates (shortened; the whole text is in `csv`) and so on are on the next ones.
- `report`: methods, results and figure legend in English by default, or in Chinese or both languages as configured. **Show it in your answer** (form and rules: topic `reporting`).
- `results`: the first page of each results sheet.

1. `add_analysis(project, "t_tests", describe=true)` lists the tabs, controls and choices and changes nothing.
2. `add_analysis(project, "t_tests", options=[{"tab": "Experimental Design", "set": {"Paired": true}}])` runs it.

`options` is a list of pages, applied in order: `tab` (if the dialog has tabs), `set` {control: value}, `press` [buttons]. Give a
control by its key from step 1 or as `#id`. With `describe=true`, `options` are applied first, so controls that appear only after
a choice can be read too.

- `datasets=[1,3]` analyzes only these columns, `table=2` another data table, `section="results"` a results sheet (for example
  transformed data).
- Without `options` Prism's defaults are used. They may not be what the user wants (paired or not, which post test;
  `one_way_anova` and `two_way_anova` run no multiple comparisons by default). Topic `reporting` has a table of designs and tests.
- Report only numbers from the returned sheets; never calculate p values yourself. The sheet names the test that was run.
- An analysis may add a graph (fitted curve, histogram, survival curve). Look with `inspect_project`, format it with `format_graph(graph=2)`.
- A repeated analysis adds a further results sheet; the newest is last.

| Data | Analyses |
|---|---|
| `OneWay` | t_tests, one_sample_t, one_way_anova, descriptive_statistics, normality, frequency_distribution, identify_outliers, roc_curve, bland_altman, correlation, stack_of_p_values |
| `XY` | nonlinear_regression, simple_linear_regression, correlation, area_under_curve, spline_lowess, deming_regression, interpolate_standard_curve, simple_logistic_regression |
| `TwoWay` | two_way_anova, three_way_anova (4 groups), multiple_t_tests, row_statistics |
| `Contingency` | chi_square |
| `Survival` | kaplan_meier |
| `PartsOfWhole` | fraction_of_total, compare_observed_expected |
| `Nested` | nested_t_test (2 groups), nested_one_way_anova (3 or more) |
| `MultipleVariables` | multiple_linear_regression, multiple_logistic_regression, cox_regression, pca, correlation, extract_and_rearrange, select_and_transform |

These need a choice, otherwise Prism refuses them:

| Analysis | Example |
|---|---|
| nonlinear_regression | `[{"tab":"Model","set":{"Choose an equation":"[Agonist] vs. response (three parameters)"}}]`; names from describe |
| interpolate_standard_curve | `[{"set":{"Model":"Standard curves to interpolate > Line"}}]`; unknowns are rows with Y and no X |
| transform | `[{"set":{"#105":true,"#106":"Y=K*Y","#108":"10"}}]` |
| compare_observed_expected | `[{"set":{"#196608":"30","#196609":"30","#196610":"40"}}]`: the expected values in order |
| extract_and_rearrange | `[{"tab":"Data arrangement","set":{"Independent (X) variable":"[B] Age","Response (Y) variable":"[A] BP"}}]` |
| plot_function, simulate_xy | the equation, then on "Parameter values && column titles" `{"#1":"2","#257":"3"}`: the parameters in order |

Some analyses use options that old Prism versions cannot edit; the result then carries a warning. It matters only for opening the
`.pzfx` in Prism 8 or older.
