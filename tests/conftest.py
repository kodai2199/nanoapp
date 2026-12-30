"""Shared Qt fixtures for the tests that cross packages (M4 spec).

The environment is set before any Qt import, and PySide6 is imported inside the
fixtures only, so a test that needs no Qt pays nothing. The repository's root
`conftest.py` (fake home) is untouched.
"""

import os
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_CONTROLS_STYLE", "Basic")


def require_exposed(exposed: bool) -> None:
    """Pass when the window was drawn; else skip, or fail when NANOAPP_REQUIRE_DRAW is set.

    CI sets the variable: there a window that never appears is a break, not a reason to skip.
    """
    if exposed:
        return
    message = "this system cannot draw a window off-screen"
    if os.environ.get("NANOAPP_REQUIRE_DRAW"):
        pytest.fail(f"{message} (NANOAPP_REQUIRE_DRAW is set, so drawing is required)")
    pytest.skip(message)


def require_pyarrow(found: bool) -> None:
    """Pass when pyarrow can be installed offline; else skip, or fail when NANOAPP_REQUIRE_PYARROW is set.

    The nightly job (`full.yml`) warms uv's cache and sets the variable: there the pulses gate must run.
    """
    if found:
        return
    message = "pyarrow is not in uv's offline cache"
    if os.environ.get("NANOAPP_REQUIRE_PYARROW"):
        pytest.fail(f"{message} (NANOAPP_REQUIRE_PYARROW is set, so it is required)")
    pytest.skip(message)


@pytest.fixture(autouse=True)
def _collect_between_tests() -> Iterator[None]:
    """No automatic collection during a test, one on the main thread after it, as the app does
    (`app.py`): an automatic one can free Qt objects while a bridge's thread still uses them, and the
    test process dies of a segmentation fault."""
    import gc

    was = gc.isenabled()
    gc.disable()
    try:
        yield
    finally:
        gc.collect()
        # What lives on now (modules, the engine, session fixtures) leaves the next collection's walk:
        # without this each one crawled the whole heap, about 0.3 s a test late in a worker.
        gc.freeze()
        if was:
            gc.enable()


@pytest.fixture(autouse=True)
def no_object_name_fallback(request: pytest.FixtureRequest) -> Iterator[None]:
    """A test of a module listed in `tests/harness/converted.py` reaches items through declared
    handles: `Screen.handle` recording an objectName fallback (see `FALLBACKS`) fails it. The
    guards in `tests/rules` rely on this instead of re-running those modules."""
    from tests.harness import screen
    from tests.harness.converted import CHECKED

    scope = CHECKED.get(request.node.path.name)
    if scope is None:
        yield
        return
    screen.FALLBACKS.clear()
    yield
    kind, prefix = scope
    found = sorted(
        path
        for seen, path in screen.FALLBACKS
        if (not kind or seen == kind) and path.startswith(prefix)
    )
    assert found == [], f"{kind or 'screen'} paths with no declared property: {found}"


@pytest.fixture(scope="session")
def qapp() -> Any:
    """The one QGuiApplication of the test process (an existing one is reused)."""
    from PySide6.QtGui import QGuiApplication

    from nanoapp import fonts

    app = QGuiApplication.instance() or QGuiApplication(["nanoapp-tests"])
    # Inter everywhere, so tests measure the font the app ships.
    if family := fonts.load():
        font = app.font()
        font.setFamily(family)
        app.setFont(font)
    yield app


@pytest.fixture
def widen_font(qapp: Any) -> Iterator[Callable[[int], None]]:
    """`widen(percent)` spaces the letters of the application font, as a wider font would."""
    from PySide6.QtGui import QFont, QGuiApplication

    original = QGuiApplication.font()

    def widen(percent: int) -> None:
        font = QGuiApplication.font()
        font.setLetterSpacing(QFont.SpacingType.PercentageSpacing, percent)
        QGuiApplication.setFont(font)

    yield widen
    QGuiApplication.setFont(original)


