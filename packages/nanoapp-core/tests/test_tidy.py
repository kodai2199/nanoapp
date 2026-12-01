"""Tidying runs: details, moves, project renames, and the trail they leave (M6.1)."""

from __future__ import annotations

import os
from datetime import datetime, timezone
from pathlib import Path

import pytest

from nanoapp_core import tidy
from nanoapp_core.datafolder import DataFolder, Settings
from nanoapp_core.record import RECORD_FORMAT, RUN_FILE, read_json, write_json
from nanoapp_core.tidy import Refused, edit_run, move_runs, rename_project, trail


def _clock(*stamps: str):
    times = iter(datetime.fromisoformat(s) for s in stamps)
    return lambda: next(times)


def _run(project: Path, folder: str, **fields: object) -> Path:
    record: dict = {
        "format": RECORD_FORMAT,
        "run": folder,
        "name": "S12",
        "sample": "chip 4",
        "notes": "first try",
        "user": {"folder": "Giulio", "name": "Giulio"},
        "project": project.name,
        "experiment": {"plugin": "transfer-curve", "name": "Transfer curve"},
        "parameters": [{"name": "vds", "value": 0.1, "unit": "V"}],
        "in_name": ["vds"],
        "started": "2026-11-28T13:02:13.512+00:00",
        "ended": "2026-11-28T13:03:13.512+00:00",
        "state": "done",
        "points": 2,
    }
    record.update(fields)
    path = project / folder
    path.mkdir(parents=True)
    write_json(path / RUN_FILE, record)
    (path / "points.csv").write_text("vg,id\n0,1\n1,2\n", encoding="utf-8")
    return path


@pytest.fixture
def data(tmp_path: Path) -> DataFolder:
    (tmp_path / "Giulio").mkdir()
    return DataFolder(tmp_path)


@pytest.fixture
def user(data: DataFolder):
    return data.user("Giulio")


def _local_stamp(started: str) -> str:
    return datetime.fromisoformat(started).astimezone().strftime("%Y-%m-%d_%H%M%S")


# --- edit_run ---------------------------------------------------------------------------


def test_a_new_name_renames_the_folder_by_the_m6_rule_and_leaves_a_trail(user):
    project = user.folder / "Graphene FETs"
    run = _run(project, "old folder")
    when = "2026-12-01T15:00:00.000+00:00"
    new = edit_run(
        run, name="S13", sample="chip 4", notes="first try", now=_clock(when)
    )
    stamp = _local_stamp("2026-11-28T13:02:13.512+00:00")
    assert new == project / f"{stamp}_transfer-curve_S13_vds=0.1V"
    assert not run.exists()
    record = read_json(new / RUN_FILE)
    assert record["name"] == "S13"
    assert record["project"] == "Graphene FETs"  # what happened stays
    assert (new / "points.csv").read_text(encoding="utf-8") == "vg,id\n0,1\n1,2\n"
    assert trail(record) == [
        {
            "when": when,
            "what": "details",
            "from": {"name": "S12", "folder": "old folder"},
            "to": {"name": "S13", "folder": new.name},
        }
    ]


def test_notes_alone_write_only_the_record(user):
    run = _run(user.folder / "P", "r")
    new = edit_run(
        run,
        name="S12",
        sample="chip 4",
        notes="better",
        now=_clock("2026-12-01T15:00:00.000+00:00"),
    )
    assert new == run
    entry = trail(read_json(run / RUN_FILE))[0]
    assert entry["from"] == {"notes": "first try"}
    assert entry["to"] == {"notes": "better"}


def test_nothing_changed_writes_nothing(user):
    run = _run(user.folder / "P", "r")
    before = (run / RUN_FILE).read_bytes()
    assert edit_run(run, name=" S12 ", sample="chip 4", notes="first try") == run
    assert (run / RUN_FILE).read_bytes() == before


@pytest.mark.parametrize(
    "name", ["two\nlines", "x" * (tidy.NAME_LIMIT + 1), "tab\there"]
)
def test_a_bad_name_is_refused_and_nothing_changes(user, name):
    run = _run(user.folder / "P", "r")
    before = (run / RUN_FILE).read_bytes()
    with pytest.raises(Refused) as caught:
        edit_run(run, name=name, sample="chip 4", notes="")
    assert caught.value.code == "invalid-name"
    assert (run / RUN_FILE).read_bytes() == before


