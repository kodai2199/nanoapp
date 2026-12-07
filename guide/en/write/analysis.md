# Writing an analysis

An analysis is an experiment that reads finished runs instead of instruments. It has the same form, it emits rows
and declares plots the same way, and what it leaves behind is a run: you open, export, rename and search it like any run.
Read [Your first experiment](first-experiment.md) first; this page only says what differs.

To use an analysis, see [Comparing and analysing runs](../use/analyse.md).

## The smallest analysis {#smallest}

This one reads the largest currents of each run it is given and emits one row for each run. It is a whole file; put it
in a plugin folder as you did for the IV curve.

```python
from nanoapp_sdk import Param, Plot, Runs, analysis, testing


@analysis(
    name="Peak current",
    columns={"run": "", "vds": "V", "peak": "A"},
    plots=[Plot("vds", "peak")],
)
def peak(
    run,
    runs=Runs(vg="V", ids="A", vds=("V", None), min=1),
    top: int = Param(1, min=1, label="Readings averaged"),
):
    for r in runs:
        largest = sorted(abs(i) for i in r["ids"])[-top:]
        vds = r.value("vds")
        run.emit(
            run=r.name,
            vds=vds if vds is not None else float("nan"),
            peak=sum(largest) / len(largest),
        )
```

What differs from an experiment:

- `@analysis` instead of `@experiment`. `name`, `columns`, `plots`, `in_name`, `check` and `layout` mean the same. `columns` are
  the columns of the result.
- The first argument is `run`, as ever. It emits rows, writes the log and reports progress. Every call is a checkpoint,
  so **Stop**{.ui} works.
- Exactly one other argument has a `Runs(...)` default. It is the runs the user chose. Its name is yours.
- Every other argument is a `Param`, as in an experiment. An instrument argument is refused: an analysis touches
  no instrument.

Add the file to `entries` in `pyproject.toml` and run `python -m nanoapp_sdk sync`, as for an experiment.

## The input columns {#columns}

```python
runs = Runs(vg="V", ids="A", vds=("V", None), min=1, max=None)
```

`Runs` lists the columns you read. Each keyword is the name you read it by, and its value is the unit it must measure:
`"V"`, `"A"`, or `""` for a column without a unit. `("V", None)` makes the column optional: a run may lack it. `min` and
`max` bound how many runs the user may pick; `max=None` means no upper bound.

The unit, not the name, decides which analyses the app offers for a selection: **Analyse…**{.ui} lists only those whose
columns exist, in the right unit, in every selected run. So your column names need not match the experiment's.
They only help the app pre-pick a column in the form:

1. the run's column with the exact name,
2. else the same name ignoring case (`VG`),
3. else the same name without underscores (`v_g`),
4. else the column the user chose last time for this analysis,
5. else the first column with the right unit.

Units are compared after prefixes are resolved: a column in `mA` fits `"A"`. The user can change every pick in the form. To
be picked without a question, name your columns as the plugins of this repository do: `vg`, `vds`, `ids`, `ig`.

What reaches the function is in SI units, whatever the run's own prefix, as lists of floats. A gap in the data is `nan`.

## One run {#input-run}

Each `r` in `runs` is an `InputRun`:

| Name | What it is |
|---|---|
| `r["vg"]` | The column, as a list of floats. A column you did not declare is an error that lists the columns you have. |
| `r.has("vds")` | Whether an optional column came. |
| `r.name`, `r.id`, `r.sample` | The run's name, its number, and its sample (or `None`). |
| `r.parameters` | The run's parameters, name to value. |
| `r.units` | The unit of each column of the analysis. |
| `r.value("vds")` | The one value of a quantity: the column when all its values are equal, else the run's parameter of that name, else `None`. |
| `len(r)` | The number of points. |
| `r.segments("vg")` | The sweeps of the run: see below. |

`r.value` is why `vds` is optional above: a transfer curve holds Vds constant, as a column or as a parameter, and either is found.

## Sweeps there and back {#segments}

`r.segments("vg")` cuts a run where the swept column turns round. It returns a list of `Segment`:

- `seg.direction` is `"forward"` while the column rises and `"backward"` while it falls.
- `seg.cycle` counts the forward segments from 1; a backward segment has the cycle of the forward one before it.
- `seg["vg"]` and `seg["ids"]` are that stretch of any column. `seg.start` and `seg.stop` are its indices in the run (`stop`
  excluded), `len(seg)` its length and `seg.has(...)` as `r.has`.

A step smaller than a billionth of the column's range is not a step, so a repeated point at a turn does not make a segment.
A run that goes one way gives one segment, forward. The turn point belongs to the segment that ends there. A gap
(`nan`) turns nothing. This is how the transconductance of the FET analyses is read, sweep by sweep:

```python
--8<-- "plugins/fet-analyses/fet_analyses.py:segments"
```

## Fields remembered by sample {#sample}

A parameter whose value is a property of the sample, not of the analysis, is written with `remember="sample"`:

```python
length: float | None = Param(None, unit="m", label="Channel length", remember="sample")
```