@pytest.fixture
def keep_app_font(qapp: Any) -> Iterator[None]:
    """Put the application font back after a test that changes it."""
    from PySide6.QtGui import QGuiApplication

    original = QGuiApplication.font()
    yield
    QGuiApplication.setFont(original)


@pytest.fixture
def qml_engine(qapp: Any) -> Iterator[Any]:
    """A QQmlEngine that finds the app's QML modules, deleted after the test."""
    import shiboken6
    from PySide6.QtCore import QEvent
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtQml import QQmlEngine

    from nanoapp.app import QML_DIR
    from nanoapp.formatqml import register_type as register_format
    from nanoapp.plot import register_type

    register_format()  # the controls write numbers with it
    register_type()  # the tests make plot feeds in QML
    engine = QQmlEngine()
    engine.addImportPath(str(QML_DIR))
    yield engine
    # Items a view released wait for a deferred delete: run it while the engine is still alive.
    QGuiApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    shiboken6.delete(engine)


@pytest.fixture
def process_events(qapp: Any) -> Callable[[], None]:
    """Let bindings and queued signals settle."""

    def run() -> None:
        qapp.processEvents()
        qapp.processEvents()

    return run


@pytest.fixture
def load_qml(qml_engine: Any) -> Iterator[Callable[..., Any]]:
    """Create an object from QML text; fail the test with the QML errors if it does not load."""
    from PySide6.QtCore import QEvent, QUrl
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtQml import QQmlComponent

    made: list[tuple[Any, Any]] = []

    def load(source: str, **initial: Any) -> Any:
        component = QQmlComponent(qml_engine)
        component.setData(source.encode("utf-8"), QUrl("inline.qml"))
        if component.status() != QQmlComponent.Status.Ready:
            pytest.fail("QML did not load:\n" + component.errorString())
        obj = component.createWithInitialProperties(initial)
        if obj is None or component.isError():
            pytest.fail("QML object not created:\n" + component.errorString())
        made.append((component, obj))
        return obj

    yield load
    for _component, obj in reversed(made):
        obj.deleteLater()
    QGuiApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    made.clear()


_WINDOW_SOURCE = """
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import NanoApp.Controls
import NanoApp.Screens
import NanoApp.Theme

ApplicationWindow {{
    id: win
    width: {width}
    height: {height}
    color: Theme.surface
    Component.onCompleted: Theme.scheme = "{scheme}"
{content}
}}
"""


