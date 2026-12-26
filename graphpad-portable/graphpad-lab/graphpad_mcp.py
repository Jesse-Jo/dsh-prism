#!/usr/bin/env python3
"""MCP server (stdio) for the GraphPad Prism installed on this computer.

Uses only the Python standard library.  Tool calls run one after another in a
worker thread, so the server keeps answering pings and reports progress while
Prism works.  stdout carries only protocol messages; logs go to stderr.
"""

from __future__ import annotations

import base64
import json
import os
import queue
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import graphpad_bridge as gb  # noqa: E402
import prism_analysis as pa  # noqa: E402
import prism_check as pk  # noqa: E402
import prism_compare as pc  # noqa: E402
import prism_dialog as pd  # noqa: E402
import prism_layout as pl  # noqa: E402
import prism_project as pp  # noqa: E402
import prism_settings as ps  # noqa: E402

SERVER_NAME = "graphpad-prism-local"
SERVER_VERSION = gb.VERSION
MANUAL_DIR = Path(__file__).resolve().parent / "manual"
MANUAL_TOPICS = (
    "overview", "data", "graphs", "formatting", "dialogs", "layouts", "analyses", "reporting", "figure_quality", "settings", "recipes",
    "compare", "limits", "troubleshooting",
)

TOOLS: list[dict[str, Any]] = [
    {
        "name": "prism_manual",
        "description": (
            "Operating manual of these tools. Read topic 'overview' before the first use, 'formatting' before format_graph, "
            "'dialogs' before edit_dialog, 'data' for data shapes, 'limits' for what Prism cannot do, 'reporting' for the form of the "
            "answer to the user (methods, results and legend in English and Chinese), 'figure_quality' before a figure is finished."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "topic": {
                    "type": "string",
                    "enum": [*MANUAL_TOPICS, "all"],
                    "default": "overview",
                },
            },
        },
    },
    {
        "name": "list_templates",
        "description": (
            "List the GraphPad Prism graph templates available on this machine "
            "(Prism's built-in Portfolio plus graphpad-lab/templates). Returns "
            "each template id, Prism table type, data shape, short notes, and a "
            "preview image path. Filter with table_type (OneWay, XY, TwoWay, "
            "PartsOfWhole, Survival) or a query string."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "table_type": {
                    "type": "string",
                    "description": "Optional Prism table type filter, e.g. OneWay or XY.",
                },
                "query": {
                    "type": "string",
                    "description": "Optional case-insensitive substring filter over id, title and notes.",
                },
                "custom_only": {
                    "type": "boolean",
                    "description": "Only list templates under graphpad-lab/templates.",
                },
                "include_generated": {
                    "type": "boolean",
                    "description": (
                        "Also list the native templates created on demand by create_graph "
                        "(under graphpad-lab/generated_templates). Default false."
                    ),
                },
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "template_preview",
        "description": (
            "Return the preview image for one template, so you can see the "
            "GraphPad style before choosing it. Generates and caches the preview "
            "with Prism if it is not in the gallery yet."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "template": {
                    "type": "string",
                    "description": "Template id, title, or absolute path to a .pzt/.pzfx file.",
                }
            },
            "required": ["template"],
            "additionalProperties": False,
        },
    },
    {
        "name": "render_graph",
        "description": (
            "Fill a GraphPad Prism template with your data, let the installed "
            "Prism recalculate and redraw it, export PNG/PDF (and optionally "
            "EMF/EPS/TIF), and save an editable .pzfx project. Returns the output "
            "paths plus an inline preview. Always call list_templates first to "
            "choose an appropriate template and match its table type. "
            "Data shapes: OneWay {groups:[{name,values}]} (optional row_titles); "
            "XY/Survival {x:[...],x_name,y:[{name,values or subcolumns}]}; "
            "TwoWay {row_titles:[...],groups:[{name,values}]}; PartsOfWhole "
            "{categories:[...],values:[...]}. XY/TwoWay values may contain a "
            "list per row for replicate subcolumns."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "template": {
                    "type": "string",
                    "description": "Template id, title, or path. Use list_templates to discover ids.",
                },
                "data": {
                    "type": "object",
                    "description": "Inline data object. Omit when data_path is supplied.",
                },
                "data_path": {
                    "type": "string",
                    "description": "Path to a JSON/CSV/TSV data file. Relative paths resolve against the workspace.",
                },
                "csv_mode": {
                    "type": "string",
                    "enum": ["column", "xy", "two_way"],
                    "description": "How to interpret a CSV/TSV file. Defaults to column; xy is auto-detected when the first header is x.",
                },
                "graph": {
                    "type": "integer",
                    "minimum": 1,
                    "description": "Prism graph sheet number, 1-based (default 1).",
                },
                "table": {
                    "type": "integer",
                    "minimum": 1,
                    "description": "Prism data table number, 1-based (default 1).",
                },
                "title": {"type": "string", "description": "Graph title. Empty string clears it."},
                "x_title": {"type": "string", "description": "X-axis title. Empty string clears it."},
                "y_title": {"type": "string", "description": "Y-axis title. Empty string clears it."},
                "y2_title": {"type": "string", "description": "Right Y-axis title, if the template has one."},
                "x_limits": {
                    "type": "array",
                    "items": {"type": "number"},
                    "minItems": 2,
                    "maxItems": 2,
                    "description": "[min,max] for a numeric X axis.",
                },
                "y_limits": {
                    "type": "array",
                    "items": {"type": "number"},
                    "minItems": 2,
                    "maxItems": 2,
                    "description": "[min,max] for the Y axis.",
                },
                "y2_limits": {
                    "type": "array",
                    "items": {"type": "number"},
                    "minItems": 2,
                    "maxItems": 2,
                    "description": "[min,max] for the right Y axis, if present.",
                },
                "auto_limits": {
                    "type": "boolean",
                    "description": "Move numerical axes to the data range (default true). Set false to keep the template's axis limits.",
                },
                "y_zero": {
                    "type": "boolean",
                    "description": "Anchor the automatically chosen Y range at zero. If omitted, the bridge turns this on for bar templates and off for others. Survival templates keep their template Y axis unless y_limits is supplied.",
                },
                "clear_titles": {
                    "type": "boolean",
                    "description": "Default true: missing or blank title/axis-title values clear the template's sample labels. Set false to keep the template's own labels.",
                },
                "formats": {
                    "type": "array",
                    "items": {"type": "string", "enum": list(ps.FORMATS)},
                    "description": "Export formats. Default: the user's setting (png and pdf). 'prism' also saves the project as .prism.",
                },
                "out_dir": {
                    "type": "string",
                    "description": "Output directory. Default: a fresh folder under graphpad-lab/renders.",
                },
                "basename": {
                    "type": "string",
                    "description": "File stem for the generated .pzfx and exports.",
                },
                "png_dpi": {
                    "type": "integer",
                    "enum": [100, 300, 600, 1200],
                    "description": "PNG resolution; Prism accepts 100, 300, 600 or 1200 (default 600).",
                },
                "preview": {
                    "type": "boolean",
                    "description": "Also create and return a 100-dpi preview image (default true).",
                },
                "color_scheme": {
                    "type": "string",
                    "description": "Optional Prism color-scheme name passed to ApplyColorScheme.",
                },
            },
            "required": ["template"],
            "additionalProperties": False,
        },
    },
    {
        "name": "list_graph_types",
        "description": (
            "List every native graph family, graph type and plot option the installed Prism offers for one kind of data "
            "table, plus an example of the data shape. Use the names with create_graph."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "table_type": {
                    "type": "string",
                    "enum": ["OneWay", "XY", "TwoWay", "Contingency", "Survival", "PartsOfWhole", "Nested", "MultipleVariables"],
                    "description": "OneWay = Column table, TwoWay = Grouped table.",
                },
                "replicates": {"type": "boolean", "description": "XY/TwoWay: true when each cell holds replicates.", "default": False},
                "summary": {"type": "boolean", "description": "XY/TwoWay: true when means with SD/SEM/limits are entered.", "default": False},
                "family": {"type": "string", "description": "Only this family, e.g. Column or Grouped."},
            },
            "required": ["table_type"],
        },
    },
    {
        "name": "create_graph",
        "description": (
            "Create any native Prism graph from data: Prism makes the graph hidden in its own Create New Graph dialog, then "
            "it is formatted, exported and saved as an editable .pzfx project. Takes about 20 s. Get the exact family, "
            "graph_type and plot names from list_graph_types. All formatting of format_graph can be given at once in 'format'."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "data": {
                    "type": "object", "additionalProperties": True,
                    "description": (
                        "OneWay {groups:[{name,values}]}; XY {x:[...],x_name,y:[{name,values}]} with values = numbers or one "
                        "list of replicates per x; TwoWay {row_titles:[...],groups:[{name,values}]}; means entered directly: add "
                        "y_format sd|sem|sd_n|sem_n|upper_lower and give mean, error, n (or upper, lower) instead of values; "
                        "Contingency {row_titles,groups}; Survival {groups:[{name,times,events}]}; PartsOfWhole "
                        "{categories,values}; Nested {groups:[{name,subgroups:[{name,values}]}]}; MultipleVariables "
                        "{variables:[{name,values}]}. Missing value = null. Names may use <i>, <sub>, <sup>."
                    ),
                },
                "data_path": {"type": "string", "description": "JSON, CSV or TSV file instead of data."},
                "csv_mode": {"type": "string", "enum": ["column", "xy", "two_way"]},
                "table_type": {
                    "type": "string",
                    "enum": ["OneWay", "XY", "TwoWay", "Contingency", "Survival", "PartsOfWhole", "Nested", "MultipleVariables"],
                    "description": "Inferred from the data when omitted. Give it for Contingency.",
                },
                "family": {"type": "string", "description": "Graph family, e.g. Column, XY, Grouped. Default: the table's own family."},
                "graph_type": {"type": "string", "description": "E.g. 'Scatter plot with bar', 'Stacked bars', 'Violin plot'."},
                "plot": {
                    "type": "string",
                    "description": "Plot option, e.g. 'Mean with SEM'. With two lists join them: 'Mean and Error / SEM'. The default may be the median.",
                },
                "dialog_options": {
                    "type": "object", "additionalProperties": True,
                    "description": "Other controls of the Create New Graph dialog {key: value}; see describe_dialog(command='new graph', section='data').",
                },
                "format": {
                    "type": "object", "additionalProperties": True,
                    "description": "Formatting, same as 'changes' of format_graph.",
                },
                "title": {"type": "string"},
                "x_title": {"type": "string"},
                "y_title": {"type": "string"},
                "y2_title": {"type": "string"},
                "x_limits": {"type": "array", "items": {"type": "number"}, "description": "[min, max]"},
                "y_limits": {"type": "array", "items": {"type": "number"}, "description": "[min, max]"},
                "y2_limits": {"type": "array", "items": {"type": "number"}, "description": "[min, max]"},
                "y_zero": {"type": "boolean", "description": "Start the Y axis at 0."},
                "clear_titles": {"type": "boolean", "description": "Hide titles that are not given.", "default": True},
                "color_scheme": {"type": "string", "description": "Name of a Prism color scheme, e.g. 'Colorblind Safe'."},
                "formats": {"type": "array", "items": {"type": "string", "enum": list(ps.FORMATS)}, "description": "Default: the user's setting (png and pdf). 'prism' also saves the project as .prism."},
                "png_dpi": {"type": "integer", "enum": [100, 300, 600, 1200], "default": 600},
                "preview": {"type": "boolean", "default": True},
                "out_dir": {"type": "string"},
                "basename": {"type": "string"},
            },
        },
    },
    {
        "name": "list_analyses",
        "description": (
            "List the native GraphPad Prism analyses that add_analysis can run "
            "(T tests, one-way/two-way ANOVA, descriptive statistics, correlation, "
            "linear/nonlinear regression, chi-square, Kaplan-Meier survival, etc.). "
            "Each entry gives the canonical name, aliases, Prism menu command, and "
            "which data-table types it normally applies to."
        ),
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "add_analysis",
        "description": (
            "Run a statistical test, curve fit or data transformation of Prism on a data table of a .pzfx project and save it "
            "there as a native analysis. Returns every page of Prism's results and 'report': methods, results and figure legend "
            "in English and Chinese for a paper. Always show the report in your answer in both languages (form: "
            "prism_manual(topic='reporting')). Use describe=true first to read the options of the Parameters dialog without "
            "changing the project; without options Prism's defaults are used."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "project": {"type": "string", "description": "The .pzfx project. It is changed and saved in place."},
                "analysis": {"type": "string", "description": "Name from list_analyses, e.g. t_tests, one_way_anova, nonlinear_regression."},
                "table": {"type": "integer", "minimum": 1, "default": 1, "description": "Number of the data table (or results sheet) to analyze."},
                "section": {"type": "string", "enum": ["data", "results"], "default": "data"},
                "datasets": {
                    "type": "array", "items": {"type": "integer"},
                    "description": "Numbers of the data sets to analyze, 1 = first. Default: all.",
                },
                "options": {
                    "type": "array", "items": {"type": "object"},
                    "description": "Pages of the dialog in order: [{tab, set: {control: value}, press: [button]}].",
                },
                "describe": {"type": "boolean", "default": False, "description": "Only list tabs, controls, choices and present values."},
                "export": {
                    "type": "boolean",
                    "description": "Export all Results sheets to CSV via Prism script after saving (default true).",
                },
                "out_dir": {
                    "type": "string",
                    "description": "CSV output directory. Default: <project folder>/analysis.",
                },
                "max_results": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 32,
                    "description": "Maximum Results sheets to export (default 12).",
                },
            },
            "required": ["project", "analysis"],
            "additionalProperties": False,
        },
    },
    {
        "name": "inspect_project",
        "description": (
            "Read a .pzfx project without starting Prism: its data tables, data set names, graphs, and the current "
            "formatting of one graph (titles, axes, data sets, colors, fonts, sizes) in the words format_graph accepts."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "project": {"type": "string", "description": "Path of the .pzfx project."},
                "graph": {"type": "integer", "description": "Graph number, 1 = first. Needed when there are several graphs."},
            },
            "required": ["project"],
        },
    },
    {
        "name": "format_graph",
        "description": (
            "Change the look of a graph in a .pzfx project: titles, fonts, sizes and colors of every element, axes, grid, "
            "frame, data sets, single points, pie slices, and added text, lines, arrows and significance brackets. Prism "
            "redraws and exports it. Writes a copy unless overwrite is true. Unknown options are refused. Read "
            "prism_manual(topic='formatting') for all options."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "project": {"type": "string", "description": "Path of the .pzfx project."},
                "changes": {
                    "type": "object",
                    "description": (
                        "Sections: title, x_title, y_title, y2_title {text, font, size, bold, italic, underline, color, "
                        "background, show, rotation}; x_axis, y_axis, y2_axis {min, max, interval, scale, label_color, "
                        "color, thickness, size, font, ...}; graph {width_cm, height_cm, background, frame, grid, origin, font, "
                        "font_size, text_color}; datasets [{dataset, color, symbol, symbol_size, line_color, fill_color, "
                        "border_color, error_color, name, ...}]; points [{dataset, row, color, symbol, ...}]; "
                        "slices [{slice, color, explode}]; pie {inner_border, inner_border_color, total, ...}; heatmap {low, middle, "
                        "high, min, max, values, ...}; legend {font, size, color, position: auto|right|top|bottom|inside_top_left|... or {x, y, units}, "
                        "arrangement}; page {paper: A4|Letter|... or [width_cm, height_cm]}; add [{type: text|line|arrow|double_arrow|"
                        "bracket, x, y, x2, y2, text, label, ...}]. Example: {\"datasets\": [{\"dataset\": 1, "
                        "\"color\": \"#1f77b4\"}], \"y_axis\": {\"min\": 0, \"max\": 100}}"
                    ),
                    "additionalProperties": True,
                },
                "graph": {"type": "integer", "description": "Graph number, 1 = first.", "default": 1},
                "formats": {"type": "array", "items": {"type": "string", "enum": list(ps.FORMATS)}, "description": "Files to export. Default: the user's setting (png and pdf). 'prism' also saves the project as .prism."},
                "png_dpi": {"type": "integer", "enum": [100, 300, 600, 1200], "default": 300},
                "out_dir": {"type": "string", "description": "Output folder. Default: a new folder in renders/."},
                "basename": {"type": "string", "description": "File name without extension."},
                "overwrite": {"type": "boolean", "description": "Also replace the given project by the changed one.", "default": False},
            },
            "required": ["project", "changes"],
        },
    },
    {
        "name": "prism_settings",
        "description": (
            "Show or change the user's lasting defaults: export formats (also .prism), resolution, output folder, what to open when the "
            "work is finished, the program for each file type, and the language of reports. Without arguments it shows them. Change "
            "something only if the user asks for a default; for one figure use the arguments of the other tools. null = back to default. "
            "See prism_manual(topic='settings')."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "formats": {"type": ["array", "null"], "items": {"type": "string", "enum": list(ps.FORMATS)}, "description": "Files written by default beside the .pzfx."},
                "png_dpi": {"type": ["integer", "null"], "description": "100, 300, 600 or 1200; also for TIF, JPG and BMP."},
                "output_folder": {"type": ["string", "null"], "description": "Full path; every call makes a new folder in it."},
                "open_when_done": {"type": ["string", "null"], "description": "nothing, project, pictures or folder."},
                "programs": {
                    "type": ["object", "null"],
                    "description": "File type to full path of an .exe, e.g. {\"pdf\": \"C:/.../Acrobat.exe\"}; null for a type = the program Windows uses.",
                },
                "report_language": {"type": ["string", "null"], "description": "both, en or zh."},
                "prism_exe": {"type": ["string", "null"], "description": "The Prism to use: full path of its program or folder; null = automatic. prism_settings() lists the installed ones."},
                "keep_days": {"type": ["integer", "null"], "description": "Move output folders the tools made to the Recycle Bin when untouched for 7, 30 or 90 days; 0 = never (default)."},
                "keep_prism_open": {"type": ["integer", "null"], "description": "Minutes the hidden Prism stays open after a call, so the next call starts faster: 0, 2, 5 (default) or 10."},
                "preview_in_chat": {"type": ["boolean", "null"], "description": "Give results a show_user line that puts the preview picture into the reply (default true)."},
                "clean_now": {"type": "boolean", "default": False, "description": "Move old output folders to the Recycle Bin now (needs keep_days)."},
                "reset": {"type": "boolean", "default": False, "description": "First set everything back to the defaults."},
            },
        },
    },
    {
        "name": "open_result",
        "description": (
            "Open a finished project, picture, CSV file or folder on the user's screen, with the program from prism_settings or the one "
            "Windows uses. Only when the user asks for it or set open_when_done, and only after the last step: while the user's Prism is "
            "open, the tools that need Prism wait for it to close (60 s), then stop with a message."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "The file or folder."},
                "program": {"type": "string", "description": "Full path of an .exe, for this time only."},
            },
            "required": ["path"],
        },
    },
    {
        "name": "check_figure",
        "description": (
            "Check the look of a graph before giving it to the user. Reads settings and export of one graph of a .pzfx project, "
            "compares them with the figure rules of Nature and PLOS Biology (text size, fonts, axis titles and units, bars from 0, "
            "single values shown, gridlines, patterns, color-blind-safe colors, legend, size) and returns findings with the "
            "format_graph changes that mend them, questions to answer from the picture, the picture (with a color-blind view and "
            "the printed size) and a good example. Nothing is changed. See prism_manual(topic='figure_quality')."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "project": {"type": "string", "description": "Path of the .pzfx project."},
                "graph": {"type": "integer", "description": "Graph number in the project, 1 = first.", "default": 1},
                "show_example": {"type": "boolean", "default": True, "description": "Also return the picture of a good example."},
                "out_dir": {"type": "string", "description": "Output folder. Default: a new folder in renders/."},
                "basename": {"type": "string"},
            },
            "required": ["project"],
        },
    },
    {
        "name": "compare_figure",
        "description": (
            "Check a rebuilt figure against the picture it copies. Returns one image with the reference, the Prism graph and an "
            "overlay aligned on the axes, plus measured differences in proportions, colors and places, and the texts and ranges "
            "of the Prism graph to read against the reference. Use it after each round of changes while rebuilding a figure. "
            "Nothing is changed. See prism_manual(topic='compare')."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "reference": {"type": "string", "description": "Path of the original picture (PNG, JPG, BMP, GIF, TIF)."},
                "candidate": {"type": "string", "description": "Path of the .pzfx project, or of a picture exported from it."},
                "graph": {"type": "integer", "description": "Graph number in the project, 1 = first.", "default": 1},
                "reference_crop": {
                    "type": "array", "items": {"type": "number"},
                    "description": "[left, top, right, bottom] as fractions 0-1: one panel of a larger picture, or a detail to enlarge.",
                },
                "candidate_crop": {"type": "array", "items": {"type": "number"}, "description": "The same for the Prism picture."},
                "overlay": {"type": "boolean", "default": True},
                "out_dir": {"type": "string", "description": "Output folder. Default: a new folder in renders/."},
                "basename": {"type": "string"},
            },
            "required": ["reference", "candidate"],
        },
    },
    {
        "name": "export_project",
        "description": "Export graphs or layouts of an existing .pzfx project to picture files. The project is not changed.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project": {"type": "string", "description": "Path of the .pzfx project."},
                "graphs": {"type": "array", "items": {"type": "integer"}, "description": "Graph numbers. Default: all graphs."},
                "layouts": {"type": "array", "items": {"type": "integer"}, "description": "Layout numbers."},
                "formats": {"type": "array", "items": {"type": "string", "enum": list(ps.FORMATS)}, "description": "Default: the user's setting (png and pdf). 'prism' also saves the project as .prism."},
                "png_dpi": {"type": "integer", "enum": [100, 300, 600, 1200], "default": 300},
                "out_dir": {"type": "string"},
                "basename": {"type": "string"},
            },
            "required": ["project"],
        },
    },
    {
        "name": "create_layout",
        "description": (
            "Make a multi-panel figure: merge several .pzfx projects into a new one and place all their graphs, in order, "
            "on one native Prism layout page. The given projects are not changed."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "projects": {"type": "array", "items": {"type": "string"}, "description": "Paths of the .pzfx projects, in panel order."},
                "columns": {"type": "integer", "description": "Panels per row (1-12). Default: nearly square."},
                "rows": {"type": "integer", "description": "Number of rows (1-12)."},
                "landscape": {"type": "boolean", "default": False},
                "paper": {
                    "type": ["string", "array"], "items": {"type": "number"},
                    "description": "A3, A4, A5, B4, B5, Letter, Legal, Tabloid, Executive or [width_cm, height_cm]. Default: the page size of the first project.",
                },
                "formats": {"type": "array", "items": {"type": "string", "enum": list(ps.FORMATS)}, "description": "Files to export. Default: the user's setting (png and pdf). 'prism' also saves the project as .prism."},
                "png_dpi": {"type": "integer", "enum": [100, 300, 600, 1200], "default": 300},
                "out_dir": {"type": "string"},
                "basename": {"type": "string"},
            },
            "required": ["projects"],
        },
    },
    {
        "name": "describe_dialog",
        "description": (
            "Look inside Prism itself: list every menu command (omit 'command'), or every tab, control, current value and "
            "option of a Prism dialog such as 'format graph', 'format axes', 'change graph type', 'new layout'. The project is "
            "not changed. Use it to find the keys for edit_dialog."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "project": {"type": "string", "description": "Path of the .pzfx project."},
                "command": {"type": "string", "description": "Menu command, e.g. 'format axes'. Omit to list the menu."},
                "section": {"type": "string", "enum": ["graph", "data", "results", "layout", "info"], "default": "graph"},
                "sheet": {"type": "integer", "description": "Sheet number in that section, 1 = first.", "default": 1},
                "steps": {
                    "type": "array", "items": {"type": "object", "additionalProperties": True},
                    "description": "Optional steps (as in edit_dialog) to run before describing, e.g. to open a sub-dialog.",
                },
            },
            "required": ["project"],
        },
    },
    {
        "name": "edit_dialog",
        "description": (
            "Do anything Prism's menus and dialogs offer that format_graph does not: right Y axis, axis gaps, legends on or "
            "off, removing or reordering data sets, changing the graph type, duplicating sheets, annotations and more. Prism "
            "runs hidden, every setting is read back, and a copy is saved and exported unless overwrite is true. Call "
            "describe_dialog first for the exact control names. Colors and symbols need format_graph."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "project": {"type": "string", "description": "Path of the .pzfx project."},
                "actions": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "command": {"type": "string", "description": "Menu command, e.g. 'format graph'."},
                            "steps": {
                                "type": "array",
                                "items": {
                                    "type": "object",
                                    "properties": {
                                        "tab": {"type": "string"},
                                        "set": {"type": "object", "additionalProperties": True, "description": "{control key: value}"},
                                        "press": {"type": "array", "items": {"type": "string"}, "description": "Buttons to press after 'set'."},
                                        "close": {"type": "string", "description": "'ok' or 'cancel' to close a sub-dialog before the next step."},
                                    },
                                },
                            },
                            "section": {"type": "string"},
                            "sheet": {"type": "integer"},
                        },
                        "required": ["command"],
                    },
                    "description": (
                        "Example: [{\"command\": \"format graph\", \"steps\": [{\"tab\": \"Appearance\", \"set\": "
                        "{\"Data set\": \"Data 1:B:Treated\", \"Right Y axis\": true}}]}]. Dialogs are confirmed with OK."
                    ),
                },
                "section": {"type": "string", "enum": ["graph", "data", "results", "layout", "info"], "default": "graph"},
                "sheet": {"type": "integer", "default": 1},
                "formats": {"type": "array", "items": {"type": "string", "enum": list(ps.FORMATS)}, "description": "Files to export. Default: the user's setting (png and pdf). 'prism' also saves the project as .prism."},
                "png_dpi": {"type": "integer", "enum": [100, 300, 600, 1200], "default": 300},
                "out_dir": {"type": "string"},
                "basename": {"type": "string"},
                "overwrite": {"type": "boolean", "default": False},
            },
            "required": ["project", "actions"],
        },
    },
    {
        "name": "prism_status",
        "description": "Report the GraphPad Prism executable, version, and number of discoverable graph templates.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
]


