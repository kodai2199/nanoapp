"""A queue of runs for one instruments: entries, their order, the next one started after a
clean ending, and a hold with its reason when it must not go on.

`RunQueue` sits on a `RunControl` and starts nothing itself that the control would
refuse: every start goes through `control.check` and `control.start`. It starts the
next entry only after a run that ended "done"; a stop, a failure, a refusal at the
entry's turn, a set of instruments that is not safe or a hold point holds the queue with a
reason, and no run is ever dropped by a hold. Standard library only; no Qt.

`on_change()` is called on core threads (the caller's, or the thread that ended a run):
a window hops threads. A callback that raises is ignored.
"""

from __future__ import annotations

import math
import re
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any

from nanoapp_sdk.spec import ParamSpec
from nanoapp_sdk.values import as_number, parse_number, shown_values

from nanoapp_core import awake
from nanoapp_core.actor import Actor, Effectors, LaneEffectors
from nanoapp_core.errors import Refused, RunRefused, StoppedBeforeStart
from nanoapp_core.formcheck import Pick
from nanoapp_core.runcontrol import CONTROLLER, Described, Request, RunControl
from nanoapp_core.queuestate import (
    EntryOutcome,
    Item,
    KeepAwake,
    Next,
    QAdd,
    QAddHold,
    QAddMany,
    QClear,
    QClose,
    QEnded,
    QFreed,
    QHoldAfter,
    QMove,
    QProceed,
    QRemove,
    QRemoveSeries,
    QRenew,
    QRun,
    QSettle,
    QStop,
    QTake,
    QueueState,
    holds,
    transition,
)
from nanoapp_core.runstate import Reply
from nanoapp_core.wiring import MadeOn, holder_of, same_instrument
from nanoapp_sdk.problem import Problem

__all__ = ["QueueEntry", "QueueView", "RunQueue"]

MAX_SERIES = 200
# a series over the instruments' temperature: each step starts by setting the controller the person
# confirmed and waiting until the temperature holds
TEMPERATURE = "temperature"
_SETTLE_EVERY = 1.0  # seconds between two readings of the temperature
_SEEN = 2.0  # what two readings vouch for between them, at least (s)
# what a step waits for, by name: default, lowest, unit, and the name in each language
_SETTLE = (
    ("tolerance", 0.1, 0, "K", {"en": "Tolerance", "it": "Tolleranza"}),
    ("dwell", 60.0, 0, "s", {"en": "Dwell", "it": "Permanenza"}),
    ("timeout", 1800.0, 1, "s", {"en": "Time limit", "it": "Tempo massimo"}),
)
_SETTLING = "settling"  # what `_try` answers for a step that waits for the temperature
_TARGET = ParamSpec.from_data(
    {"name": TEMPERATURE, "type": "float", "unit": "K", "min": 0}
)
_LAND = 1e-9  # a range lands on its end within this, relative
_SHUT_WAIT = 5.0  # seconds a closing queue waits for its threads
_AWAKE_WHY = "NanoApp is running a queue of experiments"
# a series target that is a pick's setting: `role.setting`, or `role[i].setting`
_SETTING = re.compile(r"^([A-Za-z_]\w*)(?:\[(\d+)\])?\.([A-Za-z_]\w*)$")


@dataclass(frozen=True)
class QueueEntry:
    """One run that waits, or a hold point (`kind` "hold": no request, no title, no
    `differs`). `differs` is `(name, value, unit)` for what differs from the run
    before it (for the first: from the run going or last): parameters, and picks (`role`:
    the channels in order), their settings (`role[i].setting`) and at_end values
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
    and those plus the waiting runs (hold points are not counted); None when off. `waiting` is the number of waiting runs. `held` is a `Problem`, why the queue does not go on:
    `held-stopped`, `held-failed` (`error`: the sentence), `held-point` (the queue reached a
    hold point), `held-refused` and a `held-not-safe` found at a turn's check (`blockers` and
    `problems`, `Problem.to_json()` of what `RunControl.check` returns; a start that raised
    something unexpected is `held-refused` with the problem `error` under ``""``), and
    `held-not-safe` of a run that ended not safe (`names`: `result.not_safe`). `settling` is the
    `settling` problem (`target`, `temperature`) while a step waits for the temperature."""

    entries: tuple[QueueEntry, ...]
    on: bool
    position: int | None
    total: int | None
    held: Problem | None
    hold_after: bool
    waiting: int = 0
    settling: Problem | None = None
    hold: int = 0  # which hold `held` is, for `proceed`


class _Awake(LaneEffectors):
    """Carries out the queue's `KeepAwake` on a lane of its own, which owns the hold."""

    def __init__(self, keep_awake) -> None:
        self._keep_awake = keep_awake
        self._hold = None  # None: not held; False: asked for and refused
        super().__init__("queue-awake")

    def run(self, effect) -> None:
        """A `Reply` is answered here, not behind the hold's work: a caller of the queue never
        waits on a spawn or a release (a stuck one would block the GUI thread). The hold's work
        stays in order on the lane."""
        if isinstance(effect, Reply):
            Effectors.run(self, effect)
        else:
            super().run(effect)

    def handle(self, effect) -> None:
        if not isinstance(effect, KeepAwake):
            return
        if effect.on and self._hold is None:
            try:
                hold, _ = self._keep_awake(_AWAKE_WHY, on_lost=lambda why: None)
            except Exception:
                hold = None
            self._hold = hold if hold is not None else False
        elif not effect.on and self._hold is not None:
            hold, self._hold = self._hold, None
            if hold is not False:
                try:
                    hold.release()
                except Exception:
                    pass


