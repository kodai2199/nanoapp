"""The Runs bridge's tidying: scope, word-start filter, selection, details, move, trash many (M6.1 step 2)."""

from __future__ import annotations

import os
import threading
import time
from pathlib import Path

import pytest
from nanoapp_core import tidy
from tests.runs_support import runs_module
from nanoapp.bridges.runs.tidying import Tidy
from nanoapp_core.store import read_json
from PySide6.QtCore import QObject, Signal

from tests.bridges_support import make_project, until
from tests.runs_support import make_record_run, quick_run, signals, stamp

pytest_plugins = ("tests.bridges_support", "tests.runs_support")

REF = "scenarios:scenarios:tagged"


class _Offers(QObject):
    """What `Runs` reads of the `Experiments` bridge: `offers` and `offersChanged`."""

    offersChanged = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.offers: list[dict] = []


def other_project(project, name: str) -> Path:
    """Another project of the same user; its folder."""
    make_project(project.bridges, name)
    return project.bridges.shell.current_user().folder / name


def settled(project, **changes) -> None:
    for key, value in changes.items():
        setattr(project.runs, key, value)
    project.settle()


def names_of(project) -> list[str]:
    return [Path(row["folder"]).name for row in project.runs.rows]


def watch(runs) -> list[tuple]:
    seen: list[tuple] = []
    runs.selectionChanged.connect(lambda: seen.append(tuple(runs.selection)))
    return seen


# scope


def test_the_scope_is_the_project_until_told_and_refuses_another_word(rig) -> None:
    project = rig()
    refused, _ = signals(project.runs)
    changes: list[str] = []
    project.runs.scopeChanged.connect(lambda: changes.append(project.runs.scope))
    assert project.runs.scope == "project"
    project.runs.scope = "everything"
    assert project.runs.scope == "project" and changes == []
    assert refused == [("scope", "invalid-value", {"value": "everything"})]
    project.runs.scope = "project"  # no change, no signal
    project.runs.scope = "all"
    assert project.runs.scope == "all" and changes == ["all"]


def test_scope_all_lists_every_run_of_the_user_and_each_row_names_its_project(
    rig,
) -> None:
    project = rig()
    elsewhere = other_project(project, "wafer-b")
    project.run("a", started=stamp(0))
    quick_run(elsewhere / "b", started=stamp(5))
    quick_run(elsewhere / "c", started=stamp(3))
    project.reload()
    assert names_of(project) == ["a"] and project.runs.rows[0]["project"] == "g"
    settled(project, scope="all")
    assert names_of(project) == ["b", "c", "a"] and project.runs.total == 3
    assert [row["project"] for row in project.runs.rows] == ["wafer-b", "wafer-b", "g"]
    settled(project, scope="project")
    assert names_of(project) == ["a"] and project.runs.total == 1


def test_the_scope_is_kept_when_another_project_is_opened(rig) -> None:
    project = rig()
    elsewhere = other_project(project, "wafer-b")
    project.run("a")
    quick_run(elsewhere / "b", started=stamp(5))
    settled(project, scope="all")
    assert names_of(project) == ["b", "a"]
    assert project.bridges.shell.chooseProject("wafer-b")
    project.settle()
    assert project.runs.scope == "all" and names_of(project) == ["b", "a"]


# filter: the start of a word


def test_every_filter_word_must_start_a_word_of_the_run(rig) -> None:
    project = rig()
    project.run("a", name="S12", sample="Graphene", notes="alpha=beta,gamma;delta")
    project.run("b", name="S13", sample="chip", notes="epsilon (zeta) [eta]")
    project.reload()

    def shown(text: str) -> list[str]:
        project.runs.filter = text
        return sorted(names_of(project))

    assert shown("grap") == ["a"] and shown("GRAPH S12") == ["a"]
    assert shown("raph") == [] and shown("hene") == []  # inside a word, not its start
    assert shown("lpha") == [] and shown("alpha") == ["a"]
    for word in ("beta", "gamma", "delta"):  # split on = , ;
        assert shown(word) == ["a"]
    for word in ("zeta", "eta", "epsilon"):  # split on ( ) [ ]
        assert shown(word) == ["b"]
    assert shown("alpha=beta") == ["a"]
    assert shown("chip nothing") == [] and shown("") == ["a", "b"]


