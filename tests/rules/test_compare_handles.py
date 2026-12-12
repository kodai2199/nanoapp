"""The Compare view is reached through declared handles only: its test modules look nothing up by
objectName (no `find`, `one`, `items`, `prop` or `inside` on a name, no `objectName()` read), and after
they run in this process `Screen.handle` has recorded no objectName fallback for the screens they use."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from tests.harness import screen as harness

SCREENS = Path(__file__).resolve().parents[1] / "screens"
MODULES = [
    SCREENS / "test_compare_view.py",
    SCREENS / "test_compare_problems_app.py",
    SCREENS / "test_compare_language.py",
]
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


def test_the_compare_test_modules_fall_back_to_no_object_name() -> None:
    harness.FALLBACKS.clear()
    code = pytest.main(
        ["-q", "-p", "no:cacheprovider", "-p", "no:xdist", *map(str, MODULES)]
    )
    assert code == 0, "a Compare module the guard runs fails"
    found = sorted(harness.FALLBACKS)
    assert found == [], f"paths with no declared property: {found}"
