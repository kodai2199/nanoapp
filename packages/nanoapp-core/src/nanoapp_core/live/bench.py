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
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

from nanoapp_core.instruments import Instruments
from nanoapp_core.live.channels import Channels
from nanoapp_core.live.connections import Connections
from nanoapp_core.live.life import Lifecycle
from nanoapp_core.live.loans import Loans
from nanoapp_core.live.notify import Notifier
from nanoapp_core.live.view import Viewing
from nanoapp_core.live.views import BenchView, NotSafe
from nanoapp_core.live.walk import Walks
from nanoapp_core.live.zero import Zeroing
from nanoapp_core.plugins import Plugin
from nanoapp_core.problems import Problem

_AGENT_JOIN = 3.0  # `close` waits this long for the instrument threads before it cuts


class LiveBench:
    """The bench of one open project: this PC's instruments, the project's roles, and everything live.

    Open it, call its actions from any thread, read `view()`, then `close()`; see the module
    docstring. An action is refused with `BenchRefused` or returns without waiting for the
    instruments: connecting, searching, setting outputs and zeroing go on in threads. What can
    block is short: the bench's lock (held only to change state, never across a call out to
    an instrument), and, in the actions that edit a settings file (`add_instrument`,
    `rename_instrument`, `set_address`, `remove_instrument`, `bind`, `set_limit`), the write
    of that file (milliseconds, longer on a slow disk). `open()` reads the two files before it
    returns. `close()` waits up to its `timeout`.

    Actions are the parts' methods, called on the part that owns them: `channels` (roles, limits,
    kept), `connections` (instruments), `loans` (lend, pause), `walks` (set, stop), `zeroing`.

    Lock order: the one `RLock` every part shares (never held across a call out of the
    bench), then an agent's `plock` inside it, never the reverse; the `Notifier`'s
    `_call_lock` is taken with no other lock held.
    """

    def __init__(
        self,
        *,
        instruments_path: Path,
        bench_path: Path,
        plugins: Sequence[Plugin],
        simulated: bool,
        on_change: Callable[[frozenset[str]], None],
        seed: Sequence[Path] = (),
        read_every: float = 1.0,
        warning_seconds: float = 10.0,
        clock: Callable[[], float] = time.monotonic,
        env: Mapping[str, object] | None = None,
        wait: Callable[[threading.Event, float], bool] | None = None,
    ):
        """`wait(event, seconds)` is every pause of the bench's threads (the tick between
        two readings, the delay between two steps of a walk): it returns True when the
        event was set. `clock` times the steps and the 10-second rule. Tests inject
        their own; real time is the default."""

        self._lock = (
            threading.RLock()
        )  # shared by the parts; never held across a call out

        self._notify = Notifier(self._lock, on_change=on_change)
        self._life = Lifecycle(self._lock)
        self.channels = Channels(
            self._lock,
            bench_path=bench_path,
            seed=seed,
            warning_seconds=warning_seconds,
        )
        self.zeroing = Zeroing(self._lock)
        self.loans = Loans(self._lock)
        self.connections = Connections(
            self._lock,
            env=env,
            instruments_path=instruments_path,
            plugins=plugins,
            simulated=simulated,
        )
        self.walks = Walks(self._lock, read_every=read_every, clock=clock, wait=wait)
        self._viewing = Viewing(self._lock)
        self._wire_parts()

    def open(self) -> None:
        """Load the two files (a damaged one is kept as `.damaged`), seed the project's,
        and connect what the project uses. Returns at once; connecting goes on behind."""
        self._life.begin_open()
        try:
            self._open()
        finally:
            self._life.open_done.set()

    def _open(self) -> None:
        self.connections.load()
        self.channels.load()
        self.channels.read_roles()
        shown = self.connections.open()
        self._notify.start()
        for name in shown:
            self.walks.start_agent(name)
        for name in self.channels.used_instruments():
            self.connections.want_connected(self.walks.agents[name])
        self._notify.mark("instruments", "roles", "ready", "problems")

    def view(self) -> BenchView:
        """An immutable picture of the whole bench; cheap, from any thread."""
        return self._viewing.view()

    def _wire_parts(self) -> None:
        """Tell each part which others it calls."""
        self.channels.wire(
            connections=self.connections,
            life=self._life,
            loans=self.loans,
            notify=self._notify,
            viewing=self._viewing,
            walks=self.walks,
            zeroing=self.zeroing,
        )
        self.zeroing.wire(
            channels=self.channels,
            connections=self.connections,
            life=self._life,
            loans=self.loans,
            notify=self._notify,
            walks=self.walks,
        )
        self.loans.wire(
            channels=self.channels,
            connections=self.connections,
            life=self._life,
            notify=self._notify,
            viewing=self._viewing,
            walks=self.walks,
            zeroing=self.zeroing,
        )
        self.connections.wire(
            channels=self.channels,
            life=self._life,
            loans=self.loans,
            notify=self._notify,
            walks=self.walks,
            zeroing=self.zeroing,
        )
        self.walks.wire(
            channels=self.channels,
            connections=self.connections,
            life=self._life,
            loans=self.loans,
            notify=self._notify,
            viewing=self._viewing,
            zeroing=self.zeroing,
        )
        self._viewing.wire(
            channels=self.channels,
            connections=self.connections,
            loans=self.loans,
            notify=self._notify,
            walks=self.walks,
            zeroing=self.zeroing,
        )

    @property
    def instruments(self) -> Instruments:
        """The instruments, for the run screen: it runs on the same connections."""
        return self.connections.instruments

    def pids(self) -> list[int]:
        """The process ids of the driver workers running (for diagnostics and tests)."""
        return (
            self.connections.instruments.pids()
            if self.connections.instruments is not None
            else []
        )

    def close(self, timeout: float = 60.0) -> tuple[NotSafe, ...]:
        """Bring every output to zero, end the bench runs, disconnect, end the workers.

        Returns what could not be made safe, within about `timeout` seconds. May be
        called twice, from any thread (also from `on_change`), also during `open()`.
        `()` is only ever returned when everything is at zero. A call that finds another
        closing still running when its own `timeout` is up (or that is made from
        `on_change` while it runs) answers one `NotSafe` with the reason
        `close-still-running`. If the closing itself raised an `Exception`, that error is
        raised again by every later call. A `KeyboardInterrupt` or `SystemExit` in the
        closing propagates once, to the caller it hit; later calls answer one `NotSafe`
        with the reason `close-failed` (it is not known that the outputs are at zero).
        After it returns nothing runs and `on_change` is never called again.
        """
        deadline = time.monotonic() + timeout
        with self._lock:
            state = self._life.claim_close(in_run=self.loans.loan is not None)
        if state == "done":
            return self._life.answer()
        if state == "waiting":
            if not self._notify.on_thread():
                self._life.closed_event.wait(max(0.0, deadline - time.monotonic()))
            if self._life.answered:
                return self._life.answer()
            return (NotSafe("", "", Problem("close-still-running")),)
        report: list[NotSafe] = []
        error: Exception | None = None
        try:
            report = self._shutdown(deadline)
        except Exception as caught:
            error = caught
            raise
        except BaseException:
            report = [
                NotSafe("", "", Problem("close-failed"))
            ]  # Ctrl+C is not the close's result
            raise
        finally:
            self._life.finish(tuple(report), error)
        return tuple(report)

    def _left(self, deadline: float, least: float = 0.0) -> float:
        return max(least, deadline - time.monotonic())

    def _shutdown(self, deadline: float) -> list[NotSafe]:
        if not self._life.opened:
            return []
        self._life.open_done.wait(self._left(deadline))
        if self.connections.instruments is None:
            return []
        with self._lock:
            self.loans.clear_pause()
            self.channels.end_notices()
        searching = self.connections.end_search()
        agents = self.walks.stand_down()
        with self._lock:
            running = self.zeroing.running
        if not running:
            self.zeroing.start()
        self.zeroing.idle.wait(self._left(deadline))
        with self._lock:
            report = self.zeroing.not_safe()
            seen = {entry.role for entry in report}
            for name in self.zeroing.pending():
                for role in self.channels.roles_on(name):
                    if role not in seen:
                        text = self.channels.target(role).text
                        report.append(
                            NotSafe(
                                role,
                                text,
                                Problem("zero-late"),
                                self.channels.out_of(role),
                                self.zeroing.unit_of(role),
                            )
                        )
        self.walks.end_agents(agents, min(_AGENT_JOIN, self._left(deadline, 0.5)))
        self.connections.instruments.close()  # also cuts a call that never answers
        until = time.monotonic() + self._left(deadline, 1.0)
        for service in self.walks.all_threads(agents):
            service.join(max(0.0, until - time.monotonic()))
        for thread in searching:
            if thread is not threading.current_thread():
                thread.join(max(0.0, until - time.monotonic()))
        self._notify.stop()
        return report
