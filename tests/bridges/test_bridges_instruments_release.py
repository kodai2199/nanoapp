"""A released Instruments bridge is inert, not broken: the app closes in a fixed order, and a signal
or a queued slot that still reaches the bridge after `release()` must neither raise nor print."""

from __future__ import annotations

import threading
from types import ModuleType
from typing import Any

import pytest
from PySide6.QtCore import QCoreApplication, QMetaMethod, QObject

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
    """Call every slot and emit every signal connected to the bridge, after its release."""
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
    instruments.release()
    assert capfd.readouterr().err == ""


def test_every_slot_and_connected_signal_is_harmless_after_release(
    instruments_set: Set, fake_live: FakeFactory, capfd: pytest.CaptureFixture[str]
) -> None:
    enter_project(instruments_set, "g")
    until(lambda: instruments_set.instruments.active, what="the instruments")
    instruments = instruments_set.instruments
    instruments.shutdown()
    instruments.release()
    capfd.readouterr()
    _poke(instruments, instruments_set, capfd)


def _holds(owner: object, target: object, seen: set[int]) -> bool:
    """Whether `owner` reaches `target` through attributes, bound methods and closures."""
    skip = (str, bytes, int, float, type, ModuleType, threading.Thread)
    if id(owner) in seen or isinstance(owner, skip):
        return False
    seen.add(id(owner))
    if owner is target:
        return True
    todo: list[object] = []
    if hasattr(owner, "__self__"):
        todo.append(owner.__self__)
    for cell in getattr(owner, "__closure__", None) or ():
        todo.append(cell.cell_contents)
    if isinstance(owner, (list, tuple, set)):
        todo.extend(owner)
    if isinstance(owner, dict):
        todo.extend(owner.values())
    if hasattr(owner, "__dict__") and not isinstance(owner, QObject):
        todo.extend(vars(owner).values())
    return any(_holds(item, target, seen) for item in todo)


def test_no_part_keeps_a_callback_into_the_released_bridge(
    instruments_set: Set, fake_live: FakeFactory
) -> None:
    """The bridge dies by reference counting only when nothing it built names it."""
    enter_project(instruments_set, "g")
    until(lambda: instruments_set.instruments.active, what="the instruments")
    instruments = instruments_set.instruments
    instruments_set.shell.gate = (
        None  # cut by the app (`_release_bridges`), not by the bridge
    )
    instruments_set.settings.report = None
    instruments.shutdown()
    instruments.release()
    for name in ("_life", "_feed", "_calls", "_problems", "_instruments", "_typed"):
        assert not _holds(getattr(instruments, name), instruments, set()), name
