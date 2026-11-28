"""Entry point of the NanoApp shell.

Importing this module creates no QGuiApplication and loads no QML; `main` does both.
"""

import os
import sys
from collections.abc import Sequence
from pathlib import Path

QML_DIR = Path(__file__).resolve().parent / "qml"
I18N_DIR = Path(__file__).resolve().parent / "i18n"


def main(argv: Sequence[str] | None = None) -> int:
    """Run the app. With `--check`, load the window and return at once, without the event loop."""
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtQml import QQmlApplicationEngine
    from PySide6.QtQuickControls2 import QQuickStyle

    from nanoapp.bridges import AppContext, register
    from nanoapp.icons import IconProvider

    args = list(sys.argv[1:] if argv is None else argv)
    check = "--check" in args
    if check:
        args.remove("--check")

    # NANOAPP_QML_DIR points the app at another QML folder. Only the tests use it.
    qml_dir = Path(os.environ.get("NANOAPP_QML_DIR") or QML_DIR)

    QQuickStyle.setStyle("Basic")
    app = QGuiApplication([sys.argv[0] if sys.argv else "nanoapp", *args])
    engine = QQmlApplicationEngine()
    errors: list[str] = []
    engine.warnings.connect(
        lambda warnings: errors.extend(w.toString() for w in warnings)
    )
    engine.addImportPath(str(qml_dir))
    engine.addImageProvider("icons", IconProvider())
    # The bridges live as long as this function: the QML holds them as singletons.
    _bridges = register(AppContext.load(), I18N_DIR, engine)
    engine.loadFromModule("NanoApp.Screens", "Main")
    if not engine.rootObjects():
        print("\n".join(errors) or "the QML did not load", file=sys.stderr)
        return 1
    if check:
        return 0
    return app.exec()
