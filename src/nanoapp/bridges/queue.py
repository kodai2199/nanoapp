"""The Queue bridge: several runs in a row, fed by the core's `RunQueue` of the open project.

The view comes from the queue on core threads, through the hub's weak pipe, and is read on the
window's thread. What reads plugin files (adding, starting the feed) runs in a launch, one at a
time and in order; the rest is quick and runs in the slot. A refusal is `refused(action, code,
detail)`; the detail is JSON text of a list or a value (never a sentence to parse), except under
`internal`, where it is the plain sentence the kit gives.
"""

from __future__ import annotations

import json
import logging
import re
import weakref
from collections import deque
from collections.abc import Callable, Mapping
from typing import Any

from nanoapp_core.errors import RunRefused
from PySide6.QtCore import Property, QObject, Qt, Signal

from nanoapp.bridges._text import in_language, keep_units
from nanoapp.bridges._hub import Feed
from nanoapp.bridges.base import Bridge, action, one_line, state
from nanoapp.bridges.bench import Bench
from nanoapp.bridges.context import AppContext
from nanoapp.bridges.experiments import Experiments, _plain
from nanoapp.bridges.run import Run
from nanoapp.bridges.run.fields import _decls, _parameter, _role_map, _text
from nanoapp.bridges.shell import Shell

log = logging.getLogger("nanoapp.run")

JOIN_WAIT = 5.0
PREVIEW_VALUES = 5  # how many values of a series the preview shows
# a row of `differs` that names a pick's setting or ending: `role.name`, `role[i].name`
_PICKED = re.compile(r"^([A-Za-z_]\w*)(?:\[(\d+)\])?\.([A-Za-z_]\w*)$")
NUMERIC = ("number", "integer")  # the run bridge's field kinds a series can step
UNEXPECTED = ""  # the key under which the core puts an error it did not expect


def _no() -> bool:
    return False


def _held(held: tuple[str, tuple] | None, language: str = "en") -> dict[str, Any]:
    """The queue's hold as the screen reads it: `{}` or `{code, sentence, blockers, problems,
    notSafe}` (only what the hold has; `point` has nothing but its code); the lines of a
    `confirm-changed` are in `language`."""
    if held is None:
        return {}
    code, detail = held
    found: dict[str, Any] = {"code": code}
    if code == "failed":
        found["sentence"] = str(detail[0]) if detail else ""
    elif code in ("refused", "not-safe"):
        found.update(_checked(code, detail, language))
    return found


def _checked(code: str, detail: tuple, language: str = "en") -> dict[str, Any]:
    """The detail of a hold from a check at the turn (blockers, problems) or from a run that
    ended not safe (the names left)."""
    if len(detail) == 2 and isinstance(detail[1], dict):
        blockers = [{"code": b.code, "detail": _plain(b.detail)} for b in detail[0]]
        problems = {}
        found: dict[str, Any] = {}
        for name, (problem, more) in detail[1].items():
            if name == UNEXPECTED and str(problem).startswith("confirm-"):
                # the summary at the turn: `confirm-changed` (old lines, new lines) or why it
                # could not be made; QML words it from the code, `sentence` stays for old readers
                found["confirm"] = {
                    "code": str(problem),
                    "detail": _lines_in(more, language)
                    if problem == "confirm-changed"
                    else _plain(more),
                }
                found["sentence"] = str(more[0]) if more else ""
            elif name == UNEXPECTED and problem == "start-refused":
                # the runner's own refusal at the turn: its code, facts and sentence
                refused_code, facts, sentence = more
                found["refusal"] = {
                    "code": str(refused_code),
                    "detail": [*_plain(facts), str(sentence)],
                }
                found["sentence"] = str(sentence)
            elif name == UNEXPECTED:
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


def _lines_in(pair: Any, language: str) -> list[list[str]]:
    """`[old lines, new lines]` of a `confirm-changed`, each line as text of `language`."""
    return [
        [keep_units(in_language(line, language)) for line in lines] for lines in pair
    ]


def _confirm_refusal(error: RunRefused) -> tuple[str, Any] | None:
    """`(code, detail)` of a refusal by the plugin's summary (`confirm-failed`: [message],
    `confirm-error`: [type, message], `confirm-problem`: [{field, messages}]), or None."""
    if not error.problems:
        return None
    code = next(iter(error.problems.values()))[0]
    if not str(code).startswith("confirm-"):
        return None
    if code != "confirm-problem":
        return code, _plain(next(iter(error.problems.values()))[1])
    return code, [
        {"field": str(field), "messages": [str(m) for m in detail]}
        for field, (_, detail) in error.problems.items()
    ]