def test_a_run_going_is_refused(user):
    run = _run(user.folder / "P", "r")
    with pytest.raises(Refused) as caught:
        edit_run(run, name="S13", sample="", notes="", active=[run])
    assert caught.value.code == "in-run"


def test_a_failed_rename_puts_the_record_back(user, monkeypatch):
    run = _run(user.folder / "P", "r")
    before = read_json(run / RUN_FILE)

    def refuse(*_args, **_kwargs):
        raise PermissionError(13, "The folder is open in another program")

    monkeypatch.setattr(tidy.os, "rename", refuse)
    with pytest.raises(Refused) as caught:
        edit_run(run, name="S13", sample="chip 4", notes="first try")
    assert caught.value.code == "os"
    assert "another program" in str(caught.value)
    assert read_json(run / RUN_FILE) == before


def test_a_clash_gets_the_next_free_suffix(user):
    project = user.folder / "P"
    first = edit_run(_run(project, "a"), name="S13", sample="chip 4", notes="first try")
    second = edit_run(
        _run(project, "b"), name="s13", sample="chip 4", notes="first try"
    )
    assert second.name.casefold() == first.name.casefold() + " (2)"


# --- move_runs --------------------------------------------------------------------------


def test_moved_runs_keep_their_names_and_say_where_they_came_from(user):
    source, target = user.folder / "A", user.folder / "B"
    target.mkdir()
    runs = [_run(source, "r1"), _run(source, "r2")]
    when = "2026-12-01T15:00:00.000+00:00"
    moved = move_runs(runs, target, now=_clock(when, when))
    assert moved == [target / "r1", target / "r2"]
    record = read_json(target / "r1" / RUN_FILE)
    assert record["project"] == "A"
    assert trail(record) == [
        {
            "when": when,
            "what": "moved",
            "from": {"project": "A", "folder": "r1"},
            "to": {"project": "B", "folder": "r1"},
        }
    ]


def test_one_run_going_refuses_the_whole_move(user):
    source, target = user.folder / "A", user.folder / "B"
    target.mkdir()
    runs = [_run(source, "r1"), _run(source, "r2")]
    with pytest.raises(Refused) as caught:
        move_runs(runs, target, active=[runs[1]])
    assert caught.value.code == "in-run"
    assert all(run.exists() for run in runs)
    assert trail(read_json(runs[0] / RUN_FILE)) == []


def test_moving_into_its_own_project_is_refused(user):
    run = _run(user.folder / "A", "r1")
    with pytest.raises(Refused) as caught:
        move_runs([run], user.folder / "A")
    assert caught.value.code == "same-project"


def test_a_clash_in_the_target_gets_a_suffix(user):
    _run(user.folder / "B", "r1")
    run = _run(user.folder / "A", "r1")
    assert move_runs([run], user.folder / "B") == [user.folder / "B" / "r1 (2)"]


# --- rename_project ---------------------------------------------------------------------


def test_a_renamed_project_takes_its_runs_and_last_project_follows(data, user):
    project = user.folder / "Graphene"
    _run(project, "r1")
    (project / "bench.toml").write_text("", encoding="utf-8")
    user = data.save_settings(user, Settings(name="Giulio", last_project="Graphene"))
    when = "2026-12-01T15:00:00.000+00:00"
    user, folder = rename_project(
        data, user, "Graphene", "Graphene FETs", now=_clock(when)
    )
    assert folder == user.folder / "Graphene FETs"
    assert not project.exists() and (folder / "bench.toml").exists()
    assert user.settings.last_project == "Graphene FETs"
    assert data.user("Giulio").settings.last_project == "Graphene FETs"
    record = read_json(folder / "r1" / RUN_FILE)
    assert record["project"] == "Graphene"
    assert trail(record)[-1] == {
        "when": when,
        "what": "project-renamed",
        "from": {"project": "Graphene"},
        "to": {"project": "Graphene FETs"},
    }