class RunQueue:
    """The queue. Thread-safe: any method may be called while a run ends on another
    thread; an entry is never lost or started twice. Its state is a `QueueState` that
    its own actor moves one event at a time; the thread that triggers a step (a caller,
    or the one ending a run) checks and starts the entry the model hands it, so a start
    that takes long holds nobody else."""

    def __init__(
        self,
        control: RunControl,
        *,
        on_change: Callable[[], None] | None = None,
        keep_awake=awake.keep_awake,
    ) -> None:
        self._control = control
        self._on_change = on_change
        self._series_ids: set[str] = set()  # the ids this queue gave, one per series
        self._settling: Problem | None = None  # a step waits for the temperature
        # the series of the step whose temperature was set last, and that set (`asked`)
        self._heating: tuple[Mapping[str, Any], object] | None = None
        self._dwelt = False  # ... and it has held for its dwell
        self._wake = threading.Event()  # a Stop, a clear or a close ends that wait now
        self._actor = Actor(
            QueueState(),
            _Awake(keep_awake),
            "queue",
            step=transition,
            holds=holds,
        )
        self._remove = control.on_ended(self._ended)
        self._remove_free = control.on_free(self._free)

    def _ask(self, event, *, key: int | None = None, closed=None):
        """The actor's answer; `closed` once it has been shut; KeyError(key) for an entry
        that is not waiting."""
        try:
            return self._actor.ask(event)
        except Refused as error:
            code = error.problem.code if error.problem else None
            if code == "closed":
                return closed
            if code == "unknown-entry":
                raise KeyError(key) from None
            raise

    def _moved(self, before) -> None:
        """Tell `on_change` when the queue is not what it was."""
        if self._actor.snapshot() != before:
            self._changed()

    # adding

    def renew(self) -> int:
        """What was asked for until now (an add's `follow`, a Run's or a Continue's `epoch`) no
        longer switches the queue on: a run is stopped, or started by hand. The new `epoch`."""
        return self._ask(QRenew(), closed=0)

    @property
    def epoch(self) -> int:
        """The number that a Stop, a Clear, a bad ending and `renew` move on."""
        return self._actor.snapshot().epoch

    def add(
        self, request: Request, *, back: bool = False, follow: int | None = None
    ) -> QueueEntry:
        """Line a request up at the end. RunRefused (with `problems`, or a blocker of
        `_accept`'s) when it could not run on whatever instruments; what the instruments lack
        does not refuse. `back`: an entry taken back returns, and is held at its turn
        instead. With `follow` (the `epoch` it was asked for under) the queue goes on with it
        after the run that goes, unless the `epoch` moved on or other entries wait."""
        request = self._stamped(request)
        self._accept(request, back)
        request = replace(request, confirmation=self._confirm(request))
        last = self._control.view().request
        item = self._ask(QAdd(request.experiment, request, follow))
        if item is None:
            raise _closed()
        entries = self._entries([item], last)
        self._followed(follow)
        return entries[0]

    def _followed(self, follow: int | None) -> None:
        """Entries were added: told, then the first is started if that switched the queue on."""
        self._changed()
        if follow is not None:
            self._feed(self._ask(QSettle()))

    def series_values(
        self,
        request: Request,
        parameter: str,
        text: str,
        settle: Mapping[str, object] | None = None,
    ) -> tuple[tuple[float | int, ...], Problem | None]:
        """`(values, problem)` of a series over one numeric parameter. `text` is a
        list ("0,1; 0,2" with ";" when there is one, else ",", see `_two_ways`), or a range
        `from:to:step` (to included when the steps land on it). Problem is
        a `Problem`: unknown-experiment, series-unknown-parameter, not-numeric,
        series-empty, series-not-a-number (`value`), series-ambiguous (`value`, `list`, `decimal`), bad-range, step-zero, step-away,
        series-too-many (`count`), series-not-an-integer (`value`), series-below-min /
        series-above-max / series-not-a-choice (`value`, the bound, `unit`);
        values are still returned for the last four. Over the temperature, `settle` (texts or
        numbers by `tolerance`, `dwell`, `timeout`; a missing one is its default) is read too:
        series-not-a-number (`value`) or settle-below-min (`name`, `min`, `unit`)."""
        spec, problem = self._series_spec(request, parameter)
        if problem is not None:
            return (), problem
        values, problem = _read_series(text)
        if problem is None and self.sets_temperature(request, parameter):
            problem = _read_settle(settle)[1]
        if problem is not None:
            return (), problem
        return _fit(values, spec)

    def _series_spec(
        self, request: Request, parameter: str
    ) -> tuple[ParamSpec | None, Problem | None]:
        """`(spec, problem)` of the numeric field `parameter` of `request`, which a series
        steps: the problems `series_values` reports before it reads the values."""
        found = self._spec_of(request)
        if found is None:
            return None, Problem(
                "unknown-experiment", {"experiment": request.experiment}
            )
        if self._over_temperature(found.parameters, parameter):
            return _TARGET, None
        if _SETTING.match(parameter):
            spec, problem = self._setting_spec(request, parameter)
            if problem is not None:
                return None, problem
        else:
            spec = next((p for p in found.parameters if p.name == parameter), None)
            if spec is None:
                return None, Problem(
                    "series-unknown-parameter", {"parameter": parameter}
                )
            if _hidden(found.parameters, request.values, parameter):
                return None, Problem("series-invalid", {"parameter": parameter})
        if spec.type not in ("int", "float"):
            return None, Problem("not-numeric", {"parameter": parameter})
        return spec, None

    def add_series(
        self,
        request: Request,
        parameter: str,
        text: str,
        *,
        wait_between: bool = False,
        settle: Mapping[str, object] | None = None,
        follow: int | None = None,
        controller: str = "",
        made_on: MadeOn | None = None,
    ) -> tuple[QueueEntry, ...]:
        """One entry per value, in order, each a copy of `request` with it, checked and
        confirmed on its own: all or none; the case of `repeat_series` with one run. With
        `wait_between`, a hold point sits between each two runs. `follow` as for `add`.
        Returns the run entries only. Over the temperature, `controller` is the channel that
        sets it (`controller_problem`), `made_on` the instrument it was confirmed on.
        RunRefused (`problems` names the parameter) for what `series_values` reports, or for
        the other values of the request."""
        return self._series(
            [request],
            (),
            parameter,
            text,
            wait_between,
            settle,
            follow,
            controller,
            made_on,
        )

    def repeat_series(
        self,
        ids: Sequence[int],
        parameter: str,
        text: str,
        *,
        wait_between: bool = False,
        settle: Mapping[str, object] | None = None,
        controller: str = "",
        made_on: MadeOn | None = None,
    ) -> tuple[QueueEntry, ...]:
        """The waiting runs `ids` replaced by one block per value, in their queue order, each
        run with `parameter` set to the value (the blocks where the first run was); with
        `wait_between`, a hold point sits between two blocks. All or none, at most `MAX_SERIES`
        runs in all. Returns the run entries only. KeyError when an id is not a waiting run;
        RunRefused as for `add_series` (`series-too-many` counts the runs in all).
        `controller` and `made_on` as there."""
        chosen = self._selected(ids)
        return self._series(
            [item.request for item in chosen],
            tuple(item.id for item in chosen),
            parameter,
            text,
            wait_between,
            settle,
            controller=controller,
            made_on=made_on,
        )

    def shared_targets(self, ids: Sequence[int]) -> tuple[str, ...]:
        """The numeric parameters a series can step in every one of the waiting runs `ids`
        (not hidden in any, and in one unit), in the first run's order. KeyError for an id that is not a
        waiting run."""
        both: list[tuple] | None = None
        for item in self._selected(ids):
            found = self._spec_of(item.request)
            names = [
                (p.name, p.unit)
                for p in (found.parameters if found else ())
                if p.type in ("int", "float")
                and not _hidden(found.parameters, item.request.values, p.name)
            ]
            both = names if both is None else [n for n in both if n in names]
        shared = None if both is None else [name for name, _ in both]
        if shared is not None and TEMPERATURE not in shared and self.controllers():
            shared.append(TEMPERATURE)
        return tuple(shared or ())

    def controllers(self) -> tuple[str, ...]:
        """The instruments' temperature-controller channels: none, and temperature is not
        offered as a series target."""
        look = getattr(self._control, "channels_of", None)
        return tuple(look(CONTROLLER.kind)) if look is not None else ()

    def controller_problem(
        self, requests: Sequence[Request], channel: str, limits: bool = True
    ) -> Problem | None:
        """Why a series over temperature of `requests` cannot be driven by `channel`: none
        chosen (never picked here), no controller, taken by a role of one of them, or without
        its limits (`limits` false: the dialog says that on the controller's row)."""
        if not channel:
            facts = {"role": dict(CONTROLLER.label), "kind": CONTROLLER.kind}
            return Problem("missing-role", facts)
        if not self._is_controller(channel):
            return Problem("not-on-instruments", {"channels": [channel]})
        current = getattr(self._control, "channel_key", str)
        for request in requests:
            found = self._spec_of(request)
            kinds = {r.name: r.kind for r in found.roles} if found else {}
            for role, picks in (request.roles or {}).items():
                for pick in picks if isinstance(picks, (tuple, list)) else (picks,):
                    if pick is None:
                        continue
                    taken = current(pick.channel)
                    # the run's own controller role on this channel is this controller
                    if kinds.get(role) == CONTROLLER.kind and taken == current(channel):
                        continue
                    if holder_of({taken: role}, current(channel)) is not None:
                        return Problem("used-twice", {"channel": channel})
        look = getattr(self._control, "unlimited", None)
        return look(channel) if limits and look is not None else None

    def _is_controller(self, channel: str) -> bool:
        current = getattr(self._control, "channel_key", str)
        return current(channel) in self.controllers()

    def series_runs(
        self, requests: Sequence[Request], parameter: str, steps: int
    ) -> int:
        """How many runs a series of `steps` values over `requests` queues in all."""
        return steps * len(requests)

    def sets_temperature(self, request: Request, parameter: str) -> bool:
        """Whether a series of `request` over `parameter` sets the instruments' temperature."""
        found = self._spec_of(request)
        return found is not None and self._over_temperature(found.parameters, parameter)

    def _over_temperature(self, parameters, parameter: str) -> bool:
        """Whether `parameter` means the instruments' temperature (the run has no parameter of
        that name, and the instruments have a controller)."""
        return (
            parameter == TEMPERATURE
            and bool(self.controllers())
            and all(p.name != TEMPERATURE for p in parameters)
        )

    def remove_series(self, series: str) -> int:
        """Drop the runs of series `series` that still wait, and the hold points between its
        steps; returns how many runs. KeyError when none waits."""
        count = self._ask(QRemoveSeries(series), key=series)
        if count is None:
            raise KeyError(series)
        self._drop_heating()
        self._changed()
        return count

    def _selected(self, ids: Sequence[int]) -> list[Item]:
        """The waiting runs `ids`, in queue order; KeyError for one that is not."""
        items = self._actor.snapshot().items
        waiting = {item.id for item in items if item.kind == "run"}
        for entry_id in ids:
            if entry_id not in waiting:
                raise KeyError(entry_id)
        return [item for item in items if item.id in set(ids)]

    def _series(
        self,
        requests: list[Request],
        replaced: tuple[int, ...],
        parameter: str,
        text: str,
        wait_between: bool,
        settle: Mapping[str, object] | None,
        follow: int | None = None,
        controller: str = "",
        made_on: MadeOn | None = None,
    ) -> tuple[QueueEntry, ...]:
        """Add `requests` once per value of `parameter` (a block each), where the waiting
        runs `replaced` were. Over the temperature, every run of a step carries what its wait
        needs: `settle` and the `controller` (one may be removed, or moved, without the rest)."""
        requests = [self._stamped(request) for request in requests]
        fitted = []
        for request in requests:
            values, problem = self.series_values(request, parameter, text, settle)
            if problem is not None:
                raise _series_refused(parameter, problem)
            fitted.append(values)
        if not fitted[0]:
            raise _series_refused(
                parameter, Problem("series-empty"), "The series is empty."
            )
        count = self.series_runs(requests, parameter, len(fitted[0]))
        if count > MAX_SERIES:
            raise _series_refused(
                parameter, Problem("series-too-many", {"count": count})
            )
        spec, _ = self._series_spec(requests[0], parameter)
        for request in requests:  # two copies may declare it in two units
            if self._series_spec(request, parameter)[0].unit != spec.unit:
                raise _series_refused(
                    parameter, Problem("series-invalid", {"parameter": parameter})
                )
        heat = self.sets_temperature(requests[0], parameter)
        if not heat and any("settle" in (r.series or {}) for r in requests):
            # one series a run: the new one would take the temperature away
            raise _series_refused(parameter, Problem("series-temperature-step"))
        if heat and (problem := self.controller_problem(requests, controller)):
            raise _series_refused(parameter, problem)
        series = self._new_series_id()
        built = []
        for step, value in enumerate(fitted[0], 1):
            block = {
                "id": series,
                "step": step,
                "of": len(fitted[0]),
                "value": {"name": parameter, "unit": spec.unit or "", "set": value},
            }
            if heat:
                wait = {"channel": controller, **_read_settle(settle)[0]}
                block["settle"] = wait
            for request, values in zip(requests, fitted):
                each = (
                    request
                    if heat
                    else _series_request(request, parameter, values[step - 1])
                )
                if heat:
                    own = self._own_record(each)
                    each = replace(each, made_on=_both(parameter, own, made_on))
                built.append(replace(each, series=block))
        for each in built:
            try:  # all checked before any is confirmed
                self._accept(each)
            except RunRefused as error:
                raise RunRefused(
                    f"The series cannot be added: {parameter} = "
                    f"{each.series['value']['set']}: "
                    + str(error).removeprefix("The run cannot be added: "),
                    error.blockers,
                    error.problems,
                ) from error
        built = [replace(each, confirmation=self._confirm(each)) for each in built]
        last = self._control.view().request
        items = self._ask(
            QAddMany(
                tuple((each.experiment, each) for each in built),
                wait_between,
                len(requests),
                replaced,
                series,
                follow,
            ),
            key=replaced[0] if replaced else None,
        )
        if items is None:
            raise _closed()
        entries = self._entries([x for x in items if x.kind == "run"], last)
        self._drop_heating()
        self._followed(follow)
        return entries

    def _new_series_id(self) -> str:
        """The time the series was made, as the spec shows ("2026-12-09T15-02-11"); `-2`,
        `-3`... when this queue made another in the same second."""
        stamp = time.strftime("%Y-%m-%dT%H-%M-%S")
        found, n = stamp, 1
        while found in self._series_ids:
            n += 1
            found = f"{stamp}-{n}"
        self._series_ids.add(found)
        return found

    def _accept(self, request: Request, back: bool = False) -> None:
        _, problems, blockers = self._control.check(request)
        never = {"unknown-experiment", "bad-details"}  # no instruments cure these
        if not back:
            never |= {"form-outdated", "driver-replaced"}
        unknown = tuple(b for b in blockers if b.code in never)
        if problems or unknown:
            raise RunRefused(
                "The run cannot be added: "
                + "; ".join(_codes(unknown, problems))
                + ".",
                unknown,
                problems,
            )

    def _confirm(self, request: Request) -> tuple:
        """The lines `RunControl.confirm` gives for `request`, asked once; () without asking
        when the control cannot confirm or the experiment's manifest block does not declare
        `confirm` (nothing is started for it, and a pick the instruments cannot take yet is the
        queue's blocker to hold at, not a refusal). An experiment the control has no block
        for is asked. RunRefused with the reason (`problems` "" or the field, code
        `confirm-failed`, `confirm-error` or `confirm-problem`) when the summary raises, times
        out or reports problems: nothing is added then."""
        ask = getattr(self._control, "confirm", None)
        if ask is None:
            return ()
        spec = self._block(request)
        if spec is not None and not spec.confirm:
            return ()
        try:
            answer = ask(request)
        except Exception as error:
            raise _unconfirmed(
                f"it could not be made ({error})",
                {"": Problem("confirm-failed", {"detail": str(error)})},
            ) from error
        try:  # an answer that is not a ConfirmResult is a refusal, not a crash
            failure = getattr(answer, "error", None)
            if failure:
                kind, text = failure.get("type", ""), failure.get("message", "")
                raise _unconfirmed(
                    f"it could not be made ({kind}: {text})",
                    {"": Problem("confirm-error", {"kind": kind, "text": text})},
                )
            said: dict[str, list[str]] = {}
            for item in getattr(answer, "problems", None) or ():
                said.setdefault(item.get("field") or "", []).append(_said(item))
            if said:
                raise _unconfirmed(
                    "it reports: "
                    + "; ".join(t for lines in said.values() for t in lines),
                    {
                        at: Problem("confirm-problem", {"lines": lines})
                        for at, lines in said.items()
                    },
                )
            return tuple(answer.lines)
        except RunRefused:
            raise
        except Exception as error:
            raise _unconfirmed(
                f"it could not be made (the answer is malformed: {error})",
                {
                    "": Problem(
                        "confirm-error", {"kind": "malformed", "text": str(error)}
                    )
                },
            ) from error

    def _setting_spec(
        self, request: Request, target: str
    ) -> tuple[Mapping | None, Problem | None]:
        """`(spec, problem)` of a pick's setting named `role[i].setting`: series-invalid when the
        setting is unknown, the pick is not made, or its `when` does not hold in the request as
        it stands."""
        role, index, setting = _SETTING.match(target).groups()
        found = self._spec_of(request)
        decl = None
        if found is not None:
            decl = next((r for r in found.roles if r.name == role), None)
        spec = None
        if decl is not None and (decl.shape == "list") == (index is not None):
            spec = next((s for s in decl.settings if s.name == setting), None)
        if spec is None:
            return None, Problem("series-invalid", {"target": target})
        pick = _pick_of(request, role, index)
        if pick is None:
            return None, Problem("series-invalid", {"target": target.partition(".")[0]})
        try:
            shown = shown_values(decl.settings, dict(pick.settings), form=False)
        except Exception:
            shown = {setting: None}
        if setting not in shown:
            return None, Problem("series-invalid", {"parameter": target})
        return spec, None

    def add_hold(self, before: int) -> QueueEntry:
        """A hold point just above the waiting run `before`; the one already
        there when there is one. KeyError when `before` is not a waiting run."""
        known = {x.id for x in self._actor.snapshot().items}
        item = self._ask(QAddHold(before), key=before)
        if item is None:
            raise KeyError(before)
        if item.id not in known:
            self._changed()
        return self._entry(item, None)

    # list

    def move(self, entry_id: int, by: int) -> None:
        """Move an entry up (-1) or down (+1); clamps at the ends. KeyError when it is
        not waiting (the caller's list is stale)."""
        before = self._actor.snapshot()
        if self._ask(QMove(entry_id, by), key=entry_id) is None:
            raise KeyError(entry_id)
        self._moved(before)

    def remove(self, entry_id: int) -> None:
        """Drop an entry. KeyError when it is not waiting (the caller's list is stale)."""
        if self._ask(QRemove(entry_id), key=entry_id) is None:
            raise KeyError(entry_id)
        self._drop_heating()
        self._changed()

    def take(self, entry_id: int) -> Request:
        """ "Edit": the entry leaves the queue and its request comes back to the form.
        KeyError when it is not a waiting run (a hold point's id included)."""
        item = self._ask(QTake(entry_id), key=entry_id)
        if item is None:
            raise KeyError(entry_id)
        self._drop_heating()
        self._changed()
        return replace(item.request, confirmation=())

    def clear(self) -> None:
        """Drop what waits (and the hold, as there is nothing left to hold). A going run is
        never touched; the queue switches itself off when it ends. An entry being checked or
        started at the moment is dropped too: it does not start (one that already did is
        stopped). A temperature step held as not settled may still be on its way: it ends too."""
        self._ask(QClear())
        self._drop_heating()
        self._wake.set()
        self._changed()

    # going

    def run(self, seen: int = 0, epoch: int | None = None) -> None:
        """Switch on: start the first entry now when nothing is going, else when the
        going run ends "done". After a hold, the same as `proceed`. When the queue is off, a
        hold point at the top goes first (pressing Run is Continue, on the hold `seen`); while it is on,
        a hold at the top is "Hold after this run" and stays. With `epoch`, nothing once that
        moved on."""
        before = self._actor.snapshot()
        if before.held is not None:
            return self.proceed(seen, epoch)
        self._ask(QRun(settle=False, epoch=epoch))
        self._moved(before)
        self._feed(self._ask(QSettle()))

    def stop(self) -> bool:
        """A Stop pressed with no run to stop: in the gap between two runs (the queue on
        and the control with none going). The queue holds as "stopped", entries kept; an
        entry being checked at the moment is not started. True when it did; False when the
        queue is off or closed (a going run is stopped by the control, not by this)."""
        before = self._actor.snapshot()
        stopped = self._ask(QStop(), closed=False)
        self._wake.set()
        self._moved(before)
        return stopped is True

    def hold_after(self, on: bool) -> None:
        """ "Hold after this run": a hold point at the top of the list, so the queue
        holds ("point") once the going run is done; or no longer does. Nothing when
        no run waits."""
        before = self._actor.snapshot()
        self._ask(QHoldAfter(on))
        self._moved(before)

    def proceed(self, seen: int, epoch: int | None = None) -> None:
        """ "Continue" on the hold `seen` (`QueueView.hold`): clear it, remove the hold point
        at the top, and start the next entry if nothing is going. The instruments are looked at
        again: not safe holds it again. Another hold than `seen` stays as it is; `epoch` as
        for `run`."""
        before = self._actor.snapshot()
        if before.held is None or seen != before.hold:
            return
        accepted = None
        if (changed := _changed_lines(before.held)) is not None:
            key, lines = changed  # shown on this hold, so they are what is accepted
            for item in before.items:
                if item.id == key:
                    accepted = key, replace(item.request, confirmation=lines)
        self._ask(QProceed(seen=seen, settle=False, accepted=accepted, epoch=epoch))
        self._moved(before)
        self._feed(self._ask(QSettle()))

    @property
    def starting(self) -> bool:
        """An entry being checked or started (popped, start not yet answered)."""
        return self._actor.snapshot().feeding is not None

    def view(self) -> QueueView:
        """A snapshot; never changed."""
        last = self._control.view().request
        queue = self._actor.snapshot()
        items = list(queue.items)
        entries = self._entries(items, last, items)
        waiting = sum(1 for item in items if item.kind == "run")
        return QueueView(
            entries,
            queue.on,
            queue.started if queue.on else None,
            queue.started + waiting if queue.on else None,
            queue.held,
            queue.on and bool(items) and items[0].kind == "hold",
            waiting,
            self._settling,
            queue.hold,
        )

    def close(self) -> None:
        """Switch off, drop entries, release the PC. A going run is not stopped
        (the control does that). Idempotent."""
        self._remove()
        self._remove_free()
        self._ask(QClose())
        self._wake.set()
        self._changed()
        self._shut()

    def _shut(self) -> None:
        """End the actor once the queue is closed and no start is in hand (that start's
        thread ends it when its answer comes)."""
        queue = self._actor.snapshot()
        if queue.closed and queue.feeding is None:
            self._actor.close(_SHUT_WAIT)

    # feeding

    def _ended(self, result) -> None:
        """The control's listener: the run is over (a core thread)."""
        before = self._actor.snapshot()
        gave = self._ask(QEnded(result))
        self._feed(gave, before)

    def _free(self) -> None:
        """The control's listener: it lets the run go. A start told "busy" during the
        run's ending listeners has no ending coming: look again."""
        before = self._actor.snapshot()
        gave = self._ask(QFreed())
        self._feed(gave, before)

    def _feed(self, gave: Next | None, before=None) -> None:
        """Check and start the entries the model hands over, one at a time, on this
        thread: each answer says what is next. An interrupt is held back until its answer
        is in (the queue holds, then it goes on). `before` is the queue when the step
        began: told when the step changed it and handed nothing over."""
        if before is not None and (gave is None or gave.item is None):
            self._moved(before)
        raised = None
        while gave is not None and gave.item is not None:
            item = gave.item
            try:
                outcome = self._try(item)
            except (
                BaseException
            ) as error:  # an interrupt: the queue holds, then it goes on
                raised = error
                sentence = f"{type(error).__name__}: {error}"
                outcome = _refusal((), {"": Problem("error", {"detail": sentence})})
            if outcome == _SETTLING:  # the wait's thread answers, and goes on
                break
            gave = self._answer(item, outcome)
            if raised is not None:
                self._shut()
                raise raised
        self._shut()

    def _answer(self, item: Item, outcome) -> Next | None:
        """Tell the model how `item`'s start went; what it hands over next."""
        if isinstance(outcome, str):
            event = EntryOutcome(item.id, outcome)
        else:
            event = EntryOutcome(item.id, "held", outcome)
        gave = self._ask(event)
        if gave is not None and gave.stop:
            try:  # a Stop came after the last look: the run just started is stopped
                self._control.stop()
            except Exception:
                pass
        self._changed()
        return gave

    def _wait(self, item: Item, there: bool) -> None:
        """A step's wait, on a thread of its own: read the temperature until it has stayed
        within `tolerance` of the step's value for `dwell` seconds, the set point arrived, then start the entry. The
        queue holds when `timeout` passes first; a Stop, a clear or a close ends the wait
        (the start then answers for it)."""
        try:
            try:
                outcome = self._hold_temperature(item.request.series, there)
            finally:
                self._control.leave_temperature()
            if outcome is None:
                outcome = self._try(item, settled=True)
        except Exception as error:
            sentence = f"{type(error).__name__}: {error}"
            outcome = _refusal((), {"": Problem("error", {"detail": sentence})})
        self._settling = None
        gave = self._answer(item, outcome)
        self._drop_heating()  # cleared as the time ran out
        self._feed(gave)

    def _is_set(self, series: Mapping[str, Any]) -> bool:
        """The queue set the temperature of this step, and nobody has set the controller since."""
        if self._heating is None or not _same_step(self._heating[0], series):
            return False
        return self._control.asked(series["settle"]["channel"]) == self._heating[1]

    def _drop_heating(self) -> None:
        """The last run of the step the queue set a temperature for left the list before it was
        reached (its wait had timed out): the temperature is given up with it."""
        heating, queue = self._heating, self._actor.snapshot()
        if heating is None or queue.feeding is not None:  # its wait answers for it
            return
        if not any(
            i.kind == "run" and _same_step(i.request.series, heating[0])
            for i in queue.items
        ):
            self._leave_temperature()

    def _leave_temperature(self) -> None:
        """The step is given up: the set point goes no further (at its rate it may take many
        minutes more)."""
        heating, self._heating = self._heating, None
        if heating is None:  # given up on another thread
            return
        series, asked = heating
        try:
            self._control.stop_temperature(series["settle"]["channel"], asked)
        except Refused:  # the instruments close, or go to zero
            pass

    def _hold_temperature(
        self, series: Mapping[str, Any], there: bool
    ) -> Problem | None:
        """None once the temperature has held (or the wait was ended); else the hold of a
        timeout. `there`: it had held for the run before and nobody set it since, so there is
        no second dwell, unless it is read away from the step's value."""
        settle, target = series["settle"], series["value"]["set"]
        began, held = time.monotonic(), None  # how long new readings said it is there
        # the last reading's own time, when it was new here, and the shortest time between two
        read, fresh, usual = None, began, math.inf
        while True:
            reading, at = self._control.temperature(settle["channel"])
            now = time.monotonic()
            new, counts = at != read, 0.0
            if new and read is not None:
                # a read that hung, or a computer that slept, saw nothing meanwhile
                gap = now - fresh
                counts = min(gap, _SEEN if usual == math.inf else max(_SEEN, 2 * usual))
                usual = min(usual, gap)
            if new:
                read, fresh = at, now
            if reading is not None and abs(reading - target) > settle["tolerance"]:
                held, there = None, False
            elif reading is None or self._control.walking(settle["channel"]):
                held = None  # on its way (or sent once more): no run can start yet
            elif new:
                held = 0.0 if held is None else held + counts
            self._settling = Problem(
                "settling", {"target": target, "temperature": _say(reading)}
            )
            self._changed()
            queue = self._actor.snapshot()
            if queue.closed:
                return None
            if queue.stop_asked or queue.dropped:
                self._leave_temperature()
                return None
            gone = self._control.unconnected(settle["channel"])
            if gone is not None:  # before the dwell: a last reading could finish it
                lost = Problem("temperature-lost", {"instrument": gone})
                return _refusal((), {"": lost})
            if not self._is_set(series):  # set by hand: the reading may not show it yet
                other = Problem("temperature-set", {"target": target})
                return _refusal((), {"": other})
            if held is not None and (there or held >= settle["dwell"]):
                self._dwelt = True
                return None
            if now - began >= settle["timeout"]:
                return Problem(
                    "held-failed", {"error": _not_settled(reading, target, settle)}
                )
            self._wake.wait(_SETTLE_EVERY)
            self._wake.clear()

    def _try(self, item: Item, *, settled: bool = False):
        """Check the entry at its turn and start it: "started", "busy" (a run goes: its
        ending will call again), "settling" (a step sets the temperature and waits for it: a
        thread answers) or a `held` pair."""
        request = item.request
        try:
            if getattr(self._control.view(), "busy", False):
                return "busy"  # the last run's ending is not over: its listener calls again
            _, problems, blockers = self._control.check(request)
            heats = not settled and "settle" in (request.series or {})
            ours = heats and self._is_set(request.series)
            if ours and self._control.walking(request.series["settle"]["channel"]):
                # its own walk, after a time-out: Continue waits for it again
                blockers = [b for b in blockers if b.code != "instruments-busy"]
            if any(b.code == "run-active" for b in blockers) and not problems:
                return "busy"
            if any(b.code == "form-outdated" for b in blockers):
                return _refusal((), {"": Problem("entry-changed")})
            if problems or blockers:
                return _refusal(blockers, problems)
            settle = (request.series or {}).get("settle")
            if settle and not self._is_controller(channel := settle["channel"]):
                gone = Problem("not-on-instruments", {"channels": [channel]})
                return _refusal((), {"": gone})
            if request.confirmation:  # the summary the user saw must still hold
                lines = self._confirm(request)
                if lines != request.confirmation:
                    return _refusal(
                        (),
                        {
                            "": Problem(
                                "confirm-changed",
                                {
                                    "entry": item.id,
                                    "shown": request.confirmation,
                                    "now": lines,
                                },
                            )
                        },
                    )
            queue = self._actor.snapshot()
            if queue.dropped or queue.closed:
                return "dropped"
            if queue.stop_asked:
                return Problem("held-stopped")
            if heats:  # sent even if it is there: its panel may have changed it
                series, there = request.series, ours and self._dwelt
                asked = self._control.set_temperature(
                    series["settle"]["channel"],
                    series["value"]["set"],
                    request.made_on,
                )
                self._heating, self._dwelt = (series, asked), False
                threading.Thread(
                    target=self._wait, args=(item, there), daemon=True
                ).start()
                return _SETTLING
            if settled and not self._is_set(request.series):  # set since the wait ended
                target = request.series["value"]["set"]
                other = Problem("temperature-set", {"target": target})
                return _refusal((), {"": other})
            self._changed()  # "Run n of m" is told before the run is: the window never shows a run first
            self._control.start(request)
            return "started"
        except StoppedBeforeStart:
            return Problem(
                "held-stopped"
            )  # a Stop pressed while the run was "Starting"
        except RunRefused as error:
            if any(b.code == "run-active" for b in error.blockers):
                return "busy"
            return _refusal(error.blockers, error.problems)
        except Refused as error:
            if (
                error.problem is not None
            ):  # the runner's own refusal: its code and facts
                return _refusal((), {"": error.problem})
            sentence = f"{type(error).__name__}: {error}"
            return _refusal((), {"": Problem("error", {"detail": sentence})})
        except Exception as error:
            sentence = f"{type(error).__name__}: {error}"
            return _refusal((), {"": Problem("error", {"detail": sentence})})

    # helpers

    def _entries(
        self, items: list[Item], last: Request | None, waiting: list[Item] | None = None
    ) -> tuple[QueueEntry, ...]:
        """The entries `items` make, each against the run before it in `waiting` (the first
        against `last`); an item no longer waiting is told against `last`."""
        if waiting is None:
            waiting = list(self._actor.snapshot().items)
        found = []
        for item in items:
            before = last
            if item in waiting:
                index = waiting.index(item)
                before = next(
                    (x.request for x in reversed(waiting[:index]) if x.kind == "run"),
                    last,
                )
            found.append(self._entry(item, before))
        return tuple(found)

    def _entry(self, item: Item, before: Request | None) -> QueueEntry:
        if item.kind == "hold":
            return QueueEntry(item.id, None, "", (), "hold")
        found = item.request.described or Described(item.ref, (), ())
        return QueueEntry(
            item.id,
            item.request,
            found.title,
            _differs(
                found.parameters,
                found.in_name,
                item.request,
                before,
                self._decls(item.request),
            ),
            confirmation=item.request.confirmation,
        )

    def _block(self, request: Request):
        """The manifest block of the experiment `request` asks for; None when unknown or the
        control has none."""
        look = getattr(self._control, "spec", None)
        return None if look is None else look(request.experiment)

    def _decls(self, request: Request) -> dict:
        """The experiment's roles by name (for the units of settings); {} when unknown."""
        found = request.described
        return {r.name: r for r in found.roles} if found else {}

    def _stamped(self, request: Request) -> Request:
        """`request` with the description its numbers were typed under, kept from the moment
        it is added: whatever the plugin says later."""
        if request.described is not None:
            return request
        return replace(request, described=self._read(request))

    def _own_record(self, request: Request) -> MadeOn | None:
        """The record of `request` for the instruments its roles use: a series repeated on
        another controller no longer depends on the old one."""
        if request.made_on is None or request.roles is None:  # which it uses: not said
            return request.made_on
        current = getattr(self._control, "channel_key", str)
        used = {current(c).partition(":")[0] for c in request.picked()}
        return {
            written: held
            for written, held in request.made_on.items()
            if current(written + ":").partition(":")[0] in used
        }

    def _read(self, request: Request) -> Described | None:
        """The experiment of `request` as its plugin declares it now."""
        block = self._block(request)
        if block is None:
            return None
        return Described(block.name, block.parameters, block.in_name, block.roles)

    def _spec_of(self, request: Request) -> Described | None:
        """What `request` was typed under; for one not added yet, what is declared now."""
        return request.described or self._read(request)

    def _changed(self) -> None:
        if self._on_change is None:
            return
        try:
            self._on_change()
        except Exception:
            pass