def _workspace_path(path: str | Path) -> Path:
    p = Path(path).expanduser()
    if not p.is_absolute():
        p = gb.WORKSPACE / p
    return p.resolve()


def _menu_summary(exe: str) -> dict:
    """Menu commands looked up by name in this Prism (prism_menu): what differs from 10.1.2 or was not found."""
    import prism_menu

    report = prism_menu.report(exe)
    total = len(prism_menu.COMMANDS) + len(prism_menu.ANALYSES)
    out = {"found": total - len(report["not_found"]), "of": total, "changed_from_10_1_2": report["changed"], "not_found": report["not_found"]}
    if report["not_found"]:
        out["note"] = "Commands not found use the Prism 10.1.2 number and may fail or open something else in this version."
    return out


def _show_user(path: str | Path | None) -> str | None:
    """A Markdown image of a finished picture, for the agent to put in its reply as it is.

    The image block of a result reaches only the model, and some clients drop it when the model cannot read images
    (DeepSeek Harness with a text-only model). Clients that render Markdown images from local paths (the DeepSeek Harness
    web page does) show this line to the user whatever the model.
    """
    if not path or not Path(path).is_file() or not ps.load()["preview_in_chat"]:
        return None
    return f"![{Path(path).stem}](<{Path(path).resolve()}>)"


