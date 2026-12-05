"""Held channels on the experiment page (M6.4 F8, D6, step 7c): the result line says where a run left a
channel, and the start blocker `held` and its refusal are worded with the way out to the bench. Fake state:
`done-held` (`_run_fake`)."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

import pytest

from nanoapp_core.experiments import Blocker
from nanoapp_core.runcontrol import RunRefused
from tests.bridges_support import until
from tests.experiment_page_support import PageScreen, form_offer, open_page, open_run
from tests.experiments_screen_support import ExperimentsScreen, Make
from tests.test_experiment_page import OTHER, under_start

pytest_plugins = (
    "tests.bridges_support",
    "tests.bench_screen_support",
    "tests.experiments_screen_support",
)


def detail(page: PageScreen) -> str:
    return str(page.screen.one("detail").property("text")).removeprefix("· ")


def hold(page: PageScreen, held: tuple, safe: bool | None = True) -> None:
    """The control tells the finished run again, now with `held`."""
    control = page.screen.seams.controls[-1]
    view = replace(control.scene.view, held=held, safe=safe)
    control.scene = replace(control.scene, view=view)
    control.on_change()
    until(lambda: page.run.result.get("held") == _plain(held), what="the held list")
    page.screen.shown.settle()


def _plain(held: tuple) -> list[dict[str, Any]]:
    return [{"role": r, "channel": c, "value": v, "unit": u} for r, c, v, u in held]


# --- the result line ------------------------------------------------------------------------------


def test_the_result_line_says_where_a_channel_was_left(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "done-held")
    assert page.run.result["held"] == [
        {"role": "gate", "channel": "smu1:a", "value": 1.2, "unit": "V"}
    ]
    text = detail(page)
    assert "gate held at 1.200 V" in text
    assert "outputs at zero" not in text  # a held channel is not at zero
    assert "81 points" in text


def test_a_run_that_left_nothing_held_says_outputs_at_zero(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "done")
    assert "outputs at zero" in detail(page) and "held" not in detail(page)


HELD_LINES = [
    (
        (("gate", "smu1:a", 1.2, "V"), ("drain", "smu1:b", 0.05, "V")),
        "gate held at 1.200 V, drain held at 0.050 V",
    ),
    ((("gate", "smu1:a", 0.0003, "V"),), "gate held at 0.000 V"),
    (
        (("sources[1]", "lockin1:aux2", 0.5, "V"),),
        "Sources 2 held at 0.500 V",
    ),  # a list's role: its place, as the bench says it
    ((("bias", "k1:a", 4.83e-8, "A"),), "bias held at 48.3 nA"),
    ((("freq", "g:out", 1500.0, "Hz"),), "freq held at 1.50 kHz"),
    ((("gate", "smu1:a", None, "V"),), "gate held"),
    ((("gate", "smu1:a", -2.0, "V"),), "gate held at -2.000 V"),
]


@pytest.mark.parametrize(("held", "text"), HELD_LINES)
def test_each_held_channel_is_worded_as_the_bench_words_a_reading(
    experiments_screen: Make, held: tuple, text: str
) -> None:
    page = open_run(experiments_screen, "done-held")
    hold(page, held)
    assert text in detail(page)


def test_a_run_that_is_not_safe_does_not_call_its_held_channel_safe(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "done-held")
    hold(page, (("gate", "smu1:a", 1.2, "V"),), safe=False)
    assert "NOT safe" in detail(page)


# --- the start blocker ------------------------------------------------------------------------------


def opened(
    make: Make, blockers: tuple[Blocker, ...]
) -> tuple[ExperimentsScreen, PageScreen]:
    offer = form_offer(blockers=blockers)
    screen = make((offer, OTHER), real_open=True)
    return screen, open_page(screen, offer.ref)


BLOCKERS = [
    (("aux1", "lockin1:aux1", 0.5, "V"), "aux1 held at 0.500 V: zero it on the bench"),
    (
        ("sources[0]", "lockin1:aux1", 0.5, "V"),
        "Sources 1 held at 0.500 V: zero it on the bench",
    ),
    (("aux1", "lockin1:aux1", None, "V"), "aux1 is held: zero it on the bench"),
]


@pytest.mark.parametrize(("detail_", "text"), BLOCKERS)
def test_the_line_under_start_names_the_held_channel_and_offers_the_bench(
    experiments_screen: Make, detail_: tuple, text: str
) -> None:
    screen, page = opened(experiments_screen, (Blocker("held", detail_),))
    until(lambda: page.run.blocker.get("code") == "held", what="the blocker")
    screen.shown.settle()
    assert under_start(screen) == (text, "Go to the bench")
    assert screen.one("startButton").property("enabled") is False


def test_the_way_out_goes_to_the_bench(experiments_screen: Make) -> None:
    screen, page = opened(
        experiments_screen, (Blocker("held", ("aux1", "lockin1:aux1", 0.5, "V")),)
    )
    until(lambda: page.run.blocker.get("code") == "held", what="the blocker")
    screen.shown.settle()
    screen.click(screen.one("startAction"))
    until(
        lambda: screen.shown.bridges.shell.section == "bench", what="the bench section"
    )


def test_a_start_the_core_refuses_for_a_held_channel_says_so(
    experiments_screen: Make,
) -> None:
    screen, page = opened(experiments_screen, ())
    until(lambda: page.run.canStart, what="Start enabled")
    control = screen.seams.controls[-1]

    def refuse(request: Any) -> str:
        raise RunRefused("held", (Blocker("held", ("aux1", "lockin1:aux1", 0.5, "V")),))

    control.start = refuse
    screen.click(screen.one("startButton"))
    screen.shown.wait_until(
        lambda: screen.items("experimentMessage") != [], "the message"
    )
    assert (
        page.text("experimentMessage")
        == "Could not start: aux1 held at 0.500 V: zero it on the bench"
    )
