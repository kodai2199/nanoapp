# Your first experiment

An IV curve: set a voltage, read the current, repeat. NanoApp writes the first version for you; you
change it. You need NanoApp, a text editor, and the network the first time. No instrument is needed.

## Make the plugin {#folder}

1. Open **Settings**{.ui} (<kbd>Ctrl ,</kbd>), then **Plugins**{.ui}, and press **New plugin…**{.ui}. The same button is on
   the **Experiments**{.ui} screen while it has no experiment.
2. Choose **IV curve**, type the name `Diode test` and press **Create**{.ui}.
3. A row **Diode test** appears and says **Preparing…**{.ui}. This fetches what the plugin needs, once. Wait
   for **Ready**{.ui}.
4. Press **Show folder**{.ui}.

![The New plugin dialog: the three examples, the name Diode test and the folder it will make](../assets/pictures/new-plugin.png)

The folder is your plugin:

| File | What it is |
|---|---|
| `iv_curve.py` | The experiment. This is the file you edit. |
| `test_iv_curve.py` | Its tests; they need no app and no instrument ([testing](testing.md)). |
| `pyproject.toml` | The plugin's name, what it needs and what it offers. |
| `uv.lock` | Written by the app: the exact version of every package. Leave it there. |

## Run it in the app {#app}

1. Without hardware, turn on the simulated instruments: in **Settings**{.ui}, set **Simulated instruments**{.ui} to
   **On**{.ui}.
2. On **Instruments**{.ui}, press **Add instrument**{.ui}, choose the simulated source meter (`SIM::1`) and add it.
   With a real source meter, add that instead.
