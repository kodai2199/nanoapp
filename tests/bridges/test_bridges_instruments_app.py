"""The instruments in the app: the window closes after the instruments, the singleton is the same in two engines."""

import threading
from pathlib import Path
from typing import Any

from nanoapp_core.names import SystemFolders
from nanoapp_sdk.problem import Problem
from nanoapp_core.settings import AppSettings

from nanoapp.bridges import AppContext, register
from tests.bridges_support import FakeFactory, settle, until

pytest_plugins = ("tests.bridges_support",)

REPO = Path(__file__).resolve().parent.parent.parent


def context_for(tmp_path: Path, live_factory: Any) -> AppContext:
    folders = SystemFolders(
        settings=tmp_path / "cfg", logs=tmp_path / "logs", documents=tmp_path / "docs"
    )
    return AppContext(
        folders,
        AppSettings(data_folder=tmp_path / "data"),
        app_root=None,
        live_factory=live_factory,
    )


def test_a_window_close_waits_for_the_instruments(
    qapp: Any, start_app: Any, tmp_path: Path
) -> None:
    fake = FakeFactory()
    gate = threading.Event()
    fake.setup = lambda live: setattr(live, "close_gate", gate)
    context = context_for(tmp_path, fake)
    data_folder = context.data_folder
    shown = start_app(context=context)
    bridges = shown.running.bridges
    folder = bridges.users.create("u")
    assert bridges.shell.chooseUser(folder)
    user = data_folder.user(folder)
    made = data_folder.project_folder(user, "g")
    bridges.projects.refresh()
    assert bridges.shell.chooseProject(made.relative_to(user.folder).as_posix())
    until(lambda: bridges.instruments.active, what="the instruments")
    window = shown.running.window
    assert window.close() is False  # the request is held
    assert window.isVisible()
    until(lambda: fake.live.closing.is_set(), what="the close")
    assert window.isVisible() and bridges.instruments.closing
    gate.set()
    until(lambda: not window.isVisible(), what="the window to close")
    assert fake.live.closed.is_set()


def test_a_window_without_a_set_of_instruments_closes_at_once(
    qapp: Any, start_app: Any, tmp_path: Path
) -> None:
    shown = start_app(context=context_for(tmp_path, FakeFactory()))
    window = shown.running.window
    assert window.close() is True


def test_starting_the_app_writes_nothing(
    qapp: Any, start_app: Any, tmp_path: Path
) -> None:
    before = {p for p in tmp_path.rglob("*")}
    shown = start_app(context=context_for(tmp_path, FakeFactory()))
    assert shown.running.bridges.instruments.active is False
    written = {p for p in tmp_path.rglob("*")} - before
    names = {
        p.name for p in written if p.is_file() and not p.name.startswith("nanoapp.log")
    }
    assert names == set(), names


READ = """
import QtQml
import NanoApp.Bridge
QtObject {
    property bool ready: Instruments.ready
    property bool active: Instruments.active
    property string next: Instruments.todo.code
    property string suggested: Instruments.suggestName("x")
    property int instruments: Instruments.instruments.length
}
"""


def test_the_instruments_singleton_is_found_in_two_engines_of_one_process(
    qapp: Any, load_qml: Any, qml_engine: Any, tmp_path: Path
) -> None:
    from PySide6.QtQml import QQmlComponent, QQmlEngine

    from nanoapp.app import QML_DIR

    first = register(
        context_for(tmp_path / "one", FakeFactory()), tmp_path / "i18n", qml_engine
    )
    root = load_qml(READ)
    assert root.property("ready") is False and root.property("active") is False
    assert (
        root.property("suggested") == "instrument1"
        and root.property("instruments") == 0
    )
    second_engine = QQmlEngine()
    second_engine.addImportPath(str(QML_DIR))
    second = register(
        context_for(tmp_path / "two", FakeFactory()), tmp_path / "i18n", second_engine
    )
    component = QQmlComponent(second_engine)
    component.setData(READ.encode(), "inline.qml")
    other = component.create()
    assert other is not None, component.errorString()
    assert other.property("next") == ""
    assert first.instruments is not second.instruments
    # a slot is callable through the singleton
    check = QQmlComponent(second_engine)
    check.setData(
        b"import QtQml\nimport NanoApp.Bridge\nQtObject { Component.onCompleted: Instruments.zero() }",
        "call.qml",
    )
    seen: list[tuple[Any, ...]] = []
    second.instruments.refusedProblem.connect(lambda *a: seen.append(a))
    made = check.create()
    assert made is not None, check.errorString()
    assert [(a, p["code"]) for a, p in seen] == [("zero", "closed")]


