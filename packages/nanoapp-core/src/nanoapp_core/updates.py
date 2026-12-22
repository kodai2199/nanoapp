"""Updates (M7): is a newer release out, how this install updates, and the hand-over.

The release check asks GitHub at most once a day and never fails loudly: offline is not an error.
The hand-over is a small script the app starts and then quits; it waits for the app to end, runs
the installer, writes one line saying how it went and starts the app again. Every effect on the
outside (a web request, a process) is handed in or sits in a function the tests replace.
Standard library only.
"""

from __future__ import annotations

import dataclasses
import json
import os
import platform
import re
import shlex
import subprocess
import sys
import tomllib
import urllib.request
from collections.abc import Callable
from datetime import date
from pathlib import Path

from nanoapp_core.store import Store, read_json

REPO = "kodai2199/nanoapp"
WINGET_ID = "kodai2199.NanoApp"  # scripts/package_manifests.py PACKAGE_ID; tests/packaging/test_packages.py checks they agree
RELEASES_URL = f"https://api.github.com/repos/{REPO}/releases?per_page=30"
_TAG = re.compile(r"v[0-9]+(\.[0-9]+)*")
_VERSION = re.compile(r"[0-9]+(\.[0-9]+)*")
_HEADER = "== update to {} =="
_WAIT_SECONDS = 120
_WHEELS = ("nanoapp", "nanoapp-core", "nanoapp-sdk")
_REASON_LINES = 20
_KINDS = ("tool", "zip", "appimage", "brew", "aur", "winget")
_COMMANDS = {
    "brew": "brew upgrade nanoapp",
    "aur": "yay -Syu nanoapp-bin",
    "winget": f"winget upgrade {WINGET_ID}",
}


class UpdateError(Exception):
    """An update step failed. ``code`` names it for the screen, ``detail`` is plain text."""

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code
        self.detail = detail


@dataclasses.dataclass(frozen=True)
class Release:
    version: str
    tag: str
    url: str  # the release's web page


@dataclasses.dataclass(frozen=True)
class Install:
    kind: str  # "tool" | "zip" | "appimage" | "brew" | "aur" | "winget"


@dataclasses.dataclass(frozen=True)
class Outcome:
    ok: bool
    version: str
    reason: str  # on failure the last lines of the update log
    restored: bool | None = (
        None  # on failure: was the previous version put back; None otherwise
    )


# -- versions -------------------------------------------------------------------------------


def parse_version(text: str) -> tuple[int, ...] | None:
    """``"v0.7.0"`` or ``"0.7.0"`` as ``(0, 7, 0)``; None for anything else (pre-releases, and
    digits that are not ASCII, too). Compare versions through ``_key``: ``(1, 0)`` is ``(1, 0, 0)``."""
    text = text.strip()
    if text[:1] == "v":
        text = text[1:]
    if not _VERSION.fullmatch(text):
        return None
    return tuple(int(part) for part in text.split("."))


def _key(version: tuple[int, ...]) -> tuple[int, ...]:
    """``version`` without its trailing zeros, so that ``1.0`` and ``1.0.0`` compare equal."""
    parts = list(version)
    while len(parts) > 1 and parts[-1] == 0:
        parts.pop()
    return tuple(parts)


# -- release check (R8) -----------------------------------------------------------------------


def _get(url: str, accept: str, timeout: float) -> str:
    """One GET as the update check makes it: the same User-Agent for every ask of GitHub."""
    request = urllib.request.Request(
        url, headers={"Accept": accept, "User-Agent": "nanoapp-update-check"}
    )
    with urllib.request.urlopen(request, timeout=timeout) as reply:  # noqa: S310
        return reply.read().decode("utf-8")


def fetch_text(url: str, timeout: float = 5.0) -> str:
    """The text at ``url`` (the plugin index, M8.1); raises when it cannot."""
    return _get(url, "text/plain", timeout)


def fetch_releases(timeout: float = 5.0) -> list[dict]:
    """The latest releases of the repository from GitHub; raises when it cannot."""
    data = json.loads(_get(RELEASES_URL, "application/vnd.github+json", timeout))
    if not isinstance(data, list):
        raise ValueError("GitHub's answer is not a list of releases")
    return data


