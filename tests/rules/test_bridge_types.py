"""The bridge types that let `pyside6-qmllint` check every use of `NanoApp.Bridge`."""

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent.parent
SCRIPT = REPO / "scripts" / "bridge_types.py"
QML_DIR = REPO / "src" / "nanoapp" / "qml"


def find_qmllint() -> str | None:
    for name in ("pyside6-qmllint", "pyside6-qmllint.exe"):
        beside = Path(sys.executable).parent / name
        if beside.is_file():
            return str(beside)
    return shutil.which("pyside6-qmllint")


def lint(qml: Path) -> subprocess.CompletedProcess[str]:
    tool = find_qmllint()
    if tool is None:
        pytest.skip("pyside6-qmllint not found")
    return subprocess.run(
        [tool, "--max-warnings", "0", "-I", str(QML_DIR), str(qml)],
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )


def test_the_committed_types_are_current() -> None:
    done = subprocess.run(
        [sys.executable, str(SCRIPT), "--check"],
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert done.returncode == 0, done.stderr


def test_every_bridge_is_described_with_its_members() -> None:
    text = (QML_DIR / "NanoApp" / "Bridge" / "bridge.qmltypes").read_text(
        encoding="utf-8"
    )
    for name in ("Shell", "Users", "Projects", "Settings", "Language", "Finder"):
        assert f'exports: ["NanoApp.Bridge/{name} 1.0"]' in text
    assert 'name: "act"' in text
    assert 'name: "snapshot"; type: "QVariantMap"' in text
    for member in (
        'name: "find"',
        'name: "go"',
        'name: "setCommands"',
    ):
        assert member in text
    assert text.count('name: "openFolder"') == 2  # Users and Projects
    assert 'name: "refusedProblem"' in text  # the signal every bridge has from its base
    assert 'name: "failed"' not in text
    assert (
        (QML_DIR / "NanoApp" / "Bridge" / "qmldir")
        .read_text(encoding="utf-8")
        .startswith("module NanoApp.Bridge\n")
    )


@pytest.mark.parametrize(
    "member",
    [
        'Users.creat("x")',
        "Shell.usr",
        "Language.langauge",
        "Projects.remov()",
        'Finder.fnd("x")',
        "Shell.startSate",
    ],
)
def test_a_misspelt_member_is_reported(tmp_path: Path, member: str) -> None:
    qml = tmp_path / "Bad.qml"
    qml.write_text(
        f"import QtQuick\nimport NanoApp.Bridge\n\nItem {{\n    Component.onCompleted: {member}\n}}\n",
        encoding="utf-8",
    )
    done = lint(qml)
    assert done.returncode != 0, done.stdout + done.stderr
    assert "not found on type" in done.stdout + done.stderr


def test_the_real_members_are_clean(tmp_path: Path) -> None:
    qml = tmp_path / "Good.qml"
    qml.write_text(
        "import QtQuick\nimport NanoApp.Bridge\n\nItem {\n"
        "    property string who: Shell.snapshot.userName\n"
        "    property var all: Users.users\n"
        "    property var start: Shell.snapshot.windowWidth\n"
        "    Component.onCompleted: {\n"
        '        Users.create("x")\n'
        '        Language.act("setLanguage", {"code": "it"})\n'
        '        Projects.create("a")\n'
        '        Settings.act("openDataFolder", {})\n'
        '        Users.openFolder("x")\n'
        '        Projects.openFolder("x")\n'
        '        Finder.setCommands([{"id": "a", "title": "b"}])\n'
        '        Finder.find("x")\n'
        '        Finder.go({"kind": "user"})\n'
        '        Shell.act("setScheme", {"value": "dark"})\n'
        "    }\n"
        "    Connections {\n"
        "        target: Users\n"
        "        function onFailed(code, detail) { console.log(code, detail) }\n"
        "    }\n"
        "}\n",
        encoding="utf-8",
    )
    done = lint(qml)
    assert done.returncode == 0, done.stdout + done.stderr
