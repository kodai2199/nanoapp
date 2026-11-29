"""Entry point of the NanoApp shell.

Importing this module creates no QGuiApplication and loads no QML; `create` and `main` do both.
"""

import logging
import os
import sys
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

from nanoapp_core.names import system_folders
from nanoapp_core.settings import setup_app_log

if TYPE_CHECKING:
    from nanoapp.bridges import AppContext

QML_DIR = Path(__file__).resolve().parent / "qml"
I18N_DIR = Path(__file__).resolve().parent / "i18n"


@dataclass
class Running:
    """The pieces of a running app: keep it alive as long as the window is used.

    `window` is None when the QML did not load; `warnings` then holds why. The engine's
    warnings go on being collected after loading.
    """

    app: Any
    engine: Any
    bridges: Any
    window: Any
    warnings: list[str] = field(default_factory=list)
    log_handler: Any = None
    _closed: bool = field(default=False, repr=False)
    _gate: Any = field(default=None, repr=False)

    def close(self) -> None:
        """Close the window, remove the translator and let the engine go.

        Safe to call twice and after a failed load.
        """
        if self.bridges is not None:
            self.bridges.close()  # the live bench: outputs to zero, workers ended
        if self.window is not None:
            self.window.close()
            self.window.deleteLater()
            self.window = None
        if self._closed:
            return
        self._closed = True
        if self.log_handler is not None:
            logging.getLogger("nanoapp").removeHandler(self.log_handler)
            self.log_handler.close()
            self.log_handler = None
        if self.bridges is not None:
            self.bridges.language.close()
        self.engine.deleteLater()


def _close_gate(window: Any, bench: Any) -> Any:
    """Hold a close request of `window` while a live bench is open, until it has closed safely.

    The request is the bench's pending change, so asking again is the same request; a close that
    leaves channels not safe keeps the window open (`leaveStuck`) until `leaveAnyway()`.
    """
    from PySide6.QtCore import QEvent, QObject, QTimer

    def close_later() -> None:
        # Not inside the close event that may have asked: Qt does not close from within it.
        QTimer.singleShot(0, window.close)

    class Gate(QObject):
        def eventFilter(self, watched: Any, event: Any) -> bool:
            if event.type() == QEvent.Type.Close and bench.request(
                close_later, hold=True
            ):
                event.ignore()
                return True
            return False

    gate = Gate(window)
    window.installEventFilter(gate)
    return gate


def create(
    context: AppContext | None = None,
    *,
    qml_dir: Path | None = None,
    i18n_dir: Path | None = None,
) -> Running:
    """Make the application, the engine, the bridges and load the main window.

    With a `context` given nothing outside it is read or written. An application that
    exists already is reused.
    """
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtQml import QQmlApplicationEngine
    from PySide6.QtQuickControls2 import QQuickStyle

    from nanoapp import fonts
    from nanoapp.bridges import AppContext, register
    from nanoapp.icons import IconProvider

    # The log first, so that what loading the settings finds is written down too.
    if context is None:
        folders = system_folders()
        log_handler = setup_app_log(folders.logs)
        context = AppContext.load(folders)
    else:
        log_handler = setup_app_log(context.folders.logs)
    app = QGuiApplication.instance()
    if app is None:
        QQuickStyle.setStyle("Basic")
        app = QGuiApplication([sys.argv[0] if sys.argv else "nanoapp"])
    engine = QQmlApplicationEngine()
    warnings: list[str] = []
    engine.warnings.connect(lambda found: warnings.extend(w.toString() for w in found))
    engine.addImportPath(str(qml_dir or QML_DIR))
    engine.addImageProvider("icons", IconProvider())
    # The bridges live as long as the engine: QML holds their singletons.
    fonts.load()  # before the bridges, which choose the family from it
    bridges = register(context, i18n_dir or I18N_DIR, engine)
    bridges.shell.apply_font()  # the application font starts as the setting says
    engine.loadFromModule("NanoApp.Screens", "Main")
    roots = engine.rootObjects()
    running = Running(
        app, engine, bridges, roots[0] if roots else None, warnings, log_handler
    )
    if running.window is not None:
        running._gate = _close_gate(running.window, bridges.bench)
    return running


def main(argv: Sequence[str] | None = None) -> int:
    """Run the app. `--check` loads the window and returns at once, without an event loop."""
    args = list(sys.argv[1:] if argv is None else argv)
    check = "--check" in args
    if check:
        args.remove("--check")
    # NANOAPP_QML_DIR points the app at another QML folder. Only tests use it.
    qml_dir = Path(os.environ.get("NANOAPP_QML_DIR") or QML_DIR)
    running = create(qml_dir=qml_dir)
    if running.window is None:
        print("\n".join(running.warnings) or "the QML did not load", file=sys.stderr)
        return 1
    if check:
        return 0
    try:
        return running.app.exec()
    finally:
        running.bridges.close()