# reading and checking a series


def _read_settle(given: Mapping[str, object] | None) -> tuple[dict, Problem | None]:
    """`(settle, problem)`: what a step waits for, from the texts or numbers `given`; the first
    problem (series-not-a-number, settle-below-min) with the defaults for what it left."""
    found: dict[str, float] = {}
    problem = None
    for name, default, low, unit, label in _SETTLE:
        text = (given or {}).get(name, default)
        number = parse_number(text) if isinstance(text, str) else float(text)
        found[name] = default if number is None else number
        if problem is None and number is None:
            problem = Problem("series-not-a-number", {"value": text})
        elif problem is None and number < low:
            problem = Problem(
                "settle-below-min", {"name": label, "min": low, "unit": unit}
            )
    # the dwell begins after the limit's time does: it could never be over
    if problem is None and found["timeout"] <= found["dwell"]:
        problem = Problem("settle-limit", {"dwell": found["dwell"]})
    return found, problem


def _say(temperature: float | None) -> dict[str, str] | None:
    """A temperature to a tenth of a kelvin, in each language (Italian has the comma)."""
    if temperature is None:
        return None
    text = f"{temperature:.1f}"
    return {"en": text, "it": text.replace(".", ",")}


def _same_step(one: Mapping[str, Any] | None, other: Mapping[str, Any]) -> bool:
    return one is not None and all(one.get(k) == other[k] for k in ("id", "step"))


