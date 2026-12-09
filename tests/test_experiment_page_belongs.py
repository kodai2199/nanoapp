"""The page of an experiment shows the run only when the run is its own: another experiment's
page is its own form, with a note naming the experiment that runs and a way to it."""

from __future__ import annotations

from nanoapp import _run_fake as run_fake
from tests.experiment_page_support import PageScreen, open_page, open_run
from tests.experiments_screen_support import Make

pytest_plugins = (
    "tests.bridges_support",
    "tests.bench_screen_support",
    "tests.experiments_screen_support",
)


def other_page(page: PageScreen) -> PageScreen:
    return open_page(page.screen, run_fake.RESISTANCE)


def test_another_experiments_page_is_its_own_form_with_a_note_to_the_run(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "running")
    screen = page.screen
    assert screen.items("otherRunLine") == []
    other = other_page(page)
    assert other.text("stateTag") == "Ready to configure"
    assert screen.items("stopButton") == [] and screen.items("pauseButton") == []
    assert screen.items("runProgress") == [] and screen.items("runLogCard") == []
    assert screen.one("runPlotCard").property("idle")
    assert screen.texts("otherRunLine") == ["Transfer curve is running"]
    # the run itself is untouched
    assert page.run.busy and page.run.state == "running"
    assert [p["feed"].count for p in page.run.plots] == [47, 47]
    screen.click(screen.one("otherRunShow"))
    screen.shown.wait_until(
        lambda: page.run.experiment.get("ref") == run_fake.REF, "the run's page"
    )
    screen.shown.settle()
    assert page.text("stateTag") == "Running"
    assert screen.items("otherRunLine") == [] and screen.one("stopButton")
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
    assert screen.items("otherRunLine") == []  # nothing runs: no note
