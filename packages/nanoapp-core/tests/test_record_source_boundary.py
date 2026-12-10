"""The record's source block (bench or inputs) is read by two places only (M8 R5).

Table, exporters, tidy, the run list and its search work on the common part of a record
and never ask where a run's data came from. A source scan: no string literal naming a key
of the source block, and no `.source` attribute, in those modules, except in the few
functions that show the source.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
CORE = ROOT / "packages" / "nanoapp-core" / "src" / "nanoapp_core"
APP = ROOT / "src" / "nanoapp"

MODULES = [
    CORE / "table.py",
    CORE / "export.py",
    CORE / "tidy.py",
    CORE / "datafolder.py",  # the run list and last_parameters
    # the run list and its search, and the run view
    *(
        APP / "bridges" / "runs" / f"{name}.py"
        for name in (
            "bridge",
            "common",
            "jobs",
            "labels",
            "listing",
            "opened",
            "reading",
            "rowlist",
            "selection",
            "tidying",
            "wording",
            "writes",
            "writing",
        )
    ),
]

SOURCE_KEYS = {
    "source",
    "bench",
    "inputs",
    "roles",
    "instruments",
    "started_kept",
    "not_safe",
    "no_limits",
}

# Functions that legitimately show the source, by "file name:function". The runner (which
# fills the source) and the CLI `show` are not in MODULES at all.
ALLOWED = {
    # the one place that asks a record for its source, for the run view's instruments card
    # (`_roles`) and the "use these parameters" picks (`_picks_of`); it hands back a Bench
    "reading.py:_bench_of",
    # and one place asks it for an analysis, the view's input card (`_inputs_of`): whether the
    # record has inputs to look up; the lookup itself is the core's `resolve_inputs`
    "reading.py:_inputs_of",
    # not the record's source: a log line has its own "source" field ("core", "experiment")
    "reading.py:_read_opened",
    "table.py:append_log",
    "reading.py:_error_details",
    # not the record's source: the list's column names, `not_safe` and `no_limits` among them
    "datafolder.py:RunSummary",
    # not the record's source: the sections a project may open on, the bench among them
    "datafolder.py:LANDINGS",
}


def _asks_source(path: Path, allowed: set[str] | None = None) -> list[str]:
    """`file:function:line what` for every place in `path` outside ALLOWED that names
    a source key or reads `.source`."""
    allowed = ALLOWED if allowed is None else allowed
    found: list[str] = []

    def walk(node: ast.AST, scope: list[str]) -> None:
        for child in ast.iter_child_nodes(node):
            inner = scope
            if isinstance(child, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
                inner = [*scope, child.name]
            elif (
                not scope and isinstance(child, ast.Assign) and len(child.targets) == 1
            ):
                if isinstance(child.targets[0], ast.Name):  # a module constant
                    inner = [child.targets[0].id]
            where = f"{path.name}:{scope[0] if scope else '<module>'}"
            if where not in allowed:
                if isinstance(child, ast.Constant) and child.value in SOURCE_KEYS:
                    found.append(f"{where}:{child.lineno} {child.value!r}")
                elif isinstance(child, ast.Attribute) and child.attr == "source":
                    found.append(f"{where}:{child.lineno} .source")
            walk(child, inner)

    walk(ast.parse(path.read_text(encoding="utf-8")), [])
    return found


@pytest.mark.parametrize("path", MODULES, ids=lambda p: f"{p.parent.name}/{p.name}")
def test_the_common_readers_never_ask_for_the_source(path: Path) -> None:
    assert _asks_source(path) == []


def test_the_scan_sees_a_source_read(tmp_path: Path) -> None:
    sample = tmp_path / "sample.py"
    sample.write_text(
        'def listing(record):\n    return record["source"]["bench"], record.source\n',
        encoding="utf-8",
    )
    assert _asks_source(sample) == [
        "sample.py:listing:2 'source'",
        "sample.py:listing:2 'bench'",
        "sample.py:listing:2 .source",
    ]


def test_every_allowed_place_exists_and_is_needed() -> None:
    """A stale entry would hide a later read: each one names a function or class that is
    there, and without the entry the scan finds something in it."""
    for entry in sorted(ALLOWED):
        name, place = entry.split(":")
        (path,) = [p for p in MODULES if p.name == name]
        tree = ast.parse(path.read_text(encoding="utf-8"))
        assert any(
            (isinstance(node, ast.FunctionDef | ast.ClassDef) and node.name == place)
            or (
                isinstance(node, ast.Assign)
                and any(isinstance(t, ast.Name) and t.id == place for t in node.targets)
            )
            for node in tree.body
        ), entry
        assert any(
            line.startswith(f"{entry}:") for line in _asks_source(path, set())
        ), entry
