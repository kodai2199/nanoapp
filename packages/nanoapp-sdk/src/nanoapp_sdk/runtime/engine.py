"""Runs one experiment to its end and leaves its instruments safe.

One set of code for the dev mode (one process) and, in M2, the worker.
"""

from __future__ import annotations

import contextlib
import math
import os
import threading
import traceback
from types import MappingProxyType
from dataclasses import dataclass, field

from nanoapp_sdk.declare.form import (
    PluginError,
    _where,
    build_form,
    layout_parts,
    role_settings,
    run_check,
    run_layout,
)
from nanoapp_sdk.runtime.run import Run
from nanoapp_sdk._text import plain
from nanoapp_sdk.declare.driver import DeclaredDriver
from nanoapp_sdk.errors import Aborted, LimitError, OutputOff, ParameterError
from nanoapp_sdk.kinds import _put_back
from nanoapp_sdk.values import fill_values

_SDK_FOLDER = os.path.dirname(os.path.dirname(os.path.abspath(__file__))) + os.sep


@dataclass
class RunError:
    """Why a run failed, pointing at the author's own code."""

    type: str  # the exception's class name
    message: str
    file: str  # the innermost file of the traceback that is not part of the SDK
    line: int
    traceback: str
    it: str = ""  # the error's Italian words, when it has an `it` attribute

    def __str__(self) -> str:
        return f"{self.type}: {self.message} ({self.file}, line {self.line})"


@dataclass
class Result:
    """How a run ended."""

    state: str = "done"  # "done", "stopped" or "failed"
    points: list = field(default_factory=list)
    times: list = field(default_factory=list)  # seconds since the run began, per point
    log: list = field(default_factory=list)
    error: RunError | None = None
    progress: tuple | None = None  # the last (done, total) reported
    layout: object = None  # the Layout of an experiment that has a layout function
    kept: dict = field(
        default_factory=dict
    )  # binding name -> {"value", "unit"} left on
    started: bool = False  # the experiment function was called (False: refused before)
    problems: list = field(
        default_factory=list
    )  # [{"field", "message"}] the check found, when it refused the run


@dataclass
class Binding:
    """One instrument of an experiment, tied to a driver and a channel.

    ``argument`` is the binding's name (what the core routes calls by): the role's name,
    or ``"sources[1]"`` for the second item of a list role.
    """

    argument: str
    kind: type
    driver: object
    channel: str | None  # None for a whole-instrument kind
    limits: dict
    role: str = ""  # the role argument it belongs to
    index: int | None = None  # its place in a list role
    settings: object = None  # a Settings object, or None
    at_end: str = "zero"  # "zero" or "keep": how the run leaves the channel
    text: str = ""  # the channel as people read it: "Rack:c1"
    role_kind: type | None = None  # the experiment's own kind when it is not ``kind``


class Link:
    """The SDK's line to one bound channel; what a ``Kind`` receives (see ``kinds.Kind``)."""

    def __init__(self, binding, control, sink):
        self._binding = binding
        self._control = control
        self._sink = sink
        self.limits = dict(binding.limits)
        self.name = binding.argument
        self.state = {}
        self.at_end = getattr(binding, "at_end", "zero")
        self.owner = (
            None  # the one thread left to use the link, once a call was given up
        )

    def _mine(self):
        """Refuse a thread the end of input took over from, should its call return."""
        if self.owner not in (None, threading.get_ident()):
            raise RuntimeError(f"{self.name}: this call was given up; nothing is sent")

    def send(self, method, *args):
        self._mine()
        driver = getattr(self._binding.driver, method)
        setting = self._binding.kind.setting
        sets = setting and method == setting[2] and len(args) == 1
        with self.setting(args[0]) if sets else contextlib.nullcontext():
            try:
                if not self._binding.kind.whole_instrument:
                    args = (self._binding.channel, *args)
                value = driver(*args)
                self._mine()  # before anything is noted of a call that came back late
                return value
            except OutputOff:
                raise OutputOff(
                    f"The {self.name}'s output was switched off during the run"
                ) from None

    @contextlib.contextmanager
    def setting(self, value):
        """Around whatever moves the setting to ``value``: it may apply it and then raise,
        so until it returns ``state`` holds ``(low, high)``, the level somewhere between.
        A ``LimitError`` is a refusal before anything is sent: ``state`` stays as it was."""
        self._mine()
        name, number = self._binding.kind.setting[0], _number(value)
        held = self.state.get(name)
        if held is None or number is None:
            low, high = -math.inf, math.inf
        else:
            low, high = held if isinstance(held, tuple) else (held, held)
            low, high = min(low, number), max(high, number)
        self.state[name] = low, high
        try:
            yield
        except LimitError:
            self._mine()
            _put_back(self.state, name, held)
            raise
        self._mine()
        if number is not None:
            self.state[name] = number

    def has(self, method):
        return callable(getattr(self._binding.driver, method, None))

    def sleep(self, seconds):
        self._mine()
        self._control.sleep(seconds)

    def checkpoint(self):
        self._mine()
        self._control.checkpoint()

    def log(self, message):
        self._sink.log(str(message))


