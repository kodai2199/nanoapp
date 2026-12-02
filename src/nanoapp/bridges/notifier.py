"""The notifier bridge: a desktop notification when the queue holds or ends.

The words are QML's (`QueueTelling.qml`); this decides only whether a notification goes out
and how. None goes while the app is the active window, or with the Settings switch off.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QObject, Qt, QTimer, Slot
from PySide6.QtGui import QGuiApplication

from nanoapp.bridges.context import log

SHOWN_MS = 15_000  # a message nobody clicked takes its icon away after this long


def _app_active() -> bool:
    return QGuiApplication.applicationState() == Qt.ApplicationState.ApplicationActive


def _raise_top_window() -> None:
    windows = QGuiApplication.topLevelWindows()
    if windows:
        windows[0].raise_()
        windows[0].requestActivate()


class Notifier(QObject):
    """`send(title, text)`: tell the user outside the window."""

    def __init__(
        self,
        settings_source: Callable[[], Any],
        *,
        send: Callable[[str, str], None] | None = None,
        active: Callable[[], bool] | None = None,
        raise_window: Callable[[], None] | None = None,
        parent: QObject | None = None,
    ) -> None:
        """`settings_source()` gives the app settings (`queue_notifications`). Tests give
        `send` (the system call), `active` (is the app in front) and `raise_window`."""
        super().__init__(parent)
        self._settings = settings_source
        self._send = send if send is not None else self._tray_send
        self._active = active if active is not None else _app_active
        self._raise = raise_window if raise_window is not None else _raise_top_window
        self._tray: Any = None
        self._timer: Any = None
        self._no_tray_said = False

    @Slot(str, str)
    def send(self, title: str, text: str) -> None:
        """Show a desktop notification, unless the Settings switch is off or the app is the
        active one. Never raises."""
        try:
            if not self._settings().queue_notifications or self._active():
                return
            self._send(title, text)
        except Exception:
            log.exception("Desktop notification failed")

    def clicked(self) -> None:
        """The message was clicked: bring the window forward."""
        self._hide()
        try:
            self._raise()
        except Exception:
            log.exception("Raising the window failed")

    def _hide(self) -> None:
        if self._timer is not None:
            self._timer.stop()
        if self._tray is not None:
            self._tray.hide()

    def _tray_send(self, title: str, text: str) -> None:
        from PySide6.QtWidgets import QApplication, QStyle, QSystemTrayIcon

        if not isinstance(QGuiApplication.instance(), QApplication) or (
            not QSystemTrayIcon.isSystemTrayAvailable()
        ):
            if not self._no_tray_said:
                self._no_tray_said = True
                log.info("No system tray here: no desktop notifications")
            return
        if self._tray is None:
            icon = QGuiApplication.windowIcon()
            if icon.isNull():
                icon = QApplication.style().standardIcon(
                    QStyle.StandardPixmap.SP_MessageBoxInformation
                )
            self._tray = QSystemTrayIcon(icon, self)
            self._tray.messageClicked.connect(self.clicked)
            self._timer = QTimer(self)
            self._timer.setSingleShot(True)
            self._timer.setInterval(SHOWN_MS)
            self._timer.timeout.connect(self._hide)
        self._tray.show()
        self._tray.showMessage(title, text)
        self._timer.start()

    def release(self) -> None:
        """Take the icon away and cut the callbacks (the app is closing)."""
        self._hide()
        self._tray = None
        self._timer = None
        self._raise = _no_op


def _no_op() -> None:
    return None
