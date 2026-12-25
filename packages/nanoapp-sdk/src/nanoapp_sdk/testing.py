"""Dev mode: run an experiment in this process, with no app and no hardware."""

from __future__ import annotations

import math
import random
import threading
import time

from nanoapp_sdk import kinds as _kinds
from nanoapp_sdk.runtime.control import Control
from nanoapp_sdk.runtime.engine import Result, _roles_data, _run_error, bind, execute
from nanoapp_sdk.tooling.simfet import FetModel, drain_current, gate_current
from nanoapp_sdk.declare.form import (
    PluginError,
    build_form,
    run_check,
    run_confirm,
    run_layout,
    run_plan,
)
from nanoapp_sdk.declare.driver import driver
from nanoapp_sdk.errors import LimitError, ParameterError
from nanoapp_sdk.declare.analysis import DeclaredAnalysis, input_sets
from nanoapp_sdk.declare.experiment import DeclaredExperiment
from nanoapp_sdk.tooling.manifest import check_plugin
from nanoapp_sdk.values import fill_values

__all__ = [
    "FormError",
    "SimCryostat",
    "SimSourceMeter",
    "check",
    "check_plugin",
    "confirm",
    "layout",
    "plan",
    "start",
]


def start(
    experiment,
    *,
    params=None,
    roles=None,
    limits=None,
    stop_after=None,
    at_end=None,
    runs=None,
    switches=None,
):
    """Start an experiment or an analysis on another thread and return a handle at once.

    ``handle.wait(timeout=None)`` blocks until the run is over and returns the result, or
    returns None if the run is not over after ``timeout`` seconds: ``testing.start(...).wait()``
    is a run to its end. The result has ``state`` ("done", "stopped" or "failed"), ``points``
    (a list of dicts), ``times`` (for each point, its seconds since the run began), ``log``
    (a list of lines), ``progress`` and, on failure, ``error`` with the author's own ``file``
    and ``line``. The experiment's ``check`` runs first: its problems (``result.problems``)
    or its error fail the run with ``result.started`` False, and no instrument is touched.

    ``handle.pause(timeout=None)`` asks for Pause and returns True once the run is paused
    (False if it ended or the timeout passed first). ``handle.resume()``,
    ``handle.stop()``. ``handle.points`` is a copy of the points so far.

    ``params`` changes parameters by name. ``roles`` binds instruments:
    ``{"gate": (smu, "a")}``. A role argument left out is bound by default: source-meter
    arguments share one new ``SimSourceMeter``, channels ``a`` and ``b`` in argument order
    (its diode, channel ``c``, only on request: ``roles={"d": (smu, "c")}``), and a
    ``kinds.Raw`` argument gets that same instrument; any other kind, or a third source
    meter, is refused with ``ParameterError`` asking for ``roles``. ``limits`` is passed
    with this run only. ``stop_after=N`` presses Stop after N points. ``at_end`` maps a role
    argument (or one item of a list, ``"sources[1]"``) to ``"zero"`` or ``"keep"``: how the run
    leaves it (see ``result.kept``). ``switches`` maps a role argument to
    ``{switch name: bool}`` (``self.switches[channel]``). A refused parameter, binding or limit raises
    ``ParameterError`` here, on the calling thread, before the thread starts.

    An analysis (``@analysis``) is run on ``runs=[...]``: each item a dict ``{"name", "columns":
    {column: [numbers]}, "parameters": {...}, "sample": ..., "fields": {...}}`` (columns named as
    the analysis names them, in SI units; all but ``columns`` optional) or the result of an
    earlier run of an experiment, whose points become the columns (so the
    experiment's column names must be the analysis's). ``params`` are its parameters, and
    the result is the same object as for an experiment. ``fields`` are the values of the
    analysis's ``remember="sample"`` parameters for that run: the function is called once
    per set of runs with the same ``fields`` (and all the rows go to the one result).

    >>> from nanoapp_sdk import Inputs, analysis, testing
    >>> @analysis(name="Peak", columns={"peak": "A"})
    ... def peak(run, runs=Inputs(ids="A")):
    ...     for r in runs:
    ...         run.emit(peak=max(r["ids"]))
    >>> testing.start(peak, runs=[{"columns": {"ids": [1e-6, 3e-6, 2e-6]}}]).wait().points
    [{'peak': 3e-06}]

    Drivers are used as given: ``connect`` and ``disconnect`` are not called, and
    NanoApp's worker is not involved. For your own driver, build it and call
    ``connect`` yourself before the run (``meter = MyMeter(); meter.connect("ADDR")``),
    or it has no link yet. In ``roles={"out": (meter, "main")}`` the second item is one
    of the names in the driver's ``channels=``.

    Testing a driver under limits: a walk in steps, a refused voltage, and the safe
    state (0 V) at the end, on the ready-made simulator in place of your driver:

        >>> from nanoapp_sdk import experiment, kinds, testing
        >>> @experiment(name="Up", columns={"v": "V"})
        ... def up(run, out: kinds.SourceMeter):
        ...     out.set_voltage(2.0)
        ...     out.set_voltage(99.0)
        >>> meter = testing.SimSourceMeter(noise=0)
        >>> meter.connect("ADDR")
        >>> limits = {"max_step": 1.0, "max_voltage": 5.0}
        >>> result = testing.start(up, roles={"out": (meter, "a")}, limits=limits).wait()
        >>> result.state, meter.history
        ('failed', [('a', 1.0), ('a', 2.0), ('a', 1.0), ('a', 0.0)])

    Example:

        >>> from nanoapp_sdk import experiment, testing
        >>> @experiment(name="Line", columns={"x": "V", "y": "A"})
        ... def line(run):
        ...     for x in run.sweep(0, 1, 0.5):
        ...         run.emit(x=x, y=2 * x)
        >>> handle = testing.start(line)
        >>> result = handle.wait(timeout=20)
        >>> result.state
        'done'
        >>> result.points[-1]
        {'x': 1.0, 'y': 2.0}
        >>> result.progress
        (3, 3)
        >>> len(handle.points)
        3
    """
    decl = _spec_of(experiment, runs is not None)
    if isinstance(decl, DeclaredAnalysis):
        return _launch(
            decl, params, {}, limits, stop_after, None, inputs=_input_runs(decl, runs)
        )
    roles = _with_defaults(decl, roles)
    return _launch(decl, params, roles, limits, stop_after, at_end, switches=switches)