def test_the_filter_also_reads_parameters_values_and_the_project(rig) -> None:
    project = rig()
    offers = _Offers()
    project.runs.declared_from(offers)
    elsewhere = other_project(project, "wafer-b")
    project.run("a", parameters=(("vds", 0.1, "V"), ("n", 3, None)))
    quick_run(elsewhere / "b", parameters=(("vds", 0.5, "V"),))
    settled(project, scope="all")

    def shown(text: str) -> list[str]:
        project.runs.filter = text
        return sorted(names_of(project))

    assert shown("vds") == ["a", "b"] and shown("n") == ["a"]  # parameter names
    assert shown("0.1") == ["a"] and shown("0.1 V") == ["a"]  # value, value with unit
    assert shown("0.5 V") == ["b"] and shown("0.15") == []
    assert shown("wafer") == ["b"] and shown("g") == ["a"]  # project name
    assert shown("drain") == []  # the label is not known yet
    offers.offers = [
        {
            "name": "Transfer curve",
            "ref": REF,
            "parameters": [{"name": "vds", "label": "Drain voltage"}],
        }
    ]
    offers.offersChanged.emit()
    assert shown("drain volt") == ["a", "b"] and shown("voltage drain") == ["a", "b"]
    assert shown("rain") == []


# selection


def three(project) -> list[str]:
    for index, name in enumerate("abc"):
        project.run(name, started=stamp(index))
    project.reload()
    return [row["folder"] for row in project.runs.rows]  # c, b, a


def test_select_toggle_extend_and_clear_work_on_the_folders_shown(rig) -> None:
    project = rig()
    c, b, a = three(project)
    seen = watch(project.runs)
    assert project.runs.selection == []
    project.runs.select(b)
    assert project.runs.selection == [b]
    project.runs.toggle(a)  # added: in the order shown
    assert project.runs.selection == [b, a]
    project.runs.toggle(b)
    assert project.runs.selection == [a]
    project.runs.select(c)  # the anchor
    project.runs.extendTo(a)
    assert project.runs.selection == [c, b, a]
    project.runs.extendTo(b)  # replaces: anchor c to b
    assert project.runs.selection == [c, b]
    project.runs.selectAll()
    assert project.runs.selection == [c, b, a]
    project.runs.selectAll()  # nothing changes, nothing said
    project.runs.clearSelection()
    assert project.runs.selection == [] and seen[-1] == ()
    assert len(seen) == 8
    project.runs.select(str(project.project / "nowhere"))  # not a row shown
    assert project.runs.selection == []


def test_extend_with_no_anchor_selects_just_that_run_and_works_upwards(rig) -> None:
    project = rig()
    c, b, a = three(project)
    project.runs.extendTo(b)
    assert project.runs.selection == [b]
    project.runs.toggle(a)  # the anchor is a now
    project.runs.extendTo(c)
    assert project.runs.selection == [c, b, a]


def test_a_filter_a_reload_and_a_scope_prune_the_selection(rig) -> None:
    project = rig()
    elsewhere = other_project(project, "wafer-b")
    c, b, a = three(project)
    far = str(quick_run(elsewhere / "z", started=stamp(9), name="zed"))
    project.runs.selectAll()
    project.runs.filter = "S12"  # all three are S12: nothing hidden
    assert project.runs.selection == [c, b, a]
    project.run("b", name="other")  # the filter hides b after a reload
    project.runs.filter = "S12"
    project.reload()
    assert project.runs.selection == [c, a]
    project.runs.filter = ""
    project.runs.selectAll()
    project.settle()  # Windows refuses to rename a folder a background read still has open
    (project.project / "c").rename(project.project / "gone")  # not a run any more
    for entry in (project.project / "gone").iterdir():
        entry.unlink()
    (project.project / "gone").rmdir()
    project.reload()
    assert project.runs.selection == [b, a]
    settled(project, scope="all")
    project.runs.select(far)
    project.runs.toggle(a)
    assert project.runs.selection == [far, a]
    settled(project, scope="project")
    assert project.runs.selection == [a]


def test_leaving_the_project_clears_the_selection(rig) -> None:
    project = rig()
    other_project(project, "wafer-b")
    three(project)
    project.runs.selectAll()
    assert project.bridges.shell.chooseProject("wafer-b")
    project.settle()
    assert project.runs.selection == []


# details


def test_editing_the_details_renames_the_folder_and_the_row_the_selection_and_the_opened_run(
    rig,
) -> None:
    project = rig()
    old = project.real("r", name="S12", sample="chip 4", notes="old")
    other = project.run("other", started=stamp(5))
    project.reload()
    assert project.open(old) == []
    project.runs.select(str(old))
    refused, done = signals(project.runs)
    project.runs.editDetails(str(old), " New name ", "chip 9", "fresh\nnotes")
    assert refused == [] and len(done) == 1 and done[0][0] == "edit"
    new = Path(done[0][1])
    assert new.parent == project.project and new != old and new.is_dir()
    assert not old.exists() and "New name" in new.name
    (row,) = [row for row in project.runs.rows if row["folder"] == str(new)]
    assert row["name"] == "New name" and row["sample"] == "chip 9"
    assert row["notes"] == "fresh" and row["notesAll"] == "fresh\nnotes"
    assert project.runs.total == 2 and other.exists()
    assert project.runs.selection == [str(new)]
    opened = project.runs.opened
    assert opened["folder"] == str(new) and opened["folderName"] == new.name
    assert opened["name"] == "New name" and opened["sample"] == "chip 9"
    assert opened["notes"] == "fresh\nnotes" and opened["here"] is True
    record = read_json(new / "run.json")
    assert record["name"] == "New name" and record["notes"] == "fresh\nnotes"
    assert tidy.trail(record)[-1]["what"] == "details"
    project.runs.filter = "chip 9"  # the filter reads the new details
    assert names_of(project) == [new.name]


