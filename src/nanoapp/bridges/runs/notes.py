"""The notes of runs that are not on the disk yet: held per run until they are."""

from __future__ import annotations

import time
from collections.abc import Callable, Collection, Mapping
from pathlib import Path
from typing import Any

from nanoapp_core.datafolder import set_notes
from nanoapp_core.errors import Refused
from nanoapp_core.problems import Problem, words
from nanoapp_core.record import RUN_FILE, is_going
from nanoapp_core.store import read_json, resolved
from PySide6.QtCore import QObject, QTimer

from nanoapp.bridges.base import problem_of
from nanoapp.bridges.context import log

from nanoapp.bridges.runs.writes import Writes

SETTLE_MS = 3000  # longest the window's close waits for a write before it asks
# Seconds the writes held at the quit still get when the other jobs used up their limit.
LAST_WRITE = 1.0
# Seconds one hung write is waited for before the others that wait to start are looked at again.
LOOK = 0.05


def _no_control() -> None:
    """No run of ours goes."""


class _Waits(Exception):
    """The run is recorded by another app, or its record is closing: later."""


class _Changed(Refused):
    """Somebody else wrote the run's notes since these were typed."""


def _write(
    control: Any, folder: Path, text: str, known: set[str], active: Collection[Path]
) -> None:
    """Write the notes of the run in `folder`, off the window's thread: through its writer when
    it is the one going in `control`, else in its record. `known` is what the record may say: what
    the box said before (else what the record says at the first try, filled here) and each text tried since. Any other one is somebody
    else's, and not replaced."""
    now = _notes_in(folder)
    if not known and now is not None:
        known.add(now)
    if known:  # else nobody could read it yet: what it says then is where we start from
        known.add(text)
    if control is not None:
        try:
            control.set_notes(folder, text)
            return
        except Refused:  # not that run (any more)
            pass
    if now is not None and now not in known:
        raise _Changed(Problem("notes-changed"))
    if is_going(folder, active):
        raise _Waits
    set_notes(folder, text, active=active)


def _unheard(_: Any) -> None:
    """The landing of a write at the quit: nobody is left to tell."""


def _notes_in(folder: Path) -> str | None:
    """The notes a run's record has now; None when it cannot be read."""
    try:
        return str(read_json(folder / RUN_FILE).get("notes") or "")
    except OSError, ValueError, AttributeError:
        return None


def _problem(error: BaseException) -> Problem:
    """Why a write failed; a record that cannot be read or is gone raises ValueError itself."""
    if type(error) is ValueError:
        return Problem("unreadable")
    return problem_of(error, (), "setNotes")


