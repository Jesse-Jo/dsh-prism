# The user's defaults and opening results

`prism_settings` keeps defaults for every later call and session. They are the user's: change one only when the user asks for a
default ("from now on ...", "always ..."). For a single figure give the argument of the tool (`formats`, `png_dpi`, `out_dir`)
instead; an argument always comes before a setting. So **leave these arguments out** unless this task needs something else.

| Setting | Values | Default |
|---|---|---|
| `formats` | list of `png pdf emf eps tif jpg bmp wmf prism` | `["png", "pdf"]` |
| `png_dpi` | 100, 300, 600, 1200 | 600 for `create_graph` and `render_graph`, else 300 |
| `output_folder` | full path; each call makes a new folder in it | `renders` in the program folder |
| `open_when_done` | `nothing`, `project`, `pictures`, `folder` | `nothing` |
| `report_language` | `en` (English), `zh` (Chinese), `both` (bilingual) | `en` |
| `prism_exe` | full path of the Prism program (`prism10_EN.exe`) or of its folder | found automatically |
| `keep_days` | 0, 7, 30, 90: move output folders the tools made to the Recycle Bin when untouched this long | 0 (never) |
| `keep_prism_open` | 0, 2, 5, 10: minutes the hidden Prism stays open after a call | 5 |
| `preview_in_chat` | true, false: results carry `show_user`, the preview as a Markdown image for the reply | true |
| `programs` | older setting, still read: file type to full path of an .exe, `{"pdf": "C:/.../Acrobat.exe"}` | what Windows uses |

`prism_settings()` shows them, `prism_settings(png_dpi=null)` sets one back, `prism_settings(reset=true)` all. The answer names the
file they are in. In DeepSeek Harness the user can also change them on the page of the plugin.

Cleaning (`keep_days`) runs at most once a day in the background, and only on folders the tools named themselves
(`20261217_021446_c303d2`) directly in the output folder or `renders`; a folder with any file changed since is kept. They go
to the Recycle Bin; on drives without one nothing is touched. `prism_settings(clean_now=true)` runs it at once and lists what was
moved. Never turn it on unless the user asks. A folder given as `out_dir` is the user's and is never cleaned.

`keep_prism_open` keeps the hidden Prism, without a document, on its private desktop between calls; scripts run inside it.
The next call saves about 3 s. It never shows on screen, and a Prism the user starts is a separate program. Anything
unexpected ends it and the step runs in a fresh Prism. `prism_status` gives `kept_prism` (open, reused, fallbacks).
With `preview_in_chat` false, results have no `show_user`; the agent still gets the picture.

`prism_settings()` also lists the Prism programs installed on this computer (`choices.prism_exe`). With several, the tested English
version is used unless the user chose another. Only the English program works: the tools find Prism's dialogs by their English
titles, so the Chinese `prism10_CN.exe` is refused (it is in the same folder; the projects are the same). `prism_status` gives
`prism_version` and a `warning` when it is not the tested 10.1.2: menu ids may differ there, so check the results.

## .pzfx or .prism

The project is always written as **.pzfx**: the other tools read and change this format, and Prism 10 and 11 open it. `prism` in
`formats` also saves a copy as **.prism**, the default format of Prism 10 and 11. Prism 9 and older cannot open a .prism file.

- For someone with Prism 10 or 11 either file is right. For Prism 9 or older only the .pzfx; whether an old version shows everything was not tested.
- The .prism file is a copy of that moment. Go on working with the **.pzfx**, and export again after a change.
- `export_project(project, formats=["prism"])` converts an existing .pzfx.
- `add_analysis` writes no exports: call `export_project` after it if the user wants a .prism file with the results.
- With `overwrite: true` and in `export_project` the copy goes to the output folder, not beside the user's project.

## Opening

`open_result(path)` opens a project, picture, CSV file or folder on the user's screen. Call it when the user asks, or at the very end if
`open_when_done` is set (the instructions at the start of a session say so; `prism_status` shows it too). Open only the final files, each once.

**A project opens in the user's own Prism, and then every tool that needs Prism waits for it to close (60 s) and then stops.** So finish
everything first, and tell the user this. Never close the user's Prism.
