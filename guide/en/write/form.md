# The form

!!! abstract "At a glance"
    The form is drawn from the `Param` declarations; no window code. `heading` sorts fields under headings,
    `when` shows a field only when it matters, `choice_labels` names the choices, a `File` parameter takes a
    file. A list of choices is a multi-select, `step=` gives arrows, `slider=` a slider, a `bool` a switch, and
    `Heading(drawing=...)` a small drawing beside a heading. Two optional functions, `check` and `confirm`, validate fields against each other and summarise the
    run before it starts. Signatures: [API reference](api.md).

## Put fields under headings {#headings}

Give each `Param` a `heading` and the form puts the fields under a heading, in the order written. The lock-in
sweep has a **Reference** heading and a **Timing** heading:

```python
--8<-- "packages/nanoapp-core/tests/plugins/lockin-sweep/lockin_sweep.py:declaration"
```

`heading="Reference"` is a plain heading: text, or one text per language. A heading written as text starts
open. `Heading(text, folded=True)` starts it folded, as a heading with **Show more**{.ui} (**Show less**{.ui}
once open). Use it for settings most users leave alone.

```python
--8<-- "packages/nanoapp-sdk/tests/test_heading_folded.py:folded"
```

Every field naming the same heading must agree on `folded`; otherwise the file is refused at load. `Heading`
works on a role's settings and on a `File` too.

## Show a field only when it matters {#when}

`when=(other, value)` shows a field only while another field has that value; `when=(other, [a, b])` shows it
for any of them. The settings of a source use it:

```python
--8<-- "packages/nanoapp-core/tests/plugins/lockin-sweep/lockin_sweep.py:settings"
```

"Value" shows for a fixed source; "Start", "Stop" and "Points" for an axis. `other` is a field of the same
form or of the same `Settings` class.

A hidden field is not checked, not recorded in the run and not offered to a series, so a wrong value in it
cannot stop the run. The function gets `None` for a hidden parameter; a hidden setting has no attribute at
all, so read it only under the same condition.

## Name the choices {#choice-labels}

A `str`, `int` or `float` parameter with `choices` shows them as a list, each as its value. `choice_labels`
gives some of them a readable name: text, or one text per language (`"en"` required). Keys are the choices;
a choice left out shows as its value.

```python
Param(
    "fixed",
    choices=("fixed", "inner", "outer"),
    choice_labels={
        "fixed": {"en": "Fixed", "it": "Fisso"},
        "inner": {"en": "Inner axis", "it": "Asse interno"},
    },
)
```

