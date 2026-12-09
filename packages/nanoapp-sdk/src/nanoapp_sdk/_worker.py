"""The worker process: ``python -m nanoapp_sdk worker <module:object>``. Standard library only.

The app core starts one worker for each driver and each experiment of a plugin, with the
plugin folder as working directory, and talks to it over stdin and stdout with
``_protocol.Channel``. The author's code is the one of milestone M1: the same ``run``
object, roles, limits, Stop and Pause, whether a run is in one process (``testing.run``)
or spread over workers. Private: not part of the plugin API.

Notices from the worker are listed beside the code that sends them; the requests and
notices it understands are the keys of ``_handlers`` and ``_notices`` of each class.
"""

from __future__ import annotations

import builtins
import collections
import dataclasses
import importlib
import math
import os
import queue
import signal
import sys
import threading
import time
import traceback
import types

from nanoapp_sdk import __version__, kinds
from nanoapp_sdk._control import Control
from nanoapp_sdk._engine import (
    _SDK_FOLDER,
    Link,
    Port,
    Result,
    _plays,
    _run_error,
    _Sink,
    arrange,
    bind,
    kept_state,
    play,
    play_sets,
)
from nanoapp_sdk._form import (
    PluginError,
    _misuse,
    build_form,
    collect_form,
    layout_parts,
    run_check,
    run_confirm,
    run_layout,
)
from nanoapp_sdk._text import plain
from nanoapp_sdk.analysis import input_sets
from nanoapp_sdk._protocol import (
    PROTOCOL,
    Channel,
    ChannelClosed,
    Deferred,
    RemoteError,
    decode,
)
from nanoapp_sdk.errors import Aborted, LimitError, ParameterError
from nanoapp_sdk.manifest import _plot, describe
from nanoapp_sdk.params import check_values

ALIVE_EVERY = 0.2  # fewest seconds between two ``run.alive`` notices
_HELD_BEAT = 0.25  # while held, how often the watcher looks (a little over ALIVE_EVERY)
_POINTS_EVERY = 0.05  # how often waiting points are sent
READINGS_EVERY = 0.25  # fewest seconds between two ``run.readings`` notices
CHECK_LIMIT = 5.0  # seconds the author's check, layout or confirm may take
_QUIET_WAIT = 10  # most seconds the end of input waits for a call that was stopped
_LAST_RESORT = 30  # seconds after which the end of input leaves whatever is stuck


class Busy(Exception):
    """A second run, or a second start, in a worker that serves one at a time."""


class NotSupported(Exception):
    """The driver has no ``discover``."""


class StaleRun(Exception):
    """A request for a run that is not the active one."""


class NotConnected(Exception):
    """The driver has not been connected."""


class Closing(Exception):
    """The input is closed: the worker is leaving, and touches the instrument no more."""


def main(entry: str) -> int:
    """Serve the entry until ``shutdown`` or the end of input. Never returns normally."""
    # A worker is controlled through its protocol only: the Ctrl+C of a terminal reaches
    # the whole process group, and the core answers it by itself.
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    out = os.fdopen(os.dup(1), "wb")  # the protocol keeps the real standard output
    os.dup2(2, 1)  # what the author prints, or a C library writes, goes to stderr
    sys.stdout = sys.stderr
    try:
        worker = _make(entry, out, sys.stdin.buffer)
    except BaseException:
        traceback.print_exc()
        _exit(1)
    _exit(worker.serve())


def _exit(code: int):
    """Leave now, after flushing: a thread of the author must not keep the process alive."""
    for stream in (sys.stderr, sys.__stderr__):
        try:
            stream.flush()
        except (OSError, ValueError, AttributeError):
            pass
    os._exit(code)


def _make(entry, out, source):
    module_name, colon, name = entry.partition(":")
    if not (module_name and colon and name):
        raise ValueError(f"the entry must be written module:object; got {entry!r}")
    sys.dont_write_bytecode = True  # a rewritten file must never meet a stale .pyc
    sys.path.insert(0, os.getcwd())
    importlib.invalidate_caches()
    obj = getattr(importlib.import_module(module_name), name)
    kind = getattr(getattr(obj, "__nanoapp__", None), "kind", None)
    if kind == "driver":
        return _DriverWorker(entry, obj, out, source)
    if kind == "experiment":
        return _ExperimentWorker(entry, obj, out, source)
    if kind == "analysis":
        return _AnalysisWorker(entry, obj, out, source)
    raise TypeError(
        f"entry '{entry}' is neither an @experiment, an @analysis nor a @driver"
    )


def _where(exc: BaseException) -> str | None:
    """``file:line`` of the innermost frame outside the SDK, if there is one."""
    error = _run_error(exc)
    if not error.file or os.path.abspath(error.file).startswith(_SDK_FOLDER):
        return None
    return f"{error.file}:{error.line}"


def _remote(exc: BaseException) -> RemoteError:
    """The error reply for an exception, ``Aborted`` (a ``BaseException``) included."""
    if isinstance(exc, RemoteError):
        return exc
    message = str(exc)
    if isinstance(exc, Aborted) and not message:
        message = "the run was stopped"
    return RemoteError(type(exc).__name__, message, _where(exc))


def _need(params: dict, key: str):
    if key not in params:
        raise ParameterError(f"the request needs '{key}'")
    return params[key]


