# The form

The form is what the user fills in before a run. It is drawn from your declarations, so you write no
window code. This page shows how to shape it: group the fields, show some only when they matter,
take a file as a parameter, add your own check and ask for a confirmation before the run starts.

## Groups {#groups}

A long list of fields is hard to read. Give each `Param` a `group`, and the form puts the fields
under a heading, in the order you wrote them. The lock-in sweep has a **Reference** group and a
**Timing** group:

```python
--8<-- "packages/nanoapp-core/tests/plugins/lockin-sweep/lockin_sweep.py:declaration"
```

`group="Reference"` is a plain heading, text or one text per language. A group written as text
starts open. To start a group folded, write `Group(text, folded=True)`:

```python
--8<-- "packages/nanoapp-sdk/tests/test_group_folded.py:folded"
```

The form shows a folded group as its heading with **Show more**{.ui}; the user opens it and sees
**Show less**{.ui}. Use it for settings that most people leave alone.

- Every field that names the same group must agree on `folded`. A different answer is refused when
  the file loads, with a message that says so.
- `Group` works on a role's settings too, and on a `File`.

## Fields shown when they matter {#when}

`when=(other, value)` shows a field only when another field has that value. `when=(other, [a, b])`
shows it for any of them. The settings of a source use it:

```python
--8<-- "packages/nanoapp-core/tests/plugins/lockin-sweep/lockin_sweep.py:settings"
```

"Value" shows for a fixed source, and "Start", "Stop" and "Points" for an axis.

- `other` is the name of another field of the same form, or of the same `Settings` class.
- A hidden field is not checked, not recorded in the run and not offered to a series. Your
  function gets `None` for a hidden parameter, and a hidden setting has no attribute at all, so read
  it only under the same condition.

Why: a field the user cannot see must not stop the run because of a wrong value in it.

## Names for the choices {#choice-labels}

A `str`, `int` or `float` parameter with `choices` shows its choices as a list. By default each
choice is shown as its value. `choice_labels` gives some of them a name people read, a text or one
text per language ("en" required). The keys are the choices themselves; a choice left out is shown as
its value. The lock-in sweep names the use of each source this way:

- `choice_labels` is only for a field that has `choices`, and every key must be one of them.
- The label is only what is shown. The value your function gets, and what is recorded in the run, is
  still the choice.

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

It works on a role's settings too. To name a reading, a limit or the setting of a kind, see
[A kind of your own](driver.md#own-kind).

## A file as a parameter {#files}

A parameter can be a file. Annotate it `File` and give the suffixes it accepts and its largest
size in kilobytes. A `File` has no default.

```python
--8<-- "packages/nanoapp-core/tests/plugins/pulses/pulses.py:declaration"
```

- `suffixes` are lower case and start with a dot.
- `max_kb` is 512 unless you say otherwise, and at most 1024. A bigger file is refused.

The form shows **Choose…**{.ui} and the name of the file. The file is read when it is picked. If
it changes on disk afterwards, the form says "changed on disk" and offers **Read again**{.ui}.
Nothing changes until the user presses it: the run uses exactly what the check saw.

Your code gets a `File` object:

- `file.name` is the plain file name.
- `file.text` is the content as UTF-8 text. A byte-order mark at the start is dropped. Anything that
  is not UTF-8 raises `ParameterError`.
- `file.data` is the bytes, `file.size` their number and `file.sha256` their hash.

The run keeps a copy of the file in the `inputs/` folder of its own folder, and the record keeps
the hash. You open nothing on disk: the file is the one that was picked, with the same bytes in the
check, the confirmation and the run.

Reading the file, and what its rows mean, is plain code of your own: the SDK does not know CSV.
The pulses experiment has a short function for it, and uses it in its check below.

## Your own check {#check}

The `min`, `max` and `choices` of a `Param` check one field at a time. To check fields against each
other, or the content of a file, give the experiment a `check` function. It gets the form, with
every parameter, the roles that were picked and their settings, and returns the problems, each
attached to one field.

```python
--8<-- "packages/nanoapp-core/tests/plugins/pulses/pulses.py:check"
```

- Return a dict whose keys are fields and whose values are the message, or `None` (or an empty
  dict) when all is well.
- `form.field("voltages")` names a parameter. `pick.field()` names the role's channel, and
  `pick.field("use")` one setting of it.
- A message is text, or one text per language.

The lock-in sweep checks across the sources. This is the start of its function:

```python
--8<-- "packages/nanoapp-core/tests/plugins/lockin-sweep/lockin_sweep.py:check-axes"
```

The rest of the function does the same for the outer axis, then checks the harmonic against the
frequency, and ends with `return problems`.

The form shows the problems the way it shows a number out of range, on the field, and **Start**{.ui}
stays off until they are gone. If your function raises an error, the form shows the error and
**Start**{.ui} stays off as well.

The check runs in the plugin's worker, so it is your code and never the app's. It runs in the
background while the user types, so keep it quick. It runs again, with the same values, when the
run starts: the user cannot start a run that your check refuses.

## Before this run {#confirm}

Some runs deserve a last look: which levels will be applied, how many points, how long, which
outputs go on. Give the experiment a `confirm` function that returns a short summary, a list of
lines:

```python
--8<-- "packages/nanoapp-core/tests/plugins/pulses/pulses.py:summary"
```

Then the form's **Start**{.ui} opens **Before this run**{.ui} with the summary, **Start**{.ui} and
**Cancel**{.ui}. <kbd>Enter</kbd> alone does not confirm: <kbd>Ctrl ↵</kbd> does.

- A line is text, or one text per language.
- Your function gets the same form as `check`, which has already passed.
- A run added to the queue shows its summary when it is added. A series shows one summary for all
  its runs, and the queue never stops for it later.
- The record of the run keeps the summary.

An experiment without `confirm` starts at once, as before.

You wire both in the decorator, as the pulses declaration above does with `check=check` and
`confirm=summary`.

Next: [columns and plots from the parameters](layout.md).
