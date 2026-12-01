"""The users bridge: the users of the data folder, creating them and moving them to the trash."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import replace
from pathlib import Path

from nanoapp_core.datafolder import RunStats
from PySide6.QtCore import Property, QObject, Signal, Slot

from nanoapp.bridges import trash
from nanoapp.bridges.base import Bridge, guarded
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

    usersChanged = Signal()

    def __init__(
        self, context: AppContext, shell: Shell, parent: QObject | None = None
    ) -> None:
        super().__init__(context, parent)
        self._shell = shell
        self._users: list[dict] = []
        self.refresh()
        shell.userChanged.connect(self.refresh)

    def _get_users(self) -> list:
        return self._users

    users = Property("QVariantList", _get_users, notify=usersChanged)

    @Slot()
    @guarded()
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
        self._users = rows
        self.usersChanged.emit()

    @Slot(str, result=str)
    @guarded("")
    def create(self, name: str) -> str:
        """Make a user named ``name``; returns the new folder's name, ``""`` when it fails."""
        name = name.strip()
        if not name:
            self._fail("empty-name")
            return ""
        if not any(char.isalnum() for char in name):
            self._fail("invalid", name)
            return ""
        data_folder = self._context.data_folder
        there = data_folder.users()
        taken = {user.folder.name.casefold() for user in there}
        taken |= {user.settings.name.casefold() for user in there}
        if name.casefold() in taken:
            self._fail("exists", name)
            return ""
        # A folder made and left without a settings if the write fails is a valid user (M3):
        # a folder without a settings is one with the folder's name, and it can be trashed.
        language = self._context.settings.language or "en"
        try:
            user = data_folder.create_user(name)
            if language != "en":
                data_folder.save_settings(
                    user, replace(user.settings, language=language)
                )
        except OSError as error:
            self._os_failed(error)
            self.refresh()
            return ""
        self.refresh()
        return user.folder.name

    @Slot(str, result=bool)
    @guarded(False)
    def openFolder(self, folder: str) -> bool:
        """Show the folder of user ``folder`` in the file manager; ``not-found`` when absent."""
        try:
            user = self._context.data_folder.user(folder)
        except LookupError:
            self._fail("not-found", folder)
            return False
        shown = show_folder(user.folder, self._context.data_folder.path)
        if shown is None:
            self._fail("not-found", folder)
            return False
        if not shown:
            self._fail("os-error", str(user.folder))
            return False
        return True

    @Slot(str, result=int)
    @guarded(0)
    def runCount(self, folder: str) -> int:
        """The runs a user holds; 0 and ``not-found`` when there is no such user."""
        data_folder = self._context.data_folder
        try:
            user = data_folder.user(folder)
        except LookupError:
            self._fail("not-found", folder)
            return 0
        return data_folder.stats(user.folder).count

    @Slot(str, int, result=bool)
    @guarded(False)
    def remove(self, folder: str, expectedRuns: int) -> bool:
        """Move a user's folder to the trash, if it still holds ``expectedRuns`` runs."""
        data_folder = self._context.data_folder
        try:
            user = data_folder.user(folder)
        except LookupError:
            self._fail("not-found", folder)
            return False
        present = data_folder.stats(user.folder).count
        if present != expectedRuns:
            self._fail("count-changed", str(present))
            return False
        if self._shell.user == folder and self._shell.gated(
            lambda: self.remove(folder, expectedRuns)
        ):
            return True  # the open bench closes first
        try:
            moved, why = trash.move_to_trash(user.folder)
        except OSError as error:
            self._os_failed(error)
            return False
        if not moved:
            self._fail("no-trash", why)
            return False
        if self._shell.user == folder:
            self._shell.leaveUser()
        if self._context.settings.last_user == folder:
            self._context.settings.last_user = None
            self._context.save()
        self.refresh()
        return True