def _image_block(path: str | Path) -> dict[str, Any] | None:
    p = Path(path)
    if not p.is_file():
        return None
    return {
        "type": "image",
        "data": base64.b64encode(p.read_bytes()).decode("ascii"),
        "mimeType": "image/png",
    }


def _preview_template(template_spec: str) -> dict[str, Any]:
    info = gb.resolve_template(template_spec)
    preview = gb.preview_path(info.id)
    if preview.is_file():
        return {"template": info.id, "path": str(preview), "generated": False}
    # Generate one on demand by opening the template and exporting G1.
    gb.GALLERY_DIR.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="pzp_", dir=gb.GALLERY_DIR) as tmp:
        lines = [f'Open "{info.path}"', "GoTo G, 1", f'ExportPNG "{preview}" 100', "Close"]
        gb._run_script(lines, Path(tmp) / "preview.pzc", timeout=60)
    return {"template": info.id, "path": str(preview), "generated": True}


def _list_templates(args: dict[str, Any]) -> list[dict[str, Any]]:
    rows = gb.list_templates(
        table_type=args.get("table_type"),
        query=args.get("query"),
        include_builtin=not bool(args.get("custom_only")),
        include_generated=bool(args.get("include_generated")),
    )
    # Keep each row compact for the model.  Paths are still included.
    out = []
    for r in rows:
        out.append(
            {
                "id": r["id"],
                "title": r["title"],
                "source": r["source"],
                "table_type": r["table_type"],
                "tables": r["tables"],
                "preview": r.get("preview"),
                "notes": r.get("notes", ""),
                "recommended": r.get("recommended", False),
                "path": r["path"],
            }
        )
    return out


