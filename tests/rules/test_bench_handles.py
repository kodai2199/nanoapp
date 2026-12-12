"""The Bench screen is reached through declared handles only: after a Bench test module runs
in this process, `Screen.handle` has recorded no objectName fallback for `BenchScreen`."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from tests.harness import screen as harness

MODULE = (
    Path(__file__).resolve().parents[1] / "screens" / "test_bench_screen_role_cards.py"
)


def test_a_bench_test_module_falls_back_to_no_object_name() -> None:
    harness.FALLBACKS.clear()
    code = pytest.main(["-q", "-p", "no:cacheprovider", "-p", "no:xdist", str(MODULE)])
    assert code == 0, "the Bench module the guard runs fails"
    found = sorted(path for kind, path in harness.FALLBACKS if kind == "BenchScreen")
    assert found == [], f"BenchScreen paths with no declared property: {found}"


SCREENS = Path(__file__).resolve().parents[1] / "screens"
# the keyboard-and-mouse flow drives the app by name, by design
BY_NAME = {"test_bench_screen_flow.py"}
LOOKUPS = {"named_below", "object_below", "items_named", "one", "prop", "open_sheet"}
SCREEN_NAMES = {"screen", "shown", "app", "other", "ok"}


def _name_lookups(path: Path) -> list[str]:
    """The calls in a test module that reach an item by its objectName, with their lines."""
    found = []
    for node in ast.walk(ast.parse(path.read_text())):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")
        receiver = func.value if isinstance(func, ast.Attribute) else None
        by_name = (
            name in LOOKUPS
            or (name == "items" and node.args)
            or (
                name == "find"
                and isinstance(receiver, ast.Name)
                and receiver.id in SCREEN_NAMES
            )
            or any(k.arg == "objectName" for k in node.keywords)
        )
        if by_name:
            found.append(f"{path.name}:{node.lineno} {name}")
    return found


def test_no_bench_screen_test_looks_an_item_up_by_object_name() -> None:
    found = []
    for path in sorted(SCREENS.glob("test_bench*.py")):
        if path.name not in BY_NAME:
            found += _name_lookups(path)
    assert found == [], f"Bench tests that look an item up by name: {found}"
