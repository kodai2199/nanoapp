"""The instruments of a bench: one driver worker each, and whether it is there.

Nothing starts until `connect`. Each instrument has a state; a worker that stops
answering or ends puts it in NOT_RESPONDING, and `connect` can only fail into
NOT_REACHABLE, so a missing instrument never raises out of `connect`.
"""

import collections
import enum
import threading
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace

from nanoapp_sdk._protocol import RemoteError

from nanoapp_core import environments, plugins
from nanoapp_core.bench import Bench, Instrument
from nanoapp_core.environments import EnvironmentProblem
from nanoapp_core.plugins import Entry, Plugin, PluginNotFound
from nanoapp_core.worker import (
    WorkerDied,
    WorkerProcess,
    WorkerRefused,
    WorkerTimeout,
    worker_command,
)

__all__ = ["InstrumentLost", "Instruments", "State", "Status"]

_DISCONNECT_WAIT = 2.0  # longest the driver gets to answer `disconnect`
_STOP_GRACE = 1.0
_CLOSE_WAIT = 1.0  # `close` waits this long for a call in progress, then kills
_TICK = 0.5  # the check thread looks at most this long between rounds


class State(enum.Enum):
    NOT_CONNECTED = "not connected"
    CONNECTING = "connecting"
    CONNECTED = "connected"
    NOT_REACHABLE = "not reachable"
    NOT_RESPONDING = "not responding"


@dataclass(frozen=True)
class Status:
    name: str
    state: State
    reason: str | None = None
    identity: str | None = None
    driver: str = ""
    address: str = ""


class InstrumentLost(Exception):
    """The instrument is not connected, or stopped answering; `name` says which."""

    def __init__(self, name: str, message: str):
        super().__init__(message)
        self.name = name


class _Failed(Exception):
    """A connect attempt failed; the message is the plain reason."""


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