def newest(releases: list[dict]) -> Release | None:
    """The highest ``v<digits.dots>`` release that is neither a draft nor a pre-release."""
    best: tuple[tuple[int, ...], Release] | None = None
    for item in releases:
        if not isinstance(item, dict) or item.get("draft") or item.get("prerelease"):
            continue
        tag = item.get("tag_name")
        if not isinstance(tag, str) or not _TAG.fullmatch(tag):
            continue
        version = parse_version(tag)
        if version is None:
            continue
        url = item.get("html_url")
        release = Release(tag[1:], tag, url if isinstance(url, str) else "")
        if best is None or _key(version) > _key(best[0]):
            best = (version, release)
    return best[1] if best else None


def read_state(state_file: Path) -> dict:
    try:
        data = read_json(state_file)
    except OSError, ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def write_state(state_file: Path, state: dict) -> None:
    """Atomic (see ``Store.write``). A folder that cannot be written is ignored."""
    try:
        state_file.parent.mkdir(parents=True, exist_ok=True)
        Store(state_file, None).write(state)
    except OSError:
        pass


def state_text(state: dict, key: str) -> str:
    value = state.get(key)
    return value if isinstance(value, str) else ""


def check(
    state_file: Path,
    current: str,
    *,
    today: date,
    fetch: Callable[[], list[dict]] = fetch_releases,
) -> Release | None:
    """The newest release when it is newer than ``current`` and not dismissed, else None.

    Asks GitHub at most once a day (a day with an answer; a failed ask is tried again at the next
    start); any failure keeps the last answer and raises nothing.
    """
    state = read_state(state_file)
    if state_text(state, "day") != today.isoformat():
        try:
            found = newest(fetch())
        except (
            Exception
        ):  # offline, timeout, bad JSON: whatever it is, not the user's concern
            found = None
            failed = True
        else:
            failed = False
        if not failed:  # a failure does not use up the day: the next start asks again
            state["day"] = today.isoformat()
            state["version"] = found.version if found else ""
            state["tag"] = found.tag if found else ""
            state["url"] = found.url if found else ""
            write_state(state_file, state)
    version = state_text(state, "version")
    latest, mine = parse_version(version), parse_version(current)
    if latest is None or mine is None or _key(latest) <= _key(mine):
        return None
    dismissed = parse_version(state_text(state, "dismissed"))
    if dismissed is not None and _key(latest) <= _key(dismissed):
        return None
    return Release(version, state_text(state, "tag"), state_text(state, "url"))


def dismiss(state_file: Path, version: str) -> None:
    """Hide ``version`` until a newer one is out."""
    state = read_state(state_file)
    state["dismissed"] = version
    write_state(state_file, state)


# -- how this install updates (D12-D14, D16) ------------------------------------------------


def _in_winget_packages(folder: Path) -> bool:
    """winget unpacks a portable zip into ``...\\WinGet\\Packages\\<id>_<source>`` and cannot edit
    the zip's ``install.toml``: the folder's place is how a winget install is told from a plain zip."""
    names = [part.lower() for part in folder.parts]
    return any(pair == ("winget", "packages") for pair in zip(names, names[1:]))


def read_install(prefix: Path) -> Install:
    """Read ``install.toml`` in ``prefix`` or its parent; none, broken or unknown means ``tool``.

    The release has one zip per system, saying ``zip``. Homebrew and the AUR package rewrite the
    file when they install it; a ``zip`` that sits in winget's package folder is a ``winget``."""
    for folder in (prefix, prefix.parent):
        try:
            data = tomllib.loads((folder / "install.toml").read_text(encoding="utf-8"))
        except OSError, ValueError:
            continue
        kind = data.get("kind")
        if not isinstance(kind, str):
            section = data.get("install")
            kind = section.get("kind") if isinstance(section, dict) else None
        if kind == "zip" and _in_winget_packages(folder):
            kind = "winget"
        return Install(kind if kind in _KINDS else "tool")
    return Install("tool")


