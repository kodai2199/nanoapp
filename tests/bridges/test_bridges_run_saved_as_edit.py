"""An edit between a run's Done and the end of its exports: the form is the user's from then on,
and "Saved as" never goes back to the run's folder when the exports finish (real core, simulated
source meter, off-screen; the writer is held at the core's seam, as in the leaving test)."""

from __future__ import annotations

import threading
from pathlib import Path

import pytest

from nanoapp_core import runcontrol
from nanoapp_core.names import START_STAMP
from tests.bridges.test_bridges_run_real import REF, fill, rig
from tests.bridges_support import until
from tests.run_support import RunSet

pytest_plugins = ("tests.bridges_support", "tests.run_support")


def test_an_edit_before_the_exports_end_stays_the_users_form(
    run_set: RunSet, worker_token: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    gate, begun = threading.Event(), threading.Event()
    real = runcontrol.export.after_run

    def slow(folder: Path, kinds: list[str]) -> object:
        begun.set()
        assert gate.wait(60), "the test never let the writer go"
        return real(folder, kinds)

    monkeypatch.setattr(runcontrol.export, "after_run", slow)
    rig(run_set)
    run = run_set.run
    run_set.base.settings.exportPng = False
    run_set.experiments.open(REF)
    until(lambda: run.experiment.get("ref") == REF, what="the form")
    fill(run_set, start="0", stop="1", step="0.5")
    run.start()
    until(
        lambda: begun.is_set() and run.view["state"] == "done" and not run.view["busy"],
        timeout=60,
        what="the run over, exports begun",
    )
    assert run.view["exporting"] is True
    name = Path(run.view["folder"]).name
    assert run.folderName == name

    shown: list[str] = []
    run.folderNameChanged.connect(lambda: shown.append(run.folderName))
    run.setName("edited")
    assert run.folderName != name, "the edit leaves the run's folder at once"
    gate.set()
    until(lambda: run.view["exporting"] is False, timeout=30, what="the exports end")
    until(lambda: "edited" in run.folderName, what="the check of the new inputs")
    assert name not in shown and run.folderName != name
    assert START_STAMP in run.folderName
    run_set.base.shell.leaveProject()
    until(
        lambda: not run_set.base.instruments.active, timeout=30, what="the project left"
    )
