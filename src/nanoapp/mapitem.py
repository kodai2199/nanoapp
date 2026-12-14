"""The map as a picture: one painted item, and the colour bar beside it (M6.4, D9).

`MapItem` (a `QQuickPaintedItem`) draws a `MapFeed`: one pixel per cell in an image of columns by
rows, scaled up to the item's size without smoothing, so each cell is a plain rectangle and a map of
200 by 200 cells costs one image, not 40,000 items. The image is made again at most ten times a
second, from the feed's `filled_cells()` and `norm()`. A cell with no value yet is the empty colour,
a cell the scale cannot show (not positive, on a log scale) is the "off" colour. Beside the picture
it works out what QML draws around it: the ticks and titles of both axes, the colour bar's labels,
and the reading of a cell. `MapBar` paints the colour bar's gradient.

The colour scales are data, here: a perceptual sequential map (viridis) for linear and log, a
diverging one for the symmetric scale, whose middle is zero. The empty colour is the card's sunken
surface (`Theme.surfaceSunken`, which `tests/core/test_map_item.py` checks), light or dark.
"""

from __future__ import annotations

import math
import time
from collections.abc import Callable, Sequence
from typing import Any

import shiboken6
from nanoapp_core import palette
from PySide6.QtCore import Property, QObject, QPointF, QRectF, QTimer, Signal, Slot
from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter
from PySide6.QtQml import qmlRegisterType
from PySide6.QtQuick import QQuickPaintedItem

from nanoapp_core.plotmodel import SCALES, log_ticks
from nanoapp_core.numbers import (
    DASH,
    axis_scale,
    axis_title,
    fixed,
    reading_parts,
    significant,
)

URI = "NanoApp.Bridge"
REPAINT_MS = 100  # at most ten images a second
SLICE = 40_000  # cells painted in one turn of the event loop: a bigger map is made in several
LABELS = 5  # about this many labels on an axis
_registered = False

# the colour scales and the empty colour are the PNG export's too (`nanoapp_core.palette`)
VIRIDIS = palette.VIRIDIS
DIVERGING = palette.DIVERGING
STOPS = palette.STOPS
# `Theme.surfaceSunken`, and the grey of a cell the scale cannot show, light and dark
EMPTY = palette.EMPTY
OFF = {False: "#8d97a8", True: "#8d97a8"}
STEPS = 256  # entries of a colour table


def register() -> None:
    """Let QML create `MapItem` and `MapBar` (`import NanoApp.Bridge`); once per process."""
    global _registered
    if not _registered:
        qmlRegisterType(MapItem, URI, 1, 0, "MapItem")
        qmlRegisterType(MapBar, URI, 1, 0, "MapBar")
        _registered = True


def _rgb(text: str) -> tuple[int, int, int]:
    c = QColor(text)
    return c.red(), c.green(), c.blue()


def colour_at(scale: str, t: float) -> tuple[int, int, int]:
    """The colour of place `t` (0..1, clamped) on `scale`'s gradient."""
    stops = [_rgb(s) for s in STOPS.get(scale, VIRIDIS)]
    t = min(1.0, max(0.0, t)) * (len(stops) - 1)
    i = min(int(t), len(stops) - 2)
    f = t - i
    a, b = stops[i], stops[i + 1]
    return tuple(round(a[k] + (b[k] - a[k]) * f) for k in range(3))  # type: ignore[return-value]


def _table(scale: str) -> list[bytes]:
    return [bytes((*colour_at(scale, i / (STEPS - 1)), 255)) for i in range(STEPS)]


_TABLES = {name: _table(name) for name in SCALES}


def empty_colour(dark: bool) -> tuple[int, int, int]:
    return _rgb(EMPTY[dark])


def off_colour(dark: bool) -> tuple[int, int, int]:
    return _rgb(OFF[dark])


# --- numbers as people read them -------------------------------------------------------------


def _nice(value: float, unit: str) -> tuple[str, str]:
    """A reading's parts for a map. Volts are fixed to three decimals ("0.000 V") everywhere else,
    which says nothing of a lock-in's 3 µV, so below a volt they take a prefix like other units."""
    below_a_volt = math.isfinite(value) and 0 < abs(value) < 1
    return reading_parts(value, unit, fixed_volts=not below_a_volt)


