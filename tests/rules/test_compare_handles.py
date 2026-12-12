"""The Compare view is reached through declared handles only: its test modules look nothing up by
objectName (no `find`, `one`, `items`, `prop` or `inside` on a name, no `objectName()` read), and after
they run in this process `Screen.handle` has recorded no objectName fallback for the screens they use."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from tests.harness.converted import CHECKED, COMPARE

SCREENS = Path(__file__).resolve().parents[1] / "screens"
MODULES = [SCREENS / name for name in COMPARE]
BY_NAME = {"find", "one", "items", "prop", "inside"}


def lookups(path: Path) -> list[str]:
    """Where `path` reaches an item by a name: a call of a name lookup with a string, or `objectName`."""
    found = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            first = node.args[0] if node.args else None
            if (
                node.func.attr in BY_NAME
                and isinstance(first, ast.Constant)
                and isinstance(first.value, str)
            ):
                found.append(
                    f"{path.name}:{node.lineno} {node.func.attr}({first.value!r})"
                )
            if node.func.attr == "objectName":
                found.append(f"{path.name}:{node.lineno} objectName()")
    return found


@pytest.mark.parametrize("module", MODULES, ids=lambda m: m.name)
def test_a_compare_test_module_looks_up_no_object_name(module: Path) -> None:
    assert lookups(module) == []


def test_the_compare_modules_are_checked_for_object_name_fallbacks() -> None:
    """The runtime half is the autouse fixture `no_object_name_fallback` (`tests/conftest.py`)."""
    assert all(name in CHECKED for name in COMPARE), "a listed module is not checked"
