# Reference

!!! abstract "At a glance"
    A short map of what a plugin author imports from `nanoapp_sdk`, the `run` object, the testing helpers
    and the SDK command, each with a link to the page that teaches it. Every signature and docstring is in
    the generated [API reference](api.md).

The SDK uses only the standard library. Its version is `nanoapp_sdk.__version__`.

## The public names {#names}

`from nanoapp_sdk import ...` gives these names. `kinds` and `device` are modules; `testing` is imported the
same way but is a module, not a name in this list.

| Name | What it is |
|---|---|
| `experiment(*, name, columns=None, plots=(), in_name=(), check=None, layout=None, confirm=None, plan=None, drawing=None, analyses=())` | Decorator for an experiment, a function or a class `class X(Experiment)`; returns it unchanged. `run` comes first, then instruments (`gate: kinds.SourceMeter`) and parameters (`step: float = Param(0.5)`). Give `columns` or `layout`, not both. `plan=` is a function of the form that returns the levels each instrument is set to, `{"gate": [0, 0.5, 1]}`, or `{"levels": {...}, "seconds": 90}` to add the time: the page draws it before the run. `drawing=` draws a small picture beside the fields under no heading ([A small drawing](form.md#drawings)). On a class the hooks are methods, not arguments. A mistake raises `DeclarationError` at load. See [Your first experiment](first-experiment.md) and [Experiments as classes](classes.md). |
| `analysis(*, name, columns=None, plots=(), in_name=(), check=None, layout=None)` | Decorator for an analysis, a function or a class `class X(Analysis)`: an experiment whose inputs are finished runs, one argument of which is `Inputs(...)` or `Input(...)`. See [Writing an analysis](analysis.md). |
| `driver(*, name, channels, simulated=False, switches=None)` | Decorator for an instrument driver class. `switches={name: Switch(...)}` adds on/off options (at most 4) to each channel's card. See [A driver](driver.md) and [Switches](driver.md#switches). |
| `Param(default, *, unit, min, max, choices, choice_labels, label, help, heading, when, remember, suffixes, max_kb)` (with `slider` and `step` after `max`) | One field of the form, the default of an argument or the value of a class attribute; the annotation gives the type: `float`, `int`, `bool` (a switch), `str`, `File`, or `list[str]`, `list[int]`, `list[float]` (a multi-select, with `choices`). `slider=True` or `"log"` adds a slider, `step=` arrows. See [The form](form.md). |
| `Heading(text, members=None, folded=False, drawing=None, from_file=None)` | A heading: given to `Param(heading=...)`, or, in a class, listing its own parameters in `members`. `drawing=fn` puts a small drawing beside its fields. `from_file=("file", fn)` fills the other fields from the picked file ([Fill fields from the file](form.md#from-file)). See [Headings, two ways](classes.md#headings). |
| `Line(*members)` | In a heading's `members`: fields that stay on one line. |
| `Experiment`, `Analysis` | The base classes of an experiment or analysis written as a class: `measure(self, run)` or `analyse(self, run, ...)`, and the hooks as methods. See [Experiments as classes](classes.md). |
| `Params(mapping)` | In a class: one parameter for each entry of a dictionary of `Param`, in its order; the key is the name. See [Fields made in a loop](classes.md#loop). |
| `Settings` | The base of a role's settings, and of a block of fields: `Block.under(heading, prefix=None)` places its fields in a class, under a heading. See [A block of fields](classes.md#block). |
| `Path(levels, dashed=False)`, `drawn(heading)` | One line of a small drawing, and the decorator that makes a class's method the drawing beside a heading. See [A small drawing](form.md#drawings). |
| `File` | The value of a file parameter: `name`, `data`, `text`, `size`, `sha256`. See [A file as a parameter](form.md#files). |
| `Role(*, each, at_end, label, help)`, `Roles(*, min=0, max, each, at_end, label, help)` | Options of one instrument argument, or of a list of channels. `Settings` is the class of fields a role carries for each channel. See [Roles](roles.md). |
| `Column(unit, *, label=None)` | A column's unit and label for `columns=`. A bare `"A"` means `Column("A")`. |
| `Plot(x, y, *, log_x, log_y, by, directions, leg, y2, last, title, x_title, y_title, y2_title, x_range, y_range, y2_range, style, colors, lines, start)`, `Map(x, y, z, *, xs, ys, scale, label, leg)`, `Ref(*, x, y, label)` | A plot of columns, a reference line on it, a map of a value over two columns. Every option is explained in [Plots](plots.md). `Layout(columns, plots=())` is what a `layout` function returns ([Layout](layout.md)). |
| `FromFile(choices=None, value=None, shown=True)` | What a `from_file` hook says of one field: its choices, the value the file suggests, whether it is shown. See [Fill fields from the file](form.md#from-file). |
| `Switch(label, help=None, default=False)` | One on/off option of a driver's channel, read as `self.switches[channel][name]`. See [Switches](driver.md#switches). |
| `Inputs(min=1, max=None, **columns)` | The runs an analysis reads, and the units of the columns it needs. See [The input columns](analysis.md#columns). |
| `Input(**columns)` | The one run an analysis reads: the argument gets that run, an `InputRun`, not a list. Two runs given are refused. |
| `device` | Ready fields remembered by sample: `channel_length()`, `channel_width()`, `oxide_capacitance()`. |
| `kinds` | What an experiment can ask of an instrument; see [Kinds](#kinds). |
| `Aborted` | Raised at the next checkpoint after Stop. A `BaseException`: `finally` runs, `except Exception` does not catch it. Never raise or catch it. |
| `OutputOff` | Raised by a driver, `raise OutputOff(channel)`, when an output went off: the run fails naming the role and every channel is walked to zero. See [Switches](driver.md#switches). |
| `LimitError`, `ParameterError`, `DeclarationError` | A request beyond a safety limit; a refused parameter value; a wrong declaration (a `TypeError`) or layout, raised when the file loads. |
| `InputRun` | What an analysis receives for each input run; you never build it. See [One run](analysis.md#input-run). |

`Segment`, the object `InputRun.segments` returns, is not exported: it lives in `nanoapp_sdk.declare.analysis`
and you never build it.

The column name `elapsed` is reserved: NanoApp adds it, in seconds since the run began, pauses included.

## Kinds {#kinds}

`from nanoapp_sdk import kinds`. A kind is the interface between an experiment and a driver.

| Name | What it is |
|---|---|
| `kinds.SourceMeter` | One channel that sets a voltage and reads voltage and current: `set_voltage(volts)`, `measure_voltage()`, `measure_current()`. Limits: `max_voltage`, `max_step`, `step_delay`, `current_limit` and, optional, `max_edge`. `jump(volts)` is one command within `max_edge`, never a walk; `check_level(volts)` refuses a level the channel cannot give ([Direct edges](pacing.md#edges)). At the end of a run the channel goes back to 0 V. |
| `kinds.Raw` | A whole instrument spoken to in its own commands: `write(command)` and `query(command)`. Nothing is checked and there is no safe state; each call goes to the run log. |
| `kinds.TemperatureController` | One channel that sets a temperature and reads it back: `set_temperature(kelvin)`, `read_temperature()`, `read_setpoint()`. Limits: `max_temperature` (K), `max_rate` (K/min). At the end of a run the controller is kept where it is. |
| `kinds.Kind` | The base to build a kind of your own. See [A kind of your own](driver.md#own-kind). `Kind.walker(link)` returns `walk(start, target, send)`: the setting's own steps, under the link's limits and with a checkpoint at each, for a driver that must move the setting in the middle of one call; the kind hands it to the driver. |
| `kinds.from_data(data)`, `kinds.by_name(name)` | Rebuild a kind from `Kind.describe()` data; look a kind up by name (`LookupError` lists the known ones). The app and the worker use them. |

## The run object {#run-object}

The first argument of an experiment. Every call is a checkpoint, where Stop and Pause act; so is every
positional call to an instrument's methods.

| Call | What it does |
|---|---|
| `run.emit(**values)` | Records one point. The names must be exactly the declared columns (`ValueError` otherwise); a value is a number, text or bool (`TypeError` otherwise). |
| `run.sweep(start, stop, step)` | The values from `start` to `stop`, ends included, as floats, in either direction; zero step is refused. Computed in decimal, so `sweep(0, 0.3, 0.1)` ends at `0.3`; a last shorter step lands on `stop`. Reports progress. |
| `run.sleep(seconds)` | Waits; Stop ends it early, Pause stops its clock. Never use `time.sleep`. |
| `run.progress(done, total)` | Reports progress when `sweep` is not used. |
| `run.log(message)` | Adds a line to the run's log. |
| `run.check()` | A checkpoint and nothing else. |

## Testing {#testing-module}

`from nanoapp_sdk import testing`. No app and no instrument is needed; [Testing](testing.md) explains each.

| Name | What it is |
|---|---|
| `testing.start(experiment, *, params, roles, limits, stop_after, at_end, runs)` | Runs on another thread and returns a handle: `wait(timeout=None)` returns the `Result` (None if not over in time), `pause()`, `resume()`, `stop()`, `points`. `runs=[...]` gives an analysis its input runs. |
| `testing.Result` | `state`, `points`, `times`, `log`, `error`, `progress`, `kept`, `layout`, `problems`, `started`. |
| `testing.SimSourceMeter(seed=0, noise=1e-9)` | A three-channel simulated source meter: a transistor on `a` (gate) and `b` (drain), a diode on `c`. Build on it to make a fake. |
| `testing.SimCryostat(seed=0, noise=0.01, time_constant=5.0)` | A one-channel simulated temperature controller: `sample` starts at 300 K and follows its set point with a lag of `time_constant` seconds. Pass it in `roles=`, or build on it to make a fake. |
| `testing.check`, `testing.layout`, `testing.confirm`, `testing.plan` | Call your form functions without a run; `testing.FormError` when one returns something unusable. |
| `testing.check_plugin(folder=None)` | The one-line test every plugin carries: fails when the manifest is out of date. |

## The SDK command {#command}

`python -m nanoapp_sdk sync | check | run`, in the plugin folder. `sync` rewrites the generated part of
`pyproject.toml`, `check` reports differences (exit 1), `run [entry]` runs an experiment on the simulated source
meter (`--set`, `--role`, `--runs`, `--field`). Details and exit codes: [Testing](testing.md#command).