def _not_settled(
    temperature: float | None, target: float, settle: Mapping[str, float]
) -> dict[str, str]:
    """Why a step's wait ended: the temperature never stayed within `tolerance` of `target`
    ("79.2 K, not within 0.1 K of 80 K after 30 min"), in each language."""
    timeout = settle["timeout"]
    after = f"{timeout / 60:g} min" if timeout >= 60 else f"{timeout:g} s"
    now = _say(temperature) or {"en": "?", "it": "?"}
    tolerance = f"{settle['tolerance']:g}"
    return {
        "en": f"{now['en']} K, not within {tolerance} K of {target:g} K after {after}",
        "it": f"{now['it']} K, non entro {tolerance.replace('.', ',')} K da "
        f"{f'{target:g}'.replace('.', ',')} K dopo {after}",
    }


def _series_refused(parameter: str, problem: Problem, sentence: str = "") -> RunRefused:
    return RunRefused(
        sentence or f"The series cannot be added: {parameter}: {problem.code}.",
        problems={parameter: problem},
    )


def _read_series(text: str) -> tuple[list[float], Problem | None]:
    text = str(text).strip()
    if not text:
        return [], Problem("series-empty")
    if ":" in text:
        return _read_range(text)
    items = [x.strip() for x in text.split(";" if ";" in text else ",")]
    values: list[float] = []
    for item in items:
        number = parse_number(item) if item else None
        if number is None:
            return [], Problem("series-not-a-number", {"value": item})
        values.append(number)
    if ";" not in text and (problem := _two_ways(text, items)):
        return [], problem
    if len(values) > MAX_SERIES:
        return [], Problem("series-too-many", {"count": len(values)})
    return values, None


