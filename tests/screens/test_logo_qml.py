"""The logo in QML: the mark, the busy indicator and the startup screen (logo spec: AppMark, AppBusy, AppSplash).

Nothing here waits on the splash's own timings (R7): the full opening is cut short with `skip()` or a click, and
the loop of the busy indicator is read through its formulas, which take the phase as an argument.
"""

from collections.abc import Callable
from typing import Any

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from nanoapp import logo

SPEC = logo.load()
SCAN = logo.dots(SPEC)
FLAT = logo.dots(SPEC, "flat")
BOX = SPEC.geometry["box"]

# Every child of an item that is a dot, as the QML reads it (a rectangle with a radius, no children of its own).
DOTS = """
    function dots(item) {
        return item.children.filter(c => c.radius !== undefined && c.children.length === 0 && c.width < item.width / 2)
            .map(c => ({ x: c.x + c.width / 2, y: c.y + c.height / 2, r: c.width / 2, opacity: c.opacity }))
    }
"""


def seen_of(shown: Any) -> list[dict[str, float]]:
    return shown.window.property("seen").toVariant()


def test_the_mark_draws_the_scan_from_48_px_up(show_window: Callable[..., Any]) -> None:
    shown = show_window(
        'AppMark { objectName: "mark"; size: 96 }\n'
        + DOTS
        + 'property var seen: dots(contentItem.children.find(c => c.objectName === "mark"))'
    )
    seen = seen_of(shown)
    assert shown.warnings == []
    assert len(seen) == len(SCAN) == 25
    unit = 96 / BOX
    for dot, want in zip(seen, SCAN, strict=True):
        assert dot["x"] == pytest.approx(want.x * unit)
        assert dot["r"] == pytest.approx(want.r * unit, abs=1e-2)
        assert dot["opacity"] == pytest.approx(want.opacity, abs=1e-3)


def test_the_mark_draws_flat_dots_below_48_px(show_window: Callable[..., Any]) -> None:
    shown = show_window(
        'AppMark { objectName: "mark"; size: 24 }\n'
        + DOTS
        + 'property var seen: dots(contentItem.children.find(c => c.objectName === "mark"))'
    )
    seen = seen_of(shown)
    assert [round(dot["opacity"], 2) for dot in seen] == [
        round(dot.opacity, 2) for dot in FLAT
    ]
    assert seen_of(shown)[0]["x"] == pytest.approx(FLAT[0].x * 24 / BOX)


def test_the_mark_keeps_its_size_and_default(show_window: Callable[..., Any]) -> None:
    shown = show_window('AppMark { objectName: "mark" }')
    mark = shown.find("mark")
    assert mark.width() == mark.height() == 24


def probe(size: int) -> str:
    return (
        f'AppBusy {{ id: busy; objectName: "busy"; size: {size} }}\n'
        "property real stroke: 0\n"
        "property real at: 0\n"
        "property real lit: busy.brightness(stroke, at)\n"
        "property real swell: busy.swelling(stroke, at)\n"
    )


def read(shown: Any, stroke: int, at: float) -> tuple[float, float]:
    shown.window.setProperty("stroke", stroke)
    shown.window.setProperty("at", at)
    shown.settle()
    return shown.window.property("lit"), shown.window.property("swell")


def test_build_lights_a_dot_swells_it_and_puts_it_out(
    show_window: Callable[..., Any],
) -> None:
    shown = show_window(probe(40))
    assert read(shown, 0, 0.0)[0] == 0
    assert read(shown, 0, 0.025)[0] == pytest.approx(0.5)
    assert read(shown, 0, 0.05)[0] == pytest.approx(1)
    assert read(shown, 0, 0.5)[0] == pytest.approx(1)
    assert read(shown, 0, 0.63)[0] == pytest.approx(0.5)
    assert read(shown, 0, 0.7)[0] == 0
    # The dot of stroke 4 starts 0.18 later and goes out later.
    assert read(shown, 4, 0.18)[0] == 0
    assert read(shown, 4, 0.205)[0] == pytest.approx(0.5)
    assert read(shown, 4, 0.72)[0] == pytest.approx(1)
    assert read(shown, 4, 0.75)[0] == pytest.approx(0.5)
    assert read(shown, 0, 0.06)[1] == pytest.approx(1)
    assert read(shown, 0, 0.3)[1] == 0
    assert read(shown, 0, 0.0)[1] == 0


def test_every_dot_is_out_again_at_the_end_of_the_loop(
    show_window: Callable[..., Any],
) -> None:
    shown = show_window(probe(40))
    assert all(read(shown, stroke, 1.0)[0] == 0 for stroke in range(10))
    assert all(read(shown, stroke, 0.0)[0] == 0 for stroke in range(10))


def test_trace_runs_a_head_with_a_tail_behind_it(
    show_window: Callable[..., Any],
) -> None:
    shown = show_window(probe(20))
    slot = 1 / 13  # ten lit dots and three slots of run-out per period
    assert read(shown, 3, 2 * slot)[0] == 0  # the head has not reached it
    assert read(shown, 3, 3 * slot)[0] == pytest.approx(1)
    assert read(shown, 3, 5 * slot)[0] == pytest.approx(0.5)
    assert read(shown, 3, 7 * slot)[0] == 0
    assert read(shown, 3, 3.5 * slot)[1] == pytest.approx(1)  # the head swells
    assert read(shown, 3, 5 * slot)[1] == 0
    assert all(read(shown, stroke, 1.0)[0] == 0 for stroke in range(10))


