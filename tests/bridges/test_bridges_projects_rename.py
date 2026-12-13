"""The projects bridge: renaming a project (M6.1 spec, F3, F5, F10)."""

from __future__ import annotations

from pathlib import Path

import pytest
from nanoapp_core.datafolder import DataFolder
from nanoapp_core.record import RUN_FILE
from nanoapp_core.store import read_json
from nanoapp_core import tidy
from nanoapp_core.tidy import trail

from nanoapp.bridges.context import AnyFolder
from tests.bridges_support import Set, collect, make_project, make_run

pytest_plugins = ("tests.bridges_support",)


@pytest.fixture
def chosen(bridges: Set) -> Path:
    """A chosen user, ``elodie``; the path of the user's folder."""
    folder = bridges.users.create("elodie")
    assert bridges.shell.chooseUser(folder)
    return bridges.context.data_folder.path / folder


def names(bridges: Set) -> list[str]:
    return sorted(row["path"] for row in bridges.projects.projects)


def test_a_renamed_project_moves_with_its_runs(bridges: Set, chosen: Path) -> None:
    make_project(bridges, "Graphene")
    make_run(chosen / "Graphene" / "r1")
    failures = collect(bridges.projects)
    renamed: list[tuple[str, str]] = []
    done: list[tuple[str, str]] = []
    bridges.projects.renamed.connect(lambda old, new: renamed.append((old, new)))
    bridges.projects.done.connect(lambda action, detail: done.append((action, detail)))
    assert bridges.projects.rename("Graphene", "  Graphene FETs ") == "Graphene FETs"
    assert not failures
    assert renamed == [("Graphene", "Graphene FETs")]
    assert done == [("rename", "Graphene\tGraphene FETs")]
    assert not (chosen / "Graphene").exists()
    assert (chosen / "Graphene FETs" / "r1" / RUN_FILE).is_file()
    assert names(bridges) == ["Graphene FETs"]
    record = read_json(chosen / "Graphene FETs" / "r1" / RUN_FILE)
    assert trail(record)[-1]["what"] == "project-renamed"
    assert trail(record)[-1]["from"] == {"project": "Graphene"}


def test_the_last_project_and_the_shell_follow_a_rename(
    bridges: Set, chosen: Path
) -> None:
    make_project(bridges, "A")
    assert bridges.shell.chooseProject("A")
    bridges.shell.leaveProject()
    assert bridges.shell.lastProject == "A"
    seen: list[str] = []
    bridges.shell.lastProjectChanged.connect(lambda: seen.append("last"))
    assert bridges.projects.rename("A", "B") == "B"
    assert bridges.shell.lastProject == "B"
    assert seen == ["last"]
    assert bridges.shell.current_user().settings.last_project == "B"
    assert (
        DataFolder(bridges.context.data_folder.path)
        .user(chosen.name)
        .settings.last_project
        == "B"
    )
    (row,) = bridges.projects.projects
    assert row["path"] == "B" and row["last"] is True


def test_the_same_name_changes_nothing(bridges: Set, chosen: Path) -> None:
    make_project(bridges, "A")
    failures = collect(bridges.projects)
    seen: list[str] = []
    bridges.projects.renamed.connect(lambda *_: seen.append("renamed"))
    bridges.projects.done.connect(lambda *_: seen.append("done"))
    assert bridges.projects.rename("A", "A") == "A"
    assert bridges.projects.rename("A", " A ") == "A"
    assert not failures and not seen


def test_a_change_of_case_alone_is_allowed(bridges: Set, chosen: Path) -> None:
    make_project(bridges, "graphene")
    assert bridges.projects.rename("graphene", "Graphene") == "Graphene"
    assert [p.name for p in chosen.iterdir() if p.is_dir()] == ["Graphene"]


@pytest.mark.parametrize(
    ("new", "code"),
    [
        ("", "empty-name"),
        ("   ", "empty-name"),
        ("a/b", "separator"),
        ("a\\b", "separator"),
        ("...", "invalid-value"),
        ("b", "exists"),  # ignoring case
        ("B", "exists"),
    ],
)
def test_a_refused_name_changes_nothing(
    bridges: Set, chosen: Path, new: str, code: str
) -> None:
    make_project(bridges, "A")
    make_project(bridges, "b")
    failures = collect(bridges.projects)
    seen: list[str] = []
    bridges.projects.renamed.connect(lambda *_: seen.append("renamed"))
    bridges.projects.done.connect(lambda *_: seen.append("done"))
    assert bridges.projects.rename("A", new) == ""
    assert [c for c, _ in failures] == [code]
    assert not seen
    assert names(bridges) == ["A", "b"]


def test_an_unknown_project_is_not_found(bridges: Set, chosen: Path) -> None:
    failures = collect(bridges.projects)
    assert bridges.projects.rename("nope", "x") == ""
    assert failures == [("not-found", {"what": "folder", "name": "nope"})]


def test_without_a_user_nothing_is_found(bridges: Set) -> None:
    failures = collect(bridges.projects)
    assert bridges.projects.rename("A", "B") == ""
    assert [c for c, _ in failures] == ["not-found"]


def test_the_open_project_is_not_renamed(bridges: Set, chosen: Path) -> None:
    make_project(bridges, "A")
    assert bridges.shell.chooseProject("A")
    failures = collect(bridges.projects)
    assert bridges.projects.rename("A", "B") == ""
    assert [c for c, _ in failures] == ["project-open"]
    assert (chosen / "A").is_dir() and not (chosen / "B").exists()
    assert bridges.shell.project == "A"


