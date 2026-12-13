"""The run on show: what the control's view says, read on the window's thread whenever the control
says it changed, and told to the bridge's values, plots, log and endings."""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from nanoapp_core.problems import Problem, reason_text
from PySide6.QtCore import QObject, QTimer

from nanoapp.bridges.base import told
from nanoapp.bridges.run.check import RunCheck
from nanoapp.bridges.run.leave import RunLeave
from nanoapp.bridges.run.lines import RunLog
from nanoapp.bridges.run.parts import Face, drop_callbacks
from nanoapp.bridges.run.plots import RunPlots

log = logging.getLogger("nanoapp.run")

FINAL = ("done", "stopped", "failed")


def _reason(error: object) -> dict[str, Any]:
    """`reason`, the run's error said as a problem (a lost instrument's, for instance), so the
    screen words it in its language; nothing for a plain sentence, which `error` carries."""
    return (
        {"reason": told(error.code, error.facts)} if isinstance(error, Problem) else {}
    )


def _detail_text(detail: object) -> str:
    if isinstance(detail, Mapping):
        return "\n".join(str(value) for value in detail.values() if value)
    return "" if detail is None else str(detail)


# What a failure's detail carries, in the order the page shows it; the traceback only goes
# into the copied text.
_FACT_ORDER = ("type", "message", "file", "line", "exit_code")


def _detail_facts(detail: object) -> list[dict[str, str]]:
    """The failure's detail as `{code, value}` lines, one per fact, in order."""
    if not isinstance(detail, Mapping):
        return []
    codes = [c for c in _FACT_ORDER if c in detail]
    codes += [c for c in detail if c not in _FACT_ORDER and c != "traceback"]
    return [
        {"code": str(code), "value": str(detail[code])}
        for code in codes
        if detail[code] not in (None, "")
    ]