def _launch(
    decl,
    params,
    roles,
    limits,
    stop_after,
    at_end,
    inputs=None,
    on_event=None,
    before=None,
    switches=None,
):
    """Check a run's request, then start it on a thread; the one way a run is started.

    The request is refused with ``ParameterError`` before anything starts. ``before()``,
    if given, is called once it is accepted and ahead of the thread (the command line prints
    its header there), and ``on_event(kind, payload)`` hears each point, progress, log and
    layout as it happens (see ``engine.execute``).
    """
    if inputs is None:
        fill_values(decl.spec.parameters, params)
        bind(decl, roles, limits, at_end, switches)
    else:
        for fields, _runs in inputs:
            fill_values(decl.spec.parameters, {**(params or {}), **fields})
    if before is not None:
        before()
    return _Handle(
        decl, params, roles, limits, stop_after, at_end, inputs, on_event, switches
    )


def _form_of(experiment, params, roles, switches=None):
    """The ``decl`` and ``Form`` of an experiment for these values and instruments."""
    decl = _spec_of(experiment)
    values = fill_values(decl.spec.parameters, params)
    bindings = bind(decl, _with_defaults(decl, roles), None, None, switches)
    return decl, build_form(decl, values, _roles_data(decl, bindings))


class FormError(Exception):
    """The author's ``check``, ``layout``, ``confirm`` or ``plan`` returned something unusable.

    The message names the function, its file and line, and what is wrong; ``what``
    is "check", "layout", "confirm" or "plan", and ``file`` and ``line`` say where the function
    is. (An exception raised *inside* the function is not this: it comes out as it was.)

    Example:
        >>> from nanoapp_sdk import experiment, testing
        >>> @experiment(name="Say", columns={"x": "V"}, confirm=lambda form: "Sweep")
        ... def say(run):
        ...     run.emit(x=0.0)
        >>> try:
        ...     testing.confirm(say)
        ... except testing.FormError as error:
        ...     print(error.what, "-", error.message)
        confirm - confirm must return a list of lines (text); got 'Sweep'
    """

    def __init__(self, what, name, message, file, line):
        super().__init__(f"{what} function '{name}' ({file}, line {line}): {message}")
        self.what = what
        self.message = message
        self.file = file
        self.line = line