def test_a_taken_name_is_refused_before_anything_moves(data, user):
    _run(user.folder / "A", "r1")
    (user.folder / "B").mkdir()
    with pytest.raises(Refused) as caught:
        rename_project(data, user, "A", "b")
    assert caught.value.code == "name-taken"
    assert trail(read_json(user.folder / "A" / "r1" / RUN_FILE)) == []


def test_the_open_project_cannot_be_renamed(data, user):
    (user.folder / "A").mkdir()
    with pytest.raises(Refused) as caught:
        rename_project(data, user, "A", "C", open_project=user.folder / "A")
    assert caught.value.code == "project-open"


def test_a_failed_project_rename_puts_every_record_back(data, user, monkeypatch):
    runs = [_run(user.folder / "A", "r1"), _run(user.folder / "A", "r2")]
    before = [read_json(run / RUN_FILE) for run in runs]
    monkeypatch.setattr(
        tidy.os, "rename", lambda *_: (_ for _ in ()).throw(OSError(16, "busy"))
    )
    with pytest.raises(Refused) as caught:
        rename_project(data, user, "A", "C")
    assert caught.value.code == "os"
    assert [read_json(run / RUN_FILE) for run in runs] == before


# --- the trail and the search -----------------------------------------------------------


def test_the_trail_keeps_every_change_in_order(data, user):
    (user.folder / "B").mkdir()
    run = _run(user.folder / "A", "r1")
    run = edit_run(run, name="S12", sample="chip 5", notes="first try")
    (run,) = move_runs([run], user.folder / "B")
    user, folder = rename_project(data, user, "B", "C")
    whats = [entry["what"] for entry in trail(read_json(folder / run.name / RUN_FILE))]
    assert whats == ["details", "moved", "project-renamed"]


def test_a_record_without_a_trail_reads_as_empty():
    assert trail({}) == [] and trail({"changes": "nonsense"}) == []
    assert trail({"changes": [1, {"what": "moved"}]}) == [{"what": "moved"}]


def test_user_runs_lists_every_project_newest_first(data, user):
    _run(user.folder / "A", "old", started="2026-11-01T10:00:00+00:00")
    _run(user.folder / "B", "new", started="2026-11-20T10:00:00+00:00")
    found = tidy.user_runs(data, user)
    assert [(project, summary.folder.name) for project, summary in found] == [
        ("B", "new"),
        ("A", "old"),
    ]


def test_tidy_never_reads_the_clock_of_the_records_it_writes_twice(user):
    """`now` is called once per run changed: one trail entry each."""
    calls = []

    def now():
        calls.append(1)
        return datetime(2026, 12, 1, tzinfo=timezone.utc)

    run = _run(user.folder / "A", "r1")
    edit_run(run, name="S12", sample="chip 9", notes="first try", now=now)
    assert len(calls) == 1
    assert os.path.isdir(run)


# --- more of edit_run -------------------------------------------------------------------


def test_a_sample_alone_writes_only_the_record(user):
    run = _run(user.folder / "P", "r")
    new = edit_run(run, name="S12", sample=" chip 5 ", notes="first try")
    assert new == run
    record = read_json(run / RUN_FILE)
    assert record["sample"] == "chip 5"
    entry = trail(record)[0]
    assert entry["from"] == {"sample": "chip 4"} and entry["to"] == {"sample": "chip 5"}
    assert [p.name for p in run.parent.iterdir()] == ["r"]


def test_a_run_left_running_is_completed_first(user):
    columns = [{"name": "vg", "unit": "V"}, {"name": "id", "unit": "A"}]
    run = _run(user.folder / "P", "r", state="running", ended=None, columns=columns)
    edit_run(run, name="S12", sample="chip 4", notes="after a crash")
    record = read_json(run / RUN_FILE)
    assert record["state"] == "interrupted"
    assert record["ended"]
    assert record["notes"] == "after a crash"


