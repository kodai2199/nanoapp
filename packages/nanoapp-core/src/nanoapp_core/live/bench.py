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
from collections.abc import Callable, Iterable, Mapping, Sequence
from pathlib import Path

from nanoapp_core.instruments import Instruments
from nanoapp_core.live.channels import Channels
from nanoapp_core.live.connections import Connections
from nanoapp_core.live.levels import Levels
from nanoapp_core.live.life import Lifecycle
from nanoapp_core.live.loans import Loans
from nanoapp_core.live.notify import Notifier
from nanoapp_core.live.registry import Registry
from nanoapp_core.live.view import Viewing
from nanoapp_core.live.views import BenchView, KeptChannel, Loan, NotSafe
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

    Locks, and the order to take them in. The bench has one `RLock`, `_lock`, made here
    and handed to every part (`Notifier`, `Lifecycle`, `Registry`, `Levels`, `Channels`,
    `Zeroing`, `Loans`, `Connections`, `Walks`, `Viewing`): each part keeps its own
    state, and a section that changes the state of several parts at once runs under that
    one lock. It is never held across a call out to an instrument, a plugin, a file
    read or the owner's `on_change`. Two more locks sit below it. An agent's `plock`
    belongs to its `_Agent` in `Walks` (the walks and flags other threads set); `Channels`
    and `Viewing` take it as well, always inside `_lock`. The `Notifier`'s `_call_lock`
    keeps two `on_change` calls apart and is taken with no other lock held. Order:
    `_lock` first, then an agent's `plock`, never the reverse. A section that holds a
    `plock` takes no `_lock` it does not already hold, directly or through a helper
    (`Channels.kind_for`, `Channels.zero_of`, `Levels.kept_for`, `Levels.set_out`,
    `Levels.clear_kept`, ...): what it needs is computed before the `plock` is taken, or
    read from the agent, which its own thread owns. (`Walks.stop` reads `zero_of` under a
    `plock` only inside its caller's `_lock`, which the RLock re-enters.) Only `Walks`
    writes an agent record: the other parts call its methods (`request_zero`,
    `wish_connected`, ...), which take the `plock` where the section had it."""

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
        self._registry = Registry(
            self._lock,
            instruments_path=instruments_path,
            plugins=plugins,
            simulated=simulated,
        )
        self._levels = Levels(self._lock, warning_seconds=warning_seconds)
        self._channels = Channels(self._lock, bench_path=bench_path, seed=seed)
        self._zeroing = Zeroing(self._lock)
        self._loans = Loans(self._lock)
        self._connections = Connections(self._lock, env=env)
        self._walks = Walks(self._lock, read_every=read_every, clock=clock, wait=wait)
        self._viewing = Viewing(self._lock)
        self._wire_parts()

    def open(self) -> None:
        """Load the two files (a damaged one is kept as `.damaged`), seed the project's,
        and connect what the project uses. Returns at once; connecting goes on behind."""
        self._life.begin_open()
        try:
            self._open()
        finally:
            self._life.end_open()

    def _open(self) -> None:
        self._registry.load()
        self._channels.load()
        self._channels.read_roles()
        shown = self._connections.open()
        self._notify.start()
        for name in shown:
            self._walks.start_agent(name)
        for name in self._channels.used_instruments():
            self._connections.want_connected(self._walks.agents[name])
        self._notify.mark("instruments", "roles", "ready", "problems")

    def kept(self) -> list[KeptChannel]:
        """The channels a run left on that the bench has not taken back, for the quit
        question; a kind that only keeps is left out (it is always in that state)."""
        return self._levels.kept()

    def warn(self, role: str) -> None:
        """Start the countdown before working without limits is accepted."""
        return self._levels.warn(role)

    def accept(self, role: str) -> None:
        """Accept working without limits, once `warning_seconds` have passed since `warn`."""
        return self._levels.accept(role)

    def cancel_warning(self, role: str) -> None:
        """Drop the 10-second warning of a role that was asked to work without limits."""
        return self._levels.cancel_warning(role)

    def bind(self, role: str, channel: str | None) -> None:
        """Choose the channel a role plays, saved at once; None leaves the role unbound.

        Refused "busy" while the role walks, and "output-not-zero" while its channel is
        away from zero. A list role's channels are changed with `add_channel`,
        `remove_channel` and `move_channel`: refused "not-found" here.
        """
        return self._channels.bind(role, channel)

    def add_channel(self, role: str, channel: str) -> None:
        """Append `channel` ("instrument:channel") to a list role, saved at once.

        Refused "not-found" for a role that is no list, "unknown-channel" and
        "wrong-kind" as `bind`, "taken" when another role has the channel, "in-run" on
        loan, "busy" while the list walks or zeroing goes on."""
        return self._channels.add_channel(role, channel)

    def remove_channel(self, role: str, index: int) -> None:
        """Remove channel number `index` of a list role, saved at once; the later ones
        move up and keep their limits, outputs and kept channels.

        Refused "not-found" for a role that is no list or a number it has no channel at,
        "output-not-zero" while that channel is away from zero, "kept" while a run left
        it kept, "in-run" and "busy" as `add_channel`."""
        return self._channels.remove_channel(role, index)

    def move_channel(self, role: str, source: int, target: int) -> None:
        """Move channel number `source` of a list role to place `target`, saved at once;
        its limits, output and kept channel go with it.

        Refused "not-found" for a role that is no list or a number it has no channel at,
        "in-run" and "busy" as `add_channel`."""
        return self._channels.move_channel(role, source, target)

    def set_limit(self, role: str, limit: str, text: str | None) -> None:
        """Set one limit of a role from what a user typed; None or "" clears it.

        Refused "busy" while the role walks or a zero goes on; "output-not-zero" to
        clear a limit while the channel is away from zero; "below-output" for a
        maximum voltage under the voltage the channel is at.
        """
        return self._channels.set_limit(role, limit, text)

    def zero(self) -> None:
        """Stop every walk and bring every bound, connected channel to zero."""
        return self._zeroing.zero()

    def pause_live(self) -> threading.Event:
        """End the bench runs and stop the readings, the instruments left connected.

        Refused "busy" while a walk or a zero goes on, "output-not-zero" while a
        channel the bench set is not at zero, and "in-run" while the instruments are on
        loan. The event is set once no bench run is open or being begun.
        """
        return self._loans.pause_live()

    def resume_live(self) -> None:
        """Begin the bench runs again and go on with the readings; refused "in-run"
        while the instruments are on loan (`Loan.give_back` ends that)."""
        return self._loans.resume_live()

    def lend(self, roles: Iterable[str], *, timeout: float = 10.0) -> Loan:
        """Hand the connected instruments of `roles` to a run, and stop using them.

        The bench's runs end, its readings stop and nothing of it begins again until
        `Loan.give_back` (or `reclaim`); the workers stay connected, so the run never
        connects. The gap a plain pause had (an agent already past its look at the pause
        beginning a run after it was declared) is closed in `_rebind`. Refused: "closed",
        "lent" (a loan is out), "not-bound" (a role), "not-connected" (its instrument),
        "busy" and "output-not-zero" (as `pause_live`; "busy" "paused" while paused),
        "busy" with the instrument when a connect, disconnect or replace of a lent
        instrument is wanted or under way (the check and the loan are one step under the
        lock, so none can be queued between), and "timeout" when the bench's runs did not
        end within `timeout` seconds (the bench then goes on as if nothing had happened).
        Anything else that goes wrong after the loan is declared (an interrupt in the
        wait included) undoes it before it propagates: a loan is never left abandoned.

        From the declare to the end of the loan the bench marks the lent instruments as lent in
        `Instruments` (no idle check talks to a lent driver) and releases them once.
        While lent, the actions that touch a lent instrument or role are refused
        "in-run", `search` too (a scan may disturb a bus a run measures on). The whole
        bench is quiet: the readings of the instruments not lent stay stopped too. The
        run's readings (`run.readings` notices of runs that are not the bench's own)
        fill the same `RoleView` fields.

        `Runner._recover` reconnecting a lost borrowed instrument to bring it safe stays
        as it is: it is the safe path, the one place a run connects, and the bench's
        agents stay paused while it does.
        """
        return self._loans.lend(roles, timeout=timeout)

    def reclaim(self, reason: str = "") -> bool:
        """Take the loan back without its borrower; False when nothing is lent or the loan
        had already ended (a `give_back` won the race and recorded the ending, not this call).

        For a borrower that never returns. The caller must first have ended the
        borrower's run or killed its experiment worker: the bench starts reading and
        setting again at once. Every lent role is recorded not safe ("was in a run that
        did not end", with `reason` and the last value the readings gave, if any), the
        bench resumes, the loan's later `give_back` does nothing. `close()` then works as
        it does with any not-safe output."""
        return self._loans.reclaim(reason)

    def add_instrument(self, name: str, driver: str, address: str) -> None:
        """Add an instrument (name, driver, address) to this PC's file and to the bench."""
        return self._connections.add_instrument(name, driver, address)

    def rename_instrument(self, name: str, new: str) -> None:
        """Rename an instrument; the roles bound to it follow, and the old name stays an alias."""
        return self._connections.rename_instrument(name, new)

    def set_address(self, name: str, address: str) -> None:
        """Give an instrument another address, saved at once; refused while a role on it is away from zero."""
        return self._connections.set_address(name, address)

    def remove_instrument(self, name: str) -> None:
        """Take an instrument off this PC's file; refused while a role on it is away from zero."""
        return self._connections.remove_instrument(name)

    def connect(self, name: str | None = None) -> None:
        """Connect one instrument, or every one in use; returns at once."""
        return self._connections.connect(name)

    def disconnect(self, name: str | None = None) -> None:
        """Disconnect one instrument, or every one; returns at once.

        Refused "output-not-zero" while a channel of it is away from zero: bring the
        outputs to zero first.
        """
        return self._connections.disconnect(name)

    def search(self) -> None:
        """Ask every installed driver which instruments it can find; results come to
        the view. Refused "in-run" while instruments are on loan: a driver's `discover()`
        may scan a bus a run is measuring on (`cancel_search` stays allowed)."""
        return self._connections.search()

    def cancel_search(self) -> None:
        """End a running search for instruments; nothing happens when none runs."""
        return self._connections.cancel_search()

    def set(self, role: str, text: str) -> None:
        """Walk the role's channel to a voltage, under its limits; returns at once."""
        return self._walks.set(role, text)

    def stop(self, role: str) -> None:
        """Bring the channel back to zero: a walk ends and walks back; a channel the
        bench left away from zero is walked there; otherwise nothing is done."""
        return self._walks.stop(role)

    def view(self) -> BenchView:
        """An immutable picture of the whole bench; cheap, from any thread."""
        return self._viewing.view()

    def _wire_parts(self) -> None:
        """Tell each part which others it calls."""
        self._levels.wire(
            channels=self._channels,
            life=self._life,
            loans=self._loans,
            notify=self._notify,
            viewing=self._viewing,
            walks=self._walks,
            zeroing=self._zeroing,
        )
        self._channels.wire(
            connections=self._connections,
            levels=self._levels,
            life=self._life,
            loans=self._loans,
            notify=self._notify,
            registry=self._registry,
            viewing=self._viewing,
            walks=self._walks,
            zeroing=self._zeroing,
        )
        self._zeroing.wire(
            channels=self._channels,
            connections=self._connections,
            levels=self._levels,
            life=self._life,
            loans=self._loans,
            notify=self._notify,
            registry=self._registry,
            walks=self._walks,
        )
        self._loans.wire(
            channels=self._channels,
            connections=self._connections,
            levels=self._levels,
            life=self._life,
            notify=self._notify,
            registry=self._registry,
            viewing=self._viewing,
            walks=self._walks,
            zeroing=self._zeroing,
        )
        self._connections.wire(
            channels=self._channels,
            levels=self._levels,
            life=self._life,
            loans=self._loans,
            notify=self._notify,
            registry=self._registry,
            walks=self._walks,
            zeroing=self._zeroing,
        )
        self._walks.wire(
            channels=self._channels,
            connections=self._connections,
            levels=self._levels,
            life=self._life,
            loans=self._loans,
            notify=self._notify,
            viewing=self._viewing,
            zeroing=self._zeroing,
        )
        self._viewing.wire(
            channels=self._channels,
            connections=self._connections,
            levels=self._levels,
            loans=self._loans,
            notify=self._notify,
            registry=self._registry,
            walks=self._walks,
            zeroing=self._zeroing,
        )

    @property
    def instruments(self) -> Instruments:
        """The instruments, for the run screen: it runs on the same connections."""
        return self._connections.instruments

    def pids(self) -> list[int]:
        """The process ids of the driver workers running (for diagnostics and tests)."""
        return (
            self._connections.instruments.pids()
            if self._connections.instruments is not None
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
            state = self._life.claim_close(in_run=self._loans.loan is not None)
        if state == "done":
            return self._life.answer()
        if state == "waiting":
            if not self._notify.on_thread():
                self._life.wait_closed(max(0.0, deadline - time.monotonic()))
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
        self._life.wait_open(self._left(deadline))
        if self._connections.instruments is None:
            return []
        with self._lock:
            self._loans.clear_pause()
            self._levels.end_notices()
        searching = self._connections.end_search()
        agents = self._walks.stand_down()
        with self._lock:
            running = self._zeroing.running
        if not running:
            self._zeroing.start()
        self._zeroing.wait(self._left(deadline))
        with self._lock:
            report = self._zeroing.not_safe()
            seen = {entry.role for entry in report}
            for name in self._zeroing.pending():
                for role in self._channels.roles_on(name):
                    if role not in seen:
                        text = self._channels.target(role).text
                        report.append(
                            NotSafe(
                                role,
                                text,
                                Problem("zero-late"),
                                self._levels.out_of(role),
                                self._zeroing.unit_of(role),
                            )
                        )
        self._walks.end_agents(agents, min(_AGENT_JOIN, self._left(deadline, 0.5)))
        self._connections.instruments.close()  # also cuts a call that never answers
        until = time.monotonic() + self._left(deadline, 1.0)
        for service in self._walks.all_threads(agents):
            service.join(max(0.0, until - time.monotonic()))
        for thread in searching:
            if thread is not threading.current_thread():
                thread.join(max(0.0, until - time.monotonic()))
        self._notify.stop()
        return report
