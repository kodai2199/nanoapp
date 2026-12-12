"""The Runs screen tests listed here reach their items through declared handles only: no
`one`, `items`, `find`, `prop` or `named_below` by objectName in their source, and, after the
module runs in this process, `Screen.handle` has recorded no objectName fallback for `RunsScreen`."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from tests.harness import screen as harness

SCREENS = Path(__file__).resolve().parents[1] / "screens"
CONVERTED = [
    "test_runs_screen.py",
    "test_run_subtitle_app.py",
    "test_runs_compare_key.py",
    "test_runs_screen_scope_and_moves.py",
    "test_run_source_card.py",
    "test_coded_record_window.py",
    "test_runs_analysis_row.py",
    "test_runs_window_keys_and_compare.py",
]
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
def test_a_converted_runs_test_looks_up_no_object_name(name: str) -> None:
    assert _by_name_calls(SCREENS / name) == []


def test_a_runs_test_module_falls_back_to_no_object_name() -> None:
    harness.FALLBACKS.clear()
    code = pytest.main(
        [
            "-q",
            "-p",
            "no:cacheprovider",
            "-p",
            "no:xdist",
            *[str(SCREENS / n) for n in CONVERTED],
        ]
    )
    assert code == 0, "the Runs module the guard runs fails"
    found = sorted(path for kind, path in harness.FALLBACKS if kind == "RunsScreen")
    assert found == [], f"RunsScreen paths with no declared property: {found}"
