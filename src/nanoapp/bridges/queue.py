"""The Queue bridge: several runs in a row, fed by the core's `RunQueue` of the open project.

The view comes from the queue on core threads, through the hub's weak pipe, and is read on the
window's thread. What reads plugin files (adding, starting the feed) runs in a job, one at a
time and in order; the rest is quick and runs in the slot. A refusal is `refused(action, code,
detail)` with a structured detail (a list or a value, never a sentence to parse).
"""

from __future__ import annotations

import logging
import weakref
from collections import deque
from collections.abc import Callable
from typing import Any

from nanoapp_core.runcontrol import RunRefused
from PySide6.QtCore import Property, QObject, Qt, Signal, Slot

from nanoapp.bridges._text import in_language
from nanoapp.bridges._hub import Feed, Job, launch, release_feed
from nanoapp.bridges.base import Bridge
from nanoapp.bridges.bench import Bench
from nanoapp.bridges.context import AppContext
from nanoapp.bridges.experiments import Experiments, _plain
from nanoapp.bridges.run import Run, _text
from nanoapp.bridges.runs import _one_line
from nanoapp.bridges.shell import Shell

log = logging.getLogger("nanoapp.run")

JOIN_WAIT = 5.0
PREVIEW_VALUES = 5  # how many values of a series the preview shows
UNEXPECTED = ""  # the key under which the core puts an error it did not expect


def _no() -> bool:
    return False


def _held(held: tuple[str, tuple] | None) -> dict[str, Any]:
    """The queue's hold as the screen reads it: `{}` or `{code, sentence, blockers, problems,
    notSafe}` (only what the hold has; `point` has nothing but its code)."""
    if held is None:
        return {}
    code, detail = held
    found: dict[str, Any] = {"code": code}
    if code == "failed":
        found["sentence"] = str(detail[0]) if detail else ""
    elif code in ("refused", "not-safe"):
        found.update(_checked(code, detail))
    return found


def _checked(code: str, detail: tuple) -> dict[str, Any]:
    """The detail of a hold from a check at the turn (blockers, problems) or from a run that
    ended not safe (the names left)."""
    if len(detail) == 2 and isinstance(detail[1], dict):
        blockers = [{"code": b.code, "detail": _plain(b.detail)} for b in detail[0]]
        problems = {}
        found: dict[str, Any] = {}
        for name, (problem, more) in detail[1].items():
            if name == UNEXPECTED:
                found["sentence"] = str(more[0]) if more else ""
            else:
                problems[str(name)] = {"code": problem, "detail": _plain(more)}
        found["blockers"] = blockers
        found["problems"] = problems
        if code == "not-safe":
            found["notSafe"] = [
                name
                for b in detail[0]
                if b.code == "not-safe"
                for name in _plain(b.detail)
            ]
        return found
    return {"notSafe": [str(name) for name in detail]} if code == "not-safe" else {}


_FEEDING = ("add", "addSeries", "run", "proceed")  # the jobs a leaving refuses