def _two_ways(text: str, items: list[str]) -> Problem | None:
    """A series never guesses: commas with no space after them are a list only when there are
    three numbers or more and every comma is like that, or when every number has its point.
    Else both ways to write what was typed. "1,000,000" is no list: 000 is a thousands group."""
    if all("." in item for item in items):
        return None
    grouped = any(re.match(r"0\d", item) for item in items[1:])
    after = text.split(",")[1:]
    tight = [not raw[0].isspace() for raw in after]
    if not any(tight) or (all(tight) and len(tight) > 1 and not grouped):
        return None
    decimal = items[0]
    for is_tight, item in zip(tight, items[1:]):
        decimal += ("." if is_tight else "; ") + item
    reads = all(parse_number(one) is not None for one in decimal.split("; "))
    facts = {"value": text, "list": "; ".join(items)}
    return Problem("series-ambiguous", facts | {"decimal": decimal if reads else None})


def _read_range(text: str) -> tuple[list[float], Problem | None]:
    parts = [x.strip() for x in text.split(":")]
    if len(parts) != 3:
        return [], Problem("bad-range", {"text": text})
    numbers = []
    for part in parts:
        number = parse_number(part)
        if number is None:
            return [], Problem("series-not-a-number", {"value": part})
        numbers.append(number)
    start, stop, step = numbers
    if step == 0:
        return [], Problem("step-zero")
    steps = (stop - start) / step
    if steps < 0:
        return [], Problem("step-away")
    if steps > 10 * MAX_SERIES:  # no need to count them: far too many
        return [], Problem("series-too-many", {"count": int(min(steps, 1e15)) + 1})
    count = math.floor(steps + _LAND * max(1.0, steps)) + 1
    if count > MAX_SERIES:
        return [], Problem("series-too-many", {"count": count})
    return [_round(start + i * step) for i in range(count)], None


