"""Doctor's checks: what this computer has and lacks (M7).

Each check is one line on the screen: a state, a code the screen words, and plain details.
Every effect on the outside (a command, a web address, a folder) goes through what the caller
hands in, so tests need neither network nor uv. Standard library only.

States: ``ok`` (checked and fine), ``warning``, ``missing``, ``unknown`` (cannot be checked from
here: the user looks). Ids stay stable: ``uv``, ``folder:data``, ``folder:settings``,
``folder:logs``, ``env:<plugin>``, ``system:<plugin>``, ``requires:<plugin>:<name>``, ``git``,
``github``.
"""

from __future__ import annotations

import dataclasses
import shutil
import subprocess
import tempfile
import urllib.request
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

from nanoapp_core.service import Service

GITHUB = "https://github.com"
_REACH_TIMEOUT = 3.0
_ENV_STATES = {
    "ready": ("ok", "env-ready"),
    "to-prepare": ("warning", "env-to-prepare"),
    "failed": ("missing", "env-failed"),
}


@dataclasses.dataclass(frozen=True)
class Check:
    id: str
    state: str
    code: str
    details: tuple[str, ...] = ()


@dataclasses.dataclass(frozen=True)
class PluginInfo:
    name: str
    label: str
    systems: tuple[str, ...]
    requires: tuple[tuple[str, str, str], ...]  # (name, why, url) from the manifest
    env_state: str  # "ready" | "to-prepare" | "failed"
    env_detail: str  # what the build tool said ("" when nothing): never our own words
    source_kind: str  # "shipped" | "folder" | "git" | "checkout"
    # why a failed build failed: "build-failed" or "" (the tool's `env_detail` says), "build-timeout",
    # "lock-outdated", "lock-missing" or "uv-missing"
    env_cause: str = ""


def _run(command: list[str]) -> str:
    """Run a command and return its stdout; raise when it cannot start or fails."""
    done = subprocess.run(
        command, capture_output=True, text=True, timeout=10, check=True
    )
    return done.stdout


def _reach(url: str, timeout: float = _REACH_TIMEOUT) -> bool:
    """True when a HEAD request to the address is answered, within ``timeout`` seconds in all.

    The socket timeout does not cover the name lookup, so the request runs in a daemon thread and
    is given up on (left to end by itself) when it has not answered in time.
    """
    request = urllib.request.Request(url, method="HEAD")
    answer: list[bool] = []

    def ask() -> None:
        try:
            with urllib.request.urlopen(request, timeout=timeout):
                answer.append(True)
        except Exception:
            answer.append(False)

    thread = Service(ask, name="doctor-reach")
    thread.start()
    thread.join(timeout)
    return bool(answer) and answer[0]


def check_uv(uv: str, run: Callable[[list[str]], str] = _run) -> Check:
    """The `uv` check, alone: the self-test (`nanoapp --self-test`) asks the same question."""
    try:
        out = run([uv, "--version"]).strip()
    except Exception as error:
        return Check("uv", "missing", "uv-missing", (uv, str(error)))
    return Check(
        "uv", "ok", "uv-found", (out.removeprefix("uv ").split(" ")[0] or out, uv)
    )


def _writable(folder: Path) -> str | None:
    """None when a temp file can be made and removed in the folder, else the reason.

    A folder not made yet is tested through its nearest existing parent; nothing is created.
    """
    probe = folder
    while not probe.exists() and probe != probe.parent:
        probe = probe.parent
    try:
        with tempfile.TemporaryFile(dir=probe):
            pass
    except OSError as error:
        return error.strerror or str(error)
    return None


def _check_folder(key: str, folder: Path) -> Check:
    why = _writable(folder)
    if why is None:
        return Check(f"folder:{key}", "ok", "folder-writable", (str(folder),))
    return Check(f"folder:{key}", "warning", "not-writable", (str(folder), why))


def _check_plugin(plugin: PluginInfo, system: str) -> list[Check]:
    state, code = _ENV_STATES.get(plugin.env_state, ("unknown", "env-unknown"))
    if plugin.env_cause == "not-prepared":  # loaded, its environment gone
        code = "env-not-prepared"
    elif code == "env-failed" and plugin.env_cause not in ("", "build-failed"):
        code = f"env-{plugin.env_cause}"  # the app words each cause
    details = (plugin.env_detail,) if plugin.env_detail else ()
    checks = [Check(f"env:{plugin.name}", state, code, details)]
    if system in plugin.systems:
        checks.append(
            Check(f"system:{plugin.name}", "ok", "system-declared", (system,))
        )
    else:
        checks.append(
            Check(
                f"system:{plugin.name}",
                "warning",
                "system-not-declared",
                (system, *plugin.systems),
            )
        )
    for name, why, url in plugin.requires:
        checks.append(
            Check(
                f"requires:{plugin.name}:{name}",
                "unknown",
                "requires-look",
                (name, why, url),
            )
        )
    return checks


def run_checks(
    *,
    uv: str,
    folders: Mapping[str, Path],
    plugins: Sequence[PluginInfo],
    system: str,
    which: Callable[[str], str | None] = shutil.which,
    run: Callable[[list[str]], str] = _run,
    reach: Callable[[str], bool] = _reach,
) -> list[Check]:
    """Every check, in order: uv, folders, plugins (by label), git, github.

    ``folders`` maps ``data``, ``settings`` and ``logs`` to their paths; ``system`` is
    ``windows``, ``linux`` or ``macos``.
    """
    checks = [check_uv(uv, run)]
    for key, folder in folders.items():
        checks.append(_check_folder(key, folder))
    for plugin in sorted(plugins, key=lambda p: (p.label.casefold(), p.name)):
        checks.extend(_check_plugin(plugin, system))
    if any(p.source_kind == "git" for p in plugins):
        found = which("git")
        if found:
            checks.append(Check("git", "ok", "git-found", (found,)))
        else:
            checks.append(Check("git", "missing", "git-missing"))
    if reach(GITHUB):
        checks.append(Check("github", "ok", "github-reachable", (GITHUB,)))
    else:
        checks.append(Check("github", "warning", "github-unreachable", (GITHUB,)))
    return checks


_MARKS = {
    "ok": "[ok]",
    "warning": "[warning]",
    "missing": "[missing]",
    "unknown": "[unknown]",
}


def report(
    checks: Sequence[Check],
    *,
    app_version: str,
    system: str,
    plugins: Sequence[PluginInfo],
) -> str:
    """Plain text for "Copy the report": versions, system, plugins and every check.

    Paths appear; nothing from the user's data does.
    """
    lines = [f"NanoApp {app_version}", f"System: {system}", "", "Plugins:"]
    for plugin in sorted(plugins, key=lambda p: (p.label.casefold(), p.name)):
        lines.append(
            f"- {plugin.label} ({plugin.name}), {plugin.source_kind}, {plugin.env_state}"
        )
    if not plugins:
        lines.append("- none")
    lines += ["", "Checks:"]
    for check in checks:
        text = f"{_MARKS.get(check.state, check.state)} {check.id}: {check.code}"
        if check.details:
            text += " (" + "; ".join(check.details) + ")"
        lines.append(text)
    return "\n".join(lines) + "\n"
