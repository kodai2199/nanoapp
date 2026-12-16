"""The page experiment's "Saved as" while a real run goes (simulated source meter, core's test
plugin `scenarios`, off-screen, real worker): the run's own folder, fixed from its start to after
its end, never a preview that the form's checks make again. Waits are on properties and the
run's own time, never fixed sleeps."""

from __future__ import annotations

import time
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from PySide6.QtCore import Qt

from nanoapp_core import runcontrol, runner
from nanoapp_core.names import START_STAMP

from tests.bridges.test_bridges_run_real import REF, fill
from tests.bridges_support import until, worker_token  # noqa: F401
from tests.conftest import ShownApp
from tests.harness.keys import SLOW, Keys
from tests.screens.test_experiment_page_real import (
    Start,
    make_context,
    ready_instruments,
)

pytest_plugins = ("tests.bridges_support",)

# a run that outlasts the watch on any machine (10000 points); the test stops it
LONG = {"start": "-5", "stop": "5", "step": "0.001"}
# how long the run is watched: past two clock seconds, so a name with the time moves
WATCH = 2.6
# how long the form is left idle after its preview, before Start: past two clock seconds
IDLE = 2.2


def test_saved_as_is_the_runs_folder_from_start_to_after_the_end(
    start_app: Start,
    tmp_path: Path,
    worker_token: str,  # noqa: F811
) -> None:
    ctx = make_context(tmp_path)
    shown: ShownApp = start_app(context=ctx)
    keys = Keys(shown)
    instruments = ready_instruments(shown, ctx)
    run = keys.run
    keys.key(Qt.Key.Key_2)
    keys.wait(
        lambda: shown.bridges.shell.section == "experiments", "the Experiments section"
    )
    shown.bridges.experiments.open(REF)
    keys.wait(lambda: keys.page_shown(), "the page")
    fill(SimpleNamespace(run=run), **LONG)  # type: ignore[arg-type]
    keys.wait(lambda: keys.said("details.runFolder") != "", "the preview")
    assert START_STAMP in keys.said("details.runFolder"), (
        "no clock time before the start"
    )
    asked = time.monotonic()
    keys.wait(lambda: time.monotonic() - asked > IDLE, "the clock past two seconds")

    run.start()
    keys.wait(
        lambda: run.view["state"] == "running" and run.view["points"] > 0,
        "points",
        SLOW,
    )
    show_setup(keys)
    folder = Path(run.view["folder"])
    assert folder.is_dir() and folder.parent.parent.parent == tmp_path / "data"
    name = folder.name
    keys.wait(
        lambda: keys.said("details.runFolder") == name, "the run's folder name drawn"
    )

    # every drawn text and every change of it, while the instruments move and readings come
    changes: list[str] = []
    run.folderNameChanged.connect(lambda: changes.append(run.folderName))
    seen: set[str] = set()
    began = time.monotonic()
    while time.monotonic() - began < WATCH:
        shown.wait_until(lambda: run.view["points"] > 0, "points", 5000)
        shown.settle()
        assert run.view["state"] == "running", "the run outlasts the watch"
        seen.add(keys.said("details.runFolder"))
        instruments_moves(shown)
    assert seen == {name} and changes == []

    run.stop()
    keys.wait(
        lambda: run.view["state"] == "stopped" and not run.view["busy"], "Stopped", SLOW
    )
    keys.wait(lambda: keys.said("header.stateTag") == "Stopped", "Stopped on page")
    shown.settle()
    assert keys.said("details.runFolder") == name and changes == []
    assert [p.name for p in folder.parent.iterdir() if p.is_dir()] == [name]

    # typing in the form leaves the run: the name a next run would get
    run.setName("again")
    keys.wait(
        lambda: "again" in keys.said("details.runFolder"), "the preview of the next run"
    )
    assert keys.said("details.runFolder") != name

    shown.bridges.shell.leaveProject()
    until(lambda: not instruments.active, what="left")


def show_setup(keys: Keys) -> None:
    """A run going folds the set-up section (the run's folder is in it): open it, read-only."""
    section = keys.handle("form.setup")
    keys.wait(lambda: section.property("folded"), "the set-up folded")
    keys.shown.click(keys.handle("form.setup.toggle").item())
    keys.wait(lambda: bool(section.property("opened")), "the set-up open")


def instruments_moves(shown: ShownApp) -> None:
    """The instruments say its instruments and kept channels changed, as it does while a run measures."""
    instruments = shown.bridges.instruments
    instruments.instrumentsChanged.emit()
    instruments.keptChanged.emit()
    shown.settle()


class Clock:
    """A clock the test moves: `now()` of the core's modules reads it."""

    def __init__(self) -> None:
        self.at = datetime(2026, 5, 21, 14, 2, 13)

    def datetime(self) -> type:
        clock = self

        class Fake(datetime):
            @classmethod
            def now(cls, tz: object = None) -> datetime:  # type: ignore[override]
                return clock.at

        return Fake


def test_the_form_never_promises_a_time_the_start_then_does_not_keep(
    start_app: Start,
    tmp_path: Path,
    worker_token: str,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clock = Clock()
    for module in (runner, runcontrol):  # runcontrol made the preview's time once
        monkeypatch.setattr(module, "datetime", clock.datetime(), raising=False)
    ctx = make_context(tmp_path)
    shown: ShownApp = start_app(context=ctx)
    keys = Keys(shown)
    instruments = ready_instruments(shown, ctx)
    run = keys.run
    keys.key(Qt.Key.Key_2)
    keys.wait(
        lambda: shown.bridges.shell.section == "experiments", "the Experiments section"
    )
    names: list[str] = []
    run.folderNameChanged.connect(lambda: names.append(run.folderName))
    shown.bridges.experiments.open(REF)
    keys.wait(lambda: keys.page_shown(), "the page")
    fill(SimpleNamespace(run=run), **LONG)  # type: ignore[arg-type]
    keys.wait(lambda: keys.said("details.runFolder") != "", "the preview")
    assert START_STAMP in keys.said("details.runFolder")

    clock.at += timedelta(minutes=7)  # the preview is minutes old at the start
    run.start()
    keys.wait(
        lambda: run.view["state"] == "running" and run.view["points"] > 0,
        "points",
        SLOW,
    )
    show_setup(keys)
    folder = Path(run.view["folder"])
    assert folder.is_dir() and folder.name.startswith("2026-05-21_140913")
    keys.wait(
        lambda: keys.said("details.runFolder") == folder.name, "the run's folder drawn"
    )
    shown.settle()
    for name in names:  # before the run's folder: the placeholder; after: the folder
        assert name in ("", folder.name) or START_STAMP in name, names
    assert keys.said("details.runFolder") == folder.name

    run.stop()
    keys.wait(
        lambda: run.view["state"] == "stopped" and not run.view["busy"], "Stopped", SLOW
    )
    shown.bridges.shell.leaveProject()
    until(lambda: not instruments.active, what="left")