def _render_options(args: dict[str, Any]) -> dict[str, Any]:
    out_dir = args.get("out_dir")
    if out_dir:
        out_dir = str(_workspace_path(out_dir))
    return {
        "graph": int(args.get("graph", 1)),
        "table": int(args.get("table", 1)),
        "title": args.get("title"),
        "x_title": args.get("x_title"),
        "y_title": args.get("y_title"),
        "y2_title": args.get("y2_title"),
        "x_limits": args.get("x_limits"),
        "y_limits": args.get("y_limits"),
        "y2_limits": args.get("y2_limits"),
        "auto_limits": bool(args.get("auto_limits", True)),
        "y_zero": args.get("y_zero"),
        "clear_titles": bool(args.get("clear_titles", True)),
        "formats": args["formats"],
        "out_dir": out_dir,
        "basename": args.get("basename"),
        "png_dpi": int(args.get("png_dpi") or 600),
        "preview": bool(args.get("preview", True)),
        "color_scheme": args.get("color_scheme"),
    }


def _render_payload(result: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any] | None]:
    image = _image_block(result["preview"]) if result.get("preview") else None
    summary = {
        "ok": True,
        "template": result["template"],
        "data": result["data"],
        "graph": result["graph"],
        "project": result["project"],
        "exports": result["exports"],
        "preview": result["preview"],
        "show_user": _show_user(result["preview"]),
        "files": result["files"],
        "script_log": result["script_log"],
        "notes": (
            "The .pzfx file is an editable Prism project. Open it in Prism to "
            "change anything the script interface cannot (symbols, patterns, "
            "legend layout, annotations). PDF/EMF exports are vector."
        ),
    }
    return summary, image


