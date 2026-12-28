"""The settings bridge: where the data lives."""

from __future__ import annotations

import errno
import os
import sys
import uuid
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import Property, QObject, QUrl, Signal
from PySide6.QtGui import QDesktopServices

from nanoapp_core.errors import ProblemError
from nanoapp_core.settings import MIN_SHARE, save_change
from nanoapp_core.problems import Problem
from nanoapp.bridges.base import Bridge, action, problem_of, reason, refuse, said
from nanoapp.bridges.context import AppContext, no_writer
from nanoapp.bridges.shell import Reopen, Shell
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


class Settings(Bridge):
    """The data folder: where it is, moving it, opening it."""

    dataFolderChanged = Signal()
    problemChanged = Signal()
    showSimulatedChanged = Signal()
    queueNotificationsChanged = Signal()
    introSeenChanged = Signal()
    exportCsvChanged = Signal()
    exportPngChanged = Signal()
    columnShareChanged = Signal()
    # A setting was written: its scope ("app" or "user") and name.
    changed = Signal(str, str)

    # The properties above that follow a setting, by (scope, name).
    _FOLLOWERS = {
        ("app", "simulated"): ("showSimulatedChanged",),
        ("app", "queue_notifications"): ("queueNotificationsChanged",),
        ("app", "intro_seen"): ("introSeenChanged",),
        ("user", "column_share"): ("columnShareChanged",),
    }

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
        shell.userChanged.connect(self._exports_moved)
        shell.userChanged.connect(self.columnShareChanged)
        self._exports_shown = self._exports()
        self.changed.connect(self._follow)
        context.write_setting = self.write
        # Where a refusal the Instruments can show goes: (action, problem); the Instruments sets it.
        self.report: Callable[[str, Problem], None] | None = None
        # why the instruments may not be opened again now ("" they may); Instruments sets it
        self.reopen_refusal: Callable[[], str] | None = None

    def release(self) -> None:
        """Cut the context's hold on this bridge (the app closing)."""
        self._context.write_setting = no_writer

    def _get_data_folder(self) -> str:
        return str(self._context.data_folder.path)

    def _get_is_default(self) -> bool:
        return self._context.data_folder.path == self._context.folders.data

    dataFolder = Property(str, _get_data_folder, notify=dataFolderChanged)
    # Whether the data folder can be used, said without making it: a failure code or "".
    problem = Property(str, lambda self: self._problem[0], notify=problemChanged)
    problemDetail = Property(str, lambda self: self._problem[1], notify=problemChanged)
    isDefault = Property(bool, _get_is_default, notify=dataFolderChanged)
    # Whether simulated instruments are offered; the open instruments reopens when it changes.
    showSimulated = Property(
        bool, lambda self: self._context.settings.simulated, notify=showSimulatedChanged
    )

    # Whether the app tells (a desktop notification) when the queue holds or ends.
    queueNotifications = Property(
        bool,
        lambda self: self._context.settings.queue_notifications,
        notify=queueNotificationsChanged,
    )
    # Whether the opening animation has been shown once; QML sets it with `set`.
    introSeen = Property(
        bool, lambda self: self._context.settings.intro_seen, notify=introSeenChanged
    )

    def _exports(self) -> tuple[str, ...]:
        user = self._shell.current_user()
        return (
            tuple(user.settings.export_after_run)
            if user is not None
            else ("csv", "png")
        )

    def _get_export(self, kind: str) -> bool:
        return kind in self._exports()

    @action("setExport", str, bool)
    def _set_export(self, kind: str, value: bool) -> None:
        """Write (or stop writing) `kind` after a run; saved in the user's settings, where
        `RunControl`'s `exports` read it from. Nothing happens without a user."""
        if self._shell.current_user() is None or value == self._get_export(kind):
            return
        kinds = [k for k in self._exports() if k != kind]
        if value:
            kinds.append(kind)
        self.write("user", "export_after_run", tuple(kinds))

    def write(self, scope: str, name: str, value: object) -> None:
        """The one place a setting is written: ``name`` of ``scope`` ("app" or "user") becomes
        ``value``. ValueError when it is not a good value of that setting, OSError when it
        cannot be saved; then nothing changed. The user scope needs a chosen user (without one
        nothing is written). Tells ``changed`` and the property that follows."""
        if scope == "app":
            before = self._context.settings
            after = before.with_value(name, value)
            if after == before:
                return
            folder = self._context.folders.settings
            save_change(folder, before, after)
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
        self.changed.emit(scope, name)

    @action("set", str, str, "QVariant")
    def set(self, scope: str, name: str, value: object) -> None:
        """What QML calls to change a setting of ``scope`` ("app" or "user"): see `write`."""
        self.write(scope, name, value)

    def _follow(self, scope: str, name: str) -> None:
        if (scope, name) == ("user", "export_after_run"):
            self._exports_moved()
            return
        for signal in self._FOLLOWERS.get((scope, name), ()):
            getattr(self, signal).emit()

    def _exports_moved(self) -> None:
        """Tell each export switch that changed, and only those."""
        now = self._exports()
        for kind, signal in (
            ("csv", self.exportCsvChanged),
            ("png", self.exportPngChanged),
        ):
            if (kind in now) != (kind in self._exports_shown):
                signal.emit()
        self._exports_shown = now

    exportCsv = Property(
        bool,
        lambda self: self._get_export("csv"),
        lambda self, value: self._set_export("csv", bool(value)),
        notify=exportCsvChanged,
    )
    exportPng = Property(
        bool,
        lambda self: self._get_export("png"),
        lambda self, value: self._set_export("png", bool(value)),
        notify=exportPngChanged,
    )

    # The share of the space beside the side bar a page's column takes, kept per user; 0 is the
    # screen's default (the QML works out the width).
    columnShare = Property(
        float,
        lambda self: (
            user.settings.column_share
            if (user := self._shell.current_user()) is not None
            else 0.0
        ),
        notify=columnShareChanged,
    )

    @action("setColumnShare", float)
    def setColumnShare(self, value: float) -> None:
        """Keep the column's share for this user: 0 (the default) or from `MIN_SHARE` to 1,
        anything else cut to that. Nothing happens without a user."""
        self.write(
            "user",
            "column_share",
            0.0 if value <= 0 else min(1.0, max(MIN_SHARE, value)),
        )

    @action("setShowSimulated", bool)
    def setShowSimulated(self, value: bool) -> None:
        """Offer simulated instruments (or not); saved in the app settings first.

        With a set of instruments open it closes first (see `Shell.gated`) and reopens with the new value.
        If the save fails nothing changes and it is reported as ``refused`` to the Instruments;
        so are `runs-waiting`, while runs wait in the queue, and `in-run`, while a run goes or
        the queue is on.
        """
        if value == self._context.settings.simulated:
            return
        refusal = self.reopen_refusal() if self.reopen_refusal is not None else ""
        if refusal:
            if self.report is not None:  # set with `reopen_refusal`
                self.report("setShowSimulated", Problem(refusal))
            return
        save = Reopen("setShowSimulated", lambda: self._save_simulated(value))
        if self._shell.gated(save):
            return
        self._save_simulated(value)

    def _save_simulated(self, value: bool) -> None:
        try:
            self.write("app", "simulated", value)
        except OSError as error:
            if self.report is not None:
                self.report(
                    "setShowSimulated",
                    error.problem
                    if isinstance(error, ProblemError)
                    else Problem("os-error", {"reason": reason(error)}),
                )
            else:
                self.refusedProblem.emit(
                    "setShowSimulated", said(problem_of(error, (), "setShowSimulated"))
                )

    @action("refreshProblem")
    def refreshProblem(self) -> None:
        """Look at the data folder again (the Users screen calls it when it refreshes)."""
        problem = folder_problem(self._context.data_folder.path)
        if problem != self._problem:
            self._problem = problem
            self.problemChanged.emit()

    def _switch(self, folder: Path, chosen: Path | None) -> bool:
        """Use ``folder`` as the data folder (``chosen`` is what the settings keep)."""
        same = folder == self._context.data_folder.path
        try:
            _prove_writable(folder)
        except OSError as error:
            refuse("not-writable", reason=reason(error))
        if not same and self._shell.gated(lambda: self._switch(folder, chosen)):
            return True  # the open instruments close first
        self.write("app", "data_folder", chosen)
        if same:
            self.refreshProblem()
            return True
        self.write("app", "last_user", None)  # a name that belonged to the old folder
        self._shell.data_folder_changed()
        self._users.refresh()
        self.refreshProblem()
        self.dataFolderChanged.emit()
        return True

    @action("setDataFolder", str, result=bool, nothing=False)
    def setDataFolder(self, path: str) -> bool:
        """Keep the data in ``path`` (absolute; made if missing; it must be writable)."""
        folder = Path(path)
        if not path or not folder.is_absolute():
            refuse("invalid-value", value=path)
        return self._switch(folder, folder)

    @action("resetDataFolder", result=bool, nothing=False)
    def resetDataFolder(self) -> bool:
        """Go back to the default data folder."""
        return self._switch(self._context.folders.data, None)

    @action("pathFromUrl", str, result=str, nothing="")
    def pathFromUrl(self, url: str) -> str:
        """The local path of a ``file:`` URL from a folder dialog; ``""`` for any other."""
        parsed = QUrl(url)
        local = parsed.toLocalFile() if parsed.isLocalFile() else ""
        if sys.platform != "win32" and local.startswith("//localhost/"):
            local = local[
                len("//localhost") :
            ]  # Qt keeps the host as if it were a server
        if not local:
            refuse("invalid-value", value=url)
        return str(Path(local))

    @action("openDataFolder")
    def openDataFolder(self) -> None:
        """Open the data folder in the system's file manager."""
        folder = self._context.data_folder.path
        folder.mkdir(parents=True, exist_ok=True)
        if not open_folder(folder):
            refuse("cannot-open", path=str(folder))