def how_to_update(install: Install) -> tuple[str, str]:
    """``("self", "")``: the app updates itself; ``("page", "")``: the user downloads the new zip or
    AppImage;
    ``("command", text)``: the user runs the package manager's command."""
    if install.kind in _COMMANDS:
        return "command", _COMMANDS[install.kind]
    if install.kind in ("zip", "appimage"):
        return "page", ""
    return "self", ""


# -- hand-over (D9, R9) -----------------------------------------------------------------------


def _get_text(url: str) -> str:
    with urllib.request.urlopen(url, timeout=30) as reply:  # noqa: S310
        return reply.read().decode("utf-8")


def prepare(
    release: Release,
    work: Path,
    *,
    current: str,
    fetch_text: Callable[[str], str] = _get_text,
) -> Path:
    """Download, while the app is still online, what installs ``release`` and what puts the
    running version ``current`` back, so a failed update can be undone: into ``work``,
    ``constraints.txt`` and ``requirements.txt`` (the release's ``install-requirements.txt``)
    of ``release``, and ``previous-constraints.txt`` and ``previous-requirements.txt`` of
    ``current``. Returns the path of ``constraints.txt``; ``requirements.txt`` is beside it
    (``install_command`` reads both).

    Raises ``UpdateError`` ``no-constraints`` when the running version cannot be put back, or a
    file of the new release cannot be had (or its requirements lack a wheel of ``nanoapp``,
    ``nanoapp-core`` or ``nanoapp-sdk``).
    """
    if parse_version(current) is None:
        raise UpdateError(
            "no-constraints", f"the running version {current!r} is not a release"
        )
    previous_tag = "v" + current.strip().removeprefix("v")
    for tag, prefix, code in (
        (previous_tag, "previous-", "no-constraints"),
        (release.tag, "", "no-constraints"),
    ):
        _download(
            tag,
            "install-requirements.txt",
            work / f"{prefix}requirements.txt",
            fetch_text,
            code,
        )
        _check_requirements(work / f"{prefix}requirements.txt", code)
        _download(
            tag, "constraints.txt", work / f"{prefix}constraints.txt", fetch_text, code
        )
    return work / "constraints.txt"


def _check_requirements(path: Path, code: str) -> None:
    try:
        read_requirements(path)
    except UpdateError as exc:
        raise UpdateError(code, exc.detail) from exc


def _download(
    tag: str,
    name: str,
    target: Path,
    fetch_text: Callable[[str], str],
    code: str,
) -> Path:
    url = f"https://github.com/{REPO}/releases/download/{tag}/{name}"
    try:
        text = fetch_text(url)
        if not text.strip():
            raise ValueError("the file is empty")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    except Exception as exc:
        raise UpdateError(code, f"{url}: {exc}") from exc
    return target


def read_requirements(path: Path) -> tuple[str, str, str]:
    """The ``nanoapp``, ``nanoapp-core`` and ``nanoapp-sdk`` lines of an
    ``install-requirements.txt`` (``<name> @ <wheel url>``, one each).

    Raises ``UpdateError`` ``no-constraints`` when the file cannot be read or lacks one.
    """
    try:
        rows = path.read_text(encoding="utf-8-sig").splitlines()
    except OSError as exc:
        raise UpdateError("no-constraints", f"{path}: {exc}") from exc
    found: dict[str, str] = {}
    for row in rows:
        row = row.strip()
        name, _, url = row.partition("@")
        if row and not row.startswith("#") and url.strip():
            found.setdefault(name.strip(), row)
    missing = [name for name in _WHEELS if name not in found]
    if missing:
        raise UpdateError(
            "no-constraints", f"{path} has no line for {', '.join(missing)}"
        )
    return found["nanoapp"], found["nanoapp-core"], found["nanoapp-sdk"]


def current_system() -> str:
    return {"Windows": "windows", "Darwin": "macos"}.get(platform.system(), "linux")


def install_command(uv: str, requirements: Path, constraints: Path) -> list[str]:
    """The installer's update step: the release's wheels (``install-requirements.txt``, the
    ``nanoapp`` line as the main requirement, the others ``--with``) under its constraints."""
    app, core, sdk = read_requirements(requirements)
    return [
        uv,
        "tool",
        "install",
        "--python",
        "3.14",
        "--force",
        "--constraints",
        str(constraints),
        app,
        "--with",
        core,
        "--with",
        sdk,
    ]


