"""A run ends: the core keeps control a moment (the ending listeners make the bench safe), then
lets it go. The other experiments' offers say "a run is going" until then, and must be read again
once it has let go, not at the next bench signal."""

from __future__ import annotations

import threading
from dataclasses import replace

from tools.fakes import run as run_fake

from tests.bridges_support import until
from tests.harness.page import open_run, PageScreen, ready_other
from tests.harness.experiments import ExperimentsScreen, Make
from tests.screens.test_experiment_page_belongs import other_page
from nanoapp_sdk.problem import Problem

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.bench",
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
    """The core lets control go and sends its change notice (no bench signal with it)."""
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


def card_status(screen: ExperimentsScreen) -> str:
    names = screen.card_texts("nameLabel")
    return screen.status(names.index("Resistance over time"))


def test_the_other_page_and_the_list_card_clear_at_once_after_the_release(
    experiments_screen: Make,
) -> None:
    other = other_while_ending(experiments_screen)
    screen = other.screen
    until(
        lambda: (
            other.texts_at("header.startLine")
            == ["Finishing the last run: Transfer curve"]
        ),
        what="the page to say the last run is finishing",
    )
    let_go(other)
    until(
        lambda: other.texts_at("header.startLine") == [],
        timeout=10,
        what="the page line",
    )
    screen.shown.click(other.visible("header.backButton"))
    until(lambda: screen.cards() > 0, what="the list")
    until(lambda: card_status(screen) == "Ready", timeout=10, what="the card")


def test_the_line_of_a_run_being_finished_has_no_link_to_that_run(
    experiments_screen: Make,
) -> None:
    other = other_while_ending(experiments_screen)
    screen = other.screen
    until(
        lambda: (
            other.texts_at("header.startLine")
            == ["Finishing the last run: Transfer curve"]
        ),
        what="the page say last run finishing",
    )
    assert other.present("header.startAction") == []
    screen.shown.click(other.visible("header.backButton"))
    until(lambda: screen.cards() > 0, what="the list")
    names = screen.card_texts("nameLabel")
    assert screen.action(names.index("Resistance over time")) == ""


def test_the_list_follows_the_page_when_a_read_was_out_as_the_core_let_go(
    experiments_screen: Make,
) -> None:
    """A read of the offers started before the release says "a run is going" and is slow: the
    page's check, which the same release asks for, clears the list at once, and the late read
    does not bring the blocker back."""
    other = other_while_ending(experiments_screen)
    screen = other.screen
    control = screen.seams.controls[-1]
    experiments = screen.shown.bridges.experiments
    until(lambda: codes(other) == ["run-active"], what="the offers end")
    # the outputs were away from zero while the run made them safe
    away = Problem("output-not-zero", {"role": "probe", "value": 0.4})
    control.scene = replace(
        control.scene,
        offers=tuple(
            replace(o, blockers=(*o.blockers, away))
            if o.ref == run_fake.RESISTANCE
            else o
            for o in control.scene.offers
        ),
    )
    experiments.reload()
    until(
        lambda: (
            codes(other) == ["run-active"]
            and bool(
                [o for o in experiments.offers if o["ref"] == run_fake.RESISTANCE][0][
                    "blockers"
                ][1:]
            )
        ),
        what="the offers say the outputs are away",
    )
    until(lambda: not experiments.launching("reload"), what="no read out")
    entered, gate = threading.Event(), threading.Event()
    real = control.offers

    def slow() -> list:
        found = real()  # as the core stood when the read began
        entered.set()
        gate.wait(30)
        return found

    control.offers = slow
    try:
        experiments.reload()
        until(entered.is_set, what="the read out")
        let_go(other)
        until(
            lambda: other.texts_at("header.startLine") == [],
            timeout=10,
            what="the page line",
        )
        until(
            lambda: codes(other) == [""],
            timeout=10,
            what="the offers, with the read out",
        )
        screen.shown.click(other.visible("header.backButton"))
        until(lambda: screen.cards() > 0, what="the list")
        until(lambda: card_status(screen) == "Ready", timeout=10, what="the card")
    finally:
        gate.set()
    until(lambda: not experiments.launching("reload"), what="the late read over")
    screen.shown.settle()
    assert codes(other) == [""]
    assert card_status(screen) == "Ready"