def test_a_run_left_running_and_active_is_refused_untouched(user):
    run = _run(user.folder / "P", "r", state="running", ended=None)
    before = (run / RUN_FILE).read_bytes()
    with pytest.raises(Refused) as caught:
        edit_run(run, name="S12", sample="chip 4", notes="x", active=[run])
    assert caught.value.code == "in-run"
    assert (run / RUN_FILE).read_bytes() == before


def test_a_folder_without_a_record_is_not_a_run(user):
    folder = user.folder / "P" / "plain"
    folder.mkdir(parents=True)
    with pytest.raises(Refused) as caught:
        edit_run(folder, name="a", sample="", notes="")
    assert caught.value.code == "not-a-run"
    with pytest.raises(Refused) as caught:
        edit_run(user.folder / "P" / "missing", name="a", sample="", notes="")
    assert caught.value.code == "not-a-run"


@pytest.mark.parametrize("content", ["{not json", "[1, 2]"])
def test_an_unreadable_record_is_refused(user, content):
    run = _run(user.folder / "P", "r")
    (run / RUN_FILE).write_text(content, encoding="utf-8")
    with pytest.raises(Refused) as caught:
        edit_run(run, name="a", sample="", notes="")
    assert caught.value.code == "unreadable"
    assert (run / RUN_FILE).read_text(encoding="utf-8") == content


def test_a_new_name_keeps_an_older_trail(user):
    run = _run(
        user.folder / "P", "r", changes=[{"what": "moved", "from": {}, "to": {}}]
    )
    new = edit_run(run, name="S13", sample="chip 4", notes="first try")
    assert [e["what"] for e in trail(read_json(new / RUN_FILE))] == ["moved", "details"]


def test_a_trail_that_is_not_a_list_starts_a_new_one(user):
    run = _run(user.folder / "P", "r", changes="nonsense")
    edit_run(run, name="S12", sample="chip 4", notes="other")
    assert [e["what"] for e in trail(read_json(run / RUN_FILE))] == ["details"]


def test_the_when_has_milliseconds(user):
    run = _run(user.folder / "P", "r")
    edit_run(
        run,
        name="S12",
        sample="chip 4",
        notes="other",
        now=_clock("2026-12-01T15:00:00.123456+00:00"),
    )
    assert (
        trail(read_json(run / RUN_FILE))[0]["when"] == "2026-12-01T15:00:00.123+00:00"
    )


# --- more of move_runs ------------------------------------------------------------------


def test_moving_into_a_folder_of_another_user_is_refused(data, user):
    run = _run(user.folder / "A", "r1")
    (data.path / "Other" / "B").mkdir(parents=True)
    with pytest.raises(Refused) as caught:
        move_runs([run], data.path / "Other" / "B")
    assert caught.value.code == "not-a-project"
    assert run.exists() and trail(read_json(run / RUN_FILE)) == []


def test_moving_into_a_missing_folder_is_refused(user):
    run = _run(user.folder / "A", "r1")
    with pytest.raises(Refused) as caught:
        move_runs([run], user.folder / "Nowhere")
    assert caught.value.code == "not-a-project"
    assert run.exists()


def test_moving_into_a_run_is_refused(user):
    run = _run(user.folder / "A", "r1")
    other = _run(user.folder / "B", "r2")
    with pytest.raises(Refused) as caught:
        move_runs([run], other)
    assert caught.value.code == "not-a-project"


def test_moving_what_is_not_a_run_or_unreadable_refuses_the_whole_move(user):
    target = user.folder / "B"
    target.mkdir()
    good = _run(user.folder / "A", "r1")
    plain = user.folder / "A" / "plain"
    plain.mkdir()
    with pytest.raises(Refused) as caught:
        move_runs([good, plain], target)
    assert caught.value.code == "not-a-run"
    bad = _run(user.folder / "A", "r3")
    (bad / RUN_FILE).write_text("{", encoding="utf-8")
    with pytest.raises(Refused) as caught:
        move_runs([good, bad], target)
    assert caught.value.code == "unreadable"
    assert good.exists() and trail(read_json(good / RUN_FILE)) == []


