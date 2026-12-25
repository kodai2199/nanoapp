"""The Health bridge: the Health page of Settings, and the update line of the start screen.

Three sections share it: the Doctor's checks (what this computer has and lacks, and "Copy report"),
the icons, and the updates (whether a newer release is out, and how to get it). It holds no visible
text: a check is an id, a state, a code and plain details; a refusal or a failure is a code and its
facts; the screens word them. The checks and the text of the report are the core's
(`nanoapp_core.doctor`); the release check, the install command and the hand-over script are the
core's (`nanoapp_core.updates`). This bridge gathers what the checks need (uv, the folders, each
plugin as the Plugins bridge lists it), runs them and the release check off the GUI thread (they may
run a command or ask the web) and keeps the last answers. Nothing runs at start-up but the release
check (when the setting allows): the page asks for the checks when it opens.

Nothing is installed without the user going through the same leaving question as any other way
out: `update()` says `readyToLeave()`, the screen calls `askToLeave()` (the Run bridge's gate: a
run, the queue, kept channels), and only when the user goes on does `leave()` start the hand-over
and quit. "Stay" calls `cancelUpdate()`: the prepared script is forgotten.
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
from typing import Any
from urllib.parse import urlsplit

from nanoapp_core import doctor as core_doctor
from nanoapp_core import environments
from nanoapp_core import plugins as core_plugins
from nanoapp_core import updates
from nanoapp_core.settings import plugin_folders
from PySide6.QtCore import Property, QCoreApplication, QObject, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices

from nanoapp import __version__, shortcuts
from nanoapp._shipped import shipped_plugins
from nanoapp.bridges import run as run_module
from nanoapp.bridges.base import Bridge, action, refuse, state
from nanoapp.bridges.instruments import Instruments
from nanoapp.bridges.context import AppContext
from nanoapp.bridges.plugins import Plugins

log = logging.getLogger("nanoapp.health")

JOIN_WAIT = (
    5.0  # seconds closing the app waits for a job (the core's own limits are short)
)
STATE_FILE = "update.json"  # in the settings folder: the day asked, the release that was dismissed
_ENV = {
    "ready": "ready",
    "failed": "failed",
}  # the Plugins bridge's "preparing" is "to-prepare"


def _make_icons() -> list[Path]:
    """Make the icons with this user's folders and the launcher of this install."""
    system = shortcuts.system_name()
    return shortcuts.make(
        system=system,
        launcher=shortcuts.launcher(),
        folders=shortcuts.default_folders(system),
    )


def _web_address(url: str) -> str:
    """`url` when it is an http or https address, else "" (the page opens in the browser)."""
    try:
        parts = urlsplit(url.strip())
    except ValueError:
        return ""
    return url.strip() if parts.scheme in ("http", "https") and parts.netloc else ""


def _requires(plugin: core_plugins.Plugin) -> tuple[tuple[str, str, str], ...]:
    """What a plugin's manifest says it needs from the computer: (name, why, url); a url that
    is not a web address is dropped, so only http and https reach "Open page"."""
    return tuple(
        (
            str(item.get("name", "")),
            str(item.get("why", "")),
            _web_address(str(item.get("url", ""))),
        )
        for item in plugin.requires
    )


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


