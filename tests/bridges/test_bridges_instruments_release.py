"""An Instruments bridge that was shut down is inert, not broken: the app closes in a fixed order, and a signal
or a queued slot that still reaches the bridge after `shutdown()` must neither raise nor print."""

from __future__ import annotations

import gc
import weakref
from typing import Any

import pytest
from PySide6.QtCore import QCoreApplication, QMetaMethod

from nanoapp.app import _delete_bridges
from nanoapp.bridges.instruments import Instruments
from tests.bridges_support import FakeFactory, Set, enter_project, until

pytest_plugins = ("tests.bridges_support",)

_ARGUMENTS: dict[str, Any] = {"QString": "x", "int": 0, "double": 0.0, "bool": False}


def _slots() -> list[tuple[str, list[Any]]]:
    """Every slot the QML can call, with arguments of the types it declares."""
    meta = Instruments.staticMetaObject
    found = []
    for index in range(meta.methodOffset(), meta.methodCount()):
        method = meta.method(index)
        if method.methodType() != QMetaMethod.MethodType.Slot:
            continue
        types = [bytes(t).decode() for t in method.parameterTypes()]
        found.append(
            (bytes(method.name()).decode(), [_ARGUMENTS.get(t) for t in types])
        )
    return found


def _poke(
    instruments: Instruments, set_: Set, capfd: pytest.CaptureFixture[str]
) -> None:
    """Call every slot and emit every signal connected to the bridge, after its shutdown."""
    calls = _slots()
    assert len(calls) > 20  # the check does see the slots
    for name, args in calls:
        getattr(instruments, name)(*args)
    set_.shell.projectChanged.emit()
    set_.shell.userChanged.emit()
    set_.settings.showSimulatedChanged.emit()
    instruments._relay.core_changed.emit(1)
    QCoreApplication.processEvents()
    instruments.relabel()
    instruments.shutdown()  # the fixtures close it again
    assert capfd.readouterr().err == ""


def test_every_slot_and_connected_signal_is_harmless_after_shutdown(
    instruments_set: Set, fake_live: FakeFactory, capfd: pytest.CaptureFixture[str]
) -> None:
    enter_project(instruments_set, "g")
    until(lambda: instruments_set.instruments.active, what="the instruments")
    instruments = instruments_set.instruments
    instruments.shutdown()
    capfd.readouterr()
    _poke(instruments, instruments_set, capfd)


def test_no_part_keeps_a_callback_into_the_bridge_the_app_let_go(
    instruments_set: Set, fake_live: FakeFactory
) -> None:
    """The bridge dies by reference counting once deleted: nothing it built names it."""
    enter_project(instruments_set, "g")
    until(lambda: instruments_set.instruments.active, what="the instruments")
    instruments, instruments_set.instruments = instruments_set.instruments, None
    instruments_set.shell.gate = instruments_set.settings.report = None
    instruments_set.settings.reopen_refusal = None
    instruments.shutdown()
    held = weakref.ref(instruments)
    gc.disable()
    try:
        _delete_bridges([instruments])
        del instruments
        assert held() is None
    finally:
        gc.enable()
