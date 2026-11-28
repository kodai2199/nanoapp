"""Draw named views off-screen and save them as pictures (M4 spec, F11).

    python -m nanoapp.shots OUT_DIR [--only NAME ...] [--size WIDTHxHEIGHT]

One PNG per view, scheme (light, dark) and language: `<name>-<scheme>-<language>.png`. Later steps add
views to VIEWS. Nothing here touches the user's folders: the home folder and the XDG folders point to a
temporary one for the run. Returns 1 when a view does not load or a picture is one flat colour.
"""

import argparse
import os
import sys
import tempfile
import time
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

SCHEMES = ("light", "dark")
READY_TIMEOUT = 10.0  # seconds a view may take to become ready


@dataclass(frozen=True)
class View:
    """A view: a QML type of a module, and the window it is drawn in."""

    module: str
    type: str
    width: int
    height: int
    properties: str = ""  # extra QML bindings for the item, one per line


VIEWS: dict[str, View] = {
    "gallery": View("NanoApp.Dev", "Gallery", 1100, 1300),
    "dialogs": View("NanoApp.Dev", "Gallery", 1100, 900, 'openDialog: "both"'),
}

_WRAPPER = """
import QtQuick
import QtQuick.Controls.Basic
import NanoApp.Theme
import {module}

ApplicationWindow {{
    visible: true
    width: {width}
    height: {height}
    color: Theme.surface
    Component.onCompleted: Theme.scheme = "{scheme}"

    {type} {{
        objectName: "view"
        anchors.fill: parent
        {properties}
    }}
}}
"""


def _isolate_user_folders(home: Path) -> None:
    """Point every per-user folder at `home`, so a view never reads or writes the real ones."""
    for variable in ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA"):
        os.environ[variable] = str(home)
    for variable, sub in (
        ("XDG_CONFIG_HOME", "config"),
        ("XDG_STATE_HOME", "state"),
        ("XDG_DATA_HOME", "data"),
        ("XDG_DOCUMENTS_DIR", "documents"),
    ):
        os.environ[variable] = str(home / sub)


def _languages(i18n_dir: Path) -> list[str]:
    """English, then every `app_<code>.qm` in the translations folder."""
    codes = sorted(p.stem.removeprefix("app_") for p in i18n_dir.glob("app_*.qm"))
    return ["en", *codes]


def _is_flat(image) -> bool:  # noqa: ANN001
    """True when the picture is empty or one single colour."""
    if image.isNull() or image.width() == 0 or image.height() == 0:
        return True
    first = image.pixel(0, 0)
    step_x = max(1, image.width() // 64)
    step_y = max(1, image.height() // 64)
    return all(
        image.pixel(x, y) == first
        for y in range(0, image.height(), step_y)
        for x in range(0, image.width(), step_x)
    )


def _draw(
    engine,  # noqa: ANN001
    view: View,
    scheme: str,
    size: tuple[int, int],
    problems: list[str],
):
    """Load the view in a window with `scheme` and grab it; None when it did not load."""
    from PySide6.QtCore import QObject, QUrl
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtQml import QQmlComponent

    source = _WRAPPER.format(
        module=view.module,
        type=view.type,
        width=size[0],
        height=size[1],
        scheme=scheme,
        properties=view.properties,
    )
    component = QQmlComponent(engine)
    component.setData(source.encode("utf-8"), QUrl("shot.qml"))
    window = component.create()
    if window is None or component.isError():
        problems.append(component.errorString() or "the view did not load")
        return None
    try:
        window.show()
        # A view that has to open something says so with a `ready` property.
        view = window.findChild(QObject, "view") or window.contentItem().childItems()[0]
        deadline = time.monotonic() + READY_TIMEOUT
        while True:
            QGuiApplication.processEvents()
            if view.property("ready") is not False:
                break
            if time.monotonic() > deadline:
                problems.append("the view did not become ready")
                return None
            time.sleep(0.01)
        for _ in range(3):
            QGuiApplication.processEvents()
        return window.grabWindow()
    finally:
        window.close()
        window.deleteLater()


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m nanoapp.shots",
        description="Draw views off-screen to PNG files.",
    )
    parser.add_argument("out_dir", metavar="OUT_DIR", type=Path)
    parser.add_argument(
        "--only",
        nargs="+",
        metavar="NAME",
        choices=sorted(VIEWS),
        help="draw only these views (default: all)",
    )
    parser.add_argument(
        "--size", metavar="WIDTHxHEIGHT", help="window size, instead of the view's own"
    )
    args = parser.parse_args(sys.argv[1:] if argv is None else list(argv))
    size_override: tuple[int, int] | None = None
    if args.size:
        try:
            width, _, height = args.size.lower().partition("x")
            size_override = (int(width), int(height))
            if min(size_override) < 1:
                raise ValueError
        except ValueError:
            parser.error("--size must look like 800x600")

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    os.environ.setdefault("QT_QUICK_CONTROLS_STYLE", "Basic")

    with tempfile.TemporaryDirectory(prefix="nanoapp-shots-") as temp:
        _isolate_user_folders(Path(temp))
        return _run(args.out_dir, args.only or list(VIEWS), size_override)


def _run(out_dir: Path, names: list[str], size_override: tuple[int, int] | None) -> int:
    from PySide6.QtCore import QCoreApplication, QStandardPaths, QTranslator
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtQml import QQmlEngine
    from PySide6.QtQuickControls2 import QQuickStyle

    from nanoapp.app import I18N_DIR, QML_DIR
    from nanoapp.icons import IconProvider

    QStandardPaths.setTestModeEnabled(True)
    QQuickStyle.setStyle("Basic")
    app = QGuiApplication.instance() or QGuiApplication(["nanoapp-shots"])
    out_dir.mkdir(parents=True, exist_ok=True)

    problems: list[str] = []
    for code in _languages(I18N_DIR):
        translator = QTranslator()
        if code != "en":
            if not translator.load(str(I18N_DIR / f"app_{code}.qm")):
                problems.append(f"could not load the translation {code}")
                continue
            QCoreApplication.installTranslator(translator)
        for name in names:
            view = VIEWS[name]
            size = size_override or (view.width, view.height)
            for scheme in SCHEMES:
                engine = QQmlEngine()
                engine.addImportPath(str(QML_DIR))
                engine.addImageProvider("icons", IconProvider())
                engine.warnings.connect(
                    lambda warnings: problems.extend(w.toString() for w in warnings)
                )
                image = _draw(engine, view, scheme, size, problems)
                label = f"{name}-{scheme}-{code}"
                if image is None:
                    problems.append(f"{label}: no picture")
                elif _is_flat(image):
                    problems.append(f"{label}: the picture is empty (one flat colour)")
                elif not image.save(str(out_dir / f"{label}.png")):
                    problems.append(f"{label}: could not write the file")
                engine.deleteLater()
                app.processEvents()
        if code != "en":
            QCoreApplication.removeTranslator(translator)

    if problems:
        print("\n".join(problems), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