class _Writer:
    """The protocol output. Runs a callback once the next reply has been written.

    Needed because a handler cannot do something *after* its own reply: the reply is
    written by the Channel when the handler returns.
    """

    def __init__(self, stream):
        self._stream = stream
        self._last = b""
        self._after = None

    def after_reply(self, callback) -> None:
        self._after = callback

    def write(self, data) -> None:
        self._stream.write(data)
        self._last = data

    def flush(self) -> None:
        self._stream.flush()
        after = self._after
        if after is not None and self._is_reply(self._last):
            self._after = None
            after()

    def close(self) -> None:
        self._stream.close()

    @staticmethod
    def _is_reply(data) -> bool:
        try:
            frame = decode(data)
        except ValueError:
            return False
        ident = frame.get("id")
        return (
            isinstance(ident, int)
            and not isinstance(ident, bool)
            and "method" not in frame
        )


class _Alive:
    """``run.alive``: a sign of life, never more often than once per ``ALIVE_EVERY``.

    Called only where the SDK's own code runs between two calls of the author's
    driver (a checkpoint, a wait, a hold): never while a driver method is blocked, so
    that silence means a hung driver.
    """

    def __init__(self, notify, run):
        self._notify = notify
        self._run = run
        self._lock = threading.Lock()
        self._last = float("-inf")

    def __call__(self) -> None:
        now = time.monotonic()
        with self._lock:
            if now - self._last < ALIVE_EVERY:
                return
            self._last = now
        self._notify("run.alive", run=self._run)


class _Beat:
    """The control a ``Link`` uses: the run's, and a sign of life after each wait."""

    def __init__(self, control, alive):
        self._control = control
        self._alive = alive

    def checkpoint(self) -> None:
        self._control.checkpoint()
        self._alive()

    def sleep(self, seconds) -> None:
        # In pieces, so a long wait is not silent; Pause and Stop act in each piece.
        if not isinstance(seconds, (int, float)) or not seconds > ALIVE_EVERY:
            self._control.sleep(seconds)
            self._alive()
            return
        remaining = float(seconds)
        while remaining > 0:
            piece = min(remaining, ALIVE_EVERY)
            self._control.sleep(piece)
            self._alive()
            remaining -= piece


class _Watcher(threading.Thread):
    """Tells ``on_held(True|False)`` when the run's control starts and stops holding.

    While it holds, also calls ``alive`` repeatedly: a held run is waiting in the SDK,
    not in a driver method. ``end`` stops it; a hold still open then is reported closed.
    """

    def __init__(self, control, on_held, alive=None):
        super().__init__(daemon=True, name="held-watcher")
        self._control = control
        self._on_held = on_held
        self._alive = alive
        self._over = threading.Event()

    def run(self) -> None:
        held = False
        while not self._over.is_set():
            now = self._control.wait_held_change(held, _HELD_BEAT if held else None)
            if self._over.is_set():
                break
            if now != held:
                held = now
                self._on_held(held)
            if held and self._alive is not None:
                self._alive()
        if held:
            self._on_held(False)

    def end(self) -> None:
        self._over.set()
        self._control.finish()  # wakes the watcher
        if self.is_alive():
            self.join(2)


class _StreamSink(_Sink):
    """The sink of a run in a worker: points go to the core only, not into ``Result``.

    A run may produce points for hours; the core keeps them, the worker must not.
    """

    def point(self, values, elapsed=None):
        sent = dict(values)
        if elapsed is not None:
            sent["elapsed"] = elapsed
        self._event("point", sent)


class _Checks:
    """Runs the author's ``check``, ``layout`` and ``confirm`` on a thread of their own.

    One job at a time, each under ``CHECK_LIMIT`` (read when the job starts). A job that
    overruns is answered as the plugin's error and its thread is left to finish: it is a
    daemon, so it dies with the worker. Until it does, a new job is refused at once.
    """

    def __init__(self):
        self._lock = threading.Lock()
        self._busy = False
        self._doing: tuple = ("check", None)  # what the job is running: name, function

    def doing(self, what: str, func) -> None:
        """The job tells which author's function it is about to call."""
        self._doing = (what, func)

    def submit(self, job, finish) -> None:
        """Run ``job()`` on its own thread; ``finish(value, error)`` is called exactly once.

        ``error`` is what the job raised, or a ``PluginError`` (type ``Timeout``) when it ran
        past the limit. Raises ``PluginError`` (type ``Busy``) at once when a job is running.
        """
        limit = CHECK_LIMIT
        with self._lock:
            if self._busy:
                _what, func = self._doing
                raise _misuse(func, "Busy", "the previous check is still running")
            self._busy = True
        gate = threading.Lock()
        settled: list = []

        def settle(value, error):
            with gate:
                if settled:
                    return
                settled.append(True)
            timer.cancel()
            finish(value, error)

        def overran():
            what, func = self._doing
            error = _misuse(func, "Timeout", f"{what} took longer than {limit:g} s")
            settle(None, error)

        def work():
            try:
                value, error = job(), None
            except BaseException as exc:  # the author's, and SystemExit too
                value, error = None, exc
            with self._lock:  # before the reply: the next request may come at once
                self._busy = False
            settle(value, error)

        timer = threading.Timer(limit, overran)
        timer.daemon = True
        timer.start()
        threading.Thread(target=work, daemon=True, name="check").start()


class _Named:
    """What an experiment's ``Port`` asks of a link: its name, for messages."""

    def __init__(self, name):
        self.name = name


