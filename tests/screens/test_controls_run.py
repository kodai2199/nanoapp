"""Components of the run screens (M6, step 5), driven off-screen in both colour schemes.

Progress, switch, text area, banner, result line, log view, run row and queue row (the plot has its own
tests, `test_plot.py`). The rules of M4.1 hold: ring on keyboard focus only, a name, a target at least 28
high, long text stays inside, no QML warning.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest

from tests.harness.items import walk
from tests.screens.test_controls import (
    LONG,
    MIN_WIDTH,
    SCHEMES,
    SPACINGS,
    paints_outside,
)
from tests.screens.test_controls_bench import TARGET_HEIGHT, box_around
from tests.screens.test_controls_frame import child_named, has_pixel

Show = Callable[..., Any]


def named(root: Any, name: str) -> list[Any]:
    """The visible items called `name` (a list reuses its delegates: pooled ones are hidden)."""
    return [
        i
        for i in walk(root, f"looking for {name!r}")
        if i.objectName() == name and i.isVisible()
    ]


# --- progress ------------------------------------------------------------------------------------

PROGRESS = """
property real fraction: 0.5
AppProgress {
    objectName: "subject"; x: 20; y: 20; width: 400
    leftText: "47 of 81 points"; middleText: "00:38 elapsed"; rightText: "about 00:26 left"
    value: win.fraction
}
"""


@pytest.mark.parametrize("scheme", SCHEMES)
def test_progress_draws_a_bar_as_long_as_the_value(
    show_window: Show, scheme: str
) -> None:
    shown = show_window(PROGRESS, scheme=scheme)
    subject = shown.find("subject")
    track = child_named(subject, "bar")
    fill = child_named(subject, "fill")
    assert track.isVisible() and track.height() == 3
    assert abs(fill.width() - track.width() / 2) <= 1
    shown.window.setProperty("fraction", 1.0)
    shown.settle()
    assert child_named(shown.find("subject"), "fill").width() == pytest.approx(400)
    assert child_named(shown.find("subject"), "leftText").property("visible")
    assert shown.warnings == []


@pytest.mark.parametrize("scheme", SCHEMES)
def test_progress_without_a_total_draws_no_bar_and_no_animation(
    show_window: Show, scheme: str
) -> None:
    from PySide6.QtCore import QObject

    shown = show_window(PROGRESS, scheme=scheme)
    shown.window.setProperty("fraction", -1.0)
    shown.settle()
    subject = shown.find("subject")
    assert not child_named(subject, "bar").isVisible()
    assert not child_named(subject, "fill").isVisible()
    animations = [
        o
        for o in subject.findChildren(QObject)
        if o.metaObject()
        .className()
        .startswith(("QQuickPropertyAnimation", "QQuickNumberAnimation"))
    ]
    assert animations == []
    assert shown.find("subject").property("barShown") is False
    # the text parts stay
    assert child_named(subject, "middleText").property("text") == "00:38 elapsed"


@pytest.mark.parametrize("spacing", SPACINGS)
@pytest.mark.parametrize("scheme", SCHEMES)
def test_long_progress_text_stays_inside(
    show_window: Show, widen_font: Callable[[int], None], scheme: str, spacing: int
) -> None:
    widen_font(spacing)
    source = f"""
    AppProgress {{ objectName: "subject"; x: 20; y: 20; width: 300; value: 0.3
        leftText: "{LONG}"; middleText: "{LONG}"; rightText: "{LONG}" }}
    """
    shown = show_window(source, scheme=scheme, width=MIN_WIDTH, height=300)
    assert paints_outside(shown.find("subject")) == []
    assert shown.warnings == []


@pytest.mark.parametrize("scheme", SCHEMES)
@pytest.mark.parametrize("width", [200, 300, 400])
def test_a_narrow_progress_line_wraps_and_cuts_nothing(
    show_window: Show, scheme: str, width: int
) -> None:
    source = f"""
AppProgress {{ objectName: "subject"; x: 20; y: 20; width: {width}; value: 0.58
    leftText: "47 di 81 punti"; middleText: "00:38 trascorsi"; rightText: "mancano circa 00:26" }}
