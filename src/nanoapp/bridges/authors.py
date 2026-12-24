"""The authors' plugins: this app's copies of them and the reader that reads each one once.

From here on an author's folder is used only through a copy. The reader calls on its own
threads; everything this object says is said on the window's thread.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from functools import partial
from pathlib import Path
from typing import Any

from nanoapp_core import copies, sources
from nanoapp_core.copies import Copies, Shown
from nanoapp_core.environments import folder_name
from nanoapp_core.problems import Problem
from nanoapp_core.reading import Reader
from nanoapp_core.store import resolved
from PySide6.QtCore import QObject, Qt, Signal

from nanoapp._shipped import shipped_plugins
from nanoapp.bridges.base import progress_map
from nanoapp.bridges.context import AppContext

log = logging.getLogger("nanoapp.authors")


class Authors(QObject):
    """`state(home)` is the reader's (`reading`, `preparing`, `mistake` or `ready`),
    `progress(home)` how its environment is being made (`progress_map`, or {}). `changed(home)`
    says one of them, or what is shown of the plugin, is different ("" when the list of folders
    changed). With no `context.author_root` there are no authors' plugins to read.
    """

    changed = Signal(str)
    _heard = Signal(str, object)  # from the reader's threads: (home, progress or None)

    def __init__(self, context: AppContext, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._root = context.author_root
        self.reader: Reader | None = None
        self._copies: Copies | None = None
        self._starter: threading.Thread | None = None
        self._unusable = ""  # why no copy can be made
        self._progress: dict[str, dict] = {}
        self._heard.connect(self._hear, Qt.ConnectionType.QueuedConnection)
        if self._root is None:
            return
        settings, checkout = context.folders.settings, context.app_root
        shipped = shipped_plugins()
        # made before any bridge looks, so that a plugin created later is found (R7)
        try:
            (settings / "plugins").mkdir(parents=True, exist_ok=True)
        except OSError as error:
            log.error("The plugins folder cannot be made: %s", error)
        # plain values only: asked from jobs' threads too
        self._homes = partial(
            sources.authors, settings, shipped=shipped, checkout=checkout
        )
        homes = self._homes
        copies.only_copies(lambda home: homes(only=home) != [])

    def start(self) -> None:
        """Make this app's copies, tidy what earlier apps left and read every plugin."""
        if self._root is None or self.reader is not None:
            return
        try:
            self._copies = Copies(self._root)
        except OSError as error:  # no copy, so nothing of an author's can start
            log.error("No copies of the authors' plugins: %s", error)
            self._unusable = str(error)
            self._say_unusable()
            return
        self.reader = Reader(
            self._copies,
            self._homes,
            lambda home: self._heard.emit(str(home), None),
            progress=lambda home, event: self._heard.emit(
                str(home), progress_map(event)
            ),
        )
        # deleting old environments may take long: not on the window's thread
        self._starter = threading.Thread(
            target=self._begin,
            args=(self._copies, self.reader, self._homes),
            name="tidy",
        )
        self._starter.start()

    def _say_unusable(self) -> None:
        for home in self._homes():
            facts = {"plugin": folder_name(home), "cause": "not-written"}
            problem = Problem("environment", {**facts, "detail": self._unusable})
            copies.show(home, Shown(None, problem))

    @staticmethod
    def _begin(made: Copies, reader: Reader, homes: Any) -> None:
        try:
            made.tidy(homes(), reader.start)
        except OSError as error:
            log.warning("Old copies were not all removed: %s", error)
        finally:  # whatever tidying met, the plugins are read
            reader.start()

    def _hear(self, home: str, progress: dict | None) -> None:
        if self.reader is None:
            return
        if progress is not None:
            self._progress[home] = progress
        elif self.reader.state(Path(home)) != "preparing":
            self._progress.pop(home, None)
        self.changed.emit(home)

    def state(self, home: str) -> str:
        if self.reader is not None:
            return self.reader.state(Path(home))
        found = copies.shown(Path(home))
        return "mistake" if found and found.problem else "ready"

    def homes(self) -> list[Path]:
        return [] if self._root is None else self._homes()

    def pending(self, home: Path) -> str:
        """`Reader.pending`; "" when nothing will read."""
        reader = self.reader
        return reader.pending(home) if reader is not None else ""

    def wait(self, stop: threading.Event, until: Callable[[], bool]) -> None:
        """`Reader.wait`. Never on the window's thread."""
        reader = self.reader
        if reader is not None:
            reader.wait(stop, until)

    def progress(self, home: str) -> dict:
        return self._progress.get(str(resolved(Path(home))), {})

    def read(self, home: str) -> None:
        """Read `home`, unless it is loaded ("Prepare again")."""
        if self.reader is not None:
            self.reader.read(Path(home))
        else:  # the copies could not be made at start: try once more
            self.start()
            self.changed.emit(home)

    def forget(self, home: str) -> None:
        """Remove or Forget: the one way a loaded plugin goes before the app does."""
        if self.reader is not None:
            self.reader.forget(Path(home))
        else:
            copies.forget(Path(home))

    def look(self) -> None:
        """The list of plugins changed: read the folders never read, and tell the pages.
        One that failed is read again by `read` alone."""
        if self.reader is not None:
            for home in self._homes():
                if self.reader.state(home) == "reading":
                    self.reader.read(home)
        elif self._root is not None:
            self._say_unusable()
        self.changed.emit("")

    def shutdown(self) -> None:
        """End every reading, then delete the copies. Call after the last worker ended."""
        if self._root is None:
            return
        if self._starter is not None:
            self._starter.join()
        if self.reader is not None:
            self.reader.close()
            self.reader = None
        if self._copies is not None:
            try:
                self._copies.close()
            except OSError as error:
                log.error("The copies were not removed: %s", error)
            self._copies = None
        for home in self._homes():  # what is shown is process-wide
            copies.forget(home)
        copies.only_copies(None)
        self._root = None
