"""The notes of runs that are not on the disk yet: held per run until they are."""

from __future__ import annotations

from collections.abc import Callable, Collection, Mapping
from pathlib import Path
from typing import Any

from nanoapp_core.datafolder import set_notes
from nanoapp_core.problems import Problem, words
from nanoapp_core.record import is_going
from PySide6.QtCore import QTimer

from nanoapp.bridges.base import problem_of

from nanoapp.bridges.runs.common import _nothing
from nanoapp.bridges.runs.writes import Writes

SETTLE_MS = 3000  # longest the window's close waits for a write before it asks


def _problem(error: BaseException) -> Problem:
    """Why a write failed; a record that cannot be read or is gone raises ValueError itself."""
    if type(error) is ValueError:
        return Problem("unreadable")
    return problem_of(error, (), "setNotes")


class NotesKeeper:
    """Owns the notes not on the disk yet, by run folder. `keep` holds a text before its write
    starts and lets it go once that very text is written: a refused one stays, and `retry` tries
    it again. One write at a time for a run, so an older text is never the last. It publishes
    `{folder: {"text", "refused"}}` through `publish`, says a refusal through `refuse` and a
    text written through `written(folder, text)`."""

    def __init__(
        self,
        writes: Writes,
        active: Callable[[], Collection[Path]],
        publish: Callable[[dict[str, Any]], None],
        refuse: Callable[[str, Problem], None],
        written: Callable[[Path, str], None],
    ) -> None:
        self._writes = writes
        self._active = active
        self._publish = publish
        self._refuse = refuse
        self._written = written
        self._held: dict[Path, str] = {}
        self._refused: set[Path] = set()
        self._flying: set[Path] = set()
        self._after: Callable[[], None] | None = None  # the close that waits
        self._waited = False  # it waited: when it comes back it is let through

    def keep(self, folder: Path, text: str) -> None:
        """Hold the notes of the run in `folder` and write them; those of a run still going are
        written once it is let go (`retry`)."""
        self._held[folder] = text
        self._refused.discard(folder)
        self._write(folder, told=True)
        self._show()

    def retry(self) -> None:
        """Write what is held and not being written, with nothing said if it fails again."""
        for folder in list(self._held):
            self._write(folder, told=False)

    def drop(self, folders: Collection[Path]) -> None:
        """The runs in `folders` went to the trash, or their notes were written by another way."""
        for folder in folders:
            self._held.pop(folder, None)
            self._refused.discard(folder)
        self._show()

    def follow(self, moves: Mapping[Path, Path]) -> None:
        """Runs went to new folders."""
        self._held = {moves.get(at, at): text for at, text in self._held.items()}
        self._refused = {moves.get(at, at) for at in self._refused}
        self._show()

    def project_renamed(self, old: Path, new: Path) -> None:
        self.follow({at: new / at.name for at in self._held if at.parent == old})

    def unsaved(self) -> list[str]:
        """The folder names of the runs whose notes are held (a run going has time yet)."""
        active = self._active()
        return [at.name for at in self._held if not is_going(at, active)]

    def wait(self, change: Callable[[], None]) -> bool:
        """The window closes: a last try for what is held. True while notes are being written:
        `change` is made once they are, or have had `SETTLE_MS`. False: nothing to wait for
        (any more)."""
        if self._waited:
            self._waited = False
            return False
        self.retry()
        if not self._flying:
            return False
        if self._after is None:
            QTimer.singleShot(SETTLE_MS, self._go_on)
        self._after = change
        return True

    def give_up(self) -> None:
        """The person leaves without them."""
        self.drop(list(self._held))

    def release(self) -> None:
        self._held, self._flying, self._after = {}, set(), None
        self._active = tuple
        self._publish = self._refuse = self._written = _nothing

    def _write(self, folder: Path, told: bool) -> None:
        if folder in self._flying:  # its landing writes the newer text
            return
        active = self._active()
        if is_going(folder, active):
            if told:
                self._refuse("setNotes", Problem("notes-wait", {"name": folder.name}))
            return
        text = self._held[folder]
        self._flying.add(folder)
        self._writes.launch(
            f"setNotes:{folder}",
            lambda: set_notes(folder, text, active=active),
            lambda _: self._landed(folder, text, None, told),
            lambda error: self._landed(folder, text, error, told),
            busy=[folder],
        )

    def _landed(
        self, folder: Path, text: str, error: BaseException | None, told: bool
    ) -> None:
        self._flying.discard(folder)
        held = self._held.get(folder)
        if error is None:
            if held == text:
                del self._held[folder]
                self._refused.discard(folder)
            self._written(folder, text)
        elif held == text:
            self._refused.add(folder)
            if told:
                facts = {"name": folder.name, "reason": words(_problem(error))}
                self._refuse("setNotes", Problem("notes-held", facts))
        self._show()
        if held is not None and held != text:  # typed since
            self._write(folder, told=True)
        if not self._flying:
            self._go_on()

    def _go_on(self) -> None:
        after, self._after = self._after, None
        if after is not None:
            self._waited = True
            after()

    def _show(self) -> None:
        self._publish(
            {
                str(folder): {"text": text, "refused": folder in self._refused}
                for folder, text in self._held.items()
            }
        )
