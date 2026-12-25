"""The instruments of a set of instruments: one driver worker each, and whether it is there.

Nothing starts until `connect`. Each instrument has a state; a worker that stops
answering or ends puts it in NOT_RESPONDING, and `connect` can only fail into
NOT_REACHABLE, so a missing instrument never raises out of `connect`. The set of
instruments can change while the object lives: `add`, `remove` and `replace` touch
only the instrument they name.
"""

import collections
import enum
import hashlib
import os
import threading
import time
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path

from nanoapp_sdk.wire import (
    LOCK_WAIT,
    Connect,
    Disconnect,
    Identify,
    Message,
    RemoteError,
)

from nanoapp_core import environments, names, plugins
from nanoapp_core.instrument_files import InstrumentSet, Instrument
from nanoapp_core.environments import EnvironmentProblem
from nanoapp_core.errors import ProblemError
from nanoapp_core.plugins import Plugin, PluginEntry, PluginNotFound
from nanoapp_core.service import Service
from nanoapp_core.worker import (
    HELLO_TIMEOUT,
    WorkerDied,
    WorkerProcess,
    WorkerRefused,
    WorkerTimeout,
    said,
    worker_command,
)
from nanoapp_core.problems import sentence
from nanoapp_sdk.problem import Problem

__all__ = [
    "InstrumentBusy",
    "InstrumentExists",
    "InstrumentLost",
    "Instruments",
    "State",
    "Status",
]

_DISCONNECT_WAIT = 2.0  # longest the driver gets to answer `disconnect`
_STOP_GRACE = 1.0
_CLOSE_WAIT = 1.0  # `close` waits this long for a call in progress, then kills
_TICK = 0.5  # the check thread looks at most this long between rounds


class State(enum.Enum):
    """What an instrument is doing: the words the window shows."""

    NOT_CONNECTED = "not connected"
    PREPARING = "preparing"  # the driver's environment is being built (first time only)
    CONNECTING = "connecting"
    CONNECTED = "connected"
    NOT_REACHABLE = "not reachable"
    NOT_RESPONDING = "not responding"


@dataclass(frozen=True)
class Status:
    """The state of one instrument, with the reason and the identity it reported.

    The `reason` is a `Problem` for a window to word."""

    name: str
    state: State
    reason: Problem | None = None
    identity: str | None = None
    driver: str = ""
    address: str = ""


class InstrumentLost(Exception):
    """The instrument is not connected, or stopped answering; `name` says which. `reason` is why
    (a `Problem`), or None."""

    def __init__(self, name: str, message: str, reason: Problem | None = None):
        super().__init__(message)
        self.name = name
        self.reason = reason


class InstrumentBusy(Exception):
    """The instrument is lent to a run, so it cannot be removed or disconnected now."""

    def __init__(self, name: str):
        super().__init__(f"Instrument {name} is in use by a run; try again after it")
        self.name = name


class InstrumentExists(KeyError):
    """An instrument with this name is already there."""

    def __init__(self, name: str):
        super().__init__(f"there is already an instrument named {name!r}")
        self.name = name

    def __str__(self) -> str:
        return str(self.args[0])


def locks_folder() -> Path:
    """Where the locks of instrument addresses are: the same for the app and the command line.

    One folder for a user account: a terminal that moves XDG_DATA_HOME (a snap, a flatpak)
    must not take locks of its own.
    """
    usual = {**os.environ, "XDG_DATA_HOME": ""}
    return names.local_data(usual) / "authors" / "locks"


def _lock_of(address: str) -> str:
    """The lock file of the instrument at `address`, whatever its driver; its folder is made.

    Two spellings of one address are two files (blanks around it and case aside).
    """
    try:
        folder = locks_folder()
        folder.mkdir(parents=True, exist_ok=True)
    except OSError as error:  # never connect without
        raise _Failed(Problem("instrument-lock", {"detail": str(error)})) from None
    key = _same_address(address).encode("utf-8", "surrogatepass")
    return str(folder / hashlib.sha256(key).hexdigest())


