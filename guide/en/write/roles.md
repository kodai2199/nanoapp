# Roles and their settings

A role is an instrument argument of your experiment. Until now each role was one channel and always
there. This page shows the other shapes: a role that may be left empty, a role that takes a list of
channels, settings that each picked channel carries, and what happens to a channel when the run ends.

The examples come from the lock-in sweep, a test experiment that sweeps up to six DC sources and
reads a lock-in, with a voltmeter if you want one.

## The declaration {#declaration}

Read the arguments after `run`. Each one that has a kind as its annotation is a role.

```python
--8<-- "packages/nanoapp-core/tests/plugins/lockin-sweep/lockin_sweep.py:declaration"
```

- `lockin: LockIn` is the shape you know: one channel, always required.
- `sources: list[DCSource] = Roles(...)` is a list: the user picks from zero to six DC sources.
- `meter: Voltmeter | None = None` is optional: the user may leave it empty.

The `LockIn`, `DCSource` and `Voltmeter` here are kinds. Where they come from is in
[A driver](driver.md#own-kind) and [Using a kind from another plugin](driver.md#other-plugin).

## One channel, or none {#optional}

Write `X | None = None` and the role is optional. On the form the role shows **None**{.ui} until the
user picks a channel. In your code the argument is the channel, or `None` when nothing was picked:

- Test it with `if meter is not None:` before you call it, and add its column only then (see
  [Columns and plots from the parameters](layout.md)).
- The default is always `None`: an optional role has no other.

Why: a run can then do without an instrument, and the form says so instead of asking for a channel
that is not needed.

## A list of channels {#lists}

A list role is written `list[X] = Roles(min=0, max=None, each=..., at_end=...)`.

- `min` and `max` bound how many channels the run picks. `max=None` means no upper bound. The
  default `min` is 0.
- `each` is a `Settings` class: the settings every picked channel carries. See below.
- `at_end` says which endings the role allows. See [At the end](#endings).
- `label` and `help` are texts for the form, as for a `Param`.

Your function gets a list, in the order the user picked the channels. The list is empty when the
user picked none and `min` is 0. On the form the role shows one row for each channel, an add button
that names the kind ("Add a DC source") and a button to take a row off.

One channel never fills two roles: the form offers only the channels that are free. The count is checked before the run starts, so your code never sees fewer
than `min` or more than `max`.

## Settings for each channel {#settings}

Some facts belong to the channel and not to the whole experiment: whether a source stays fixed or
sweeps, from where to where, in how many points. Put them in a `Settings` class. It looks like the
arguments of an experiment: each attribute is a `Param` with its type.

```python
--8<-- "packages/nanoapp-core/tests/plugins/lockin-sweep/lockin_sweep.py:settings"
```

Pass it as `each=Source` and every row of the list gets these fields, typed, with their limits and
their labels in both languages. The `when` of the fields (see [The form](form.md#when)) shows
"Value" only for a fixed source, and the sweep fields only for an axis.

Your experiment reads them from the channel itself:

```python
--8<-- "packages/nanoapp-core/tests/plugins/lockin-sweep/lockin_sweep.py:settings-read"
```

`source.settings.use` and `source.settings.value` are what the user wrote in that source's row. A
field that is hidden by its `when` is not there: read it only under the same condition.

A `File` parameter cannot be a setting.

The queue, a series and the run record keep the settings like any parameter. A series can run one
entry for each value of a source's setting, too.

Why settings sit on the role and not in a long list of parameters: you add a source, its settings
come with it, and you take it off, they go. The experiment's check reads `source.settings.use` and
needs no matching up of "source 3" with "start of source 3".

## At the end: zero or keep {#endings}

When a run ends, every channel it used goes to its safe state. For a DC source that is a walk back to
0 V. A kind can also allow another ending: **keep**, which leaves the channel at its value with its
output on. A lock-in's own reference, for example, is never switched off: it can only be kept on.

The driver's kind says which endings it allows, and the first is the default. The role can narrow
that, and the form offers the endings both allow:

```python
--8<-- "packages/nanoapp-core/tests/plugins/keeps/keeps.py:ending"
```

- `at_end=("keep", "zero")` on a role says the run may do either, and keeps by default.
- When a role allows both, the form shows **At the end**{.ui} with **Zero**{.ui} and **Keep on**{.ui}, for
  each channel. When it allows only one, there is no choice to show.
- `Role(...)` holds the options of a single role, and `Roles(...)` of a list. They take the
  same `each`, `at_end`, `label` and `help`.

What the user sees:

- **Zero** walks the channel to its safe value, as it always did.
- **Keep** leaves the channel where it is. The result of the run says so (for example "gate kept on
  1.20 V"), the run's record keeps it, and the bench shows the channel as kept on, with a **Zero**{.ui}
  button.
- A kept channel belongs to the next run that picks it. That run starts from the kept value, and
  its record says so. Any other run that wants the channel is refused ("aux1 kept on at 0.50 V: zero it
  on the bench"), and the queue holds there with that reason.

Why: a lock-in measurement often needs a gate that stays on between two runs, and a quiet refusal
is safer than a surprise voltage.

You write nothing for any of this. The SDK does the ending when your function returns, fails or is
stopped, and your code never sets the kept state itself.

In tests, `testing.run` returns `result.kept`, the channels that left on; see
[Testing](testing.md).

Next: [the form](form.md).
