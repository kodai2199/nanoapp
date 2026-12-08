"""The icons of an installed NanoApp: ``nanoapp --shortcuts`` makes them, ``--shortcuts remove`` takes them away.

Linux gets a ``.desktop`` entry in the application menu, macOS an app in ``~/Applications`` and Windows a
``NanoApp.lnk`` on the Desktop and in the Start menu (Q7 a). Every folder is a parameter, so tests run in
temporary folders; nothing generated is committed, the icon files are rendered from `brand/mark.svg`.
"""

from __future__ import annotations

import base64
import os
import plistlib
import shlex
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from nanoapp import __version__, logo

__all__ = [
    "BUNDLE_ID",
    "Folders",
    "default_folders",
    "launcher",
    "make",
    "powershell_script",
    "refusal",
    "remove",
    "system_name",
]

BUNDLE_ID = "io.github.kodai2199.nanoapp"
_NAME = "NanoApp"
_SYSTEMS = ("linux", "macos", "windows")
_ICO_SIZE = 256
_ICNS_SIZE = 512
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)  # no console flashes up


@dataclass(frozen=True)
class Folders:
    """Where each system's icons go.

    ``menu``: the folder of the menu entry (Linux ``applications``, macOS ``~/Applications``, Windows
    Start menu ``Programs``). ``desktop``: the Desktop, Windows only. ``icons``: where the icon file lives
    (Linux ``.../hicolor/scalable/apps``, Windows the app's own icon folder); macOS keeps it in the app.
    """

    menu: Path
    desktop: Path | None = None
    icons: Path | None = None


def system_name(platform: str | None = None) -> str:
    """``linux``, ``macos`` or ``windows`` for a ``sys.platform`` value (this one when omitted)."""
    platform = sys.platform if platform is None else platform
    if platform == "win32":
        return "windows"
    if platform == "darwin":
        return "macos"
    return "linux"


def refusal() -> str | None:
    """Why no icon is made here (one line), or None: a zip install makes none."""
    from nanoapp_core import updates

    kind = updates.read_install(Path(sys.prefix)).kind
    if kind == "zip":
        return "a zip install makes no icons: start NanoApp from where you unpacked it"
    if kind == "appimage" and _appimage() is None:
        return (
            "an unpacked AppImage makes no icons: start NanoApp from its .AppImage file"
        )
    return None


def _appimage() -> Path | None:
    """The .AppImage file this app was started from (its runtime sets ``$APPIMAGE``), else None.
    Only in an AppImage install: another AppImage (a terminal, an editor) passes its own on."""
    from nanoapp_core import updates

    if updates.read_install(Path(sys.prefix)).kind != "appimage":
        return None
    path = os.environ.get("APPIMAGE", "")
    return Path(path) if path and Path(path).is_file() else None


def launcher() -> Path:
    """What an icon starts: in an AppImage the .AppImage file itself (its mount moves on every start);
    else ``nanoapp-gui`` (no console on Windows) beside this interpreter, else ``nanoapp`` there or on
    the PATH, else this interpreter itself (run with ``-m nanoapp``)."""
    image = _appimage()
    if image is not None:
        return image
    suffix = ".exe" if sys.platform == "win32" else ""
    folder = Path(sys.executable).parent
    scripts = [folder]
    if sys.platform == "win32":
        scripts.append(Path(sys.prefix) / "Scripts")
    for name in ("nanoapp-gui", "nanoapp"):
        for where in scripts:
            found = where / (name + suffix)
            if found.is_file():
                return found
    on_path = shutil.which("nanoapp")
    if on_path:
        return Path(on_path)
    return Path(sys.executable)


def _command(launcher: Path, posix: bool = False) -> list[str]:
    """The launcher as a command: the interpreter itself needs ``-m nanoapp``. ``posix``: a
    path with ``/`` (Linux and macOS files), whichever system writes them."""
    path = launcher.as_posix() if posix else str(launcher)
    if launcher.stem.lower().startswith("python"):
        return [path, "-m", "nanoapp"]
    return [path]


def _home() -> Path:
    return Path.home()


