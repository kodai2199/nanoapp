"""The Run bridge: the form of the experiment opened, and the run that goes (or went last).

The form is kept per experiment while the project is open. The run comes from the control's
`RunView`, read on the window's thread whenever the control says it changed (through a feed:
never touched from a core thread). What reads files or asks the core (the check, a file, the
start, an export) is a kit launch. Every refusal is `refused(action, code, detail)`; a blocker's
detail is the JSON text of a list (so is a hold's, and the dict of `abandoned`), a form field's is
its name.
"""

from __future__ import annotations

import json
import logging
import math
import time
from collections.abc import Callable, Mapping
from dataclasses import replace
from pathlib import Path
from typing import Any

from nanoapp_core.errors import Refused, RunRefused
from nanoapp_core.experiments import Offer
from nanoapp_core.plugins import ExperimentSpec
from nanoapp_core.runcontrol import Request
from PySide6.QtCore import (
    Property,
    QObject,
    Qt,
    Signal,
)
from PySide6.QtGui import QGuiApplication

from nanoapp.bridges._hub import Feed
from nanoapp.bridges._text import in_language
from nanoapp.bridges.base import (
    Bridge,
    action,
    one_line,
    refuse,
    state,
)
from nanoapp.bridges.bench import Bench
from nanoapp.bridges.context import AppContext
from nanoapp.bridges.experiments import Experiments, blocker_detail
from nanoapp.bridges.run.check import RunCheck
from nanoapp.bridges.run.confirm import RunConfirm
from nanoapp.bridges.run.fields import (
    _Form,
)
from nanoapp.bridges.run.files import (
    _file_entry,
    _is_file,
)
from nanoapp.bridges.run.form import RunForm
from nanoapp.bridges.run.leave import RunLeave
from nanoapp.bridges.run.lines import RunLog
from nanoapp.bridges.run.plots import RunPlots
from nanoapp.bridges.run.view import RunView
from nanoapp.bridges.runs import (
    EXPORT_KINDS,
    Runs,
    _write_export,
)
from nanoapp.bridges.shell import Shell
from nanoapp.bridges.users import show_folder

log = logging.getLogger("nanoapp.run")

JOIN_WAIT = 5.0


def copy_text(text: str) -> None:
    """Put `text` on the clipboard. Tests replace this."""
    QGuiApplication.clipboard().setText(text)


