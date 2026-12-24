"""Build the self-contained zip of one system (M7 R12; plan D12).

uv run python scripts/build_zip.py --out DIR [--wheels DIR] [--sdk-base URL] [--constraints FILE] [--no-trim]

Writes `DIR/NanoApp-<version>-<windows|macos|linux>-<arch>.zip`. Unzipped anywhere, it runs with no network
and no install rights, and still runs after its folder is moved. At the top of the zip:

    python/       a Python 3.14 from uv's standalone builds
    app/          a venv on that Python with the release's wheels, locked versions (`install-requirements.txt`
                  and `constraints.txt`, as the install scripts use them), Qt trimmed (below). On Windows there
                  is no `app/`: the wheels go into `python/` itself (see `app_folder`)
    uv(.exe)      the uv that built it, for plugin environments added later
    envs/         the shipped plugins' environments, built here, named as `nanoapp_core.environments.env_path`
    install.toml  `kind = "zip"`: environments inside, the update line links the release page
    launcher      Windows `NanoApp.exe`, macOS `NanoApp.command`, Linux `nanoapp`

A venv holds absolute paths: `home` in `pyvenv.cfg`, the interpreter symlinks and the editable `.pth` lines.
`relocate` rewrites them so the folder can move (see there for what each system needs). The Windows launchers
(`python/Scripts/*.exe`, `NanoApp.exe`) keep the Python path relative to their own folder (`point_launchers`).
The wheels come from `scripts/build_release.py` unless `--wheels` names a folder that already holds them.
A zip that is released needs `--sdk-base`, the release's download address: new plugins take their SDK there.

Qt trim: PySide6 keeps its parts except `DENY`, which the app never loads (modules, their QML modules, Python
bindings and plugins, Qt's tool executables, translations other than English and Italian). The script reads
what the app imports and stops if that touches the deny list.
"""

from __future__ import annotations

import argparse
import ast
import os
import platform
import re
import shutil
import stat
import struct
import subprocess
import sys
import tomllib
import zipfile
from collections.abc import Callable, Iterator, Sequence
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_release  # noqa: E402

REPO = Path(__file__).resolve().parent.parent
WINDOWS = sys.platform == "win32"
PYTHON_REQUEST = "3.14"
KEEP_LANGUAGES = ("en", "it")

# Qt module names (after `Qt`/`Qt6`) the app never loads; a name matches by prefix, so `Pdf` takes
# `PdfQuick` and `PdfWidgets`, `3D` takes `3DCore`, `Quick3D` takes `Quick3DRuntimeRender`.
DENY = (
    "3D",
    "Quick3D",
    "WebEngine",
    "WebView",
    "Designer",
    "Multimedia",
    "Pdf",
    "Location",
    "Positioning",
    "Charts",
    "DataVisualization",
    "Graphs",
    "VirtualKeyboard",
    "WaylandCompositor",
    "Sensors",
    "SerialBus",
    "SerialPort",
    "RemoteObjects",
    "Scxml",
    "StateMachine",
    "TextToSpeech",
    "Lottie",
    "Help",
    "SpatialAudio",
    "Bluetooth",
    "Nfc",
    "NetworkAuth",
    "HttpServer",
    "WebSockets",
)
# QML modules that sit inside a kept one (`QtQuick/VirtualKeyboard`) or carry no `Qt` prefix.
DENY_QML_NESTED = ("VirtualKeyboard", "Pdf", "Scene2D", "Scene3D", "StateMachine")
# Plugin folders (`Qt/plugins/<name>`) of the denied modules.
DENY_PLUGIN_FOLDERS = (
    "multimedia",
    "position",
    "sensors",
    "sensorgestures",
    "sceneparsers",
    "geometryloaders",
    "renderers",
    "renderplugins",
    "texttospeech",
    "virtualkeyboard",
    "webview",
    "designer",
    "canbus",
    "assetimporters",
    "scxmldatamodel",
)
# Qt's tool executables and their `pyside6-*` entry points: the app compiles no `.ui`, resource or QML at run time.
DENY_TOOLS = (
    "designer",
    "linguist",
    "assistant",
    "lupdate",
    "lrelease",
    "qmlls",
    "qmllint",
    "qmlformat",
    "qmlimportscanner",
    "qmltyperegistrar",
    "qmlcachegen",
    "balsam",
    "balsamui",
    "svgtoqml",
    "qtdiag",
)

