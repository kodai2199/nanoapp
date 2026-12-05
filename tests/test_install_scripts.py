"""The install scripts (M7 step 7): they parse, say how to uninstall, and install for real.

install.sh runs here for real on Linux and macOS: its source is a local bare clone of this checkout's HEAD
(`git+file://`, no network for NanoApp itself), its constraints are this checkout's lock, and every folder it
may write sits under tmp_path. install.ps1 is only parsed (by PowerShell, where there is one); CI's install job
runs it for real on Windows. Nothing here starts the app or makes an icon.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
SH = REPO / "install.sh"
PS1 = REPO / "install.ps1"
UNINSTALL = ("nanoapp --shortcuts remove", "uv tool uninstall nanoapp")
LINES = {
    SH: "curl -LsSf https://raw.githubusercontent.com/kodai2199/nanoapp/master/install.sh | sh",
    PS1: 'powershell -ExecutionPolicy ByPass -c "irm https://raw.githubusercontent.com/kodai2199/nanoapp/master/install.ps1 | iex"',
}
NOT_ON_WINDOWS = pytest.mark.skipif(
    sys.platform == "win32", reason="install.sh is for macOS and Linux"
)


def _run(
    command: list[str], env: dict[str, str] | None = None, timeout: float = 120
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        command,
        capture_output=True,
        text=True,
        timeout=timeout,
        env=env,
        stdin=subprocess.DEVNULL,
    )


@pytest.mark.parametrize("script", [SH, PS1], ids=lambda path: path.name)
def test_script_names_its_line_and_the_uninstall_lines(script: Path) -> None:
    text = script.read_text(encoding="utf-8")
    header = "\n".join(text.splitlines()[:25])
    assert LINES[script] in header
    for line in UNINSTALL:
        assert line in header
    # Windows PowerShell 5.1 reads a script fetched without a byte-order mark as the ANSI code page.
    text.encode("ascii")


@pytest.mark.parametrize("script", [SH, PS1], ids=lambda path: path.name)
def test_script_never_installs_master(script: Path) -> None:
    text = script.read_text(encoding="utf-8")
    assert "@master" not in text
    assert "releases/latest" in text
    assert "constraints.txt" in text


@NOT_ON_WINDOWS
def test_sh_parses() -> None:
    done = _run(["sh", "-n", str(SH)])
    assert done.returncode == 0, done.stderr


@NOT_ON_WINDOWS
def test_sh_passes_shellcheck() -> None:
    shellcheck = shutil.which("shellcheck")
    if shellcheck is None:
        pytest.skip("shellcheck is not installed")
    done = _run([shellcheck, "--shell=sh", str(SH)])
    assert done.returncode == 0, done.stdout


@NOT_ON_WINDOWS
def test_sh_help_prints_the_line_and_the_uninstall_lines() -> None:
    done = _run(["sh", str(SH), "--help"])
    assert done.returncode == 0, done.stderr
    assert LINES[SH] in done.stdout
    for line in UNINSTALL:
        assert line in done.stdout


def _powershell() -> str | None:
    return shutil.which("powershell") or shutil.which("pwsh")


def test_ps1_parses() -> None:
    shell = _powershell()
    if shell is None:
        pytest.skip("PowerShell is not installed")
    parse = (
        "$errors = $null; "
        f"[void][System.Management.Automation.Language.Parser]::ParseFile('{PS1}', [ref]$null, [ref]$errors); "
        "$errors | ForEach-Object { $_.ToString() }; "
        "if ($errors.Count) { exit 1 }"
    )
    done = _run([shell, "-NoProfile", "-Command", parse])
    assert done.returncode == 0, done.stdout + done.stderr


def test_ps1_help_prints_the_line_and_the_uninstall_lines() -> None:
    shell = _powershell()
    if shell is None:
        pytest.skip("PowerShell is not installed")
    done = _run(
        [shell, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(PS1), "-Help"]
    )
    assert done.returncode == 0, done.stderr
    assert LINES[PS1] in done.stdout
    for line in UNINSTALL:
        assert line in done.stdout


# -- the script, for real ---------------------------------------------------------------------


def _isolated_env(home: Path) -> dict[str, str]:
    """The environment of a user with nothing: every folder the install may write is under ``home``.

    uv keeps its real cache and Pythons (conftest.py sets them) so PySide6 is not downloaded again.
    """
    env = dict(os.environ)
    for key in ("UV", "NANOAPP_VERSION", "NANOAPP_SOURCE", "NANOAPP_CONSTRAINTS"):
        env.pop(key, None)
    env.update(
        HOME=str(home),
        USERPROFILE=str(home),
        XDG_CONFIG_HOME=str(home / ".config"),
        XDG_DATA_HOME=str(home / ".local" / "share"),
        XDG_STATE_HOME=str(home / ".local" / "state"),
        XDG_CACHE_HOME=str(home / ".cache"),
        UV_TOOL_DIR=str(home / "tools"),
        UV_TOOL_BIN_DIR=str(home / "bin"),
        TMPDIR=str(home / "tmp"),
        NANOAPP_NO_START="1",
        NANOAPP_NO_SHORTCUTS="1",
        QT_QPA_PLATFORM="offscreen",
    )
    (home / "tmp").mkdir(parents=True, exist_ok=True)
    return env


def _head_as_bare_clone(into: Path) -> tuple[str, str]:
    """A local bare clone of this checkout's HEAD: its path and the commit."""
    bare = into / "nanoapp.git"
    sha = _run(["git", "-C", str(REPO), "rev-parse", "HEAD"]).stdout.strip()
    done = _run(["git", "clone", "--bare", "-q", str(REPO), str(bare)], timeout=300)
    assert done.returncode == 0, done.stderr
    return bare.as_posix(), sha


