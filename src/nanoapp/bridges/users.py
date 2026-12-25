"""The users bridge: the users of the data folder, creating them and moving them to the trash."""

from __future__ import annotations

import re
import unicodedata
from pathlib import Path

from nanoapp_core.record import recording_in
from nanoapp_core.datafolder import RunStats
from PySide6.QtCore import QObject, Signal

from nanoapp.bridges import trash
from nanoapp.bridges.base import Bridge, action, refuse, state
from nanoapp.bridges.context import AppContext
from nanoapp.bridges.shell import Shell

_WORDS = re.compile(r"[\s\-_]+")


def initials(name: str) -> str:
    """One or two upper-case letters: the first of the first and of the last word of ``name``.

    Words are split on spaces, hyphens and underscores; a name with no letter gives its first
    character, and an empty one ``?``.
    """
    name = unicodedata.normalize("NFC", name)
    letters = []
    for word in _WORDS.split(name.strip()):
        found = next((char for char in word if char.isalpha()), "")
        if found:
            letters.append(found.upper() if len(found.upper()) == 1 else found)
    if not letters:
        return name.strip()[:1] or "?"
    return letters[0] if len(letters) == 1 else letters[0] + letters[-1]


def inside(folder: Path, data_folder: Path) -> bool:
    """Whether ``folder``, once its links are resolved, is inside the resolved data folder."""
    try:
        return folder.resolve().is_relative_to(data_folder.resolve())
    except OSError, RuntimeError:  # a loop of links, say
        return False


def show_folder(folder: Path, data_folder: Path) -> bool | None:
    """Show ``folder`` through `Settings`'s replaceable `open_folder` (looked up at call time).

    None, with nothing shown, when ``folder`` resolves outside ``data_folder`` (a link to elsewhere).
    """
    from nanoapp.bridges import settings  # settings imports this module

    if not inside(folder, data_folder):
        return None
    return settings.open_folder(folder)


class Users(Bridge):
    """One dict per user: ``folder``, ``name``, ``initials``, ``runs``, ``lastRun``,
    ``language``, ``last``."""

    trashed = Signal(str)  # the folder of a user that went to the trash

    users = state("QVariantList", [])

    def __init__(
        self, context: AppContext, shell: Shell, parent: QObject | None = None
    ) -> None:
        super().__init__(context, parent)
        self._shell = shell
        self.refresh()
        shell.userChanged.connect(self.refresh)

    @action("refresh")
    def refresh(self) -> None:
        """Read the data folder again."""
        data_folder = self._context.data_folder
        stats = data_folder.user_stats()
        last = self._context.settings.last_user
        rows = []
        for user in data_folder.users():
            found = stats.get(user.folder.name, RunStats(0, None))
            rows.append(
                {
                    "folder": user.folder.name,
                    "name": user.settings.name,
                    "initials": initials(user.settings.name),
                    "runs": found.count,
                    "lastRun": found.last_started or "",
                    "language": user.settings.language,
                    "last": user.folder.name == last,
                }
            )
        rows.sort(key=lambda row: (not row["last"], row["name"].casefold()))
        self.users = rows
        self._shell.settingsProblemChanged.emit()  # listing may set a damaged file aside

    @action("create", str, result=str, nothing="")
    def create(self, name: str) -> str:
        """Make a user named ``name``; returns the new folder's name, ``""`` when it fails."""
        name = name.strip()
        if not name:
            refuse("empty-name")
        if not any(char.isalnum() for char in name):
            refuse("invalid-value", value=name)
        data_folder = self._context.data_folder
        there = data_folder.users()
        taken = {user.folder.name.casefold() for user in there}
        taken |= {user.settings.name.casefold() for user in there}
        if name.casefold() in taken:
            refuse("exists", name=name)
        # A folder made and left without a settings if the write fails is a valid user (M3):
        # a folder without a settings is one with the folder's name, and it can be trashed.
        language = self._context.settings.last_language
        try:
            user = data_folder.create_user(name, language)
        finally:
            self.refresh()
        return user.folder.name

    @action("openFolder", str, result=bool, nothing=False)
    def openFolder(self, folder: str) -> bool:
        """Show the folder of user ``folder`` in the file manager; ``not-found`` when absent."""
        try:
            user = self._context.data_folder.user(folder)
        except LookupError:
            refuse("not-found", what="folder", name=folder)
        shown = show_folder(user.folder, self._context.data_folder.path)
        if shown is None:
            refuse("not-found", what="folder", name=folder)
        if not shown:
            refuse("cannot-open", path=str(user.folder))
        return True

    @action("runCount", str, result=int, nothing=0)
    def runCount(self, folder: str) -> int:
        """The runs a user holds; 0 and ``not-found`` when there is no such user."""
        data_folder = self._context.data_folder
        try:
            user = data_folder.user(folder)
        except LookupError:
            refuse("not-found", what="folder", name=folder)
        return data_folder.stats(user.folder).count

    @action("remove", str, int, result=bool, nothing=False)
    def remove(self, folder: str, expectedRuns: int) -> bool:
        """Move a user's folder to the trash, if it still holds ``expectedRuns`` runs."""
        data_folder = self._context.data_folder
        try:
            user = data_folder.user(folder)
        except LookupError:
            refuse("not-found", what="folder", name=folder)
        present = data_folder.stats(user.folder).count
        if present != expectedRuns:
            refuse("count-changed", count=present)
        if self._shell.user == folder and self._shell.gated(
            lambda: self.remove(folder, expectedRuns)
        ):
            return True  # the open instruments close first
        if recording_in(user.folder):
            refuse("in-run")  # another app is writing one of them
        moved, why = trash.move_to_trash(user.folder)
        if not moved:
            refuse("no-trash", reason=why)
        self.trashed.emit(str(user.folder))
        if self._shell.user == folder:
            self._shell.leaveUser()
        if self._context.settings.last_user == folder:
            self._context.write_setting("app", "last_user", None)
        self.refresh()
        return True
