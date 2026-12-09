"""A queue of runs for one bench: entries, their order, the next one started after a
clean ending, and a hold with its reason when it must not go on.

`RunQueue` sits on a `RunControl` and starts nothing itself that the control would
refuse: every start goes through `control.check` and `control.start`. It starts the
next entry only after a run that ended "done"; a stop, a failure, a refusal at the
entry's turn, a bench that is not safe or a hold point holds the queue with a
reason, and no run is ever dropped by a hold. Standard library only; no Qt.

`on_change()` is called on core threads (the caller's, or the thread that ended a run):
a window hops threads. A callback that raises is ignored.
"""

from __future__ import annotations

import itertools
import math
import re
import threading
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace

from nanoapp_sdk.declare.form import _check_each

from nanoapp_core import awake
from nanoapp_core.errors import Blocker, RunRefused, StoppedBeforeStart
from nanoapp_core.formcheck import Pick
from nanoapp_core.numtext import parse_number
from nanoapp_core.runcontrol import Request, RunControl
from nanoapp_core.runstate import RunState

__all__ = ["QueueEntry", "QueueView", "RunQueue"]

MAX_SERIES = 200
_LAND = 1e-9  # a range lands on its end within this, relative
_AWAKE_WHY = "NanoApp is running a queue of experiments"
# a series target that is a pick's setting: `role.setting`, or `role[i].setting`
_SETTING = re.compile(r"^([A-Za-z_]\w*)(?:\[(\d+)\])?\.([A-Za-z_]\w*)$")


@dataclass(frozen=True)
class QueueEntry:
    """One run that waits, or a hold point (`kind` "hold": no request, no title, no
    `differs`). `differs` is `(name, value, unit)` for what differs from the run
    before it (for the first: from the run going or last): parameters, and picks (`role`:
    the channels in order), their settings (`role[i].setting`) and endings
    (`role[i].at_end`); when nothing does, the experiment's `in_name` parameters."""

    id: int
    request: Request | None
    title: str
    differs: tuple[tuple[str, object, str | None], ...]
    kind: str = "run"
    # the lines the user was shown when it was added (`RunControl.confirm`); () for none
    confirmation: tuple = ()


@dataclass(frozen=True)
class QueueView:
    """The queue as a window shows it. `position` and `total` ("Run 2 of 5") count the
    runs this queue started since it was last switched on, the going one included (0
    while it is on and waits for a run it did not start, one begun with Start, to end),
    and those plus the waiting runs (hold points are not counted); None when off. `waiting` is the number of waiting runs. `held` is `(reason, detail)`,
    structured, never text to parse: "stopped" (), "failed" (sentence,), "point" (): the
    queue reached a hold point;
    "refused" and a "not-safe" found at a turn's check: `(blockers, problems)` exactly as
    `RunControl.check` returns them (`blockers` a tuple of `Blocker`, `problems` a
    mapping parameter -> `(code, detail)`); a start that raised something unexpected is
    "refused" with `((), {"": ("error", (sentence,))})`; a run that ended not safe:
    "not-safe" `result.not_safe`."""

    entries: tuple[QueueEntry, ...]
    on: bool
    position: int | None
    total: int | None
    held: tuple[str, tuple] | None
    hold_after: bool
    waiting: int = 0


@dataclass
class _Item:
    id: int
    request: Request | None
    ref: str
    kind: str = "run"


