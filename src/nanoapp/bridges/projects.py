"""The projects bridge: the projects of the chosen user, creating them and moving them to the trash."""

from __future__ import annotations

from pathlib import Path

from nanoapp_core import tidy
from nanoapp_core.names import folder_name
from nanoapp_core.datafolder import RunStats, User, is_run
from PySide6.QtCore import Property, QObject, Signal, Slot

from nanoapp.bridges import trash
from nanoapp.bridges.base import Bridge, guarded
from nanoapp.bridges.context import AnyFolder, AppContext
from nanoapp.bridges.shell import Shell
from nanoapp.bridges.users import show_folder


# `tidy.Refused` codes as the codes of `failed`; any other is ``invalid``.
_REFUSED = {
    "not-a-project": "not-found",
    "invalid-name": "invalid",
    "name-taken": "exists",
    "project-open": "project-open",
    "in-run": "in-run",
    "os": "os-error",
}


def _match(parent: Path, part: str) -> str | None:
    """The name of the project in ``parent`` that ``part`` would become, ignoring case; or None."""
    wanted = folder_name(part).casefold()
    try:
        entries = list(parent.iterdir())
    except OSError:
        return None
    for entry in entries:
        if entry.name.casefold() == wanted and entry.is_dir() and not is_run(entry):
            return entry.name
    return None


