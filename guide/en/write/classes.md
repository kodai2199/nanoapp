# Experiments as classes

!!! abstract "At a glance"
    - `@experiment` on a class, written `class X(Experiment)`, declares exactly what the function form does: same manifest, same form, same run. Pick the one that reads better.
    - A function suits a handful of parameters. A class suits many: parameters and instruments are attributes in the order the form shows them, headings are objects, and `check`, `layout`, `plan` and `confirm` are methods.
    - `Heading(text, [members])` places parameters under a heading afterwards; `Line(a, b)` keeps fields on one line; `Params({...})` makes parameters in a loop; `Settings.under(heading)` places a block of fields that can serve two experiments.

## One declaration, two forms {#which}

Everything so far was a function: `run` first, then an argument per instrument and per parameter. The app, the form, the
checks, the run record and the queue never know which form a plugin used, because both make the same declaration. Choose
by length:

- **Function:** a few parameters, one screen of code. Nothing to learn beyond [Your first experiment](first-experiment.md).
- **Class:** a dozen parameters or more, several headings, fields that depend on each other, hooks that share helpers.
  The arguments become attributes, so the order of the form is the order of the class body.

The same experiment as a class:


```python
from nanoapp_sdk import Experiment, Param, Role, experiment, kinds, testing


@experiment(name="Offset", columns={"x": "V"})
class Offset(Experiment):
    gate: kinds.SourceMeter = Role()
    level: float = Param(0.5, unit="V")

    def measure(self, run):
        self.gate.set_voltage(self.level)
        run.emit(x=self.gate.measure_voltage())


print(testing.start(Offset, params={"level": 0.25}).wait().points)
```


- A parameter is `name: type = Param(...)`, as the argument was; an instrument is `name: kinds.X = Role()` (or
  `Roles(...)`, see [Roles](roles.md)). An annotation without `= Param(...)` or `= Role()` is refused at load.
- `measure(self, run)` is the body. `run` is still the second argument and still named `run`; it is the same object as
  in a function.
- In `measure`, `self.level` is the value and `self.gate` the live instrument. Values are read-only.
- The hooks are methods with the same names: `check(self)`, `layout(self)`, `plan(self)` and `confirm(self)`. In them
  `self` is the form, as the argument was, and `self.field("level")` names a field. A hook is written in the class or
  given to `@experiment(...)`, not both: the second is refused.
- A subclass starts with its base class's attributes, in order, and an override keeps its place.

A mistake raises `DeclarationError` when the file loads, naming the file, the line and the fix, as for a function.

## Headings, two ways {#headings}

A heading is an object. Both ways below work, in one class and together.

```python
from nanoapp_sdk import Experiment, Heading, Param, experiment

reference = Heading({"en": "Reference", "it": "Riferimento"})


@experiment(name="Two ways", columns={"x": "Hz"})
class TwoWays(Experiment):
    frequency: float = Param(137.0, unit="Hz", heading=reference)  # 1: on the parameter
    harmonic: int = Param(1, min=1, heading=reference)
    slope: int = Param(12, choices=(6, 12, 18, 24))
    time_constant: float = Param(0.1, unit="s")
    detection = Heading("Detection", [slope, time_constant])  # 2: a list, afterwards

    def measure(self, run):
        run.emit(x=self.frequency)
```

- With `heading=` the parameter says where it belongs. With a list the heading says what it holds; the parameters
  need nothing. Use the list when the heading is the point (the lock-in below), `heading=` when a parameter is made
  elsewhere, in a loop or a block.
- The heading sits in the form where its first parameter is.
- A parameter under two headings, or a list holding something that is not a parameter of the class, is refused at load.
- A function takes the same `Heading` object through `heading=`, but has no list.

**`Line(a, b, c)`** goes in a heading's members and keeps those fields on one line, however the card is laid out;
without it, fields fill the lines in declared order. It starts a new line after them. A field cannot be in two lines,
and `Line` outside a heading's members is refused.

```python
from nanoapp_sdk import Experiment, Heading, Line, Param, experiment


@experiment(name="Gate sweep", columns={"vg": "V"})
class GateSweep(Experiment):
    start: float = Param(-20.0, unit="V")
    stop: float = Param(20.0, unit="V")
    step: float = Param(0.1, unit="V", min=0.001)
    sweep = Heading("Gate sweep", [Line(start, stop, step)])

    def measure(self, run):
        for vg in run.sweep(self.start, self.stop, self.step):
            run.emit(vg=vg)
```

