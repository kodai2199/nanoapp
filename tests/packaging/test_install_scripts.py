"""The install scripts (M7 step 7): parse, how uninstall, and install real.

install.sh runs real on Linux and macOS: it installs the wheels `scripts/build_release.py`
builds from a copy of the checkout (`NANOAPP_REQUIREMENTS` points at their file:// URLs, no
network for NanoApp itself), under the checkout's lock as constraints, and every folder it may
write sits under tmp_path. install.ps1 is only parsed (by PowerShell, when there is one); CI's
install job runs it real on Windows. Nothing starts the app or makes an icon.
"""

from __future__ import annotations

import hashlib
import http.server
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import zipfile
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent.parent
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


def test_ps1_is_ascii_and_never_hides_the_app_window() -> None:
    raw = PS1.read_bytes()
    raw.decode(
        "ascii"
    )  # Windows PowerShell 5.1 reads a file without a byte-order mark as ANSI
    assert b"WindowStyle" not in raw


@pytest.mark.parametrize("script", [SH, PS1], ids=lambda path: path.name)
def test_script_never_installs_master(script: Path) -> None:
    text = script.read_text(encoding="utf-8")
    assert "@master" not in text
    assert "releases/latest" in text
    assert "constraints.txt" in text
    assert "install-requirements.txt" in text


@pytest.mark.parametrize("script", [SH, PS1], ids=lambda path: path.name)
def test_script_installs_the_app_line_with_the_other_wheels(script: Path) -> None:
    text = script.read_text(encoding="utf-8")
    # the app is the main requirement and core and SDK ride along: never a bare name for PyPI
    assert text.count("--with") >= 2
    assert "NANOAPP_REQUIREMENTS" in text
    assert "NANOAPP_SOURCE" not in text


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
    """The environment of a user with nothing: the folders it may write are under ``home``.

    uv keeps its real cache and Pythons (conftest.py sets them) so PySide6 is not downloaded again.
    """
    env = dict(os.environ)
    for key in (
        "UV",
        "NANOAPP_VERSION",
        "NANOAPP_REQUIREMENTS",
        "NANOAPP_CONSTRAINTS",
        "NANOAPP_RELEASES",
    ):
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
        TEMP=str(home / "tmp"),
        TMP=str(home / "tmp"),
        NANOAPP_NO_START="1",
        NANOAPP_NO_SHORTCUTS="1",
        QT_QPA_PLATFORM="offscreen",
    )
    (home / "tmp").mkdir(parents=True, exist_ok=True)
    return env


