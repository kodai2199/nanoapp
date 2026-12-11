"""The Runs bridge released: its parts stay, emptied; nothing connected to it is heard or raises."""

from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtCore import QObject, Signal

from nanoapp.app import _release_bridges
from nanoapp.bridges import register
from nanoapp.bridges.context import AppContext

pytest_plugins = ("tests.bridges_support", "tests.runs_support")


class FakeExperiments(QObject):
    offersChanged = Signal()
    offers: list = []


SLOTS = [
    ("relabel", ()),
    ("reload", ()),
    ("close", ()),
    ("clearSelection", ()),
    ("selectAll", ()),
    ("select", ("x",)),
    ("toggle", ("x",)),
    ("extendTo", ("x",)),
    ("setNotes", ("x",)),
    ("export", ("csv",)),
    ("exportList", ("csv",)),
    ("show", ("x",)),
    ("trash", ("x",)),
    ("trashMany", (["x"],)),
    ("open", ("x",)),
    ("openLinked", ("x",)),
    ("useParameters", ("x",)),
    ("useBlocked", ("x",)),
    ("editDetails", ("x", "n", "s", "t")),
    ("move", (["x"], "p")),
    ("moveToNew", (["x"], "p")),
    ("project_renamed", ("g", "h")),
]


@pytest.mark.parametrize("call, args", SLOTS, ids=[name for name, _ in SLOTS])
def test_a_slot_called_after_release_does_nothing_and_raises_nothing(
    rig, capfd, call, args
):
    project = rig()
    project.run("a", name="Alpha")
    project.reload()
    runs = project.runs
    runs.release()
    done: list[tuple] = []
    runs.done.connect(lambda *a: done.append(a))
    capfd.readouterr()
    getattr(runs, call)(*args)
    err = capfd.readouterr().err
    assert "Traceback" not in err and "Error" not in err, err[-600:]
    assert done == []


def test_the_signals_connected_to_it_say_nothing_after_release(rig, capfd):
    project = rig()
    project.run("a", name="Alpha")
    project.reload()
    runs = project.runs
    fake = FakeExperiments()
    runs.declared_from(fake)
    runs.release()
    capfd.readouterr()
    fake.offersChanged.emit()
    shell = project.bridges.shell
    for signal in (shell.projectChanged, shell.userChanged, shell.sectionChanged):
        signal.emit()
    err = capfd.readouterr().err
    assert "Traceback" not in err and "Error" not in err, err[-600:]


def test_releasing_the_bridges_with_offers_set_prints_no_traceback(
    qapp, context: AppContext, tmp_path: Path, capfd
):
    made = register(context, tmp_path / "i18n")
    made.experiments.offers = [{"ref": "p:e", "name": "E"}]
    capfd.readouterr()
    _release_bridges(made)
    made.language.languageChanged.emit()
    made.projects.renamed.emit("a", "b")
    err = capfd.readouterr().err
    assert "Traceback" not in err, err[-700:]


def test_a_language_switch_with_no_run_opened_leaves_the_plots_alone(rig):
    project = rig()
    project.run("a", name="Alpha")
    project.reload()
    seen: list[str] = []
    project.runs.plotsChanged.connect(lambda: seen.append("plots"))
    project.runs.openedChanged.connect(lambda: seen.append("opened"))
    project.runs.relabel()
    assert seen == []
