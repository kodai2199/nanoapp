"""Runs one experiment to its end and leaves its instruments safe.

One set of code for the dev mode (one process) and, in M2, the worker.
"""

from __future__ import annotations

import math
import os
import traceback
from dataclasses import dataclass, field

from ._run import Run
from ._text import plain
from .driver import DriverSpec
from .errors import Aborted, ParameterError
from .params import check_values

_SDK_FOLDER = os.path.dirname(os.path.abspath(__file__)) + os.sep


@dataclass
class RunError:
    """Why a run failed, pointing at the author's own code."""

    type: str  # the exception's class name
    message: str
    file: str  # the innermost file of the traceback that is not part of the SDK
    line: int
    traceback: str

    def __str__(self) -> str:
        return f"{self.type}: {self.message} ({self.file}, line {self.line})"


@dataclass
class Result:
    """How a run ended."""

    state: str = "done"  # "done", "aborted" or "failed"
    points: list = field(default_factory=list)
    times: list = field(default_factory=list)  # seconds since the run began, per point
    log: list = field(default_factory=list)
    error: RunError | None = None
    progress: tuple | None = None  # the last (done, total) reported


@dataclass
class Binding:
    """One role argument of an experiment, tied to a driver and a channel."""

    argument: str
    kind: type
    driver: object
    channel: str | None  # None for a whole-instrument kind
    limits: dict


class Link:
    """The SDK's line to one bound channel; what a ``Kind`` receives (see ``kinds.Kind``)."""

    def __init__(self, binding, control, sink):
        self._binding = binding
        self._control = control
        self._sink = sink
        self.limits = dict(binding.limits)
        self.name = binding.argument
        self.state = {}

    def send(self, method, *args):
        driver = getattr(self._binding.driver, method)
        if self._binding.kind.whole_instrument:
            return driver(*args)
        return driver(self._binding.channel, *args)

    def sleep(self, seconds):
        self._control.sleep(seconds)

    def checkpoint(self):
        self._control.checkpoint()

    def log(self, message):
        self._sink.log(str(message))


class Port:
    """What an experiment gets for a role argument: the kind's methods, positional only."""

    def __init__(self, kind, link, control, carry=None):
        self._kind = kind
        self._link = link
        self._control = control
        self._carry = carry  # how a call is carried out; None: ``kind.call`` here

    def __getattr__(self, method):
        kind = self._kind
        if method.startswith("_") or method not in kind.methods:
            raise AttributeError(
                f"{kind.__name__} has no method '{method}'; "
                f"its methods are: {', '.join(kind.methods)}"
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
            return kind.call(self._link, method, *args)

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
    if name == "max_step" and value == 0:
        raise ParameterError(
            f"limit 'max_step' for '{argument}' cannot be zero: no change would be allowed"
        )
    return float(value)


def bind(spec, roles: dict, limits: dict | None):
    """Check the bindings and limits of a run before it starts; return what ``execute`` needs.

    ``roles`` maps each role argument of the experiment to ``(driver instance, channel)``,
    or to the driver instance alone for a whole-instrument kind or a one-channel driver.
    Refused with ``ParameterError``, naming the argument: a role argument left out, a name
    that is no role argument, an object that is not a ``@driver`` instance, a driver that
    does not play the kind, an unknown channel (listing the real ones).

    ``limits`` is either one dict for every binding (``{"max_step": 1.0}``) or a dict of
    such dicts keyed by role argument. A limit name that no bound kind understands, a
    value that is not a finite number, a negative value or a ``max_step`` of zero is
    refused with ``ParameterError``.

    The result is a list of ``Binding``, one per role argument, in the experiment's order.
    """
    roles = dict(roles or {})
    arguments = [argument for argument, _ in spec.roles]
    for key in roles:
        if key not in arguments:
            listed = ", ".join(arguments) or "none"
            raise ParameterError(
                f"'{key}' is not an instrument of this experiment; its instruments are: {listed}"
            )
    bindings = []
    for argument, kind in spec.roles:
        if argument not in roles:
            raise ParameterError(
                f"instrument '{argument}' ({kind.__name__}) is not bound; "
                f"give roles={{'{argument}': (driver, channel)}}"
            )
        given = roles[argument]
        obj, channel = (
            given if isinstance(given, tuple) and len(given) == 2 else (given, None)
        )
        info = getattr(type(obj), "__nanoapp__", None)
        if not isinstance(info, DriverSpec):
            raise ParameterError(
                f"'{argument}': {obj!r} is not a driver; use an object of a class "
                "marked with @driver"
            )
        if not _plays(obj, kind):
            raise ParameterError(
                f"'{argument}': driver '{plain(info.name)}' does not play {kind.__name__}"
            )
        real = ", ".join(info.channels)
        if channel is not None and channel not in info.channels:
            raise ParameterError(
                f"'{argument}': driver '{plain(info.name)}' has no channel {channel!r}; "
                f"its channels are: {real}"
            )
        if kind.whole_instrument:
            channel = None
        elif channel is None:
            if len(info.channels) != 1:
                raise ParameterError(
                    f"'{argument}': driver '{plain(info.name)}' has several channels ({real}); "
                    f"say which: roles={{'{argument}': (driver, '{info.channels[0]}')}}"
                )
            channel = info.channels[0]
        bindings.append(Binding(argument, kind, obj, channel, {}))

    limits = limits or {}
    by_argument = bool(limits) and all(isinstance(v, dict) for v in limits.values())
    if by_argument:
        for argument, own in limits.items():
            if argument not in arguments:
                raise ParameterError(
                    f"limits are given for '{argument}', which is not an instrument "
                    f"of this experiment; its instruments are: {', '.join(arguments)}"
                )
    for binding in bindings:
        own = limits.get(binding.argument, {}) if by_argument else limits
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
                    f"limit '{name}' is not understood by any instrument of this "
                    f"experiment; known limits: {', '.join(sorted(known)) or 'none'}"
                )
    return bindings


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
    )


