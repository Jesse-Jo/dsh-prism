# Any other Prism option: describe_dialog and edit_dialog

These run Prism's own commands and dialogs hidden (15-20 s per call).

1. `describe_dialog(project)` lists the menu. `describe_dialog(project, command="format graph")` lists every tab, control,
   current value and choice. The `key` of a control is what `edit_dialog` takes; `#1322` (its id) also works.
2. `edit_dialog(project, actions=[{"command": ..., "steps": [...]}])` sets controls in order, reads each back and presses OK.

A step has `tab`, `set` {key: value}, `press` [buttons] and `close` ("ok" or "cancel"; only to leave a sub-dialog).
Values: true/false for check boxes and radio buttons, the text of a choice for lists, a number as position for choices shown
as `(picture 3)`, a list of entries for list boxes, text or numbers for fields.

Common commands: `format graph`, `format axes`, `change graph type`, `new graph`, `new layout`, `duplicate sheet`,
`duplicate family`, `rename sheet`, `pairwise comparisons`, `number format`, `format data table`, or a full menu path.
`section` (graph, data, results, layout) and `sheet` select where the command is run.

## Examples

Second data set on a right Y axis (choices are named `table:column:title`; read them first):
```json
[{"command":"format graph","steps":[{"tab":"Appearance","set":{"Data set":"Data 1:B:Treated","Right Y axis":true}}]}]
```
Hide all legends:
```json
[{"command":"format graph","steps":[{"tab":"Appearance","set":{"Data set":"--- Change ALL data sets ---","#1322":false}}]}]
```
Significance brackets with stars from the analysis (needs a t test or an ANOVA with multiple comparisons first; no dialog appears):
```json
[{"command":"pairwise comparisons"}]
```
The first call draws them in Prism's style (12 pt, 1 pt lines), which is heavy in a small graph. A second one opens the dialog; this
gives exact P values at 6 pt with thin brackets (the font size is `#1138` in every language; `Asterisks size` is for stars):
```json
[{"command":"pairwise comparisons","steps":[
  {"tab":"Appearance","set":{"Numeric values (P or q) and brackets":true,"Thickness":"1/2 pt"},"press":["Font..."]},
  {"set":{"#1138":"6"},"close":"ok"}]}]
```
Tab "Comparisons on Graph" chooses which comparisons are shown.
Horizontal bars (`x_axis` and `x_title` are then the bottom ones):
```json
[{"command":"format graph","steps":[{"tab":"Graph Settings","set":{"Horizontal":true}}]}]
```
Broken Y axis:
```json
[{"command":"format axes","steps":[{"tab":"Left Y axis","set":{"Gaps and Direction":"Two segments (---//---)"}}]}]
```
Remove a data set from the graph:
```json
[{"command":"format graph","steps":[{"tab":"Data Sets on Graph","set":{"Data sets plotted (front to back)":["Data 1:B:Treated"]},"press":["Remove"]}]}]
```
Other graph type for the same data:
```json
[{"command":"change graph type","steps":[{"set":{"Graph family":"Column","Graph type":"Scatter plot"}}]}]
```

Order matters: a control can be disabled until another is set. Color and symbol buttons cannot be used here; use
`format_graph`. Printing, mail, cloud, preferences and opening other files are not available.