def _render(args: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any] | None]:
    return _render_payload(_with_settings("render_graph", args, _render_result))


def _render_result(args: dict[str, Any]) -> dict[str, Any]:
    data = args.get("data")
    data_path = args.get("data_path")
    if data_path:
        data_path = str(_workspace_path(data_path))
    result = gb.render_graph(
        args["template"],
        data,
        data_path=data_path,
        csv_mode=args.get("csv_mode"),
        **_render_options(args),
    )
    return result


def _create(args: dict[str, Any]) -> dict[str, Any]:
    plain = (
        "csv_mode", "table_type", "family", "graph_type", "plot", "title", "x_title", "y_title", "y2_title", "y_zero", "color_scheme",
    )
    limits = {k: _as_list(args[k], k) for k in ("x_limits", "y_limits", "y2_limits") if args.get(k) is not None}
    return gb.create_graph(
        _as_list(args.get("data"), "data"),
        data_path=str(_workspace_path(args["data_path"])) if args.get("data_path") else None,
        options=_as_object(args["dialog_options"], "dialog_options") if args.get("dialog_options") else None,
        changes=_as_object(args["format"], "format") if args.get("format") else None,
        clear_titles=bool(args.get("clear_titles", True)),
        preview=bool(args.get("preview", True)),
        **{k: args[k] for k in plain if args.get(k) is not None},
        **limits,
        **{**_out_options(args), "png_dpi": int(args.get("png_dpi") or 600)},
    )


def _as_object(value: Any, name: str) -> dict[str, Any]:
    """Some clients send nested objects as JSON text."""
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except json.JSONDecodeError as exc:
            raise ValueError(f"{name} is not valid JSON: {exc}") from None
    if not isinstance(value, dict):
        raise ValueError(f"{name} must be an object.")
    return value