def test_a_second_run_that_cannot_move_leaves_the_first_moved_whole(user, monkeypatch):
    source, target = user.folder / "A", user.folder / "B"
    target.mkdir()
    first, second = _run(source, "r1"), _run(source, "r2")
    before = read_json(second / RUN_FILE)
    real = os.rename
    calls = []

    def rename(old, new):
        calls.append(old)
        if len(calls) == 2:
            raise OSError(13, "Permission denied")
        real(old, new)

    monkeypatch.setattr(tidy.os, "rename", rename)
    with pytest.raises(Refused) as caught:
        move_runs([first, second], target)
    assert caught.value.code == "os"
    assert caught.value.path == second
    assert "1 of 2" in str(caught.value) and "Permission denied" in str(caught.value)
    assert not first.exists()
    assert (target / "r1" / "points.csv").exists()
    assert [e["what"] for e in trail(read_json(target / "r1" / RUN_FILE))] == ["moved"]
    assert read_json(second / RUN_FILE) == before
    assert (second / "points.csv").exists()


# --- more of rename_project -------------------------------------------------------------


def test_a_project_with_a_run_going_cannot_be_renamed(data, user):
    run = _run(user.folder / "A", "r1")
    with pytest.raises(Refused) as caught:
        rename_project(data, user, "A", "C", active=[run])
    assert caught.value.code == "in-run"
    assert run.exists() and trail(read_json(run / RUN_FILE)) == []


def test_a_project_that_is_not_there_is_refused(data, user):
    with pytest.raises(Refused) as caught:
        rename_project(data, user, "Nowhere", "C")
    assert caught.value.code == "not-a-project"


@pytest.mark.parametrize(
    "name",
    ["", "  ", "a/b", "a\\b", ".", "..", "two\nlines", "x" * (tidy.NAME_LIMIT + 1)],
)
def test_a_bad_project_name_is_refused(data, user, name):
    run = _run(user.folder / "A", "r1")
    with pytest.raises(Refused) as caught:
        rename_project(data, user, "A", name)
    assert caught.value.code == "invalid-name"
    assert trail(read_json(run / RUN_FILE)) == []


def test_a_change_of_case_alone_is_allowed(data, user):
    run = _run(user.folder / "graphene", "r1")
    user, folder = rename_project(data, user, "graphene", "Graphene")
    assert folder == user.folder / "Graphene"
    assert data.projects(user) == ["Graphene"]
    assert (folder / "r1" / "points.csv").exists() and not run.exists()
    assert [e["what"] for e in trail(read_json(folder / "r1" / RUN_FILE))] == [
        "project-renamed"
    ]


def test_a_change_of_case_goes_through_a_temporary_name(data, user, monkeypatch):
    _run(user.folder / "graphene", "r1")
    real = os.rename
    seen = []

    def rename(old, new):
        seen.append((Path(old).name, Path(new).name))
        real(old, new)

    monkeypatch.setattr(tidy.os, "rename", rename)
    rename_project(data, user, "graphene", "Graphene")
    assert len(seen) == 2 and seen[0][0] == "graphene" and seen[1][1] == "Graphene"
    assert seen[0][1] == seen[1][0] != "Graphene"


def test_the_same_name_changes_nothing(data, user):
    run = _run(user.folder / "A", "r1")
    before = (run / RUN_FILE).read_bytes()
    same, folder = rename_project(data, user, "A", " A ")
    assert folder == user.folder / "A" and same == user
    assert (run / RUN_FILE).read_bytes() == before


def test_last_project_naming_another_project_is_left_alone(data, user):
    _run(user.folder / "A", "r1")
    (user.folder / "B").mkdir()
    user = data.save_settings(user, Settings(name="Giulio", last_project="B"))
    user, _folder = rename_project(data, user, "A", "C")
    assert user.settings.last_project == "B"
    assert data.user("Giulio").settings.last_project == "B"


# --- more of user_runs ------------------------------------------------------------------


def test_user_runs_skips_an_unreadable_record(data, user):
    _run(user.folder / "A", "good", started="2026-11-01T10:00:00+00:00")
    bad = _run(user.folder / "A", "bad")
    (bad / RUN_FILE).write_text("{", encoding="utf-8")
    found = tidy.user_runs(data, user)
    assert [summary.folder.name for _project, summary in found] == ["good"]
