"""The bench header's main action once the bench is ready: "Experiments ↵" (M6 step 9, part A)."""

from __future__ import annotations

from PySide6.QtCore import Qt

from tools.fakes import bench as bench_fake
from tests.harness.bench import Make, ready

pytest_plugins = ("tests.bridges_support", "tests.harness.bench")


def test_a_ready_bench_offers_the_experiments_as_its_main_action(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen)
    main = screen.handle("header.mainButton")
    assert main.property("text") == "Choose experiment"
    assert main.property("enabled")
    screen.focus_on(main)
    screen.key(Qt.Key.Key_Return)
    screen.wait(lambda: screen.shown.bridges.shell.section == "experiments", "section")
    assert screen.handle("shell.experiments").property("visible")


def test_the_main_action_is_a_click_too_and_the_bench_keeps_its_other_steps(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen)
    screen.shown.press(screen.handle("header.mainButton").item())
    screen.shown.release(screen.handle("header.mainButton").item())
    screen.wait(lambda: screen.shown.bridges.shell.section == "experiments", "section")
    # a bench with something left to do keeps M5's words
    other = ready(bench_screen, bench_fake.empty_view())
    assert other.visible("header.mainButton").property("text") == "Add instrument"


def test_a_bench_that_is_not_ready_has_no_experiments_action(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen, bench_fake.attention_view())
    assert not screen.bench.ready
    texts = [h.property("text") for h in screen.shown_at("header.mainButton")]
    assert "Experiments" not in texts