_MODULE = re.compile(r"^(?:lib)?qt6?(?P<module>[a-z0-9]+?)(?:[._].*)?$", re.IGNORECASE)
_MODULE_JSON = re.compile(r"^(?:qt6?)?(?P<module>[a-z0-9]+)\.json$", re.IGNORECASE)
_TRANSLATION = re.compile(r"_(?P<lang>[a-z]{2,3})(?:_[A-Za-z]+)?\.qm$")
_SYSTEMS = {"win32": "windows", "darwin": "macos"}
_ARCHES = {"amd64": "x86_64", "x86_64": "x86_64", "arm64": "arm64", "aarch64": "arm64"}


def _run(
    command: Sequence[str | Path],
    what: str,
    *,
    cwd: Path | None = None,
    env: dict[str, str] | None = None,
) -> None:
    done = subprocess.run(
        [str(part) for part in command], cwd=cwd, env=env, check=False
    )
    if done.returncode != 0:
        raise SystemExit(f"{what} failed (exit {done.returncode})")


def system() -> str:
    return _SYSTEMS.get(sys.platform, "linux")


def arch() -> str:
    machine = platform.machine().lower()
    return _ARCHES.get(machine, machine)


def zip_name(version: str) -> str:
    return f"NanoApp-{version}-{system()}-{arch()}.zip"


def venv_python(venv: Path) -> Path:
    return venv / ("Scripts/python.exe" if WINDOWS else "bin/python")


def app_folder(root: Path) -> Path:
    """The environment of the app in the zip ``root``: the venv `app`, but on Windows the bundled
    Python itself, as a venv's `python.exe` reads an absolute `home` that a move makes stale."""
    return root / ("python" if WINDOWS else "app")


def app_interpreter(root: Path) -> Path:
    """The interpreter that runs the app in the zip ``root``."""
    if WINDOWS:
        return root / "python" / "python.exe"
    return venv_python(root / "app")


def folder_size(path: Path) -> int:
    """Bytes of the files under ``path`` (a symlink counts as itself)."""
    if path.is_symlink() or path.is_file():
        return path.lstat().st_size
    total = 0
    for root, _, names in os.walk(path):
        for name in names:
            try:
                total += (Path(root) / name).lstat().st_size
            except OSError:
                pass
    return total


def megabytes(size: int) -> str:
    return f"{size / 1_000_000:.1f} MB"


# -- the Qt trim ---------------------------------------------------------------------------------


def python_qt_modules(source: str) -> set[str]:
    """The Qt modules a Python source imports from PySide6, as ``Core`` for ``QtCore``.

    Read with ``ast``: ``import PySide6.QtCore``, ``from PySide6.QtCore import X`` and
    ``from PySide6 import QtCore, QtGui`` (also parenthesised, over several lines, aliased).
    """
    found: set[str] = set()

    def add(name: str) -> None:
        if name.startswith("Qt") and len(name) > 2:
            found.add(name[2:])

    try:
        tree = ast.parse(source)
    except SyntaxError:
        return found
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                parts = alias.name.split(".")
                if parts[0] == "PySide6" and len(parts) > 1:
                    add(parts[1])
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            parts = node.module.split(".")
            if parts[0] != "PySide6":
                continue
            if len(parts) > 1:
                add(parts[1])
            else:
                for alias in node.names:
                    add(alias.name)
    return found