def _as_raised(call, decl, form, what):
    """``call(decl, form)``; the author's own exception comes out as it was raised."""
    try:
        return call(decl, form)
    except PluginError as error:
        if error.__cause__ is not None:
            raise error.__cause__
        func = getattr(decl, what)
        info = error.error
        raise FormError(
            what, getattr(func, "__name__", "?"), info.message, info.file, info.line
        ) from None


def check(experiment, *, params=None, roles=None, switches=None):
    """The problems the experiment's ``check`` finds: ``[{"field", "message"}]``, in order.

    ``params`` and ``roles`` are as for ``start``: a driver, ``(driver, channel)``,
    ``(driver, channel, settings)``, a list of those for a list role, None for an optional
    one. ``check`` sees the channel as ``"{driver name}:{channel}"``. An empty list says the
    form is acceptable; so does an experiment without ``check``. An exception raised by
    ``check`` is raised here as it was; a field the form does not have is an error.

    Example:

        >>> from nanoapp_sdk import Param, experiment, testing
        >>> def check_top(form):
        ...     if form.top > 5:
        ...         return {form.field("top"): "Too high"}
        >>> @experiment(name="Top", columns={"x": "V"}, check=check_top)
        ... def top(run, top: float = Param(1.0)):
        ...     run.emit(x=top)
        >>> testing.check(top, params={"top": 9})
        [{'field': 'top', 'message': 'Too high'}]
        >>> testing.check(top)
        []
    """
    decl, form = _form_of(experiment, params, roles, switches)
    return _as_raised(run_check, decl, form, "check")


def layout(experiment, *, params=None, roles=None, switches=None):
    """The ``Layout`` the experiment's ``layout`` gives for these values, or None without one.

    Arguments as for ``check``. A refused layout raises as it would fail a run.

    Example:

        >>> from nanoapp_sdk import Layout, Param, experiment, testing
        >>> def columns(form):
        ...     return Layout({f"v{i}": "V" for i in range(form.n)})
        >>> @experiment(name="Many", layout=columns)
        ... def many(run, n: int = Param(2)):
        ...     run.emit(v0=0.0, v1=0.0)
        >>> list(testing.layout(many, params={"n": 3}).columns)
        ['v0', 'v1', 'v2']
    """
    decl, form = _form_of(experiment, params, roles, switches)
    return _as_raised(run_layout, decl, form, "layout")


def confirm(experiment, *, params=None, roles=None, switches=None):
    """The lines the experiment's ``confirm`` shows before a run: text or language dicts.

    Arguments as for ``check``. An experiment without ``confirm`` has no lines. Each pick carries
    its driver's ``model`` and ``switches``; ``switches`` is as for ``start`` (``{role: {name: bool}}``).

    Example:

        >>> from nanoapp_sdk import Param, experiment, testing
        >>> @experiment(name="Say", columns={"x": "V"},
        ...             confirm=lambda form: [f"Sweep to {form.top} V"])
        ... def say(run, top: float = Param(1.0)):
        ...     run.emit(x=top)
        >>> testing.confirm(say, params={"top": 2})
        ['Sweep to 2.0 V']
    """
    decl, form = _form_of(experiment, params, roles, switches)
    return _as_raised(run_confirm, decl, form, "confirm")


def plan(experiment, *, params=None, roles=None, switches=None):
    """What the experiment's ``plan`` says the run sets: ``{"levels": {role: [...]}, "seconds", "points", "rows"}``.

    Arguments as for ``check``. The levels are the whole lists, in the order the run sets them
    (the app thins them to 20,000 points to draw); ``seconds`` and ``points`` are None unless
    ``plan`` gives them. An experiment without ``plan`` has no levels.

    Example:

        >>> from nanoapp_sdk import Param, experiment, kinds, testing
        >>> @experiment(name="Up", columns={"x": "V"},
        ...             plan=lambda form: {"out": [0, form.top]})
        ... def up(run, out: kinds.SourceMeter, top: float = Param(1.0)):
        ...     out.set_voltage(0)
        ...     out.set_voltage(top)
        >>> testing.plan(up, params={"top": 2})
        {'levels': {'out': [0.0, 2.0]}, 'seconds': None, 'points': None, 'rows': None}
    """
    decl, form = _form_of(experiment, params, roles, switches)
    return _as_raised(run_plan, decl, form, "plan")