class ShownWindow:
    """An ApplicationWindow shown off-screen, with helpers to send keys and read the focus."""

    def __init__(self, window: Any, warnings: list[str]) -> None:
        self.window = window
        self.warnings = warnings

    def settle(self) -> None:
        """Deliver the queued events (bindings, signals); it never sleeps."""
        from PySide6.QtGui import QGuiApplication

        QGuiApplication.processEvents()
        QGuiApplication.processEvents()

    def wait_until(
        self, predicate: Callable[[], Any], message: str, timeout: int = 30_000
    ) -> None:
        """Run the event loop until `predicate()` is true; fail with `message` after `timeout` ms."""
        from PySide6.QtCore import QElapsedTimer
        from PySide6.QtGui import QGuiApplication

        clock = QElapsedTimer()
        clock.start()
        while not predicate():
            if clock.hasExpired(timeout):
                pytest.fail(f"timeout after {timeout} ms: {message}")
            QGuiApplication.processEvents()
            # not `QTest.qWait`: it holds the GIL while it sleeps, so a bridge's worker thread
            # (a run opening, a plugin scan) gets it back only every 5 ms and takes seconds
            time.sleep(0.001)

    def wait_images(self) -> None:
        """Wait until no Image of the window is still loading."""

        from tests.harness.items import walk

        def loading() -> bool:
            for item in walk(self.window.contentItem(), "the images"):
                source = item.property("source")
                # An Image: a source that is set and a picture that is not fully loaded yet.
                if (
                    source is not None
                    and getattr(source, "toString", lambda: str(source))() != ""
                    and item.property("progress") is not None
                    and item.property("progress") < 1
                ):
                    return True
            return False

        self.settle()
        self.wait_until(lambda: not loading(), "an image is still loading")
        self.settle()

    def grab(self) -> Any:
        """The window as a QImage, after the frame is drawn."""
        self.settle()
        return self.window.grabWindow()

    def centre(self, item: Any) -> Any:
        from PySide6.QtCore import QPointF

        return item.mapToScene(QPointF(item.width() / 2, item.height() / 2)).toPoint()

    def hover(self, item: Any) -> None:
        from PySide6.QtCore import QPoint
        from PySide6.QtTest import QTest

        QTest.mouseMove(self.window, QPoint(0, 0))
        QTest.mouseMove(self.window, self.centre(item))
        self.settle()

    def park_pointer(self) -> None:
        """Leave the pointer in the corner, away from anything that opens under it: a
        menu that opens under a resting pointer highlights the row beneath it when the
        next frame comes (late on a loaded machine)."""
        from PySide6.QtCore import QPoint
        from PySide6.QtTest import QTest

        QTest.mouseMove(self.window, QPoint(0, 0))
        self.settle()

    def press(self, item: Any) -> None:
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        self.window.grabWindow()  # the layout placed, as in `click_at`
        QTest.mousePress(
            self.window,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            self.centre(item),
        )
        self.settle()

    def release(self, item: Any) -> None:
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        QTest.mouseRelease(
            self.window,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            self.centre(item),
        )
        self.settle()

    def key(self, key: Any, modifier: Any = None) -> None:
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        QTest.keyClick(
            self.window,
            key,
            Qt.KeyboardModifier.NoModifier if modifier is None else modifier,
        )
        self.settle()

    def tab(self, times: int = 1) -> None:
        from PySide6.QtCore import Qt

        for _ in range(times):
            self.key(Qt.Key.Key_Tab)

    def type(self, text: str) -> None:
        from PySide6.QtTest import QTest

        for character in text:
            QTest.keyClick(self.window, character)
        self.settle()

    def find(self, name: str) -> Any:
        """The object named `name`: by object tree first, then by walking the visual items."""
        from PySide6.QtCore import QObject

        from tests.harness.items import checked_object, walk

        found = self.window.findChild(QObject, name)
        if found is None:
            for item in walk(self.window.contentItem(), f"looking for {name!r}"):
                if item.objectName() == name:
                    found = item
                    break
        assert found is not None, f"no object named {name!r}"
        # a wrapper is good for the turn it was found in: keep the name, not the item
        return checked_object(found, f"the object {name!r}")

    def focus_item(self) -> Any:
        return self.window.activeFocusItem()

    def focus_names(self) -> list[str]:
        """The objectNames from the focused item upwards (focus rings left out)."""
        from tests.harness.items import ancestors

        focused = self.focus_item()
        if focused is None:
            return []
        return [
            item.objectName()
            for item in ancestors(focused, "the focus")
            if item.objectName() and item.objectName() != "focusRing"
        ]

    def focus_name(self) -> str:
        """The nearest objectName from the focused item upwards."""
        names = self.focus_names()
        return names[0] if names else ""

    def click(self, item: Any) -> None:
        """Click the middle of `item`, once its layout is polished."""
        self.click_at(item)

    def click_at(
        self,
        item: Any,
        button: Any = None,
        across: float = 0.5,
        double: bool = False,
    ) -> None:
        """Click `item` at `across` of its width, middle of its height.

        `button` is the left one unless given; `double` sends a double click."""
        from PySide6.QtCore import QPointF, Qt
        from PySide6.QtTest import QTest

        # The layout is polished on the next frame, not by the event loop: a click
        # that works out its point before then hits where the item was (a card
        # still 0 wide), and nothing. So draw a frame first.
        self.window.grabWindow()
        self.scroll_into_view(item)
        point = item.mapToScene(
            QPointF(item.width() * across, item.height() / 2)
        ).toPoint()
        send = QTest.mouseDClick if double else QTest.mouseClick
        send(
            self.window,
            Qt.MouseButton.LeftButton if button is None else button,
            Qt.KeyboardModifier.NoModifier,
            point,
        )
        self.settle()

    def scroll_into_view(self, item: Any) -> None:
        """Scroll the nearest scrolling area above `item` so that it is on screen, as a person would."""
        from PySide6.QtCore import QPointF

        area = item.parentItem()
        # the nearest area that has more to show than its height (a grid that holds all its cards does not scroll)
        while area is not None and (
            area.property("contentY") is None
            or area.property("contentHeight") <= area.height()
        ):
            area = area.parentItem()
        if area is None:
            return
        top = item.mapToItem(area.property("contentItem"), QPointF(0, 0)).y()
        bottom = top + item.height()
        at = area.property("contentY")
        if top < at:
            area.setProperty("contentY", max(0.0, top - 8))
        elif bottom > at + area.height():
            area.setProperty("contentY", bottom - area.height() + 8)
        self.window.grabWindow()

    @staticmethod
    def ring_visible(item: Any) -> bool:
        """True when `item` or one of its descendants is a visible focus ring with a size."""
        return ShownWindow.ring(item) is not None

    @staticmethod
    def selection_ring(item: Any) -> Any:
        """The visible soft ring (selection look of a card or row with the keyboard on it), or None."""
        from tests.harness.items import Handle, walk

        if isinstance(item, Handle):
            item = item.item()  # a wrapper for this call only
        for current in walk(item, "a selection ring"):
            if (
                current.objectName() == "selectionRing"
                and current.isVisible()
                and current.width() > 0
                and current.height() > 0
            ):
                return current
        return None

    @staticmethod
    def ring(item: Any) -> Any:
        """The visible focus ring of `item` or of one of its descendants, or None."""
        from tests.harness.items import Handle, walk

        if isinstance(item, Handle):
            item = item.item()  # a wrapper for this call only
        for current in walk(item, "a focus ring"):
            if (
                current.objectName() == "focusRing"
                and current.isVisible()
                and current.width() > 0
                and current.height() > 0
            ):
                return current
        return None


