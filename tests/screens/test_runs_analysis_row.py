"""An analysis record in the Runs list (M8 step 7a, R8): it is a record like a run, so the list shows it;
its row carries the analysis mark, read by `made_by.kind` through the core's
`Record`."""

from __future__ import annotations

from pathlib import Path


from tests.harness.runs import Make, RunsScreen
from tests.screens.test_run_source_card import analysis_of, run_of

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.instruments",
    "tests.harness.runs",
    "tests.runs_support",
)


def written(project: Path) -> None:
    run_of(project, "run-a", "a", "Sweep A")
    run_of(project, "run-b", "b", "Sweep B", started="2026-12-02T10:00:00.000+00:00")
    analysis_of(
        project,
        "ana",
        ("a", "Sweep A", "run-a"),
        ("b", "Sweep B", "run-b"),
        name="Mobility fit",
        started="2026-12-03T10:00:00.000+00:00",
    )


def marks(screen: RunsScreen) -> list:
    """The shown analysis marks of the drawn rows."""
    return [
        m for m in (r.part("analysisMark") for r in screen.row_items()) if m.shown()
    ]


def test_an_analysis_row_carries_the_mark_and_a_run_row_does_not(
    runs_screen: Make,
) -> None:
    screen = runs_screen(written)
    assert len(marks(screen)) == 1
    screen.runs.filter = "sweep"
    screen.wait(lambda: len(screen.folder_names()) == 2, "the runs only")
    assert marks(screen) == []
