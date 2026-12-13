"""The settings bridge: where the data lives."""

from __future__ import annotations

import errno
import os
import sys
import uuid
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QObject, QUrl
from PySide6.QtGui import QDesktopServices

from nanoapp_core.settings import write_settings
from nanoapp_core.problems import Problem
from nanoapp.bridges.base import Domain, acts, problem_of, reason, refuse, said
from nanoapp.bridges.context import AppContext, no_writer
from nanoapp.bridges.shell import Shell
from nanoapp.bridges.users import Users


def open_folder(path: Path) -> bool:
    """Show ``path`` in the system's file manager. Tests replace this."""
    return QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))


def _prove_writable(folder: Path) -> None:
    """Make ``folder`` if missing and prove it can be written: make a probe file, remove it.

    OSError when it cannot be done, a probe that cannot be removed included. The probe has
    a name of its own each time and is the one file this package removes.
    """
    folder.mkdir(parents=True, exist_ok=True)
    probe = folder / f".nanoapp-probe-{uuid.uuid4().hex}"
    try:
        with probe.open("xb") as out:
            out.write(b"probe")
    finally:
        probe.unlink(missing_ok=True)


def folder_problem(folder: Path) -> tuple[str, str]:
    """``(code, detail)`` when data cannot live in ``folder``, else ``("", "")``; makes nothing.

    A folder that does not exist yet counts when the nearest parent that does is a folder one can
    write in. Reading the permissions is not a proof (``_prove_writable`` is), but it is enough to
    warn before the first thing is saved.
    """
    nearest = folder
    try:
        while not nearest.is_dir():
            if nearest.exists():  # a file where a folder must be
                return "not-writable", f"{folder}: {os.strerror(errno.ENOTDIR)}"
            if nearest.parent == nearest:
                return "not-writable", f"{folder}: {os.strerror(errno.ENOENT)}"
            nearest = nearest.parent
        if not os.access(nearest, os.R_OK | os.W_OK | os.X_OK):
            return "not-writable", f"{folder}: {os.strerror(errno.EACCES)}"
    except OSError as error:
        return "not-writable", f"{folder}: {reason(error)}"
    return "", ""


