# PrismMCP

**Ask your AI assistant to draw a figure in GraphPad Prism, run an analysis or revise an existing project.** PrismMCP connects DeepSeek Harness (DSH) and other MCP clients to the copy of Prism on your Windows computer.

Prism draws the graphs and runs the statistics. You get an **editable `.pzfx` project** with the data, graphs and analysis results, so you can reopen it in Prism and check the numbers or adjust the figure yourself.

[Example figures](#example-figures) · [Features](#features) · [Example prompts](#example-prompts) · [Installation](#installation) · [Settings](#settings)

## Example figures

| Group comparisons | Dose–response curves |
|:---:|:---:|
| <img src="graphpad-portable/graphpad-lab/examples/figures/column.png" width="270" alt="Tumor weights for vehicle and two drugs, with individual observations and pairwise P values"> | <img src="graphpad-portable/graphpad-lab/examples/figures/dose_response.png" width="435" alt="Agonist response with and without an antagonist, plotted against log-scaled concentration"> |
| **Time course** | **Survival analysis** |
| <img src="graphpad-portable/graphpad-lab/examples/figures/time_course.png" width="435" alt="Relative mRNA levels over 24 hours for three treatment conditions"> | <img src="graphpad-portable/graphpad-lab/examples/figures/survival.png" width="435" alt="Kaplan–Meier survival curves for vehicle and drug groups, with censoring marks"> |

These figures use simulated data. [Browse more graph styles](graphpad-portable/graphpad-lab/gallery).

## Features

### 📊 Plot experimental data

Paste values into a conversation or point your assistant to a local CSV, TSV or JSON file. PrismMCP supports all eight Prism table families. You can plot individual observations or supply summary values and error bars for XY and grouped data.

| What you want to show | Graphs you can make |
|---|---|
| Differences between groups | Individual points, bars with points, box plots, violin plots |
| Changes within the same subjects | Paired before-and-after plots |
| Trends over time or concentration | XY scatter plots, connected points, fitted curves and error bars |
| Treatment effects across conditions | Grouped or stacked bars, grouped scatter plots and heat maps |
| Time to an event | Kaplan–Meier curves with censoring marks |
| Distributions and proportions | Histograms, pie charts and donut charts |
| Relationships between several variables | Bubble plots |

Choose how to summarize the data, such as mean ± SD, mean ± SEM or median with interquartile range. See [data examples](graphpad-portable/graphpad-lab/manual/data.md) and [graph types](graphpad-portable/graphpad-lab/manual/graphs.md).

### 📈 Run statistics and fit curves

Tell the assistant how the experiment was designed, which observations are paired and which groups you want to compare. Prism saves the analysis in the project so you can inspect its results sheets.

| Research question | Available analyses include |
|---|---|
| How are the observations distributed? | Descriptive statistics, normality tests and outlier detection |
| How do groups differ? | Paired and unpaired t tests, one-way and two-way ANOVA, multiple comparisons |
| Are samples nested within experiments? | Nested t tests and nested one-way ANOVA |
| How does the response change with dose? | Nonlinear regression, standard curve interpolation and area under the curve |
| Can a test distinguish groups? Do two methods agree? | ROC curves and Bland–Altman analysis |
| How does survival differ over time? | Kaplan–Meier analysis and Cox regression |
| How are the variables related? | Correlation, linear and logistic regression, principal component analysis |

For supported comparisons, add brackets with exact P values or significance stars from the Prism results. [Explore analysis options](graphpad-portable/graphpad-lab/manual/analyses.md).

### 🎨 Edit existing Prism figures

Ask for changes in a follow-up message. You can keep the original project and save each revision as a separate copy.

- **Appearance** — change colors, fills, opacity, symbols, line widths and error bars.
- **Axes** — adjust limits, tick spacing, units and log scales, or move a data set to a second Y axis.
- **Labels** — edit fonts, titles and legends, or add arrows, text and comparison brackets.
- **Dimensions** — set the width and height of the plotting area in centimeters to fit a manuscript or poster.

### 🔍 Match a reference figure

Supply your own data and a reference image. Ask the assistant to reproduce the layout, axis ranges and styling in Prism. A side-by-side view and a color overlay show where the two figures differ, so you can refine the result.

Use the reference for visual guidance. Values estimated from an image cannot replace the original measurements.

### 🧩 Assemble multi-panel figures

Combine graphs from separate projects into a single Prism layout. Choose the page size and number of columns, add panel letters and align the styling across panels. The graphs and their underlying data stay editable in the combined project.

### 👁 Check readability before submission

Preview a figure at its intended print size and see how the colors may look to readers with color vision deficiencies. Check font sizes, line weights, axes and contrast, then review suggested changes against your journal's own guidelines.

### 📝 Draft methods, results and figure legends

Ask your assistant to use the values from Prism's results sheets to draft a methods paragraph, a summary of the findings and a figure legend. Reports default to **English**. You can also choose **Chinese** or **both languages**.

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

## Example prompts

**Compare two groups with sample data**

> In Prism, plot Control (3, 4, 5, 4) and Treatment (6, 8, 7, 7). Show each observation and the mean ± SD. Label the Y axis “Response (a.u.)”. Save the editable project and export a PDF and a 600 dpi PNG. Tell me where you saved them.

**Compare treatments with a control**

> The three columns are independent groups. Run a one-way ANOVA with Dunnett's test comparing each treatment with Control. Show the adjusted P values above the brackets and draft a figure legend in English and Chinese.

**Estimate an IC50**

> Fit a four-parameter inhibition curve to these cell viability data. The X values are concentrations in µM. Use a logarithmic X axis and report the IC50 and its 95% confidence interval if Prism can estimate them.

**Restyle an existing project**

> Work on a copy of my Prism project. Use Arial throughout, make the controls gray and the treated groups blue, and remove the top and right borders. Show me the revised figure.

**Build a manuscript figure**

> Combine these four projects into a 2 × 2 layout labeled A–D. Match the fonts and line weights, check readability at print size and export the layout as a PDF.

**Compare with a reference**

> Use my measurements to recreate the style of the attached figure in Prism. Overlay the two plots, explain any differences in axis ranges or spacing and save the revised project.

## Installation

You need **Windows**, an **activated English edition of GraphPad Prism** and **Python 3.10 or later**. PrismMCP was tested with Prism 10.1.2. Menus and dialogs may differ in other versions. The Python server uses only the standard library.

### DeepSeek Harness

With Git and DSH installed, run this command in PowerShell for the Web profile.

```powershell
dsh plugin --profile web add github:Jesse-Jo/dsh-prism
```

Restart DSH and open **Plugins → GraphPad Prism local bridge**. **Ready** means the plugin found Python and the server script. Ask the assistant to run `prism_status` to check Prism itself.

Under **Save to**, choose a permanent folder outside the plugin before creating projects. The default `renders` folder is inside the plugin installation and may disappear during an update or removal.

Listed in [Awesome DSH Plugin](https://github.com/awesome-dsh-plugin/awesome-dsh-plugin/blob/main/data/plugins/Jesse-Jo__dsh-prism.yml) under **Tools**.

<details>
<summary>Install DSH from a ZIP or local checkout</summary>

Extract the full ZIP or clone this repository to a permanent location. Open PowerShell in the folder containing the root `package.json` and run the following command.

```powershell
dsh plugin --profile web add "$PWD"
```

Keep both folders under `graphpad-portable` together. Use one installation method per profile. If you previously installed the `graphpad-plugin` subfolder alone, back up your outputs and remove that installation before switching.

</details>

### Other MCP clients

PrismMCP supports clients that use the Model Context Protocol (MCP) over stdio, including Claude Desktop, Claude Code, Cursor, Codex CLI and VS Code with GitHub Copilot.

Download and extract the full repository. From its root folder, run the self-test in PowerShell.

```powershell
python .\graphpad-portable\graphpad-lab\setup_clients.py
```

Look for `Self-test: OK`. Copy the printed configuration for your client and restart it. The script leaves your client settings unchanged.

## Settings

Change defaults in **Plugins → GraphPad Prism local bridge** or ask your assistant to use `prism_settings`. You can choose the export formats, PNG resolution, output folder, report language, Prism installation and which files to open after each task.

> From now on, save figures in D:\Figures, export PDF and PNG, and open the output folder when finished.

Settings persist in `%APPDATA%\PrismMCP\settings.json`. Existing language preferences are preserved. If an older settings file omitted the language, choose **Both** to restore bilingual reports.

<details>
<summary>Update an existing installation</summary>

Back up your projects first. Restart your client after updating.

- **GitHub installation in DSH** — repeat the GitHub install command above.
- **Local Git checkout** — run `git pull --ff-only` from the repository root and rerun the self-test.
- **ZIP installation** — replace the distribution files in the original folder.

For versions before 0.7.0, back up any local edits to `graphpad-portable/graphpad-plugin/cordis.patch.yml` before restoring that file and pulling updates. DSH now discovers paths automatically.

</details>

## Working safely

- **Save and close Prism before running a task.** The plugin runs Prism in the background and waits up to 60 seconds if you already have it open.
- **Back up existing projects.** Adding an analysis saves changes directly to the supplied project. Ask the assistant to work on a copy if you need to preserve the original.
- **Check your client's data policy.** Prism calculates and renders locally. Your AI client may send prompts, data, results, file paths and previews to a model provider. Hiding previews in chat only controls what appears in replies.

If Prism cannot be found, select its installation folder in DSH or set `GP_PRISM_EXE` to the full path of `prism10_EN.exe`.

[Settings reference](graphpad-portable/graphpad-lab/manual/settings.md) · [Troubleshooting](graphpad-portable/graphpad-lab/manual/troubleshooting.md) · [Known limitations](graphpad-portable/graphpad-lab/manual/limits.md) · [All tools](graphpad-portable/graphpad-lab/manual/overview.md)

---

PrismMCP is a free, independent third-party project. It is unaffiliated with GraphPad Software and DeepSeek and has no endorsement from either company. GraphPad Prism is distributed separately and requires your own valid license.