"""
    shown = show_window(source, scheme=scheme, width=600, height=300)
    subject = shown.find("subject")
    for name in ("leftText", "middleText", "rightText"):
        label = child_named(subject, name)
        assert not label.property("truncated"), name
        assert label.width() <= subject.width() + 1, name
    first = child_named(subject, "leftText")
    last = child_named(subject, "rightText")
    if width < 400:
        assert last.mapToItem(subject, 0, 0).y() > first.mapToItem(subject, 0, 0).y()
    bar = child_named(subject, "bar")
    assert (
        bar.mapToItem(subject, 0, 0).y()
        >= last.mapToItem(subject, 0, last.height()).y()
    )
    assert shown.warnings == []


# --- switch --------------------------------------------------------------------------------------

SWITCH = """
property int flips: 0
AppSwitch { objectName: "subject"; x: 20; y: 20; label: "Hold after this run"; onToggled: win.flips++ }
AppSwitch { objectName: "before"; x: 20; y: 80; width: 300; labelBefore: true; checked: true; label: "Hold" }
"""


@pytest.mark.parametrize("scheme", SCHEMES)
def test_space_and_a_click_toggle_the_switch(show_window: Show, scheme: str) -> None:
    from PySide6.QtCore import Qt

    shown = show_window(SWITCH, scheme=scheme)
    shown.tab()
    assert shown.find("subject").property("visualFocus") is True
    assert shown.find("subject").property("checked") is False
    shown.key(Qt.Key.Key_Space)
    assert shown.find("subject").property("checked") is True
    assert shown.window.property("flips") == 1
    shown.press(child_named(shown.find("subject"), "track"))
    shown.release(child_named(shown.find("subject"), "track"))
    assert shown.find("subject").property("checked") is False
    assert shown.window.property("flips") == 2
    assert shown.warnings == []


@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_switch_has_a_name_a_target_and_a_ring_for_the_keyboard_only(
    show_window: Show, scheme: str
) -> None:
    shown = show_window(SWITCH, scheme=scheme)
    subject = shown.find("subject")
    assert subject.property("height") >= TARGET_HEIGHT
    assert subject.property("text") == "Hold after this run"
    ring = [i for i in walk(subject, "the ring") if i.objectName() == "focusRing"]
    assert ring and not ring[0].isVisible()
    shown.press(child_named(shown.find("subject"), "track"))
    shown.release(child_named(shown.find("subject"), "track"))
    ring = [
        i
        for i in walk(shown.find("subject"), "the ring")
        if i.objectName() == "focusRing"
    ]
    assert not ring[0].isVisible()
    shown.window.setProperty("flips", 0)


@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_switch_label_goes_before_or_after_the_switch(
    show_window: Show, scheme: str
) -> None:
    shown = show_window(SWITCH, scheme=scheme)
    after = child_named(shown.find("subject"), "track")
    before = child_named(shown.find("before"), "track")
    assert after.x() == 0
    assert before.x() > 100
    assert (
        child_named(shown.find("before"), "thumb").property("x") > 10
    )  # on: the thumb is at the right


# --- text area -----------------------------------------------------------------------------------

AREA = """
AppTextArea { objectName: "subject"; x: 20; y: 20; width: 300; label: "Notes"; optionalText: "optional"
              placeholderText: "Anything worth keeping" }
