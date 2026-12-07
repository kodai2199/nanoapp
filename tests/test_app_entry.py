"""The app's entry point exists, imports without opening anything and starts (M4 spec, F7, F9)."""

import os
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
OFFSCREEN = {**os.environ, "QT_QPA_PLATFORM": "offscreen"}


def run(*args: str, env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, *args],
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )


def test_importing_the_app_creates_no_application() -> None:
    code = (
        "import nanoapp.app\n"
        "from PySide6.QtGui import QGuiApplication\n"
        "assert QGuiApplication.instance() is None\n"
        "import sys\n"
        "assert 'PySide6.QtQml' not in sys.modules\n"
    )
    done = run("-c", code, env=OFFSCREEN)
    assert done.returncode == 0, done.stderr


def test_the_script_entry_names_the_app_main() -> None:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert project["project"]["scripts"]["nanoapp"] == "nanoapp.app:main"


def test_check_loads_the_window_and_returns() -> None:
    done = run("-m", "nanoapp", "--check", env=OFFSCREEN)
    assert done.returncode == 0, done.stderr


def test_check_fails_and_names_the_qml_error(tmp_path: Path) -> None:
    screens = tmp_path / "NanoApp" / "Screens"
    screens.mkdir(parents=True)
    (screens / "qmldir").write_text(
        "module NanoApp.Screens\nMain 1.0 Main.qml\n", encoding="utf-8"
    )
    (screens / "Main.qml").write_text(
        "import QtQuick\nItem { nonexistentProperty: 1 }\n", encoding="utf-8"
    )
    done = run(
        "-m", "nanoapp", "--check", env={**OFFSCREEN, "NANOAPP_QML_DIR": str(tmp_path)}
    )
    assert done.returncode == 1
    assert "nonexistentProperty" in done.stderr


def test_linux_pickers_go_through_the_desktop_portal() -> None:
    from nanoapp.app import _system_dialogs

    env: dict[str, str] = {}
    _system_dialogs(env, "linux")
    assert env == {"QT_QPA_PLATFORMTHEME": "xdgdesktopportal"}


@pytest.mark.parametrize(
    ("env", "platform"),
    [
        ({"QT_QPA_PLATFORMTHEME": "gtk3"}, "linux"),  # chosen by the user: kept
        ({"QT_QPA_PLATFORM": "offscreen"}, "linux"),  # tests
        ({}, "win32"),  # native pickers already
        ({}, "darwin"),
    ],
)
def test_a_chosen_theme_other_systems_and_tests_are_left_alone(
    env: dict[str, str], platform: str
) -> None:
    from nanoapp.app import _system_dialogs

    before = dict(env)
    _system_dialogs(env, platform)
    assert env == before
