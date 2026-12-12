"""The list of runs the Runs bridge shows: what was read, the rows made of it, the filter."""

from __future__ import annotations

from collections.abc import Callable, Collection, Mapping
from dataclasses import replace
from pathlib import Path
from typing import Any

from nanoapp_core.datafolder import RunSummary

from nanoapp.bridges.context import AppContext
from nanoapp.bridges.runs.common import _nothing, active_read, active_runs
from nanoapp.bridges.runs.labels import Labels
from nanoapp.bridges.finder import fold_words
from nanoapp.bridges.runs.common import _WORD
from nanoapp.bridges.runs.listing import _going, _haystack, _row


class RunList:
    """Owns the summaries read, their rows and filter texts, the filter, and the newest
    runs' rows. It publishes through three callbacks (`show_rows` with the rows the filter
    keeps, `show_total`, `show_latest`); nothing outside writes its state."""

    def __init__(
        self,
        context: AppContext,
        labels: Labels,
        show_rows: Callable[[list[dict[str, Any]]], None],
        show_total: Callable[[int], None],
        show_latest: Callable[[list[dict[str, Any]]], None],
    ) -> None:
        self._context = context
        self._labels = labels
        self._show_rows = show_rows
        self._show_total = show_total
        self._show_latest = show_latest
        self._summaries: list[RunSummary] = []
        self._all: list[dict[str, Any]] = []
        self._refs: dict[str, str] = {}  # folder -> entry, of the runs in every project
        self._haystacks: list[Any] = []
        self._shown: list[int] = []
        self._latest_summaries: list[RunSummary] = []
        # The folders a record said "running" while the app knew the run was going, in the
        # list and in the latest runs, when read: read again, the rows made again
        # (a rebuild) go on saying "running" while the run may be over by then, and only the
        # record says how: never reads "interrupted".
        self._going_listed: set[Path] = set()
        self._going_latest: set[Path] = set()
        self._filter = ""

    # What is asked.

    @property
    def text(self) -> str:
        return self._filter

    @property
    def every_row(self) -> list[dict[str, Any]]:
        """The rows of the whole list, whatever the filter keeps."""
        return self._all

    @property
    def latest_summaries(self) -> list[RunSummary]:
        return self._latest_summaries

    def summaries(self) -> list[RunSummary]:
        return list(self._summaries)

    def summary_of(self, folder: Path) -> RunSummary | None:
        return next((s for s in self._summaries if s.folder == folder), None)

    def shown_summaries(self) -> list[RunSummary]:
        """The summaries the filter keeps, in the order shown."""
        return [self._summaries[index] for index in self._shown]

    def ref_of(self, folder: str) -> str | None:
        """The entry (`plugin:name`) the run in `folder` was made with, as read."""
        return self._refs.get(folder)

    def outside(self, project: Path | None) -> list[Path]:
        """The folders listed that are not in `project`."""
        return [
            summary.folder
            for summary in self._summaries
            if summary.folder.parent != project
        ]

    # Reading.

    def set_text(self, text: str) -> None:
        self._filter = text
        self.apply()

    def replace(
        self,
        summaries: list[RunSummary],
        rows: list[dict],
        haystacks: list[Any],
        refs: dict[str, str] | None = None,
    ) -> None:
        """A read ended (`refs` None: keep them as they are)."""
        if refs is not None:
            self._refs = refs
        self._summaries, self._all, self._haystacks = summaries, rows, haystacks
        self._going_listed = _going(rows)
        self.apply(force=True)
        self._show_total(len(rows))

    def apply(self, force: bool = False) -> None:
        """Keep the rows in whose texts every word of the filter starts a word."""
        words = fold_words(self._filter, _WORD)
        if words:
            shown = [
                index
                for index, haystack in enumerate(self._haystacks)
                if all(any(one.startswith(word) for one in haystack) for word in words)
            ]
        else:
            shown = list(range(len(self._all)))
        if force or shown != self._shown:
            self._shown = shown
            self._show_rows([self._all[index] for index in shown])

    def set_latest(self, summaries: list[RunSummary], read: bool = False) -> None:
        """Keep the newest runs and their rows (in the app's language, the declared labels
        known). `read`: just read, not kept from before."""
        self._latest_summaries = summaries
        active = active_read(self._context, set() if read else self._going_latest)
        rows = [self._row(summary, active) for summary in summaries]
        self._going_latest = _going(rows)
        self._show_latest(rows)

    def rebuild(self) -> None:
        """The rows again, in the app's language and with the declared labels known now."""
        active = active_read(self._context, self._going_listed)
        language = self._context.language
        declared, choices = self._labels.declared(), self._labels.choices()
        rows = [
            _row(summary, active, language, declared, choices)
            for summary in self._summaries
        ]
        haystacks = [
            _haystack(summary, language, declared, choices)
            for summary in self._summaries
        ]
        self.set_latest(self._latest_summaries)
        if rows != self._all or haystacks != self._haystacks:
            self._all, self._haystacks = rows, haystacks
            self.apply(force=True)

    # What a change of a run does to the rows.

    def with_notes(self, folder: Path, text: str) -> None:
        """The notes of the run in `folder` were written: its row and texts again."""
        active = active_read(self._context, self._going_listed)
        for index, summary in enumerate(self._summaries):
            if summary.folder == folder:
                changed = replace(summary, notes=text)
                self._summaries[index] = changed
                self._all[index] = self._row(changed, active)
                self._haystacks[index] = self._haystack(changed)
                self.apply(force=True)
                break

    def follow(self, moves: Mapping[Path, Path], **fields: str) -> None:
        """Runs went to new folders (and `fields` changed): their rows follow. The caller
        applies the filter once all that follows has."""
        active = active_runs(self._context)
        for index, summary in enumerate(self._summaries):
            new = moves.get(summary.folder)
            if new is not None:
                changed = replace(summary, folder=new, **fields)
                if str(summary.folder) in self._refs:
                    self._refs[str(new)] = self._refs.pop(str(summary.folder))
                self._summaries[index] = changed
                self._all[index] = self._row(changed, active)
                self._haystacks[index] = self._haystack(changed)

    def drop(self, folders: Collection[Path]) -> None:
        """Take the runs in `folders` out of the list (they are not in this project now)."""
        gone = set(folders)
        keep = [
            index
            for index, summary in enumerate(self._summaries)
            if summary.folder not in gone
        ]
        if len(keep) == len(self._summaries):
            return
        self._summaries = [self._summaries[index] for index in keep]
        self._all = [self._all[index] for index in keep]
        self._haystacks = [self._haystacks[index] for index in keep]
        self.apply(force=True)
        self._show_total(len(self._all))

    def release(self) -> None:
        self._summaries, self._all, self._haystacks = [], [], []
        self._show_rows([])
        self._latest_summaries, self._refs, self._shown = [], {}, []
        self._going_listed, self._going_latest = set(), set()
        # the callbacks go into the bridge: let them go, or only a cyclic collection frees it
        self._show_rows = self._show_total = self._show_latest = _nothing

    # Private.

    def _row(self, summary: RunSummary, active: Collection[Path]) -> dict[str, Any]:
        return _row(
            summary,
            active,
            self._context.language,
            self._labels.declared(),
            self._labels.choices(),
        )

    def _haystack(self, summary: RunSummary) -> Any:
        return _haystack(
            summary,
            self._context.language,
            self._labels.declared(),
            self._labels.choices(),
        )
