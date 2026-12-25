"""Tidying runs: a run's details, moving runs between projects, trashing several."""

from __future__ import annotations

from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from nanoapp_core import tidy
from nanoapp_core.problems import Problem
from nanoapp_core.names import folder_name

from nanoapp.bridges._text import analysis_name
from nanoapp.bridges.base import one_line
from nanoapp.bridges.context import AnyFolder, AppContext
from nanoapp.bridges.runs.common import _nothing
from nanoapp_core.record import is_going
from nanoapp.bridges.runs.opened import OpenedRun
from nanoapp.bridges.runs.rowlist import RunList
from nanoapp.bridges.runs.writes import Writes
from nanoapp.bridges.runs.writing import _trash_all
from nanoapp.bridges.shell import Shell


def _problem_of(action: str, error: tidy.Refused) -> Problem:
    """What a refusal of the core's change (`tidy.Refused.code`) says in the catalog."""
    code = error.code
    if code == "not-a-run":
        return Problem("not-found", {"what": "thing"})
    if code == "unreadable":
        return Problem("unreadable", {"reason": one_line(error)})
    if code == "invalid-name":
        if action == "edit":
            return Problem("bad-details")
        return Problem("invalid-value", {"value": one_line(error)})
    if code == "name-taken":
        return Problem("exists", {"name": error.path.name if error.path else ""})
    if code == "os":
        return Problem("os-error", {"reason": one_line(error)})
    return Problem(code)  # in-run, project-open, not-a-project, same-project


@dataclass(frozen=True)
class Desk:
    """What tidying asks of the bridge it serves."""

    run_folder: Callable[[str], Path | None]  # the run a text names, or None
    refuse: Callable[[str, Problem], None]  # action, what it refused
    done: Callable[[str, str], None]  # action, detail
    follow_rows: Callable[
        ..., None
    ]  # (moves, **fields): rows, choice, opened run follow
    drop_rows: Callable[[Collection[Path]], None]
    reload: Callable[[], None]
    clear_opened: Callable[[], None]
    trashed: Callable[[Collection[Path]], None]  # these went to the trash
    in_project_scope: Callable[[], bool]  # whether the list holds the open project only