`python -m nanoapp_sdk check` prints a warning, and does not fail, for a heading of more than 8 fields ("split «Reference»
into smaller headings") and for a label used twice under one heading (give each field a label that reads on its own).
How the headings are laid out in the form is in [The form](form.md#layout).

## Fields made in a loop {#loop}

`Params({...})` as a class attribute puts every entry of a dictionary in the form, in the dictionary's order, the key
being the parameter's name. Build the dictionary with a comprehension, or with a helper function when it needs a loop.

```python
from nanoapp_sdk import Experiment, Heading, Param, Params, experiment

readings = Heading({"en": "Read", "it": "Leggi"})


@experiment(name="Many inputs", columns={"n": ""})
class ManyInputs(Experiment):
    inputs = Params(
        {
            f"in{i}": Param(False, label={"en": f"Input {i}", "it": f"Ingresso {i}"}, heading=readings)
            for i in range(1, 5)
        }
    )

    def measure(self, run):
        run.emit(n=sum(self.inputs.values()))  # self.in1 ... self.in4, and self.inputs["in3"]
```

Every key must be a Python name that no other parameter uses; a clash is refused at load, naming both places. The loop
runs when the file is read and its result goes into the manifest, so it must give the same result every time: no files,
clock, environment or randomness. `check` rebuilds the declaration and tells you when the manifest differs.

A heading inside the comprehension must come from outside the class body (here `readings`): a comprehension in a class
body cannot read the class's own names.

## A block of fields {#block}

A `Settings` class, the class that [a role's settings](roles.md) use, also places its fields in an experiment:
`Reference.under(heading)` puts them under one heading, and `self.reference.frequency` reads them.

```python
from nanoapp_sdk import Experiment, Param, Settings, experiment


class Reference(Settings):
    frequency: float = Param(137.0, unit="Hz", min=0.001)
    harmonic: int = Param(1, min=1)


@experiment(name="Two references", columns={"f": "Hz"})
class TwoReferences(Experiment):
    reference = Reference.under("Reference")
    second = Reference.under("Second reference", prefix="b")

    def measure(self, run):
        run.emit(f=self.reference.frequency + self.second.frequency)
```

The fields keep their own names (`frequency`), which must be unique in the experiment. A block used twice takes
`prefix="b"`, which names the fields `b_frequency` and `b_harmonic` in the manifest and in `params=`; in the code they
are still `self.second.frequency`. `when=` between the fields of a block works as in a role's settings. A heading
object can be passed instead of text, to make the block start folded.

## Worked example: the lock-in {#lockin}

`plugins/lock-in/lock_in/form.py` is one experiment with about thirty parameters, seven roles and four hooks. Its
settings are classes with inheritance, one per kind of source, and a source's `Settings` says how it is used:

```python
from nanoapp_sdk import Experiment, Heading, Line, Param, Role, Settings, experiment, kinds

SWEPT = ("use", ["inner", "outer"])


class Source(Settings):
    use: str = Param("fixed", choices=("fixed", "inner", "outer"))
    value: float = Param(0.0, unit="V", when=("use", "fixed"))
    start: float = Param(0.0, unit="V", when=SWEPT)
    stop: float = Param(1.0, unit="V", when=SWEPT)
    points: int = Param(11, min=2, max=100_000, when=SWEPT)


class SineSource(Source):
    value: float = Param(0.1, unit="V", min=0.004, max=5.0, when=("use", "fixed"))
```

`SineSource` overrides one field and keeps the rest, in place. The experiment itself has the roles, then the
parameters, then the headings that collect them, then the hooks:

```python
def problems(form):
    ...  # the real one is in lock_in/checks.py


@experiment(name="Lock-in measurement", columns={"x": "V"})
class LockinMeasurement(Experiment):
    sine: kinds.SourceMeter | None = Role(each=SineSource)

    sequence: str = Param("single", choices=("single", "sweep", "map"))
    wait: float = Param(1.0, unit="s", min=0.0, step=0.1)
    input: str = Param("A-B", choices=("A", "A-B", "I 1M", "I 100M"))
    time_constant: float = Param(0.1, unit="s", choices=(0.01, 0.1, 1.0))
    slope: int = Param(12, unit="dB/oct", choices=(6, 12, 18, 24))
    frequency_use: str = Param("fixed", choices=("fixed", "inner", "outer"))
    frequency: float = Param(137.0, unit="Hz", when=("frequency_use", "fixed"))
    freq_start: float = Param(10.0, unit="Hz", when=("frequency_use", ["inner", "outer"]))
    freq_stop: float = Param(1000.0, unit="Hz", when=("frequency_use", ["inner", "outer"]))
    freq_points: int = Param(21, min=2, when=("frequency_use", ["inner", "outer"]))
    harmonic: int = Param(1, min=1, max=19999)

    steps = Heading("Sequence", [sequence, wait])
    detection = Heading("Detection", [input, time_constant, slope])
    reference = Heading(
        "Reference",
        [frequency_use, frequency, Line(freq_start, freq_stop, freq_points), harmonic],
    )

    def check(self):
        return problems(self)

    def measure(self, run):
        run.emit(x=self.sine.measure_voltage() if self.sine else 0.0)
```

- **Reference** and **Detection** are two headings, not one, so that each stays under the eight fields `check`
  allows. The three fields that appear only when the frequency is swept share one line.
- Every hook is one line that hands `self` to a function in another file. The class stays a declaration, and the
  logic is tested without it.
- The labels, the texts in two languages and the longer help are left out here; the real file has them.

## Worked example: fet-sweeps {#fet-sweeps}

`plugins/fet-sweeps/fet_sweeps.py` declares its three experiments as classes. The transfer curve shows a drawing, a
`Line` and a `plan`:

```python
from nanoapp_sdk import Experiment, Heading, Line, Param, Path, Role, experiment, kinds


def sweep_drawing(form):
    return [Path([form.vg_start, form.vg_stop]), Path([form.vg_stop, form.vg_start], dashed=True)]


@experiment(name="Transfer curve", columns={"vg": "V", "ids": "A"}, in_name=("vds",))
class TransferCurve(Experiment):
    gate: kinds.SourceMeter = Role()
    drain: kinds.SourceMeter = Role()
    vds: float = Param(0.1, unit="V", min=-40, max=40, label="Drain voltage V_ds")
    settle: float = Param(0.02, unit="s", min=0, label="Settling time")
    sweep_back: bool = Param(False)
    cycles: int = Param(1, min=1, max=50, when=("sweep_back", True))
    vg_start: float = Param(-20, unit="V", label="Gate from")
    vg_stop: float = Param(20, unit="V", label="Gate to")
    step: float = Param(0.1, unit="V", min=0.001, label="Gate step")

    drain_heading = Heading("Drain", [vds])
    timing = Heading("Timing", [settle])
    direction = Heading("Direction", [sweep_back, cycles], drawing=sweep_drawing)
    gate_sweep = Heading("Gate sweep", [Line(vg_start, vg_stop, step)])

    def plan(self):
        return {"gate": [self.vg_start, self.vg_stop]}

    def measure(self, run):
        for vg in run.sweep(self.vg_start, self.vg_stop, self.step):
            self.gate.set_voltage(vg)
            run.emit(vg=vg, ids=self.drain.measure_current())
```

The headings are in the order that packs the card: **Drain**, **Direction** and **Timing** are short, so they sit in
pairs; the three-field **Gate sweep** is on one line, so it takes the whole row and goes last. The real file's
`sweep_drawing` thins the levels to the drawing's limit; see [A drawing](form.md#drawings).

## Analyses as classes {#analyses}

An analysis has the same class form. The base is `Analysis`, there are no instruments, and the body is
`analyse(self, run, source=Input(...))`: what the analysis reads stays an argument with `Input` (one run) or `Inputs`
(a list) as its default, and is not put on `self`.

```python
from nanoapp_sdk import Analysis, Input, analysis, testing


@analysis(name="Peak", columns={"peak": "A"})
class Peak(Analysis):
    def analyse(self, run, source=Input(ids="A")):
        run.emit(peak=max(source["ids"]))


print(testing.start(Peak, runs=[{"columns": {"ids": [1.0, 3.0]}}]).wait().points)
```

Parameters, headings, `check` and `layout` work as for an experiment; see [Writing an analysis](analysis.md).
