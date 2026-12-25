# A driver

An experiment asks for a **kind**, such as a source meter. A **driver** connects that kind to a real
instrument. Write one for an instrument the app does not know; experiments written for the kind then run
on it unchanged.

!!! abstract "At a glance"
    - A driver is a class built on one or more kinds, marked `@driver`; the plugin's entry names the class.
    - Methods take `channel` first; the experiment calls them without it.
    - `connect` opens the link and changes nothing on the instrument.
    - Keep a driver in a plugin of its own: a mistake then stops only that instrument.

## Start from one that works {#start}

In **Settings**{.ui}, **Plugins**{.ui}, press **New plugin…**{.ui}, choose **Pretend meter**, type `My meter` and press
**Create**{.ui}. In a terminal the same is:

```sh
nanoapp new pretend-meter "My meter"
```

It is a complete source meter with one channel, and no cable: the class `Link` stands in for the cable
and the instrument behind it, with a 10 MΩ resistor on the output. `pretend_meter.py`, whole:

```python
--8<-- "packages/nanoapp-core/src/nanoapp_core/examples/pretend-meter/pretend_meter.py"
```

Try it before you change it. In the app, turn on **Simulated instruments**{.ui} (it is declared
`simulated=True`), press **Add instrument**{.ui} on **Instruments**{.ui} and choose **My meter**. An open
app lists a new driver after **Refresh**{.ui} on the plugin's row in **Settings**{.ui}. From a terminal, go to the folder that
`nanoapp new` printed, save this as `meter.toml` and run the IV curve of
[your first experiment](first-experiment.md#sync-run) on it:

```toml title="meter.toml"
[instruments.meter]
plugin = "my-meter"              # the folder's name, as `nanoapp plugins` lists it
address = "PRETEND::1"
limits = { max_voltage = 5, current_limit = 1e-6 }

[roles]
smu = "meter:main"               # "main" is the driver's channel
```

```sh
nanoapp instruments meter.toml
nanoapp run diode-test --instruments meter.toml --set points=5
```

The first command connects, prints the instrument's answer to `identify` and disconnects.

## Replace Link with your instrument {#replace}

1. Write your own `Link` with `write(command)`, `query(command)` (the answer, without the line ending),
   `close()` and its `ADDRESS`, over VISA or a serial port. `Link(address)` must raise `ConnectionError`
   when nothing answers there.
2. Change the commands in `PretendMeter` to your instrument's, and what `discover` lists.
3. Remove `simulated=True`, so that its runs count as real ones. Keep it as long as the link only pretends.
4. Rename the class and the `name` if you like. A new class or file name must also be written in
   `entries` in `pyproject.toml`.

A link that needs a library, such as `pyvisa`, is added to the plugin with `uv add pyvisa`, typed in its
folder; the app fetches it the next time it opens.

The plugin's `test_pretend_meter.py` drives the output of the pretend link. Its tests skip themselves once
`Link.ADDRESS` is not `PRETEND::1`: test a real driver against a fake of its own ([below](#fake)).

After a change to the declaration (name, channels, kinds), write the generated part again before
`nanoapp` or the tests use it, typed in the plugin's folder:

```sh
uv run python -m nanoapp_sdk sync
uv run pytest
```

The app reads a plugin once, when it opens. **Close NanoApp and open it again** after you edit a driver:
**Refresh**{.ui} reconnects the instruments but reads no file again. If NanoApp runs from a copy of its
repository and you edit a driver under its `plugins` folder while that instrument is connected, reopen the
app as well.

## Kind and channels {#kind}

A **kind** lists what an experiment can ask of an instrument. The SDK has three:

- `kinds.SourceMeter`: one channel sets a voltage and reads voltage and current
  (`set_voltage`, `measure_voltage`, `measure_current`, `set_current_limit`). The safety limits (largest voltage, largest
  step, wait between steps, current limit) belong to it, and it returns the channel to 0 V at the end of a run.
- `kinds.Raw`: a whole instrument spoken to in its own commands, `write(command)` and `query(command)`.
  Nothing is checked, so raw commands bypass the limits, and there is no safe state. Each call is
  written to the run log as `raw write: <command>` or `raw query: <command>`.
- `kinds.TemperatureController`: one channel sets a temperature and reads it back. The driver writes
  `set_temperature(channel, kelvin)`, `read_temperature(channel)` and `read_setpoint(channel)`, which all
  three are needed. Its limits are the largest temperature (`max_temperature`, in K) and the largest rate
  (`max_rate`, in K/min); a set point beyond the first is refused, and the second walks it in steps.
  `read_setpoint` asks the controller for the set point in force, because a walk starts from there. While
  the control loop is on, do not answer the sample's temperature, which may be far from it; with the loop
  off, answer the measured temperature. The kind has no safe state: at the end of a run the controller
  is kept where it is. `testing.SimCryostat` is its simulated driver.

A plugin can declare more kinds (lock-in, voltmeter): see [A kind of your own](#own-kind).

The driver class builds on a kind and writes its methods with `channel` first, because one instrument
often has several channels: `set_voltage(self, channel, volts)`. The experiment writes the call without
it; the form already chose it. `@driver` takes:

- `name`: what the app shows, as text or one text per language ([Labels in several languages](languages.md)).
- `channels`: the names of the instrument's channels, for example `("a", "b")`, all different. The user
  gives a role a channel by one of them.
- `simulated=True`: the driver only pretends. The app tags it **Simulated**{.ui}.

## Two channels {#two-channels}

With more than one channel, every method uses `channel` to say which one it means, and anything the
driver remembers is kept for each channel. A fragment for an instrument whose commands count the
channels as 1 and 2:

```python
NUMBER = {"a": 1, "b": 2}


@driver(name="Acme P200", channels=("a", "b"))
class AcmeP200(kinds.SourceMeter):
    def connect(self, address):
        self.link = Link(address)
        self.on = {"a": False, "b": False}

    def set_voltage(self, channel, volts):
        self.link.write(f":SOUR{NUMBER[channel]}:VOLT {volts}")
        if volts != 0.0 and not self.on[channel]:
            self.link.write(f":OUTP{NUMBER[channel]} ON")
            self.on[channel] = True
```

Send the current limit, ask for readings and ask whether the output is on for that channel too.

## The methods {#methods}

The app builds the class with no arguments, so `__init__` cannot rely on any. Setting up goes in the
methods the app calls:

- `connect(self, address)`, required. Opens the link at `address`, typed by the user or chosen from
  `discover`. If nothing answers, raise `ConnectionError(f"nothing answers at {address}")`; the app shows
  the message beside the instrument.
- `identify(self)`, optional. Returns one line, usually the answer to `*IDN?`. The app shows it as the
  instrument's name and asks again from time to time while idle, to see whether the instrument is still
  there, so it must be quick and change nothing.
- `disconnect(self)`, optional. Lets go of the link. It does not need to change the voltage: the kind
  does that when a run ends.
- `discover(self)`, optional. Returns the instruments found, each an address or a pair of address and
  description, so the app can offer a list when the user adds an instrument. It needs no connection and
  must answer within a few seconds: after 15 s the app gives up on the driver.

A setter sends one level and returns: the SDK does the steps, so do not ramp inside it.

At the end of a run a source is walked to 0 V and its output stays on, holding 0 V. That is its safe state: the
driver has no need to switch the output off.

To say something, use `print`: it cannot fail, also when the app is gone. Never write to the raw file descriptors
(`os.write(1, ...)`, a C library's own output): such a write can fail and stop the walk to zero.

Closing the instruments is a zero. With the Keithley driver it also switches off a source that someone set by hand to 0 A
on a channel a role uses.

`set_current_limit` is the first call of a run, before the first voltage. `measure_voltage` has to be
honest: before the first `set_voltage` of a run the kind asks it where the channel stands and walks from
there.

The app connects an instrument as soon as the project opens, before anyone has chosen a voltage. So
`connect` opens the link and asks who is there, nothing more: never switch an output on, reset the
instrument or set a level there. That belongs to `set_voltage`. Raise
`kinds.LimitError` there only before anything is sent, and let any other failure through.

A class with callable `write` and `query` plays `kinds.Raw` without building on it:

```python
@driver(name="Acme T100", channels=("ctrl",))
class AcmeT100:
    def connect(self, address): ...
    def write(self, command): ...  # send `command`
    def query(self, command): ...  # send `command`, return the answer as text
```

A mistake in the declaration is refused when the file loads, with a message that names file and line and
says what to write. The simulated source meter that ships with NanoApp builds on the SDK's simulator,
which supplies the methods, and adds an address, a seed and `discover`:

```python
--8<-- "plugins/sim-source-meter/sim_source_meter.py"
```

## A kind of your own {#own-kind}

A kind is a small class on `kinds.Kind`. It runs nothing: it says what an instrument can do, so
experiments, the instruments and forms can talk about it. This is the DC source of the simulated lock-in,
`plugins/sim-lock-in`:

```python
--8<-- "plugins/sim-lock-in/sim_lock_in.py:kind-dc"
```

Every attribute is optional except `methods`:

- `label`: the name the app shows, as text or one text per language (`"en"` required). The instruments and
  forms draw a kind from its label; no kind is written into the app, not even the source meter.
- `field_labels`: `{name: text}` for the readings, limits and settings of the kind, each a text or one
  text per language (`"en"` required). A name without one is shown in the app's own words or as written.
- `methods`: the calls an experiment may make, by name. The driver writes them with `channel` first.
- `readings`: what the instruments can read, as `(name, unit, method)`; shown beside the channel.
- `limits` and `limit_units`: the safety limits the kind understands and the unit of each, so the instruments
  can draw the limits form.
- `setting`: what can be set by hand, as `(name, unit, method)`; the instruments show a field for it.
- `at_end`: the values a run may give the channel, the first being the default: `"zero"`, `"keep"` or
  both. Default `("zero",)`. See [Roles and settings](roles.md#at-end).

A kind with a `setting` also describes its safe state as data:

- `level`: the method that reads the setting back. The SDK walks to a new value in steps, shaped by
  `max_step` and `step_delay` when the kind lists them in `limits`.
- `bound`: the limit that a value may not exceed (`max_level`). A larger value is refused before
  anything reaches the instrument; a walk to zero is always allowed.
- `zero`: the safe value, 0.0 unless given.
- `safe`: if the instrument needs it, a method the SDK calls after walking to `zero`, such as switching
  the output off.

The safe state is data so that the experiment cannot weaken it: it cannot change what the kind says.

A kind that only reads is much shorter. The lock-in's lists its readings and allows only the value
`"keep"`:

```python
--8<-- "plugins/sim-lock-in/sim_lock_in.py:kind-lockin"
```

## Channels with their own kinds {#channel-kinds}

A real instrument often plays several kinds. A lock-in is a reader, an oscillator, four DC outputs and
four voltmeter inputs. Give `channels` a mapping from each channel name to the kinds it plays, and build
the class on all of them:

```python
--8<-- "plugins/sim-lock-in/sim_lock_in.py:driver"
```

- The instruments show the instrument once, each channel under it with its kinds.
- A channel can be picked only for a role of a kind it plays: `aux1` for a DC source, not a voltmeter.
- `name` can be one text per language.

The plain form `channels=("a", "b")` still works and means every channel plays every kind of the class;
the simulated source meter above is written that way.

## Using a kind from another plugin {#other-plugin}

An experiment can use a kind declared in another plugin without importing it: each plugin has its own
environment. It declares its own copy of the kind, with the same name, and lists the methods it calls.
The lock-in sweep, a test experiment in another plugin, does this for the three kinds of the simulated
lock-in:

```python
--8<-- "packages/nanoapp-core/tests/plugins/lockin-sweep/lockin_sweep.py:kinds"
```

The app matches by name and by the methods the experiment names:

- A driver plays the role if it has a kind of that name on the channel and every method the copy lists.
- If a method is missing, the driver does not play the kind, and the form says which method is missing.
- Limits, `at_end` and the walk come from the driver's own kind, never from the copy; the experiment
  cannot weaken them.

Name, label and the methods called are enough in a copy.

## Switches on the channel card {#switches}

A driver can add on/off options to each channel's card on **Instruments**. `switches` in the decorator maps a name to
`Switch(label, help=None, default=False)`; label and help are text, or one text per language. At most 4, and a name is a
Python name. The Keithley drivers have one, a check that the output is still on:

```python
--8<-- "plugins/keithley/keithley/base.py:switch"
```

```python
@driver(name="Keithley 2612", channels=("a", "b"), switches=OUTPUT_CHECK)
```

The driver reads the user's choice as `self.switches[channel][name]`, a `bool`, and not before `connect` has run. When an
output has gone off, `raise OutputOff(channel)` fails the run with "The <role>'s output was switched off during the run", naming the role the channel was picked for, and walks every channel to zero:

```python
--8<-- "plugins/keithley/keithley/base.py:checked"
```

A switch changes how the driver behaves; it does not reach the experiment's form. A wrong declaration (not a dict, more
than 4, a bad name, a `default` that is not a `bool`) is a `DeclarationError` when the file loads.

## Testing a driver {#fake}

Tests never open a real instrument: a real session can switch a real output on and fails on every
computer without the instrument. [Testing](testing.md) covers the simulated source meter and fakes
built on it, the `testing.start` arguments (`roles`, `limits`).

To run a driver of your own, build the object, call `connect` yourself and hand `testing.start` a pair
of object and channel for each role, for example `roles={"smu": (meter, "a")}`. `testing.start` uses the
object as it is and calls neither `connect` nor `disconnect`. The second item is one of the driver's
`channels`. Give the class a small fake of the link (a serial port, a VISA session) that answers like the
instrument; the example in `help(nanoapp_sdk.driver)` does exactly that.

Next: [roles and settings](roles.md).
