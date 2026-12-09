# A driver

An experiment does not talk to an instrument. It talks to a **kind**, for example a source meter,
and a **driver** connects that kind to a real instrument. You write a driver when you have an
instrument the app does not know. The experiment you wrote for a source meter then works with it
without a change.

A driver is a plugin like an experiment: a folder with a `pyproject.toml`, a Python file and tests.
Its entry names a class instead of a function, for example `entries = ["sim_source_meter:SimSourceMeter"]`.
One plugin can offer both experiments and drivers.

## Kind and channels {#kind}

A **kind** is a list of things an experiment can ask of an instrument. The SDK has two:

- `kinds.SourceMeter`: one channel that sets a voltage and reads voltage and current. Its methods
  are `set_voltage`, `measure_voltage` and `measure_current`. The safety limits (largest voltage,
  largest step, wait between steps) belong to it, and it sets the channel back to 0 V at the end of a
  run.
- `kinds.Raw`: a whole instrument, spoken to with its own commands: `write(command)` and
  `query(command)`. Nothing is checked, so raw commands go around the limits. There is no safe
  state.

A plugin can also declare kinds of its own, for a lock-in, a voltmeter or anything the SDK does not
know: see [A kind of your own](#own-kind).

Your driver is a class built on a kind. You write the methods of the kind, with `channel` first,
because one instrument often has several channels: `set_voltage(self, channel, volts)`. The
experiment writes it without the channel: the bench has already chosen it.

You put `@driver` on the class and say what it is:

- `name` is what the app shows. Text, or one text per language: see
  [Labels in several languages](languages.md).
- `channels` is the list of names the instrument's channels have, for example `("a", "b")`. The user
  gives a role a channel by one of these names. They must be different from each other.
- `simulated=True` says the driver only pretends. The app tags it **Simulated**{.ui}, so nobody
  takes it for a real instrument.

Here is the simulated source meter that ships with the app. It builds on the simulator of the SDK,
which supplies the three methods, and adds an address, a seed and `discover`.

```python
--8<-- "plugins/sim-source-meter/sim_source_meter.py"
```

The app builds your class with no arguments, so do not rely on `__init__`. Put the setting up in
these methods, which the app calls:

- `connect(self, address)` is required. It opens the link to the instrument at `address`, a text the
  user typed or chose from your `discover`. If nothing answers there, raise
  `ConnectionError(f"nothing answers at {address}")`: the app shows the message beside the
  instrument.
- `identify(self)` is optional. It returns one line, usually the answer to `*IDN?`. The app shows it
  as the instrument's name, and asks again from time to time while nothing is running, to see
  whether the instrument is still there. So it must be quick and must not change anything on the
  instrument.
- `disconnect(self)` is optional. It lets go of the link. It does not need to change the voltage:
  the kind does that when a run ends.
- `discover(self)` is optional. It returns the instruments you can find, each an address, or a pair
  of an address and a description. The app uses it to offer a list when the user adds an
  instrument. Without it the user types the address. It must not need a connection and must answer
  within a few seconds: the app gives up on a driver after 15 seconds.

When you start a driver of your own, begin from this outline. It is a skeleton, not runnable: each
`...` stands for the code that talks to your instrument, and the comment says what real code would
send. The commands are only examples; your instrument's manual has the real ones.

```python
from nanoapp_sdk import driver, kinds


@driver(name="Acme P100", channels=("a",))
class AcmeP100(kinds.SourceMeter):
    def connect(self, address):
        # open the link at `address` and ask who is there; do not switch anything on
        ...

    def identify(self):
        # return the instrument's answer to "*IDN?", as one line of text
        ...

    def disconnect(self):
        # let go of the link
        ...

    def set_voltage(self, channel, volts):
        # send the command that sets the voltage of `channel` to `volts`
        ...

    def measure_voltage(self, channel):
        # ask for the voltage of `channel`; return it as a number
        ...

    def measure_current(self, channel):
        # ask for the current of `channel`; return it as a number
        ...
```

Keep `measure_voltage` honest: before the first `set_voltage` of a run, the kind asks it where the
channel stands now, and walks from there.

The app connects an instrument as soon as the project opens, before anyone has chosen a voltage. So
`connect` must open the link and ask who is there, and nothing more. Never switch an output on, reset
the instrument or set a level in `connect`: that belongs to `set_voltage`.

Every mistake in the declaration is refused when the file is loaded, with a message that names the
file and the line, and says what to write. For a complete driver with a pretend link, read
`help(nanoapp_sdk.driver)`. After you write or change a driver, run `sync` as for an experiment.

## A kind of your own {#own-kind}

A kind is a small class on `kinds.Kind`. It runs nothing: it only says what the instrument can do,
so the experiment, the bench and the form can talk about it. This is the DC source of the simulated
lock-in, `plugins/sim-lock-in`:

```python
--8<-- "plugins/sim-lock-in/sim_lock_in.py:kind-dc"
```

Every attribute is optional except `methods`:

- `label` is the name the app shows, text or one text per language ("en" is required). The bench and
  the form draw the kind from its label: no kind is written into the app, not even the source meter.
- `field_labels` gives a reading, a limit or the setting a name people read, `{name: text}`, each a
  text or one text per language ("en" required). The names must be ones the kind has: a reading,
  a limit or the setting. The bench and the forms show the label; a name without one is shown in the
  app's own words, or as written.
- `methods` are the calls an experiment may make, by name. The driver writes them with `channel`
  first.
- `readings` are what the bench can read: `(name, unit, method)`. The bench shows them next to the
  channel.
- `limits` are the names of the safety limits the kind understands, and `limit_units` gives each its
  unit, so the bench can draw the limits form.
- `setting` is what can be set by hand: `(name, unit, method)`. The bench shows a field for it.
- `at_end` lists the endings a run may give the channel, the first being the default: `"zero"`,
  `"keep"`, or both. The default is `("zero",)`. See [Roles and their settings](roles.md#endings).

A kind with a `setting` also says how its safe state works, as data:

- `level` is the method that reads the setting back. The SDK uses it to walk to a new value in
  steps: `max_step` and `step_delay`, when the kind lists them in `limits`, shape the walk.
- `bound` names the limit that the size of a value may not exceed (`max_level`). A value above it is
  refused before anything reaches the instrument. A walk to zero is always allowed.
- `zero` is the safe value, 0.0 unless you say otherwise.
- `safe` is, if the instrument needs it, a method of the driver that the SDK calls after the walk to
  `zero`, for example to switch the output off.

Why data and not code: the safety lives with the driver and its kind. An experiment cannot weaken
it, because it cannot change what the kind says.

A kind that is only read can be much shorter. The lock-in's kind lists its readings and says it
can only be kept on:

```python
--8<-- "plugins/sim-lock-in/sim_lock_in.py:kind-lockin"
```

## Channels with their own kinds {#channel-kinds}

A real instrument often plays several kinds. A lock-in is a reader, an oscillator, four DC outputs
and four voltmeter inputs. Give `channels` a mapping from each channel name to the kinds it plays,
and build the class on all of them:

```python
--8<-- "plugins/sim-lock-in/sim_lock_in.py:driver"
```

- The bench shows the instrument once, with each channel under it and its kinds.
- A channel can be picked only for a role of a kind it plays: `aux1` for a DC source, not for a
  voltmeter.
- `name` can be one text per language, as for an experiment.

The old form still works unchanged: `channels=("a", "b")`, a plain list of names, says every channel
plays every kind of the class. The simulated source meter above is written this way.

## Using a kind from another plugin {#other-plugin}

An experiment can use a kind that another plugin declared, though it cannot import it: each plugin
has its own environment. It declares its own copy of the kind, with the same name, and lists the
methods it calls. The lock-in sweep, a test experiment in another plugin, does it for the three
kinds of the simulated lock-in:

```python
--8<-- "packages/nanoapp-core/tests/plugins/lockin-sweep/lockin_sweep.py:kinds"
```

The app matches by name, and by the methods the experiment names:

- A driver plays a role when it has a kind with that name on the channel, and every method the
  experiment's copy lists.
- When a method is missing, the driver does not play the kind, and the form says which method is
  missing.
- The limits, the endings and the walk come from the driver's own kind, not from the copy. The
  experiment cannot weaken them.

Keep the copy short: the name, a label and the methods you call are enough.

## A fake for tests {#fake}

Never open a real instrument from a test. A test that opens a real session can switch a real output
on, and it fails on every computer that has no instrument. Test your driver, and the experiments
that use it, against a fake.

There are three ways, from the simplest.

- Use the SDK's `testing.SimSourceMeter()`. It is a three-channel source meter with a made-up
  transistor and a made-up diode: the gate on channel `a`, the drain on channel `b`, the diode on channel `c`. It remembers `voltages`, the
  present voltage of each channel, and `history`, every voltage it was asked for, in order.
- Make a fake by building on it and changing what you need. The test of the IV curve does this to
  make the current go over the limit: see the end of [Testing](testing.md#pytest).
- Write your own driver against a fake link. Your driver class talks to a link object, a serial port
  or a VISA session. In a test you give it a small class that answers like the instrument. The
  complete example in `help(nanoapp_sdk.driver)` does exactly that.

To use a driver of your own in a test, build the object, call its `connect` yourself, and give
`testing.run` the pair of the object and a channel name for each role, for example
`roles={"smu": (meter, "a")}`. `testing.run` uses the object as it is. It does not call `connect` or `disconnect` for
you. The second item of the pair is one of the names in your `channels`.

Check your limits too. The `limits` argument of `testing.run` has the same keys as the bench:
`max_voltage`, `max_step` and `step_delay`. With them you can test that a voltage that is too high is
refused, that a large step is walked in smaller ones, and that the channel ends at 0 V. See
[the reference](reference.md#testing-module).

Next: [roles and their settings](roles.md).
