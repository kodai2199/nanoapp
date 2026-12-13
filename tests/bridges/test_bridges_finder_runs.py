"""The finder bridge: the runs of the chosen user (M6.1 spec, F8)."""

from __future__ import annotations

from pathlib import Path

import pytest
from nanoapp_core import tidy
from nanoapp_core.record import RUN_FILE
from nanoapp_core.store import Store, read_json

from nanoapp.bridges import finder as finder_module
from tests.bridges_support import Set, collect, make_project, make_run
from tests.bridges_support import act, make_user

pytest_plugins = ("tests.bridges_support",)

# (project, run folder, name, sample, experiment, started)
RUNS = [
    (
        "Graphene",
        "r1",
        "First sweep",
        "G-12",
        "Transfer curve",
        "2026-05-21T10:00:00+00:00",
    ),
    ("Graphene", "r2", "", "G-13", "Transfer curve", "2026-05-22T10:00:00+00:00"),
    ("Graphene", "r3", "Sweep again", "", "", "2026-05-23T10:00:00+00:00"),
    ("Graphene", "r4", "Sweep 4", "", "", "2026-05-24T10:00:00+00:00"),
    ("Graphene", "r5", "Sweep 5", "", "", "2026-05-25T10:00:00+00:00"),
    ("Graphene", "r6", "Sweep 6", "", "", "2026-05-26T10:00:00+00:00"),
    ("Graphene", "r7", "Sweep 7", "", "", "2026-05-27T10:00:00+00:00"),
    ("Tubes", "t1", "Tube run", "CNT", "", "2026-04-01T10:00:00+00:00"),
]


def put_run(
    user: Path,
    project: str,
    folder: str,
    name: str,
    sample: str,
    experiment: str,
    started: str,
) -> Path:
    run = make_run(user / project / folder, started)
    record = read_json(run / RUN_FILE)
    record.update(name=name, sample=sample)
    if experiment:
        record["made_by"] = {"kind": "experiment", "plugin": "p", "name": experiment}
    Store(run / RUN_FILE, None).write(record)
    return run


@pytest.fixture
def found(bridges: Set) -> Set:
    folder = make_user(bridges, "Anna")
    other = make_user(bridges, "Zoe")
    assert bridges.shell.chooseUser(folder)
    root = bridges.context.data_folder.path
    for row in RUNS:
        put_run(root / folder, *row)
    put_run(
        root / other, "Graphene", "z1", "Zoe sweep", "", "", "2026-06-01T10:00:00+00:00"
    )
    bridges.finder.refresh()
    return bridges


def runs_of(bridges: Set, text: str) -> list[dict]:
    return [r for r in bridges.finder.find(text) if r["kind"] == "run"]


def test_a_run_is_found_by_name_sample_experiment_and_project(found: Set) -> None:
    for text in ("first", "g-12", "transfer"):
        assert "First sweep · Transfer curve · G-12" in [
            r["title"] for r in runs_of(found, text)
        ], text


def test_a_run_has_a_title_a_subtitle_and_its_folder(found: Set) -> None:
    (run,) = runs_of(found, "tube")
    root = found.context.data_folder.path / "Anna"
    assert run == {
        "kind": "run",
        "title": "Tube run · CNT",
        "subtitle": "Tubes, 1 Apr",
        "user": "Anna",
        "project": "Tubes",
        "command": "",
        "folder": str(root / "Tubes" / "t1"),
    }


def test_the_title_skips_empty_parts(found: Set) -> None:
    titles = {r["title"] for r in runs_of(found, "g-13")}
    assert titles == {"Transfer curve · G-13"}


def test_the_experiment_is_shown_in_the_language_of_the_app(found: Set) -> None:
    folder = found.context.data_folder.path / "Anna" / "Tubes" / "t1"
    record = read_json(folder / RUN_FILE)
    record["made_by"] = {
        "kind": "experiment",
        "plugin": "p",
        "name": {"en": "Tube sweep", "it": "Scansione"},
    }
    Store(folder / RUN_FILE, None).write(record)
    found.finder.refresh()
    assert [r["title"] for r in runs_of(found, "tube")] == [
        "Tube run · Tube sweep · CNT"
    ]
    found.context.language = "it"
    found.finder.refresh()
    assert [r["title"] for r in runs_of(found, "tube")] == [
        "Tube run · Scansione · CNT"
    ]


def test_other_results_have_an_empty_folder(found: Set) -> None:
    results = found.finder.find("graphene")
    assert {r["kind"] for r in results} == {"project", "run"}
    assert all(r["folder"] == "" for r in results if r["kind"] != "run")


