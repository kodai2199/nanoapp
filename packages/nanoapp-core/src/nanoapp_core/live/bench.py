"""The live bench: what a window shows and does while a project is open.

`LiveBench` owns the instruments of this PC and the channels and limits of the project,
and everything live: connecting, readings, voltage set by hand, outputs to zero. Every
public method is thread-safe and answers at once: slow work (connecting, a call to an
instrument, a walk) happens on the bench's own threads, one per instrument. The owner
reads `view()`, an immutable picture of the whole bench, and is told by `on_change`
which parts of it changed.

The live part uses the drivers' own run messages: each connected instrument with a
bound role gets a "bench run" (`run.begin`, then `call`, `safe`, `run.end`). If the
process that owns the bench dies, each driver brings its channels to zero by itself
when its input closes (the SDK does that), so nothing here has to survive for it.

Two rules shape the code. Between two `set_voltage` calls on one channel at least
`step_delay` passes on the clock, whatever wakes the thread: the next step is due at a
time, and a wake-up may change where a walk goes, never how soon the next step is sent.
And the bench remembers the last voltage it set on each role: a channel that is not at
zero is never detached (disconnect, remove, new address, other channel, cleared limit,
pause) until it has been brought to zero.
"""

import threading
import time

from nanoapp_core.errors import BenchRefused
from nanoapp_core.instruments import Instruments
from nanoapp_core.live.channels import _Binding
from nanoapp_core.live.instruments import _Instrumenting
from nanoapp_core.live.loans import _Lending
from nanoapp_core.live.model import _Model
from nanoapp_core.live.view import _Viewing
from nanoapp_core.live.views import NotSafe
from nanoapp_core.live.walk import _Walking
from nanoapp_core.live.zero import _Zeroing

_AGENT_JOIN = 3.0  # `close` waits this long for the instrument threads before it cuts


class LiveBench(
    _Viewing, _Walking, _Zeroing, _Lending, _Instrumenting, _Binding, _Model
):
    """The bench of one open project: this PC's instruments, the project's roles, and everything live.

    Open it, call its actions from any thread, read `view()`, then `close()`; see the module
    docstring. An action is refused with `BenchRefused` or returns without waiting for the
    instruments: connecting, searching, setting outputs and zeroing go on in threads. What can
    block is short: the bench's lock (held only to change state, never across a call out to
    an instrument), and, in the actions that edit a settings file (`add_instrument`,
    `rename_instrument`, `set_address`, `remove_instrument`, `bind`, `set_limit`), the write
    of that file (milliseconds, longer on a slow disk). `open()` reads the two files before it
    returns. `close()` waits up to its `timeout`.

    Lock order: the model's `_lock` first, then an agent's `plock`, never the reverse. A
    section that holds a `plock` takes no `_lock`, directly or through a helper
    (`_kind_for`, `_zero_of`, `_kept_for`, `_set_out`, `_clear_kept`, ...): what it needs
    is computed before the `plock` is taken, or read from the agent, which its own thread owns."""

    @property
    def instruments(self) -> Instruments:
        """The instruments, for the run screen: it runs on the same connections."""
        return self._instruments

    def pids(self) -> list[int]:
        """The process ids of the driver workers running (for diagnostics and tests)."""
        return self._instruments.pids() if self._instruments is not None else []

    def close(self, timeout: float = 60.0) -> tuple[NotSafe, ...]:
        """Bring every output to zero, end the bench runs, disconnect, end the workers.

        Returns what could not be made safe, within about `timeout` seconds. May be
        called twice, from any thread (also from `on_change`), also during `open()`.
        `()` is only ever returned when everything is at zero. A call that finds another
        closing still running when its own `timeout` is up (or that is made from
        `on_change` while it runs) answers one `NotSafe` with the reason
        "close-still-running". If the closing itself raised an `Exception`, that error is
        raised again by every later call. A `KeyboardInterrupt` or `SystemExit` in the
        closing propagates once, to the caller it hit; later calls answer one `NotSafe`
        with the reason "close-failed" (it is not known that the outputs are at zero).
        After it returns nothing runs and `on_change` is never called again.
        """
        deadline = time.monotonic() + timeout
        with self._lock:
            if self._result is not None:
                return self._answer()
            if self._loan is not None and not self._closing:
                raise BenchRefused("in-run")  # the caller ends the run first
            waiter = self._closing
            self._closing = True
        if waiter:
            if threading.current_thread() is not self._notifier:
                self._closed_event.wait(max(0.0, deadline - time.monotonic()))
            if self._result is not None:
                return self._answer()
            return (NotSafe("", "", "close-still-running"),)
        report: list[NotSafe] = []
        try:
            report = self._shutdown(deadline)
        except Exception as error:
            self._close_error = error
            raise
        except BaseException:
            report = [
                NotSafe("", "", "close-failed")
            ]  # Ctrl+C is not the close's result
            raise
        finally:
            self._result = tuple(report)
            self._closed = True
            self._closed_event.set()
        return self._result

    def _answer(self) -> tuple[NotSafe, ...]:
        if self._close_error is not None:
            raise self._close_error
        assert self._result is not None
        return self._result

    def _left(self, deadline: float, least: float = 0.0) -> float:
        return max(least, deadline - time.monotonic())

    def _shutdown(self, deadline: float) -> list[NotSafe]:
        if not self._opened:
            return []
        self._open_done.wait(self._left(deadline))
        if self._instruments is None:
            return []
        with self._lock:
            self._paused = False
            self._pause_event = None
            self._accepted.clear()  # an acceptance ends with the bench
            self._warned.clear()
            current = self._search
        searching: list[threading.Thread] = []
        if current is not None:
            current.cancel()
            # cancelled, its threads end by themselves: they are waited for below
            searching = current.threads()
        agents = list(self._agents.values())
        for agent in agents:
            agent.want = False
        with self._lock:
            running = self._zero_state == "running"
        if not running:
            self._start_zero()
        self._zero_event.wait(self._left(deadline))
        with self._lock:
            report = self._not_safe()
            seen = {entry.role for entry in report}
            for name in sorted(self._zero_open):
                for role in self._roles_on(name):
                    if role not in seen:
                        text = self._target(role).text
                        report.append(
                            NotSafe(
                                role,
                                text,
                                "did not finish in time",
                                self._out.get(role),
                                self._unit_of(role),
                            )
                        )
        for agent in agents:
            agent.stop = True
            agent.wake.set()
        until = time.monotonic() + min(_AGENT_JOIN, self._left(deadline, 0.5))
        for agent in agents:
            if agent.thread is not None:
                agent.thread.join(max(0.0, until - time.monotonic()))
        self._instruments.close()  # also cuts a call that never answers
        with self._lock:
            threads = list(self._threads)
        for agent in agents:
            if agent.thread is not None:
                threads.append(agent.thread)
        threads += searching
        until = time.monotonic() + self._left(deadline, 1.0)
        for thread in threads:
            if thread is not threading.current_thread():
                thread.join(max(0.0, until - time.monotonic()))
        self._silent = True
        self._notify_wake.set()
        if self._notify_lock.acquire(timeout=1.0):  # a call in progress ends first
            self._notify_lock.release()
        notifier = self._notifier
        if notifier is not None and notifier is not threading.current_thread():
            notifier.join(1.0)
        return report
