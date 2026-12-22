# Your first experiment

An IV curve: set a voltage, read the current, repeat over a list of voltages. The app draws
current against voltage as the points arrive. The experiment is one function with a loop of four lines.
Running it on the command line takes eight ideas: a folder, a function, parameters, a role, columns, plots, a
manifest and a run; seeing it in the app takes two more, adding the plugin and giving its role a channel on
the Instruments. Commands run in a terminal inside the plugin folder; `uv` and `git` must be installed
([A plugin is a folder](index.md#uv)).

## Make the folder {#folder}

```sh
mkdir iv-curve
cd iv-curve
```

Create `pyproject.toml`:

```toml
--8<-- "packages/nanoapp-core/src/nanoapp_core/examples/iv-curve/pyproject.toml:project"
nanoapp-sdk = { git = "https://github.com/kodai2199/nanoapp", subdirectory = "packages/nanoapp-sdk" }
--8<-- "packages/nanoapp-core/src/nanoapp_core/examples/iv-curve/pyproject.toml:tools"
```

- `name` is how the app lists the plugin.
- `dependencies` holds what the plugin imports: the SDK, any release in the range written there.
- `[tool.uv.sources]` says where `uv` gets the SDK from: its repository on GitHub, which `uv` fetches with `git`. Keep the line
  until the release you need is on PyPI; to use a copy of the repository on your disk instead, see
  [The SDK from a checkout](testing.md#sdk-checkout).
- `dev` holds what only the author needs: `pytest`.
- `package = false` marks a folder of scripts, not a package to install. `pythonpath` lets `pytest`
  find the file.
- `entries` names what the plugin offers: the function `iv_curve` in `iv_curve.py`.

`uv sync` fetches the SDK, writes `uv.lock` and `.venv` and installs the SDK and `pytest`. Keep `uv.lock`
with the plugin: it rebuilds the same environment on every computer.

```sh
uv sync
```

## The experiment file {#code}

`iv_curve.py`:

```python
--8<-- "packages/nanoapp-core/src/nanoapp_core/examples/iv-curve/iv_curve.py:imports"


--8<-- "packages/nanoapp-core/src/nanoapp_core/examples/iv-curve/iv_curve.py:experiment"
```

`@experiment` marks the function. Its first argument is always `run`, the object that talks to the
app while the experiment goes; here it records the points. Every other argument is a parameter or
an instrument.

## Parameters {#params}

A parameter is a number, a whole number, a text, a switch or a file that the user fills in on the form
before **Start**{.ui}. Write it as an argument whose default is a `Param`:

- The type comes from the annotation: `float`, `int`, `bool`, `str` or `File`.
- The first value of `Param` is what the form shows.
- `unit` appears beside the field. `min` and `max` bound the value, both included; a value outside
  is refused before anything runs.
- `label` names the field and `help` is the sentence under it. Without a `label` the argument's name is
  made readable: `vg_start` shows as "Vg start". The Italian texts are not written here: they go in
  `strings.toml` ([Labels in languages](languages.md)).

Inside the function a parameter is an ordinary value. Every signature is in the [API reference](api.md).

## Roles {#roles}

An experiment names what it needs, not an instrument. `smu: kinds.SourceMeter` is a **role**: one
channel that sets a voltage and reads voltage and current. On the **Instruments**{.ui} screen the user
decides which channel plays `smu` ([The instruments](../use/instruments.md)), so the experiment works on any
source meter. A role argument has no default.

The SDK applies the instruments' safety limits to every call, and when the experiment ends, however it
ends, the channel returns to 0 V. That is why the function ends with a comment. Other kinds, optional
roles and lists of channels: [Roles and their settings](roles.md) and the [reference](reference.md#kinds).

## Columns {#columns}

`columns` maps each recorded name to a unit; `Column("V", label=...)` adds a label for tables and
axes (without one the name is made readable). `run.emit(v=volts, i=amps)` records a point: the names must be
exactly the declared columns, and a missing or unknown one is an error that names it. A value is a
number, a text or a boolean.

## Plots {#plots}

`plots` lists the plots drawn during the run: `("v", "i")` puts `v` on the horizontal axis and `i` on
the vertical. More layouts, logarithmic axes included: [Columns and plots from the parameters](layout.md).

Waiting between points, and how Stop and Pause act: [Stop, Pause and time](pacing.md#sweep).

## Manifest, run, see it in the app {#sync-run}

`sync` writes the manifest from the code, and `check` confirms it is current:

```sh
uv run python -m nanoapp_sdk sync
```

```text
pyproject.toml updated
```

```sh
uv run python -m nanoapp_sdk check
```

```text
the manifest matches the code
```

`pyproject.toml` now has a block between `# >>> nanoapp` and `# <<< nanoapp` with the name, role,
columns, plot and the three parameters: the manifest. It is generated: do not edit it.

`run` executes the experiment with no app, on the SDK's simulated source meter, and touches nothing
real. `--role smu=c` gives the role channel `c` of that meter, a diode; `--set` changes a parameter,
and 20 points keep the output short:

```sh
uv run python -m nanoapp_sdk run --role smu=c --set points=20
```

```text
       v (V)         i (A)
          -1   9.41705e-10
        -0.9  -1.39659e-09
        -0.8  -6.79724e-10
        -0.7   3.70494e-10
        -0.6  -1.01636e-09
        -0.5    -7.213e-11
        -0.4   1.79186e-10
        -0.3  -8.31109e-10
        -0.2  -1.30905e-09
        -0.1   1.93878e-10
           0    9.9325e-10
         0.1  -6.46513e-10
         0.2  -3.10763e-10
         0.3   2.74256e-09
         0.4   5.19436e-08
         0.5         1e-06
         0.6         1e-06
         0.7         1e-06
         0.8         1e-06
         0.9         1e-06
done: 20 points
```

One row per point, and a last line saying how it ended. Below about 0.3 V the current is the
simulator's noise, around 1 nA; then it turns on steeply. From 0.5 V the column reads `1e-06` and goes no
higher: a source meter holds the current to its **current limit**, 1 µA unless the instruments set another, and the
simulated diode would draw more. On a real instruments you set the limit per channel ([The instruments](../use/instruments.md#limits)).

The simulated meter has three independent channels: `a` and `b` are the gate and drain of a made-up
transistor, `c` a diode to ground. Without `--role`, `smu` gets `a`, the gate, which only leaks about
10 pA per volt, so the table shows noise. The simulator and its limits are described in
[Testing](testing.md); a real curve needs a real source meter on the instruments.

A value the form would refuse is refused here, and nothing runs. Ctrl+C is Stop ([Stop, Pause and time](pacing.md)).

To see it in the app, open **Settings**{.ui}, **Plugins**{.ui}, press **Add from a folder…**{.ui} and
choose the folder: it is used where it is, so edits take effect after **Refresh**{.ui} (see
[Plugins in Settings](../use/plugins.md#add-folder)). Alternatively copy the folder, without `.venv`
and with `uv.lock`, into the `plugins` folder ([Where the app looks](index.md#where)). `IV curve`
appears on the **Experiments**{.ui} screen, in English whatever the app's language until a `strings.toml`
adds translations ([Labels in languages](languages.md)). The first opening prepares the environment, which
takes a moment. Then give `smu` a channel on the **Instruments**{.ui} screen and run it like any experiment
([A run](../use/run.md)). Without hardware, turn on the simulated instruments there and give `smu` the
channel `c` of the simulated source meter, the diode used above ([Try it with simulated
instruments](../use/instruments.md#simulated)).

If the screen says a plugin cannot be read, `check` in its folder says what is missing; press
**Refresh**{.ui} after fixing it.

Next: [test it](testing.md) without the app.
