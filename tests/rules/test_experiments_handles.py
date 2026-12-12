"""The Experiments screen reached through declared handles only: its test modules never look an
item up by objectName (`one`, `items`, `find`, `prop`, `named_below`), and after they run in
process `Screen.handle` recorded no objectName fallback for `ExperimentsScreen`."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from tests.harness.converted import CHECKED, EXPERIMENTS

SCREENS = Path(__file__).resolve().parents[1] / "screens"
MODULES = tuple(EXPERIMENTS)
LOOKUPS = {"one", "items", "find", "prop", "named_below", "named"}
FUNCTIONS = {"items_named", "object_named"}


@pytest.mark.parametrize("module", MODULES)
def test_an_experiments_test_module_looks_up_no_object_name(module: str) -> None:
    tree = ast.parse((SCREENS / module).read_text(encoding="utf-8"))
    found = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        callee = node.func
        if isinstance(callee, ast.Attribute) and callee.attr in LOOKUPS:
            found.append((node.lineno, callee.attr))
        elif isinstance(callee, ast.Name) and callee.id in FUNCTIONS:
            found.append((node.lineno, callee.id))
    assert found == [], f"{module} looks items up by name: {found}"


def test_the_experiments_modules_are_checked_for_object_name_fallbacks() -> None:
    """The runtime half is the autouse fixture `no_object_name_fallback` (`tests/conftest.py`)."""
    assert all(name in CHECKED for name in MODULES), "a listed module is not checked"
