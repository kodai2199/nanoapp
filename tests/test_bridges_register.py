"""``register``: the six bridges as QML singletons, and the no-deletion rule."""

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
NAMES = (
    "Shell",
    "Users",
    "Projects",
    "Settings",
    "Language",
    "Finder",
    "Bench",
    "Runs",
    "Experiments",
    "Run",
    "Queue",
    "Notifier",
    "Plugins",
    "Doctor",
    "Updates",
    "Analyses",
    "Compare",
    "Navigator",
)


def test_register_builds_and_wires_the_six(
    qapp, context: AppContext, tmp_path: Path
) -> None:
    made = register(context, tmp_path / "i18n")
    assert isinstance(made, Bridges)
    assert made.language.languages == [{"code": "en", "name": "English"}]
    made.users.create("a")
    assert made.shell.chooseUser("a")
    assert made.projects.create("g") == "g"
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
            property int projects: Projects.projects.length
            property bool isDefault: Settings.isDefault
        }
        """
    )
    assert root.property("scheme") == "system"
    assert root.property("users") == 1
    assert root.property("lang") == "en"
    assert root.property("projects") == 0
    assert root.property("isDefault") is True


def test_the_queue_singleton_is_found_from_qml(
    qapp, load_qml, qml_engine, context: AppContext, tmp_path: Path
) -> None:
    made = register(context, tmp_path / "i18n", qml_engine)
    root = load_qml(
        """
import QtQml
import NanoApp.Bridge
QtObject {
    property int waiting: Queue.waiting
    property bool on: Queue.on
    property int total: Queue.total
    property var held: Queue.held
    property var entries: Queue.entries
    property bool after: Queue.holdAfter
}
"""
    )
    assert root.property("waiting") == 0 and not root.property("on")
    assert root.property("total") == 0 and root.property("held") == {}
    assert root.property("entries") == [] and not root.property("after")
    assert made.queue.waiting == 0


def test_the_experiments_and_run_singletons_are_found_from_qml(
    qapp, load_qml, qml_engine, context: AppContext, tmp_path: Path
) -> None:
    register(context, tmp_path / "i18n", qml_engine)
    root = load_qml(
        """
