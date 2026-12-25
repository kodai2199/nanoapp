"""The projects bridge: the projects of the chosen user, creating them and moving them to the trash."""

from __future__ import annotations

from pathlib import Path

from nanoapp_core.record import recording_in
from nanoapp_core import tidy
from nanoapp_core.datafolder import RunStats, User, is_run
from nanoapp_core.names import folder_name
from PySide6.QtCore import QObject, Signal

from nanoapp.bridges import trash
from nanoapp.bridges.base import Bridge, action, refuse, state
from nanoapp.bridges.context import AnyFolder, AppContext
from nanoapp.bridges.shell import Shell
from nanoapp.bridges.users import show_folder

# `tidy.Refused` codes as the codes of `failed`; any other is ``invalid``.
_REFUSED = {
    "not-a-project": "not-found",
    "invalid-name": "invalid-value",
    "name-taken": "exists",
    "project-open": "project-open",
    "in-run": "project-in-run",
    "os": "os-error",
}


def _facts(code: str, path: str, name: str, said: str) -> dict[str, str]:
    """What the catalog says of a refusal of `tidy`, by its code in `_REFUSED`."""
    if code == "not-found":
        return {"what": "folder", "name": path}
    if code == "invalid-value":
        return {"value": name}
    if code == "exists":
        return {"name": name}
    if code == "os-error":
        return {"reason": said}
    return {}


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

    projects = state("QVariantList", [])
    renamed = Signal(str, str)  # old path, new path
    trashed = Signal(str)  # the folder of a project that went to the trash
    done = Signal(str, str)  # action ("rename"), detail ("old\tnew")

    def __init__(
        self, context: AppContext, shell: Shell, parent: QObject | None = None
    ) -> None:
        super().__init__(context, parent)
        self._shell = shell
        self.refresh()
        shell.userChanged.connect(self.refresh)
        shell.lastProjectChanged.connect(self._mark_last)

    @action("refresh")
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
        self.projects = rows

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
        for row in self.projects:
            row["last"] = row["path"] == last

    @action("openFolder", str, result=bool, nothing=False)
    def openFolder(self, path: str) -> bool:
        """Show the folder of project ``path`` of the user in the file manager."""
        folder = self._folder(path)
        if folder is None:
            refuse("not-found", what="folder", name=path)
        shown = show_folder(folder, self._context.data_folder.path)
        if shown is None:
            refuse("not-found", what="folder", name=path)
        if not shown:
            refuse("cannot-open", path=str(folder))
        return True

    @action("create", str, result=str, nothing="")
    def create(self, name: str) -> str:
        """Make the project ``name`` in the chosen user's folder; returns its path.

        ``name`` is one folder name: a ``/`` or a backslash in it is refused (``separator``). ``""`` on
        any refusal.
        """
        user = self._shell.current_user()
        if user is None or not user.folder.is_dir():
            if user is None:
                refuse("not-found", what="thing")
            refuse("not-found", what="folder", name=user.folder.name)
        name = name.strip()
        if not name:
            refuse("empty-name")
        if "/" in name or "\\" in name:  # one folder name, never renamed
            refuse("separator")
        if not any(char.isalnum() for char in name):
            refuse("invalid-value", value=name)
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
            refuse("exists", name=shown)
        try:
            made = self._context.data_folder.project_folder(user, "/".join(resolved))
        except ValueError:
            refuse("invalid-value", value=shown)
        self.refresh()
        return made.relative_to(user.folder).as_posix()

    @action("rename", str, str, result=str, nothing="")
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
            refuse("not-found", what="folder", name=path)
        name = newName.strip()
        if not name:
            refuse("empty-name")
        if "/" in name or "\\" in name:
            refuse("separator")
        if not any(char.isalnum() for char in name):
            refuse("invalid-value", value=name)
        chosen = self._shell.project
        if chosen == path or chosen.startswith(f"{path}/"):
            refuse("project-open")
        active = self._context.active_runs()
        if isinstance(active, AnyFolder):
            refuse("project-in-run")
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
            refuse(code, **_facts(code, path, name, str(refused)))
        new = target.relative_to(user.folder).as_posix()
        if new == path:  # names, not Paths: those are blind to case on Windows
            return path
        self._shell.adopt_user(adopted, (path, new))
        self.refresh()
        self.renamed.emit(path, new)
        self.done.emit("rename", f"{path}\t{new}")
        return new

    @action("runCount", str, result=int, nothing=0)
    def runCount(self, path: str) -> int:
        """The runs in a project and below it; 0 and ``not-found`` when there is no such project."""
        folder = self._folder(path)
        if folder is None:
            refuse("not-found", what="folder", name=path)
        return self._context.data_folder.stats(folder).count

    @action("remove", str, int, result=bool, nothing=False)
    def remove(self, path: str, expectedRuns: int) -> bool:
        """Move a project and the projects below it to the trash, if it holds ``expectedRuns`` runs."""
        folder = self._folder(path)
        if folder is None:
            refuse("not-found", what="folder", name=path)
        present = self._context.data_folder.stats(folder).count
        if present != expectedRuns:
            refuse("count-changed", count=present)
        chosen = self._shell.project
        if (chosen == path or chosen.startswith(f"{path}/")) and self._shell.gated(
            lambda: self.remove(path, expectedRuns)
        ):
            return True  # the open instruments close first
        if recording_in(folder):
            refuse("in-run")  # another app is writing one of them
        moved, why = trash.move_to_trash(folder)
        if not moved:
            refuse("no-trash", reason=why)
        self.trashed.emit(str(folder))
        if chosen == path or chosen.startswith(f"{path}/"):
            self._shell.leaveProject()
        self.refresh()
        return True
