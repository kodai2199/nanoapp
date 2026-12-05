"""A kind that only holds (M6.4 review fixes): the bench bridge says `away` (never for it) and
`holdOnly`, and the screens follow them: no "not at zero" words, no Zero button, no count among
the held channels, and a zero-all that has nothing else to do stays off. Fake bench."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from nanoapp import _bench_fake as fake
from tests.bench_screen_support import Make, ready

pytest_plugins = ("tests.bridges_support", "tests.bench_screen_support")


def texts(screen: Any, name: str) -> list[str]:
    return [h.property("text") for h in screen.items(name)]


def holding_view(hold_only: bool) -> Any:
    """`lists_view` (sources[0] left held at 0.5 V by a run) with that source's kind holding only or not."""
    base = fake.lists_view()
    roles = tuple(
        replace(role, hold_only=True)
        if hold_only and role.name == "sources[0]"
        else role
        for role in base.roles
    )
    return replace(base, roles=roles)


def test_a_held_channel_that_can_go_to_zero_is_away_and_offers_zero(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen, holding_view(False))
    sources = next(r for r in screen.bench.roles if r["name"] == "sources[0]")
    assert sources["away"] is True and sources["holdOnly"] is False
    assert len(screen.items("zeroHeld")) == 1 and len(screen.items("memberZero")) == 1
    status = screen.prop("benchStatus", "text")
    assert "Sources 1 at 0.500 V" in status


def test_a_held_hold_only_channel_is_neither_away_nor_zeroed(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen, holding_view(True))
    sources = next(r for r in screen.bench.roles if r["name"] == "sources[0]")
    assert sources["away"] is False and sources["holdOnly"] is True
    # still said to be held, but nothing walks it back
    assert texts(screen, "heldLine") == ["held at 0.500 V"]
    assert screen.items("zeroHeld") == [] and screen.items("memberZero") == []
    status = screen.prop("benchStatus", "text")
    assert "at 0.500 V" not in status and "held" not in status.replace("Held", "")
    assert not any("not at zero" in str(t) for t in texts(screen, "benchMessage"))


def test_zero_all_has_nothing_to_do_when_every_bound_channel_only_holds(
    bench_screen: Make,
) -> None:
    base = fake.lists_view()
    roles = tuple(
        replace(role, hold_only=True) if role.channel else role for role in base.roles
    )
    screen = ready(bench_screen, replace(base, roles=roles))
    assert screen.bench.canZero is False
    other = ready(bench_screen, fake.lists_view())
    assert other.bench.canZero is True
