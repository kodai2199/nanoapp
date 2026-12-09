"""M8 4a: the links between a run and the analyses of it, both ways, through renames and moves."""

import importlib.util
import json
import time
from pathlib import Path

import pytest

from nanoapp_core import analyses, tidy
from nanoapp_core.record import Input

_spec = importlib.util.spec_from_file_location(
    "analyses_support", Path(__file__).with_name("analyses_support.py")
)
support = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(support)
make_run, sweep = support.make_run, support.sweep
FET = {"vg": "V", "ids": "A", "elapsed": "s"}


@pytest.fixture
def user(tmp_path):
    folder = tmp_path / "data" / "giulio"
    folder.mkdir(parents=True)
    return folder


@pytest.fixture
def project(user):
    return user / "Graphene"


def run(project, folder, run_id, **kwargs):
    return make_run(project, folder, sweep(), FET, run=run_id, name=folder, **kwargs)


def analysis(project, folder, *inputs, started="2026-12-02T10:00:00.000+00:00"):
    rows = [Input(i, n, rel, {"vg": "vg"}).to_json() for i, n, rel in inputs]
    return make_run(
        project, folder, [{"run": "x"}], {"run": ""}, inputs=rows, started=started
    )


def where(found):
    return [(r.folder.name, r.state) for r in found]


# --- from a run to its analyses ---------------------------------------------------


def test_a_run_lists_the_analyses_that_read_it_newest_first(project):
    a = run(project, "run-a", "a")
    run(project, "run-b", "b")
    analysis(
        project,
        "ana-1",
        ("a", "run-a", "run-a"),
        started="2026-12-02T10:00:00.000+00:00",
    )
    analysis(
        project,
        "ana-2",
        ("a", "run-a", "run-a"),
        ("b", "run-b", "run-b"),
        started="2026-12-03T10:00:00.000+00:00",
    )
    analysis(project, "ana-3", ("b", "run-b", "run-b"))
    found = analyses.analyses_of(a)
    assert where(found) == [("ana-2", "done"), ("ana-1", "done")]
    assert found[0].experiment == "Transfer curve"  # a record summary like any run's
    assert [r.folder.name for r in analyses.analyses_of(project / "run-b")] == [
        "ana-2",
        "ana-3",
    ]


def test_a_run_nobody_read_has_no_analyses(project):
    a = run(project, "run-a", "a")
    run(project, "run-b", "b")
    analysis(project, "ana", ("b", "run-b", "run-b"))
    assert analyses.analyses_of(a) == []
    assert analyses.analyses_of(project / "missing") == []


def test_the_link_follows_the_run_through_a_rename(project):
    a = run(project, "run-a", "a")
    analysis(project, "ana", ("a", "run-a", "run-a"))
    renamed = tidy.edit_run(a, name="Better name", sample="", notes="")
    assert renamed.name != "run-a"
    assert [r.folder.name for r in analyses.analyses_of(renamed)] == ["ana"]


def test_an_analysis_in_another_project_is_found_when_asked_to_look_further(
    user, project
):
    a = run(project, "run-a", "a")
    other = user / "Other"
    analysis(other, "ana", ("a", "run-a", "../Graphene/run-a"))
    assert analyses.analyses_of(a) == []  # the project's own records only
    assert [r.folder.name for r in analyses.analyses_of(a, within=user)] == ["ana"]


def test_a_record_of_another_format_or_unreadable_is_skipped(project):
    a = run(project, "run-a", "a")
    analysis(project, "ana", ("a", "run-a", "run-a"))
    broken = project / "broken"
    broken.mkdir()
    (broken / "run.json").write_text("{not json", encoding="utf-8")
    old = project / "old"
    old.mkdir()
    (old / "run.json").write_text('{"format": 1, "run": "z"}', encoding="utf-8")
    assert [r.folder.name for r in analyses.analyses_of(a)] == ["ana"]


def test_an_experiments_run_does_not_count_as_an_analysis_of_itself(project):
    a = run(project, "run-a", "a")
    assert analyses.analyses_of(a) == []


# --- from an analysis to its runs -------------------------------------------------


def test_the_inputs_resolve_to_their_folders(project):
    run(project, "run-a", "a")
    run(project, "run-b", "b")
    ana = analysis(project, "ana", ("a", "run-a", "run-a"), ("b", "run-b", "run-b"))
    found = analyses.resolve_inputs(ana, trash=[])
    assert [(r.input.run, r.folder, r.state) for r in found] == [
        ("a", project / "run-a", "found"),
        ("b", project / "run-b", "found"),
    ]
    assert found[0].input.columns == {"vg": "vg"}


def test_the_inputs_resolve_after_a_rename_of_the_run(project):
    a = run(project, "run-a", "a")
    ana = analysis(project, "ana", ("a", "run-a", "run-a"))
    renamed = tidy.edit_run(a, name="Another", sample="", notes="")
    (found,) = analyses.resolve_inputs(ana, trash=[])
    assert (found.folder, found.state) == (renamed, "found")


def test_the_inputs_resolve_after_a_move_of_the_run_to_another_project(user, project):
    a = run(project, "run-a", "a")
    ana = analysis(project, "ana", ("a", "run-a", "run-a"))
    target = user / "Elsewhere"
    target.mkdir()
    (moved,) = tidy.move_runs([a], target)
    (found,) = analyses.resolve_inputs(ana, trash=[])
    assert (found.folder, found.state) == (moved, "found")


