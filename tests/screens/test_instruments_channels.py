"""The instruments' one section: each instrument's channels, with what each is wired to and its limits.

Saving goes through the instruments bridge; a limit out of range stays in its field with the reason; the keyboard
reaches every field, and the rows do not clip or overlap at the three sizes the app is designed for.
"""

from __future__ import annotations

from dataclasses import replace

import pytest
from nanoapp_core.errors import Refused
from nanoapp_sdk.problem import Problem
from PySide6.QtCore import Qt

from tests.bridges_support import until
from tests.harness.instruments import InstrumentsScreen, Make, ready, texts
from tools.fakes import instruments as instruments_fake

pytest_plugins = ("tests.bridges_support", "tests.harness.instruments")

SIZES = [(1024, 768), (1280, 800), (2560, 1440)]


def _opened(box) -> bool:
    return bool(box.property("listOpen"))


def _sent(screen: InstrumentsScreen, name: str) -> list[tuple]:
    return screen.live.called(name)


def test_each_channel_row_shows_its_label_and_its_limits(
    instruments_screen: Make,
) -> None:
    screen = ready(instruments_screen)
    assert [r.property("value") for r in screen.rows()] == ["smu1:a", "smu1:b"]
    assert [screen.wired(k).property("text") for k in ("smu1:a", "smu1:b")] == [
        "back gate",
        "drain",
    ]
    fields = screen.limits("smu1:a")
    assert [f.property("label") for f in fields] == [
        "Maximum voltage",
        "Current limit (compliance)",
        "Largest jump",
        "Wait between steps",
    ]
    assert fields[0].property("text") == "25"
    assert [f.property("unit") for f in fields] == ["V", "µA", "V", "s"]
    assert screen.limits("smu1:b")[0].property("text") == "1"


def test_a_label_typed_is_saved_when_the_box_is_left(instruments_screen: Make) -> None:
    screen = ready(instruments_screen)
    box = screen.wired("smu1:a")
    screen.type_into(box, "top gate")
    assert _sent(screen, "set_wired_to") == []
    screen.key(Qt.Key.Key_Tab)
    until(
        lambda: _sent(screen, "set_wired_to") == [("smu1", "a", "top gate")],
        what="the label saved",
    )