def imported_qt_modules(root: Path) -> set[str]:
    """The Qt modules the app names: `import Qt...` in its QML and PySide6's in its Python."""
    found: set[str] = set()
    qml = re.compile(r"^\s*import\s+Qt(\w*)", re.MULTILINE)
    for base in (root / "src" / "nanoapp", root / "packages" / "nanoapp-core" / "src"):
        for path in base.rglob("*"):
            if path.suffix not in (".qml", ".py") or not path.is_file():
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
            if path.suffix == ".qml":
                found.update(match for match in qml.findall(text) if match)
            else:
                found.update(python_qt_modules(text))
    return found


def check_imports(modules: set[str]) -> None:
    """Stop when the app names a module the deny list would remove."""
    clash = sorted(m for m in modules if denied(m))
    if clash:
        raise SystemExit(
            f"the app imports Qt modules the zip would trim: {', '.join(clash)}"
        )


def denied(module: str) -> bool:
    low = module.lower()
    return any(low.startswith(name.lower()) for name in DENY)


def _module_of(name: str) -> str | None:
    match = _MODULE.match(name) or _MODULE_JSON.match(name)
    return match.group("module") if match else None


def _remove(path: Path) -> None:
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path)
    else:
        path.unlink()


def _qt_trim_reason(path: Path, parent_names: tuple[str, ...]) -> str | None:
    """Why ``path`` goes (a group name for the report), None when it stays."""
    name = path.name
    low = name.lower()
    if parent_names and parent_names[-1] == "plugins" and low in DENY_PLUGIN_FOLDERS:
        return f"plugins/{low}"
    if "qml" in parent_names and (
        name in DENY_QML_NESTED or (path.is_dir() and _qt_prefixed_denied(name))
    ):
        return f"qml/{name}"
    # CMake's object files left in a QML module (`Qt/labs/assetdownloader/objects-Debug/...cpp.obj`):
    # nothing loads them, and their paths pass Windows' 260 characters under winget's folder.
    if "qml" in parent_names and path.is_dir() and low.startswith("objects-"):
        return "qml build objects"
    if "platforminputcontexts" in parent_names and "virtualkeyboard" in low:
        return "VirtualKeyboard"
    stem = low[:-4] if low.endswith(".exe") else low
    if stem in DENY_TOOLS or (stem.startswith("pyside6-") and stem[8:] in DENY_TOOLS):
        return f"tool {stem}"
    if low.endswith(".qm"):
        match = _TRANSLATION.search(name)
        if match and match.group("lang") not in KEEP_LANGUAGES:
            return "translations"
        return None
    module = _module_of(name)
    if module is not None and denied(module):
        return f"Qt{module.split('_')[0]}"
    return None


def _qt_prefixed_denied(name: str) -> bool:
    return name.startswith("Qt") and denied(name[2:])


def _walk(root: Path) -> Iterator[tuple[Path, tuple[str, ...]]]:
    """Every entry under ``root`` with the names of the folders it is in (``root`` included); a folder
    the caller removed after it was yielded is not entered."""
    pending = [(root, (root.name,))]
    while pending:
        folder, names = pending.pop()
        for entry in sorted(folder.iterdir()):
            yield entry, names
            if entry.is_dir() and not entry.is_symlink() and entry.exists():
                pending.append((entry, (*names, entry.name)))


def trim_qt(pyside: Path, *, dry_run: bool = False) -> dict[str, int]:
    """Remove the denied parts of the PySide6 folder ``pyside``; returns bytes removed per group."""
    removed: dict[str, int] = {}
    walker = _walk(pyside)
    for path, parents in walker:
        if not path.exists() and not path.is_symlink():
            continue
        reason = _qt_trim_reason(path, parents)
        if reason is None:
            continue
        removed[reason] = removed.get(reason, 0) + folder_size(path)
        if not dry_run:
            _remove(path)
    return removed


def trim_environment(app: Path) -> dict[str, int]:
    """Trim the PySide6 of the venv ``app`` and its `pyside6-*` tool entry points."""
    removed: dict[str, int] = {}
    for pyside in sorted(app.glob("**/site-packages/PySide6")):
        for key, size in trim_qt(pyside).items():
            removed[key] = removed.get(key, 0) + size
    scripts = app / ("Scripts" if WINDOWS else "bin")
    for path in sorted(scripts.glob("pyside6-*")) if scripts.is_dir() else []:
        stem = path.stem if WINDOWS else path.name
        if stem[len("pyside6-") :] in DENY_TOOLS:
            removed[f"tool {stem}"] = removed.get(f"tool {stem}", 0) + folder_size(path)
            _remove(path)
    return removed