def _round(value: float) -> float:
    return float(f"{value:.12g}") + 0.0


def _fit(values: list[float], spec: ParamSpec) -> tuple[tuple, Problem | None]:
    """The values as the parameter's type, and the first problem with its bounds."""
    whole = spec.type == "int"
    unit = spec.unit or ""
    low, high, choices = spec.min, spec.max, spec.choices
    fitted: list[float | int] = []
    problem = None
    for value in values:
        if whole and value != int(value):
            return (), Problem("series-not-an-integer", {"value": value})
        number = int(value) if whole else value
        fitted.append(number)
        if problem is not None:
            continue
        if low is not None and number < low:
            problem = Problem(
                "series-below-min", {"value": number, "min": low, "unit": unit}
            )
        elif high is not None and number > high:
            problem = Problem(
                "series-above-max", {"value": number, "max": high, "unit": unit}
            )
        elif choices is not None and number not in choices:
            problem = Problem(
                "series-not-a-choice",
                {"value": number, "choices": list(choices), "unit": unit},
            )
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


def _both(
    parameter: str, own: MadeOn | None, controller: MadeOn | None
) -> MadeOn | None:
    """The run's record with the controller's. One name in both must say one instrument: the
    series is refused, neither record wins. None, the caller's own, when neither has one."""
    if own is None and controller is None:
        return None
    on = dict(own or {})
    for name, held in (controller or {}).items():
        if name in on and not same_instrument(on[name], held):
            problem = Problem("instrument-replaced", {"instrument": name})
            raise _series_refused(parameter, problem)
        on[name] = held
    return on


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
        shown = shown_values(list(parameters), dict(values), form=False)
    except Exception:
        return False
    return name not in shown


