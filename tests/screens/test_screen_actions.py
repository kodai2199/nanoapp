"""Every screen's keys and the hints that tell them come from one `AppActions` list (M8.0.1, stage I2).

The rule, on the real window: the status line says what the kit of the screen in hand says. The
existing keyboard tests prove the keys do what they say."""

from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtCore import QObject

from tests.harness.page import open_run
from tests.harness.experiments import ExperimentsScreen, Make
from tools import shots

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.bench",
    "tests.harness.experiments",
)

KITS = {
    "overview": "overviewActions",
    "bench": "benchActions",
    "experiments": "experimentsActions",
    "runs": "runsActions",
}


def check(screen: ExperimentsScreen, kit_name: str) -> list[dict[str, Any]]:
    kit = screen.find(kit_name)
    told = screen.find("statusLine").property("hints").toVariant()
    assert told == kit.property("hints").toVariant()
    assert told, f"{kit_name} tells nothing"
    return told


@pytest.mark.parametrize("section", sorted(KITS))
def test_each_section_screen_tells_what_its_kit_tells(
    experiments_screen: Make, section: str
) -> None:
    screen = experiments_screen(last="Transfer curve", section=None)
    assert screen.shown.bridges.shell.setSection(section)
    screen.shown.wait_until(
        lambda: bool(screen.find(f"{section}Screen").property("visible")),
        f"the {section} screen",
    )
    screen.shown.settle()
    check(screen, KITS[section])


@pytest.mark.parametrize("state", ["form", "running", "paused", "done"])
def test_the_experiment_page_tells_what_its_kit_tells(
    experiments_screen: Make, state: str
) -> None:
    found = open_run(experiments_screen, state)
    hints = check(found.screen, "experimentPageActions")
    assert hints[-1]["label"] == "sections"


# What `AppActions.problems` checked, until it went (only a test read it): every set names actions
# that exist, every list entry says who handles it, every action has a key that is a key and
# something to run, and a key that is not `silent` is told in some set.
NAMED_KEYS = {
    "Esc",
    "Del",
    "Left",
    "Right",
    "Up",
    "Down",
    "Return",
    "Enter",
    "Tab",
    "Space",
    ",",
    ".",
}
MODIFIERS = {"Ctrl", "Alt", "Meta", "Shift"}


def is_a_key(sequence: str) -> bool:
    *modifiers, name = sequence.split("+")
    named = name in NAMED_KEYS or re.fullmatch(r"F[0-9]+", name) or len(name) == 1
    return bool(named) and set(modifiers) <= MODIFIERS


def is_actions(item: Any) -> bool:
    """An `AppActions`, or a kit built on it (`WindowActions`)."""
    meta = item.metaObject()
    while meta is not None:
        if meta.className().startswith("AppActions"):
            return True
        meta = meta.superClass()
    return False


def declared(kit: Any) -> list[Any]:
    """The actions the kit declares, as JS values."""
    actions = kit.property("actions")
    return [actions.property(i) for i in range(actions.property("length").toInt())]


def known_ids(kit: Any) -> set[str]:
    """The ids the kit declares and those of the kits it inherits from (`AppActions.find`)."""
    ids = {entry.property("id").toString() for entry in declared(kit)}
    parent = kit.property("inherit")
    return ids | known_ids(parent) if parent is not None else ids


def declaration_problems(kit: Any) -> list[str]:
    """What is wrong in the declaration of an `AppActions` (empty when it is sound)."""
    ids = known_ids(kit)
    problems = []
    told = set()
    for name, items in kit.property("sets").toVariant().items():
        for item in items:
            if isinstance(item, str) or "ids" in item:
                for id in [item] if isinstance(item, str) else item["ids"]:
                    if id not in ids:
                        problems.append(f"{name}: no action {id}")
                    else:
                        told.add(id)
            elif not item.get("by"):
                problems.append(f"{name}: '{item['label']}' says no list handles it")
    for entry in declared(kit):
        id = entry.property("id").toString()
        given = entry.property("key")
        key = given.toString() if given.isString() else ""
        if not key or not entry.property("run").isCallable():
            problems.append(f"{id or '?'}: no key or nothing to run")
        elif not is_a_key(key):
            problems.append(f"{id}: its key {key} is not a key")
        elif not entry.property("silent").toBool() and id not in told:
            problems.append(f"{id}: its key {key} is in no hint")
    return problems


WRONG = """
    Item {
        AppActions {
            objectName: "kit"
            actions: [
                { id: "good", key: "Ctrl+N", label: "good", run: () => {} },
                { id: "keyless", run: () => {} },
                { id: "runless", key: "F3" },
                { id: "badkey", key: "Ctrl+Nope", run: () => {} },
                { id: "untold", key: "F4", run: () => {} },
                { id: "quiet", key: "F5", silent: true, run: () => {} }
            ]
            sets: ({ "list": ["good", "missing", { keys: ["Up"], label: "move" }] })
        }
    }
"""


def test_the_checker_finds_each_kind_of_wrong_declaration(
    show_window: Callable[..., Any],
) -> None:
    kit = show_window(WRONG).find("kit")
    assert sorted(declaration_problems(kit)) == sorted(
        [
            "list: no action missing",
            "list: 'move' says no list handles it",
            "keyless: no key or nothing to run",
            "runless: no key or nothing to run",
            "badkey: its key Ctrl+Nope is not a key",
            "untold: its key F4 is in no hint",
        ]
    )


APP_VIEWS = sorted(
    name for name, view in shots.VIEWS.items() if isinstance(view, shots.AppView)
)


@pytest.mark.parametrize("name", APP_VIEWS)
def test_every_screens_actions_are_declared_soundly(
    name: str, qapp: Any, tmp_path: Path
) -> None:
    """Each `AppActions` in each view the picture tool draws: screens, sheets, dialogs."""
    found: dict[str, list[str]] = {}

    def inspect(window: Any, running: Any, recorded: Any) -> None:
        for kit in window.findChildren(QObject):
            if is_actions(kit):
                found[f"{kit.parent().objectName()} {id(kit)}"] = declaration_problems(
                    kit
                )

    problems: list[str] = []
    shots._draw_app(
        shots.VIEWS[name], "light", "en", tmp_path, problems, name, inspect=inspect
    )
    assert not problems, problems
    assert found, f"{name}: no AppActions in the window"
    assert {k: v for k, v in found.items() if v} == {}