The app keeps the value for each user and sample, and fills the field the next time the same sample is chosen; it saves what
the user typed when **Start**{.ui} is pressed. The name of the field is its identity: two analyses that name a field the same
share its value. A default of `None` makes the field optional (annotate it `float | None`); with no default the form does not start
until it is filled.

Three fields are ready made in `nanoapp_sdk.device`: `device.channel_length()` (metres), `device.channel_width()` (metres) and
`device.oxide_capacitance()` (F/m²). Each is a `Param` with its unit, its label in English and Italian and
`remember="sample"`, under a **Device** heading. The argument must have the name of the field: `channel_length`, `channel_width`
or `oxide_capacitance`; any other name is refused. Our threshold analysis declares them like this:

```python
--8<-- "plugins/fet-analyses/fet_analyses.py:declaration"
```

If the runs come from several samples, these fields have one value for each sample. The function is called once for each set of
input runs whose sample fields have the same values, with those values as its arguments, and all the calls' rows, plots and log
go into the one result. With one sample, the usual case, it is called once. If a set has fewer runs than `Runs(min=...)` or more than
`Runs(max=...)`, the analysis fails before any call, and the message names the sample. You write nothing for this: write the
function for one set of runs.

Another property, such as a film thickness, is your own `Param(None, unit="m", remember="sample")`.

## Rows and plots {#rows}

Emit rows as in an experiment: `run.emit(**row)` with exactly the declared columns. A whole small analysis, the gate leakage, as it
is in `fet-analyses`:

```python
--8<-- "plugins/fet-analyses/fet_analyses.py:leakage"
```

When something is left out, say so with `run.log(...)`, so the user can see why a number is missing.

`plots` are those of an experiment: `("x", "y")` pairs, `Plot(..., log_y=True)`, `Plot(..., by="run")` for one curve for each value
of a column. One more option suits a sweep: `Plot("vg", "gm", by="run", directions=True)` draws each curve cut where `vg` turns round,
the forward part solid and the backward part dashed, each cycle in a shade of the curve's colour. It works the same in an experiment, while it runs.

## Test it {#test}

`testing.run(analysis, runs=[...])` runs it with no app. Each item of `runs` is a dict with the `columns` as lists of numbers and, if
you need them, `name`, `parameters` and `sample`; or it is the result of an earlier `testing.run` of an experiment, whose points become the columns.

```python
result = testing.run(
    peak,
    runs=[
        {
            "name": "S12",
            "columns": {"vg": [0.0, 1.0, 2.0], "ids": [1e-9, 3e-6, 2e-6]},
            "parameters": {"vds": 0.1},
        }
    ],
)
assert result.state == "done"
assert result.points == [{"run": "S12", "vds": 0.1, "peak": 3e-06}]
```

The result is the same object as for an experiment: `points` are the rows. The tests of `fet-analyses` feed the
analyses with runs made by the transfer-curve experiment itself, on the simulated transistor:

```python
--8<-- "plugins/fet-analyses/test_fet_analyses.py:feed"
```

and check the numbers against what the model was given:

```python
--8<-- "plugins/fet-analyses/test_fet_analyses.py:test"
```

To try an analysis on runs stored on disk, with no test:

```sh
uv run python -m nanoapp_sdk run --runs path/to/run-1 path/to/run-2
```

Each folder must hold `run.json` and `points.csv` (the CSV that **Export as CSV**{.ui} writes into a run's `exports` folder:
copy it next to `run.json`). The command reads the columns the analysis names, by name, and prints the rows. `--set NAME=VALUE`
changes a parameter, as for an experiment. The SDK reads no other format; the Parquet table the app stores
needs the app: from a checkout, `python -m nanoapp_core analyse` reads it.

## The example: fet-analyses {#fet}

`plugins/fet-analyses/` in the repository has four analyses for field-effect transistors: **Threshold voltage**, **Transconductance and
mobility**, **Output resistance** and **Gate leakage**. Read it as the worked example.

- `fet_methods.py` holds the numbers, as plain functions on numpy arrays, with no SDK in them, so they are tested alone.
- `fet_analyses.py` holds the four declarations, thin: each reads `r["vg"]` and `r["ids"]` into arrays, calls a method and emits.
  The excerpts above are from it.
- `test_fet_analyses.py` runs them on a simulated transistor, `nanoapp_sdk._simfet.FetModel`, whose true values are known,
  and compares: the threshold within 0.1 V, the subthreshold swing and the mobility within 10 %.

The transfer-curve experiment of the repository suggests the three analyses that read its runs, with
`@experiment(analyses=("Threshold voltage", "Transconductance and mobility", "Gate leakage"))`: the names are those of the
analyses, and the app lists them first under **Suggested**{.ui}.

## Try it in the app {#app}

Add the plugin as in [Your first experiment](first-experiment.md#sync-run) (the **Plugins**{.ui} section of **Settings**{.ui}, **Add from a folder…**{.ui}).
Make a run of an experiment that records the columns you read, select it on the **Runs**{.ui} screen and press <kbd>Shift A</kbd>.
