"""Build what a person double-clicks, and the zip each package manager takes (M7 step 8b; plan D11, D13, D14, D16).

uv run python scripts/build_installers.py scripts --out DIR [--version V]
uv run python scripts/build_installers.py windows --out DIR [--version V]
uv run python scripts/build_installers.py kind-zip --zip FILE --kind brew|aur|winget --out DIR

`scripts` writes `Install NanoApp.command` (macOS), `Install-NanoApp-macos.zip` (the same file in a zip that
keeps its executable bit) and `install-nanoapp.sh` (Linux): install.sh with the release's version as its default. `windows` writes `NanoApp-Setup.exe`, made by IExpress (Windows only):
it runs install.ps1, with the version as its default, in a PowerShell window of its own. The version is
the app's (`pyproject.toml`) unless `--version` says otherwise; `NANOAPP_VERSION` in the environment of a
running installer still wins.

`kind-zip` copies a system's zip (scripts/build_zip.py) with `install.toml` saying the package manager
that ships it (`kind = "brew"`, "aur" or "winget"), so the app knows who updates it. Modes and links are
kept as `build_zip.extract` keeps them. Homebrew takes the macOS zip, the AUR the Linux one and winget the
Windows one.
"""

from __future__ import annotations

import argparse
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import tomllib
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
PACKAGING = REPO / "packaging"
# Package manager (the `kind` in install.toml) and the system whose zip it ships.
KINDS = {"brew": "macos", "aur": "linux", "winget": "windows"}
COMMAND_NAME = "Install NanoApp.command"
SHELL_NAME = "install-nanoapp.sh"
# A download loses the executable bit, and a .command without it does not open on a double-click: this
# zip carries it (the Archive Utility keeps it), so the macOS page points here.
COMMAND_ZIP_NAME = "Install-NanoApp-macos.zip"
SETUP_NAME = "NanoApp-Setup.exe"
SCRIPT_NAME = "install.ps1"
_PLACEHOLDER = re.compile(r"@[A-Z0-9_]+@")


def app_version(root: Path = REPO) -> str:
    """The app's version, from ``root``'s pyproject.toml."""
    data = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    return str(data["project"]["version"])


def fill(template: str, values: dict[str, str]) -> str:
    """``template`` with each ``@NAME@`` replaced; a name left without a value is an error."""
    for name, value in values.items():
        template = template.replace(f"@{name}@", value)
    left = _PLACEHOLDER.findall(template)
    if left:
        raise ValueError(f"no value for {', '.join(sorted(set(left)))}")
    return template


def render_command(install_sh: str, version: str) -> str:
    """install.sh with ``version`` as its default (``NANOAPP_VERSION`` in the environment wins)."""
    lines = install_sh.splitlines(keepends=True)
    if not lines or not lines[0].startswith("#!"):
        raise ValueError("install.sh does not start with a shebang line")
    default = (
        f"# This file installs release {version}, not the newest (unless NANOAPP_VERSION says otherwise).\n"
        f"NANOAPP_VERSION=${{NANOAPP_VERSION:-{version}}}\n"
        "export NANOAPP_VERSION\n"
    )
    return lines[0] + default + "".join(lines[1:])


def render_windows_script(install_ps1: str, version: str) -> str:
    """install.ps1 with ``version`` as its default (``$env:NANOAPP_VERSION`` wins)."""
    default = (
        f"# This file installs release {version}, not the newest (unless NANOAPP_VERSION says otherwise).\n"
        f"if (-not $env:NANOAPP_VERSION) {{ $env:NANOAPP_VERSION = '{version}' }}\n"
    )
    return default + install_ps1


def render_sed(template: str, *, target: str, source: str, version: str) -> str:
    """The IExpress directive file: package ``source``\\install.ps1 into ``target`` (Windows paths)."""
    return fill(
        template,
        {
            "TARGET": target,
            "SOURCE": source if source.endswith("\\") else source + "\\",
            "SCRIPT": SCRIPT_NAME,
            "VERSION": version,
        },
    )


def build_scripts(out: Path, version: str, root: Path = REPO) -> list[Path]:
    """Write the macOS and Linux installers into ``out``; returns them (the command, its zip, the shell file)."""
    out.mkdir(parents=True, exist_ok=True)
    text = (root / "install.sh").read_text(encoding="utf-8")
    written = []
    for name in (COMMAND_NAME, SHELL_NAME):
        path = out / name
        path.write_text(render_command(text, version), encoding="utf-8", newline="\n")
        path.chmod(0o755)
        written.append(path)
    archive = out / COMMAND_ZIP_NAME
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as zipped:
        info = zipfile.ZipInfo(COMMAND_NAME, (2020, 1, 1, 0, 0, 0))
        info.create_system = 3
        info.external_attr = (stat.S_IFREG | 0o755) << 16
        info.compress_type = zipfile.ZIP_DEFLATED
        zipped.writestr(info, written[0].read_bytes())
    written.insert(1, archive)
    return written