class _Worker:
    """What both kinds share: the Channel, hello, ``describe``, ``shutdown``, end of input."""

    kind = ""

    def __init__(self, entry, obj, out, source):
        self._entry = entry
        self._obj = obj
        self._writer = _Writer(out)
        self._channel = Channel(
            source,
            self._writer,
            on_request=self._on_request,
            on_notice=self._on_notice,
            on_close=self._on_close,
            name="worker",
        )
        self._wake = threading.Event()
        self._closed = False
        self._leaving = False  # a ``shutdown`` was asked
        self._handlers = {"describe": self._describe, "shutdown": self._shutdown}
        self._notices = {}
        self._actions: queue.Queue = queue.Queue()
        threading.Thread(target=self._act_loop, daemon=True, name="control").start()

    def serve(self) -> int:
        """Say hello and serve until ``shutdown`` or the end of input; the exit code."""
        self.notify(
            "hello",
            protocol=PROTOCOL,
            sdk=__version__,
            kind=self.kind,
            pid=os.getpid(),
            entry=self._entry,
        )
        self._channel.start()
        self._wake.wait()
        if self._leaving:
            return 0
        self._end_of_input()
        return 0

    def notify(self, method: str, **params) -> None:
        try:
            self._channel.notify(method, **params)
        except ChannelClosed:
            pass

    # -- plumbing --------------------------------------------------------------------

    def _on_request(self, method, params):
        handler = self._handlers.get(method)
        if handler is None:
            raise LookupError(f"no method {method!r}")
        try:
            return handler(params)
        except BaseException as exc:  # Aborted, and a driver's SystemExit, too
            raise _remote(exc) from None

    def _on_notice(self, method, params) -> None:
        handler = self._notices.get(method)
        if handler is not None:
            handler(params)

    def _on_close(self) -> None:
        self._closed = True
        self._input_closed()
        self._wake.set()

    def _input_closed(self) -> None:
        """The input ended; called on whatever thread saw it, must not block."""

    def _end_of_input(self) -> None:
        """The input ended without ``shutdown``; leave the instrument safe."""

    def _act(self, action) -> None:
        """Do ``action`` on the control thread, in the order notices came."""
        self._actions.put(action)

    def _act_loop(self) -> None:
        while True:
            action = self._actions.get()
            try:
                action()
            except Exception:
                traceback.print_exc()

    def _describe(self, params):
        return describe(self._entry, self._obj)

    def _shutdown(self, params):
        self._leaving = True
        self._before_leaving()
        self._writer.after_reply(self._wake.set)
        return {}

    def _before_leaving(self) -> None:
        pass


class _LogSink:
    """What ``link.log`` writes to: a ``run.log`` notice."""

    def __init__(self, notify, run):
        self._notify = notify
        self._run = run

    def log(self, text) -> None:
        self._notify("run.log", run=self._run, text=text)


class _Readings:
    """``run.readings``: what each binding of a run last set and read, and when.

    Fed by ``_NotingLink`` from the calls the run makes anyway: it never asks the driver
    for anything. A notice carries the bindings that changed since the last one, at most
    one per ``READINGS_EVERY``: a call inside the interval leaves its values here (the
    latest win) and a timer sends them when it is over. ``close`` sends what waits, once
    more, whatever the interval, and ends the bookkeeping. A failure here is printed to
    stderr once and never reaches the driver's call.

    What is noted is recorded under ``_lock``; a notice is written to the pipe outside it,
    so a reader that is slow holds up no other ``note``. ``_outbox`` keeps the notices in
    the order they were made, and one sender at a time (``_send_lock``) writes them.

    Notice: ``run.readings`` ``{"run", "readings": [{"kind", "channel", "set", "read",
    "age"}]}``; ``set`` is ``{quantity: value}`` (or ``{}``), ``read`` the same for what
    was read, ``age`` the seconds since the binding was last set or read.
    """

    def __init__(
        self,
        notify,
        run,
        clock=time.monotonic,
        every=READINGS_EVERY,
        timer=threading.Timer,
    ):
        self._notify = notify
        self._run = run
        self._clock = clock
        self._every = every
        self._make_timer = timer  # a seam: tests drive the timer by hand
        self._lock = threading.Lock()
        self._send_lock = (
            threading.Lock()
        )  # one writer at a time; never taken under _lock
        self._outbox: collections.deque = collections.deque()  # notices not yet written
        self._state: dict = {}  # binding name -> its entry and when it was touched
        self._dirty: list = []  # names changed since the last notice, in order
        self._sent = float("-inf")
        self._timer = None
        self._closed = False
        self._failed = False

    def note(self, binding, quantity, kind, value) -> None:
        """``binding`` set (``kind`` "set") or read ("read") ``quantity`` to ``value``."""
        try:
            value = _real(value)
            if value is None:
                return
            now = self._clock()
            with self._lock:
                if self._closed:
                    return
                entry = self._state.setdefault(
                    binding.argument,
                    {
                        "kind": binding.kind.__name__,
                        "channel": binding.channel,
                        "set": {},
                        "read": {},
                        "at": now,
                    },
                )
                entry[kind][quantity] = value
                entry["at"] = now
                if binding.argument not in self._dirty:
                    self._dirty.append(binding.argument)
                due = self._sent + self._every - now
                if due > 0:
                    if self._timer is None:
                        self._timer = self._make_timer(due, self._fire)
                        self._timer.daemon = True
                        self._timer.start()
                    return
                self._queue(now)
            self._send(wait=False)  # another sender, if there is one, takes it on
        except Exception:
            self._fail()

    def close(self) -> None:
        """Send what waits, whatever the interval, and send nothing after it."""
        try:
            self.flush()
        except Exception:
            self._fail()
        with self._lock:
            self._closed = True
            timer, self._timer = self._timer, None
        if timer is not None:
            timer.cancel()

    def _fire(self) -> None:
        try:
            with self._lock:
                self._timer = None
            self.flush()
        except Exception:
            self._fail()

    def flush_quietly(self) -> None:
        """``flush``, but a failure is only printed (once): for a caller that must go on."""
        try:
            self.flush()
        except Exception:
            self._fail()

    def flush(self) -> None:
        """Send what waits now, whatever the interval; it is written when this returns."""
        with self._lock:
            if self._closed or not self._dirty:
                return
            self._queue(self._clock())
        self._send(wait=True)

    def _queue(self, now) -> None:
        """Make the notice of what waits and put it in the outbox (``_lock`` is held)."""
        readings = [
            {
                "kind": entry["kind"],
                "channel": entry["channel"],
                "set": dict(entry["set"]),
                "read": dict(entry["read"]),
                "age": max(0.0, now - entry["at"]),
            }
            for entry in (self._state[name] for name in self._dirty)
        ]
        self._dirty = []
        self._sent = now
        timer, self._timer = self._timer, None
        if timer is not None:
            timer.cancel()
        self._outbox.append(readings)

    def _send(self, wait) -> None:
        """Write the outbox in order. ``wait``: be sure it is written when this returns.

        Without ``wait`` a call that finds another sender busy leaves its notices to it:
        the sender looks at the outbox again after letting go, so none is left behind.
        """
        while True:
            if not self._send_lock.acquire(blocking=wait):
                return
            try:
                while True:
                    with self._lock:
                        if not self._outbox:
                            break
                        readings = self._outbox.popleft()
                    self._notify("run.readings", run=self._run, readings=readings)
            finally:
                self._send_lock.release()
            with self._lock:
                if wait or not self._outbox:
                    return

    def _fail(self) -> None:
        if not self._failed:
            self._failed = True
            print("run.readings: not sent, the run goes on", file=sys.stderr)
            traceback.print_exc()