def in_project(shown: Any, context: AppContext) -> Any:
    """The shown app with a user working in project `g`, the instruments open (a fake)."""
    bridges = shown.running.bridges
    folder = bridges.users.create("u")
    assert bridges.shell.chooseUser(folder)
    user = context.data_folder.user(folder)
    made = context.data_folder.project_folder(user, "g")
    bridges.projects.refresh()
    assert bridges.shell.chooseProject(made.relative_to(user.folder).as_posix())
    until(lambda: bridges.instruments.active, what="the instruments")
    return bridges


def test_a_window_close_zeroes_then_closes_and_shows_a_failed_close_nowhere(
    qapp: Any, start_app: Any, tmp_path: Path
) -> None:
    from nanoapp_core.live.views import NotSafe

    fake = FakeFactory()
    context = context_for(tmp_path, fake)
    shown = start_app(context=context)
    bridges = in_project(shown, context)
    fake.live.not_safe = (
        NotSafe("gate", "smu1:a", Problem("driver-said", {"detail": "did not answer"})),
    )
    told: list[tuple] = []
    bridges.instruments.refusedProblem.connect(
        lambda action, problem: told.append((action, problem["code"], problem["facts"]))
    )
    window = shown.running.window
    window.close()
    until(lambda: not window.isVisible(), what="the window to close")
    assert fake.live.calls[-2:] == [("zero",), ("close",)]
    assert told == [("leave", "close-unconfirmed", {"channels": ["gate smu1:a"]})]


def test_a_window_close_during_the_open_does_not_wait_for_it(
    qapp: Any, start_app: Any, tmp_path: Path
) -> None:
    fake = FakeFactory()
    gate = threading.Event()

    def setup(live: Any) -> None:
        live.open_gate = gate
        live.open_error = RuntimeError("never opens")

    fake.setup = setup
    context = context_for(tmp_path, fake)
    shown = start_app(context=context)
    bridges = shown.running.bridges
    folder = bridges.users.create("u")
    bridges.shell.chooseUser(folder)
    user = context.data_folder.user(folder)
    made = context.data_folder.project_folder(user, "g")
    bridges.projects.refresh()
    bridges.shell.chooseProject(made.relative_to(user.folder).as_posix())
    until(lambda: fake.made and fake.live.opened.is_set())
    window = shown.running.window
    window.close()
    until(lambda: not window.isVisible(), what="the window to close")
    assert not fake.live.called("close")  # the open is still blocked
    gate.set()
    until(
        lambda: fake.live.called("close"), what="the half-opened instruments to close"
    )


def test_a_window_close_with_channels_not_safe_stays_open_until_leave_anyway(
    qapp: Any, start_app: Any, tmp_path: Path
) -> None:
    from nanoapp_core.live.views import NotSafe

    fake = FakeFactory()
    context = context_for(tmp_path, fake)
    shown = start_app(context=context)
    bridges = in_project(shown, context)
    fake.live.zero_not_safe = (
        NotSafe("gate", "smu1:a", Problem("driver-said", {"detail": "did not answer"})),
    )
    stuck: list[tuple] = []
    bridges.instruments.leaveStuck.connect(lambda: stuck.append(()))
    window = shown.running.window
    window.close()
    until(lambda: stuck, what="leaveStuck")
    settle()
    assert window.isVisible() and bridges.instruments.notSafe[0]["role"] == "gate"
    window.close()  # asked again: the zero is tried again, still stuck, still open
    until(lambda: len(stuck) == 2)
    assert window.isVisible() and fake.live.called("zero") == [(), ()]
    assert fake.live.called("close") == [] and bridges.instruments.active
    bridges.instruments.leaveAnyway()
    until(lambda: not window.isVisible(), what="the window to close")
    assert fake.live.called("close") == [()]
