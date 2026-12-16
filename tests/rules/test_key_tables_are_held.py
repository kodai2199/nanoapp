"""A key table (`AppActions`) must be held by a property, not only by an `id`.

An object nothing else holds can lose its functions to a collection of the QML engine before its first
use ("Property 'handle' ... is not a function": Ctrl+Enter dead in about one window in four, 8386f158).
`readonly property AppActions keys: AppActions { ... }` keeps it. Rule: in every QML file, an `AppActions`
(or `WindowActions`, which is one) object is the value of a property; a file's root object is not declared.
"""

from __future__ import annotations

import re

import pytest

from tests.qml_rules import QML_DIR, strip_comments

DECLARED = re.compile(
    r"^[ \t]+(?P<head>[^\n{]*?)\b(?:AppActions|WindowActions)[ \t]*\{", re.M
)
AS_PROPERTY = re.compile(r"\bproperty\s+\w+\s+\w+\s*:\s*$")
FILES = sorted(QML_DIR.rglob("*.qml"))


def unheld(source: str) -> list[int]:
    """The lines where a key table is declared other than as a property's value."""
    text = strip_comments(source)
    return [
        text.count("\n", 0, m.start()) + 1
        for m in DECLARED.finditer(text)
        if not AS_PROPERTY.search(m.group("head"))
    ]


def test_the_rule_finds_what_it_is_about() -> None:
    assert unheld("Item {\n    AppActions {\n        id: keys\n    }\n}") == [2]
    assert unheld("Item {\n    WindowActions { id: a }\n}") == [2]
    held = "Item {\n    readonly property AppActions keys: AppActions {\n    }\n}"
    assert unheld(held) == []
    assert unheld("Item {\n    // AppActions { id: keys }\n}") == []


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.relative_to(QML_DIR).as_posix())
def test_a_key_table_is_held_by_a_property(path) -> None:
    found = unheld(path.read_text(encoding="utf-8"))
    assert found == [], (
        f"{path.name}: an AppActions held by nothing but an id, at lines {found}"
    )