class _NotingLink(Link):
    """A ``Link`` that tells ``_Readings`` of each call that sets or reads a quantity."""

    def __init__(self, binding, control, sink, readings):
        super().__init__(binding, control, sink)
        self._readings = readings

    def send(self, method, *args):
        value = super().send(method, *args)
        kind = self._binding.kind
        setting = kind.setting
        if setting and method == setting[2] and args:
            self._readings.note(self._binding, setting[0], "set", args[0])
        for quantity, _unit, reader in kind.readings:
            if method == reader:
                self._readings.note(self._binding, quantity, "read", value)
        return value


class _DriverRun:
    """One run seen by a driver worker: its control and one link for each binding."""

    def __init__(self, run, control, watcher, readings):
        self.id = run
        self.readings = readings
        self.control = control
        self.watcher = watcher
        self.links: dict = {}  # name -> (kind class, Link)


class _DriverWorker(_Worker):
    kind = "driver"

    def __init__(self, entry, obj, out, source):
        self._driver = obj()  # no arguments; a failure is a failed start, no hello
        super().__init__(entry, obj, out, source)
        self._busy = threading.Lock()  # whoever touches the driver holds it
        self._state = threading.Lock()
        self._connected = False
        self._closing = False
        self._active: _DriverRun | None = None
        self._last: _DriverRun | None = None
        self._handlers.update(
            {
                "connect": self._connect,
                "identify": self._identify,
                "discover": self._discover,
                "disconnect": self._disconnect,
                "run.begin": self._begin,
                "call": self._call,
                "safe": self._safe,
                "run.end": self._end,
            }
        )
        self._notices.update(
            {
                "run.stop": lambda p: self._control_of(p, "request_stop"),
                "run.pause": lambda p: self._control_of(p, "request_pause"),
                "run.resume": lambda p: self._control_of(p, "request_resume"),
            }
        )

    # -- the instrument --------------------------------------------------------------

    def _guard(self):
        if self._closing:
            raise Closing("the worker is closing; the instrument is not touched")

    def _has(self, name) -> bool:
        return callable(getattr(self._driver, name, None))

    def _identity(self):
        return self._driver.identify() if self._has("identify") else None

    def _connect(self, params):
        address = _need(params, "address")
        with self._busy:
            self._guard()
            self._driver.connect(address)
            self._connected = True
            return {"identity": self._identity()}

    def _identify(self, params):
        with self._busy:
            self._guard()
            if not self._connected:
                raise NotConnected("the driver is not connected; connect first")
            return {"identity": self._identity()}

    def _discover(self, params):
        with self._busy:
            self._guard()
            if self._active is not None:
                raise Busy(f"run {self._active.id!r} has not ended; search after it")
            if not self._has("discover"):
                name = plain(type(self._driver).__nanoapp__.name)
                raise NotSupported(
                    f"driver '{name}' cannot search; add the instrument by its address"
                )
            return {"found": _found(self._driver.discover())}

    def _disconnect(self, params):
        with self._busy:
            self._guard()
            if self._has("disconnect"):
                self._driver.disconnect()
            self._connected = False
            return {}

    def _before_leaving(self) -> None:
        with self._busy:
            self._release()

    def _release(self) -> None:
        """Disconnect, if connected and the driver can; errors go to stderr only."""
        if self._connected and self._has("disconnect"):
            try:
                self._driver.disconnect()
            except Exception:
                traceback.print_exc()
        self._connected = False

    # -- a run -----------------------------------------------------------------------

    def _bindings(self, params) -> list:
        """The ``Binding`` of each entry, checked as ``_engine.bind`` checks them."""
        given = _need(params, "bindings")
        if not isinstance(given, list):
            raise ParameterError("'bindings' must be a list")
        info = type(self._driver).__nanoapp__
        played = list(info.kinds)
        if kinds.Raw not in played and _plays(self._driver, kinds.Raw):
            played.append(kinds.Raw)
        roles, chosen, limits, ends = [], {}, {}, {}
        for item in given:
            if not isinstance(item, dict) or not isinstance(item.get("name"), str):
                raise ParameterError(
                    'each binding must be {"name", "channel", "kind", "limits"}'
                )
            name = item["name"]
            if name in chosen:
                raise ParameterError(f"'{name}' is bound twice")
            kind = self._kind(name, item.get("kind"), info, played)
            own = item.get("limits") or {}
            if not isinstance(own, dict):
                raise ParameterError(f"'{name}': limits must be an object")
            roles.append(
                types.SimpleNamespace(
                    name=name,
                    kind=kind,
                    shape="one",
                    min=0,
                    max=None,
                    settings=(),
                    at_end=tuple(kind.at_end),
                )
            )
            chosen[name] = (self._driver, item.get("channel"))
            limits[name] = own
            if item.get("at_end") is not None:
                ends[name] = item["at_end"]
        shim = types.SimpleNamespace(roles=roles)
        return bind(shim, chosen, limits, ends)

    @staticmethod
    def _kind(name, kind_name, info, played):
        for kind in played:
            if kind.__name__ == kind_name:
                return kind
        plays = ", ".join(kind.__name__ for kind in played)
        if kind_name in _kind_names():
            raise ParameterError(
                f"'{name}': driver '{plain(info.name)}' does not play {kind_name}; "
                f"it plays: {plays}"
            )
        raise ParameterError(
            f"'{name}': no kind named {kind_name!r}; driver '{plain(info.name)}' plays: {plays}"
        )

    def _begin(self, params):
        run = _need(params, "run")
        with self._busy:
            self._guard()
            if self._active is not None:
                raise Busy(f"run {self._active.id!r} has not ended; one run at a time")
            bindings = self._bindings(params)
            control = Control()
            alive = _Alive(self.notify, run)
            watcher = _Watcher(
                control,
                lambda held: self.notify("run.held", run=run, held=held),
                alive,
            )
            readings = _Readings(self.notify, run)
            active = _DriverRun(run, control, watcher, readings)
            sink = _LogSink(self.notify, run)
            beat = _Beat(control, alive)
            for binding in bindings:
                active.links[binding.argument] = (
                    binding.kind,
                    _NotingLink(binding, beat, sink, readings),
                )
            watcher.start()
            with self._state:
                self._active = active
        return {}

    def _the_run(self, params) -> _DriverRun:
        run = _need(params, "run")
        active = self._active
        if active is None or active.id != run:
            raise StaleRun(f"run {run!r} is not the active run")
        return active

    def _call(self, params):
        with self._busy:
            self._guard()
            if not self._connected:
                raise NotConnected("the driver is not connected; connect first")
            active = self._the_run(params)
            name = _need(params, "name")
            if name not in active.links:
                raise ParameterError(
                    f"run {active.id!r} has no instrument '{name}'; "
                    f"its instruments are: {', '.join(active.links) or 'none'}"
                )
            kind, link = active.links[name]
            method = _need(params, "method")
            args = params.get("args", [])
            if not isinstance(args, list):
                raise ParameterError("'args' must be a list")
            if method not in kind.methods:
                raise AttributeError(
                    f"{kind.__name__} has no method '{method}'; "
                    f"its methods are: {', '.join(kind.methods)}"
                )
            return {"value": kind.call(link, method, *args)}

    def _safe(self, params):
        with self._busy:
            self._guard()
            active = self._the_run(params)
            active.control.disarm()
            results, kept = {}, {}
            failed = params.get("failed") is True  # a failed run keeps nothing on
            for name, (kind, link) in active.links.items():
                if not self._connected:
                    results[name] = "the driver is not connected"
                    continue
                try:
                    if (
                        link.at_end == "keep" and not failed
                    ):  # left as it is, and said so
                        state = kept_state(kind, link)
                        if state is not None:
                            kept[name] = state
                    else:
                        kind.make_safe(link)
                    results[name] = None
                except Exception as exc:
                    results[name] = str(exc) or type(exc).__name__
            active.readings.flush_quietly()  # the true last state: after the walk, 0 V
            return {"results": results, "kept": kept} if kept else {"results": results}

    def _end(self, params):
        with self._busy:
            active = self._the_run(params)
            with self._state:
                self._active, self._last = None, active
            active.watcher.end()
            active.readings.close()  # what waits, if the run was not made safe first
        return {}

    def _control_of(self, params, action) -> None:
        active = self._active
        if active is not None and active.id == params.get("run"):
            self._act(getattr(active.control, action))

    # -- the end of input --------------------------------------------------------------

    def _input_closed(self) -> None:
        self._closing = True
        active = self._active
        if active is not None and not self._leaving:
            active.control.request_stop()  # a call in progress ends at its next step

    def _end_of_input(self) -> None:
        last_resort = threading.Timer(_LAST_RESORT, _exit, args=(0,))
        last_resort.daemon = True
        last_resort.start()
        run = self._active or self._last
        got = self._busy.acquire(timeout=_QUIET_WAIT)  # else a driver method is stuck
        try:
            if run is not None and self._connected:
                run.control.disarm()
                for name, (kind, link) in run.links.items():
                    if (
                        link.at_end == "keep"
                    ):  # only the core remembers a keep, and it is gone
                        zeroed = "zero" in kind.at_end
                        _complain(
                            f"input ended: '{name}' was to be kept on; "
                            + (
                                "made safe instead"
                                if zeroed
                                else "its safe method is asked, nothing is zeroed"
                            )
                        )
                    try:
                        kind.make_safe(link)
                    except BaseException:
                        _complain(f"safe state failed: {name}", trace=True)
            if run is not None:
                run.readings.close()  # the pipe may be dead: nothing is left running
            self._release()
        finally:
            if got:
                self._busy.release()


