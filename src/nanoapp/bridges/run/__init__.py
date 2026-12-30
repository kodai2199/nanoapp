"""The Run bridge: the form of the experiment opened, and the run that goes (or went last).

The form is kept per experiment while the project is open. The run comes from the control's
`RunView`, read on the window's thread whenever the control says it changed (through a feed:
never touched from a core thread). What reads files or asks the core (the check, a file, the
start, an export) is a kit launch. Every refusal is `refusedProblem(action, problem)`, the
problem as `said` gives it (`code`, `facts`, `words`, `short`).
"""

from __future__ import annotations

import logging
import time
from pathlib import Path
from dataclasses import replace
from collections.abc import Callable, Mapping
from typing import Any

from nanoapp_core.errors import Refused
from nanoapp_core.experiments import Offer
from nanoapp_core.plugins import ExperimentSpec
from nanoapp_core.problems import Problem
from nanoapp_core.runcontrol import Request
from PySide6.QtCore import (
    Property,
    QObject,
    Qt,
    Signal,
    Slot,
)
from PySide6.QtGui import QFont, QFontMetricsF, QGuiApplication

from nanoapp.bridges._hub import Feed
from nanoapp_core.plotmodel import say
from nanoapp.bridges.base import (
    Bridge,
    action,
    problem_of,
    said,
    state,
)
from nanoapp.bridges.instruments import Instruments
from nanoapp.bridges.context import AppContext
from nanoapp.bridges.experiments import Experiments
from nanoapp.bridges.run import layout
from nanoapp.bridges.run.ask import RunAsk
from nanoapp.bridges.run.check import RunCheck
from nanoapp.bridges.run.confirm import RunConfirm
from nanoapp.bridges.run.gate import RunGate
from nanoapp.bridges.run.fields import (
    _Form,
    notes_of,
)
from nanoapp.bridges.run.form import NO_RUN, RunForm
from nanoapp.bridges.run.leave import RunLeave
from nanoapp.bridges.run.lines import RunLog
from nanoapp.bridges.run.notes import RunNotes
from nanoapp.bridges.run.parts import IDLE, Face
from nanoapp.bridges.run.plan import RunPlan
from nanoapp.bridges.run.plots import RunPlots
from nanoapp.bridges.run.start import RunStart
from nanoapp.bridges.run.view import RunView
from nanoapp.bridges.runs import Runs
from nanoapp.bridges.shell import Shell
from nanoapp.bridges.users import show_folder

log = logging.getLogger("nanoapp.run")


def copy_text(text: str) -> None:
    """Put `text` on the clipboard. Tests replace this."""
    QGuiApplication.clipboard().setText(text)


DETAIL_PX, BOLD = 12, 600  # Theme.textDetail and Theme.weightBold: the buttons' labels


def _measure() -> layout.Measure:
    """A label's width as the buttons draw it, in the app's font."""
    font = QFont(QGuiApplication.font())
    font.setPixelSize(DETAIL_PX)
    font.setWeight(QFont.Weight(BOLD))
    return QFontMetricsF(font).horizontalAdvance


