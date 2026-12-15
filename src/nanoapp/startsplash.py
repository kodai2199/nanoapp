"""The small window that shows the logo while the app loads (R12).

It is made right after the Qt application, before the settings, the bridges and the main window, and
closes when the main window draws its first frame, after the opening has played. It is a view of its own:
it needs nothing the main engine builds.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

from nanoapp import fonts

SIZE = (560, 320)
SOURCE = "NanoApp/Screens/StartSplash.qml"


class StartSplash:
    """The logo window: `know` once the settings are read, `hand_over` once the main window exists."""

    def __init__(self, app: Any, qml_dir: Path) -> None:
        from PySide6.QtCore import QPoint, QUrl, Qt
        from PySide6.QtGui import QColor
        from PySide6.QtQuick import QQuickView

        self._app = app
        self.closed = False
        self.frames = 0  # frames the logo drew: it moves while the main window loads
        fonts.load_brand()  # the wordmark's own face, before it is drawn
        view = self.view = QQuickView()
        view.engine().addImportPath(str(qml_dir))
        view.setFlags(
            Qt.WindowType.SplashScreen
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
        )
        view.setColor(QColor("transparent"))
        view.setResizeMode(QQuickView.ResizeMode.SizeRootObjectToView)
        view.resize(*SIZE)
        if screen := view.screen():
            view.setPosition(
                screen.geometry().center() - QPoint(SIZE[0] // 2, SIZE[1] // 2)
            )
        view.setSource(QUrl.fromLocalFile(str(qml_dir / SOURCE)))
        self._root = view.rootObject()
        self._on_played: Callable[[], None] | None = None
        if self._root is not None:
            self._root.handedOver.connect(self._handed_over)
        view.frameSwapped.connect(self._framed)
        view.show()
        self.pump()

    def _framed(self) -> None:
        self.frames += 1

    def pump(self) -> None:
        """Let the window draw: called between the steps of loading."""
        self._app.processEvents()

    def know(self, fresh: bool) -> None:
        """The settings are read: `fresh` is that the first opening was never seen."""
        if self._root is not None:
            self._root.setProperty("fresh", fresh)
            self._root.setProperty("known", True)
        self.pump()

    def hand_over(self, window: Any, played: Callable[[], None]) -> None:
        """When `window` draws its first frame the logo may go (after its opening); `played` is called
        when the whole opening was seen."""
        self._on_played = played
        if self._root is None:
            return self.close()

        def drawn() -> None:
            window.frameSwapped.disconnect(drawn)
            if self._root is not None:
                self._root.setProperty("ready", True)

        window.frameSwapped.connect(drawn)

    def _handed_over(self, played: bool) -> None:
        if played and self._on_played is not None:
            self._on_played()
        self.close()

    def close(self) -> None:
        if not self.closed:
            self.closed = True
            self.view.close()
            self.view.deleteLater()


class MainLoad:
    """Loads the main window in slices, so the logo keeps moving while the GUI thread builds it.

    `QQmlApplicationEngine.loadFromModule` blocks for the whole load. Here the component is compiled off
    the thread and the object is made by an incubator that gets a few milliseconds at a time from a timer
    between the events (the logo's frames among them). `run` returns the window, or None with `errors`.
    """

    SLICE_MS = 5

    def __init__(
        self, engine: Any, initial: dict[str, Any], on_window: Callable[[Any], None]
    ) -> None:
        from PySide6.QtCore import QEventLoop, QTimer
        from PySide6.QtQml import QQmlComponent, QQmlIncubationController, QQmlIncubator

        self.errors: list[str] = []
        self._engine = engine
        self._loop = QEventLoop()
        self._timer = QTimer()
        self._timer.setInterval(0)
        loop, load = self._loop, self

        class Controller(QQmlIncubationController):
            def incubatingObjectCountChanged(self, count: int) -> None:
                load._timer.start() if count else load._timer.stop()

        class Incubator(QQmlIncubator):
            def statusChanged(self, status: Any) -> None:
                if status == QQmlIncubator.Status.Ready:
                    window = self.object()
                    window.setVisible(True)
                    on_window(
                        window
                    )  # before the loop can show a frame: none is missed
                if status != QQmlIncubator.Status.Loading:
                    loop.quit()

        self._controller = Controller()
        self._timer.timeout.connect(lambda: self._controller.incubateFor(self.SLICE_MS))
        engine.setIncubationController(
            self._controller
        )  # without one the incubator runs at once
        self._component = QQmlComponent(
            engine,
            "NanoApp.Screens",
            "Main",
            QQmlComponent.CompilationMode.Asynchronous,
        )
        self._incubator = Incubator(QQmlIncubator.IncubationMode.Asynchronous)
        # hidden until it is built: the window must not show half made behind the logo
        self._incubator.setInitialProperties({**initial, "visible": False})
        self._ready = QQmlComponent.Status.Ready
        self._loading = QQmlComponent.Status.Loading

    def run(self) -> Any:
        if self._component.status() == self._loading:
            self._component.statusChanged.connect(
                lambda st: self._loop.quit() if st != self._loading else None
            )
            self._loop.exec()
        if self._component.status() != self._ready:
            self.errors = [e.toString() for e in self._component.errors()]
            return None
        self._component.create(self._incubator, self._engine.rootContext())
        if self._incubator.status() == self._incubator.Status.Loading:
            self._loop.exec()
        if self._incubator.status() != self._incubator.Status.Ready:
            self.errors = [e.toString() for e in self._incubator.errors()]
            return None
        return self._incubator.object()

    def close(self) -> None:
        self._timer.stop()