class Queue(Bridge):
    """Several runs in a row. Properties: `entries` (`{id, kind, title, experiment, differs:
    [{name, label, value, unit, text}], next}`: `kind` is "run" or "hold", a hold point has no
    title, experiment or differs, and `next` marks the first run), `waiting` (runs only), `on`,
    `position`, `total` (0 when off), `held` (`{}` or `{code, sentence, blockers, problems,
    notSafe}`; `code` is `stopped`, `point`, `failed`, `refused` or `not-safe`), `holdAfter`.

    `refused(action, code, detail)`: `no-bench`, `no-experiment`, `leaving`, `not-found` (a stale
    id: detail the id; an experiment gone: the ref), the blocker's code (detail a list), `field`
    (detail [name]), `hold` (`edit` of a hold point), a series problem's code (`not-numeric`, `step-zero`, `too-many`, ...; detail
    a list), `refused` (the core's sentence), `internal`. `done(action, detail)`.
    """

    entriesChanged = Signal()
    waitingChanged = Signal()
    onChanged = Signal()
    positionChanged = Signal()
    totalChanged = Signal()
    heldChanged = Signal()
    holdAfterChanged = Signal()
    refused = Signal(str, str, "QVariant")  # action, code, detail
    done = Signal(str, "QVariant")  # action, detail

    def __init__(
        self,
        context: AppContext,
        shell: Shell,
        bench: Bench,
        experiments: Experiments,
        run: Run,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(context, parent)
        self._hub = bench.hub
        self._experiments = experiments
        self._run = run
        self.leaving: Callable[[], bool] = (
            run.is_leaving  # the leaving flow says nothing may be added
        )
        self._d: dict[str, Any] = {
            "entries": [],
            "waiting": 0,
            "on": False,
            "position": 0,
            "total": 0,
            "held": {},
            "holdAfter": False,
        }
        self._token = 0
        self._shut = False
        self._out: Job | None = None
        self._later: deque[tuple[str, Any, Callable[[], Any]]] = deque()
        self._jobs: set[Job] = set()
        self._feed = Feed(self._on_job, self)
        self._hub.pipe.add(self._feed)
        self._feed.queue.connect(self._on_changed, Qt.ConnectionType.QueuedConnection)
        weak = weakref.ref(self)
        run.queue_on = lambda: (me := weak()) is not None and bool(me._d["on"])
        self._hub.subscribe(self._control_moved)

    entries = Property("QVariantList", lambda s: s._d["entries"], notify=entriesChanged)
    waiting = Property(int, lambda s: s._d["waiting"], notify=waitingChanged)
    on = Property(bool, lambda s: s._d["on"], notify=onChanged)
    position = Property(int, lambda s: s._d["position"], notify=positionChanged)
    total = Property(int, lambda s: s._d["total"], notify=totalChanged)
    held = Property("QVariantMap", lambda s: s._d["held"], notify=heldChanged)
    holdAfter = Property(bool, lambda s: s._d["holdAfter"], notify=holdAfterChanged)

    # The view.

    def _set(self, **changes: Any) -> None:
        """Change what differs, then tell it: every value is in place before the
        first signal, so a slot reading several properties never sees a half view."""
        changed = []
        for key, value in changes.items():
            if self._d[key] == value and type(self._d[key]) is type(value):
                continue
            self._d[key] = value
            changed.append(key)
        for key in changed:
            getattr(self, f"{key}Changed").emit()
        if "on" in changed:
            self._run.queue_moved()  # Start's `canStart` follows the queue

    def relabel(self) -> None:
        """The app's language changed: the entries again, their texts in it."""
        self._on_changed()

    def _on_changed(self) -> None:
        if self._shut:
            return
        queue = self._hub.queue
        if queue is None:
            self._apply(None)
            return
        try:
            self._apply(queue.view())
        except Exception:
            log.exception("The queue view was not read")

    def _apply(self, view: Any) -> None:
        if view is None:
            self._set(
                entries=[],
                waiting=0,
                on=False,
                position=0,
                total=0,
                held={},
                holdAfter=False,
            )
            return
        first = next((e.id for e in view.entries if e.kind == "run"), None)
        entries = [self._entry(entry, entry.id == first) for entry in view.entries]
        self._set(
            entries=entries,
            waiting=view.waiting,
            on=bool(view.on),
            position=view.position or 0,
            total=view.total or 0,
            held=_held(view.held),
            holdAfter=bool(view.hold_after),
        )

    def _entry(self, entry: Any, first: bool) -> dict[str, Any]:
        if entry.kind == "hold":
            return {
                "id": entry.id,
                "kind": "hold",
                "title": "",
                "experiment": "",
                "differs": [],
                "next": False,
            }
        language = self._context.language
        offer = self._experiments.offer(entry.request.experiment)
        labels = (
            {
                str(s["name"]): in_language(s.get("label"), language) or str(s["name"])
                for s in offer.parameters
            }
            if offer
            else {}
        )
        differs = [
            {
                "name": str(name),
                "label": labels.get(str(name), str(name)),
                "value": value,
                "unit": unit or "",
                "text": _text(value),
            }
            for name, value, unit in entry.differs
        ]
        return {
            "id": entry.id,
            "kind": "run",
            "title": in_language(entry.title, language),
            "experiment": entry.request.experiment,
            "differs": differs,
            "next": first,
        }

    def _control_moved(self, now: Any, before: Any) -> None:
        """A project opened or went: what jobs told of the other queue is dropped."""
        self._token += 1
        self._later.clear()
        self._on_changed()

    # Slots.

    def _refuse(self, action: str, code: str, detail: Any = "") -> None:
        self.refused.emit(action, code, detail)

    def _ready(self, action: str) -> Any:
        """The project's queue, or None after saying why not."""
        if self.leaving():
            self._refuse(action, "leaving")
            return None
        queue = self._hub.queue
        if queue is None:
            unavailable = self._hub.unavailable
            if unavailable:
                self._refuse(action, "unavailable", [unavailable])
            else:
                self._refuse(action, "no-bench")
        return queue

    def _request(self, action: str) -> Any:
        request = self._run.present_request()
        if request is None:
            self._refuse(action, "no-experiment")
        return request

    @Slot()
    def add(self) -> None:
        """Line up the form as it is now: the check is Start's."""
        queue = self._ready("add")
        request = self._request("add") if queue is not None else None
        if request is None:
            return
        self._submit("add", None, lambda: queue.add(request))

    @Slot(str, str, bool)
    def addSeries(self, parameter: str, text: str, waitBetween: bool = False) -> None:
        """One entry per value of `parameter` (`text`: a list or `from:to:step`), all or none;
        with `waitBetween`, a hold point sits between two runs."""
        queue = self._ready("addSeries")
        request = self._request("addSeries") if queue is not None else None
        if request is None:
            return
        self._submit(
            "addSeries",
            parameter,
            lambda: queue.add_series(
                request, parameter, text, wait_between=bool(waitBetween)
            ),
        )

    @Slot(str, str, result="QVariantMap")
    def seriesPreview(self, parameter: str, text: str) -> dict[str, Any]:
        """`{count, values, problem}` of a series as it is typed: the first few values as text."""
        queue = self._hub.queue
        request = self._run.present_request()
        problem: tuple | None
        if request is None or queue is None:
            code = "no-experiment" if request is None else "no-bench"
            return {"count": 0, "values": [], "problem": {"code": code, "detail": []}}
        try:
            values, problem = queue.series_values(request, parameter, text)
        except Exception as error:
            log.exception("A series was not read")
            values, problem = (), ("internal", (_one_line(error),))
        return {
            "count": len(values),
            "values": [_text(v) for v in values[:PREVIEW_VALUES]],
            "problem": {}
            if problem is None
            else {"code": problem[0], "detail": _plain(problem[1])},
        }

    @Slot(int, int)
    def move(self, entry_id: int, by: int) -> None:
        self._direct("move", entry_id, lambda queue: queue.move(entry_id, by))

    @Slot(int)
    def remove(self, entry_id: int) -> None:
        self._direct("remove", entry_id, lambda queue: queue.remove(entry_id))

    @Slot(int)
    def addHold(self, beforeId: int) -> None:
        """A hold point above the waiting run `beforeId` (none when one is there already)."""
        self._direct("addHold", beforeId, lambda queue: queue.add_hold(beforeId))

    @Slot(int)
    def removeHold(self, beforeId: int) -> None:
        """Take away the hold point just above the run `beforeId`; nothing when none is."""

        def work(queue: Any) -> None:
            entries = list(queue.view().entries)
            index = next((i for i, e in enumerate(entries) if e.id == beforeId), None)
            if index and entries[index - 1].kind == "hold":
                queue.remove(entries[index - 1].id)

        self._direct("removeHold", beforeId, work)

    @Slot(int)
    def edit(self, entry_id: int) -> None:
        """Take the entry out of the queue and give it to the form, opening its experiment.

        Refused `locked`, before the entry is touched, while a run of the project goes (the form
        cannot change). If the form then cannot take the entry, it goes back (`_put_back`)."""
        queue = self._ready("edit")
        if queue is None:
            return
        if self._run.locked:
            self._refuse("edit", "locked")
            return
        entries = list(queue.view().entries)
        entry = next((e for e in entries if e.id == entry_id), None)
        if entry is None:
            self._refuse("edit", "not-found", entry_id)
            return
        if entry.kind == "hold":
            self._refuse("edit", "hold")
            return
        ref = entry.request.experiment
        if self._experiments.offer(ref) is None:
            self._refuse("edit", "unknown-experiment", [ref])
            return
        try:
            request = queue.take(entry_id)
        except KeyError:
            self._refuse("edit", "not-found", entry_id)
            return
        place = next(i for i, e in enumerate(entries) if e.id == entry_id)
        try:
            code = self._run.fill_form(request)
        except Exception as error:
            log.exception("Queue.edit could not fill the form")
            code, detail = "internal", _one_line(error)
        else:
            detail = [ref]
        if code:
            self._put_back(queue, request, place, entry_id)
            self._refuse("edit", code, detail)
            return
        self.done.emit("edit", ref)

    def _put_back(self, queue: Any, request: Any, place: int, entry_id: int) -> None:
        """An entry `edit` took but the form would not hold goes back, in a job (the core
        checks the request again). The core has no insert: the entry is added at the end and
        moved to its old place (the core clamps if the queue shrank meanwhile); if it cannot be
        added the window is told `entry-lost`."""

        def work() -> Any:
            entry = queue.add(request)
            by = place - (len(queue.view().entries) - 1)
            if by:
                queue.move(entry.id, by)
            return entry

        self._submit("putBack", entry_id, work)

    @Slot()
    def clear(self) -> None:
        queue = self._hub.queue
        if queue is None:
            self._refuse("clear", "no-bench")
            return
        queue.clear()
        self.done.emit("clear", "")

    @Slot()
    def run(self) -> None:
        """Switch the queue on: it starts the first entry now, or when the going run ends."""
        queue = self._ready("run")
        if queue is not None:
            self._submit("run", None, queue.run)

    @Slot(bool)
    def setHoldAfter(self, on: bool) -> None:
        queue = self._hub.queue
        if queue is None:
            self._refuse("setHoldAfter", "no-bench")
            return
        queue.hold_after(bool(on))
        self.done.emit("setHoldAfter", bool(on))

    @Slot()
    def proceed(self) -> None:
        """After a hold: look at the bench again and go on with the next entry."""
        queue = self._ready("proceed")
        if queue is not None:
            self._submit("proceed", None, queue.proceed)

    def _direct(self, action: str, entry_id: int, call: Callable[[Any], None]) -> None:
        queue = self._hub.queue
        if queue is None:
            self._refuse(action, "no-bench")
            return
        try:
            call(queue)
        except KeyError:
            self._refuse(action, "not-found", entry_id)
            return
        except Exception as error:
            log.exception("Queue.%s failed", action)
            self._refuse(action, "internal", _one_line(error))
            return
        self.done.emit(action, entry_id)

    # Jobs: one at a time, in the order asked.

    def _submit(self, kind: str, key: Any, work: Callable[[], Any]) -> None:
        if self._out is not None:
            self._later.append((kind, key, work))
            return
        self._launch(kind, key, work)

    def _launch(self, kind: str, key: Any, work: Callable[[], Any]) -> None:
        """Start the job now. One that feeds the core is checked again here: a leaving may have
        begun while it waited its turn (a `putBack` goes on: it restores what `edit` took)."""
        while kind in _FEEDING and self.leaving():
            self._refuse(kind, "leaving")
            if not self._later:
                return
            kind, key, work = self._later.popleft()
        job = launch(self._feed, kind, (self._token, key), work)
        self._out = job
        self._jobs.add(job)

    def _on_job(self, job: Job) -> None:
        self._jobs.discard(job)
        if job is self._out:
            self._out = None
        if self._shut:
            return
        if job.key[0] == self._token:
            self._ended(job)
        if self._later and self._out is None:
            self._launch(*self._later.popleft())

    def _ended(self, job: Job) -> None:
        action, error = job.kind, job.error
        if action == "putBack":  # `edit` already told the refusal
            if error is not None:
                log.error("A taken entry was not put back: %s", error, exc_info=error)
                self._refuse("edit", "entry-lost", job.key[1])
            self._on_changed()
            return
        if error is None:
            outcome = job.outcome
            if action == "add":
                self.done.emit(action, outcome.id)
            elif action == "addSeries":
                self.done.emit(action, len(outcome))
            else:
                self.done.emit(action, "")
            self._on_changed()
        elif isinstance(error, RunRefused):
            self._refused_by_core(action, job.key[1], error)
        else:
            log.error("Queue.%s failed: %s", action, error, exc_info=error)
            self._refuse(action, "internal", _one_line(error))

    def _refused_by_core(self, action: str, parameter: Any, error: RunRefused) -> None:
        if action == "addSeries" and parameter in error.problems:
            code, detail = error.problems[parameter]
            self._refuse(action, code, _plain(detail))
            return
        blocker = error.blockers[0] if error.blockers else None
        if blocker is not None:
            self._refuse(action, blocker.code, _plain(blocker.detail))
        elif error.problems:
            self._refuse(action, "field", [next(iter(error.problems))])
        else:
            self._refuse(action, "refused", _one_line(error))

    # End.

    def shutdown(self) -> None:
        """Wait for the jobs while the app quits (they end once the control is closed)."""
        self._shut = True
        self._later.clear()
        for job in list(self._jobs):
            job.thread.join(JOIN_WAIT)
            if job.thread.is_alive():
                log.error(
                    "A queue job (%s) did not end in %s seconds", job.kind, JOIN_WAIT
                )
        self._jobs.clear()

    def release(self) -> None:
        """Cut what the bridge keeps itself (see `Running.close`)."""
        self._shut = True
        release_feed(self._feed)
        self._run.queue_on = _no
        self.leaving = _no
        self._later.clear()
