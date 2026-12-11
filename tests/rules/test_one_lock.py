"""No mutex guards run, control or queue state (stage G: one inbox, lanes for the rest).

An AST scan of the modules already moved rejects `threading.Lock/RLock/Condition/Semaphore`,
however spelled (`threading.Lock()`, `from threading import Lock`, an alias). `Event`,
`Timer`, `Thread` and the queues stay allowed: they hand work over, they guard nothing.
Stage G4 adds runstate, runner and runqueue to `MOVED`.
"""

import ast
from pathlib import Path

import pytest

CORE = (
    Path(__file__).resolve().parent.parent.parent / "packages" / "nanoapp-core" / "src"
)
MOVED = [
    "nanoapp_core/runstate.py",
    "nanoapp_core/runner.py",
    "nanoapp_core/runcontrol.py",
    "nanoapp_core/runqueue.py",
]
LOCK_TALK = ("lock order", "never held")
MUTEXES = {"Lock", "RLock", "Condition", "Semaphore", "BoundedSemaphore"}


def mutexes(source: str) -> list[str]:
    """Where `source` makes or names a mutex of the `threading` module."""
    tree = ast.parse(source)
    modules = {"threading"}  # names that stand for the module
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules |= {a.asname or a.name for a in node.names if a.name == "threading"}
        elif isinstance(node, ast.ImportFrom) and node.module == "threading":
            found += [
                f"line {node.lineno}: from threading import {a.name}"
                for a in node.names
                if a.name in MUTEXES
            ]
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Attribute)
            and node.attr in MUTEXES
            and isinstance(node.value, ast.Name)
            and node.value.id in modules
        ):
            found.append(f"line {node.lineno}: {node.value.id}.{node.attr}")
    return found


@pytest.mark.parametrize("module", MOVED)
def test_a_moved_module_has_no_mutex(module):
    assert mutexes((CORE / module).read_text(encoding="utf-8")) == []


@pytest.mark.parametrize("module", MOVED)
def test_a_moved_module_does_not_talk_of_lock_order(module):
    text = (CORE / module).read_text(encoding="utf-8").lower()
    assert [phrase for phrase in LOCK_TALK if phrase in text] == []


def test_the_scan_sees_a_mutex_however_it_is_spelled():
    source = (
        "import threading\nimport threading as t\nfrom threading import Lock as L, Event\n"
        "a = threading.Lock()\nb = t.Condition(threading.RLock())\nc = threading.Event()\n"
        "d = threading.Semaphore(2)\n"
    )
    found = mutexes(source)
    assert len(found) == 5 and not any("Event" in line for line in found)