AppTextField { objectName: "after"; x: 20; y: 300; width: 300; label: "Next" }
"""


@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_text_area_grows_to_its_limit_then_scrolls(
    show_window: Show, scheme: str
) -> None:
    shown = show_window(AREA, scheme=scheme, height=420)
    low = shown.find("subject").property("height")
    shown.find("subject").setProperty("text", "one\ntwo\nthree")
    shown.grab()  # layouts are polished when a frame is drawn
    mid = shown.find("subject").property("height")
    shown.find("subject").setProperty("text", "\n".join(str(i) for i in range(40)))
    shown.grab()
    high = shown.find("subject").property("height")
    shown.find("subject").setProperty("text", "\n".join(str(i) for i in range(80)))
    shown.grab()
    assert low < mid < high
    assert shown.find("subject").property("height") == high
    assert child_named(shown.find("subject"), "optionalText").isVisible()
    assert shown.warnings == []


@pytest.mark.parametrize("scheme", SCHEMES)
def test_enter_makes_a_line_and_tab_leaves_the_text_area(
    show_window: Show, scheme: str
) -> None:
    from PySide6.QtCore import Qt

    shown = show_window(AREA, scheme=scheme, height=420)
    shown.tab()
    assert child_named(shown.find("subject"), "input").property("activeFocus") is True
    shown.type("ab")
    shown.key(Qt.Key.Key_Return)
    shown.type("cd")
    assert child_named(shown.find("subject"), "input").property("text") == "ab\ncd"
    shown.tab()
    assert child_named(shown.find("subject"), "input").property("activeFocus") is False
    assert child_named(shown.find("subject"), "input").property("text") == "ab\ncd"
    assert shown.find("after").property("activeFocus") or any(
        i.property("activeFocus") for i in walk(shown.find("after"), "the field")
    )


@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_text_area_shows_an_error_and_a_ring_for_focus(
    show_window: Show, scheme: str
) -> None:
    shown = show_window(AREA, scheme=scheme, height=420)
    ring = [
        i for i in walk(shown.find("subject"), "ring") if i.objectName() == "focusRing"
    ][0]
    assert not ring.isVisible()
    shown.tab()
    ring = [
        i for i in walk(shown.find("subject"), "ring") if i.objectName() == "focusRing"
    ][0]
    assert ring.isVisible()
    shown.find("subject").setProperty("errorText", "Too long")
    shown.grab()
    assert shown.find("subject").property("height") > 40


# --- banner --------------------------------------------------------------------------------------

BANNER = """
property int pressed: 0
AppBanner { objectName: "subject"; x: 0; y: 0; width: parent.width
    text: "NOT safe: smu1 did not answer while gate was at 3.000 V. Check the instrument."
    actionLabel: "All outputs 0 V"; onAction: win.pressed++
    property color fillColour: Theme.dangerFill }
