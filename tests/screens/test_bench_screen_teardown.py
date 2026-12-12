"""The channel cards while they are torn down: no QML warning (a delegate's binding must never run
on a card that is going away, `Cannot call method 'limitAt' of null` seen on macOS)."""

from __future__ import annotations

from dataclasses import replace

from PySide6.QtCore import Qt

from tools.fakes import bench as bench_fake
from tests.harness.bench import BenchScreen, Make, ready
from tests.bridges_support import until

pytest_plugins = ("tests.bridges_support", "tests.harness.bench")


def cards(screen: BenchScreen) -> int:
    return len(screen.shown_in("roles.roleCards"))


def test_replacing_and_emptying_the_roles_with_limits_shown_raises_no_warning(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen, bench_fake.view())
    assert cards(screen) == 2
    full = bench_fake.view()
    bare = (
        bench_fake.attention_view()
    )  # one role without limits, the other with a lost instrument
    for _ in range(4):
        screen.show(bare)
        screen.show(bench_fake.empty_view(), until_=lambda: cards(screen) == 0)
        screen.show(full, until_=lambda: cards(screen) == 2)
        # One role fewer, one limit fewer: the cards and the fields go one by one.
        first = full.roles[0]
        shorter = replace(full, roles=(replace(first, limits=first.limits[:1]),))
        screen.show(shorter, until_=lambda: cards(screen) == 1)
        screen.show(full, until_=lambda: cards(screen) == 2)
        # Other roles under other names, with more cards than before, then back.
        renamed = replace(
            full,
            roles=tuple(replace(r, name=f"{r.name}2") for r in full.roles) + full.roles,
        )
        screen.show(renamed, until_=lambda: cards(screen) == 4)
        screen.show(full, until_=lambda: cards(screen) == 2)
    assert screen.shown.warnings == []


def test_leaving_the_project_with_cards_and_limits_shown_raises_no_warning(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen, bench_fake.view())
    assert cards(screen) == 2
    screen.to_overview()
    screen.key(Qt.Key.Key_Escape)
    until(lambda: screen.shown.bridges.shell.project == "", what="the projects")
    screen.shown.settle()
    assert screen.shown.warnings == []