class Port:
    """What an experiment gets for a role argument: the kind's methods, positional only."""

    def __init__(
        self,
        kind,
        link,
        control,
        carry=None,
        settings=None,
        channel=None,
        at_end="zero",
    ):
        self._kind = kind
        self._link = link
        self._control = control
        self._carry = carry  # how a call is carried out; None: ``kind.call`` here
        self.settings = settings  # a Settings object, or None
        self.channel = channel  # the channel as people read it: "Rack:c1"
        self.at_end = at_end  # "zero" or "keep": how the run leaves the channel

    def __getattr__(self, method):
        kind = self._kind
        if method.startswith("_") or method not in (*kind.methods, *kind.extra):
            raise AttributeError(
                f"{kind.__name__} has no method '{method}'; "
                f"its methods are: {', '.join((*kind.methods, *kind.extra))}"
            )

        def call(*args, **kwargs):
            if kwargs:
                raise TypeError(
                    f"{self._link.name}.{method}() takes positional arguments only; "
                    f"write the values without names ({', '.join(kwargs)})"
                )
            self._control.checkpoint()
            if self._carry is not None:
                return self._carry(method, args)
            # the driver's own kind decides the walk, even when the experiment
            # declares a copy of the kind (it only names the methods)
            played = getattr(getattr(self._link, "_binding", None), "kind", kind)
            return played.call(self._link, method, *args)

        return call


class _Sink:
    """Collects what a run produces into a ``Result`` and passes it on to ``on_event``."""

    def __init__(self, result, on_event):
        self._result = result
        self._on_event = on_event

    def point(self, values, elapsed=None):
        self._result.points.append(values)
        if elapsed is not None:
            self._result.times.append(elapsed)
        self._event("point", dict(values))

    def progress(self, done, total):
        self._result.progress = (done, total)
        self._event("progress", (done, total))

    def log(self, text):
        self._result.log.append(text)
        self._event("log", text)

    def layout(self, layout):
        self._result.layout = layout
        self._event("layout", layout)

    def _event(self, kind, payload):
        if self._on_event is not None:
            self._on_event(kind, payload)


def _plays(obj, kind) -> bool:
    if isinstance(obj, kind):
        return True
    return kind.by_methods and all(
        callable(getattr(obj, method, None)) for method in kind.methods
    )


def _check_limit(argument, name, value):
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
    ):
        raise ParameterError(
            f"limit '{name}' for '{argument}' must be a finite number; got {value!r}"
        )
    if value < 0:
        raise ParameterError(
            f"limit '{name}' for '{argument}' cannot be negative; got {value!r}"
        )
    if name in ("max_step", "max_rate") and value == 0:
        raise ParameterError(
            f"limit '{name}' for '{argument}' cannot be zero: no change would be allowed"
        )
    return float(value)