def _as_list(value: Any, name: str) -> Any:
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except json.JSONDecodeError as exc:
            raise ValueError(f"{name} is not valid JSON: {exc}") from None
    return value


def _out_options(args: dict[str, Any]) -> dict[str, Any]:
    return {
        "out_dir": str(_workspace_path(args["out_dir"])) if args.get("out_dir") else None,
        "basename": args.get("basename"),
        "formats": args["formats"],
        "png_dpi": int(args.get("png_dpi") or 300),
    }


def _paper(value: Any) -> Any:
    """A paper name, or a size that some clients send as a string."""
    return _as_list(value, "paper") if isinstance(value, str) and value.strip().startswith("[") else value or None


def _settings(args: dict[str, Any]) -> dict[str, Any]:
    changes = {k: args[k] for k in ps.DEFAULTS if k in args}
    for key in ("formats", "programs"):
        if isinstance(changes.get(key), str) and changes[key].strip()[:1] in ("[", "{"):
            changes[key] = json.loads(changes[key])
    out = ps.show(ps.update(changes, bool(args.get("reset"))) if changes or args.get("reset") else None)
    import prism_warm

    prism_warm.configure(ps.load()["keep_prism_open"])  # 0 closes the kept Prism now
    if args.get("clean_now"):
        import prism_cleanup

        out["cleanup"] = prism_cleanup.run(force=True)
    return out


#: Commands that clients show in their own menu (Claude Code and OpenCode: after "/").
PROMPTS = {
    "settings": (
        "PrismMCP settings / 设置",
        "Show and change the defaults: export formats, resolution, output folder, what to open, programs, report language. 查看和修改默认设置",
        "Call the graphpad tool prism_settings without arguments. Show me every setting with its present value and the possible values "
        "in a short table, in the language I use in this chat (Chinese if you do not know), and ask what I want to change. Then make "
        "the changes with prism_settings and show the result.",
    ),
}

#: Tools that write files in the formats the user chose.
_EXPORTING = ("render_graph", "create_graph", "format_graph", "edit_dialog", "create_layout", "export_project")


def _with_settings(name: str, args: dict[str, Any], run: Any) -> dict[str, Any]:
    """Run a tool with the user's defaults; write the .prism file if it is wanted."""
    if name not in _EXPORTING:
        return run(args)
    now = ps.load()
    given = _as_list(args.get("formats"), "formats") if str(args.get("formats") or "").startswith("[") else args.get("formats")
    formats = ps._checked("formats", given) if given is not None else now["formats"]
    pictures = [f for f in formats if f != "prism"]
    args = {**args, "formats": pictures or (["png"] if name in ("edit_dialog", "render_graph") else []), "png_dpi": args.get("png_dpi") or now["png_dpi"]}
    if "prism" not in formats:
        return run(args)
    aside = name == "export_project" or bool(args.get("overwrite"))  # the project stays in the user's folder; the new file does not go there
    if aside:
        args["out_dir"] = str(gb._alloc_dir(_workspace_path(args["out_dir"]) if args.get("out_dir") else None))
    result = run(args)
    project = Path(result["project"])
    folder = Path(args["out_dir"]) if aside else project.parent
    target = pp.save_as_prism(project, folder / f"{gb._slug(args.get('basename') or project.stem)}.prism")
    exports = result.setdefault("exports", {})
    if isinstance(exports, dict):
        exports["prism"] = str(target)
    else:
        exports.append({"format": "prism", "file": str(target)})
    if "files" in result:
        result["files"].append(str(target))
    return result


_PROJECT_TOOLS = {
    "prism_settings": _settings,
    "open_result": lambda a: ps.open_result(_workspace_path(a["path"]), a.get("program")),
    "check_figure": lambda a: pk.check_figure(
        _workspace_path(a["project"]), graph=a.get("graph", 1), out_dir=a.get("out_dir"), basename=a.get("basename"),
        example=bool(a.get("show_example", True)),
    ),
    "compare_figure": lambda a: pc.compare_figure(
        _workspace_path(a["reference"]), _workspace_path(a["candidate"]), graph=a.get("graph", 1),
        reference_crop=_as_list(a.get("reference_crop"), "reference_crop"),
        candidate_crop=_as_list(a.get("candidate_crop"), "candidate_crop"), overlay=bool(a.get("overlay", True)),
        out_dir=a.get("out_dir"), basename=a.get("basename"),
    ),
    "create_graph": _create,
    "inspect_project": lambda a: pp.inspect_project(_workspace_path(a["project"]), a.get("graph")),
    "format_graph": lambda a: pp.format_graph(
        _workspace_path(a["project"]), _as_object(a["changes"], "changes"), graph=a.get("graph", 1),
        overwrite=bool(a.get("overwrite", False)), **_out_options(a),
    ),
    "create_layout": lambda a: pl.create_layout(
        [_workspace_path(p) for p in ([a["projects"]] if isinstance(a["projects"], str) else a["projects"])],
        columns=a.get("columns"), rows=a.get("rows"), landscape=bool(a.get("landscape", False)),
        paper=_paper(a.get("paper")), **_out_options(a),
    ),
    "describe_dialog": lambda a: pd.describe_dialog(
        _workspace_path(a["project"]), a.get("command") or None, section=a.get("section") or "graph",
        sheet=int(a.get("sheet", 1)), steps=_as_list(a.get("steps"), "steps"),
    ),
    "edit_dialog": lambda a: pd.edit_dialog(
        _workspace_path(a["project"]), _as_list(a["actions"], "actions"), section=a.get("section") or "graph",
        sheet=int(a.get("sheet", 1)), overwrite=bool(a.get("overwrite", False)), **_out_options(a),
    ),
    "export_project": lambda a: pp.export_project(
        _workspace_path(a["project"]), graphs=a.get("graphs"), layouts=a.get("layouts"), **_out_options(a),
    ),
}


def _manual(topic: Any) -> str:
    wanted = str(topic or "overview").strip().lower()
    names = MANUAL_TOPICS if wanted == "all" else (wanted,)
    if any(n not in MANUAL_TOPICS for n in names):
        raise ValueError(f"No manual topic {topic!r}. Topics: {[*MANUAL_TOPICS, 'all']}")
    return "\n\n".join((MANUAL_DIR / f"{n}.md").read_text(encoding="utf-8") for n in names)


