"""A run ends: the core keeps control a moment (the ending listeners make the instruments safe), then
lets it go. The other experiments' offers say "a run is going" until then, and must be read again
once it has let go, not at the next instruments signal."""

from __future__ import annotations

from dataclasses import replace

from tools.fakes import run as run_fake

from tests.bridges_support import until
from tests.harness.page import open_run, PageScreen, ready_other
from tests.harness.experiments import Make
from tests.screens.test_experiment_page_belongs import other_page

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.instruments",
    "tests.harness.experiments",
)


def holding(page: PageScreen) -> None:
    """The run is over for the window and the core still holds control (offers say run-active)."""
    screen = page.screen
    control = screen.seams.controls[-1]
    before = screen.reads()
    view = run_fake.STATES["stopped"]().view
    control.scene = replace(control.scene, view=view)
    control.on_change()
    until(lambda: page.run.view["state"] == "stopped", what="the run to say stopped")
    until(lambda: screen.reads() > before, what="the offers read at the run's end")
    until(lambda: not screen.experiments.launching("reload"), what="that read over")
    screen.shown.settle()


def let_go(page: PageScreen) -> None:
    """The core lets control go and sends its change notice (no instruments signal with it)."""
    control = page.screen.seams.controls[-1]
    free = tuple(replace(o, blockers=()) for o in control.scene.offers)
    control.scene = replace(control.scene, offers=free)
    control.on_change()


def other_while_ending(make: Make) -> PageScreen:
    page = open_run(make, "running")
    ready_other(page)
    other = other_page(page)
    holding(page)
    return other


def codes(page: PageScreen) -> list[str]:
    offers = page.screen.shown.bridges.experiments.offers
    return [
        o["blocker"].get("code", "") for o in offers if o["ref"] == run_fake.RESISTANCE
    ]


def test_the_offers_are_read_again_once_the_core_lets_control_go(
    experiments_screen: Make,
) -> None:
    other = other_while_ending(experiments_screen)
    until(lambda: codes(other) == ["run-active"], what="the offers at the end")
    let_go(other)
    until(
        lambda: codes(other) == [""],
        timeout=10,
        what="the offers read again after the release",
    )
