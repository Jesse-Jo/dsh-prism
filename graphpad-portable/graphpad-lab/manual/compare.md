# Rebuilding a figure and checking it

`compare_figure(reference="original.png", candidate="copy.pzfx")` returns one picture with three parts: the reference, the
Prism graph, and an overlay in which the two plot areas lie on each other (red: only in the reference, blue: only in Prism,
grey: in both). It needs no other program and changes nothing.

## The loop
1. Read the reference: graph type, values, texts, ranges. Build it with `create_graph`.
2. `compare_figure` with the returned `.pzfx`.
3. Work through `findings`, then look at the picture with the list `look_at_the_picture_and_check`.
4. Correct everything in one `format_graph` call. Repeat from 2 until only differences remain that Prism cannot avoid.
5. Tell the user what still differs.

## Reading the result
- `findings`: measured differences. A hint about the plot area names the `width_cm` to set. A moved legend or title is also
  reported as "only in"; look whether it matters.
- `colors`: `matched` pairs with their `difference` (below 2 cannot be seen, above 10 is clearly another color),
  `only_in_reference`, `only_in_prism`. Take the hex codes of the reference for `format_graph`.
- `prism_graph_says`: texts, fonts, ranges and styles of the Prism graph. The tool cannot read text or values in pictures:
  compare these with the reference yourself.
- In the overlay, curves or bars shifted along one axis mean another range or another group spacing; a different height means wrong values.
- A short list of findings is not proof that the figures are equal.

## One panel or a detail
`reference_crop: [left, top, right, bottom]` in fractions 0-1 cuts one panel out of a larger figure, e.g. `[0, 0, 0.5, 0.5]`
for the upper left one of four. To enlarge a detail, give the same part as `reference_crop` and `candidate_crop`.

For a PDF or a web page, save the figure as a picture first.
