"""The run bar (M6 words, step 4e, Q9): while a run goes, or a queue is on, a slim bar at the top of every
screen but the run's own page says what runs and offers Show and Stop. The fake control (`tools.fakes.run`)
shows the run and records the calls; real keys and real mouse events, nothing waits fixed time."""

from __future__ import annotations

from dataclasses import replace

from PySide6.QtCore import Qt

import pytest

from tests.harness.experiments import ExperimentsScreen, Make
from tools.fakes import run as run_fake
from tests.harness.page import go, open_page, open_run
from tests.screens.test_leaving_screen import ends
from tests.screens.test_screens import box
from tests.bridges_support import act

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.bench",
    "tests.harness.experiments",
)

BAR = "runBar"


def bar_shown(screen: ExperimentsScreen) -> bool:
    return bool(screen.find(BAR).property("visible"))


def running(make: Make) -> ExperimentsScreen:
    """The run's own page, the run going."""
    return open_run(make, "running").screen


def elsewhere(screen: ExperimentsScreen) -> ExperimentsScreen:
    """On the Bench section: not the run's page."""
    screen.shown.bridges.shell.setSection("bench")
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


def test_no_bar_on_the_runs_own_page_and_a_bar_everywhere_else(
    experiments_screen: Make,
) -> None:
    screen = running(experiments_screen)
    assert not bar_shown(screen), "the run's page tells it itself"
    for section in ("bench", "runs"):
        screen.shown.bridges.shell.setSection(section)
        screen.shown.wait_until(lambda: bar_shown(screen), f"the bar on {section}")
    screen.shown.bridges.shell.setSection("experiments")
    screen.shown.wait_until(lambda: not bar_shown(screen), "the page again")


def test_the_bar_hides_on_the_runs_page_only_not_on_another_experiments(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "running")
    screen = page.screen
    assert not bar_shown(screen), "the run's own page"
    open_page(screen, run_fake.RESISTANCE)
    screen.shown.wait_until(lambda: bar_shown(screen), "another experiment's page")
    shell = screen.shown.bridges.shell
    for section in ("bench", "runs"):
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
        f"{run.doneCount} of {run.total} points" in progress
        or str(run.points) in progress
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


def test_the_screen_below_moves_down_by_the_bar_at_every_width(
    experiments_screen: Make,
) -> None:
    screen = running(experiments_screen)
    window = screen.shown.window
    for width in (960, 1120, 1400):
        window.resize(width, 720)
        screen.shown.wait_until(lambda: window.width() == width, f"{width} wide")
        screen.shown.bridges.shell.setSection("experiments")
        screen.shown.wait_until(lambda: not bar_shown(screen), "on the page")
        laid_out(screen)
        free = {n: box(screen.find(n).item()) for n in ("sidebar", "statusLine")}
        screen.shown.bridges.shell.setSection("bench")
        screen.shown.wait_until(lambda: bar_shown(screen), "the bar")
        laid_out(screen)
        bar = box(screen.find(BAR).item())
        assert bar[0] == 0 and bar[1] == 0 and bar[2] == width, "on top, full width"
        side = box(screen.find("sidebar").item())
        assert side[1] == bar[1] + bar[3], f"{width}: the side bar starts under the bar"
        assert side[1] + side[3] == free["sidebar"][1] + free["sidebar"][3], (
            "same bottom"
        )
        assert box(screen.find("statusLine").item()) == free["statusLine"]
        content = screen.find("benchScreen").item()
        assert box(content)[1] >= bar[3], f"{width}: nothing under the bar"


@pytest.mark.parametrize("code", ["en", "it"])
@pytest.mark.parametrize("width", [960, 1120, 1400])
def test_the_progress_and_the_buttons_are_never_cut(
    experiments_screen: Make, code: str, width: int
) -> None:
    screen = running(experiments_screen)
    act(screen.shown.bridges.language, "setLanguage", code=code)
    window = screen.shown.window
    window.resize(width, 720)
    screen.shown.wait_until(lambda: window.width() == width, f"{width} wide")
    elsewhere(screen)
    for name in ("runBarProgress", "runBarShow", "runBarStop"):
        item = screen.one(name).item()
        assert item.property("truncated") is not True, f"{code} {width}: {name} cut"
        assert item.width() >= item.property("implicitWidth") - 1, (
            f"{code} {width}: {name}"
        )
    title = screen.one("runBarTitle").item()
    assert title.width() > 0


