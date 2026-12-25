"""`Runs` and the run that is going or ending: shown as it is on disk, never completed, sealed,
rewritten, exported, noted or trashed (M6 step 8 fix Y2). The choice: an active run is OPENED
read-only (the record, the journal and the log read, `open_run` not called), and `setNotes`,
`trash` and `export` on it are refused `in-run`."""

from __future__ import annotations

from pathlib import Path

from nanoapp.bridges.context import AnyFolder
from nanoapp_core.record import RecordWriter
from tests.bridges_support import until
from tests.runs_support import record_of, signals

pytest_plugins = ("tests.bridges_support", "tests.runs_support")


def tree(folder: Path) -> dict[str, bytes]:
    return {
        str(p.relative_to(folder)): p.read_bytes()
        for p in sorted(folder.rglob("*"))
        if p.is_file()
    }


def ending_run(folder: Path) -> Path:
    """A run whose record already says `done` but whose journal is not sealed: the core is
    still writing the ending (what `open_run` would seal)."""
    folder.mkdir(parents=True)
    record = record_of(state="done")
    state, ended = record.pop("state"), record.pop("ended")
    writer = RecordWriter(folder, record)
    writer.points(
        [{"vg": k * 0.5, "i": 1e-9 * k, "elapsed": k * 0.1} for k in range(4)]
    )
    writer.log("info", "core", "going")
    writer.close(state=state, ended=ended)
    assert not (folder / "points.parquet").exists()
    return folder


def test_a_run_that_is_ending_is_shown_without_being_sealed(rig) -> None:
    project = rig()
    folder = ending_run(project.project / "ending")
    project.active.add(folder)
    project.reload()
    before = tree(folder)
    assert project.open(folder) == []
    assert (
        project.runs.opened["points"] == 4 and project.runs.plots[0]["feed"].count == 4
    )
    assert tree(folder) == before  # no points.parquet, no log line, no record rewritten


def test_the_run_that_is_not_known_yet_by_folder_is_never_completed(rig) -> None:
    project = rig()
    folder = project.real("old", state="running", points=2, ended=None)
    project.runs._context.active_runs = lambda: AnyFolder()
    project.reload()
    before = tree(folder)
    assert project.open(folder) == []
    assert project.runs.opened["interrupted"] is False
    refused, done = signals(project.runs)
    project.runs.setNotes(str(folder), "x")
    until(lambda: refused, what="the notes refused")
    project.runs.trash(str(folder))
    assert [r[:2] for r in refused] == [("setNotes", "notes-wait"), ("trash", "in-run")]
    assert tree(folder) == before


def test_the_export_of_a_run_that_is_going_is_refused(rig) -> None:
    project = rig()
    folder = project.real("going", state="running", points=3, ended=None)
    project.active.add(folder)
    project.reload()
    assert project.open(folder) == []
    before = tree(folder)
    refused, done = signals(project.runs)
    project.runs.export(str(folder), "csv")
    until(lambda: refused or done, what="the answer")
    assert refused == [("export", "in-run", {})] and done == []
    assert tree(folder) == before
