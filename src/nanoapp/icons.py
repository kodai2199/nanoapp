"""The Lucide icons of the app, served to QML as `image://icons/<name>?color=%23rrggbb&size=<pixels>`.

The SVG files are Lucide's own and use `currentColor`; the provider swaps that word for the colour it
is asked for, so one file serves every theme colour. The Qt modules are imported here, so `app.py`
imports this module inside `main`, not at its top.
"""

import logging
import re
from pathlib import Path
from urllib.parse import parse_qs, unquote

from PySide6.QtCore import QByteArray, QSize, Qt
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtQuick import QQuickImageProvider
from PySide6.QtSvg import QSvgRenderer

ICON_DIR = Path(__file__).resolve().parent / "icons"
DEFAULT_SIZE = 20
MAX_SIZE = 512

log = logging.getLogger("nanoapp.app")

_NAME = re.compile(r"[a-z0-9-]+")


def icon_names() -> list[str]:
    """The names of the icons that ship with the app, sorted."""
    return sorted(path.stem for path in ICON_DIR.glob("*.svg"))


class IconProvider(QQuickImageProvider):
    """Renders an icon in a colour at a pixel size; an unknown name gives a transparent image."""

    def __init__(self) -> None:
        super().__init__(QQuickImageProvider.ImageType.Image)
        self._missing: set[str] = set()

    def requestImage(self, id: str, size: QSize, requestedSize: QSize) -> QImage:  # noqa: A002, N803
        name, _, query = unquote(id).partition("?")
        params = parse_qs(query)
        colour = QColor(params.get("color", ["#000000"])[0])
        if not colour.isValid():
            colour = QColor("#000000")
        try:
            pixels = int(params["size"][0])
        except KeyError, ValueError, IndexError:
            pixels = (
                requestedSize.width() if requestedSize.width() > 0 else DEFAULT_SIZE
            )
        pixels = max(1, min(pixels, MAX_SIZE))

        image = QImage(pixels, pixels, QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(Qt.GlobalColor.transparent)
        svg = self._svg(name, colour)
        if svg is not None:
            renderer = QSvgRenderer(svg)
            painter = QPainter(image)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setOpacity(colour.alphaF())
            renderer.render(painter)
            painter.end()
        size.setWidth(pixels)
        size.setHeight(pixels)
        return image

    def _svg(self, name: str, colour: QColor) -> QByteArray | None:
        path = ICON_DIR / f"{name}.svg"
        if not _NAME.fullmatch(name) or not path.is_file():
            if name not in self._missing:
                self._missing.add(name)
                log.warning("unknown icon %r", name)
            return None
        text = path.read_text(encoding="utf-8").replace(
            "currentColor", colour.name(QColor.NameFormat.HexRgb)
        )
        return QByteArray(text.encode("utf-8"))
