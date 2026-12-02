# Testing

An experiment can be tested without the app, without Qt and without an instrument. You call it from
a test, on a simulated source meter, and look at the points it gave. A test takes a second and
runs on your laptop, at home, on the train.

## pytest on your laptop {#pytest}

`pytest` is already in your environment: it is the `dev` group of the `pyproject.toml` from
[your first experiment](first-experiment.md#folder). Put a file named `test_iv_curve.py` in the
plugin folder. `pytest` collects files whose name starts with `test_` and runs every function in
them whose name starts with `test_`.

```python
--8<-- "plugins/iv-curve/test_iv_curve.py"
```

The helper `sweep` wires the role `smu` to the channel `c` of the simulated source meter, a diode, so
the tests see the curve of a diode; channel `a`, the default, would give only noise. The one new thing is `testing.run`. It runs your experiment from start to end, on the calling
thread, and returns a result:

- `state` is `"done"`, `"aborted"` (someone pressed Stop) or `"failed"` (your code raised).
- `points` is a list with one dictionary per point, keyed by column.
- `log` is the list of lines written with `run.log`, `progress` the last `(done, total)`, `times`
  the seconds of each point since the run began.
- `error` is `None` unless the state is `"failed"`. After a failure it has five fields: `type`, the
  name of the exception's class; `message`; `file` and `line`, the innermost line of the traceback
  that is not part of the SDK, so usually your own; and `traceback`, the full text. The result is
  the object `testing.run` returns; its class is `testing.Result`.

What you give it:

- `params={"points": 9}` changes parameters by name. A value the form would refuse raises
  `ParameterError` before the run starts: the test `test_a_parameter_out_of_limits_is_refused`
  shows how to expect it.
- `roles={"smu": (meter, "c")}` binds an instrument to a role: a pair of an object and a channel
  name. Left out, a source-meter role gets a new `testing.SimSourceMeter()`, channel by channel in
  the order of the arguments.
- `limits={...}` sets safety limits for this run only: `max_voltage`, `max_step` and `step_delay`.
- `stop_after=5` presses Stop right after the fifth `run.emit` has recorded its point. That point is kept. The
  experiment ends at its next checkpoint, the next call to `run` or to an instrument, and the state
  is `"aborted"`. It is `"aborted"` even when that fifth `emit` was the last thing the experiment
  did. If the experiment records fewer than five points, Stop is never pressed and the state is
  `"done"`. `test_stop_leaves_the_output_at_zero` uses it to
  check that a stopped experiment leaves the channel at 0 V.

Tests run in real time. Under `testing.run`, `run.sleep` really waits, and so does `step_delay` if
you put it in `limits`. The SDK has no way to speed the clock up. So keep waits small in tests: pass
short values through `params`, for example `params={"settle": 0, "points": 5}` or a `duration` of a
few tenths of a second, and leave `step_delay` out unless the test is about it. The IV curve's
`settle` is 0.02 s, so its test helper passes `settle=0`: the whole file takes a fraction of a second.

In `test_a_reading_over_the_limit_ends_the_sweep` the test makes its own fake: a class built on
`testing.SimSourceMeter` whose `measure_current` always answers 1 A, so the first reading is over
the limit of the experiment. See [A driver](driver.md#fake).

The last test of the file, `test_the_manifest_matches_the_code`, calls `testing.check_plugin()`.
Every plugin carries this one test. It fails when `pyproject.toml` no longer matches your code, for
example after you changed a limit and did not run `sync`. See below.

Run the tests, in the plugin folder:

```sh
uv run pytest
```

```text
.........                                                                [100%]
9 passed in 0.15s
```

To stop and pause an experiment from a test, `testing.start` runs it on another thread and gives
you a handle: `handle.pause()`, `handle.resume()`, `handle.stop()`, `handle.wait()` and
`handle.points`. See [the reference](reference.md#testing-module).

## check in CI {#check}

The manifest is generated from your code, and the app reads the manifest. If they differ, the app
shows a form that does not match what the code does. Two things catch this:

- The test `testing.check_plugin()`, as above. Before `sync` it fails, says that the generated part
  is missing and tells you to run `python -m nanoapp_sdk sync`.

- The command `uv run python -m nanoapp_sdk check`. It changes nothing. It prints
  `the manifest matches the code` and exits 0, or lists what differs and exits 1.

CI is a machine that runs your tests on every change, for example GitHub Actions. Make it run
these three commands in the plugin folder, and fail if any of them fails:

```sh
uv sync --locked
uv run python -m nanoapp_sdk check
uv run pytest
```

`--locked` makes `uv sync` fail when `uv.lock` is out of date, which is the same thing the app would
complain of when it prepares the plugin. Run the commands on every Python you promise in
`requires-python`: the SDK runs on 3.11 and newer, and a plugin that says `>=3.11` should be
tested on 3.11.
