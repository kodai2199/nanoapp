# The form

!!! abstract "At a glance"
    The form is drawn from the `Param` declarations; no window code. `heading` sorts fields under headings,
    `when` shows a field only when it matters, `choice_labels` names the choices, a `File` parameter takes a
    file. Two optional functions, `check` and `confirm`, validate fields against each other and summarise the
    run before it starts. Signatures: [API reference](api.md).

## Heading the fields {#headings}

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

## Take a file as a parameter {#files}

Annotate the parameter `File` and give the suffixes it accepts and its largest size in kilobytes. A `File`
has no default.

```python
--8<-- "packages/nanoapp-core/tests/plugins/pulses/pulses.py:declaration"
```

`suffixes` are lower case and start with a dot. `max_kb` is 512 unless given, and at most 1024; a bigger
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

The SDK does not parse CSV or anything else: reading the rows is plain code of the plugin. The pulses
experiment has a short function for it and uses it in its check.

## Check fields against each other {#check}

`min`, `max` and `choices` check one field at a time. For several fields together, or the content of a file,
give the experiment a `check` function. It gets the form (every parameter, the roles picked and their
settings) and returns the problems, each attached to a field:

```python
--8<-- "packages/nanoapp-core/tests/plugins/pulses/pulses.py:check"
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
--8<-- "packages/nanoapp-core/tests/plugins/pulses/pulses.py:summary"
```

**Start**{.ui} then opens **Before this run**{.ui} with the summary, **Start**{.ui} and **Cancel**{.ui};
<kbd>Ctrl ↵</kbd> confirms, <kbd>Enter</kbd> alone does not. A line is text, or one text per language. The
function gets the same form as `check`, already passed, and the record of the run keeps the summary. An
experiment without `confirm` starts at once.

??? note "Details: queue and series"
    A run added to the queue shows its summary when it is added. A series shows one summary for all its runs,
    and the queue never stops for it later.

Wire both in the decorator, as the pulses declaration above does with `check=check` and `confirm=summary`.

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
instead (`points` defaults to the longest list). Roles must be the experiment's own, levels must be finite numbers, and a plan that
returns anything else is refused with a `TypeError` that says so. The page draws at most 20,000 points of a level list, thinned evenly, and counts
points and time from the whole list. An experiment without `plan` shows no preview box. Try it with `testing.plan(experiment, params=...)`;
the fet-sweeps plugin declares one for each of its three experiments, and tests that the plan equals what a real run sets.

The `heading` headings of the previous sections are drawn on the page as titled rows of the set-up card, in the order written;
fields without a heading come first, untitled, and fields under one heading share a row when there is room.
