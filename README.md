# PrismMCP

Use GraphPad Prism from DeepSeek Harness (DSH) or another Model Context Protocol (MCP) client. Create and edit graphs, run statistical analyses, assemble multi-panel layouts, and export figures. Prism runs locally in a hidden session and saves editable `.pzfx` projects.

PrismMCP is an independent third-party project. It has no affiliation with or endorsement from GraphPad Software or DeepSeek. You need your own GraphPad Prism license.

## Requirements

- Windows with an activated English installation of GraphPad Prism. The bridge was tested with Prism 10.1.2. Other versions may use different menus and dialogs.
- Python 3.10 or later. The server uses only the Python standard library.
- DeepSeek Harness or another MCP client that supports stdio.

## Install in DeepSeek Harness

For the Web profile, run this command in PowerShell with Git installed.

```powershell
dsh plugin --profile web add github:Jesse-Jo/dsh-prism
```

For a local installation, extract the full ZIP to a permanent location or clone the repository. From the repository root, run the following command instead. Keep the two folders under `graphpad-portable` together.

```powershell
dsh plugin --profile web add "$PWD"
```

Use only one installation method per profile. If you previously installed the `graphpad-plugin` subfolder, back up your outputs and remove the old plugin from that profile before switching.

Restart DSH. On the Plugins page, open **GraphPad Prism local bridge** and check for **Ready**. This confirms that the plugin found Python and the server script. Ask the agent to run `prism_status` to check Prism itself.

Under **Save to**, choose a permanent folder outside the plugin before creating projects. The default `renders` folder is inside the installation and can be lost during an update or removal.

## Set up another MCP client

From the repository root, run the self-test in PowerShell.

```powershell
python .\graphpad-portable\graphpad-lab\setup_clients.py
```

Look for `Self-test: OK`. Copy the printed configuration for your client and restart it. The script prints configuration examples without changing your client settings.

If the bridge cannot find Prism, choose its installation folder in DSH or set `GP_PRISM_EXE` to the full path of `prism10_EN.exe`. The Chinese executable uses different dialog titles and is unsupported.

## Try a graph

Save your work and close any open Prism windows. The bridge waits up to 60 seconds for you to close Prism. Try this request with synthetic data.

> Create a column scatter plot in Prism. Show the individual values and the mean with SD for Control (3, 4, 5, 4) and Treatment (6, 8, 7, 7). Save the editable project and export a PDF.

Keep a backup of existing projects. `add_analysis` saves changes in the supplied project. Editing tools can also replace a project when you enable `overwrite`.

## Settings

Open **Plugins → GraphPad Prism local bridge** in DSH, or ask your agent to change a default with `prism_settings`. For example, ask it to save future PDFs to `D:\figures`. You can also choose export formats (including `.prism`), resolution, which result to open, and which Prism installation to use.

Analysis reports default to **English**. Choose **Chinese** or **Both** under **Language of analysis reports** to change the report language without changing the interface. Existing `en`, `zh`, and `both` settings are supported. If an older settings file omitted the language, choose **Both** to restore bilingual reports.

Settings are stored in `%APPDATA%\PrismMCP\settings.json` and survive updates. See the [settings reference](graphpad-portable/graphpad-lab/manual/settings.md) and [tool overview](graphpad-portable/graphpad-lab/manual/overview.md).

## Data and privacy

Prism performs the calculations and rendering locally. Your MCP client may send prompts, results, file paths, and images to a model provider. Hiding previews in chat only controls their display in replies. Check your client's data policy before using sensitive data.

## Update

For the GitHub installation, back up your outputs, repeat the GitHub install command, and restart DSH.

For a local Git checkout, run these commands from the repository root, then fully quit and restart the client.

```powershell
git pull --ff-only
python .\graphpad-portable\graphpad-lab\setup_clients.py
```

If a pre-0.7.0 installation has local changes to `graphpad-portable/graphpad-plugin/cordis.patch.yml`, back them up before restoring that file and pulling again. DSH has discovered paths automatically since 0.7.0, so `--write-dsh` is no longer needed.

For a ZIP installation, back up your projects and replace the distribution files in the original location. Restart the client.