# -- relocation -----------------------------------------------------------------------------------


def _venvs(root: Path) -> list[Path]:
    """The environments of the zip: `app` and each folder of `envs`."""
    found = [app_folder(root)]
    envs = root / "envs"
    if envs.is_dir():
        found += sorted(
            path for path in envs.iterdir() if (path / "pyvenv.cfg").is_file()
        )
    return found


def _relative_links(venv: Path) -> None:
    """Symlinks of a venv (`bin/python`, `lib64`) point by relative path, so a moved folder keeps them."""
    for path in sorted(venv.rglob("*")):
        if not path.is_symlink():
            continue
        target = Path(os.readlink(path))
        if not target.is_absolute():
            continue
        path.unlink()
        path.symlink_to(os.path.relpath(target, path.parent))


def _relative_pth(venv: Path, build_root: Path) -> None:
    """In `.pth` files a line naming a folder inside the build root is rewritten relative to its
    `site-packages` (`site` joins a relative line to that folder), as the editable SDK of a plugin has."""
    for pth in venv.glob("**/site-packages/*.pth"):
        lines = pth.read_text(encoding="utf-8").splitlines()
        out = []
        for line in lines:
            if (
                line
                and not line.startswith(("import ", "#"))
                and Path(line).is_absolute()
            ):
                try:
                    Path(line).relative_to(build_root)
                except ValueError:
                    pass
                else:
                    line = os.path.relpath(line, pth.parent)
            out.append(line)
        pth.write_text("\n".join(out) + "\n", encoding="utf-8", newline="\n")


def relocate(root: Path) -> None:
    """Make the venvs of ``root`` survive a move.

    Linux and macOS: interpreter symlinks go relative, `home` leaves `pyvenv.cfg` (Python finds the
    standard library through the symlink, and uv still reads the venv), editable `.pth` lines go
    relative. Windows: only the `.pth` lines, as the app has no venv and a plugin environment's
    absolute `home` is mended when the app starts (`nanoapp_core.environments.repair_home`): the
    venv's `python.exe` reads `home` and takes a relative one from the current folder.
    """
    build_root = root.resolve()
    for venv in _venvs(root):
        _relative_pth(venv, build_root)
        if WINDOWS:
            continue
        _relative_links(venv)
        cfg = venv / "pyvenv.cfg"
        kept = [
            line
            for line in cfg.read_text(encoding="utf-8").splitlines()
            if not line.startswith("home")
        ]
        cfg.write_text("\n".join(kept) + "\n", encoding="utf-8", newline="\n")


_STALE_SUFFIXES = (
    ".pth",
    ".cfg",
    ".py",
    ".toml",
    ".json",
    ".txt",
    ".csv",
    ".yaml",
    ".sh",
    "",
)


# The longest path a Windows zip may hold under its top. Unpacked in a user's winget folder
# (`C:\Users\<up to 20>\AppData\Local\Microsoft\WinGet\Packages\<id>_<source>\`, about 105
# characters) it stays under the 260 that Windows' file calls take: past it, winget cannot remove it.
LONGEST_WINDOWS_PATH = 150


def too_long(root: Path, limit: int = LONGEST_WINDOWS_PATH) -> list[str]:
    """The paths under ``root`` (relative, with ``\\``) longer than ``limit`` characters, longest first."""
    names = (str(p.relative_to(root)).replace("/", "\\") for p in root.rglob("*"))
    return sorted((n for n in names if len(n) > limit), key=len, reverse=True)