def _same_address(address: str) -> str:
    return address.strip().casefold()


def _refusal(error: RemoteError) -> Problem:
    """A worker's error reply to `connect`, as a `Problem`."""
    if error.type == "InstrumentHeld":
        return Problem("instrument-in-use")
    if error.type == "LockFailed":
        return Problem("instrument-lock", {"detail": error.message})
    return Problem("driver-said", {"detail": error.message})  # the driver's own words


def _connection_key(instrument: Instrument) -> tuple:
    """What a live connection depends on: a change in any of these ends it."""
    return (
        instrument.driver,
        instrument.address,
        instrument.check_every,
        instrument.call_timeout,
        instrument.connect_timeout,
    )


class _Failed(ProblemError):
    """A connect attempt failed; `problem` is the reason."""


class _Cancelled(Exception):
    """A connect attempt was stopped on purpose."""


class _Attempt:
    """One connect attempt; `cancel` ends it wherever it is, without waiting for it."""

    def __init__(self) -> None:
        self.cancelled = False
        self.wake = threading.Event()  # also what the build wait sleeps on

    def cancel(self) -> None:
        self.cancelled = True
        self.wake.set()


class _Conn:
    """One worker process of one instrument, from start to end."""

    def __init__(self) -> None:
        self.worker: WorkerProcess
        self.closing = False  # we end it on purpose: its exit is no news


class _Slot:
    def __init__(self, instrument: Instrument):
        self.instrument = instrument
        self.op = threading.RLock()  # one call at a time for this instrument
        self.status = Status(
            instrument.name,
            State.NOT_CONNECTED,
            driver=instrument.driver,
            address=instrument.address,
        )
        self.conn: _Conn | None = None
        self.next_check = 0.0
        self.removed = (
            False  # set with the pop from the map: a call that waited finds it gone
        )
        self.lent = 0  # runs that use it; follows the slot through a rename
        self.going: str | None = None  # "removed" or "changed" while that is under way
        self.attempt: _Attempt | None = None  # the connect in progress, if any


class _Listener:
    """One more set of callbacks beside the constructor's; `live` False once removed."""

    def __init__(self, on_change, on_notice, on_log):
        self.on_change = on_change
        self.on_notice = on_notice
        self.on_log = on_log
        self.live = True


