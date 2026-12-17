"""The QML singleton `Format`: how a number, a duration or a date is written.

Qt-free arithmetic lives in `nanoapp_core.numbers`; this adds the dates (they need the language's month
names) and offers it all to QML as `NanoApp.Bridge` 1.0 `Format`. It holds no state and no text.
"""

from __future__ import annotations

from datetime import datetime
from html import escape
from typing import Any

from PySide6.QtCore import QDate, QDateTime, QLocale, QObject, QTime, Slot
from PySide6.QtQml import QQmlEngine, qmlRegisterSingletonType

from nanoapp_core import numbers, quantity
from nanoapp_core.numbers import local_time

URI = "NanoApp.Bridge"
WHEN = "yyyy-MM-dd HH:mm"
LONG_WHEN = "d MMM yyyy HH:mm"
SHORT_WHEN = "d MMM HH:mm"
DAY = "d MMM"
DAY_YEAR = "d MMM yyyy"
LONG_DAY = "d MMMM yyyy"


def written(stamp: object, pattern: str, language: str) -> str:
    """`stamp` in the language's words by `pattern` (Qt's date codes); "" when it is no stamp."""
    when = local_time(stamp)
    if when is None:
        return ""
    moment = QDateTime(
        QDate(when.year, when.month, when.day),
        QTime(when.hour, when.minute, when.second),
    )
    return QLocale(language).toString(moment, pattern)


class Format(QObject):
    """What QML calls to write a value; the date slots take the language so a binding follows it."""

    @Slot("QVariant", str, result=str)
    def reading(self, value: Any, unit: str) -> str:
        return numbers.reading(value, unit)

    @Slot("QVariant", str, result=str)
    def amount(self, value: Any, unit: str) -> str:
        return numbers.amount(value, unit)

    @Slot("QVariant", str, result=str)
    def quantity(self, value: Any, unit: str) -> str:
        return numbers.quantity(value, unit)

    @Slot(float, int, result=str)
    def fixed(self, value: float, places: int) -> str:
        return numbers.fixed(value, places)

    @Slot(str, result=str)
    def minus(self, text: str) -> str:
        return numbers.minus(text)

    @Slot(str, result=str)
    def fileName(self, path: str) -> str:
        """The last part of a path, whichever slash it uses."""
        return path.split("/")[-1].split("\\")[-1]

    @Slot(str, result=str)
    def rich(self, text: str) -> str:
        """A label as rich text: ``V_ds`` with its subscript, the rest escaped."""
        return quantity.html(text)

    @Slot(str, result=str)
    def escaped(self, text: str) -> str:
        """Text as rich text with nothing in it taken for a subscript or a tag (a user's own words)."""
        return escape(text, quote=False)

    @Slot(str, result=str)
    def plain(self, text: str) -> str:
        """A label for a place with no subscript: ``V_ds`` as ``Vds``."""
        return quantity.plain(text)

    @Slot(float, result=str)
    def elapsed(self, seconds: float) -> str:
        return numbers.elapsed(seconds)

    @Slot(float, result=str)
    def duration(self, seconds: float) -> str:
        return numbers.duration(seconds)

    @Slot("QVariant", str, result=str)
    def when(self, stamp: Any, language: str) -> str:
        return written(stamp, WHEN, language)

    @Slot("QVariant", str, result=str)
    def longWhen(self, stamp: Any, language: str) -> str:
        return written(stamp, LONG_WHEN, language)

    @Slot("QVariant", str, result=str)
    def shortWhen(self, stamp: Any, language: str) -> str:
        """Day and time the short way; the year only when it is not this year."""
        moment = local_time(stamp)
        this_year = moment is not None and moment.year == datetime.now().year
        return written(stamp, SHORT_WHEN if this_year else LONG_WHEN, language)

    @Slot("QVariant", str, result=str)
    def clock(self, stamp: Any, language: str) -> str:
        return numbers.clock(stamp)

    @Slot("QVariant", bool, str, result=str)
    def day(self, stamp: Any, withYear: bool, language: str) -> str:
        return written(stamp, DAY_YEAR if withYear else DAY, language)

    @Slot("QVariant", str, result=str)
    def longDay(self, stamp: Any, language: str) -> str:
        return written(stamp, LONG_DAY, language)


_format = Format()  # one for the process: it holds nothing
_registered = False
_factories: list[Any] = []  # PySide keeps no reference to a factory


def register_type() -> None:
    """Offer `Format` to QML (`import NanoApp.Bridge`); once per process."""
    global _registered
    if _registered:
        return

    def make(engine: Any) -> Any:
        QQmlEngine.setObjectOwnership(_format, QQmlEngine.ObjectOwnership.CppOwnership)
        return engine.newQObject(_format)

    _factories.append(make)
    qmlRegisterSingletonType(URI, 1, 0, "Format", make)
    _registered = True