def _say(name: str, parts: tuple[str, str]) -> str:
    return " ".join(p for p in (name, *parts) if p)


def _reading(value: float, unit: str) -> str:
    """ "4.20 µV", or "0" for zero."""
    if value == 0:
        return "0"
    parts = _nice(value, unit)
    return DASH if parts[0] == DASH else _say("", parts)


def _decimals(values: Sequence[float]) -> int:
    """The fewest decimals that tell every value of `values` as it is (0.25 needs two)."""
    for decimals in range(0, 10):
        if all(abs(round(v, decimals) - v) <= 1e-9 * max(1.0, abs(v)) for v in values):
            return decimals
    return 9


def _text(value: float, decimals: int) -> str:
    return fixed(value, decimals)


def _picks(n: int) -> list[int]:
    """Which of `n` cells carry a label: the first and the last, and between them an even stride
    (every sixth cell) when one divides the axis, about `LABELS` in all."""
    if n <= LABELS:
        return list(range(n))
    strides = [
        d
        for d in range(1, n)
        if (n - 1) % d == 0 and 3 <= (n - 1) // d + 1 <= LABELS + 1
    ]
    if strides:  # the fewest labels in the range gives the widest stride; the most is easiest to read
        stride = min(strides, key=lambda d: (abs((n - 1) // d + 1 - LABELS), d))
        return list(range(0, n, stride))
    return sorted({round(i * (n - 1) / (LABELS - 1)) for i in range(LABELS)})


def _sig(value: float) -> str:
    """Three significant digits, never an exponent: "6.61", "0.4", "0"."""
    return significant(value)


def _places(value: float) -> int:
    """The decimals `_sig` writes `value` with."""
    text = significant(value)
    return len(text.partition(".")[2]) if "e" not in text else 0


def axis_ticks(values: Sequence[float], unit: str) -> list[dict[str, Any]]:
    """Labels for an axis of cells: `{at, label}` at the cell centres (`at` is 0..1 along the axis),
    the first and last cell always and about `LABELS` in all. The numbers share the axis's prefix."""
    n = len(values)
    if n == 0:
        return []
    picks = _picks(n)
    factor = axis_scale(unit, min(values), max(values))[1]
    shown = [values[i] / factor for i in picks]
    decimals = _decimals(shown)
    return [
        {"at": (i + 0.5) / n, "label": _text(v, decimals)} for i, v in zip(picks, shown)
    ]


def bar_ticks(lo: float, hi: float, scale: str, unit: str) -> list[dict[str, Any]]:
    """The colour bar's labels, `{at, label}` with `at` 0 at the bottom: the range's two ends,
    zero between them on a symmetric scale, the whole decades between on a log one. A label
    too close to one already there is left out."""
    if not lo <= hi:
        return []
    if hi == lo:
        return [{"at": 0.0, "label": _sig(lo / axis_scale(unit, lo, hi)[1])}]
    log = scale == "log"
    span = math.log10(hi / lo) if log else hi - lo

    def place(value: float) -> float:
        return (math.log10(value / lo) if log else value - lo) / span

    between: list[float] = []
    if scale == "symmetric" and lo < 0 < hi:
        between = [0.0]
    elif log:
        between = [v for v in log_ticks(lo, hi) if abs(math.log10(v) % 1) < 1e-9]
    out = [{"at": 0.0, "value": lo}, {"at": 1.0, "value": hi}]
    for v in between:
        at = place(v)
        if all(abs(at - o["at"]) >= 0.16 for o in out):
            out.append({"at": at, "value": v})
    # the unit goes in the title (with the prefix every label shares), but a log scale's labels
    # are decades far apart: each takes its own prefix
    factor = 1.0 if log else axis_scale(unit, lo, hi)[1]
    ends = sorted(out, key=lambda o: o["at"])
    places = max(
        _places(o["value"] / factor) for o in ends
    )  # one count of decimals for all
    if not log:  # a narrow range gains digits until its labels tell the ends apart
        while places < 9 and len(
            {_text(o["value"] / factor, places) for o in ends}
        ) < len(ends):
            places += 1
    return [
        {
            "at": o["at"],
            "label": _reading(o["value"], unit)
            if log
            else _text(o["value"] / factor, places)
            if o["value"]
            else "0",
        }
        for o in ends
    ]


# --- the item --------------------------------------------------------------------------------


class MapItem(QQuickPaintedItem):
    """A `MapFeed` drawn as cells. `feed`, `colourScale` (the feed's own: "linear", "log" or
    "symmetric"), `dark` (the theme) are written by QML; the rest is read there.

    Read: `xTicks`, `yTicks` (`{at, label}`), `xTitle`, `yTitle`, `zTitle`, `zTicks` (the colour
    bar's labels), `zRange`, `drawn` (cells in the last image). Slots: `reading(column, row)` and `readingAt(fx, fy)` give the
    cell's `{column, row, x, y, z, xText, yText, zText}` (`z` None while it is empty; `{}` off
    the grid). `redrawn` after each new image.
    """

    feedChanged = Signal()
    colourScaleChanged = Signal()
    darkChanged = Signal()
    axesChanged = Signal()
    redrawn = Signal()

    def __init__(
        self,
        parent: QObject | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        super().__init__(parent)
        self._feed: QObject | None = None
        self._dark = False
        self._clock = clock
        self._image: QImage | None = None
        self._buf: bytearray | None = None  # the image's pixels, kept between pictures
        self._key: tuple | None = None  # what `_buf` was made for
        self._pass: tuple[tuple, bytearray, int] | None = (
            None  # a picture in slices: key, buffer, next column
        )
        self.full_renders = (
            0  # pictures made from every cell (the rest painted only changes)
        )
        self._last = -1e9
        self._axes: dict[str, Any] = {}
        self.renders = 0  # images made so far
        self._drawn = 0
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.render)
        self.setAntialiasing(False)

    # --- feed -------------------------------------------------------------------------------

    def _live(self) -> QObject | None:
        """The feed, or None once it was deleted under us (its owner went first)."""
        if self._feed is not None and not shiboken6.isValid(self._feed):
            self._feed = None
        return self._feed

    def _get_feed(self) -> QObject | None:
        return self._live()

    def _set_feed(self, feed: QObject | None) -> None:
        if feed is self._feed:
            return
        if self._feed is not None and shiboken6.isValid(self._feed):
            self._feed.changed.disconnect(self._on_changed)
            self._feed.namesChanged.disconnect(self._on_changed)
            self._feed.scaleChanged.disconnect(self._on_scale)
        self._feed = feed
        if feed is not None:
            feed.changed.connect(self._on_changed)
            feed.namesChanged.connect(self._on_changed)
            feed.scaleChanged.connect(self._on_scale)
        self.feedChanged.emit()
        self.colourScaleChanged.emit()
        self.render()

    feed = Property(QObject, _get_feed, _set_feed, notify=feedChanged)

    def _get_scale(self) -> str:
        return self._feed.scale if self._live() is not None else "linear"  # type: ignore[attr-defined]

    def _set_scale(self, value: str) -> None:
        if self._live() is not None and value != self._get_scale():
            self._feed.scale = value  # type: ignore[attr-defined]

    colourScale = Property(str, _get_scale, _set_scale, notify=colourScaleChanged)

    def _get_dark(self) -> bool:
        return self._dark

    def _set_dark(self, value: bool) -> None:
        if value != self._dark:
            self._dark = value
            self.darkChanged.emit()
            self.render()

    dark = Property(bool, _get_dark, _set_dark, notify=darkChanged)

    # --- the image, at most ten times a second -----------------------------------------------

    def _on_scale(self) -> None:
        """A scale was chosen: the picture follows at once, someone is looking at it."""
        self.colourScaleChanged.emit()
        self.render()

    def _on_changed(self) -> None:
        wait = REPAINT_MS / 1000 - (self._clock() - self._last)
        if wait <= 0 and not self._timer.isActive():
            self.render()
        elif not self._timer.isActive():
            self._timer.start(max(1, int(wait * 1000)))

    @Slot()
    def render(self) -> None:
        """Make the image from the feed now (the timer does, at most ten times a second). A big map
        is made a slice of columns a turn of the event loop; the picture shown stays until it is whole."""
        self._timer.stop()
        self._last = self._clock()
        self.renders += 1
        image = self._make_image()
        if self._pass is not None:
            return
        self._image = image
        self._drawn = self._feed.filled if self._live() is not None else 0  # type: ignore[attr-defined]
        self._axes_now()
        self.update()
        self.redrawn.emit()

    def _make_image(self) -> QImage | None:
        """The picture over `self._buf`, one pixel to a cell. Made again from every cell only when
        the grid, the colour scale, the range or the theme changed; else just the cells written
        since the last picture are painted into the kept bytes (`SLICE` of them a turn)."""
        feed: Any = self._live()
        if feed is None or feed.skipped or not feed.columns or not feed.rows:
            if feed is not None:
                feed.drop_changes()
            self._buf = self._key = self._pass = None
            return None
        cols, rows = feed.columns, feed.rows
        key = (feed.epoch, feed.scale, cols, rows, tuple(feed.zRange), self._dark)
        if self._pass is None and self._buf is not None and key == self._key:
            changes = feed.take_changes(SLICE)
            self._paint_cells(self._buf, feed, changes)
            if len(changes) == SLICE:
                self._timer.start(0)
            return QImage(
                self._buf, cols, rows, cols * 4, QImage.Format.Format_RGBA8888
            )
        shape = (
            key[0],
            *key[2:4],
            key[5],
        )  # what the buffer is made of: not the range or scale
        if (
            self._pass is None
            or (self._pass[0][0], *self._pass[0][2:4], self._pass[0][5]) != shape
        ):
            feed.drop_changes()
            self.full_renders += 1
            empty = bytes((*empty_colour(self._dark), 255))
            self._pass = (key, bytearray(empty * (cols * rows)), 0)
        began, buf, column = self._pass
        cells: list[tuple[int, int, float]] = []
        stop, scan = column, min(cols, column + max(1, 5 * SLICE // rows))
        while (
            stop < scan and len(cells) < SLICE
        ):  # a turn paints SLICE cells, or scans 5 times that
            cells += feed.filled_cells(stop, stop + 1)
            stop += 1
        self._paint_cells(buf, feed, cells)
        if stop < cols:
            self._pass = (began, buf, stop)
            self._timer.start(0)
            return self._image
        self._pass = None
        changes = feed.take_changes(SLICE)  # written since it began
        self._paint_cells(buf, feed, changes)
        self._buf, self._key = buf, began
        if len(changes) == SLICE:
            self._timer.start(0)
        elif key != began:  # the range moved meanwhile: once more, in a moment
            self._timer.start(REPAINT_MS)
        return QImage(buf, cols, rows, cols * 4, QImage.Format.Format_RGBA8888)

    def _paint_cells(
        self, buf: bytearray, feed: Any, cells: Sequence[tuple[int, int, float]]
    ) -> None:
        cols, rows = feed.columns, feed.rows
        table = _TABLES[feed.scale]
        top = STEPS - 1
        off = bytes((*off_colour(self._dark), 255))
        norm = feed.norm
        for column, row, z in cells:
            t = norm(z)
            i = ((rows - 1 - row) * cols + column) * 4
            buf[i : i + 4] = (
                off if t is None else table[min(top, max(0, int(t * top + 0.5)))]
            )

    def paint(self, painter: QPainter) -> None:
        target = QRectF(0, 0, self.width(), self.height())
        if self._image is None:
            painter.fillRect(target, QColor(*empty_colour(self._dark)))
            return
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
        painter.drawImage(target, self._image)

    def image(self) -> QImage:
        """The cells as they are (one pixel each, the top row last in y); for tests."""
        return self._image.copy() if self._image is not None else QImage()

    drawn = Property(int, lambda s: s._drawn, notify=redrawn)

    # --- what QML draws around the cells -------------------------------------------------------

    def _axes_now(self) -> None:
        feed: Any = self._live()
        found: dict[str, Any] = {
            "xTicks": [], "yTicks": [], "zTicks": [], "zRange": [],
            "xTitle": "", "yTitle": "", "zTitle": "",
        }  # fmt: skip
        if feed is not None and not feed.skipped:
            xs, ys = list(feed.xs), list(feed.ys)
            unit = {"x": feed.xUnit, "y": feed.yUnit, "z": feed.zUnit}
            found["xTicks"] = axis_ticks(xs, unit["x"])
            found["yTicks"] = axis_ticks(ys, unit["y"])
            if xs:
                found["xTitle"] = axis_title(feed.xName, unit["x"], min(xs), max(xs))
            if ys:
                found["yTitle"] = axis_title(feed.yName, unit["y"], min(ys), max(ys))
            span = list(feed.zRange)
            found["zRange"] = span
            if span:
                found["zTicks"] = bar_ticks(span[0], span[1], feed.scale, unit["z"])
                found["zTitle"] = (
                    axis_title(  # a log scale's labels carry their prefixes
                        feed.zName,
                        unit["z"],
                        span[0],
                        span[1],
                        prefix=feed.scale != "log",
                    )
                )
            else:
                found["zTitle"] = feed.zName
        if found != self._axes:
            self._axes = found
            self.axesChanged.emit()

    def _axis(self, key: str) -> Any:
        return self._axes.get(key, [] if key.endswith(("Ticks", "Range")) else "")

    xTicks = Property("QVariantList", lambda s: s._axis("xTicks"), notify=axesChanged)
    yTicks = Property("QVariantList", lambda s: s._axis("yTicks"), notify=axesChanged)
    zTicks = Property("QVariantList", lambda s: s._axis("zTicks"), notify=axesChanged)
    zRange = Property("QVariantList", lambda s: s._axis("zRange"), notify=axesChanged)
    xTitle = Property(str, lambda s: s._axis("xTitle"), notify=axesChanged)
    yTitle = Property(str, lambda s: s._axis("yTitle"), notify=axesChanged)
    zTitle = Property(str, lambda s: s._axis("zTitle"), notify=axesChanged)

    # --- the reading of a cell ------------------------------------------------------------------

    def _reading(self, column: int, row: int) -> dict[str, Any]:
        feed: Any = self._live()
        if feed is None:
            return {}
        cell = feed.at(column, row)
        if not cell:
            return {}
        z = cell["z"]
        return {
            "column": column,
            "row": row,
            "x": cell["x"],
            "y": cell["y"],
            "z": z,
            "xText": cell["xText"],
            "yText": cell["yText"],
            "zText": "" if z is None else _say(feed.zName, _nice(z, feed.zUnit)),
        }

    @Slot(int, int, result="QVariantMap")
    def reading(self, column: int, row: int) -> dict[str, Any]:
        """The cell `column` (x), `row` (y): `{column, row, x, y, z, xText, yText, zText}` (`z`
        None and no `zText` while empty); `{}` off the grid."""
        return self._reading(column, row)

    @Slot(float, float, result="QVariantMap")
    def readingAt(self, fx: float, fy: float) -> dict[str, Any]:
        """The cell under a place of the picture: `fx` from the left edge, `fy` from the bottom
        edge (0..1); `{}` outside."""
        feed: Any = self._live()
        found = feed.atFraction(fx, fy) if feed is not None else {}
        return self._reading(found["column"], found["row"]) if found else {}


class MapBar(QQuickPaintedItem):
    """The colour bar's gradient for `scale`, the range's top end at the top."""

    colourScaleChanged = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._scale = "linear"

    def _get_scale(self) -> str:
        return self._scale

    def _set_scale(self, value: str) -> None:
        if value in SCALES and value != self._scale:
            self._scale = value
            self.update()
            self.colourScaleChanged.emit()

    colourScale = Property(str, _get_scale, _set_scale, notify=colourScaleChanged)

    def paint(self, painter: QPainter) -> None:
        gradient = QLinearGradient(QPointF(0, self.height()), QPointF(0, 0))
        stops = STOPS[self._scale]
        for i, stop in enumerate(stops):
            gradient.setColorAt(i / (len(stops) - 1), QColor(stop))
        painter.fillRect(QRectF(0, 0, self.width(), self.height()), gradient)
