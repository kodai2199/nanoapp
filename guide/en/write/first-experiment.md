# Your first experiment

An IV curve: set a voltage, wait, read the current, repeat over a list of voltages. The app draws
current against voltage as the points arrive. The experiment is one function with about ten lines of
logic. Commands run in a terminal inside the plugin folder; `uv` must be installed
([A plugin is a folder](index.md#uv)).

## Make the folder {#folder}

```sh
mkdir iv-curve
cd iv-curve
```

Create `pyproject.toml`:

```toml
[project]
name = "iv-curve"
version = "0.1.0"
requires-python = ">=3.11"
dependencies = ["nanoapp-sdk>=0.6,<0.7"]

[dependency-groups]
dev = ["pytest>=8"]

[tool.uv]
package = false

[tool.pytest.ini_options]
pythonpath = ["."]

[tool.nanoapp]
entries = ["iv_curve:iv_curve"]
```

- `name` is how the app lists the plugin.
- `dependencies` holds what the plugin imports: the SDK, any release of its 0.6 line.
- `dev` holds what only the author needs: `pytest`.
- `package = false` marks a folder of scripts, not a package to install. `pythonpath` lets `pytest`
  find the file.
- `entries` names what the plugin offers: the function `iv_curve` in `iv_curve.py`.

`uv sync` writes `uv.lock` and `.venv` and installs the SDK and `pytest`. Keep `uv.lock` with the
plugin: it rebuilds the same environment on every computer.

```sh
uv sync
```

### The SDK from a checkout {#sdk-checkout}

To try the plugin against the SDK of a repository copy (a newer one, say), leave `pyproject.toml`
alone and add the folder to one command. Nothing is written to `uv.lock`; the same works for `pytest`
and `run`.

```sh
uv run --with-editable /home/ada/nanoapp/packages/nanoapp-sdk python -m nanoapp_sdk check
```

The first-party plugins in the repository take the SDK from a path in their `pyproject.toml`, because
they live beside it. Do not copy that line.

## The experiment file {#code}

`iv_curve.py`:

```python
--8<-- "plugins/iv-curve/iv_curve.py:imports"


--8<-- "plugins/iv-curve/iv_curve.py:experiment"
```

`@experiment` marks the function. Its first argument is always `run`, the object that talks to the
app while the experiment goes: points, log lines, progress. Every other argument is a parameter or
an instrument.

## Parameters {#params}

A parameter is a number, a whole number, a text, a switch or a file that the user fills in on the form
before **Start**{.ui}. Write it as an argument whose default is a `Param`:

- The type comes from the annotation: `float`, `int`, `bool`, `str` or `File`.
- The first value of `Param` is what the form shows.
- `unit` appears beside the field. `min` and `max` bound the value, both included; a value outside
  is refused before anything runs.
- `label` names the field and `help` is the sentence under it. Both can be given per language
  ([Labels in several languages](languages.md)). Without a `label` the argument's name is made
  readable: `vg_start` shows as "Vg start".

Inside the function a parameter is an ordinary value. Every signature is in the [API reference](api.md).

`limit` shows what `help` is for. The source meter reads the current but does not stop it, so the
experiment compares every reading with `limit` and ends the sweep above it. Say in `help` what a
parameter does and what it does not.

## Roles {#roles}

An experiment names what it needs, not an instrument. `smu: kinds.SourceMeter` is a **role**: one
channel that sets a voltage and reads voltage and current. On the **Bench**{.ui} screen the user
decides which channel plays `smu` ([The bench](../use/bench.md)), so the experiment works on any
source meter.

A role argument has no default. The three methods of a source meter, `set_voltage(volts)`,
`measure_voltage()` and `measure_current()`, take no channel, because the role already stands for
one, and take positional values only: `smu.set_voltage(volts=volts)` fails.

The SDK does two things around every call:

- The bench's safety limits apply. A voltage above `max_voltage` raises `LimitError` before it reaches
  the instrument, and a large step is walked in smaller ones.
- When the experiment ends, however it ends, the channel returns to 0 V under the same limits. That
  is why the function ends with a comment.

Other kinds, optional roles and lists of channels: [Roles and their settings](roles.md) and the
[reference](reference.md#kinds).

## Columns and plots {#columns}

`columns` maps each recorded name to a unit; `Column("V", label=...)` adds a label for tables and
axes (without one the name is made readable, `vg_start` shows as "Vg start"). `run.emit(v=volts, i=amps)` records a point: the names must be
exactly the declared columns, and a missing or unknown one is an error that names it. A value is a
number, a text or a boolean.

NanoApp appends one column to every point, `elapsed`: seconds since the run began, pauses included.
It is the only reserved name, and a plot cannot use it. For current against time, declare and emit a
time column of your own ([reference](reference.md#names)).

`plots` lists the plots drawn during the run: `("v", "i")` puts `v` on the horizontal axis and `i` on
the vertical. `Plot("v", "i", log_y=True)` draws the absolute value on a logarithmic axis, as a transfer
curve is read. More layouts: [Columns and plots from the parameters](layout.md).

## Stop and Pause checkpoints {#checkpoints}

**Stop**{.ui} and **Pause**{.ui} act at a **checkpoint**, not in the middle of a line. Every call to
`run` (`emit`, `log`, `progress`, `sweep`, `sleep`) is a checkpoint, and so is every instrument
call. A long wait is one all the way through: `run.sleep(settle)` ends early on Stop, and paused time
does not count. Use `run.sleep`, never `time.sleep`.

- **Pause** holds the experiment at the next checkpoint until **Resume**{.ui}.
- **Stop** raises `Aborted` at the next checkpoint and the channel returns to 0 V. `Aborted` is not an
  ordinary error: `except Exception` does not catch it, and it should not be caught. Clean up in
  `finally`.

A loop with no `run` call and no instrument call needs `run.check()` inside, or Stop waits for the
loop to end.

### Readings paced in time {#time}

An experiment that reads every few seconds for a while, instead of sweeping a value, needs the point
count and a wait. The count is the duration over the interval plus one, because there is a reading at
0 s and another at the end. Use `round`, not `int` (`0.3 / 0.1` is `2.9999999999999996`), and give the
interval a `min` in its `Param` so it cannot be zero. `run.progress(done, total)` tells the app how far
the run is; `run.sweep` does it for you, a loop of your own calls it, as the IV curve does. A fragment,
assuming `duration` and `interval` are parameters in seconds, `smu` a source-meter role and `i` the
only column:

```python
points = round(duration / interval) + 1
for n in range(points):
    run.emit(i=smu.measure_current())
    run.progress(n + 1, points)
    if n < points - 1:
        run.sleep(interval)
```

Each reading takes time of its own, so the real spacing exceeds `interval`; `elapsed` records when
each point was taken.

## Sync, run, see it in the app {#sync-run}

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
columns, plot and the five parameters. It is generated: do not edit it.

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
         0.5   2.50086e-06
         0.6   9.92971e-05
         0.7   0.000938185
         0.8    0.00244333
         0.9     0.0041673
done: 20 points
```

One row per point, and a last line saying how it ended. Below about 0.3 V the current is the
simulator's noise, around 1 nA; then it turns on steeply and above 0.7 V bends toward a straight line,
the 50 ohm series resistance of the made-up diode.

The simulated meter has three independent channels: `a` and `b` are the gate and drain of a made-up
transistor, `c` a diode to ground. Without `--role`, `smu` gets `a`, the gate, which only leaks about
1 pA per volt, so the table shows noise. The simulator and its limits are described in
[Testing](testing.md); a real curve needs a real source meter on the bench.

Ctrl+C is Stop. With `settle=1` there is a second between points, enough to try it:

```sh
uv run python -m nanoapp_sdk run --set settle=1
```

```text
       v (V)         i (A)
          -1   9.40715e-10
       -0.95  -1.39753e-09
stopped: 2 points; the instruments are at their safe state
```

A value the form would refuse is refused here, and nothing runs:

```sh
uv run python -m nanoapp_sdk run --set points=1
```

```text
error: parameter 'points' must be between 2 and 10000; got 1
```

To see it in the app, open **Settings**{.ui}, **Plugins**{.ui}, press **Add from a folder…**{.ui} and
choose the folder: it is used where it is, so edits take effect after **Refresh**{.ui} (see
[Plugins in Settings](../use/plugins.md#add-folder)). Alternatively copy the folder, without `.venv`
and with `uv.lock`, into the `plugins` folder ([Where the app looks](index.md#where)). `IV curve`
appears on the **Experiments**{.ui} screen. The first opening prepares the environment, which takes a
moment. Then give `smu` a channel on the **Bench**{.ui} screen and run it like any experiment
([A run](../use/run.md)).

If the screen says a plugin cannot be read, `check` in its folder says what is missing; press
**Refresh**{.ui} after fixing it.

Next: [test it](testing.md) without the app.