The label is only what is shown: the function gets, and the run records, the choice itself. `choice_labels`
needs `choices`, and every key must be one of them. It works on a role's settings too; to name a reading, a
limit or a setting of a kind, see [A kind of your own](driver.md#own-kind).

## Pick several choices {#multi}

A parameter annotated `list[str]`, `list[int]` or `list[float]` that has `choices` is a multi-select: one check box per
choice, in the order of `choices`, wrapping to the width of the field. `default` lists what is ticked first, and may
list none.

```python
from nanoapp_sdk import Experiment, Param, experiment, testing


@experiment(name="Readout", columns={"n": ""})
class Readout(Experiment):
    quantities: list[str] = Param(
        ("X", "Y", "R", "phase"),
        choices=("X", "Y", "R", "phase"),
        choice_labels={"phase": "θ"},
        min=1,
    )

    def measure(self, run):
        run.emit(n=len(self.quantities))


print(testing.start(Readout, params={"quantities": ["R", "X"]}).wait().points)
```

- The value is a list in the order of `choices`, whatever order the boxes were ticked in; the run record and the queue
  keep that list.
- `min` and `max` count the ticked boxes. The field says "Tick at least one" or "Tick at most 2", and the run cannot
  start while it does.
- A `when=` on another field may name the multi-select: that field shows while any of the listed values is ticked.
- A series cannot step a multi-select, so the series dialog does not offer it.

## Numbers: arrows and a slider {#numbers}

`step=` on a `float` or `int` gives the field two small arrows. `slider=True` adds a slider beside the field and needs
both `min` and `max`; `slider="log"` spaces it by decades and needs `min` above 0.

```python
from nanoapp_sdk import Experiment, Param, experiment


@experiment(name="Tone", columns={"v": "V"})
class Tone(Experiment):
    amplitude: float = Param(0.004, unit="V", min=0.004, max=5.0, slider=True)
    frequency: float = Param(137.0, unit="Hz", min=0.001, max=102_000.0, slider="log")
    points: int = Param(21, min=2, max=10_001)  # no step=: no arrows
    wait: float = Param(1.0, unit="s", min=0.0, step=0.1)  # arrows, 0.1 s a press

    def measure(self, run):
        run.emit(v=self.amplitude)
```

- A press of an arrow, <kbd>↑</kbd> or <kbd>↓</kbd> in the field, or the mouse wheel over the focused field, adds or
  takes off one `step`, stopping at `min` and `max`; holding an arrow repeats. The step of an `int` is a whole number.
- The value is not snapped to multiples of the step: 0.13 plus a step of 0.1 is 0.23. The result is rounded to the step's
  decimals, so 0.1 plus 0.2 shows 0.3. A typed value stays free.
- The field stays beside the slider and both show the same value: dragging writes the field, and typing moves the slider
  once the value is valid. On a narrow form the slider goes under the field. With `step=` the slider moves by the step;
  without it an `int` moves by 1 and a `float` freely.
- `slider` and `step` work on a role's settings too.

## A switch, or two buttons {#switch}

A `bool` is a switch, with its label beside it, on every page of the app. Two named buttons are not a `bool`: declare a
choice of two, and it is drawn as buttons like any choice of up to four short options.

```python
from nanoapp_sdk import Param

sweep_back = Param(False, label="Sweep back")  # a switch
direction = Param(
    "up",
    choices=("up", "both"),
    choice_labels={"up": "Forward only", "both": "Forward and back"},
)  # two buttons: the value is one of the two choices
```

A switch and the field that `when=(switch, True)` shows share a line, so the field's place stays empty while the switch is off
and nothing around it moves.

## Take a file as a parameter {#files}

Annotate the parameter `File` and give the suffixes it accepts and its largest size in kilobytes. A `File`
has no default.

```python
--8<-- "packages/nanoapp-core/tests/plugins/pulse-check/pulse_check.py:declaration"
```

`suffixes` are lower case and start with a dot. `max_kb` is 512 unless given, and at most 10240 (10 MB); a bigger
file is refused.

The form shows **Choose…**{.ui} and the file's name. The file is read when picked. If it changes on disk
afterwards, the form says "changed on disk" and offers **Read again**{.ui}; nothing changes until that is
pressed, so the run uses exactly the bytes the check saw. The run keeps a copy in the `inputs/` folder of its
own folder, and the record keeps the hash. The function opens nothing on disk.

The function gets a `File`:

| Attribute | Content |
|---|---|
| `file.name` | The plain file name. |
| `file.text` | The content as UTF-8 text, byte-order mark dropped. Anything not UTF-8 raises `ParameterError`. |
| `file.data`, `file.size`, `file.sha256` | The bytes, their number and their hash. |

The SDK does not parse CSV or anything else: reading the rows is plain code of the plugin. The Pulse check
experiment has a short function for it and uses it in its check.

## Fill fields from the file {#from-file}

When a file is picked, some fields depend on what is in it: a CSV has columns to choose from, a delimiter, a header. Give
the heading that holds the file `from_file=("file", fn)`, where `"file"` names the `File` parameter under that heading:

```python
--8<-- "plugins/pulses/pulses/form.py:from_file_heading"
```

`fn(form, new)` returns `{field: FromFile(...)}` for the other fields of the heading. `new` is `True` when the file was
just picked and `False` when the user changed a field and the file is read again. The pulses plugin reads the table and
answers:

```python
--8<-- "plugins/pulses/pulses/form.py:from_file"
```

`FromFile` has three parts, all optional:

- `choices`: the values the field offers (`None` leaves the field as it is).
- `value`: the value the file suggests. It is applied only when `new` is `True`, so a change the user made is never
  overwritten; give `None` otherwise.
- `shown`: `False` hides the field, for a delimiter that means nothing to an Excel file.

The hook runs in the worker like `check`, while the user types: be quick and do not touch the disk, the `File` has the
bytes. A `value` must be one of the `choices` when both are given. If the hook raises, the error becomes a problem on the file field. An analysis refuses `from_file`: it has no form of its own. A heading has one `from_file`, and the file must be a `File` parameter under that heading; any other form is
refused when the file loads. The fields it names keep their own `Param`: a `str` field that gets `choices` here still
needs a default of its own.

### A note under a field {#notes}

Either hook can also put a small line of text under any field of the form, the file field included: return
`Noted(result, notes)` instead of `result`. `notes` is `{field name: text}`, and a text is a string or
`{"en": ..., "it": ...}`; the app shows the one in its language. The pulses plugin tells the person how it read the
file, as in the example above. `check` does it the same way: `return Noted(problems, {"gate": "Limit 5 V"})`, with
`None` for `problems` when it finds none.

- A note is for what the person should know, not a mistake: a problem still goes in the check's problems.
- Each answer replaces the last: a field with no note in the answer shows none, and takes no space.
- A name that is not a field of the form is refused as a mistake of the plugin.

## Check fields against each other {#check}

`min`, `max` and `choices` check one field at a time. For several fields together, or the content of a file,
give the experiment a `check` function. It gets the form (every parameter, the roles picked and their
settings) and returns the problems, each attached to a field:

```python
--8<-- "packages/nanoapp-core/tests/plugins/pulse-check/pulse_check.py:check"
```

- Return a dict of field to message, or `None` (or an empty dict) when all is well. A message is text, or
  one text per language.
- `form.field("voltages")` names a parameter, `pick.field()` the channel of a role, `pick.field("use")` one
  of its settings.

The lock-in sweep checks across its sources. The start of its function:

```python
--8<-- "packages/nanoapp-core/tests/plugins/lockin-sweep/lockin_sweep.py:check-axes"
```

The rest does the same for the outer axis, checks the harmonic against the frequency and ends with
`return problems`.

Problems show on the field, as for a number out of range, and **Start**{.ui} stays off until they are gone.
If the function raises, the form shows the error and **Start**{.ui} stays off too.

The check runs in the plugin's worker, in the background while the user types, so keep it quick. It runs
again with the same parameters when the run starts: a run that the check refuses cannot start. To test it
without the app, see `testing.check` in [Testing](testing.md).

## Summarise before the run {#confirm}

Give the experiment a `confirm` function that returns a list of lines (levels applied, points, duration,
outputs that go on):

```python
--8<-- "packages/nanoapp-core/tests/plugins/pulse-check/pulse_check.py:summary"
```

**Start**{.ui} then opens **Before this run**{.ui} with the summary, **Start**{.ui} and **Cancel**{.ui};
<kbd>Ctrl ↵</kbd> confirms, <kbd>Enter</kbd> alone does not. A line is text, or one text per language. The
function gets the same form as `check`, already passed, and the record of the run keeps the summary. An
experiment without `confirm` starts at once.

Each picked channel (`form.gate`) also carries facts about its instrument, read-only and known without connecting
(`check`, `plan` and `confirm` all see them): `limits` (the channel's limits, `{}` for none), `model` (the driver's
declared name) and `switches`, `{key: {"label": {"en": ..., "it": ...}, "on": True or False}}`: the switches the
driver declares for the channel, as set on the Instruments page. A channel never shows its address. In a test, give
the switches with `testing.confirm(experiment, roles=..., switches={"gate": {"output_check": True}})`.

??? note "Details: queue and series"
    A run added to the queue shows its summary when it is added. A series shows one summary for all its runs,
    and the queue never stops for it later.

Wire both in the decorator, as the Pulse check declaration above does with `check=check` and `confirm=summary`.

Next: [columns and plots from the parameters](layout.md).

## Preview what the run will do {#plan}

An optional `plan` function on `@experiment` tells the page what the run will set, so the set-up card can draw **What it will do**
under the fields: every level, in order, with the number of points and the time. It takes the form, like `check` and `confirm`, and
returns each connection's set levels in the order the run sets them:

```python
@experiment(
    name="Up",
    columns={"x": "V"},
    plan=lambda form: {"out": [0, form.top]},
)
def up(run, out: kinds.SourceMeter, top: float = Param(1.0)):
    ...
```

To add the time the run is expected to take and the points it measures, return `{"levels": {...}, "seconds": 90.0, "points": 861}`
instead (`points` defaults to the longest list). Add `"rows": 200`, the points of one repeat, and the page says "repeat 2 of 3 · row 41 of 200" under the plot while the run goes (with one repeat, only "row 41 of 200"). Roles must be the experiment's own, levels must be finite numbers, and a plan that
returns anything else is refused with a `TypeError` that says so. The page draws at most 20,000 points of a level list, thinned evenly, and counts
points and time from the whole list. An experiment without `plan` shows no preview box. Try it with `testing.plan(experiment, params=...)`;
the fet-sweeps plugin declares one for each of its three experiments, and tests that the plan equals what a real run sets.

The headings of the previous sections are drawn on the page as titled rows of the set-up card, in the order written;
fields without a heading come first, untitled, and fields under one heading share a row when there is room.

## A small drawing beside a heading {#drawings}

A heading, or the form as a whole, can carry a small drawing of what the run will do: a function of the form that returns
up to 8 `Path(levels, dashed=False)`, each of up to 10 000 levels. The app draws them small, in order, the levels evenly
spaced, in its own colours. A dashed `Path` is a way back or a guide.

```python
from nanoapp_sdk import Experiment, Heading, Param, Path, drawn, experiment


def sweep_path(form):
    return [Path([0, form.top, 0]), Path([0, -form.top, 0], dashed=True)]


sweep = Heading("Sweep", drawing=sweep_path)  # beside the fields under this heading


@experiment(name="Ramp", columns={"v": "V"})
def ramp(run, top: float = Param(1.0, unit="V", heading=sweep)):
    run.emit(v=top)


@experiment(name="Ramp as a class", columns={"v": "V"})
class RampClass(Experiment):
    top: float = Param(1.0, unit="V")
    sweep = Heading("Sweep", [top])

    @drawn(sweep)  # class form: the method that draws beside that heading
    def sweep_path(self):
        return [Path([0, self.top, 0]), Path([0, -self.top, 0], dashed=True)]

    def measure(self, run):
        run.emit(v=self.top)
```

- `Heading("Sweep", drawing=fn)` works in both forms, `@drawn(heading)` on a method only in a class, and
  `@experiment(drawing=fn)` draws beside the fields that are under no heading. A heading with two drawings is refused.
- The manifest only says that a drawing exists. The function runs in the plugin's worker, after the settings change, and the
  app redraws.
- If it raises, takes longer than one second or returns another shape, there is no drawing and one line in the log names
  the plugin and the error; the form works on.

fet-sweeps draws the sweep of its **Direction** heading this way: forward, and dashed back when **Sweep back** is on.

## How the form is laid out {#layout}

The layout follows the declaration and the width of the card, never the current values, so a choice never moves what is
beside it.

- **Cells.** The form is a grid of cells of equal width. A number, an integer, a drop-down choice and a switch take one
  cell; a choice drawn as buttons, a number with a slider and a multi-select whose options fit take two; text, a file and
  a multi-select that does not fit take the whole line.
- **Lines.** Under a heading, fields fill lines left to right in the order declared; `Line(a, b, c)` in the heading's
  members keeps fields on one line ([Experiments as classes](classes.md#headings)).
- **A choice and its fields.** A choice and the fields that name it in `when=` form a block. The fields it shows go
  on the choice's line when they fit in the cells left, and just under it when they do not: "Use | Value" on one line when
  fixed, "Use" and "Start, Stop, Points" under it when swept. A change of choice can change the height of its own heading, never its width.
- **Half and full headings.** A heading is half, beside another half heading, when every line it can have, in every
  state, fits half the card; otherwise it is full. Consecutive half headings pair in the order declared, and a full heading
  takes its row. Put full headings last: the short ones then pair up and nothing is left half empty.
- **Labels.** Under a heading's title a label reads on its own: "Column name", not "Name". `check` lists labels that two
  fields of one heading share.