@pytest.mark.parametrize("size", [16, 20, 32, 40])
def test_the_dots_stay_inside_the_item(
    show_window: Callable[..., Any], size: int
) -> None:
    shown = show_window(probe(size) + DOTS + "property var seen: dots(busy)\n")
    seen = seen_of(shown)
    assert len(seen) == 25
    for dot in seen:
        assert dot["x"] - dot["r"] >= -1e-6 and dot["x"] + dot["r"] <= size + 1e-6
        assert dot["y"] - dot["r"] >= -1e-6 and dot["y"] + dot["r"] <= size + 1e-6
    # The faint ones are at 0.14 of the colour, the lit ones come above.
    assert min(dot["opacity"] for dot in seen) == pytest.approx(0.14)


def test_the_loop_runs_only_while_it_runs(show_window: Callable[..., Any]) -> None:
    shown = show_window(
        'AppBusy { id: busy; objectName: "busy"; running: false }\n'
        'AppBusy { id: other; objectName: "other"; running: true }\n'
        "property real stopped: busy.phase\n"
        "property real going: other.phase\n"
    )
    shown.wait_until(
        lambda: shown.window.property("going") > 0, "the running one never moved"
    )
    assert shown.window.property("stopped") == 0
    assert not shown.find("busy").isVisible()
    assert shown.find("other").isVisible()


def test_a_busy_indicator_is_drawn_in_its_colour(
    show_window: Callable[..., Any],
) -> None:
    shown = show_window(
        'AppBusy { x: 10; y: 10; size: 40; color: "#ff0000" }', width=80, height=80
    )
    shown.wait_until(
        lambda: _has_red(shown.grab()), "nothing red was drawn by the indicator"
    )


def _has_red(image: Any) -> bool:
    return any(
        (pixel := image.pixelColor(x, y)).red() > 200 and pixel.green() < 60
        for x in range(10, 50)
        for y in range(10, 50)
    )


def splash(**props: str) -> str:
    given = "; ".join(f"{name}: {value}" for name, value in props.items())
    return (
        "property int done: 0\n"
        "property bool gone: false\n"
        f'AppSplash {{ id: splash; objectName: "splash"; {given}\n'
        "    onFinished: { done += 1 }\n"
        "}\n"
        "property real shownOpacity: splash.opacity\n"
        "property real motion: splash.t\n"
    )


def test_a_short_splash_waits_for_the_window_then_fades_and_says_so_once(
    show_window: Callable[..., Any],
) -> None:
    shown = show_window(splash(full="false", ready="false"))
    window = shown.window
    shown.settle()
    assert window.property("done") == 0
    assert window.property("shownOpacity") == 1
    shown.find("splash").setProperty("ready", True)
    shown.wait_until(lambda: window.property("done") == 1, "no finished()")
    assert window.property("shownOpacity") == 0
    shown.settle()
    assert window.property("done") == 1


def test_a_short_splash_shows_the_settled_mark_and_word_at_once(
    show_window: Callable[..., Any],
) -> None:
    shown = show_window(splash(full="false", ready="false"))
    splash_item = shown.find("splash")
    assert splash_item.property("t") == splash_item.property("settledAt")
    assert splash_item.property("slide") == 1


def test_a_full_splash_starts_at_the_beginning_and_a_skip_ends_the_opening(
    show_window: Callable[..., Any],
) -> None:
    shown = show_window(splash(full="true", ready="true"))
    window = shown.window
    splash_item = shown.find("splash")
    assert splash_item.property("slide") == 0
    assert not splash_item.property("settled")
    assert window.property("done") == 0
    splash_item.metaObject().invokeMethod(splash_item, "skip")
    shown.wait_until(lambda: window.property("done") == 1, "no finished() after skip")


def test_a_click_during_the_full_opening_skips_it_and_nothing_below_gets_it(
    show_window: Callable[..., Any],
) -> None:
    shown = show_window(
        'MouseArea { objectName: "below"; anchors.fill: parent; property int hits: 0; onClicked: hits += 1 }\n'
        + splash(full="true", ready="true")
    )
    window = shown.window
    QTest.mouseClick(window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
    shown.wait_until(lambda: window.property("done") == 1, "the click did not skip")
    assert window.property("done") == 1
    assert shown.find("below").property("hits") == 0


def test_a_key_during_the_full_opening_skips_it(
    show_window: Callable[..., Any],
) -> None:
    shown = show_window(splash(full="true", ready="true"))
    shown.key(Qt.Key.Key_Space)
    shown.wait_until(lambda: shown.window.property("done") == 1, "the key did not skip")


def test_a_full_splash_that_is_skipped_still_waits_for_the_window(
    show_window: Callable[..., Any],
) -> None:
    shown = show_window(splash(full="true", ready="false"))
    shown.find("splash").metaObject().invokeMethod(shown.find("splash"), "skip")
    shown.settle()
    assert shown.window.property("done") == 0
    shown.find("splash").setProperty("ready", True)
    shown.wait_until(lambda: shown.window.property("done") == 1, "no finished()")
