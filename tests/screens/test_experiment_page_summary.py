"""The grey summary beside a section's title (M8.2, part D): it shows only once the step is saved and
complete. Connections: every role has a channel the project's connections hold. Set up the run: the form
is checked with no problem. Drawn on the lock-in sweep's form."""

from __future__ import annotations

from nanoapp.bridges.base import said
from nanoapp_sdk.problem import Problem
from tests.harness.page import PageScreen
from tests.screens.test_experiment_page_roles import lockin

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.bench",
    "tests.harness.experiments",
)

CHOICES = (
    ("lockin", "lockin1:ref"),
    ("sources", "lockin1:aux1, lockin1:aux2"),
    ("meter", "lockin1:in1"),
)


def summary(page: PageScreen, section: str) -> str | None:
    """What the section's summary says, None while it is not shown."""
    line = page.handle(f"form.{section}.summaryLabel")
    return str(line.property("text")) if line.shown() else None


def test_no_summary_while_a_role_is_unchosen_and_it_comes_with_the_last_save(
    experiments_screen,
) -> None:
    screen, page = lockin(experiments_screen)
    assert summary(page, "connections") is None  # the bench suggested, nobody chose
    connections = page.run._connections
    for role, channel in CHOICES[:-1]:
        connections.choose(role, channel)
        screen.settle()
        assert summary(page, "connections") is None, role
    connections.choose(*CHOICES[-1])
    screen.shown.wait_until(
        lambda: summary(page, "connections") is not None, "the summary"
    )
    assert "lockin1" in str(summary(page, "connections"))


def test_the_summary_goes_when_a_role_is_changed_and_not_yet_saved(
    experiments_screen,
) -> None:
    screen, page = lockin(experiments_screen)
    for role, channel in CHOICES:
        page.run._connections.choose(role, channel)
    screen.shown.wait_until(lambda: summary(page, "connections"), "the summary")
    page.run.removePick("sources", 1)  # the list now differs from the saved one
    screen.shown.wait_until(lambda: summary(page, "connections") is None, "no summary")


def test_the_set_up_summary_goes_while_a_field_holds_a_refused_value(
    experiments_screen,
) -> None:
    screen, page = lockin(experiments_screen)
    screen.shown.wait_until(lambda: summary(page, "setup"), "the summary")
    page.run._set(problems={"frequency": said(Problem("out-of-range", {}))})
    screen.shown.wait_until(lambda: summary(page, "setup") is None, "no summary")
    page.run._set(problems={})
    screen.shown.wait_until(lambda: summary(page, "setup"), "the summary again")