def _complain(message: str, trace: bool = False) -> None:
    """Say ``message`` (and the exception being handled) on stderr, if anyone still reads it.

    When the core's process dies, the stderr pipe goes with its input: a worker that has
    to make an instrument safe then must not be stopped by the complaint itself.
    """
    try:
        print(message, file=sys.stderr)
        if trace:
            traceback.print_exc()
    except (OSError, ValueError):
        pass


def _real(value):
    """``value`` as a number to send, or ``None``: a real, finite number that is no bool.

    Anything with a ``__float__`` counts (a numpy float32, a ``Decimal``), without
    importing what defines it; text is not a number here.
    """
    if isinstance(value, (bool, str, bytes, bytearray)):
        return None
    number = value
    if not isinstance(value, (int, float)):
        try:
            number = float(value)
        except (TypeError, ValueError, OverflowError):
            return None
    try:
        return number if math.isfinite(number) else None
    except OverflowError:  # an int too big for a float
        return None


def _kind_names() -> set:
    names, todo = set(), [kinds.Kind]
    while todo:
        for sub in todo.pop().__subclasses__():
            # a kind built by from_data is not one by name
            if issubclass(sub, kinds._FromData):
                continue
            names.add(sub.__name__)
            todo.append(sub)
    return names


_QUOTED = 80  # most characters of a bad value that an error message repeats


