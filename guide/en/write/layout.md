# Columns and plots from the parameters

!!! abstract "At a glance"
    When the columns depend on what the user chose, give the experiment a `layout(form)` function instead of
    `columns=` and `plots=` in the decorator. It returns `Layout(columns, plots)`, so the columns and the plots
    follow what the user answered. The plots and their options are in [Plots](plots.md).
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

## Draw the plots {#plots}

`Plot`, `Map`, families, two axes, ranges, colours and the rest are in [Plots, option by option](plots.md). A layout
can return any of them; [Plots that follow a form answer](plots.md#follow) shows one that does.

## Put parameters in the run's name {#in-name}

`in_name=("vds",)` in the decorator adds those parameters to the name of the run's folder, so runs that
differ only in `vds` are told apart in the file manager. Each must be a parameter of the function (not a
`File`) and listed once.

## What the export writes {#export}

**Export as…**{.ui} on a run writes **Export as CSV**{.ui} or **Export as Feather**{.ui} with the columns the
layout returned, or **Export as PNG**{.ui}: one print-quality image per plot, family and map the run
declares. A map keeps the colour scale declared; the scale picked on screen is only a view and is not saved.

Next: [test it](testing.md) without the app.
