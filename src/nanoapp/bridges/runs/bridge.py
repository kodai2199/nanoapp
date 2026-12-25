"""The runs bridge: the runs of the open project (or of every project of the user) and one of them opened, and what can be done with them.

The parts are in this package: `RunList`, `Selection`, `OpenedRun`, `Tidy`, `Labels` and `Writes`
each own their state and meet only through what `Runs` passes them; QML sees `Runs` alone.
A list, an opened run and exports are read and written off the window's thread, in jobs; a job
holds plain data, never the bridge or any QObject (a PySide wrapper dropped on a thread is
destroyed there).
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Collection, Mapping
from pathlib import Path
from typing import Any

from nanoapp_core import analyses as core_analyses
from nanoapp_core.datafolder import RunSummary, is_run
from nanoapp_core.export import EXPORT_KINDS, LIST_KINDS
from nanoapp_core.problems import Problem
from PySide6.QtCore import Property, QObject, Signal, Slot

from nanoapp.bridges.base import Bridge, action, one_line, problem_of, said, state
from nanoapp.bridges.context import AppContext
from nanoapp.bridges.labels import plugin_folders_of
from nanoapp.bridges.runs.common import (
    JOIN_WAIT,
    LATEST,
    SCOPES,
    active_runs,
    log,
)
from nanoapp.bridges.runs.labels import Labels
from nanoapp.bridges.runs.listing import _read_list
from nanoapp_core.record import is_going
from nanoapp.bridges.runs.opened import OpenedRun
from nanoapp.bridges.runs.reading import (
    _picks_of,
    _read_changed,
    _read_opened,
    _read_to_use,
    _values_of,
)
from nanoapp.bridges.runs.rowlist import RunList
from nanoapp.bridges.runs.selection import Selection
from nanoapp.bridges.runs.tidying import Desk, Tidy
from nanoapp.bridges.runs.wording import _entry_ref
from nanoapp.bridges.runs.writes import Writes
from nanoapp.bridges.runs.writing import (
    _read_problem,
    _move_to_trash,
    _write_export,
    _write_list,
    _write_notes,
)
from nanoapp.bridges.shell import Shell
from nanoapp.bridges.users import show_folder


class Runs(Bridge):
    """The runs of the open project (or of every project of the user) and the one opened.

    ``rows`` (maps: folder, project, when, experiment, name, sample, parameters, values, points,
    duration, outcome, tags, notes), ``filter`` (every word is the start of a word of a row's texts),
    ``scope`` (``project``, the default, or ``all``: every run of the user; kept while the app
    runs), ``selection`` (the folders chosen in the list, in the order shown), ``total``,
    ``loading``, ``opened`` (a map, ``{}`` when none; ``project`` and ``here``: the run is in the
    open project), ``plots`` (``{title, feed, logY}``) and ``log`` follow the project the Shell
    has open. A slot that does not do what it was asked says ``refused(action, code, detail)``; one
    that did says ``done(action, detail)`` (``edit``: the run's new folder; ``move``: the count,
    a tab and the project; ``trash``: the folder, or the count after ``trashMany``).

    Codes: ``not-found``, ``in-run``, ``unreadable``, ``other-format``, ``not-writable``,
    ``os-error``, ``no-trash``, ``busy`` (a run being written: an export, its notes),
    ``invalid``, ``internal``; from tidying a run or moving runs:
    ``same-project`` (the run is already there), ``not-a-project``, ``exists`` (a project of that
    name, ignoring case), ``empty-name``, ``separator`` (a slash or backslash in a project name)
    and ``not-here`` (``useParameters`` of a run of another project whose experiment this project
    does not offer). ``no-inputs`` (``useParameters`` of an analysis result whose input run is gone). The core's own codes map: ``not-a-run`` to ``not-found``, ``invalid-name`` to
    ``invalid``, ``os`` to ``os-error``.
    """

    filterChanged = Signal()
    scopeChanged = Signal()
    done = Signal(str, str)  # action, detail
    noted = Signal(str, str)  # the folder of a run, its new notes
    moved = Signal(str, str)  # the folder a run had, the one it has now
    trashed = Signal(str)  # the folder of a run that went to the trash
    # experiment, parameters, sample, and the record's picks: role -> [{channel, settings,
    # atEnd}] ({} for a record without any), and {units, code}: the unit of each value and the
    # code that ran
    parametersWanted = Signal(str, "QVariantMap")
    # an analysis result's analysis (ref), the folders of the runs it read and its
    # parameters: the Analyse form asks for them
    analysisWanted = Signal(str, "QVariantList", "QVariantMap")

    rows = state("QVariantList", [])
    latest = state("QVariantList", [])
    runCount = state(int, 0)
    selection = state("QVariantList", [])
    total = state(int, 0)
    loading = state(bool, False)
    opened = state("QVariantMap", {})
    plots = state("QVariantList", [])
    log = state("QVariantList", [])

    def __init__(
        self, context: AppContext, shell: Shell, parent: QObject | None = None
    ) -> None:
        super().__init__(context, parent)
        self._shell = shell
        self._project_folder: Path | None = None
        self._scope = "project"
        # language switches so far: a read begun before one is stale
        self._relabels = 0
        self._shut = False
        self._released = False
        self._heard: list[tuple[Any, Callable[..., None]]] = []
        # The parts, each owning its state; they meet only through what is passed here.
        self._notes: dict[Path, str] = {}  # the last notes asked of each run
        self._notes_lock = threading.Lock()
        self._notes_refused: tuple[Path, str] | None = None  # the last write refused
        self._notes_kept = (
            False  # refused at once: the first `close` leaves them on show
        )
        self._labels = Labels(context)
        self._list = RunList(
            context, self._labels, self._show_rows, self._show_total, self._show_latest
        )
        self._selection = Selection(
            lambda: [row["folder"] for row in self.rows], self._show_selection
        )
        self._opened = OpenedRun(
            context,
            self,
            lambda: self._project_folder,
            self.assign,
            lambda entries: self.renew("plots", entries),
        )
        self._writes = Writes(
            self.launch,
            self.launching,
            self._tell,
        )
        self._tidy = Tidy(
            Desk(
                run_folder=self._run_folder,
                refuse=self._tell,
                done=lambda action, detail: self.done.emit(action, detail),
                follow_rows=self._follow_rows,
                drop_rows=self._list.drop,
                reload=self.reload,
                clear_opened=self._clear_opened,
                trashed=self._gone_to_trash,
                in_project_scope=lambda: self._scope == "project",
            ),
            context,
            shell,
            self._list,
            self._opened,
            self._writes,
            self._active,
        )
        self.listen(shell.projectChanged, self._sync)
        self.listen(shell.userChanged, self._sync)
        self.listen(shell.sectionChanged, self._section_changed)
        self._sync()

    def listen(self, signal: Any, slot: Callable[..., None]) -> None:
        """Connect `signal` to `slot` (of the bridge or of a part); `release()` disconnects it."""
        signal.connect(slot)
        self._heard.append((signal, slot))

    # What the parts publish.

    def _show_rows(self, rows: list[dict[str, Any]]) -> None:
        self.rows = rows
        self._selection.prune()

    def _show_total(self, total: int) -> None:
        self.total = total

    def _show_latest(self, rows: list[dict[str, Any]]) -> None:
        self.latest = rows

    def _show_selection(self, chosen: list[str]) -> None:
        self.selection = chosen

    # Properties.

    def _get_filter(self) -> str:
        return self._list.text

    def _set_filter(self, text: str) -> None:
        if text != self._list.text:
            self._list.set_text(text)
            self.filterChanged.emit()

    def _get_scope(self) -> str:
        return self._scope

    def _set_scope(self, scope: str) -> None:
        if scope not in SCOPES:
            self._tell("scope", Problem("invalid-value", {"value": one_line(scope)}))
            return
        if scope != self._scope:
            self._scope = scope
            # once, not as the list comes: made on the list
            if scope == "all":
                self._selection.clear()
            else:
                self._list.drop(self._list.outside(self._project_folder))
            self.scopeChanged.emit()
            self.reload()

    filter = Property(str, _get_filter, _set_filter, notify=filterChanged)
    scope = Property(str, _get_scope, _set_scope, notify=scopeChanged)

    # The shell.

    def _sync(self) -> None:
        """The project the shell has open changed (or the user): forget the old one, read the new one."""
        user = self._shell.current_user()
        project = self._shell.project
        folder = user.folder / project if user is not None and project else None
        if folder == self._project_folder:
            return
        self._project_folder = folder
        # jobs that bring the old project are dropped, but a write's end is always told
        self.drop_launches(
            "list",
            "latest",
            "open",
            "useParameters",
        )
        if self._scope == "project":
            self._selection.reset()
        self._clear_opened()
        self._opened.move_into()
        if folder is None:
            self._list.replace([], [], [])
            self._list.set_latest([])
            self.assign(runCount=0, loading=False)
        else:
            self._load()
            self._load_latest()

    def _section_changed(self) -> None:
        if self._shell.section == "runs":
            self.reload()

    # The list.

    def _active(self) -> Collection[Path]:
        return active_runs(self._context)

    def _load(self) -> None:
        folder = self._project_folder
        if folder is None or self._shut:
            return
        data_folder = self._context.data_folder
        active, language = self._active(), self._context.language
        user = self._shell.current_user() if self._scope == "all" else None
        self.loading = True
        declared = self._labels.declared()
        plugins = plugin_folders_of(self._context)  # read here: a job holds no QObject
        self._writes.launch(
            "list",
            lambda: _read_list(
                data_folder,
                folder,
                active,
                language,
                declared,
                user,
                plugins,
            ),
            lambda outcome, epoch=self._relabels: self._listed(outcome, epoch),
            self._list_failed,
        )

    def _load_latest(self) -> None:
        """The project's newest runs again, whatever the list's scope: its own job."""
        folder = self._project_folder
        if folder is None or self._shut:
            return
        data_folder = self._context.data_folder

        def read() -> tuple[int, list[RunSummary]]:
            found = data_folder.runs(folder, below=False)
            return len(found), found[:LATEST]

        self._writes.launch("latest", read, self._latest_read, lambda error: None)

    @Slot()
    def reload(self) -> None:
        """Read the open project again, off the window's thread."""
        if self._project_folder is None:
            return
        self._load()
        self._load_latest()
        self._refresh_opened()

    def _refresh_opened(self) -> None:
        """The opened run again: notes written elsewhere, a run that has ended since. Nothing is
        said, and nothing moves when it is the same."""
        folder = self._opened.folder
        if folder is None or self._opened.opening is not None:
            return
        seen, read = self._opened.record, self._reader(folder)
        self._writes.launch(
            "refresh",
            lambda: _read_changed(folder, seen, read),
            self._refreshed,
            lambda error: log.info("The opened run was not read again: %s", error),
        )

    def _refreshed(self, found: Any) -> None:
        if self._opened.folder != Path(found["folder"]):
            return
        if "opened" not in found:
            self._opened.with_details(found["record"])
        elif self._opened.opening is None:
            self._opened.read(found)

    def _latest_read(self, outcome: tuple[int, list[RunSummary]]) -> None:
        count, summaries = outcome
        self.runCount = count
        self._list.set_latest(summaries, read=True)

    def _listed(self, outcome: Any, epoch: int) -> None:
        """A list read ended. A language switch since it began (`epoch`) leaves the rows worded
        in the language it began in, and the plurals in whichever the translator the worker
        met had: worded again here, on the window's thread, in the language now."""
        self.loading = False
        summaries, rows, haystacks, refs, specs = outcome
        self._labels.offered_specs(specs)
        self._list.replace(summaries, rows, haystacks, refs)
        self._list.set_latest(self._list.latest_summaries)  # the labels, now known
        if epoch != self._relabels:
            self._list.rebuild()

    def _tell(self, action: str, problem: Problem) -> None:
        """Say that `action` did not work: `refusedProblem(action, said)`."""
        self.refusedProblem.emit(action, said(problem))
        if problem.code == "not-found" and action != "reload":
            self.reload()  # its words say the list is up to date now

    def _list_failed(self, error: BaseException) -> None:
        self.loading = False
        self._list.replace([], [], [], {})
        self._tell("reload", _read_problem(error))

    @Slot(str)
    def select(self, folder: str) -> None:
        """Select a run (and make it the anchor of `extendTo`)."""
        self._selection.select(folder)

    @Slot(str)
    def toggle(self, folder: str) -> None:
        """Add a run to the selection, or take it out."""
        self._selection.toggle(folder)

    @Slot(str)
    def extendTo(self, folder: str) -> None:
        """Select the runs shown from the anchor to this one, replacing the selection."""
        self._selection.extend_to(folder)

    @Slot()
    def selectAll(self) -> None:
        """Select every run shown."""
        self._selection.select_all()

    @Slot()
    def clearSelection(self) -> None:
        """Select nothing."""
        self._selection.clear()

    # Which run a text names.

    def _run_folder(self, text: str) -> Path | None:
        """The folder of the run named by `text`: the opened one (a link, or a move, may have it in
        another project), one directly in the open project, or (scope ``all``) directly in any
        project of the user; or None."""
        folder = self._run_place(text)
        return folder if folder is not None and is_run(folder) else None

    def _run_place(self, text: str) -> Path | None:
        """`_run_folder` where `text` may name a run, not asking the disk whether it is one."""
        project = self._project_folder
        if project is None or not text:
            return None
        folder = Path(text)
        if folder.parent == project or folder == self._opened.folder:
            return folder
        user = self._shell.current_user() if self._scope == "all" else None
        if (
            user is not None
            and folder.parent.parent == user.folder
            and not folder.parent.name.startswith(".")
            and folder.parent.name in self._context.data_folder.projects(user)
        ):
            return folder
        return None

    def _list_base(self, project: Path) -> Path:
        """The folder an exported list is written to: the project, or the user's folder
        when the list holds the runs of every project."""
        user = self._shell.current_user() if self._scope == "all" else None
        return user.folder if user is not None else project

    # One run.

    @action("open", str)
    def open(self, folder: str) -> None:
        """Read the run in `folder` (table and log) and show it as `opened`."""
        path = self._run_folder(folder)
        if path is None:
            self._tell(
                "open",
                Problem("not-found", {"what": "folder", "name": Path(folder).name}),
            )
            return
        self._start_open(path)

    @action("open", str)
    def openLinked(self, folder: str) -> None:
        """Open a run an opened run points to (an input of an analysis, the analysis of a
        run): any run directly in a project of the user, in or out of the open one."""
        user = self._shell.current_user()
        path = Path(folder) if folder else None
        if (
            user is None
            or path is None
            or path.parent.parent != user.folder
            or path.parent.name.startswith(".")
            or not is_run(path)
        ):
            self._tell(
                "open",
                Problem("not-found", {"what": "folder", "name": Path(folder).name}),
            )
            return
        self._start_open(path)

    def _reader(self, path: Path) -> Callable[[], dict[str, Any]]:
        """What reads the run in `path`, in a job."""
        active = is_going(path, self._active())
        user = self._shell.current_user()
        within = user.folder if user is not None else None
        trash = core_analyses.system_trash()
        plugins = plugin_folders_of(self._context)  # read here: a job holds no QObject
        context = self._context
        return lambda: _read_opened(path, active, within, trash, plugins, context)

    def _start_open(self, path: Path) -> None:
        read = self._reader(path)
        self._notes_kept = False
        self._opened.start_opening(path)
        self._writes.launch(
            "open",
            read,
            self._open_read,
            self._open_failed,
        )

    def _open_read(self, found: Any) -> None:
        self._opened.read(found)
        self.done.emit("open", found["opened"]["folder"])
        if found["completed"]:  # the core completed it: its row is out of date
            self.reload()

    def _open_failed(self, error: BaseException) -> None:
        self._opened.stop_opening()
        self._tell("open", _read_problem(error))

    def _clear_opened(self) -> None:
        self.drop_launches("open", "refresh")
        self._opened.clear()

    @Slot()
    def close(self) -> None:
        """Leave the opened run. With its notes on their way to the disk it stays: the page leaves
        again once they are there (`done("setNotes")`). Refused, it stays with the text in its box,
        until it is left again with the same text."""
        folder = self._opened.folder
        if (
            folder is not None
            and self.launching(f"setNotes:{folder}")
            and self._notes_refused != (folder, self._notes[folder])
        ):
            return
        if self._notes_kept:
            self._notes_kept = False
        else:
            self._clear_opened()

    def declared_from(self, experiments: Any) -> None:
        """Label the parameters in the list with the declared labels `experiments` offers
        (the `Experiments` bridge), now and whenever they change."""
        self._labels.declared_from(experiments, self._rebuild_rows)

    def _rebuild_rows(self) -> None:
        """The rows again, in the app's language and with the declared labels known now."""
        self._list.rebuild()

    def relabel(self) -> None:
        """The app's language changed: the list's and the opened run's experiment names and
        the plots' column names in it."""
        self._relabels += 1
        self._opened.relabel(self._rebuild_rows)

    # What is written.

    def run_exporting(self, folder: Path | None) -> None:
        """The core writes the exports of the run in `folder` (None: of none)."""
        self._writes.exporting = folder

    @action("setNotes", str)
    def setNotes(self, text: str) -> None:
        """Write the notes of the opened run, in a job (`done`/`refused` later); a run
        going keeps its own (`in-run`)."""
        folder = self._opened.folder
        if folder is None:
            self._tell("setNotes", Problem("not-found", {"what": "thing"}))
            return
        active = self._active()
        self._notes_kept = False
        if is_going(folder, active):
            self._notes_kept = self._notes_refused != (folder, text)
            self._notes_refused = (folder, text)
            self._tell("setNotes", Problem("in-run"))
            return
        self._notes[folder] = text

        def write() -> tuple[Path, str]:
            with (
                self._notes_lock
            ):  # one at a time, always the last text: never an older one last
                return _write_notes(folder, self._notes[folder], active)

        def failed(error: BaseException) -> None:
            self._notes_refused = (folder, text)
            self._tell(
                "setNotes",
                Problem("unreadable")
                if type(error) is ValueError
                else problem_of(error, (), "setNotes"),
            )

        self._writes.launch(
            f"setNotes:{folder}", write, self._notes_written, failed, busy=[folder]
        )

    def _notes_written(self, outcome: tuple[Path, str]) -> None:
        folder, text = outcome
        self._notes_refused = None
        self._opened.with_notes(folder, text)
        self._list.with_notes(folder, text)
        self.reload()  # a list job in flight read the old notes
        self.noted.emit(str(folder), text)
        self.done.emit("setNotes", str(folder))

    @action("export", str)
    def export(self, kind: str) -> None:
        """Write the opened run as ``csv``, ``feather`` or ``png`` into its `exports/` folder."""
        folder = self._opened.folder
        if kind not in EXPORT_KINDS:
            self._tell("export", Problem("unknown-format"))
            return
        if folder is None:
            self._tell("export", Problem("not-found", {"what": "thing"}))
            return
        if is_going(folder, self._active()):
            self._tell("export", Problem("in-run"))
            return
        self._writes.launch(
            f"export:{folder}",
            lambda: _write_export(folder, kind),
            self._exported,
            self._writes.told("export"),
            busy=[folder],
        )

    def _exported(self, paths: list[str]) -> None:
        folder = self._opened.folder
        if folder is not None and paths and Path(paths[0]).parent.parent == folder:
            self._opened.with_exports(folder)
        # One file: its path; several (a plot each): the folder they are in.
        shown = (
            paths[0] if len(paths) == 1 else str(Path(paths[0]).parent) if paths else ""
        )
        self.done.emit("export", shown)

    @action("exportList", str)
    def exportList(self, kind: str) -> None:
        """Write the runs now listed (after the filter) as ``csv`` or ``feather`` into the project folder."""
        project = self._project_folder
        if kind not in LIST_KINDS:
            self._tell("exportList", Problem("unknown-format"))
            return
        if project is None:
            self._tell("exportList", Problem("not-found", {"what": "thing"}))
            return
        if not project.is_dir():  # renamed outside the app: it must not come back
            facts = {"what": "folder", "name": project.name}
            self._tell("exportList", Problem("not-found", facts))
            return
        shown = self._list.shown_summaries()
        rows = [summary.row(relative_to=self._list_base(project)) for summary in shown]
        path = project / f"runs.{kind}"
        listed = [summary.folder for summary in shown]
        self._writes.launch(
            "exportList",
            lambda: _write_list(rows, path, kind),
            lambda written: self.done.emit("exportList", written),
            self._writes.told("exportList"),
            busy=listed,
        )

    # The file manager and the trash.

    @action("show", str)
    def show(self, folder: str) -> None:
        """Show a run's folder in the file manager (``""``: the opened run's)."""
        path = self._opened.folder if not folder else self._run_folder(folder)
        if path is None:
            self._tell("show", Problem("not-found", {"what": "thing"}))
            return
        shown = show_folder(path, self._context.data_folder.path)
        if shown is None:
            self._tell("show", Problem("not-found", {"what": "thing"}))
        elif not shown:
            self._tell("show", Problem("cannot-open", {"path": str(path)}))
        else:
            self.done.emit("show", str(path))

    @action("trash", str)
    def trash(self, folder: str) -> None:
        """Move a run's folder to the system's trash, in a job (`done`/`refused` later); not
        a run that is going (`in-run`)."""
        path = self._run_folder(folder)
        if path is None:
            self._tell("trash", Problem("not-found", {"what": "thing"}))
            return
        if is_going(path, self._active()):
            self._tell("trash", Problem("in-run"))
            return
        if self._writes.refuse_busy("trash", [path]):
            return
        self._writes.launch(
            f"trash:{path}",
            lambda: (path, folder, *_move_to_trash(path)),
            self._trashed,
            self._writes.told("trash"),
        )

    def _trashed(self, outcome: tuple[Path, str, bool, str]) -> None:
        path, folder, moved, why = outcome
        if not moved:
            self._tell("trash", Problem("no-trash", {"reason": why}))
            return
        self._gone_to_trash([path])
        self.reload()
        self.done.emit("trash", folder)

    def _gone_to_trash(self, paths: Collection[Path]) -> None:
        if self._opened.opening in paths:  # read before it went
            self.drop_launches("open")
            self._opened.stop_opening()
        if self._opened.folder in paths:
            self._clear_opened()
        for path in paths:
            self.trashed.emit(str(path))

    # Using a run's parameters.

    @action("useParameters", str)
    def useParameters(self, folder: str) -> None:
        """Ask for the run's experiment to start with its parameters and sample; a run of
        another project needs the open project to offer the experiment (else `not-here`)."""
        path = self._run_place(folder)
        if path is None:
            self._tell("useParameters", Problem("not-found", {"what": "thing"}))
            return
        user = self._shell.current_user()
        within = user.folder if user is not None else None
        trash = core_analyses.system_trash()
        self._writes.launch(
            "useParameters",
            lambda: _read_to_use(path, folder, within, trash),
            self._values_read,
            self._writes.told("useParameters", _read_problem),
        )

    def _values_read(self, outcome: tuple[Path, str, Any, list[Path] | None]) -> None:
        path, folder, record, inputs = outcome
        if record is None:  # not a run any more
            self._tell("useParameters", Problem("not-found", {"what": "thing"}))
            return
        if inputs is not None:  # an analysis result: its form, on the runs it read
            self._analysis_wanted(record, inputs)
            return
        ref = _entry_ref(record)
        if ref is None:
            self._tell("useParameters", Problem("unreadable"))
            return
        if path.parent != self._project_folder and not self._labels.offered(ref):
            self._tell("useParameters", Problem("not-here"))
            return
        said_by_record = {
            **_values_of(record),
            "sample": str(record.get("sample") or ""),
            "picks": _picks_of(record),
        }
        self.parametersWanted.emit(ref, said_by_record)

    def _analysis_wanted(self, record: Mapping[str, Any], inputs: list[Path]) -> None:
        """`useParameters` of an analysis result: its analysis, the runs it read (each found
        now) and its parameters; `no-inputs` when one of them is gone or none was recorded."""
        ref = _entry_ref(record)
        if not inputs or ref is None:
            self._tell("useParameters", Problem("no-inputs"))
            return
        folders = [str(path) for path in inputs]
        self.analysisWanted.emit(ref, folders, _values_of(record))

    @Slot(str, result=bool)
    def useBlocked(self, folder: str) -> bool:
        """Whether `useParameters` would say `not-here` for the run in `folder`: a run of
        another project whose experiment the open project does not offer. Answered from the
        list read, not from the disk."""
        ref = self._list.ref_of(folder)
        if ref is None or Path(folder).parent == self._project_folder:
            return False
        return not self._labels.offered(ref)

    # Tidying: the parts that change run folders are in `Tidy`.

    def _follow_rows(self, moves: Mapping[Path, Path], **fields: str) -> None:
        """Runs went to new folders (and `fields` changed): the rows, the selection and the
        opened run follow, in place. An open job in flight is dropped and the run it was
        opening opened again, in its new folder if it moved."""
        if "notes" in fields:
            for old in moves:
                self.noted.emit(str(old), fields["notes"])
        for old, new in moves.items():
            if old != new:
                self.moved.emit(str(old), str(new))
        pending = self._opened.opening
        self.drop_launches("open", "refresh")
        self._list.follow(moves, **fields)
        self._selection.follow({str(old): str(new) for old, new in moves.items()})
        self._opened.follow(moves, fields)
        self._list.apply(force=True)
        if pending is not None:
            self._start_open(moves.get(pending, pending))

    @action("edit", str, "QVariantMap")
    def editDetails(self, folder: str, changes: dict) -> None:
        """Change what `changes` has of a run's `name`, `sample` and `notes` (the core's
        `edit_run`), nothing else; a new name renames its folder. ``done("edit", new folder)``; a run going: `in-run`, one being
        written (an export, notes): `busy`."""
        self._tidy.edit(folder, changes)

    @action("move", "QVariantList", str)
    def move(self, folders: list, project: str) -> None:
        """Move runs into `project` (a project folder name of the user); ``done("move",
        "<count>\\t<project>")``."""
        self._tidy.move(folders, project)

    @action("move", "QVariantList", str)
    def moveToNew(self, folders: list, name: str) -> None:
        """Make the project `name` and move the runs into it."""
        self._tidy.move_to_new(folders, name)

    @action("trash", "QVariantList")
    def trashMany(self, folders: list) -> None:
        """Move the folders of the runs to the system's trash, in a job (``done("trash",
        "<count>")`` later); none when one run is going (`in-run`) or being written
        (`busy`). A failure after some went says ``"<count>\\t<reason>"``."""
        self._tidy.trash_many(folders)

    def project_renamed(self, old: str, new: str) -> None:
        """A project of the user was renamed (folder names): the rows, and the opened run
        under the old folder, follow it; the list is read again."""
        self._tidy.project_renamed(old, new)

    # The end.

    def shutdown(self) -> None:
        """Wait for the jobs (the app is quitting); one that does not end is left, its result unread."""
        self._shut = True
        for key in self.join_launches(JOIN_WAIT):
            log.error("A runs job (%s) did not end in %s seconds", key, JOIN_WAIT)
        self.drop_launches()

    def release(self) -> None:
        """Cut what the bridge keeps itself, after `shutdown()`: what is in flight and the data.

        The bridge then dies at the last name that holds it, by reference counting, on the thread that calls
        this (see `Running.close`)."""
        self._shut = True
        self.release_launches()
        if self._released:
            return
        self._released = True
        for signal, slot in self._heard:
            try:
                signal.disconnect(slot)
            except RuntimeError, TypeError:
                pass
        self._heard = []
        # The parts stay, emptied (a slot called late finds nothing); their callbacks go into
        # this bridge: let them go, or only a cyclic collection (on whichever thread) would
        # free it.
        self._opened.release()
        self._list.release()
        self._selection.release()
        self._labels.release()
        self._writes.release()
        self._tidy.release()
