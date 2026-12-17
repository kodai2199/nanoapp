# Columns and plots from the parameters

!!! abstract "At a glance"
    When the columns depend on what the user chose, give the experiment a `layout(form)` function instead of
    `columns=` and `plots=` in the decorator. It returns `Layout(columns, plots)`. Plots come in three kinds:
    several curves against one `x`, a family of curves by the values of a column, and a `Map` for 2D sweeps.
    Signatures: [API reference](api.md).

## Declare columns from the parameters {#layout}

`layout(form)` gets the same form as `check`: every parameter, the roles picked and their settings. The
lock-in sweep writes one column per source, then the readings, a voltmeter column only if a voltmeter was
picked, and different plots for a point, a line and a map:

```python
--8<-- "packages/nanoapp-core/tests/plugins/lockin-sweep/lockin_sweep.py:layout"
```

- `columns` and `plots` take what `@experiment(columns=..., plots=...)` takes. A column is a unit, or
  `Column(unit, label=...)`. `Layout(columns)` alone is fine: the run has a table and nothing to draw.
- Give `layout` or `columns`, not both. With `layout`, leave `plots` out of the decorator too.
- A plot may only name columns that are in `columns`; an unknown one is refused before the run, with its
  name. `elapsed` stays reserved.

The layout runs at every check of the form, so the form can show "Writes: gate, X, Y" under the fields, and
once more when the run starts; the experiment must then emit exactly those columns. The record keeps what the
layout returned, so the CSV, the live plots and the export use the same columns.

It runs in the plugin's worker, like `check`, while the user types: keep it quick and open no file or
instrument. To test it without the app, see `testing.layout` in [Testing](testing.md).

## Draw several curves on one plot {#curves}

`Plot(x, [y1, y2])` draws several columns against `x`, with a legend: `Plot("gate", ["X", "Y"])` draws X and
Y against gate, and the user can hide a curve from the legend. `log_x=True` and `log_y=True` take the
absolute value of each axis. A plain pair `("gate", "R")` is a plot with one curve.

## Draw a family of curves {#families}

`Plot(x, y, by=column)` draws one curve of `y` against `x` for each value of the `by` column, named by that
value in the legend. The Pulse check experiment draws one current curve per bias value:

```python
--8<-- "packages/nanoapp-core/tests/plugins/pulse-check/pulse_check.py:declaration"
```

`Plot("gate", "current", by="bias")` is in the decorator here; a layout can return it as well. `by` cannot go
with a list of y columns and cannot name `x` or `y`.

A plot shows at most 200 curves. The rest are folded into one grey curve, **Others**{.ui} on screen and
`others (N)` in the exported image (N is how many values it holds), so no row is lost.

## Draw a map {#maps}

`Map(x, y, z)` draws the column `z` as coloured cells on a grid of `x` and `y`, for a 2D sweep. The three
columns must differ. The lock-in sweep returns two maps when it has an outer axis (see the layout above).

- A cell stays empty until its point arrives, in any order, a serpentine sweep included: the map fills as
  the run goes. A run can have several maps (R, X, Y, phase); the plot card shows each. Hovering a cell
  shows its x, y and z.
- `xs` and `ys` list the grid values in the order the axes show them. Without them the grid is built from
  the points as they arrive. Give them when the sweep is known: the empty cells are then drawn from the
  start. The app cannot tell cells yet to come from cells that do not exist.
- `scale` is `"linear"` (default), `"log"` for values spanning decades, or `"symmetric"` for signed values
  such as X, Y or a phase, so zero stays in the middle.
- `label` is text, or one text per language, for the colour bar.

## Put parameters in the run's name {#in-name}

`in_name=("vds",)` in the decorator adds those parameters to the name of the run's folder, so runs that
differ only in `vds` are told apart in the file manager. Each must be a parameter of the function (not a
`File`) and listed once.

## What the export writes {#export}

**Export as…**{.ui} on a run writes **Export as CSV**{.ui} or **Export as Feather**{.ui} with the columns the
layout returned, or **Export as PNG**{.ui}: one print-quality image per plot, family and map the run
declares. A map keeps the colour scale declared; the scale picked on screen is only a view and is not saved.

Next: [test it](testing.md) without the app.