def stale_paths(root: Path, *, windows: bool = WINDOWS) -> list[Path]:
    """The files under the venvs that name the build folder, apart from the harmless ones (records of
    how a package was installed, activation scripts, bytecode, Windows launchers, which keep it in a
    comment of their script, and on Windows the `home` a plugin environment has mended at start)."""
    needle = str(root.resolve()).encode()
    harmless = {"direct_url.json", "RECORD", "INSTALLER", "REQUESTED"}
    if windows:
        harmless.add("pyvenv.cfg")
    found: list[Path] = []
    for venv in _venvs(root):
        for path in venv.rglob("*"):
            if (
                path.is_symlink()
                or not path.is_file()
                or path.name in harmless
                or path.name.startswith("activate")
                or path.suffix in (".pyc", ".exe")
                or "__pycache__" in path.parts
                or path.stat().st_size > 1_000_000
            ):
                continue
            if needle in path.read_bytes():
                found.append(path)
    return found


# -- Windows launchers ----------------------------------------------------------------------------

# uv's trampolines (`python/Scripts/*.exe`, `nanoapp-gui.exe` among them) keep the path of their
# Python in a resource of the executable, absolute as the wheels were installed. When it is
# relative the trampoline takes it from its own folder, so a path shorter than the stored one is
# written over it, and the zip moves.
_PE_RESOURCE_DIRECTORY = 2


def _pe_resource(data: bytes, name: str) -> tuple[int, int, int] | None:
    """Where the resource ``name`` of an executable sits: the offset of its size field, of its bytes
    and the size; None when ``data`` has no such resource."""
    try:
        header = struct.unpack_from("<I", data, 0x3C)[0]
        if data[:2] != b"MZ" or data[header : header + 4] != b"PE\0\0":
            return None
        count, optional = (
            struct.unpack_from("<H", data, header + 6)[0],
            struct.unpack_from("<H", data, header + 20)[0],
        )
        magic = struct.unpack_from("<H", data, header + 24)[0]
        directories = header + 24 + (112 if magic == 0x20B else 96)
        table = struct.unpack_from(
            "<I", data, directories + 8 * _PE_RESOURCE_DIRECTORY
        )[0]
        sections = [
            struct.unpack_from("<8sIIII", data, header + 24 + optional + 40 * n)
            for n in range(count)
        ]

        def file_offset(rva: int) -> int:
            for _, size, address, raw_size, raw in sections:
                if address <= rva < address + max(size, raw_size):
                    return raw + rva - address
            raise ValueError(rva)

        base = file_offset(table)

        def entries(directory: int) -> list[tuple[str | int, int]]:
            named, numbered = struct.unpack_from("<HH", data, base + directory + 12)
            found: list[tuple[str | int, int]] = []
            for n in range(named + numbered):
                ident, target = struct.unpack_from(
                    "<II", data, base + directory + 16 + 8 * n
                )
                label: str | int = ident
                if ident & 0x80000000:
                    at = base + (ident & 0x7FFFFFFF)
                    length = struct.unpack_from("<H", data, at)[0]
                    label = data[at + 2 : at + 2 + 2 * length].decode("utf-16-le")
                found.append((label, target))
            return found

        for _, kind in entries(0):
            for label, named in entries(kind & 0x7FFFFFFF):
                if label != name:
                    continue
                for _, leaf in entries(named & 0x7FFFFFFF):
                    rva, size = struct.unpack_from("<II", data, base + leaf)
                    return base + leaf + 4, file_offset(rva), size
    except struct.error, ValueError, UnicodeDecodeError:
        return None
    return None


def trampoline_python(exe: Path) -> str | None:
    """The Python path stored in the uv trampoline ``exe``; None when it is not one."""
    data = exe.read_bytes()
    found = _pe_resource(data, "UV_PYTHON_PATH")
    if found is None:
        return None
    _, start, size = found
    return data[start : start + size].decode("utf-8")