def test_editing_the_notes_alone_keeps_the_folder(rig) -> None:
    project = rig()
    folder = project.run("r", name="S12")
    project.reload()
    refused, done = signals(project.runs)
    project.runs.editDetails(str(folder), "S12", "chip 4", "words")
    assert refused == [] and done == [("edit", str(folder))]
    assert read_json(folder / "run.json")["notes"] == "words"
    assert project.runs.rows[0]["notes"] == "words"


@pytest.mark.parametrize(
    ("name", "code"),
    [("x" * 81, "bad-details"), ("two\nlines", "bad-details")],
)
def test_details_the_core_refuses_say_why_and_change_nothing(
    rig, name: str, code: str
) -> None:
    project = rig()
    folder = project.run("r")
    project.reload()
    refused, done = signals(project.runs)
    project.runs.editDetails(str(folder), name, "", "")
    assert [item[:2] for item in refused] == [("edit", code)] and done == []
    assert folder.is_dir() and project.runs.rows[0]["name"] == "S12"


def test_editing_a_run_that_is_going_or_unknown_is_refused(rig, tmp_path) -> None:
    project = rig()
    going = project.real("going", state="running", ended=None)
    project.active.add(going)
    project.reload()
    refused, done = signals(project.runs)
    project.runs.editDetails(str(going), "new", "", "")
    project.runs.editDetails(str(quick_run(tmp_path / "x")), "new", "", "")
    project.runs.editDetails("", "new", "", "")
    assert [item[:2] for item in refused] == [
        ("edit", "in-run"),
        ("edit", "not-found"),
        ("edit", "not-found"),
    ]
    assert done == [] and going.is_dir()


def test_a_run_left_running_is_listed_again_after_its_details_change(rig) -> None:
    project = rig()
    folder = project.real("left", state="running", ended=None, name="old")
    project.reload()
    assert project.runs.rows[0]["outcome"] == "interrupted"
    _, done = signals(project.runs)
    project.runs.editDetails(str(folder), "old", "chip", "note")
    project.settle()
    assert done and project.runs.rows[0]["outcome"] == "interrupted"


# move


def two_runs_and_a_target(project) -> tuple[Path, Path, Path]:
    elsewhere = other_project(project, "wafer-b")
    a = project.real("a", started=stamp(0), name="A")
    b = project.run("b", started=stamp(5), name="B")
    project.reload()
    return a, b, elsewhere


def test_move_takes_the_runs_out_of_the_list_of_the_project(rig) -> None:
    project = rig()
    a, b, elsewhere = two_runs_and_a_target(project)
    project.runs.selectAll()
    assert project.open(a) == []
    refused, done = signals(project.runs)
    project.runs.move([str(a)], "wafer-b")
    assert refused == [] and done == [("move", "1\twafer-b")]
    assert names_of(project) == ["b"] and project.runs.total == 1
    assert (elsewhere / "a" / "run.json").is_file() and not a.exists()
    assert project.runs.selection == [str(b)]
    opened = project.runs.opened  # F5: it stays open, on its new folder
    assert opened["folder"] == str(elsewhere / "a")
    assert opened["project"] == "wafer-b" and opened["here"] is False
    last = tidy.trail(read_json(elsewhere / "a" / "run.json"))[-1]
    assert last["what"] == "moved" and last["to"]["project"] == "wafer-b"


def test_move_in_the_scope_all_changes_the_project_and_the_folder_of_the_rows(
    rig,
) -> None:
    project = rig()
    a, b, elsewhere = two_runs_and_a_target(project)
    settled(project, scope="all")
    project.runs.selectAll()
    refused, done = signals(project.runs)
    project.runs.move([str(a), str(b)], "wafer-b")
    assert refused == [] and done == [("move", "2\twafer-b")]
    assert project.runs.total == 2 and names_of(project) == ["b", "a"]
    assert [row["project"] for row in project.runs.rows] == ["wafer-b", "wafer-b"]
    assert project.runs.selection == [str(elsewhere / "b"), str(elsewhere / "a")]
    project.reload()
    assert names_of(project) == ["b", "a"] and (elsewhere / "b").is_dir()