def _quote(value) -> str:
    """``repr(value)``, cut to ``_QUOTED`` characters: a huge value stays out of a reply."""
    text = repr(value)
    return text if len(text) <= _QUOTED else text[: _QUOTED - 3] + "..."


def _found(items) -> list:
    """What a driver's ``discover`` returned, as the reply's list; else ``ParameterError``."""
    if not isinstance(items, (list, tuple)):
        raise ParameterError(
            "discover must return a list of addresses or (address, description) "
            f"pairs (wrap a generator in list()); got {_quote(items)}"
        )
    found = []
    for number, item in enumerate(items, 1):
        if isinstance(item, str):
            found.append({"address": item, "description": None})
        elif (
            isinstance(item, (list, tuple))
            and len(item) == 2
            and all(isinstance(part, str) for part in item)
        ):
            found.append({"address": item[0], "description": item[1]})
        else:
            raise ParameterError(
                f"discover returned {_quote(item)} as item {number}; each item must "
                "be an address (text) or a pair (address, description) of two texts"
            )
    return found


class _Points:
    """The points of a run, sent as ``run.points`` batches: every 50 ms and at the end."""

    def __init__(self, send):
        self._send = send
        self._lock = threading.Lock()
        self._items: list = []
        self._over = threading.Event()
        self._thread = threading.Thread(target=self._loop, daemon=True, name="points")

    def start(self) -> None:
        self._thread.start()

    def add(self, point) -> None:
        with self._lock:
            self._items.append(point)

    def flush(self) -> None:
        with self._lock:  # sent under the lock: batches keep their order
            if self._items:
                batch, self._items = self._items, []
                self._send(batch)

    def close(self) -> None:
        self._over.set()
        self._thread.join(2)
        self.flush()

    def _loop(self) -> None:
        while not self._over.wait(_POINTS_EVERY):
            self.flush()


def _raise_again(error: RemoteError, control):
    """Raise in the experiment the exception that the other side answered with."""
    name, message = error.type, error.message
    if name == "Aborted":
        control.request_stop()  # the run ends as "aborted"
        raise Aborted() from None
    known = {"LimitError": LimitError, "ParameterError": ParameterError}
    kind = known.get(name) or getattr(builtins, name, None)
    if isinstance(kind, type) and issubclass(kind, Exception):
        try:
            exc = kind(message)
        except Exception:
            exc = None
        if exc is not None:
            raise exc from None
    try:
        kind = type(name, (Exception,), {})
    except (TypeError, ValueError):
        kind = type("RemoteError", (Exception,), {})
    raise kind(message) from None


