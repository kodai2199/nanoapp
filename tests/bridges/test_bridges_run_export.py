"""The Run bridge's export from the page, with the real writer, and the exports after a run
(M6 step 10 X): the files come out, a failure is told, and the result says when they are being
written."""

from pathlib import Path

import pytest

from nanoapp.bridges import run as run_module
from nanoapp_core.runcontrol import Request

from tests.bridges_support import until
from tests.run_support import (
    collect_refusals,
    RunSet,
    collect_pairs,
    project_folder,
    open_project,
)
from tools.fakes.run import FakeControl
from tests.runs_support import make_record_run, signals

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
    until(lambda: rs.run.view["state"] == "done", what="the ending")
    return control, folder


@pytest.mark.parametrize("kind", ["csv", "feather", "png"])
def test_the_page_export_writes_the_file_with_the_real_writer(
    run_set: RunSet, kind: str
) -> None:
    _, folder = finished(run_set)
    seen = collect_refusals(run_set.run.refusedProblem)
    done = collect_pairs(run_set.run.done)
    run_set.run.export(kind)
    until(lambda: done or seen, timeout=90, what=f"the {kind} export")
    assert not seen, seen
    ((action, path),) = done
    assert action == "export" and Path(path).parent == folder / "exports"
    assert Path(path).suffix == f".{kind}" and Path(path).stat().st_size > 0
    assert run_set.run.view["exported"][-1]["path"] == path


def test_a_job_that_raises_is_told_not_swallowed(
    run_set: RunSet, monkeypatch: pytest.MonkeyPatch
) -> None:
    finished(run_set)
    seen = collect_refusals(run_set.run.refusedProblem)

    def broke(folder: Path, kind: str) -> list[str]:
        raise RuntimeError("the writer broke")

    monkeypatch.setattr(run_module, "_write_export", broke)
    run_set.run.export("csv")
    until(lambda: seen, what="the refusal")
    assert seen == [("export", "internal", {"detail": "the writer broke"})]


def test_the_result_says_while_the_exports_are_being_written(
    run_set: RunSet, tmp_path: Path
) -> None:
    control, folder = finished(run_set, exporting=True)
    assert run_set.run.view["exporting"] is True
    assert run_set.run.view["exported"] == []
    refused, _ = signals(run_set.runs)
    for change in (
        lambda: run_set.runs.editDetails(
            str(folder), {"name": "named", "sample": "", "notes": ""}
        ),
        lambda: run_set.runs.trash(str(folder)),
    ):  # its folder would come back under the old name with the exports in it
        change()
        assert refused.pop()[1] == "being-written" and folder.is_dir()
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
    until(lambda: run_set.run.view["exported"], what="the exports")
    assert run_set.run.view["exporting"] is False
    assert run_set.run.view["exported"][0]["name"] == "points.csv"
    run_set.runs.editDetails(str(folder), {"name": "named", "sample": "", "notes": ""})
    assert refused == [] and not folder.exists()


def test_the_ending_is_told_once_the_exports_are_written(run_set: RunSet) -> None:
    control, folder = finished(run_set, exporting=True)
    ended: list[str] = []
    run_set.run.ended.connect(ended.append)
    assert ended == [] and run_set.run.view["exporting"] is True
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
    assert ended == ["done"] and run_set.run.view["exporting"] is False


@pytest.mark.parametrize("many", [False, True])
def test_a_run_trashed_in_runs_has_no_folder_on_the_page(
    run_set: RunSet, trashed: list[Path], many: bool
) -> None:
    control, folder = finished(run_set)
    assert run_set.run.view["folder"] == str(folder)
    if many:
        run_set.runs.trashMany([str(folder)])
    else:
        run_set.runs.trash(str(folder))
    until(lambda: run_set.run.view["folder"] == "", what="the page without it")
    assert len(trashed) == 1 and run_set.run.view["state"] == "done"
    control.show(state="done", run="r1", started=100.0, folder=folder, points=3)
    until(lambda: run_set.run.view["points"] == 3, what="the next reading")
    assert run_set.run.view["folder"] == "", "the next reading brings it back"