@NOT_ON_WINDOWS
@pytest.mark.xdist_group("install")
def test_sh_installs_this_checkout_and_a_second_run_repairs(tmp_path: Path) -> None:
    if shutil.which("uv") is None or shutil.which("git") is None:
        pytest.skip("uv and git are needed")
    home = tmp_path / "home"
    home.mkdir()
    bare, sha = _head_as_bare_clone(tmp_path)
    constraints = tmp_path / "constraints.txt"
    exported = _run(
        [
            "uv",
            "export",
            "--frozen",
            "--no-dev",
            "--no-emit-workspace",
            "--no-hashes",
            "-q",
            "--project",
            str(REPO),
            "-o",
            str(constraints),
        ]
    )
    assert exported.returncode == 0, exported.stderr
    env = _isolated_env(home)
    env["NANOAPP_SOURCE"] = f"nanoapp @ git+file:///{bare.lstrip('/')}@{sha}"
    env["NANOAPP_CONSTRAINTS"] = str(constraints)

    for attempt in ("first", "second"):
        done = _run(["sh", str(SH)], env=env, timeout=900)
        assert done.returncode == 0, f"{attempt} run: {done.stdout}\n{done.stderr}"
        assert "ok   NanoApp" in done.stdout
        # The same line again repairs: whatever was there, a working program is.
        program = home / "bin" / "nanoapp"
        assert program.exists(), done.stdout
        version = _run([str(program), "--version"], env=env, timeout=300)
        assert version.returncode == 0, version.stdout + version.stderr
        assert version.stdout.strip()
        if attempt == "first":
            program.unlink()
    # No script left its temporary folder behind.
    assert not list((home / "tmp").glob("nanoapp-install.*"))


@NOT_ON_WINDOWS
def test_sh_failure_says_the_step_why_and_the_line_to_run_again(
    tmp_path: Path,
) -> None:
    if shutil.which("uv") is None:
        pytest.skip("uv is needed")
    env = _isolated_env(tmp_path)
    env["NANOAPP_SOURCE"] = "nanoapp @ git+file:///does/not/exist@v0"
    env["NANOAPP_CONSTRAINTS"] = str(tmp_path / "missing.txt")
    done = _run(["sh", str(SH)], env=env)
    assert done.returncode == 1
    assert "FAILED" in done.stderr
    assert "NANOAPP_CONSTRAINTS" in done.stderr
    assert LINES[SH] in done.stderr