def test_the_inputs_resolve_after_the_analysis_itself_is_moved(user, project):
    run(project, "run-a", "a")
    ana = analysis(project, "ana", ("a", "run-a", "run-a"))
    target = user / "Elsewhere"
    target.mkdir()
    (moved,) = tidy.move_runs([ana], target)
    (found,) = analyses.resolve_inputs(moved, trash=[])
    assert (found.folder, found.state) == (project / "run-a", "found")


def test_a_folder_with_the_old_name_but_another_run_is_not_taken_for_it(project):
    a = run(project, "run-a", "a")
    ana = analysis(project, "ana", ("a", "run-a", "run-a"))
    a.rename(project / "kept")
    run(project, "run-a", "someone-else")  # the name is used again, by another run
    (found,) = analyses.resolve_inputs(ana, trash=[])
    assert (found.folder, found.state) == (project / "kept", "found")


def test_a_run_in_the_trash_is_said_to_be_trashed(tmp_path, project):
    a = run(project, "run-a", "a")
    ana = analysis(project, "ana", ("a", "run-a", "run-a"))
    trash = tmp_path / "Trash" / "files"
    trash.mkdir(parents=True)
    a.rename(trash / "run-a")
    (found,) = analyses.resolve_inputs(ana, trash=[trash])
    assert (found.folder, found.state) == (None, "trashed")


def test_a_run_found_nowhere_is_not_found(tmp_path, project):
    a = run(project, "run-a", "a")
    ana = analysis(project, "ana", ("a", "run-a", "run-a"))
    import shutil

    shutil.rmtree(a)
    empty = tmp_path / "Trash" / "files"
    empty.mkdir(parents=True)
    (found,) = analyses.resolve_inputs(ana, trash=[empty])
    assert (found.folder, found.state) == (None, "not found")
    (again,) = analyses.resolve_inputs(ana, trash=[])
    assert again.state == "not found"


def test_each_input_is_told_apart_when_some_are_gone(tmp_path, project):
    run(project, "run-a", "a")
    gone = run(project, "run-b", "b")
    ana = analysis(project, "ana", ("a", "run-a", "run-a"), ("b", "run-b", "run-b"))
    trash = tmp_path / "bin"
    trash.mkdir()
    gone.rename(trash / "run-b")
    assert [
        (r.input.run, r.state) for r in analyses.resolve_inputs(ana, trash=[trash])
    ] == [
        ("a", "found"),
        ("b", "trashed"),
    ]


def test_another_users_runs_are_not_searched(tmp_path, user, project):
    a = run(project, "run-a", "a")
    ana = analysis(project, "ana", ("a", "run-a", "run-a"))
    other = tmp_path / "data" / "someone" / "P"
    moved = make_run(other, "run-a", sweep(), FET, run="a2")
    import shutil

    shutil.rmtree(a)
    (found,) = analyses.resolve_inputs(ana, trash=[])
    assert found.state == "not found" and moved.exists()


def test_an_experiments_record_has_no_inputs(project):
    a = run(project, "run-a", "a")
    assert analyses.resolve_inputs(a, trash=[]) == []


def test_the_system_trash_is_only_asked_for_when_nothing_is_given(monkeypatch, project):
    run(project, "run-a", "a")
    ana = analysis(project, "ana", ("a", "run-a", "run-a"))
    asked = []
    monkeypatch.setattr(analyses, "system_trash", lambda: asked.append(1) or [])
    analyses.resolve_inputs(ana)  # found at once: the trash is not looked at
    assert asked == []
    (project / "run-a").rename(project / "run-a-renamed")
    (found,) = analyses.resolve_inputs(ana)
    assert found.state == "found" and asked == []  # found by id: still not in the trash


def test_the_system_trash_is_the_folder_the_desktop_keeps_when_it_exists(
    monkeypatch, tmp_path
):
    monkeypatch.setattr(analyses.sys, "platform", "linux")
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "share"))
    assert analyses.system_trash() == []
    (tmp_path / "share" / "Trash" / "files").mkdir(parents=True)
    assert analyses.system_trash() == [tmp_path / "share" / "Trash" / "files"]
    monkeypatch.setattr(analyses.sys, "platform", "win32")
    assert analyses.system_trash() == []


def test_the_links_of_a_run_among_500_records_take_under_200_ms(project):
    target = run(project, "target", "t1")
    record = json.loads((target / "run.json").read_text(encoding="utf-8"))
    record["columns"] = [{"name": f"c{n}", "unit": "A"} for n in range(12)]
    record["parameters"] = [
        {"name": f"p{n}", "value": n, "unit": ""} for n in range(30)
    ]
    for n in range(500):
        folder = project / f"run{n:03d}"
        folder.mkdir()
        mine = {**record, "run": f"id{n}", "name": f"Run {n}"}
        if n % 100 == 7:  # five of them are analyses of the target
            mine["made_by"] = {**mine["made_by"], "kind": "analysis", "entry": "ana:a"}
            mine["source"] = {
                "inputs": [Input("t1", "target", "target", {"vg": "vg"}).to_json()]
            }
        (folder / "run.json").write_text(json.dumps(mine), encoding="utf-8")
    # CPU time, not wall time: the bound is the work's cost, and a busy machine that
    # deschedules the process must not count as the work being slow.
    start = time.process_time()
    found = analyses.analyses_of(target)
    elapsed = time.process_time() - start
    assert len(found) == 5
    assert elapsed < 0.2, f"{elapsed * 1000:.0f} ms"
