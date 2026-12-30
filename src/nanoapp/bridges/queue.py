"""The Queue bridge: several runs in a row, fed by the core's `RunQueue` of the open project.

The view comes from the queue on core threads, through the hub's weak pipe, and is read on the
window's thread. What reads plugin files (adding, starting the feed) runs in a launch, one at a
time and in order; the rest is quick and runs in the slot. A refusal is `refusedProblem(action,
problem)`, the problem as `said` (code, facts and its words in every language).
"""

from __future__ import annotations

import logging
import re
import weakref
from collections import deque
from collections.abc import Callable, Mapping
from typing import Any

from nanoapp_core import wiring
from nanoapp_core.errors import Refused, RunRefused
from nanoapp_core.problems import LANGUAGES, Problem
from nanoapp_core.runqueue import MAX_SERIES, TEMPERATURE
from PySide6.QtCore import Property, QObject, Qt, Signal

from nanoapp_core.plotmodel import say
from nanoapp.bridges._text import keep_units
from nanoapp.bridges._hub import Feed
from nanoapp.bridges.base import Bridge, action, one_line, said, state
from nanoapp.bridges.instruments import Instruments
from nanoapp.bridges.context import AppContext
from nanoapp.bridges.experiments import Experiments, _saved_in, blocker_said
from nanoapp.bridges.run import Run
from nanoapp.bridges.run.controller import SeriesController
from nanoapp.bridges.run.fields import (
    _parameter,
    _role_map,
    _text,
)
from nanoapp.bridges.shell import Shell

log = logging.getLogger("nanoapp.run")

TEMPERATURE_LABEL = {
    "en": "Temperature",
    "it": "Temperatura",
}  # the instruments', in a series
PREVIEW_VALUES = 5  # how many values of a series the preview shows
# a row of `differs` that names a pick's setting or at_end: `role.name`, `role[i].name`
_PICKED = re.compile(r"^([A-Za-z_]\w*)(?:\[(\d+)\])?\.([A-Za-z_]\w*)$")
NUMERIC = ("number", "integer")  # the run bridge's field kinds a series can step
UNEXPECTED = ""  # the key under which the core puts an error it did not expect


def _held(held: Problem | None, language: str = "en") -> dict[str, Any]:
    """The queue's hold as the screen reads it: `{}` or the hold said (`said`). A hold of a check
    at the turn also has `blockers` (each said), `problems` (field -> said) and `refusal` (what
    has no field: the summary refused, the runner's own refusal, an unexpected error, said);
    a `confirm-changed` refusal also has `changed`, `[old lines, new lines]` in `language`."""
    if held is None:
        return {}
    found = said(held)
    if "blockers" not in held.facts:
        return found
    found["facts"] = {
        name: value
        for name, value in found["facts"].items()
        if name not in ("blockers", "problems")
    }
    found["blockers"] = [
        blocker_said(Problem.from_json(blocker)) for blocker in held.facts["blockers"]
    ]
    found["problems"] = {
        name: said(Problem.from_json(problem))
        for name, problem in held.facts["problems"].items()
        if name != UNEXPECTED
    }
    refusal = held.facts["problems"].get(UNEXPECTED)
    if refusal is not None:
        found["refusal"] = said(Problem.from_json(refusal))
        if refusal["code"] == "confirm-changed":
            found["changed"] = _lines_in(
                [refusal["facts"]["shown"], refusal["facts"]["now"]], language
            )
    return found


def _lines_in(pair: Any, language: str) -> list[list[str]]:
    """`[old lines, new lines]` of a `confirm-changed`, each line as text of `language`."""
    return [[keep_units(say(line, language)) for line in lines] for lines in pair]


def _confirm_problem(problems: Mapping[str, Problem]) -> Problem | None:
    """The refusal of the plugin's summary among a refusal's problems (`confirm-failed`,
    `confirm-error`, or `confirm-problem` with the lines of every field), or None."""
    first = next(iter(problems.values()), None)
    if first is None or not first.code.startswith("confirm-"):
        return None
    if first.code != "confirm-problem":
        return first
    lines = [line for problem in problems.values() for line in problem.facts["lines"]]
    return Problem("confirm-problem", {"lines": lines})