class NotesKeeper:
    """Owns the notes not on the disk yet, by run folder; every note of a run goes through it.
    `keep` holds a text before its write starts and lets it go once that very text is written: a
    refused one stays, and `retry` tries it again. One write at a time for a run, so an older
    text is never the last; it goes through the run control (`control()`, set by the Run bridge)
    when the run is the one going there. It publishes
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
        parent: QObject,
    ) -> None:
        self._writes = writes
        self._active = active
        self._publish = publish
        self._refuse = refuse
        self._kept = kept
        self._written = written
        self.control: Callable[[], Any] = _no_control
        self._held: dict[Path, str] = {}
        self._known: dict[Path, set[str]] = {}  # what each record may say: see `_write`
        self._changed: set[Path] = set()  # refused: it says something else since
        self._refused: set[Path] = set()
        self._flying: set[Path] = set()
        # how each run's last write ended, said by its thread: the text, and why not or None
        self._ended: dict[Path, tuple[str, Exception | None]] = {}
        self._agreed: dict[Path, str] = {}  # texts the person quits without
        # the way out that waits, and whether a run of ours went as it was asked
        self._after: Callable[[], None] | None = None
        self._going = False
        self._quitting: float | None = None  # set: the seconds a write is waited for
        self._deadline = QTimer(parent)
        self._deadline.setSingleShot(True)
        self._deadline.timeout.connect(self._go_on)

    def keep(self, folder: Path, text: str, over: str | None = None) -> None:
        """Hold the notes of the run in `folder` and write them; a run nobody here can write yet
        (another app records it, its record is closing) is written at a later `retry`. `over` is
        what the person typed it over, when that is known."""
        if folder in self._changed:
            self._known[folder] = set()  # the person was told: over what is there now
        elif folder not in self._held:
            self._known[folder] = set() if over is None else {over}
        self._held[folder] = text
        self._refused.discard(folder)
        self._kept(folder, text)
        if self._quitting is None:
            self._write(folder, told=True)
        else:
            self._save([folder], self._quitting)
        self._show()

    def quit(self, seconds: float, later: float) -> None:
        """The app is quitting and no landing is heard any more: every text held is written while
        the caller waits, `seconds` in all; each one said from now on likewise, `later` seconds
        for it. One that did not reach the disk is logged with its run."""
        self._quitting = later
        self._save(list(self._held), max(seconds, LAST_WRITE))
        self._show()

    def _save(self, folders: list[Path], seconds: float) -> None:
        end = time.monotonic() + seconds

        def over(folder: Path, most: float = seconds) -> bool:
            left = max(0.0, min(most, end - time.monotonic()))
            return self._writes.wait(f"setNotes:{folder}", left)

        waiting = list(folders)
        while waiting:  # every write that can start does, before any is waited for
            # never beside a write still out: the older text could land last
            for folder in [at for at in waiting if over(at, 0)]:
                waiting.remove(folder)
                if self._ended.get(folder) != (self._held[folder], None):
                    work = self._job(folder, self._active())
                    key = f"setNotes:{folder}"
                    self._writes.launch(key, work, _unheard, _unheard, busy=[folder])
            if time.monotonic() >= end:
                break
            if waiting:
                over(waiting[0], LOOK)
        for folder in folders:
            over(folder)
            text, error = self._ended.get(folder, (None, None))
            if text == self._held[folder] and error is None:
                self._let_go(folder)
                continue
            why = (
                repr(error) if text == self._held[folder] else "no answer from the disk"
            )
            log.error("The notes of the run %s were not saved: %s", folder, why)

    def _job(self, folder: Path, active: Collection[Path]) -> Callable[[], None]:
        """The work that writes what is held of `folder`, for a thread of its own."""
        text, known = self._held[folder], self._known[folder]
        control, ended = self.control(), self._ended
        ended.pop(folder, None)

        def work() -> None:
            try:
                _write(control, folder, text, known, active)
            except Exception as error:
                ended[folder] = (text, error)
                raise
            ended[folder] = (text, None)

        return work

    def retry(self) -> None:
        """Write what is held and not being written, with nothing said if it fails again."""
        for folder in list(self._held):
            self._write(folder, told=False)

    def drop(self, folders: Collection[Path]) -> None:
        """What is in `folders` (runs, or what holds them) went to the trash, or the notes were
        written by another way."""
        for at in list(self._held):
            if any(at.is_relative_to(folder) for folder in folders):
                self._let_go(at)
        self._show()

    def _let_go(self, folder: Path) -> None:
        self._held.pop(folder, None)
        self._known.pop(folder, None)
        self._refused.discard(folder)
        self._changed.discard(folder)

    def follow(self, moves: Mapping[Path, Path]) -> None:
        """Runs went to new folders."""
        self._held = {moves.get(at, at): text for at, text in self._held.items()}
        self._known = {moves.get(at, at): said for at, said in self._known.items()}
        self._refused = {moves.get(at, at) for at in self._refused}
        self._changed = {moves.get(at, at) for at in self._changed}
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
        if not self._pending(going):
            return False
        if self._after is None:
            self._deadline.start(SETTLE_MS)
        self._after, self._going = change, going
        return True

    def _pending(self, going: bool) -> bool:
        active = () if going else self._active()
        return any(
            at in self._flying or resolved(at) in active for at in self.unsaved(going)
        )

    def _write(self, folder: Path, told: bool) -> None:
        if folder in self._flying:  # its landing writes the newer text
            return
        text, known, active = self._held[folder], self._known[folder], self._active()
        self._flying.add(folder)
        self._writes.launch(
            f"setNotes:{folder}",
            self._job(folder, active),
            lambda _: self._landed(folder, text, known, active, None, told),
            lambda error: self._landed(folder, text, known, active, error, told),
            busy=[folder],
        )

    def _landed(
        self,
        folder: Path,
        text: str,
        known: set[str],
        active: Collection[Path],
        error: BaseException | None,
        told: bool,
    ) -> None:
        self._flying.discard(folder)
        self._changed.discard(folder)
        held = self._held.get(folder)
        again = error is not None and self._known.get(folder) is not known
        # typed since, or the box left again: before anything retries it
        if held is not None and (held != text or again):
            self._write(folder, told=True)
        elif error is None:
            self._let_go(folder)
        elif held is not None and isinstance(error, _Waits):
            if set(active) - set(self._active()):  # a run of ours ended meanwhile
                self._write(folder, told)
            elif told:
                self._refuse("setNotes", Problem("notes-wait", {"name": folder.name}))
        elif held is not None:
            told = told or folder not in self._refused
            self._refused.add(folder)
            if isinstance(error, _Changed):
                self._changed.add(folder)
            if told:
                facts = {"name": folder.name, "reason": words(_problem(error))}
                self._refuse("setNotes", Problem("notes-held", facts))
        if error is None:
            self._written(folder, text)
        self._show()
        if self._after is not None and not self._pending(self._going):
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