class _Handle:
    """A run on another thread. See ``start``."""

    def __init__(
        self,
        decl,
        params,
        roles,
        limits,
        stop_after,
        at_end,
        inputs,
        on_event,
        switches=None,
    ):
        self._control = Control()
        self._points = []
        self._result = None
        self._ended = threading.Event()
        self._heard = on_event

        def work():
            try:
                self._result = execute(
                    decl,
                    params,
                    roles,
                    limits,
                    self._control,
                    stop_after=stop_after,
                    on_event=self._on_event,
                    at_end=at_end,
                    inputs=inputs,
                    switches=switches,
                )
            except BaseException as exc:  # a fault of the SDK itself, not of the author
                self._result = Result(state="failed", error=_run_error(exc))
            finally:
                self._control.finish()
                self._ended.set()

        threading.Thread(target=work, daemon=True).start()

    def _on_event(self, kind, payload):
        if kind == "point":
            self._points.append(payload)
        if self._heard is not None:
            self._heard(kind, payload)

    def pause(self, timeout=None):
        self._control.request_pause()
        return self._control.wait_until_paused(timeout)

    def resume(self):
        self._control.request_resume()

    def stop(self):
        self._control.request_stop()

    def wait(self, timeout=None):
        """The result once the run is over; None if it is not over after ``timeout`` seconds.

        An event waited on in short turns, not ``Thread.join``: Ctrl+C can interrupt it on
        every system, and on Python 3.11 ``is_alive`` turns False after a ``join`` that
        Ctrl+C interrupted, although the thread still runs.
        """
        end = None if timeout is None else time.monotonic() + timeout
        while not self._ended.is_set():
            left = None if end is None else end - time.monotonic()
            if left is not None and left <= 0:
                return None
            self._ended.wait(0.1 if left is None else min(0.1, left))
        return self._result

    @property
    def points(self):
        return list(self._points)


def _spec_of(experiment, with_runs=False):
    decl = getattr(experiment, "__nanoapp__", None)
    if isinstance(decl, DeclaredAnalysis):
        if not with_runs:
            raise ParameterError(
                "an analysis needs the runs it reads: testing.start(analysis, runs=[...])"
            )
        return decl
    if not isinstance(decl, DeclaredExperiment):
        raise TypeError(
            f"{experiment!r} is not an experiment: write @experiment(...) above the function"
        )
    if with_runs:
        raise TypeError(f"{experiment!r} is an experiment: runs= is for an @analysis")
    return decl


def _input_runs(decl, runs):
    """The ``input_sets`` of the ``runs`` of ``start``."""
    if not isinstance(runs, (list, tuple)):
        raise ParameterError(
            "an analysis needs runs=[...]: dicts with 'columns', or results of a run"
        )
    inputs = []
    for number, item in enumerate(runs):
        if hasattr(item, "points"):  # the result of an experiment's run
            item = {
                "columns": {
                    key: [point[key] for point in item.points]
                    for key in (item.points[0] if item.points else {})
                }
            }
        if not isinstance(item, dict):
            raise ParameterError(
                f"runs[{number}] must be a dict or a run's result; got {item!r}"
            )
        inputs.append(
            {
                "id": str(number + 1),
                "name": item.get("name", f"run {number + 1}"),
                "sample": item.get("sample"),
                "fields": item.get("fields") or {},
                "parameters": item.get("parameters") or {},
                "units": dict(decl.spec.runs.columns),
                "columns": item.get("columns"),
            }
        )
    return input_sets(decl.spec.runs, inputs)


_DEFAULT_CHANNELS = (
    "a",
    "b",
)  # the simulated meter's channels a role gets without asking


