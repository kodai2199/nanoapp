"""The Doctor bridge: what the Doctor screen shows, and its "Copy report" (M7 step 6b).

It holds no visible text: a check is an id, a state, a code and plain details, the screen words
them. The checks, and the text of the report, are the core's (`nanoapp_core.doctor`); this bridge
gathers what they need (uv, the folders, each plugin as the Plugins bridge lists it), runs them off
the GUI thread (a check may run a command or ask the web) and keeps the last answer. Nothing runs
at start-up: the screen asks when it opens.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from nanoapp_core import doctor as core_doctor
from nanoapp_core import environments
from nanoapp_core import plugins as core_plugins
from nanoapp_core.settings import plugin_folders
from PySide6.QtCore import Property, QObject, Signal, Slot

from nanoapp import __version__, shortcuts
from nanoapp._shipped import shipped_plugins
from nanoapp.bridges import run as run_module
from nanoapp.bridges._hub import Feed, Job, launch, release_feed
from nanoapp.bridges.base import Bridge, guarded
from nanoapp.bridges.context import AppContext
from nanoapp.bridges.plugins import Plugins

log = logging.getLogger("nanoapp.doctor")

JOIN_WAIT = 5.0  # seconds closing the app waits for the checks (the core's own limits are short)
_ENV = {
    "ready": "ready",
    "failed": "failed",
}  # the Plugins bridge's "preparing" is "to-prepare"


def _one_line(text: object) -> str:
    return " ".join(str(text).split())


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


class Doctor(Bridge):
    """Is the computer ready for the app and its plugins.

    `checks`: a list of `{id, state, code, details}` (the core's `Check`), empty until
    `checkAgain()` has answered; `busy` is true while they run; `appVersion` and `system`
    (`"windows"`, `"linux"` or `"macos"`) are for the screen's header; `message` is the last
    refusal or failure, `{action, code, detail}` (an empty map: none).

    Slots: `checkAgain()` (a second call while the checks run does nothing), `copyReport()`,
    which puts the plain-text report of the last answer on the clipboard, returns it and emits
    `done("copyReport", "")`, and `makeShortcuts()`, which makes the icons in a job (refused
    `zip-install`, `busy`; failed `os-error`; made: `done("makeShortcuts", count)`).
    """

    checksChanged = Signal()
    busyChanged = Signal()
    messageChanged = Signal()
    done = Signal(str, str)  # action, detail

    def __init__(
        self, context: AppContext, plugins: Plugins, parent: QObject | None = None
    ) -> None:
        super().__init__(context, parent)
        self._plugins: Plugins | None = plugins
        self._checks: list[dict[str, Any]] = []
        self._last: tuple[list[core_doctor.Check], list[core_doctor.PluginInfo]] = (
            [],
            [],
        )
        self._busy = False
        self._message: dict[str, str] = {}
        self._job: Job | None = None
        self._action = "checkAgain"
        self._shut = False
        # What the checks ask of the machine; tests replace them.
        self.checker: Callable[..., list[core_doctor.Check]] = core_doctor.run_checks
        self.find_uv: Callable[[], str] = environments.find_uv
        # the icons: why none is made here (None: they can be), and making them.
        self.icons_refusal: Callable[[], str | None] = shortcuts.refusal
        self.make_icons: Callable[[], list[Path]] = _make_icons
        self._feed = Feed(self._on_job, self)

    checks = Property("QVariantList", lambda self: self._checks, notify=checksChanged)
    busy = Property(bool, lambda self: self._busy, notify=busyChanged)
    message = Property("QVariantMap", lambda self: self._message, notify=messageChanged)
    appVersion = Property(str, lambda self: __version__, constant=True)
    system = Property(str, lambda self: core_plugins.current_system(), constant=True)

    # --- the checks ------------------------------------------------------------------

    @Slot()
    @guarded()
    def checkAgain(self) -> None:
        """Run every check again, in a job; `checks` changes when they are done."""
        if self._shut or self._job is not None or self._plugins is None:
            return
        if self._message:
            self._message = {}
            self.messageChanged.emit()
        context = self._context
        system = core_plugins.current_system()
        listed = [
            dict(item)
            for item in self._plugins.items
            if not item["hidden"]
            and not item["problem"]  # a broken one: its own row there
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
        checker, find_uv = self.checker, self.find_uv

        def work() -> tuple[list[core_doctor.Check], list[core_doctor.PluginInfo]]:
            manifests = {p.name: p for p in core_plugins.find(roots, system)}
            infos = [_info(item, manifests.get(item["name"])) for item in listed]
            found = checker(uv=find_uv(), folders=folders, plugins=infos, system=system)
            return list(found), infos

        self._job = launch(self._feed, "check", "", work)
        self._set_busy(True)

    @Slot()
    @guarded()
    def makeShortcuts(self) -> None:
        """Make the icons (the menu entry, and on Windows the desktop one), in a job. Refused
        `zip-install` for a zip install, `busy` while a job runs; failure is `os-error`; done is
        `done("makeShortcuts", count)`."""
        if self._shut or self._plugins is None:
            return
        if self._message:
            self._message = {}
            self.messageChanged.emit()
        self._action = "makeShortcuts"
        if self._job is not None:
            self._fail("busy", "")
            return
        if self.icons_refusal() is not None:
            self._fail("zip-install", "")
            return
        self._job = launch(self._feed, "shortcuts", "", self.make_icons)
        self._set_busy(True)

    def _on_job(self, job: Job) -> None:
        """A job ended (the checks, or the icons), on the GUI thread."""
        if job is not self._job:
            return
        self._job = None
        self._set_busy(False)
        if self._shut:
            return
        if job.kind == "shortcuts":
            self._made(job)
            return
        self._action = "checkAgain"
        if job.error is not None:
            log.error("The doctor's checks failed: %s", job.error)
            self._fail("internal", _one_line(job.error))
            return
        checks, infos = job.outcome
        self._last = (checks, infos)
        self._checks = [
            {
                "id": check.id,
                "state": check.state,
                "code": check.code,
                "details": list(check.details),
            }
            for check in checks
        ]
        self.checksChanged.emit()

    def _made(self, job: Job) -> None:
        error = job.error
        if error is None:
            self.done.emit("makeShortcuts", str(len(job.outcome)))
        elif isinstance(error, OSError):
            self._fail("os-error", _one_line(error))
        else:
            log.error("The icons could not be made: %s", error)
            self._fail("internal", _one_line(error))

    def _fail(self, code: str, detail: str = "") -> None:
        self._message = {"action": self._action, "code": code, "detail": detail}
        self.messageChanged.emit()
        super()._fail(code, detail)

    def _set_busy(self, busy: bool) -> None:
        if busy != self._busy:
            self._busy = busy
            self.busyChanged.emit()

    # --- the report ------------------------------------------------------------------

    @Slot(result=str)
    @guarded("")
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

    # --- end -------------------------------------------------------------------------

    def shutdown(self) -> None:
        """Wait for the checks (the app quitting)."""
        self._shut = True
        job = self._job
        if job is not None:
            job.thread.join(JOIN_WAIT)
            if job.thread.is_alive():
                log.error("The doctor's checks did not end in %s seconds", JOIN_WAIT)
        self._job = None

    def release(self) -> None:
        """Cut what the bridge keeps, after `shutdown()` (see `Running.close`)."""
        self._shut = True
        release_feed(self._feed)
        self._plugins = None
        self._checks = []
        self._last = ([], [])


def _info(
    item: dict[str, Any], manifest: core_plugins.Plugin | None
) -> core_doctor.PluginInfo:
    """One plugin of the Plugins bridge's list, as the core's checks read it."""
    return core_doctor.PluginInfo(
        name=item["name"],
        label=item["label"],
        systems=tuple(item["systems"]),
        requires=_requires(manifest) if manifest is not None else (),
        env_state=_ENV.get(item["env"], "to-prepare"),
        env_detail=item["envDetail"],
        source_kind=item["sourceKind"],
    )