def bind(
    decl,
    roles: dict,
    limits: dict | None,
    at_end: dict | None = None,
    switches: dict | None = None,
):
    """Check the bindings and limits of a run before it starts; return what ``execute`` needs.

    ``roles`` maps each role argument of the experiment to what fills it: a driver instance,
    ``(driver, channel)`` or ``(driver, channel, settings)`` where ``settings`` is a dict for
    the role's ``Settings``. A driver alone does for a whole-instrument kind or a one-channel
    driver. A required role takes one of these; an optional role may be left out or None; a
    list role takes a list of them, in the order the experiment gets them (counted against its
    ``min`` and ``max``). Refused with ``ParameterError``, naming the argument: a role
    argument left out, a name that is no role argument, an object that is not a ``@driver``
    instance, a driver that does not play the kind, an unknown channel (listing the real
    ones), a channel that does not play the kind, settings that do not fit.

    ``limits`` is either one dict for every binding (``{"max_step": 1.0}``) or a dict of
    such dicts keyed by role argument (or by one item of a list, ``"sources[1]"``). A limit
    name that no bound kind understands, a value that is not a finite number, a negative
    value or a ``max_step`` of zero is refused with ``ParameterError``.

    ``switches`` maps a role argument (or one item) to ``{switch name: bool}``; an undeclared
    name or a non-bool is refused. Missing names keep their default.
    ``at_end`` maps a role argument (or one item, ``"sources[1]"``) to ``"zero"`` or
    ``"keep"``; the rest take the role's first value. A value the role does not allow is
    refused.

    The result is a list of ``Binding``, one per instrument, in the experiment's order.
    """
    roles = dict(roles or {})
    arguments = [role.name for role in decl.spec.roles]
    for key in roles:
        if key not in arguments:
            listed = ", ".join(arguments) or "none"
            raise ParameterError(
                f"'{key}' is not an instrument of this experiment; its instruments are: {listed}"
            )
    bindings = []
    for role in decl.spec.roles:
        for index, given in enumerate(_given(decl, role, roles)):
            name = f"{role.name}[{index}]" if role.shape == "list" else role.name
            bindings.append(
                _bind_one(
                    decl, role, name, index if role.shape == "list" else None, given
                )
            )

    _check_distinct(bindings)
    _set_limits(bindings, arguments, limits)
    for binding in bindings:
        for name, value in binding.kind.default_limits.items():
            binding.limits.setdefault(name, float(value))
    _set_at_ends(decl, bindings, at_end)
    _give_switches(bindings, switches)
    return bindings


def _give_switches(bindings, given):
    """Check the chosen switches, then set ``driver.switches``: ``{channel: {name: bool}}``."""
    given = dict(given or {})
    names = {b.argument for b in bindings} | {b.role for b in bindings}
    for key in given.keys() - names:
        raise ParameterError(f"switches names '{key}', which is not an instrument")
    own = {}
    for binding in bindings:
        spec = getattr(getattr(binding.driver, "__nanoapp__", None), "spec", None)
        declared = spec.switches if spec else {}
        chosen = given.get(binding.argument, given.get(binding.role)) or {}
        for name, value in chosen.items():
            if name not in declared or not isinstance(value, bool):
                raise ParameterError(
                    f"'{binding.argument}': switch {name!r} must be true or false and "
                    f"one of: {', '.join(declared) or 'none'}"
                )
        if declared and binding.channel is not None:
            values = spec.switch_values(chosen)
            own.setdefault(id(binding.driver), (binding.driver, {}))[1][
                binding.channel
            ] = MappingProxyType(values)
    for driver, channels in own.values():
        driver.switches = MappingProxyType(channels)


def _check_distinct(bindings):
    """One channel serves one binding: two would fight over it, and end it twice."""
    seen = {}
    for binding in bindings:
        if binding.channel is None:
            continue
        key = (id(binding.driver), binding.channel)
        if key in seen:
            raise ParameterError(
                f"'{seen[key]}' and '{binding.argument}' are both bound to "
                f"{binding.text}; bind each channel once"
            )
        seen[key] = binding.argument


def _given(decl, role, roles: dict) -> list:
    """What fills ``role`` in ``roles``, as a list of the items (one, none or many)."""
    name, given = role.name, roles.get(role.name)
    if role.shape == "list":
        given = [] if given is None else given
        if not isinstance(given, list):
            raise ParameterError(
                f"'{name}' takes a list of instruments: "
                f"give roles={{'{name}': [(driver, channel), ...]}}"
            )
        if len(given) < role.min:
            raise ParameterError(
                f"'{name}': {len(given)} given; it needs at least {role.min}"
            )
        if role.max is not None and len(given) > role.max:
            raise ParameterError(
                f"'{name}': {len(given)} given; it takes at most {role.max}"
            )
        return given
    if isinstance(given, list):
        raise ParameterError(f"'{name}' takes one instrument, not a list")
    if given is None:
        if role.shape == "optional":
            return []
        raise ParameterError(
            f"instrument '{name}' ({decl.kinds[role.name].__name__}) is not bound; "
            f"give roles={{'{name}': (driver, channel)}}"
        )
    return [given]