# what differs


def _normal(spec: ParamSpec, value: object) -> object:
    """A number typed as text, read as the number the parameter takes."""
    if spec.type in ("int", "float") and isinstance(value, str):
        if spec.optional and not value.strip():
            return None
        number, problem = as_number(spec.type, value, True)
        return value if problem is not None else number
    return value


def _pick_facts(request: Request, decls: Mapping) -> dict[str, tuple]:
    """What the request picked, as `name -> (value, unit)`: `role` (the channels of a list
    role in order, or the channel of another), `role[i].setting` and `role[i].at_end` (the
    at_end the pick names); only what the request says."""
    facts: dict[str, tuple] = {}
    for role, given in (request.roles or {}).items():
        decl = decls.get(role)
        specs = {s.name: s for s in decl.settings} if decl is not None else {}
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
                unit = (spec.unit or None) if spec is not None else None
                facts[f"{label}.{name}"] = (
                    _normal(spec, value) if spec is not None else value,
                    unit,
                )
            if getattr(pick, "at_end", None) is not None:
                facts[f"{label}.at_end"] = (pick.at_end, None)
    return facts


def _differs(
    parameters: tuple[ParamSpec, ...],
    in_name: tuple[str, ...],
    request: Request,
    before: Request | None,
    decls: Mapping | None = None,
) -> tuple[tuple[str, object, str | None], ...]:
    def get(request: Request, spec: ParamSpec) -> object:
        return _normal(spec, request.values.get(spec.name, spec.default))

    def line(spec: ParamSpec) -> tuple[str, object, str | None]:
        return spec.name, get(request, spec), spec.unit or None

    found = []
    picked: list[
        tuple[str, object, str | None]
    ] = []  # picks, their settings and at_end values
    if before is not None and before.experiment == request.experiment:
        found = [s for s in parameters if get(request, s) != get(before, s)]
        now = _pick_facts(request, decls or {})
        was = _pick_facts(before, decls or {})
        for name in [*now, *(k for k in was if k not in now)]:
            value, unit = now.get(name, (None, None))
            if value != was.get(name, (None, None))[0]:
                picked.append((name, value, unit or was.get(name, (None, None))[1]))
    if not found and not picked:
        found = [s for s in parameters if s.name in in_name]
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


