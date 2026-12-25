"""The notes of runs that are not on the disk yet: held per run until they are."""

from __future__ import annotations

from collections.abc import Callable, Collection, Mapping
from pathlib import Path
from typing import Any

from nanoapp_core.datafolder import set_notes
from nanoapp_core.problems import Problem, words
from nanoapp_core.record import is_going
from nanoapp_core.store import resolved
from PySide6.QtCore import QTimer

from nanoapp.bridges.base import problem_of

from nanoapp.bridges.runs.common import _nothing
from nanoapp.bridges.runs.writes import Writes

SETTLE_MS = 3000  # longest the window's close waits for a write before it asks


def _not_taken(folder: Path, text: str) -> bool:
    """No run of ours goes."""
    return False


def _problem(error: BaseException) -> Problem:
    """Why a write failed; a record that cannot be read or is gone raises ValueError itself."""
    if type(error) is ValueError:
        return Problem("unreadable")
    return problem_of(error, (), "setNotes")


class NotesKeeper:
    """Owns the notes not on the disk yet, by run folder; every note of a run goes through it.
    `keep` holds a text before its write starts and lets it go once that very text is written: a
    refused one stays, and `retry` tries it again. The writer of our own going run takes its
    notes (`take(folder, text)`, set by the Run bridge: False when it does not); for any other
    run one write at a time goes to its record, so an older text is never the last. It publishes
    `{folder: {"text", "refused"}}` through `publish`, says a refusal through `refuse`, a new
    text through `kept(folder, text)` and one written through `written(folder, text)`."""

    def __init__(
        self,
        writes: Writes,
        active: Callable[[], Collection[Path]],
        publish: Callable[[dict[str, Any]], None],
        refuse: Callable[[str, Problem], None],
        kept: Callable[[Path, str], None],
        written: Callable[[Path, str], None],
    ) -> None:
        self._writes = writes
        self._active = active
        self._publish = publish
        self._refuse = refuse
        self._kept = kept
        self._written = written
        self.take: Callable[[Path, str], bool] = _not_taken
        self._held: dict[Path, str] = {}
        self._refused: set[Path] = set()
        self._flying: set[Path] = set()
        self._agreed: dict[Path, str] = {}  # texts the person quits without
        self._after: Callable[[], None] | None = None  # the way out that waits
        self._deadline = QTimer()
        self._deadline.setSingleShot(True)
        self._deadline.timeout.connect(self._go_on)

    def keep(self, folder: Path, text: str) -> None:
        """Hold the notes of the run in `folder` and write them; a run nobody here can write yet
        (another app records it, its record is closing) is written at a later `retry`."""
        self._held[folder] = text
        self._refused.discard(folder)
        self._kept(folder, text)
        self._write(folder, told=True)
        self._show()

    def retry(self) -> None:
        """Write what is held and not being written, with nothing said if it fails again."""
        for folder in list(self._held):
            self._write(folder, told=False)

    def drop(self, folders: Collection[Path]) -> None:
        """What is in `folders` (runs, or what holds them) went to the trash, or the notes were
        written by another way."""
        for at in list(self._held):
            if any(at.is_relative_to(folder) for folder in folders):
                del self._held[at]
                self._refused.discard(at)
        self._show()

    def follow(self, moves: Mapping[Path, Path]) -> None:
        """Runs went to new folders."""
        self._held = {moves.get(at, at): text for at, text in self._held.items()}
        self._refused = {moves.get(at, at) for at in self._refused}
        self._show()

    def project_renamed(self, old: Path, new: Path) -> None:
        self.follow(
            {
                at: new / at.relative_to(old)
                for at in self._held
                if at.is_relative_to(old)
            }
        )

    def unsaved(self, going: bool) -> dict[Path, str]:
        """The notes that quitting would lose, but for those agreed to. While a run of ours is
        `going` its own are left out: its end writes them."""
        active = self._active() if going else ()
        return {
            at: text
            for at, text in self._held.items()
            if self._agreed.get(at) != text and not (going and resolved(at) in active)
        }

    def agree(self, lost: Mapping[Path, str]) -> None:
        """The person quits without these; they stay held, and are lost only as the app ends."""
        self._agreed.update(lost)

    def stayed(self) -> None:
        """The way out was given up after all: the next one asks again."""
        self._agreed.clear()

    def wait(self, change: Callable[[], None], going: bool) -> bool:
        """A way out that quits: a last try for what is held. True while notes are being
        written (or, once no run of ours is `going`, its record is closing): `change` is made
        when they are, or have had `SETTLE_MS`; one asked meanwhile takes its place."""
        self.retry()
        unsaved = self.unsaved(going)
        active = () if going else self._active()
        if not any(at in self._flying or resolved(at) in active for at in unsaved):
            return False
        if self._after is None:
            self._deadline.start(SETTLE_MS)
        self._after = change
        return True

    def release(self) -> None:
        self._deadline.stop()
        self._deadline.timeout.disconnect(self._go_on)
        self._held, self._flying, self._after = {}, set(), None
        self._active = tuple
        self.take = _not_taken
        self._publish = self._refuse = self._kept = self._written = _nothing

    def _write(self, folder: Path, told: bool) -> None:
        if folder in self._flying:  # its landing writes the newer text
            return
        text = self._held[folder]
        if self.take(folder, text):
            self._landed(folder, text, None, told)
            return
        active = self._active()
        if is_going(folder, active):
            if told:
                self._refuse("setNotes", Problem("notes-wait", {"name": folder.name}))
            return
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
        if held is not None and held != text:  # typed since: before anything retries it
            self._write(folder, told=True)
        elif error is None:
            self._held.pop(folder, None)
            self._refused.discard(folder)
        elif held is not None:
            self._refused.add(folder)
            if told:
                facts = {"name": folder.name, "reason": words(_problem(error))}
                self._refuse("setNotes", Problem("notes-held", facts))
        if error is None:
            self._written(folder, text)
        self._show()
        if not self._flying:
            self._go_on()

    def _go_on(self) -> None:
        self._deadline.stop()
        after, self._after = self._after, None
        if after is not None:
            after()

    def _show(self) -> None:
        self._publish(
            {
                str(folder): {"text": text, "refused": folder in self._refused}
                for folder, text in self._held.items()
            }
        )