class RunQueue:
    """The queue. Thread-safe: any method may be called while a run ends on another
    thread; an entry is never lost or started twice."""

    def __init__(
        self,
        control: RunControl,
        *,
        on_change: Callable[[], None] | None = None,
        keep_awake=awake.keep_awake,
    ) -> None:
        self._control = control
        self._on_change = on_change
        self._keep_awake = keep_awake
        self._lock = threading.Lock()
        self._awake_lock = threading.Lock()  # taken before `_lock`, never after
        self._items: list[_Item] = []
        self._ids = itertools.count(1)
        self._specs: dict[str, tuple[str, tuple[Mapping, ...], tuple[str, ...]]] = {}
        self._on = False
        self._held: tuple[str, tuple] | None = None
        self._started = 0
        self._starting = False
        self._stop_asked = False  # a Stop came while an entry was being started
        self._dropped = False  # a `clear` came while an entry was being started
        self._freed = False  # the control let a run go while a start was in hand
        self._busy = False  # a start came back busy and no ending is owed to it
        self._late: tuple | None = None  # a run ended while this queue was starting one
        self._closed = False
        self._hold = None
        self._remove = control.on_ended(self._ended)
        self._remove_free = control.on_free(self._free)

    # adding

    def add(self, request: Request) -> QueueEntry:
        """Line the request up at the end. RunRefused (with `problems`, or the
        blocker `unknown-experiment`) when it could not run whatever the bench; what
        the bench lacks does not refuse."""
        self._accept(request)
        request = replace(request, confirmation=self._confirm(request))
        last = self._control.view().request
        with self._lock:
            entries = self._entries([self._new(request)], last)
            self._tidy()
        self._changed()
        return entries[0]

    def series_values(
        self, request: Request, parameter: str, text: str
    ) -> tuple[tuple[float | int, ...], tuple | None]:
        """`(values, problem)` of a series over one numeric parameter. `text` is a
        list ("0,1; 0,2" with ";" when there is one, else ","), or a range
        `from:to:step` (to included when the steps land on it). Problem is
        `(code, detail)`: unknown-experiment, unknown-parameter, not-numeric, empty,
        not-a-number (item), bad-range, step-zero, step-away, too-many (count),
        not-an-integer (value), below-min / above-max / not-a-choice (value, bound,
        unit); values are still returned for the last four."""
        found = self._spec_of(request.experiment)
        if found is None:
            return (), ("unknown-experiment", (request.experiment,))
        if _SETTING.match(parameter):
            spec, problem = self._setting_spec(request, parameter)
            if problem is not None:
                return (), problem
        else:
            spec = next((p for p in found[1] if p["name"] == parameter), None)
            if spec is None:
                return (), ("unknown-parameter", (parameter,))
            if _hidden(found[1], request.values, parameter):
                return (), ("hidden", (parameter,))
        kind = spec["type"]
        if kind not in ("int", "float"):
            return (), ("not-numeric", (parameter,))
        values, problem = _read_series(text)
        if problem is not None:
            return (), problem
        return _fit(values, spec)

    def add_series(
        self,
        request: Request,
        parameter: str,
        text: str,
        *,
        wait_between: bool = False,
    ) -> tuple[QueueEntry, ...]:
        """One entry per value, in order, each a copy of `request` with it, checked and
        confirmed on its own: all or none. With `wait_between`, a hold point sits
        between each two runs. Returns the run entries only. RunRefused (`problems` names the parameter) for what
        `series_values` reports, or for the other values of the request."""
        values, problem = self.series_values(request, parameter, text)
        if problem is not None:
            raise RunRefused(
                f"The series cannot be added: {parameter}: {problem[0]}.",
                problems={parameter: problem},
            )
        if not values:
            raise RunRefused(
                "The series is empty.", problems={parameter: ("empty", ())}
            )
        requests = [_series_request(request, parameter, value) for value in values]
        for i, (value, each) in enumerate(zip(values, requests)):
            try:  # all checked before any is confirmed; the offers rescanned once
                self._accept(each, fresh=i == 0)
            except RunRefused as error:
                raise RunRefused(
                    f"The series cannot be added: {parameter} = {value}: "
                    + str(error).removeprefix("The run cannot be added: "),
                    error.blockers,
                    error.problems,
                ) from error
        requests = [
            replace(each, confirmation=self._confirm(each)) for each in requests
        ]
        last = self._control.view().request
        with self._lock:
            runs = []
            for each in requests:
                if wait_between and runs:
                    self._new_hold()
                runs.append(self._new(each))
            entries = self._entries(runs, last)
            self._tidy()
        self._changed()
        return entries

    def _accept(self, request: Request, *, fresh: bool = True) -> None:
        _, problems, blockers = self._control.check(request)
        unknown = tuple(b for b in blockers if b.code == "unknown-experiment")
        if problems or unknown:
            raise RunRefused(
                "The run cannot be added: "
                + "; ".join(_codes(unknown, problems))
                + ".",
                unknown,
                problems,
            )
        self._spec_of(request.experiment, fresh=fresh)

    def _confirm(self, request: Request) -> tuple:
        """The lines `RunControl.confirm` gives for `request`, asked once; () without asking
        when the control cannot confirm or the experiment's manifest block does not declare
        `confirm` (nothing is started for it, and a pick the bench cannot take yet is the
        queue's blocker to hold at, not a refusal). An experiment the control has no block
        for is asked. RunRefused with the reason (`problems` "" or the field, code
        `confirm-failed`, `confirm-error` or `confirm-problem`) when the summary raises, times
        out or reports problems: nothing is added then."""
        ask = getattr(self._control, "confirm", None)
        if ask is None:
            return ()
        look = getattr(self._control, "spec", lambda ref: None)
        spec = look(request.experiment)
        if spec is not None and not spec.confirm:
            return ()
        try:
            answer = ask(request)
        except Exception as error:
            raise _unconfirmed(
                f"it could not be made ({error})",
                {"": ("confirm-failed", (str(error),))},
            ) from error
        try:  # an answer that is not a ConfirmResult is a refusal, not a crash
            failure = getattr(answer, "error", None)
            if failure:
                kind, text = failure.get("type", ""), failure.get("message", "")
                raise _unconfirmed(
                    f"it could not be made ({kind}: {text})",
                    {"": ("confirm-error", (kind, text))},
                )
            found: dict[str, tuple] = {}
            for item in getattr(answer, "problems", None) or ():
                at = item.get("field") or ""
                found[at] = (
                    "confirm-problem",
                    (*found.get(at, ("", ()))[1], _said(item)),
                )
            if found:
                raise _unconfirmed(
                    "it reports: "
                    + "; ".join(t for _, (_, texts) in found.items() for t in texts),
                    found,
                )
            return tuple(answer.lines)
        except RunRefused:
            raise
        except Exception as error:
            raise _unconfirmed(
                f"it could not be made (the answer is malformed: {error})",
                {"": ("confirm-error", ("malformed", str(error)))},
            ) from error

    def _setting_spec(
        self, request: Request, target: str
    ) -> tuple[Mapping | None, tuple | None]:
        """`(spec, problem)` of a pick's setting named `role[i].setting`: unknown-setting,
        not-picked, hidden (its `when` does not hold in the request as it stands)."""
        role, index, setting = _SETTING.match(target).groups()
        look = getattr(self._control, "spec", lambda ref: None)
        found = look(request.experiment)
        decl = None
        if found is not None:
            decl = next((r for r in found.roles if r.name == role), None)
        spec = None
        if decl is not None and (decl.shape == "list") == (index is not None):
            spec = next((s for s in decl.settings if s["name"] == setting), None)
        if spec is None:
            return None, ("unknown-setting", (target,))
        pick = _pick_of(request, role, index)
        if pick is None:
            return None, ("not-picked", (target.partition(".")[0],))
        try:
            shown, _ = _check_each(decl.settings, dict(pick.settings))
        except Exception:
            shown = {setting: None}
        if setting not in shown:
            return None, ("hidden", (target,))
        return spec, None

    def _new(self, request: Request) -> _Item:
        item = _Item(next(self._ids), request, request.experiment)
        self._items.append(item)
        return item

    def _new_hold(self, at: int | None = None) -> _Item:
        item = _Item(next(self._ids), None, "", "hold")
        if at is None:
            self._items.append(item)
        else:
            self._items.insert(at, item)
        return item

    def add_hold(self, before: int) -> QueueEntry:
        """A hold point just above the waiting run `before`; the one already there
        when there is one. KeyError when `before` is not a waiting run."""
        with self._lock:
            index = self._index(before)
            if index is None or self._items[index].kind != "run":
                raise KeyError(before)
            if index and self._items[index - 1].kind == "hold":
                return self._entry(self._items[index - 1], None)
            item = self._new_hold(index)
            self._tidy()
        self._changed()
        return self._entry(item, None)

    # the list

    def move(self, entry_id: int, by: int) -> None:
        """Move an entry up (-1) or down (+1); clamps at the ends. KeyError when it is
        not waiting (the caller's list was stale)."""
        with self._lock:
            index = self._index(entry_id)
            if index is None:
                raise KeyError(entry_id)
            if by == 0:
                return
            target = max(0, min(len(self._items) - 1, index + by))
            if target == index:
                return
            self._items.insert(target, self._items.pop(index))
            self._tidy()
        self._changed()

    def remove(self, entry_id: int) -> None:
        """Drop an entry. KeyError when it is not waiting (the caller's list was stale)."""
        with self._lock:
            index = self._index(entry_id)
            if index is None:
                raise KeyError(entry_id)
            del self._items[index]
            self._tidy()
        self._changed()

    def take(self, entry_id: int) -> Request:
        """ "Edit": the entry leaves the queue and its request comes back for the form.
        KeyError when it is not a waiting run (a hold point's id included)."""
        with self._lock:
            index = self._index(entry_id)
            if index is None:
                raise KeyError(entry_id)
            if self._items[index].kind == "hold":
                raise KeyError(entry_id)
            item = self._items.pop(index)
            self._tidy()
        self._changed()
        return replace(item.request, confirmation=())

    def clear(self) -> None:
        """Drop what waits (and a hold, which has nothing left to hold). A going run
        is never touched; the queue switches off when it ends. An entry being checked or
        started at that moment is dropped too: it does not start (one that already did is
        stopped)."""
        with self._lock:
            self._items.clear()
            if self._starting:
                self._dropped = True
            if self._held is not None:
                self._held = None
                self._started = 0
        self._sync_awake()
        self._changed()

    # going

    def run(self) -> None:
        """Switch on: start the first entry now when nothing is going, else when the
        going run ends "done". After a hold, the same as `proceed`. When the queue is off,
        a hold point at the top goes first (pressing Run is the Continue); while it is on,
        a hold at the top is "Hold after this run" and stays."""
        with self._lock:
            if self._closed or not self._items and not self._on:
                return
            if not self._on:
                self._drop_top_hold()
                if self._held is None:
                    self._started = 0
                self._on, self._held = True, None
        self._sync_awake()
        self._changed()
        self._settle(None)

    def stop(self) -> bool:
        """A Stop pressed with no run to stop: in the gap between two runs (the queue is on
        and the control has none going). The queue holds as "stopped", its entries kept;
        an entry being checked at that moment is not started. True when it did; False when
        the queue is off or closed (a run going is stopped by the control, not by this)."""
        with self._lock:
            if self._closed or not self._on:
                return False
            if self._starting:
                self._stop_asked = (
                    True  # `_settle` holds when the start in hand returns
                )
                return True
            if (
                not self._items
            ):  # the last run just ended: nothing waits, so nothing is held
                return True
            self._hold_it(("stopped", ()))
        self._sync_awake()
        self._changed()
        return True

    def hold_after(self, on: bool) -> None:
        """ "Hold after this run": a hold point at the top of the list, so the queue
        holds ("point") once the going run is done; or no longer does. Nothing when
        no run waits."""
        with self._lock:
            top = bool(self._items) and self._items[0].kind == "hold"
            if on:
                if top or not self._items:
                    return
                self._new_hold(0)
            else:
                if not top:
                    return
                del self._items[0]
            self._tidy()
        self._changed()

    def proceed(self) -> None:
        """ "Continue" after a hold: clear it, remove a hold point at the top, and start
        the next entry if nothing is going. The bench is looked at again: not safe holds
        it again."""
        with self._lock:
            if self._closed or self._held is None:
                return
            self._drop_top_hold()
            self._held, self._on = None, True
        self._sync_awake()
        self._changed()
        self._settle(None)

    @property
    def starting(self) -> bool:
        """An entry is being checked or started (popped, its start not yet answered)."""
        with self._lock:
            return self._starting

    def view(self) -> QueueView:
        """A snapshot; never changed."""
        last = self._control.view().request
        with self._lock:
            items = list(self._items)
            on, held = self._on, self._held
            started = self._started
        before = last
        entries = []
        for item in items:
            entries.append(self._entry(item, before))
            if item.kind == "run":
                before = item.request
        waiting = sum(1 for item in items if item.kind == "run")
        return QueueView(
            tuple(entries),
            on,
            started if on else None,
            started + waiting if on else None,
            held,
            on and bool(items) and items[0].kind == "hold",
            waiting,
        )

    def close(self) -> None:
        """Switch off, drop the entries, release the PC. A going run is not stopped
        (the control does that). Idempotent."""
        with self._lock:
            self._closed = True
            self._on, self._held = False, None
            self._items.clear()
            self._started = 0
        self._remove()
        self._remove_free()
        self._sync_awake()
        self._changed()

    # feeding

    def _ended(self, result) -> None:
        """The control's listener: a run is over (a core thread)."""
        with self._lock:
            self._busy = False
        self._settle((result,))

    def _free(self) -> None:
        """The control's listener: it let a run go. A start told "busy" during that
        run's ending listeners has no ending coming: look again."""
        with self._lock:
            if self._starting:
                self._freed = True  # the start in hand looks again when it returns
                return
            if not self._busy:
                return
            self._busy = False
        self._settle(None)

    def _settle(self, ended: tuple | None) -> None:
        """Take the next step: `ended` is `(result,)` of a run that just ended, or
        None. Starts entries while runs end done and nothing holds."""
        while True:
            with self._lock:
                if self._closed or not self._on:
                    return
                if self._starting:
                    if ended is not None:
                        self._late = ended  # the start in progress takes it up
                    return
                if ended is not None:
                    held = _hold_for(ended[0])
                    if held is not None and held[0] == "stopped" and not self._items:
                        held = None  # the last run was stopped: nothing waits, so nothing is held
                    if held is None and self._items and self._items[0].kind == "hold":
                        held = ("point", ())  # the hold stays first, shown
                    if held is not None:
                        self._hold_it(held)
                        break
                    ended = None
                if self._items and self._items[0].kind == "hold":
                    return  # a run goes: its ending turns this hold into a "point"
                if not self._items:
                    self._finish()
                    break
                item = self._items.pop(0)
                self._tidy()
                self._started += 1
                self._starting = True
            raised = None
            try:
                outcome = self._try(item)
            except (
                BaseException
            ) as error:  # an interrupt: the queue holds, then it goes on
                raised = error
                sentence = f"{type(error).__name__}: {error}"
                outcome = "refused", ((), {"": ("error", (sentence,))})
            with self._lock:
                self._starting = False
                late, self._late = self._late, None
                stopped, self._stop_asked = self._stop_asked, False
                dropped, self._dropped = self._dropped, False
                closed = self._closed
                freed, self._freed = self._freed, False
                if stopped and outcome != "started":
                    outcome = "stopped", ()
                if not closed and dropped and outcome != "started":
                    self._started = 0  # the entry in hand went with the clear
                    if self._items:  # added since: they wait for a Continue
                        self._hold_it(("stopped", ()))
                    else:
                        self._finish()
                    outcome = "dropped"
                elif not closed and outcome != "started":
                    self._items.insert(0, item)
                    self._tidy()
                    self._started -= 1
                    if outcome == "busy":
                        # the run's ending has not been called yet, or came while the
                        # start was answered (`late`): it is processed now, never dropped
                        ended = late
                        self._busy = late is None and not freed
                    else:
                        self._hold_it(outcome)
                elif outcome == "started":
                    ended = None if closed else late
            if (stopped or dropped) and outcome == "started" and not closed:
                try:  # the Stop came after the last look: the run just started is stopped
                    self._control.stop()
                except Exception:
                    pass
            if raised is not None:
                self._sync_awake()
                self._changed()
                raise raised
            if closed or outcome not in ("started", "busy"):
                break
            if outcome == "busy" and ended is None and not freed:
                break
            self._changed()
            if ended is None and not (outcome == "busy" and freed):
                return  # told busy, but the control was freed meanwhile: look again
        self._sync_awake()
        self._changed()

    def _try(self, item: _Item):
        """Check the entry at its turn and start it: "started", "busy" (a run goes: its
        ending will call again) or the `held` pair."""
        try:
            if getattr(self._control.view(), "busy", False):
                return "busy"  # the last run's ending is not over: its listener calls again
            _, problems, blockers = self._control.check(item.request)
            if any(b.code == "run-active" for b in blockers) and not problems:
                return "busy"
            if problems or blockers:
                return _refusal(blockers, problems)
            if item.request.confirmation:  # the summary the user saw must still hold
                lines = self._confirm(item.request)
                if lines != item.request.confirmation:
                    return _refusal(
                        (),
                        {"": ("confirm-changed", (item.request.confirmation, lines))},
                    )
            with self._lock:
                if self._dropped:
                    return "dropped"
                if self._stop_asked:
                    return "stopped", ()
            self._changed()  # "Run n of m" is told before the run is: the window never shows the run first
            self._control.start(item.request)
            return "started"
        except StoppedBeforeStart:
            return "stopped", ()  # a Stop pressed while the run was "Starting"
        except RunRefused as error:
            if any(b.code == "run-active" for b in error.blockers):
                return "busy"
            return _refusal(error.blockers, error.problems)
        except Exception as error:
            sentence = f"{type(error).__name__}: {error}"
            return "refused", ((), {"": ("error", (sentence,))})

    def _hold_it(self, held: tuple[str, tuple]) -> None:
        """Under the lock: the queue stops feeding."""
        self._held, self._on = held, False

    def _finish(self) -> None:
        """Under the lock: nothing waits and the last run ended well."""
        self._on, self._started = False, 0

    # helpers

    def _index(self, entry_id: int) -> int | None:
        return next((i for i, x in enumerate(self._items) if x.id == entry_id), None)

    def _tidy(self) -> None:
        """Under lock, after every change of the list: holds that touch become the first
        of them, and no hold stays when no run waits."""
        kept: list[_Item] = []
        for item in self._items:
            if item.kind == "hold" and kept and kept[-1].kind == "hold":
                continue
            kept.append(item)
        if not any(item.kind == "run" for item in kept):
            kept = []
        self._items[:] = kept

    def _drop_top_hold(self) -> None:
        """Under lock: a hold at the top goes (Run and Continue are the Continue)."""
        if self._items and self._items[0].kind == "hold":
            del self._items[0]
            self._tidy()

    def _entries(
        self, items: list[_Item], last: Request | None
    ) -> tuple[QueueEntry, ...]:
        """Under the lock: the entries of these waiting items, as `view` shows them."""
        found = []
        for item in items:
            index = self._items.index(item)
            before = next(
                (x.request for x in reversed(self._items[:index]) if x.kind == "run"),
                last,
            )
            found.append(self._entry(item, before))
        return tuple(found)

    def _entry(self, item: _Item, before: Request | None) -> QueueEntry:
        if item.kind == "hold":
            return QueueEntry(item.id, None, "", (), "hold")
        title, parameters, in_name = self._specs.get(item.ref, (item.ref, (), ()))
        return QueueEntry(
            item.id,
            item.request,
            title,
            _differs(parameters, in_name, item.request, before, self._decls(item.ref)),
            confirmation=item.request.confirmation,
        )

    def _decls(self, ref: str) -> dict:
        """The experiment's roles by name (for the units of settings); {} when unknown."""
        look = getattr(self._control, "spec", None)
        try:
            found = look(ref) if look is not None else None
            return {r.name: r for r in found.roles} if found else {}
        except Exception:
            return {}

    def _spec_of(self, ref: str, *, fresh: bool = False):
        """`(title, parameters, in_name)` of an experiment, from the control's offers
        (looked at once per add, not on every view)."""
        if fresh or ref not in self._specs:
            for offer in self._control.offers():
                if offer.ref == ref and offer.problem is None:
                    self._specs[ref] = (offer.name, offer.parameters, offer.in_name)
                    break
        return self._specs.get(ref)

    def _sync_awake(self) -> None:
        """Hold the PC awake while the queue is on, release it when it is empty,
        held or closed."""
        with self._awake_lock:
            with self._lock:
                want = self._on and not self._closed
            if want and self._hold is None:
                try:
                    hold, _ = self._keep_awake(_AWAKE_WHY, on_lost=lambda why: None)
                except Exception:
                    hold = None
                self._hold = hold if hold is not None else False
            elif not want and self._hold is not None:
                hold, self._hold = self._hold, None
                if hold is not False:
                    try:
                        hold.release()
                    except Exception:
                        pass

    def _changed(self) -> None:
        if self._on_change is None:
            return
        try:
            self._on_change()
        except Exception:
            pass