class Projects(Bridge):
    """One dict per project: ``path``, ``name``, ``runs``, ``lastRun``, ``last``.

    ``last`` is for drawing a tag on the user's last project, not for selecting it: the window
    selects with `Shell.lastProject` and `Shell.startState`.
    """

    projectsChanged = Signal()
    renamed = Signal(str, str)  # old path, new path
    done = Signal(str, str)  # action ("rename"), detail ("old\tnew")

    def __init__(
        self, context: AppContext, shell: Shell, parent: QObject | None = None
    ) -> None:
        super().__init__(context, parent)
        self._shell = shell
        self._projects: list[dict] = []
        self.refresh()
        shell.userChanged.connect(self.refresh)
        shell.lastProjectChanged.connect(self._mark_last)

    def _get_projects(self) -> list:
        return self._projects

    projects = Property("QVariantList", _get_projects, notify=projectsChanged)

    @Slot()
    @guarded()
    def refresh(self) -> None:
        """Read the chosen user's folder again."""
        user = self._shell.current_user()
        rows: list[dict] = []
        last = self._shell.lastProject
        if user is not None:
            data_folder = self._context.data_folder
            stats = data_folder.project_stats(user)
            for path in data_folder.projects(user):
                found = stats.get(path, RunStats(0, None))
                name = path.rpartition("/")[2]
                rows.append(
                    {
                        "path": path,
                        "name": name,
                        "runs": found.count,
                        "lastRun": found.last_started or "",
                        "last": path == last,
                    }
                )
        # Last used first, then the newest run, then by path (stable sorts, last key first).
        rows.sort(key=lambda row: row["path"].casefold())
        rows.sort(key=lambda row: row["lastRun"], reverse=True)
        rows.sort(key=lambda row: not row["last"])
        self._projects = rows
        self.projectsChanged.emit()

    def _folder(self, path: str) -> Path | None:
        """The folder of an existing project of the chosen user, else None."""
        user = self._shell.current_user()
        if user is None or path not in self._context.data_folder.projects(user):
            return None
        return user.folder / path

    def _mark_last(self) -> None:
        """The user's last project changed: move the ``last`` flag, without reading the folder.

        No ``projectsChanged``: the projects screen rebuilds its model on it and loses the selection,
        and this fires on every choice of a project. The flag is live in `projects` all the same.
        """
        last = self._shell.lastProject
        for row in self._projects:
            row["last"] = row["path"] == last

    @Slot(str, result=bool)
    @guarded(False)
    def openFolder(self, path: str) -> bool:
        """Show the folder of project ``path`` of the user in the file manager."""
        folder = self._folder(path)
        if folder is None:
            self._fail("not-found", path)
            return False
        shown = show_folder(folder, self._context.data_folder.path)
        if shown is None:
            self._fail("not-found", path)
            return False
        if not shown:
            self._fail("os-error", str(folder))
            return False
        return True

    @Slot(str, result=str)
    @guarded("")
    def create(self, name: str) -> str:
        """Make the project ``name`` in the chosen user's folder; returns its path.

        ``name`` is one folder name: a ``/`` or a backslash in it is refused (``separator``). ``""`` on
        any refusal.
        """
        user = self._shell.current_user()
        if user is None or not user.folder.is_dir():
            self._fail("not-found", "" if user is None else user.folder.name)
            return ""
        name = name.strip()
        if not name:
            self._fail("empty-name")
            return ""
        if "/" in name or "\\" in name:  # one folder name, never renamed
            self._fail("separator", name)
            return ""
        if not any(char.isalnum() for char in name):
            self._fail("invalid", name)
            return ""
        return self._make(user, name, [folder_name(name)])

    def _make(self, user: User, shown: str, parts: list[str]) -> str:
        """Make the project of ``parts`` and the projects above it; ``shown`` names it in a failure."""
        # A part that matches a project already there, ignoring case, uses its spelling.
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
            made = self._context.data_folder.project_folder(user, "/".join(resolved))
        except ValueError:
            self._fail("invalid", shown)
            return ""
        except OSError as error:
            self._os_failed(error)
            return ""
        self.refresh()
        return made.relative_to(user.folder).as_posix()

    @Slot(str, str, result=str)
    @guarded("")
    def rename(self, path: str, newName: str) -> str:
        """Rename project ``path`` of the chosen user to ``newName``; returns the new path.

        ``""`` on a refusal, with ``not-found``, ``empty-name``, ``separator``, ``invalid``, ``exists``,
        ``project-open`` (it, or a project in it, is the open one), ``in-run`` or ``os-error``. The
        same name returns ``path`` and changes nothing. Every run's record and the user's last
        project follow; `renamed` and `done` tell the others.
        """
        user = self._shell.current_user()
        folder = self._folder(path)
        if user is None or folder is None:
            self._fail("not-found", path)
            return ""
        name = newName.strip()
        if not name:
            self._fail("empty-name")
            return ""
        if "/" in name or "\\" in name:
            self._fail("separator", name)
            return ""
        if not any(char.isalnum() for char in name):
            self._fail("invalid", name)
            return ""
        chosen = self._shell.project
        if chosen == path or chosen.startswith(f"{path}/"):
            self._fail("project-open", path)
            return ""
        active = self._context.active_runs()
        if isinstance(active, AnyFolder):
            self._fail("in-run", path)
            return ""
        try:
            adopted, target = tidy.rename_project(
                self._context.data_folder,
                user,
                path,
                name,
                open_project=user.folder / chosen if chosen else None,
                active=[Path(one) for one in active],
            )
        except tidy.Refused as refused:
            code = _REFUSED.get(refused.code, "invalid")
            self._fail(code, str(refused) if code == "os-error" else name)
            return ""
        new = target.relative_to(user.folder).as_posix()
        if new == path:  # names, not Paths: those are blind to case on Windows
            return path
        self._shell.adopt_user(adopted, (path, new))
        self.refresh()
        self.renamed.emit(path, new)
        self.done.emit("rename", f"{path}\t{new}")
        return new

    @Slot(str, result=int)
    @guarded(0)
    def runCount(self, path: str) -> int:
        """The runs in a project and below it; 0 and ``not-found`` when there is no such project."""
        folder = self._folder(path)
        if folder is None:
            self._fail("not-found", path)
            return 0
        return self._context.data_folder.stats(folder).count

    @Slot(str, int, result=bool)
    @guarded(False)
    def remove(self, path: str, expectedRuns: int) -> bool:
        """Move a project and the projects below it to the trash, if it holds ``expectedRuns`` runs."""
        folder = self._folder(path)
        if folder is None:
            self._fail("not-found", path)
            return False
        present = self._context.data_folder.stats(folder).count
        if present != expectedRuns:
            self._fail("count-changed", str(present))
            return False
        chosen = self._shell.project
        if (chosen == path or chosen.startswith(f"{path}/")) and self._shell.gated(
            lambda: self.remove(path, expectedRuns)
        ):
            return True  # the open bench closes first
        try:
            moved, why = trash.move_to_trash(folder)
        except OSError as error:
            self._os_failed(error)
            return False
        if not moved:
            self._fail("no-trash", why)
            return False
        if chosen == path or chosen.startswith(f"{path}/"):
            self._shell.leaveProject()
        self.refresh()
        return True