def _plan(spec, roles: dict, form) -> list:
    """``[(role, kind, binding name, pick)]`` in experiment order, for the ports of a run.

    The binding name is what the core routes ``kind.call`` by: the item's ``"binding"`` if it
    has one, else the role's name, or ``"role[i]"`` for an item of a list.
    """
    plan = []
    used: dict = {}  # binding name -> who has it
    for role in spec.roles:
        picks = getattr(form, role.name)
        if picks is None:
            continue
        listed = role.shape == "list"
        for index, pick in enumerate(picks if listed else [picks]):
            item = (roles[role.name] if listed else roles.get(role.name)) or {}
            item = item[index] if listed else item
            name = item.get("binding")
            if not (isinstance(name, str) and name):
                name = f"{role.name}[{index}]" if listed else role.name
            label = f"{role.name}[{index}]" if listed else role.name
            if name in used:
                raise ParameterError(
                    f"binding '{name}' is given to both '{used[name]}' and '{label}'; "
                    "each instrument needs its own binding name"
                )
            used[name] = label
            plan.append((role.name, role.kind, name, pick))
    return plan


def _layout_payload(layout) -> dict:
    """The ``run.layout`` notice of a layout: its columns and its plots, as the manifest has them."""
    units, labels, plots, _log = layout_parts(layout)
    columns = []
    for name, unit in units.items():
        block = {"name": name, "unit": unit}
        if name in labels:
            block["label"] = labels[name]
        columns.append(block)
    return {"columns": columns, "plots": [_plot(plot) for plot in plots]}


