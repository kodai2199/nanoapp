"""`AppActions`: the keys of a place and the hints that tell them, declared once (M8.0.1, stage I).
A hint exists only as an action's, and an action's key has a hint or says where else it is told."""

from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt

from tests.harness.screen import ctrl_cap
from tests.screens.test_screens import Start, ctrl, keys, open_state

pytest_plugins = ("tests.bridges_support",)

PLACE = """
    Item {
        id: place
        objectName: "place"
        anchors.fill: parent
        focus: true
        property int newOnes: 0
        property int finds: 0
        property int stops: 0
        property bool fresh: true
        property string how: "list"
        property alias kitEnabled: kit.enabled
        readonly property var hintsNow: kit.hints
        readonly property var problemsNow: kit.problems
        Keys.onPressed: event => { event.accepted = kit.handle(event) }
        AppActions {
            id: kit
            set: place.how
            actions: [
                { id: "new", key: "Ctrl+N", label: "new thing", enabled: place.fresh, run: () => place.newOnes++ },
                { id: "find", key: "F3", label: "find", run: () => place.finds++ },
                { id: "stop", key: "Ctrl+.", label: "stop", global: true, run: () => place.stops++ },
                { id: "back", key: "Esc", label: "back", run: () => {} },
                { id: "quiet", key: "Ctrl+Q", silent: true, run: () => {} }
            ]
            sets: ({
                "list": [{ keys: ["Up", "Down"], label: "move", by: "the list" }, "new", "find", "back", "stop"],
                "bare": ["back"]
            })
        }
    }
"""


def place(show_window: Callable[..., Any]) -> tuple[Any, Any]:
    shown = show_window(PLACE)
    return shown, shown.find("place")


def test_a_hint_is_made_from_its_action(show_window: Callable[..., Any]) -> None:
    _shown, item = place(show_window)
    hints = item.property("hintsNow").toVariant()
    assert [h["label"] for h in hints] == ["move", "new thing", "find", "back", "stop"]
    assert hints[1]["keys"] == [ctrl_cap("N")]
    assert hints[2]["keys"] == ["F3"]
    assert hints[4]["keys"] == [ctrl_cap(".")]


def test_an_action_that_is_off_has_no_hint_and_no_key(
    show_window: Callable[..., Any],
) -> None:
    shown, item = place(show_window)
    item.setProperty("fresh", False)
    shown.settle()
    hints = item.property("hintsNow").toVariant()
    assert "new thing" not in [h["label"] for h in hints]
    shown.key(Qt.Key.Key_N, Qt.KeyboardModifier.ControlModifier)
    assert item.property("newOnes") == 0
    item.setProperty("fresh", True)
    shown.settle()
    shown.key(Qt.Key.Key_N, Qt.KeyboardModifier.ControlModifier)
    assert item.property("newOnes") == 1


def test_the_hinted_key_runs_the_action(show_window: Callable[..., Any]) -> None:
    shown, item = place(show_window)
    shown.key(Qt.Key.Key_F3)
    assert item.property("finds") == 1
    # A modifier the key was not declared with is another key.
    shown.key(Qt.Key.Key_F3, Qt.KeyboardModifier.ControlModifier)
    assert item.property("finds") == 1


def test_a_global_action_works_without_the_host_key_handler(
    show_window: Callable[..., Any],
) -> None:
    shown, item = place(show_window)
    shown.key(Qt.Key.Key_Period, Qt.KeyboardModifier.ControlModifier)
    shown.wait_until(lambda: item.property("stops") == 1, "the global key did not run")


def test_a_disabled_kit_runs_nothing(show_window: Callable[..., Any]) -> None:
    shown, item = place(show_window)
    item.setProperty("kitEnabled", False)
    shown.key(Qt.Key.Key_F3)
    assert item.property("finds") == 0


PAGE = """
    Item {
        id: page
        objectName: "page"
        anchors.fill: parent
        focus: true
        property var log: []
        property bool picked: false
        readonly property var hintsNow: kit.hints
        readonly property var problemsNow: kit.problems
        Keys.onPressed: event => { event.accepted = kit.handle(event) }
        AppActions {
            id: outer
            actions: [
                { id: "back", key: "Esc", silent: true, run: () => {} },
                { id: "s1", key: "1", silent: true, run: () => {} },
                { id: "s2", key: "2", silent: true, run: () => {} }
            ]
        }
        AppActions {
            id: kit
            inherit: outer
            set: "x"
            actions: [
                { id: "start", key: "Ctrl+Return", silent: true, run: () => page.log.push("start") },
                { id: "queue", key: "Ctrl+Shift+Return", silent: true, run: () => page.log.push("queue") },
                { id: "all", key: "A", label: "all", run: () => page.log.push("all") },
                { id: "analyse", key: "Shift+A", label: "analyse", run: () => page.log.push("analyse") },
                { id: "compare", key: "C", label: "compare", enabled: page.picked, shown: true, run: () => page.log.push("compare") }
            ]
            sets: ({ "x": [{ ids: ["back"], label: "up" }, "all", "analyse", "compare", { ids: ["s1", "s2"], label: "sections" }] })
        }
    }
"""


