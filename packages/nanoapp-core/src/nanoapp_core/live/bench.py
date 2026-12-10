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

from nanoapp_core.instruments import Instruments
from nanoapp_core.live.instruments import _Instrumenting
from nanoapp_core.live.loans import _Lending
from nanoapp_core.live.model import _Model
from nanoapp_core.live.view import _Viewing
from nanoapp_core.live.views import KeptChannel, NotSafe
from nanoapp_core.live.walk import _Walking

_AGENT_JOIN = 3.0  # `close` waits this long for the instrument threads before it cuts


class LiveBench(_Viewing, _Walking, _Lending, _Instrumenting, _Model):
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
        move up and keep their limits, outputs and holds.

        Refused "not-found" for a role that is no list or a number it has no channel at,
        "output-not-zero" while that channel is away from zero, "kept" while a run left
        it kept, "in-run" and "busy" as `add_channel`."""
        return self._channels.remove_channel(role, index)

    def move_channel(self, role: str, source: int, target: int) -> None:
        """Move channel number `source` of a list role to place `target`, saved at once;
        its limits, output and hold go with it.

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

    def _wire_parts(self) -> None:
        """Tell each part which others it calls."""
        self._levels.wire(
            bench=self,
            channels=self._channels,
            life=self._life,
            notify=self._notify,
            zeroing=self._zeroing,
        )
        self._channels.wire(
            bench=self,
            levels=self._levels,
            life=self._life,
            notify=self._notify,
            registry=self._registry,
            zeroing=self._zeroing,
        )
        self._zeroing.wire(
            bench=self,
            channels=self._channels,
            levels=self._levels,
            life=self._life,
            notify=self._notify,
            registry=self._registry,
        )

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
            state = self._life.claim_close(in_run=self._loan is not None)
        if state == "done":
            return self._life.answer()
        if state == "waiting":
            if not self._notify.on_thread():
                self._life.wait_closed(max(0.0, deadline - time.monotonic()))
            if self._life.answered:
                return self._life.answer()
            return (NotSafe("", "", "close-still-running"),)
        report: list[NotSafe] = []
        error: Exception | None = None
        try:
            report = self._shutdown(deadline)
        except Exception as caught:
            error = caught
            raise
        except BaseException:
            report = [
                NotSafe("", "", "close-failed")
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
        if self._instruments is None:
            return []
        with self._lock:
            self._paused = False
            self._pause_event = None
            self._levels.end_notices()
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
                                "did not finish in time",
                                self._levels.out_of(role),
                                self._zeroing.unit_of(role),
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
        self._notify.stop()
        return report