def _with_defaults(decl, roles):
    """``roles`` with every argument left out bound to a new ``SimSourceMeter``, if it can be.

    Source meters left to the default take channels ``a`` and ``b`` only (the transistor's
    gate and drain); the diode on ``c`` is wired by asking for it in ``roles``.
    """
    roles = dict(roles or {})
    missing = [
        (role.name, decl.kinds[role.name])
        for role in decl.spec.roles
        if role.shape == "one" and role.name not in roles
    ]
    if not missing:
        return roles
    sim = None
    taken = 0
    for argument, kind in missing:
        if issubclass(kind, _kinds.SourceMeter):
            if sim is None:
                sim = SimSourceMeter()
            channels = _DEFAULT_CHANNELS
            if taken == len(channels):
                raise ParameterError(
                    f"'{argument}': a source meter left to the default takes only "
                    f"channels a and b; give roles={{'{argument}': (driver, 'c')}}, "
                    f"or --role {argument}=c on the command line"
                )
            roles[argument] = (sim, channels[taken])
            taken += 1
        elif issubclass(kind, _kinds.Raw):
            if sim is None:
                sim = SimSourceMeter()
            roles[argument] = sim
        else:
            raise ParameterError(
                f"'{argument}': no simulated {kind.__name__} exists; "
                f"give roles={{'{argument}': (driver, channel)}}"
            )
    return roles


class DCMeter(_kinds.Kind):
    """The Keithley plugin's kind, copied by name: the simulator plays it too."""

    label = {"en": "DC meter", "it": "Misuratore DC"}
    methods = (
        "start_meter",
        "meter_voltage",
        "meter_current",
        "end_meter",
        "set_voltage",
        "measure_voltage",
    )
    limits = ("max_voltage", "max_step", "step_delay", "current_limit")
    limit_units = {
        "max_voltage": "V",
        "max_step": "V",
        "step_delay": "s",
        "current_limit": "A",
    }
    setting = ("voltage", "V", "set_voltage")
    level = "measure_voltage"
    bound = "max_voltage"
    safe = "end_meter"
    at_end = ("zero",)

    @classmethod
    def call(cls, link, method, *args):
        if method in ("start_meter", "end_meter"):
            link.send("_meter_walker", cls.walker(link))
            link.state["limited"] = False
        elif method == "set_voltage" and args and args[0] != cls.zero:
            cls._limit(link, args[0])
        value = super().call(link, method, *args)
        if method == "start_meter":  # by the meter's own limit
            link.state["limited"] = True
        return value

    @classmethod
    def _limit(cls, link, level):
        """The channel's current limit, sent once before a level off zero."""
        amps = link.limits.get("current_limit")
        if amps is None or link.state.get("limited"):
            return
        try:
            link.send("set_current_limit", amps)
            link.state["limited"] = True
        except LimitError:  # not at the level it is at: nearer zero is safer without
            held = link.state.get(cls.setting[0])
            if not isinstance(held, float) or abs(level) >= abs(held):
                raise

    @classmethod
    def make_safe(cls, link):
        """``end_meter``, which walks what it must; then to zero a level still held off it: set
        with no meter started, or left by a walk that failed."""
        try:
            link.send("_meter_walker", cls.walker(link))
            link.send(cls.safe)
        finally:  # a voltmeter holds no level, so its channel is not walked
            if link.state.get(cls.setting[0], cls.zero) != cls.zero:
                super().make_safe(link)


