"""CI install job: run the real install script as a user would and check what it left (M7 R1, R2).

    python scripts/ci_install_check.py install --requirements install-requirements.txt --constraints c.txt
    python scripts/ci_install_check.py verify
    python scripts/ci_install_check.py break

`install` feeds the script to the shell the way the one line does (`cat install.sh | sh`; on Windows
PowerShell 5.1 and `Invoke-Expression`) with NANOAPP_REQUIREMENTS and NANOAPP_CONSTRAINTS, so CI installs the commit
it runs on; `--hide-uv` first takes uv off PATH, so the script installs uv itself. `verify` runs
`nanoapp --version` and `nanoapp --self-test` from the tool's folder (UV_TOOL_BIN_DIR). `break` deletes the
program, so the next `install` has something to repair.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
WINDOWS = sys.platform == "win32"


def _uv_free_path() -> str:
    """PATH without the folders that hold uv."""
    program = "uv.exe" if WINDOWS else "uv"
    kept = [
        entry
        for entry in os.environ.get("PATH", "").split(os.pathsep)
        if entry and not (Path(entry) / program).exists()
    ]
    return os.pathsep.join(kept)


def _bin_dir() -> Path:
    folder = os.environ.get("UV_TOOL_BIN_DIR")
    if not folder:
        raise SystemExit(
            "UV_TOOL_BIN_DIR is not set: this check wants a folder of its own"
        )
    return Path(folder)


def _program() -> Path:
    return _bin_dir() / ("nanoapp.exe" if WINDOWS else "nanoapp")


def install(args: argparse.Namespace) -> int:
    env = dict(os.environ, NANOAPP_NO_START="1")
    for key in ("UV", "NANOAPP_VERSION", "NANOAPP_SOURCE"):
        env.pop(key, None)
    env["NANOAPP_REQUIREMENTS"] = str(args.requirements)
    env["NANOAPP_CONSTRAINTS"] = str(args.constraints)
    if args.no_shortcuts:
        env["NANOAPP_NO_SHORTCUTS"] = "1"
    else:
        env.pop("NANOAPP_NO_SHORTCUTS", None)
    if args.hide_uv:
        env["PATH"] = _uv_free_path()
        print(
            f"uv is {'still' if shutil.which('uv', path=env['PATH']) else 'not'} on PATH for the script"
        )
    if WINDOWS:
        command = [
            shutil.which("powershell") or "powershell",
            "-NoProfile",
            "-ExecutionPolicy",
            "ByPass",
            "-Command",
            f"Get-Content -Raw -LiteralPath '{REPO / 'install.ps1'}' | Invoke-Expression",
        ]
        done = subprocess.run(command, env=env, stdin=subprocess.DEVNULL)
    else:
        with (REPO / "install.sh").open("rb") as script:
            done = subprocess.run(["/bin/sh"], env=env, stdin=script)
    return done.returncode


def verify(_: argparse.Namespace) -> int:
    program = _program()
    if not program.exists():
        print(f"there is no {program}", file=sys.stderr)
        return 1
    for flag in ("--version", "--self-test"):
        print(f"$ nanoapp {flag}", flush=True)
        done = subprocess.run(
            [str(program), flag], stdin=subprocess.DEVNULL, timeout=900
        )
        if done.returncode != 0:
            print(f"nanoapp {flag} ended with {done.returncode}", file=sys.stderr)
            return 1
    return 0


def break_install(_: argparse.Namespace) -> int:
    program = _program()
    program.unlink()
    print(f"removed {program}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    one = sub.add_parser("install")
    one.add_argument("--requirements", type=Path, required=True)
    one.add_argument("--constraints", type=Path, required=True)
    one.add_argument("--no-shortcuts", action="store_true")
    one.add_argument("--hide-uv", action="store_true")
    one.set_defaults(run=install)
    sub.add_parser("verify").set_defaults(run=verify)
    sub.add_parser("break").set_defaults(run=break_install)
    args = parser.parse_args()
    return args.run(args)


if __name__ == "__main__":
    sys.exit(main())
