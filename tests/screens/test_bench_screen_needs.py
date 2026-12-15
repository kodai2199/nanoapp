"""A role only one experiment needs is not a step: the header offers the experiments, the role says who uses it."""

from __future__ import annotations

from tools.fakes import bench as bench_fake
from tests.harness.bench import Make, ready

pytest_plugins = ("tests.bridges_support", "tests.harness.bench")


def test_the_header_offers_the_experiments_while_a_role_only_one_needs_is_unbound(
    bench_screen: Make,
) -> None:
    view = bench_fake.view(
        roles=(
            bench_fake.role("gate", "smu1:a", needed_by=("Transfer curve",)),
            bench_fake.role("drain", "smu1:b", needed_by=("Transfer curve",)),
            bench_fake.role("monitor", None, needed_by=("Output curve",)),
        )
    )
    screen = ready(bench_screen, view)
    assert screen.handle("header.mainButton").property("text") == "Choose experiment"
    assert (
        screen.handle("header").property("subtitle")
        == "Bench ready. Next: choose an experiment."
    )
    assert (
        screen.handle("roles.need").property("text")
        == "monitor: only for Output curve."
    )
    assert screen.shown.warnings == []