class Health(Bridge):
    """Is the computer ready for the app and its plugins, and is a newer release out.

    Checks: `checks` is a list of `{id, state, code, details, problem}` (the core's `Check`;
    `problem`, said, is why an environment check failed, `{}` for any other), empty until
    `checkAgain()` has been answered; `busy` is true while a check or the icons job runs;
    `appVersion` and `system` (`"windows"`, `"linux"` or `"macos"`) are for the page's header.

    Updates: `available` is `{version, tag, url}` of a release newer than this one and not
    dismissed, `{}` for none (or the check off). `checking`: the daily check runs. `preparing`: an
    update is being prepared. `enabled`: the setting (default on; `setEnabled(true)` asks at once).
    `how`: `"self"` (the app updates itself), `"page"` (the user downloads the new release) or
    `"command"` (the user runs the package manager's `command`). `outcome`: what the last
    hand-over said, `{ok, version, reason, restored}`, `{}` for none (told once). `canUpdate`: the
    app can update itself now.

    `message` is the last refusal or failure of either, `{action, code, facts, words, short}` (an
    empty map: none).

    Slots, checks: `checkAgain()` (a second call while the checks run does nothing), `copyReport()`,
    which puts the plain-text report of the last answer on the clipboard, returns it and emits
    `done("copyReport", "")`, and `makeShortcuts()`, which makes the icons in a job (refused
    `zip-install`, `checks-running`; failed `os-error`; made: `done("makeShortcuts", count)`).

    Slots, updates: `start()` (the app calls it once, after the window is made), `setEnabled(bool)`,
    `dismiss()`, `openPage()`, `update()`, `askToLeave()`, `leave()`, `cancelUpdate()`, `showLog()`
    and `dismissOutcome()`. `update()` is refused with `update-busy` while a run goes or the queue
    holds entries (or a job runs), `no-update` without an available release, `not-self` unless
    `how` is `"self"`; the core's `no-constraints` and `os-error` say why it could
    not be prepared. Once prepared, `readyToLeave()` is emitted and nothing is started.
    `askToLeave()` puts the leaving question (`gate`, set by `register`; without one, or with
    nothing open, it leaves at once). `leave()` starts the prepared hand-over and quits the app;
    refused with `update-busy` when a run or the queue began since, `not-prepared` without a
    prepared script. `cancelUpdate()` forgets the prepared script.
    """

    checks = state("QVariantList", [])
    busy = state(bool, False)
    available = state("QVariantMap", {})
    checking = state(bool, False)
    preparing = state(bool, False)
    enabled = state(bool, True)
    canUpdate = state(bool, False)
    outcome = state("QVariantMap", {})
    message = state("QVariantMap", {})
    done = Signal(str, str)  # action, detail
    readyToLeave = Signal()
    appVersion = Property(str, lambda self: __version__, constant=True)
    system = Property(str, lambda self: core_plugins.current_system(), constant=True)
    how = Property(str, lambda self: self._how, constant=True)
    command = Property(str, lambda self: self._command, constant=True)

    def __init__(
        self,
        context: AppContext,
        plugins: Plugins,
        instruments: Instruments,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(context, parent)
        self._plugins: Plugins | None = plugins
        self._hub = instruments.hub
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
        self._last: tuple[list[core_doctor.Check], list[core_doctor.PluginInfo]] = (
            [],
            [],
        )
        # The checks ask the machine; tests replace them.
        self.checker: Callable[..., list[core_doctor.Check]] = core_doctor.run_checks
        # The icons: why none can be made here (None: they can be), and making them.
        self.icons_refusal: Callable[[], str | None] = shortcuts.refusal
        self.make_icons: Callable[[], list[Path]] = _make_icons
        self.refusedProblem.connect(self._remember)

    def _remember(self, name: str, problem: dict[str, Any]) -> None:
        self.message = {"action": name, **problem}

    def _state_file(self) -> Path:
        return self._context.folders.settings / STATE_FILE

    # --- checks ------------------------------------------------------------------

    @action("checkAgain")
    def checkAgain(self) -> None:
        """Run every check again, in a job; `checks` changes when it is done."""
        if self._shut or self._checking() or self._plugins is None:
            return
        self.message = {}
        context = self._context
        system = core_plugins.current_system()
        listed = [
            dict(item)
            for item in self._plugins.items
            if not item["hidden"]
            and not item["problem"]  # a broken one has its own row
        ]
        roots = plugin_folders(
            context.folders.settings,
            context.app_root,
            shipped=shipped_plugins(),
            include_hidden=True,
        )
        folders = {
            "data": context.data_folder.path,
            "settings": context.folders.settings,
            "logs": context.folders.logs,
        }
        # why an environment failed, said by the Plugins bridge, under the check's id
        failed = {f"env:{item['name']}": item["envProblem"] for item in listed}
        checker, find_uv = self.checker, self.find_uv

        def work() -> tuple[
            list[core_doctor.Check], list[core_doctor.PluginInfo], dict
        ]:
            manifests = {p.name: p for p in core_plugins.find(roots, system)}
            infos = [_info(item, manifests.get(item["name"])) for item in listed]
            found = checker(uv=find_uv(), folders=folders, plugins=infos, system=system)
            return list(found), infos, failed

        self.busy = True
        self.launch("checkAgain", work, self._listed, self._ended)

    @action("makeShortcuts")
    def makeShortcuts(self) -> None:
        """Make the icons (the menu entry, and on Windows the desktop one), in a job. Refused
        `zip-install` for a zip install, `busy` while a job runs; a failure is `os-error`; done is
        `done("makeShortcuts", count)`."""
        if self._shut or self._plugins is None:
            return
        self.message = {}
        if self._checking():
            refuse("checks-running")
        if self.icons_refusal() is not None:
            refuse("zip-install")
        self.busy = True
        self.launch("makeShortcuts", self.make_icons, self._icons_made, self._ended)

    def _ended(self, error: BaseException) -> None:
        """A job failed, on the GUI thread: told as a refusal under its own action."""
        self.busy = False
        raise error

    def _listed(self, found: tuple[list, list, dict]) -> None:
        self.busy = False
        if self._shut:
            return
        checks, infos, failed = found
        self._last = (checks, infos)
        self.checks = [
            {
                "id": check.id,
                "state": check.state,
                "code": check.code,
                "details": list(check.details),
                "problem": failed.get(check.id, {}),
            }
            for check in checks
        ]

    def _icons_made(self, made: list) -> None:
        self.busy = False
        if not self._shut:
            self.done.emit("makeShortcuts", str(len(made)))

    def _checking(self) -> bool:
        return self.launching("checkAgain") or self.launching("makeShortcuts")

    # --- report ------------------------------------------------------------------

    @action("copyReport", result=str, nothing="")
    def copyReport(self) -> str:
        """Put the report of the last checks on the clipboard and return its text."""
        checks, infos = self._last
        text = core_doctor.report(
            checks,
            app_version=__version__,
            system=core_plugins.current_system(),
            plugins=infos,
        )
        run_module.copy_text(text)  # looked up at call time: tests replace it
        self.done.emit("copyReport", "")
        return text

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
        if self._shut or self._updating() or __version__ == "0.0.0":
            return  # (0.0.0: a source run without metadata: nothing to compare)
        state_file, fetch, today = self._state_file(), self.fetch, self.today()

        def work() -> updates.Release | None:
            return updates.check(state_file, __version__, today=today, fetch=fetch)

        self.checking = True
        self.launch("check", work, self._checked, self._unchecked)

    @action("setEnabled", bool)
    def setEnabled(self, value: bool) -> None:
        """Ask (or not) for newer releases at start-up; saved in the app settings first. A save
        that fails changes nothing and says `refusedProblem`. Switching on asks once; off hides
        what was found."""
        if value == self._context.settings.update_check:
            return
        self._context.write_setting("app", "update_check", value)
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
            refuse("cannot-open", path=url)

    @action("update")
    def update(self) -> None:
        """Prepare the hand-over for the release found, in a job, and keep the script; say
        `readyToLeave()`. Nothing is started (see `leave`). Refused (see the class) while a run
        goes or the queue holds entries."""
        self.message = {}
        if self._shut or self._updating() or self._hub.has_work():
            refuse("update-busy")
        if not self.available:
            refuse("no-update")
        if self._how != "self":
            refuse("not-self")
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

        self._set_preparing(True)
        self.launch("update", work, self._prepared, self._unprepared)

    @action("askToLeave")
    def askToLeave(self) -> None:
        """The answer to `readyToLeave()`: ask the app's leaving question (a run or entries
        waiting, channels a run left on, the instruments' own zero), then `leave()`. With nothing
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
        and quit. Refused `update-busy` if a run began (or the queue holds entries) since it was
        prepared, `not-prepared` without a script; the script stays for another try."""
        self.message = {}
        script = self._script
        if script is None or self._shut:
            refuse("not-prepared")
        try:
            if self._hub.has_work():
                refuse("update-busy")
            self.starter(script)
        except Exception:
            self._hub.stayed()
            raise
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
            refuse("cannot-open", path=str(folder))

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
        self._set_preparing(False)
        if self._shut:
            return
        if self._hub.has_work():  # a run began while the files were fetched
            self._discard_work()
            refuse("update-busy")
        self._script = script
        self.readyToLeave.emit()

    def _unprepared(self, error: BaseException) -> None:
        self._set_preparing(False)
        if self._shut:
            return
        self._discard_work()
        raise error

    # --- state ----------------------------------------------------------------------

    def _set_available(self, found: dict[str, str]) -> None:
        self.available = found
        self._settle()

    def _set_preparing(self, preparing: bool) -> None:
        self.preparing = preparing
        self._settle()

    def _settle(self) -> None:
        self.canUpdate = (
            bool(self.available) and self._how == "self" and not self.preparing
        )

    def _updating(self) -> bool:
        return self.launching("check") or self.launching("update")

    # --- end ------------------------------------------------------------------------

    def shutdown(self) -> None:
        """Wait for the jobs (the app is quitting)."""
        self._shut = True
        if self.join_launches(JOIN_WAIT):
            log.error("A health job did not end in %s seconds", JOIN_WAIT)
        self.drop_launches()
        self.busy = False

    def release(self) -> None:
        """Cut what the bridge keeps, after `shutdown()` (see `Running.close`)."""
        self._shut = True
        self.drop_launches()
        self._plugins = None
        self.checks = []
        self._last = ([], [])
        self.available = {}
        self._script = None
        self.gate = None


def _info(
    item: dict[str, Any], manifest: core_plugins.Plugin | None
) -> core_doctor.PluginInfo:
    """One plugin of the Plugins bridge's list, as the core's checks read it."""
    failure = item["envProblem"].get(
        "facts", {}
    )  # why its environment failed, if it did
    return core_doctor.PluginInfo(
        name=item["name"],
        label=item["label"],
        systems=tuple(item["systems"]),
        requires=_requires(manifest) if manifest is not None else (),
        env_state=_ENV.get(item["env"], "to-prepare"),
        env_detail=failure.get("detail", ""),
        env_cause=failure.get("cause", ""),
        source_kind=item["sourceKind"],
    )