@driver(name="Simulated source meter", channels=("a", "b", "c"))
class SimSourceMeter(_kinds.SourceMeter, DCMeter):
    """A three-channel source meter with a made-up transistor and a made-up diode.

    Channel ``a`` is the transistor's gate, ``b`` its drain and ``c`` a diode between
    ``c`` and ground, independent of the other two.

    ``SimSourceMeter(seed=0, noise=1e-9)``: the noise on a current reading is repeatable
    from the seed; ``noise=0`` switches it off. ``voltages`` is the present voltage of
    each channel (``{"a": 0.0, "b": 0.0, "c": 0.0}`` at first) and ``history`` every
    ``(channel, volts)`` it was asked for, in order. ``set_current_limit`` is kept in
    ``current_limits``, and a current read never exceeds its channel's limit in size (no
    limit asked, no clipping). The transistor is ``FET``, a
    ``_simfet.FetModel`` with known values (``meter.FET = FetModel(...)`` changes them for one
    meter): a square law above its threshold, an exponential below it (``ss`` volts per decade),
    a threshold ``vth_forward`` while the gate rises and ``vth_backward`` while it falls, and a gate
    current of ``gate_leak`` per volt. With a noise, the transistor's currents get a relative noise
    of ``FET.noise``; ``noise`` itself is in amperes, for the diode. The diode's current follows
    Shockley's law with a series resistance: about
    ``-IS`` in reverse, rising steeply from about 0.5 V to a milliampere near 0.7 V and bending to a straight line
    of slope ``1 / RS`` far above. ``query("*IDN?")`` answers a line starting with ``NanoApp,SimSourceMeter``; any
    other raw command is a ``ValueError``.
    It plays the Keithley's ``DCMeter`` too, ``meters`` holding the mode of each started
    meter: a voltmeter reads the channel's voltage and no current, an ammeter sources 0 V.

    Example:

        >>> from nanoapp_sdk import testing
        >>> meter = testing.SimSourceMeter(noise=0)
        >>> meter.set_voltage("a", 20.0)
        >>> meter.set_voltage("b", 0.1)
        >>> meter.measure_current("b") > 1e-6
        True
        >>> meter.history
        [('a', 20.0), ('b', 0.1)]
        >>> meter.query("*IDN?").startswith("NanoApp,SimSourceMeter")
        True
    """

    FET = FetModel()  # the transistor's true values; set ``meter.FET`` to change them
    IS = 1e-14  # amperes: the diode's saturation current, about its reverse current
    N = 1.0  # the diode's ideality factor, 1 for an ideal silicon junction
    VT = 0.02585  # volts: thermal voltage near 300 K
    RS = 50.0  # ohms: the diode's series resistance, which makes it a line at high current

    def __init__(self, seed=0, noise=1e-9):
        self.voltages = {"a": 0.0, "b": 0.0, "c": 0.0}
        self.history = []
        self.current_limits = {}  # channel -> amperes asked for with set_current_limit
        self._noise = noise
        self._random = random.Random(seed)
        self._rising = True  # the gate's last step direction, which picks the threshold
        self.meters = {}  # channel -> the mode of its meter, from start_meter to end_meter
        self._walkers = {}  # channel -> the walk the DC meter kind gave: the channel's steps

    def connect(self, address=None):
        return None

    def identify(self):
        from nanoapp_sdk import __version__

        return f"NanoApp,SimSourceMeter,0,{__version__}"

    def _channel(self, channel):
        if channel not in self.voltages:
            raise ValueError(
                f"the simulated source meter has no channel {channel!r}; "
                f"its channels are: a, b, c"
            )
        return channel

    def set_voltage(self, channel, volts):
        volts = float(volts)
        if self._channel(channel) == "a":
            if volts > self.voltages["a"]:
                self._rising = True
            elif volts < self.voltages["a"]:
                self._rising = False
        self.voltages[channel] = volts
        self.history.append((channel, volts))

    def set_current_limit(self, channel, amps):
        self.current_limits[self._channel(channel)] = float(amps)

    def measure_voltage(self, channel):
        return self.voltages[self._channel(channel)]

    def measure_current(self, channel):
        fet = self.FET
        if self._channel(channel) == "a":
            current = gate_current(fet, self.voltages["a"])
        elif channel == "c":
            current = self._diode(self.voltages["c"])
        else:
            vth = fet.polarity * (fet.vth_forward if self._rising else fet.vth_backward)
            current = drain_current(fet, self.voltages["a"], self.voltages["b"], vth)
        if self._noise:
            if channel == "c":
                current += self._random.gauss(0.0, self._noise)
            else:  # the transistor's noise is relative to its current
                current *= 1.0 + self._random.gauss(0.0, fet.noise)
        limit = self.current_limits.get(channel)
        if limit is not None:  # the instrument's clamp: the current sits at the limit
            current = max(-limit, min(limit, current))
        return float(current)

    def start_meter(self, channel, mode, limit):
        """``"voltmeter"`` reads the channel's voltage and no current; ``"ammeter"`` sources 0 V."""
        if mode not in ("voltmeter", "ammeter", "as_is"):
            raise ValueError(f'mode {mode!r} is not "voltmeter", "ammeter" or "as_is"')
        if mode == "ammeter":
            self._walk_to_zero(channel)
        self.meters[channel] = mode

    def meter_voltage(self, channel):
        self._metered(channel)
        return self.voltages[channel]

    def meter_current(self, channel):
        if self._metered(channel) == "voltmeter":
            return 0.0
        return self.measure_current(channel)

    def end_meter(self, channel):
        if self.meters.get(channel) == "ammeter":
            self._walk_to_zero(channel)
        self.meters.pop(channel, None)  # only once undone: a failure is tried again

    def _meter_walker(self, channel, walk):
        self._walkers[channel] = walk

    def _walk_to_zero(self, channel):
        """The channel down to 0 V under the steps the kind gave; one step without them."""
        walk = self._walkers.get(channel) or (lambda start, target, send: send(target))
        walk(
            self.voltages[self._channel(channel)],
            0.0,
            lambda volts: self.set_voltage(channel, volts),
        )

    def _metered(self, channel):
        if channel not in self.meters:
            raise RuntimeError(
                f"channel {channel!r} is not a meter: call start_meter first"
            )
        return self.meters[channel]

    def _diode(self, volts):
        """The diode's current at ``volts`` across diode and series resistance."""
        scale = self.N * self.VT
        if volts <= 0:  # I * RS is far below a volt: a few steps settle it
            current = 0.0
            for _ in range(3):
                current = self.IS * math.expm1((volts - current * self.RS) / scale)
            return current
        # Forward: bisect on the current, whose voltage is explicit, so nothing overflows.
        low, high = 0.0, volts / self.RS
        for _ in range(200):
            middle = (low + high) / 2
            if scale * math.log1p(middle / self.IS) + middle * self.RS > volts:
                high = middle
            else:
                low = middle
        return (low + high) / 2

    def write(self, command):
        raise ValueError(f"the simulated source meter accepts no write: {command!r}")

    def query(self, command):
        if command == "*IDN?":
            return self.identify()
        raise ValueError(f"the simulated source meter does not know {command!r}")