class _ExperimentWorker(_Worker):
    kind = "experiment"

    def __init__(self, entry, obj, out, source):
        super().__init__(entry, obj, out, source)
        self._run_id = None
        self._control: Control | None = None
        self._started = False
        self._checks = _Checks()
        self._handlers["start"] = self._start
        self._handlers["form"] = self._form
        self._handlers["confirm"] = self._confirm
        self._notices.update(
            {
                "run.stop": lambda p: self._control_of(p, "request_stop"),
                "run.pause": lambda p: self._control_of(p, "request_pause"),
                "run.resume": lambda p: self._control_of(p, "request_resume"),
            }
        )

    def _start(self, params):
        run = _need(params, "run")
        if self._started:
            raise Busy("this worker serves one run, and it has started")
        spec = self._obj.__nanoapp__
        values, form, plan = self._arrange(spec, params)
        layout = self._vet(spec, form)
        self._started = True
        self._run_id = run
        self._control = Control()
        thread = threading.Thread(
            target=self._work,
            args=(run, spec, values, form, layout, plan, self._control),
            daemon=True,
        )
        self._writer.after_reply(thread.start)  # nothing is sent before the reply
        return {"started": True}

    def _arrange(self, spec, params) -> tuple:
        """``(values, form, plan)`` of a ``start``; ``plan`` is what ``_ports`` turns to ports."""
        values = check_values(spec.parameters, params.get("params"))
        roles = params.get("roles")
        if not isinstance(roles, dict):
            raise ParameterError("'roles' must be an object")
        form = build_form(spec, values, roles)
        return values, form, _plan(spec, roles, form)

    def _vet(self, spec, form):
        """Run ``check`` and ``layout`` as the form does, before any instrument is touched.

        A problem, the author's error or an overrun refuses the start: ``RemoteError`` whose
        ``data`` lists the problems (and the error, when there is one). Returns the checked
        ``Layout`` (None without one), which the run uses: the author's layout runs once.
        """
        if spec.check is None and spec.layout is None:
            return None
        outcome: list = []
        finished = threading.Event()

        def job():
            self._checks.doing("check", spec.check)
            problems = run_check(spec, form)
            self._checks.doing("layout", spec.layout)
            return problems, run_layout(spec, form)

        def finish(value, error):
            outcome.append((value, error))
            finished.set()

        try:
            self._checks.submit(job, finish)
        except PluginError as error:
            raise self._refusal(error) from None
        finished.wait()  # the time limit settles every job
        value, error = outcome[0]
        if isinstance(error, PluginError):
            raise self._refusal(error) from None
        if error is not None:
            raise error
        problems, layout = value
        if problems:
            shown = "; ".join(f"{p['field']}: {plain(p['message'])}" for p in problems)
            raise RemoteError(
                "ParameterError",
                f"the form has problems: {shown}",
                None,
                {"problems": problems},
            )
        return layout

    def _refusal(self, error: PluginError) -> RemoteError:
        one = error.error
        return RemoteError(
            one.type,
            one.message,
            f"{one.file}:{one.line}",
            {"problems": [], "error": self._plugin_error(error)},
        )

    @staticmethod
    def _plugin_error(error: PluginError) -> dict:
        one = error.error
        return {
            "type": one.type,
            "message": one.message,
            "file": one.file,
            "line": one.line,
        }

    def _later(self, job, params, empty: dict):
        """Answer ``job(params)`` from the check thread, so other requests are served meanwhile.

        ``empty`` is the reply shape with nothing in it: the plugin's error (author's code
        failing, or taking longer than ``CHECK_LIMIT``, or a check still running) is added
        to it as ``error``.
        """
        later = Deferred()

        def finish(value, error):
            if error is None:
                later.done(value)
            elif isinstance(error, PluginError):
                later.done({**empty, "error": self._plugin_error(error)})
            else:
                later.fail(_remote(error))

        try:
            self._checks.submit(lambda: job(params), finish)
        except PluginError as error:
            return {**empty, "error": self._plugin_error(error)}
        return later

    def _form(self, params):
        """What the form shows: check's problems and the layout, for any values and picks.

        Every parameter or pick that does not fit is a problem on its field; ``check`` runs
        only without them, and the layout is still given when it can be computed (when
        parameters are at fault it cannot: ``null``). The author's own code failing, or
        overrunning the time limit, comes back as ``error`` (and nothing else is known).
        """
        return self._later(self._form_job, params, {"problems": [], "layout": None})

    def _form_job(self, params):
        spec = self._obj.__nanoapp__
        form, problems = collect_form(spec, params.get("params"), params.get("roles"))
        layout = None
        try:
            if not problems:
                self._checks.doing("check", spec.check)
                problems = run_check(spec, form)
                self._checks.doing("layout", spec.layout)
                layout = run_layout(spec, form)
            elif form is not None:
                self._checks.doing("layout", spec.layout)
                try:
                    layout = run_layout(spec, form)
                except PluginError:
                    pass  # it failed for the very problems listed
        except PluginError as error:
            return {"problems": [], "layout": None, "error": self._plugin_error(error)}
        shown = None if layout is None else _layout_payload(layout)
        return {"problems": problems, "layout": shown}

    def _confirm(self, params):
        """The lines to show before a run starts; problems on fields, or the author's error."""
        return self._later(self._confirm_job, params, {"lines": []})

    def _confirm_job(self, params):
        spec = self._obj.__nanoapp__
        form, problems = collect_form(spec, params.get("params"), params.get("roles"))
        if problems:
            return {"lines": [], "problems": problems}
        self._checks.doing("confirm", spec.confirm)
        try:
            return {"lines": run_confirm(spec, form)}
        except PluginError as error:
            return {"lines": [], "error": self._plugin_error(error)}

    def _work(self, run, spec, values, form, layout, plan, control) -> None:
        points = _Points(lambda batch: self.notify("run.points", run=run, points=batch))

        def on_event(kind, payload):
            if kind == "point":
                points.add(payload)
            elif kind == "progress":
                self.notify("run.progress", run=run, done=payload[0], total=payload[1])
            elif kind == "log":
                self.notify("run.log", run=run, text=payload)
            elif kind == "layout":
                self.notify("run.layout", run=run, **_layout_payload(payload))

        watcher = _Watcher(
            control, lambda held: self.notify("run.held", run=run, held=held)
        )
        result = Result()
        sink = _StreamSink(result, on_event)
        points.start()
        watcher.start()
        try:
            self._play(spec, values, form, layout, plan, run, control, sink, result)
        except BaseException as exc:  # a fault of the SDK itself, not of the author
            result.state, result.error = "failed", _run_error(exc)
        watcher.end()
        points.close()
        error = dataclasses.asdict(result.error) if result.error else None
        self.notify(
            "run.state",
            run=run,
            state=result.state,
            error=error,
            started=result.started,
        )

    def _play(self, spec, values, form, layout, plan, run, control, sink, result):
        play(
            spec,
            values,
            self._ports(run, spec, plan, control),
            control,
            sink,
            result,
            form=form,
            layout=layout,
        )

    def _ports(self, run, spec, plan, control) -> dict:
        """What the function gets by name besides ``run`` and the parameters."""
        by_role = {}
        for role, kind, argument, pick in plan:
            by_role.setdefault(role, []).append(
                Port(
                    kind,
                    _Named(argument),
                    control,
                    self._carrier(run, argument, control),
                    settings=pick.settings,
                    channel=pick.channel,
                    at_end=pick.at_end,
                )
            )
        return arrange(spec, by_role)

    def _carrier(self, run, argument, control):
        def carry(method, args):
            try:
                reply = self._channel.request(
                    "kind.call", run=run, name=argument, method=method, args=list(args)
                )
            except RemoteError as error:
                _raise_again(error, control)
            return reply.get("value") if isinstance(reply, dict) else reply

        return carry

    def _control_of(self, params, action) -> None:
        control = self._control
        if control is not None and self._run_id == params.get("run"):
            self._act(getattr(control, action))


class _AnalysisWorker(_ExperimentWorker):
    """An analysis: the experiment's run path, the finished runs handed in place of ports.

    ``start`` carries ``inputs`` (see ``_protocol``); no roles, no instrument, no ``confirm``.
    The function is called once per set of runs whose sample fields agree; ``values``,
    ``form``, ``layout`` and ``plan`` are lists with one item per call.
    """

    kind = "analysis"

    def __init__(self, entry, obj, out, source):
        super().__init__(entry, obj, out, source)
        del self._handlers["confirm"]

    def _arrange(self, spec, params) -> tuple:
        given = params.get("params")
        if given is not None and not isinstance(given, dict):
            raise ParameterError("'params' must be an object")
        values, forms, plan = [], [], []
        for fields, runs in input_sets(spec.runs, params.get("inputs")):
            values.append(check_values(spec.parameters, {**(given or {}), **fields}))
            forms.append(build_form(spec, values[-1], {}))
            plan.append(runs)
        return values, forms, plan

    def _vet(self, spec, form):
        return [super(_AnalysisWorker, self)._vet(spec, each) for each in form]

    def _play(self, spec, values, form, layout, plan, run, control, sink, result):
        sets = list(zip(values, form, layout, plan))
        play_sets(spec, sets, control, sink, result)