import QtQml
import NanoApp.Bridge
QtObject {
    property int offers: Experiments.offers.length
    property bool loading: Experiments.loading
    property string last: Experiments.lastUsed
    property string state: Run.state
    property bool locked: Run.locked
    property int rows: Run.log.rowCount()
    property var experiment: Run.experiment
    property bool csv: Settings.exportCsv
    property bool png: Settings.exportPng
}
"""
    )
    assert root.property("offers") == 0 and root.property("last") == ""
    assert root.property("state") == "idle" and not root.property("locked")
    assert root.property("rows") == 0 and root.property("experiment") == {}
    assert root.property("csv") is True and root.property("png") is True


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


FORBIDDEN_ATTRIBUTES = (
    "rmtree",
    "rmdir",
    "rename",
    "unlink",
    "moveToTrash",
    "removedirs",
    "truncate",
    "removeRecursively",
    "write_text",
    "write_bytes",
)
OS_FUNCTIONS = (
    "remove",
    "rename",
    "replace",
    "unlink",
    "rmdir",
    "removedirs",
    "truncate",
)
WRITING = set("wxa+")


def _is_writing_mode(node: ast.Call) -> bool:
    """True when an `open(...)` call (builtin or `Path.open`) names a mode that writes."""
    modes = [kw.value for kw in node.keywords if kw.arg == "mode"]
    positions = (
        1 if isinstance(node.func, ast.Name) else 0
    )  # open(path, mode) / path.open(mode)
    if len(node.args) > positions:
        modes.append(node.args[positions])
    return any(
        isinstance(m, ast.Constant)
        and isinstance(m.value, str)
        and WRITING & set(m.value)
        for m in modes
    )


def located_calls(source: str) -> list[tuple[str, str]]:
    """(enclosing function, what) for every way `source` removes, moves, truncates, overwrites or
    writes a file other than by the trash. The function is "" at module level."""
    tree = ast.parse(source)
    os_names = {"os"}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            os_names |= {a.asname for a in node.names if a.name == "os" and a.asname}
    found: list[tuple[str, str]] = []

    def visit(node: ast.AST, function: str) -> None:
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            function = node.name
        add = lambda what: found.append((function, what))  # noqa: E731
        if isinstance(node, ast.ImportFrom):
            module = (node.module or "").split(".")[0]
            if module == "shutil":
                add(node.module or "shutil")
            if module == "os":
                add_all = [a.name for a in node.names if a.name in OS_FUNCTIONS]
                for name in add_all:
                    add(f"os.{name}")
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.split(".")[0] == "shutil":
                    add(alias.name)
        elif isinstance(node, ast.Attribute):
            owner = node.value.id if isinstance(node.value, ast.Name) else ""
            if node.attr in FORBIDDEN_ATTRIBUTES:
                add(node.attr)
            elif node.attr in OS_FUNCTIONS and owner in os_names:
                add(f"os.{node.attr}")
            elif node.attr == "remove" and (
                owner == "QFile"
                or (
                    isinstance(node.value, ast.Call)
                    and isinstance(node.value.func, ast.Name)
                    and node.value.func.id == "QFile"
                )
            ):
                add("QFile.remove")
            if node.attr == "QSaveFile":
                add("QSaveFile")
        elif isinstance(node, ast.Name) and node.id == "QSaveFile":
            add("QSaveFile")
        elif isinstance(node, ast.alias) and node.name == "QSaveFile":
            add("QSaveFile")
        if isinstance(node, ast.Call):
            named_open = isinstance(node.func, ast.Name) and node.func.id == "open"
            method_open = (
                isinstance(node.func, ast.Attribute) and node.func.attr == "open"
            )
            if (named_open or method_open) and _is_writing_mode(node):
                add("open-write")
            # Path.replace takes one argument; str.replace takes two.
            if (
                isinstance(node.func, ast.Attribute)
                and node.func.attr == "replace"
                and len(node.args) == 1
            ):
                add("Path.replace")
        for child in ast.iter_child_nodes(node):
            visit(child, function)

    visit(tree, "")
    return found


def deleting_calls(source: str) -> list[str]:
    """Every way `source` removes, moves, truncates or writes a file, by name."""
    return [what for _, what in located_calls(source)]


# Where a flagged call is allowed: (file, function) -> what. Nothing else in src/nanoapp may.
ALLOWED: dict[tuple[str, str], set[str]] = {
    # The trash is the only way the app removes anything.
    ("bridges/trash.py", "move_to_trash"): {"moveToTrash"},
    # The writability probe makes a file with its own unique name inside the data folder and removes
    # only that file.
    ("bridges/settings.py", "_prove_writable"): {"unlink", "open-write"},
    # `--shortcuts` makes and takes away the icon files NanoApp itself made (M7, Q7 a): they are
    # the app's own files, not the user's data, so they do not go to the trash.
    ("shortcuts.py", ""): {"shutil"},
    ("shortcuts.py", "_text"): {"write_text"},
    ("shortcuts.py", "_make_macos"): {"write_bytes"},
    ("shortcuts.py", "remove"): {"rmtree", "os.remove"},
    # What the app itself made and nobody recorded: the half-made clone in plugins/.incoming
    # (only that folder) and the temporary folder of an update that was cancelled or replaced.
    ("bridges/plugins.py", ""): {"shutil"},
    ("bridges/plugins.py", "clear_incoming"): {"rmtree"},
    ("bridges/updates.py", ""): {"shutil"},
    ("bridges/updates.py", "_discard_work"): {"rmtree"},
    # the self-test writes its bench into a temporary folder it removes itself.
    ("selftest.py", "_execute"): {"write_text"},
    # the Settings pictures write four plugin manifests into the pictures' own work folder.
    ("shots.py", "_fake_settings"): {"write_text"},
    # the steady pictures' work folder (`<temp>/nanoapp-sample`) is the tool's own: it made it and
    # removes it when the pictures are done.
    ("shots.py", ""): {"shutil"},
    ("shots.py", "_sample_folder"): {"rmtree"},
}
# shots.py otherwise needs no allowance: it saves pictures with QImage.save and the sample data with
# the core's `write_json`, neither of which is flagged. A flagged call there would be reported.


def test_nothing_in_the_app_deletes_or_moves_outright() -> None:
    found = {}
    for path in sources():
        key = path.relative_to(SRC).as_posix()
        bad = [
            f"{function or '<module>'}: {what}"
            for function, what in located_calls(path.read_text("utf-8"))
            if what not in ALLOWED.get((key, function), ())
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
        "from os import remove",
        "from os import rename",
        "from os import replace",
        "from os import unlink",
        "from os import rmdir",
        "from os import removedirs",
        "from os import truncate",
        "import os as o\no.remove(p)",
        "import os as o\no.unlink(p)",
        "os.unlink(p)",
        "os.removedirs(p)",
        "os.truncate(p, 0)",
        "QFile.remove(p)",
        "QFile(p).remove()",
        "QDir(p).removeRecursively()",
        "QDir.removeRecursively(p)",
        "QDir(p).rmdir('x')",
        "from PySide6.QtCore import QSaveFile",
        "QSaveFile(p)",
        "x = QtCore.QSaveFile(p)",
        "open(p, 'w')",
        "open(p, 'wb')",
        "open(p, mode='a')",
        "open(p, 'r+')",
        "open(p, 'xb')",
        "p.open('w')",
        "p.open(mode='wb')",
        "p.write_text('x')",
        "p.write_bytes(b'x')",
    ],
)
def test_the_source_check_sees_each_forbidden_call(line: str) -> None:
    assert deleting_calls(line), line


@pytest.mark.parametrize(
    "line",
    [
        "x.replace('a', 'b')\nreplace(plan, a=1)",
        "items.remove(3)",
        "open(p)",
        "open(p, 'r')",
        "open(p, 'rb')",
        "p.open()",
        "p.open('rb')",
        "p.read_text()",
        "file.open(QIODevice.OpenModeFlag.ReadOnly)",
        "import os\nos.path.join(a, b)\nos.environ.get('x')",
        "from os import path",
    ],
)
def test_the_source_check_leaves_harmless_calls_alone(line: str) -> None:
    assert deleting_calls(line) == [], line


def test_the_check_says_in_which_function_a_call_is() -> None:
    source = (
        "def probe():\n    p.unlink()\n\ndef other():\n    p.unlink()\nq.unlink()\n"
    )
    assert located_calls(source) == [
        ("probe", "unlink"),
        ("other", "unlink"),
        ("", "unlink"),
    ]


def test_unlink_is_only_in_the_settings_probe() -> None:
    found = [
        (p.relative_to(SRC).as_posix(), function)
        for p in sources()
        for function, what in located_calls(p.read_text("utf-8"))
        if what == "unlink"
    ]
    assert found == [("bridges/settings.py", "_prove_writable")]
