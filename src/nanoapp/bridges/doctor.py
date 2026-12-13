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
from nanoapp_core.problems import Problem
from nanoapp_core import plugins as core_plugins
from nanoapp_core.settings import plugin_folders
from PySide6.QtCore import Property, QObject, Signal

from nanoapp import __version__, shortcuts
from nanoapp._shipped import shipped_plugins
from nanoapp.bridges import run as run_module
from nanoapp.bridges.base import Bridge, action, refuse, said, state
from nanoapp.bridges.context import AppContext
from nanoapp.bridges.plugins import Plugins

log = logging.getLogger("nanoapp.doctor")

JOIN_WAIT = 5.0  # seconds closing the app waits for the checks (the core's own limits are short)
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


# The checks that say why an environment failed, and the `environment` cause each says.
_ENVIRONMENT_CAUSES = {
    "env-failed": "build-failed",
    "env-build-timeout": "build-timeout",
    "env-lock-outdated": "lock-outdated",
    "env-lock-missing": "lock-missing",
    "env-uv-missing": "uv-missing",
}


def _environment_said(check: core_doctor.Check) -> dict[str, Any]:
    """Why a plugin's environment check failed, said (`{}` for any other check)."""
    cause = _ENVIRONMENT_CAUSES.get(check.code, "")
    if not cause:
        return {}
    detail = check.details[0] if check.details else ""
    return said(Problem("environment", {"cause": cause, "detail": detail}))


class Doctor(Bridge):
    """Is the computer ready for the app and its plugins.

    `checks`: a list of `{id, state, code, details, problem}` (the core's `Check`; `problem`, said,
    is why an environment check failed, `{}` for any other), empty until `checkAgain()` has been
    answered; `busy` is true while a job runs; `appVersion` and `system`
    (`"windows"`, `"linux"` or `"macos"`) are for the screen's header; `message` is the last
    refusal or failure, `{action, code, facts, words, short}` (an empty map: none).

    Slots: `checkAgain()` (a second call while the checks run does nothing), `copyReport()`,
    which puts the plain-text report of the last answer on the clipboard, returns it and emits
    `done("copyReport", "")`, and `makeShortcuts()`, which makes the icons in a job (refused
    `zip-install`, `checks-running`; failed `os-error`; made: `done("makeShortcuts", count)`).
    """

    tells_problems = True

    checks = state("QVariantList", [])
    busy = state(bool, False)
    message = state("QVariantMap", {})
    done = Signal(str, str)  # action, detail
    appVersion = Property(str, lambda self: __version__, constant=True)
    system = Property(str, lambda self: core_plugins.current_system(), constant=True)

    def __init__(
        self, context: AppContext, plugins: Plugins, parent: QObject | None = None
    ) -> None:
        super().__init__(context, parent)
        self._plugins: Plugins | None = plugins
        self._last: tuple[list[core_doctor.Check], list[core_doctor.PluginInfo]] = (
            [],
            [],
        )
        self._shut = False
        # The checks ask the machine; tests replace them.
        self.checker: Callable[..., list[core_doctor.Check]] = core_doctor.run_checks
        self.find_uv: Callable[[], str] = environments.find_uv
        # The icons: why none can be made here (None: they can be), and making them.
        self.icons_refusal: Callable[[], str | None] = shortcuts.refusal
        self.make_icons: Callable[[], list[Path]] = _make_icons
        self.refusedProblem.connect(self._remember)

    def _remember(self, name: str, problem: dict[str, Any]) -> None:
        self.message = {"action": name, **problem}

    # --- checks ------------------------------------------------------------------

    @action("checkAgain")
    def checkAgain(self) -> None:
        """Run every check again, in a job; `checks` changes when it is done."""
        if self._shut or self.launching() or self._plugins is None:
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
        checker, find_uv = self.checker, self.find_uv

        def work() -> tuple[list[core_doctor.Check], list[core_doctor.PluginInfo]]:
            manifests = {p.name: p for p in core_plugins.find(roots, system)}
            infos = [_info(item, manifests.get(item["name"])) for item in listed]
            found = checker(uv=find_uv(), folders=folders, plugins=infos, system=system)
            return list(found), infos

        self.busy = True
        self.launch("checkAgain", work, self._checked, self._ended)

    @action("makeShortcuts")
    def makeShortcuts(self) -> None:
        """Make the icons (the menu entry, and on Windows the desktop one), in a job. Refused
        `zip-install` for a zip install, `busy` while a job runs; a failure is `os-error`; done is
        `done("makeShortcuts", count)`."""
        if self._shut or self._plugins is None:
            return
        self.message = {}
        if self.launching():
            refuse("checks-running")
        if self.icons_refusal() is not None:
            refuse("zip-install")
        self.busy = True
        self.launch("makeShortcuts", self.make_icons, self._made, self._ended)

    def _ended(self, error: BaseException) -> None:
        """A job failed, on the GUI thread: told as a refusal under its own action."""
        self.busy = False
        raise error

    def _checked(self, found: tuple[list, list]) -> None:
        self.busy = False
        if self._shut:
            return
        checks, infos = found
        self._last = (checks, infos)
        self.checks = [
            {
                "id": check.id,
                "state": check.state,
                "code": check.code,
                "details": list(check.details),
                "problem": _environment_said(check),
            }
            for check in checks
        ]

    def _made(self, made: list) -> None:
        self.busy = False
        if not self._shut:
            self.done.emit("makeShortcuts", str(len(made)))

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

    # --- end -------------------------------------------------------------------------

    def shutdown(self) -> None:
        """Wait for the checks (the app is quitting)."""
        self._shut = True
        if self.join_launches(JOIN_WAIT):
            log.error("The doctor's checks did not end in %s seconds", JOIN_WAIT)
        self.drop_launches()
        self.busy = False

    def release(self) -> None:
        """Cut what the bridge keeps, after `shutdown()` (see `Running.close`)."""
        self._shut = True
        self.drop_launches()
        self._plugins = None
        self.checks = []
        self._last = ([], [])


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
