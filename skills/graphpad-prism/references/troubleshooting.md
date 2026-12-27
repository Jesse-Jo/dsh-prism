# Troubleshooting

| Message or symptom | What to do |
|---|---|
| `prism_status` lists `menu_commands.not_found` | This Prism version lacks those menu items; tools that need them may fail. Tell the user which version is installed and that it is untested |
| `PrismInUse`, "Prism is open on the user's screen", "Prism is already running" | The tool waited 60 s. Ask the user to save and close Prism, then repeat. Do not stop the process. The tools' own kept Prism (`kept_prism` in `prism_status`) is never counted |
| Prism not found | Ask where Prism is installed and set it with `prism_settings --args '{"prism_exe": "..."}'`, the program or its folder; the `GP_PRISM_EXE` environment variable works too |
| Unknown option / no control matches | The message lists the valid names; repeat with one of them |
| "is disabled in the dialog's present state" | Set the control it depends on first, earlier in the same step |
| `warnings` after `format_graph` | Prism kept another value. Try the same setting with `edit_dialog` |
| Timeout | Another call may hold Prism. Wait and repeat once; allow 120 s or more for the command |
| Graph looks empty | Axis range does not contain the data, or zero or negative values on a log axis |
| Unsaved, crash-recovered document | Ask the user to open Prism and save or discard that document |
| Old Prism version, no color table | Ask the user to save the file once in Prism 10 |
| Font not installed | Use a name from the message, or ask the user to install the font |

`prism_status` shows the Prism program, running processes, workspace and catalog.
