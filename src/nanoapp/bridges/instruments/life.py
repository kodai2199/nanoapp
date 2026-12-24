"""The instruments' life: opening, zeroing and closing the live instruments, and the way out that waits.

One `Life` owns the live instruments, the job that is running, the way out kept as a pending change and
the stuck outputs. What it shows goes out through `Ports` (the bridge's states, signals and
launches). The other parts read it (`live`, `phase`, `stuck`, `accepts`, `seen`) and never write it.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from nanoapp_core.live.views import InstrumentsView
from nanoapp_core.problems import Problem
from PySide6.QtCore import QObject, QTimer

from nanoapp.bridges._hub import RunHub
from nanoapp.bridges.authors import Authors
from nanoapp.bridges.base import refuse, said
from nanoapp.bridges.instruments.jobs import (
    _end_workers,
    _Task,
    close_work,
    open_work,
    zero_work,
)
from nanoapp.bridges.instruments.problems import Problems
from nanoapp.bridges.instruments.relay import _nothing
from nanoapp.bridges.instruments.readiness import (
    _back,
    _connected_entries,
    _leave_said,
    _failed_entry,
    _not_safe,
)
from nanoapp.bridges.context import AppContext, log
from nanoapp.bridges.shell import Reopen, Shell

CLOSE_WAIT = 90.0  # how long a close, or quitting, waits for a job of this bridge (the core's own bound is 60)


@dataclass(frozen=True)
class Ports:
    """What `Life` asks of the bridge, given at construction."""

    launch: Callable[..., None]  # run off the GUI thread (`Bridge.launch`)
    drop_launches: Callable[..., None]
    join_launches: Callable[[float], list[str]]
    release_launches: Callable[[], None]
    show: Callable[..., None]  # `Bridge.assign`: opening, closing, active
    refused: Callable[
        [str, dict[str, Any]], None
    ]  # `Bridge.refused`: the action, the problem said
    left: Callable[[], None]
    leave_stuck: Callable[[], None]
    stuck_shown: Callable[[list[dict[str, Any]]], None]  # `notSafe` and `stuck` to show
    refresh: Callable[[], None]  # show the live instruments again
    reset: Callable[[], None]  # nothing is shown any more
    view: Callable[[], InstrumentsView | None]  # the view last shown
    learn: Callable[[set[str]], None]  # names in this PC's instruments file
    notify: Callable[[int], None]  # what the core's threads call: the notifier's


_CUT = Ports(
    launch=_nothing,
    drop_launches=_nothing,
    join_launches=_nothing,
    release_launches=_nothing,
    show=_nothing,
    refused=_nothing,
    left=_nothing,
    leave_stuck=_nothing,
    stuck_shown=_nothing,
    refresh=_nothing,
    reset=_nothing,
    view=_nothing,
    learn=_nothing,
    notify=_nothing,
)  # what `Life` holds once the bridge is released: no callback into it


class Life:
    """The live instruments and the ways in and out of it (see the module's note)."""

    def __init__(
        self,
        context: AppContext,
        shell: Shell,
        hub: RunHub,
        problems: Problems,
        ports: Ports,
        parent: QObject,
        authors: Authors | None = None,
    ) -> None:
        self._authors = authors
        self._context = context
        self._shell = shell
        self._hub = hub
        self._problems = problems
        self._ports = ports
        self._live: Any = None
        self._live_key: tuple | None = None
        self._live_gen = 0
        self._gen = 0
        self._task: _Task | None = None
        self._parked: tuple | None = None  # key whose open failed: not tried again
        self._pending: Callable[[], None] | None = None  # way out waiting for the close
        self._pending_hold = (
            False  # the pending change is one after which no instruments open
        )
        self._hold = (
            False  # no instruments open (the window is closing) until the project moves
        )
        self._can_force = (
            True  # "Leave anyway": False while the same project is to open again
        )
        self._phase = ""  # "zero" or "close" while the instruments are being left
        self._stuck: list[
            dict[str, Any]
        ] = []  # zero left these: the instruments stay open
        self._shut = False
        self._last_project = shell.project
        self._close_timer = QTimer(parent)
        self._close_timer.setSingleShot(True)
        self._close_timer.timeout.connect(self._close_timed_out)

    @property
    def live(self) -> Any:
        """The live instruments, or None."""
        return self._live

    @property
    def task(self) -> _Task | None:
        """The job that runs (open, zero or close), or None."""
        return self._task

    @property
    def phase(self) -> str:
        """ "zero" or "close" while the instruments are being left, else ""."""
        return self._phase

    @property
    def stuck(self) -> list[dict[str, Any]]:
        """What the zero left unsafe (the instruments stay open)."""
        return self._stuck

    @property
    def closing(self) -> bool:
        """The instruments are being left (zeroed or closed)."""
        return bool(self._phase)

    @property
    def shut(self) -> bool:
        return self._shut

    def accepts(self, gen: int) -> bool:
        """Whether `gen` is the generation of the instruments that is live."""
        return self._live is not None and gen == self._live_gen

    def seen(self, view: InstrumentsView) -> None:
        """A view was read: the stuck instruments are still open, instruments may return."""
        self._stuck = [{**e, "back": _back(e["role"], view)} for e in self._stuck]

    def begin_shutdown(self) -> None:
        """The app is quitting: nothing is started from here on."""
        self._shut = True
        if self._task is not None:
            self._task.stop.set()

    def _desired(self) -> tuple | None:
        """The instruments wanted now: ``(user, project, simulated)``, or None for none."""
        user = self._shell.current_user()
        if user is None or not self._shell.project:
            return None
        return (
            user.folder.name,
            self._shell.project,
            bool(self._context.settings.simulated),
        )

    def project_moved(self) -> None:
        self._hold = False
        project, self._last_project = self._last_project, self._shell.project
        if project and project != self._last_project:
            self._ports.left()
        self.sync()

    def sync(self) -> None:
        """Bring the live instruments to what the Shell and the settings ask, one step at a time."""
        if self._shut or self._hold or self._task is not None or self._stuck:
            return
        want = self._desired()
        if self._live is not None:
            if want != self._live_key:  # a way out that did not ask the gate
                # only the simulated switch differs: the same project opens again
                same = want is not None and want[:2] == self._live_key[:2]
                self._set_can_force(not same)
                self._start_zero(self._live)
            return
        if self._parked is not None:
            if want == self._parked:
                return
            self._parked = None
            self._problems.clear_open()
        if want is not None:
            self._start_open(want)

    def _start(self, task: _Task, body: Callable[[_Task], Any]) -> None:
        """Run `body(task)` off the GUI thread; `_on_task` hears how it ended."""
        self._task = task

        def work() -> Any:
            try:
                outcome = body(task)
            except BaseException:  # told to `_on_task` by the kit
                task.end()
                raise
            if task.end() and task.kind == "open" and outcome is not None:
                # abandoned while it ran: nobody will take these instruments, so close it here
                try:
                    outcome.close()
                except Exception:  # a thread of no one's: say it and end
                    log.exception("An abandoned instruments did not close")
                return None
            return outcome

        self._ports.launch(
            task.kind,
            work,
            lambda outcome: self._on_task(task, outcome, None),
            lambda error: self._on_task(task, None, error),
        )

    def _forget(self, task: _Task) -> None:
        """Stop waiting for `task`: what it says is not heard."""
        self._task = None
        self._ports.drop_launches(task.kind)

    def _start_open(self, key: tuple) -> None:
        user = self._shell.current_user()
        assert user is not None
        self._gen += 1
        gen = self._gen
        task = _Task("open", key, gen)
        work = open_work(
            self._context,
            key,
            gen,
            self._ports.notify,
            self._hub.changing_names,
            self._authors,
        )
        self._ports.show(opening=True, openingProgress={})
        self._start(task, work)

    def _start_zero(self, live: Any) -> None:
        """First phase of leaving: every output to zero. The wait is a job; it asks the view."""

        task = _Task("zero")
        task.live = live
        work = zero_work(live)

        self._phase = "zero"
        self._ports.show(closing=True)
        self._start(task, work)
        self._close_timer.start(int(CLOSE_WAIT * 1000))

    def _start_close(self, live: Any) -> None:
        """Second phase: close the instruments (the core zeroes by itself and lets everything go)."""
        ended = self._hub.closing()  # a going run ends first, on the closing thread

        task = _Task("close")
        task.live = live
        close = close_work(live, ended)

        self._phase = "close"
        self._ports.show(closing=True)
        self._start(task, close)
        self._close_timer.start(int(CLOSE_WAIT * 1000))

    def _on_task(self, task: _Task, outcome: Any, error: BaseException | None) -> None:
        """The task ended on its thread: `outcome`, or the `error` it raised."""
        if self._shut:
            return
        self._task = None
        if task.kind == "open":
            self._opened(task, outcome, error)
            return
        self._close_timer.stop()
        if error is not None:
            log.error("Instruments %s failed: %s", task.kind, error, exc_info=error)
            facts = {"detail": f"{type(error).__name__}: {error}"}
            problem = (
                Problem("zero-failed", facts)
                if task.kind == "zero"
                else Problem("close-failed", facts)
            )
            entries = [_failed_entry(problem)]
        else:
            entries = _not_safe(outcome or (), self._ports.view())
        if task.kind == "zero":
            self._zero_ended(task.live, entries)
        else:
            self._close_ended(task.live, entries)

    def _close_timed_out(self) -> None:
        task = self._task
        if task is None or task.kind == "open" or not task.abandon():
            return
        self._forget(task)
        log.error("The instruments did not %s in %s seconds", task.kind, CLOSE_WAIT)
        if task.kind == "zero":
            late = Problem("zero-failed", {"detail": Problem("late")})
            self._zero_ended(task.live, [_failed_entry(late)])
        else:
            late = Problem("close-failed", {"detail": Problem("late")})
            self._close_ended(task.live, [_failed_entry(late)])

    def _open_failed(self, key: tuple, error: BaseException) -> None:
        log.error("Instruments not opened: %s", error, exc_info=error)
        self._parked = key
        text = str(error) or type(error).__name__
        self._problems.open_failed(text)
        self._ports.refused("open", said(Problem("internal", {"detail": text})))

    def _opened(self, task: _Task, outcome: Any, error: BaseException | None) -> None:
        self._ports.show(opening=False)
        self._ports.learn(task.names)
        if error is not None:
            assert task.key is not None
            self._open_failed(task.key, error)
            if self._pending is not None:
                self._run_pending()
            else:
                self.sync()
            return
        self._live = outcome
        self._live_key = task.key
        self._live_gen = task.gen
        self._hub.opened(self._live)
        self._ports.show(active=True)  # also while leaving: Stay goes back
        if self._pending is not None:  # asked to go while the open ended: leave at once
            self._start_zero(self._live)
            return
        self._ports.refresh()
        self.sync()

    def _close_ended(self, live: Any, entries: list[dict[str, Any]]) -> None:
        """The close is over: the instruments are gone, the pending change is made, and a close that
        left channels unsafe (or failed) is said once, afterwards."""
        reopens = isinstance(self._pending, Reopen)
        if reopens and entries and not any(e["role"] or e["channel"] for e in entries):
            # nothing is known and the fresh instruments will know less: name every channel
            entries = _connected_entries(self._ports.view()) or entries
        self._live = None
        self._live_key = None
        self._phase = ""
        self._ports.show(closing=False, active=False)
        self._ports.reset()
        if not entries:
            self._hub.closed()
        self._run_pending()
        if entries:
            self._ports.refused("leave", _leave_said(entries))

    def _zero_ended(self, live: Any, entries: list[dict[str, Any]]) -> None:
        """The zero is over: clean, the instruments are closed; otherwise it stays open and connected
        and the way out is stuck."""
        if not entries:
            if self._refused_for_runs(self._pending):  # queued during the zero
                self._stay()
            else:
                self._start_close(live)
            return
        self._phase = ""
        self._ports.show(closing=False)
        self._set_stuck(entries)
        self._ports.leave_stuck()
        self._ports.refresh()

    def _set_stuck(self, entries: list[dict[str, Any]]) -> None:
        self._stuck = entries
        self._ports.stuck_shown(entries)

    def _run_pending(self) -> None:
        """Nothing open any more: make the pending change (if any), then look again."""
        change, hold = self._pending, self._pending_hold
        self._keep(None)
        self._hold = hold
        if self._stuck:
            self._set_stuck([])
        if change is not None:
            try:
                change()
            except Exception as error:  # the way out already happened: the look at the instruments goes on
                self._problems.internal("change", error)
        self.sync()

    def request(self, change: Callable[[], None], hold: bool = False) -> bool:
        """The gate of the project. True: a set of instruments is there, `change` is kept (it replaces any
        other) and made when the instruments have been left (zeroed, then closed); False: nothing is
        open and the caller makes the change itself. Asked while stuck, it tries the zero
        again. `hold`: no instruments open after it (a closing window) until the project moves."""
        if self._shut:
            return False
        task = self._task
        if self._live is None and task is None:
            return False
        if (
            task is not None
            and task.kind == "close"
            and isinstance(change, Reopen)
            and self._pending is not None
            and not isinstance(self._pending, Reopen)
        ):
            return True  # a way out already closing stays the way out
        if self._refused_for_runs(change):
            if self._pending is None:
                self._hub.renew()  # an abandoned run control is closed for good
            return True  # said: the caller must not make the change either
        self._keep(change, hold)
        if task is not None:
            if task.kind == "open" and task.abandon():  # nothing set yet: go now
                self._forget(task)
                self._ports.show(opening=False)
                self._run_pending()
            return True  # a zero or close on its way, or the open's end will start it
        self._set_stuck([])
        self._start_zero(self._live)
        return True

    def _keep(self, change: Callable[[], None] | None, hold: bool = False) -> None:
        """Keep `change` as the way out that waits (None: none)."""
        self._pending, self._pending_hold = change, hold
        self._set_can_force(not isinstance(change, Reopen))

    def _set_can_force(self, on: bool) -> None:
        self._can_force = on
        self._ports.show(canLeaveAnyway=on)

    def _refused_for_runs(self, change: Callable[[], None] | None) -> bool:
        """`change` opens the instruments again while runs wait: said, and it is not made."""
        if not isinstance(change, Reopen) or not self.runs_waiting():
            return False
        self._ports.refused(change.action, said(Problem("runs-waiting")))
        return True

    def _stay(self) -> None:
        """Drop the way out and go back to the open instruments, as they were."""
        self._keep(None)
        self._phase = ""
        self._ports.show(closing=False)
        self._ports.refresh()
        self._hub.renew()  # an abandoned run control is closed for good

    def retry(self) -> bool:
        """Asked to leave while stuck (after `leaveStuck`): try the zero once more.
        False when not stuck: the way out is the Shell's to make."""
        if self._stuck and self._live is not None and self._task is None:
            self._set_stuck([])  # the same change stays pending
            self._start_zero(self._live)
            return True
        return False

    def leave_anyway(self) -> None:
        """While stuck, or while the outputs are on their way to zero: stop waiting, close the
        instruments (the core lets the instruments go; each driver makes its own last attempt at zero)
        and make the pending change. Without a way out on its way it does nothing, so a late
        second call cannot leave the project; nor when the same project is to open again."""
        if not self._can_force:
            return
        if self._stuck and self._live is not None and self._task is None:
            self._set_stuck([])
            self._start_close(self._live)
        elif (
            zero := self._zero_task()
        ) is not None:  # the zero is slow: stop waiting and close
            self._forget(zero)
            self._close_timer.stop()
            self._start_close(self._live)

    def _zero_task(self) -> _Task | None:
        """The zero the way out waits for, given up (the caller forgets it: its end is not
        heard, also when it ended this very moment); the core's zero itself goes on. None when
        no zero is being waited for."""
        task = self._task
        if self._live is None or task is None or task.kind != "zero":
            return None
        task.abandon()
        return task

    def cancel_leave(self) -> None:
        """While stuck, or while the outputs are on their way to zero: drop the pending change
        and go back to the open instruments, as it was (a zero in progress goes on there). Once the
        instruments are closing it is too late: nothing happens."""
        if self._stuck:
            self._set_stuck([])
            self._stay()
        elif (zero := self._zero_task()) is not None:
            self._forget(zero)
            self._close_timer.stop()
            self._stay()

    @property
    def pending(self) -> Callable[[], None] | None:
        """The way out that waits for the instruments to be left (None: none)."""
        return self._pending

    def _in_run(self) -> bool:
        """A run goes or the queue is on (the run bridge's gate asks about those)."""
        try:
            control, queue = self._hub.control, self._hub.queue
            if (
                self._hub.starting is not None
            ):  # its checks go: the control is not busy yet
                return True
            if control is not None and control.view().busy:
                return True
            return queue is not None and bool(queue.view().on)
        except Exception:
            # a core that cannot say is taken as busy: the reload waits (and is logged)
            log.exception("The run was not read for reloading")
            return True  # unknown: not now

    def runs_waiting(self) -> bool:
        """Runs wait in the queue, or are on their way into it or out of it: reopening the
        instruments would close it and lose them."""
        return self._hub.queue_has_work()

    def reopen_refusal(self) -> str:
        """Why the switch may not open the instruments again now, as a code ("" it may). A run
        that goes or a queue that is on refuses it as they refuse a reload: no sheet of a
        refresh ever stops a run or leaves one behind."""
        if self.runs_waiting():  # first: its refusal offers the queue
            return "runs-waiting"
        return "in-run" if self._in_run() else ""

    def reload(self) -> None:
        """Read the plugin folders again: the instruments are reopened through the usual gate
        (the question about kept outputs, then every output to zero). Nothing happens while a way out is waiting, the instruments close or a job
        (an open, say) is running: pressed twice, it reloads once.
        A run going or the queue on: refused `in-run`; runs waiting in a queue that is held
        or off: refused `runs-waiting`."""
        if (
            self._shut
            or self._phase
            or self._stuck
            or self._pending is not None
            or self._task is not None
        ):
            return
        if self._in_run():  # not a way out the run gate would ask about: refused
            refuse("in-run")
        if self.runs_waiting():
            refuse("runs-waiting")
        self._parked = None
        self._problems.clear_open()
        if not self._shell.gated(Reopen("reload")):
            self.sync()

    def shutdown(self) -> None:
        """Close the instruments and wait for it (after `begin_shutdown`); safe twice."""
        self._close_timer.stop()
        task, self._task = self._task, None
        live, self._live = self._live, None
        if task is not None:
            if self._ports.join_launches(CLOSE_WAIT) and task.abandon():
                log.error(
                    "A set of instruments job did not end in %s seconds", CLOSE_WAIT
                )
                if task.live is not None:
                    _end_workers(task.live)
                return
            if task.kind == "open" and task.opened:
                live = task.live
            elif task.kind == "close":
                live = None
        if live is not None:
            try:
                live.close()
            except Exception:  # the app is quitting: say it and let the rest go on
                log.exception("The instruments did not close")

    def release(self) -> None:
        """Cut what this part keeps to itself, after `shutdown()`: the job, the live instruments
        and the pending change."""
        self._shut = True
        self._close_timer.stop()
        self._task = None
        self._ports.release_launches()
        self._ports = _CUT
        self._live = None
        self._pending = None