def point_trampoline(exe: Path, python: str) -> None:
    """Store ``python`` as the Python path of the uv trampoline ``exe``, in place of the stored one."""
    data = bytearray(exe.read_bytes())
    found = _pe_resource(bytes(data), "UV_PYTHON_PATH")
    if found is None:
        raise ValueError(f"{exe} is not a uv trampoline")
    size_at, start, size = found
    new = python.encode("utf-8")
    if len(new) > size:
        raise ValueError(
            f"{python} is longer than the stored path ({size} bytes) of {exe}"
        )
    data[start : start + size] = new + bytes(size - len(new))
    struct.pack_into("<I", data, size_at, len(new))
    exe.write_bytes(data)


def _python_name(stored: str) -> str:
    return stored.replace("\\", "/").rsplit("/", 1)[-1]


def point_launchers(root: Path) -> None:
    """Windows: the trampolines of the bundled Python find it from their own folder, and the zip's
    `NanoApp.exe` (the gui one, so no console) is a copy at the top that does the same.

    The copy is taken first: a path written over the stored one leaves no room for a longer one."""
    scripts = root / "python" / "Scripts"
    top = root / "NanoApp.exe"
    shutil.copy2(scripts / "nanoapp-gui.exe", top)
    point_trampoline(top, "python\\" + _python_name(str(trampoline_python(top))))
    for exe in sorted(scripts.glob("*.exe")):
        stored = trampoline_python(exe)
        if stored is not None:
            point_trampoline(exe, "..\\" + _python_name(stored))


# -- the zip --------------------------------------------------------------------------------------


# Run by the zip's own Python: the shipped plugins' environments, named and stamped by the app's own
# code, so what the app looks for is what is there. Each is made relocatable first (a venv made by
# `uv venv --relocatable`), then `uv sync --locked` fills it.
_ENVS_SCRIPT = """
import subprocess, sys
from nanoapp._shipped import envs_folder, shipped_plugins
from nanoapp_core.environments import STAMP, ensure, env_path, is_current, keep_outside

uv, python = sys.argv[1], sys.argv[2]
shipped = shipped_plugins()
keep_outside(shipped, envs_folder())
for folder in sorted(p for p in shipped.iterdir() if (p / "pyproject.toml").is_file()):
    target = env_path(folder)
    target.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run([uv, "venv", "--relocatable", "--python", python, str(target)], check=True)
    # stamped for nothing yet: one with no stamp is taken for a cut-off build, and made anew
    (target / STAMP).write_text("")
    ensure(folder.name, folder, uv=uv, python=python)
    assert is_current(folder), folder
    print("env", target.name)
"""


def _clean_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    env = {
        k: v
        for k, v in os.environ.items()
        if k not in ("VIRTUAL_ENV", "UV_PROJECT_ENVIRONMENT")
    }
    env.update(extra or {})
    return env


def _standalone_python(store: Path, uv: str) -> Path:
    """Install uv's standalone Python 3.14 into ``store``; returns the folder it made."""
    _run(
        [uv, "python", "install", "--install-dir", store, "--no-bin", PYTHON_REQUEST],
        "uv python install",
    )
    # uv also leaves a link named for the minor version (a symlink, on Windows a junction)
    found = [
        p
        for p in store.glob("cpython-*")
        if p.is_dir() and not p.is_symlink() and not p.is_junction()
    ]
    if len(found) != 1:
        names = ", ".join(sorted(p.name for p in store.glob("cpython-*")))
        raise SystemExit(f"expected one Python in {store}, found {len(found)}: {names}")
    return found[0]


def _interpreter(python: Path) -> Path:
    return python / "python.exe" if WINDOWS else python / "bin" / "python3"


def _compile(python: Path, *folders: Path) -> None:
    """Bytecode that is never checked against its source: an unzipped file's time differs from the
    built one, and a checked `.pyc` would be thrown away and rewritten into a folder that may be read-only."""
    for folder in folders:
        if folder.is_dir():
            subprocess.run(
                [
                    str(python),
                    "-m",
                    "compileall",
                    "-q",
                    "-f",
                    "-j",
                    "0",
                    "--invalidation-mode",
                    "unchecked-hash",
                    str(folder),
                ],
                check=False,
                stdout=subprocess.DEVNULL,
            )