class Settings(Domain):
    """Where the data lives, and the switches. ``snapshot``: ``dataFolder``, ``isDefault``, ``problem``
    and ``problemDetail`` (whether the folder can be used: failure code or ``""``), ``showSimulated``
    (open bench reopens when it changes), ``queueNotifications``, ``introSeen`` and the user's
    ``exportCsv`` and ``exportPng``."""

    def __init__(
        self,
        context: AppContext,
        shell: Shell,
        users: Users,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(context, parent)
        self._shell = shell
        self._users = users
        self._problem = folder_problem(context.data_folder.path)
        shell.userChanged.connect(self.publish)
        self.tie(context, "write_setting", self.write, no_writer)
        # Bench shows a refusal of the simulated switch: (action, problem); Bench sets it.
        self.report: Callable[[str, Problem], None] | None = None
        self.publish()

    def _build(self) -> dict[str, object]:
        settings = self._context.settings
        exports = self._exports()
        return {
            "dataFolder": str(self._context.data_folder.path),
            "isDefault": self._context.data_folder.path == self._context.folders.data,
            "problem": self._problem[0],
            "problemDetail": self._problem[1],
            "showSimulated": settings.simulated,
            "queueNotifications": settings.queue_notifications,
            "introSeen": settings.intro_seen,
            "exportCsv": "csv" in exports,
            "exportPng": "png" in exports,
        }

    def _exports(self) -> tuple[str, ...]:
        user = self._shell.current_user()
        return (
            tuple(user.settings.export_after_run)
            if user is not None
            else ("csv", "png")
        )

    @acts("setExport")
    def _set_export(self, kind: str, value: bool) -> None:
        """Write (or stop writing) `kind` after a run; saved in the user's settings, where
        `RunControl`'s `exports` read it from. Nothing happens without a user."""
        if self._shell.current_user() is None or value == (kind in self._exports()):
            return
        kinds = [k for k in self._exports() if k != kind]
        if value:
            kinds.append(kind)
        self.write("user", "export_after_run", tuple(kinds))

    def write(self, scope: str, name: str, value: object) -> None:
        """The one place a setting is written: ``name`` in ``scope`` ("app" or "user") becomes
        ``value``. ValueError when not a good value for the setting, OSError when it
        cannot be saved; then nothing changed. The user scope needs a chosen user (without one
        nothing is written). Publishes the snapshot."""
        if scope == "app":
            before = self._context.settings
            after = before.with_value(name, value)
            if after == before:
                return
            write_settings(self._context.folders.settings, after)
            self._context.settings = after
        elif scope == "user":
            user = self._shell.current_user()
            if user is None:
                return
            after = user.settings.with_value(name, value)
            if after == user.settings:
                return
            self._shell.adopt_user(self._context.data_folder.save_settings(user, after))
        else:
            raise ValueError(f"no scope {scope!r}")
        self.publish()

    @acts("set")
    def _set(self, scope: str, name: str, value: object) -> None:
        """What QML calls to change a setting ``scope`` ("app" or "user"): see `write`."""
        self.write(scope, name, value)

    @acts("setShowSimulated")
    def _set_show_simulated(self, value: bool) -> None:
        """Offer simulated instruments (or not); saved in the app settings first.

        An open bench closes first (see `Shell.gated`) and reopens with the new value.
        If the save fails nothing changes and it is reported to Bench.
        """
        if value == self._context.settings.simulated:
            return
        if self._shell.gated(lambda: self._save_simulated(value)):
            return
        self._save_simulated(value)

    def _save_simulated(self, value: bool) -> None:
        try:
            self.write("app", "simulated", value)
        except OSError as error:
            if self.report is not None:
                self.report(
                    "setShowSimulated",
                    Problem("os-error", {"reason": reason(error)}),
                )
            else:
                self._tell_refused(
                    "setShowSimulated",
                    said(problem_of(error, (), "setShowSimulated")),
                )

    @acts("refreshProblem")
    def _refresh_problem(self) -> None:
        """Look at the data folder again (the Users screen calls it)."""
        self._problem = folder_problem(self._context.data_folder.path)
        self.publish()

    def _switch(self, folder: Path, chosen: Path | None) -> None:
        """Use ``folder`` as the data folder (``chosen`` is what the settings keep)."""
        same = folder == self._context.data_folder.path
        try:
            _prove_writable(folder)
        except OSError as error:
            refuse("not-writable", reason=reason(error))
        if not same and self._shell.gated(lambda: self._switch(folder, chosen)):
            return  # the open bench closes first
        self.write("app", "data_folder", chosen)
        if same:
            self._refresh_problem()
            return
        self.write("app", "last_user", None)  # that name belonged to the old folder
        self._shell.data_folder_changed()
        self._users.refresh()
        self._refresh_problem()

    @acts("setDataFolder")
    def _set_data_folder(self, path: str) -> None:
        """Keep the data in ``path`` (absolute; made if missing; must be writable)."""
        folder = Path(path)
        if not path or not folder.is_absolute():
            refuse("invalid-value", value=path)
        self._switch(folder, folder)

    @acts("resetDataFolder")
    def _reset_data_folder(self) -> None:
        """Go back to the default data folder."""
        self._switch(self._context.folders.data, None)

    @acts("pathFromUrl")
    def _path_from_url(self, url: str) -> dict[str, str]:
        """The local path of a ``file:`` URL from a folder dialog; refused for any other."""
        parsed = QUrl(url)
        local = parsed.toLocalFile() if parsed.isLocalFile() else ""
        if sys.platform != "win32" and local.startswith("//localhost/"):
            local = local[
                len("//localhost") :
            ]  # Qt keeps the host as if it were a server
        if not local:
            refuse("invalid-value", value=url)
        return {"path": str(Path(local))}

    @acts("openDataFolder")
    def _open_data_folder(self) -> None:
        """Open the data folder in the system's file manager."""
        folder = self._context.data_folder.path
        folder.mkdir(parents=True, exist_ok=True)
        if not open_folder(folder):
            refuse("cannot-open", path=str(folder))