3. Its channel `c` is a diode. Set its limits: **Maximum voltage**{.ui} `5`, **Largest jump**{.ui} `0.5`,
   **Wait between steps**{.ui} `0.05`, **Current limit (compliance)**{.ui} `10 mA`
   (the box starts in µA, so type the unit); then press **Confirm limits**{.ui}.
   At the default 1 µA the curve would turn flat ([Set the safety limits](../use/instruments.md#limits)).
4. On **Experiments**{.ui}, open **Diode test**, give `smu` the channel `c`, press **Confirm connections**{.ui} and then
   **Start**{.ui}.

![The form of Diode test: the connection and the three parameters](../assets/pictures/run-iv-form.png)

## Change it, reopen, start again {#edit}

Open `iv_curve.py` in your editor. Add a wait between setting the voltage and reading the current. The
new argument goes among the others:

```python
    wait: float = Param(0.1, unit="s", min=0, label="Wait"),
```

and the loop becomes:

```python
    for n in range(points):
        volts = start + (stop - start) * n / (points - 1)
        smu.set_voltage(volts)
        run.sleep(wait)
        run.emit(v=volts, i=smu.measure_current())
```

Save. The open app goes on with the code it had when it opened. **Close NanoApp and open it again**: the
form now has the field **Wait**. Press **Start**{.ui}; the new code runs.

Now leave a bracket open, save and reopen. On **Experiments**{.ui} the plugin's card, `diode-test`, says
**Cannot be opened**{.ui} and gives the file and the line, such as `iv_curve.py:14: SyntaxError: '(' was never closed`.
Correct the file, save and press **Prepare again**{.ui} on the card. That button is only for a plugin that could not be
read; one that was read is read again when NanoApp is reopened.

Reopening the app also closes the instruments. While you are writing a loop, try it
[from the terminal](#sync-run): that needs no reopening.

## The experiment file {#code}

`iv_curve.py`, as the app wrote it:

```python
--8<-- "packages/nanoapp-core/src/nanoapp_core/examples/iv-curve/iv_curve.py:imports"


--8<-- "packages/nanoapp-core/src/nanoapp_core/examples/iv-curve/iv_curve.py:experiment"
```

`@experiment` marks the function. Its first argument is always `run`, the object that talks to the
app while the experiment goes; here it records the points. Every other argument is a parameter or
an instrument.

Its `pyproject.toml`, without the line that says where the SDK comes from (the app writes that line) and
without the generated part:

```toml
--8<-- "packages/nanoapp-core/src/nanoapp_core/examples/iv-curve/pyproject.toml:project"
--8<-- "packages/nanoapp-core/src/nanoapp_core/examples/iv-curve/pyproject.toml:tools"
```

The SDK is the small library the plugin imports. `entries` names what the plugin offers: the function
`iv_curve` in `iv_curve.py`. If you rename the file or the function, write the new name there.

## Parameters {#params}

A parameter is a number, a whole number, a text, a switch or a file that the user fills in on the form
before **Start**{.ui}. Write it as an argument whose default is a `Param`:

- The type comes from the annotation: `float`, `int`, `bool`, `str` or `File`. It is required.
- The first value of `Param` is what the form shows.
- `unit` appears beside the field. `min` and `max` bound the value, both included; a value outside
  is refused before anything runs.
- `label` names the field and `help` is a sentence under it (fields side by side share one line of them). Without a
  `label` the argument's name is made readable: `vg_start` shows as "Vg start". The Italian texts are not written
  here: they go in `strings.toml` ([Labels in languages](languages.md)).

Inside the function a parameter is an ordinary value. Every signature is in the [API reference](api.md).

## Roles {#roles}

An experiment names what it needs, not an instrument. `smu: kinds.SourceMeter` is a **role**: one
channel that sets a voltage and reads voltage and current. On the **Instruments**{.ui} screen the user
adds instruments, and the experiment's form says which channel plays `smu`
([The instruments](../use/instruments.md)), so the experiment works on any source meter. A role argument
has no default.

The SDK applies the instruments' safety limits to every call, and when the experiment ends, however it
ends, the channel returns to 0 V. That is why the function ends with a comment. Other kinds, optional
roles and lists of channels: [Roles and their settings](roles.md) and the [reference](reference.md#kinds).

## Columns {#columns}

`columns` maps each recorded name to a unit; `Column("V", label=...)` adds a label for tables and
axes (without one the name is made readable). `run.emit(v=volts, i=amps)` records a point: the names must be
exactly the declared columns, and a missing or unknown one is an error that names it. A value is a
number, a text or a boolean.

A column of words has the unit `""`. This records a note beside each reading, over a list of voltages
written by hand:

```python
columns={"v": "V", "i": "A", "note": ""}
```

```python
    for volts in [0.0, 0.5, 1.0]:
        smu.set_voltage(volts)
        note = "off" if volts == 0 else "on"
        run.emit(v=volts, i=smu.measure_current(), note=note)
```

To wait, use `run.sleep(seconds)` and not `time.sleep`: Stop and Pause act during it
([Stop, Pause and time](pacing.md#sweep)).

## Plots {#plots}

`plots` lists the plots drawn during the run: `("v", "i")` puts `v` on the horizontal axis and `i` on
the vertical. More layouts, logarithmic axes included: [Columns and plots from the parameters](layout.md).

## Without the app: the terminal {#sync-run}

The `nanoapp` command does what the app does, in a terminal, and needs no reopening. Type it on Windows
in PowerShell, elsewhere in the terminal. A portable zip and winget need another path:
[The nanoapp command](../use/install.md#command). The commands that start with `uv` also need `uv`
([Install uv](index.md#uv)).

`nanoapp new` makes a plugin, like **New plugin…**{.ui}. It prints the folder it made. Go there with `cd`
followed by that folder, in quotes if it has spaces; the rest of this section is typed there. If you made
**Diode test** in the app, skip the first command and go to the folder that **Show folder**{.ui} opens.

```sh
nanoapp new iv-curve "Diode test"
```

`nanoapp run` needs to know which instruments to use. Save this in the plugin folder as
`instruments.toml`:

```toml title="instruments.toml"
[instruments.meter]                  # "meter" is a name you choose
plugin = "sim-source-meter"          # the plugin with the driver
address = "SIM::1"                   # where the instrument is
limits = { max_voltage = 5, current_limit = 0.01 }   # volts, amperes

[roles]
smu = "meter:c"                      # the role of the experiment = instrument:channel
```

- One `[instruments.NAME]` table for each instrument. `plugin` is a name from the list that
  `nanoapp plugins` prints.
- `address` is what the driver connects to: `SIM::1` for the simulated meter, a VISA resource name such as
  `GPIB0::24::INSTR` for a real one.
- `limits` holds for every channel of the instrument: `max_voltage` in volts, `current_limit` in amperes,
  and optionally `max_step` in volts and `step_delay` in seconds. A channel used by a run needs at least one
  limit. Without `current_limit` a source meter holds the current to 1 µA.
- `[roles]` says which channel plays each role. The role's name is the argument's name in the function.

```sh
nanoapp plugins
```

The app keeps the generated part of `pyproject.toml` up to date for itself, not in your folder. So after
you change the form (a parameter, a column, a role, a name or a label), `sync` writes it before
`nanoapp run`, before the tests and before you share the plugin. `check` only says whether it is current.
If the code has a mistake, `sync` prints it in one line with the file and the line number.

```sh
uv run python -m nanoapp_sdk sync
```

```text
pyproject.toml is already up to date
```

```sh
uv run python -m nanoapp_sdk check
```

```text
the manifest matches the code
```

```sh
nanoapp run diode-test --instruments instruments.toml --set points=20
```

`diode-test` is the folder's name: the name you gave, in small letters, with `-` for spaces.
`--set NAME=VALUE` changes a parameter; repeat it for more. The run prints a table with the columns `v (V)`
and `i (A)`, one row for each point, and ends with `done: 20 points`. Below about 0.3 V the current is the
simulator's noise, around 1 nA; above it the diode turns on. Ctrl+C is Stop. Nothing is saved unless you
ask ([Writing an analysis](analysis.md#app) saves runs).

Run the tests too:

```sh
uv run pytest
```

The tests in `test_iv_curve.py` describe the example as it was made. After you change a column, a parameter or a
name, change the tests that use it, or delete them; otherwise they fail.

### A plugin in another folder {#elsewhere}

`nanoapp new iv-curve "Diode test" --to lab` makes the plugin inside `lab`, a folder you already have, as
`lab/diode-test`, in place of NanoApp's plugins folder. Then either add it with **Add from a folder…**{.ui} in **Settings**{.ui},
**Plugins**{.ui}, after which the app and `nanoapp` both find it; or give `--plugins lab` to `nanoapp plugins`, `nanoapp instruments` and `nanoapp run`: the folder that
holds your plugins, or one plugin's own folder. It can be given more than once.
`--plugins` replaces the folders NanoApp looks in, so every plugin the run needs, the driver's included,
must then be under the folders you give.

## Common mistakes {#mistakes}

| What happens | What you see |
|---|---|
| A bracket or comma is missing | `iv_curve.py:14: SyntaxError: '(' was never closed`, or `invalid syntax` with a hint |
| A name is misspelt | `failed: NameError: name 'begin' is not defined (iv_curve.py, line 40)`, when the run reaches it |
| `run.emit` names a column that is not declared | `ValueError: unknown column 'volt'; the declared columns are: v, i` |
| A parameter has no type | `argument 'points': the type must be float, int, bool or str ...` |
| A voltage is beyond the limit | `LimitError: smu: -1000.0 V is beyond the limit of 5.0 V (max_voltage)` |
| The channel has no limits | `error: meter:c has no limits` |
| The function or file was renamed | `pyproject.toml, line 20: “iv_curve:iv_curve” is not in the plugin. If you renamed it, write the new name there.` |
| `nanoapp run` after changing the form without `sync` | `The manifest of “diode-test” no longer matches its code (differs in: parameters). Run “uv run python -m nanoapp_sdk sync” in …/diode-test.` |

Two things to know about your code:

- Code outside a function runs each time NanoApp opens, when it reads the plugin. Keep instruments, long
  calculations and loops inside the functions. A file that has not finished loading after 60 seconds is
  stopped and named.
- The app runs a copy of your folder and deletes it later, so a file that your code writes beside itself
  is lost. Record what you want to keep with `run.emit` or `run.log`: both are saved in the run's folder.
  Reading a data file beside the code is fine: `Path(__file__).parent / "table.csv"` gives the file as it
  was when the plugin was read.

Next: [test it](testing.md), then [write a driver](driver.md).