def _copy_of_the_checkout(into: Path) -> Path:
    """What is tracked or not ignored, copied: the build stages files and must not dirty the checkout."""
    listed = _run(
        [
            "git",
            "-C",
            str(REPO),
            "ls-files",
            "--cached",
            "--others",
            "--exclude-standard",
            "-z",
        ]
    )
    assert listed.returncode == 0, listed.stderr
    copy = into / "repo"
    for name in filter(None, listed.stdout.split("\0")):
        if (REPO / name).is_file():
            (copy / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(REPO / name, copy / name)
    return copy


@pytest.fixture(scope="module")
def release_files(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The folder `build_release.py` fills from a copy of the checkout (file:// base)."""
    if shutil.which("uv") is None or shutil.which("git") is None:
        pytest.skip("uv and git needed")
    work = tmp_path_factory.mktemp("release")
    copy = _copy_of_the_checkout(work)
    out = work / "files"
    done = _run(
        [sys.executable, str(copy / "scripts" / "build_release.py"), "--out", str(out)],
        timeout=600,
    )
    assert done.returncode == 0, done.stdout + done.stderr
    return out


@pytest.mark.xdist_group("install")
def test_the_build_writes_three_wheel_lines_and_the_wheels_carry_plugins_and_guide(
    release_files: Path,
) -> None:
    rows = (release_files / "install-requirements.txt").read_text(encoding="utf-8")
    names = [row.split(" @ ")[0] for row in rows.splitlines()]
    assert names == ["nanoapp", "nanoapp-core", "nanoapp-sdk"]
    for row in rows.splitlines():
        url, _, fragment = row.split(" @ ")[1].partition("#")
        assert url.startswith(release_files.resolve().as_uri() + "/")
        wheel = release_files / url.rsplit("/", 1)[1]
        assert wheel.is_file()
        assert fragment == f"sha256={hashlib.sha256(wheel.read_bytes()).hexdigest()}"
    (app,) = release_files.glob("nanoapp-*.whl")
    with zipfile.ZipFile(app) as wheel:
        files = set(wheel.namelist())
    assert "nanoapp/guide/en/index.html" in files
    for plugin in (
        "fet-analyses",
        "iv-curve",
        "output-curve",
        "sim-lock-in",
        "sim-source-meter",
        "transfer-curve",
    ):
        assert f"nanoapp/plugins/{plugin}/pyproject.toml" in files
    assert "nanoapp/packages/nanoapp-sdk/pyproject.toml" in files


@pytest.mark.xdist_group("install")
def test_the_build_writes_the_base_url_it_is_given(tmp_path: Path) -> None:
    if shutil.which("uv") is None:
        pytest.skip("uv is needed")
    # From a copy: the build stages the plugins and the SDK into the tree it is run from.
    staged = REPO / "src" / "nanoapp" / "packages"
    before = staged.exists()
    copy = _copy_of_the_checkout(tmp_path)
    out = tmp_path / "files"
    base = "https://github.com/kodai2199/nanoapp/releases/download/v9.9.9"
    done = _run(
        [
            sys.executable,
            str(copy / "scripts" / "build_release.py"),
            "--out",
            str(out),
            "--base-url",
            base + "/",
        ],
        timeout=600,
    )
    assert done.returncode == 0, done.stdout + done.stderr
    rows = (out / "install-requirements.txt").read_text(encoding="utf-8").splitlines()
    assert len(rows) == 3
    for row, prefix in zip(rows, ("nanoapp-", "nanoapp_core-", "nanoapp_sdk-")):
        assert row.split(" @ ")[1].startswith(f"{base}/{prefix}")
        assert re.search(r"-py3-none-any\.whl#sha256=[0-9a-f]{64}$", row)
    assert staged.exists() == before  # the checkout's own tree is left as it was


@pytest.mark.xdist_group("install")
def test_uv_checks_the_sha256_fragment_of_a_wheel_url(
    tmp_path: Path, release_files: Path
) -> None:
    """uv takes `<url>#sha256=<hex>` and refuses a wheel whose hash differs (the SDK has no dependencies)."""
    rows = (release_files / "install-requirements.txt").read_text(encoding="utf-8")
    (line,) = [row for row in rows.splitlines() if row.startswith("nanoapp-sdk @ ")]
    home = tmp_path / "home"
    home.mkdir()
    env = _isolated_env(home)
    target = ["uv", "pip", "install", "--target"]
    done = _run([*target, str(tmp_path / "good"), line], env=env, timeout=300)
    assert done.returncode == 0, done.stdout + done.stderr
    bad = line.rsplit("=", 1)[0] + "=" + "0" * 64
    done = _run([*target, str(tmp_path / "bad"), bad], env=env, timeout=300)
    assert done.returncode != 0
    assert "hash" in (done.stdout + done.stderr).lower()


@NOT_ON_WINDOWS
@pytest.mark.xdist_group("install")
def test_sh_installs_the_built_wheels_and_a_second_run_repairs(
    tmp_path: Path, release_files: Path
) -> None:
    home = tmp_path / "home"
    home.mkdir()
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
    env["NANOAPP_REQUIREMENTS"] = str(release_files / "install-requirements.txt")
    env["NANOAPP_CONSTRAINTS"] = str(constraints)

    for attempt in ("first", "second"):
        done = _run(["sh", str(SH)], env=env, timeout=900)
        assert done.returncode == 0, f"{attempt} run: {done.stdout}\n{done.stderr}"
        assert "ok   NanoApp" in done.stdout
        # the same line again repairs: there, a working program is.
        program = home / "bin" / "nanoapp"
        assert program.exists(), done.stdout
        if attempt == "first":
            program.unlink()
    # No script left a temporary folder behind.
    assert not list((home / "tmp").glob("nanoapp-install.*"))

    # The installed package holds what the build staged: the six plugins and the guide.
    python = home / "tools" / "nanoapp" / "bin" / "python"
    probe = (
        "import json, pathlib, nanoapp, nanoapp._shipped as shipped\n"
        "folder = shipped.shipped_plugins()\n"
        "names = [] if folder is None else sorted(p.name for p in folder.iterdir() if (p / 'pyproject.toml').is_file())\n"
        "app = pathlib.Path(nanoapp.__file__).parent\n"
        "print(json.dumps({'plugins': names, 'guide': (app / 'guide' / 'en' / 'index.html').is_file(),"
        " 'sdk': (app / 'packages' / 'nanoapp-sdk' / 'pyproject.toml').is_file(),"
        " 'flags': (app / 'app.py').read_text(encoding='utf-8')}))\n"
    )
    seen = _run([str(python), "-I", "-c", probe], env=env, timeout=300)
    assert seen.returncode == 0, seen.stdout + seen.stderr
    found = json.loads(seen.stdout)
    assert found["plugins"] == [
        "fet-analyses",
        "iv-curve",
        "output-curve",
        "sim-lock-in",
        "sim-source-meter",
        "transfer-curve",
    ]
    assert found["guide"]
    assert found["sdk"]
    # What the installed program is asked: --version and --self-test once the app has them (M7
    # step 5), else --check, which loads the window once and quits.
    program = home / "bin" / "nanoapp"
    asked = [
        flag for flag in ("--version", "--self-test") if f'"{flag}"' in found["flags"]
    ]
    for flag in asked or ["--check"]:
        done = _run([str(program), flag], env=env, timeout=600)
        assert done.returncode == 0, f"{flag}: {done.stdout}{done.stderr}"


@NOT_ON_WINDOWS
@pytest.mark.parametrize("name", ["NANOAPP_REQUIREMENTS", "NANOAPP_CONSTRAINTS"])
def test_sh_failure_says_the_step_why_and_the_line_to_run_again(
    tmp_path: Path, name: str
) -> None:
    if shutil.which("uv") is None:
        pytest.skip("uv is needed")
    env = _isolated_env(tmp_path)
    requirements = tmp_path / "requirements.txt"
    env["NANOAPP_REQUIREMENTS"] = str(requirements)
    env["NANOAPP_CONSTRAINTS"] = str(tmp_path / "missing.txt")
    if name == "NANOAPP_CONSTRAINTS":
        requirements.write_text(
            "nanoapp @ x\nnanoapp-core @ y\nnanoapp-sdk @ z\n", encoding="utf-8"
        )
    done = _run(["sh", str(SH)], env=env)
    assert done.returncode == 1
    assert "FAILED" in done.stderr
    assert name in done.stderr
    assert LINES[SH] in done.stderr


@NOT_ON_WINDOWS
def test_sh_says_it_when_the_requirements_lack_a_wheel(tmp_path: Path) -> None:
    if shutil.which("uv") is None:
        pytest.skip("uv is needed")
    env = _isolated_env(tmp_path)
    requirements = tmp_path / "install-requirements.txt"
    requirements.write_text("nanoapp @ x\nnanoapp-core @ y\n", encoding="utf-8")
    env["NANOAPP_REQUIREMENTS"] = str(requirements)
    env["NANOAPP_CONSTRAINTS"] = str(tmp_path / "constraints.txt")
    (tmp_path / "constraints.txt").write_text("", encoding="utf-8")
    done = _run(["sh", str(SH)], env=env)
    assert done.returncode == 1
    assert "FAILED" in done.stderr
    assert "nanoapp-sdk" in done.stderr


# -- the real download path: a fake release folder over local http --------------------------------

FAKE_TAG = "v9.9.9"


def _fake_wheel(folder: Path, package: str, entry: str | None = None) -> Path:
    """A wheel with one module and, when ``entry`` is given, a ``nanoapp`` console script."""
    name = package.replace("_", "-")
    info = f"{package}-9.9.9.dist-info"
    files = {
        f"{package}/__init__.py": "def main():\n    print('fake nanoapp 9.9.9')\n",
        f"{info}/METADATA": f"Metadata-Version: 2.1\nName: {name}\nVersion: 9.9.9\n",
        f"{info}/WHEEL": "Wheel-Version: 1.0\nGenerator: test\nRoot-Is-Purelib: true\nTag: py3-none-any\n",
    }
    if entry:
        files[f"{info}/entry_points.txt"] = f"[console_scripts]\nnanoapp = {entry}\n"
    files[f"{info}/RECORD"] = (
        "".join(f"{path},,\n" for path in files) + f"{info}/RECORD,,\n"
    )
    wheel = folder / f"{package}-9.9.9-py3-none-any.whl"
    with zipfile.ZipFile(wheel, "w") as archive:
        for path, text in files.items():
            archive.writestr(path, text)
    return wheel


class _FakeReleases:
    """``<base>/latest`` answers 302 to ``/tag/v9.9.9``; ``<base>/download/v9.9.9/`` serves the files."""

    def __init__(self, root: Path) -> None:
        self.folder = root / "download" / FAKE_TAG
        self.folder.mkdir(parents=True)
        self.seen: list[str] = []
        seen, directory = self.seen, str(root)

        class Handler(http.server.SimpleHTTPRequestHandler):
            def __init__(self, *args: object, **kwargs: object) -> None:
                super().__init__(*args, directory=directory, **kwargs)  # type: ignore[arg-type]

            def do_GET(self) -> None:
                seen.append(self.path)
                if self.path == "/latest":
                    self.send_response(302)
                    self.send_header("Location", f"/tag/{FAKE_TAG}")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                super().do_GET()

            def log_message(self, *args: object) -> None:
                pass

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def __enter__(self) -> _FakeReleases:
        # The wheels are served from here: install-requirements.txt names their URLs.
        rows = []
        for name, package, entry in (
            ("nanoapp", "nanoapp", "nanoapp:main"),
            ("nanoapp-core", "nanoapp_core", None),
            ("nanoapp-sdk", "nanoapp_sdk", None),
        ):
            wheel = _fake_wheel(self.folder, package, entry)
            digest = hashlib.sha256(wheel.read_bytes()).hexdigest()
            rows.append(
                f"{name} @ {self.url}/download/{FAKE_TAG}/{wheel.name}#sha256={digest}"
            )
        (self.folder / "install-requirements.txt").write_text(
            "\n".join(rows) + "\n", encoding="utf-8", newline="\n"
        )
        (self.folder / "constraints.txt").write_text("# no pins\n", encoding="utf-8")
        self.thread.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=10)


def _check_the_fake_release_install(
    command: list[str], home: Path, releases: _FakeReleases, version: str | None
) -> None:
    env = _isolated_env(home)
    env["NANOAPP_RELEASES"] = releases.url + "/"
    if version:
        env["NANOAPP_VERSION"] = version
    done = _run(command, env=env, timeout=600)
    assert done.returncode == 0, f"{done.stdout}\n{done.stderr}"
    assert f"ok   NanoApp {FAKE_TAG[1:]}" in done.stdout
    seen = releases.seen
    assert ("/latest" in seen) == (version is None)
    assert f"/download/{FAKE_TAG}/install-requirements.txt" in seen
    assert f"/download/{FAKE_TAG}/constraints.txt" in seen
    for wheel in ("nanoapp", "nanoapp_core", "nanoapp_sdk"):
        assert f"/download/{FAKE_TAG}/{wheel}-9.9.9-py3-none-any.whl" in seen
    program = home / "bin" / ("nanoapp.exe" if sys.platform == "win32" else "nanoapp")
    assert program.exists(), done.stdout
    ran = _run([str(program)], env=env)
    assert ran.returncode == 0, ran.stdout + ran.stderr
    assert "fake nanoapp 9.9.9" in ran.stdout
    assert not list((home / "tmp").glob("nanoapp-install*"))


@NOT_ON_WINDOWS
@pytest.mark.parametrize("version", [None, "9.9.9", "v9.9.9"])
def test_sh_resolves_downloads_and_installs_from_a_release_folder(
    tmp_path: Path, version: str | None
) -> None:
    if shutil.which("uv") is None:
        pytest.skip("uv is needed")
    home = tmp_path / "home"
    home.mkdir()
    with _FakeReleases(tmp_path / "releases") as releases:
        _check_the_fake_release_install(["sh", str(SH)], home, releases, version)


@pytest.mark.skipif(
    sys.platform != "win32", reason="install.ps1 runs for real on Windows"
)
@pytest.mark.parametrize("how", ["file", "iex"])
@pytest.mark.parametrize("version", [None, "9.9.9", "v9.9.9"])
def test_ps1_resolves_downloads_and_installs_from_a_release_folder(
    tmp_path: Path, version: str | None, how: str
) -> None:
    shell = _powershell()
    if shell is None or shutil.which("uv") is None:
        pytest.skip("PowerShell and uv are needed")
    home = tmp_path / "home"
    home.mkdir()
    if how == "file":
        command = [shell, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(PS1)]
    else:
        command = [
            shell,
            "-NoProfile",
            "-Command",
            f"Get-Content -Raw -LiteralPath '{PS1}' | Invoke-Expression",
        ]
    with _FakeReleases(tmp_path / "releases") as releases:
        _check_the_fake_release_install(command, home, releases, version)


@NOT_ON_WINDOWS
def test_sh_cleans_up_on_exit_and_stops_on_a_signal() -> None:
    text = SH.read_text(encoding="utf-8")
    assert "trap cleanup EXIT\n" in text
    assert "trap 'exit 130' INT HUP TERM\n" in text


@NOT_ON_WINDOWS
def test_sh_says_where_nanoapp_is_when_uvs_folder_is_not_on_path(
    tmp_path: Path,
) -> None:
    if shutil.which("uv") is None:
        pytest.skip("uv is needed")
    home = tmp_path / "home"
    home.mkdir()
    with _FakeReleases(tmp_path / "releases") as releases:
        env = _isolated_env(home)
        env["NANOAPP_RELEASES"] = releases.url
        env["NANOAPP_VERSION"] = "9.9.9"
        done = _run(["sh", str(SH)], env=env, timeout=600)
        assert done.returncode == 0, done.stdout + done.stderr
        bin_dir = home / "bin"
        assert f"nanoapp is in {bin_dir}, which is not on your PATH" in done.stdout
        assert f"{bin_dir}/nanoapp --shortcuts remove" in done.stdout
        # on PATH: the line is not printed
        env["PATH"] = f"{bin_dir}{os.pathsep}{env['PATH']}"
        done = _run(["sh", str(SH)], env=env, timeout=600)
        assert done.returncode == 0, done.stdout + done.stderr
        assert "not on your PATH" not in done.stdout


@NOT_ON_WINDOWS
def test_sh_installs_its_own_uv_when_the_one_found_is_older_than_0_9(
    tmp_path: Path,
) -> None:
    old = tmp_path / "old" / "uv"
    old.parent.mkdir()
    old.write_text("#!/bin/sh\necho 'uv 0.8.22 (fake)'\n", encoding="utf-8")
    old.chmod(0o755)
    home = tmp_path / "home"
    home.mkdir()
    env = _isolated_env(home)
    env["UV"] = str(old)
    # A path with the basic tools but no curl: the script must get as far as wanting uv's own
    # installer, then fail there.
    tools = tmp_path / "tools"
    tools.mkdir()
    for tool in ("mktemp", "cut", "rm", "dirname", "sed", "tail", "tr", "cat"):
        found = shutil.which(tool)
        if found is None:
            pytest.skip(f"{tool} is needed")
        (tools / tool).symlink_to(found)
    env["PATH"] = str(tools)
    done = _run(["/bin/sh", str(SH)], env=env)
    assert done.returncode == 1
    assert f"{old} is older than uv 0.9" in done.stdout
    assert "curl is needed" in done.stderr
