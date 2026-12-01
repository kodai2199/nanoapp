"""The Run bridge's export from the page, with the real writer, and the exports after a run
(M6 step 10 X): the files come out, a failure is told, and the result says when they are being
written."""

from pathlib import Path

import pytest

from nanoapp.bridges import run as run_module
from nanoapp_core.runcontrol import Request

from tests.bridges_support import until
from tests.run_support import (
    FakeControl,
    RunSet,
    collect_pairs,
    project_folder,
    open_project,
)
from tests.runs_support import make_record_run

pytest_plugins = ("tests.bridges_support", "tests.run_support")

REF = "plug:mod:exp"
REQUEST = Request(REF, {"vds": "0.1"}, "my run", "S", "")


def finished(rs: RunSet, **changes: object) -> tuple[FakeControl, Path]:
    """A project whose page shows a run that ended on disk, written by the core's writer."""
    control = open_project(rs)
    rs.experiments.open(REF)
    until(lambda: rs.run.folderName, what="the first check")
    folder = make_record_run(project_folder(rs) / "r1")
    base: dict[str, object] = {
        "state": "done",
        "busy": False,
        "run": "r1",
        "experiment": REF,
        "request": REQUEST,
        "started": 100.0,
        "folder": folder,
    }
    base.update(changes)
    control.show(**base)
    until(lambda: rs.run.result.get("state") == "done", what="the ending")
    return control, folder


@pytest.mark.parametrize("kind", ["csv", "feather", "png"])
def test_the_page_export_writes_the_file_with_the_real_writer(
    run_set: RunSet, kind: str
) -> None:
    _, folder = finished(run_set)
    seen = collect_pairs(run_set.run.refused, 3)
    done = collect_pairs(run_set.run.done)
    run_set.run.export(kind)
    until(lambda: done or seen, timeout=90, what=f"the {kind} export")
    assert not seen, seen
    ((action, path),) = done
    assert action == "export" and Path(path).parent == folder / "exports"
    assert Path(path).suffix == f".{kind}" and Path(path).stat().st_size > 0
    assert run_set.run.result["exported"][-1]["path"] == path


def test_a_job_that_raises_is_told_not_swallowed(
    run_set: RunSet, monkeypatch: pytest.MonkeyPatch
) -> None:
    finished(run_set)
    seen = collect_pairs(run_set.run.refused, 3)

    def broke(folder: Path, kind: str) -> list[str]:
        raise RuntimeError("the writer broke")

    monkeypatch.setattr(run_module, "_write_export", broke)
    run_set.run.export("csv")
    until(lambda: seen, what="the refusal")
    assert seen == [("export", "internal", "the writer broke")]


def test_a_job_whose_ending_raises_is_told_too(
    run_set: RunSet, monkeypatch: pytest.MonkeyPatch
) -> None:
    finished(run_set)
    seen = collect_pairs(run_set.run.refused, 3)
    monkeypatch.setattr(run_module, "_write_export", lambda folder, kind: 5)
    run_set.run.export(
        "csv"
    )  # an outcome that is not a list of paths: `_exported` raises
    until(lambda: seen, what="the refusal")
    assert seen[0][:2] == ("export", "internal") and seen[0][2]


def test_the_runs_bridge_tells_a_job_whose_ending_raises(
    run_set: RunSet, monkeypatch: pytest.MonkeyPatch
) -> None:
    runs = run_set.runs
    seen = collect_pairs(runs.refused, 3)

    class Job:
        kind, error, outcome = "export", None, None

    def broke(job: object) -> None:
        raise RuntimeError("the ending broke")

    monkeypatch.setattr(runs, "_done_export", broke)
    runs._on_job(Job())  # type: ignore[arg-type]
    assert seen == [("export", "internal", "the ending broke")]


def test_the_result_says_while_the_exports_are_being_written(
    run_set: RunSet, tmp_path: Path
) -> None:
    control, folder = finished(run_set, exporting=True)
    assert run_set.run.result["exporting"] is True
    assert run_set.run.result["exported"] == []
    written = folder / "exports" / "points.csv"
    written.parent.mkdir()
    written.write_text("x\n")
    control.show(
        state="done",
        busy=False,
        run="r1",
        experiment=REF,
        request=REQUEST,
        started=100.0,
        folder=folder,
        exported=(written,),
    )
    until(lambda: run_set.run.result["exported"], what="the exports")
    assert run_set.run.result["exporting"] is False
    assert run_set.run.result["exported"][0]["name"] == "points.csv"


def test_the_ending_is_told_once_the_exports_are_written(run_set: RunSet) -> None:
    control, folder = finished(run_set, exporting=True)
    ended: list[str] = []
    run_set.run.ended.connect(ended.append)
    assert ended == [] and run_set.run.result["exporting"] is True
    control.show(
        state="done",
        busy=False,
        run="r1",
        experiment=REF,
        request=REQUEST,
        started=100.0,
        folder=folder,
    )
    until(lambda: ended, what="the ending")
    assert ended == ["done"] and run_set.run.result["exporting"] is False