# reading and checking a series


def _read_series(text: str) -> tuple[list[float], tuple | None]:
    text = str(text).strip()
    if not text:
        return [], ("empty", ())
    if ":" in text:
        return _read_range(text)
    items = [x.strip() for x in text.split(";" if ";" in text else ",")]
    values: list[float] = []
    for item in items:
        number = parse_number(item) if item else None
        if number is None:
            return [], ("not-a-number", (item,))
        values.append(number)
    if len(values) > MAX_SERIES:
        return [], ("too-many", (len(values),))
    return values, None


def _read_range(text: str) -> tuple[list[float], tuple | None]:
    parts = [x.strip() for x in text.split(":")]
    if len(parts) != 3:
        return [], ("bad-range", (text,))
    numbers = []
    for part in parts:
        number = parse_number(part)
        if number is None:
            return [], ("not-a-number", (part,))
        numbers.append(number)
    start, stop, step = numbers
    if step == 0:
        return [], ("step-zero", ())
    steps = (stop - start) / step
    if steps < 0:
        return [], ("step-away", ())
    if steps > 10 * MAX_SERIES:  # no need to count them: far too many
        return [], ("too-many", (int(min(steps, 1e15)) + 1,))
    count = math.floor(steps + _LAND * max(1.0, steps)) + 1
    if count > MAX_SERIES:
        return [], ("too-many", (count,))
    return [_round(start + i * step) for i in range(count)], None