def _call_tool(name: str, args: dict[str, Any]) -> dict[str, Any]:
    if name == "prism_manual":
        return {"content": [{"type": "text", "text": _manual(args.get("topic"))}], "isError": False}
    if name == "list_templates":
        rows = _list_templates(args)
        content = [
            {
                "type": "text",
                "text": json.dumps(
                    {
                        "count": len(rows),
                        "templates": rows,
                        "hint": (
                            "Use render_graph(template=<id>, ...) for these templates, or "
                            "call list_graph_types(table_type=...) then create_graph(...) "
                            "to make any native Prism graph type."
                        ),
                    },
                    ensure_ascii=False,
                ),
            }
        ]
        return {"content": content, "isError": False}
    if name == "template_preview":
        try:
            info = _preview_template(str(args["template"]))
        except Exception as exc:
            return {"content": [{"type": "text", "text": str(exc)}], "isError": True}
        content: list[dict[str, Any]] = [
            {"type": "text", "text": f"Preview for {info['template']}: {info['path']}\nshow_user: {_show_user(info['path'])}"}
        ]
        img = _image_block(info["path"])
        if img:
            content.append(img)
        return {"content": content, "isError": False}
    if name == "render_graph":
        try:
            summary, image = _render(args)
        except Exception as exc:
            sys.stderr.write(traceback.format_exc())
            sys.stderr.flush()
            return {"content": [{"type": "text", "text": f"{type(exc).__name__}: {exc}"}], "isError": True}
        content = [{"type": "text", "text": json.dumps(summary, ensure_ascii=False, indent=2)}]
        if image:
            content.append(image)
        return {"content": content, "isError": False}
    if name == "list_graph_types":
        try:
            desc = gb.describe_graph_types(
                str(args["table_type"]),
                replicates=bool(args.get("replicates", False)),
                summary=bool(args.get("summary", False)),
                family=args.get("family"),
            )
        except Exception as exc:
            sys.stderr.write(traceback.format_exc())
            sys.stderr.flush()
            return {"content": [{"type": "text", "text": f"{type(exc).__name__}: {exc}"}], "isError": True}
        return {
            "content": [{"type": "text", "text": json.dumps(desc, ensure_ascii=False, indent=2)}],
            "isError": False,
        }
    if name == "list_analyses":
        rows = pa.list_analyses()
        return {
            "content": [
                {
                    "type": "text",
                    "text": json.dumps(
                        {
                            "count": len(rows),
                            "analyses": rows,
                            "hint": (
                                "Call add_analysis(project=<.pzfx path from render_graph/"
                                "create_graph>, analysis=<name or alias>, options=...). "
                                "Omit options to use Prism's defaults."
                            ),
                        },
                        ensure_ascii=False,
                    ),
                }
            ],
            "isError": False,
        }
    if name == "add_analysis":
        try:
            project = str(_workspace_path(str(args["project"])))
            out_dir = args.get("out_dir")
            if out_dir:
                out_dir = str(_workspace_path(str(out_dir)))
            result = pa.add_analysis(
                project,
                str(args["analysis"]),
                options=_as_list(args.get("options"), "options"),
                table=int(args.get("table", 1)),
                section=str(args.get("section", "data")),
                datasets=_as_list(args.get("datasets"), "datasets"),
                describe=bool(args.get("describe", False)),
                export=bool(args.get("export", True)),
                out_dir=out_dir,
                max_results=int(args.get("max_results", 12)),
            )
            language = ps.load()["report_language"]
            if language != "both" and "report" in result:
                result["report"] = {k: v for k, v in result["report"].items() if not k.endswith("_zh" if language == "en" else "_en")}
                result["report"]["language"] = f"Only {'English' if language == 'en' else 'Chinese'} (the user's setting)."
        except Exception as exc:
            sys.stderr.write(traceback.format_exc())
            sys.stderr.flush()
            return {"content": [{"type": "text", "text": f"{type(exc).__name__}: {exc}"}], "isError": True}
        content = [{"type": "text", "text": json.dumps(result, ensure_ascii=False, indent=2)}]
        return {"content": content, "isError": False}
    if name in _PROJECT_TOOLS:
        gb._NEW_DIRS.clear()
        try:
            result = _with_settings(name, args, _PROJECT_TOOLS[name])
        except Exception as exc:
            gb.drop_empty_dirs()
            sys.stderr.write(traceback.format_exc())
            sys.stderr.flush()
            return {"content": [{"type": "text", "text": f"{type(exc).__name__}: {exc}"}], "isError": True}
        if result.get("preview") and name != "compare_figure":  # the overlay of compare_figure is a check for the agent
            result["show_user"] = _show_user(result["preview"])
        content = [{"type": "text", "text": json.dumps(result, ensure_ascii=False, indent=1)}]
        image = _image_block(result["preview"]) if result.get("preview") else None
        if image:
            content.append(image)
        example = _image_block(result["example"]) if result.get("example") else None
        if example:
            content += [{"type": "text", "text": "For comparison, a good example (made-up data), not the user's graph:"}, example]
        return {"content": content, "isError": False}
    if name == "prism_status":
        try:
            exe = gb._resolve_prism()
            templates = gb.list_templates()
            running = gb.pg.ui.prism_processes()
            catalog_meta = gb.pg.catalog_meta()
            generated = gb.pg.list_generated_templates()
        except Exception as exc:
            return {"content": [{"type": "text", "text": str(exc)}], "isError": True}
        content = [
            {
                "type": "text",
                "text": json.dumps(
                    {
                        "prism_executable": exe,
                        "prism_version": ps.version(exe),
                        **({} if (ps.version(exe) or "").startswith(ps.TESTED) else {"warning": f"This bridge was tested with Prism {ps.TESTED}. Menu and control ids may differ in this version; check results with care."}),
                        "template_count": len(templates),
                        "workspace": str(gb.WORKSPACE),
                        "bridge_version": gb.VERSION,
                        "running_prism_processes": running,
                        "user_settings": ps.load(),
                        "hidden_desktop": gb.pg.ui.prism_desktop.problem or "ok",
                        "menu_commands": _menu_summary(exe),
                        "kept_prism": __import__("prism_warm").status(),
                        "graph_catalog": catalog_meta,
                        "generated_templates": len(generated),
                    },
                    ensure_ascii=False,
                ),
            }
        ]
        return {"content": content, "isError": False}
    return {
        "content": [{"type": "text", "text": f"Unknown tool: {name}"}],
        "isError": True,
    }


# ---------------------------------------------------------------------------
# MCP stdio protocol


_OUT_LOCK = threading.Lock()
_CALLS: "queue.Queue[tuple[Any, str, dict[str, Any], Any] | None]" = queue.Queue()
_CANCELLED: set[Any] = set()


def _send(obj: dict[str, Any]) -> None:
    line = json.dumps(obj, ensure_ascii=False, separators=(",", ":")) + "\n"
    with _OUT_LOCK:
        sys.stdout.write(line)
        sys.stdout.flush()


