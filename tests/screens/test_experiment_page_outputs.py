"""What the page says of a run's outputs while it goes: one value for each channel, the one the
instruments say the run last set (`output`), on the run's own page and on another experiment's."""

from __future__ import annotations

from dataclasses import replace

from nanoapp_core.live.views import ReadingView

from tools.fakes import instruments as instruments_fake
from tests.harness.page import open_run
from tests.harness.experiments import Make

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.instruments",
    "tests.harness.experiments",
)


def driven(volts: float, name: str = "gate", channel: str = "smu1:a") -> object:
    """A role a run drives: the instrument's last reading (0 V) is old, the run sent `volts`."""
    return instruments_fake.role(
        name,
        channel,
        accepted=True,
        readings=(
            ReadingView("voltage", "V", 0.0, instruments_fake.READ_AT),
            ReadingView("current", "A", 1e-9, instruments_fake.READ_AT),
        ),
        output=volts,
    )


def lent(*roles: object) -> object:
    return replace(instruments_fake.view(roles=tuple(roles)), lent=True, ready=False)


def test_a_paused_run_says_where_the_run_left_its_outputs_not_the_last_old_reading(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "paused", instruments="accepted")
    screen = page.screen
    view = lent(driven(2.792), driven(0.1, "drain", "smu1:b"))
    screen.show(view, lambda: "2.792" in page.says("header.pausedLine"))
    assert (
        page.says("header.pausedLine") == "Paused · gate at 2.792 V, drain at 0.100 V"
    )
    assert screen.readings()[0] == "gate 2.792 V · 1.00 nA"


def test_the_instruments_say_each_channel_reads_what_the_run_sent_while_it_has_the_instruments() -> (
    None
):
    from nanoapp.bridges.instruments.convert import convert

    shown = convert(lent(driven(0.5), driven(0.1, "drain", "smu1:b")), {})["readings"]
    assert [r["value"] for r in shown["smu1:a"] if r["set"]] == ["0.500"]
    assert [r["value"] for r in shown["smu1:b"] if r["set"]] == ["0.100"]
    idle = convert(replace(lent(driven(0.5)), lent=False), {})["readings"]
    assert [r["value"] for r in idle["smu1:a"] if r["set"]] == ["0.000"]
