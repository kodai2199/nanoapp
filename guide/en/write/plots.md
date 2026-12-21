# Plots, option by option

!!! abstract "At a glance"
    A plot is `Plot(x, y, ...)`, a map is `Map(x, y, z, ...)`. Give them in `@experiment(plots=[...])`, or return
    them from a [`layout(form)`](layout.md). A plain pair `("gate", "R")` is a plot with no option. Every option is
    keyword only. A plot may only name columns the experiment declares; a wrong option is refused when the file
    loads, with its name and value. Signatures: [API reference](api.md).

## One plot with most options {#example}

The pulses run draws the pulsed voltage and the drain current on two y axes, one curve for each repeat, over the last
300 points:

```python
--8<-- "plugins/pulses/pulses/plots.py:plots"
```

`LAST` is 300 and `_t(en, it)` makes `{"en": en, "it": it}`, a text in two languages; both are defined at the top of that file.

The same options are on screen as switches and legends: [A run](../use/run.md#curves).

## Which columns {#columns}

| Option | What it does |
|---|---|
| `y` | A column, or a list of distinct columns: `Plot("gate", ["X", "Y"])` draws several curves with a legend. The user can hide a curve. |
| `by` | A column: one curve of `y` for each value of it, a family. It cannot go with a list `y`, and it is neither `x` nor `y`. |
| `y2` | A column, or a list, drawn on a right axis. It is not `x`, `y`, `by` or `leg`. |
| `leg` | A column whose value is `"up"` or `"back"` for each point. The plot card then offers **Up**{.ui} and **Back**{.ui}, and every plot that names the column draws the chosen leg only. A run with no value in it shows no choice. |
| `directions=True` | One curve for each sweep direction, drawn apart. |

## Draw several curves on one plot {#curves}

`Plot(x, [y1, y2])` draws several columns against `x`: `Plot("gate", ["X", "Y"])` draws X and Y against gate. A plain
pair `("gate", "R")` is a plot with one curve. For curves of very different size, put some on a right axis with `y2`.

![Two curves on a logarithmic axis, legend on the right](../assets/pictures/run-curves.png)

## Draw a family of curves {#families}

`Plot(x, y, by=column)` draws one curve of `y` against `x` for each value of the `by` column, named by that value in the
legend. The Pulse check experiment draws one current curve per bias value:

```python
--8<-- "packages/nanoapp-core/tests/plugins/pulse-check/pulse_check.py:declaration"
```

A plot shows at most 200 curves. The rest are folded into one grey curve, **Others**{.ui} on screen and `others (N)` in
the exported image (N is how many values it holds), so no row is lost.

![An output characteristic: one curve for each gate voltage](../assets/pictures/run-family.png)

## Axes {#axes}

| Option | What it does |
|---|---|
| `log_x`, `log_y` | `True` draws that axis as the log of the absolute value. The column must hold numbers: text or `True`/`False` there fails the run. `log_y` also applies to `y2`. |
| `x_range`, `y_range`, `y2_range` | `(low, high)`: the axis holds that range. Two finite numbers, low below high, and above 0 on a log axis. The plot then has **Fit to data**{.ui}. |
| `title` | The plot's title. |
| `x_title`, `y_title`, `y2_title` | The axis titles. `y2_title` and `y2_range` need `y2`. |

A title is text, or one text per language with `"en"` always present: `title={"en": "Gate sweep", "it": "Sweep di
gate"}`. See [Labels in languages](languages.md).

## Looks {#looks}

| Option | What it does |
|---|---|
| `style` | `"line"` (default), `"points"` or `"both"`. |
| `colors` | `{column: name}`, with a name from `blue`, `green`, `red`, `orange`, `purple`, `grey`. The column must be one the plot draws. |
| `lines` | Thin dashed reference lines: `Ref(y=0)` or `Ref(x=1.5, label="V_th")`. A `Ref` has exactly one of `x` and `y`, a finite number; `label` is text or one text per language. |

## Switches {#switches}

| Option | What it does |
|---|---|
| `last` | A whole number of 2 or more. The plot has **Last points**{.ui} with that number: on, it draws only that many last points and slides along. |
| `start` | The switches that start on: `start={"log_y": True, "last": True}`. Keys: `log_x`, `log_y`, `last` (needs `last=`) and `fit` (needs a range). Any other key is refused. |

## Draw a map {#maps}

`Map(x, y, z)` draws the column `z` as coloured cells on a grid of `x` and `y`, for a 2D sweep. The three columns must
differ. The lock-in sweep returns two maps when it has an outer axis (see [the layout](layout.md#layout)).

- A cell stays empty until its point arrives, in any order, a serpentine sweep included. A run can have several maps
  (R, X, Y, phase); the plot card shows each. Hovering a cell shows its x, y and z.
- `xs` and `ys` list the grid values, strictly increasing (no repeats; a downward sweep is drawn on an increasing axis: `sorted(set(values))`). Without them the grid is built from the points as
  they arrive. Give them when the sweep is known: the empty cells are then drawn from the start. The app cannot tell
  cells yet to come from cells that do not exist.
- `scale` is `"linear"` (default), `"log"` for values spanning decades, or `"symmetric"` for signed values such as X, Y
  or a phase, so zero stays in the middle.
- `label` is text, or one text per language, for the colour bar.
- `leg` works as for `Plot`: the map draws the chosen leg only.

![A map filling in, colour bar on the right](../assets/pictures/run-map.png)

## Plots that follow a form answer {#follow}

Plots are fixed in the decorator. When they depend on what the user chose, return them from `layout(form)`. The pulses
plots name the voltage that is pulsed, the gate or the drain, and a title follows it:

```python
--8<-- "plugins/pulses/pulses/plots.py:layout"
```

`form.pulsed` is the answer to the **Pulsed channel** field. Change the answer and the plots, their titles and the
columns they draw change at once, before the run. More on the hook, columns included: [Columns and plots from the
parameters](layout.md).

Next: [test it](testing.md) without the app.