def test_only_the_chosen_users_runs_are_found(found: Set) -> None:
    assert runs_of(found, "zoe") == []
    assert found.shell.chooseUser("Zoe")
    assert [r["title"] for r in runs_of(found, "zoe")] == ["Zoe sweep"]
    assert runs_of(found, "tube") == []
    found.shell.leaveUser()
    assert runs_of(found, "sweep") == []


def test_runs_come_after_everything_else_and_at_most_five(found: Set) -> None:
    results = found.finder.find("sweep")
    kinds = [r["kind"] for r in results]
    assert kinds == ["run"] * 5
    assert [r["title"] for r in results] == [
        "Sweep 7",
        "Sweep 6",
        "Sweep 5",
        "Sweep 4",
        "Sweep again",
    ]  # newest first
    # a project and a user that match come before the runs
    make_project(found, "Sweeping")
    make_user(found, "Sweeper")
    kinds = [r["kind"] for r in found.finder.find("sweep")]
    assert kinds == ["project", "user", "run", "run", "run", "run", "run"]


def test_the_results_stay_within_the_limit(found: Set, trashed: list[Path]) -> None:
    for number in range(9):
        make_project(found, f"Sweep project {number}")
    kinds = [r["kind"] for r in found.finder.find("sweep")]
    assert len(kinds) == finder_module.LIMIT
    assert kinds == ["project"] * 5 + ["run"] * 3  # three slots are kept for runs
    for number in range(5):
        act(found.projects, "remove", path=f"Sweep project {number}", expectedRuns=0)
    kinds = [r["kind"] for r in found.finder.find("sweep")]
    assert kinds == ["project"] * 4 + ["run"] * 4


def test_the_empty_query_has_no_runs(found: Set) -> None:
    assert all(r["kind"] != "run" for r in found.finder.find(""))


def test_go_to_a_run_is_false_and_changes_nothing(found: Set) -> None:
    failures = collect(found.finder)
    (run,) = runs_of(found, "tube")
    assert found.finder.go(run) is False
    assert not failures
    assert found.shell.user == "Anna" and found.shell.project == ""


def test_the_disk_is_not_read_on_a_key_press(
    found: Set, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[str] = []
    real = tidy.user_runs

    def counted(data, user):
        calls.append(user.folder.name)
        return real(data, user)

    monkeypatch.setattr(tidy, "user_runs", counted)
    for text in ("t", "tu", "tub", "tube", "g", "gr"):
        found.finder.find(text)
    assert calls == ["Anna"]
    found.finder.refresh()
    found.finder.find("tube")
    assert calls == ["Anna"] * 2


def test_a_run_not_known_before_a_refresh_is_found_after_it(found: Set) -> None:
    root = found.context.data_folder.path / "Anna"
    assert runs_of(found, "tube")  # the index is built
    put_run(root, "Tubes", "t2", "Late run", "", "", "2026-06-02T10:00:00+00:00")
    assert runs_of(found, "late") == []
    found.finder.refresh()
    assert [r["title"] for r in runs_of(found, "late")] == ["Late run"]


def test_a_run_is_found_by_its_project(found: Set) -> None:
    assert [r["title"] for r in runs_of(found, "tubes")] == ["Tube run · CNT"]
    assert [r["title"] for r in runs_of(found, "ubes")] == [
        "Tube run · CNT"
    ]  # substring


def test_the_date_of_a_run_is_in_the_language_of_the_app(found: Set) -> None:
    assert [r["subtitle"] for r in runs_of(found, "first")] == ["Graphene, 21 May"]
    found.context.language = "it"
    found.finder.refresh()
    assert [r["subtitle"] for r in runs_of(found, "first")] == ["Graphene, 21 mag"]
    found.context.language = "de"
    found.finder.refresh()
    assert [r["subtitle"] for r in runs_of(found, "first")] == ["Graphene, 21 Mai"]
    found.context.language = "xx"
    found.finder.refresh()
    assert [r["subtitle"] for r in runs_of(found, "first")] == ["Graphene, 21 May"]


def test_unreadable_runs_drop_only_the_runs(
    found: Set, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def broken(data, user):
        raise OSError("disk gone")

    monkeypatch.setattr(tidy, "user_runs", broken)
    found.finder.refresh()
    failures = collect(found.finder)
    with caplog.at_level("WARNING"):
        results = found.finder.find("graphene")
    assert {r["kind"] for r in results} == {"project"}  # Anna's and Zoe's
    assert any(r.levelname == "WARNING" for r in caplog.records)
    assert not failures
    assert [r["kind"] for r in found.finder.find("zoe")] == ["user"]