def test_show_opens_the_runs_page_by_mouse_and_by_keys(
    experiments_screen: Make,
) -> None:
    screen = elsewhere(running(experiments_screen))
    shell = screen.shown.bridges.shell
    for how in ("mouse", "enter", "space"):
        shell.setSection("bench")
        screen.shown.wait_until(lambda: bar_shown(screen), "the bar")
        screen.shown.settle()
        if how == "mouse":
            screen.shown.click(screen.one("runBarShow"))
        else:
            screen.focus_on(screen.one("runBarShow").item())
            screen.key(Qt.Key.Key_Return if how == "enter" else Qt.Key.Key_Space)
        screen.shown.wait_until(lambda: shell.section == "experiments", how)
        screen.shown.wait_until(lambda: not bar_shown(screen), f"{how}: the page shows")


def test_show_opens_the_page_when_it_was_closed_to_the_list(
    experiments_screen: Make,
) -> None:
    screen = running(experiments_screen)
    screen.key(Qt.Key.Key_Escape)
    screen.shown.wait_until(lambda: bar_shown(screen), "the list: the bar")
    screen.shown.click(screen.one("runBarShow"))
    screen.shown.wait_until(lambda: not bar_shown(screen), "the page")
    assert screen.shown.window.property("showsExperimentPage")


def test_stop_stops_the_run_by_mouse_by_keys_and_by_ctrl_period(
    experiments_screen: Make,
) -> None:
    screen = elsewhere(running(experiments_screen))
    screen.shown.click(screen.one("runBarStop"))
    screen.shown.wait_until(lambda: calls(screen).count("stop") == 1, "mouse")
    for key, how in ((Qt.Key.Key_Return, "enter"), (Qt.Key.Key_Space, "space")):
        screen.focus_on(screen.one("runBarStop").item())
        screen.key(key)
        before = calls(screen).count("stop")
        screen.shown.wait_until(lambda: calls(screen).count("stop") >= before, how)
    done = calls(screen).count("stop")
    assert done >= 3
    screen.focus_on(screen.find("sidebar").item())
    screen.ctrl(Qt.Key.Key_Period)
    screen.shown.wait_until(lambda: calls(screen).count("stop") == done + 1, "Ctrl+.")


def test_the_bar_works_on_another_experiments_page_by_keys(
    experiments_screen: Make,
) -> None:
    screen = running(experiments_screen)
    open_page(screen, run_fake.RESISTANCE)
    screen.shown.wait_until(lambda: bar_shown(screen), "the bar")
    laid_out(screen)
    screen.focus_on(screen.one("schemeSwitch").item())
    screen.shown.tab()
    assert screen.focus_name() == "runBarShow"
    screen.shown.tab()
    assert screen.focus_name() == "runBarStop"
    screen.focus_on(screen.find("sidebar").item())
    screen.ctrl(Qt.Key.Key_Period)
    screen.shown.wait_until(lambda: calls(screen).count("stop") == 1, "Ctrl+.")


def test_the_bar_comes_first_in_the_tab_order(experiments_screen: Make) -> None:
    screen = elsewhere(running(experiments_screen))
    screen.focus_on(screen.one("schemeSwitch").item())
    screen.shown.tab()
    assert screen.focus_name() == "runBarShow"
    screen.shown.tab()
    assert screen.focus_name() == "runBarStop"
    screen.shown.tab()
    assert screen.focus_name() in ("userProjectCard", "newUserPlus", "backRow")
    first = screen.focus_name()
    screen.shown.key(Qt.Key.Key_Backtab)
    assert screen.focus_name() == "runBarStop", f"Shift+Tab from {first}"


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
    assert not screen.shown.bridges.run.busy, "between two runs"
    screen.shown.bridges.shell.setSection("bench")
    screen.shown.wait_until(lambda: bar_shown(screen), "the bar")
    laid_out(screen)
    assert f"{queue.position} of {queue.total}" in text(screen, "runBarTitle")
    assert not screen.find("runBarProgress").property("visible")
    screen.shown.click(screen.one("runBarStop"))
    screen.shown.wait_until(lambda: "stop" in calls(screen), "Stop")


@pytest.mark.parametrize(
    ("code", "running_word", "paused_word"),
    [("en", "Running", "Paused"), ("it", "In corso", "In pausa")],
)
def test_the_bar_says_paused_while_the_run_is_paused(
    experiments_screen: Make, code: str, running_word: str, paused_word: str
) -> None:
    page = open_run(experiments_screen, "running")
    screen = page.screen
    act(screen.shown.bridges.language, "setLanguage", code=code)
    elsewhere(screen)
    assert text(screen, "runBarTitle").startswith(running_word)
    go(page, "paused")
    screen.shown.wait_until(
        lambda: text(screen, "runBarTitle").startswith(paused_word), "paused"
    )
    assert "S12" in text(screen, "runBarTitle"), "the run's name stays"
    go(page, "running")
    screen.shown.wait_until(
        lambda: text(screen, "runBarTitle").startswith(running_word), "resumed"
    )