def _launcher(root: Path) -> None:
    """The top-level file that starts the app, per system."""
    if WINDOWS:
        point_launchers(root)
        return
    name = "NanoApp.command" if sys.platform == "darwin" else "nanoapp"
    text = """#!/bin/sh
# NanoApp in its unzipped folder; may be moved or renamed.
self=$0
while [ -h "$self" ]; do
    link=$(readlink "$self")
    case $link in
        /*) self=$link ;;
        *) self=$(dirname "$self")/$link ;;
    esac
done
here=$(cd "$(dirname "$self")" && pwd -P) || exit 1
UV="$here/uv"
export UV
exec "$here/app/bin/python" -m nanoapp "$@"
"""
    path = root / name
    path.write_text(text, encoding="utf-8", newline="\n")
    path.chmod(0o755)


def build_tree(
    stage: Path,
    requirements: Path,
    constraints: Path,
    *,
    root: Path = REPO,
    trim: bool = True,
    uv: str = "uv",
) -> dict[str, object]:
    """Make the zip's folder ``stage``; returns the sizes and what was trimmed."""
    shutil.rmtree(stage, ignore_errors=True)
    stage.mkdir(parents=True)
    store = stage.parent / (stage.name + "-python")
    shutil.rmtree(store, ignore_errors=True)
    standalone = _standalone_python(store, uv)
    shutil.copytree(standalone, stage / "python", symlinks=True)
    python = _interpreter(stage / "python")
    # Windows has no venv: the bundled Python finds its own home from its own location
    if not WINDOWS:
        _run(
            [uv, "venv", "--relocatable", "--python", python, stage / "app"], "uv venv"
        )
    app_python = app_interpreter(stage)
    flags = ["--break-system-packages"] if WINDOWS else []
    _run(
        [uv, "pip", "install", "--python", app_python, *flags]
        + ["-r", requirements, "-c", constraints],
        "installing the release's wheels",
    )
    (stage / "install.toml").write_text(
        'kind = "zip"\n', encoding="utf-8", newline="\n"
    )
    shutil.copy2(shutil.which(uv) or uv, stage / ("uv.exe" if WINDOWS else "uv"))
    sizes: dict[str, object] = {"before": folder_size(stage)}
    removed: dict[str, int] = {}
    if trim:
        check_imports(imported_qt_modules(root))
        removed = trim_environment(app_folder(stage))
    sizes["after"] = folder_size(stage)
    sizes["removed"] = removed
    _run(
        [
            app_python,
            "-c",
            _ENVS_SCRIPT,
            stage / ("uv.exe" if WINDOWS else "uv"),
            python,
        ],
        "preparing the plugin environments",
        env=_clean_env({"UV_COMPILE_BYTECODE": "0"}),
    )
    _compile(app_python, stage / "app", stage / "envs")
    _compile(python, stage / "python")
    relocate(stage)
    leftovers = stale_paths(stage)
    if leftovers:
        raise SystemExit(
            "files still name the build folder:\n"
            + "\n".join(f"  {p}" for p in leftovers[:20])
        )
    _launcher(stage)
    if WINDOWS and (long := too_long(stage)):
        raise SystemExit(
            f"paths longer than {LONGEST_WINDOWS_PATH} characters:\n"
            + "\n".join(f"  {n} ({len(n)})" for n in long[:20])
        )
    shutil.rmtree(store, ignore_errors=True)
    sizes["unzipped"] = folder_size(stage)
    return sizes


def make_zip(stage: Path, target: Path) -> None:
    """Zip the content of ``stage`` (no folder around it); symlinks and the executable bit are kept."""
    target.unlink(missing_ok=True)
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for path in sorted(stage.rglob("*")):
            name = path.relative_to(stage).as_posix()
            mode = path.lstat().st_mode
            if stat.S_ISLNK(mode):
                info = zipfile.ZipInfo(name)
                info.create_system = 3
                info.external_attr = (stat.S_IFLNK | 0o777) << 16
                archive.writestr(info, os.readlink(path))
            elif path.is_dir():
                info = zipfile.ZipInfo(name + "/")
                info.create_system = 3
                info.external_attr = (stat.S_IFDIR | (mode & 0o777)) << 16 | 0x10
                archive.writestr(info, b"")
            else:
                info = zipfile.ZipInfo.from_file(path, name)
                info.compress_type = zipfile.ZIP_DEFLATED
                with path.open("rb") as source, archive.open(info, "w") as out:
                    shutil.copyfileobj(source, out, 1 << 20)


