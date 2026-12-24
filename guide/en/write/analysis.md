# Writing an analysis

!!! abstract "At a glance"
    An analysis is an experiment that reads finished runs instead of instruments. It has the same form, emits
    rows and declares plots the same way, and leaves a run behind. `@analysis` replaces `@experiment`, and one
    argument defaults to `Inputs(...)`: the runs the user picked. Signatures: [API reference](api.md).

Read [Your first experiment](first-experiment.md) first; this page only covers what differs. To use an
analysis, see [Comparing and analysing runs](../use/analyse.md).

```mermaid
flowchart LR
  A["Input runs"] --> B["Analysis"]:::plugin
  B --> C["New run"]:::made
  classDef plugin fill:#8b3fd926,stroke:#8b3fd9
  classDef made fill:#2563eb,stroke:#2563eb,color:#ffffff,font-weight:600
```

The runs the user picked go in as columns; the rows the analysis emits make a new run, which opens, exports,
renames and searches like any other.

## Write the smallest analysis {#smallest}

In **Settings**{.ui}, **Plugins**{.ui}, press **New plugin…**{.ui}, choose **Peak current**, type `My peaks` and press
**Create**{.ui}. It reads the voltage and the current of one or more IV curves and gives the largest current of
each. `peak_current.py`, whole:

```python
--8<-- "packages/nanoapp-core/src/nanoapp_core/examples/peak-current/peak_current.py"
```

- `@analysis` replaces `@experiment`. `name`, `columns`, `plots`, `in_name`, `check` and `layout` mean the
  same; `columns` are the columns of the result.
- `run` is the first argument, as ever: it emits rows, writes the log and reports progress. Every call is a
  checkpoint, so **Stop**{.ui} works.
- Exactly one other argument defaults to `Inputs(...)` (or `Input(...)`); its name is yours. Every other argument is a `Param`.
  An instrument argument is refused: an analysis touches no instrument.

