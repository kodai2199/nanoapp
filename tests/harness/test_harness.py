"""The screen harness itself (`tests/harness/screen.py`), on a tiny inline QML component: a handle
path resolves through declared properties, an undeclared one falls back to its objectName and
says so, keys go in the order given, and a wait that runs out says what it waited for."""

from __future__ import annotations

from collections.abc import Callable, Iterator

import pytest
from PySide6.QtCore import Qt

from tests.conftest import ShownWindow
from tests.harness import screen as harness
from tests.harness.screen import Screen

Failed = pytest.fail.Exception

# `tiny` declares `form` and `form` declares `nameField` and `addButton`; `extra` and `hidden` are declared by nobody.
TINY = """
    Item {
        id: tiny
        objectName: "tiny"
        anchors.fill: parent
        readonly property alias form: formItem
        readonly property Item cards: cardRepeater
        readonly property Item rows: rowList
        property string seen: ""
        focus: true
        Keys.onPressed: (event) => seen += event.key + ","
        Component.onCompleted: forceActiveFocus()
        Item {
            id: formItem
            objectName: "form"
            readonly property alias nameField: nameItem
            readonly property alias addButton: addItem
            Item { id: nameItem; objectName: "nameField"; width: 20; height: 10 }
            Item { id: addItem; objectName: "addButton"; width: 20; height: 10; y: 20 }
            Item { objectName: "hidden"; width: 20; height: 10; y: 30 }
        }
        Item { objectName: "extra"; width: 20; height: 10; y: 40 }
        Repeater {
            id: cardRepeater
            model: 3
            Item {
                required property int index
                property string title: "card " + index
                width: 5; height: 5; visible: index !== 2
            }
        }
        ListView {
            id: rowList
            width: 50; height: 50; model: 2
            delegate: Item { required property int index; property int n: index * 10; width: 5; height: 5 }
        }
    }
"""


class Tiny(Screen):
    root_name = "tiny"


@pytest.fixture
def tiny(show_window: Callable[..., ShownWindow]) -> Iterator[Tiny]:
    before = set(harness.FALLBACKS)
    screen = Tiny(show_window(TINY))
    screen.wait(lambda: screen.focus_name() == "tiny", "the focus on tiny")
    yield screen
    harness.FALLBACKS.intersection_update(
        before
    )  # a test here never leaves a use behind


def test_a_declared_path_resolves_through_the_properties(tiny: Tiny) -> None:
    assert tiny.handle("form").property("objectName") == "form"
    assert tiny.handle("form.nameField").property("objectName") == "nameField"
    assert tiny.handle("form.addButton") == tiny.find("addButton")
    assert harness.FALLBACKS == set()


def test_a_handle_is_found_again_on_every_use(tiny: Tiny) -> None:
    field = tiny.handle("form.nameField")
    assert field.property("y") == 0
    tiny.find("nameField").setProperty("y", 7)
    assert field.property("y") == 7


def test_an_undeclared_name_falls_back_to_its_objectName_and_is_recorded(
    tiny: Tiny,
) -> None:
    assert tiny.handle("extra").property("y") == 40
    assert ("Tiny", "extra") in harness.FALLBACKS


def test_a_fallback_inside_a_declared_path_is_recorded_with_the_whole_path(
    tiny: Tiny,
) -> None:
    assert tiny.handle("form.hidden").property("y") == 30
    assert ("Tiny", "form.hidden") in harness.FALLBACKS


def test_a_path_to_nothing_fails_with_what_it_looked_for(tiny: Tiny) -> None:
    with pytest.raises(
        Failed, match="no property or object 'nowhere' in 'form.nowhere'"
    ):
        tiny.handle("form.nowhere").item()
    assert not tiny.handle("nowhere").exists()


def test_press_sends_the_keys_in_the_order_given(tiny: Tiny) -> None:
    tiny.press(Qt.Key.Key_C, Qt.Key.Key_A, Qt.Key.Key_B)
    keys = [int(k) for k in str(tiny.find("tiny").property("seen")).split(",") if k]
    assert keys == [Qt.Key.Key_C.value, Qt.Key.Key_A.value, Qt.Key.Key_B.value]


def test_press_takes_a_key_and_modifier_pair_as_a_chord(tiny: Tiny) -> None:
    tiny.press((Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier), Qt.Key.Key_B)
    keys = [int(k) for k in str(tiny.find("tiny").property("seen")).split(",") if k]
    # the Ctrl key goes down first, then A with it held, then B alone
    assert keys == [Qt.Key.Key_Control.value, Qt.Key.Key_A.value, Qt.Key.Key_B.value]


def test_a_wait_that_runs_out_says_what_it_waited_for(tiny: Tiny) -> None:
    with pytest.raises(Failed, match="timeout after 50 ms: the thing that never comes"):
        tiny.wait(lambda: False, "the thing that never comes", timeout=50)
    tiny.wait(lambda: True, "what is already so")


def test_a_repeater_delegate_is_reached_by_index(tiny: Tiny) -> None:
    cards = tiny.handle("cards")
    assert cards.count() == 3
    assert cards.at(1).property("title") == "card 1"
    assert not cards.at(5).exists()
    assert tiny.handle("cards").at(0) != tiny.handle("cards").at(1)


def test_a_delegate_is_found_by_a_property_match(tiny: Tiny) -> None:
    cards = tiny.handle("cards")
    assert cards.where(title="card 2").property("index") == 2
    assert not cards.where(title="card 9").exists()
    assert cards.where(title="card 2") == cards.at(2)


def test_a_list_view_gives_its_delegates_the_same_way(tiny: Tiny) -> None:
    rows = tiny.handle("rows")
    assert rows.count() == 2
    assert rows.at(1).property("n") == 10
    assert rows.where(n=0) == rows.at(0)


def test_shown_says_there_and_visible(tiny: Tiny) -> None:
    cards = tiny.handle("cards")
    assert cards.at(0).shown()
    assert not cards.at(2).shown()  # there, but hidden
    assert not cards.at(7).shown()  # not there


def test_a_part_is_reached_by_its_declared_path(tiny: Tiny) -> None:
    form = tiny.handle("form")
    assert form.part("nameField").property("y") == 0
    assert tiny.handle("form").part("addButton") == tiny.handle("form.addButton")
    assert not form.part("nowhere").exists()