class _Ends:
    """What a control's ending listener hands over: the (run id, state) of each run that ended.
    Plain data behind a lock; the listener runs on a core thread, the window takes it later."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._items: list[tuple[str, str]] = []

    def add(self, result: Any) -> None:
        run = getattr(result, "run", "")
        if not run:  # nothing began (a result with no run id cannot be told apart)
            return
        state = getattr(result.state, "value", result.state)
        with self._lock:
            self._items.append((str(run), str(state)))

    def take(self) -> list[tuple[str, str]]:
        with self._lock:
            items, self._items = self._items, []
        return items


@dataclass
class _Shown:
    """The run on show, as the last view told it."""

    started: float | None = None
    run: str = ""
    busy: bool = False
    base: float = (
        0.0  # the view's elapsed and remaining, and when (our clock) it was read
    )
    remaining: float | None = None
    at: float = 0.0
    ended: bool = False
    ran: bool = False  # the form told to be the run's, once, as the core let the run go
    extra: list[Path] = field(default_factory=list)  # exports asked for after the run


class RunView:
    """Owns the run on show (`shown`), the runs whose ending was told, what the control's ending
    listener heard and the timer that moves `elapsed` and `remaining` between two views. It
    publishes the run's values through `publish`, reads the bridge's own through `get(name)`
    and tells an ending through `ended(state)`. The hub, the check, the way out, the log and
    the plots are the parts it works with; the bridge only through the callables it is given."""

    def __init__(
        self,
        parent: QObject,
        *,
        hub: Any,
        experiments: Any,
        runs: Any,
        check: RunCheck,
        leave: RunLeave,
        run_log: RunLog,
        plots: RunPlots,
        face: Face,
        own_run: Callable[[str], None],
        used_roles: Callable[[], list[str]],
        starting: Callable[[], bool],
        ran: Callable[[], None],
        ended: Callable[[str], None],
    ) -> None:
        self._hub = hub
        self._experiments = experiments
        self._runs = runs
        self._check = check
        self._leave = leave
        self._log = run_log
        self._plots = plots
        self._publish = face.publish
        self._get = face.get
        self._own_run = own_run
        self._used_roles = used_roles
        self._starting = starting
        self._ran = ran
        self._clock = face.clock
        self._ended = ended
        self._is_shut = face.is_shut
        self.shown = _Shown()
        self._told: set[str] = set()  # runs whose ending `ended` said
        self._ends = _Ends()
        self._unlisten: Callable[[], None] | None = None
        self.tick_timer = QTimer(parent)
        self.tick_timer.setInterval(1000)
        self.tick_timer.timeout.connect(self.tick)

    def reset(self) -> None:
        """Another project (or none), or another user: no run shown, none told."""
        self.shown = _Shown()
        self._told.clear()
        self.tick_timer.stop()

    def forget(self) -> None:
        """Show no run and no problem: what the bridge publishes when the project moves."""
        self._publish(
            problems={},
            blocker={},
            unavailable="",
            folderName="",
            locked=False,
            state="idle",
            busy=False,
            runTitle="",
            runName="",
            points=0,
            doneCount=0,
            total=0,
            progress=-1.0,
            elapsed=-1.0,
            remaining=-1.0,
            started=0.0,
            folder="",
            result={},
            awakeProblem="",
            noLimits=[],
            simulated=False,
            usedRoles=[],
            plot=0,
        )

    def stop(self) -> None:
        self.tick_timer.stop()

    def exported(self, paths: list[str], view: Any) -> None:
        """Exports were written after the run: the result lists them too."""
        self.shown.extra.extend(Path(p) for p in paths)
        if view is not None and view.state in FINAL:
            self._publish(result=self._result(view))

    def release(self) -> None:
        self.tick_timer.stop()
        try:
            self.tick_timer.timeout.disconnect(self.tick)
        except RuntimeError, TypeError:  # already cut
            pass
        unlisten, self._unlisten = self._unlisten, None
        if unlisten is not None:
            try:
                unlisten()
            except Exception:  # defensive, the control is going too: logged
                log.exception("The run control's endings were not left")
        drop_callbacks(self)

    def new_run(self, view: Any) -> None:
        """A run began: the last one left cleared (plots, log, result)."""
        shown = self.shown
        shown.started, shown.run, shown.ended, shown.extra = view.started, "", False, []
        shown.ran = False
        self._publish(result={}, plot=0)
        self._own_run(view.experiment or self._get("runRef"))
        self._plots.clear()
        self._log.clear()
        self._plots.begin(view.experiment or "", getattr(view, "layout", None))

    def on_points(self, run: str, points: list) -> None:
        shown = self.shown
        if run and shown.run and run != shown.run:
            return  # a batch of an earlier run
        if run and not shown.run:
            shown.run = run
        self._plots.append(points)

    def on_layout(self, run: str, layout: Mapping[str, Any]) -> None:
        """The running experiment's own layout came: the plots follow it, until the first
        point. A layout of an earlier run is ignored; one before the view says the run began is
        read then (`new_run`)."""
        shown = self.shown
        if shown.started is None or (run and shown.run and run != shown.run):
            return
        self._plots.use_run_layout(layout)

    def on_changed(self) -> None:
        control = self._hub.control
        if control is None or self._is_shut():
            return
        try:
            view = control.view()
        except Exception:  # defensive, no caller to tell (the feed): logged, the next change reads again
            log.exception("The run view was not read")
            return
        self.apply(view)
        if self._release_awaited():
            self._check.schedule()  # the core says so once it lets the control go: check again
        self._tell_ends()
        self._leave.check()
        self._leave.refresh()
        if not self._get("busy") and self._experiments.says_run_active():
            # the core lets control go after the ending's listeners: the other offers read it again
            self._experiments.refresh()
        self._hub.idle()

    def _release_awaited(self) -> bool:
        """The last check named a run still holding the control, and the view says it is over:
        the core lets the control go next and sends a notice, which is the one to check again
        on. A `run-active` with no run named (the bench lent to someone else) is not waiting
        for this run's ending: no notice of ours ends it."""
        blocker = self._get("blocker")
        return (
            blocker.get("code") == "run-active"
            and bool(blocker["facts"].get("experiment"))
            and not self._get("busy")
        )

    def apply(self, view: Any, exporting: bool | None = None) -> None:
        shown = self.shown
        if view.started is not None and view.started != shown.started:
            self.new_run(view)
        if view.state == "idle" and view.started is None and shown.started is None:
            busy = self._starting()
            self._let_go(busy)
            self._publish(busy=busy, locked=busy)
            return
        now = self._clock()
        final = view.state in FINAL
        # the runner's last event comes while the core still holds the run (the loan is not back,
        # the exports have not begun): the page has no ending to show yet, it still says what the
        # run was doing, and no result that is not yet told whether it exports
        ending = final and bool(view.busy) and exporting is None
        shown.run = view.run or shown.run
        shown.base, shown.at = view.elapsed, now
        shown.remaining = view.remaining
        request = view.request
        done = view.done or 0
        total = view.total or 0
        busy = bool(view.busy) or self._starting()
        if (
            self._get("busy")
            and not busy
            and view.exporting
            and view.started is not None
        ):
            # the core let the run go and its exports go on: the record is whole (they write in
            # the run's own `exports` folder and change no row), so the lists read it now, not
            # when the exports are over: a row is never left on what it was before
            self._runs.reload()
        self._let_go(busy)
        self._publish(
            state=self._get("state")
            if ending and self._get("state") not in FINAL
            else view.state,
            busy=busy,
            locked=busy,
            runTitle=view.title or "",
            runName=request.name if request is not None else "",
            points=view.points,
            doneCount=done,
            total=total,
            progress=(min(done / total, 1.0) if total else -1.0),
            started=float(view.started or 0.0),
            folder=str(view.folder) if view.folder is not None else "",
            awakeProblem=view.awake or "",
            noLimits=list(view.no_limits),
            simulated=bool(view.simulated),
            usedRoles=self._used_roles(),
        )
        self._publish(
            elapsed=float(view.elapsed),
            remaining=-1.0 if view.remaining is None else float(view.remaining),
        )
        if final and not ending:
            self._publish(result=self._result(view, exporting))
        running = busy and not final
        if running != self.tick_timer.isActive():
            self.tick_timer.start() if running else self.tick_timer.stop()
        exporting = bool(view.exporting) if exporting is None else exporting
        working = busy or exporting  # the run is over once its exports are
        if view.started is not None and not busy and not shown.ran:
            # the core let the run go (its exports may go on, the form is free): the form is as
            # the run left it, told once; an edit after this is the user's, not the run's
            shown.ran = True
            self._ran()
        if working != shown.busy:
            shown.busy = working
            self._experiments.refresh()
            if not working and view.started is not None:
                shown.ended = True
                self._runs.reload()
                self._check.schedule()
                key = shown.run or str(shown.started)
                if key not in self._told:
                    self._told.add(key)
                    self._ended(view.state)

    def _let_go(self, busy: bool) -> None:
        """A run (or a start) is over: the check from before it is stale, and the core can
        still hold the control for the ending's listeners. Start waits for a fresh check
        rather than coming on for a moment and being refused `run-active`."""
        if self._get("busy") and not busy:
            self._check.run_ended()

    def _result(self, view: Any, exporting: bool | None = None) -> dict[str, Any]:
        paths = [Path(p) for p in view.exported]
        for extra in self.shown.extra:
            if extra not in paths:
                paths.append(extra)
        return {
            "state": view.state,
            "points": view.points,
            "duration": float(view.elapsed),
            "safe": view.safe,
            "notSafe": list(view.not_safe),
            "error": reason_text(view.error or ""),
            **_reason(view.error),
            "errorDetail": _detail_text(view.error_detail),
            "errorFacts": _detail_facts(view.error_detail),
            "exported": [
                {"kind": p.suffix.lstrip("."), "name": p.name, "path": str(p)}
                for p in paths
            ],
            "exportProblems": list(view.export_problems),
            "kept": [
                {"role": str(r), "channel": str(c), "value": v, "unit": str(u)}
                for r, c, v, u in getattr(view, "kept", ())
            ],
            # roles that end "keep" the channel on, brought to zero by the safe state instead
            "keepZeroed": [str(r) for r in getattr(view, "keep_zeroed", ())],
            "exporting": bool(view.exporting) if exporting is None else exporting,
        }

    def tick(self) -> None:
        """Once a second while a run goes: elapsed and remaining from the bridge's own clock."""
        shown = self.shown
        gone = self._clock() - shown.at
        self._publish(elapsed=shown.base + gone)
        if shown.remaining is not None:
            self._publish(remaining=max(shown.remaining - gone, 0.0))

    def _listen(self, now: Any) -> None:
        """Hear the endings of the control's runs (from the core), not only the view's: a queue
        chain starts the next run before the window read the ending of the one before."""
        if self._unlisten is not None:
            self._unlisten()
            self._unlisten = None
        self._ends = ends = _Ends()
        if now is None:
            return
        changed = self._hub.pipe.changed

        def heard(result: Any) -> None:  # a core thread: plain data and the pipe only
            ends.add(result)
            changed()

        try:
            self._unlisten = now.on_ended(heard)
        except Exception:  # defensive, the view still tells the ends: logged
            log.exception("The run control's endings were not listened to")

    def _tell_ends(self) -> None:
        for run, ended_state in self._ends.take():
            if run not in self._told:
                self._told.add(run)
                self._ended(ended_state)

    def control_moved(self, now: Any, before: Any) -> None:
        self._listen(now)
        self._publish(unavailable=self._hub.unavailable)
        if self._get("unavailable"):
            self._check.fail()
            self._publish(problems={}, blocker=self._check.unavailable_blocker())
            if now is None:
                self._gone(before)
            else:
                self.on_changed()
            return
        if self._get("blocker").get("code") == "unavailable":
            self._publish(blocker={})
        if now is not None:
            self.on_changed()
            self._check.schedule()
        else:
            self._gone(before)

    def _last_view(self, before: Any) -> None:
        """The control that went tells no more: read its last view once, with exports that
        are still being written no longer awaited (it can say "exporting" for good)."""
        if before is None or self._is_shut():
            return
        try:
            view = before.view()
        except Exception:  # defensive, no caller to tell (the hub): logged
            log.exception("The last run view was not read")
            return
        self.apply(view, exporting=False)
        self._tell_ends()

    def _gone(self, before: Any = None) -> None:
        """The control went (the bench is closing): nothing here is going or can start, whatever
        the last view said; the last result stays until the project moves."""
        self._last_view(before)
        self.tick_timer.stop()
        self._check.fail()
        self._publish(busy=False, locked=False)
        if self._get("state") not in ("idle", "done", "stopped", "failed"):
            self._publish(state="idle")