_FEEDING = (
    "add",
    "addSeries",
    "repeatSeries",
    "run",
    "proceed",
)  # jobs leaving refuses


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
    setting or its at_end. The roles' labels come from the entry's own declaration,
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
    row["roleLabel"] = say(found.get("label"), language) or role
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
    row["kind"] = "atEnd" if setting == "at_end" else "setting"
    row["label"] = say(spec.get("label"), language) or setting
    return row


def _settling(
    queue: Any, request: Any, target: str, preview: dict[str, Any]
) -> dict[str, Any]:
    """`preview` with `settles` when each step sets the temperature and waits: the dialog then
    asks what for, and which controller."""
    if queue.sets_temperature(request, target):
        return {**preview, "settles": True}
    return preview


class Queue(Bridge):
    """Several runs in a row. Properties: `entries` (`{id, kind, title, experiment, values (the form's parameters, text and numbers), differs:
    [{name, label, value, unit, text, kind, ...}], confirmation, next}`: `kind` "run" or "hold",
    a hold point has no title, experiment, differs or confirmation, and `next` marks the first
    run; `confirmation` is the lines the user confirmed, in the app's language (a series is
    confirmed per value: each of its entries has its own); a `differs` row's
    `kind` is "parameter", "role" (`value` a list of channel texts, or null for "the instruments'"
    channels), "setting" or "atEnd" (these three also carry `role`, `roleLabel`, `index` (null
    for a role of one channel) and, but for "role", `setting`)), `waiting` (runs only), `on`,
    `position`, `total` (0 when off, but for a `point` hold: the run that reached it is still the
    one the queue stands at, so they keep what the queue said while it went), `held` (`{}` or the
    hold said (`code`: `held-stopped`, `held-point`, `held-failed`, `held-refused`, `held-not-safe`),
    and for a check at the turn also `blockers`, `problems` (field -> problem) and `refusal` (what
    has no field), each said, and `changed` of a `confirm-changed`: [old lines, new lines], as text in
    the app's language), `holdAfter`, `settling` (`{}` or the said `settling` problem while a step of a
    series over the temperature waits for it: "Reaching 80 K: 79.6 K now"),
    `busy` (an add, a series, a run or a proceed is going or waits its turn). `seriesTargets()`
    lists the numeric fields of the open form a series can step: `[{target, label, unit, role,
    roleLabel, index}]`, hidden fields left out; `target` is a parameter name or
    `role[i].setting`.

    `refusedProblem(action, problem)`: why an action was refused, said from the catalog: `closed`,
    `no-experiment`, `leaving`, `unknown-entry`, `unknown-experiment`, `entry-lost`, a blocker, `field`,
    a series problem, a refused summary (`confirm-*`), `error` (the core's sentence), `internal`.
    `done(action, detail)`.
    """

    seriesTargetsChanged = Signal()
    # the series dialog's temperature controller (`SeriesController.shown`), {} when not asked
    controller = state("QVariantMap", {})
    done = Signal(str, "QVariant")  # action, detail

    entries = state("QVariantList", [])
    waiting = state(int, 0)
    on = state(bool, False)
    position = state(int, 0)
    total = state(int, 0)
    held = state("QVariantMap", {})
    holdAfter = state(bool, False)
    settling = state("QVariantMap", {})
    busy = state(bool, False)

    def __init__(
        self,
        context: AppContext,
        shell: Shell,
        instruments: Instruments,
        experiments: Experiments,
        run: Run,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(context, parent)
        self._shell = shell
        self._instruments = instruments
        self._hub = instruments.hub
        self._experiments = experiments
        self._run = run
        self._controller = SeriesController(
            context, shell, instruments, run.connections
        )
        # what the open series dialog asks of the controller: (run ids, the channel picked)
        self._asked: tuple[list[int], str] | None = None
        instruments.instrumentsChanged.connect(self._show_controller)
        self.leaving: Callable[[], bool] = (
            run.is_leaving  # the leaving flow says nothing may be added
        )
        self._running = False
        self._hold = 0  # `QueueView.hold` of the hold on screen
        self._place = (0, 0)  # the run and count the queue last said while on
        self._later: deque[tuple[str, Any, Callable[[], Any]]] = deque()
        self._feed = Feed(parent=self)
        self._hub.pipe.add(self._feed)
        self._feed.queue.connect(self._on_changed, Qt.ConnectionType.QueuedConnection)
        weak = weakref.ref(self)
        run.queue_on = lambda: (me := weak()) is not None and me.on
        run.queue_add = lambda: me._add(True) if (me := weak()) is not None else None
        self.onChanged.connect(run.queue_moved)  # Start's `canStart` follows the queue
        run.connectionsSaved.connect(self._on_changed)  # the rows' channels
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
        self._show_controller()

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
            self._hold = 0
            self.assign(
                entries=[],
                waiting=0,
                on=False,
                position=0,
                total=0,
                held={},
                holdAfter=False,
                settling={},
            )
            return
        position, total = view.position or 0, view.total or 0
        if view.on:
            self._place = (position, total)
        elif view.held is not None and view.held.code == "held-point":
            position, total = (
                self._place
            )  # held after run n of m: the tag is not one run less
        else:
            self._place = (0, 0)
        first = next((e.id for e in view.entries if e.kind == "run"), None)
        data, user = self._context.data_folder, self._shell.current_user()
        saved = _saved_in(data, user, self._shell.project)
        entries = [
            self._entry(entry, entry.id == first, saved) for entry in view.entries
        ]
        self._hold = view.hold  # the hold on screen, which "Continue" answers
        self.assign(
            entries=entries,
            waiting=view.waiting,
            on=bool(view.on),
            position=position,
            total=total,
            held=_held(view.held, self._context.language),
            holdAfter=bool(view.hold_after),
            settling={} if view.settling is None else said(view.settling),
        )

    def _moved(
        self, request: Any, saved: Mapping[str, Any]
    ) -> list[tuple[str, Any, None]]:
        """A `differs` row for each role of `request` whose channels are not the ones confirmed
        now for its experiment."""
        current, found = self._instruments.channel_key, []
        for role, given in (request.roles or {}).items():
            listed = isinstance(given, (tuple, list))
            picks = given if listed else (given,)
            mine = [p.channel for p in picks if p is not None]
            kept = wiring.channels_of(saved.get(request.experiment, {}).get(role))
            if [current(c) for c in mine] != [current(c) for c in kept]:
                found.append((role, mine if listed else next(iter(mine), None), None))
        return found

    def _entry(
        self, entry: Any, first: bool, saved: Mapping[str, Any]
    ) -> dict[str, Any]:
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
        request = entry.request
        offer = self._experiments.offer(request.experiment)
        parameters, decls = self._described(request)
        kinds = offer.kind_labels if offer else {}
        labels = {s.name: say(s.label, language) or s.name for s in parameters}
        shown = [_parameter(s, language) for s in parameters]
        choices = {
            p["name"]: dict(zip(p["choices"], p["choiceLabels"], strict=True))
            for p in shown
            if p["choices"]
        }
        roles = {decl.name for decl in decls}
        form_roles = {  # the entry's own declaration, whichever form is open
            str(r["name"]): r
            for r in (_role_map(decl, (), language, kinds) for decl in decls)
        }
        differs = [
            _row(name, value, unit, labels, roles, form_roles, language, choices)
            for name, value, unit in (
                *entry.differs,
                *(
                    row
                    for row in self._moved(request, saved)
                    if row[0] not in {d[0] for d in entry.differs}
                ),
            )
        ]
        return {
            "id": entry.id,
            "kind": "run",
            "title": say(entry.title, language),
            "experiment": entry.request.experiment,
            "values": {
                str(name): value
                for name, value in entry.request.values.items()
                if isinstance(value, str | int | float | bool)
            },
            "differs": differs,
            "confirmation": [
                keep_units(say(line, language)) for line in entry.confirmation or ()
            ],
            "series": dict(entry.request.series or {}),
            "next": first,
        }

    def _described(self, request: Any) -> tuple[tuple, tuple]:
        """`(parameters, roles)` of a request's experiment, as it was when its numbers were
        typed."""
        spec = request.described
        return (spec.parameters, spec.roles) if spec else ((), ())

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
                        "label": say(spec.get("label"), language) or str(spec["name"]),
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
            label = say(role.get("label"), language) or name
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

    def _refuse(self, action: str, code: str, **facts: Any) -> None:
        """Say `action` was refused, as the problem `code` with `facts` (see `said`)."""
        self.refusedProblem.emit(action, said(Problem(code, facts)))

    def _ready(self, action: str) -> Any:
        """The project's queue, or None after saying why not."""
        if self.leaving():
            self._refuse(action, "leaving")
            return None
        queue = self._hub.queue
        if queue is None:
            unavailable = self._hub.unavailable
            if unavailable:
                self._refuse(action, "unavailable", detail=unavailable)
            else:
                self._refuse(action, "closed")
        return queue

    def _request(self, action: str) -> Any:
        request = self._run.present_request()
        if request is None:
            self._refuse(action, "no-experiment")
            return None
        if self._run.owed():  # the same wait as Start's
            self._refuse(action, "checks-running")
            return None
        unlisted = self._run.unlisted  # before the check says so
        if unlisted is not None:
            self.refusedProblem.emit(action, said(unlisted))
            return None
        own = self._run.ownBlocker
        # a form that cannot run is not lined up to wait for a set of instruments it does not get
        if own.get("code"):
            self.refusedProblem.emit(action, own)
            return None
        changing = self._hub.changing_for(request)
        if changing:
            self._refuse(action, "plugin-changing", plugin=changing)
            return None
        try:  # the gate, as Start's
            return self._run.run_request()
        except Refused as error:
            self.refusedProblem.emit(action, said(error.problem))
            return None

    def _changing(self, action: str) -> bool:
        """True (and refused) while a plugin an entry of the queue uses is being changed."""
        name = self._hub.queue_changing()
        if name:
            self._refuse(action, "plugin-changing", plugin=name)
        return bool(name)

    def _series_said(self, problem: Problem, request: Any = None) -> dict[str, Any]:
        """A problem of a series, said; `not-numeric` names the parameter by its label."""
        if problem.code != "not-numeric":
            return said(problem)
        name = str(problem.facts["parameter"])
        request = request or self._run.present_request()
        parameters = self._described(request)[0] if request else ()
        labels = {p.name: p.label for p in parameters}
        label = {
            language: say(labels.get(name), language) or name for language in LANGUAGES
        }
        return said(problem, parameter=label)

    def _follows(self, queue: Any) -> int | None:
        """What is lined up now goes on after the run that goes: the queue's `epoch` it is asked
        for under (the core drops it at a Stop, a Clear or a bad ending meanwhile), or None. Only
        from another experiment's form: Start waits for the run's end."""
        control = self._hub.control
        if control is None or not self._run.view["busy"] or self._run.runShown:
            return None
        epoch = queue.epoch  # read first: a bad ending after it is a newer one
        now = control.view()
        if self._hub.starting is not None and not now.busy:
            return self._hub.starting_epoch  # the view is still the run before's
        over = now.state in ("stopping", "stopped", "failed") or now.safe is False
        return None if over else epoch

    @action("add")
    def add(self) -> None:
        """Line up the form as it is now: the check is Start's. An experiment with a summary shows
        it first, to accept (Run's Before-run sheet, which then calls `_add(True)`)."""
        self._add()

    def _add(self, asked: bool = False) -> None:
        queue = self._ready("add")
        request = self._request("add") if queue is not None else None
        if request is None or (not asked and self._run.ask_add(request)):
            return
        follow = self._follows(queue)
        self._submit("add", None, lambda: queue.add(request, follow=follow))

    @action("addSeries", str, str, bool, "QVariantMap")
    def addSeries(
        self,
        target: str,
        text: str,
        waitBetween: bool = False,
        settle: dict[str, Any] | None = None,
    ) -> None:
        """One entry per value of `target` (a parameter, or `role[i].setting`; `text`: a list or
        `from:to:step`), all or none; with `waitBetween`, a hold point sits between two runs.
        Over the temperature, `settle` (`tolerance`, `dwell`, `timeout`, as typed) says what
        each step waits for."""
        queue = self._ready("addSeries")
        request = self._request("addSeries") if queue is not None else None
        if request is None:
            return
        heating = self._heating("addSeries", queue, [request], target)
        if heating is None:
            return
        follow = self._follows(queue)
        self._submit(
            "addSeries",
            target,
            lambda: queue.add_series(
                request,
                target,
                text,
                wait_between=bool(waitBetween),
                settle=settle,
                follow=follow,
                **heating,
            ),
        )

    @action(
        "seriesPreview",
        str,
        str,
        "QVariantMap",
        result="QVariantMap",
        nothing={
            "count": 0,
            "values": [],
            "problem": said(Problem("internal")),
        },
    )
    def seriesPreview(
        self, target: str, text: str, settle: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        """`{count, values, problem}` of a series as it is typed: the first few values
        as text."""
        queue = self._hub.queue
        request = self._run.present_request()
        if request is None or queue is None:
            code = "no-experiment" if request is None else "closed"
            return {"count": 0, "values": [], "problem": said(Problem(code))}
        values, problem = queue.series_values(request, target, text, settle)
        return _settling(
            queue,
            request,
            target,
            {
                "count": len(values),
                "values": [_text(v) for v in values[:PREVIEW_VALUES]],
                "problem": {} if problem is None else self._series_said(problem),
            },
        )

    def _selected(self, ids: list[Any]) -> list[Any]:
        """The waiting runs `ids` as the last view shows them; KeyError for one that does not."""
        queue = self._hub.queue
        shown = (
            {e.id: e for e in queue.view().entries if e.kind == "run"} if queue else {}
        )
        return [shown[int(i)] for i in ids]

    @action("sharedTargets", "QVariantList", result="QVariantList", nothing=[])
    def sharedTargets(self, ids: list[Any]) -> list[dict[str, Any]]:
        """`[{target, label, unit}]`: the numeric parameters every run `ids` has (a series
        over the selection steps one of them); [] when none, or the selection is stale."""
        queue = self._hub.queue
        chosen = self._selected(ids) if queue is not None and ids else []
        if not chosen:
            return []
        language = self._context.language
        parameters, _ = self._described(chosen[0].request)
        names = queue.shared_targets([int(i) for i in ids])
        found = {p["name"]: p for p in (_parameter(s, language) for s in parameters)}
        return [self._target(name, found, language) for name in names]

    @staticmethod
    def _target(name: str, found: dict[str, Any], language: str) -> dict[str, Any]:
        """`{target, label, unit}` of one shared target: the instruments' temperature (a series
        starts each step by setting it) has its own label and kelvin, unless the runs have a
        parameter of that name."""
        if name == TEMPERATURE and name not in found:
            return {
                "target": name,
                "label": say(TEMPERATURE_LABEL, language),
                "unit": "K",
            }
        return {
            "target": name,
            "label": found.get(name, {}).get("label", name),
            "unit": found.get(name, {}).get("unit", ""),
        }

    @action(
        "repeatPreview",
        "QVariantList",
        str,
        str,
        "QVariantMap",
        result="QVariantMap",
        nothing={
            "count": 0,
            "runs": 0,
            "values": [],
            "problem": said(Problem("internal")),
        },
    )
    def repeatPreview(
        self,
        ids: list[Any],
        target: str,
        text: str,
        settle: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """`{count, runs, values, problem}` of a series over the runs `ids` as it is
        typed: `count` values, `runs` in all (at most 200), the first few values as text."""
        queue = self._hub.queue
        try:
            chosen = self._selected(ids) if queue is not None else []
        except KeyError:
            chosen = []
        if not chosen:
            code = "unknown-entry" if queue is not None else "closed"
            return {"count": 0, "runs": 0, "values": [], "problem": said(Problem(code))}
        values: tuple = ()
        for entry in chosen:  # each run's own bounds
            values, problem = queue.series_values(entry.request, target, text, settle)
            if problem is not None:
                break
        runs = queue.series_runs([e.request for e in chosen], target, len(values))
        if problem is None and runs > MAX_SERIES:
            problem = Problem("series-too-many", {"count": runs})
        return _settling(
            queue,
            chosen[0].request,
            target,
            {
                "count": len(values),
                "runs": runs,
                "values": [_text(v) for v in values[:PREVIEW_VALUES]],
                "problem": {}
                if problem is None
                else self._series_said(problem, chosen[0].request),
            },
        )

    @action("repeatSeries", "QVariantList", str, str, bool, "QVariantMap")
    def repeatSeries(
        self,
        ids: list[Any],
        target: str,
        text: str,
        waitBetween: bool = False,
        settle: dict[str, Any] | None = None,
    ) -> None:
        """The waiting runs `ids` replaced by one block per value of `target`; `waitBetween`,
        a hold point sits between two blocks. All or none."""
        queue = self._ready("repeatSeries")
        if queue is None:
            return
        chosen = [int(i) for i in ids]
        heating = self._heating("repeatSeries", queue, self._requests(chosen), target)
        if heating is None:
            return
        self._submit(
            "repeatSeries",
            target,
            lambda: queue.repeat_series(
                chosen,
                target,
                text,
                wait_between=bool(waitBetween),
                settle=settle,
                **heating,
            ),
        )

    @action("lookController", bool, "QVariantList", str)
    def lookController(self, asked: bool, ids: list[Any], picked: str) -> None:
        """Keep `controller` for the series dialog, of the runs `ids` ([]: the open form's),
        with `picked` when the person chose one; `asked` false: the dialog needs none."""
        self._asked = ([int(i) for i in ids], picked) if asked else None
        self._show_controller()

    @action("confirmController")
    def confirmController(self) -> None:
        """Save the controller the dialog shows for the experiments of its runs."""
        if self._asked is None or not self.controller.get("pick"):
            return
        refs = [r.experiment for r in self._requests(self._asked[0])]
        try:
            self._controller.confirm(refs, self.controller["pick"]["channel"])
        finally:
            self._show_controller()

    def _requests(self, ids: list[int]) -> list[Any]:
        """The requests of the waiting runs `ids`, or of the open form with none."""
        if not ids:
            request = self._run.present_request()
            return [] if request is None else [request]
        try:
            return [entry.request for entry in self._selected(ids)]
        except KeyError:
            return []

    def _heating(
        self, action: str, queue: Any, requests: list[Any], target: str
    ) -> dict[str, Any] | None:
        """What a series of `requests` over `target` takes besides its values: over the
        temperature the confirmed controller, read now, which is the one the dialog shows.
        None: refused, and said."""
        if not (requests and queue.sets_temperature(requests[0], target)):
            return {}
        found = self._controller.confirmed([r.experiment for r in requests])
        shown = (self.controller.get("pick") or {}).get("channel")
        if not isinstance(found, Problem) and found[0] != shown:  # confirmed elsewhere
            found = Problem("controller-changed", {"channel": found[0]})
            if self._asked is not None:
                self._asked = (self._asked[0], "")  # show the one confirmed now
                self._show_controller()
        if isinstance(found, Problem):
            self.refusedProblem.emit(action, said(found))
            return None
        return {"controller": found[0], "made_on": found[1]}

    def _show_controller(self) -> None:
        requests = [] if self._asked is None else self._requests(self._asked[0])
        queue = self._hub.queue
        if not requests or queue is None:
            self._controller.bind((), "")
            self.assign(controller={})
            return
        refs = [r.experiment for r in requests]
        shown = self._controller.shown(refs, self._asked[1])
        channel = (shown["pick"] or {}).get("channel", "")
        self._controller.bind(refs, channel)
        # nothing chosen, or a channel a role of the runs holds: no Confirm cures that
        if problem := queue.controller_problem(requests, channel, limits=False):
            shown.update(confirmed=False, confirmable=False, why=said(problem))
        self.assign(controller=shown)

    @action("removeSeries", str)
    def removeSeries(self, series: str) -> None:
        """Take away the runs of series `series` that still wait, and its holds."""
        self._direct("removeSeries", series, lambda queue: queue.remove_series(series))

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
            self._refuse("edit", "unknown-entry", entry=entry_id)
            return
        if entry.kind == "hold":
            self._refuse("edit", "internal", detail="a hold point has nothing to edit")
            return
        if "settle" in (entry.request.series or {}):  # the form would lose it
            self._refuse("edit", "entry-temperature-step")
            return
        ref = entry.request.experiment
        # a plugin that cannot be read now gives no form: its values stay in the queue
        if broken := self._hub.control.problem(ref):
            self.refusedProblem.emit("edit", said(broken))
            return
        offer = self._experiments.offer(ref)
        if offer is None:
            self._refuse("edit", "unknown-experiment", experiment=ref)
            return
        # a list behind the folder would fill a form the next read drops, with its values
        now = self._hub.control.spec(ref)
        if now != self._experiments.spec(ref):
            self._experiments.reload()
            self._refuse("edit", "plugin-reading", plugin=offer.plugin)
            return
        try:
            request = queue.take(entry_id)
        except KeyError:
            self._refuse("edit", "unknown-entry", entry=entry_id)
            return
        place = next(i for i, e in enumerate(entries) if e.id == entry_id)
        try:
            problem = self._run.fill_form(request)
        except BaseException:  # the entry goes back; the action tells why
            self._put_back(queue, request, place, entry_id)
            raise
        if problem is not None:
            self._put_back(queue, request, place, entry_id)
            self.refusedProblem.emit("edit", said(problem))
            return
        self.done.emit("edit", ref)

    def _put_back(self, queue: Any, request: Any, place: int, entry_id: int) -> None:
        """An entry `edit` took but the form would not hold goes back, in a job (the core
        checks the request again). The core has no insert: the entry is added at the end and
        moved to its old place (the core clamps if the queue shrank meanwhile); if it cannot be
        added the window is told `entry-lost`."""

        def work() -> Any:
            entry = queue.add(request, back=True)
            by = place - (len(queue.view().entries) - 1)
            if by:
                queue.move(entry.id, by)
            return entry

        self._submit("putBack", entry_id, work)

    @action("clear")
    def clear(self) -> None:
        queue = self._hub.queue
        if queue is None:
            self._refuse("clear", "closed")
            return
        queue.clear()
        self.done.emit("clear", "")

    @action("run")
    def run(self) -> None:
        """Switch the queue on: it starts the first entry now, or when the going run ends.
        After a hold it is "Continue"."""
        seen = self._hold  # as pressed, as `proceed`'s
        queue = self._ready("run")
        if queue is not None and not self._changing("run"):
            epoch = queue.epoch
            self._submit("run", None, lambda: queue.run(seen, epoch))

    @action("setHoldAfter", bool)
    def setHoldAfter(self, on: bool) -> None:
        queue = self._hub.queue
        if queue is None:
            self._refuse("setHoldAfter", "closed")
            return
        queue.hold_after(bool(on))
        self.done.emit("setHoldAfter", bool(on))

    @action("proceed")
    def proceed(self) -> None:
        """After a hold: look at the instruments again and go on with the next entry."""
        seen = self._hold  # as pressed: the job may wait its turn
        queue = self._ready("proceed")
        if queue is not None and not self._changing("proceed"):
            epoch = queue.epoch
            self._submit("proceed", None, lambda: queue.proceed(seen, epoch))

    def _direct(
        self, action: str, entry_id: int | str, call: Callable[[Any], None]
    ) -> None:
        queue = self._hub.queue
        if queue is None:
            self._refuse(action, "closed")
            return
        try:
            call(queue)
        except KeyError:
            self._refuse(action, "unknown-entry", entry=entry_id)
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
        self._hub.lining_up = self.busy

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
        if not self.busy:
            self._hub.idle()  # a plugin folder change may have waited on the job

    def _ended(
        self, action: str, key: Any, outcome: Any, error: BaseException | None
    ) -> None:
        if action == "putBack":  # `edit` already told the refusal
            if error is not None:
                log.error("A taken entry was not put back: %s", error, exc_info=error)
                self._refuse("edit", "entry-lost")
            self._on_changed()
            return
        if error is None:
            if action == "add":
                self.done.emit(action, outcome.id)
            elif action in ("addSeries", "repeatSeries"):
                self.done.emit(action, len(outcome))
            else:
                self.done.emit(action, "")
            self._on_changed()
        elif isinstance(error, RunRefused):
            self._refused_by_core(action, key, error)
        elif isinstance(error, KeyError):  # a selected run left the queue meanwhile
            self._refuse(action, "unknown-entry", entry=error.args[0])
        else:
            log.error("Queue.%s failed: %s", action, error, exc_info=error)
            self._refuse(action, "internal", detail=one_line(error))

    def _refused_by_core(self, action: str, parameter: Any, error: RunRefused) -> None:
        """Say a refusal of the core: the summary's problem, the series' own, or what the run
        bridge says of a refused start."""
        confirm = _confirm_problem(error.problems)
        if confirm is not None:
            told = said(confirm)
        elif action in ("addSeries", "repeatSeries") and parameter in error.problems:
            told = self._series_said(error.problems[parameter])
        else:
            told = self._run.refusal(error)
        self.refusedProblem.emit(action, told)

    # End.

    def _stop_work(self) -> None:
        self._later.clear()  # the jobs end once the control is closed
