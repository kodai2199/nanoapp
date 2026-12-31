"""The run bar (M6 words, step 4e, Q9): while a run goes, or a queue is on, a slim bar at the top of every
screen but the run's own page says what runs and offers Show and Stop. The fake control (`tools.fakes.run`)
shows the run and records the calls; real keys and real mouse events, nothing waits fixed time."""

from __future__ import annotations

from dataclasses import replace

from nanoapp_sdk.problem import Problem
from PySide6.QtCore import Qt


from tests.harness.experiments import ExperimentsScreen, Make
from tools.fakes import run as run_fake
from tests.harness.page import go, open_page, open_run
from tests.screens.test_leaving_screen import ends

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.instruments",
    "tests.harness.experiments",
)

BAR = "runBar"


def bar_shown(screen: ExperimentsScreen) -> bool:
    return bool(screen.find(BAR).property("visible"))


def running(make: Make) -> ExperimentsScreen:
    """The run's own page, the run going."""
    return open_run(make, "running").screen


def elsewhere(screen: ExperimentsScreen) -> ExperimentsScreen:
    """On the Instruments section: not the run's page."""
    screen.shown.bridges.shell.setSection("instruments")
    screen.shown.wait_until(lambda: bar_shown(screen), "the bar")
    laid_out(screen)
    return screen


def laid_out(screen: ExperimentsScreen) -> None:
    """Polish the layouts (a frame is drawn), then deliver what they queued."""
    screen.shown.window.grabWindow()
    screen.shown.settle()


def calls(screen: ExperimentsScreen) -> list[str]:
    return [call[0] for call in screen.seams.controls[-1].calls]


def text(screen: ExperimentsScreen, name: str) -> str:
    return str(screen.one(name).property("text"))


def test_the_bar_hides_on_the_runs_page_only_not_on_another_experiments(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "running")
    screen = page.screen
    assert not bar_shown(screen), "the run's own page"
    open_page(screen, run_fake.RESISTANCE)
    screen.shown.wait_until(lambda: bar_shown(screen), "another experiment's page")
    shell = screen.shown.bridges.shell
    for section in ("instruments", "runs"):
        shell.setSection(section)
        screen.shown.wait_until(lambda: bar_shown(screen), f"the bar on {section}")
    shell.setSection("experiments")
    screen.shown.wait_until(lambda: bar_shown(screen), "the other page again")
    screen.shown.click(screen.one("runBarShow"))
    screen.shown.wait_until(lambda: not bar_shown(screen), "the run's page")


def test_the_bar_names_the_run_its_points_and_its_time(
    experiments_screen: Make,
) -> None:
    screen = elsewhere(running(experiments_screen))
    assert "Transfer curve" in text(screen, "runBarTitle")
    progress = text(screen, "runBarProgress")
    run = screen.shown.bridges.run
    assert (
        f"{run.view['done']} of {run.view['total']} points" in progress
        or str(run.view["points"]) in progress
    )
    assert ":" in progress, "the time"


def test_the_bar_goes_when_the_run_ends_and_the_focus_is_not_lost(
    experiments_screen: Make,
) -> None:
    screen = elsewhere(running(experiments_screen))
    screen.focus_on(screen.one("runBarStop").item())
    ends(screen)
    screen.shown.wait_until(lambda: not bar_shown(screen), "the bar goes")
    screen.shown.wait_until(lambda: screen.focus_name() != "", "the focus has a place")
    assert screen.shown.focus_item().isVisible()


def test_show_opens_the_runs_page_by_mouse_and_by_keys(
    experiments_screen: Make,
) -> None:
    screen = elsewhere(running(experiments_screen))
    shell = screen.shown.bridges.shell
    for how in ("mouse", "enter", "space"):
        shell.setSection("instruments")
        screen.shown.wait_until(lambda: bar_shown(screen), "the bar")
        screen.shown.settle()
        if how == "mouse":
            screen.shown.click(screen.one("runBarShow"))
        else:
            screen.focus_on(screen.one("runBarShow").item())
            screen.key(Qt.Key.Key_Return if how == "enter" else Qt.Key.Key_Space)
        screen.shown.wait_until(lambda: shell.section == "experiments", how)
        screen.shown.wait_until(lambda: not bar_shown(screen), f"{how}: the page shows")