def test_a_set_names_the_actions_of_the_window_around_under_its_own_label(
    show_window: Callable[..., Any],
) -> None:
    shown = show_window(PAGE)
    item = shown.find("page")
    assert item.property("problemsNow").toVariant() == []
    hints = item.property("hintsNow").toVariant()
    assert [h["label"] for h in hints] == [
        "up",
        "all",
        "analyse",
        "compare",
        "sections",
    ]
    assert hints[0]["keys"] == [hints[0]["keys"][0]]
    assert hints[4]["keys"] == ["1", "2"]


def test_shift_counts_only_when_the_key_names_it_and_enter_is_return(
    show_window: Callable[..., Any],
) -> None:
    shown = show_window(PAGE)
    item = shown.find("page")
    ctrl_mod = Qt.KeyboardModifier.ControlModifier
    shift = Qt.KeyboardModifier.ShiftModifier
    shown.key(Qt.Key.Key_A)
    shown.key(Qt.Key.Key_A, shift)
    shown.key(Qt.Key.Key_Return, ctrl_mod)
    shown.key(Qt.Key.Key_Enter, ctrl_mod)
    shown.key(Qt.Key.Key_Return, ctrl_mod | shift)
    # "C" is told even when it does not work: a key that is off passes.
    shown.key(Qt.Key.Key_C)
    assert list(item.property("log").toVariant()) == [
        "all",
        "analyse",
        "start",
        "start",
        "queue",
    ]
    assert "compare" in [h["label"] for h in item.property("hintsNow").toVariant()]


def test_the_declaration_has_one_problem_per_orphan(
    show_window: Callable[..., Any],
) -> None:
    _shown, item = place(show_window)
    # "quiet" is silent; "bare" shows only "back": the others are in "list".
    assert item.property("problemsNow").toVariant() == []


BROKEN = """
    AppActions {
        id: kit
        objectName: "kit"
        actions: [
            { id: "a", key: "F3", label: "a", run: () => {} },
            { id: "b", key: "F4", label: "b", run: () => {} },
            { id: "c", label: "c", run: () => {} }
        ]
        sets: ({ "x": ["a", "ghost", { keys: ["Up"], label: "move" }] })
    }
"""


def test_a_hint_without_an_action_and_a_key_without_a_hint_are_problems(
    load_qml: Callable[..., Any],
) -> None:
    kit = load_qml("import QtQuick\nimport NanoApp.Controls\n" + BROKEN)
    found = kit.property("problems").toVariant()
    assert "x: no action ghost" in found
    assert "x: 'move' says no list handles it" in found
    assert "b: its key F4 is in no hint" in found
    assert "c: no key or nothing to run" in found
    assert len(found) == 4


# The app's own declaration is the one that counts: every set the window can be in.
MAIN = (
    Path(__file__).resolve().parent.parent.parent
    / "src"
    / "nanoapp"
    / "qml"
    / "NanoApp"
)


def test_no_screen_declares_a_hint_outside_the_kit() -> None:
    """A hint literal (`keys:` with `label:`) is the keys of a list or a widget that handles them
    itself, and says so (`by:`); a key of an action is told from the action (`ids:` or its id)."""
    pattern = re.compile(r"\{\s*keys:[^}]*\}")
    found = []
    for path in MAIN.rglob("*.qml"):
        if path.name in ("AppActions.qml", "Gallery.qml"):
            continue
        for literal in pattern.findall(path.read_text(encoding="utf-8")):
            if "label:" in literal and "by:" not in literal:
                found.append(f"{path.relative_to(MAIN).as_posix()}: {literal}")
    assert found == [], f"hint literals that no list handles: {found}"


def test_the_window_files_declare_only_list_owned_hint_literals() -> None:
    """In the window's own files a hint literal is a `{keys, label, by}` entry of a list that
    handles its keys itself; every other hint is made by `AppActions` from an action."""
    pattern = re.compile(r"\{\s*keys:[^}]*\}")
    for name in ("Main.qml", "WindowShell.qml", "WindowActions.qml", "Overlays.qml"):
        path = MAIN / "Screens" / name
        for literal in pattern.findall(path.read_text(encoding="utf-8")):
            if "label:" in literal:
                assert "by:" in literal, f"{name}: {literal}"