def test_a_move_the_core_refuses_says_why_and_moves_nothing(rig, tmp_path) -> None:
    project = rig()
    a, b, elsewhere = two_runs_and_a_target(project)
    project.active.add(b)
    project.real("c", started=stamp(7))
    project.reload()
    refused, done = signals(project.runs)
    project.runs.move([str(a), str(b)], "wafer-b")  # b is going
    project.runs.move([str(a)], "g")  # the project it is in
    project.runs.move([str(a)], "nowhere")
    project.runs.move([str(a)], "../elsewhere")
    project.runs.move([str(quick_run(tmp_path / "x"))], "wafer-b")
    project.runs.move([], "wafer-b")
    assert [item[:2] for item in refused] == [
        ("move", "in-run"),
        ("move", "same-project"),
        ("move", "not-a-project"),
        ("move", "not-a-project"),
        ("move", "not-found"),
        ("move", "not-found"),
    ]
    assert done == [] and a.is_dir() and b.is_dir() and project.runs.total == 3


def test_a_move_that_fails_half_way_reads_the_list_again(
    rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = rig()
    a, b, elsewhere = two_runs_and_a_target(project)
    real = os.rename

    def rename(src, dst, *args, **kwargs):
        if Path(src).name == "b":
            raise OSError(13, "Permission denied")
        return real(src, dst, *args, **kwargs)

    monkeypatch.setattr(tidy.os, "rename", rename)
    refused, done = signals(project.runs)
    project.runs.move([str(a), str(b)], "wafer-b")
    assert done == [] and len(refused) == 1
    assert (
        refused[0][:2] == ("move", "os-error") and "1 of 2" in refused[0][2]["reason"]
    )
    project.settle()
    assert names_of(project) == ["b"] and (elsewhere / "a").is_dir() and b.is_dir()


def test_move_to_new_makes_the_project_and_moves_into_it(rig) -> None:
    project = rig()
    a, b, _ = two_runs_and_a_target(project)
    refused, done = signals(project.runs)
    project.runs.moveToNew([str(a), str(b)], " Fresh start ")
    assert refused == [] and done == [("move", "2\tFresh start")]
    target = project.bridges.shell.current_user().folder / "Fresh start"
    assert sorted(entry.name for entry in target.iterdir()) == ["a", "b"]
    assert project.runs.total == 0


@pytest.mark.parametrize(
    ("name", "code"),
    [
        ("", "empty-name"),
        ("   ", "empty-name"),
        ("a/b", "separator"),
        ("a\\b", "separator"),
        ("WAFER-B", "exists"),
        ("G", "exists"),
        ("..", "invalid-value"),
    ],
)
def test_move_to_new_refuses_a_bad_name_and_makes_no_project(
    rig, name: str, code: str
) -> None:
    project = rig()
    a, _, _ = two_runs_and_a_target(project)
    user = project.bridges.shell.current_user().folder
    before = sorted(entry.name for entry in user.iterdir())
    refused, done = signals(project.runs)
    project.runs.moveToNew([str(a)], name)
    assert [item[:2] for item in refused] == [("move", code)] and done == []
    assert sorted(entry.name for entry in user.iterdir()) == before and a.is_dir()


def test_move_to_new_leaves_no_empty_project_when_the_move_is_refused(rig) -> None:
    project = rig()
    a, b, _ = two_runs_and_a_target(project)
    project.active.add(b)
    refused, _ = signals(project.runs)
    project.runs.moveToNew([str(a), str(b)], "fresh")
    assert [item[:2] for item in refused] == [("move", "in-run")]
    assert not (project.bridges.shell.current_user().folder / "fresh").exists()


# trash many


def test_trash_many_moves_each_folder_and_says_how_many(rig, trashed) -> None:
    project = rig()
    a = project.real("a", started=stamp(0))
    b = project.run("b", started=stamp(1))
    c = project.run("c", started=stamp(2))
    project.reload()
    assert project.open(a) == []
    project.runs.selectAll()
    refused, done = signals(project.runs)
    project.runs.trashMany([str(a), str(b)])
    until(lambda: refused or done, what="the trash")
    assert refused == [] and done == [("trash", "2")]
    assert sorted(path.name[2:] for path in trashed) == ["a", "b"]
    until(lambda: not project.runs.loading and project.runs.total == 1, what="list")
    assert names_of(project) == ["c"] and c.exists()
    assert project.runs.opened == {} and project.runs.selection == [str(c)]


def test_trash_many_with_a_run_going_trashes_none(rig, trashed) -> None:
    project = rig()
    a = project.run("a", started=stamp(0))
    going = project.real("going", state="running", ended=None, started=stamp(1))
    project.active.add(going)
    project.reload()
    refused, done = signals(project.runs)
    project.runs.trashMany([str(a), str(going)])
    project.runs.trashMany([str(a), "nowhere"])
    assert [item[:2] for item in refused] == [
        ("trash", "in-run"),
        ("trash", "not-found"),
    ]
    assert done == [] and trashed == [] and a.exists() and going.exists()


def test_trash_many_with_no_trash_says_so(rig, refusing_trash) -> None:
    project = rig()
    a = project.run("a")
    project.reload()
    refused, done = signals(project.runs)
    project.runs.trashMany([str(a)])
    until(lambda: refused or done, what="the trash")
    assert [item[:2] for item in refused] == [("trash", "no-trash")] and done == []
    assert "moved" not in refused[0][2]  # nothing went, so no count of runs gone
    assert a.exists()


# a run of another project


def test_scope_all_opens_a_run_of_another_project_and_scope_project_does_not(
    rig,
) -> None:
    project = rig()
    elsewhere = other_project(project, "wafer-b")
    here = project.real("a")
    there = make_record_run(elsewhere / "b")
    project.reload()
    refused = project.open(there)
    assert [item[:2] for item in refused] == [("open", "not-found")]
    settled(project, scope="all")
    assert project.open(there) == []
    assert project.runs.opened["folder"] == str(there)
    assert project.runs.opened["project"] == "wafer-b"
    assert project.runs.opened["here"] is False
    project.runs.close()
    assert project.open(here) == []
    assert project.runs.opened["project"] == "g" and project.runs.opened["here"] is True


def test_use_values_of_a_run_of_another_project_needs_the_experiment_offered_here(
    rig,
) -> None:
    project = rig()
    elsewhere = other_project(project, "wafer-b")
    there = quick_run(elsewhere / "b", sample="chip 7")
    here = project.run("a", sample="chip 1")
    offers = _Offers()
    project.runs.declared_from(offers)
    settled(project, scope="all")
    refused, _ = signals(project.runs)
    wanted: list[tuple] = []
    project.runs.parametersWanted.connect(lambda *a: wanted.append(a))
    project.runs.useParameters(str(there))
    until(lambda: refused, what="the refusal")
    assert [item[:2] for item in refused] == [("useParameters", "not-here")]
    assert wanted == []
    project.runs.useParameters(str(here))  # in this project: as always
    until(lambda: wanted, what="the values")
    assert [item[0] for item in wanted] == [REF] and wanted[0][2] == "chip 1"
    assert project.runs.useBlocked(str(there)) is True
    assert project.runs.useBlocked(str(here)) is False
    assert project.runs.useBlocked(str(there) + "-nope") is False
    offers.offers = [{"name": "Transfer curve", "ref": REF, "parameters": []}]
    assert project.runs.useBlocked(str(there)) is False
    project.runs.useParameters(str(there))
    until(lambda: len(wanted) == 2, what="the values")
    assert [item[2] for item in wanted] == ["chip 1", "chip 7"]
    assert len(refused) == 1


# a project renamed


def test_a_renamed_project_is_followed_by_the_rows_the_selection_and_the_opened_run(
    rig,
) -> None:
    project = rig()
    elsewhere = other_project(project, "wafer-b")
    project.run("a", started=stamp(0))
    there = make_record_run(elsewhere / "b", started=stamp(5))
    project.reload()
    settled(project, scope="all")
    assert project.open(there) == []
    project.runs.selectAll()
    elsewhere.rename(elsewhere.parent / "wafer-c")
    project.runs.project_renamed("wafer-b", "wafer-c")
    new = elsewhere.parent / "wafer-c" / "b"
    assert [row["project"] for row in project.runs.rows] == ["wafer-c", "g"]
    assert project.runs.selection == [str(new), str(project.project / "a")]
    assert project.runs.opened["folder"] == str(new)
    assert project.runs.opened["project"] == "wafer-c"
    project.settle()
    assert names_of(project) == ["b", "a"] and project.runs.selection[0] == str(new)


# the pictures' fake


def test_the_fake_kinds_all_and_selected_set_the_view_up_and_are_put_back(rig) -> None:
    from tools.fakes import runs as runs_fake

    project = rig()
    runs_fake.write(project.project, "all")
    undo = runs_fake.install("all")
    try:
        project.reload()
        project.settle()
        assert project.runs.scope == "all" and project.runs.total == 8
        assert {row["project"] for row in project.runs.rows} == {
            "g",
            *runs_fake.OTHER_PROJECTS,
        }
    finally:
        undo()
    settled(project, scope="project")
    assert project.runs.total == 3
    undo = runs_fake.install("selected")
    try:
        project.reload()
        until(lambda: len(project.runs.selection) == 3, what="the selection")
        assert project.runs.selection == [
            row["folder"] for row in project.runs.rows[:3]
        ]
    finally:
        undo()


# time


def test_a_thousand_runs_in_five_projects_load_and_filter_fast(rig) -> None:
    project = rig()
    folders = [project.project] + [
        other_project(project, f"wafer-{n}") for n in range(4)
    ]
    for index in range(1000):
        quick_run(
            folders[index % 5] / f"r{index:04d}",
            started=stamp(index // 60 % 60, index % 60, day=1 + index // 3600),
            name=f"S{index}",
            sample="chip" if index % 2 else "wafer",
            notes="n" * 40,
        )
    loads = []
    project.runs.scope = "all"
    # CPU time, not wall time: the bound is the work's cost, and a busy machine that
    # deschedules the process must not count as the work being slow.
    begun = time.process_time()
    project.settle()
    loads.append(time.process_time() - begun)
    for _ in range(2):  # best of three, for a slow runner
        begun = time.process_time()
        project.runs.reload()
        project.settle()
        loads.append(time.process_time() - begun)
    assert min(loads) < 1.0, loads
    assert project.runs.total == 1000 and len(project.runs.rows) == 1000
    for text, count in (("chip", 500), ("s99 chip", 6), ("wafer-2", 200), ("zzz", 0)):
        times = []
        for _ in range(3):
            begun = time.process_time()
            project.runs.filter = text
            project.runs.rows  # noqa: B018
            times.append(time.process_time() - begun)
            project.runs.filter = ""
        assert min(times) < 1.0, (text, times)
        project.runs.filter = text
        assert len(project.runs.rows) == count, text
        project.runs.filter = ""


# review findings: races, busy runs, stale views, folding, hidden projects


def stale_list(
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[threading.Event, threading.Event]:
    """Make each list job read the disk, then wait: `(started, gate)`. What it read
    is out of date once `gate` is set after a change."""
    real = runs_module._read_list
    started, gate = threading.Event(), threading.Event()

    def late(*args, **kwargs):
        found = real(*args, **kwargs)
        started.set()
        assert gate.wait(30)
        return found

    monkeypatch.setattr(runs_module, "_read_list", late)
    return started, gate


def test_a_list_job_in_flight_cannot_undo_an_edit(
    rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = rig()
    folder = project.run("r", name="old")
    project.reload()
    started, gate = stale_list(monkeypatch)
    project.runs.reload()
    until(started.is_set, what="the list job")
    _, done = signals(project.runs)
    project.runs.editDetails(str(folder), "newer", "chip 4", "")
    assert done and Path(done[0][1]).is_dir()
    gate.set()
    project.settle()
    assert names_of(project) == [Path(done[0][1]).name]
    assert project.runs.rows[0]["name"] == "newer" and not project.runs.loading


def test_a_list_job_in_flight_cannot_undo_a_move_or_new_notes(
    rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = rig()
    a, b, elsewhere = two_runs_and_a_target(project)
    settled(project, scope="all")
    assert project.open(a) == []
    started, gate = stale_list(monkeypatch)
    project.runs.reload()
    until(started.is_set, what="the list job")
    project.runs.move([str(a)], "wafer-b")
    _, done = signals(project.runs)
    project.runs.setNotes("later")
    until(lambda: done, what="the notes")
    gate.set()
    project.settle()
    by_name = {Path(row["folder"]).name: row for row in project.runs.rows}
    assert by_name["a"]["project"] == "wafer-b" and by_name["a"]["notes"] == "later"
    assert by_name["a"]["folder"] == str(elsewhere / "a")


def test_a_list_job_in_flight_cannot_bring_back_a_run_moved_out(
    rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = rig()
    a, b, _ = two_runs_and_a_target(project)
    started, gate = stale_list(monkeypatch)
    project.runs.reload()
    until(started.is_set, what="the list job")
    project.runs.move([str(a)], "wafer-b")
    gate.set()
    project.settle()
    assert names_of(project) == ["b"] and project.runs.total == 1


def test_a_renamed_project_is_not_undone_by_a_list_job_in_flight(
    rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = rig()
    elsewhere = other_project(project, "wafer-b")
    quick_run(elsewhere / "b")
    settled(project, scope="all")
    started, gate = stale_list(monkeypatch)
    project.runs.reload()
    until(started.is_set, what="the list job")
    elsewhere.rename(elsewhere.parent / "wafer-c")
    project.runs.project_renamed("wafer-b", "wafer-c")
    gate.set()
    project.settle()
    assert [row["project"] for row in project.runs.rows] == ["wafer-c"]


# a run being written


@pytest.mark.parametrize("kind", ["export", "setNotes", "exportList"])
def test_a_run_being_written_cannot_be_edited_moved_or_trashed(
    rig, held, kind: str
) -> None:
    project = rig()
    a, b, elsewhere = two_runs_and_a_target(project)
    assert project.open(a) == []
    gate = held(
        {
            "export": "_write_export",
            "setNotes": "_write_notes",
            "exportList": "_write_list",
        }[kind]
    )
    if kind == "export":
        project.runs.export("csv")
    elif kind == "setNotes":
        project.runs.setNotes("words")
    else:
        project.runs.exportList("csv")
    until(gate.started.is_set, what="the write")
    refused, done = signals(project.runs)
    user = project.bridges.shell.current_user().folder
    project.runs.editDetails(str(a), "renamed", "", "")
    project.runs.move([str(a)], "wafer-b")
    project.runs.moveToNew([str(a)], "fresh")
    project.runs.trashMany([str(a)])
    assert [item[:2] for item in refused] == [
        ("edit", "being-written"),
        ("move", "being-written"),
        ("move", "being-written"),
        ("trash", "being-written"),
    ]
    assert done == [] and a.is_dir() and not (user / "fresh").exists()
    assert not (elsewhere / "a").exists()
    gate.let_go()
    until(lambda: done, what="the write to end")
    refused.clear()
    project.runs.editDetails(str(a), "renamed", "", "")
    assert refused == [] and done[-1][0] == "edit"


def test_a_move_drops_an_open_job_and_opens_the_run_at_its_new_folder(
    rig, held
) -> None:
    project = rig()
    a, _, elsewhere = two_runs_and_a_target(project)
    gate = held("_read_opened")
    project.runs.open(str(a))
    until(gate.started.is_set, what="the open job")
    project.runs.move([str(a)], "wafer-b")
    gate.let_go()
    until(
        lambda: project.runs.opened.get("folder") == str(elsewhere / "a"),
        what="the run opened at its new folder",
    )
    assert project.runs.opened["project"] == "wafer-b"


def test_move_to_new_checks_the_runs_once(rig, monkeypatch: pytest.MonkeyPatch) -> None:
    project = rig()
    a, _, _ = two_runs_and_a_target(project)
    calls: list[list] = []
    real = Tidy._movable

    def counting(self, folders):
        calls.append(folders)
        return real(self, folders)

    monkeypatch.setattr(Tidy, "_movable", counting)
    _, done = signals(project.runs)
    project.runs.moveToNew([str(a)], "fresh")
    assert len(calls) == 1 and done == [("move", "1\tfresh")]


# trash many


def test_trash_many_that_fails_part_way_says_how_many_went(
    rig, monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    project = rig()
    a = project.run("a", started=stamp(0))
    b = project.run("b", started=stamp(1))
    project.reload()
    asked: list[str] = []

    def fake(path: Path) -> tuple[bool, str]:
        asked.append(path.name)
        if len(asked) == 2:
            return False, "no trash here"
        (tmp_path / "bin").mkdir(exist_ok=True)
        path.rename(tmp_path / "bin" / path.name)
        return True, ""

    monkeypatch.setattr(runs_module, "_move_to_trash", fake)
    refused, done = signals(project.runs)
    project.runs.trashMany([str(a), str(b)])
    until(lambda: refused or done, what="the trash")
    assert done == []
    assert refused == [
        ("trash", "trash-partial", {"moved": 1, "left": 1, "reason": "no trash here"})
    ]
    until(lambda: project.runs.total == 1 and not project.runs.loading, what="list")


def test_trash_many_that_fails_in_the_job_reads_the_list_again(
    rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = rig()
    a = project.run("a")
    project.reload()

    def broken(paths):
        raise OSError(5, "disk gone")

    monkeypatch.setattr(runs_module, "_trash_all", broken)
    loading: list[bool] = []
    project.runs.loadingChanged.connect(lambda: loading.append(project.runs.loading))
    refused, _ = signals(project.runs)
    project.runs.trashMany([str(a)])
    until(lambda: refused, what="the refusal")
    until(lambda: loading.count(True) >= 1, what="the list read again")
    project.settle()


def test_trash_many_still_answers_when_the_project_changed_meanwhile(
    rig, held, trashed
) -> None:
    project = rig()
    a = project.run("a")
    other_project(project, "wafer-b")
    project.reload()
    gate = held("_trash_all")
    refused, done = signals(project.runs)
    project.runs.trashMany([str(a)])
    until(gate.started.is_set, what="the trash job")
    assert project.bridges.shell.chooseProject("wafer-b")
    gate.let_go()
    until(lambda: refused or done, what="the answer")
    project.settle()
    assert done == [("trash", "1")] and refused == [] and len(trashed) == 1


# selection and "here"


def test_the_opened_run_never_says_it_is_here_after_the_project_changed(rig) -> None:
    project = rig()
    a, _, _ = two_runs_and_a_target(project)
    settled(project, scope="all")
    assert project.open(a) == [] and project.runs.opened["here"] is True
    seen: list[dict] = []
    project.runs.openedChanged.connect(lambda: seen.append(project.runs.opened))
    assert project.bridges.shell.chooseProject("wafer-b")
    assert all(item.get("here") is not True for item in seen) and seen


def test_a_scope_change_clears_the_selection_and_the_other_projects_at_once(
    rig,
) -> None:
    project = rig()
    elsewhere = other_project(project, "wafer-b")
    a = project.run("a", started=stamp(0))
    far = quick_run(elsewhere / "z", started=stamp(9))
    project.reload()
    project.runs.select(str(a))
    project.runs.scope = "all"
    assert project.runs.selection == []  # not waiting for the list
    project.settle()
    project.runs.selectAll()
    assert set(project.runs.selection) == {str(a), str(far)}
    project.runs.scope = "project"
    assert names_of(project) == ["a"] and project.runs.total == 1
    assert project.runs.selection == [str(a)]


# filter folding


def test_the_filter_folds_case_and_accents_on_both_sides(rig) -> None:
    project = rig()
    project.run("a", name="Café one", started=stamp(0))  # NFC
    project.run("b", name="Café two", started=stamp(1))  # NFD
    project.run("c", name="other", started=stamp(2))
    project.reload()
    for text in ("cafe", "CAFE", "café", "café", "CAFÉ"):
        project.runs.filter = text
        assert names_of(project) == ["b", "a"], text
    project.runs.filter = ""


# hidden projects


def test_scope_all_refuses_runs_of_hidden_projects_and_of_what_is_no_project(
    rig,
) -> None:
    project = rig()
    user = project.bridges.shell.current_user().folder
    hidden = quick_run(user / ".hid" / "r")
    outer = quick_run(user / "outer")
    inner = quick_run(outer / "inner")
    project.run("a")
    settled(project, scope="all")
    refused, done = signals(project.runs)
    for folder in (hidden, inner):
        project.runs.open(str(folder))
        project.runs.trashMany([str(folder)])
    assert [item[:2] for item in refused] == [
        ("open", "not-found"),
        ("trash", "not-found"),
    ] * 2
    assert done == [] and hidden.is_dir() and inner.is_dir()


def test_use_values_and_use_blocked_read_no_record_on_the_gui_thread(
    rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = rig()
    elsewhere = other_project(project, "wafer-b")
    there = quick_run(elsewhere / "b", sample="chip 7")
    here = project.run("a", sample="chip 1")
    offers = _Offers()
    project.runs.declared_from(offers)
    settled(project, scope="all")
    gui = threading.get_ident()
    seen: list[str] = []

    def guarded(real):
        def read(path):
            if threading.get_ident() == gui:
                seen.append(str(path))
            return real(path)

        return read

    monkeypatch.setattr(runs_module, "read_json", guarded(runs_module.read_json))
    monkeypatch.setattr(runs_module, "is_run", guarded(runs_module.is_run))
    refused, _ = signals(project.runs)
    wanted: list[tuple] = []
    project.runs.parametersWanted.connect(lambda *a: wanted.append(a))
    assert project.runs.useBlocked(str(there)) is True
    assert project.runs.useBlocked(str(here)) is False
    project.runs.useParameters(str(here))
    until(lambda: wanted, what="the values")
    assert wanted[0][2] == "chip 1"
    project.runs.useParameters(str(there))
    until(lambda: refused, what="the refusal")
    assert [item[:2] for item in refused] == [("useParameters", "not-here")]
    assert seen == []


def test_use_values_of_a_run_deleted_meanwhile_is_refused_as_not_found(
    rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = rig()
    here = project.run("a", sample="chip 1")
    settled(project)
    refused, _ = signals(project.runs)
    wanted: list[tuple] = []
    project.runs.parametersWanted.connect(lambda *a: wanted.append(a))
    gate = threading.Event()
    real = runs_module.is_run

    def late(path):
        gate.wait(10)
        return real(path)

    monkeypatch.setattr(runs_module, "is_run", late)
    project.runs.useParameters(str(here))
    (here / "run.json").unlink()
    gate.set()
    until(lambda: refused, what="the refusal")
    assert refused[0][:2] == ("useParameters", "not-found") and wanted == []


def test_the_newest_use_values_request_wins_over_an_older_slower_one(
    rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = rig()
    old = project.run("a", sample="OLD")
    new = project.run("b", sample="NEW")
    settled(project)
    wanted: list[str] = []
    project.runs.parametersWanted.connect(lambda *a: wanted.append(a[2]))
    gate = threading.Event()
    real = runs_module.is_run

    def late(path):
        if path.name == "a":
            gate.wait(10)
        return real(path)

    monkeypatch.setattr(runs_module, "is_run", late)
    project.runs.useParameters(str(old))
    project.runs.useParameters(str(new))
    until(lambda: wanted, what="the newer request")
    gate.set()
    until(lambda: not project.runs.launching(), what="both jobs ended")
    assert wanted == ["NEW"]


def test_use_values_of_a_record_deleted_while_it_is_read_is_refused_as_not_found(
    rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = rig()
    here = project.run("a", sample="chip 1")
    settled(project)
    refused, _ = signals(project.runs)
    wanted: list[tuple] = []
    project.runs.parametersWanted.connect(lambda *a: wanted.append(a))
    gate = threading.Event()
    real = runs_module.read_json

    def late(path):
        gate.wait(10)
        return real(path)

    monkeypatch.setattr(runs_module, "read_json", late)
    project.runs.useParameters(str(here))
    (here / "run.json").unlink()
    gate.set()
    until(lambda: refused, what="the refusal")
    assert refused[0][:2] == ("useParameters", "not-found") and wanted == []
