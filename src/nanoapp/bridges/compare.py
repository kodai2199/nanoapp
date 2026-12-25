"""The compare bridge: the plots some runs share, drawn on one figure, and its export (M8, F1).

The runs are read, and the figure and its files written, off the window's thread, in jobs that hold plain
data only (the core's `Comparison`); the feeds QML draws are made here, on the window's thread. The runs are
read as they are on disk, never completed or rewritten (a run that is going can be compared too).
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path

from nanoapp_core import compare as core_compare
from nanoapp_core.errors import ProblemError, Refused
from nanoapp_core.problems import Problem, words
from nanoapp_core.datafolder import is_run, name_parts_of
from nanoapp_core.record import RUN_FILE, RecordFormatError, read_record
from nanoapp_core.store import read_json
from nanoapp_core.table import StoredRun
from PySide6.QtCore import Property, QObject, Signal, Slot

from nanoapp.bridges.base import Bridge, action, one_line, refuse, state
from nanoapp.bridges._text import analysis_name
from nanoapp.bridges.context import AppContext
from nanoapp.bridges.runs.reading import _choice_labels_of
from nanoapp.bridges.runs.wording import _choice_label, _shown
from nanoapp.bridges.labels import (
    declared_parameters,
    column_labels,
    manifest_labels,
    parameter_labels,
    plugin_folders_of,
)
from nanoapp.bridges.shell import Shell
from nanoapp.bridges.users import show_folder
from nanoapp_core.plotmodel import LineSpec, say
from nanoapp.plot import BuiltPlot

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


def _words(runs: list[StoredRun], context: AppContext) -> list[dict[str, str]]:
    plugins = plugin_folders_of(context)
    return [
        parameter_labels(read_record(run.record).made_by, plugins, context.language)
        for run in runs
    ]


def _shown_in(runs: list[StoredRun], context: AppContext) -> core_compare.Shown:
    """How the legend words a value: a choice as its declared label in the app's language (the
    first of the runs that declares the parameter), any other value as the Runs list does."""
    plugins = plugin_folders_of(context)
    choices: dict[str, Mapping[str, object]] = {}
    for run in runs:
        found = declared_parameters(read_record(run.record).made_by, plugins)
        for name, given in _choice_labels_of(found).items():
            choices.setdefault(name, given)

    def shown(value: object, unit: str, by_sample: object, name: str) -> str:
        return _choice_label(choices.get(name), value, context.language) or _shown(
            value, unit, by_sample
        )

    return shown


def _names(runs: list[StoredRun], context: AppContext) -> list[str]:
    """The runs' names, an analysis result's in the app's language."""
    return [
        analysis_name(
            str(run.record.get("name") or run.record.get("run") or ""),
            name_parts_of(run.record),
            context.language,
        )
        for run in runs
    ]


def _legend(folders: list[Path], context: AppContext) -> tuple[list[str], list[str]]:
    """The legend and the runs' names again, in the app's language now."""
    runs = [_stored(folder) for folder in folders]
    names = _names(runs, context)
    words, shown = _words(runs, context), _shown_in(runs, context)
    return core_compare.legend(runs, words, shown, names), names


def _load(folders: list[Path], context: AppContext) -> _Loaded:
    runs = [_stored(folder) for folder in folders]
    words = _words(runs, context)
    comparison = core_compare.compare(
        runs, words, _shown_in(runs, context), _names(runs, context)
    )
    record = runs[0].record
    labels = column_labels(
        record.get("columns") or (), lambda: manifest_labels(context, record)
    )
    return _Loaded(comparison, labels, folders)


def _problem_of(error: BaseException) -> Problem:
    """What a read that failed says in the catalog: the core's own problem (a run still
    recording), a format this version does not read, a run that is gone, or a record that
    cannot be read."""
    if isinstance(error, Refused) and error.problem is not None:
        return error.problem
    if isinstance(error, RecordFormatError):
        return Problem("record-format", {"found": error.found})
    if isinstance(error, FileNotFoundError):
        return Problem("not-found", {"what": "thing"})
    if isinstance(error, ProblemError):
        return error.problem
    return Problem("unreadable", {"reason": one_line(error)})