def test_an_empty_box_clears_the_label(instruments_screen: Make) -> None:
    screen = ready(instruments_screen)
    screen.focus_on(screen.field(screen.wired("smu1:b")))
    screen.key(Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
    screen.key(Qt.Key.Key_Delete)
    screen.key(Qt.Key.Key_Return)
    until(
        lambda: _sent(screen, "set_wired_to") == [("smu1", "b", "")],
        what="the label cleared",
    )


def test_the_combo_box_is_picked_from_by_the_keyboard(instruments_screen: Make) -> None:
    screen = ready(instruments_screen)
    box = screen.wired("smu1:a")
    screen.focus_on(screen.field(box))
    assert not _opened(box)
    screen.key(Qt.Key.Key_Down)
    until(lambda: _opened(box), what="the suggestions")
    assert instruments_fake.view().suggestions == ("drain", "gate", "probe")
    screen.key(Qt.Key.Key_Down)  # from "drain" (the first) to "gate"
    screen.key(Qt.Key.Key_Return)
    until(lambda: not _opened(box), what="the list closed")
    assert box.property("text") == "gate"
    until(
        lambda: _sent(screen, "set_wired_to") == [("smu1", "a", "gate")],
        what="the pick saved",
    )


def test_escape_closes_the_list_and_keeps_the_text(instruments_screen: Make) -> None:
    screen = ready(instruments_screen)
    box = screen.wired("smu1:a")
    screen.focus_on(screen.field(box))
    screen.key(Qt.Key.Key_Down)
    until(lambda: _opened(box), what="the suggestions")
    screen.key(Qt.Key.Key_Escape)
    until(lambda: not _opened(box), what="the list closed")
    assert box.property("text") == "back gate"
    assert _sent(screen, "set_wired_to") == []


def test_tab_reaches_every_field_of_every_channel(instruments_screen: Make) -> None:
    screen = ready(instruments_screen)
    screen.focus_on(screen.handle("instruments.grid").item())
    wanted = []
    for key in ("smu1:a", "smu1:b"):
        wanted += [screen.field(screen.wired(key)).item()]
        wanted += [screen.field(f).item() for f in screen.limits(key)]
        wanted += [screen.field(screen.row(key).part("setRow.setField")).item()]
        wanted += [screen.row(key).part("setRow.setButton").item()]
    reached = []
    for _ in range(len(wanted)):
        screen.key(Qt.Key.Key_Tab)
        reached.append(screen.shown.window.activeFocusItem())
    assert [id(i) for i in reached] == [id(i) for i in wanted]


def test_a_limit_typed_is_saved_through_the_bridge(instruments_screen: Make) -> None:
    screen = ready(instruments_screen)
    screen.type_into(screen.limits("smu1:a")[0], "30")
    screen.key(Qt.Key.Key_Return)
    until(
        lambda: (
            _sent(screen, "set_channel_limit") == [("smu1", "a", "max_voltage", "30")]
        ),
        what="the limit saved",
    )


def test_a_limit_out_of_range_stays_in_its_field_with_the_reason(
    instruments_screen: Make,
) -> None:
    screen = ready(instruments_screen)
    problem = Problem("invalid", {"reason": "too-large", "max": 60.0})
    screen.live.refuse["set_channel_limit"] = Refused(problem)
    wait = screen.limits("smu1:b")[3]
    screen.type_into(wait, "100")
    screen.key(Qt.Key.Key_Return)
    until(lambda: wait.property("errorText") != "", what="the reason in the field")
    assert wait.property("text") == "100"
    assert not screen.shown_at("banners.messageBanner")
    # Esc brings the good value back and forgets the refusal
    screen.key(Qt.Key.Key_Escape)
    until(lambda: wait.property("errorText") == "", what="the refusal gone")
    assert wait.property("text") == "0.3"


def test_the_instruments_wiring_is_the_one_the_bridge_shows(
    instruments_screen: Make,
) -> None:
    view = instruments_fake.view()
    blank = instruments_fake.instrument(
        wired_to=(),
        channel_limits=(
            ("a", instruments_fake.BLANK_CHANNEL),
            ("b", instruments_fake.BLANK_CHANNEL),
        ),
    )
    screen = ready(instruments_screen, replace(view, instruments=(blank,)))
    assert [screen.wired(k).property("text") for k in ("smu1:a", "smu1:b")] == ["", ""]
    # an empty box names the channel, and shows the kind's default (with an SI prefix) in the limits
    assert screen.wired("smu1:a").property("placeholderText") == "a"
    assert [f.property("placeholderText") for f in screen.limits("smu1:a")] == [
        "200 V",
        "1 µA",
        "–",
        "–",
    ]
    assert texts(screen.limits("smu1:a")) == ["", "", "", ""]


@pytest.mark.parametrize("size", SIZES, ids=lambda s: f"{s[0]}x{s[1]}")
def test_the_channel_rows_do_not_clip_or_overlap(
    instruments_screen: Make, size: tuple[int, int]
) -> None:
    screen = ready(instruments_screen)
    window = screen.shown.window
    window.resize(*size)
    screen.shown.wait_until(lambda: window.width() == size[0], "the size")
    screen.shown.settle()
    boxes = []
    for key in ("smu1:a", "smu1:b"):
        row = screen.row(key).item()
        parts = [screen.wired(key)] + screen.limits(key)
        for part in parts:
            item = part.item()
            top_left = item.mapToItem(row, 0, 0)
            boxes.append((key, top_left.x(), top_left.y(), item.width(), item.height()))
            assert top_left.x() >= 0
            assert top_left.x() + item.width() <= row.width() + 1, (key, size)
            assert item.width() >= 100, (key, size)
    for i, a in enumerate(boxes):
        for b in boxes[i + 1 :]:
            if a[0] != b[0]:
                continue
            apart = (
                a[1] + a[3] <= b[1] + 1
                or b[1] + b[3] <= a[1] + 1
                or a[2] + a[4] <= b[2] + 1
                or b[2] + b[4] <= a[2] + 1
            )
            assert apart, (a, b, size)
