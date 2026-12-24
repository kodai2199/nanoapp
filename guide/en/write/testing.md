# Testing

!!! abstract "At a glance"
    An experiment runs in a test with no app, no Qt and no instrument: `testing.start` binds simulated
    instruments and returns the points. `testing.check`, `testing.layout` and `testing.confirm` test the
    form functions. `python -m nanoapp_sdk sync | check | run` keeps the manifest honest and tries an
    experiment from a terminal.

## Run an experiment in a test {#pytest}

Every plugin made from an example has a test to start from: `test_iv_curve.py`, `test_pretend_meter.py` or
`test_peak_current.py`. `uv run pytest`, typed in the plugin folder, runs every `test_` function in every
`test_` file. This is the IV curve's:

```python
--8<-- "packages/nanoapp-core/src/nanoapp_core/examples/iv-curve/test_iv_curve.py"
```

The helper `sweep` wires the role `smu` to channel `c` of the simulated source meter, a diode, so the
tests see a diode curve; the default channel `a` gives only noise. `testing.start(...)` runs the experiment on
another thread and returns a handle at once; `.wait()` blocks until the run is over and returns a
`testing.Result`:

| Field | Holds |
|---|---|
| `state` | `"done"`, `"stopped"` (Stop was pressed) or `"failed"` (the code raised). |
| `points` | One dictionary per point, keyed by column. |
| `log`, `progress`, `times` | The `run.log` lines, the last `(done, total)`, the seconds of each point since the start. |
| `error` | `None`, or after a failure `type`, `message`, `file`, `line` (the innermost line outside the SDK, usually yours) and `traceback`. |

??? note "Details: the other Result fields"
    `kept` lists the channels left on (see [Roles](roles.md)); `layout` is what the layout function
    returned; `problems` is what `check` found; `started` is `False` when `check` refused the run before
    any instrument was touched.

What `testing.start` takes:

- `params={"points": 9}` changes parameters by name. A value the form would refuse raises `ParameterError`
  before the run starts; `test_a_parameter_out_of_limits_is_refused` shows how to expect it.
- `roles={"smu": (meter, "c")}` binds a role to a pair of object and channel name.
- `limits={...}` sets `max_voltage`, `max_step` and `step_delay` for this run only.
- `stop_after=5` presses Stop right after the fifth `run.emit`; that point is kept. The run ends at its next
  checkpoint with state `"stopped"`, even if the fifth `emit` was the last thing it did. With fewer than five
  points Stop is never pressed and the state is `"done"`. `test_stop_leaves_the_output_at_zero` uses it.
