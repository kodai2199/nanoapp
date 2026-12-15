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
        view.show()
        self.pump()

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
