"""The Experiments screen reached through declared handles only: its test modules never look an
item up by objectName (`one`, `items`, `find`, `prop`, `named_below`), and after they run in
process `Screen.handle` recorded no objectName fallback for `ExperimentsScreen`."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from tests.harness import screen as harness

SCREENS = Path(__file__).resolve().parents[1] / "screens"
MODULES = ("test_experiments_screen.py", "test_experiments_screen_filter.py")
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


def test_the_experiments_modules_fall_back_to_no_object_name() -> None:
    harness.FALLBACKS.clear()
    code = pytest.main(
        [
            "-q",
            "-p",
            "no:cacheprovider",
            "-p",
            "no:xdist",
            "-k",
            "not hundred and not end_and_home",
            *(str(SCREENS / module) for module in MODULES),
        ]
    )
    assert code == 0, "the Experiments modules the guard runs fail"
    found = sorted(
        path for kind, path in harness.FALLBACKS if kind == "ExperimentsScreen"
    )
    assert found == [], f"ExperimentsScreen paths with no declared property: {found}"