def test_another_project_than_the_open_one_is_renamed(
    bridges: Set, chosen: Path
) -> None:
    make_project(bridges, "A")
    make_project(bridges, "B")
    assert bridges.shell.chooseProject("A")
    assert bridges.projects.rename("B", "C") == "C"
    assert bridges.shell.project == "A"


def test_a_project_with_a_going_run_is_not_renamed(bridges: Set, chosen: Path) -> None:
    make_project(bridges, "A")
    bridges.context.active_runs = lambda: [chosen / "A" / "r1"]
    failures = collect(bridges.projects)
    assert bridges.projects.rename("A", "B") == ""
    assert [c for c, _ in failures] == ["project-in-run"]
    assert (chosen / "A").is_dir()


def test_a_run_of_another_project_does_not_stop_a_rename(
    bridges: Set, chosen: Path
) -> None:
    make_project(bridges, "A")
    make_project(bridges, "Z")
    bridges.context.active_runs = lambda: [chosen / "Z" / "r1"]
    assert bridges.projects.rename("A", "B") == "B"


def test_a_run_not_yet_placed_stops_every_rename(bridges: Set, chosen: Path) -> None:
    make_project(bridges, "A")
    bridges.context.active_runs = AnyFolder
    failures = collect(bridges.projects)
    assert bridges.projects.rename("A", "B") == ""
    assert [c for c, _ in failures] == ["project-in-run"]


def test_a_refusal_of_the_system_is_os_error(
    bridges: Set, chosen: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from nanoapp_core import tidy

    make_project(bridges, "A")
    make_run(chosen / "A" / "r1")

    def busy(*_: object) -> None:
        raise OSError(16, "busy")

    monkeypatch.setattr(tidy.os, "rename", busy)
    failures = collect(bridges.projects)
    assert bridges.projects.rename("A", "B") == ""
    assert [c for c, _ in failures] == ["os-error"]
    assert "busy" in failures[0][1]["reason"]
    assert (chosen / "A" / "r1" / RUN_FILE).is_file()
    assert trail(read_json(chosen / "A" / "r1" / RUN_FILE)) == []


def test_a_rename_tells_the_runs_and_the_finder(
    bridges: Set, chosen: Path, qapp: object
) -> None:
    from PySide6.QtCore import QObject, Signal

    from nanoapp.bridges import _follow_tidying

    make_project(bridges, "A")
    told: list[tuple[str, str]] = []
    refreshed: list[str] = []

    class FakeRuns(QObject):
        done = Signal(str, str)

        def project_renamed(self, old: str, new: str) -> None:
            told.append((old, new))

        def listen(self, signal: object, slot: object) -> None:
            signal.connect(slot)  # type: ignore[attr-defined]

    class FakeFinder:
        def refresh(self) -> None:
            refreshed.append("finder")

    runs = FakeRuns()
    _follow_tidying(bridges.projects, runs, FakeFinder(), bridges.language)  # type: ignore[arg-type]
    assert bridges.projects.rename("A", "B") == "B"
    assert told == [("A", "B")]
    assert refreshed == ["finder"]
    # a run moved or trashed: the run counts of the projects change; other actions leave them
    (chosen / "B" / "r1").mkdir()
    make_run(chosen / "B" / "r1")
    runs.done.emit("setNotes", "x")
    assert refreshed == ["finder"] * 2
    assert bridges.projects.projects[0]["runs"] == 0
    runs.done.emit("move", "x")
    assert refreshed == ["finder"] * 3
    assert bridges.projects.projects[0]["runs"] == 1


def test_a_case_only_rename_is_done_even_where_paths_compare_blind_to_case(
    bridges: Set, chosen: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """On Windows ``Path("graphene") == Path("Graphene")``: the bridge compares names."""

    class Blind(type(Path())):  # type: ignore[misc]
        def __eq__(self, other: object) -> bool:
            return str(self).casefold() == str(other).casefold()

        def __hash__(self) -> int:
            return hash(str(self).casefold())

    real = tidy.rename_project

    def blind(*args, **kwargs):
        user, target = real(*args, **kwargs)
        return user, Blind(target)

    monkeypatch.setattr(tidy, "rename_project", blind)
    make_project(bridges, "graphene")
    renamed: list[tuple[str, str]] = []
    done: list[tuple[str, str]] = []
    bridges.projects.renamed.connect(lambda old, new: renamed.append((old, new)))
    bridges.projects.done.connect(lambda action, detail: done.append((action, detail)))
    assert bridges.projects.rename("graphene", "Graphene") == "Graphene"
    assert renamed == [("graphene", "Graphene")]
    assert done == [("rename", "graphene\tGraphene")]
    assert names(bridges) == ["Graphene"]


def test_the_previous_project_follows_a_rename(bridges: Set, chosen: Path) -> None:
    make_project(bridges, "A")
    make_project(bridges, "C")
    assert bridges.shell.chooseProject("A")
    bridges.shell.leaveProject()
    assert bridges.shell.chooseProject("C")  # "A" is now the previous project
    assert bridges.shell.previous_project == "A"
    bridges.shell.leaveProject()
    assert bridges.projects.rename("A", "B") == "B"
    assert bridges.shell.previous_project == "B"
    assert bridges.projects.rename("C", "D") == "D"
    assert bridges.shell.previous_project == "B"