class Instruments:
    """Owns the driver workers of a set of instruments and tells, per instrument, if it is there."""

    def __init__(
        self,
        instruments: InstrumentSet,
        plugins: Sequence[Plugin],
        *,
        on_change: Callable[[Status], None] | None = None,
        on_notice: Callable[[str, str, dict], None] | None = None,
        on_log: Callable[[str, str], None] | None = None,
        hello_timeout: float = HELLO_TIMEOUT,
        env: Mapping[str, object] | None = None,
    ):
        self._plugins = list(plugins)
        self._on_change = on_change
        self._on_notice = on_notice
        self._on_log = on_log
        self._listeners: list[_Listener] = []
        self._hello_timeout = hello_timeout
        self._env = dict(env or {})
        self._slots = {
            name: _Slot(instrument)
            for name, instrument in instruments.instruments.items()
        }
        self._lock = threading.Lock()  # state only; never held across a call out
        self._aliases: dict[str, _Slot] = {}  # old names of lent slots, for `release`
        self._builds = environments.Builds(**self._env)
        self._pending: collections.deque[Status] = collections.deque()
        self._delivering = False
        self._closed = False
        self._wake = threading.Event()
        self._checker: Service | None = None

    # reading

    def _slot(self, name: str) -> _Slot:
        try:
            return self._slots[name]
        except KeyError:
            with self._lock:
                have = ", ".join(self._slots) or "none"
            raise KeyError(
                f"no instrument named {name!r}; instruments: {have}"
            ) from None

    def names(self) -> list[str]:
        """The names of the instruments, as they are now."""
        with self._lock:
            return list(self._slots)

    def _all_slots(self) -> list[_Slot]:
        with self._lock:
            return list(self._slots.values())

    def status(self, name: str) -> Status:
        """The state of one instrument."""
        slot = self._slot(name)
        with self._lock:
            return slot.status

    def all(self) -> dict[str, Status]:
        """The state of every instrument, by name."""
        with self._lock:
            return {name: slot.status for name, slot in self._slots.items()}

    def pids(self) -> list[int]:
        """The process ids of the driver workers that are running."""
        with self._lock:
            workers = [slot.conn.worker for slot in self._slots.values() if slot.conn]
        return [w.pid for w in workers if w.alive and w.pid is not None]

    def sdk_version(self, name: str) -> str | None:
        """The SDK version the driver worker of `name` reported, or None when not running."""
        with self._lock:
            slot = self._slots.get(name)
            worker = slot.conn.worker if slot is not None and slot.conn else None
        hello = worker.hello if worker is not None else None
        return hello.sdk if hello is not None else None

    def entry(self, name: str) -> PluginEntry:
        """The manifest entry of the driver; raises PluginNotFound with a plain message."""
        return plugins.resolve(
            self._plugins, self._slot(name).instrument.driver, "driver"
        )

    # changing the set

    def add(self, instrument: Instrument) -> Status:
        """Take one more instrument, NOT_CONNECTED; raises InstrumentExists for a used name."""
        with self._lock:
            self._check_open()
            if instrument.name in self._slots:
                raise InstrumentExists(instrument.name)
            slot = _Slot(instrument)
            self._slots[instrument.name] = slot
            return slot.status

    def remove(self, name: str) -> None:
        """Disconnect the instrument, end its worker and forget it.

        Does not wait for a connect or a build in progress: they are stopped. Raises
        InstrumentBusy while it is lent to a run, and KeyError when it is not there (or is
        being removed by another call).
        """
        slot = self._slot(name)
        with self._lock:
            self._open_to_change(slot, name)
            if slot.lent:
                raise InstrumentBusy(name)
            slot.going = "removed"  # from here on, no loan and no connect gets in
        try:
            self._abort_connecting(slot)
            with slot.op:
                self._disconnect_locked(slot)
                with self._lock:
                    slot.removed = True
                    self._slots.pop(slot.instrument.name, None)
                    self._forget_aliases(slot)
        except BaseException:
            with self._lock:
                if not slot.removed:
                    slot.going = None
            raise

    def replace(self, name: str, instrument: Instrument) -> Status:
        """Give the instrument `name` new settings, under `instrument.name` (a rename).

        When only the name, the limits or the aliases differ, a live connection is
        kept; otherwise it is disconnected (a connect or build in progress is stopped,
        not waited for) and the instrument is left NOT_CONNECTED, for the caller to
        connect again. Raises InstrumentBusy when an instrument lent to a run would
        be disconnected, InstrumentExists when the new name is another's, and KeyError
        when `name` is not there any more (another call renamed or removed it first).
        """
        self._check_open()
        slot = self._slot(name)
        with self._lock:
            self._open_to_change(slot, name)
            self._name_is_free(instrument.name, name)
            if _connection_key(slot.instrument) == _connection_key(instrument):
                self._swap(slot, name, instrument)
                done = True
            else:
                if slot.lent:
                    raise InstrumentBusy(name)
                slot.going = "changed"
                done = False
        if done:
            self._flush()
            return self._peek(slot)
        try:
            self._abort_connecting(slot)
            with slot.op:
                self._disconnect_locked(slot)
                with self._lock:
                    self._check_open()
                    if self._slots.get(name) is not slot:
                        raise self._gone(name)
                    self._name_is_free(instrument.name, name)
                    self._swap(slot, name, instrument)
        finally:
            with self._lock:
                slot.going = None
        self._flush()
        return self._peek(slot)

    # Called with `_lock` held.

    def _open_to_change(self, slot: _Slot, name: str) -> None:
        """Refuse a change of a slot that is gone, renamed since `name` or in someone's hands."""
        if self._slots.get(name) is not slot:
            raise self._gone(name)
        if slot.going:
            raise KeyError(f"instrument {name!r} is being {slot.going}")

    def _name_is_free(self, new_name: str, name: str) -> None:
        if new_name != name and new_name in self._slots:
            raise InstrumentExists(new_name)

    def _swap(self, slot: _Slot, name: str, instrument: Instrument) -> None:
        """Give `slot` its new settings, and its new name in the map, in one step."""
        new_name = instrument.name
        slot.instrument = instrument
        before = slot.status
        slot.status = replace(
            before,
            name=new_name,
            driver=instrument.driver,
            address=instrument.address,
        )
        if new_name != name:
            self._slots = {
                (new_name if key == name else key): value
                for key, value in self._slots.items()
            }
            if slot.lent:
                self._aliases[name] = (
                    slot  # a run it is lent to may release by the old name
                )
        if slot.status != before:
            self._pending.append(slot.status)

    def _forget_aliases(self, slot: _Slot) -> None:
        for old in [old for old, other in self._aliases.items() if other is slot]:
            del self._aliases[old]

    def _gone(self, name: str) -> KeyError:
        return KeyError(f"no instrument named {name!r}; it was removed or renamed")

    def _peek(self, slot: _Slot) -> Status:
        with self._lock:
            return slot.status

    def _abort_connecting(self, slot: _Slot) -> None:
        """Stop a connect in progress, in its build or in its worker; waits for nothing."""
        with self._lock:
            attempt = slot.attempt
            conn = slot.conn if attempt is not None else None
            if attempt is not None:
                attempt.cancel()
            if conn is not None:
                conn.closing = True
        if conn is not None:
            conn.worker.kill()

    # connecting

    def connect(self, name: str, *, wanted: Callable[[], bool] | None = None) -> Status:
        """Connect an instrument (nothing happens when it is connected); returns its state.

        `wanted` is asked once the instrument is free: a connect that waited behind
        others and is no longer wanted starts no worker.
        """
        slot = self._slot(name)
        with slot.op:
            self._check_open()
            if slot.removed:
                raise self._gone(name)
            if self._peek(slot).state is State.CONNECTED:
                return self._peek(slot)
            if wanted is not None and not wanted():
                return self._peek(slot)
            self._drop(slot)
            return self._connect(slot)

    def reconnect(self, name: str) -> Status:
        """Drop the link of an instrument and connect it again; returns its state."""
        slot = self._slot(name)
        with slot.op:
            self._check_open()
            if slot.removed:
                raise self._gone(name)
            self._drop(slot)
            return self._connect(slot)

    def disconnect(self, name: str) -> None:
        """Drop an instrument's link, or end a connect that is still waiting."""
        slot = self._slot(name)
        # A connect still waiting for its instrument or its build ends at once
        # instead of making this call wait for it.
        self._abort_connecting(slot)
        with slot.op:
            if slot.removed:
                raise self._gone(name)
            self._disconnect_locked(slot)

    def _disconnect_locked(self, slot: _Slot) -> None:
        """End the worker of `slot` and tell NOT_CONNECTED; the caller holds `slot.op`."""
        conn = slot.conn
        if conn is not None and self._peek(slot).state is State.CONNECTED:
            conn.closing = True
            try:
                conn.worker.ask(
                    Disconnect(),
                    timeout=min(_DISCONNECT_WAIT, slot.instrument.call_timeout),
                )
            except Exception:
                pass
            conn.worker.stop(_STOP_GRACE)
            with self._lock:
                slot.conn = None
        else:
            self._drop(slot)
        self._change(slot, State.NOT_CONNECTED)

    def _check_open(self) -> None:
        if self._closed:
            raise RuntimeError("the instruments are closed")

    def _drop(self, slot: _Slot) -> None:
        """Kill what is left of the worker of `slot`; the caller holds `slot.op`."""
        conn = slot.conn
        if conn is not None:
            conn.closing = True
            conn.worker.kill()
        with self._lock:
            slot.conn = None

    def _abort(self, slot: _Slot) -> None:
        """Kill the worker of `slot` without taking `slot.op`, so a call in progress fails."""
        with self._lock:
            conn = slot.conn
            if conn is not None:
                conn.closing = True
            if slot.attempt is not None:
                slot.attempt.cancel()
        if conn is not None:
            conn.worker.kill()

    def _begin(self, slot: _Slot) -> _Attempt:
        """The caller holds `slot.op`; a slot being removed or changed takes no connect."""
        with self._lock:
            if slot.going or slot.removed:
                raise KeyError(
                    f"instrument {slot.instrument.name!r} is being "
                    f"{slot.going or 'removed'}"
                )
            slot.attempt = _Attempt()
            return slot.attempt

    def _connect(self, slot: _Slot) -> Status:
        attempt = self._begin(slot)
        try:
            return self._attempt(slot, attempt)
        finally:
            with self._lock:
                slot.attempt = None

    def _attempt(self, slot: _Slot, attempt: _Attempt) -> Status:
        instrument = slot.instrument
        name = instrument.name
        ready = True
        try:
            entry, plugin = self._driver_of(instrument)
            ready = environments.is_ready(plugin.name, plugin.folder)
        except PluginNotFound:
            pass  # reported below, as a failed connect
        self._change(slot, State.CONNECTING if ready else State.PREPARING)
        conn: _Conn | None = None
        try:
            entry, plugin = self._driver_of(instrument)
            python = self._builds.wait(plugin.name, plugin.folder, attempt.wake)
            if not ready:
                self._open_or_fail(attempt)
                self._change(slot, State.CONNECTING)
            self._open_or_fail(attempt)
            conn = _Conn()
            conn.worker = WorkerProcess(
                name,
                worker_command(python, entry.ref),
                plugin.folder,
                on_notice=lambda method, params: self._noticed(
                    slot.instrument.name, method, params
                ),
                on_exit=lambda code, conn=conn: self._exited(slot, conn, code),
                on_stderr=lambda line: self._logged(slot.instrument.name, line),
            )
            with self._lock:
                slot.conn = conn
            conn.worker.start(self._hello_timeout)
            self._open_or_fail(attempt)
            conn.worker.check_declared(entry.spec, timeout=self._hello_timeout)
            self._open_or_fail(
                attempt
            )  # the last look before the instrument is touched
            lock = None if entry.simulated else _lock_of(instrument.address)
            try:
                answer = conn.worker.ask(
                    Connect(address=instrument.address, lock=lock),
                    # the worker's own wait must end first, or its refusal is never read
                    timeout=instrument.connect_timeout + (LOCK_WAIT if lock else 0),
                )
            except WorkerTimeout:
                raise _Failed(
                    Problem("connect-timeout", {"seconds": instrument.connect_timeout})
                ) from None
            self._open_or_fail(attempt)
        except _Cancelled:
            return self._stopped(slot, conn)
        except EnvironmentProblem as exc:
            if exc.cause == "cancelled":
                return self._stopped(slot, conn)
            return self._failed(slot, conn, plugins.environment_problem(exc))
        except (
            _Failed,
            PluginNotFound,
            WorkerDied,
            WorkerRefused,
            WorkerTimeout,
        ) as exc:
            return self._failed(slot, conn, said(exc))
        except RemoteError as exc:
            reason = _refusal(exc)
            if reason.code == "instrument-in-use" and (other := self._held_by(slot)):
                reason = Problem("address-held", {"name": other})
            return self._failed(slot, conn, reason)
        except Exception as exc:
            return self._failed(
                slot,
                conn,
                Problem("unexpected", {"type": type(exc).__name__, "detail": str(exc)}),
            )
        identity = answer.get("identity") if isinstance(answer, dict) else None
        with self._lock:
            slot.next_check = time.monotonic() + instrument.check_every
        self._change(slot, State.CONNECTED, identity=identity)
        if not conn.worker.alive:
            self._exited(slot, conn, conn.worker.exit_code)
        self._start_checker()
        return self._peek(slot)

    def _held_by(self, slot: _Slot) -> str | None:
        """Our own instrument on the address of `slot`, under another name: waiting does not
        free it."""
        with self._lock:  # only a connected one holds its lock for sure
            open_now = [
                s.instrument
                for s in self._slots.values()
                if s.status.state is State.CONNECTED
            ]
        mine = _same_address(slot.instrument.address)
        for other in open_now:
            if other is not slot.instrument and _same_address(other.address) == mine:
                if not self._driver_of(other)[0].simulated:  # that one takes no lock
                    return other.name
        return None

    def _driver_of(self, instrument: Instrument) -> tuple[PluginEntry, Plugin]:
        entry = plugins.resolve(self._plugins, instrument.driver, "driver")
        return entry, next(p for p in self._plugins if p.name == entry.plugin)

    def _open_or_fail(self, attempt: _Attempt) -> None:
        if self._closed:
            raise _Failed(Problem("closing"))
        if attempt.cancelled:
            raise _Cancelled()

    def _stopped(self, slot: _Slot, conn: _Conn | None) -> Status:
        """The connect was stopped on purpose (remove, disconnect, replace, close)."""
        if conn is not None:
            conn.closing = True
            conn.worker.kill()
        with self._lock:
            slot.conn = None
        self._change(slot, State.NOT_CONNECTED)
        return self._peek(slot)

    def _failed(self, slot: _Slot, conn: _Conn | None, reason: Problem) -> Status:
        if conn is not None:
            conn.closing = True
            conn.worker.kill()
        with self._lock:
            slot.conn = None
        self._change(slot, State.NOT_REACHABLE, reason)
        return self._peek(slot)

    # talking

    def request(
        self,
        name: str,
        method: str,
        /,
        *,
        timeout: float | None = None,
        quiet: float | None = None,
        **params: object,
    ) -> object:
        """Call `method` of the driver.

        With neither `timeout` nor `quiet`, the instruments' call_timeout is the total limit;
        with `quiet` alone there is no total limit (a long call that keeps talking lives).
        """
        slot = self._slot(name)
        if self._connected(slot) is None:
            raise self._lost_call(name, slot)  # not queued behind a connection
        with slot.op:
            conn = self._connected(slot)
            if conn is None:
                raise self._lost_call(name, slot)
            if timeout is None and quiet is None:
                timeout = slot.instrument.call_timeout
            try:
                result = conn.worker.request(
                    method, timeout=timeout, quiet=quiet, **params
                )
            except (WorkerTimeout, WorkerDied) as exc:
                reason = said(exc)
                self._lost(slot, conn, reason)
                raise InstrumentLost(
                    name,
                    f"Instrument {name} stopped answering: {sentence(reason)}",
                    reason,
                ) from exc
            with self._lock:
                slot.next_check = time.monotonic() + slot.instrument.check_every
            return result

    def ask(
        self,
        name: str,
        message: Message,
        /,
        *,
        timeout: float | None = None,
        quiet: float | None = None,
    ) -> object:
        """`request` for a message."""
        return self.request(
            name, message.wire, timeout=timeout, quiet=quiet, **message.to_json()
        )

    def send(self, name: str, message: Message) -> None:
        """`notify` for a message."""
        self.notify(name, message.wire, **message.to_json())

    def notify(self, name: str, method: str, /, **params: object) -> None:
        """Send a notice; dropped when the instrument is not connected.

        Does not wait for a request in progress: a run stops an instrument that
        is busy.
        """
        slot = self._slot(name)
        conn = self._connected(slot)
        if conn is None:
            return
        try:
            conn.worker.notify(method, **params)
        except WorkerDied:
            pass

    def _connected(self, slot: _Slot) -> _Conn | None:
        with self._lock:
            conn = slot.conn
            if slot.status.state is State.CONNECTED and conn and not conn.closing:
                return conn
            return None

    def _lost_call(self, name: str, slot: _Slot) -> InstrumentLost:
        return InstrumentLost(name, self._not_connected(slot), self._peek(slot).reason)

    def _not_connected(self, slot: _Slot) -> str:
        status = self._peek(slot)
        text = f"Instrument {status.name} is not connected ({status.state.value}"
        return text + (f": {sentence(status.reason)})" if status.reason else ")")

    # losing

    def _lost(self, slot: _Slot, conn: _Conn, reason: Problem) -> None:
        """The worker stopped answering: kill it, then NOT_RESPONDING."""
        with self._lock:
            if slot.conn is not conn or conn.closing:
                return
            if slot.status.state is not State.CONNECTED:
                return
            conn.closing = True
        conn.worker.kill()
        self._change(slot, State.NOT_RESPONDING, reason)

    def _exited(self, slot: _Slot, conn: _Conn, code: int | None) -> None:
        """The worker process ended (runs on its watcher thread, so no kill here)."""
        with self._lock:
            if slot.conn is not conn or conn.closing:
                return
            if slot.status.state is not State.CONNECTED:
                return
            conn.closing = True
        tail = conn.worker.stderr_tail()
        reason = Problem(
            "process-ended", {"exit_code": code, "last": tail[-1] if tail else ""}
        )
        self._change(slot, State.NOT_RESPONDING, reason)

    # the idle check

    def lend(self, names: Iterable[str]) -> None:
        """A run uses these instruments: no idle check on them."""
        with self._lock:
            slots = [self._lent_slot(name) for name in names]
            for slot in slots:
                if slot.going:
                    raise KeyError(
                        f"instrument {slot.instrument.name!r} is being {slot.going}"
                    )
            for slot in slots:
                slot.lent += 1

    def release(self, names: Iterable[str]) -> None:
        """Give back the instruments lent to a run."""
        with self._lock:
            for name in names:
                slot = self._aliases.get(name)
                if slot is None or not slot.lent:
                    slot = self._slots.get(name)
                if slot is not None and slot.lent > 0:
                    slot.lent -= 1
                    if not slot.lent:
                        self._forget_aliases(slot)
        self._wake.set()

    def _lent_slot(self, name: str) -> _Slot:
        """The slot a loan is for; the caller holds `_lock`."""
        try:
            return self._slots[name]
        except KeyError:
            have = ", ".join(self._slots) or "none"
            raise KeyError(
                f"no instrument named {name!r}; instruments: {have}"
            ) from None

    def _start_checker(self) -> None:
        if not any(s.instrument.check_every > 0 for s in self._all_slots()):
            return
        with self._lock:
            if self._checker is not None or self._closed:
                return
            self._checker = Service(self._check_loop, name="instruments-check")
            self._checker.start()

    def _check_loop(self) -> None:
        while not self._closed:
            delay = self._round()
            self._wake.wait(delay)
            self._wake.clear()

    def _round(self) -> float:
        """Check every instrument that is due; return how long to wait until the next."""
        delay = _TICK
        for slot in self._all_slots():
            if self._closed:
                break
            every = slot.instrument.check_every
            if every <= 0:
                continue
            with self._lock:
                due = slot.next_check
                eligible = self._checkable(slot)
            if not eligible:
                continue
            now = time.monotonic()
            if due > now:
                delay = min(delay, due - now)
            elif not self._check(slot):
                delay = min(delay, 0.05)  # busy with a request: look again soon
        return max(delay, 0.01)

    def _checkable(self, slot: _Slot) -> bool:
        """Connected, not lent, and the driver has an identity; the caller holds the lock."""
        conn = slot.conn
        return bool(
            slot.status.state is State.CONNECTED
            and slot.status.identity is not None
            and conn
            and not conn.closing
            and not slot.lent
        )

    def _check(self, slot: _Slot) -> bool:
        """Ask for `identify`; False when the instrument is busy with another call."""
        if not slot.op.acquire(blocking=False):
            return False
        try:
            with self._lock:
                eligible = self._checkable(slot)
                conn = slot.conn
            if not eligible or conn is None:
                return True
            limit = slot.instrument.connect_timeout
            try:
                conn.worker.ask(Identify(), timeout=limit)
            except WorkerTimeout:
                self._lost(
                    slot,
                    conn,
                    Problem("identify-timeout", {"seconds": limit}),
                )
            except WorkerDied as exc:
                self._lost(slot, conn, said(exc))
            except RemoteError as exc:
                self._lost(
                    slot,
                    conn,
                    Problem("identify-failed", {"detail": exc.message}),
                )
            else:
                with self._lock:
                    slot.next_check = time.monotonic() + slot.instrument.check_every
            return True
        finally:
            slot.op.release()

    # ending

    def close(self) -> None:
        """Stop the check thread and every worker; safe to call twice."""
        with self._lock:
            if self._closed:
                return
            self._closed = True
        self._wake.set()
        for slot in self._all_slots():
            self._abort_connecting(
                slot
            )  # a connect or a build does not make close wait
        for slot in self._all_slots():
            if not slot.op.acquire(timeout=_CLOSE_WAIT):
                self._abort(slot)  # a call in progress fails at once
                slot.op.acquire()
            try:
                conn = slot.conn
                if conn is not None:
                    conn.closing = True
                    conn.worker.stop(_STOP_GRACE)
                with self._lock:
                    slot.conn = None
                self._change(slot, State.NOT_CONNECTED)
            finally:
                slot.op.release()
        checker = self._checker
        if checker is not None:
            checker.join(5.0)

    def __enter__(self) -> "Instruments":
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    # telling

    def listen(
        self,
        *,
        on_change: Callable[[Status], None] | None = None,
        on_notice: Callable[[str, str, dict], None] | None = None,
        on_log: Callable[[str, str], None] | None = None,
    ) -> Callable[[], None]:
        """Also tell these callbacks, after the ones given at construction; returns the
        function that stops telling them (safe to call twice, or while being told: a
        callback removed is never called again, though one call already begun may end)."""
        listener = _Listener(on_change, on_notice, on_log)
        with self._lock:
            self._listeners.append(listener)

        def remove() -> None:
            with self._lock:
                listener.live = False
                if listener in self._listeners:
                    self._listeners.remove(listener)

        return remove

    def _callbacks(self, first: Callable | None, which: str) -> Iterator[Callable]:
        """The constructor's callback, then each listener's still there, one at a time."""
        if first is not None:
            yield first
        with self._lock:
            listeners = list(self._listeners)
        for listener in listeners:
            call = getattr(listener, which)
            if call is not None and listener.live:
                yield call

    def _change(
        self,
        slot: _Slot,
        state: State,
        reason: str | None = None,
        identity: str | None = None,
    ) -> None:
        """Set the state of `slot`; a change is queued and delivered in order."""
        with self._lock:
            before = slot.status
            slot.status = replace(before, state=state, reason=reason, identity=identity)
            if before.state is not state:
                self._pending.append(slot.status)
        self._flush()

    def _flush(self) -> None:
        """Deliver the queued changes, outside the lock; one thread delivers at a time."""
        with self._lock:
            if self._delivering:
                return
            self._delivering = True
        while True:
            with self._lock:
                if not self._pending:
                    self._delivering = False
                    return
                status = self._pending.popleft()
            for call in self._callbacks(self._on_change, "on_change"):
                try:
                    call(status)
                except Exception:
                    pass

    def _noticed(self, name: str, method: str, params: dict) -> None:
        for call in self._callbacks(self._on_notice, "on_notice"):
            try:
                call(name, method, params)
            except Exception:
                pass

    def _logged(self, name: str, line: str) -> None:
        for call in self._callbacks(self._on_log, "on_log"):
            try:
                call(name, line)
            except Exception:
                pass
