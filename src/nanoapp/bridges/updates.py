"""The Updates bridge: is a newer release out, and the way to install it (M7 step 6b; R8, R9).

It holds no visible text: a refusal or a failure is a code and a detail (`message`, `failed`), the
screen words them. Which release is newer, the daily check, the install command and the hand-over
script are the core's (`nanoapp_core.updates`); this bridge asks at start-up (when the setting
allows), off the GUI thread and silent when offline, keeps what was found, and on `update()` has
the core prepare the hand-over. Nothing starts until the user has been through the same leaving
question as for any other way out: `update()` says `readyToLeave()`, the screen calls `askToLeave()`
(the Run bridge's gate: a run, a queue, kept channels), and only when the user goes on does `leave()`
start the hand-over and quit. A "stay" calls `cancelUpdate()`: the prepared script is forgotten.
"""

from __future__ import annotations

import logging
import os
import shutil
import sys
import tempfile
from collections.abc import Callable
from datetime import date
from pathlib import Path

from nanoapp_core import environments, updates
from nanoapp_core.settings import save_settings
from PySide6.QtCore import Property, QCoreApplication, QObject, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices

from nanoapp import __version__
from nanoapp.bridges.base import Bridge, action, refuse, state
from nanoapp.bridges.bench import Bench
from nanoapp.bridges.context import AppContext

log = logging.getLogger("nanoapp.updates")

JOIN_WAIT = 5.0  # seconds closing the app waits for a job
STATE_FILE = "update.json"  # in the settings folder: the day asked, the release, what was dismissed


def open_url(url: str) -> bool:
    """Show `url` in the system's browser. Tests replace this."""
    return QDesktopServices.openUrl(QUrl(url))


def quit_app() -> None:
    """End the event loop; the app closes what it holds after it (`app.main`). Tests replace this."""
    QCoreApplication.quit()


def gui_launcher() -> list[str]:
    """What starts the app again: the `nanoapp-gui` beside this interpreter, else the app run as
    a module."""
    name = "nanoapp-gui.exe" if sys.platform == "win32" else "nanoapp-gui"
    found = Path(sys.executable).parent / name
    if found.is_file():
        return [str(found)]
    return [sys.executable, "-m", "nanoapp"]


def _hand_over(
    release: updates.Release,
    work: Path,
    *,
    fetch_text: Callable[[str], str] | None,
    uv: str,
    pid: int,
    launch: list[str],
    logs: Path,
) -> Path:
    """Fetch what the install needs (requirements and constraints), for the release and for the
    running version (to put it back), and write the hand-over script into `work`. The one place that knows how the core
    prepares an install and builds its command."""
    more = {} if fetch_text is None else {"fetch_text": fetch_text}
    updates.prepare(release, work, current=__version__, **more)
    return updates.write_handover(
        work=work,
        pid=pid,
        install=updates.install_command(
            uv, work / "requirements.txt", work / "constraints.txt"
        ),
        restore=updates.install_command(
            uv, work / "previous-requirements.txt", work / "previous-constraints.txt"
        ),
        launch=launch,
        logs=logs,
        version=release.version,
    )


def _release(release: updates.Release) -> dict[str, str]:
    return {"version": release.version, "tag": release.tag, "url": release.url}