class Instruments:
    """Owns the driver workers of a bench and tells, per instrument, if it is there."""

    def __init__(
        self,
        bench: Bench,
        plugins: Sequence[Plugin],
        *,
        on_change: Callable[[Status], None] | None = None,
        on_notice: Callable[[str, str, dict], None] | None = None,
        on_log: Callable[[str, str], None] | None = None,
        hello_timeout: float = 20.0,
        env: Mapping[str, object] | None = None,
    ):
        self._plugins = list(plugins)
        self._on_change = on_change
        self._on_notice = on_notice
        self._on_log = on_log
        self._hello_timeout = hello_timeout
        self._env = dict(env or {})
        self._slots = {
            name: _Slot(instrument) for name, instrument in bench.instruments.items()
        }
        self._lock = threading.Lock()  # state only; never held across a call out
        self._held: collections.Counter[str] = collections.Counter()
        self._env_locks: dict[str, threading.Lock] = {}
        self._pending: collections.deque[Status] = collections.deque()
        self._delivering = False
        self._closed = False
        self._wake = threading.Event()
        self._checker: threading.Thread | None = None

    # reading

    def _slot(self, name: str) -> _Slot:
        try:
            return self._slots[name]
        except KeyError:
            have = ", ".join(self._slots) or "none"
            raise KeyError(
                f"no instrument named {name!r}; instruments: {have}"
            ) from None

    def status(self, name: str) -> Status:
        slot = self._slot(name)
        with self._lock:
            return slot.status

    def all(self) -> dict[str, Status]:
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

    def entry(self, name: str) -> Entry:
        """The manifest entry of the driver; raises PluginNotFound with a plain message."""
        return plugins.resolve(
            self._plugins, self._slot(name).instrument.driver, "driver"
        )

    # connecting

    def connect(self, name: str) -> Status:
        slot = self._slot(name)
        with slot.op:
            self._check_open()
            if self.status(name).state is State.CONNECTED:
                return self.status(name)
            self._drop(slot)
            return self._connect(slot)

    def reconnect(self, name: str) -> Status:
        slot = self._slot(name)
        with slot.op:
            self._check_open()
            self._drop(slot)
            return self._connect(slot)

    def disconnect(self, name: str) -> None:
        slot = self._slot(name)
        # A connect still waiting for its instrument ends at once instead of
        # making this call wait for the connect limit.
        if self.status(name).state is State.CONNECTING:
            self._abort(slot)
        with slot.op:
            conn = slot.conn
            if conn is not None and self.status(name).state is State.CONNECTED:
                conn.closing = True
                try:
                    conn.worker.request(
                        "disconnect",
                        timeout=min(_DISCONNECT_WAIT, slot.instrument.call_timeout),
                    )
                except Exception:
                    pass
                conn.worker.stop(_STOP_GRACE)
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
        if conn is not None:
            conn.worker.kill()

    def _env_lock(self, plugin: str) -> threading.Lock:
        with self._lock:
            return self._env_locks.setdefault(plugin, threading.Lock())

    def _connect(self, slot: _Slot) -> Status:
        instrument = slot.instrument
        name = instrument.name
        self._change(slot, State.CONNECTING)
        conn: _Conn | None = None
        try:
            entry = plugins.resolve(self._plugins, instrument.driver, "driver")
            plugin = next(p for p in self._plugins if p.name == entry.plugin)
            with self._env_lock(plugin.name):
                python = environments.ensure(plugin.name, plugin.folder, **self._env)
            self._open_or_fail()
            conn = _Conn()
            conn.worker = WorkerProcess(
                name,
                worker_command(python, entry.ref),
                plugin.folder,
                on_notice=lambda method, params: self._noticed(name, method, params),
                on_exit=lambda code, conn=conn: self._exited(slot, conn, code),
                on_stderr=lambda line: self._logged(name, line),
            )
            with self._lock:
                slot.conn = conn
            conn.worker.start(self._hello_timeout)
            self._open_or_fail()
            conn.worker.check_declared(entry.declared, timeout=self._hello_timeout)
            try:
                answer = conn.worker.request(
                    "connect",
                    timeout=instrument.connect_timeout,
                    address=instrument.address,
                )
            except WorkerTimeout:
                raise _Failed(
                    f"no answer within {instrument.connect_timeout:g} s"
                ) from None
            self._open_or_fail()
        except (
            _Failed,
            PluginNotFound,
            EnvironmentProblem,
            WorkerDied,
            WorkerRefused,
            WorkerTimeout,
            RemoteError,
        ) as exc:
            return self._failed(slot, conn, str(exc))
        except Exception as exc:
            return self._failed(slot, conn, f"{type(exc).__name__}: {exc}")
        identity = answer.get("identity") if isinstance(answer, dict) else None
        with self._lock:
            slot.next_check = time.monotonic() + instrument.check_every
        self._change(slot, State.CONNECTED, identity=identity)
        if not conn.worker.alive:
            self._exited(slot, conn, conn.worker.exit_code)
        self._start_checker()
        return self.status(name)

    def _open_or_fail(self) -> None:
        if self._closed:
            raise _Failed("the instruments are being closed")

    def _failed(self, slot: _Slot, conn: _Conn | None, reason: str) -> Status:
        if conn is not None:
            conn.closing = True
            conn.worker.kill()
        with self._lock:
            slot.conn = None
        self._change(slot, State.NOT_REACHABLE, reason)
        return self.status(slot.instrument.name)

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

        With neither `timeout` nor `quiet`, the bench's call_timeout is the total limit;
        with `quiet` alone there is no total limit (a long call that keeps talking lives).
        """
        slot = self._slot(name)
        with slot.op:
            conn = self._connected(slot)
            if conn is None:
                raise InstrumentLost(name, self._not_connected(slot))
            if timeout is None and quiet is None:
                timeout = slot.instrument.call_timeout
            try:
                result = conn.worker.request(
                    method, timeout=timeout, quiet=quiet, **params
                )
            except (WorkerTimeout, WorkerDied) as exc:
                reason = str(exc)
                self._lost(slot, conn, reason)
                raise InstrumentLost(
                    name, f"Instrument {name} stopped answering: {reason}"
                ) from exc
            with self._lock:
                slot.next_check = time.monotonic() + slot.instrument.check_every
            return result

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

    def _not_connected(self, slot: _Slot) -> str:
        status = self.status(slot.instrument.name)
        text = f"Instrument {status.name} is not connected ({status.state.value}"
        return text + (f": {status.reason})" if status.reason else ")")

    # losing

    def _lost(self, slot: _Slot, conn: _Conn, reason: str) -> None:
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
        reason = f"the worker process ended (exit code {code})"
        tail = conn.worker.stderr_tail()
        if tail:
            reason += f"; it last wrote: {tail[-1]}"
        self._change(slot, State.NOT_RESPONDING, reason)

    # the idle check

    def hold(self, names: Iterable[str]) -> None:
        """A run uses these instruments: no idle check on them."""
        names = [self._slot(name).instrument.name for name in names]
        with self._lock:
            for name in names:
                self._held[name] += 1

    def release(self, names: Iterable[str]) -> None:
        names = [self._slot(name).instrument.name for name in names]
        with self._lock:
            for name in names:
                if self._held[name] > 0:
                    self._held[name] -= 1
        self._wake.set()

    def _start_checker(self) -> None:
        if not any(s.instrument.check_every > 0 for s in self._slots.values()):
            return
        with self._lock:
            if self._checker is not None or self._closed:
                return
            self._checker = threading.Thread(
                target=self._check_loop, name="instruments-check", daemon=True
            )
            self._checker.start()

    def _check_loop(self) -> None:
        while not self._closed:
            delay = self._round()
            self._wake.wait(delay)
            self._wake.clear()

    def _round(self) -> float:
        """Check every instrument that is due; return how long to wait until the next."""
        delay = _TICK
        for slot in self._slots.values():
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
        """Connected, not held, and the driver has an identity; the caller holds the lock."""
        conn = slot.conn
        return bool(
            slot.status.state is State.CONNECTED
            and slot.status.identity is not None
            and conn
            and not conn.closing
            and not self._held[slot.instrument.name]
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
                conn.worker.request("identify", timeout=limit)
            except WorkerTimeout:
                self._lost(slot, conn, f"no answer to identify within {limit:g} s")
            except WorkerDied as exc:
                self._lost(slot, conn, str(exc))
            except RemoteError as exc:
                self._lost(slot, conn, f"identify failed: {exc.message}")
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
        for slot in self._slots.values():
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
        if checker is not None and checker is not threading.current_thread():
            checker.join(5.0)

    def __enter__(self) -> "Instruments":
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    # telling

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
            if self._on_change is not None:
                try:
                    self._on_change(status)
                except Exception:
                    pass

    def _noticed(self, name: str, method: str, params: dict) -> None:
        if self._on_notice is not None:
            try:
                self._on_notice(name, method, params)
            except Exception:
                pass

    def _logged(self, name: str, line: str) -> None:
        if self._on_log is not None:
            try:
                self._on_log(name, line)
            except Exception:
                pass