def _round(value: float) -> float:
    return float(f"{value:.12g}") + 0.0


def _fit(values: list[float], spec: Mapping) -> tuple[tuple, tuple | None]:
    """The values as the parameter's type, and the first problem with its bounds."""
    whole = spec["type"] == "int"
    unit = spec.get("unit") or ""
    low, high, choices = spec.get("min"), spec.get("max"), spec.get("choices")
    fitted: list[float | int] = []
    problem = None
    for value in values:
        if whole and value != int(value):
            return (), ("not-an-integer", (value,))
        number = int(value) if whole else value
        fitted.append(number)
        if problem is not None:
            continue
        if low is not None and number < low:
            problem = ("below-min", (number, low, unit))
        elif high is not None and number > high:
            problem = ("above-max", (number, high, unit))
        elif choices is not None and number not in choices:
            problem = ("not-a-choice", (number, tuple(choices), unit))
    return tuple(fitted), problem


def _with(request: Request, values: Mapping[str, object]) -> Request:
    return replace(request, values=dict(values))


def _pick_of(request: Request, role: str, index: str | None) -> Pick | None:
    """The request's pick for a role, or for its `index`-th channel (None: none)."""
    given = (request.roles or {}).get(role)
    if index is None:
        return given if isinstance(given, Pick) else None
    if isinstance(given, (tuple, list)) and int(index) < len(given):
        return given[int(index)]
    return None