def _unconfirmed(why: str, problems: Mapping[str, Problem]) -> RunRefused:
    return RunRefused(
        f"The run cannot be added: the summary before it {why}.", problems=problems
    )


def _blocker_text(blocker: Problem) -> str:
    """`code:detail...`; a kept channel reads `kept:role:channel at value unit`."""
    if blocker.code == "kept" and "value" in blocker.facts:
        facts = blocker.facts
        return (
            f"kept:{facts['role']}:{facts['channel']} at {facts['value']} "
            f"{facts['unit'] or ''}"
        ).rstrip()
    return ":".join([blocker.code, *(str(x) for x in blocker.facts.values())])


def _codes(
    blockers: tuple[Problem, ...] | list[Problem], problems: Mapping[str, Problem]
) -> list[str]:
    found = [_blocker_text(b) for b in blockers]
    found += [f"{name}:{problem.code}" for name, problem in problems.items()]
    return found


def _refusal(blockers, problems) -> Problem:
    """The hold of a start the check at its turn refused: `held-not-safe` when a blocker says
    the instruments are not safe, else `held-refused`; the blockers and problems as JSON."""
    code = (
        "held-not-safe"
        if any(b.code == "not-safe" for b in blockers)
        else "held-refused"
    )
    facts = {
        "blockers": [b.to_json() for b in blockers],
        "problems": {name: p.to_json() for name, p in problems.items()},
    }
    if code == "held-not-safe":  # the sentence names who may still be live
        facts["names"] = [b.facts["role"] for b in blockers if b.code == "not-safe"]
    return Problem(code, facts)


def _changed_lines(held: Problem) -> tuple[int, tuple] | None:
    """`(entry id, lines)` of a hold that shows a changed summary, else None."""
    said = held.to_json()["facts"].get("problems", {}).get("")
    if said is None or said["code"] != "confirm-changed":
        return None
    return said["facts"]["entry"], tuple(said["facts"]["now"])


def _closed() -> RunRefused:
    return RunRefused("The queue is closed.", (Problem("project-closing"),))