def test_the_windows_hints_are_made_from_its_actions(start_app: Start) -> None:
    key, _ = keys()
    app = start_app()
    kit = app.find("windowActions")
    assert kit.property("problems").toVariant() == []
    hints = kit.property("hints").toVariant()
    assert [h["label"] for h in hints] == ["new user", "find"]  # the welcome
    assert [h["keys"] for h in hints] == [[ctrl_cap("U")], [ctrl_cap("F")]]
    ctrl(app, key.Key_U)  # the hinted key does what it says
    app.wait_until(lambda: open_state(app, "newUserDialog"), "the new user dialog")


STRICT = """
Item {
    id: page
    objectName: "page"
    anchors.fill: parent
    focus: true
    property var log: []
    readonly property var problemsNow: kit.problems
    Keys.onPressed: event => { event.accepted = kit.handle(event) }
    AppActions {
        id: kit
        set: "x"
        actions: [
            { id: "pause", key: "Space", label: "pause", run: () => page.log.push("pause") },
            { id: "start", key: "Ctrl+Return", label: "start", run: () => page.log.push("start") },
            { id: "queue", key: "Ctrl+Shift+Return", label: "queue", enabled: false, shown: true, run: () => page.log.push("queue") },
            { id: "stop", key: "Ctrl+.", label: "stop", run: () => page.log.push("stop") },
            { id: "go", key: "Enter", label: "go", run: () => page.log.push("go") }
        ]
        sets: ({ "x": ["pause", "start", "queue", "stop", "go"] })
    }
}
"""


def test_shift_counts_for_space_and_not_for_punctuation(
    show_window: Callable[..., Any],
) -> None:
    shown = show_window(STRICT)
    item = shown.find("page")
    shift = Qt.KeyboardModifier.ShiftModifier
    shown.key(Qt.Key.Key_Space, shift)
    assert list(item.property("log").toVariant()) == []
    shown.key(Qt.Key.Key_Space)
    shown.key(Qt.Key.Key_Period, Qt.KeyboardModifier.ControlModifier | shift)
    assert list(item.property("log").toVariant()) == ["pause", "stop"]


def test_a_disabled_shift_action_absorbs_its_key(
    show_window: Callable[..., Any],
) -> None:
    shown = show_window(STRICT)
    item = shown.find("page")
    ctrl_mod = Qt.KeyboardModifier.ControlModifier
    shift = Qt.KeyboardModifier.ShiftModifier
    shown.key(Qt.Key.Key_Return, ctrl_mod | shift)
    assert list(item.property("log").toVariant()) == []
    shown.key(Qt.Key.Key_Return, ctrl_mod)
    assert list(item.property("log").toVariant()) == ["start"]


def test_enter_is_a_key_name_and_an_unreadable_name_is_a_problem(
    show_window: Callable[..., Any], load_qml: Callable[..., Any]
) -> None:
    shown = show_window(STRICT)
    item = shown.find("page")
    assert item.property("problemsNow").toVariant() == []
    shown.key(Qt.Key.Key_Return)
    shown.key(Qt.Key.Key_Enter)
    assert list(item.property("log").toVariant()) == ["go", "go"]
    kit = load_qml(
        "import QtQuick\nimport NanoApp.Controls\n"
        'AppActions { objectName: "kit"; set: "x"; actions: ['
        '{ id: "a", key: "Ctrl+Bogus", silent: true, run: () => {} }]; '
        'sets: ({ "x": [] }) }'
    )
    assert kit.property("problems").toVariant() == [
        "a: its key Ctrl+Bogus is not a key"
    ]


SHARED = """
Item {
    id: page
    objectName: "page"
    anchors.fill: parent
    focus: true
    property var log: []
    Keys.onPressed: event => { event.accepted = kit.handle(event) }
    AppActions {
        id: kit
        actions: [
            { id: "off", key: "Shift+A", silent: true, enabled: false, run: () => page.log.push("off") },
            { id: "on", key: "Shift+A", silent: true, run: () => page.log.push("on") }
        ]
    }
}
"""


def test_a_disabled_shift_action_does_not_shadow_an_enabled_one_on_its_key(
    show_window: Callable[..., Any],
) -> None:
    shown = show_window(SHARED)
    shown.key(Qt.Key.Key_A, Qt.KeyboardModifier.ShiftModifier)
    assert list(shown.find("page").property("log").toVariant()) == ["on"]