def _series_request(request: Request, target: str, value: float | int) -> Request:
    """`request` with `target` (a parameter, or a pick's setting) set to `value`."""
    match = _SETTING.match(target)
    if match is None:
        return _with(request, {**request.values, target: value})
    role, index, setting = match.groups()
    pick = _pick_of(request, role, index)
    changed = replace(pick, settings={**pick.settings, setting: value})
    given = request.roles[role]
    if index is not None:
        given = tuple(changed if i == int(index) else p for i, p in enumerate(given))
    else:
        given = changed
    return replace(request, roles={**request.roles, role: given})


def _hidden(parameters, values: Mapping[str, object], name: str) -> bool:
    """Whether `name`'s `when` does not hold with `values` as they stand."""
    try:
        shown, _ = _check_each(list(parameters), dict(values))
    except Exception:
        return False
    return name not in shown


# what differs


def _normal(spec: Mapping, value: object) -> object:
    if spec.get("type") in ("int", "float") and isinstance(value, str):
        number = parse_number(value)
        if number is not None:
            return (
                int(number)
                if spec["type"] == "int" and number == int(number)
                else number
            )
    return value


def _pick_facts(request: Request, decls: Mapping) -> dict[str, tuple]:
    """What the request picked, as `name -> (value, unit)`: `role` (the channels of a list
    role in order, or the channel of another), `role[i].setting` and `role[i].at_end` (an
    ending the pick names); only what the request says."""
    facts: dict[str, tuple] = {}
    for role, given in (request.roles or {}).items():
        decl = decls.get(role)
        specs = {s["name"]: s for s in decl.settings} if decl is not None else {}
        listed = isinstance(given, (tuple, list))
        picks = list(given) if listed else [given]
        channels = tuple(getattr(p, "channel", None) for p in picks if p is not None)
        facts[role] = (channels if listed else (channels or (None,))[0], None)
        for index, pick in enumerate(picks):
            if pick is None:
                continue
            label = f"{role}[{index}]" if listed else role
            for name, value in dict(getattr(pick, "settings", {}) or {}).items():
                spec = specs.get(name)
                unit = (spec.get("unit") or None) if spec is not None else None
                facts[f"{label}.{name}"] = (
                    _normal(spec, value) if spec is not None else value,
                    unit,
                )
            if getattr(pick, "at_end", None) is not None:
                facts[f"{label}.at_end"] = (pick.at_end, None)
    return facts


