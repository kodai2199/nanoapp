"""The code may not grow unnoticed: each area has a line budget that only goes down.

A change that cuts lines lowers the area's number here in the same commit. A change that must add lines
raises it, and the raise shows in the diff, where it is reviewed like any other decision.
"""

from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent.parent

AREAS = {
    "tests": (
        ["tests", "packages/nanoapp-core/tests", "packages/nanoapp-sdk/tests"],
        "*.py",
    ),
    "app": (["src/nanoapp"], "*.py"),
    "qml": (["src/nanoapp"], "*.qml"),
    "core": (["packages/nanoapp-core/src"], "*.py"),
    "sdk": (["packages/nanoapp-sdk/src"], "*.py"),
}

BUDGET = {"tests": 122765, "app": 21305, "qml": 27768, "core": 26394, "sdk": 11401}


def lines(area: str) -> int:
    roots, pattern = AREAS[area]
    files = {
        path
        for root in roots
        for path in (REPO / root).rglob(pattern)
        if not any(
            part.startswith((".", "__pycache__"))
            for part in path.relative_to(REPO).parts
        )
    }
    return sum(len(path.read_bytes().splitlines()) for path in files)


@pytest.mark.parametrize("area", AREAS)
def test_the_area_stays_within_its_budget(area: str) -> None:
    measured = lines(area)
    assert measured <= BUDGET[area], (
        f"{area} has {measured} lines, over its budget of {BUDGET[area]}: cut, or raise the budget on purpose"
    )