@pytest.fixture
def show_window(qapp: Any, qml_engine: Any) -> Iterator[Callable[..., ShownWindow]]:
    """Show an ApplicationWindow off-screen with the given QML children and the icon provider.

    `show(content, scheme="light", width=640, height=480)`; the QML warnings of the engine are
    collected in `.warnings`.
    """
    from PySide6.QtCore import QUrl
    from PySide6.QtQml import QQmlComponent
    from PySide6.QtTest import QTest

    from nanoapp.icons import IconProvider

    qml_engine.addImageProvider("icons", IconProvider())
    warnings: list[str] = []
    qml_engine.warnings.connect(
        lambda found: warnings.extend(w.toString() for w in found)
    )
    made: list[tuple[Any, Any]] = []

    def show(
        content: str, scheme: str = "light", width: int = 640, height: int = 480
    ) -> ShownWindow:
        source = _WINDOW_SOURCE.format(
            content=content, scheme=scheme, width=width, height=height
        )
        component = QQmlComponent(qml_engine)
        component.setData(source.encode("utf-8"), QUrl("window.qml"))
        if component.status() != QQmlComponent.Status.Ready:
            pytest.fail("QML did not load:\n" + component.errorString())
        window = component.create()
        if window is None or component.isError():
            pytest.fail("QML object not created:\n" + component.errorString())
        made.append((component, window))
        window.show()
        require_exposed(QTest.qWaitForWindowExposed(window))
        window.requestActivate()
        QTest.qWaitForWindowActive(window)
        return ShownWindow(window, warnings)

    yield show
    for _component, window in reversed(made):
        window.close()
        window.deleteLater()
    made.clear()


