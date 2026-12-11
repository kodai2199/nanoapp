"""The page of an experiment shows the run only when the run is its own: another experiment's
page is its own form, and the run bar at the top names the run and is the way to it."""

from __future__ import annotations

from tools.fakes import run as run_fake
from tests.experiment_page_support import PageScreen, open_page, open_run
from tests.experiments_screen_support import Make
from tests.screens.test_run_bar import bar_shown

pytest_plugins = (
    "tests.bridges_support",
    "tests.bench_screen_support",
    "tests.experiments_screen_support",
)


def other_page(page: PageScreen) -> PageScreen:
    return open_page(page.screen, run_fake.RESISTANCE)


def test_another_experiments_page_is_its_own_form_and_the_run_bar_leads_to_the_run(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "running")
    screen = page.screen
    assert not bar_shown(screen), "the run's own page: no bar"
    other = other_page(page)
    assert other.text("stateTag") == "Ready to configure"
    assert screen.items("stopButton") == [] and screen.items("pauseButton") == []
    assert screen.items("runProgress") == [] and screen.items("runLogCard") == []
    assert screen.one("runPlotCard").property("idle")
    screen.shown.wait_until(lambda: bar_shown(screen), "the run bar on the other page")
    assert "Transfer curve" in str(screen.one("runBarTitle").property("text"))
    assert screen.one("runBarShow").property("visible")
    assert screen.one("runBarStop").property("visible")
    assert screen.items("otherRunLine") == [] and screen.items("otherRunShow") == []
    # the run itself is untouched
    assert page.run.busy and page.run.state == "running"
    assert [p["feed"].count for p in page.run.plots] == [47, 47]
    screen.shown.click(screen.one("runBarShow"))
    screen.shown.wait_until(
        lambda: page.run.experiment.get("ref") == run_fake.REF, "the run's page"
    )
    screen.shown.settle()
    assert page.text("stateTag") == "Running"
    screen.shown.wait_until(
        lambda: not bar_shown(screen), "the bar goes on the run's page"
    )
    assert screen.one("stopButton")
    assert not screen.one("runPlotCard").property("idle")
    assert [p["feed"].count for p in page.run.plots] == [47, 47]  # kept, not rebuilt


def test_the_result_of_a_run_is_not_shown_on_another_experiments_page(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "done")
    screen = page.screen
    assert screen.items("runResult")
    other = other_page(page)
    assert other.text("stateTag") == "Ready to configure"
    assert screen.items("runResult") == [] and screen.items("exportButton") == []
    assert not bar_shown(screen)  # nothing runs: no bar
