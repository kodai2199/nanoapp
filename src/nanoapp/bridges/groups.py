"""The groups bridge: the groups of the chosen user, creating them and moving them to the trash."""

from __future__ import annotations

from collections import Counter
from pathlib import Path, PurePosixPath, PureWindowsPath

from nanoapp_core.names import folder_name
from nanoapp_core.workspace import RunStats, User, is_run
from PySide6.QtCore import Property, QObject, Signal, Slot

from nanoapp.bridges import trash
from nanoapp.bridges.base import Bridge, guarded
from nanoapp.bridges.context import AppContext
from nanoapp.bridges.shell import Shell
from nanoapp.bridges.users import show_folder


def _parts(path: str) -> list[str] | None:
    """The parts of a group path, or None when it is empty, absolute or has a ``.``/``..`` part."""
    parts = path.replace("\\", "/").split("/")
    if (
        PurePosixPath(path).is_absolute()
        or PureWindowsPath(path).is_absolute()
        or PureWindowsPath(path).drive
        or any(part in ("", ".", "..") for part in parts)
    ):
        return None
    return parts


def _match(parent: Path, part: str) -> str | None:
    """The name of the group in ``parent`` that ``part`` would become, ignoring case; or None."""
    wanted = folder_name(part).casefold()
    try:
        entries = list(parent.iterdir())
    except OSError:
        return None
    for entry in entries:
        if entry.name.casefold() == wanted and entry.is_dir() and not is_run(entry):
            return entry.name
    return None


