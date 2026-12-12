"""Screen tests reach items through declared handles only. Every module listed in
`tests/harness/converted.py` looks nothing up by objectName in its source (this scan); the
runtime half is the autouse fixture `no_object_name_fallback` (`tests/conftest.py`), which
fails a test of a listed module when `Screen.handle` fell back to an objectName."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from tests.harness.converted import CHECKED, COMPARE, PAGE

SCREENS = Path(__file__).resolve().parents[1] / "screens"
BY_NAME = {
    "one",
    "items",
    "find",
    "prop",
    "inside",
    "named",
    "named_below",
    "wait_shown",
    "open_sheet",
    "items_named",
    "object_named",
}
# The page harness reads text by objectName; the compare harness takes a declared handle.
PAGE_BY_NAME = frozenset({"text", "texts"})


def lookups(
    source: str, extra: frozenset[str] = frozenset(), reads_name: bool = False
) -> list[str]:
    """Where `source` reaches an item by name: a lookup called with a string, and, when
    `reads_name`, an `objectName()` read. `extra` adds names to the lookups."""
    found = []
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.Call):
            continue
        callee = node.func
        called = (
            callee.attr
            if isinstance(callee, ast.Attribute)
            else getattr(callee, "id", "")
        )
        first = node.args[0] if node.args else None
        by_string = isinstance(first, ast.Constant) and isinstance(first.value, str)
        if (reads_name and called == "objectName") or (
            called in BY_NAME | extra and by_string
        ):
            found.append(f"{node.lineno} {called}")
    return found


@pytest.mark.parametrize("name", sorted(CHECKED))
def test_a_converted_screen_test_looks_up_no_object_name(name: str) -> None:
    source = (SCREENS / name).read_text(encoding="utf-8")
    extra = PAGE_BY_NAME if name in PAGE else frozenset()
    assert lookups(source, extra, reads_name=name in COMPARE) == [], name


def test_the_scan_finds_a_lookup_by_name() -> None:
    source = "def test():\n    screen.find('save')\n    screen.items('row')\n    x.objectName()\n"
    assert lookups(source) == ["2 find", "3 items"]
    assert lookups(source, reads_name=True) == ["2 find", "3 items", "4 objectName"]
    assert lookups("screen.text('note')\n") == []
    assert lookups("screen.text('note')\n", PAGE_BY_NAME) == ["1 text"]
    assert lookups("screen.find(handle)\nscreen.items(Save)\n") == []
