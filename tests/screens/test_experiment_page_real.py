"""One real run, by keys, on the page of an experiment (M6 step 9, part C): the simulated source
meter and the core's test plugin `scenarios`, off-screen, a real worker process each. The project is
opened and the bench made ready through the bridges (the bench screen's flow has its own test);
from the Experiments section on, only keys. Waits are on properties, never fixed sleeps."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from PySide6.QtCore import Qt

from nanoapp.bridges import AppContext
from nanoapp_core.names import SystemFolders
from nanoapp_core.settings import AppSettings
from tests.bridges_support import enter_project, gone, real_factory, until, worker_token  # noqa: F401
from tests.conftest import ShownApp
from tests.harness.items import items_named
from tests.bridges.test_bridges_run_real import LIMITS, REF, real_control

pytest_plugins = ("tests.bridges_support",)

SLOW = 120_000
Start = Callable[..., ShownApp]


def make_context(tmp_path: Path) -> AppContext:
    made = AppContext(
        SystemFolders(tmp_path / "cfg", tmp_path / "logs", tmp_path / "docs"),
        AppSettings(data_folder=tmp_path / "data"),
    )
    made.settings.simulated = True
    made.live_factory = real_factory()
    made.control_factory = real_control
    return made


class Keys:
    def __init__(self, shown: ShownApp) -> None:
        self.shown = shown

    @property
    def bridges(self) -> Any:
        return self.shown.bridges

    @property
    def run(self) -> Any:
        return self.shown.bridges.run

    def wait(self, test: Callable[[], Any], what: str, timeout: int = SLOW) -> None:
        self.shown.wait_until(
            test,
            f"{what} (state {self.run.state}; focus {self.shown.focus_names()})",
            timeout,
        )

    def shown_items(self, name: str) -> list[Any]:
        return items_named(
            self.shown.window.contentItem(), name
        )  # the visible ones only

    def prop(self, name: str, prop: str) -> Any:
        found = self.shown_items(name)
        return found[0].property(prop) if found else None

    def text(self, name: str) -> str:
        return str(self.prop(name, "text"))

    def key(self, key: Any, modifier: Any = None) -> None:
        self.shown.key(key, modifier)

    def ctrl(self, key: Any) -> None:
        self.shown.key(key, Qt.KeyboardModifier.ControlModifier)

    def focus_in(self, name: str) -> bool:
        return name in self.shown.focus_names()

    def tab_to(self, name: str) -> None:
        trail = []
        for _ in range(60):
            if self.shown.focus_name() == name:
                return
            self.key(Qt.Key.Key_Tab)
            trail.append(self.shown.focus_name())
        raise AssertionError(f"Tab never reached {name}; focus {trail}")

    def type_over(self, text: str) -> None:
        self.ctrl(Qt.Key.Key_A)
        self.shown.type(text)

    def points(self) -> int:
        feed = self.prop("runPlot", "feed")
        return int(feed.property("count")) if feed is not None else 0


def ready_bench(shown: ShownApp, ctx: AppContext) -> Any:
    bridges = shown.bridges
    enter_project(
        SimpleNamespace(
            context=ctx,
            shell=bridges.shell,
            users=bridges.users,
            projects=bridges.projects,
        )  # type: ignore[arg-type]
    )
    bench = bridges.bench
    until(lambda: bench.active and bench.hub.control is not None, what="the bench")
    bench.addInstrument("smu1", "sim-source-meter", "SIM::1")
    until(lambda: bench.todo["code"] == "choose-channel", what="the next step")
    bench.bind("gate", "smu1:a")
    bench.bind("drain", "smu1:b")
    until(lambda: bench.instruments[0]["state"] == "connected", what="the connection")
    for name in ("gate", "drain"):
        for limit, text in LIMITS.items():
            bench.setLimit(name, limit, text)
    until(lambda: bench.ready, what="ready", timeout=60)
    return bench


def focus_card(keys: Keys, name: str) -> None:
    """Arrow over the grid from its first card to the one `name` is on: down by rows, then right."""
    offers = keys.bridges.experiments.offers
    target = next(i for i, o in enumerate(offers) if o["name"] == name)

    def index() -> Any:
        keys.shown.settle()  # the key has been handled
        return keys.prop("experimentGrid", "currentIndex")

    assert index() == 0
    keys.key(Qt.Key.Key_Down)  # a row down is as many cards as a row holds
    columns = index()
    keys.key(Qt.Key.Key_Up)
    assert columns >= 1 and index() == 0, "the cards are in rows"
    for _ in range(target // columns):
        keys.key(Qt.Key.Key_Down)
    for _ in range(target % columns):
        keys.key(Qt.Key.Key_Right)
    assert index() == target and name in keys.text("mainButton")


def test_a_real_run_by_keys_from_the_list_to_a_stop(
    start_app: Start,
    tmp_path: Path,
    worker_token: str,  # noqa: F811
) -> None:
    ctx = make_context(tmp_path)
    shown = start_app(context=ctx)
    keys = Keys(shown)
    bench = ready_bench(shown, ctx)
    pids = set(bench._life.live.pids())
    run = keys.run
    until(
        lambda: any(
            o["ref"] == REF and o["canStart"] for o in shown.bridges.experiments.offers
        ),
        what="startable",
    )

    # the list: key 2, the experiment's card, Enter
    keys.key(Qt.Key.Key_2)
    keys.wait(
        lambda: shown.bridges.shell.section == "experiments", "the Experiments section"
    )
    keys.wait(lambda: keys.focus_in("experimentGrid"), "the focus on the list")
    focus_card(keys, "Tagged")
    keys.key(Qt.Key.Key_Return)
    keys.wait(lambda: run.experiment.get("ref") == REF, "the page opens")
    keys.wait(lambda: keys.prop("experimentPage", "visible"), "the page")
    keys.wait(lambda: run.canStart, "the form checked")
    assert keys.text("stateTag") == "Ready to configure"

    # a short run (the defaults: 0 to 2 V in 0.5 V steps, five points)
    keys.ctrl(Qt.Key.Key_Return)
    keys.wait(lambda: run.state == "done" and keys.text("stateTag") == "Done", "Done")
    keys.wait(lambda: keys.points() == 5, "the plot's points")
    assert run.points == 5 and keys.text("verdict") == "Done"
    detail = keys.text("detail")
    # The line's "· " lead shows only when the detail fits beside the verdict, and
    # the longer "Exporting…" tail (automatic export still running) can push it
    # under: read the words, not the layout.
    assert (
        detail.removeprefix("· ").startswith("5 points")
        and "· outputs at zero" in detail
    )
    assert not run.busy and not run.locked
    first = run.folder

    # Start again, unchanged: once the form is checked again, Tab to the button, Enter
    keys.wait(lambda: keys.prop("startButton", "enabled"), "Start on")
    keys.tab_to("startButton")
    keys.key(Qt.Key.Key_Return)
    keys.wait(
        lambda: run.folder != first and run.state == "done", "the second run is done"
    )
    keys.wait(lambda: keys.points() == 5 and not run.busy, "its points")
    keys.wait(
        lambda: keys.text("stateTag") == "Done" and keys.prop("startButton", "enabled"),
        "Done again",
    )

    # a long one: -10 V to 10 V in 1 mV steps, typed from the first field. It must outlast
    # the keys to the Pause button on a slow machine, which the run does not wait for.
    keys.tab_to("parameterInput")
    for text in ("-10", "10", "0.001"):
        keys.type_over(text)
        keys.key(Qt.Key.Key_Tab)
    keys.wait(lambda: run.canStart, "the new values checked")
    keys.ctrl(Qt.Key.Key_Return)
    keys.wait(lambda: run.state == "running" and run.points > 0, "points")
    assert keys.prop("stopButton", "visible")

    # Space pauses and resumes: off a text field
    keys.tab_to("pauseButton")
    keys.key(Qt.Key.Key_Space)
    keys.wait(lambda: run.state == "paused", "paused")
    assert keys.text("stateTag") == "Paused"
    held = run.points
    keys.key(Qt.Key.Key_Space)
    keys.wait(lambda: run.state == "running" and run.points > held, "resumed")

    # Ctrl+. stops it
    keys.ctrl(Qt.Key.Key_Period)
    keys.wait(lambda: run.state == "aborted" and not run.busy, "Stopped")
    keys.wait(lambda: keys.text("stateTag") == "Stopped", "Stopped on the page")
    detail = keys.text("detail")
    assert (
        keys.text("verdict") == "Stopped"
        and "points" in detail
        and "· outputs at zero" in detail
    )
    assert keys.points() > 0

    pids |= set(bench._life.live.pids())
    shown.bridges.shell.leaveProject()
    until(lambda: not bench.active, what="left")
    assert gone(sorted(pids)), f"workers left: {sorted(pids)}"
    assert shown.warnings == []