def default_folders(system: str) -> Folders:
    """The real folders of this user on ``system``; nothing is created."""
    home = _home()
    if system == "linux":
        env = os.environ.get("XDG_DATA_HOME", "")
        data = (
            Path(env) if env and Path(env).is_absolute() else home / ".local" / "share"
        )
        return Folders(
            menu=data / "applications",
            icons=data / "icons" / "hicolor" / "scalable" / "apps",
        )
    if system == "macos":
        return Folders(menu=home / "Applications")
    if system == "windows":
        local = os.environ.get("LOCALAPPDATA", "")
        data = Path(local) if local else home / "AppData" / "Local"
        desktop, programs = _windows_known_folders()
        return Folders(
            menu=programs
            or Path(os.environ.get("APPDATA") or home / "AppData" / "Roaming")
            / "Microsoft"
            / "Windows"
            / "Start Menu"
            / "Programs",
            desktop=desktop or home / "Desktop",
            icons=data / _NAME / "Icons",
        )
    raise ValueError(f"unknown system {system!r}")


def _windows_known_folders() -> tuple[Path | None, Path | None]:
    """The Desktop and Start menu Programs folders as Windows names them; None off Windows."""
    if sys.platform != "win32":
        return None, None
    script = "[Environment]::GetFolderPath('Desktop'); [Environment]::GetFolderPath('Programs')"
    try:
        done = subprocess.run(
            _powershell(script),
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
            creationflags=_NO_WINDOW,
        )
    except OSError, subprocess.SubprocessError:
        return None, None
    lines = [line.strip() for line in done.stdout.splitlines() if line.strip()]
    if done.returncode != 0 or len(lines) != 2:
        return None, None
    return Path(lines[0]), Path(lines[1])


# --- the icon files ----------------------------------------------------------------------------


def _render(target: Path, kind: str, size: int) -> None:
    """Write the brand mark as ``kind`` (``ico`` or ``icns``), ``size`` pixels square."""
    from PySide6.QtCore import QByteArray
    from PySide6.QtGui import QImage, QImageWriter, QPainter
    from PySide6.QtSvg import QSvgRenderer

    renderer = QSvgRenderer(str(logo.BRAND_DIR / "mark.svg"))
    image = QImage(size, size, QImage.Format.Format_ARGB32)
    image.fill(0)
    painter = QPainter(image)
    renderer.render(painter)
    painter.end()
    target.parent.mkdir(parents=True, exist_ok=True)
    writer = QImageWriter(str(target), QByteArray(kind.encode()))
    if not writer.write(image):
        raise OSError(f"could not write {target}: {writer.errorString()}")


def _text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


# --- make and remove ---------------------------------------------------------------------------


def make(*, system: str, launcher: Path, folders: Folders) -> list[Path]:
    """Make the icons of ``system`` in ``folders``, over any made before; the files written."""
    if system == "linux":
        return _make_linux(launcher, folders)
    if system == "macos":
        return _make_macos(launcher, folders)
    if system == "windows":
        return _make_windows(launcher, folders)
    raise ValueError(f"unknown system {system!r}")


def remove(*, system: str, folders: Folders) -> list[Path]:
    """Take away what `make` made; the paths removed (a macOS app counts as one)."""
    if system == "linux":
        found = [_desktop_file(folders), _linux_icon(folders)]
    elif system == "macos":
        found = [_bundle(folders)]
    elif system == "windows":
        found = [*_links(folders), _windows_icon(folders)]
    else:
        raise ValueError(f"unknown system {system!r}")
    gone: list[Path] = []
    for path in found:
        if path.is_dir() and not path.is_symlink():  # a link to an app: unlinked only
            shutil.rmtree(path)
        elif path.exists() or path.is_symlink():
            os.remove(path)
        else:
            continue
        gone.append(path)
    return gone


def _need(folder: Path | None, what: str) -> Path:
    if folder is None:
        raise ValueError(f"no {what} folder given")
    return folder


# Linux


def _desktop_file(folders: Folders) -> Path:
    return folders.menu / "nanoapp.desktop"


def _linux_icon(folders: Folders) -> Path:
    return _need(folders.icons, "icons") / "nanoapp.svg"


def _desktop_quote(argument: str) -> str:
    """One argument of an ``Exec`` line: double-quoted, the characters the format reserves escaped
    (once for the quoting, once more for the string the file is)."""
    inner = "".join(
        "\\" + char if char in '"`$\\' else char for char in argument
    ).replace("%", "%%")
    return '"' + inner.replace("\\", "\\\\") + '"'


