# Roles and settings

So far every role was one channel, always required. A role can also be optional or take a list of
channels, carry settings for each picked channel, and say what happens to the channel when the run
ends.

!!! abstract "At a glance"
    - `X | None = None`: optional role. `list[X] = Roles(...)`: any number of channels.
    - `each=` a `Settings` class gives every picked channel its own parameters.
    - `at_end` says whether a channel returns to zero or may stay where it is.

The examples come from the lock-in sweep, a test experiment that sweeps up to six DC sources and
reads a lock-in and, if wanted, a voltmeter.

## The declaration {#declaration}

The arguments after `run`; each one is an annotation that is a kind.

```python
--8<-- "packages/nanoapp-core/tests/plugins/lockin-sweep/lockin_sweep.py:declaration"
```

- `lockin: LockIn`: the familiar shape, one channel, required.
- `sources: list[DCSource] = Roles(...)`: a list; the user picks zero to six DC sources.
- `meter: Voltmeter | None = None`: optional; the user may leave it empty.

`LockIn`, `DCSource` and `Voltmeter` are kinds, declared as in [A kind of your own](driver.md#own-kind)
and [Using a kind from another plugin](driver.md#other-plugin).

## One channel, or none {#optional}

`X | None = None` makes the role optional. The form shows **None**{.ui} until the user picks a channel.
The argument is the channel, or `None` when nothing is picked:

- Test `if meter is not None:` before calling it, and add its column only then (see
  [Columns and plots from the parameters](layout.md)).
- The default is always `None`; no other default is allowed.

The run can then do without the instrument, and the form says so instead of asking for a channel
that is not needed.

## A list of channels {#lists}

A list role is `list[X] = Roles(min=0, max=None, each=..., at_end=...)`, all keyword arguments.

- `min` and `max` bound how many channels the run takes; `max=None` means no upper bound.
- `each`: a `Settings` class, the settings every picked channel carries ([below](#settings)).
- `at_end`: the at_end values the role allows ([At end](#at-end)).
- `label` and `help`: texts of the form, as for `Param`.

The function receives a list in the order the user picked, empty when none was picked and `min` is 0.
The form shows one row per channel, a button **Add a DC source** named after the kind, and a button
to take a row off. One channel never fills two roles: the form offers only free channels. The count is
checked before the run starts, so the code never sees fewer than `min` or more than `max`.

### Run it without the app {#try}

`python -m nanoapp_sdk run` wires roles on the SDK's simulated source meter, with `--role sources=a,b`
or one `--role` per channel for a list role. That reaches source-meter roles (and `kinds.Raw`) only. A lock-in or any other kind goes through
`testing.start(experiment, roles={...}).wait()` with a driver object, such as the simulated lock-in of
`plugins/sim-lock-in`; a list role takes a list of `(driver, channel)` pairs, a third item adding the
settings ([Testing](testing.md)). Without `roles`, `testing.start` binds only source-meter and `Raw`
roles, and refuses any other kind.

## Settings for each channel {#settings}

Some facts belong to a channel, not to the experiment: whether a source is fixed or swept, from where
to where, in how many points. A `Settings` class holds them. It looks like the arguments of an experiment:
each attribute is a `Param` of its type.

```python
--8<-- "packages/nanoapp-core/tests/plugins/lockin-sweep/lockin_sweep.py:settings"
```

Passed as `each=Source`, it gives every row of the list the fields, with types, limits and labels in both
languages. With `when` ([The form](form.md#when)) the form shows "Value" only for a fixed source and the
sweep fields only for a swept one.

The experiment reads them from the channel:

```python
--8<-- "packages/nanoapp-core/tests/plugins/lockin-sweep/lockin_sweep.py:settings-read"
```

`source.settings.use` and `source.settings.value` are what the user wrote in that source's row. A field
hidden by its `when` is not there: read it only under the same condition. A `File` parameter cannot be a
setting. The queue, series and run record keep settings like any parameter, and a series can run one
entry per value of a source's setting.

Settings sit on the role, not in a long list of parameters, so that adding a source brings its settings
and removing it takes them away. The experiment's `check` reads `source.settings.use` with no matching of
"source 3" to "start source 3".

## What a pick tells the code: its limits {#limits}

`check`, `layout`, `plan` and `confirm` get each picked channel as a `Pick`: `role`, `index`, `channel`, `kind`,
`settings`, `at_end`, `limits`, `model` and `switches`. `limits` is a read-only mapping of the limits the channel has for this run, such as
`max_voltage` or `max_edge`; it is `{}` when the kind has none. A limit the user left empty is not a key:

```python
--8<-- "plugins/pulses/pulses/checks.py:edge"
```

Here `picks` maps a role name to its `Pick` and `words` builds the message in both languages. `max_edge` is optional, so `.get` gives `None` when the user set none. The form can then say the instrument has no
direct edges before the run starts. What `max_edge` is, and how a run uses it: [Direct edges](pacing.md#edges).

Two more facts are known without connecting. `model` is the driver's name for the channel (`"Keithley 2612"`), or `None`
when it is not known. `switches` is `{key: {"label": {"en": ..., "it": ...}, "on": True or False}}`: the on/off options
the channel's driver declares ([Switches](driver.md#switches)) and whether each is on in this run. The Pulses `confirm` uses
them to say each channel's model and its output check; the same lines are in `testing.confirm`
([Testing](testing.md)).

## At end: zero or keep {#at-end}

When a run ends, every channel it used goes to its safe state: a DC source walks back to 0 V. A kind
can allow another value, **keep**, which leaves the channel at its value with the output on. A lock-in's
own reference, for example, is never switched off: it can only be kept on.

The driver's kind lists the at_end values it allows, the first being the default. A role can narrow that, and
the form offers the values both allow:

```python
--8<-- "packages/nanoapp-core/tests/plugins/keeps/keeps.py:at_end"
```

- `at_end=("keep", "zero")` on a role says the run may do either, and keeps by default.
- When a role allows both, the form shows **At the end**{.ui} with **Zero**{.ui} and **Keep on**{.ui} for each
  channel; when it allows one, no choice is shown.
- `Role(...)` holds the options of a single role and `Roles(...)` of a list; both take `each`, `at_end`,
  `label` and `help`.

What the user sees:

- **Zero** walks the channel to its safe value, as always.
- **Keep on** leaves the channel where it is. The result of the run says so (for example "gate kept on at
  1.20 V"), the run's record keeps it, and the instruments show the channel as kept on, with a **Zero**{.ui}
  button.
- A channel is kept on only when the run finishes or the user stops it. When a run fails (an error, a program that
  stops, an instrument that stops answering), NanoApp tries to bring every channel to zero, kept ones included, and
  reports an instrument it cannot reach as not safe.
- A channel kept on belongs to the next run that picks it: the run starts from the value it was left at and its
  record says so. Any other run that wants the channel is refused ("aux1 kept on at 0.50 V: zero it on
  the instruments"), and the queue holds, with the reason.

A lock-in measurement often needs the gate to stay on between two runs, and a refusal is safer than a
surprise voltage. Nothing of this is written in the experiment: the SDK applies the at_end value when the
function returns, fails or is stopped, and the code never sets the kept-on state itself.

`testing.start(..., at_end={...}).wait()` chooses the at_end value in a test and `result.kept` lists the channels left
on ([Testing](testing.md)).

Next: [the form](form.md).
