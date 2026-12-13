"""A released Run bridge is inert: its slots and the signals that were connected to it do nothing
and say nothing on stderr, whether it was released on its own or by the app's close."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest
from PySide6.QtCore import QMetaMethod

from nanoapp.app import _release_bridges
from tests.bridges_support import settle
from tests.run_support import RunSet, open_project

pytest_plugins = ("tests.bridges_support", "tests.run_support")

_DEFAULTS: dict[str, Any] = {
    "QString": "",
    "int": 0,
    "double": 0.0,
    "bool": False,
    "QVariantMap": {},
    "QVariantList": [],
    "QVariant": "",
}


def _slots(run: Any) -> list[tuple[str, tuple[Any, ...]]]:
    """Every public slot of the bridge as (python name, arguments of the declared types)."""
    meta = run.metaObject()
    found = []
    for index in range(meta.methodOffset(), meta.methodCount()):
        method = meta.method(index)
        if method.methodType() != QMetaMethod.MethodType.Slot:
            continue
        name = bytes(method.name()).decode()
        args = tuple(_DEFAULTS[bytes(t).decode()] for t in method.parameterTypes())
        if name == "useParameters" and len(args) == 4:
            name = "useParametersWithRoles"
        found.append((name, args))
    return found


def _emit_connected(rs: RunSet) -> None:
    """Emit every signal the bridge connects to its own slots or its parts'."""
    run = rs.run
    feed = run._feed  # noqa: SLF001
    feed.changed.emit()
    feed.points.emit("r1", [])
    feed.lines.emit("r1", [])
    feed.layout.emit("r1", {})
    feed.queue.emit()
    rs.experiments.offersChanged.emit()
    rs.experiments.loadingChanged.emit()
    rs.runs.parametersWanted.emit("a:b:c", {}, "", {})
    for name in (
        "closingChanged",
        "rolesChanged",
        "instrumentsChanged",
        "zeroingChanged",
        "notSafeChanged",
        "readyChanged",
    ):
        getattr(rs.bench, name).emit()
    rs.shell.projectChanged.emit()
    rs.shell.userChanged.emit()
    for timer in (
        run._watch.tick_timer,  # noqa: SLF001
        run._leave.timer,  # noqa: SLF001
        run._plots.timer,  # noqa: SLF001
        run._check.check_timer,  # noqa: SLF001
        run._check.slow_timer,  # noqa: SLF001
    ):
        timer.timeout.emit()


def _use_released(rs: RunSet, capfd: pytest.CaptureFixture[str]) -> None:
    capfd.readouterr()
    run = rs.run
    for name, args in _slots(run):
        getattr(run, name)(*args)
    run.gate(lambda: None)
    run.relabel()
    run.queue_moved()
    run.is_leaving()
    run.present_request()
    run.use_layout("a:b:c", None)
    run.apply_layout()
    _emit_connected(rs)
    settle()
    assert capfd.readouterr().err == ""


def test_the_slots_and_signals_of_a_released_bridge_do_nothing(
    run_set: RunSet, capfd: pytest.CaptureFixture[str]
) -> None:
    open_project(run_set)
    run_set.run.shutdown()
    run_set.run.release()
    _use_released(run_set, capfd)


def test_the_app_closing_leaves_the_run_bridge_inert(
    run_set: RunSet, capfd: pytest.CaptureFixture[str]
) -> None:
    open_project(run_set)
    run_set.run.shutdown()
    bridges = SimpleNamespace(
        updates=None,
        doctor=None,
        plugins=None,
        bench=run_set.bench,
        runs=run_set.runs,
        experiments=run_set.experiments,
        run=run_set.run,
        queue=SimpleNamespace(release=lambda: None),
        analyses=None,
        compare=None,
        notifier=None,
        shell=run_set.shell,
        settings=SimpleNamespace(report=None, release=lambda: None),
        language=SimpleNamespace(engine=None),
    )
    _release_bridges(bridges)
    assert run_set.shell.gate is None
    _use_released(run_set, capfd)