class Compare(Bridge):
    """The plots the runs given to ``open`` all declare, one curve per run on each.

    ``plots`` (a list of ``{name, title, titleLabels, kind: "lines", feed, logX, logY,
    directions, series, map}``, the shape the run's own ``plots`` has, so the same plot code draws them;
    a series is ``{label, colour, feed, value, legend, dashed, cycle, ...}`` and every run is one colour),
    ``runs`` (the runs' names, in the order given), ``notes`` (plots the core left out: ``{text, x, y, parts}``, ``parts`` the units that clash), ``count`` (runs), ``shared`` (plots), ``loading``.

    ``open(runIds)`` takes run folders. ``exportPng(folder)`` and ``exportCsv(folder)`` write ``compare-<x>-<y>.png``
    and ``compare.csv`` into `folder` (``""``: the ``exports`` folder of the first run) and say
    ``done(action, path)`` (the file for one, else the folder); ``show(folder)`` opens a folder (``""``:
    where the last export went) in the file manager. A slot that did not do what it was asked says
    ``refusedProblem(action, said)``; ``done("compare", "")`` says the runs were read.
    """

    plotsChanged = Signal()
    runsChanged = Signal()
    loading = state(bool, False)
    done = Signal(str, str)  # action, detail

    def __init__(
        self, context: AppContext, shell: Shell, parent: QObject | None = None
    ) -> None:
        super().__init__(context, parent)
        self._shell = shell
        self._plots: list[BuiltPlot] = []
        self._labels: dict[str, object] = {}
        self._comparison: core_compare.Comparison | None = None
        self._folders: list[Path] = []
        self._exported: Path | None = None  # the folder the last export went to
        self._shut = False
        # the language switches so far: a read begun before one is worded for the old language
        self._relabels = 0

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
        gaps = getattr(self._comparison, "gaps", None) or []
        notes = []
        left_out = getattr(self._comparison, "left_out", None) or []
        for n, note in enumerate(found):
            note_facts = facts[n] if n < len(facts) else None
            if 0 <= n - len(facts) < len(gaps):  # in the window's language
                note = words(gaps[n - len(facts)])[self._context.language]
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
                    "leftOut": [],
                }
            )
        if left_out and notes:  # the last note: the plots not in every run, by title
            notes[-1]["leftOut"] = [self._left_out_name(*found) for found in left_out]
        return notes

    def _left_out_name(self, x: str, y: str, title: object) -> dict:
        """A plot left out, in the window's language: its title, else the columns' names for the
        page to word ("Ids against Vg")."""
        language = self._context.language
        label = lambda name: say(self._labels.get(name), language) or name  # noqa: E731
        return {"title": say(title, language), "x": label(x), "y": label(y)}

    def _get_count(self) -> int:
        return len(self._folders)

    def _get_shared(self) -> int:
        return len(self._plots)

    plots = Property("QVariantList", _get_plots, notify=plotsChanged)
    runs = Property("QVariantList", _get_runs, notify=runsChanged)
    notes = Property("QVariantList", _get_notes, notify=runsChanged)
    count = Property(int, _get_count, notify=runsChanged)
    shared = Property(int, _get_shared, notify=plotsChanged)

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

    @action("compare", "QVariantList")
    def open(self, run_ids: list) -> None:
        """Read the runs in these folders and compare them: ``done("compare", "")`` when there
        are plots. Fewer than two runs, or one that is no run of the user, is refused."""
        folders: list[Path] = []
        for text in dict.fromkeys(str(one) for one in run_ids):
            folder = self._folder_of(text)
            if folder is None:
                refuse("not-found", what="thing")
            folders.append(folder)
        if len(folders) < 2:
            refuse("fewer-than-two")
        self._clear()
        self._folders = folders
        self.loading = True
        self.launch(
            "compare",
            lambda: _load(folders, self._context),
            lambda loaded, epoch=self._relabels: self._opened(loaded, epoch),
            self._unopened,
        )

    def _opened(self, loaded: _Loaded, epoch: int) -> None:
        """The read ended. A language switch since it began (`epoch`) leaves its legend and names
        worded for the language it began in (and its plurals from whichever translator the worker
        met): they are worded again, in the language of now."""
        self.loading = False
        if self._shut:
            return
        self._comparison = loaded.comparison
        self._labels = loaded.labels
        self._plots = [
            self._build(plot, loaded.labels) for plot in loaded.comparison.plots
        ]
        self.runsChanged.emit()
        self.plotsChanged.emit()
        if not self._plots:
            refuse("nothing-shared")
        self.done.emit("compare", "")
        if epoch != self._relabels:
            self._reword()

    def _unopened(self, error: BaseException) -> None:
        self.loading = False
        if self._shut:
            return
        self._folders = []
        self.runsChanged.emit()
        raise Refused(_problem_of(error))

    def _build(
        self, plot: core_compare.ComparedPlot, labels: Mapping[str, object]
    ) -> BuiltPlot:
        spec = LineSpec(
            plot.x,
            [plot.y],
            None,
            plot.log_x,
            plot.log_y,
            plot.directions,
            None,
            plot.options,
        )
        units = {plot.x: plot.x_unit, plot.y: plot.y_unit}
        units.update(zip(plot.options.y2, plot.y2_units))
        built = BuiltPlot(
            spec, labels, units, self._context.language, self, explicit=True
        )
        assert built.curves is not None
        sides = [(built.curves, plot.series, None)]
        sides += [
            (built.y2, group, name) for group, name in zip(plot.y2, plot.options.y2)
        ]
        for curves, group, column in sides:
            for number, series in enumerate(group):
                curves.add_run(  # type: ignore[union-attr]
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
                    series.run,
                    column,
                )
        built.flush()  # stored runs are drawn at once
        return built

    def _drop(self) -> None:
        for built in self._plots:
            built.delete()
        self._plots = []

    def _clear(self) -> None:
        self.drop_launches("compare")  # a job in flight reads what is dropped
        self.drop_launches("legend")
        had = bool(self._plots or self._folders or self._comparison)
        self._drop()
        self._comparison, self._folders = None, []
        self.loading = False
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
        self._relabels += 1
        if self._comparison is not None:
            self._reword()

    def _reword(self) -> None:
        """Read the legend and the names again, in the app's language now."""
        folders = list(self._folders)
        self.launch(
            "legend",
            lambda: _legend(folders, self._context),
            lambda found: self._worded(folders, *found),
            lambda error: log.warning("legend not worded again: %s", error),
        )

    def _worded(self, folders: list[Path], texts: list[str], names: list[str]) -> None:
        """The legend and the runs' names in the new language, unless another comparison is open
        by now."""
        if self._shut or folders != self._folders or self._comparison is None:
            return
        self._comparison.runs = names
        for built in self._plots:
            if built.curves is not None:
                built.curves.retext(texts, names)
        self.runsChanged.emit()
        self.plotsChanged.emit()

    # Exports.

    def _target(self, folder: str) -> Path | None:
        if folder:
            return Path(folder)
        return self._folders[0] / EXPORTS if self._folders else None

    def _export(self, name: str, folder: str, work: Callable[..., list[Path]]) -> None:
        comparison, target = self._comparison, self._target(folder)
        if comparison is None or target is None:
            refuse("nothing-compared")
        if self.launching(name):
            refuse("being-written")
        # renamed or removed outside the app: its folder must not come back with only this in it
        if not target.parent.is_dir():
            refuse("not-found", what="folder", name=target.parent.name)

        def done(paths: list[str]) -> None:
            self._exported = target
            shown = paths[0] if len(paths) == 1 else str(target)
            if not self._shut:
                self.done.emit(name, shown)

        self.launch(name, lambda: [str(p) for p in work(comparison, target)], done)

    @action("exportPng", str)
    def exportPng(self, folder: str) -> None:
        """Write one PNG per shared plot into `folder` (``""``: the first run's ``exports``)."""
        self._export("exportPng", folder, core_compare.write_png)

    @action("exportCsv", str)
    def exportCsv(self, folder: str) -> None:
        """Write ``compare.csv``, the plot's points of every run, into `folder` (as ``exportPng``)."""
        self._export("exportCsv", folder, core_compare.write_csv)

    @action("show", str)
    def show(self, folder: str) -> None:
        """Show the folder (``""``: where the last export went) in the file manager."""
        path = Path(folder) if folder else self._exported
        if path is None or not path.is_dir():
            refuse("not-found", what="thing")
        shown = show_folder(path, self._context.data_folder.path)
        if shown is None:
            refuse("not-found", what="thing")
        if not shown:
            refuse("cannot-open", path=str(path))
        self.done.emit("show", str(path))

    # The end.

    def shutdown(self) -> None:
        """Wait for the jobs (the app is quitting)."""
        self._shut = True
        if self.join_launches(JOIN_WAIT):
            log.error("A compare job did not end in %s seconds", JOIN_WAIT)
        self.drop_launches()

    def release(self) -> None:
        """Cut what this bridge keeps to itself, after `shutdown()`."""
        self._shut = True
        self.drop_launches()
        self._plots = []
        self._comparison = None