_PS_QUOTES = (
    "'\u2018\u2019\u201a\u201b"  # PowerShell reads all of these as a single quote
)


def _ps(text: str) -> str:
    """``text`` as a PowerShell single-quoted string: every quote character doubled."""
    return "'" + "".join(c + c if c in _PS_QUOTES else c for c in text) + "'"


def _powershell(
    pid: int,
    install: list[str],
    restore: list[str],
    launch: list[str],
    logs: Path,
    version: str,
    wait: int,
) -> str:
    log = _ps(str(logs / "update.log"))
    outcome = _ps(str(logs / "update-outcome.txt"))
    args = subprocess.list2cmdline(launch[1:])
    start = f"Start-Process -FilePath {_ps(launch[0])}"
    if args:
        start += f" -ArgumentList {_ps(args)}"

    def run(command: list[str], into: str) -> list[str]:
        return [
            f"{into} = 1",
            "try {",
            f"    & {' '.join(_ps(a) for a in command)} 2>&1 |",
            '        ForEach-Object { "$_" } |',
            f"        Out-File -FilePath {log} -Append -Encoding utf8",
            f"    {into} = $LASTEXITCODE",
            "} catch {",
            f'    "$_" | Out-File -FilePath {log} -Append -Encoding utf8',
            "}",
        ]

    return "\n".join(
        [
            "$ErrorActionPreference = 'Continue'",
            f"Wait-Process -Id {pid} -Timeout {wait} -ErrorAction SilentlyContinue",
            f"New-Item -ItemType Directory -Force -Path {_ps(str(logs))} | Out-Null",
            f"if (Get-Process -Id {pid} -ErrorAction SilentlyContinue) {{",
            f"    Set-Content -Path {outcome} -Value {_ps('skipped ' + version + ' busy')} -Encoding ascii",
            "    exit",
            "}",
            f"{_ps(_HEADER.format(version))} | Out-File -FilePath {log} -Append -Encoding utf8",
            *run(install, "$code"),
            "if ($code -eq 0) {",
            f"    $line = {_ps('ok ' + version)}",
            "} else {",
            *("    " + row for row in run(restore, "$back")),
            "    if ($back -eq 0) { $word = 'restored' } else { $word = 'not-restored' }",
            f"    $line = {_ps('failed ' + version + ' ')} + $code + ' ' + $word",
            "}",
            f"Set-Content -Path {outcome} -Value $line -Encoding ascii",
            "try {",
            f"    {start}",
            "} catch {",
            f'    "$_" | Out-File -FilePath {log} -Append -Encoding utf8',
            "}",
            "",
        ]
    )


def _shell(
    pid: int,
    install: list[str],
    restore: list[str],
    launch: list[str],
    logs: Path,
    version: str,
    wait: int,
) -> str:
    log = shlex.quote(str(logs / "update.log"))
    outcome = shlex.quote(str(logs / "update-outcome.txt"))
    failed = shlex.quote("failed " + version)
    return "\n".join(
        [
            "#!/bin/sh",
            "n=0",
            f"while kill -0 {pid} 2>/dev/null && [ $n -lt {wait} ]; do",
            "    sleep 1",
            "    n=$((n + 1))",
            "done",
            f"mkdir -p {shlex.quote(str(logs))}",
            f"if kill -0 {pid} 2>/dev/null; then",
            f"    echo {shlex.quote('skipped ' + version + ' busy')} > {outcome}",
            "    exit 0",
            "fi",
            f"echo {shlex.quote(_HEADER.format(version))} >> {log}",
            f"{shlex.join(install)} >> {log} 2>&1",
            "code=$?",
            'if [ "$code" -eq 0 ]; then',
            f"    echo {shlex.quote('ok ' + version)} > {outcome}",
            "else",
            f"    {shlex.join(restore)} >> {log} 2>&1",
            "    back=$?",
            '    if [ "$back" -eq 0 ]; then word=restored; else word=not-restored; fi',
            f'    echo {failed} "$code" "$word" > {outcome}',
            "fi",
            f"{shlex.join(launch)} </dev/null >/dev/null 2>&1 &",
            "",
        ]
    )


