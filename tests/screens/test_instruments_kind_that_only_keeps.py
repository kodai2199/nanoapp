"""A channel a run left on (M6.4 review fixes): its row on the instruments says so and offers Zero, and Zero
asks the core to walk it back; with nothing kept, no row shows a reading or a Zero. Fake instruments."""

from __future__ import annotations

from typing import Any

from nanoapp_core.live.views import KeptChannel

from tests.bridges_support import until
from tools.fakes import instruments as fake
from tests.harness.instruments import Make, ready, texts

pytest_plugins = ("tests.bridges_support", "tests.harness.instruments")


def test_a_kept_channel_says_so_on_its_row_and_zero_asks_the_core_to_walk_it_back(
    instruments_screen: Make,
) -> None:
    view = fake.lists_view()

    def keep(live: Any) -> None:
        live.kept_channels = [
            KeptChannel(*role.channel.partition(":")[::2], *role.kept, "r1", role.name)
            for role in view.roles
            if role.kept is not None and role.channel
        ]

    screen = ready(instruments_screen, view, setup=keep)
    until(lambda: len(screen.instruments.kept) == 1, what="the kept channel")
    assert texts(screen.row_readings(True)) == ["kept on at 0.500 V"]
    (zero,) = screen.row_parts("zeroKept")
    screen.shown.click(zero)
    until(lambda: screen.live.called("stop") == [("sources[0]",)], what="the stop")


def test_a_channel_nothing_left_on_shows_no_reading_and_no_zero(
    instruments_screen: Make,
) -> None:
    screen = ready(instruments_screen)
    assert screen.row_readings(True) == [] and screen.row_parts("zeroKept") == []