def _bind_one(decl, role, argument, index, given) -> Binding:
    kind = decl.kinds[role.name]
    settings = None
    if isinstance(given, tuple) and len(given) in (2, 3):
        obj, channel = given[0], given[1]
        settings = given[2] if len(given) == 3 else None
    else:
        obj, channel = given, None
    info = getattr(type(obj), "__nanoapp__", None)
    if not isinstance(info, DeclaredDriver):
        raise ParameterError(
            f"'{argument}': {obj!r} is not a driver; use an object of a class "
            "marked with @driver"
        )
    played = kind
    if not _plays(obj, kind):
        played = _same_name(argument, info, kind)
    channels = [c.name for c in info.spec.channels]
    real = ", ".join(channels)
    if channel is not None and channel not in channels:
        raise ParameterError(
            f"'{argument}': driver '{plain(info.spec.name)}' has no channel {channel!r}; "
            f"its channels are: {real}"
        )
    if played.whole_instrument:
        channel = None
    elif channel is None:
        if len(channels) != 1:
            raise ParameterError(
                f"'{argument}': driver '{plain(info.spec.name)}' has several channels ({real}); "
                f"say which: roles={{'{argument}': (driver, '{channels[0]}')}}"
            )
        channel = channels[0]
    if not played.whole_instrument:
        _check_channel_plays(argument, played, info, channel)
    text = (
        plain(info.spec.name)
        if channel is None
        else f"{plain(info.spec.name)}:{channel}"
    )
    return Binding(
        argument,
        played,
        obj,
        channel,
        {},
        role=role.name,
        index=index,
        settings=role_settings(decl, role, settings, argument),
        at_end=decl.at_end_of(role)[0],
        text=text,
        role_kind=kind,
    )


def _same_name(argument, info, kind):
    """The kind of the driver that ``kind`` stands for: the same name, a superset of methods.

    A plugin's experiment may declare its own copy of a kind (D3): the driver's
    declaration, not the copy, decides how the channel walks.
    """
    named = [played for played in info.kinds if played.__name__ == kind.__name__]
    for played in named:
        if all(method in played.methods for method in kind.methods):
            return played
    if named:
        lacking = [m for m in kind.methods if all(m not in k.methods for k in named)]
        raise ParameterError(
            f"'{argument}': driver '{plain(info.spec.name)}' plays {kind.__name__} "
            f"without {', '.join(lacking)}, which the experiment calls"
        )
    raise ParameterError(
        f"'{argument}': driver '{plain(info.spec.name)}' does not play {kind.__name__}"
    )


def _check_channel_plays(argument, kind, info, channel):
    """A driver may give each channel its own kinds: the kind must be one of this channel's."""
    names = info.spec.channel_kinds(channel)
    if names is None or set(names) == {played.__name__ for played in info.kinds}:
        return
    members = [played for played in info.kinds if played.__name__ in names]
    if not any(issubclass(played, kind) for played in members):
        plays = ", ".join(played.__name__ for played in members)
        raise ParameterError(
            f"'{argument}': channel '{channel}' of {plain(info.spec.name)} "
            f"does not play {kind.__name__}; it plays {plays}"
        )


def _set_limits(bindings, arguments, limits):
    limits = limits or {}
    names = {binding.argument for binding in bindings}
    by_argument = bool(limits) and all(isinstance(v, dict) for v in limits.values())
    if by_argument:
        for argument, own in limits.items():
            if argument not in arguments and argument not in names:
                raise ParameterError(
                    f"limits for '{argument}', which is not an instrument "
                    f"of the experiment; instruments are: {', '.join(arguments)}"
                )
    for binding in bindings:
        own = (
            {**limits.get(binding.role, {}), **limits.get(binding.argument, {})}
            if by_argument
            else limits
        )
        for name, value in own.items():
            if name in binding.kind.limits:
                binding.limits[name] = _check_limit(binding.argument, name, value)
            elif by_argument:
                raise ParameterError(
                    f"limit '{name}' for '{binding.argument}' is not understood by "
                    f"{binding.kind.__name__}; it knows: {', '.join(binding.kind.limits)}"
                )
    if not by_argument:
        known = {name for binding in bindings for name in binding.kind.limits}
        for name in limits:
            if name not in known:
                raise ParameterError(
                    f"limit '{name}' is not understood by any instrument "
                    f"of the experiment; known limits: {', '.join(sorted(known)) or 'none'}"
                )


