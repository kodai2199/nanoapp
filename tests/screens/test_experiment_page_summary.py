"""The grey summary beside a section's title (M8.2, part D): it shows only on a folded section, once the
step is done (a run holds the page), never while the form is being filled in, even when every role is
chosen and saved and every field is valid. Drawn on the lock-in sweep's form."""

from __future__ import annotations

from tests.harness.page import PageScreen
from tests.screens.test_experiment_page_roles import lockin

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.instruments",
    "tests.harness.experiments",
)

CHOICES = (
    ("lockin", "lockin1:ref"),
    ("sources", "lockin1:aux1, lockin1:aux2"),
    ("meter", "lockin1:in1"),
)


def choose(page: PageScreen) -> None:
    """The choices saved, as Confirm does."""
    table = {role: channels.split(", ") for role, channels in CHOICES}
    page.run._connections.save(table)
    page.run._connections.keep(table)


def summary(page: PageScreen, section: str) -> str | None:
    """What the section's summary says, None while it is not shown."""
    line = page.handle(f"form.{section}.summaryLabel")
    return str(line.property("text")) if line.shown() else None


def test_no_summary_before_the_run_even_when_every_step_is_complete(
    experiments_screen,
) -> None:
    screen, page = lockin(experiments_screen)
    choose(page)
    page.run._set(problems={})
    screen.settle()
    # the choices are saved, so the Connections card is confirmed and folded: its row says them
    assert summary(page, "connections") is not None
    assert summary(page, "setup") is None


def test_a_folded_section_shows_its_summary(experiments_screen) -> None:
    screen, page = lockin(experiments_screen)
    choose(page)
    for section in ("connections", "setup"):
        page.handle(f"form.{section}").setProperty("folded", True)
    screen.shown.wait_until(lambda: summary(page, "setup"), "the set-up summary")
    assert "lockin1" in str(summary(page, "connections"))
    assert "true" not in str(summary(page, "setup")).lower().split()
