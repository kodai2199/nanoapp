# Columns and plots from the parameters

Until now your experiment declared its columns and plots in the decorator, once for all. When the
columns depend on what the user chose, give the experiment a `layout` function instead. It returns
the columns and the plots for these parameters. This page also shows every kind of plot.

## A layout function {#layout}

`layout(form)` gets the same form as `check`: every parameter, the roles that were picked and their
settings. It returns `Layout(columns, plots)`. The lock-in sweep writes one column for each source,
then the readings, a voltmeter column only if a voltmeter was picked, and different plots for a
point, a line and a map:

```python
--8<-- "packages/nanoapp-core/tests/plugins/lockin-sweep/lockin_sweep.py:layout"
```

- `columns` and `plots` take what `@experiment(columns=..., plots=...)` takes, in the same forms. A
  column is a unit, or `Column(unit, label=...)`.
- Give either `layout` or `columns`, not both. With `layout`, leave `plots` out of the decorator
  too: the plots go in `Layout(columns, plots=[...])`.
- `Layout(columns)` alone, with no plots, is fine: the run has a table and nothing to draw.
- A column that a plot names must be in `columns`. A layout that names an unknown column is refused
  before the run starts, with a message that says which one.
- `elapsed` stays reserved, as before.

When it runs:

- At every check of the form, so the form can say "Writes: gate, X, Y" under the fields, the columns
  this run will write.
- Once more when the run starts. Your experiment must then emit exactly these columns.
- The run's record keeps what the layout returned, so the CSV, the live plots and the export all use
  the same columns.

Why a function and not a rule: the columns are named after the channels the user picked, and a
list of sources gives a different list of columns each time.

The layout runs in the plugin's worker, like `check`, and it must be quick: it runs while the user
types. Do not open files or instruments in it.

## Several curves on one plot {#curves}

`Plot(x, [y1, y2])` draws several columns against `x` on one plot, with a legend:

- `Plot("gate", ["X", "Y"])` draws X and Y against gate.
- The user can hide a curve from the legend.
- `log_x=True` and `log_y=True` still work; each axis is drawn on the absolute value.
- A plain pair `("gate", "R")` is still a plot with one curve.

## A family of curves {#families}

`Plot(x, y, by=column)` draws one curve of `y` against `x` for each value of the `by` column. The
pulses experiment uses it to draw one current curve for each bias value:

```python
--8<-- "packages/nanoapp-core/tests/plugins/pulses/pulses.py:declaration"
```

Here `Plot("gate", "current", by="bias")` is in the decorator, but a layout can return it as well.

- `by` cannot go with a list of y columns, and cannot name `x` or `y`.
- A plot shows at most 24 curves. Past that, the rest are folded into one grey curve called
  **Others**{.ui} on screen, which is `others (N)` in the exported image (N is how many values it
  holds), so no row is lost.
- Each curve is named by its value in the legend.

## A map {#maps}

`Map(x, y, z)` draws the column `z` as coloured cells on a grid of `x` and `y`: a 2D sweep. The
three columns must be different. The lock-in sweep returns two maps when it has an outer axis, in
the layout above:

- A cell stays empty until its point arrives. They can arrive in any order, a serpentine sweep
  included, so the map fills while the run goes.
- `xs` and `ys` list the values of the grid, in the order the axes show them. Without them the grid
  is built from the points as they arrive. Give them when you know the grid: then the empty cells
  are drawn from the start.
- `scale` is `"linear"` (the default), `"log"` or `"symmetric"`. The colours follow the data: log
  for values that span decades, symmetric for signed values such as X, Y or a phase, so zero stays
  in the middle.
- `label` is a text, or one text per language, for the colour bar.
- A run can have several maps, for example R, X, Y and phase. The plot card shows each one.
- Hovering a cell shows its x, y and z.

Why `xs` and `ys` are yours to give: you know the sweep, and the app cannot tell the cells that are
yet to come from the cells that do not exist.

## Export {#export}

**Export as…**{.ui} on the run writes the data as **Export as CSV**{.ui} or **Export as Feather**{.ui},
with the columns your layout returned, or **Export as PNG**{.ui}: one image for each plot, family
and map the run declares, in print quality. A map keeps the colour scale you declared: the scale
the user picks on screen is only a view and is not saved.

## What stays out {#limits}

The SDK gives you columns, plots and maps. These stay out of it, for now:

- A plugin ships no windows of its own: no QML. What a plugin declares is drawn in every language and
  theme, and cannot break the app.
- A plugin cannot ask the user something in the middle of a run. The queue's hold points do it
  between runs.
- No 3D plots. A map shows the same data more readably. They will be added the day a plugin needs
  them.
- Conversions, a serpentine order, a frequency axis and reading a CSV file are plain code of your
  own, in the plugin. The SDK has no helper for them until a second plugin needs the same one.
- One table of points for each run: a whole array for each point, a spectrum for example, is not
  supported.
- A second y axis on the right is not supported yet.

Next: [test it](testing.md) without the app.