def _set_at_ends(decl, bindings, at_end):
    ends = dict(at_end or {})
    roles = {role.name: role for role in decl.spec.roles}
    names = {binding.argument for binding in bindings}
    for key in ends:
        if key not in roles and key not in names:
            raise ParameterError(
                f"at_end names '{key}', which is not an instrument of the experiment; "
                f"instruments are: {', '.join(roles) or 'none'}"
            )
    for binding in bindings:
        value = ends.get(binding.argument, ends.get(binding.role))
        if value is None:
            continue
        allowed = decl.at_end_of(roles[binding.role])
        if value not in allowed:
            raise ParameterError(
                f"'{binding.argument}': at_end {value!r} is not allowed here; "
                f"it may end as: {', '.join(allowed)}"
            )
        binding.at_end = value


def _run_error(exc: BaseException) -> RunError:
    """The error as the author needs it: pointing at the innermost frame outside the SDK."""
    frames = traceback.extract_tb(exc.__traceback__)
    mine = [
        f for f in frames if not os.path.abspath(f.filename).startswith(_SDK_FOLDER)
    ]
    frame = (mine or frames or [None])[-1]
    return RunError(
        type=type(exc).__name__,
        message=str(exc),
        file=frame.filename if frame else "",
        line=frame.lineno if frame and frame.lineno else 0,
        traceback="".join(traceback.format_exception(exc)),
        it=exc.it if isinstance(getattr(exc, "it", None), str) else "",
    )


def arrange(decl, by_role: dict) -> dict:
    """What the experiment function gets per role: a port, None (optional, left out) or a list.

    ``by_role`` maps each role's name to the list of its ports, in order.
    """
    arranged = {}
    for role in decl.spec.roles:
        made = by_role.get(role.name, [])
        if role.shape == "list":
            arranged[role.name] = list(made)
        else:
            arranged[role.name] = made[0] if made else None
    return arranged


def play(
    decl, values, ports, control, sink, result, stop_after=None, form=None, layout=None
) -> bool:
    """Run ``decl.func`` on the calling thread and settle ``result.state`` and ``.error``.

    Returns whether the function started: False when the layout was refused or raised
    first, and then nothing has touched an instrument, so no ending is due.

    The part of a run that is the same in one process and in a worker. ``ports`` maps each
    role argument to what the function gets for it (see ``arrange``; the worker's ports
    carry their calls to the app core); the ending rules are those of ``execute``.

    When the decl has a ``layout`` function it is called once, with ``form``, before the
    function: the columns of the run come from it, ``sink.layout`` is told, and a refusal
    fails the run before any instrument call. A caller that has already run it (``_vet``)
    passes the checked ``Layout`` as ``layout``, and it is not called again.
    """
    error = None
    try:
        columns, log_columns = decl.spec.units, decl.log_columns
        if decl.layout is not None:
            if layout is None:
                if form is None:
                    form = build_form(decl, values, None)
                layout = run_layout(decl, form)
            columns, _labels, _plots, log_columns = layout_parts(layout)
            sink.layout(layout)
        run = Run(control, columns, sink, stop_after, log_columns)
        # a parameter its ``when`` hides is None, as the form sees it
        given = {p.name: values.get(p.name) for p in decl.spec.parameters}
        result.started = True  # before the call: nothing that ends it can unsay it
        decl.func(run, **ports, **given)
    except Aborted:
        pass
    except PluginError as exc:
        error = exc.error
    except Exception as exc:
        error = _run_error(exc)
    if control.stop_requested:
        result.state = "stopped"
    elif error is not None:
        result.state, result.error = "failed", error
    return result.started


