# Your first experiment

You will write an IV curve: set a voltage, wait a moment, read the current, and do it again for a
list of voltages. The app draws current against voltage as the points arrive. The whole experiment
is one function with about ten lines of logic.

You need `uv` first: see [A plugin is a folder](index.md#uv). Every command below runs in a terminal
inside the plugin folder.

## Make the folder {#folder}

Make an empty folder named `iv-curve` and go into it.

```sh
mkdir iv-curve
cd iv-curve
```

Put a file named `pyproject.toml` in it:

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

What each part says:

- `name` is the name of the plugin. The app lists plugins by it.
- `requires-python` is the oldest Python the plugin runs on.
- `dependencies` is what the plugin imports. Your code needs only the SDK, `nanoapp-sdk`. `>=0.6,<0.7` takes it from PyPI, any release of the 0.6 line.
- `dev` holds what only you need while you work: `pytest`.
- `package = false` says this is a folder of scripts, not a package to install.
- `pythonpath` lets `pytest` find your file.
- `entries` names what the plugin offers: the function `iv_curve` in the file `iv_curve.py`.

Now make the environment. This writes `uv.lock` and a `.venv` folder, and installs the SDK and
`pytest` into it.

```sh
uv sync
```

`uv.lock` records the exact versions, so the same environment is built again on every computer: keep it with the plugin.

### The SDK from a checkout {#sdk-checkout}

To try the plugin against the SDK in a copy of the NanoApp repository (a newer one than the one published, say), do not change
the `pyproject.toml`. Add the folder to a single command:

```sh
uv run --with-editable /home/ada/nanoapp/packages/nanoapp-sdk python -m nanoapp_sdk check
```

The same works for `pytest` and for `run`. Nothing is written to `uv.lock`. The first-party plugins in the repository
(`plugins/`) still take the SDK from a path in their `pyproject.toml`, until the SDK is published; do not copy that line
into your own plugin.

## The experiment file {#code}

Put a file named `iv_curve.py` in the folder, with this inside. The next sections go through it.

```python
--8<-- "plugins/iv-curve/iv_curve.py:imports"


--8<-- "plugins/iv-curve/iv_curve.py:experiment"
```

The line that starts with `@experiment` marks the function below it as an experiment. Its first
argument is always called `run`. It is the object you talk to while the experiment goes: you tell it
about a point, a log line or progress. Every other argument is either an instrument or a
parameter.

## Parameters {#params}

A parameter is a number, a whole number, a text or a switch that the user fills in on the form
before pressing **Start**{.ui}. You write one as an argument with a `Param` for a default value:

- The type comes from the annotation: `float`, `int`, `bool` or `str`.
- The first value of `Param` is what the form shows at the start.
- `unit` is shown beside the field. `min` and `max` are the smallest and the largest value the form
  accepts, both included. A value outside them is refused before anything runs.
- `label` is the name of the field and `help` is the sentence under it. Both can be given in several
  languages: see [Labels in several languages](languages.md).

The IV curve has five: `start`, `stop`, `points`, `limit` and `settle`. Inside the function they are
ordinary values: `points` is the number you gave, not a field.

Look at `limit`. The source meter measures what flows, but it does not stop the current by itself.
So the experiment checks every reading against `limit` and stops the sweep when one is above it.
Its `help` text says so. Say plainly in `help` what a parameter does and what it does not.

## Roles {#roles}

An experiment does not name an instrument. It says what it needs. Here that is
`smu: kinds.SourceMeter`: one channel that sets a voltage and reads voltage and current. The name
`smu` is a **role**. The experiment uses the role; the user decides, on the **Bench**{.ui} screen,
which channel of which instrument plays it. The same experiment then works on any source meter.
See [The bench](../use/bench.md).

A role argument has no default. A source meter has three methods: `set_voltage(volts)`,
`measure_voltage()` and `measure_current()`. You call them with no channel: the role already
stands for one. You write them with positional values only: `smu.set_voltage(volts)` works,
`smu.set_voltage(volts=volts)` does not.

Two things happen for you:

- The safety limits of the bench apply to every call. A voltage above `max_voltage` raises a
  `LimitError` before anything reaches the instrument, and a large step is walked in smaller ones.
- When the experiment ends, however it ends, the SDK sets the channel back to 0 V, under the same
  limits. This is why the end of the function has only a comment. You do not need to do it.

The list of kinds is in [the reference](reference.md#kinds).

## Columns and plots {#columns}

The columns are what the experiment records. In `@experiment`, `columns` maps a name to a unit.
`Column("V", label=...)` gives a unit and also a label, which the app uses in tables and on the
plot axes. Without a label the app shows the name.

You record a point with `run.emit(v=volts, i=amps)`. The names must be exactly the declared columns:
a missing or an unknown one is an error that names it. A value is a number, a text or `True` or
`False`. NanoApp adds one column of its own to every point, `elapsed`: the seconds since the run began,
pauses included. It comes after your columns, with the unit `s`.

`elapsed` is the only name the SDK reserves. A column called `elapsed` in `columns` is refused with
a `DeclarationError`, and `run.emit(elapsed=...)` is an error too, because it is not one of your
columns. (Names are case-sensitive: `Elapsed` is accepted, but it only confuses people.) A plot
cannot use it either: the names in `plots` must be columns you declared, so `("elapsed", "i")` is
refused. If you want current against time, declare a time column of your own and emit it. See
[Readings paced in time](#time).

`plots` lists the plots drawn while the run goes. `("v", "i")` is current against voltage: the first
name is the horizontal axis, the second the vertical one. For a logarithmic axis write
`Plot("v", "i", log_y=True)`: the plot then draws the absolute value, which is how a transfer curve
is read.

## Stop and Pause checkpoints {#checkpoints}

The user can press **Stop**{.ui} or **Pause**{.ui} at any moment. Your code is not interrupted in
the middle of a line. It is stopped at a **checkpoint**: a place where the SDK looks whether Stop
or Pause was asked.

Every call to `run` is a checkpoint: `run.emit`, `run.log`, `run.progress`, `run.sweep` and
`run.sleep`. So is every call to an instrument. A long wait is a checkpoint all the way through:
`run.sleep(settle)` ends early on Stop, and the time spent paused does not count. Use `run.sleep`,
never `time.sleep`.

- On **Pause** the experiment holds at the next checkpoint, and goes on after **Resume**{.ui}.
- On **Stop** the SDK raises `Aborted` at the next checkpoint, the experiment ends, and the
  channel goes back to 0 V. `Aborted` is not an ordinary error: `except Exception` does not catch it.
  Do not catch it. If you need to clean up, use `finally`.

If part of your code has a loop with no call to `run` or to an instrument, add `run.check()`
inside it. It is a checkpoint and does nothing else. Without one, Stop has to wait for the loop to
end.

## Readings paced in time {#time}

Some experiments do not sweep a value. They read the current every few seconds for a while. Three
calls do the work:

- `run.sleep(seconds)` is the wait. It is a checkpoint all the way through: **Stop**{.ui} ends it
  at once, and **Pause**{.ui} stops its clock, so the time spent paused does not count and the rest
  is waited after **Resume**{.ui}. A negative number is refused. The IV curve above waits with
  `run.sleep(settle)`.
- To count the points, divide the duration by the interval and add one, because there is a reading
  at 0 s and another at the end. Use `round`, not `int`: in floating point `0.3 / 0.1` is
  `2.9999999999999996`, and `int` would drop a point. Give the interval a `min` in its `Param`, so
  the form cannot hand you zero.
- `run.progress(done, total)` tells the app how far you are. `run.sweep` does it for you; in a loop
  of your own you call it. The IV curve above calls `run.progress(n + 1, points)` after each point.

A fragment, not a whole file. It assumes `duration` and `interval` are `Param` arguments in seconds,
`smu` is a source-meter role, and the only column is `i`:

```python
points = round(duration / interval) + 1
for n in range(points):
    run.emit(i=smu.measure_current())
    run.progress(n + 1, points)
    if n < points - 1:
        run.sleep(interval)
```

Each reading takes a little time itself, so the real spacing is a bit more than `interval`. The
`elapsed` column says when each point was really taken.

## Sync, run, see it in the app {#sync-run}

Write the manifest from your code:

```sh
uv run python -m nanoapp_sdk sync
```

```text
pyproject.toml updated
```

Open `pyproject.toml`: below your lines there is now a block between `# >>> nanoapp` and
`# <<< nanoapp`. It holds the name, the role, the columns, the plot and the five parameters with
their units and limits. Do not edit it.

Check that it is up to date:

```sh
uv run python -m nanoapp_sdk check
```

```text
the manifest matches the code
```

Now run the experiment, with no app, on the SDK's simulated source meter. Nothing real is touched.
`--role smu=c` gives the role `smu` the channel `c` of that meter, and `--set` changes a parameter;
here 20 points keep the answer short:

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

The table goes to the terminal, one row per point. The last line says how it ended.

This is the curve of a diode. Below about 0.3 V the current is only the simulator's noise, about
1 nA on every reading: the diode's own reverse current, 0.01 pA, is far below it. Then the current
turns on steeply, about thirty times for every 0.1 V, reaches a milliampere near 0.7 V, and above
that it bends toward a straight line, because the made-up diode has a series resistance of 50 ohms.

The simulated source meter has three channels, independent of each other. Channel `a` is the gate
of a made-up transistor, `b` its drain, and `c` a diode between `c` and ground. Without `--role`,
`run` gives the role `smu` the first channel, `a`, the gate: it leaks about 1 pA per volt, so the
table would show only noise. For the IV curve, give `smu` the channel `c`. A real curve of your
own sample needs a real source meter on the **Bench**{.ui} screen.

To see Stop work, make the run slow and press Ctrl+C while it goes. With `settle=1` there is one
second between points:

```sh
uv run python -m nanoapp_sdk run --set settle=1
```

```text
       v (V)         i (A)
          -1   9.40715e-10
       -0.95  -1.39753e-09
stopped: 2 points; the instruments are at their safe state
```

The last line starts `stopped`, and the channel goes back to 0 V. How many rows you get depends on
when you press the keys.

A value the form would refuse is refused here too, and nothing runs:

```sh
uv run python -m nanoapp_sdk run --set points=1
```

```text
error: parameter 'points' must be between 2 and 10000; got 1
```

To see it in the app, open **Settings**{.ui}, **Plugins**{.ui}, press **Add from a folder…**{.ui} and choose the folder: the app uses
it where it is, so you go on editing it in place (see [Plugins in Settings](../use/plugins.md#add-folder)). Or copy the whole folder,
without `.venv`, into the `plugins` folder inside the settings folder (see [Where the app looks](index.md#where)), with its
`uv.lock`. Open the **Experiments**{.ui} screen and press **Refresh**{.ui}. `IV curve` is in the list. The
first time you open it, the app prepares the plugin's environment, which takes a moment. Then give
the role `smu` a channel on the **Bench**{.ui} screen and run it like any other experiment: see
[A run](../use/run.md).

If the screen says a plugin cannot be read, run `check` in its folder: it tells you what is
missing. After a fix, press **Refresh**{.ui} again.

The app's own command line, which can run a plugin without a window, needs a checkout of the app's
repository. So you try your plugin in the app: **Experiments**{.ui}, then **Refresh**{.ui}.

Next: [test it](testing.md) without the app.
