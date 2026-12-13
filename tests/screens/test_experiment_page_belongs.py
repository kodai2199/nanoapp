"""The page of an experiment shows the run only when the run is its own: another experiment's
page is its own form, and the run bar at the top names the run and is the way to it."""

from __future__ import annotations

from tools.fakes import run as run_fake
from tests.harness.page import open_page, open_run, PageScreen
from tests.harness.experiments import Make
from tests.screens.test_run_bar import bar_shown

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.bench",
    "tests.harness.experiments",
)


def running_lines(page: PageScreen) -> list[str]:
    """The lines of the page that say a run is going (the old "X is running" line, gone)."""
    paths = ("messageLine", "awakeLine", "header.stateTag", "header.startWaitLine")
    paths += ("header.startLine", "header.pausedLine", "plotCard.idleLine")
    return [t for p in paths for t in page.texts_at(p) if "is running" in t]


def other_page(page: PageScreen) -> PageScreen:
    return open_page(page.screen, run_fake.RESISTANCE)


def test_another_experiments_page_is_its_own_form_and_the_run_bar_leads_to_the_run(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "running")
    screen = page.screen
    assert not bar_shown(screen), "the run's own page: no bar"
    other = other_page(page)
    assert other.says("header.stateTag") == "Ready to configure"
    assert other.present("header.stopButton") == []
    assert other.present("header.pauseButton") == []
    assert other.present("plotCard.runProgress") == []
    assert other.present("logCard") == []
    assert other.visible("plotCard").property("idle")
    screen.shown.wait_until(lambda: bar_shown(screen), "the run bar on the other page")
    assert "Transfer curve" in other.says("shell.runBar.titleLabel")
    assert other.visible("shell.runBar.showButton")
    assert other.visible("shell.runBar.stopButton")
    # the run is named and reached from the bar alone: no line on the page says it is running
    assert not running_lines(other)
    # the run itself is untouched
    assert page.run.view["busy"] and page.run.view["state"] == "running"
    assert [p["feed"].count for p in page.run.plots] == [47, 47]
    screen.shown.click(other.visible("shell.runBar.showButton"))
    screen.shown.wait_until(
        lambda: page.run.experiment.get("ref") == run_fake.REF, "the run's page"
    )
    screen.shown.settle()
    assert page.says("header.stateTag") == "Running"
    screen.shown.wait_until(
        lambda: not bar_shown(screen), "the bar goes on the run's page"
    )
    assert page.visible("header.stopButton")
    assert not page.visible("plotCard").property("idle")
    assert [p["feed"].count for p in page.run.plots] == [47, 47]  # kept, not rebuilt


def test_the_result_of_a_run_is_not_shown_on_another_experiments_page(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "done")
    screen = page.screen
    assert page.present("plotCard.runResult")
    other = other_page(page)
    assert other.says("header.stateTag") == "Ready to configure"
    assert other.present("plotCard.runResult") == []
    assert other.present("side.exportButton") == []
    assert not bar_shown(screen)  # nothing runs: no bar