_FEEDING = ("add", "addSeries", "run", "proceed")  # jobs leaving refuses


def _row(
    name: object,
    value: Any,
    unit: str | None,
    labels: dict[str, str],
    roles: set[str],
    form_roles: dict[str, Any],
    language: str,
    choices: Mapping[str, Mapping[str, str]] | None = None,
) -> dict[str, Any]:
    """One `differs` row as QML takes it: a parameter, a role (its channels), a role's
    setting or its ending. The roles' labels come from the entry's own declaration,
    whichever form is open (the core's differs does not carry them)."""
    name = str(name)
    text = None
    if isinstance(value, dict) and isinstance(value.get("data"), (bytes, bytearray)):
        # a file parameter: its name, not its bytes, reaches the row
        text = str(value.get("name", ""))
        value = {"name": text, "sha256": value.get("sha256", "")}
    row: dict[str, Any] = {
        "name": name,
        "label": labels.get(name, name),
        "value": value,
        "unit": unit or "",
        "text": _text(value) if text is None else text,
        "kind": "parameter",
    }
    row["text"] = (choices or {}).get(name, {}).get(row["text"], row["text"])
    picked = _PICKED.match(name)
    if picked is None and name not in roles:
        return row
    role, index, setting = picked.groups() if picked else (name, None, "")
    found = form_roles.get(role) or {}
    row["role"] = role
    row["roleLabel"] = in_language(found.get("label"), language) or role
    row["index"] = None if index is None else int(index)
    if picked is None:
        channels = (
            None
            if value is None
            else [str(c) for c in value]
            if isinstance(value, (tuple, list))
            else [str(value)]
        )
        row.update(
            kind="role",
            label=row["roleLabel"],
            value=channels,
            text=", ".join(channels or ()),
        )
        return row
    spec = next(
        (s for s in found.get("settings") or () if s.get("name") == setting), {}
    )
    row["setting"] = setting
    row["text"] = dict(
        zip(spec.get("choices") or (), spec.get("choiceLabels") or (), strict=False)
    ).get(row["text"], row["text"])
    row["kind"] = "ending" if setting == "at_end" else "setting"
    row["label"] = in_language(spec.get("label"), language) or setting
    return row


