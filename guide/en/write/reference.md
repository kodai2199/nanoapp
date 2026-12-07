# Reference

Everything an author imports from `nanoapp_sdk`, then the `run` object, the testing helpers and
the SDK command. In a terminal, `help(nanoapp_sdk.experiment)` and the like show more, with examples
that run.

The SDK uses only the standard library. Its version is `nanoapp_sdk.__version__`.

## Every public name {#names}

`from nanoapp_sdk import ...` gives you these names. `kinds` is a module; see [Kinds](#kinds).

| Name | What it is |
|---|---|
| `experiment(*, name, columns=None, plots=(), in_name=(), check=None, layout=None, confirm=None, analyses=())` | Marks a function as an experiment and returns it unchanged. The first argument must be `run`; every other one is an instrument (`gate: kinds.SourceMeter`, no default; optional with `| None = None`; a list with `list[X] = Roles(...)`) or a parameter (`step: float = Param(0.5)`). Give `columns`, a mapping from recorded name to unit, or `layout`, never both. `plots` lists `(x, y)` pairs of columns, or `Plot(...)` and `Map(...)`. `check`, `layout` and `confirm` are functions of the form: see [The form](form.md) and [Columns and plots from the parameters](layout.md). `in_name` lists parameter names that go into the name of the run's folder. A mistake raises `DeclarationError` when the file is loaded. `analyses` lists the names of the analyses the experiment suggests: the app offers them first under **Suggested**{.ui} for its runs. |
| `driver(*, name, channels, simulated=False)` | Marks a class as an instrument driver and returns it unchanged. The class builds on at least one kind and has `connect(address)`; `identify()`, `disconnect()` and `discover()` are optional. `channels` is a non-empty list of names (every channel plays every kind of the class) or a mapping from each name to the kinds it plays. `simulated=True` tells the app the driver only pretends. See [A driver](driver.md#channel-kinds). |
| `Param(default, *, unit=None, min=None, max=None, choices=None, choice_labels=None, label=None, help=None, group=None, when=None, remember=None, suffixes=None, max_kb=None)` | One field of the experiment's form, written as the default of an argument. The type comes from the annotation: `float`, `int`, `bool`, `str` or `File`. `min` and `max` (both included) apply to numbers only; `choices` is a non-empty list the value must belong to, and `choice_labels` maps a choice to the text the form shows for it. `label` and `help` are text or a table per language. `group` puts the field under a heading, `when=(other, value)` shows it only when `other` has that value ([The form](form.md)). `suffixes` and `max_kb` are for a `File`. `remember="sample"` (an analysis field) keeps the value for each user and sample and fills it next time; see [Writing an analysis](analysis.md#sample). |
| `Column(unit, *, label=None)` | A column's unit and, if you like, its label, for `@experiment(columns=...)`. Writing `"A"` in place of `Column("A")` says only the unit. |
| `File` | The value of a file parameter: `name`, `data` (the bytes), `text` (UTF-8), `size` and `sha256`. Written `voltages: File = Param(suffixes=(".csv",), max_kb=512)`. See [A file as a parameter](form.md#files). |
| `Group(text, folded=False)` | A heading for `Param(group=...)`, which starts folded with `folded=True`. See [Groups](form.md#groups). |
| `Settings` | A class of `Param` fields that a role carries, one set for each picked channel. Give it as `each=` of `Role` or `Roles`; read it as `source.settings.start`. See [Settings for each channel](roles.md#settings). |
| `Role(*, each=None, at_end=None, label=None, help=None)` | The options of one instrument argument, written as its default: `gate: kinds.SourceMeter = Role(at_end=("hold", "zero"))`. See [Roles and their settings](roles.md). |
| `Roles(min=0, max=None, each=None, at_end=None, label=None, help=None)` | The same for a list of channels, with the least and most the run may pick. The function gets a list, in the order picked. See [A list of channels](roles.md#lists). |
| `RoleSpec` | What `@experiment` reads about one instrument argument: `name`, `kind`, `shape` (`"one"`, `"optional"` or `"list"`), `min`, `max`, `settings`, `at_end`. You do not write it; tests may read it from `experiment.__nanoapp__.roles`. |
| `Layout(columns, plots=())` | What a `layout(form)` function returns. `check()` applies the decorator's rules. See [A layout function](layout.md#layout). |
| `LayoutError` | A layout that names an unknown column or breaks a plot's rules. A `DeclarationError`; the run is refused before it starts. |
| `Plot(x, y, *, log_x=False, log_y=False, by=None, directions=False)` | A plot of one column against another. `y` may be a list of columns: several curves on one plot, with a legend. `by=column` draws one curve of `y` for each value of that column, up to 24, then **Others**. A log axis draws the absolute value; a column on it must hold numbers. See [Several curves](layout.md#curves) and [Families](layout.md#families). `directions=True` draws the curve cut where `x` turns round: forward solid, backward dashed, each cycle in a shade. See [Writing an analysis](analysis.md#rows). |
| `Map(x, y, z, *, xs=None, ys=None, scale="linear", label=None)` | A map: the value `z` as a coloured cell at each `(x, y)`. A cell stays empty until its point comes, in any order. `scale` is `"linear"`, `"log"` or `"symmetric"`. See [A map](layout.md#maps). |
| `analysis(*, name, columns=None, plots=(), in_name=(), check=None, layout=None)` | Marks a function as an analysis and returns it unchanged: an experiment whose inputs are finished runs. The first argument must be `run`; exactly one other has a `Runs(...)` default; the rest are `Param`s. An instrument argument is refused. The result of a run of it is a run. With several samples the function is called once for each set of input runs whose `remember="sample"` fields have the same values, with those values as arguments, and all the rows, plots and log go into the one result; with one sample it is called once, and a set outside `Runs(min, max)` fails the analysis before any call, naming the sample. (In the protocol between app and worker, each input of `start` carries `"fields"`, the values of its sample fields.) See [Writing an analysis](analysis.md). |
| `Runs(min=1, max=None, **columns)` | The runs an analysis reads. Each keyword is a column name and its value the unit it must measure (`"V"`, `""` for none), or `(unit, None)` for an optional column. `min` and `max` bound the number of runs. See [The input columns](analysis.md#columns). |
| `InputRun` | One input run, as the analysis gets it; you do not build it. `r["vg"]` (floats, SI units), `r.has(name)`, `r.name`, `r.id`, `r.sample`, `r.parameters`, `r.units`, `r.value(quantity)` (the one value of a quantity: constant column, else parameter, else `None`), `len(r)` and `r.segments(column)`. See [One run](analysis.md#input-run). |
| `Segment` | One sweep direction of a run, from `r.segments(column)`: `direction` (`"forward"` or `"backward"`), `cycle` (from 1), `seg[column]`, `has(column)`, `start`, `stop` (excluded) and `len(seg)`. See [Sweeps there and back](analysis.md#segments). |
| `device` | Module of ready fields remembered by sample: `device.channel_length()`, `device.channel_width()` (metres) and `device.oxide_capacitance()` (F/m²). Each is an optional `Param`; the argument must have the same name as the field. |
| `kinds` | The module of kinds: what an experiment can ask of an instrument. |
| `Aborted` | Raised at the next checkpoint when Stop was pressed. It is a `BaseException`, so `except Exception` does not catch it. `finally` still runs. You neither raise nor catch it. |
| `LimitError` | A request goes beyond a safety limit. Raised at the line that asked, before anything is sent to the instrument. |
| `DeclarationError` | An `@experiment`, `@driver`, `Param` or `Column` is written wrongly. Raised when the file is loaded; the message names the file, the argument and what to write instead. It is a `TypeError`. |
| `ParameterError` | A parameter value is refused before a run starts. The message names the parameter. It is a `ValueError`. |

The rules of `@experiment`, in short:

- `run` is the first argument.
- `*args` and `**kwargs` are not allowed.
- Three columns in one plot are refused: write `Map(x, y, z)` for a map.
- A role is one channel, `X | None = None` (optional) or `list[X] = Roles(...)`; `Role(...)` and `Roles(...)` carry its options.
- Give `columns` or `layout`, not both; with `layout`, leave `plots` out and put them in the `Layout`.
- A `Group` must agree on `folded` in every field that names it; a `when` must name another field of the same form.
- The column name `elapsed` is reserved: NanoApp adds it, in seconds since the run began, pauses included. It is the only reserved name, and a plot cannot use it.
- A plot may name only declared columns.

## Kinds {#kinds}

`from nanoapp_sdk import kinds`. A kind is the interface between an experiment and a driver.

| Name | What it is |
|---|---|
| `kinds.SourceMeter` | One channel that sets a voltage and reads voltage and current. The experiment calls `set_voltage(volts)`, `measure_voltage()` and `measure_current()`; the driver writes the same three with `channel` first. Limits: `max_voltage`, `max_step`, `step_delay`. At the end of a run the channel goes back to 0 V. |
| `kinds.Raw` | A whole instrument spoken to in its own commands: `write(command)` and `query(command)`. Any driver that has these two methods can be bound. Nothing is checked and there is no safe state; each call is written to the run log. |
| `kinds.Kind` | The base of every kind. To make a new one, build a class on it with `methods` and, if the app should know them, `label`, `field_labels`, `limits`, `limit_units`, `readings`, `setting`, `level`, `bound`, `zero`, `safe` and `at_end`. See [A kind of your own](driver.md#own-kind) and `help(nanoapp_sdk.kinds.Kind)`. |
| `kinds.from_data(data)` | Builds a kind class from the plain data `Kind.describe()` gives, or raises `ValueError`. The app and the worker use it to rebuild a kind another plugin declared; you rarely call it. |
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
| `testing.run(experiment, *, params=None, roles=None, limits=None, stop_after=None, at_end=None, runs=None)` | Runs an experiment to its end on the calling thread and returns a `Result`. `params` changes parameters by name; `roles` binds `{"gate": (object, "a")}`; `limits` holds `max_voltage`, `max_step` and `step_delay` for this run; `stop_after=N` presses Stop after N points. A role left out gets a simulated source meter, on channel `a` and then `b`; the diode on `c` only when you bind it, and a third source meter is refused. A refused parameter, binding or limit raises `ParameterError` before anything runs. Drivers are used as given: `connect` is not called for you. | `at_end` maps a role (or one item of a list, `"sources[1]"`) to `"zero"` or `"hold"`: how the run leaves it. `check` runs first: its problems fail the run before an instrument is touched. For an `@analysis`, `runs=[...]` gives the input runs: dicts of `columns` (and `name`, `parameters`, `sample`) or results of earlier runs; `params` changes its parameters. See [Writing an analysis](analysis.md#test).
| `testing.start(experiment, ...)` | The same, on another thread, and returns a handle with `pause(timeout=None)`, `resume()`, `stop()`, `wait(timeout=None)` and `points`. |
| `testing.Result` | What `run` returns: `state` (`"done"`, `"aborted"` or `"failed"`), `points`, `times`, `log`, `error`, `progress`, `held` (the channels that ended held), `layout` (what the layout returned), `problems` (what `check` found) and `started` (False when `check` refused the run). `error` is `None`, or after a failure an object with `type` (the exception's class name), `message`, `file` and `line` (the innermost line outside the SDK, usually yours) and `traceback` (the full text). |
| `testing.SimSourceMeter(seed=0, noise=1e-9)` | A three-channel source meter with two simulated devices that do not depend on each other. Channels `a` and `b` are a transistor with known values, `meter.FET`, a `nanoapp_sdk._simfet.FetModel()` that `meter.FET = FetModel(...)` replaces for one meter; `a` is its gate and `b` its drain. Above the threshold the drain current is a square law, `k` · (VG − Vth)² / 2 with `k` = `mobility` · `cox` · W / L, scaled by 2 · VDS / Vov − (VDS / Vov)² while VDS is below the overdrive Vov = VG − Vth; below the threshold it is an exponential, `ss` volts per decade, joined to the square law where both have the same value and slope; under both lies a floor `i_off`. The threshold depends on the direction of the gate sweep (hysteresis): `vth_forward` while VG rises, `vth_backward` while it falls. `polarity=-1` mirrors everything into a p-type. The gate leaks `gate_leak` per volt. Defaults: `vth_forward` 2.5 V, `vth_backward` 4 V, `ss` 0.45 V/decade, `mobility` 0.8 cm²/Vs, `length` 10 µm, `width` 1000 µm, `cox` 11.5 nF/cm², `i_off` 1e-11 A, `gate_leak` 1e-11 A/V. Channel `c` is a diode to ground: current `IS` · (exp(Vd / (`N` · `VT`)) − 1), with `IS` = 1e-14 A, `N` = 1, `VT` = 0.02585 V and a series resistance `RS` = 50 Ω, so `Vd` + I · `RS` is the voltage you set. It gives about −`IS` in reverse, turns on steeply from about 0.5 V and reaches a milliampere near 0.7 V, and bends to a straight line of slope 1 / `RS` at high current. Each reading carries noise: the transistor's currents a relative one, `FET.noise` = 1 %, the diode's an absolute Gaussian one of `noise` (1 nA); same seed, same noise, and `noise=0` switches both off. `voltages` and `history` tell what it was asked. Build on it to make a fake. |
| `testing.check(experiment, *, params=None, roles=None)` | The problems the experiment's own `check` finds, as `[{"field", "message"}]`; empty when the form is acceptable. Roles are bound as for `run`, with settings as a third item: `(driver, channel, {"use": "inner"})`. See [Your own check](form.md#check). |
| `testing.layout(experiment, *, params=None, roles=None)` | The `Layout` that the experiment's `layout` gives for these values, or `None`. See [A layout function](layout.md#layout). |
| `testing.confirm(experiment, *, params=None, roles=None)` | The lines of the experiment's `confirm`: text or language tables; empty without `confirm`. See [Before this run](form.md#confirm). |
| `testing.FormError` | Raised when your `check`, `layout` or `confirm` returns something unusable. The message names the function, its file and line. |
| `testing.check_plugin(folder=None)` | The one-line test every plugin carries: fails if `check` finds anything. |

## The SDK command {#command}

`python -m nanoapp_sdk <verb>`, in the plugin folder (with `uv run` in front when the SDK is in the
plugin's environment). When it cannot do its job (a wrong option, a manifest it cannot read, a
refused parameter) it prints one line that starts `error:`, no traceback, and exits 1.

| Verb | What it does |
|---|---|
| `sync` | Rewrites the generated part of `pyproject.toml` from your code. Prints `pyproject.toml updated`, or `pyproject.toml is already up to date`. |
| `check` | Changes nothing. Prints `the manifest matches the code` and exits 0, or lists what differs and exits 1. |
| `run [entry] [--set NAME=VALUE ...] [--role NAME=CHANNEL ...] [--runs FOLDER ...]` | Runs an experiment on the SDK's simulated source meter and prints the table of points. `entry` is `module:object` or just the object's name; it can be left out when the plugin has one experiment. `--set` changes a parameter and may be repeated. `--role` wires a source-meter role to a channel of the simulated source meter (`a`, `b` or `c`) and may be repeated; roles left out get the channels `a` and then `b`, and `c` only when you wire it. A wrong role or channel is one `error:` line and exit 1. Ctrl+C is Stop. Exits 0 when done, 1 on failure, 130 when stopped. `--runs FOLDER ...` runs an analysis on stored runs instead (each folder holds `run.json` and `points.csv`); `entry` is then an analysis. |

`run` never uses your own driver. To try an experiment on a driver, write a test or a short script
with `testing.run`.