class _NoLayout:
    """A sink that passes on everything but ``layout`` (told once, by the first call)."""

    def __init__(self, sink):
        self._sink = sink

    def __getattr__(self, name):
        return getattr(self._sink, name)

    def layout(self, layout):
        pass


def play_sets(decl, sets, control, sink, result, stop_after=None) -> bool:
    """Call an analysis once per set: ``sets`` is ``[(values, form, layout, runs)]``.

    The rows, the log and the plots of every call go to the one ``result``; a call that
    ends in Stop or an error ends the whole (``result.state`` says how). Returns whether
    the function started.
    """
    started = False
    for number, (values, form, layout, runs) in enumerate(sets):
        if result.state != "done":
            break
        started = (
            play(
                decl,
                values,
                {decl.spec.runs.argument: runs[0] if decl.single else runs},
                control,
                sink if number == 0 else _NoLayout(sink),
                result,
                stop_after,
                form,
                layout,
            )
            or started
        )
    return started


def _number(value):
    """``value`` as a float when it is a finite number (not a bool), else None."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        return float(value) if math.isfinite(value) else None
    except OverflowError:
        return None


def kept_state(kind, link):
    """What a kept channel is left at: ``{"value": float | None, "unit": text}``.

    None when the kind has no setting. The value is the one the run set, or None after a set
    that raised. A channel never set: what the kind's ``level`` reads; a failing read gives
    None.
    """
    if not kind.setting:
        return None
    name, unit, _setter = kind.setting
    value = link.state.get(name)
    if value is None and kind.level:  # never set
        try:
            value = link.send(kind.level)
        except Exception:
            value = None
    return {"value": _number(value), "unit": unit}


def _facts_of(binding) -> dict:
    """The ``model`` and ``switches`` of a binding's driver and channel. The ``label`` is the core's alone: a run
    made here (``testing``) has none, so ``Pick.label`` is None."""
    spec = binding.driver.__nanoapp__.spec
    chosen = getattr(binding.driver, "switches", {}).get(binding.channel, {})
    return {
        "model": plain(spec.name),
        "switches": spec.switch_facts(chosen) if binding.channel else {},
    }


def _roles_data(decl, bindings) -> dict:
    """The picked channels of ``bindings`` as plain data (what ``build_form`` takes)."""
    data = {}
    for role in decl.spec.roles:
        items = [
            {
                "channel": binding.text,
                "kind": binding.kind.__name__,
                "settings": binding.settings.as_dict() if binding.settings else {},
                "limits": dict(binding.limits),
                **_facts_of(binding),
            }
            for binding in bindings
            if binding.role == role.name
        ]
        data[role.name] = (
            items if role.shape == "list" else (items[0] if items else None)
        )
    return data


def _vet(decl, form, result) -> tuple:
    """Run ``check`` and ``layout``: ``(ok, layout)``; not ok (``result`` failed) if refused.

    A problem the check finds, or an error in the author's check or layout, fails the run
    before any instrument call, as the worker's ``start`` does. ``layout`` is the checked
    ``Layout`` (None without a layout function): ``play`` uses it, so the author's function
    runs once per run.
    """
    layout = None
    try:
        if decl.check is not None:
            problems = run_check(decl, form)
        else:
            problems = []
        if not problems and decl.layout is not None:
            layout = run_layout(decl, form)
    except PluginError as exc:
        result.state, result.error = "failed", exc.error
        return False, None
    if problems:
        shown = "; ".join(f"{p['field']}: {plain(p['message'])}" for p in problems)
        file, line = _where(decl.check)
        message = f"the form has problems: {shown}"
        result.state, result.problems = "failed", problems
        result.error = RunError("ParameterError", message, file, line, message)
        return False, None
    return True, layout


def _analyse(decl, params, inputs, control, stop_after, on_event) -> Result:
    """``execute`` of an analysis: one call per set of input runs (see ``play_sets``)."""
    sets = []
    for fields, runs in inputs:
        values = fill_values(decl.spec.parameters, {**(params or {}), **fields})
        form = (
            build_form(decl, values, {})
            if decl.layout is not None or decl.check is not None
            else None
        )
        sets.append((values, form, runs))
    result = Result()
    sink = _Sink(result, on_event)
    try:
        vetted = []
        for values, form, runs in sets:  # every set is checked before any call
            ok, layout = _vet(decl, form, result)
            if not ok:
                return result
            vetted.append((values, form, layout, runs))
        play_sets(decl, vetted, control, sink, result, stop_after)
        control.disarm()
    finally:
        control.finish()
    return result


def execute(
    decl,
    params: dict | None,
    roles: dict,
    limits: dict | None,
    control,
    stop_after=None,
    on_event=None,
    at_end: dict | None = None,
    inputs: list | None = None,
    switches: dict | None = None,
) -> Result:
    """Run ``decl.func`` on the calling thread and return the result.

    Before the run: ``check_values`` on ``params`` and ``bind`` (with ``roles``, ``limits``
    and ``at_end``); their ``ParameterError`` is raised to the caller and nothing has been
    sent to any instrument. Then the experiment's ``check``, if it has one: a problem it
    finds (``result.problems``) or an error in it fails the run, with ``started`` False,
    before any instrument call and with no ending.

    The run: the function receives the ``Run`` and, by name, one port per role argument
    (or None, or a list of ports: see ``bind``) and one value per parameter. A port accepts
    the kind's methods with positional arguments only; each call is a checkpoint and then
    goes through ``Kind.call``; ``port.channel`` and ``port.settings`` say where it is and
    how it was set up. An unknown method is an ``AttributeError`` naming the kind and
    listing its methods.

    The outcome: "stopped" if Stop was requested before the function ended (however it
    ended), "failed" with a ``RunError`` if it raised, else "done". Then the control is
    disarmed and every binding is left as its at_end says. ``Kind.make_safe`` is called for
    each one that ends "zero", each on its own: a failure there adds the log line ``safe
    state failed: <argument>: <message>`` and does not stop the others; a run that was
    "done" becomes "failed" with that error. A binding that ends "keep" is left as it is,
    and ``result.kept`` says what it was left at (see ``kept_state``); a value that could
    not be read is None there and the log says so. When the function never started (the
    layout was refused or raised), no ending runs at all: no channel was touched.

    An analysis passes ``inputs``, the ``[(fields, [InputRun])]`` of ``input_sets``: the
    function is called once per set, gets the runs by the name of its ``Inputs`` argument and
    the ``fields`` over ``params``, and there is no instrument.

    ``on_event``, if given, is called as ``on_event(kind, payload)`` with kind
    "point", "progress", "log" or "layout" as each happens. The control is ``finish``ed at
    the end.
    """
    if inputs is not None:
        return _analyse(decl, params, inputs, control, stop_after, on_event)
    values = fill_values(decl.spec.parameters, params)
    bindings = bind(decl, roles, limits, at_end, switches)
    form = (
        build_form(decl, values, _roles_data(decl, bindings))
        if decl.layout is not None or decl.check is not None
        else None
    )
    result = Result()
    sink = _Sink(result, on_event)
    try:
        ok, layout = _vet(decl, form, result)
        if not ok:
            return result
        links = [Link(binding, control, sink) for binding in bindings]
        by_role = {}
        for binding, link in zip(bindings, links):
            port = Port(
                binding.role_kind or binding.kind,
                link,
                control,
                settings=binding.settings,
                channel=binding.text,
                at_end=binding.at_end,
            )
            by_role.setdefault(binding.role, []).append(port)
        started = play(
            decl,
            values,
            arrange(decl, by_role)
            if inputs is None
            else {decl.spec.runs.argument: inputs},
            control,
            sink,
            result,
            stop_after,
            form,
            layout,
        )

        control.disarm()
        for binding, link in zip(bindings, links):
            if not started:
                break  # the function never ran: no channel was touched, none is ended
            if binding.at_end == "keep":
                kept = kept_state(binding.kind, link)
                if kept is not None:
                    result.kept[binding.argument] = kept
                    if kept["value"] is None:
                        sink.log(
                            f"kept on: the value of {binding.argument} is unknown "
                            "(it could not be read)"
                        )
                continue
            try:
                binding.kind.make_safe(link)
            except Exception as exc:
                sink.log(f"safe state failed: {binding.argument}: {exc}")
                if result.state == "done":
                    result.state, result.error = "failed", _run_error(exc)
    finally:
        control.finish()
    return result