def _differs(
    parameters: tuple[Mapping, ...],
    in_name: tuple[str, ...],
    request: Request,
    before: Request | None,
    decls: Mapping | None = None,
) -> tuple[tuple[str, object, str | None], ...]:
    def get(request: Request, spec: Mapping) -> object:
        return _normal(spec, request.values.get(spec["name"], spec.get("default")))

    def line(spec: Mapping) -> tuple[str, object, str | None]:
        return spec["name"], get(request, spec), spec.get("unit") or None

    found = []
    picked: list[
        tuple[str, object, str | None]
    ] = []  # picks, their settings and endings
    if before is not None and before.experiment == request.experiment:
        found = [s for s in parameters if get(request, s) != get(before, s)]
        now = _pick_facts(request, decls or {})
        was = _pick_facts(before, decls or {})
        for name in [*now, *(k for k in was if k not in now)]:
            value, unit = now.get(name, (None, None))
            if value != was.get(name, (None, None))[0]:
                picked.append((name, value, unit or was.get(name, (None, None))[1]))
    if not found and not picked:
        found = [s for s in parameters if s["name"] in in_name]
    if not found and not picked:
        found = list(parameters[:1])
    return tuple(line(spec) for spec in found) + tuple(picked)


# holding


def _said(problem: Mapping) -> str:
    """A problem's message as one text (the first language when it has several)."""
    message = problem.get("message", "")
    if isinstance(message, Mapping):
        message = message.get("en") or next(iter(message.values()), "")
    return str(message)


