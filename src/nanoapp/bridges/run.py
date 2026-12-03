"""The Run bridge: the form of the experiment opened, and the run that goes (or went last).

The form is kept per experiment while the project is open. The run comes from the control's
`RunView`, read on the window's thread whenever the control says it changed (through a feed:
never touched from a core thread). Every refusal of the core is `refused(action, code, detail)`;
a blocker's detail is JSON text (a list), a form field's is its name.
"""

from __future__ import annotations

import functools
import logging
import math
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from nanoapp_core.experiments import Offer
from nanoapp_core.runcontrol import LeftBehind, Request, RunRefused
from nanoapp_core.runner import Refused
from nanoapp_core.datafolder import last_values
from PySide6.QtCore import (
    Property,
    QAbstractListModel,
    QModelIndex,
    QObject,
    QPersistentModelIndex,
    Qt,
    QTimer,
    Signal,
    Slot,
)
from PySide6.QtGui import QGuiApplication

from nanoapp.bridges._text import column_label, in_language
from nanoapp.bridges._hub import Feed, Job, launch, release_feed
from nanoapp.bridges.base import Bridge, reason
from nanoapp.bridges.bench import Bench
from nanoapp.bridges.context import AppContext
from nanoapp.bridges.experiments import Experiments, _plain
from nanoapp.bridges.runs import (
    EXPORT_KINDS,
    Runs,
    _one_line,
    _plot_spec,
    _write_code,
    _write_export,
)
from nanoapp.bridges.shell import Shell
from nanoapp.bridges.users import show_folder
from nanoapp.plot import PlotFeed

log = logging.getLogger("nanoapp.run")

JOIN_WAIT = 5.0
LOG_CAP = 50_000  # lines the log model keeps (the file keeps all)
FINAL = ("done", "aborted", "failed")
OLDER_LINES = "Older lines are in the log file only."
LEAVE_FORCE_AFTER = 10.0  # seconds in "stopping" before "Leave anyway" is offered
ABANDON_REASON = "The project was left while the run was still going: it was abandoned."


def copy_text(text: str) -> None:
    """Put `text` on the clipboard. Tests replace this."""
    QGuiApplication.clipboard().setText(text)


def _text(value: object) -> str:
    """A number as a person would type it."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        if math.isfinite(value) and value == int(value) and abs(value) < 1e15:
            return str(int(value))
        return repr(value)
    return "" if value is None else str(value)


def _kind(spec: Mapping[str, Any]) -> str:
    if spec.get("choices"):
        return "choice"
    return {"float": "number", "int": "integer", "bool": "switch"}.get(
        str(spec.get("type")), "text"
    )


def _typed(spec: Mapping[str, Any], value: object) -> object:
    """What a field holds for `value`: a bool for a switch, else text."""
    if _kind(spec) == "switch":
        return bool(value)
    return value if isinstance(value, str) else _text(value)


def _parameter(spec: Mapping[str, Any], language: str) -> dict[str, Any]:
    return {
        "name": str(spec["name"]),
        "label": in_language(spec.get("label"), language) or str(spec["name"]),
        "help": in_language(spec.get("help"), language),
        "kind": _kind(spec),
        "unit": str(spec.get("unit") or ""),
        "min": spec.get("min"),
        "max": spec.get("max"),
        "choices": list(spec.get("choices") or []),
        "default": _typed(spec, spec.get("default")),
    }


def _experiment_map(offer: Offer, language: str) -> dict[str, Any]:
    plots = []
    for plot in offer.plots:
        found = _plot_spec(plot)
        if found is not None:
            plots.append({"x": found[0], "y": found[1]})
    return {
        "ref": offer.ref,
        "name": in_language(offer.name, language),
        "plugin": offer.plugin,
        "parameters": [_parameter(spec, language) for spec in offer.parameters],
        "roles": [{"name": name, "kind": kind} for name, kind in offer.roles],
        "plots": plots,
        # the plots' columns by id, named in the language (the id when the plugin gives no label)
        "columns": {
            name: column_label(offer.column_labels, name, language)
            for name in dict.fromkeys(c for p in plots for c in (p["x"], p["y"]))
        },
    }


def _defaults(offer: Offer) -> dict[str, object]:
    return {str(s["name"]): _typed(s, s.get("default")) for s in offer.parameters}


def _read_start(
    data_folder: Any, folder: Path | None, name: str
) -> tuple[Mapping | None, str]:
    """What a new form starts from: the last values of the experiment in the project, and the
    sample of the project's newest run."""
    if folder is None:
        return None, ""
    values = last_values(folder, name)
    runs = data_folder.runs(folder, below=False)
    sample = ""
    if runs:
        sample = max(runs, key=lambda run: (run.started, run.folder.name)).sample
    return values, sample


def _detail_text(detail: object) -> str:
    if isinstance(detail, Mapping):
        return "\n".join(str(value) for value in detail.values() if value)
    return "" if detail is None else str(detail)


# What a failure's detail carries, in the order the page shows it; the traceback only goes
# into the copied text.
_FACT_ORDER = ("type", "message", "file", "line", "exit_code")
# the bench role's fields the core's check reads (channel, limits, output, walk); the rest
# (readings and their time, countdowns, the typed value to set) moves with every reading
_CHECKED_ROLE_KEYS = (
    "name",
    "kind",
    "channel",
    "choices",
    "missingCode",
    "missingInstrument",
    "limits",
    "limitsState",
    "accepted",
    "output",
    "away",
    "walking",
)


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


@dataclass
class _Form:
    """What is typed for one experiment."""

    values: dict[str, object]
    name: str = ""
    sample: str = ""
    notes: str = ""
    touched: bool = (
        False  # a person changed something: the last values no longer replace it
    )
    read: bool = False  # the last values were asked for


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
    extra: list[Path] = field(default_factory=list)  # exports asked for after the run