class Tidy:
    """The slots that change run folders. It owns nothing but the rules: what is refused, in
    which order, and what a change leaves to follow. It reads the list and the opened run
    and changes them only through `desk`."""

    def __init__(
        self,
        desk: Desk,
        context: AppContext,
        shell: Shell,
        runs: RunList,
        opened: OpenedRun,
        writes: Writes,
        active: Callable[[], Collection[Path]],
    ) -> None:
        self._desk = desk
        self._context = context
        self._shell = shell
        self._list = runs
        self._opened = opened
        self._writes = writes
        self._active = active

    def release(self) -> None:
        """The callbacks go into the bridge: let them go, or only a cyclic collection frees it."""
        self._desk = Desk(
            run_folder=lambda text: None,
            refuse=_nothing,
            done=_nothing,
            follow_rows=_nothing,
            drop_rows=_nothing,
            reload=_nothing,
            clear_opened=_nothing,
            trashed=_nothing,
            in_project_scope=lambda: False,
        )
        self._active = lambda: ()

    def _refuse(self, action: str, error: tidy.Refused) -> None:
        self._desk.refuse(action, _problem_of(action, error))

    def _follow(self, moves: Mapping[Path, Path], **fields: str) -> None:
        """`follow_rows`, the list read again: a list job already in flight must not bring
        back what it read before the change."""
        self._desk.follow_rows(moves, **fields)
        self._desk.reload()

    def edit(self, folder: str, name: str, sample: str, notes: str) -> None:
        """Change a run's name, sample and notes (the core's `edit_run`); a new name renames
        its folder. `done("edit", new folder)`; a run going: `in-run`, one being
        written (an export, notes): `busy`."""
        path = self._desk.run_folder(folder)
        if path is None:
            self._desk.refuse("edit", Problem("not-found", {"what": "thing"}))
            return
        if self._writes.refuse_busy("edit", [path]):
            return
        # the name the app showed for an analysis result is not a new name: the record keeps its own
        shown = self._list.summary_of(path)
        fields: dict[str, Any] = {"name": name.strip()}
        if (
            shown is not None
            and shown.name_parts
            and name.strip()
            == analysis_name(shown.name, shown.name_parts, self._context.language)
        ):
            name = fields["name"] = shown.name
        elif shown is not None and name.strip() != shown.name:
            fields["name_parts"] = {}  # a name typed: the core drops the parts
        try:
            new = tidy.edit_run(
                path, name=name, sample=sample, notes=notes, active=self._active()
            )
        except tidy.Refused as error:
            self._refuse("edit", error)
            return
        # a run left running is completed by the core: the list is read again anyway
        self._follow({path: new}, sample=sample.strip(), notes=notes, **fields)
        self._desk.done("edit", str(new))

    def move(self, folders: list, project: str) -> None:
        """Move runs into `project` (a project folder name of the user); `done("move",
        "<count>\\t<project>")`."""
        user = self._shell.current_user()
        if user is None:
            self._desk.refuse("move", Problem("not-found", {"what": "thing"}))
            return
        if project not in self._context.data_folder.projects(user):
            self._desk.refuse("move", Problem("not-a-project"))
            return
        paths = self._movable(folders)
        if paths is None:
            return
        self._move(paths, user.folder / project)

    def move_to_new(self, folders: list, name: str) -> None:
        """Make the project `name` and move the runs into it."""
        user = self._shell.current_user()
        if user is None:
            self._desk.refuse("move", Problem("not-found", {"what": "thing"}))
            return
        name = name.strip()
        if not name:
            self._desk.refuse("move", Problem("empty-name"))
            return
        if "/" in name or "\\" in name:
            self._desk.refuse("move", Problem("separator"))
            return
        data_folder = self._context.data_folder
        wanted = folder_name(name).casefold()
        if any(one.casefold() == wanted for one in data_folder.projects(user)):
            self._desk.refuse("move", Problem("exists", {"name": name}))
            return
        paths = self._movable(folders)
        if paths is None:
            return  # refused before the project is made, none left empty
        try:
            target = data_folder.project_folder(user, name)
        except ValueError:
            self._desk.refuse("move", Problem("invalid-value", {"value": name}))
            return
        self._move(paths, target)  # a failure now leaves the new project

    def _movable(self, folders: list) -> list[Path] | None:
        """The runs named in `folders`, or None after a refusal: not found, none, one going
        or one being written."""
        paths: list[Path] = []
        for text in dict.fromkeys(str(one) for one in folders):
            path = self._desk.run_folder(text)
            if path is None:
                self._desk.refuse("move", Problem("not-found", {"what": "thing"}))
                return None
            paths.append(path)
        if not paths:
            self._desk.refuse("move", Problem("not-found", {"what": "thing"}))
            return None
        active = self._active()
        for path in paths:
            if is_going(path, active) or isinstance(active, AnyFolder):
                self._desk.refuse("move", Problem("in-run"))
                return None
        if self._writes.refuse_busy("move", paths):
            return None
        return paths

    def _move(self, paths: list[Path], target: Path) -> bool:
        """Move the runs in `paths` into the project folder `target`; whether they moved."""
        try:
            new = tidy.move_runs(paths, target, active=self._active())
        except tidy.Refused as error:
            self._refuse("move", error)
            if error.code == "os":  # some moved: read again
                opened = self._opened.folder
                if opened is not None and not opened.exists():
                    self._desk.clear_opened()
                self._desk.reload()
            return False
        self._desk.follow_rows(dict(zip(paths, new)))
        if self._desk.in_project_scope():
            self._desk.drop_rows(new)
        self._desk.reload()
        self._desk.done("move", f"{len(new)}\t{target.name}")
        return True

    def trash_many(self, folders: list) -> None:
        """Move the folders of the runs to the system's trash, in a job (`done("trash",
        "<count>")` later); none when one run is going (`in-run`) or being written
        (`busy`). A failure after some went says `"<count>\\t<reason>"`."""
        paths: list[Path] = []
        for text in dict.fromkeys(str(one) for one in folders):
            path = self._desk.run_folder(text)
            if path is None:
                self._desk.refuse("trash", Problem("not-found", {"what": "thing"}))
                return
            paths.append(path)
        if not paths:
            self._desk.refuse("trash", Problem("not-found", {"what": "thing"}))
            return
        active = self._active()
        for path in paths:
            if is_going(path, active):
                self._desk.refuse("trash", Problem("in-run"))
                return
        if self._writes.refuse_busy("trash", paths):
            return
        # No drop of the project: the runs trashed are not all the same, and the window must
        # hear once the rows and the opened run say so (checked, not assumed).
        self._writes.launch(
            "trashMany",
            lambda: _trash_all(paths),
            lambda tried: self._many_trashed(tried, len(paths)),
            self._many_failed,
        )

    def _many_failed(self, error: BaseException) -> None:
        self._writes.told("trash")(error)
        self._desk.reload()  # some may be gone

    def _many_trashed(self, tried: list[tuple[Path, bool, str]], total: int) -> None:
        gone = [path for path, moved, _ in tried if moved]
        self._desk.trashed(gone)
        if gone:
            self._desk.reload()
        failed = [why for _, moved, why in tried if not moved]
        if failed:
            reason = failed[0]
            if gone:
                # The job stops at the first run that cannot go: the rest was never tried.
                facts = {
                    "moved": len(gone),
                    "left": total - len(gone),
                    "reason": reason,
                }
                self._desk.refuse("trash", Problem("trash-partial", facts))
            else:
                self._desk.refuse("trash", Problem("no-trash", {"reason": reason}))
            return
        self._desk.done("trash", str(len(gone)))

    def project_renamed(self, old: str, new: str) -> None:
        """A project of the user was renamed (folder names): the rows, and the opened run
        under the old folder, follow it; the list is read again."""
        user = self._shell.current_user()
        if user is not None and old != new:
            paths = [summary.folder for summary in self._list.summaries()]
            if self._opened.folder is not None:
                paths.append(self._opened.folder)
            moves = {
                path: user.folder / new / path.name
                for path in paths
                if path.parent == user.folder / old
            }
            if moves:
                self._desk.follow_rows(moves)
                self._desk.reload()
