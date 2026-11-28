"""``register``: the five bridges as QML singletons, and the no-deletion rule."""

import ast
from pathlib import Path

import pytest
from nanoapp import bridges as bridges_package
from nanoapp.bridges import Bridges, register
from nanoapp.bridges.context import AppContext

pytest_plugins = ("tests.bridges_support",)

SRC = Path(__file__).resolve().parent.parent / "src" / "nanoapp"
NAMES = ("Shell", "Users", "Groups", "Settings", "Language")


def test_register_builds_and_wires_the_five(
    qapp, context: AppContext, tmp_path: Path
) -> None:
    made = register(context, tmp_path / "i18n")
    assert isinstance(made, Bridges)
    assert made.language.languages == [{"code": "en", "name": "English"}]
    made.users.create("a")
    assert made.shell.chooseUser("a")
    assert made.groups.create("g") == "g"
    assert made.language.engine is None


def test_register_twice_in_one_process_does_not_crash(
    qapp, context: AppContext, tmp_path: Path
) -> None:
    first = register(context, tmp_path / "i18n")
    second = register(AppContext.load(context.folders), tmp_path / "i18n")
    assert first.shell is not second.shell


def test_the_singletons_are_found_from_qml(
    qapp, load_qml, context: AppContext, tmp_path: Path
) -> None:
    made = register(context, tmp_path / "i18n")
    made.users.create("Élodie")
    root = load_qml(
        """
        import QtQml
        import NanoApp.Bridge
        QtObject {
            property string scheme: Shell.scheme
            property int users: Users.users.length
            property string lang: Language.language
            property int groups: Groups.groups.length
            property bool isDefault: Settings.isDefault
        }
        """
    )
    assert root.property("scheme") == "system"
    assert root.property("users") == 1
    assert root.property("lang") == "en"
    assert root.property("groups") == 0
    assert root.property("isDefault") is True


def test_the_bridge_names_are_the_documented_ones() -> None:
    assert [f for f in Bridges.__dataclass_fields__] == [n.lower() for n in NAMES]
    assert bridges_package.register is register


def sources() -> list[Path]:
    return sorted(SRC.rglob("*.py"))


def deleting_calls(source: str) -> list[str]:
    """Every way the source could remove, move or replace a file other than by the trash."""
    found = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import | ast.ImportFrom):
            modules = (
                [node.module or ""]
                if isinstance(node, ast.ImportFrom)
                else [a.name for a in node.names]
            )
            found += [m for m in modules if m.split(".")[0] == "shutil"]
        elif isinstance(node, ast.Attribute):
            owner = node.value.id if isinstance(node.value, ast.Name) else ""
            if node.attr in ("rmtree", "rmdir", "rename", "unlink", "moveToTrash"):
                found.append(node.attr)
            elif node.attr in ("remove", "replace") and owner == "os":
                found.append(f"os.{node.attr}")
    for node in ast.walk(ast.parse(source)):
        # Path.replace takes one argument; str.replace takes two.
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "replace"
            and len(node.args) == 1
        ):
            found.append("Path.replace")
    return found


def test_nothing_in_the_app_deletes_or_moves_outright() -> None:
    allowed = {"bridges/settings.py": {"unlink"}, "bridges/trash.py": {"moveToTrash"}}
    found = {}
    for path in sources():
        key = path.relative_to(SRC).as_posix()
        bad = [
            w
            for w in deleting_calls(path.read_text("utf-8"))
            if w not in allowed.get(key, ())
        ]
        if bad:
            found[key] = bad
    assert found == {}


@pytest.mark.parametrize(
    "line",
    [
        "import shutil",
        "from shutil import move",
        "shutil.rmtree(p)",
        "os.remove(p)",
        "os.rename(a, b)",
        "os.replace(a, b)",
        "p.rename(q)",
        "p.replace(q)",
        "p.rmdir()",
        "p.unlink()",
    ],
)
def test_the_source_check_sees_each_forbidden_call(line: str) -> None:
    assert deleting_calls(line)


def test_the_source_check_leaves_string_replace_alone() -> None:
    assert deleting_calls("x.replace('a', 'b')\nreplace(profile, a=1)") == []


def test_unlink_is_only_in_the_settings_probe() -> None:
    found = [
        p.relative_to(SRC).as_posix()
        for p in sources()
        if "unlink" in deleting_calls(p.read_text("utf-8"))
    ]
    assert found == ["bridges/settings.py"]
