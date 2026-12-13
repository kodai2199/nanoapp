"""Kept channels on the experiment page (M6.4 F8, D6, step 7c): the result line says where a run left a
channel, and the start blocker `kept` and its refusal are worded with the way out to the bench. Fake state:
`done-kept` (`tools.fakes.run`)."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

import pytest

from nanoapp_core.errors import RunRefused
from tests.bridges_support import until
from tests.harness.page import form_offer, open_page, open_run, PageScreen
from tests.harness.experiments import ExperimentsScreen, Make
from tests.screens.test_experiment_page import OTHER, under_start
from nanoapp_sdk.problem import Problem

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.bench",
    "tests.harness.experiments",
)


def detail(page: PageScreen) -> str:
    return str(page.screen.one("detail").property("text")).removeprefix("· ")


def tell_kept(page: PageScreen, kept: tuple, safe: bool | None = True) -> None:
    """The control tells the finished run again, now with `kept`."""
    control = page.screen.seams.controls[-1]
    view = replace(control.scene.view, kept=kept, safe=safe)
    control.scene = replace(control.scene, view=view)
    control.on_change()
    until(lambda: page.run.result.get("kept") == _plain(kept), what="the kept list")
    page.screen.shown.settle()


def _plain(kept: tuple) -> list[dict[str, Any]]:
    return [{"role": r, "channel": c, "value": v, "unit": u} for r, c, v, u in kept]


# --- the result line ------------------------------------------------------------------------------


def test_the_result_line_says_where_a_channel_was_left(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "done-kept")
    assert page.run.result["kept"] == [
        {"role": "gate", "channel": "smu1:a", "value": 1.2, "unit": "V"}
    ]
    text = detail(page)
    assert "gate kept on at 1.200 V" in text
    assert "outputs at zero" not in text  # a kept channel is not at zero
    assert "81 points" in text


def test_a_run_that_left_nothing_kept_says_outputs_at_zero(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "done")
    assert "outputs at zero" in detail(page) and "kept" not in detail(page)


KEPT_LINES = [
    (
        (("gate", "smu1:a", 1.2, "V"), ("drain", "smu1:b", 0.05, "V")),
        "gate kept on at 1.200 V, drain kept on at 0.050 V",
    ),
    ((("gate", "smu1:a", 0.0003, "V"),), "gate kept on at 0.000 V"),
    (
        (("sources[1]", "lockin1:aux2", 0.5, "V"),),
        "Sources 2 kept on at 0.500 V",
    ),  # a list's role: its place, as the bench says it
    ((("bias", "k1:a", 4.83e-8, "A"),), "bias kept on at 48.3 nA"),
    ((("freq", "g:out", 1500.0, "Hz"),), "freq kept on at 1.50 kHz"),
    ((("gate", "smu1:a", None, "V"),), "gate kept"),
    ((("gate", "smu1:a", -2.0, "V"),), "gate kept on at -2.000 V"),
]


@pytest.mark.parametrize(("kept", "text"), KEPT_LINES)
def test_each_kept_channel_is_worded_as_the_bench_words_a_reading(
    experiments_screen: Make, kept: tuple, text: str
) -> None:
    page = open_run(experiments_screen, "done-kept")
    tell_kept(page, kept)
    assert text in detail(page)


def test_a_run_that_is_not_safe_does_not_call_its_kept_channel_safe(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "done-kept")
    tell_kept(page, (("gate", "smu1:a", 1.2, "V"),), safe=False)
    assert "NOT safe" in detail(page)


# --- the start blocker ------------------------------------------------------------------------------


def opened(
    make: Make, blockers: tuple[Problem, ...]
) -> tuple[ExperimentsScreen, PageScreen]:
    offer = form_offer(blockers=blockers)
    screen = make((offer, OTHER), real_open=True)
    return screen, open_page(screen, offer.ref)


BLOCKERS = [
    (
        ("aux1", "lockin1:aux1", 0.5, "V"),
        "aux1 is kept on at 0.500 V: zero it on the bench first.",
    ),
    (
        ("sources[0]", "lockin1:aux1", 0.5, "V"),
        "Sources 1 is kept on at 0.500 V: zero it on the bench first.",
    ),
    (
        ("aux1", "lockin1:aux1", None, "V"),
        "aux1 is kept on: zero it on the bench first.",
    ),
]


@pytest.mark.parametrize(("detail_", "text"), BLOCKERS)
def test_the_line_under_start_names_the_kept_channel_and_offers_the_bench(
    experiments_screen: Make, detail_: tuple, text: str
) -> None:
    screen, page = opened(
        experiments_screen,
        (Problem("kept", dict(zip(("role", "channel", "value", "unit"), detail_))),),
    )
    until(lambda: page.run.blocker.get("code") == "kept", what="the blocker")
    screen.shown.settle()
    assert under_start(screen) == (text, "Go to the bench")
    assert screen.one("startButton").property("enabled") is False


def test_the_way_out_goes_to_the_bench(experiments_screen: Make) -> None:
    screen, page = opened(
        experiments_screen,
        (
            Problem(
                "kept",
                {"role": "aux1", "channel": "lockin1:aux1", "value": 0.5, "unit": "V"},
            ),
        ),
    )
    until(lambda: page.run.blocker.get("code") == "kept", what="the blocker")
    screen.shown.settle()
    screen.click(screen.one("startAction"))
    until(
        lambda: screen.shown.bridges.shell.section == "bench", what="the bench section"
    )


def test_a_start_the_core_refuses_for_a_kept_channel_says_so(
    experiments_screen: Make,
) -> None:
    screen, page = opened(experiments_screen, ())
    until(lambda: page.run.canStart, what="Start enabled")
    control = screen.seams.controls[-1]

    def refuse(request: Any) -> str:
        raise RunRefused(
            "kept",
            (
                Problem(
                    "kept",
                    {
                        "role": "aux1",
                        "channel": "lockin1:aux1",
                        "value": 0.5,
                        "unit": "V",
                    },
                ),
            ),
        )

    control.start = refuse
    screen.click(screen.one("startButton"))
    screen.shown.wait_until(
        lambda: screen.items("experimentMessage") != [], "the message"
    )
    assert (
        page.text("experimentMessage")
        == "Could not start: aux1 is kept on at 0.500 V: zero it on the bench first."
    )
