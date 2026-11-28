"""``register``: the five bridges as QML singletons, and the no-deletion rule."""

import ast
from pathlib import Path

import pytest
import shiboken6
from nanoapp import bridges as bridges_package
from nanoapp.bridges import Bridges, register
from nanoapp.bridges.context import AppContext
from nanoapp_core.names import SystemFolders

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
    qapp, load_qml, qml_engine, context: AppContext, tmp_path: Path
) -> None:
    made = register(context, tmp_path / "i18n", qml_engine)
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


CONNECTIONS = "import QtQuick\nItem { Connections { } }"
POPUP = "import QtQuick\nimport QtQuick.Controls\nItem { Popup { } ToolTip { } }"
USER_NAMES = """
import QtQml
import NanoApp.Bridge
QtObject { property string names: Users.users.map(u => u.name).join("|") }
"""


def new_engine():
    from nanoapp.app import QML_DIR
    from PySide6.QtQml import QQmlEngine

    engine = QQmlEngine()
    engine.addImportPath(str(QML_DIR))
    return engine


def create(engine, source: str):
    from PySide6.QtCore import QUrl
    from PySide6.QtQml import QQmlComponent

    component = QQmlComponent(engine)
    component.setData(source.encode("utf-8"), QUrl("inline.qml"))
    assert component.status() == QQmlComponent.Status.Ready, component.errorString()
    obj = component.create()
    assert obj is not None, component.errorString()
    return component, obj


def folders_in(root: Path) -> SystemFolders:
    return SystemFolders(
        settings=root / "cfg", logs=root / "logs", documents=root / "docs"
    )


def names_of(engine) -> list[str]:
    _component, obj = create(engine, USER_NAMES)
    found = obj.property("names")
    obj.deleteLater()
    return found.split("|") if found else []


def test_each_engine_sees_its_own_bridges(qapp, tmp_path: Path) -> None:
    first_engine, second_engine = new_engine(), new_engine()
    first = register(
        AppContext.load(folders_in(tmp_path / "one")), tmp_path / "i18n", first_engine
    )
    second = register(
        AppContext.load(folders_in(tmp_path / "two")), tmp_path / "i18n", second_engine
    )
    first.users.create("Ada")
    second.users.create("Bo")
    second.users.create("Cy")
    assert names_of(first_engine) == ["Ada"]
    assert sorted(names_of(second_engine)) == ["Bo", "Cy"]
    # The first engine still sees its own after the second was registered.
    first.users.create("Di")
    assert sorted(names_of(first_engine)) == ["Ada", "Di"]
    for engine in (first_engine, second_engine):
        shiboken6.delete(engine)


def test_plain_qml_loads_before_between_and_after_registrations(
    qapp, tmp_path: Path
) -> None:
    engines = []
    for n in range(3):
        bare, wired = new_engine(), new_engine()
        engines += [bare, wired]
        for engine in (bare, wired):
            create(engine, CONNECTIONS)
            create(engine, POPUP)
        register(
            AppContext.load(folders_in(tmp_path / str(n))), tmp_path / "i18n", wired
        )
        for engine in (bare, wired, new_engine()):
            create(engine, CONNECTIONS)
            create(engine, POPUP)
    for engine in engines:
        shiboken6.delete(engine)


def test_registering_five_times_in_a_row(qapp, tmp_path: Path) -> None:
    for n in range(5):
        engine = new_engine()
        made = register(
            AppContext.load(folders_in(tmp_path / str(n))), tmp_path / "i18n", engine
        )
        made.users.create(f"user{n}")
        assert names_of(engine) == [f"user{n}"]
        create(engine, CONNECTIONS)
        shiboken6.delete(engine)


def test_the_bridges_outlive_their_engine(qapp, context: AppContext, tmp_path: Path):
    engine = new_engine()
    made = register(context, tmp_path / "i18n", engine)
    made.users.create("Ada")
    assert names_of(engine) == ["Ada"]
    shiboken6.delete(engine)
    assert shiboken6.isValid(made.users)
    assert [u["name"] for u in made.users.users] == ["Ada"]


def test_an_engine_without_registration_sees_no_bridge(
    qapp, context: AppContext, tmp_path: Path
) -> None:
    from PySide6.QtCore import QUrl
    from PySide6.QtQml import QQmlComponent

    register(context, tmp_path / "i18n", new_engine())  # the types exist from now on
    bare = new_engine()
    messages: list[str] = []
    bare.warnings.connect(lambda found: messages.extend(w.toString() for w in found))
    component = QQmlComponent(bare)
    component.setData(USER_NAMES.encode("utf-8"), QUrl("inline.qml"))
    if component.status() == QQmlComponent.Status.Ready:
        component.create()
    assert component.status() != QQmlComponent.Status.Ready or messages, (
        "an engine with no bridges must report an error, not find some"
    )
    shiboken6.delete(bare)


def test_registering_an_engine_twice_raises_and_keeps_the_first(
    qapp, tmp_path: Path
) -> None:
    engine = new_engine()
    first = register(
        AppContext.load(folders_in(tmp_path / "one")), tmp_path / "i18n", engine
    )
    first.users.create("Ada")
    with pytest.raises(RuntimeError, match="one engine, one set of bridges"):
        register(
            AppContext.load(folders_in(tmp_path / "two")), tmp_path / "i18n", engine
        )
    assert names_of(engine) == ["Ada"]
    shiboken6.delete(engine)


def test_an_unregistered_engine_logs_one_warning_naming_the_fix(
    qapp, context: AppContext, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    register(context, tmp_path / "i18n", new_engine())  # the types exist from now on
    bare = new_engine()
    with caplog.at_level("WARNING", logger="nanoapp.app"):
        _component, obj = create(
            bare,
            "import QtQml\nimport NanoApp.Bridge\n"
            "QtObject { property var a: Users\n property var b: Shell }",
        )
    found = [r for r in caplog.records if r.name == "nanoapp.app"]
    assert len(found) == 1
    assert "no bridges" in found[0].getMessage()
    assert (
        "nanoapp.bridges.register(context, i18n_dir, engine)" in found[0].getMessage()
    )
    obj.deleteLater()
    shiboken6.delete(bare)


EXIT_SCRIPT = """
import sys, tempfile
from pathlib import Path
from PySide6.QtCore import QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlComponent, QQmlEngine
from nanoapp.app import QML_DIR
from nanoapp.bridges import AppContext, register
from nanoapp_core.names import SystemFolders

app = QGuiApplication(["exit-check"])
root = Path(tempfile.mkdtemp())
keep = []
for n in range(3):
    engine = QQmlEngine()
    engine.addImportPath(str(QML_DIR))
    folders = SystemFolders(root / str(n) / "c", root / str(n) / "l", root / str(n) / "d")
    made = register(AppContext.load(folders), root / "i18n", engine)
    made.users.create("Ada")
    component = QQmlComponent(engine)
    component.setData(b"import QtQml\\nimport NanoApp.Bridge\\nQtObject { property int n: Users.users.length }", QUrl("x.qml"))
    obj = component.create()
    assert obj.property("n") == 1, component.errorString()
    keep.append((engine, made, component, obj))
print("done")
"""


def test_the_interpreter_exits_cleanly_with_live_engines_and_bridges() -> None:
    import os
    import subprocess
    import sys

    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen"}
    result = subprocess.run(
        [sys.executable, "-c", EXIT_SCRIPT],
        capture_output=True,
        text=True,
        env=env,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr[-2000:]
    assert result.stdout.strip() == "done"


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