class LogModel(QAbstractListModel):
    """The run's log lines: roles `time`, `level`, `source`, `text`. Appended in batches; at
    `LOG_CAP` the oldest go and the first line says so."""

    TIME, LEVEL, SOURCE, TEXT = (Qt.ItemDataRole.UserRole + n for n in range(1, 5))

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._rows: list[dict[str, str]] = []
        self._dropped = False

    def roleNames(self) -> dict:  # noqa: N802
        return {
            self.TIME: b"time",
            self.LEVEL: b"level",
            self.SOURCE: b"source",
            self.TEXT: b"text",
        }

    def rowCount(
        self, parent: QModelIndex | QPersistentModelIndex = QModelIndex()
    ) -> int:  # noqa: N802
        return 0 if parent.isValid() else len(self._rows)

    def data(self, index: QModelIndex | QPersistentModelIndex, role: int = 0) -> Any:
        if not index.isValid() or not 0 <= index.row() < len(self._rows):
            return None
        names = {
            self.TIME: "time",
            self.LEVEL: "level",
            self.SOURCE: "source",
            self.TEXT: "text",
        }
        key = names.get(role)  # type: ignore[call-overload]
        return self._rows[index.row()][key] if key else None

    def clear(self) -> None:
        if self._rows:
            self.beginResetModel()
            self._rows, self._dropped = [], False
            self.endResetModel()

    def append(self, lines: list[dict[str, str]]) -> None:
        if not lines:
            return
        if len(lines) > LOG_CAP:  # one batch over the cap: only its end stays
            lines = lines[-LOG_CAP:]
        start = len(self._rows)
        self.beginInsertRows(QModelIndex(), start, start + len(lines) - 1)
        self._rows.extend(lines)
        self.endInsertRows()
        excess = len(self._rows) - LOG_CAP - (1 if self._dropped else 0)
        if excess > 0:
            first = 1 if self._dropped else 0
            self.beginRemoveRows(QModelIndex(), first, first + excess - 1)
            del self._rows[first : first + excess]
            self.endRemoveRows()
            if not self._dropped:
                self._dropped = True
                self.beginInsertRows(QModelIndex(), 0, 0)
                self._rows.insert(
                    0,
                    {
                        "time": "",
                        "level": "info",
                        "source": "nanoapp",
                        "text": OLDER_LINES,
                    },
                )
                self.endInsertRows()


def _safely(action: str) -> Callable:
    """Wrap a slot so nothing leaves it: a failure is `refused(action, code, detail)`."""

    def wrap(slot: Callable) -> Callable:
        @functools.wraps(slot)
        def run(self: Run, *args: Any) -> Any:
            try:
                return slot(self, *args)
            except PermissionError as error:
                self.refused.emit(action, "not-writable", reason(error))
            except OSError as error:
                self.refused.emit(action, "os-error", reason(error))
            except Exception as error:
                log.exception("Run.%s failed", action)
                self.refused.emit(action, "internal", _one_line(error))
            return None

        return run

    return wrap


def _check_form(control: Any, request: Request) -> tuple[Mapping, tuple, str]:
    """The control's own check and the folder's name: files are read here, off the window's thread."""
    _converted, problems, blockers = control.check(request)
    return problems, blockers, control.folder_name(request)


