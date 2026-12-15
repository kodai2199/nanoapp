"""The current limit (compliance) on the bench: its words, and a kind's default where nothing is set."""

from __future__ import annotations

from dataclasses import replace

from nanoapp_core.live.views import LimitView

from tests.harness.bench import Make, ready, texts
from tests.screens.test_bench_screen_explore import switch
from tools.fakes import bench as bench_fake

pytest_plugins = ("tests.bridges_support", "tests.harness.bench")


def _view(limits: tuple[LimitView, ...]):
    view = bench_fake.view()
    gate = replace(view.roles[0], limits=limits)
    return replace(view, roles=(gate, *view.roles[1:]))


def test_the_current_limit_has_its_words_in_both_languages(bench_screen: Make) -> None:
    limits = (
        LimitView("max_voltage", "V", 25.0),
        LimitView("current_limit", "A", 2e-6),
    )
    screen = ready(bench_screen, _view(limits))
    fields = screen.limits("gate")
    assert [f.property("label") for f in fields] == [
        "Maximum voltage",
        "Current limit (compliance)",
    ]
    assert fields[1].property("unit") == "A"
    switch(screen, "it")
    assert [f.property("label") for f in screen.limits("gate")][1] == (
        "Limite di corrente (compliance)"
    )


def test_a_limit_with_a_default_shows_it_where_nothing_is_set(
    bench_screen: Make,
) -> None:
    limits = (
        LimitView("max_voltage", "V", None, default=200.0),
        LimitView("current_limit", "A", None, default=1e-6),
        LimitView("max_step", "V", None),
    )
    screen = ready(bench_screen, _view(limits))
    fields = screen.limits("gate")
    assert [f.property("text") for f in fields] == ["", "", ""]  # nothing typed
    assert [f.property("placeholderText") for f in fields] == ["200 V", "1 µA", "–"]
    # a default is enough to be safe; only the limit with none asks for a value
    assert [f.property("warn") for f in fields] == [False, False, True]


def test_a_list_member_sums_up_its_limits_with_the_default_and_an_si_prefix(
    bench_screen: Make,
) -> None:
    view = bench_fake.lists_view()

    def limits(value):
        return (
            LimitView("max_level", "V", 5.0),
            LimitView("current_limit", "A", value, default=1e-6),
            LimitView("step_delay", "s", 0.05),
        )

    first, second = (r for r in view.roles if r.name.startswith("sources["))
    roles = tuple(
        replace(r, limits=limits(None if r is first else 2.5e-6))
        if r in (first, second)
        else r
        for r in view.roles
    )
    screen = ready(bench_screen, replace(view, roles=roles))
    assert texts(screen.each("memberLimits")) == [
        "5 V · 1 µA · 0.05 s",
        "5 V · 2.5 µA · 0.05 s",
    ]
