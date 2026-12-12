"""What the page says of a run's outputs while it goes: one value for each channel, the one the
bench says the run last set (`output`), on the run's own page and on another experiment's."""

from __future__ import annotations

from dataclasses import replace

from nanoapp_core.live.views import ReadingView

from tools.fakes import bench as bench_fake
from tools.fakes import run as run_fake
from tests.harness.page import open_page, open_run
from tests.harness.experiments import ExperimentsScreen, Make

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.bench",
    "tests.harness.experiments",
)


def driven(volts: float, name: str = "gate", channel: str = "smu1:a") -> object:
    """A role a run drives: the instrument's last reading (0 V) is old, the run sent `volts`."""
    return bench_fake.role(
        name,
        channel,
        accepted=True,
        readings=(
            ReadingView("voltage", "V", 0.0, bench_fake.READ_AT),
            ReadingView("current", "A", 1e-9, bench_fake.READ_AT),
        ),
        output=volts,
    )


def lent(*roles: object) -> object:
    return replace(bench_fake.view(roles=tuple(roles)), lent=True, ready=False)


def role_readings(screen: ExperimentsScreen) -> list[str]:
    """The values of the readings the Bench role cards show."""
    cards = screen.handle("shell.bench.roles.roleCards").all()
    found = [r for c in cards if c.exists() for r in c.part("readings").all()]
    return [str(h.property("value")) for h in found if h.exists() and h.shown()]


def test_a_paused_run_says_where_the_run_left_its_outputs_not_the_last_old_reading(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "paused", bench="accepted")
    screen = page.screen
    view = lent(driven(2.792), driven(0.1, "drain", "smu1:b"))
    screen.show(view, lambda: "2.792" in page.says("header.pausedLine"))
    assert (
        page.says("header.pausedLine") == "Paused · gate at 2.792 V, drain at 0.100 V"
    )
    assert screen.readings()[0] == "set 2.792 V · measured 1.00 nA"


def test_the_instruments_card_follows_the_outputs_while_the_run_goes(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "running", bench="accepted")
    screen = page.screen
    screen.show(
        lent(driven(-9.408), driven(0.1, "drain", "smu1:b")),
        lambda: screen.readings()[0].startswith("set -9.408 V"),
    )
    assert screen.readings()[1].startswith("set 0.100 V")


def test_another_experiments_card_says_a_run_is_going_and_gives_the_same_values(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "running", bench="accepted")
    screen = page.screen
    other = open_page(screen, run_fake.RESISTANCE)
    assert other.texts_at("instrumentsCard.inRunLabel") == [], (
        "nothing runs yet on the bench"
    )
    screen.show(
        lent(driven(1.25, "probe")),
        lambda: other.texts_at("instrumentsCard.inRunLabel") == ["in a run"],
    )
    assert screen.readings()[0].startswith("set 1.250 V")


def test_the_bench_rows_say_what_the_run_sent(experiments_screen: Make) -> None:
    page = open_run(experiments_screen, "running", bench="accepted")
    screen = page.screen
    screen.show(lent(driven(0.5), driven(0.1, "drain", "smu1:b")))
    screen.shown.bridges.shell.setSection("bench")
    screen.shown.wait_until(
        lambda: "0.500" in role_readings(screen),
        "the set reading of the bench row",
    )
