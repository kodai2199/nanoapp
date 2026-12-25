"""The worker of a driver: connect, search, readings, run calls, and leaving the instrument safe."""

from __future__ import annotations

import collections
import contextlib
import math
import os
import sys
import threading
import time
import traceback
from pathlib import Path

from nanoapp_sdk import kinds
from nanoapp_sdk.runtime.control import Control
from nanoapp_sdk.runtime.engine import (
    Link,
    _plays,
    bind,
    kept_state,
)
from nanoapp_sdk._text import plain
from nanoapp_sdk.declare.experiment import DeclaredExperiment
from nanoapp_sdk.errors import ParameterError
from nanoapp_sdk.spec import ExperimentSpec, RoleSpec
from nanoapp_sdk.wire import (
    LOCK_WAIT,
    lock_file,
    Call,
    Connect,
    Disconnect,
    Discover,
    Identify,
    RunBegin,
    RunEnd,
    RunLog,
    RunPause,
    RunPaused,
    RunReadings,
    RunResume,
    RunStop,
    Safe,
)
from nanoapp_sdk.transport.supervision import (
    Busy,
    Closing,
    InstrumentHeld,
    LockFailed,
    NotConnected,
    NotSupported,
    StaleRun,
    _Alive,
    _Beat,
    _exit,
    _Watcher,
    _Worker,
)

READINGS_EVERY = 0.25  # fewest seconds between two ``run.readings`` notices
_QUIET_WAIT = (
    10  # seconds of silence after which the end of input takes a stuck call over
)
_LAST_RESORT = 60  # seconds in one driver call after which the end of input gives up


