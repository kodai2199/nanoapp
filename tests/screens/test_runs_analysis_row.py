"""An analysis record in the Runs list (M8 step 7a, R8): it is a record like a run, so the list shows it
and search finds it by name; its row carries the analysis mark, read by `made_by.kind` through the core's
`Record`."""

from __future__ import annotations

from pathlib import Path

from nanoapp_core.record import read_record

from tests.harness.runs import Make, RunsScreen
from tests.screens.test_run_source_card import analysis_of, run_of

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.bench",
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


def kinds(screen: RunsScreen) -> dict[str, str]:
    return {Path(row["folder"]).name: row["kind"] for row in screen.rows()}


def test_the_list_row_says_what_made_the_record(runs_screen: Make) -> None:
    screen = runs_screen(written)
    assert kinds(screen) == {
        "run-a": "experiment",
        "run-b": "experiment",
        "ana": "analysis",
    }
    assert read_record(screen.project / "ana").kind == "analysis"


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


def test_search_finds_an_analysis_by_its_name(runs_screen: Make) -> None:
    screen = runs_screen(written)
    screen.runs.filter = "mobil"
    screen.wait(lambda: screen.folder_names() == ["ana"], "the analysis found")
    screen.runs.filter = "sweep"
    screen.wait(
        lambda: sorted(screen.folder_names()) == ["run-a", "run-b"], "the runs found"
    )


def test_a_parameter_without_a_value_is_a_dash_alone_in_the_row() -> None:
    from nanoapp.bridges.runs.wording import _value_and_unit

    assert _value_and_unit(None, "m") == {"value": "–", "unit": ""}
    assert _value_and_unit(2e-5, "m") == {"value": "20", "unit": "µm"}