class Groups(Bridge):
    """One dict per group: ``path``, ``name``, ``parent``, ``depth``, ``runs``, ``lastRun``, ``last``,
    ``children``.

    ``last`` is for drawing a tag on the user's last group, not for selecting it: the window
    selects with `Shell.lastGroup` and `Shell.startState`.
    """

    groupsChanged = Signal()

    def __init__(
        self, context: AppContext, shell: Shell, parent: QObject | None = None
    ) -> None:
        super().__init__(context, parent)
        self._shell = shell
        self._groups: list[dict] = []
        self.refresh()
        shell.userChanged.connect(self.refresh)
        shell.lastGroupChanged.connect(self._mark_last)

    def _get_groups(self) -> list:
        return self._groups

    groups = Property("QVariantList", _get_groups, notify=groupsChanged)

    @Slot()
    @guarded()
    def refresh(self) -> None:
        """Read the chosen user's folder again."""
        user = self._shell.current_user()
        rows: list[dict] = []
        last = self._shell.lastGroup
        if user is not None:
            workspace = self._context.workspace
            stats = workspace.group_stats(user)
            for path in workspace.groups(user):
                found = stats.get(path, RunStats(0, None))
                head, _, name = path.rpartition("/")
                rows.append(
                    {
                        "path": path,
                        "name": name,
                        "parent": head,
                        "depth": path.count("/"),
                        "runs": found.count,
                        "lastRun": found.last_started or "",
                        "last": path == last,
                        "children": 0,
                    }
                )
            below = Counter(row["parent"] for row in rows)
            for row in rows:
                row["children"] = below[row["path"]]
        # Last used first, then the newest run, then by path (stable sorts, last key first).
        rows.sort(key=lambda row: row["path"].casefold())
        rows.sort(key=lambda row: row["lastRun"], reverse=True)
        rows.sort(key=lambda row: not row["last"])
        self._groups = rows
        self.groupsChanged.emit()

    def _folder(self, path: str) -> Path | None:
        """The folder of an existing group of the chosen user, else None."""
        user = self._shell.current_user()
        if user is None or path not in self._context.workspace.groups(user):
            return None
        return user.folder / path

    def _mark_last(self) -> None:
        """The user's last group changed: move the ``last`` flag, without reading the folder.

        No ``groupsChanged``: the groups screen rebuilds its model on it and loses the selection,
        and this fires on every choice of a group. The flag is live in `groups` all the same.
        """
        last = self._shell.lastGroup
        for row in self._groups:
            row["last"] = row["path"] == last

    @Slot(str, result=bool)
    @guarded(False)
    def openFolder(self, path: str) -> bool:
        """Show the folder of group ``path`` of the user in the file manager."""
        folder = self._folder(path)
        if folder is None:
            self._fail("not-found", path)
            return False
        shown = show_folder(folder, self._context.data_folder)
        if shown is None:
            self._fail("not-found", path)
            return False
        if not shown:
            self._fail("os-error", str(folder))
            return False
        return True

    @Slot(str, result=str)
    @guarded("")
    def create(self, path: str) -> str:
        """Make a group and the groups above it; returns its path, ``""`` when it fails."""
        user = self._shell.current_user()
        if user is None:
            self._fail("not-found")
            return ""
        if not user.folder.is_dir():  # gone outside the app: never made again
            self._fail("not-found", user.folder.name)
            return ""
        path = path.strip()
        if not path:
            self._fail("empty-name")
            return ""
        parts = _parts(path)
        if parts is None or not any(char.isalnum() for char in path):
            self._fail("invalid", path)
            return ""
        return self._make(user, path, parts)

    @Slot(str, str, result=str)
    @guarded("")
    def createIn(self, parent: str, name: str) -> str:
        """Make the group ``name`` inside ``parent`` (``""``: top level); returns its path.

        ``name`` is one folder name: a ``/`` in it is made safe, never a level. ``""`` and
        ``not-found`` when ``parent`` is not one of the user's groups.
        """
        user = self._shell.current_user()
        if user is None or not user.folder.is_dir():
            self._fail("not-found", "" if user is None else user.folder.name)
            return ""
        name = name.strip()
        if not name:
            self._fail("empty-name")
            return ""
        if not any(char.isalnum() for char in name):
            self._fail("invalid", name)
            return ""
        if parent and parent not in self._context.workspace.groups(user):
            self._fail("not-found", parent)
            return ""
        part = folder_name(name)
        path = f"{parent}/{part}" if parent else part
        return self._make(user, name, path.split("/"))

    def _make(self, user: User, shown: str, parts: list[str]) -> str:
        """Make the group of ``parts`` and the groups above it; ``shown`` names it in a failure."""
        # A part that matches a group already there, ignoring case, uses its spelling.
        resolved: list[str] = []
        folder: Path | None = user.folder
        for part in parts:
            found = None if folder is None else _match(folder, part)
            resolved.append(part if found is None else found)
            folder = None if found is None or folder is None else folder / found
        if folder is not None:
            self._fail("exists", shown)
            return ""
        try:
            made = self._context.workspace.group_folder(user, "/".join(resolved))
        except ValueError:
            self._fail("invalid", shown)
            return ""
        except OSError as error:
            self._os_failed(error)
            return ""
        self.refresh()
        return made.relative_to(user.folder).as_posix()

    @Slot(str, result=int)
    @guarded(0)
    def runCount(self, path: str) -> int:
        """The runs in a group and below it; 0 and ``not-found`` when there is no such group."""
        folder = self._folder(path)
        if folder is None:
            self._fail("not-found", path)
            return 0
        return self._context.workspace.stats(folder).count

    @Slot(str, int, result=bool)
    @guarded(False)
    def remove(self, path: str, expectedRuns: int) -> bool:
        """Move a group and the groups below it to the trash, if it holds ``expectedRuns`` runs."""
        folder = self._folder(path)
        if folder is None:
            self._fail("not-found", path)
            return False
        present = self._context.workspace.stats(folder).count
        if present != expectedRuns:
            self._fail("count-changed", str(present))
            return False
        try:
            moved, why = trash.move_to_trash(folder)
        except OSError as error:
            self._os_failed(error)
            return False
        if not moved:
            self._fail("no-trash", why)
            return False
        chosen = self._shell.group
        if chosen == path or chosen.startswith(f"{path}/"):
            self._shell.leaveGroup()
        self.refresh()
        return True