class ShownApp(ShownWindow):
    """The whole app (`app.create`) on a temporary folder, off-screen, with helpers to read it."""

    def __init__(self, running: Any, context: Any) -> None:
        super().__init__(running.window, running.warnings)
        self.running = running
        self.context = context
        self.bridges = running.bridges

    def screen(self) -> str:
        """The objectName of the screen on top of the stack."""
        return self.find("stack").property("currentItem").objectName()

    def depth(self) -> int:
        return self.find("stack").property("depth")

    def opened(self, dialog: str) -> bool:
        return bool(self.find(dialog).property("opened"))

    def rows(self, list_name: str) -> list[Any]:
        """The row items a list shows, top to bottom."""
        from tests.harness.items import walk

        found = []
        for item in walk(self.find(list_name), f"the rows of {list_name}"):
            if (
                item.property("title") is not None
                and item.property("subtitle") is not None
            ):
                found.append(item)
        return sorted(
            found, key=lambda row: row.mapToScene(row.boundingRect().topLeft()).y()
        )


@pytest.fixture
def start_app(
    qapp: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[Callable[..., ShownApp]]:
    """Start the app on a temporary settings folder, off-screen.

    `start(data=None, context=None, i18n=None, pick_user=True)`: the data folder defaults to `tmp_path/data`
    (made by the test when it needs users). The app opens on the screen of users; with `pick_user` and users
    to choose from, the helper chooses the last one (`Shell.restore()`) and waits for the Projects, so tests
    about other things start where they always did. Nothing outside `tmp_path` is read or written.
    """
    from PySide6.QtTest import QTest

    from nanoapp.app import create
    from nanoapp.bridges import AppContext
    from nanoapp_core import plugins
    from nanoapp_core.names import SystemFolders
    from nanoapp_core.settings import AppSettings
    from core_support.live import VISA_PLUGINS

    # The VISA drivers are real ones: with them a set of instruments is never "without a driver" and its
    # search asks the host's VISA. These tests are about the app, so the PC has none.
    find = plugins.find
    monkeypatch.setattr(
        plugins,
        "find",
        lambda *a, **k: [p for p in find(*a, **k) if p.name not in VISA_PLUGINS],
    )
    started: list[Any] = []

    def start(
        data: Path | None = None,
        context: Any = None,
        i18n: Path | None = None,
        pick_user: bool = True,
    ) -> ShownApp:
        if context is None:
            folders = SystemFolders(
                settings=tmp_path / "cfg",
                logs=tmp_path / "logs",
                documents=tmp_path / "docs",
            )
            context = AppContext(
                folders, AppSettings(data_folder=data or tmp_path / "data")
            )
        running = create(context, i18n_dir=i18n)
        assert running.window is not None, "\n".join(running.warnings)
        started.append(running)
        window = running.window
        require_exposed(QTest.qWaitForWindowExposed(window))
        window.requestActivate()
        QTest.qWaitForWindowActive(window)
        shown = ShownApp(running, context)
        shown.wait_until(
            lambda: shown.focus_item() is not None, "no focus in the window"
        )
        if pick_user and shown.bridges.users.property("users"):
            assert shown.bridges.shell.restore()
            shown.wait_until(
                lambda: (
                    shown.find("startScreen").property("visible")
                    and not shown.find("userSelect").property("visible")
                ),
                "the Projects after choosing the last user",
            )
            shown.wait_until(
                lambda: shown.focus_name() in ("projectGrid", "mainButton"),
                "the focus on the Projects after the user",
            )
        return shown

    yield start
    for running in reversed(started):
        running.close()  # deletes the window and the engine for real, then collects on this thread
    started.clear()
