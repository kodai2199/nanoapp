"""Channel rows while torn down: no QML warning (a delegate's binding must never run on a row going
away, `Cannot call method 'limitAt' of null` seen on macOS)."""

from __future__ import annotations

from dataclasses import replace

from PySide6.QtCore import Qt

from tests.bridges_support import until
from tests.harness.instruments import InstrumentsScreen, Make, ready
from tools.fakes import instruments as instruments_fake

pytest_plugins = ("tests.bridges_support", "tests.harness.instruments")


def rows(screen: InstrumentsScreen) -> int:
    return len(screen.rows())


def test_replacing_and_emptying_the_instruments_with_limits_shown_raises_no_warning(
    instruments_screen: Make,
) -> None:
    screen = ready(instruments_screen, instruments_fake.view())
    assert rows(screen) == 2
    full = instruments_fake.view()
    bare = (
        instruments_fake.attention_view()
    )  # one instrument without limits, another lost
    for _ in range(4):
        screen.show(bare)
        screen.show(instruments_fake.empty_view(), until_=lambda: rows(screen) == 0)
        screen.show(full, until_=lambda: rows(screen) == 2)
    # One channel fewer, one limit fewer: rows and fields go one by one.
    (smu1,) = full.instruments
    first = smu1.channel_limits[0]
    shorter = replace(
        full,
        instruments=(
            replace(
                smu1,
                channels=smu1.channels[:1],
                channel_kinds=smu1.channel_kinds[:1],
                channel_limits=((first[0], first[1][:1]),),
            ),
        ),
    )
    screen.show(shorter, until_=lambda: rows(screen) == 1)
    screen.show(full, until_=lambda: rows(screen) == 2)
    # Another instrument under another name, more rows before, then back.
    other = replace(smu1, name="smu2", channels=("smu2:a", "smu2:b"))
    more = replace(full, instruments=(smu1, other))
    screen.show(more, until_=lambda: rows(screen) == 4)
    screen.show(full, until_=lambda: rows(screen) == 2)
    assert screen.shown.warnings == []


def test_leaving_the_project_with_rows_and_limits_shown_raises_no_warning(
    instruments_screen: Make,
) -> None:
    screen = ready(instruments_screen, instruments_fake.view())
    assert rows(screen) == 2
    screen.to_overview()
    screen.key(Qt.Key.Key_Escape)
    until(lambda: screen.shown.bridges.shell.project == "", what="the projects")
    screen.shown.settle()
    assert screen.shown.warnings == []