def _wait_for_file(path: Path, seconds: float = 180) -> None:
    """IExpress may return before its file is complete: wait for it to exist and stop growing."""
    deadline = time.monotonic() + seconds
    size = -1
    while time.monotonic() < deadline:
        if path.exists():
            now = path.stat().st_size
            if now > 0 and now == size:
                return
            size = now
        time.sleep(1)
    raise SystemExit(f"IExpress did not make {path}")


def build_windows(out: Path, version: str, root: Path = REPO) -> Path:
    """Make ``NanoApp-Setup.exe`` in ``out`` with IExpress (Windows only); returns it."""
    if sys.platform != "win32":
        raise SystemExit("NanoApp-Setup.exe is made by IExpress, which is Windows only")
    out = out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    target = out / SETUP_NAME
    target.unlink(missing_ok=True)
    with tempfile.TemporaryDirectory(prefix="nanoapp-iexpress-") as scratch:
        work = Path(scratch)
        (work / SCRIPT_NAME).write_text(
            render_windows_script(
                (root / SCRIPT_NAME).read_text(encoding="utf-8"), version
            ),
            encoding="ascii",
            newline="\n",
        )
        template = (PACKAGING / "windows" / "installer.sed").read_text(encoding="utf-8")
        sed = work / "installer.sed"
        # IExpress reads its directive file in the ANSI code page.
        sed.write_text(
            render_sed(template, target=str(target), source=str(work), version=version),
            encoding="mbcs",
            newline="\r\n",
        )
        done = subprocess.run(["iexpress.exe", "/N", "/Q", str(sed)], check=False)
        if done.returncode != 0:
            raise SystemExit(f"iexpress failed (exit {done.returncode})")
        _wait_for_file(target)
    return target


def kind_zip_name(zip_name: str, kind: str) -> str:
    """``NanoApp-1.0.0-linux-x86_64.zip`` becomes ``NanoApp-1.0.0-linux-x86_64-aur.zip``."""
    return f"{zip_name.removesuffix('.zip')}-{kind}.zip"


def rewrite_kind(source: Path, target: Path, kind: str) -> None:
    """Copy the zip ``source`` to ``target`` with ``install.toml`` saying ``kind``.

    Every other member is copied as it is (name, time, mode, link, compression).
    """
    if kind not in KINDS:
        raise ValueError(f"unknown kind {kind!r}: one of {', '.join(KINDS)}")
    target.unlink(missing_ok=True)
    found = False
    with (
        zipfile.ZipFile(source) as zin,
        zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as zout,
    ):
        for info in zin.infolist():
            if info.filename == "install.toml":
                found = True
                new = zipfile.ZipInfo(info.filename, info.date_time)
                new.compress_type = zipfile.ZIP_DEFLATED
                new.create_system = info.create_system
                new.external_attr = info.external_attr
                zout.writestr(new, f'kind = "{kind}"\n'.encode())
                continue
            copy = zipfile.ZipInfo(info.filename, info.date_time)
            copy.compress_type = info.compress_type
            copy.create_system = info.create_system
            copy.external_attr = info.external_attr
            copy.file_size = info.file_size
            mode = info.external_attr >> 16
            if info.is_dir() or stat.S_ISLNK(mode):
                zout.writestr(copy, zin.read(info))
            else:
                with (
                    zin.open(info) as src,
                    zout.open(copy, "w", force_zip64=info.file_size > 2**31) as out,
                ):
                    shutil.copyfileobj(src, out, 1 << 20)
    if not found:
        target.unlink(missing_ok=True)
        raise SystemExit(f"{source} has no install.toml at its top")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("scripts", "windows"):
        sub = commands.add_parser(name)
        sub.add_argument("--out", type=Path, required=True)
        sub.add_argument("--version", help="default: the app's version")
        sub.add_argument("--root", type=Path, default=REPO)
    sub = commands.add_parser("kind-zip")
    sub.add_argument("--zip", type=Path, required=True, dest="archive")
    sub.add_argument("--kind", choices=sorted(KINDS), required=True)
    sub.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.command == "kind-zip":
        args.out.mkdir(parents=True, exist_ok=True)
        target = args.out / kind_zip_name(args.archive.name, args.kind)
        rewrite_kind(args.archive, target, args.kind)
        print(target)
        return 0
    version = args.version or app_version(args.root)
    if args.command == "windows":
        print(build_windows(args.out, version, args.root))
    else:
        for path in build_scripts(args.out, version, args.root):
            print(path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
