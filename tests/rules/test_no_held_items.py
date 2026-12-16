"""A raw wrapper of a QML item must not outlive an event-loop turn (see `tests/harness/items.py`).

The rule, read from the source of every test and support module: a name that is bound to the result
of `Handle.item()`, `findChild`, `findChildren`, `childItems`, `parentItem`, `walk` or `items_named`
(a wrapper of a live item) must not be used after a call that runs the event loop (a wait, a key, a
click, a show, `processEvents`, a resize) in the same function. A stale wrapper segfaults when it is
printed or touched; keep a `Handle` (found again on each use) or plain data instead.

`tests/harness/items.py` and `tests/harness/screen.py` are exempt by name: they are where handles are
made, and a wrapper there lives for one call.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

TESTS = Path(__file__).resolve().parent.parent
# The two modules that make handles and own the wrappers' lifetime.
EXEMPT = {"items.py", "screen.py", "test_no_held_items.py"}

# What returns a live wrapper (or wrappers) of an item.
MAKERS = {
    "item",
    "findChild",
    "findChildren",
    "childItems",
    "parentItem",
    "walk",
    "items_named",
}
# What runs the event loop: after one, a wrapper obtained before it may be dead.
BARRIERS = {
    "settle", "wait_until", "wait", "until", "key", "ctrl", "type", "type_into", "tab", "click",
    "show", "processEvents", "sendEvent", "sleep", "resize", "grabWindow", "focus_on", "open_sheet",
    "open_add", "keyClick", "keyClicks", "mouseClick", "switch", "ready", "make", "start_app",
    "instruments_screen", "exec", "msleep",
}  # fmt: skip


def called(node: ast.AST) -> str:
    """The name a call goes through (`a.b.c(...)` is "c"), or ""."""
    if isinstance(node, ast.Call):
        func = node.func
        if isinstance(func, ast.Attribute):
            return func.attr
        if isinstance(func, ast.Name):
            return func.id
    return ""


# What hands a wrapper on unchanged (`next(walk(...))` is a wrapper, `item().width()` is a number).
PASSES_ON = {"next", "list", "tuple", "sorted", "min", "max", "filter", "reversed"}


def makes_wrapper(value: ast.AST) -> bool:
    """The value itself is a wrapper (or wrappers) of a live item."""
    if isinstance(value, ast.Call):
        if called(value) in MAKERS:
            return True
        if called(value) in PASSES_ON:
            return any(makes_wrapper(a) for a in value.args)
        return False
    if isinstance(value, ast.GeneratorExp | ast.ListComp):
        return isinstance(value.elt, ast.Name) and any(
            makes_wrapper(g.iter) for g in value.generators
        )
    return False


def names(target: ast.AST) -> list[str]:
    return [n.id for n in ast.walk(target) if isinstance(n, ast.Name)]


WAIVER = "held-item-ok"  # on the line that makes the wrapper: a test about stale wrappers keeps one on purpose


def violations(source: str, path: str) -> list[str]:
    """Where a wrapper-holding name is used after a barrier, as "path:line: name"."""
    found: list[str] = []
    lines = source.splitlines()
    for func in ast.walk(ast.parse(source)):
        if not isinstance(func, ast.FunctionDef | ast.AsyncFunctionDef):
            continue
        barriers = sorted(
            n.lineno for n in ast.walk(func) if called(n) in BARRIERS
        )  # lines of calls that run the event loop
        held: dict[str, int] = {}  # name -> line where it got a wrapper
        leaves = any(isinstance(n, ast.Return | ast.Break) for n in ast.walk(func))
        loops: dict[
            str, tuple[int, int]
        ] = {}  # name -> body of the `for` that binds it
        for node in ast.walk(func):
            if getattr(node, "lineno", 0) and WAIVER in lines[node.lineno - 1]:
                continue
            if isinstance(node, ast.Assign) and makes_wrapper(node.value):
                for target in node.targets:
                    for name in names(target):
                        held[name] = min(held.get(name, node.lineno), node.lineno)
            elif (
                isinstance(node, ast.AnnAssign)
                and node.value
                and makes_wrapper(node.value)
            ):
                for name in names(node.target):
                    held[name] = min(held.get(name, node.lineno), node.lineno)
            elif isinstance(node, ast.NamedExpr) and makes_wrapper(node.value):
                held[node.target.id] = min(
                    held.get(node.target.id, node.lineno), node.lineno
                )
            elif isinstance(node, ast.For) and makes_wrapper(node.iter):
                for name in names(node.target):
                    loops[name] = (node.body[0].lineno, node.end_lineno or node.lineno)
        for node in ast.walk(func):
            if not (isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load)):
                continue
            if node.id in held and any(
                held[node.id] < b < node.lineno for b in barriers
            ):
                found.append(
                    f"{path}:{node.lineno}: {node.id} (made on line {held[node.id]})"
                )
            elif node.id in loops:
                first, last = loops[node.id]
                # a barrier before the use, or one in a loop that goes on to the next wrapper
                inside = [b for b in barriers if first <= b <= last]
                if first <= node.lineno <= last and any(
                    b < node.lineno or not leaves for b in inside
                ):
                    found.append(f"{path}:{node.lineno}: {node.id} (loop variable)")
    return sorted(set(found))


def sources() -> list[Path]:
    return sorted(p for p in TESTS.rglob("*.py") if p.name not in EXEMPT)


def test_no_test_uses_an_item_wrapper_after_the_event_loop_ran() -> None:
    found = [
        v for p in sources() for v in violations(p.read_text(encoding="utf-8"), p.name)
    ]
    assert found == [], "\n".join(found)


def test_the_rule_finds_what_it_is_about() -> None:
    bad = (
        "def test_a(screen):\n"
        "    box = screen.card('gate').item()\n"
        "    screen.shown.settle()\n"
        "    assert box.width() > 0\n"
    )
    assert len(violations(bad, "bad.py")) == 1
    loop = (
        "def test_b(screen):\n"
        "    for t in walk(root, 'x'):\n"
        "        screen.shown.click(t)\n"
    )
    assert len(violations(loop, "loop.py")) == 1
    fine = (
        "def test_c(screen):\n"
        "    box = screen.card('gate')\n"
        "    screen.shown.settle()\n"
        "    assert box.width() > 0\n"
        "    width = screen.card('gate').item().width()\n"
        "    screen.shown.settle()\n"
        "    assert width > 0\n"
        "    mine = screen.card('gate').item()\n"
        "    assert mine.width() > 0\n"
        "    screen.shown.settle()\n"
    )
    assert violations(fine, "fine.py") == []


@pytest.mark.parametrize("name", sorted(EXEMPT - {"test_no_held_items.py"}))
def test_the_exempt_modules_exist(name: str) -> None:
    assert (TESTS / "harness" / name).exists(), name
