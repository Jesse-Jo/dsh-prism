# The answer to the user

After a task, show the answer in this form in the chat. It is part of the work: a file path alone is not an answer. Text about the
statistics is given in **English and Chinese** (only one of them if the user set `report_language`), in the style of a paper. The rest is in the user's language.

## Form

````
### Figure
<one sentence: what the graph shows>
Files: <path of the .pzfx>, <path of the PDF / PNG>

### Statistics
Test: <name of the test> (<why it fits: design, number of groups, paired or not>)

**Methods (English)**
<report.methods_en>
**方法（中文）**
<report.methods_zh>

**Results (English)**
<report.results_en>
**结果（中文）**
<report.results_zh>

**Figure legend (English)**
<title sentence>. <report.legend_en>
**图注（中文）**
<标题句>。<report.legend_zh>

### Please check
<each entry of report.check_first that applies, each open [bracket], each warning, each 'consider' you left>
````

Leave out "Statistics" if nothing was analyzed, and "Figure" if there is no graph. Several analyses: one block of Methods that names
all tests (software and P < 0.05 only once), then the results in the order of the question.

## Where the text comes from

`add_analysis` returns `report` (the text) and `pages` (every page of the results sheet; the multiple comparisons after ANOVA, the
numbers at risk and similar are on later pages).

- `complete: true`: use the text. You may put in real names of variables ("row factor" -> "genotype"), join sentences and leave out
  comparisons the user did not ask about. Do not change a number, a sign, a test name or a degree of freedom.
- `complete: false`: there is no ready text for this analysis. Write it from `pages` in the same form.
- `[brackets]` are things Prism cannot know: what one n is (animals, wells, donors, independent experiments), what the error bars are.
  Fill them from what the user said or from how you made the graph; otherwise leave them and ask under "Please check". Never guess.
- Copy numbers as Prism gives them. Never calculate or round a P value, and never write P = 0.000.

## What must be in it

These are the points Nature asks for in its reporting summary:

1. The exact n of each group and its unit, and whether the samples are distinct or the same one measured again.
2. The test with its full name, one- or two-sided, and the correction for multiple comparisons.
3. What the center and the error bars are (mean ± SD, mean ± SEM, median with interquartile range).
4. The test statistic, the degrees of freedom and the exact P value (P < 0.0001 only if Prism gives it so); effect size with its
   confidence interval if Prism gives one.
5. The software with its version.

## Choose the test before looking at the results

| Design | Analysis |
|---|---|
| 2 independent groups | `t_tests`; unequal variances: Welch (`#2460`); ranks: Mann-Whitney ("No. Use nonparametric test.") |
| 2 measurements of the same subjects | `t_tests` with "Paired" |
| 3 or more independent groups | `one_way_anova` with a comparison: all pairs (Tukey), against a control (Dunnett); unequal SDs `#2505`; ranks: Kruskal-Wallis with Dunn |
| The same subjects in 3 or more conditions | `one_way_anova`, repeated measures (`#1592`); ranks: Friedman |
| 2 factors | `two_way_anova`, then the comparison that answers the question ("What kind of comparison?") |
| Counts in categories | `chi_square` (Fisher for small numbers) |
| Time to an event | `kaplan_meier` |
| Dose and response | `nonlinear_regression` |

Several values of one animal or one well are not independent: use their mean, or a nested test. Never try several tests and report the
one with the smallest P value. If the user's test does not fit the design, say so and say which one would.

## Words

- "did not differ significantly", not "were equal"; `P = 0.06` is not "a trend towards significance".
- "correlated with", not "caused".
- Stars need a key in the legend: * P < 0.05, ** P < 0.01, *** P < 0.001, **** P < 0.0001. Better: exact P values in the graph.
- 中文用"差异有统计学意义 / 差异无统计学意义"，不用"显著相等"或"有显著趋势"。

## Example (made-up data)

> **Methods (English)** Differences among the groups were assessed with an ordinary one-way ANOVA, followed by Tukey's multiple
> comparisons test. P < 0.05 was considered statistically significant. Analyses were performed in GraphPad Prism version 10.1.2
> (GraphPad Software, Boston, MA, USA).
> **方法（中文）** 多组间差异采用普通单因素方差分析进行比较，并以 Tukey 多重比较检验进行两两比较。以 P < 0.05 为差异有统计学意义。统计分析使用
> GraphPad Prism 10.1.2（GraphPad Software, Boston, MA, USA）完成。
>
> **Results (English)** The groups differed significantly overall (F(2, 12) = 56.29, R² = 0.9037, P < 0.0001; n = 5 per group).
> Pairwise comparisons: Control vs. Low, mean difference −2.120, 95% CI −3.580 to −0.6604, adjusted P = 0.0058; …
> **结果（中文）** 各组间总体差异有统计学意义（F(2, 12) = 56.29，R² = 0.9037，P < 0.0001；每组 n = 5）。两两比较：Control vs. Low，均值差
> −2.120，95% CI −3.580 至 −0.6604，校正后 P = 0.0058；……
>
> **Figure legend (English)** Expression rises with dose. Data are mean ± SD; n = 5 mice per group; ordinary one-way ANOVA with Tukey's
> multiple comparisons test. ** P < 0.01; **** P < 0.0001.
> **图注（中文）** 表达量随剂量升高。数据以均值 ± SD 表示；每组 n = 5 只小鼠；普通单因素方差分析及 Tukey 多重比较检验。** P < 0.01；**** P < 0.0001。