"""


@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_banner_is_a_danger_band_with_one_button(
    show_window: Show, scheme: str
) -> None:
    shown = show_window(BANNER, scheme=scheme, width=MIN_WIDTH, height=200)
    subject = shown.find("subject")
    image = shown.grab()
    assert has_pixel(image, subject.property("fillColour"), box_around(subject))
    assert subject.property("width") == MIN_WIDTH
    shown.press(child_named(subject, "bannerAction"))
    shown.release(child_named(shown.find("subject"), "bannerAction"))
    assert shown.window.property("pressed") == 1
    assert paints_outside(shown.find("subject")) == []
    assert shown.warnings == []


@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_banner_button_shows_its_whole_label_when_there_is_room(
    show_window: Show, scheme: str
) -> None:
    shown = show_window(BANNER, scheme=scheme, width=1120, height=200)
    shown.settle()
    label = child_named(shown.find("subject"), "bannerAction").property("contentItem")
    assert label.property("truncated") is False


@pytest.mark.parametrize("spacing", SPACINGS)
@pytest.mark.parametrize("scheme", SCHEMES)
def test_a_long_banner_text_wraps_inside_the_band(
    show_window: Show, widen_font: Callable[[int], None], scheme: str, spacing: int
) -> None:
    widen_font(spacing)
    source = f"""
    AppBanner {{ objectName: "subject"; x: 0; y: 0; width: {MIN_WIDTH}; text: "{LONG} {LONG}"; actionLabel: "{LONG}" }}
    """
    shown = show_window(source, scheme=scheme, width=MIN_WIDTH, height=300)
    assert paints_outside(shown.find("subject")) == []
    assert shown.find("subject").property("height") >= 44


# --- result line ---------------------------------------------------------------------------------

RESULT = """
property int taps: 0
Column { x: 20; y: 20; spacing: 20; width: 620
    AppResultLine { objectName: "done"; width: parent.width; tone: "done"; text: "Done"; detail: "81 points · 01:04 · safe"
        actionsBelow: true
        AppButton { text: "Export…"; small: true }
        AppButton { text: "Open in Runs"; small: true } }
    AppResultLine { objectName: "failed"; width: parent.width; tone: "failed"; text: "Failed: smu1 stopped answering"
        AppButton { objectName: "details"; text: "Details"; small: true; onClicked: win.taps++ } }
    AppResultLine { objectName: "stopped"; width: parent.width; tone: "stopped"; text: "Stopped" }
    AppResultLine { objectName: "notsafe"; width: parent.width; tone: "notsafe"; text: "NOT safe" }
}
property color doneColour: Theme.success
property color stoppedColour: Theme.warning
property color failedColour: Theme.danger
"""


@pytest.mark.parametrize("scheme", SCHEMES)
@pytest.mark.parametrize("tone", ["done", "stopped", "failed"])
def test_the_result_line_has_its_tone_in_the_icon(
    show_window: Show, scheme: str, tone: str
) -> None:
    shown = show_window(RESULT, scheme=scheme, height=400)
    shown.wait_images()
    image = shown.grab()
    icon = child_named(shown.find(tone), "icon")
    assert has_pixel(image, shown.window.property(f"{tone}Colour"), box_around(icon, 1))
    assert shown.warnings == []


@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_result_line_puts_actions_on_the_right_or_below(
    show_window: Show, scheme: str
) -> None:
    shown = show_window(RESULT, scheme=scheme, height=400)
    failed = child_named(shown.find("failed"), "actions")
    below = child_named(shown.find("done"), "actions")
    verdict = child_named(shown.find("done"), "verdict")
    assert failed.x() > 400
    assert below.y() >= verdict.height()
    assert not child_named(shown.find("stopped"), "actions").isVisible()
    shown.press(child_named(shown.find("failed"), "details"))
    shown.release(child_named(shown.find("failed"), "details"))
    assert shown.window.property("taps") == 1


def test_a_detail_that_wraps_onto_its_own_row_has_no_separator_in_front(
    show_window: Show,
) -> None:
    source = """
    Column { x: 20; y: 20; spacing: 20
        AppResultLine { objectName: "wide"; width: 620; tone: "done"; text: "Done"; detail: "81 points · safe" }
        AppResultLine { objectName: "narrow"; width: 300; tone: "failed"; text: "Failed: smu1 stopped answering"
            detail: "81 points · safe" }
    }
    """
    shown = show_window(source, height=300)
    shown.wait_images()
    assert (
        child_named(shown.find("wide"), "detail").property("text")
        == "· 81 points · safe"
    )
    narrow = child_named(shown.find("narrow"), "detail")
    assert narrow.property("text") == "81 points · safe"
    assert narrow.x() == 0  # on a row of its own


@pytest.mark.parametrize("spacing", SPACINGS)
@pytest.mark.parametrize("scheme", SCHEMES)
def test_long_result_text_stays_inside(
    show_window: Show, widen_font: Callable[[int], None], scheme: str, spacing: int
) -> None:
    widen_font(spacing)
    source = f"""
    AppResultLine {{ objectName: "subject"; x: 20; y: 20; width: 400; tone: "failed"; text: "{LONG}"; detail: "{LONG}"
        AppButton {{ text: "Details"; small: true }} }}
    """
    shown = show_window(source, scheme=scheme, width=MIN_WIDTH, height=300)
    shown.wait_images()
    assert paints_outside(shown.find("subject")) == []


# --- log view ------------------------------------------------------------------------------------

LOG = """
property var addRequest: null
property color warnColour: Theme.warning
property color errorColour: Theme.danger
property string copied: ""
function fill(count, level, tag) {
    for (let i = 0; i < count; i++)
        lines.append({ time: "14:02:" + (i % 60), level: level, source: "", text: tag + " " + i })
}
onAddRequestChanged: if (addRequest) fill(addRequest.count, addRequest.level, addRequest.tag)
ListModel { id: lines
    Component.onCompleted: {
        win.fill(@N@, "info", "Point")
        lines.append({ time: "14:03:00", level: "warning", source: "smu1", text: "slow answer" })
        lines.append({ time: "14:03:01", level: "error", source: "smu1", text: "no answer" })
        log.model = lines  // the roles of a ListModel exist once it has a line
    }
}
AppLogView { id: log; objectName: "subject"; x: 20; y: 20; width: 600; height: 240
    onCopy: text => win.copied = text }