def _make_linux(launcher: Path, folders: Folders) -> list[Path]:
    icon = _linux_icon(folders)
    icon.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(logo.BRAND_DIR / "mark.svg", icon)
    entry = _desktop_file(folders)
    # the app sets no window class of its own, so there is no StartupWMClass to match
    _text(
        entry,
        "\n".join(
            [
                "[Desktop Entry]",
                "Type=Application",
                f"Name={_NAME}",
                "Comment=Lab work: instruments, experiments and analyses",
                "Exec="
                + " ".join(
                    _desktop_quote(arg) for arg in _command(launcher, posix=True)
                ),
                f"Icon={icon.resolve()}",
                "Categories=Science;Education;",
                "Terminal=false",
                "",
            ]
        ),
    )
    return [icon, entry]


# macOS


def _bundle(folders: Folders) -> Path:
    return folders.menu / f"{_NAME}.app"


def _make_macos(launcher: Path, folders: Folders) -> list[Path]:
    bundle = _bundle(folders)
    contents = bundle / "Contents"
    plist = contents / "Info.plist"
    script = contents / "MacOS" / _NAME
    icon = contents / "Resources" / f"{_NAME}.icns"
    for path in (plist, script, icon):
        path.parent.mkdir(parents=True, exist_ok=True)
    plist.write_bytes(
        plistlib.dumps(
            {
                "CFBundleName": _NAME,
                "CFBundleDisplayName": _NAME,
                "CFBundleIdentifier": BUNDLE_ID,
                "CFBundleExecutable": _NAME,
                "CFBundleIconFile": _NAME,
                "CFBundlePackageType": "APPL",
                "CFBundleShortVersionString": __version__,
                "CFBundleVersion": __version__,
            }
        )
    )
    command = " ".join(shlex.quote(arg) for arg in _command(launcher, posix=True))
    _text(script, f'#!/bin/sh\nexec {command} "$@"\n')
    script.chmod(0o755)
    _render(icon, "icns", _ICNS_SIZE)
    return [plist, script, icon]


# Windows


def _links(folders: Folders) -> list[Path]:
    return [
        _need(folders.desktop, "desktop") / f"{_NAME}.lnk",
        folders.menu / f"{_NAME}.lnk",
    ]


def _windows_icon(folders: Folders) -> Path:
    return _need(folders.icons, "icons") / f"{_NAME}.ico"


# PowerShell reads these as a single quote too: each is doubled inside '...'
_SINGLE_QUOTES = "'\u2018\u2019\u201a\u201b"


def _quoted(text: object) -> str:
    """`text` as a PowerShell single-quoted string."""
    return "'" + "".join(c * 2 if c in _SINGLE_QUOTES else c for c in str(text)) + "'"


def powershell_script(
    links: list[Path], launcher: Path, icon: Path, version: str = __version__
) -> str:
    """The PowerShell text that makes each ``.lnk`` in ``links`` start ``launcher`` with ``icon``."""
    command = _command(launcher)
    target = Path(command[0])
    if target.stem.lower() == "python":  # a shortcut must not open a console window
        pythonw = target.with_name("pythonw" + target.suffix)
        if pythonw.is_file():
            target = pythonw
    lines = [
        "$ErrorActionPreference = 'Stop'",
        "$shell = New-Object -ComObject WScript.Shell",
    ]
    for link in links:
        lines += [
            f"$link = $shell.CreateShortcut({_quoted(link)})",
            f"$link.TargetPath = {_quoted(target)}",
            f"$link.Arguments = {_quoted(subprocess.list2cmdline(command[1:]))}",
            f"$link.WorkingDirectory = {_quoted(target.parent)}",
            f"$link.IconLocation = {_quoted(f'{icon},0')}",
            f"$link.Description = {_quoted(f'{_NAME} {version}')}",
            "$link.Save()",
        ]
    return "\n".join(lines) + "\n"


def _powershell(script: str) -> list[str]:
    encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    return [
        "powershell.exe",
        "-NoProfile",
        "-NonInteractive",
        "-ExecutionPolicy",
        "Bypass",
        "-EncodedCommand",
        encoded,
    ]


def _run_powershell(script: str) -> None:
    done = subprocess.run(
        _powershell(script),
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
        creationflags=_NO_WINDOW,
    )
    if done.returncode != 0:
        lines = [line for line in done.stderr.splitlines() if line.strip()]
        raise OSError(
            lines[0] if lines else f"PowerShell stopped with {done.returncode}"
        )


def _make_windows(launcher: Path, folders: Folders) -> list[Path]:
    icon = _windows_icon(folders)
    _render(icon, "ico", _ICO_SIZE)
    links = _links(folders)
    for link in links:
        link.parent.mkdir(parents=True, exist_ok=True)
    _run_powershell(powershell_script(links, launcher, icon))
    return [icon, *links]
