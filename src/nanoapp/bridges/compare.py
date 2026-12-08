"""The compare bridge: the plots some runs share, drawn on one figure, and its export (M8, F1).

The runs are read, and the figure and its files written, off the window's thread, in jobs that hold plain
data only (the core's `Comparison`); the feeds QML draws are made here, on the window's thread. The runs are
read as they are on disk, never completed or rewritten (a run that is going can be compared too).
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from nanoapp_core import compare as core_compare
from nanoapp_core.datafolder import is_run
from nanoapp_core.record import RUN_FILE, RecordFormatError, read_json, read_record
from nanoapp_core.table import StoredRun
from PySide6.QtCore import Property, QObject, Signal, Slot

from nanoapp.bridges.base import Bridge
from nanoapp.bridges.context import AppContext
from nanoapp.bridges.runs import (
    _Job,
    _Notifier,
    _one_line,
    _Relay,
    _write_code,
)
from nanoapp.bridges.shell import Shell
from nanoapp.bridges.users import show_folder
from nanoapp.plot import BuiltPlot, LineSpec

log = logging.getLogger("nanoapp.compare")

JOIN_WAIT = 5.0  # seconds a closing app waits for a job
EXPORTS = "exports"  # the folder of a run's exports, where a comparison is written too


@dataclass
class _Loaded:
    """What the job read: plain data."""

    comparison: core_compare.Comparison
    labels: dict[
        str, object
    ]  # column id -> label as recorded (a text or one per language)
    folders: list[Path]


def _stored(folder: Path) -> StoredRun:
    """A run as it is on disk: no completing of an interrupted one, nothing written."""
    return StoredRun(folder, read_record(read_json(folder / RUN_FILE)).raw, False)


def _load(folders: list[Path]) -> _Loaded:
    runs = [_stored(folder) for folder in folders]
    comparison = core_compare.compare(runs)
    labels: dict[str, object] = {}
    for column in runs[0].record.get("columns") or ():
        if isinstance(column, Mapping) and column.get("label"):
            labels[str(column.get("name"))] = column["label"]
    return _Loaded(comparison, labels, folders)


def _write_png(comparison: core_compare.Comparison, folder: Path) -> list[str]:
    return [str(path) for path in core_compare.write_png(comparison, folder)]


def _write_csv(comparison: core_compare.Comparison, folder: Path) -> list[str]:
    return [str(core_compare.write_csv(comparison, folder))]


def _code_of(error: BaseException) -> str:
    if (
        type(error).__name__ == "Refused"
    ):  # the core says why in a sentence (a run still recording)
        return "refused"
    if isinstance(error, RecordFormatError):
        return "other-format"
    if isinstance(error, FileNotFoundError):
        return "not-found"
    return "unreadable"


class Compare(Bridge):
    """The plots the runs given to ``open`` all declare, one curve per run on each.

    ``plots`` (a list of ``{name, title, titleIds, titleLabels, kind: "lines", feed, logX, logY,
    directions, series, map}``, the shape the run's own ``plots`` has, so the same plot code draws them;
    a series is ``{label, colour, feed, value, legend, dashed, cycle, ...}`` and every run is one colour),
    ``runs`` (the runs' names, in the order given), ``notes`` (plots the core left out: ``{text, x, y, parts}``, ``parts`` the units that clash), ``count`` (runs), ``shared`` (plots), ``loading``.

    ``open(runIds)`` takes run folders. ``setLogY(index, on)`` turns a plot's y axis log or linear, on
    screen and in the PNG. ``exportPng(folder)`` and ``exportCsv(folder)`` write ``compare-<x>-<y>.png``
    and ``compare.csv`` into `folder` (``""``: the ``exports`` folder of the first run) and say
    ``done(action, path)`` (the file for one, else the folder); ``show(folder)`` opens a folder (``""``:
    where the last export went) in the file manager. A slot that did not do what it was asked says
    ``refused(action, code, detail)``; ``done("compare", "")`` says the runs were read.

    Codes: ``not-found`` (a folder is no run of the user), ``unreadable``, ``other-format``,
    ``nothing-shared`` (no plot in common), ``refused`` (the detail is the core's sentence), ``not-writable``, ``os-error``, ``busy`` (an export going),
    ``invalid`` (fewer than two runs, a plot that is not there), ``internal``.
    """

    plotsChanged = Signal()
    runsChanged = Signal()
    loadingChanged = Signal()
    refused = Signal(str, str, str)  # action, code, detail
    done = Signal(str, str)  # action, detail

    def __init__(
        self, context: AppContext, shell: Shell, parent: QObject | None = None
    ) -> None:
        super().__init__(context, parent)
        self._shell = shell
        self._plots: list[BuiltPlot] = []
        self._comparison: core_compare.Comparison | None = None
        self._folders: list[Path] = []
        self._exported: Path | None = None  # the folder the last export went to
        self._loading = False
        self._token = 0
        self._jobs: set[_Job] = set()
        self._shut = False
        self._relay = _Relay(self._on_job, self)
        self._notifier = _Notifier(self._relay)

    # Properties.

    def _get_plots(self) -> list:
        return [built.entry() | {"name": name} for built, name in self._named()]

    def _named(self) -> list[tuple[BuiltPlot, str]]:
        found = self._comparison.plots if self._comparison is not None else []
        return [(built, plot.name) for built, plot in zip(self._plots, found)]

    def _get_runs(self) -> list:
        return list(self._comparison.runs) if self._comparison is not None else []

    def _get_notes(self) -> list:
        """What the core left out of the figure, in sentences (plots it could not compare)."""
        found = getattr(self._comparison, "notes", None) or []
        facts = getattr(self._comparison, "clashes", None) or []
        notes = []
        for n, note in enumerate(found):
            note_facts = facts[n] if n < len(facts) else None
            notes.append(
                {
                    "text": str(note),
                    "x": note_facts[0] if note_facts else "",
                    "y": note_facts[1] if note_facts else "",
                    "parts": [
                        {"name": name, "a": a, "b": b} for name, a, b in note_facts[2]
                    ]
                    if note_facts
                    else [],
                }
            )
        return notes

    def _get_count(self) -> int:
        return len(self._folders)

    def _get_shared(self) -> int:
        return len(self._plots)

    def _get_loading(self) -> bool:
        return self._loading

    plots = Property("QVariantList", _get_plots, notify=plotsChanged)
    runs = Property("QVariantList", _get_runs, notify=runsChanged)
    notes = Property("QVariantList", _get_notes, notify=runsChanged)
    count = Property(int, _get_count, notify=runsChanged)
    shared = Property(int, _get_shared, notify=plotsChanged)
    loading = Property(bool, _get_loading, notify=loadingChanged)

    # Jobs.

    def _launch(self, kind: str, work: Callable[[], Any]) -> None:
        if kind == "open":
            self._token += 1
        job = _Job(kind, 0, self._token, work)
        job.on_done = self._notifier.finished
        self._jobs.add(job)
        job.thread.start()

    def _on_job(self, job: _Job) -> None:
        self._jobs.discard(job)
        if self._shut:
            return
        try:
            getattr(self, f"_done_{job.kind}")(job)
        except (
            Exception
        ) as error:  # a slot's exception is only printed: tell the window
            log.exception("Compare job %s failed", job.kind)
            self.refused.emit(job.kind, "internal", _one_line(error))

    def _set_loading(self, loading: bool) -> None:
        if loading != self._loading:
            self._loading = loading
            self.loadingChanged.emit()

    def _folder_of(self, text: object) -> Path | None:
        """The run folder `text` names, when it is a run directly in a project of the user."""
        user = self._shell.current_user()
        if user is None or not isinstance(text, str) or not text:
            return None
        folder = Path(text)
        if (
            folder.parent.parent == user.folder
            and not folder.parent.name.startswith(".")
            and is_run(folder)
        ):
            return folder
        return None

    # Opening.

    @Slot("QVariantList")
    def open(self, run_ids: list) -> None:
        """Read the runs in these folders and compare them: ``done("compare", "")`` when the plots are
        there. Fewer than two runs, or one that is no run of the user, is refused."""
        folders: list[Path] = []
        for text in dict.fromkeys(str(one) for one in run_ids):
            folder = self._folder_of(text)
            if folder is None:
                self.refused.emit("compare", "not-found", text)
                return
            folders.append(folder)
        if len(folders) < 2:
            self.refused.emit("compare", "invalid", "fewer than two runs")
            return
        self._clear()
        self._folders = folders
        self._set_loading(True)
        self._launch("open", lambda: _load(folders))

    def _done_open(self, job: _Job) -> None:
        if job.token != self._token:  # a later open, or a close, took over
            return
        self._set_loading(False)
        if job.error is not None:
            self._folders = []
            self.runsChanged.emit()
            self.refused.emit("compare", _code_of(job.error), _one_line(job.error))
            return
        loaded: _Loaded = job.outcome
        self._comparison = loaded.comparison
        self._plots = [
            self._build(plot, loaded.labels) for plot in loaded.comparison.plots
        ]
        self.runsChanged.emit()
        self.plotsChanged.emit()
        if not self._plots:
            self.refused.emit("compare", "nothing-shared", "")
            return
        self.done.emit("compare", "")

    def _build(
        self, plot: core_compare.ComparedPlot, labels: Mapping[str, object]
    ) -> BuiltPlot:
        spec = LineSpec(plot.x, [plot.y], None, plot.log_x, plot.log_y, plot.directions)
        units = {plot.x: plot.x_unit, plot.y: plot.y_unit}
        built = BuiltPlot(
            spec, labels, units, self._context.language, self, explicit=True
        )
        assert built.curves is not None
        for number, series in enumerate(plot.series):
            built.curves.add_run(
                series.label,
                number,
                series.x,
                series.y,
                [
                    (
                        plot.directions and one.direction == "backward",
                        one.cycle if plot.directions else 1,
                        one.rows,
                        one.curve,
                    )
                    for one in series.segments
                ],
            )
        built.flush()  # stored runs are drawn at once
        built.curves.feed.logYChanged.connect(self._scales_changed)
        return built

    def _drop(self) -> None:
        for built in self._plots:
            built.delete()
        self._plots = []

    def _clear(self) -> None:
        self._token += 1  # what a job in flight reads is dropped
        had = bool(self._plots or self._folders or self._comparison)
        self._drop()
        self._comparison, self._folders = None, []
        self._set_loading(False)
        if had:
            self.runsChanged.emit()
            self.plotsChanged.emit()

    @Slot()
    def close(self) -> None:
        """Forget the comparison."""
        self._clear()

    def relabel(self) -> None:
        """The app's language changed: the plots' column names follow."""
        for built in self._plots:
            built.relabel(self._context.language)
        if self._plots:
            self.plotsChanged.emit()

    # The scale.

    @Slot(int, bool)
    def setLogY(self, index: int, on: bool) -> None:
        """Draw plot `index` with a logarithmic y axis (or a linear one): the PNG follows."""
        if self._comparison is None or not 0 <= index < len(self._plots):
            self.refused.emit("setLogY", "invalid", str(index))
            return
        curves = self._plots[index].curves
        if curves is not None:
            curves.feed.logY = bool(
                on
            )  # every curve of the plot follows, and `_scales_changed`

    def _scales_changed(self) -> None:
        """A plot's y axis turned log or linear (here, or by the L key on the plot): what is exported
        says so too."""
        if self._comparison is None:
            return
        plots = [
            replace(plot, log_y=built.curves.feed.logY)
            if built.curves is not None
            else plot
            for plot, built in zip(self._comparison.plots, self._plots)
        ]
        self._comparison = replace(self._comparison, plots=plots)

    # Exports.

    def _target(self, folder: str) -> Path | None:
        if folder:
            return Path(folder)
        return self._folders[0] / EXPORTS if self._folders else None

    def _export(self, action: str, folder: str, work: Callable[..., list[str]]) -> None:
        comparison, target = self._comparison, self._target(folder)
        if comparison is None or target is None:
            self.refused.emit(action, "invalid", "nothing compared")
            return
        if any(job.kind == action for job in self._jobs):
            self.refused.emit(action, "busy", str(target))
            return
        self._launch(action, lambda: (target, work(comparison, target)))

    @Slot(str)
    def exportPng(self, folder: str) -> None:
        """Write one PNG a shared plot into `folder` (``""``: the first run's ``exports``)."""
        self._export("exportPng", folder, _write_png)

    @Slot(str)
    def exportCsv(self, folder: str) -> None:
        """Write ``compare.csv``, every plot's points of every run, into `folder` (as ``exportPng``)."""
        self._export("exportCsv", folder, _write_csv)

    def _done_exportPng(self, job: _Job) -> None:
        self._exported_to(job, "exportPng")

    def _done_exportCsv(self, job: _Job) -> None:
        self._exported_to(job, "exportCsv")

    def _exported_to(self, job: _Job, action: str) -> None:
        if job.error is not None:
            self.refused.emit(action, _write_code(job.error), _one_line(job.error))
            return
        target, paths = job.outcome
        self._exported = target
        shown = paths[0] if len(paths) == 1 else str(target)
        self.done.emit(action, shown)

    @Slot(str)
    def show(self, folder: str) -> None:
        """Show a folder (``""``: where the last export went) in the file manager."""
        path = Path(folder) if folder else self._exported
        if path is None or not path.is_dir():
            self.refused.emit("show", "not-found", folder)
            return
        shown = show_folder(path, self._context.data_folder.path)
        if shown is None:
            self.refused.emit("show", "not-found", folder)
        elif not shown:
            self.refused.emit("show", "os-error", str(path))
        else:
            self.done.emit("show", str(path))

    # The end.

    def shutdown(self) -> None:
        """Wait for the jobs (the app is quitting)."""
        self._shut = True
        for job in list(self._jobs):
            job.thread.join(JOIN_WAIT)
            if job.thread.is_alive():
                log.error(
                    "A compare job (%s) did not end in %s seconds", job.kind, JOIN_WAIT
                )
        self._jobs.clear()

    def release(self) -> None:
        """Cut what this bridge keeps to itself, after `shutdown()`."""
        self._shut = True
        self._relay._on_job = lambda *_: None
        self._jobs.clear()
        self._plots = []
        self._comparison = None