"""


def log_source(count: int = 30) -> str:
    return LOG.replace("@N@", str(count))


def add_lines(shown: Any, count: int, level: str = "info", tag: str = "New") -> None:
    shown.window.setProperty(
        "addRequest",
        {"count": count, "level": level, "tag": f"{tag}{shown.window.objectName()}"},
    )
    shown.window.setProperty("addRequest", None)
    shown.grab()


def at_end(shown: Any) -> bool:
    view = child_named(shown.find("subject"), "lines")
    return bool(view.property("atYEnd"))


def make(shown: Any) -> None:
    shown.wait_until(lambda: at_end(shown), "the log did not go to its end")


@pytest.mark.parametrize("scheme", SCHEMES)
def test_ten_thousand_lines_make_only_the_visible_items(
    show_window: Show, scheme: str
) -> None:
    shown = show_window(log_source(10000), scheme=scheme, height=400)
    make(shown)
    items = named(shown.find("subject"), "lineText")
    assert 3 <= len(items) < 60
    assert shown.find("subject").property("lineCount") == 10002
    assert shown.warnings == []


@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_log_follows_the_end_until_the_user_scrolls_up(
    show_window: Show, scheme: str
) -> None:
    shown = show_window(log_source(), scheme=scheme, height=400)
    make(shown)
    add_lines(shown, 5)
    shown.wait_until(lambda: at_end(shown), "it did not follow the new lines")
    assert shown.find("subject").property("following") is True
    assert shown.find("subject").property("newLines") == 0
    child_named(shown.find("subject"), "lines").setProperty("contentY", 0)
    shown.grab()
    assert shown.find("subject").property("following") is False
    add_lines(shown, 3)
    assert shown.find("subject").property("newLines") == 3
    button = child_named(shown.find("subject"), "newLines")
    assert button.isVisible() and "3" in button.property("text")
    assert not at_end(shown)
    shown.press(button)
    shown.release(child_named(shown.find("subject"), "newLines"))
    shown.wait_until(lambda: at_end(shown), "the button did not jump to the end")
    assert shown.find("subject").property("following") is True
    assert not child_named(shown.find("subject"), "newLines").isVisible()


@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_switch_keeps_only_warnings_and_errors(
    show_window: Show, scheme: str
) -> None:
    shown = show_window(log_source(), scheme=scheme, height=400)
    make(shown)
    assert shown.find("subject").property("lineCount") == 32
    switch = child_named(shown.find("subject"), "onlyProblems")
    shown.press(switch)
    shown.release(child_named(shown.find("subject"), "onlyProblems"))
    shown.grab()
    assert shown.find("subject").property("onlyProblems") is True
    assert shown.find("subject").property("lineCount") == 2
    texts = [i.property("text") for i in named(shown.find("subject"), "lineText")]
    assert sorted(texts) == ["smu1: no answer", "smu1: slow answer"]


@pytest.mark.parametrize("scheme", SCHEMES)
def test_warning_and_error_lines_are_toned(show_window: Show, scheme: str) -> None:
    shown = show_window(log_source(), scheme=scheme, height=400)
    make(shown)
    by_text = {i.property("text"): i for i in named(shown.find("subject"), "lineText")}
    warn, error = by_text["smu1: slow answer"], by_text["smu1: no answer"]
    assert warn.property("color").name() == shown.window.property("warnColour").name()
    assert error.property("color").name() == shown.window.property("errorColour").name()
    plain = next(i for t, i in by_text.items() if t.startswith("Point"))
    assert plain.property("color").name() not in (
        warn.property("color").name(),
        error.property("color").name(),
    )


@pytest.mark.parametrize("scheme", SCHEMES)
def test_lines_are_chosen_with_the_keys_and_copied(
    show_window: Show, scheme: str
) -> None:
    from PySide6.QtCore import Qt

    shown = show_window(log_source(), scheme=scheme, height=400)
    make(shown)
    child_named(shown.find("subject"), "lines").forceActiveFocus(
        Qt.FocusReason.TabFocusReason
    )
    shown.key(Qt.Key.Key_Up)
    assert (
        shown.find("subject").property("selFrom"),
        shown.find("subject").property("selTo"),
    ) == (31, 31)
    shown.key(Qt.Key.Key_Up, Qt.KeyboardModifier.ShiftModifier)
    shown.key(Qt.Key.Key_Up, Qt.KeyboardModifier.ShiftModifier)
    assert (
        shown.find("subject").property("selFrom"),
        shown.find("subject").property("selTo"),
    ) == (29, 31)
    shown.key(Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier)
    copied = shown.window.property("copied").split("\n")
    assert len(copied) == 3
    assert copied[-1] == "14:03:01  smu1: no answer"
    assert copied[0].endswith("Point 29")
    shown.key(Qt.Key.Key_Down)
    assert (
        shown.find("subject").property("selFrom"),
        shown.find("subject").property("selTo"),
    ) == (30, 30)
    shown.key(Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
    assert (
        shown.find("subject").property("selFrom"),
        shown.find("subject").property("selTo"),
    ) == (0, 31)
    ring = child_named(shown.find("subject"), "logFocus")
    assert ring.isVisible()
    assert shown.warnings == []


@pytest.mark.parametrize("scheme", SCHEMES)
def test_nothing_is_copied_when_nothing_is_chosen(
    show_window: Show, scheme: str
) -> None:
    from PySide6.QtCore import Qt

    shown = show_window(log_source(), scheme=scheme, height=400)
    make(shown)
    child_named(shown.find("subject"), "lines").forceActiveFocus(
        Qt.FocusReason.TabFocusReason
    )
    shown.key(Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier)
    assert shown.window.property("copied") == ""


@pytest.mark.parametrize("spacing", SPACINGS)
@pytest.mark.parametrize("scheme", SCHEMES)
def test_a_long_log_line_wraps_inside_the_view(
    show_window: Show, widen_font: Callable[[int], None], scheme: str, spacing: int
) -> None:
    widen_font(spacing)
    source = f"""
    ListModel {{ id: lines
        Component.onCompleted: {{
            lines.append({{ time: "14:03:00", level: "error", source: "smu1", text: "{LONG} {LONG} {LONG}" }})
            log.model = lines
        }} }}
    AppLogView {{ id: log; objectName: "subject"; x: 20; y: 20; width: 400; height: 160 }}
    """
    shown = show_window(source, scheme=scheme, width=MIN_WIDTH, height=300)
    shown.settle()
    assert paints_outside(shown.find("subject")) == []


def test_a_long_log_line_is_read_whole(show_window: Show) -> None:
    source = f"""
    ListModel {{ id: lines
        Component.onCompleted: {{
            lines.append({{ time: "14:03:00", level: "error", source: "core", text: "short" }})
            lines.append({{ time: "14:03:01", level: "error", source: "core", text: "{LONG} {LONG} {LONG}" }})
            log.model = lines
        }} }}
    AppLogView {{ id: log; objectName: "subject"; x: 20; y: 20; width: 400; height: 220 }}
    """
    shown = show_window(source, width=MIN_WIDTH, height=300)
    shown.settle()
    short, long = sorted(
        named(shown.find("subject"), "lineText"), key=lambda i: len(i.property("text"))
    )
    assert short.property("truncated") is False and long.property("truncated") is False
    assert long.property("lineCount") > 1 and short.property("lineCount") == 1
    assert long.property("height") > short.property("height")


def test_a_plugin_row_tells_why_whole(show_window: Show) -> None:
    why = " / ".join(
        f"error: Distribution not found at file:///p/dist{i}" for i in range(8)
    )
    source = f"""
    AppPluginRow {{ objectName: "subject"; x: 20; y: 20; width: 560; title: "SR830"
        source: "Folder"; status: "error"; stateText: "Not ready"; why: "{why}" }}
    """
    shown = show_window(source, width=MIN_WIDTH, height=400)
    shown.settle()
    (label,) = named(shown.find("subject"), "pluginWhy")
    assert label.property("truncated") is False
    assert label.property("lineCount") > 3
    assert label.property("text") == why


# --- run row -------------------------------------------------------------------------------------

ROW = """
AppRunRow { objectName: "subject"; x: 20; y: 20; width: @W@
    when: "2026-11-29 14:02"; experiment: "@EXP@"; runName: "S12"; sample: "A-07"
    parameters: "@PAR@"; points: "81"; duration: "01:04"
    outcome: "@END@"; outcomeText: "@WORD@"
    tags: [@TAGS@] }