- `runs=[...]` gives an analysis the runs it reads (see [Writing an analysis](analysis.md#test)).
- `at_end={"smu": "zero"}` sets how the run leaves a role, `"zero"` or `"keep"`; for one item of a list,
  `"sources[1]"`.

The handle also has `pause()`, `resume()`, `stop()` and `points`, the points so far. `wait(timeout=5)` returns
`None` when the run is not over after that many seconds. A request the form would refuse raises
`ParameterError` from `testing.start`, before the thread starts.

## Fakes: bind simulated instruments {#fakes}

A role left out of `roles` is bound for you, and only some kinds can be:

- Source meters share one new `testing.SimSourceMeter()`: the first gets channel `a` (a transistor's gate),
  the next `b` (its drain). Channel `c`, a diode, only on request. A third source meter is refused.
- A `Raw` argument gets that same simulated instrument; `query("*IDN?")` answers
  `NanoApp,SimSourceMeter`, any other command raises `ValueError`.
- Any other kind is refused with a `ParameterError`: bind it yourself with `roles=`.

A list role takes a list of pairs: `roles={"sources": [(meter, "a"), (meter, "b")]}`. A driver you wrote is
used as given; `connect` is not called, so call it before the run (`meter.connect("ADDR")`).

To test a failure, build a fake on `SimSourceMeter`. In `test_a_reading_is_recorded_as_the_meter_gave_it` its
`measure_current` always answers 1 A, so every point holds that value. `meter.history` lists every
`(channel, volts)` the experiment asked for. See [A driver](driver.md#fake).

??? note "Details: SimSourceMeter"
    `SimSourceMeter(seed=0, noise=1e-9)`: the same seed gives the same noise, `noise=0` switches it off.
    `meter.voltages` holds the present voltage of each channel. The transistor is `meter.FET`, replaceable
    for one meter.

## Time in tests {#time}

Tests run in real time: `run.sleep` and `step_delay` really wait, and the SDK cannot speed the clock up.
Pass short values through `params`, as `params={"settle": 0, "points": 5}`, and leave `step_delay` out unless
the test is about it. The output curve of [Stop, Pause and time](pacing.md#sweep) has a `settle` of 0.02 s, so a test of it passes `settle=0`.

`elapsed`, the column NanoApp adds in the app, is not in `result.points`; do not assert on it.

## Test the form functions {#form}

Three helpers call the functions of [the form](form.md) and [the layout](layout.md) with no run:

| Call | Returns |
|---|---|
| `testing.check(experiment, params=..., roles=..., switches=...)` | The problems your `check` finds, as `[{"field", "message"}]`; empty when the form is acceptable. |
| `testing.layout(experiment, params=..., roles=..., switches=...)` | The `Layout` your `layout` gives for these parameters, or `None`. |
| `testing.confirm(experiment, params=..., roles=..., switches=...)` | The lines of your `confirm`; empty without one. |

Roles bind as for `testing.start`, with the settings of a channel as a third item: `(driver, "a", {"use": "inner"})`.
When one of your functions returns something unusable, `testing.FormError` names the function, its file and line.

## Check the manifest in CI {#check}

`sync` generates the manifest in `pyproject.toml` from your code. The app makes its own for your plugins, but
a plugin shared with Git, `nanoapp run` and the tests read the one in the folder. Two checks say it is current:

- The test `testing.check_plugin()`, which every plugin carries. It fails when the generated part is missing
  or stale and says to run `python -m nanoapp_sdk sync`.
- `uv run python -m nanoapp_sdk check`: changes nothing, prints `the manifest matches the code` and exits 0, or
  lists the differences and exits 1.

In CI, run these in the plugin folder, on every Python in your `requires-python` (the SDK runs on 3.11 and
newer):

```sh
uv sync --locked
uv run python -m nanoapp_sdk check
uv run pytest
```

`--locked` fails when `uv.lock` is out of date: commit it up to date.

## The SDK command {#command}

`python -m nanoapp_sdk <verb>`, in the plugin folder (`uv run` in front when the SDK is in the plugin's
environment). A problem it cannot get past prints one line starting `error:`, no traceback, and exits 1.

| Verb | Does |
|---|---|
| `sync` | Rewrites the generated part of `pyproject.toml`; prints `pyproject.toml updated` or `pyproject.toml is already up to date`. |
| `check` | Changes nothing; exits 0 when the manifest matches, 1 with the differences. |
| `run [entry]` | Runs an experiment on the simulated source meter and prints the table of points. |

`entry` is `module:object` or the object's name; leave it out when the plugin has one experiment. Options of `run`:

- `--set NAME=VALUE` changes a parameter; repeat it.
- `--role NAME=CHANNEL` wires a source-meter role to channel `a`, `b` or `c`. A list role takes one `--role`
  per channel or a comma list: `--role sources=a,b`. Only source-meter roles can be wired this way; roles left
  out follow the rules of [the fakes](#fakes). A wrong role or channel is one `error:` line.
- `--runs FOLDER ...` runs an analysis on stored runs (a folder holds `run.json` and `points.csv`).
  `--field FOLDER NAME=VALUE` gives the sample field (`remember="sample"`) of one of those folders; repeat it.

Ctrl+C is Stop. Exit code 0 when done, 1 on failure, 130 when stopped. This command never uses your own
driver: to run on it, use `nanoapp run` with an instruments file ([A driver](driver.md#start)), or call
`testing.start` from a test. Analyses: [Writing an analysis](analysis.md#test).

## Where the SDK comes from {#sdk-checkout}

A new plugin says where `uv` gets the SDK, in `pyproject.toml`. The app writes the line; you do not. From an
installed NanoApp it is the SDK file of the same release:

```toml
[tool.uv.sources]
nanoapp-sdk = { url = "https://github.com/kodai2199/nanoapp/releases/download/<release tag>/nanoapp_sdk-<version>-py3-none-any.whl" }
```

It needs no `git`, does not change under you and works on a colleague's computer.

A newer NanoApp may need a newer SDK. The plugin's row then says so and shows the two lines to put in: the
range in `dependencies` and the line under `[tool.uv.sources]`. Paste them, save and press **Prepare again**{.ui}.

A NanoApp that runs from a copy of its repository writes that copy's SDK instead, as a path. Such a line
works on this computer only:

```toml
nanoapp-sdk = { path = "/home/ada/nanoapp/packages/nanoapp-sdk", editable = true }
```

The first-party plugins in the repository take the SDK from a relative path, because they live beside it. Do
not copy that line.