def _work() -> None:
    """Run queued tool calls one by one; Prism allows only one at a time."""
    while True:
        job = _CALLS.get()
        if job is None:
            return
        rid, name, arguments, token = job
        if rid in _CANCELLED:
            _CANCELLED.discard(rid)
            continue
        done = threading.Event()
        if token is not None:
            threading.Thread(target=_report_progress, args=(token, name, done), daemon=True).start()
        try:
            import prism_cleanup

            prism_cleanup.start()  # at most once a day, in the background
            import prism_warm

            prism_warm.configure(ps.load()["keep_prism_open"])
            result = _call_tool(name, arguments)
        except Exception as exc:
            sys.stderr.write(traceback.format_exc())
            sys.stderr.flush()
            text = f"Missing argument: {exc}" if isinstance(exc, KeyError) else f"{type(exc).__name__}: {exc}"
            result = {"content": [{"type": "text", "text": text}], "isError": True}
        finally:
            done.set()
        if rid in _CANCELLED:
            _CANCELLED.discard(rid)
            continue
        _response(rid, result)


def _report_progress(token: Any, name: str, done: threading.Event) -> None:
    start = time.time()
    while not done.wait(5.0):
        seconds = int(time.time() - start)
        _send({
            "jsonrpc": "2.0", "method": "notifications/progress",
            "params": {"progressToken": token, "progress": seconds, "message": f"{name}: Prism is working ({seconds} s)"},
        })


def _response(rid: Any, result: Any) -> None:
    _send({"jsonrpc": "2.0", "id": rid, "result": result})


def _error(rid: Any, code: int, message: str) -> None:
    _send({"jsonrpc": "2.0", "id": rid, "error": {"code": code, "message": message}})


def _handle(message: dict[str, Any]) -> None:
    method = message.get("method")
    rid = message.get("id")
    if not isinstance(method, str):
        return  # a response; this server sends no requests
    params = message.get("params") or {}

    if method == "initialize":
        # Answer with the client's revision when it is one implemented here,
        # otherwise with the newest implemented one, as the protocol asks.
        requested = params.get("protocolVersion")
        negotiated = requested if requested in {"2024-11-05", "2025-03-26", "2025-06-18"} else "2025-06-18"
        _response(
            rid,
            {
                "protocolVersion": negotiated,
                "capabilities": {"tools": {"listChanged": False}, "resources": {"listChanged": False, "subscribe": False}, "prompts": {"listChanged": False}},
                "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
                "instructions": (
                    "Makes, formats, analyzes and exports native GraphPad Prism graphs with the Prism installed on this "
                    "computer, hidden. Call prism_manual(topic='overview') first. Usual order: list_graph_types, create_graph, "
                    "look at the preview, format_graph for colors, fonts, axes and annotations, edit_dialog for any other "
                    "Prism option, add_analysis for statistics, create_layout for multi-panel figures. When copying an existing figure, check each round with compare_figure. Before a figure is finished, call check_figure and mend what it finds. "
                    "After add_analysis, show its report (methods, results, legend) in the answer in English and Chinese, in the form of "
                    "prism_manual(topic='reporting'). Show the user each finished picture: when a result has a show_user line, copy it (a Markdown image "
                    "with the full path) into your reply unchanged; many clients display it even when you cannot see images. Calls take 3-30 s." + ps.note()
                ),
            },
        )
        return
    if method == "notifications/cancelled":
        # A call Prism is already working on is finished, but not answered.
        _CANCELLED.add(params.get("requestId"))
        return
    if method.startswith("notifications/"):
        return
    if method == "ping":
        _response(rid, {})
        return
    if method == "tools/list":
        _response(rid, {"tools": TOOLS})
        return
    if method == "tools/call":
        name = params.get("name")
        arguments = params.get("arguments") or {}
        if not isinstance(arguments, dict):
            _error(rid, -32602, "tools/call arguments must be an object")
            return
        tool = next((t for t in TOOLS if t["name"] == name), None)
        missing = [k for k in (tool or {}).get("inputSchema", {}).get("required", []) if arguments.get(k) in (None, "")]
        if missing:
            text = f"{name} needs the argument(s) {missing}. See prism_manual(topic='overview')."
            _response(rid, {"content": [{"type": "text", "text": text}], "isError": True})
            return
        if tool is None:
            _response(
                rid,
                {"content": [{"type": "text", "text": f"Unknown tool: {name}"}], "isError": True},
            )
            return
        if rid is None:
            # Notification with no id cannot return a result.
            return
        _CALLS.put((rid, str(name), arguments, (params.get("_meta") or {}).get("progressToken")))
        return
    if method == "resources/list":
        _response(rid, {"resources": [
            {"uri": f"prism://manual/{t}", "name": f"Prism tools manual: {t}", "mimeType": "text/markdown"} for t in MANUAL_TOPICS
        ]})
        return
    if method == "resources/read":
        uri = str(params.get("uri") or "")
        topic = uri.rsplit("/", 1)[-1]
        if topic not in MANUAL_TOPICS:
            _error(rid, -32002, f"Resource not found: {uri}")
            return
        _response(rid, {"contents": [{"uri": uri, "mimeType": "text/markdown", "text": _manual(topic)}]})
        return
    if method == "resources/templates/list":
        _response(rid, {"resourceTemplates": []})
        return
    if method == "prompts/list":
        _response(rid, {"prompts": [{"name": n, "title": t, "description": d} for n, (t, d, _) in PROMPTS.items()]})
        return
    if method == "prompts/get":
        if params.get("name") not in PROMPTS:
            _error(rid, -32602, f"Unknown prompt: {params.get('name')}")
            return
        _, about, text = PROMPTS[params["name"]]
        _response(rid, {"description": about, "messages": [{"role": "user", "content": {"type": "text", "text": text}}]})
        return
    if rid is not None:
        _error(rid, -32601, f"Method not found: {method}")


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", newline="\n")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    sys.stderr.write(f"[{SERVER_NAME}] ready\n")
    sys.stderr.flush()
    worker = threading.Thread(target=_work, daemon=True)
    worker.start()
    for raw in sys.stdin.buffer:
        line = raw.decode("utf-8", errors="replace").strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            sys.stderr.write(f"invalid JSON: {line[:200]}\n")
            sys.stderr.flush()
            continue
        if isinstance(message, list):
            # JSON-RPC batch (uncommon for MCP stdio, but harmless to support).
            for item in message:
                if isinstance(item, dict):
                    _handle(item)
        elif isinstance(message, dict):
            _handle(message)
    _CALLS.put(None)  # input closed: finish what was asked, then stop
    worker.join()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