def play(spec, values, ports, control, sink, result, stop_after=None) -> None:
    """Run ``spec.func`` on the calling thread and settle ``result.state`` and ``.error``.

    The part of a run that is the same in one process and in a worker. ``ports`` maps each
    role argument to its ``Port`` (the worker's ports carry their calls to the app core);
    the ending rules are those of ``execute``.
    """
    error = None
    try:
        run = Run(control, spec.columns, sink, stop_after, spec.log_columns)
        spec.func(run, **ports, **values)
    except Aborted:
        pass
    except Exception as exc:
        error = _run_error(exc)
    if control.stop_requested:
        result.state = "aborted"
    elif error is not None:
        result.state, result.error = "failed", error


def execute(
    spec,
    params: dict | None,
    roles: dict,
    limits: dict | None,
    control,
    stop_after=None,
    on_event=None,
) -> Result:
    """Run ``spec.func`` on the calling thread and return the result.

    Before the run: ``check_values`` on ``params`` and ``bind``; their ``ParameterError``
    is raised to the caller and nothing has been sent to any instrument.

    The run: the function receives the ``Run`` and, by name, one port per role argument
    and one value per parameter. A port accepts the kind's methods with positional
    arguments only; each call is a checkpoint and then goes through ``Kind.call``. An
    unknown method is an ``AttributeError`` naming the kind and listing its methods.

    The ending: "aborted" if Stop was requested before the function ended (however it
    ended), "failed" with a ``RunError`` if it raised, else "done". Then the control is
    disarmed and ``Kind.make_safe`` is called for every binding, each on its own: a
    failure there adds the log line ``safe state failed: <argument>: <message>`` and does
    not stop the others; a run that was "done" becomes "failed" with that error.

    ``on_event``, if given, is called as ``on_event(kind, payload)`` with kind
    "point", "progress" or "log" as each happens. The control is ``finish``ed at the end.
    """
    values = check_values(spec.parameters, params)
    bindings = bind(spec, roles, limits)
    result = Result()
    sink = _Sink(result, on_event)
    try:
        links = [Link(binding, control, sink) for binding in bindings]
        ports = {
            binding.argument: Port(binding.kind, link, control)
            for binding, link in zip(bindings, links)
        }
        play(spec, values, ports, control, sink, result, stop_after)

        control.disarm()
        for binding, link in zip(bindings, links):
            try:
                binding.kind.make_safe(link)
            except Exception as exc:
                sink.log(f"safe state failed: {binding.argument}: {exc}")
                if result.state == "done":
                    result.state, result.error = "failed", _run_error(exc)
    finally:
        control.finish()
    return result