class Run(Bridge):
    """The form of the opened experiment and the run that goes or went last.

    Form: `experiment`, `values`, `problems` (name -> {code, detail}), `name`, `sample`, `notes`,
    `folderName`, `canStart`, `blocker` ({code, detail}: a wrong field is code "field", detail [name],
    before a bench blocker), `locked`. Run: `state`, `busy`, `runTitle`, `runName`, `points`,
    `doneCount`, `total`, `progress`, `elapsed`, `remaining`, `started`, `folder`, `result`,
    `awakeProblem`, `noLimits`, `simulated`, `usedRoles`, `plots`, `plot`, `log`.
    `refused(action, code, detail)`: `locked`, `not-found`, `no-experiment`, `no-bench`, `field`,
    `no-run`, `not-saved`, `invalid`, `refused` (the runner's), a blocker's code (detail: JSON list)
    and the usual `not-writable`, `os-error`, `internal`; `done(action, detail)`; `ended(state)`.
    """

    experimentChanged = Signal()
    valuesChanged = Signal()
    problemsChanged = Signal()
    nameChanged = Signal()
    sampleChanged = Signal()
    notesChanged = Signal()
    folderNameChanged = Signal()
    canStartChanged = Signal()
    blockerChanged = Signal()
    unavailableChanged = Signal()
    lockedChanged = Signal()
    stateChanged = Signal()
    busyChanged = Signal()
    runTitleChanged = Signal()
    runNameChanged = Signal()
    pointsChanged = Signal()
    progressChanged = Signal()
    elapsedChanged = Signal()
    remainingChanged = Signal()
    startedChanged = Signal()
    folderChanged = Signal()
    resultChanged = Signal()
    awakeProblemChanged = Signal()
    noLimitsChanged = Signal()
    simulatedChanged = Signal()
    usedRolesChanged = Signal()
    plotsChanged = Signal()
    plotChanged = Signal()
    refused = Signal(
        str, str, "QVariant"
    )  # action, code, detail (text, or a list for a blocker)
    done = Signal(str, str)  # action, detail
    ended = Signal(str)  # state
    leavingChanged = Signal()
    leaveFactsChanged = Signal()
    leaveCanForceChanged = Signal()
    leaveReasonChanged = Signal()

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
        self._forms: dict[str, _Form] = {}
        self._offer: Offer | None = None
        self._wanted: tuple[str, Mapping, str] | None = None
        self._d: dict[str, Any] = {
            "experiment": {},
            "values": {},
            "problems": {},
            "name": "",
            "sample": "",
            "notes": "",
            "folderName": "",
            "canStart": False,
            "blocker": {},
            "unavailable": "",
            "locked": False,
            "state": "idle",
            "busy": False,
            "runTitle": "",
            "runName": "",
            "points": 0,
            "doneCount": 0,
            "total": 0,
            "progress": -1.0,
            "elapsed": -1.0,
            "remaining": -1.0,
            "started": 0.0,
            "folder": "",
            "result": {},
            "awakeProblem": "",
            "noLimits": [],
            "simulated": False,
            "usedRoles": [],
            "plots": [],
            "plot": 0,
            "leaving": "",
            "leaveFacts": {},
            "leaveCanForce": False,
            "leaveReason": "",
        }
        self._form_ok = (
            False  # the form's last check said yes (`canStart` adds the rest)
        )
        self._kept: tuple[Callable[[], None], bool] | None = None  # the way out asked
        self._leave_since = 0.0
        self._abandoning = False
        self._shown = _Shown()
        self._told: set[str] = set()  # runs whose ending `ended` said
        self._ends = _Ends()
        self._unlisten: Callable[[], None] | None = None
        self._starting = False
        self._checking = False  # a check job is out
        self._last_bench_key: object = (
            None  # what the last bench change left that matters
        )
        self._check_again = False  # the form changed while it was
        self._since_run = (
            False  # the form is as the last run left it: notes go to its record
        )
        self._plot_feeds: list[PlotFeed] = []
        self._plot_columns: list[tuple[str, str]] = []
        self._plot_offer: Offer | None = (
            None  # whose column labels name the plots' axes
        )
        self._pending_lines: list[dict[str, str]] = []
        self._jobs: set[Job] = set()
        self._token = 0
        self._shut = False
        self._log = LogModel(self)
        self._feed = Feed(self._on_job, self)
        self._hub.pipe.add(self._feed)
        queued = Qt.ConnectionType.QueuedConnection
        self._feed.changed.connect(self._on_changed, queued)
        self._feed.points.connect(self._on_points, queued)
        self._feed.lines.connect(self._on_lines, queued)
        self._feed.queue.connect(self._leave_refresh, queued)
        self._check_timer = QTimer(self)
        self._check_timer.setSingleShot(True)
        self._check_timer.setInterval(0)
        self._check_timer.timeout.connect(self._recheck)
        self._slow_timer = QTimer(self)
        self._slow_timer.setSingleShot(True)
        self._slow_timer.setInterval(300)
        self._slow_timer.timeout.connect(self._recheck)
        self._lines_timer = QTimer(self)
        self._lines_timer.setSingleShot(True)
        self._lines_timer.setInterval(0)
        self._lines_timer.timeout.connect(self._flush_lines)
        self._tick_timer = QTimer(self)
        self._tick_timer.setInterval(1000)
        self._tick_timer.timeout.connect(self._tick)
        self._leave_timer = QTimer(self)
        self._leave_timer.setInterval(1000)
        self._leave_timer.timeout.connect(self._leave_tick)
        shell.gate = (
            self.gate
        )  # every way out of a project asks here first, then the bench
        experiments.on_open = self._open
        experiments.offersChanged.connect(self._offers_changed)
        runs.valuesWanted.connect(self.useValues)
        self._hub.subscribe(self._control_moved)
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
            signal.connect(self._bench_moved)

    # Properties.

    experiment = Property(
        "QVariantMap", lambda s: s._d["experiment"], notify=experimentChanged
    )
    values = Property("QVariantMap", lambda s: s._d["values"], notify=valuesChanged)
    problems = Property(
        "QVariantMap", lambda s: s._d["problems"], notify=problemsChanged
    )
    name = Property(str, lambda s: s._d["name"], notify=nameChanged)
    sample = Property(str, lambda s: s._d["sample"], notify=sampleChanged)
    notes = Property(str, lambda s: s._d["notes"], notify=notesChanged)
    folderName = Property(str, lambda s: s._d["folderName"], notify=folderNameChanged)
    canStart = Property(bool, lambda s: s._d["canStart"], notify=canStartChanged)
    unavailable = Property(
        str, lambda s: s._d["unavailable"], notify=unavailableChanged
    )
    blocker = Property("QVariantMap", lambda s: s._d["blocker"], notify=blockerChanged)
    locked = Property(bool, lambda s: s._d["locked"], notify=lockedChanged)
    state = Property(str, lambda s: s._d["state"], notify=stateChanged)
    busy = Property(bool, lambda s: s._d["busy"], notify=busyChanged)
    runTitle = Property(str, lambda s: s._d["runTitle"], notify=runTitleChanged)
    runName = Property(str, lambda s: s._d["runName"], notify=runNameChanged)
    points = Property(int, lambda s: s._d["points"], notify=pointsChanged)
    doneCount = Property(int, lambda s: s._d["doneCount"], notify=progressChanged)
    total = Property(int, lambda s: s._d["total"], notify=progressChanged)
    progress = Property(float, lambda s: s._d["progress"], notify=progressChanged)
    elapsed = Property(float, lambda s: s._d["elapsed"], notify=elapsedChanged)
    remaining = Property(float, lambda s: s._d["remaining"], notify=remainingChanged)
    started = Property(float, lambda s: s._d["started"], notify=startedChanged)
    folder = Property(str, lambda s: s._d["folder"], notify=folderChanged)
    result = Property("QVariantMap", lambda s: s._d["result"], notify=resultChanged)
    awakeProblem = Property(
        str, lambda s: s._d["awakeProblem"], notify=awakeProblemChanged
    )
    noLimits = Property(
        "QVariantList", lambda s: s._d["noLimits"], notify=noLimitsChanged
    )
    simulated = Property(bool, lambda s: s._d["simulated"], notify=simulatedChanged)
    usedRoles = Property(
        "QVariantList", lambda s: s._d["usedRoles"], notify=usedRolesChanged
    )
    plots = Property("QVariantList", lambda s: s._plots(), notify=plotsChanged)
    plot = Property(int, lambda s: s._d["plot"], notify=plotChanged)
    leaving = Property(str, lambda s: s._d["leaving"], notify=leavingChanged)
    leaveFacts = Property(
        "QVariantMap", lambda s: s._d["leaveFacts"], notify=leaveFactsChanged
    )
    leaveCanForce = Property(
        bool, lambda s: s._d["leaveCanForce"], notify=leaveCanForceChanged
    )
    leaveReason = Property(
        str, lambda s: s._d["leaveReason"], notify=leaveReasonChanged
    )
    log = Property(QObject, lambda s: s._log, constant=True)

    def _plots(self) -> list[dict[str, Any]]:
        return self._d["plots"]

    def _set(self, **changes: Any) -> None:
        """Change what differs, then tell it (a name's `<name>Changed`; progress ones
        share one): every value is in place before the first signal, so a slot
        reading several properties never sees a half-changed view."""
        told: dict[str, None] = {}
        for key, value in changes.items():
            if self._d[key] == value and type(self._d[key]) is type(value):
                continue
            self._d[key] = value
            told[
                "progressChanged"
                if key in ("doneCount", "total", "progress")
                else f"{key}Changed"
            ] = None
        for signal in told:
            getattr(self, signal).emit()
        if "canStart" not in changes:
            self._sync_can_start()

    def _sync_can_start(self) -> None:
        """`canStart` from what the window sees: the form's check says yes, and nothing goes
        (`busy`, `locked`, a start under way), the queue is off, no way out is under way and the
        control is there. Computed from the views, so a start the queue made clears it too."""
        d = self._d
        can = (
            self._form_ok
            and not (d["busy"] or d["locked"] or self._starting)
            and not (d["leaving"] or d["unavailable"] or self.is_leaving())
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
        offer = self._offer
        return self._forms.get(offer.ref) if offer is not None else None

    def _open(self, offer: Offer) -> None:
        """Show the form of `offer`: the one kept for it, or a new one (declared defaults first,
        then the last values of the project, read in a job)."""
        self._offer = offer
        form = self._forms.get(offer.ref)
        if form is None:
            form = _Form(_defaults(offer))
            self._forms[offer.ref] = form
            self._read_last(offer, form)
        self._show_form()

    def _read_last(self, offer: Offer, form: _Form) -> None:
        user = self._shell.current_user()
        project = self._shell.project
        folder = user.folder / project if user is not None and project else None
        data_folder = self._context.data_folder
        name = offer.name
        form.read = True
        self._jobs.add(
            launch(
                self._feed,
                "last",
                (offer.ref, self._token),
                lambda: _read_start(data_folder, folder, name),
            )
        )

    def _show_form(self) -> None:
        offer, form = self._offer, self._form
        if offer is None or form is None:
            self._set(experiment={}, values={}, name="", sample="", notes="")
            return
        self._set(
            experiment=_experiment_map(offer, self._context.language),
            values=dict(form.values),
            name=form.name,
            sample=form.sample,
            notes=form.notes,
            usedRoles=self._used_roles(),
        )
        self._schedule()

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

    def _touch(self) -> None:
        form = self._form
        if form is not None:
            form.touched = True
        self._since_run = False

    def _locked(self, action: str) -> bool:
        if self._d["locked"]:
            self.refused.emit(action, "locked", "")
            return True
        return False

    @Slot(str, "QVariant")
    @_safely("setValue")
    def setValue(self, name: str, value: Any) -> None:
        """Set a field of the form to what was typed (text, or a bool for a switch)."""
        form, offer = self._form, self._offer
        if form is None or offer is None:
            self.refused.emit("setValue", "no-experiment", name)
            return
        spec = next((s for s in offer.parameters if s["name"] == name), None)
        if spec is None:
            self.refused.emit("setValue", "not-found", name)
            return
        if self._locked("setValue"):
            return
        form.values[name] = _typed(spec, value)
        self._touch()
        self._set(values=dict(form.values))
        self._schedule()

    @Slot(str)
    @_safely("setName")
    def setName(self, text: str) -> None:
        form = self._form
        if form is None or self._locked("setName"):
            return
        form.name = text
        self._touch()
        self._set(name=text)
        self._schedule()

    @Slot(str)
    @_safely("setSample")
    def setSample(self, text: str) -> None:
        form = self._form
        if form is None or self._locked("setSample"):
            return
        form.sample = text
        self._touch()
        self._set(sample=text)
        self._schedule()

    @Slot(str)
    @_safely("setNotes")
    def setNotes(self, text: str) -> None:
        """Set the notes: of the form, and, while a run goes or when the form is as the last run left
        it, of that run's record (through the control)."""
        form = self._form
        if form is None:
            return
        form.notes = text
        self._set(notes=text)
        control = self._hub.control
        if control is None or not (
            self._d["locked"] or (self._since_run and self._shown.ended)
        ):
            return
        try:
            control.set_notes(text)
        except ValueError as error:
            self.refused.emit("setNotes", "not-saved", _one_line(error))
        except Exception as error:
            self.refused.emit("setNotes", "refused", _one_line(error))

    @Slot()
    @_safely("defaults")
    def defaults(self) -> None:
        """Put the declared defaults in every field."""
        form, offer = self._form, self._offer
        if form is None or offer is None or self._locked("defaults"):
            return
        form.values = _defaults(offer)
        self._touch()
        self._set(values=dict(form.values))
        self._schedule()

    @Slot(str, "QVariantMap", str)
    @_safely("useValues")
    def useValues(self, ref: str, values: Mapping, sample: str) -> None:
        """Open the experiment `ref` with these values and sample (what a past run used)."""
        offer = self._experiments.offer(ref)
        if offer is None:
            if self._experiments.loading or not self._experiments.offers:
                self._wanted = (
                    ref,
                    dict(values),
                    sample,
                )  # the offers are not read yet
            else:
                self.refused.emit("useValues", "not-found", ref)
            return
        self._wanted = None
        self._use(offer, values, sample)

    def _use(self, offer: Offer, values: Mapping, sample: str) -> None:
        if self._locked("useValues"):
            return
        form = self._forms.get(offer.ref) or _Form(_defaults(offer))
        form.read = True
        form.touched = True
        known = {str(s["name"]): s for s in offer.parameters}
        for name, value in values.items():
            if name in known and value is not None:
                form.values[name] = _typed(known[name], value)
        form.sample = sample
        self._forms[offer.ref] = form
        self._offer = offer
        self._since_run = False
        self._show_form()
        self._shell.setSection("experiments")

    def relabel(self) -> None:
        """The app's language changed: the shown experiment again, its texts in it."""
        offer, language = self._plot_offer, self._context.language
        if offer is not None:
            for feed, (x, y) in zip(self._plot_feeds, self._plot_columns):
                feed.xName = column_label(offer.column_labels, x, language)
                feed.yName = column_label(offer.column_labels, y, language)
        if self._offer is not None:
            self._set(experiment=_experiment_map(self._offer, self._context.language))

    def _offers_changed(self) -> None:
        offer = self._offer
        if offer is not None:
            fresh = self._experiments.offer(offer.ref)
            if fresh is not None and fresh is not offer:
                self._offer = fresh
                self._set(experiment=_experiment_map(fresh, self._context.language))
        wanted = self._wanted
        if wanted is not None and not self._experiments.loading:
            self._wanted = None
            self.useValues(*wanted)
        self._schedule()

    # The check.

    def _request(self) -> Request | None:
        form, offer = self._form, self._offer
        if form is None or offer is None:
            return None
        return Request(offer.ref, dict(form.values), form.name, form.sample, form.notes)

    def _schedule(self) -> None:
        if not self._shut and not self._check_timer.isActive():
            self._check_timer.start()

    def _bench_key(self) -> object:
        """What of the bench the core's check reads: a reading is not in it, so a bench that
        only measures leaves the key, and the form's check (and its folder name), alone."""
        bench = self._bench
        roles = [
            {key: role.get(key) for key in _CHECKED_ROLE_KEYS}
            for role in getattr(bench, "roles", ())
        ]
        return (
            roles,
            getattr(bench, "instruments", None),
            getattr(bench, "zeroing", None),
            getattr(bench, "notSafe", None),
            getattr(bench, "ready", None),
        )

    def _bench_moved(self) -> None:
        key = self._bench_key()
        if key == self._last_bench_key:
            return
        self._last_bench_key = key
        if (
            not self._shut
            and self._offer is not None
            and not self._slow_timer.isActive()
        ):
            self._slow_timer.start()

    def _recheck(self) -> None:
        """Check the form, in a job (the core reads the plugins' files); changes made while one is
        out are checked in one more, so typing never waits for a file. The control's check is the rule."""
        request = self._request()
        control = self._hub.control
        if self._d["unavailable"]:
            self._form_ok = False
            self._set(problems={}, blocker=self._unavailable_blocker())
            return
        if request is None or control is None:
            self._form_ok = False
            self._set(problems={}, blocker={}, folderName="")
            return
        if self._checking:
            self._check_again = True
            return
        self._checking = True
        self._jobs.add(
            launch(
                self._feed,
                "check",
                (self._token, request.experiment),
                lambda: _check_form(control, request),
            )
        )

    def _checked(self, job: Job) -> None:
        self._checking = False
        again, self._check_again = self._check_again, False
        offer = self._offer
        if (
            job.key == (self._token, offer.ref if offer is not None else None)
            and self._hub.control is not None
        ):
            self._show_check(job)
        if again:
            self._recheck()

    def _unavailable_blocker(self) -> dict[str, Any]:
        return {"code": "unavailable", "detail": [self._d["unavailable"]]}

    def _show_check(self, job: Job) -> None:
        if job.error is not None:
            log.error("The form was not checked: %s", job.error)
            self._form_ok = False
            self._set(
                problems={},
                blocker={"code": "internal", "detail": [_one_line(job.error)]},
            )
            return
        if self._d["unavailable"]:
            return
        problems, blockers, folder_name = job.outcome
        mine = {
            name: {"code": code, "detail": _plain(detail)}
            for name, (code, detail) in problems.items()
        }
        order = [
            str(s["name"]) for s in (self._offer.parameters if self._offer else ())
        ]
        first = next((n for n in order if n in mine), next(iter(mine), None))
        if first is not None:
            blocker: dict[str, Any] = {"code": "field", "detail": [first]}
        elif blockers:
            blocker = {"code": blockers[0].code, "detail": _plain(blockers[0].detail)}
        else:
            blocker = {}
        self._form_ok = not blocker
        self._set(problems=mine, blocker=blocker, folderName=folder_name)

    # Starting.

    @Slot()
    @_safely("start")
    def start(self) -> None:
        """Start the run of the form. The check is the control's: a refusal says why."""
        request = self._request()
        control = self._hub.control
        if request is None:
            self.refused.emit("start", "no-experiment", "")
            return
        if control is None:
            unavailable = self._d["unavailable"]
            if unavailable:
                self.refused.emit("start", "unavailable", [unavailable])
            else:
                self.refused.emit("start", "no-bench", "")
            return
        if self.is_leaving():
            self.refused.emit("start", "leaving", "")
            return
        if self.queue_on():
            self.refused.emit("start", "queue-on", "")
            return
        if self._starting:
            self.refused.emit("start", "run-active", [""])
            return
        self._begin(control, request)

    def present_request(self) -> Request | None:
        """The form as a request (what the queue adds), or None with no experiment open."""
        return self._request()

    def fill_form(self, request: Request) -> str:
        """Give the form a request taken back from the queue and show its experiment.
        Answers "" when done, else the code that refused (`locked`, `not-found`)."""
        if self._d["locked"]:
            return (
                "locked"  # a run of this project goes: its form is not ours to change
            )
        offer = self._experiments.offer(request.experiment)
        if offer is None:
            return "not-found"
        form = self._forms.get(offer.ref) or _Form(_defaults(offer))
        form.values = {**form.values, **request.values}
        form.name, form.sample, form.notes = request.name, request.sample, request.notes
        form.touched = form.read = True
        self._forms[offer.ref] = form
        self._offer = offer
        self._since_run = False
        self._show_form()
        self._shell.setSection("experiments")
        return ""

    def _begin(self, control: Any, request: Request) -> None:
        self._starting = True
        self._since_run = True
        self._set(busy=True, locked=True)
        self._jobs.add(
            launch(self._feed, "start", None, lambda: control.start(request))
        )

    def _on_job(self, job: Job) -> None:
        self._jobs.discard(job)
        if self._shut:
            return
        try:
            self._job_done(job)
        except (
            Exception
        ) as error:  # a slot's exception is only printed: tell the window
            log.exception("Run job %s failed", job.kind)
            self.refused.emit(job.kind, "internal", _one_line(error))

    def _job_done(self, job: Job) -> None:
        if job.kind == "last":
            self._last_read(job)
        elif job.kind == "check":
            self._checked(job)
        elif job.kind == "export":
            self._exported(job)
        elif job.kind == "abandon":
            self._abandoned(job)
        elif job.kind == "forced":
            self._forced(job)
        else:
            self._start_ended(job)

    def _last_read(self, job: Job) -> None:
        ref, token = job.key  # type: ignore[misc]
        form = self._forms.get(ref)
        if (
            job.error is not None
            or form is None
            or token != self._token
            or form.touched
        ):
            return
        values, sample = job.outcome
        offer = self._experiments.offer(ref) or self._offer
        known = {str(s["name"]): s for s in (offer.parameters if offer else ())}
        if values:
            for name, value in (values.get("parameters") or {}).items():
                if name in known and value is not None:
                    form.values[name] = _typed(known[name], value)
        if sample and not form.sample:
            form.sample = sample
        if self._form is form:
            self._set(values=dict(form.values), sample=form.sample)
            self._schedule()

    def _start_ended(self, job: Job) -> None:
        self._starting = False
        self._sync_can_start()
        error = job.error
        self._on_changed()  # the view is what says busy
        if error is None:
            return
        if isinstance(error, RunRefused):
            blocker = error.blockers[0] if error.blockers else None
            if blocker is not None:
                self.refused.emit("start", blocker.code, _plain(blocker.detail))
            elif error.problems:
                self.refused.emit("start", "field", [next(iter(error.problems))])
            else:
                self.refused.emit("start", "refused", _one_line(error))
        elif isinstance(error, Refused):
            self.refused.emit("start", "refused", _one_line(error))
        else:
            log.error("The run did not start: %s", error, exc_info=error)
            self.refused.emit("start", "internal", _one_line(error))
        self._schedule()

    # Leaving the project (or the app) while a run goes or runs wait.

    def is_leaving(self) -> bool:
        """True while the way out is being asked or made, the bench's own included (it
        zeroes, closes or holds a change): no run starts, the queue refuses to feed."""
        if self._d["leaving"]:
            return True
        way_out = getattr(self._bench, "way_out", None)
        try:
            return bool(way_out is not None and way_out())
        except Exception:
            log.exception("The bench was not asked about the way out")
            return False

    def gate(self, change: Callable[[], None], hold: bool = False) -> bool:
        """The gate of every way out (the shell's, the window's close). Nothing going and nothing
        waiting: the bench's own (`Bench.request`: zero, close, then `change`). Else `change` is
        kept and `leaving` becomes "asking" (a second way out replaces it). True: `change` will be
        made later; False: nothing open, the caller makes it."""
        if self._shut or self._bench is None:
            return False
        if self._d["leaving"]:
            self._kept = (change, hold)
            return True
        facts = self._leave_facts()
        if facts is None:
            return bool(self._bench.request(change, hold))
        self._kept = (change, hold)
        self._set(
            leaveFacts=facts, leaving="asking", leaveCanForce=False, leaveReason=""
        )
        return True

    def _leave_facts(self) -> dict[str, Any] | None:
        """`{running, title, waiting, queueOn}`, or None when nothing goes, nothing waits
        and the queue is off (on between two runs it still feeds: it is asked about)."""
        control = self._hub.control
        if control is None:
            return None
        running, title, waiting = bool(self._d["busy"]), self._d["runTitle"], 0
        queue_on = False
        try:
            view = control.view()
            running, title = running or bool(view.busy), title or view.title or ""
            queue = self._hub.queue
            if queue is not None:
                queue_view = queue.view()
                waiting, queue_on = len(queue_view.entries), bool(queue_view.on)
        except Exception:
            log.exception("The run was not read for leaving")
        if not running and not waiting and not queue_on:
            return None
        return {
            "running": running,
            "title": title if running else "",
            "waiting": waiting,
            "queueOn": queue_on,
        }

    @Slot()
    def leaveStay(self) -> None:
        """Drop the way out that was asked: the project stays as it is."""
        if self._d["leaving"] != "asking":
            self.refused.emit("leaveStay", "not-asking", "")
            return
        self._kept = None
        self._set(leaving="", leaveFacts={})

    @Slot()
    @_safely("leaveConfirm")
    def leaveConfirm(self) -> None:
        """Leave: the queue is switched off and cleared, a going run is asked to end (the window's
        thread never waits for it); the way out goes on through the bench once nothing is busy."""
        if self._d["leaving"] != "asking":
            self.refused.emit("leaveConfirm", "not-asking", "")
            return
        core_queue = self._hub.queue  # (named so: not a call on the Queue bridge)
        if core_queue is not None:
            try:
                core_queue.clear()
            except Exception:
                log.exception("The queue was not cleared")
        control = self._hub.control
        if control is not None:
            try:  # a stop, never `begin_close`: the project may stay (a cancel at the zero sheet)
                control.stop()
            except Exception:
                log.exception("The run was not asked to end")
            try:  # not `_on_changed`: the question's numbers stay what was asked about
                self._apply(control.view())
            except Exception:
                log.exception("The run view was not read")
        if control is None or not (self._d["busy"] or self._queue_starting()):
            self._hand_over()
            return
        self._leave_since = self.clock()
        self._set(leaving="stopping")
        self._leave_timer.start()

    def _queue_starting(self) -> bool:
        """The queue is checking or starting an entry (popped, `busy` not yet true): the
        bench is not asked to zero before that has returned (it is dropped, or stopped)."""
        queue = self._hub.queue
        try:
            return bool(queue is not None and getattr(queue, "starting", False))
        except Exception:
            log.exception("The queue was not read for leaving")
            return False

    def _leave_check(self) -> None:
        if (
            self._d["leaving"] == "stopping"
            and not self._d["busy"]
            and not self._queue_starting()
        ):
            self._hand_over()

    def _leave_tick(self) -> None:
        """Once a second while stopping: after `LEAVE_FORCE_AFTER` s "Leave anyway" is offered."""
        if (
            self._d["leaving"] == "stopping"
            and self.clock() - self._leave_since >= LEAVE_FORCE_AFTER
        ):
            self._set(leaveCanForce=True)
            self._leave_timer.stop()

    def _leave_ended(self) -> tuple[Callable[[], None], bool] | None:
        kept, self._kept = self._kept, None
        self._leave_timer.stop()
        self._set(leaving="", leaveFacts={}, leaveCanForce=False, leaveReason="")
        return kept

    def _hand_over(self) -> None:
        """Nothing is busy any more: the way out goes through the bench (M5's zero and close)."""
        kept = self._leave_ended()
        if kept is None:
            return
        change, hold = kept
        try:
            if not self._bench.request(change, hold):
                change()
        except Exception:
            log.exception("The way out failed")

    @Slot()
    @_safely("leaveAnyway")
    def leaveAnyway(self) -> None:
        """A run that will not end: stop waiting. First time the control `abandon`s it (off the
        window's thread); if that cannot, `leaving` is "stuck" and a second time closes the project
        regardless through the bench's own "Leave anyway", saying what was left behind."""
        state = self._d["leaving"]
        if state not in ("stopping", "stuck"):
            self.refused.emit("leaveAnyway", "not-leaving", "")
            return
        if not self._d["leaveCanForce"]:
            self.refused.emit("leaveAnyway", "too-early", "")
            return
        if state == "stuck":
            self._force_abandon()
            return
        if self._abandoning:
            return
        control = self._hub.control
        if control is None:
            self._hand_over()
            return
        self._abandoning = True
        self._jobs.add(
            launch(
                self._feed, "abandon", control, lambda: control.abandon(ABANDON_REASON)
            )
        )

    def _force_abandon(self) -> None:
        """The second "Leave anyway", after an `abandon` that could not finish: the control is
        told to reclaim regardless (off the window's thread, bounded by the core), then the way
        out goes on through the bench's own "Leave anyway" (the hub knows the control is gone:
        its close waits for nothing)."""
        if self._abandoning:
            return
        control, title = self._hub.control, self._d["runTitle"]
        if control is None:
            self._go_through(title, LeftBehind())
            return
        self._abandoning = True

        def work() -> tuple[bool, LeftBehind]:
            done = control.abandon(ABANDON_REASON, force=True)
            return done, control.left_behind()

        self._jobs.add(launch(self._feed, "forced", (control, title), work))

    def _forced(self, job: Job) -> None:
        self._abandoning = False
        if self._d["leaving"] != "stuck":
            return
        control, title = job.key  # type: ignore[misc]
        if job.error is not None or not job.outcome or not job.outcome[0]:
            log.error("The run was not abandoned by force: %s", job.error)
            self._set(leaving="stuck", leaveReason="abandon-failed")
            return
        self._hub.abandoned(control)
        self._go_through(title, job.outcome[1])

    def _go_through(self, title: str, left: LeftBehind) -> None:
        """Close the project through the bench regardless, and say what was left behind."""
        kept = self._leave_ended()
        if kept is not None:
            change, hold = kept
            if self._bench.request(change, hold):
                self._bench.leaveAnyway()
            else:
                change()
        self.refused.emit(
            "leaveAnyway",
            "abandoned",
            {
                "title": title,
                "workers": list(left.workers),
                "instruments": list(left.instruments),
                "notSafe": list(left.not_safe),
            },
        )

    def _abandoned(self, job: Job) -> None:
        self._abandoning = False
        if self._d["leaving"] != "stopping":
            return
        if job.error is None and job.outcome is True:
            self._hub.abandoned(job.key)
            self._on_changed()
            self._hand_over()
            return
        if job.error is not None:
            log.error("The run was not abandoned: %s", job.error, exc_info=job.error)
        self._set(leaving="stuck", leaveReason="abandon-failed")

    # The run.

    def _on_changed(self) -> None:
        control = self._hub.control
        if control is None or self._shut:
            return
        try:
            view = control.view()
        except Exception:
            log.exception("The run view was not read")
            return
        self._apply(view)
        if self._release_awaited():
            self._schedule()  # the core says so once it lets the control go: check again
        self._tell_ends()
        self._leave_check()
        self._leave_refresh()

    def _release_awaited(self) -> bool:
        """The last check named a run still holding the control, and the view says it is over:
        the core lets the control go next and sends a notice, which is the one to check again
        on. A `run-active` with no run named (the bench lent to someone else) is not waiting
        for this run's ending: no notice of ours ends it."""
        blocker = self._d["blocker"]
        detail = blocker.get("detail") or [""]
        return (
            blocker.get("code") == "run-active"
            and bool(detail[0])
            and not self._d["busy"]
        )

    def _leave_refresh(self) -> None:
        """While the question is open, its numbers follow the run and the queue; when nothing
        goes and nothing waits any more there is nothing to lose and the way out goes on."""
        if self._shut:
            return
        if self._d["leaving"] == "stopping":  # a start the queue had in hand returned
            self._leave_check()
            return
        if self._d["leaving"] != "asking":
            return
        facts = self._leave_facts()
        if facts is None:
            self._hand_over()
        else:
            self._set(leaveFacts=facts)

    def _apply(self, view: Any, exporting: bool | None = None) -> None:
        shown = self._shown
        if view.started is not None and view.started != shown.started:
            self._new_run(view)
        if view.state == "idle" and view.started is None and shown.started is None:
            busy = self._starting
            self._let_go(busy)
            self._set(busy=busy, locked=busy)
            return
        now = self.clock()
        final = view.state in FINAL
        shown.run = view.run or shown.run
        shown.base, shown.at = view.elapsed, now
        shown.remaining = view.remaining
        request = view.request
        done = view.done or 0
        total = view.total or 0
        busy = bool(view.busy) or self._starting
        self._let_go(busy)
        self._set(
            state=view.state,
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
        self._set(
            elapsed=float(view.elapsed),
            remaining=-1.0 if view.remaining is None else float(view.remaining),
        )
        if final:
            self._set(result=self._result(view, exporting))
        running = busy and not final
        if running != self._tick_timer.isActive():
            self._tick_timer.start() if running else self._tick_timer.stop()
        exporting = bool(view.exporting) if exporting is None else exporting
        working = busy or exporting  # the run is over once its exports are
        if working != shown.busy:
            shown.busy = working
            self._experiments.refresh()
            if not working and view.started is not None:
                shown.ended = True
                self._since_run = True
                self._runs.reload()
                self._schedule()
                key = shown.run or str(shown.started)
                if key not in self._told:
                    self._told.add(key)
                    self.ended.emit(view.state)

    def _let_go(self, busy: bool) -> None:
        """A run (or a start) is over: the check from before it is stale, and the core can
        still hold the control for the ending's listeners. Start waits for a fresh check
        rather than coming on for a moment and being refused `run-active`."""
        if self._d["busy"] and not busy:
            self._form_ok = False
            self._schedule()

    def _new_run(self, view: Any) -> None:
        """A run began: what the last one left is cleared (plots, log, result)."""
        shown = self._shown
        shown.started, shown.run, shown.ended, shown.extra = view.started, "", False, []
        self._set(result={}, plot=0)
        self._clear_plots()
        self._pending_lines.clear()
        self._log.clear()
        offer = self._experiments.offer(view.experiment) if view.experiment else None
        feeds, columns, maps = [], [], []
        language = self._context.language
        self._plot_offer = offer
        if offer is not None:
            units = dict(offer.columns)
            for plot in offer.plots:
                spec = _plot_spec(plot)
                if spec is None:
                    continue
                x, y, log_y = spec
                feed = PlotFeed(self)
                feed.logY = log_y
                feed.xName = column_label(offer.column_labels, x, language)
                feed.xUnit = units.get(x, "")
                feed.yName = column_label(offer.column_labels, y, language)
                feed.yUnit = units.get(y, "")
                feeds.append(feed)
                columns.append((x, y))
                maps.append({"title": f"{y} / {x}", "feed": feed, "logY": log_y})
        self._plot_feeds, self._plot_columns = feeds, columns
        self._set(plots=maps)

    def _clear_plots(self) -> None:
        for feed in self._plot_feeds:
            feed.deleteLater()
        self._plot_feeds, self._plot_columns = [], []
        self._set(plots=[])

    def _result(self, view: Any, exporting: bool | None = None) -> dict[str, Any]:
        paths = [Path(p) for p in view.exported]
        for extra in self._shown.extra:
            if extra not in paths:
                paths.append(extra)
        return {
            "state": view.state,
            "points": view.points,
            "duration": float(view.elapsed),
            "safe": view.safe,
            "notSafe": list(view.not_safe),
            "error": view.error or "",
            "errorDetail": _detail_text(view.error_detail),
            "errorFacts": _detail_facts(view.error_detail),
            "exported": [
                {"kind": p.suffix.lstrip("."), "name": p.name, "path": str(p)}
                for p in paths
            ],
            "exportProblems": list(view.export_problems),
            "exporting": bool(view.exporting) if exporting is None else exporting,
        }

    def _tick(self) -> None:
        """Once a second while a run goes: elapsed and remaining from the bridge's own clock."""
        shown = self._shown
        gone = self.clock() - shown.at
        self._set(elapsed=shown.base + gone)
        if shown.remaining is not None:
            self._set(remaining=max(shown.remaining - gone, 0.0))

    def _on_points(self, run: str, points: list) -> None:
        shown = self._shown
        if run and shown.run and run != shown.run:
            return  # a late batch of an earlier run
        if run and not shown.run:
            shown.run = run
        for feed, (x, y) in zip(self._plot_feeds, self._plot_columns):
            feed.append(
                [_number(p.get(x)) for p in points], [_number(p.get(y)) for p in points]
            )

    def _on_lines(self, run: str, line: dict) -> None:
        self._pending_lines.append(
            {k: str(line.get(k, "")) for k in ("time", "level", "source", "text")}
        )
        if not self._lines_timer.isActive():
            self._lines_timer.start()

    def _flush_lines(self) -> None:
        lines, self._pending_lines = self._pending_lines, []
        self._log.append(lines)

    @Slot(int)
    def setPlot(self, index: int) -> None:
        """Show plot number `index` (a wrong one changes nothing)."""
        if 0 <= index < len(self._d["plots"]):
            self._set(plot=index)

    # What a person asks of the run.

    def _ask(self, action: str, call: Callable[[Any], Any]) -> bool:
        control = self._hub.control
        if control is None:
            self.refused.emit(action, "no-run", "")
            return False
        try:
            call(control)
        except Exception as error:
            code = "refused" if isinstance(error, Refused) else "internal"
            if code == "internal":
                log.exception("Run.%s failed", action)
            self.refused.emit(action, code, _one_line(error))
            return False
        return True

    @Slot()
    def pause(self) -> None:
        self._ask("pause", lambda control: control.pause())

    @Slot()
    def resume(self) -> None:
        self._ask("resume", lambda control: control.resume())

    @Slot()
    def stop(self) -> None:
        """Ask the run to stop (never lost, even while it starts)."""
        control = self._hub.control
        if control is None:
            self.refused.emit("stop", "no-run", "")
            return
        try:
            asked = control.stop()
        except Exception as error:
            self.refused.emit("stop", "internal", _one_line(error))
            return
        if not asked and not self._stop_queue():
            self.refused.emit("stop", "no-run", "")

    def _stop_queue(self) -> bool:
        """A Stop with no run to stop: in the gap between two runs of a queue that is on,
        the queue holds as "stopped" instead (True)."""
        queue = self._hub.queue
        if queue is None:
            return False
        try:
            return bool(queue.stop())
        except Exception:
            log.exception("The queue was not stopped")
            return False

    def _folder(self, action: str) -> Path | None:
        folder = self._d["folder"]
        if not folder:
            self.refused.emit(action, "no-run", "")
            return None
        return Path(folder)

    @Slot()
    @_safely("showFolder")
    def showFolder(self) -> None:
        """Show the run's folder in the file manager."""
        folder = self._folder("showFolder")
        if folder is None:
            return
        shown = show_folder(folder, self._context.data_folder.path)
        if shown is None:
            self.refused.emit("showFolder", "not-found", str(folder))
        elif not shown:
            self.refused.emit("showFolder", "os-error", str(folder))
        else:
            self.done.emit("showFolder", str(folder))

    @Slot(str)
    @_safely("export")
    def export(self, kind: str) -> None:
        """Write the finished run as `csv`, `feather` or `png` into its `exports/` folder."""
        if kind not in EXPORT_KINDS:
            self.refused.emit("export", "invalid", kind)
            return
        folder = self._folder("export")
        if folder is None:
            return
        if self._d["busy"]:
            self.refused.emit("export", "in-run", str(folder))
            return
        self._jobs.add(
            launch(self._feed, "export", None, lambda: _write_export(folder, kind))
        )

    def _exported(self, job: Job) -> None:
        if job.error is not None:
            self.refused.emit("export", _write_code(job.error), _one_line(job.error))
            return
        paths: list[str] = job.outcome
        self._shown.extra.extend(Path(p) for p in paths)
        view = self._view()
        if view is not None and view.state in FINAL:
            self._set(result=self._result(view))
        shown = (
            paths[0] if len(paths) == 1 else str(Path(paths[0]).parent) if paths else ""
        )
        self.done.emit("export", shown)

    @Slot()
    @_safely("copyDetails")
    def copyDetails(self) -> None:
        """Put the failure's details on the clipboard."""
        result = self._d["result"]
        if not result:
            self.refused.emit("copyDetails", "no-run", "")
            return
        copy_text("\n".join(t for t in (result["error"], result["errorDetail"]) if t))
        self.done.emit("copyDetails", "")

    # Following the hub and the shell.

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
        except Exception:
            log.exception("The run control's endings were not listened to")

    def _tell_ends(self) -> None:
        for run, state in self._ends.take():
            if run not in self._told:
                self._told.add(run)
                self.ended.emit(state)

    def _control_moved(self, now: Any, before: Any) -> None:
        self._listen(now)
        self._set(unavailable=self._hub.unavailable)
        if self._d["unavailable"]:
            self._form_ok = False
            self._set(problems={}, blocker=self._unavailable_blocker())
            if now is None:
                self._gone(before)
            else:
                self._on_changed()
            return
        if self._d["blocker"].get("code") == "unavailable":
            self._set(blocker={})
        if now is not None:
            self._on_changed()
            self._schedule()
        else:
            self._gone(before)

    def _last_view(self, before: Any) -> None:
        """The control that went tells no more: read its last view once, with exports that
        are still being written no longer awaited (it can say "exporting" for good)."""
        if before is None or self._shut:
            return
        try:
            view = before.view()
        except Exception:
            log.exception("The last run view was not read")
            return
        self._apply(view, exporting=False)
        self._tell_ends()

    def _gone(self, before: Any = None) -> None:
        """The control went (the bench is closing): nothing here is going or can start, whatever
        the last view said; the last result stays until the project moves."""
        self._last_view(before)
        self._tick_timer.stop()
        self._form_ok = False
        self._set(busy=False, locked=False)
        if self._d["state"] not in ("idle", "done", "aborted", "failed"):
            self._set(state="idle")

    def _project_moved(self) -> None:
        """Another project (or none), or another user: what was typed is dropped."""
        self._token += 1
        self._kept = None
        self._abandoning = False
        self._leave_timer.stop()
        self._set(leaving="", leaveFacts={}, leaveCanForce=False, leaveReason="")
        self._forms.clear()
        self._offer = None
        self._wanted = None
        self._shown = _Shown()
        self._told.clear()
        self._starting = False
        self._check_again = False
        self._since_run = False
        self._pending_lines.clear()
        self._log.clear()
        self._clear_plots()
        self._tick_timer.stop()
        self._show_form()
        self._form_ok = False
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
        """Wait for the jobs (the app is quitting; a start ends when the control closed)."""
        self._shut = True
        for timer in (
            self._check_timer,
            self._slow_timer,
            self._lines_timer,
            self._tick_timer,
            self._leave_timer,
        ):
            timer.stop()
        for job in list(self._jobs):
            job.thread.join(JOIN_WAIT)
            if job.thread.is_alive():
                log.error(
                    "A run job (%s) did not end in %s seconds", job.kind, JOIN_WAIT
                )
        self._jobs.clear()

    def release(self) -> None:
        """Cut what this bridge keeps to itself, after `shutdown()` (see `Running.close`)."""
        self._shut = True
        release_feed(self._feed)
        self._bench = None
        self._kept = None
        self._offer = None
        self._forms.clear()
        self._plot_feeds, self._plot_columns = [], []
        self._d["plots"] = []
        self._wanted = None


def _never() -> bool:
    return False


def _number(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return math.nan
    return float(value)