class Updates(Bridge):
    """A newer release, and how the app is updated.

    `available`: `{version, tag, url}` of a release newer than this one and not dismissed, `{}`
    none (or the check is off). `checking`: the daily check runs. `busy`: the update is being
    prepared. `enabled`: the setting (default on; `setEnabled(true)` asks at once). `how`:
    `"self"` (the app updates itself), `"page"` (the user downloads the new release) or
    `"command"` (the user runs a package manager's `command`). `outcome`: what the last
    hand-over said, `{ok, version, reason, restored}`, `{}` none (told once). `canUpdate`: the
    app can update itself now. `message`: the last refusal or failure, `{action, code, detail}`.

    Slots: `start()` (the app calls it once, after the window is made), `setEnabled(bool)`,
    `dismiss()`, `openPage()`, `update()`, `askToLeave()`, `leave()`, `cancelUpdate()`,
    `showLog()` and `dismissOutcome()`. `update()` is refused with `busy` while a run goes or
    a queue holds entries (or a job runs), `no-update` without an available release, `not-self`
    unless `how` is `"self"`; the core's `no-previous` and `no-constraints` and `os-error` say
    why it could not be prepared. When it is prepared `readyToLeave()` is emitted and nothing
    is started. `askToLeave()` puts the leaving question (`gate`, set by `register`; without one,
    or when nothing is open, it leaves at once). `leave()` starts the prepared hand-over and quits
    the app; it is refused with `busy` when a run or a queue began since, `not-prepared` without a
    prepared script. `cancelUpdate()` forgets the prepared script.
    """

    available = state("QVariantMap", {})
    checking = state(bool, False)
    busy = state(bool, False)
    enabled = state(bool, True)
    canUpdate = state(bool, False)
    outcome = state("QVariantMap", {})
    message = state("QVariantMap", {})
    readyToLeave = Signal()
    how = Property(str, lambda self: self._how, constant=True)
    command = Property(str, lambda self: self._command, constant=True)

    def __init__(
        self, context: AppContext, bench: Bench, parent: QObject | None = None
    ) -> None:
        super().__init__(context, parent)
        self._hub = bench.hub
        self._made: list[Path] = []  # the folder(s) `update()` made for the script
        self._script: Path | None = (
            None  # the prepared hand-over, until leave() or cancelUpdate()
        )
        self._shut = False
        # What touches the outside; tests replace them.
        self.fetch: Callable[[], list[dict]] = updates.fetch_releases
        self.fetch_text: Callable[[str], str] | None = (
            None  # None: the core's own download
        )
        self.today: Callable[[], date] = date.today
        self.starter: Callable[[Path], None] = updates.start_handover
        self.quitter: Callable[[], None] = quit_app
        # The leaving question (the Run bridge's `gate`): `gate(change, hold)` is True when
        # `change` will be made later, False when nothing is open and the caller makes it.
        self.gate: Callable[[Callable[[], None], bool], bool] | None = None
        self.prefix: Path = Path(sys.prefix)
        self.launcher: Callable[[], list[str]] = gui_launcher
        self.find_uv: Callable[[], str] = environments.find_uv
        self.work_folder: Callable[[], Path] = lambda: Path(
            tempfile.mkdtemp(prefix="nanoapp-update-")
        )
        self.pid: Callable[[], int] = os.getpid
        self._how, self._command = updates.how_to_update(
            updates.read_install(self.prefix)
        )
        self.enabled = self._context.settings.update_check
        self.refused.connect(self._remember)

    def _remember(self, name: str, code: str, detail: str) -> None:
        self.message = {"action": name, "code": code, "detail": detail}

    def _state_file(self) -> Path:
        return self._context.folders.settings / STATE_FILE

    # --- start-up and the check -----------------------------------------------------

    @action("start")
    def start(self) -> None:
        """Read what the last hand-over said, and, with the setting on, ask for a newer release
        in a job: start-up is never held, an offline machine says nothing."""
        outcome = updates.read_outcome(self._context.folders.logs)
        if outcome is not None:
            self.outcome = {
                "ok": outcome.ok,
                "version": outcome.version,
                "reason": outcome.reason,
                "restored": outcome.restored,
            }
        if self._context.settings.update_check:
            self._check()

    def _check(self) -> None:
        if self._shut or self.launching() or __version__ == "0.0.0":
            return  # (0.0.0: a source run without metadata: nothing to compare)
        state_file, fetch, today = self._state_file(), self.fetch, self.today()

        def work() -> updates.Release | None:
            return updates.check(state_file, __version__, today=today, fetch=fetch)

        self.checking = True
        self.launch("check", work, self._checked, self._unchecked)

    @action("setEnabled", bool)
    def setEnabled(self, value: bool) -> None:
        """Ask (or not) for newer releases at start-up; saved in the app settings first. A save
        that fails changes nothing and says `refused`. Switching on asks once; off hides what was
        found."""
        settings = self._context.settings
        if value == settings.update_check:
            return
        before, settings.update_check = settings.update_check, value
        try:
            save_settings(self._context.folders.settings, settings)
        except OSError:
            settings.update_check = before
            raise
        self.enabled = value
        if value:
            self._check()
        elif self.available:
            self._set_available({})

    # --- what the user does ---------------------------------------------------------

    @action("dismiss")
    def dismiss(self) -> None:
        """The ✕: the release stays hidden until a newer one is out."""
        self.message = {}
        if not self.available:
            return
        updates.dismiss(self._state_file(), self.available["version"])
        self._set_available({})

    @action("openPage")
    def openPage(self) -> None:
        """Show the release's page in the browser (the way to update when the app cannot)."""
        self.message = {}
        if not self.available:
            refuse("no-update")
        url = self.available["url"] or f"https://github.com/{updates.REPO}/releases"
        if not open_url(url):  # looked up at call time: tests replace it
            refuse("os-error", url)

    @action("update")
    def update(self) -> None:
        """Prepare the hand-over for the release found, in a job, and keep the script; say
        `readyToLeave()`. Nothing is started (see `leave`). Refused (see the class) while a run
        goes or the queue holds entries."""
        self.message = {}
        if self._shut or self.launching() or self._hub.has_work():
            refuse("busy")
        if not self.available:
            refuse("no-update")
        if self._how != "self":
            refuse("not-self", self._how)
        release = updates.Release(
            self.available["version"], self.available["tag"], self.available["url"]
        )
        self._discard_work()  # the folder of an earlier try
        fetch_text, find_uv = self.fetch_text, self.find_uv
        work_folder, pid = self.work_folder, self.pid
        made = self._made = []
        launcher, logs = self.launcher, self._context.folders.logs

        def work() -> Path:
            folder = work_folder()
            made.append(folder)  # ours to remove if the update is not started
            return _hand_over(
                release,
                folder,
                fetch_text=fetch_text,
                uv=find_uv(),
                pid=pid(),
                launch=launcher(),
                logs=logs,
            )

        self._set_busy(True)
        self.launch("update", work, self._prepared, self._unprepared)

    @action("askToLeave")
    def askToLeave(self) -> None:
        """The answer to `readyToLeave()`: ask the app's leaving question (a run or entries
        waiting, channels a run left on, the bench's own zero), then `leave()`. With nothing
        open it leaves at once. A way out asked after this one replaces it: nothing is started."""
        self.message = {}
        if self._script is None:
            refuse("not-prepared")
        gate = self.gate
        if gate is None or not gate(self.leave, True):
            self.leave()

    @action("leave")
    def leave(self) -> None:
        """The user went on: start the prepared hand-over, which waits for this process to end,
        and quit. Refused `busy` if a run began (or the queue holds entries) since it was
        prepared, `not-prepared` without a script; the script stays for another try."""
        self.message = {}
        script = self._script
        if script is None or self._shut:
            refuse("not-prepared")
        if self._hub.has_work():
            refuse("busy")
        self.starter(script)
        self._script = None
        self._made = []  # the script runs now
        self.quitter()

    @Slot()
    def cancelUpdate(self) -> None:
        """The user stayed: forget the prepared script and folder. Nothing is started."""
        self._script = None
        self._discard_work()

    def _discard_work(self) -> None:
        """Remove the folder the last `update()` made (never one a script started)."""
        made, self._made = self._made, []
        for folder in made:
            shutil.rmtree(folder, ignore_errors=True)

    @action("showLog")
    def showLog(self) -> None:
        """Open the log folder (where the hand-over wrote what happened)."""
        self.message = {}
        folder = self._context.folders.logs
        if not open_url(QUrl.fromLocalFile(str(folder)).toString()):
            refuse("os-error", str(folder))

    @Slot()
    def dismissOutcome(self) -> None:
        """Close the note of the last hand-over (it is told once; the file was renamed at read)."""
        self.outcome = {}

    # --- jobs ---------------------------------------------------------------------

    def _checked(self, found: updates.Release | None) -> None:
        self.checking = False
        if self._shut or not self._context.settings.update_check:
            return  # switched off while it asked
        self._set_available(_release(found) if found is not None else {})

    def _unchecked(self, error: BaseException) -> None:
        self.checking = False
        # offline, or GitHub said no: the user need not know
        log.info("The release check did not answer: %s", error)

    def _prepared(self, script: Path) -> None:
        self._set_busy(False)
        if self._shut:
            return
        if self._hub.has_work():  # a run began while the files were fetched
            self._discard_work()
            refuse("busy")
        self._script = script
        self.readyToLeave.emit()

    def _unprepared(self, error: BaseException) -> None:
        self._set_busy(False)
        if self._shut:
            return
        self._discard_work()
        if isinstance(error, updates.UpdateError):
            refuse(error.code, error.detail)
        raise error

    # --- state ----------------------------------------------------------------------

    def _set_available(self, found: dict[str, str]) -> None:
        self.available = found
        self._settle()

    def _set_busy(self, busy: bool) -> None:
        self.busy = busy
        self._settle()

    def _settle(self) -> None:
        self.canUpdate = bool(self.available) and self._how == "self" and not self.busy

    # --- end ------------------------------------------------------------------------

    def shutdown(self) -> None:
        """Wait for the job (the app is quitting)."""
        self._shut = True
        if not self.join_launches(JOIN_WAIT):
            log.error("An updates job did not end in %s seconds", JOIN_WAIT)
        self.drop_launches()

    def release(self) -> None:
        """Cut what the bridge keeps, after `shutdown()` (see `Running.close`)."""
        self._shut = True
        self.drop_launches()
        self.available = {}
        self._script = None
        self.gate = None
