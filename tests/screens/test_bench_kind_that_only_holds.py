"""A kind that only holds (M6.4 review fixes): the bench bridge says `away` (never for it) and
`keepOnly`, and the screens follow them: no "not at zero" words, no Zero button, no count among
the kept channels, and a zero-all that has nothing else to do stays off. Fake bench."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from tools.fakes import bench as fake
from tests.harness.bench import Make, ready

pytest_plugins = ("tests.bridges_support", "tests.harness.bench")


def texts(screen: Any, name: str) -> list[str]:
    return [h.property("text") for h in screen.items(name)]


def holding_view(keep_only: bool) -> Any:
    """`lists_view` (sources[0] left kept on at 0.5 V by a run) with that source's kind holding only or not."""
    base = fake.lists_view()
    roles = tuple(
        replace(role, keep_only=True)
        if keep_only and role.name == "sources[0]"
        else role
        for role in base.roles
    )
    return replace(base, roles=roles)


def test_a_kept_channel_that_can_go_to_zero_is_away_and_offers_zero(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen, holding_view(False))
    sources = next(r for r in screen.bench.roles if r["name"] == "sources[0]")
    assert sources["away"] is True and sources["keepOnly"] is False
    assert (
        len(screen.row_parts("zeroKept")) == 1 and len(screen.each("zeroButton")) == 1
    )
    status = screen.handle("header.status").property("text")
    assert "Sources 1 at 0.500 V" in status


def test_a_kept_keep_only_channel_is_neither_away_nor_zeroed(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen, holding_view(True))
    sources = next(r for r in screen.bench.roles if r["name"] == "sources[0]")
    assert sources["away"] is False and sources["keepOnly"] is True
    # still said to be kept, but nothing walks it back
    assert texts(screen, "keptLine") == ["kept on at 0.500 V"]
    assert screen.row_parts("zeroKept") == [] and screen.each("zeroButton") == []
    status = screen.handle("header.status").property("text")
    assert "at 0.500 V" not in status and "kept" not in status.replace("Kept", "")
    assert not any("not at zero" in str(t) for t in texts(screen, "benchMessage"))


def test_zero_all_has_nothing_to_do_when_every_bound_channel_only_holds(
    bench_screen: Make,
) -> None:
    base = fake.lists_view()
    roles = tuple(
        replace(role, keep_only=True) if role.channel else role for role in base.roles
    )
    screen = ready(bench_screen, replace(base, roles=roles))
    assert screen.bench.canZero is False
    other = ready(bench_screen, fake.lists_view())
    assert other.bench.canZero is True