"""

OUTCOMES = {
    "done": ("Done", '{ text: "Simulated", tone: "neutral" }'),
    "stopped": ("Stopped", '{ text: "Simulated", tone: "neutral" }'),
    "failed": ("Failed", '{ text: "Simulated", tone: "neutral" }'),
    "interrupted": ("Interrupted", ""),
    "notsafe": (
        "NOT safe",
        '{ text: "Simulated", tone: "neutral" }, { text: "No limits", tone: "warning" }',
    ),
}


def row_source(outcome: str, long: bool = False, width: int = 672) -> str:
    word, tags = OUTCOMES[outcome]
    text = LONG if long else "Transfer curve"
    return (
        ROW.replace("@W@", str(width))
        .replace("@EXP@", text)
        .replace("@PAR@", f"vds=0.1V {LONG}" if long else "vds=0.1V")
        .replace("@END@", outcome)
        .replace("@WORD@", word)
        .replace("@TAGS@", tags)
    )


def columns(shown: Any) -> list[tuple[str, float, float]]:
    from PySide6.QtCore import QPointF

    out = []
    for name in (
        "when",
        "experiment",
        "runName",
        "sample",
        "parameters",
        "points",
        "duration",
        "outcome",
    ):
        item = child_named(shown.find("subject"), name)
        left = item.mapToItem(shown.find("subject"), QPointF(0, 0)).x()
        out.append((name, left, left + item.width()))
    return out


@pytest.mark.parametrize("outcome", sorted(OUTCOMES))
@pytest.mark.parametrize("scheme", SCHEMES)
def test_a_run_row_shows_its_columns_and_how_it_ended(
    show_window: Show, scheme: str, outcome: str
) -> None:
    shown = show_window(row_source(outcome), scheme=scheme, width=MIN_WIDTH, height=200)
    shown.wait_images()
    subject = shown.find("subject")
    assert child_named(subject, "runName").property("text") == "S12"
    assert child_named(subject, "points").property("text") == "81"
    tag = child_named(subject, "outcomeTag")
    assert tag.isVisible() == (outcome != "done")
    assert subject.property("accessibleTitle").startswith(
        "2026-11-29 14:02, Transfer curve, S12"
    )
    assert paints_outside(subject) == []
    assert shown.warnings == []


@pytest.mark.parametrize("outcome", sorted(OUTCOMES))
@pytest.mark.parametrize("spacing", SPACINGS)
@pytest.mark.parametrize("scheme", SCHEMES)
def test_a_run_row_elides_without_overlap_at_the_minimum_width(
    show_window: Show,
    widen_font: Callable[[int], None],
    scheme: str,
    spacing: int,
    outcome: str,
) -> None:
    widen_font(spacing)
    shown = show_window(
        row_source(outcome, long=True), scheme=scheme, width=MIN_WIDTH, height=200
    )
    shown.wait_images()
    assert paints_outside(shown.find("subject")) == []
    cells = sorted(columns(shown), key=lambda c: c[1])
    for (a, _l1, right), (b, left, _r2) in zip(cells, cells[1:]):
        assert right <= left + 1, f"{a} overlaps {b}"
    assert (
        child_named(shown.find("subject"), "experiment").property("truncated") is True
    )


@pytest.mark.parametrize("scheme", SCHEMES)
def test_a_run_row_is_one_selectable_row_of_the_list(
    show_window: Show, scheme: str
) -> None:
    shown = show_window(row_source("done"), scheme=scheme, width=MIN_WIDTH, height=200)
    subject = shown.find("subject")
    assert subject.property("height") >= TARGET_HEIGHT
    ring = [i for i in walk(subject, "ring") if i.objectName() == "focusRing"][0]
    assert not ring.isVisible()
    shown.tab()
    ring = [
        i for i in walk(shown.find("subject"), "ring") if i.objectName() == "focusRing"
    ][0]
    assert ring.isVisible()


# --- queue row -----------------------------------------------------------------------------------

QUEUE = """
property int moved: 0
property int removed: 0
property int edited: 0
Column { x: 20; y: 20; width: 360; spacing: 8
    AppQueueRow { objectName: "subject"; width: parent.width; position: 2; experiment: "Transfer curve"
        parameters: "vds = 0.5 V"; tagText: "@TAG@"
        onMoveRequested: by => win.moved += by
        onRemoveRequested: win.removed++
        onEditRequested: win.edited++ }
    AppButton { objectName: "other"; text: "Add to queue" }
}
"""


@pytest.mark.parametrize("scheme", SCHEMES)
def test_a_queue_row_shows_its_keys_only_while_it_has_the_keyboard(
    show_window: Show, scheme: str
) -> None:
    shown = show_window(QUEUE.replace("@TAG@", "next"), scheme=scheme, height=300)
    assert child_named(shown.find("subject"), "tag").isVisible()
    assert child_named(shown.find("subject"), "position").property("text") == "2"
    keys = child_named(shown.find("subject"), "keysLine")
    assert not keys.isVisible()
    height = shown.find("subject").property("height")
    shown.tab()
    shown.grab()
    assert child_named(shown.find("subject"), "keysLine").isVisible()
    assert shown.find("subject").property("height") > height
    shown.tab()
    assert not child_named(shown.find("subject"), "keysLine").isVisible()
    assert shown.warnings == []


@pytest.mark.parametrize("scheme", SCHEMES)
def test_a_queue_row_without_a_tag_has_no_tag(show_window: Show, scheme: str) -> None:
    shown = show_window(QUEUE.replace("@TAG@", ""), scheme=scheme, height=300)
    assert not child_named(shown.find("subject"), "tag").isVisible()


@pytest.mark.parametrize("scheme", SCHEMES)
def test_a_queue_row_asks_to_move_remove_and_edit(
    show_window: Show, scheme: str
) -> None:
    from PySide6.QtCore import Qt

    alt = Qt.KeyboardModifier.AltModifier
    shown = show_window(QUEUE.replace("@TAG@", "next"), scheme=scheme, height=300)
    shown.tab()
    shown.key(Qt.Key.Key_Up, alt)
    shown.key(Qt.Key.Key_Up, alt)
    shown.key(Qt.Key.Key_Down, alt)
    assert shown.window.property("moved") == -1
    shown.key(Qt.Key.Key_Up)  # plain arrows are the list's, not the row's
    shown.key(Qt.Key.Key_Down)
    assert shown.window.property("moved") == -1
    shown.key(Qt.Key.Key_Delete)
    assert shown.window.property("removed") == 1
    shown.key(Qt.Key.Key_Return)
    assert shown.window.property("edited") == 1
    shown.click(child_named(shown.find("subject"), "editLink"))
    assert shown.window.property("edited") == 2


@pytest.mark.parametrize("spacing", SPACINGS)
@pytest.mark.parametrize("scheme", SCHEMES)
def test_a_long_queue_row_stays_inside(
    show_window: Show, widen_font: Callable[[int], None], scheme: str, spacing: int
) -> None:
    widen_font(spacing)
    source = f"""
    AppQueueRow {{ objectName: "subject"; x: 20; y: 20; width: 360; position: 12; experiment: "{LONG}"
        parameters: "{LONG} {LONG}"; tagText: "next" }}
    """
    shown = show_window(source, scheme=scheme, width=MIN_WIDTH, height=300)
    shown.tab()
    assert paints_outside(shown.find("subject")) == []
