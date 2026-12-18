"""The Live card on a real run (M8.2, C16): real core, real worker, simulated instruments, the
fet-sweeps plugin. A run's start scrolls the page by the least that shows the Live card, nothing
scrolls it when the run ends, and the plot's card takes the window's share for every kind of plot."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from PySide6.QtCore import Qt
from PySide6.QtQml import QQmlEngine, QQmlExpression

from tests.bridges_support import enter_project, until, worker_token  # noqa: F401
from tests.bridges.test_bridges_run_real import LIMITS
from tests.conftest import ShownApp
from tests.harness.keys import Keys
from tests.screens.test_experiment_page_layout import scene_rect
from tests.screens.test_experiment_page_real import focus_card, make_context

pytest_plugins = ("tests.bridges_support",)

Start = Callable[..., ShownApp]
TRANSFER = "fet-sweeps:fet_sweeps:transfer_curve"
MAP = "fet-sweeps:fet_sweeps:gate_drain_map"
SPACE3 = 12
PLOT_SHARE = 0.7  # Theme.plotShare
END = ("done", "stopped", "failed")


def open_experiment(
    start_app: Start,
    tmp_path: Path,
    ref: str,
    name: str,
    size: tuple[int, int],
    files: dict[str, Path] | None = None,
    **values: str,
) -> Keys:
    ctx = make_context(tmp_path)
    shown = start_app(context=ctx)
    bridges = shown.bridges
    enter_project(
        SimpleNamespace(
            context=ctx,
            shell=bridges.shell,
            users=bridges.users,
            projects=bridges.projects,
        )
    )  # type: ignore[arg-type]
    instruments = bridges.instruments
    until(
        lambda: instruments.active and instruments.hub.control is not None,
        what="the instruments",
    )
    instruments.addInstrument("smu1", "sim-source-meter", "SIM::1")
    until(lambda: instruments.todo["code"] == "connect", what="the next step")
    instruments.setChannelLabel("smu1", "a", "gate")
    instruments.setChannelLabel("smu1", "b", "drain")
    until(
        lambda: any(o["ref"] == ref for o in bridges.experiments.offers),
        what="the experiment",
    )
    connections = bridges.experimentconnections
    connections.open(ref)
    until(
        lambda: instruments.instruments[0]["state"] == "connected",
        what="the connection",
    )
    for channel in ("a", "b"):
        for limit, text in LIMITS.items():
            instruments.setChannelLimit("smu1", channel, limit, text)
    connections.close()
    until(lambda: instruments.ready, what="ready", timeout=60)
    shown.window.resize(*size)
    keys = Keys(shown)
    keys.key(Qt.Key.Key_2)
    keys.wait(lambda: bridges.shell.section == "experiments", "the Experiments section")
    keys.wait(lambda: keys.focus_in("shell.experiments.grid"), "the focus on list")
    focus_card(keys, name)
    keys.key(Qt.Key.Key_Return)
    keys.wait(lambda: keys.run.experiment.get("ref") == ref, "the page opens")
    keys.wait(lambda: keys.page_shown(), "the page")
    for field, path in (files or {}).items():
        keys.run.chooseFile(field, str(path))
        keys.wait(lambda: bool(keys.run.files.get(field)), "the file")
    for field, value in values.items():
        keys.run.setValue(field, value)
    keys.wait(lambda: keys.run.canStart, "the form checked")
    if files:  # a file field takes the page's focus: press the button
        keys.shown.click(keys.visible("form.confirmButton").item())
        keys.wait(lambda: not keys.present("form.confirmButton"), "confirmed")
    else:
        keys.confirm_connections()
    keys.wait(lambda: keys.reading("form.startButton", "enabled"), "Start allowed")
    return keys


def draw(keys: Keys) -> None:
    for _ in range(3):
        keys.shown.window.grabWindow()
        keys.shown.settle()


def rect(keys: Keys, path: str) -> Any:
    return scene_rect(keys.visible(path).item())


def open_page(
    start_app: Start, tmp_path: Path, which: str, size: tuple[int, int], settle: str
) -> Keys:
    if which == "transfer":
        return open_experiment(
            start_app, tmp_path, TRANSFER, "Transfer curve", size,
            vg_start="-5", vg_stop="5", step="0.1", settle=settle,
        )  # fmt: skip
    return open_experiment(
        start_app, tmp_path, MAP, "Gate–drain map", size,
        vg_start="0", vg_stop="4", vg_step="1", vds_start="0", vds_stop="1",
        vds_step="0.1", settle=settle, line_settle="0.1",
    )  # fmt: skip


def start(keys: Keys, which: str, mouse: bool = False) -> None:
    if mouse:
        keys.shown.click(keys.visible("form.startButton").item())
    else:
        keys.ctrl(Qt.Key.Key_Return)
    if which == "map":  # the map's preview asks first
        keys.wait(lambda: keys.run.confirmReady, "the preview")
        keys.wait(
            lambda: bool(keys.shown.find("beforeRunDialog").property("opened")),
            "the preview open",
        )
        keys.shown.settle()
        keys.ctrl(Qt.Key.Key_Return)
    keys.wait(lambda: keys.run.view["state"] in ("starting", "running"), "the run")


def leave(keys: Keys) -> None:
    keys.wait(lambda: not keys.run.view["busy"], "the run over")
    keys.shown.bridges.shell.leaveProject()
    until(lambda: not keys.bridges.instruments.active, what="left")


def contentY(keys: Keys) -> float:
    return float(keys.visible("body").item().property("contentY"))


def check_the_plot(keys: Keys, size: tuple[int, int]) -> None:
    """The plot's card takes the window's share (less what keeps the Live card in the view), the
    readings sit right under it; the page is at the least scroll that shows the Live card."""
    plot, readings = rect(keys, "side.plotCard"), rect(keys, "side.readingsLine")
    card, shown, log = (
        rect(keys, "side.liveCard"),
        rect(keys, "body"),
        rect(keys, "side.logCard"),
    )
    cap = float(keys.visible("side").item().property("plotCardHeight"))
    assert cap <= PLOT_SHARE * size[1] + 1
    assert plot.height() == pytest.approx(cap, abs=1.5), (plot.height(), cap)
    assert plot.height() >= 0.6 * size[1] - 80  # not the old, short plot
    assert 0 <= readings.top() - plot.bottom() <= 16, (readings.top(), plot.bottom())
    assert (
        card.top() >= shown.top() - 1 and card.bottom() + SPACE3 <= shown.bottom() + 1.5
    )
    if contentY(keys) > 1:  # scrolled: by no more than the card's bottom needs
        assert card.bottom() + SPACE3 == pytest.approx(shown.bottom(), abs=2)
        assert log.top() >= shown.bottom() - 1


@pytest.mark.parametrize(
    ("which", "size", "where"),
    [
        ("transfer", (1920, 1080), "top"),
        ("transfer", (2560, 1440), "bottom"),
        ("map", (1920, 1080), "bottom"),
        ("map", (2560, 1440), "top"),
    ],
)
def test_the_plot_takes_its_share_from_the_first_point_and_a_stop_moves_nothing(
    start_app: Start,
    tmp_path: Path,
    worker_token: str,  # noqa: F811
    which: str,
    size: tuple[int, int],
    where: str,
) -> None:
    keys = open_page(
        start_app, tmp_path, which, size, settle="1.5" if which == "map" else "0.2"
    )
    start(keys, which)
    keys.wait(lambda: keys.run.view["state"] == "running", "running")
    draw(keys)
    if keys.run.view["points"] == 0:  # before the first point
        check_the_plot(keys, size)
    keys.wait(lambda: keys.run.view["points"] >= 2, "points")
    draw(keys)
    check_the_plot(keys, size)
    body = keys.visible("body").item()
    body.setProperty(
        "contentY",
        0
        if where == "top"
        else body.property("contentHeight")
        - body.height()
        - 100,  # not the very foot: the page may not end sooner
    )
    draw(keys)
    before = rect(keys, "side.liveCard").top()
    keys.ctrl(Qt.Key.Key_Period)
    keys.wait(
        lambda: keys.run.view["state"] == "stopped" and not keys.run.view["busy"],
        "Stopped",
    )
    draw(keys)
    after = rect(keys, "side.liveCard").top()
    assert after == pytest.approx(before, abs=1), (where, before, after)
    leave(keys)


@pytest.mark.parametrize("which", ["transfer", "map"])
@pytest.mark.parametrize(("scrolled", "mouse"), [(False, False), (True, True)])
def test_a_run_that_ends_by_itself_moves_nothing_and_neither_does_the_focus(
    start_app: Start,
    tmp_path: Path,
    worker_token: str,  # noqa: F811
    which: str,
    scrolled: bool,
    mouse: bool,
) -> None:
    keys = open_page(start_app, tmp_path, which, (1920, 1080), settle="0.05")
    if scrolled:  # the person was at the foot of the form
        body = keys.visible("body").item()
        body.setProperty("contentY", body.property("contentHeight") - body.height())
        draw(keys)
    seen: list[float] = []
    least: list[float] = []

    def watch() -> None:
        if keys.run.view["state"] == "running" and keys.run.view["points"] > 2:
            shown = rect(keys, "body")
            least[:] = [
                rect(keys, "side.liveCard").bottom() + SPACE3,
                shown.bottom(),
                contentY(keys),
            ]
            seen[:] = [
                rect(keys, "side.liveCard").top(),
            ]

    keys.run.viewChanged.connect(watch)
    start(keys, which, mouse)
    keys.wait(lambda: keys.run.view["state"] in END, "the end")
    draw(keys)
    assert seen
    assert least[0] == pytest.approx(least[1], abs=2) or (
        least[2] < 1 and least[0] < least[1]
    )  # the least scroll
    assert [
        rect(keys, "side.liveCard").top(),
    ] == pytest.approx(seen, abs=1)
    after_end = (
        rect(keys, "side.liveCard").top(),
        contentY(keys),
    )
    assert keys.run.view["state"] == "done"
    # the window asks the page for focus again when a list changed (the saved record): no scroll
    page = keys.visible("").item()
    page.setProperty(
        "focusPending", False
    )  # the focus had not been on Pause or Stop (a mouse start)
    QQmlExpression(QQmlEngine.contextForObject(page), page, "focusMain()").evaluate()
    draw(keys)
    again = (
        rect(keys, "side.liveCard").top(),
        contentY(keys),
    )
    assert again == pytest.approx(after_end, abs=1)
    leave(keys)
