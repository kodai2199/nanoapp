"""The bench header's buttons: "Go to experiments" (white) and "Add instrument", whatever the bench says (M8.2, C2)."""

from __future__ import annotations

from PySide6.QtCore import Qt
from tools.fakes import bench as bench_fake

from tests.harness.bench import Make, ready

pytest_plugins = ("tests.bridges_support", "tests.harness.bench")


def test_go_to_experiments_is_a_white_button_that_opens_the_experiments(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen)
    go = screen.handle("header.experimentsButton")
    assert go.property("text") == "Go to experiments"
    assert go.property("variant") == "plain" and go.property("enabled")
    screen.focus_on(go)
    screen.key(Qt.Key.Key_Return)
    screen.wait(lambda: screen.shown.bridges.shell.section == "experiments", "section")
    assert screen.handle("shell.experiments").property("visible")


def test_a_bench_that_is_not_ready_still_offers_both_buttons(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen, bench_fake.attention_view())
    assert not screen.bench.ready
    for name in ("experimentsButton", "addButton"):
        assert screen.handle(f"header.{name}").shown()
