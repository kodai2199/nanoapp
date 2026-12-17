"""The form's new inputs on the experiment page (M9.1, B1), drawn and used by keys and mouse: check
boxes of a multi-select, a slider beside a number, arrows with a step, a bool as a switch. The
series dialog leaves a multi-select out. Fake control; the checks are the real core's."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QPointF, Qt
from PySide6.QtTest import QTest

from tests.bridges_support import until
from tests.harness.experiments import ExperimentsScreen, Make
from tests.harness.items import Handle
from tests.harness.page import PageScreen, form_offer, open_page

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.instruments",
    "tests.harness.experiments",
)

PARAMS: tuple[dict[str, Any], ...] = (
    {"name": "q", "label": "Quantities", "type": "list[str]", "choices": ["X", "Y", "R", "theta"],
     "choice_labels": {"theta": "θ"}, "default": ["X"], "min": 1, "max": 2},
    {"name": "amp", "label": "Amplitude", "type": "float", "unit": "V", "default": 1.0,
     "min": 0.0, "max": 10.0, "slider": "linear"},
    {"name": "pts", "label": "Points", "type": "int", "default": 20, "min": 1, "max": 100,
     "slider": "linear"},
    {"name": "wait", "label": "Wait", "type": "float", "unit": "s", "default": 0.13,
     "min": 0.0, "max": 1.0, "step": 0.1},
    {"name": "plain", "label": "Repeats", "type": "int", "default": 3, "min": 0},
    {"name": "fast", "label": "Fast sweep", "type": "bool", "default": False},
    {"name": "mode", "label": "Mode", "type": "str", "choices": ["a", "b"], "default": "a"},
)  # fmt: skip
Q, AMP, PTS, WAIT, PLAIN, FAST, MODE = range(7)


def opened(make: Make) -> tuple[ExperimentsScreen, PageScreen]:
    offer = form_offer("Inputs", parameters=PARAMS)
    screen = make((offer,), real_open=True)
    page = open_page(screen, offer.ref)
    page.screen.shown.grab()
    page.screen.shown.settle()
    return screen, page


def made(page: PageScreen, index: int, part: str = "") -> Handle:
    return page.fields()[index].part("made" + (f".{part}" if part else ""))


def values(page: PageScreen) -> dict[str, Any]:
    return dict(page.run.values)


def boxes(page: PageScreen) -> list[Handle]:
    return made(page, Q, "boxes").all()


def text_of(page: PageScreen, index: int) -> str:
    return str(page.fields()[index].part("input").property("text"))


def type_in(screen: ExperimentsScreen, page: PageScreen, index: int, text: str) -> None:
    screen.type_into(page.fields()[index].part("input"), text)
    screen.shown.settle()


def test_check_boxes_tick(experiments_screen: Make) -> None:
    screen, page = opened(experiments_screen)
    found = boxes(page)
    assert [str(b.property("text")) for b in found] == ["X", "Y", "R", "θ"]
    assert [b.property("checked") for b in found] == [True, False, False, False]
    screen.click(found[2])  # by mouse
    until(lambda: values(page)["q"] == ["X", "R"], what="R ticked")
    screen.focus_on(found[3].item())  # by key: at most two, so it says so
    screen.shown.key(Qt.Key.Key_Space)
    until(lambda: values(page)["q"] == ["X", "R", "theta"], what="theta ticked")
    until(lambda: "q" in page.run.problems, what="too many")
    screen.shown.settle()
    assert page.parameter_texts("errorLine") == ["Tick at most 2"]
    screen.click(found[0])
    screen.click(found[2])
    until(lambda: values(page)["q"] == ["theta"], what="back to one")
    assert [b.property("checked") for b in boxes(page)] == [False, False, False, True]
    screen.click(boxes(page)[3])  # none ticked: one is needed
    until(lambda: values(page)["q"] == [], what="none ticked")
    until(lambda: "q" in page.run.problems, what="too few")
    screen.shown.settle()
    assert page.parameter_texts("errorLine") == ["Tick at least 1"]
    assert not page.run.canStart


def test_slider_and_field_in_step(experiments_screen: Make) -> None:
    screen, page = opened(experiments_screen)
    slider, field = made(page, AMP, "slider"), page.fields()[AMP].part("input")
    assert slider.property("number") == 1.0 and text_of(page, AMP) == "1"
    # dragging writes the field (and the form): the right end is the maximum
    item = slider.item()
    window = screen.shown.window
    start = item.mapToScene(QPointF(item.width() * 0.05, item.height() / 2)).toPoint()
    end = item.mapToScene(QPointF(item.width() * 0.99, item.height() / 2)).toPoint()
    QTest.mousePress(
        window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, start
    )
    QTest.mouseMove(window, end)
    QTest.mouseRelease(
        window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, end
    )
    until(lambda: float(values(page)["amp"]) > 9.0, what="the slider dragged")
    assert float(text_of(page, AMP)) == float(values(page)["amp"])
    # typing moves the slider once the value is valid
    type_in(screen, page, AMP, "2.5")
    until(lambda: slider.property("number") == 2.5, what="the slider follows")
    type_in(
        screen, page, AMP, "55"
    )  # out of range: the slider holds at its end, the field says so
    until(lambda: slider.property("position") == 1.0, what="the slider at the end")
    until(lambda: "amp" in page.run.problems, what="the out of range value flagged")
    assert field.property("text") == "55"
    # a whole number's slider moves by one
    pts = made(page, PTS, "slider")
    assert pts.property("step") == 1


def test_typed_value_not_rounded(experiments_screen: Make) -> None:
    screen, page = opened(experiments_screen)
    type_in(screen, page, AMP, "3.14159")
    until(lambda: values(page)["amp"] == "3.14159", what="typed value kept")
    screen.shown.settle()
    assert (
        text_of(page, AMP) == "3.14159"
    )  # the slider's own positions never write back
    assert abs(made(page, AMP, "slider").property("number") - 3.14159) < 1e-9
    type_in(screen, page, PTS, "37")
    until(lambda: values(page)["pts"] == "37", what="a whole number")
    assert made(page, PTS, "slider").property("number") == 37


def arrow(page: PageScreen, index: int, which: str) -> Handle:
    """The up or down arrow of a number field (a repeater of two, not shown without a step)."""
    return (
        page.fields()[index]
        .part("made.numberField.arrows")
        .at(0 if which == "up" else 1)
    )


def test_arrows_keys_step_and_clamp(experiments_screen: Make) -> None:
    screen, page = opened(experiments_screen)
    assert arrow(page, WAIT, "up").shown() and arrow(page, WAIT, "down").shown()
    screen.click(arrow(page, WAIT, "up"))  # 0.13 and one step: 0.23, not snapped to 0.2
    until(lambda: values(page)["wait"] == "0.23", what="one step up")
    screen.focus_on(page.fields()[WAIT].part("input").item())
    screen.shown.key(Qt.Key.Key_Up)
    screen.shown.key(Qt.Key.Key_Up)
    until(
        lambda: values(page)["wait"] == "0.43", what="two steps by key"
    )  # 0.23 + 0.1 + 0.1
    screen.shown.key(Qt.Key.Key_Down)
    until(lambda: values(page)["wait"] == "0.33", what="a step down")
    for _ in range(4):
        screen.shown.key(Qt.Key.Key_Down)
    until(lambda: values(page)["wait"] == "0", what="stops at the minimum")
    screen.shown.key(Qt.Key.Key_Down)
    screen.shown.settle()
    assert values(page)["wait"] == "0"
    type_in(screen, page, WAIT, "0.95")  # typed values stay free
    screen.focus_on(page.fields()[WAIT].part("input").item())
    screen.shown.key(Qt.Key.Key_Up)
    until(lambda: values(page)["wait"] == "1", what="stops at the maximum")
    assert page.parameter_texts("errorLine") == []


def test_no_arrows_without_step(experiments_screen: Make) -> None:
    screen, page = opened(experiments_screen)
    assert arrow(page, WAIT, "up").shown()  # the one with a step has them, this one not
    assert (
        not arrow(page, PLAIN, "up").shown() and not arrow(page, PLAIN, "down").shown()
    )
    screen.focus_on(page.fields()[PLAIN].part("input").item())
    screen.shown.key(Qt.Key.Key_Up)
    screen.shown.settle()
    assert values(page)["plain"] == "3"  # the key moves nothing without a step


def test_bool_is_a_switch_on_experiment_page(experiments_screen: Make) -> None:
    screen, page = opened(experiments_screen)
    fast = page.fields()[FAST].part("input")
    assert str(fast.item().metaObject().className()).startswith("AppSwitch")
    assert fast.property("label") == "Fast sweep" and fast.property("checked") is False
    # the two-button "Off | label" row is gone; a choice of two options still draws its buttons
    assert str(
        page.fields()[MODE].part("input").item().metaObject().className()
    ).startswith("AppSegmented")
    screen.click(fast)
    until(lambda: values(page)["fast"] is True, what="switched on")
    screen.focus_on(fast.item())
    screen.shown.key(Qt.Key.Key_Space)
    until(lambda: values(page)["fast"] is False, what="switched off by key")


def test_series_dialog_leaves_out_multi(experiments_screen: Make) -> None:
    screen, page = opened(experiments_screen)
    button = page.visible("form.addSeriesButton")
    button.item().forceActiveFocus(Qt.FocusReason.TabFocusReason)
    screen.shown.settle()
    screen.shown.key(Qt.Key.Key_Return)
    until(
        lambda: page.handle("dialogs.seriesDialog").property("opened"),
        what="the series dialog",
    )
    names = [
        str(m["value"])
        for m in page.handle("dialogs.seriesDialog.parameterBox")
        .property("model")
        .toVariant()
    ]
    assert names == ["amp", "pts", "wait", "plain"]  # numbers only: not q, fast or mode
