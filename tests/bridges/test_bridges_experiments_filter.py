"""The Experiments bridge's filter: `shown` is the offers whose name or plugin words start with every word."""

from __future__ import annotations

import pytest
from nanoapp_sdk.problem import Problem
from nanoapp.bridges.experiments import _haystack
from tests.bridges_support import until
from tests.run_support import RunSet, open_project
from tools.fakes.run import make_offer

pytest_plugins = ("tests.bridges_support", "tests.run_support")

OFFERS = [
    make_offer("Transfer curve", "transfer-curve", "m:t"),
    make_offer("Resistance over time", "resistance_time", "m:r"),
    make_offer("Output characteristic", "output.curve", "m:o"),
    make_offer("Écho de spin", "spin-echo", "m:e"),
    make_offer(
        name="old-tools",
        plugin="old-tools",
        entry="old:o",
        problem=Problem("manifest", {"detail": "Cannot read it."}),
    ),
]


def names(run_set: RunSet) -> list[str]:
    return [offer["name"] for offer in run_set.experiments.shown]


@pytest.fixture
def listed(run_set: RunSet) -> RunSet:
    run_set.controls.setup = lambda control: setattr(
        control, "offer_list", list(OFFERS)
    )
    open_project(run_set)
    until(lambda: len(run_set.experiments.offers) == len(OFFERS), what="the offers")
    return run_set


def test_a_blank_filter_shows_every_offer_in_the_order_of_offers(
    listed: RunSet,
) -> None:
    experiments = listed.experiments
    assert experiments.filter == ""
    assert experiments.shown == experiments.offers
    experiments.filter = "   "
    assert experiments.shown == experiments.offers


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("tra", ["Transfer curve"]),
        ("TRA", ["Transfer curve"]),
        ("tra cur", ["Transfer curve"]),
        ("cur tra", ["Transfer curve"]),
        (
            "curve",
            ["Transfer curve", "Output characteristic"],
        ),  # by the plugin's words too
        ("time", ["Resistance over time"]),
        ("resistance time", ["Resistance over time"]),
        ("char", ["Output characteristic"]),
        ("ouput", []),
        ("ansfer", []),  # the start of a word, not any part
        ("tra zzz", []),
        ("echo", ["Écho de spin"]),  # accents are ignored
        ("écho", ["Écho de spin"]),
        ("tools", ["old-tools"]),  # a damaged plugin: what it has
        ("pyproject", ["old-tools"]),
    ],
)
def test_every_word_of_the_filter_starts_a_word_of_the_name_or_the_plugin(
    listed: RunSet, text: str, expected: list[str]
) -> None:
    listed.experiments.filter = text
    assert names(listed) == expected


def test_the_plugin_is_split_on_dashes_underscores_and_dots() -> None:
    offer = {"name": "X", "plugin": "a-b_c.d", "file": ""}
    assert _haystack(offer) == ["x", "a", "b", "c", "d"]


def test_shown_follows_the_offers_and_both_signals_say_so(listed: RunSet) -> None:
    experiments = listed.experiments
    seen: list[str] = []
    experiments.shownChanged.connect(lambda: seen.append("shown"))
    experiments.filterChanged.connect(lambda: seen.append("filter"))
    experiments.filter = "tra"
    assert seen == ["shown", "filter"]
    experiments.filter = "tra"  # unchanged: nothing said
    assert seen == ["shown", "filter"]
    # the control now offers one more that matches, and one fewer that does not
    listed.controls.control.offer_list = [
        *OFFERS[:1],
        make_offer("Transfer map", "t-map", "m:m"),
    ]
    experiments.reload()
    until(
        lambda: names(listed) == ["Transfer curve", "Transfer map"],
        what="shown follows",
    )
    experiments.filter = ""
    assert experiments.shown == experiments.offers


def test_the_filter_clears_when_the_project_changes(listed: RunSet) -> None:
    experiments = listed.experiments
    experiments.filter = "tra"
    assert len(experiments.shown) == 1
    listed.base.shell.leaveProject()
    until(lambda: experiments.filter == "", what="the filter cleared")
    assert experiments.shown == []
