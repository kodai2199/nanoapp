# Reference

Everything an author imports from `nanoapp_sdk`, then the `run` object, the testing helpers and
the SDK command. In a terminal, `help(nanoapp_sdk.experiment)` and the like show more, with examples
that run.

The SDK uses only the standard library. Its version is `nanoapp_sdk.__version__`.

## Every public name {#names}

`from nanoapp_sdk import ...` gives you these names. `kinds` is a module; see [Kinds](#kinds).

| Name | What it is |
|---|---|
| `experiment(*, name, columns, plots=(), in_name=())` | Marks a function as an experiment and returns it unchanged. The first argument must be `run`; each other one is an instrument (`gate: kinds.SourceMeter`, no default) or a parameter (`step: float = Param(0.5)`). `columns` maps each recorded name to its unit and must not be empty. `plots` is a list of `(x, y)` pairs of columns, or `Plot(...)`. `in_name` lists parameter names whose values go into the name of the run's folder. A mistake raises `DeclarationError` when the file is loaded. |
| `driver(*, name, channels, simulated=False)` | Marks a class as an instrument driver and returns it unchanged. The class builds on at least one kind and has `connect(address)`; `identify()`, `disconnect()` and `discover()` are optional. `channels` is a non-empty list of different names. `simulated=True` tells the app the driver only pretends. |
| `Param(default, *, unit=None, min=None, max=None, choices=None, label=None, help=None)` | One field of the experiment's form, written as the default of an argument. The type comes from the annotation: `float`, `int`, `bool` or `str`. `min` and `max` (both included) apply to numbers only; `choices` is a non-empty list the value must belong to. `label` and `help` are text or a table per language. |
| `Column(unit, *, label=None)` | A column's unit and, if you like, its label, for `@experiment(columns=...)`. Writing `"A"` in place of `Column("A")` says only the unit. |
| `Plot(x, y, *, log_x=False, log_y=False)` | A plot of one column against another, when a pair cannot carry the options. A log axis draws the absolute value; the column on it must hold numbers. |
| `kinds` | The module of kinds: what an experiment can ask of an instrument. |
| `Aborted` | Raised at the next checkpoint when Stop was pressed. It is a `BaseException`, so `except Exception` does not catch it. `finally` still runs. You neither raise nor catch it. |
| `LimitError` | A request goes beyond a safety limit. Raised at the line that asked, before anything is sent to the instrument. |
| `DeclarationError` | An `@experiment`, `@driver`, `Param` or `Column` is written wrongly. Raised when the file is loaded; the message names the file, the argument and what to write instead. It is a `TypeError`. |
| `ParameterError` | A parameter value is refused before a run starts. The message names the parameter. It is a `ValueError`. |

The rules of `@experiment`, in short:

- `run` is the first argument.
- `*args` and `**kwargs` are not allowed.
- Three columns in one plot are refused: maps are not drawn yet.
- The column name `elapsed` is reserved: NanoApp adds it, in seconds since the run began, pauses included. It is the only reserved name, and a plot cannot use it.
- A plot may name only declared columns.

## Kinds {#kinds}

`from nanoapp_sdk import kinds`. A kind is the interface between an experiment and a driver.

| Name | What it is |
|---|---|
| `kinds.SourceMeter` | One channel that sets a voltage and reads voltage and current. The experiment calls `set_voltage(volts)`, `measure_voltage()` and `measure_current()`; the driver writes the same three with `channel` first. Limits: `max_voltage`, `max_step`, `step_delay`. At the end of a run the channel goes back to 0 V. |
| `kinds.Raw` | A whole instrument spoken to in its own commands: `write(command)` and `query(command)`. Any driver that has these two methods can be bound. Nothing is checked and there is no safe state; each call is written to the run log. |
| `kinds.Kind` | The base of every kind. To make a new one, build a class on it with the attributes `methods` and, if the app should know them, `limits`, `limit_units`, `readings` and `setting`. See `help(nanoapp_sdk.kinds.Kind)`. |
| `kinds.by_name(name)` | The kind class called `name`. Raises `LookupError` and lists the known names when there is none. |

## The run object {#run-object}

The first argument of an experiment is the run. Every call below is a checkpoint, a place where
Stop and Pause act.

| Call | What it does |
|---|---|
| `run.emit(**values)` | Records one point. The names must be exactly the declared columns: a missing or unknown one raises `ValueError`. A value must be a number, text, `True` or `False`, else `TypeError`. |
| `run.sweep(start, stop, step)` | Gives the values from `start` to `stop`, both ends included, as floats. Either direction; the sign of `step` is ignored and zero is refused. The values are computed in decimal, so `sweep(0, 0.3, 0.1)` gives `0.0, 0.1, 0.2, 0.3`. If the steps do not land on `stop`, a last shorter step does. It reports progress for you. |
| `run.sleep(seconds)` | Waits. Stop ends the wait early; Pause stops its clock. Negative is refused. Never use `time.sleep` in an experiment. |
| `run.progress(done, total)` | Reports progress when you do not use `sweep`. |
| `run.log(message)` | Adds a line to the run's log. |
| `run.check()` | A checkpoint and nothing else. |

An instrument argument is also checkpointed: every call to its methods, with positional values
only.

## Testing {#testing-module}

`from nanoapp_sdk import testing`. No app and no instrument is needed. See [Testing](testing.md).

| Name | What it is |
|---|---|
| `testing.run(experiment, *, params=None, roles=None, limits=None, stop_after=None)` | Runs an experiment to its end on the calling thread and returns a `Result`. `params` changes parameters by name; `roles` binds `{"gate": (object, "a")}`; `limits` holds `max_voltage`, `max_step` and `step_delay` for this run; `stop_after=N` presses Stop after N points. A role left out gets a simulated source meter, on channel `a` and then `b`; the diode on `c` only when you bind it, and a third source meter is refused. A refused parameter, binding or limit raises `ParameterError` before anything runs. Drivers are used as given: `connect` is not called for you. |
| `testing.start(experiment, ...)` | The same, on another thread, and returns a handle with `pause(timeout=None)`, `resume()`, `stop()`, `wait(timeout=None)` and `points`. |
| `testing.Result` | What `run` returns: `state` (`"done"`, `"aborted"` or `"failed"`), `points`, `times`, `log`, `error` and `progress`. `error` is `None`, or after a failure an object with `type` (the exception's class name), `message`, `file` and `line` (the innermost line outside the SDK, usually yours) and `traceback` (the full text). |
| `testing.SimSourceMeter(seed=0, noise=1e-9)` | A three-channel source meter with two simulated devices that do not depend on each other. Channels `a` and `b` are a transistor: the gate on `a` leaks `LEAK` = 1e-12 A per volt; the drain on `b` carries `GAIN` = 1.3e-7 A/V² times the square of the gate voltage above `THRESHOLD` = 0.5 V, times `tanh(Vb / 0.5 V)`, and below the threshold none. Channel `c` is a diode to ground: current `IS` · (exp(Vd / (`N` · `VT`)) − 1), with `IS` = 1e-14 A, `N` = 1, `VT` = 0.02585 V and a series resistance `RS` = 50 Ω, so `Vd` + I · `RS` is the voltage you set. It gives about −`IS` in reverse, turns on steeply from about 0.5 V and reaches a milliampere near 0.7 V, and bends to a straight line of slope 1 / `RS` at high current. Each current reading has Gaussian noise of 1 nA (`noise`). Same seed, same noise; `noise=0` switches it off. `voltages` and `history` tell what it was asked. Build on it to make a fake. |
| `testing.check_plugin(folder=None)` | The one-line test every plugin carries: fails if `check` finds anything. |

## The SDK command {#command}

`python -m nanoapp_sdk <verb>`, in the plugin folder (with `uv run` in front when the SDK is in the
plugin's environment). When it cannot do its job (a wrong option, a manifest it cannot read, a
refused parameter) it prints one line that starts `error:`, no traceback, and exits 1.

| Verb | What it does |
|---|---|
| `sync` | Rewrites the generated part of `pyproject.toml` from your code. Prints `pyproject.toml updated`, or `pyproject.toml is already up to date`. |
| `check` | Changes nothing. Prints `the manifest matches the code` and exits 0, or lists what differs and exits 1. |
| `run [entry] [--set NAME=VALUE ...] [--role NAME=CHANNEL ...]` | Runs an experiment on the SDK's simulated source meter and prints the table of points. `entry` is `module:object` or just the object's name; it can be left out when the plugin has one experiment. `--set` changes a parameter and may be repeated. `--role` wires a source-meter role to a channel of the simulated source meter (`a`, `b` or `c`) and may be repeated; roles left out get the channels `a` and then `b`, and `c` only when you wire it. A wrong role or channel is one `error:` line and exit 1. Ctrl+C is Stop. Exits 0 when done, 1 on failure, 130 when stopped. |

`run` never uses your own driver. To try an experiment on a driver, write a test or a short script
with `testing.run`.