In the app it is listed once it is **Ready**{.ui}; [try it](#app) on saved IV curves. In a terminal, this
makes the same plugin and prints its folder (skip it if you made it in the app):

```sh
nanoapp new peak-current "My peaks"
```

After a change to the declaration, run `uv run python -m nanoapp_sdk sync` in the plugin folder, as for an
experiment.

## Declare the input columns {#columns}

```python
from nanoapp_sdk import Inputs

runs = Inputs(vg="V", ids="A", vds=("V", None), min=1, max=None)
```

Each keyword is the name the column is read by; its value is the unit it must measure: `"V"`, `"A"`, or `""`
for none. `("V", None)` makes the column optional. `min` and `max` bound how many runs the user may pick;
`max=None` means no upper bound.

An analysis that reads exactly one run writes `Input(vg="V", ids="A")` instead: the same columns, and the
argument is that run, an `InputRun`, not a list. Two runs given are refused.


```python
from nanoapp_sdk import Input, analysis


@analysis(name="Peak of one run", columns={"peak": "A"})
def one_peak(run, source=Input(ids="A")):
    run.emit(peak=max(source["ids"]))
```


An analysis can also be written as a class, `class Peak(Analysis)`, with `analyse(self, run, source=Input(...))`; the
argument stays an argument, and is not put on `self`. See [Experiments as classes](classes.md#analyses).

The unit, not the name, decides which analyses the app offers: **Analyse…**{.ui} lists those whose columns
exist, in the right unit, in every selected run. Names only pre-pick a column in the form, first match wins:

1. the exact name;
2. the same name ignoring case (`VG`);
3. the same name without underscores (`v_g`);
4. the column the user chose last time for this analysis;
5. the first column with the right unit.

Units are compared after prefixes are resolved: a column in `mA` fits `"A"`. The user can change every pick.
To be picked without a question, name the columns as this repository's plugins do: `vg`, `vds`, `ids`, `ig`.

The function receives SI units, whatever the run's prefix, as lists of floats. A gap in the data is `nan`.

## Read one run {#input-run}

Each `r` in `runs` is an `InputRun` (`from nanoapp_sdk import InputRun`):

| Name | What it is |
|---|---|
| `r["vg"]` | The column, as a list of floats. An undeclared column is an error that lists the declared ones. |
| `r.has("vds")` | Whether an optional column came. |
| `r.name`, `r.id`, `r.sample` | The run's name, number and sample (or `None`). |
| `r.parameters` | The run's parameters, name to value. |
| `r.units` | The unit of each column of the analysis. |
| `r.value("vds")` | The one value of a quantity: the column if all its values are equal, else the run's parameter of that name, else `None`. |
| `len(r)` | The number of points. |
| `r.segments("vg")` | The sweeps of the run: see below. |

`r.value` is why `vds` is optional above: a transfer curve holds Vds constant, as a column or as a parameter,
and either is found.

## Cut a run into sweeps {#segments}

`r.segments("vg")` cuts a run where the swept column turns round and returns a list of `Segment`:

- `seg.direction` is `"forward"` while the column rises, `"backward"` while it falls.
- `seg.cycle` counts forward segments from 1; a backward segment has the cycle of the forward one before it.
- `seg["vg"]` and `seg["ids"]` are that stretch of any column. `seg.start` and `seg.stop` are its indices in
  the run (`stop` excluded), `len(seg)` its length, `seg.has(...)` as `r.has`.

??? note "Details: where a turn counts"
    A step smaller than a billionth of the column's range is not a step, so a repeated point at a turn makes no
    segment. A run that goes one way gives one forward segment. The turn point belongs to the segment that
    ends there. A gap (`nan`) turns nothing.

This is how the FET analyses read the transconductance, sweep by sweep:

```python
--8<-- "plugins/fet-analyses/fet_analyses.py:segments"
```

## Remember a field per sample {#sample}

A parameter that is a property of the sample, not of the analysis, takes `remember="sample"`:

```python
from nanoapp_sdk import Param

length: float | None = Param(None, unit="m", label="Channel length", remember="sample")
```

In an analysis the app keeps the value per user and sample, fills the field when the same sample is chosen
again, and saves what was typed when **Start**{.ui} is pressed. The field's name and unit are its identity:
two analyses with a field of the same name and unit share its value, and a number is never read in another unit. A default of `None` makes the field optional
(annotate it `float | None`); with no default the form does not start until it is filled. An experiment's
`Param` accepts `remember="sample"` too, but only the analysis form fills it in today.

`nanoapp_sdk.device` has three ready-made fields: `device.channel_length()` (m), `device.channel_width()` (m)
and `device.oxide_capacitance()` (F/m²). Each is a `Param` with its unit, English and Italian labels and
`remember="sample"`, under a **Device** heading. The argument must be named after the field
(`channel_length`, `channel_width` or `oxide_capacitance`); any other name is refused. The threshold analysis
declares them like this:

```python
--8<-- "plugins/fet-analyses/fet_analyses.py:declaration"
```

Another property, such as a film thickness, is your own `Param(None, unit="m", remember="sample")`.

??? note "Details: runs from several samples"
    The function is called once per set of input runs whose sample fields have the same values, with those
    values as arguments; rows, plots and log of all calls go into the one result. With one sample, the usual
    case, it is called once. If a set has fewer runs than `Inputs(min=...)` or more than `Inputs(max=...)`, the
    analysis fails before any call and the message names the sample. Write the function for one set of runs.

## Emit rows and plots {#rows}

Emit rows as in an experiment: `run.emit(**row)` with exactly the declared columns. The gate leakage, a whole
small analysis from `fet-analyses`:

```python
--8<-- "plugins/fet-analyses/fet_analyses.py:leakage"
```

When something is left out, say so with `run.log(...)`, so the user sees why a number is missing.

`plots` are those of an experiment: `("x", "y")` pairs, `Plot(..., log_y=True)`, `Plot(..., by="run")` for one
curve per value of a column. For sweeps there is one more option: `Plot("vg", "gm", by="run",
directions=True)` cuts each curve where `vg` turns round, the forward part solid and the backward part
dashed, each cycle in a shade of the curve's colour. It works in an experiment too, while it runs.

## Test an analysis {#test}

`testing.start(analysis, runs=[...]).wait()` runs it with no app. Each item of `runs` is a dict with `columns` as lists
of numbers and, if needed, `name`, `parameters` and `sample`; or the result (`.wait()`) of an earlier run of an
experiment, whose points become the columns.

```python
from nanoapp_sdk import testing

result = testing.start(
    peak_current,
    runs=[{"name": "S12", "columns": {"v": [0.0, 0.5, 1.0], "i": [1e-9, 3e-6, 2e-6]}}],
).wait()
assert result.state == "done"
assert result.points == [{"run": "S12", "v": 0.5, "peak": 3e-06}]
```

The result is the same object as for an experiment; `points` are the rows. The tests of `fet-analyses` feed the
analyses with runs made by the transfer curve of `fet-sweeps` on the simulated transistor:

```python
--8<-- "plugins/fet-analyses/test_fet_analyses.py:feed"
```

and check the numbers against what the model was given:

```python
--8<-- "plugins/fet-analyses/test_fet_analyses.py:test"
```

## Read the worked example: fet-analyses {#fet}

`plugins/fet-analyses/` in the repository has four analyses for field-effect transistors: **Threshold
voltage**, **Transconductance and mobility**, **Output resistance** and **Gate leakage**.

- `fet_methods.py` holds the numbers as plain functions on numpy arrays, with no SDK in them, so they are
  tested alone.
- `fet_analyses.py` holds the four declarations, thin: each reads `r["vg"]` and `r["ids"]` into arrays, calls
  a method and emits. The excerpts above come from it.
- `test_fet_analyses.py` runs them on the simulated transistor, whose true values are known: threshold within
  0.1 V, subthreshold swing and mobility within 10 %.

An experiment can suggest analyses by id: `"<plugin>:<name>"`, where `<name>` is the analysis's function name
(just `"<name>"` for one in the same plugin). The transfer curve of `fet-sweeps` declares
`@experiment(analyses=("fet-analyses:threshold_voltage", ...))`, and the app lists them first, under
**Suggested**{.ui}. `sync` and `check` refuse a name this plugin does not declare, and two analyses of one plugin
with the same function name. A suggestion of a plugin that is not installed, or that has no such analysis, is
skipped: the experiment still works, and `python -m nanoapp_core plugins` prints a note naming it.

## Try it in the app {#app}

Select one or more IV curves on the **Runs**{.ui} screen and press <kbd>Shift A</kbd>: the list offers the
analyses whose columns those runs have. A plugin made while the app is open is read at once; after an edit,
close NanoApp and open it again.

From a terminal, go to the folder of **My peaks** and save this as `diode.toml`:

```toml title="diode.toml"
[instruments.meter]
plugin = "sim-source-meter"
address = "SIM::1"
limits = { max_voltage = 5, current_limit = 0.01 }

[roles]
smu = "meter:c"
```

Save a run with `--data` (any folder), list the runs, and give the analysis the run's folder. `nanoapp run`
prints it after `run folder:`, relative to where you typed it; type it in place of `RUN_FOLDER`:

```sh
nanoapp run diode-test --instruments diode.toml --data ../trial-data --user ada --project Diodes --set points=5
nanoapp runs --data ../trial-data
nanoapp analyse my-peaks RUN_FOLDER
```

The rows of the analysis are printed and saved as a new run. `--set NAME=VALUE` changes a parameter, as for
an experiment.
