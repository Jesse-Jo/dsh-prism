# GraphPad Prism agent skill

**Tell your AI agent to draw a figure in GraphPad Prism, run an analysis or revise an existing project.** This repository
is an agent skill: `SKILL.md` explains the tools, and `scripts/prism_cli.py` runs them against the copy of Prism on your
Windows computer. Prism draws the graphs and runs the statistics. You get an **editable `.pzfx` project** with the data,
graphs and analysis results, so you can reopen it in Prism and check the numbers or adjust the figure yourself.

The skill is client-independent: point any agent with a shell at the `skills/graphpad-prism` folder. There is no server
to install and nothing to configure in the client.

[Example figures](#example-figures) · [Features](#features) · [Setup](#setup) · [Quick start](#quick-start) · [Tools](#tools)

## Example figures

| Group comparisons | Dose–response curves |
|:---:|:---:|
| <img src="skills/graphpad-prism/scripts/examples/figures/column.png" width="270" alt="Tumor weights for vehicle and two drugs, with individual observations and pairwise P values"> | <img src="skills/graphpad-prism/scripts/examples/figures/dose_response.png" width="435" alt="Agonist response with and without an antagonist, plotted against log-scaled concentration"> |
| **Time course** | **Survival analysis** |
| <img src="skills/graphpad-prism/scripts/examples/figures/time_course.png" width="435" alt="Relative mRNA levels over 24 hours for three treatment conditions"> | <img src="skills/graphpad-prism/scripts/examples/figures/survival.png" width="435" alt="Kaplan–Meier survival curves for vehicle and drug groups, with censoring marks"> |

These figures use simulated data. [Browse more graph styles](skills/graphpad-prism/scripts/gallery).

## Features

### 📊 Plot experimental data

Paste values into a conversation or point your agent to a local CSV, TSV or JSON file. All eight Prism table families are
supported. You can plot individual observations or supply summary values and error bars for XY and grouped data.

| What you want to show | Graphs you can make |
|---|---|
| Differences between groups | Individual points, bars with points, box plots, violin plots |
| Changes within the same subjects | Paired before-and-after plots |
| Trends over time or concentration | XY scatter plots, connected points, fitted curves and error bars |
| Treatment effects across conditions | Grouped or stacked bars, grouped scatter plots and heat maps |
| Time to an event | Kaplan–Meier curves with censoring marks |
| Distributions and proportions | Histograms, pie charts and donut charts |
| Relationships between several variables | Bubble plots |

Choose how to summarize the data, such as mean ± SD, mean ± SEM or median with interquartile range. See
[data examples](skills/graphpad-prism/references/data.md) and [graph types](skills/graphpad-prism/references/graphs.md).

### 📈 Run statistics and fit curves

Tell the agent how the experiment was designed, which observations are paired and which groups you want to compare.
Prism saves the analysis in the project so you can inspect its results sheets.

| Research question | Available analyses include |
|---|---|
| How are the observations distributed? | Descriptive statistics, normality tests and outlier detection |
| How do groups differ? | Paired and unpaired t tests, one-way and two-way ANOVA, multiple comparisons |
| Are samples nested within experiments? | Nested t tests and nested one-way ANOVA |
| How does the response change with dose? | Nonlinear regression, standard curve interpolation and area under the curve |
| Can a test distinguish groups? Do two methods agree? | ROC curves and Bland–Altman analysis |
| How does survival differ over time? | Kaplan–Meier analysis and Cox regression |
| How are the variables related? | Correlation, linear and logistic regression, principal component analysis |

For supported comparisons, add brackets with exact P values or significance stars from the Prism results.
[Explore analysis options](skills/graphpad-prism/references/analyses.md).

### 🎨 Edit existing Prism figures

Ask for changes in a follow-up message. You can keep the original project and save each revision as a separate copy.

- **Appearance** — change colors, fills, opacity, symbols, line widths and error bars.
- **Axes** — adjust limits, tick spacing, units and log scales, or move a data set to a second Y axis.
- **Labels** — edit fonts, titles and legends, or add arrows, text and comparison brackets.
- **Dimensions** — set the width and height of the plotting area in centimeters to fit a manuscript or poster.

### 🔍 Match a reference figure

Supply your own data and a reference image. Ask the agent to reproduce the layout, axis ranges and styling in Prism. A
side-by-side view and a color overlay show where the two figures differ, so you can refine the result.

Use the reference for visual guidance. Values estimated from an image cannot replace the original measurements.

### 🧩 Assemble multi-panel figures

Combine graphs from separate projects into a single Prism layout. Choose the page size and number of columns, add panel
letters and align the styling across panels. The graphs and their underlying data stay editable in the combined project.

### 👁 Check readability before submission

Preview a figure at its intended print size and see how the colors may look to readers with color vision deficiencies.
Check font sizes, line weights, axes and contrast, then review suggested changes against your journal's own guidelines.

### 📝 Draft methods, results and figure legends

Ask your agent to use the values from Prism's results sheets to draft a methods paragraph, a summary of the findings and a
figure legend. Reports default to **English**. You can also choose **Chinese** or **both languages**.

Check the statistical assumptions, numbers and interpretation before using a draft in a manuscript.

### 📁 Save editable projects and export figures

| Format | Typical use |
|---|---|
| `.pzfx`, optional `.prism` | Reopen the project in Prism to review data or edit graphs |
| PDF, EPS | Vector artwork for manuscripts and page layout |
| TIFF | Journal submissions |
| PNG | Slides and high-resolution previews at 100, 300, 600 or 1200 dpi |
| EMF, WMF | Windows and Office documents |
| JPEG, BMP | Additional image formats |

## Setup

You need **Windows**, an **activated English edition of GraphPad Prism** (tested with 10.1.2) and **Python 3.10 or
later**. The CLI uses only the Python standard library.

1. Put `skills/graphpad-prism` where your agent discovers skills (for example `~/.claude/skills/graphpad-prism` for
   Claude Code, or the skills folder of your client). Keep `SKILL.md`, `references/` and `scripts/` together.
2. Check the installation: `python <skill>/scripts/prism_cli.py prism_status`. It reports the Prism executable and
   version. If Prism is installed outside the usual folders, set `GP_PRISM_EXE` to the full path of `prism.exe`, or run
   `prism_settings --args '{"prism_exe": "..."}'` once.
3. Save and close your own Prism before a task. Prism is effectively single-instance; the skill waits up to 60 s for it
   to close, then stops with `PrismInUse`.

Defaults (export formats, resolution, output folder, report language, Prism path) live in
`%APPDATA%\PrismMCP\settings.json`. Ask the agent to change them only when you want a lasting default.

> From now on, save figures in D:\Figures, export PDF and PNG, and open the output folder when finished.

## Quick start

```
CLI="<skill directory>/scripts/prism_cli.py"

python "$CLI" tools
python "$CLI" schema create_graph
python "$CLI" manual overview
python "$CLI" list_graph_types --args '{"table_type": "XY"}'
python "$CLI" create_graph --args '{"data": {"groups": [{"name": "Control", "values": [3, 4, 5, 4]}, {"name": "Treatment", "values": [6, 8, 7, 7]}]}, "y_title": "Response (a.u.)"}'
python "$CLI" add_analysis --args @analysis.json
```

One invocation runs one tool. stdout is one JSON object (`ok`, `tool`, `result`, `images`, `show_user`); stderr carries
progress; exit code 2 means a bad argument or a tool error. Large argument objects can go in a JSON file
(`--args @file` or `--args-file file`) or on stdin. Allow 120–300 s for commands that drive Prism.
[Operating manual](skills/graphpad-prism/references/overview.md).

## Tools

The CLI exposes 19 tools. `tools` lists them with descriptions, `schema <tool>` prints the exact arguments.

| Group | Tools |
|---|---|
| Discover | `prism_manual` (via `manual`), `prism_status`, `list_templates`, `template_preview`, `list_graph_types`, `list_analyses` |
| Create | `create_graph`, `render_graph` |
| Inspect | `inspect_project`, `describe_dialog` |
| Edit | `format_graph`, `edit_dialog` |
| Analyze | `add_analysis` |
| Check and deliver | `check_figure`, `compare_figure`, `create_layout`, `export_project`, `open_result` |
| Configure | `prism_settings` |

The 14 reference pages under `skills/graphpad-prism/references/` document data shapes, graph types, formatting, dialogs,
analyses, reporting, figure quality, layouts, settings, recipes, limits and troubleshooting.

## Related skill: `origin-ole-data`

PPTX 里以 OLE 对象粘贴的 **Origin** 图（`Origin95.Graph`）由另一个 skill 处理：
`skills/origin-ole-data/`。它把 OLE 的 `Contents` 流当作 OPJU 项目解码，直接输出工作表列
（CSV + JSON），不需要安装 Origin。用法见 [SKILL.md](skills/origin-ole-data/SKILL.md)，
格式依据见 [references/format.md](skills/origin-ole-data/references/format.md)。

## Working safely

- **Save and close Prism before running a task.** The skill runs Prism in the background and waits up to 60 seconds if you
  already have it open.
- **Back up existing projects.** Adding an analysis saves changes directly to the supplied project. Ask the agent to work
  on a copy if you need to preserve the original.
- **Check your client's data policy.** Prism calculates and renders locally. Your AI client may send prompts, data,
  results, file paths and previews to a model provider. Hiding previews in chat only controls what appears in replies.

---

PrismMCP is a free, independent third-party project. It is unaffiliated with GraphPad Software and DeepSeek and has no
endorsement from either company. GraphPad Prism is distributed separately and requires your own valid license.
