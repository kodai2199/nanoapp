"""The Analyse sheet and form tests listed here reach their items through declared handles only: no
`one`, `items`, `find`, `prop` or `named_below` by objectName in their source, and, after the modules
run in this process, `Screen.handle` has recorded no objectName fallback for a path into the sheet or
the form."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from tests.harness.converted import ANALYSE, CHECKED

SCREENS = Path(__file__).resolve().parents[1] / "screens"
CONVERTED = ANALYSE
BY_NAME = {"one", "items", "find", "prop", "named_below", "wait_shown", "open_sheet"}


def _by_name_calls(path: Path) -> list[str]:
    found = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr in BY_NAME
            and node.args
            and isinstance(node.args[0], ast.Constant)
            and isinstance(node.args[0].value, str)
        ):
            found.append(f"{path.name}:{node.lineno} {node.func.attr}")
    return found


@pytest.mark.parametrize("name", CONVERTED)
def test_a_converted_analyse_test_looks_up_no_object_name(name: str) -> None:
    assert _by_name_calls(SCREENS / name) == []


def test_the_analyse_modules_are_checked_for_object_name_fallbacks() -> None:
    """The runtime half is the autouse fixture `no_object_name_fallback` (`tests/conftest.py`)."""
    assert all(name in CHECKED for name in CONVERTED), "a listed module is not checked"