def _unconfirmed(why: str, problems: Mapping[str, tuple]) -> RunRefused:
    return RunRefused(
        f"The run cannot be added: the summary before it {why}.", problems=problems
    )


def _blocker_text(blocker: Blocker) -> str:
    """`code:detail...`; a kept channel reads `kept:role:channel at value unit`."""
    if blocker.code == "kept" and len(blocker.detail) == 4:
        role, channel, value, unit = blocker.detail
        return f"kept:{role}:{channel} at {value} {unit or ''}".rstrip()
    return ":".join([blocker.code, *(str(x) for x in blocker.detail)])


def _codes(
    blockers: tuple[Blocker, ...] | list[Blocker], problems: Mapping[str, tuple]
) -> list[str]:
    found = [_blocker_text(b) for b in blockers]
    found += [f"{name}:{problem[0]}" for name, problem in problems.items()]
    return found


def _refusal(blockers, problems) -> tuple[str, tuple]:
    reason = "not-safe" if any(b.code == "not-safe" for b in blockers) else "refused"
    return reason, (tuple(blockers), problems)


def _hold_for(result) -> tuple[str, tuple] | None:
    """The hold a run's ending asks for; None after "done". A run that could not be
    made safe holds the queue as not safe whatever its state."""
    if result is None:
        return "failed", ("The run did not begin.",)
    if result.safe is False:
        return "not-safe", tuple(result.not_safe)
    if result.state is RunState.DONE:
        return None
    if result.state is RunState.ABORTED:
        return "stopped", ()
    return "failed", (str(result.error or "The run failed."),)
