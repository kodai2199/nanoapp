"""The notifier bridge (M6.3 step 2): a desktop notification goes out only when the Settings
switch is on and the app is not the active window; it never breaks what called it. The system
call is a recorder, the clicked handler is called directly."""

from __future__ import annotations

from dataclasses import replace
import logging
from types import SimpleNamespace
from typing import Any

import pytest

from nanoapp.bridges.notifier import Notifier


class Rig:
    def __init__(self, on: bool = True, active: bool = False) -> None:
        self.settings = SimpleNamespace(queue_notifications=on)
        self.sent: list[tuple[str, str]] = []
        self.raised = 0
        self.active = active
        self.notifier = Notifier(
            lambda: self.settings,
            send=lambda title, text: self.sent.append((title, text)),
            active=lambda: self.active,
            raise_window=self.raise_window,
        )

    def raise_window(self) -> None:
        self.raised += 1


@pytest.fixture
def rig(qapp: Any) -> Rig:
    return Rig()


def test_send_goes_out_when_the_app_is_not_active(rig: Rig) -> None:
    rig.notifier.send("Queue held", "Run 3 of 5 waits.")
    assert rig.sent == [("Queue held", "Run 3 of 5 waits.")]


def test_nothing_when_the_app_is_active(rig: Rig) -> None:
    rig.active = True
    rig.notifier.send("Queue held", "x")
    assert rig.sent == []


def test_nothing_when_the_switch_is_off(rig: Rig) -> None:
    rig.settings = replace(rig.settings, queue_notifications=False)
    rig.notifier.send("Queue held", "x")
    assert rig.sent == []
    rig.settings = replace(rig.settings, queue_notifications=True  # read at each call)
    rig.notifier.send("Queue held", "x")
    assert len(rig.sent) == 1


def test_a_failing_sender_never_raises(
    qapp: Any, caplog: pytest.LogCaptureFixture
) -> None:
    def broken(title: str, text: str) -> None:
        raise RuntimeError("no bus")

    notifier = Notifier(
        lambda: SimpleNamespace(queue_notifications=True),
        send=broken,
        active=lambda: False,
    )
    with caplog.at_level(logging.ERROR, logger="nanoapp.app"):
        notifier.send("a", "b")
    assert any("Desktop notification failed" in r.getMessage() for r in caplog.records)

    def no_settings() -> Any:
        raise OSError("gone")

    Notifier(no_settings, send=broken).send(
        "a", "b"
    )  # even the switch's read is guarded


def test_no_tray_means_no_notification_and_one_log_line(
    qapp: Any, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    from PySide6.QtWidgets import QSystemTrayIcon

    monkeypatch.setattr(
        QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: False)
    )
    notifier = Notifier(
        lambda: SimpleNamespace(queue_notifications=True), active=lambda: False
    )
    with caplog.at_level(logging.INFO, logger="nanoapp.app"):
        notifier.send("a", "b")
        notifier.send("c", "d")
    lines = [r for r in caplog.records if "system tray" in r.getMessage()]
    assert len(lines) == 1
    assert [r for r in caplog.records if r.levelno >= logging.ERROR] == []


def test_clicking_the_message_raises_the_window(rig: Rig) -> None:
    rig.notifier.clicked()
    assert rig.raised == 1


def test_a_window_that_will_not_rise_is_not_an_error(qapp: Any) -> None:
    def broken() -> None:
        raise RuntimeError("gone")

    Notifier(
        lambda: SimpleNamespace(queue_notifications=True), raise_window=broken
    ).clicked()