def test_stop_stops_the_run_by_mouse_by_enter_and_by_ctrl_period(
    experiments_screen: Make,
) -> None:
    screen = elsewhere(running(experiments_screen))
    screen.shown.click(screen.one("runBarStop"))
    screen.shown.wait_until(lambda: calls(screen).count("stop") == 1, "mouse")
    screen.focus_on(screen.one("runBarStop").item())
    screen.key(Qt.Key.Key_Return)
    screen.shown.wait_until(lambda: calls(screen).count("stop") == 2, "enter")
    done = 2
    screen.focus_on(screen.find("sidebar").item())
    screen.ctrl(Qt.Key.Key_Period)
    screen.shown.wait_until(lambda: calls(screen).count("stop") == done + 1, "Ctrl+.")


def test_a_queue_that_is_on_keeps_the_bar_between_two_runs(
    experiments_screen: Make,
) -> None:
    screen = experiments_screen(state="queue-idle")
    screen.seams.replay()
    held = screen.seams.queues[-1]
    held.scene = replace(
        held.scene, queue=replace(held.scene.queue, on=True, position=1, total=3)
    )
    held.on_change()
    queue = screen.shown.bridges.queue
    screen.shown.wait_until(lambda: queue.on, "the queue is on")
    assert not screen.shown.bridges.run.view["busy"], "between two runs"
    screen.shown.bridges.shell.setSection("instruments")
    screen.shown.wait_until(lambda: bar_shown(screen), "the bar")
    laid_out(screen)
    assert f"{queue.position} of {queue.total}" in text(screen, "runBarTitle")
    assert not screen.find("runBarProgress").property("visible")
    screen.shown.click(screen.one("runBarStop"))
    screen.shown.wait_until(lambda: "stop" in calls(screen), "Stop")


def test_tab_goes_round_the_window_with_the_bar_and_without_it(
    experiments_screen: Make,
) -> None:
    screen = elsewhere(running(experiments_screen))
    screen.focus_on(screen.one("runBarStop").item())
    screen.key(Qt.Key.Key_Tab)
    top = screen.focus_name()
    assert top not in ("", "runBarStop", "runBarShow")
    screen.key(Qt.Key.Key_Backtab)
    assert screen.focus_name() == "runBarStop"
    screen.focus_on(screen.one("runBarShow").item())
    screen.key(Qt.Key.Key_Backtab)
    assert screen.focus_name() == "schemeSwitch"
    screen.key(Qt.Key.Key_Tab)
    assert screen.focus_name() == "runBarShow"
    ends(screen)
    screen.shown.wait_until(lambda: not bar_shown(screen), "the bar goes")
    screen.focus_on(screen.find(top).item())
    screen.key(Qt.Key.Key_Backtab)
    assert screen.focus_name() not in ("", top, "runBarStop"), "stuck at the top"


def test_the_bar_is_on_the_experiments_page_too_while_the_queue_waits_for_a_temperature(
    experiments_screen: Make,
) -> None:
    """No run goes yet, so the page has no Stop of its own: the heater would walk on."""
    screen = open_run(experiments_screen, "queue-idle").screen
    held = screen.seams.queues[-1]
    wait = Problem("settling", {"target": 80, "temperature": {"en": "79", "it": "79"}})
    for settling, shown in ((wait, True), (None, False), (wait, True)):
        queue = replace(held.scene.queue, on=True, settling=settling)
        held.scene = replace(held.scene, queue=queue)
        held.on_change()
        screen.shown.wait_until(lambda: bar_shown(screen) is shown, "the bar")
    laid_out(screen)
    screen.shown.key(Qt.Key.Key_Period, Qt.KeyboardModifier.ControlModifier)
    screen.shown.wait_until(lambda: "stop" in calls(screen), "Ctrl+.")


def test_space_on_the_bars_stop_pauses_and_resumes_and_never_stops(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "running")
    screen = elsewhere(page.screen)
    screen.focus_on(screen.one("runBarStop").item())
    screen.shown.key(Qt.Key.Key_Space)
    screen.shown.settle()
    assert calls(screen).count("pause") == 1 and "stop" not in calls(screen)
    go(page, "paused")
    screen.shown.wait_until(
        lambda: screen.shown.bridges.run.view["state"] == "paused", "p"
    )
    screen.shown.key(Qt.Key.Key_Space)
    screen.shown.settle()
    assert calls(screen).count("resume") == 1 and "stop" not in calls(screen)