def write_handover(
    *,
    work: Path,
    pid: int,
    install: list[str],
    restore: list[str],
    launch: list[str],
    logs: Path,
    version: str,
    system: str | None = None,
    wait_seconds: int = _WAIT_SECONDS,
) -> Path:
    """Write the hand-over script into ``work`` and return its path (not started).

    The script waits up to ``wait_seconds`` for the app (``pid``) to end; if it is still there it
    installs nothing, relaunches nothing and says ``skipped <version> busy``. When ``install``
    fails the script runs ``restore`` and the outcome line says whether it worked. Each run starts
    its part of the log with a ``== update to <version> ==`` line.
    """
    system = system or current_system()
    work.mkdir(parents=True, exist_ok=True)
    if system == "windows":
        script = work / "update.ps1"
        # A byte-order mark so Windows PowerShell 5.1 reads non-ASCII paths as UTF-8.
        script.write_text(
            _powershell(pid, install, restore, launch, logs, version, wait_seconds),
            encoding="utf-8-sig",
            newline="\r\n",
        )
    else:
        script = work / "update.sh"
        script.write_text(
            _shell(pid, install, restore, launch, logs, version, wait_seconds),
            encoding="utf-8",
            newline="\n",
        )
        script.chmod(0o755)
    return script


def start_handover(script: Path) -> None:
    """Start the script so that it outlives the app."""
    if sys.platform == "win32":
        command = [
            "powershell",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-WindowStyle",
            "Hidden",
            "-File",
            str(script),
        ]
        # A console of its own, hidden: PowerShell with no console at all (DETACHED_PROCESS) ends
        # before running a line. Leaving the app's job lets the script survive the app being
        # closed; a job that forbids it is retried.
        flags = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
        attempts: list[dict] = [
            {"creationflags": flags | subprocess.CREATE_BREAKAWAY_FROM_JOB},
            {"creationflags": flags},
        ]
    else:
        command = ["/bin/sh", str(script)]
        attempts = [{"start_new_session": True}]
    for number, extra in enumerate(attempts, 1):
        try:
            subprocess.Popen(
                command,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                close_fds=True,
                **extra,
            )
        except OSError:
            if number == len(attempts):
                raise
        else:
            return


# -- at the next start ------------------------------------------------------------------------


def read_outcome(logs: Path) -> Outcome | None:
    """How the last hand-over went, told once: the file is renamed to ``update-outcome.read``
    once it has been understood (a line that does not parse is left where it is)."""
    path = logs / "update-outcome.txt"
    try:
        words = path.read_text(encoding="utf-8-sig").split()
    except OSError, ValueError:
        return None
    outcome = _parse_outcome(words, logs)
    if outcome is not None:
        try:
            os.replace(path, path.with_suffix(".read"))
        except OSError:
            pass
    return outcome


def _parse_outcome(words: list[str], logs: Path) -> Outcome | None:
    if len(words) == 2 and words[0] == "ok":
        return Outcome(True, words[1], "")
    if len(words) == 3 and words[0] == "skipped" and words[2] == "busy":
        return Outcome(False, words[1], "the app did not close", None)
    restored = {"restored": True, "not-restored": False}
    if (
        words[:1] == ["failed"]
        and len(words) in (3, 4)
        and words[2].lstrip("-").isdigit()
        and (len(words) == 3 or words[3] in restored)
    ):
        return Outcome(
            False,
            words[1],
            _last_run_tail(logs),
            restored.get(words[3]) if len(words) == 4 else None,
        )
    return None


def _last_run_tail(logs: Path) -> str:
    """The last lines of the update log, from the header of the last run on."""
    try:
        text = (logs / "update.log").read_text(encoding="utf-8-sig", errors="replace")
    except OSError:
        return ""
    lines = text.splitlines()
    for number in range(len(lines) - 1, -1, -1):
        if lines[number].strip().startswith("== update to ") and lines[
            number
        ].strip().endswith(" =="):
            lines = lines[number + 1 :]
            break
    return "\n".join(lines[-_REASON_LINES:])