def extract(archive: Path, folder: Path) -> None:
    """Unzip ``archive`` into ``folder`` keeping symlinks and the executable bit (the way `unzip` does)."""
    folder.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive) as zf:
        for info in zf.infolist():
            target = folder / info.filename
            mode = info.external_attr >> 16
            if stat.S_ISLNK(mode):
                target.parent.mkdir(parents=True, exist_ok=True)
                target.symlink_to(zf.read(info).decode("utf-8"))
            elif info.is_dir():
                target.mkdir(parents=True, exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(info) as source, target.open("wb") as out:
                    shutil.copyfileobj(source, out, 1 << 20)
                if mode & 0o111:
                    target.chmod(target.stat().st_mode | (mode & 0o111))


def build(
    out: Path,
    *,
    root: Path = REPO,
    wheels: Path | None = None,
    sdk_base: str | None = None,
    constraints: Path | None = None,
    trim: bool = True,
    uv: str = "uv",
    log: Callable[[str], None] = print,
) -> tuple[Path, dict[str, object]]:
    """Build the zip of this system in ``out``; returns the zip and the sizes."""
    out = out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    version = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))[
        "project"
    ]["version"]
    if wheels is None:
        wheels = out / "wheels"
        build_release.build(wheels, sdk_base=sdk_base, root=root, uv=uv)
    requirements = wheels / build_release.REQUIREMENTS
    if constraints is None:
        constraints = out / "constraints.txt"
        _run(
            [
                uv,
                "export",
                "--frozen",
                "--no-dev",
                "--no-emit-workspace",
                "--no-hashes",
                "-q",
                "-o",
                constraints,
            ],
            "uv export",
            cwd=root,
        )
    stage = out / f"NanoApp-{version}-{system()}-{arch()}"
    sizes = build_tree(stage, requirements, constraints, root=root, trim=trim, uv=uv)
    target = out / zip_name(version)
    make_zip(stage, target)
    sizes["zipped"] = target.stat().st_size
    removed = sizes["removed"]
    assert isinstance(removed, dict)
    for key, size in sorted(removed.items(), key=lambda item: -item[1]):
        log(f"  trimmed {key}: {megabytes(size)}")
    log(
        f"unzipped {megabytes(int(sizes['before']))} -> {megabytes(int(sizes['after']))} after the trim"
    )  # type: ignore[call-overload]
    log(f"zip {megabytes(int(sizes['zipped']))}")  # type: ignore[call-overload]
    return target, sizes


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument(
        "--out",
        type=Path,
        required=True,
        help="folder for the zip and its scratch files",
    )
    parser.add_argument(
        "--wheels",
        type=Path,
        help="folder holding the release's wheels and install-requirements.txt",
    )
    parser.add_argument(
        "--sdk-base", help="the release's download address, for new plugins' SDK"
    )
    parser.add_argument(
        "--constraints",
        type=Path,
        help="constraints.txt (default: uv export of the lock file)",
    )
    parser.add_argument("--root", type=Path, default=REPO, help="checkout to build")
    parser.add_argument("--no-trim", action="store_true", help="keep every Qt part")
    parser.add_argument("--uv", default=shutil.which("uv") or "uv")
    args = parser.parse_args(argv)
    target, _ = build(
        args.out,
        root=args.root,
        wheels=args.wheels,
        sdk_base=args.sdk_base,
        constraints=args.constraints,
        trim=not args.no_trim,
        uv=args.uv,
    )
    print(target)
    return 0


if __name__ == "__main__":
    sys.exit(main())