class _LogSink:
    """What ``link.log`` writes to: a ``run.log`` notice."""

    def __init__(self, send, run):
        self._send = send
        self._run = run

    def log(self, text) -> None:
        self._send(RunLog(run=self._run, text=text))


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
        send,
        run,
        clock=time.monotonic,
        every=READINGS_EVERY,
        timer=threading.Timer,
    ):
        self._to_core = send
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
                    self._to_core(RunReadings(run=self._run, readings=readings))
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

    def __init__(self, binding, control, sink, readings, alive):
        super().__init__(binding, control, sink)
        self._readings = readings
        self._alive = alive

    def send(self, method, *args):
        self._mine()  # a refusal is no sign of life
        try:
            value = super().send(method, *args)
        finally:
            self._alive()  # answered or failed: the driver is not stuck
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

    def __init__(self, run, control, watcher, readings, alive):
        self.id = run
        self.alive = alive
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
        self._locks: dict[str, int] = {}  # never let go: the process's end frees them
        if hasattr(os, "register_at_fork"):  # a driver's forked child may outlive us
            os.register_at_fork(after_in_child=self._leave_locks)
        self._active: _DriverRun | None = None
        self._last: _DriverRun | None = None
        self._handlers.update(
            {
                Connect: self._connect,
                Identify: self._identify,
                Discover: self._discover,
                Disconnect: self._disconnect,
                RunBegin: self._begin,
                Call: self._call,
                Safe: self._safe,
                RunEnd: self._end,
            }
        )
        self._notices.update(
            {
                RunStop: lambda m: self._control_of(m, "request_stop"),
                RunPause: lambda m: self._control_of(m, "request_pause"),
                RunResume: lambda m: self._control_of(m, "request_resume"),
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

    def _lock(self, path):
        """Hold ``path``: one worker at a time on an instrument, whoever started it.

        The holder may be a worker whose app has gone, still walking its outputs to zero.
        """
        if path is None or path in self._locks:
            return
        deadline = time.monotonic() + LOCK_WAIT
        while True:
            self._guard()  # a closed input ends the wait
            try:
                fd = lock_file(Path(path))
            except OSError as error:
                raise LockFailed(str(error)) from None
            if fd is not None:
                self._locks[path] = fd
                return
            if time.monotonic() >= deadline:
                raise InstrumentHeld("another process holds this instrument")
            time.sleep(0.05)

    def _leave_locks(self):
        while self._locks:
            os.close(self._locks.popitem()[1])

    def _connect(self, message):
        address = message.address
        with self._busy:
            self._lock(message.lock)
            self._guard()
            self._driver.connect(address)
            self._connected = True
            return {"identity": self._identity()}

    def _identify(self, message):
        with self._busy:
            self._guard()
            if not self._connected:
                raise NotConnected("the driver is not connected; connect first")
            return {"identity": self._identity()}

    def _discover(self, message):
        with self._busy:
            self._guard()
            if self._active is not None:
                raise Busy(f"run {self._active.id!r} has not ended; search after it")
            if not self._has("discover"):
                name = plain(type(self._driver).__nanoapp__.spec.name)
                raise NotSupported(
                    f"driver '{name}' cannot search; add the instrument by its address"
                )
            return {"found": _found(self._driver.discover())}

    def _disconnect(self, message):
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

    def _bindings(self, message) -> list:
        """The ``Binding`` of each entry, checked as ``_engine.bind`` checks them."""
        given = message.bindings
        info = type(self._driver).__nanoapp__
        played = list(info.kinds)
        if kinds.Raw not in played and _plays(self._driver, kinds.Raw):
            played.append(kinds.Raw)
        roles, played_as, chosen, limits, ends, picked = [], {}, {}, {}, {}, {}
        for item in given:
            if not isinstance(item, dict) or not isinstance(item.get("name"), str):
                raise ParameterError(
                    'each binding must be {"name", "channel", "kind", "limits", "at_end"?, "switches"?}'
                )
            name = item["name"]
            if name in chosen:
                raise ParameterError(f"'{name}' is bound twice")
            kind = self._kind(name, item.get("kind"), info, played)
            own = item.get("limits") or {}
            if not isinstance(own, dict):
                raise ParameterError(f"'{name}': limits must be an object")
            roles.append(RoleSpec(name, kind.__name__, tuple(kind.methods)))
            played_as[name] = kind
            chosen[name] = (self._driver, item.get("channel"))
            limits[name] = own
            if item.get("at_end") is not None:
                ends[name] = item["at_end"]
            if item.get("switches"):
                picked[name] = item["switches"]
        decl = DeclaredExperiment(
            ExperimentSpec(entry="", name="", roles=tuple(roles)), None, played_as
        )
        return bind(decl, chosen, limits, ends, picked)

    @staticmethod
    def _kind(name, kind_name, info, played):
        for kind in played:
            if kind.__name__ == kind_name:
                return kind
        plays = ", ".join(kind.__name__ for kind in played)
        if kind_name in _kind_names():
            raise ParameterError(
                f"'{name}': driver '{plain(info.spec.name)}' does not play {kind_name}; "
                f"it plays: {plays}"
            )
        raise ParameterError(
            f"'{name}': no kind named {kind_name!r}; driver '{plain(info.spec.name)}' plays: {plays}"
        )

    def _begin(self, message):
        run = message.run
        with self._busy:
            self._guard()
            if self._active is not None:
                raise Busy(f"run {self._active.id!r} has not ended; one run at a time")
            bindings = self._bindings(message)
            control = Control()
            alive = _Alive(self.send, run)
            watcher = _Watcher(
                control,
                lambda paused: self.send(RunPaused(run=run, paused=paused)),
                alive,
            )
            readings = _Readings(self.send, run)
            active = _DriverRun(run, control, watcher, readings, alive)
            sink = _LogSink(self.send, run)
            beat = _Beat(control, alive)
            for binding in bindings:
                link = _NotingLink(binding, beat, sink, readings, alive)
                active.links[binding.argument] = (binding.kind, link)
            watcher.start()
            with self._state:
                self._active = active
        return {}

    def _the_run(self, message) -> _DriverRun:
        run = message.run
        active = self._active
        if active is None or active.id != run:
            raise StaleRun(f"run {run!r} is not the active run")
        return active

    def _call(self, message):
        with self._busy:
            self._guard()
            if not self._connected:
                raise NotConnected("the driver is not connected; connect first")
            active = self._the_run(message)
            name = message.name
            if name not in active.links:
                raise ParameterError(
                    f"run {active.id!r} has no instrument '{name}'; "
                    f"its instruments are: {', '.join(active.links) or 'none'}"
                )
            kind, link = active.links[name]
            method = message.method
            args = message.args
            if method == "_look":
                return {"value": _look(kind, link, *args)}
            if method not in (*kind.methods, *kind.extra):
                raise AttributeError(
                    f"{kind.__name__} has no method '{method}'; "
                    f"its methods are: {', '.join((*kind.methods, *kind.extra))}"
                )
            return {"value": kind.call(link, method, *args)}

    def _safe(self, message):
        with self._busy:
            self._guard()
            active = self._the_run(message)
            active.control.disarm()
            results, kept, left = {}, {}, {}
            failed = message.failed  # a failed run keeps nothing on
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
                        if kind.setting and kind.setting[0] in link.state:
                            left[name] = kept_state(kind, link)["value"]
                    results[name] = None
                except Exception as exc:
                    results[name] = str(exc) or type(exc).__name__
            active.readings.flush_quietly()  # the true last state: after the walk, 0 V
            reply = {"results": results, "kept": kept, "left": left}
            return {
                key: value for key, value in reply.items() if value or key == "results"
            }

    def _end(self, message):
        with self._busy:
            active = self._the_run(message)
            with self._state:
                self._active, self._last = None, active
            active.watcher.end()
            active.readings.close()  # what waits, if the run was not made safe first
        return {}

    def _control_of(self, message, action) -> None:
        active = self._active
        if active is not None and active.id == message.run:
            self._act(getattr(active.control, action))

    # -- the end of input --------------------------------------------------------------

    def _input_closed(self) -> None:
        self._closing = True
        active = self._active
        if active is not None and not self._leaving:
            active.control.request_stop()  # a call in progress ends at its next step

    def _end_of_input(self) -> None:
        run = self._active or self._last
        leave, limit = _exit, _LAST_RESORT

        def last_resort():
            """A slow walk to zero is let finish; a driver call that never ends is not."""
            _silent(run, limit, time.sleep)  # sleep answers None: only silence ends it
            leave(0)

        threading.Thread(target=last_resort, daemon=True).start()
        # a walk that goes on is waited for; else a driver method is stuck
        got = _silent(run, _QUIET_WAIT, lambda t: self._busy.acquire(timeout=t))
        try:
            if run is not None and not got:  # all at once, before any is walked
                for _kind, link in run.links.values():
                    link.owner = threading.get_ident()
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
                _make_safe(run)
                # a call given up that returns may still have moved an output
                if not got and self._busy.acquire(timeout=_LAST_RESORT):
                    got = True
                    for kind, link in run.links.values():
                        held = kind.setting and kind.setting[0] in link.state
                        link.state.clear()
                        if held:  # somewhere: the walk starts from a reading
                            link.state[kind.setting[0]] = (-math.inf, math.inf)
                    _make_safe(run)
            if run is not None:
                run.readings.close()  # the pipe may be dead: nothing is left running
            self._release()
        finally:
            if got:
                self._busy.release()


def _make_safe(run) -> None:
    for name, (kind, link) in run.links.items():
        try:
            kind.make_safe(link)
        except BaseException:
            _complain(f"safe state failed: {name}", trace=True)


def _silent(run, seconds, wait) -> bool:
    """``wait(piece)`` until it answers true (True) or ``run`` gave no sign of life for
    ``seconds`` (False). Counted in pieces of at most 1 s: a process that was frozen, or
    a computer that slept, loses one piece and does not take that time for silence.
    """
    quiet = 0.0
    while quiet < seconds:
        piece = min(1.0, seconds - quiet)
        last = run.alive.last if run is not None else None
        if wait(piece):
            return True
        moved = run is not None and run.alive.last != last
        quiet = 0.0 if moved else quiet + piece
    return False


def _look(kind, link, zero=False):
    """Where a walk the core takes starts (to ``zero``, or to a level set by hand): the
    level the driver says is programmed; with none, what ``level`` answered, or the level
    held when it gives none twice."""
    name = kind.setting[0]
    held = link.state.get(name)
    link.state.clear()  # the current limit is sent again
    if held is not None:
        link.state[name] = held
    down = zero and "zero" in kind.at_end
    try:
        if link.has("_before_walk"):  # a driver settles what is on the channel first
            link.send("_before_walk", kind.walker(link), zero)
        kind._first_touch(link)
    except kinds.LimitError:  # refused: nothing is sent and nothing changes
        raise
    except Exception:
        if down:
            _bring_down(kind, link)
        raise
    for _ in range(2):  # one lost reply is no reason to believe the level held
        try:
            value, error = kind.call(link, kind.level), None
        except Exception as raised:
            value, error = None, raised
            continue
        with contextlib.suppress(kinds.LimitError):
            link.state[name] = kinds.usable_level(value)
            # not the reading: a shorted device reads 0 V at any level. It answers, so a
            # lost reply is asked again: that costs a mute one no second time-out
            kind._ask_level(link, tries=2)
            return link.state[name]
    if down and (held == kind.zero or isinstance(held, tuple)):
        _bring_down(kind, link)  # it was there once: no proof that it is there now
    elif held is not None and not isinstance(held, tuple):
        kind._ask_level(link)
        return link.state[name]
    if error is not None:
        raise error
    return value  # the core judges what was read


def _bring_down(kind, link):
    """To zero from the level held, on an instrument that does not answer but may obey. The
    caller says that it did not answer: a person is there, so no jump ends it."""
    with contextlib.suppress(Exception):
        kind._to_zero(link, jump=False)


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