class Run(Bridge):
    """The form of the opened experiment and the run that goes or went last.

    Form: `experiment`, `values`, `problems` (name -> problem), `fieldNotes` (name -> the small text a plugin put under a field, in the app's language), `name`, `sample`, `notes`,
    `folderName`, `nextOpen` (the running form open for edits, for the next run), `plan` (`{levels, counts, points, seconds}` of the levels the run will set, keyed by
    pick or parameter, `{}` when the experiment declares none), `drawings` (heading name, "" for the
    fields with no heading, to the author's paths `[{levels, dashed}]`; `{}` for none), `canStart`, `blocker` (a problem; a wrong field is code "field", facts {field},
    before a set of instruments blocker), `ownBlocker` (the same without a run going or the instruments moving: what is
    wrong with the form itself, which the queue will not take), `locked`. Run: `view` (the run's snapshot, as `RunSnapshot.to_json` says it, with
    `name`, `errorFacts`, `exported` and `kept` as rows), `usedRoles`, `plots`, `plot`, `log`. The run is one,
    whatever experiment is shown: `runRef` (the experiment it started from, kept after its end until
    another run starts or the project moves), `runExperiment` (its name) and `runShown` (the form
    shown is the run's, or there is no run yet); another experiment's page shows its own form, and
    that form is free (`locked` refuses only the running experiment's form: editing touches no instrument).
    `refusedProblem(action, problem)`: `locked`, `not-found`, `no-experiment`, `closed`, `no-run`,
    `not-saved`, a blocker's own, the runner's own (`error`) and the usual `not-writable`,
    `os-error`, `internal`; `done(action, detail)`; `ended(state)`.
    """

    done = Signal(str, str)  # action, detail
    ended = Signal(str)  # state
    connectionsSaved = Signal()  # Confirm wrote the project's connections

    experiment = state("QVariantMap", {})
    values = state("QVariantMap", {})
    problems = state("QVariantMap", {})
    picks = state("QVariantMap", {})
    hidden = state("QVariantList", [])
    pluginError = state("QVariant", None)
    columns = state("QVariantList", [])
    name = state(str, "")
    sample = state(str, "")
    notes = state(str, "")
    notesRun = state(str, "")
    nextNotes = state(str, "")
    folderName = state(str, "")
    canStart = state(bool, False)
    unavailable = state(str, "")
    blocker = state("QVariantMap", {})
    ownBlocker = state("QVariantMap", {})
    locked = state(bool, False)
    view = state("QVariantMap", IDLE)
    usedRoles = state("QVariantList", [])
    plots = state("QVariantList", [])
    plot = state(int, 0)
    runRef = state(str, "")
    runExperiment = state(str, "")
    runShown = state(bool, True)
    leaving = state(str, "")
    leaveFacts = state("QVariantMap", {})
    leaveCanForce = state(bool, False)
    leaveReason = state("QVariantMap", {})
    # every role's picks can run and are the project's saved choice, no Edit open: QML reads it
    confirmed = state(bool, False)
    confirmable = state(bool, False)  # Confirm may be pressed
    unready = state("QVariantMap", {})  # why the picks cannot run, confirmed or not
    replaced = state("QVariantMap", {})  # an instrument to be confirmed again
    confirming = state(bool, False)
    confirmation = state("QVariantList", [])
    confirmReady = state(bool, False)
    confirmAdds = state(bool, False)  # the sheet is for adding to the queue
    reading = state(str, "")  # the file field whose hook is asked about a new file
    files = state("QVariantMap", {})
    fieldNotes = state("QVariantMap", {})
    plan = state("QVariantMap", {})
    drawings = state("QVariantMap", {})
    nextOpen = state(bool, False)
    sheetOpen = state(bool, False)
    nextWas = state("QVariantMap", {})  # the values when that copy opened
    # the run going of the experiment on show, as it was started (`RunForm.as_run`): what the
    # page says of it comes from here, the form's values and picks are the next run's
    runForm = state("QVariantMap", NO_RUN)
    runPlan = state("QVariantMap", {})
    runDrawings = state("QVariantMap", {})
    log = Property(QObject, lambda s: s._log.model, constant=True)

    def __init__(
        self,
        context: AppContext,
        shell: Shell,
        instruments: Instruments,
        experiments: Experiments,
        runs: Runs,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(context, parent)
        self._shell = shell
        self._instruments: Any = instruments
        self._hub = instruments.hub
        self._experiments = experiments
        self._runs = runs
        self._connections: Any = (
            None  # the connections bridge; `use_connections` sets it
        )
        self.queue_add: Callable[[], None] = lambda: None  # the Queue adds
        self.queue_on: Callable[[], bool] = (
            _never  # the Queue bridge says when it feeds
        )
        self.clock: Callable[[], float] = time.monotonic  # the elapsed time's own clock
        # what a start in hand replaced, to put back if it is refused: the run shown, its state,
        # result and log
        self._preview = (
            ""  # the form's check's folder name: what a run not begun would get
        )
        face = Face(
            publish=lambda **changes: self._set(**changes),
            get=lambda name: getattr(self, name),
            language=lambda: self._context.language,
            clock=lambda: self.clock(),
            is_shut=lambda: self._shut,
        )
        self._edit = RunForm(
            self,
            shell=shell,
            context=context,
            experiments=experiments,
            face=face,
            schedule=self._schedule,
            fail=lambda: self._check.fail(),
            sync_shown=self._sync_shown,
            used_roles=self._used_roles,
            instruments_roles=lambda: self._instruments_roles(),
            current=lambda text: self._instruments.channel_key(text),
            spec=self._spec,
            candidates=lambda kind: (
                self._connections.candidates(kind) if self._connections else []
            ),
            open_control=lambda: self._hub.control is not None,
            not_locked=self._not_locked,
            locked_for=self._locked_for,
            running=lambda ref: self.locked and self._is_run_of(ref),
            next_notes=lambda: self.nextNotes,
            problems=lambda: self.problems,
            own_blocker=lambda: self.ownBlocker,
            refused=self._refuse,
            launch=self.launch,
            launching=self.launching,
            drop_launches=self.drop_launches,
            drop_confirm=lambda: self._confirm.drop(),
        )
        self._gate = RunGate(
            form=lambda: self._form,
            offer=lambda: self._offer,
            picks=self._edit.picks,
            connections=lambda: self._connections,
        )
        self._check = RunCheck(
            self,
            hub=self._hub,
            experiments=experiments,
            face=face,
            instruments=lambda: self._instruments,
            instruments_roles=lambda: self._instruments_roles(),
            form=lambda: self._form,
            offer=lambda: self._offer,
            unlisted=lambda: self._edit.unlisted,
            request=self._edit.request,
            off_instruments=self._edit.picks.off_instruments,
            in_rows=self._edit.picks.in_rows,
            unoffered=self._gate.unoffered,
            refresh_roles=self._edit.refresh_roles,
            launch=self.launch,
            launching=self.launching,
            unavailable=lambda: self.unavailable,
            busy=lambda: self.view["busy"],
            use_layout=lambda ref, layout: self.use_layout(ref, layout),
            files=lambda: self._edit.files,
        )
        self._plan = RunPlan(
            self,
            hub=self._hub,
            face=face,
            declares=self._declares_plan,
            request=self._edit.request,
            in_rows=lambda key: self._edit.picks.in_rows(self._edit.form, key),
            launch=self.launch,
            launching=self.launching,
            drop_launches=self.drop_launches,
            unavailable=lambda: self.unavailable,
        )
        self._going: Request | None = None  # the request `runForm` shows
        self._run_plan = RunPlan(
            self,
            hub=self._hub,
            face=face,
            declares=self._declares_plan,
            # none of a run whose experiment left: the page's declares are another's
            request=lambda: self._going if self.runForm["roles"] is None else None,
            launch=self.launch,
            launching=self.launching,
            drop_launches=self.drop_launches,
            unavailable=lambda: self.unavailable,
            key="runPlan",
            drawings="runDrawings",
        )
        self._log = RunLog(self)
        self._confirm = RunConfirm(
            launch=self.launch,
            drop_launches=self.drop_launches,
            publish=self._set,
            request=self._edit.request,
            language=lambda: self._context.language,
            refused=self._refuse,
            labels=self._parameter_labels,
        )
        self._plots = RunPlots(
            self,
            experiments=experiments,
            face=face,
            started=lambda: self._watch.shown.started,
        )
        self._leave = RunLeave(
            self,
            hub=self._hub,
            instruments=lambda: self._instruments,
            face=face,
            launch=self.launch,
            refused=self._refuse,
            notes=self._runs.keeper,
            apply=lambda view: self._watch.apply(view),
            on_changed=lambda: self._watch.on_changed(),
        )
        self._watch = RunView(
            self,
            hub=self._hub,
            experiments=experiments,
            runs=runs,
            check=self._check,
            leave=self._leave,
            run_log=self._log,
            plots=self._plots,
            face=face,
            own_run=self._own_run,
            used_roles=self._used_roles,
            starting=lambda: self._start.going,
            ended=lambda state: self.ended.emit(state),
        )
        self._start = RunStart(
            hub=self._hub,
            confirm=self._confirm,
            run_log=self._log,
            check=self._check,
            face=face,
            request=self.run_request,
            spec=lambda: self._spec(self._offer),
            offer=lambda: self._offer,
            unlisted=lambda: self._edit.unlisted,
            view=self._view,
            launch=self.launch,
            refused=self._refuse,
            is_leaving=lambda: self.is_leaving(),
            queue_on=lambda: self.queue_on(),
            added=lambda: self.queue_add(),
            sync_can_start=self._sync_can_start,
            on_changed=lambda: self._watch.on_changed(),
            own_run=self._own_run,
            began=lambda request: self._notes.began(request),
            shown_started=lambda: self._watch.shown.started,
        )
        self.ask_add = self._start.ask_add  # the queue's Add: the sheet first
        self.owed = self._check.owed  # and its wait for a file's hook
        self._asks = RunAsk(
            hub=self._hub,
            get=lambda name: getattr(self, name),
            done=lambda action, detail: self.done.emit(action, detail),
            data_folder=lambda: self._context.data_folder.path,
            # looked up at call time: tests replace them
            show_folder=lambda folder, root: show_folder(folder, root),
            export=self._export,
            copy=lambda text: copy_text(text),
            view=self._view,
            record=lambda paths, view: self._watch.exported(paths, view),
        )
        self._feed = Feed(parent=self)
        self._hub.pipe.add(self._feed)
        queued = Qt.ConnectionType.QueuedConnection
        self._feed.changed.connect(self._watch.on_changed, queued)
        self._feed.points.connect(self._watch.on_points, queued)
        self._feed.lines.connect(self._log.receive, queued)
        self._feed.layout.connect(self._watch.on_layout, queued)
        self._feed.queue.connect(self._leave.refresh, queued)
        shell.gate = (
            self.gate
        )  # every way out of a project asks here first, then the instruments
        experiments.on_open = self._edit.open
        experiments.on_listed = self._edit.offers_changed
        experiments.offersChanged.connect(self._edit.offers_changed)
        experiments.loadingChanged.connect(self._edit.offers_changed)
        runs.parametersWanted.connect(self.useParameters)
        self._notes = RunNotes(
            face=face,
            edit=self._edit,
            keep=runs.setNotes,
            starting=lambda: self._start.going,
        )
        self.viewChanged.connect(self._notes.follow)
        self.viewChanged.connect(self._run_moved_on)
        self.viewChanged.connect(self._sync_run_form)
        self.runShownChanged.connect(self._sync_run_form)
        self.experimentChanged.connect(self._sync_run_form)
        hub = self._hub
        runs.keeper.control = lambda: hub.control
        runs.heldNotesChanged.connect(self._leave.refresh, queued)
        runs.noted.connect(self._notes.noted)
        runs.moved.connect(self._moved_in_runs)
        runs.trashed.connect(self._watch.trashed)
        self._hub.subscribe(self._watch.control_moved)
        self._hub.on_changing = self._leave.refresh
        self._hub.on_stay = runs.keeper.stayed
        closing = getattr(instruments, "closingChanged", None)
        if closing is not None:  # the instruments zeroing or closing: nothing may start
            closing.connect(self._sync_can_start)
        shell.projectChanged.connect(self._project_moved)
        shell.userChanged.connect(self._project_moved)
        for signal in (
            instruments.instrumentsChanged,
            instruments.zeroingChanged,
            instruments.notSafeChanged,
            instruments.readyChanged,
            instruments.noLimitsChanged,
        ):
            signal.connect(self._check.instruments_moved)

    def _schedule(self) -> None:
        """The form changed: check it, and ask its plan."""
        self._check.schedule()
        self._plan.schedule()

    def _sync_run_form(self) -> None:
        """`runForm` and its plan: of the request a start is under way with, else of the run
        going, else of the one just over (its lines go with the page's own change, not before)."""
        view = self._view()
        going = view.request if view is not None and view.busy else None
        request = self._hub.starting or going or self._going
        shown = self._edit.as_run(request)
        # what a plan is of: not the notes, edited while it runs, nor the lines confirmed
        asked = None if shown is NO_RUN else replace(request, notes="", confirmation=())
        # a run left by its experiment has no plan here: the one shown goes too
        if asked != self._going or (shown["roles"] is None) != (
            self.runForm["roles"] is None
        ):
            self._going = asked
            self._run_plan.moved()  # before the new run is told: never another's plan
        if active := self._hub.starting or going:
            shown = {**shown, "holds": self._edit.holds(active)}
        self._set(runForm=shown)

    def _declares_plan(self) -> bool:
        spec = self._spec(self._offer)
        return spec is not None and (
            spec.plan or spec.drawing or any(p.drawing for p in spec.parameters)
        )

    def _own_run(self, ref: str) -> None:
        """The run (going, or last) belongs to experiment `ref`."""
        offer = self._experiments.offer(ref) if ref else None
        name = say(offer.name, self._context.language) if offer else ref
        self._set(runRef=ref, runExperiment=name)
        self._sync_shown()

    def _sync_shown(self) -> None:
        """`runShown`: the form shown is the run's experiment's (or there is no run yet)."""
        offer = self._offer
        # a run of an experiment not known here is shown on every form (nothing tells them apart)
        self._set(runShown=offer is None or self._is_run_of(offer.ref))

    def _set(self, **changes: Any) -> None:
        """Change what differs and tell it (see `assign`; the form shapes its own fields).
        `folderName` is never taken as given: the check's is a preview, kept for `_folder_name`;
        nor are `notes` (see `_box`)."""
        if "folderName" in changes:
            self._preview = changes.pop("folderName")
        changes.pop("notes", None)
        self.assign(
            **self._edit.shaped(changes),
            **self._notes.box(),
            folderName=self._folder_name(),
        )
        if "canStart" not in changes:
            self._sync_can_start()

    def _folder_name(self) -> str:
        """The `folderName` shown: the run's own folder, fixed at its start, while the form is
        the run's (going, or as the run left it: until it is edited); else the check's
        preview, which changes only when the form's inputs do (see `RunCheck`)."""
        start = getattr(self, "_start", None)
        form = self._edit.page_form
        if (
            self.view["folder"]
            and self.runShown
            and (self.locked or (form is not None and form.of_run))
            and not (start is not None and start.going)
        ):
            return Path(self.view["folder"]).name
        return self._preview

    def _sync_can_start(self) -> None:
        """`canStart` as the window sees it: the form's check says yes, and nothing goes
        (`busy`, `locked`, a start under way), the queue is off, no way out is under way and
        there is a control. Computed from the views, so a queue start or a leave clears it too."""
        can = (
            self._check.form_ok
            and self._offer is not None
            and self._edit.unlisted is None
            and not (
                self.view["busy"] or self.locked or self.confirming or self._start.going
            )
            and not (self.leaving or self.unavailable or self.is_leaving())
            and not self.queue_on()
        )
        unready = self._gate.unready()
        self._set(
            canStart=can,
            confirmed=self._gate.confirmed(),
            confirmable=self._form is not None and not self._gate.short(),
            unready=said(unready) if unready else {},
            replaced=said(replaced) if (replaced := self._gate.replaced()) else {},
        )

    def drop_forms(self, path: str) -> None:
        """The plugin in `path` was updated or replaced in Settings (see `RunForm`)."""
        self._edit.drop_forms(path)

    def queue_moved(self) -> None:
        """The queue bridge says it went on or off: `canStart` follows."""
        if not self._shut:
            self._sync_can_start()

    # The form.

    @property
    def _form(self) -> _Form | None:
        return self._edit.form

    @property
    def _offer(self) -> Offer | None:
        return self._edit.offer

    # The roles and their picks.

    @property
    def connections(self) -> Any:
        """The connections bridge (`use_connections`)."""
        return self._connections

    def use_connections(self, connections: Any) -> None:
        """Take the channels each role is offered from `connections` (the bridge of the open
        experiment's roles) and look again at the form when they change."""
        self._connections = connections
        connections.rolesChanged.connect(self._check.instruments_moved)
        connections.rolesChanged.connect(self._hold_picks)
        connections.rolesChanged.connect(self._sync_can_start)
        connections.rolesChanged.connect(self._sync_run_form)
        self.picksChanged.connect(self._hold_picks)
        self.experimentChanged.connect(self._follow_experiment)

    def _follow_experiment(self) -> None:
        """The form opened another experiment (or none): its roles are resolved and bound on
        the instruments page, and the last one's let go."""
        ref = str(self.experiment.get("ref", ""))
        if self._connections is not None and ref != self._connections.experiment:
            if ref:
                self._connections.open(ref)
            else:
                self._connections.close()

    def _hold_picks(self) -> None:
        """The page's binding and what the card shows follow the form's picks, in memory: only
        Confirm writes them."""
        form, offer, connections = self._form, self._offer, self._connections
        if form is None or offer is None or not form.picked:
            return
        if connections.experiment == offer.ref:
            picks = (form.picks or {}).items()
            connections.hold(
                {n: [p.channel for p in found if p.channel] for n, found in picks}
            )

    def _instruments_roles(self) -> list[Mapping[str, Any]]:
        """The channels that fit each role of the open experiment (one per role and channel,
        `role[i]` per place of a list): what the connections bridge offers."""
        return self._connections.rows() if self._connections is not None else []

    def _spec(self, offer: Offer | None) -> ExperimentSpec | None:
        return self._experiments.spec(offer.ref) if offer is not None else None

    @Slot(int, result="QVariantMap")
    def formLayout(self, width: int) -> dict[str, Any]:
        """The plan of the parameters card at `width` px (layout.py); empty without an experiment."""
        sections = (
            layout.form_sections(
                self.experiment,
                set(self.hidden),
                {n for n, paths in self.drawings.items() if paths},
            )
            if self.experiment
            else []
        )
        return layout.plan(sections, width, _measure())

    @Slot(int, "QVariantMap", "QVariantList", "QVariantList", result="QVariantMap")
    def picksLayout(
        self, width: int, picks: Mapping, hidden: list, roles: list
    ) -> dict[str, Any]:
        """The plan of the picks' settings: one section per pick that has settings, named as
        `_field` (`sources[1]`), in role then pick order; the picks of a list role pair."""
        sections = []
        for role in roles:
            name, fields = role["name"], role["settings"]
            for index in range(len(picks.get(name, ())) if fields else 0):
                key = f"{name}[{index}]" if role["shape"] == "list" else name
                sections.append({
                    "name": key, "role": name, "fields": fields, "drawing": False,
                    "hidden": [h[len(key) + 1 :] for h in hidden if h.startswith(f"{key}.")],
                })  # fmt: skip
        return layout.plan(sections, width, _measure())

    # The connections.

    @action("editConnections")
    def editConnections(self) -> None:
        """An Edit of the open experiment's connections: not confirmed until Confirm."""
        if self._offer is not None:
            self._gate.editing.add(self._offer.ref)
            self._sync_can_start()

    @action("confirmConnections")
    def confirmConnections(self) -> None:
        """Save the channels the form shows as the project's choice (also the ones it only
        suggested), in one write. Refused, saying why, when they cannot run or cannot be saved."""
        offer, form, connections = self._offer, self._form, self._connections
        if offer is None or form is None:
            raise Refused(Problem("no-experiment"))
        self._not_locked()
        if connections is None or connections.experiment != offer.ref:
            raise Refused(Problem("connections-unconfirmed"))
        # a channel dropped from a run taken back is accepted as shown, once the rest can run
        if problem := self._gate.short():
            raise Refused(problem)
        wanted = self._gate.wanted()
        connections.save(wanted)  # all or nothing
        form.dropped = {}
        self._gate.editing.discard(offer.ref)
        self._edit.carry_picks()
        try:
            connections.keep(wanted)
        finally:  # it is written, whatever else fails
            self._check.schedule()
            self._sync_can_start()
            self.connectionsSaved.emit()

    def run_request(self) -> Request | None:
        """The one way to a request that is started or queued: refused (`RunGate.refusal`) when
        the connections are not confirmed or cannot run. None with no experiment open."""
        request = self._edit.request()
        if request is not None and (problem := self._gate.refusal()):
            self._sync_can_start()
            raise Refused(problem)
        if request is None or self._connections is None:
            return request
        return replace(request, made_on=self._connections.approved(request.picked()))

    @action("addPick", str, str)
    def addPick(self, role: str, channel: str) -> None:
        """Pick one more instruments channel for `role`: at the end of a list, or in the only place of an
        optional role left empty. The check says when it is too many, or one channel twice."""
        self._edit.picks.add(role, channel)

    @action("removePick", str, int)
    def removePick(self, role: str, index: int) -> None:
        self._edit.picks.remove(role, index)

    @action("movePick", str, int, int)
    def movePick(self, role: str, source: int, target: int) -> None:
        """Move the pick of `role` from place `source` to place `target` (the run order)."""
        self._edit.picks.move(role, source, target)

    @action("setPickChannel", str, int, str)
    def setPickChannel(self, role: str, index: int, channel: str) -> None:
        """Pick another channel at place `index`; for an optional role "" leaves it out (None).
        A place just past the end adds a pick to a role with none."""
        self._edit.picks.set_channel(role, index, channel)

    @action("setPickSetting", str, int, str, "QVariant")
    def setPickSetting(self, role: str, index: int, name: str, value: Any) -> None:
        """Set one setting of the pick at `index` to what was typed (text, or a bool switch)."""
        self._edit.picks.set_setting(role, index, name, value)

    @action("setPickAtEnd", str, int, str)
    def setPickAtEnd(self, role: str, index: int, at_end: str) -> None:
        """Say how the pick at `index` ends: one of its channel's at_end values ("zero" or "keep")."""
        self._edit.picks.set_at_end(role, index, at_end)

    def _used_roles(self) -> list[str]:
        view = self._view()
        offer = self._offer
        if view is not None and view.busy and view.experiment:
            found = self._experiments.offer(view.experiment)
            offer = found or offer
        return [name for name, _kind in offer.roles] if offer is not None else []

    def _view(self) -> Any:
        control = self._hub.control
        return control.view() if control is not None else None

    def _locked_for(self, ref: str) -> bool:
        """A run goes and the form of `ref` is its own. Another experiment's form stays free, to
        set up the next measurement: editing a form touches no instrument."""
        if not self.locked or self._edit.held:
            return False
        return self._is_run_of(ref)

    def _is_run_of(self, ref: str) -> bool:
        """The run (going, or last) is `ref`'s; a run of an experiment not known here cannot be
        told from any form, so it is every form's."""
        run = self.runRef
        return not run or ref == run or self._experiments.offer(run) is None

    def _not_locked(self, ref: str | None = None) -> None:
        """Refuse `locked` while a run goes: the form (of `ref`, else the shown one) is not ours
        to change."""
        if ref is None and self._offer is not None:
            ref = self._offer.ref
        if self._locked_for(ref or ""):
            raise Refused(Problem("locked"))

    @action("setNext", bool)
    def setNext(self, on: bool) -> None:
        """While a run goes, open its form for the next run on the page (`on`) or shut it again:
        edits then reach the form, never the run, which went with the request it started from."""
        self.assign(nextOpen=bool(on))
        self._set_up_next("page", on, self.runRef)

    @action("setSheet", bool)
    def setSheet(self, on: bool) -> None:
        """The "Next run" sheet opened (`on`) or closed: as `setNext`, a run going or not."""
        self.assign(sheetOpen=bool(on))
        self._set_up_next("sheet", on, self.runRef if self.locked else None)

    def _run_moved_on(self) -> None:
        """The run the page's copy was opened over is over, or another experiment's goes: the copy
        is the form again, with what was typed in it."""
        over = not self.view["busy"] or self._edit.outlived("page", self.runRef)
        if self.nextOpen and over:
            self.assign(nextOpen=False)
            self._edit.let_go("page", keep=True, asking=self.confirming)
            self._set()

    def _set_up_next(self, who: str, on: bool, run_ref: str | None) -> None:
        if on:
            self._edit.hold(who, run_ref)
        else:
            self._edit.let_go(who)
        self._set()  # what the next run's notes are
        if on and self.owed():  # an answer dropped while the form was locked
            self._check.schedule()

    @action("setValue", str, "QVariant")
    def setValue(self, name: str, value: Any) -> None:
        """Set the field `name` of the form to what was typed (text, or a bool switch)."""
        self._edit.set_value(name, value)

    @action("setName", str)
    def setName(self, text: str) -> None:
        self._edit.set_name(text)

    @action("setSample", str)
    def setSample(self, text: str) -> None:
        self._edit.set_sample(text)

    @action("setNotes", str, str, str)
    def setNotes(self, folder: str, text: str, over: str | None = None) -> None:
        """Set the notes typed in the box while it was that of `folder` (as `notesRun` said, or `form:` or `next:`
        and the experiment); `over` is what the box said before."""
        self._notes.typed(folder, text, over)

    def _moved_in_runs(self, old: str, new: str) -> None:
        if self._hub.control is not None:
            self._hub.control.follow(Path(old), Path(new))

    @action("defaults")
    def defaults(self) -> None:
        """Put the declared defaults in the fields."""
        self._edit.defaults()

    @action("useParameters", str, "QVariantMap")
    def useParameters(self, ref: str, record: Mapping) -> None:
        """Open the experiment `ref` with what the record of a past run says: `{values, units,
        sample, picks}`, each role's picks a list of `{channel, settings, units, atEnd}`. A field it has
        no value for, or one in another unit, takes its default. A channel the instruments no
        longer has is dropped and the form says `not-on-instruments`."""
        self._edit.use_parameters(ref, record)

    def relabel(self) -> None:
        """The app's language changed: the shown experiment again, its texts in it."""
        self._plots.relabel()
        if self._offer is not None:
            self._set(experiment=self._edit.experiment_map(self._offer))
            if self._edit.form is not None:
                self._set(fieldNotes=notes_of(self._edit.form, self._context.language))
        if self.runRef:
            self._own_run(self.runRef)
        if self.confirming:
            self._confirm.relabel()

    # The check.

    # Starting.

    @action("start")
    def start(self) -> None:
        """Start a run from the form. The control's check is the rule: a refusal says why. An
        experiment that declares `confirm` is asked first: `confirming` turns true, then
        `confirmation` holds the lines (`confirmReady` once they are in, even if there are none),
        and `confirmStart()` starts the run."""
        self._start.start()

    @action("confirmStart")
    def confirmStart(self) -> None:
        """Start the run with the lines on show (Ctrl+Enter, or the button). The form must be
        the confirmed one: `stale` otherwise, and the dialog goes."""
        self._start.confirm_start()

    @action("cancelConfirm")
    def cancelConfirm(self) -> None:
        """Close Before run: nothing starts."""
        self._start.cancel()

    # File parameters (F7).

    @action("chooseFile", str, str)
    def chooseFile(self, name: str, path: str) -> None:
        """Read the file at `path` (a local path or a `file:` URL, what the dialog gives) for the
        file field `name`; `files` and `values` show it, or `problems[name]` says why not
        (`bad-suffix` [suffixes], `too-big` [kB], `unreadable` [why], `not-local` [the text]).
        An empty path (a dialog cancelled) does nothing."""
        self._edit.files.choose(name, path)

    @action("readFileAgain", str)
    def readFileAgain(self, name: str) -> None:
        """Read the file of the field `name` again, from where it was picked (after it changed
        on disk: `files[name].changed`). Nothing else changes before."""
        self._edit.files.again(name)

    def present_request(self) -> Request | None:
        """The form as a request to look at (previews), or None; never started or queued."""
        return self._edit.request()

    @property
    def unlisted(self) -> Problem | None:
        """Why the form on show has no offer in the list any more."""
        return self._edit.unlisted

    def fill_form(self, request: Request) -> Problem | None:
        """Give the form a request taken back from the queue and show its experiment.
        Answers None when done, else the problem that refused (`locked`, `unknown-experiment`)."""
        return self._edit.fill(request)

    def refusal(self, error: BaseException) -> dict[str, Any]:
        """A refused start as the page says it (`said`), for a bridge that starts runs."""
        return self._start.refusal(error)

    def _export(
        self, folder: Path, kind: str, done: Callable[[list[str]], None]
    ) -> None:
        def failed(error: BaseException) -> None:
            self._refuse("export", said(problem_of(error, (), "export")))

        self._runs.launch_export(folder, kind, done, failed, by="page")

    def _refuse(self, action: str, told: dict[str, Any]) -> None:
        """Say that `action` was refused, from a launch's end (`told`: the problem as `said`)."""
        self.refusedProblem.emit(action, told)

    def _parameter_labels(self) -> dict[str, Any]:
        """The shown experiment's parameters' labels by name, as the author wrote them."""
        offer = self._offer
        if offer is None:
            return {}
        return {p.name: p.label for p in offer.parameters}

    # Leaving the project (or the app) while a run goes or runs wait.

    def is_leaving(self) -> bool:
        """True while a way out is asked or made (see `RunLeave.is_leaving`)."""
        return self._leave.is_leaving()

    def gate(self, change: Callable[[], None], hold: bool = False) -> bool:
        """The gate of every way out (the shell's, the window's close): see `RunLeave.gate`."""
        return self._leave.gate(change, hold)

    @action("leaveStay")
    def leaveStay(self) -> None:
        """Drop the way out asked: the project stays as it is."""
        self._leave.stay()

    @action("leaveConfirm")
    def leaveConfirm(self) -> None:
        """Leave: the queue off and held, the run going asked to end."""
        self._leave.confirm()

    @action("leaveAnyway")
    def leaveAnyway(self) -> None:
        """Stop waiting for a run that will not end (see `RunLeave.anyway`)."""
        self._leave.anyway()

    # The run.

    def use_layout(self, ref: str, layout: Mapping[str, Any] | None) -> None:
        """The layout (`{"columns", "plots"}`) the form's last check gave experiment `ref`: see
        `RunPlots.use_layout`."""
        self._plots.use_layout(ref, layout)

    def apply_layout(self) -> None:
        """A run shown and no point has come: its plots again from the layout."""
        self._plots.apply_layout()

    @action("setPlot", int)
    def setPlot(self, index: int) -> None:
        """Show plot number `index` (a wrong one changes nothing)."""
        if 0 <= index < len(self.plots):
            self._set(plot=index)

    # What a person asks of the run.

    @action("pause")
    def pause(self) -> None:
        self._asks.ask(lambda control: control.pause())

    @action("resume")
    def resume(self) -> None:
        self._asks.ask(lambda control: control.resume())

    @action("stop")
    def stop(self) -> None:
        """Ask the run to stop (never lost, even while it starts)."""
        queue = self._hub.queue
        if queue is not None:  # nor does what is still being added go on after it
            queue.renew()
        self._asks.stop()

    @action("showFolder")
    def showFolder(self) -> None:
        """Show the run's folder in the file manager."""
        self._asks.show_folder()

    @action("export", str)
    def export(self, kind: str) -> None:
        """Write the finished run as `csv`, `feather` or `png` into its `exports/` folder."""
        self._asks.export(kind)

    @action("copyDetails")
    def copyDetails(self) -> None:
        """Put the failure's details on the clipboard."""
        self._asks.copy_details()

    # Following the hub and the shell.

    def _project_moved(self) -> None:
        """Another project (or none), or another user: what was typed is dropped."""
        self._gate.editing.clear()
        self.drop_launches("confirm")
        self._plan.reset()
        self._going = None
        self._run_plan.reset()
        self._edit.drop_reads()
        self._leave.reset()
        self._edit.reset()
        self._watch.reset()
        self._start.reset()
        self._set(runRef="", runExperiment="")
        self._sync_shown()
        self._log.clear()
        self._plots.clear()
        self._edit.show()
        self._check.reset()
        self._watch.forget()

    # The end.

    def _stop_work(self) -> None:
        self._feed.blockSignals(True)  # nothing more is heard of the run
        self._hub.checking = None
        self._check.stop()
        self._plan.stop()
        self._run_plan.stop()
        self._edit.files.stop()
        self._leave.stop()
        self._watch.stop()
        self._log.stop()


def _never() -> bool:
    return False