class Queue(Bridge):
    """Several runs in a row. Properties: `entries` (`{id, kind, title, experiment, values (the form's parameters, text and numbers), differs:
    [{name, label, value, unit, text, kind, ...}], confirmation, next}`: `kind` "run" or "hold",
    a hold point has no title, experiment, differs or confirmation, and `next` marks the first
    run; `confirmation` is the lines the user confirmed, in the app's language (a series is
    confirmed per value: each of its entries has its own); a `differs` row's
    `kind` is "parameter", "role" (`value` a list of channel texts, or null for "the bench's"
    channels), "setting" or "ending" (these three also carry `role`, `roleLabel`, `index` (null
    for a role of one channel) and, but for "role", `setting`)), `waiting` (runs only), `on`,
    `position`, `total` (0 when off, but for a `point` hold: the run that reached it is still the
    one the queue stands at, so they keep what the queue said while it went), `held` (`{}` or `{code, sentence, confirm: {code, detail}, blockers, problems,
    notSafe}`; `code` is `stopped`, `point`, `failed`, `refused` or `not-safe`; `confirm`
    of a `confirm-changed` has `detail` [old lines, new lines], as text in the app's language), `holdAfter`,
    `busy` (an add, a series, a run or a proceed is going or waits its turn). `seriesTargets()`
    lists the numeric fields of the open form a series can step: `[{target, label, unit, role,
    roleLabel, index}]`, hidden fields left out; `target` is a parameter name or
    `role[i].setting`.

    `refused(action, code, detail)`: `no-bench`, `no-experiment`, `leaving`, `not-found` (a stale
    id: detail the id; experiment gone: the ref), a blocker's code (detail a list), `field`
    (detail [name]), `hold` (`edit` of a hold point), a series problem's code (`not-numeric`,
    `step-zero`, `too-many`, `hidden`, ...; detail a list), the summary's `confirm-failed`
    (detail [message]), `confirm-error` (detail [type, message]) and `confirm-problem` (detail
    [{field, messages}]), `refused` (the core's sentence), `internal`. `done(action, detail)`.
    """

    seriesTargetsChanged = Signal()
    done = Signal(str, "QVariant")  # action, detail

    entries = state("QVariantList", [])
    waiting = state(int, 0)
    on = state(bool, False)
    position = state(int, 0)
    total = state(int, 0)
    held = state("QVariantMap", {})
    holdAfter = state(bool, False)
    busy = state(bool, False)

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
        self._shut = False
        self._running = False
        self._place = (0, 0)  # the run and count the queue last said while on
        self._later: deque[tuple[str, Any, Callable[[], Any]]] = deque()
        self._feed = Feed(parent=self)
        self._hub.pipe.add(self._feed)
        self._feed.queue.connect(self._on_changed, Qt.ConnectionType.QueuedConnection)
        weak = weakref.ref(self)
        run.queue_on = lambda: (me := weak()) is not None and me.on
        self.onChanged.connect(run.queue_moved)  # Start's `canStart` follows the queue
        self._hub.subscribe(self._control_moved)
        experiments.offersChanged.connect(
            self._on_changed
        )  # labels come with the offers
        for name in ("experimentChanged", "picksChanged", "hiddenChanged"):
            moved = getattr(run, name, None)  # the form's fields a series can step
            if moved is not None:
                moved.connect(self.seriesTargetsChanged)

    seriesTargets = Property(
        "QVariantList", lambda s: s._targets(), notify=seriesTargetsChanged
    )

    # The view.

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
        self._hub.idle()

    def _apply(self, view: Any) -> None:
        if view is None:
            self._place = (0, 0)
            self.assign(
                entries=[],
                waiting=0,
                on=False,
                position=0,
                total=0,
                held={},
                holdAfter=False,
            )
            return
        position, total = view.position or 0, view.total or 0
        if view.on:
            self._place = (position, total)
        elif view.held is not None and view.held[0] == "point":
            position, total = (
                self._place
            )  # held after run n of m: the tag is not one run less
        else:
            self._place = (0, 0)
        first = next((e.id for e in view.entries if e.kind == "run"), None)
        entries = [self._entry(entry, entry.id == first) for entry in view.entries]
        self.assign(
            entries=entries,
            waiting=view.waiting,
            on=bool(view.on),
            position=position,
            total=total,
            held=_held(view.held, self._context.language),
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
                "confirmation": [],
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
        shown = [_parameter(s, language) for s in offer.parameters] if offer else []
        choices = {
            p["name"]: dict(zip(p["choices"], p["choiceLabels"], strict=True))
            for p in shown
            if p["choices"]
        }
        roles = {str(name) for name, _ in offer.roles} if offer else set()
        form_roles = (  # the entry's own declaration, whichever form is open
            {
                str(r["name"]): r
                for r in (
                    _role_map(decl, (), language)
                    for decl in _decls(offer, self._experiments.spec(offer.ref))
                )
            }
            if offer
            else {}
        )
        differs = [
            _row(name, value, unit, labels, roles, form_roles, language, choices)
            for name, value, unit in entry.differs
        ]
        return {
            "id": entry.id,
            "kind": "run",
            "title": in_language(entry.title, language),
            "experiment": entry.request.experiment,
            "values": {
                str(name): value
                for name, value in entry.request.values.items()
                if isinstance(value, str | int | float | bool)
            },
            "differs": differs,
            "confirmation": [
                keep_units(in_language(line, language))
                for line in entry.confirmation or ()
            ],
            "next": first,
        }

    def _control_moved(self, now: Any, before: Any) -> None:
        """A project opened or went: what jobs told of the other queue is dropped."""
        self.drop_launches()
        self._later.clear()
        self._running = False
        self._sync_busy()
        self._on_changed()

    def _form(self) -> tuple[dict[str, Any], dict[str, Any], set[str]]:
        """What the run bridge shows of the open form: its experiment map, its picks (role ->
        [{channel, settings, atEnd}]) and the names of the fields `when` hides."""
        run = self._run
        return (
            dict(run.experiment or {}),
            dict(getattr(run, "picks", None) or {}),
            {str(name) for name in getattr(run, "hidden", None) or ()},
        )

    def _targets(self) -> list[dict[str, Any]]:
        """The fields of the open form a series can step: numeric parameters and the numeric
        settings of the picked channels, hidden ones left out (they are not in the request)."""
        language = self._context.language
        experiment, picks, hidden = self._form()
        found: list[dict[str, Any]] = []

        def add(target: str, spec: Any, role: str, role_label: str, index: Any) -> None:
            if spec.get("kind") in NUMERIC and target not in hidden:
                found.append(
                    {
                        "target": target,
                        "label": in_language(spec.get("label"), language)
                        or str(spec["name"]),
                        "unit": str(spec.get("unit") or ""),
                        "role": role,
                        "roleLabel": role_label,
                        "index": index,
                    }
                )

        for spec in experiment.get("parameters") or ():
            add(str(spec["name"]), spec, "", "", None)
        for role in experiment.get("roles") or ():
            name = str(role["name"])
            label = in_language(role.get("label"), language) or name
            listed = role.get("shape", "list") == "list"
            for index in range(len(picks.get(name) or ())):
                for spec in role.get("settings") or ():
                    target = (
                        f"{name}[{index}].{spec['name']}"
                        if listed
                        else (f"{name}.{spec['name']}")
                    )
                    add(target, spec, name, label, index if listed else None)
        return found

    # Slots.

    def _refuse(self, action: str, code: str, detail: Any = "") -> None:
        """Say `action` was refused: the detail as JSON, but an `internal` one as its sentence."""
        self.refused.emit(
            action, code, detail if code == "internal" else json.dumps(detail)
        )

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
            return None
        own = self._run.ownBlocker
        if own.get(
            "code"
        ):  # a form that cannot run is not lined up to wait for a bench it will not get
            self._refuse(action, str(own["code"]), list(own.get("detail") or ()))
            return None
        changing = self._hub.changing_for(request)
        if changing:
            self._refuse(action, "plugin-changing", [changing])
            return None
        return request

    def _changing(self, action: str) -> bool:
        """True (and refused) while a plugin an entry of the queue uses is being changed."""
        name = self._hub.queue_changing()
        if name:
            self._refuse(action, "plugin-changing", [name])
        return bool(name)

    def _follows(self) -> bool:
        """The form is another experiment's than the run that goes: Start waits for the run's
        end, so what is lined up from here goes on after it."""
        return self._run.busy and not self._run.runShown

    @staticmethod
    def _then_run(queue: Any, follow: bool, added: Any) -> Any:
        """`added` (what the core gave), and the queue on when `follow` and it is not yet."""
        view = queue.view()
        if follow and not view.on and view.held is None:
            queue.run()
        return added

    @action("add")
    def add(self) -> None:
        """Line up the form as it is now: the check is Start's."""
        queue = self._ready("add")
        request = self._request("add") if queue is not None else None
        if request is None:
            return
        follow = self._follows()
        self._submit(
            "add", None, lambda: self._then_run(queue, follow, queue.add(request))
        )

    @action("addSeries", str, str, bool)
    def addSeries(self, target: str, text: str, waitBetween: bool = False) -> None:
        """One entry per value of `target` (a parameter, or `role[i].setting`; `text`: a list or
        `from:to:step`), all or none; with `waitBetween`, a hold point sits between two runs."""
        queue = self._ready("addSeries")
        request = self._request("addSeries") if queue is not None else None
        if request is None:
            return
        follow = self._follows()
        self._submit(
            "addSeries",
            target,
            lambda: self._then_run(
                queue,
                follow,
                queue.add_series(request, target, text, wait_between=bool(waitBetween)),
            ),
        )

    @action(
        "seriesPreview",
        str,
        str,
        result="QVariantMap",
        nothing={
            "count": 0,
            "values": [],
            "problem": {"code": "internal", "detail": []},
        },
    )
    def seriesPreview(self, target: str, text: str) -> dict[str, Any]:
        """`{count, values, problem}` of a series as it is typed: the first few values as text."""
        queue = self._hub.queue
        request = self._run.present_request()
        if request is None or queue is None:
            code = "no-experiment" if request is None else "no-bench"
            return {"count": 0, "values": [], "problem": {"code": code, "detail": []}}
        values, problem = queue.series_values(request, target, text)
        return {
            "count": len(values),
            "values": [_text(v) for v in values[:PREVIEW_VALUES]],
            "problem": {}
            if problem is None
            else {"code": problem[0], "detail": _plain(problem[1])},
        }

    @action("move", int, int)
    def move(self, entry_id: int, by: int) -> None:
        self._direct("move", entry_id, lambda queue: queue.move(entry_id, by))

    @action("remove", int)
    def remove(self, entry_id: int) -> None:
        self._direct("remove", entry_id, lambda queue: queue.remove(entry_id))

    @action("addHold", int)
    def addHold(self, beforeId: int) -> None:
        """A hold point above the waiting run `beforeId` (none when one is there already)."""
        self._direct("addHold", beforeId, lambda queue: queue.add_hold(beforeId))

    @action("removeHold", int)
    def removeHold(self, beforeId: int) -> None:
        """Take away the hold point just above the run `beforeId`; nothing when none is."""

        def work(queue: Any) -> None:
            entries = list(queue.view().entries)
            index = next((i for i, e in enumerate(entries) if e.id == beforeId), None)
            if index and entries[index - 1].kind == "hold":
                queue.remove(entries[index - 1].id)

        self._direct("removeHold", beforeId, work)

    @action("edit", int)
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
        except BaseException:  # the entry goes back; the action tells why
            self._put_back(queue, request, place, entry_id)
            raise
        if code:
            self._put_back(queue, request, place, entry_id)
            self._refuse("edit", code, [ref])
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

    @action("clear")
    def clear(self) -> None:
        queue = self._hub.queue
        if queue is None:
            self._refuse("clear", "no-bench")
            return
        queue.clear()
        self.done.emit("clear", "")

    @action("run")
    def run(self) -> None:
        """Switch the queue on: it starts the first entry now, or when the going run ends."""
        queue = self._ready("run")
        if queue is not None and not self._changing("run"):
            self._submit("run", None, queue.run)

    @action("setHoldAfter", bool)
    def setHoldAfter(self, on: bool) -> None:
        queue = self._hub.queue
        if queue is None:
            self._refuse("setHoldAfter", "no-bench")
            return
        queue.hold_after(bool(on))
        self.done.emit("setHoldAfter", bool(on))

    @action("proceed")
    def proceed(self) -> None:
        """After a hold: look at the bench again and go on with the next entry."""
        queue = self._ready("proceed")
        if queue is not None and not self._changing("proceed"):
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
        self.done.emit(action, entry_id)

    # Jobs: one at a time, in the order asked.

    def _submit(self, kind: str, key: Any, work: Callable[[], Any]) -> None:
        if self._running:
            self._later.append((kind, key, work))
        else:
            self._begin(kind, key, work)
        self._sync_busy()

    def _sync_busy(self) -> None:
        """`busy` while a job is out or waits its turn."""
        self.busy = self._running or bool(self._later)

    def _begin(self, kind: str, key: Any, work: Callable[[], Any]) -> None:
        """Start a job now. One that feeds the core is checked again here: leaving may have
        begun while it waited its turn (a `putBack` goes on: it restores what `edit` took)."""
        while kind in _FEEDING and self.leaving():
            self._refuse(kind, "leaving")
            if not self._later:
                return
            kind, key, work = self._later.popleft()
        self._running = True
        self.launch(
            "queue",
            work,
            lambda outcome: self._finished(kind, key, outcome, None),
            lambda error: self._finished(kind, key, None, error),
        )

    def _finished(
        self, kind: str, key: Any, outcome: Any, error: BaseException | None
    ) -> None:
        self._running = False
        self._sync_busy()
        if self._shut:
            return
        self._ended(kind, key, outcome, error)
        if self._later and not self._running:
            self._begin(*self._later.popleft())
        self._sync_busy()

    def _ended(
        self, action: str, key: Any, outcome: Any, error: BaseException | None
    ) -> None:
        if action == "putBack":  # `edit` already told the refusal
            if error is not None:
                log.error("A taken entry was not put back: %s", error, exc_info=error)
                self._refuse("edit", "entry-lost", key)
            self._on_changed()
            return
        if error is None:
            if action == "add":
                self.done.emit(action, outcome.id)
            elif action == "addSeries":
                self.done.emit(action, len(outcome))
            else:
                self.done.emit(action, "")
            self._on_changed()
        elif isinstance(error, RunRefused):
            self._refused_by_core(action, key, error)
        else:
            log.error("Queue.%s failed: %s", action, error, exc_info=error)
            self._refuse(action, "internal", one_line(error))

    def _refused_by_core(self, action: str, parameter: Any, error: RunRefused) -> None:
        confirm = _confirm_refusal(error)
        if confirm is not None:
            self._refuse(action, *confirm)
            return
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
            self._refuse(action, "refused", one_line(error))

    # End.

    def shutdown(self) -> None:
        """Wait for the jobs while the app quits (they end once the control is closed)."""
        self._shut = True
        self._later.clear()
        for key in self.join_launches(JOIN_WAIT):
            log.error("A queue job (%s) did not end in %s seconds", key, JOIN_WAIT)

    def release(self) -> None:
        """Cut what the bridge keeps itself (see `Running.close`)."""
        self._shut = True
        self.release_launches()
        self._run.queue_on = _no
        self.leaving = _no
        self._later.clear()