class Run(Bridge):
    """The form of the opened experiment and the run that goes or went last.

    Form: `experiment`, `values`, `problems` (name -> {code, detail}), `name`, `sample`, `notes`,
    `folderName`, `canStart`, `blocker` ({code, detail}: a wrong field is code "field", detail [name],
    before a bench blocker), `ownBlocker` (the same without a run going or the bench moving: what is
    wrong with the form itself, which the queue will not take), `locked`. Run: `state`, `busy`, `runTitle`, `runName`, `points`,
    `doneCount`, `total`, `progress`, `elapsed`, `remaining`, `started`, `folder`, `result`,
    `awakeProblem`, `noLimits`, `simulated`, `usedRoles`, `plots`, `plot`, `log`. The run is one,
    whatever experiment is shown: `runRef` (the experiment it started from, kept after its end until
    another run starts or the project moves), `runExperiment` (its name) and `runShown` (the form
    shown is the run's, or there is no run yet); another experiment's page shows its own form, and
    that form is free (`locked` refuses only the running experiment's form: editing touches no instrument).
    `refused(action, code, detail)`: `locked`, `not-found`, `no-experiment`, `no-bench`, `field`,
    `no-run`, `not-saved`, `invalid`, `refused` (the runner's), a blocker's code (detail: JSON list)
    and the usual `not-writable`, `os-error`, `internal`; `done(action, detail)`; `ended(state)`.
    """

    done = Signal(str, str)  # action, detail
    ended = Signal(str)  # state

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
    folderName = state(str, "")
    canStart = state(bool, False)
    unavailable = state(str, "")
    blocker = state("QVariantMap", {})
    ownBlocker = state("QVariantMap", {})
    locked = state(bool, False)
    busy = state(bool, False)
    runTitle = state(str, "")
    runName = state(str, "")
    points = state(int, 0)
    doneCount = state(int, 0)
    total = state(int, 0)
    progress = state(float, -1.0)
    elapsed = state(float, -1.0)
    remaining = state(float, -1.0)
    started = state(float, 0.0)
    folder = state(str, "")
    result = state("QVariantMap", {})
    awakeProblem = state(str, "")
    noLimits = state("QVariantList", [])
    simulated = state(bool, False)
    usedRoles = state("QVariantList", [])
    plots = state("QVariantList", [])
    plot = state(int, 0)
    runRef = state(str, "")
    runExperiment = state(str, "")
    runShown = state(bool, True)
    leaving = state(str, "")
    leaveFacts = state("QVariantMap", {})
    leaveCanForce = state(bool, False)
    leaveReason = state(str, "")
    confirming = state(bool, False)
    confirmation = state("QVariantList", [])
    confirmReady = state(bool, False)
    files = state("QVariantMap", {})
    log = Property(QObject, lambda s: s._log.model, constant=True)
    # declared last: in this class body it hides the kit's `state`
    state = state(str, "idle")

    def __init__(
        self,
        context: AppContext,
        shell: Shell,
        bench: Bench,
        experiments: Experiments,
        runs: Runs,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(context, parent)
        self._shell = shell
        self._bench: Any = bench
        self._hub = bench.hub
        self._experiments = experiments
        self._runs = runs
        self.queue_on: Callable[[], bool] = (
            _never  # the Queue bridge says when it feeds
        )
        self.clock: Callable[[], float] = time.monotonic  # the elapsed time's own clock
        # what a start in hand replaced, to put back if it is refused: the run shown, its state,
        # result and log
        self._before_start: (
            tuple[float | None, str, dict[str, Any], tuple[list[dict[str, Any]], bool]]
            | None
        ) = None
        self._starting = False
        self._ran_before = ""  # the run's experiment before a start under way
        self._shut = False
        self._edit = RunForm(
            self,
            shell=shell,
            context=context,
            experiments=experiments,
            publish=lambda **changes: self._set(**changes),
            schedule=lambda: self._check.schedule(),
            fail=lambda: self._check.fail(),
            sync_shown=self._sync_shown,
            used_roles=self._used_roles,
            bench_roles=lambda: self._bench_roles(),
            spec=self._spec,
            not_locked=self._not_locked,
            locked_for=self._locked_for,
            record_notes=self._record_notes,
            problems=lambda: self.problems,
            refused=self._refuse,
            launch=self.launch,
            launching=self.launching,
            drop_launches=self.drop_launches,
            drop_confirm=lambda: self._confirm.drop(),
            is_shut=lambda: self._shut,
        )
        self._check = RunCheck(
            self,
            hub=self._hub,
            experiments=experiments,
            bench=lambda: self._bench,
            bench_roles=lambda: self._bench_roles(),
            form=lambda: self._form,
            offer=lambda: self._offer,
            request=self._edit.request,
            off_bench=self._edit.picks.off_bench,
            refresh_roles=self._edit.refresh_roles,
            publish=lambda **changes: self._set(**changes),
            launch=self.launch,
            launching=self.launching,
            language=lambda: self._context.language,
            unavailable=lambda: self.unavailable,
            busy=lambda: self.busy,
            is_shut=lambda: self._shut,
            use_layout=lambda ref, layout: self.use_layout(ref, layout),
        )
        self._log = RunLog(self)
        self._confirm = RunConfirm(
            launch=self.launch,
            drop_launches=self.drop_launches,
            publish=self._set,
            request=self._edit.request,
            language=lambda: self._context.language,
            refused=self._refuse,
        )
        self._plots = RunPlots(
            self,
            experiments=experiments,
            publish=lambda **changes: self._set(**changes),
            get=lambda name: getattr(self, name),
            language=lambda: self._context.language,
            started=lambda: self._watch.shown.started,
        )
        self._leave = RunLeave(
            self,
            hub=self._hub,
            bench=lambda: self._bench,
            publish=lambda **changes: self._set(**changes),
            get=lambda name: getattr(self, name),
            launch=self.launch,
            refused=self._refuse,
            clock=lambda: self.clock(),
            apply=lambda view: self._watch.apply(view),
            on_changed=lambda: self._watch.on_changed(),
            is_shut=lambda: self._shut,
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
            publish=lambda **changes: self._set(**changes),
            get=lambda name: getattr(self, name),
            own_run=self._own_run,
            used_roles=self._used_roles,
            starting=lambda: self._starting,
            ran=self._edit.ran,
            clock=lambda: self.clock(),
            ended=lambda state: self.ended.emit(state),
            is_shut=lambda: self._shut,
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
        )  # every way out of a project asks here first, then the bench
        experiments.on_open = self._edit.open
        experiments.on_listed = self._edit.resolve_wanted
        experiments.offersChanged.connect(self._edit.offers_changed)
        experiments.loadingChanged.connect(self._edit.resolve_wanted)
        runs.parametersWanted.connect(self.useParametersWithRoles)
        self._hub.subscribe(self._watch.control_moved)
        self._hub.on_changing = self._leave.refresh
        closing = getattr(bench, "closingChanged", None)
        if closing is not None:  # the bench zeroing or closing: nothing may start
            closing.connect(self._sync_can_start)
        shell.projectChanged.connect(self._project_moved)
        shell.userChanged.connect(self._project_moved)
        for signal in (
            bench.rolesChanged,
            bench.instrumentsChanged,
            bench.zeroingChanged,
            bench.notSafeChanged,
            bench.readyChanged,
        ):
            signal.connect(self._check.bench_moved)

    def _own_run(self, ref: str) -> None:
        """The run (going, or last) belongs to experiment `ref`."""
        offer = self._experiments.offer(ref) if ref else None
        name = in_language(offer.name, self._context.language) if offer else ref
        self._set(runRef=ref, runExperiment=name)
        self._sync_shown()

    def _sync_shown(self) -> None:
        """`runShown`: the form shown is the run's experiment's (or there is no run yet)."""
        offer = self._offer
        # a run of an experiment not known here is shown on every form (nothing tells them apart)
        self._set(runShown=offer is None or self._is_run_of(offer.ref))

    def _set(self, **changes: Any) -> None:
        """Change what differs and tell it (see `assign`): a file field shows what was read, and
        a file's own problem stays with the form's."""
        form = self._form
        if form is not None and "values" in changes:  # a file shows what was read
            changes["values"] = {
                key: _file_entry(value, key in form.changed)
                if _is_file(value)
                else value
                for key, value in changes["values"].items()
            }
        if form is not None and form.file_problems and "problems" in changes:
            changes["problems"] = {**changes["problems"], **form.file_problems}
        self.assign(**changes)
        if "canStart" not in changes:
            self._sync_can_start()

    def _sync_can_start(self) -> None:
        """`canStart` as the window sees it: the form's check says yes, and nothing goes
        (`busy`, `locked`, a start under way), the queue is off, no way out is under way and
        there is a control. Computed from the views, so a queue start or a leave clears it too."""
        can = (
            self._check.form_ok
            and not (self.busy or self.locked or self.confirming or self._starting)
            and not (self.leaving or self.unavailable or self.is_leaving())
            and not self.queue_on()
        )
        self._set(canStart=can)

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

    def _bench_roles(self) -> list[Mapping[str, Any]]:
        """The Bench bridge's `roles` entries (one per role, `role[i]` per place of a list)."""
        return list(getattr(self._bench, "roles", ()))

    def _spec(self, offer: Offer | None) -> ExperimentSpec | None:
        return self._experiments.spec(offer.ref) if offer is not None else None

    @action("addPick", str, str)
    def addPick(self, role: str, channel: str) -> None:
        """Pick one more bench channel for `role`: at the end of a list, or in the only place of an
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

    @action("setPickEnding", str, int, str)
    def setPickEnding(self, role: str, index: int, ending: str) -> None:
        """Say how the pick at `index` ends: one of its channel's endings ("zero" or "keep")."""
        self._edit.picks.set_ending(role, index, ending)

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
        if not self.locked:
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
            refuse("locked")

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

    @action("setNotes", str)
    def setNotes(self, text: str) -> None:
        """Set the notes: of the form, and, while a run goes or the form is as the last run left
        it, of the run's record (through the control)."""
        self._edit.set_notes(text)

    def _record_notes(self, text: str) -> None:
        control = self._hub.control
        if control is None or not (
            self.runShown
            and (self.locked or (self._edit.since_run and self._watch.shown.ended))
        ):
            return
        try:
            control.set_notes(text)
        except ValueError as error:
            refuse("not-saved", one_line(error))
        except Refused as error:
            refuse("refused", one_line(error))

    @action("defaults")
    def defaults(self) -> None:
        """Put the declared defaults in the fields."""
        self._edit.defaults()

    @action("useParameters", str, "QVariantMap", str)
    def useParameters(self, ref: str, values: Mapping, sample: str) -> None:
        """Open the experiment `ref` with these parameters and sample (what a past run used)."""
        self._edit.use_parameters(ref, values, sample, None)

    @action("useParameters", str, "QVariantMap", str, "QVariantMap")
    def useParametersWithRoles(
        self, ref: str, values: Mapping, sample: str, roles: Mapping | None
    ) -> None:
        """`useParameters`, and the picks of the run too: role -> [{channel, settings, atEnd}]
        (the form's `picks` shape). A channel the bench no longer has is dropped and the form
        says `not-on-bench`. None or empty leaves the picks as they are."""
        self._edit.use_parameters(ref, values, sample, roles)

    def relabel(self) -> None:
        """The app's language changed: the shown experiment again, its texts in it."""
        self._plots.relabel()
        if self._offer is not None:
            self._set(experiment=self._edit.experiment_map(self._offer))
        if self.runRef:
            self._own_run(self.runRef)
        if self.confirming:
            self._confirm.relabel()

    # The check.

    # Starting.

    def _preflight(self) -> tuple[Request, Any]:
        """The request and the control, when a run may start now; else the refusal."""
        request = self._edit.request()
        control = self._hub.control
        if request is None:
            refuse("no-experiment")
        if control is None:
            if self.unavailable:
                refuse("unavailable", _listed(self.unavailable))
            refuse("no-bench")
        if self.is_leaving():
            refuse("leaving")
        if self.queue_on():
            refuse("queue-on")
        if self._starting:
            refuse("run-active", _listed(""))
        changing = self._hub.changing_for(request)
        if changing:
            refuse("plugin-changing", _listed(changing))
        return request, control

    @action("start")
    def start(self) -> None:
        """Start a run from the form. The control's check is the rule: a refusal says why. An
        experiment that declares `confirm` is asked first: `confirming` turns true, then
        `confirmation` holds the lines (`confirmReady` once they are in, even if there are none),
        and `confirmStart()` starts the run."""
        if self.confirming:
            refuse("confirming")
        request, control = self._preflight()
        spec = self._spec(self._offer)
        if spec and spec.confirm and getattr(control, "confirm", None):
            self._confirm.ask(control, request)
            return
        self._begin(control, request)

    @action("confirmStart")
    def confirmStart(self) -> None:
        """Start the run with the lines on show (Ctrl+Enter, or the button). The form must be
        the confirmed one: `stale` otherwise, and the dialog goes."""
        if not self.confirming or not self._confirm.ready:
            refuse("no-confirmation")
        lines = self._confirm.accept()
        request, control = self._preflight()
        self._begin(control, replace(request, confirmation=lines))

    @action("cancelConfirm")
    def cancelConfirm(self) -> None:
        """Close Before run: nothing starts."""
        self._confirm.drop()
        self._sync_can_start()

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
        """The form as a request (what the queue adds), or None with no experiment open."""
        return self._edit.request()

    def fill_form(self, request: Request) -> str:
        """Give the form a request taken back from the queue and show its experiment.
        Answers "" when done, else the code that refused (`locked`, `not-found`)."""
        return self._edit.fill(request)

    def _begin(self, control: Any, request: Request) -> None:
        self._starting = True
        self._ran_before = self.runRef
        # the last run's end, result and log are not the new run's: gone from now, and back if
        # this start is refused (`_start_ended`)
        self._before_start = (
            self._watch.shown.started,
            self.state,
            self.result,
            self._log.keep(),
        )
        self._log.clear()
        self._own_run(request.experiment)
        self._edit.ran()
        self._set(busy=True, locked=True, state="starting", result={})
        self.launch(
            "start",
            lambda: control.start(request),
            lambda outcome: self._start_ended(None),
            self._start_ended,
        )

    def _start_ended(self, error: BaseException | None) -> None:
        self._starting = False
        before, self._before_start = self._before_start, None
        self._sync_can_start()
        self._watch.on_changed()  # the view is what says busy
        if error is None:
            return
        if (
            before is not None and self._watch.shown.started == before[0]
        ):  # no run began
            self._log.restore(before[3])
            if not self.busy:
                self._set(state=before[1], result=before[2])
        # no run of ours began: the last one, or the one that goes (it refused us), stays the
        # page's it was
        view = self._view()
        going = view.experiment if view is not None and view.busy else ""
        self._own_run(going or self._ran_before)
        if isinstance(error, RunRefused):
            blocker = error.blockers[0] if error.blockers else None
            if blocker is not None:
                self._refuse(
                    "start",
                    blocker.code,
                    blocker_detail(
                        blocker,
                        self._context.language,
                        self._offer.kind_labels if self._offer else None,
                    ),
                )
            elif error.problems:
                self._refuse("start", "field", [next(iter(error.problems))])
            else:
                self._refuse("start", "refused", one_line(error))
        elif isinstance(error, Refused):
            self._refuse("start", "refused", one_line(error))
        else:
            log.error("The run did not start: %s", error, exc_info=error)
            self._refuse("start", "internal", one_line(error))
        self._check.schedule()

    def _refuse(self, action: str, code: str, detail: Any = "") -> None:
        """Say that `action` was refused, from a launch's end: a list or a dict as `detail` goes
        as JSON text, a text as it is."""
        self.refused.emit(
            action, code, detail if isinstance(detail, str) else json.dumps(detail)
        )

    # Leaving the project (or the app) while a run goes or runs wait.

    def is_leaving(self) -> bool:
        """True while the way out is being asked or made, the bench's own included (it
        zeroes, closes or holds a change): no run starts, the queue refuses to feed."""
        if self.leaving:
            return True
        way_out = getattr(self._bench, "way_out", None)
        try:
            return bool(way_out is not None and way_out())
        except (
            Exception
        ):  # defensive, a bench that cannot answer is not in the way: logged, go on
            log.exception("The bench was not asked about the way out")
            return False

    def gate(self, change: Callable[[], None], hold: bool = False) -> bool:
        """The gate of every way out (the shell's, the window's close): see `RunLeave.gate`."""
        return self._leave.gate(change, hold)

    @action("leaveStay")
    def leaveStay(self) -> None:
        """Drop the way out asked: the project stays as it is."""
        self._leave.stay()

    @action("leaveConfirm")
    def leaveConfirm(self) -> None:
        """Leave: the queue off and cleared, the run going asked to end."""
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

    def _ask(self, call: Callable[[Any], Any]) -> None:
        control = self._hub.control
        if control is None:
            refuse("no-run")
        try:
            call(control)
        except Refused as error:
            refuse("refused", one_line(error))

    @action("pause")
    def pause(self) -> None:
        self._ask(lambda control: control.pause())

    @action("resume")
    def resume(self) -> None:
        self._ask(lambda control: control.resume())

    @action("stop")
    def stop(self) -> None:
        """Ask the run to stop (never lost, even while it starts)."""
        control = self._hub.control
        if control is None:
            refuse("no-run")
        if not control.stop() and not self._stop_queue():
            refuse("no-run")

    def _stop_queue(self) -> bool:
        """A Stop with no run to stop: in the gap between two runs of a queue that is on,
        the queue holds as "stopped" instead (True)."""
        queue = self._hub.queue
        if queue is None:
            return False
        try:
            return bool(queue.stop())
        except Exception:  # defensive, Stop then says there is no run: logged
            log.exception("The queue was not stopped")
            return False

    def _folder(self) -> Path:
        folder = self.folder
        if not folder:
            refuse("no-run")
        return Path(folder)

    @action("showFolder")
    def showFolder(self) -> None:
        """Show the run's folder in the file manager."""
        folder = self._folder()
        shown = show_folder(folder, self._context.data_folder.path)
        if shown is None:
            refuse("not-found", str(folder))
        if not shown:
            refuse("os-error", str(folder))
        self.done.emit("showFolder", str(folder))

    @action("export", str)
    def export(self, kind: str) -> None:
        """Write the finished run as `csv`, `feather` or `png` into its `exports/` folder."""
        if kind not in EXPORT_KINDS:
            refuse("invalid", kind)
        folder = self._folder()
        if self.busy:
            refuse("in-run", str(folder))
        self.launch("export", lambda: _write_export(folder, kind), self._exported)

    def _exported(self, paths: list[str]) -> None:
        self._watch.exported(paths, self._view())
        shown = (
            paths[0] if len(paths) == 1 else str(Path(paths[0]).parent) if paths else ""
        )
        self.done.emit("export", shown)

    @action("copyDetails")
    def copyDetails(self) -> None:
        """Put the failure's details on the clipboard."""
        result = self.result
        if not result:
            refuse("no-run")
        copy_text("\n".join(t for t in (result["error"], result["errorDetail"]) if t))
        self.done.emit("copyDetails", "")

    # Following the hub and the shell.

    def _project_moved(self) -> None:
        """Another project (or none), or another user: what was typed is dropped."""
        self.drop_launches("confirm")
        self._edit.drop_reads()
        self._leave.reset()
        self._edit.reset()
        self._watch.reset()
        self._starting = False
        self._before_start = None
        self._set(runRef="", runExperiment="")
        self._sync_shown()
        self._log.clear()
        self._plots.clear()
        self._edit.show()
        self._check.reset()
        self._set(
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

    # The end.

    def shutdown(self) -> None:
        """Wait for the launches (the app is quitting); one that does not end is left, its
        result unread."""
        self._shut = True
        self._hub.checking = None
        self._check.stop()
        self._edit.files.stop()
        self._leave.stop()
        self._watch.stop()
        self._log.stop()
        for key in self.join_launches(JOIN_WAIT):
            log.error("A run job (%s) did not end in %s seconds", key, JOIN_WAIT)
        self.drop_launches()

    def release(self) -> None:
        """Cut what this bridge keeps to itself, after `shutdown()` (see `Running.close`)."""
        self._shut = True
        self.release_launches()
        self._bench = None
        self._leave.release()
        self._edit.release()
        self._plots.release()
        self._watch.release()
        self.plots = []


def _never() -> bool:
    return False


def _listed(*items: str) -> str:
    """A blocker's detail: the JSON text of a list."""
    return json.dumps(list(items))


def _number(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return math.nan
    return float(value)