@driver(name="Simulated cryostat", channels=("sample",))
class SimCryostat(_kinds.TemperatureController):
    """A one-channel cryostat whose temperature follows the set point with a lag.

    Channel ``sample`` starts at 300 K. After ``set_temperature`` the temperature moves
    to the set point as a first-order lag with ``time_constant`` seconds (0: at once),
    from where it was, plus Gaussian noise of ``noise`` kelvin (0: none, ``seed`` makes
    it repeatable). ``history`` holds every ``(channel, kelvin)`` asked for, in order.
    ``clock`` is the time source, ``time.monotonic``; a test may give its own.

    Example:

        >>> from nanoapp_sdk import testing
        >>> cryostat = testing.SimCryostat(noise=0, time_constant=0)
        >>> cryostat.read_temperature("sample")
        300.0
        >>> cryostat.set_temperature("sample", 80.0)
        >>> cryostat.read_temperature("sample"), cryostat.history
        (80.0, [('sample', 80.0)])
    """

    def __init__(self, seed=0, noise=0.01, time_constant=5.0, clock=time.monotonic):
        self.history = []
        self.time_constant = time_constant
        self._noise = noise
        self._random = random.Random(seed)
        self._clock = clock
        self._setpoint = self._from = 300.0
        self._since = clock()

    def connect(self, address=None):
        pass

    def identify(self):
        from nanoapp_sdk import __version__

        return f"NanoApp,SimCryostat,0,{__version__}"

    def _channel(self, channel):
        if channel != "sample":
            raise ValueError(
                f"the simulated cryostat has no channel {channel!r}; "
                "its channel is: sample"
            )

    def _temperature(self):
        if self.time_constant <= 0:
            return self._setpoint
        lag = math.exp(-(self._clock() - self._since) / self.time_constant)
        return self._setpoint + (self._from - self._setpoint) * lag

    def set_temperature(self, channel, kelvin):
        self._channel(channel)
        kelvin = float(kelvin)
        self._from, self._since = self._temperature(), self._clock()
        self._setpoint = kelvin
        self.history.append((channel, kelvin))

    def read_setpoint(self, channel):
        self._channel(channel)
        return self._setpoint

    def read_temperature(self, channel):
        self._channel(channel)
        reading = self._temperature()
        if self._noise:
            reading += self._random.gauss(0.0, self._noise)
        return float(reading)
