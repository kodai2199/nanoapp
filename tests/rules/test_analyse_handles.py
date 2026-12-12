"""The Analyse sheet and form tests listed here reach their items through declared handles only: no
`one`, `items`, `find`, `prop` or `named_below` by objectName in their source, and, after the modules
run in this process, `Screen.handle` has recorded no objectName fallback for a path into the sheet or
the form."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from tests.harness import screen as harness

SCREENS = Path(__file__).resolve().parents[1] / "screens"
CONVERTED = [
    "test_analyse_form.py",
    "test_analyse_form_language.py",
    "test_analyse_sheet.py",
    "test_analysis_problems_app.py",
    "test_analysis_wording_window.py",
    "test_runs_analysis_parameters.py",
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
def test_a_converted_analyse_test_looks_up_no_object_name(name: str) -> None:
    assert _by_name_calls(SCREENS / name) == []


def test_the_analyse_test_modules_fall_back_to_no_object_name() -> None:
    harness.FALLBACKS.clear()
    code = pytest.main(
        [
            "-q",
            "-p",
            "no:cacheprovider",
            "-p",
            "no:xdist",
            str(SCREENS / "test_analyse_form.py"),
            str(SCREENS / "test_analyse_sheet.py"),
        ]
    )
    assert code == 0, "the Analyse modules the guard runs fail"
    found = sorted(
        path
        for kind, path in harness.FALLBACKS
        if kind == "RunsScreen" and path.startswith("analyse")
    )
    assert found == [], f"Analyse paths with no declared property: {found}"
