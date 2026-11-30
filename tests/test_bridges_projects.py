"""The projects bridge: the projects of the chosen user (M4 spec, F5, F6)."""

from pathlib import Path

import pytest
from nanoapp.bridges import settings as settings_module
from nanoapp_core.datafolder import DataFolder

from tests.bridges_support import Set, collect, make_project, make_run

pytest_plugins = ("tests.bridges_support",)


@pytest.fixture
def chosen(bridges: Set) -> Path:
    """A chosen user, ``elodie``; the path is the user's folder."""
    folder = bridges.users.create("elodie")
    assert bridges.shell.chooseUser(folder)
    return bridges.context.data_folder.path / folder


def names(bridges: Set) -> list[str]:
    return [g["path"] for g in bridges.projects.projects]


def test_no_user_no_projects(bridges: Set) -> None:
    assert bridges.projects.projects == []


def test_a_created_project_is_found_by_the_core(bridges: Set, chosen: Path) -> None:
    failures = collect(bridges.projects)
    assert bridges.projects.createIn("", "Samples 1") == "Samples 1"
    assert not failures
    user = DataFolder(bridges.context.data_folder.path).user(chosen.name)
    assert DataFolder(bridges.context.data_folder.path).projects(user) == ["Samples 1"]
    (row,) = bridges.projects.projects
    assert row == {
        "path": "Samples 1",
        "name": "Samples 1",
        "parent": "",
        "depth": 0,
        "runs": 0,
        "lastRun": "",
        "last": False,
        "children": 0,
    }


def test_a_project_inside_a_project_is_refused(bridges: Set, chosen: Path) -> None:
    failures = collect(bridges.projects)
    assert bridges.projects.createIn("", "a") == "a"
    assert bridges.projects.createIn("a", "b") == ""
    assert failures == [("invalid", "b")]
    assert not (chosen / "a" / "b").exists()
    assert names(bridges) == ["a"]
    (row,) = bridges.projects.projects
    assert row["name"] == "a" and row["parent"] == "" and row["depth"] == 0


def test_projects_made_by_hand_or_by_the_core_appear_after_refresh(
    bridges: Set, chosen: Path
) -> None:
    (chosen / "by hand" / "deep").mkdir(parents=True)
    ws = DataFolder(bridges.context.data_folder.path)
    ws.project_folder(ws.user(chosen.name), "by core")
    assert bridges.projects.projects == []
    bridges.projects.refresh()
    assert sorted(names(bridges)) == ["by core", "by hand"]  # "deep" is not a project


def test_the_projects_follow_the_chosen_user(bridges: Set, chosen: Path) -> None:
    make_project(bridges, "mine")
    other = bridges.users.create("other")
    (bridges.context.data_folder.path / other / "theirs").mkdir()
    assert bridges.shell.chooseUser(other)
    assert names(bridges) == ["theirs"]
    bridges.shell.leaveUser()
    assert bridges.projects.projects == []
    bridges.shell.chooseUser(chosen.name)
    assert names(bridges) == ["mine"]


@pytest.mark.parametrize("path", ["Élodie's", "CON", "trailing.. "])
def test_awkward_names_become_valid_folders(
    bridges: Set, chosen: Path, path: str
) -> None:
    failures = collect(bridges.projects)
    made = bridges.projects.createIn("", path)
    assert made and not failures
    assert (chosen / made).is_dir()
    assert not any(part.endswith((".", " ")) for part in made.split("/"))


@pytest.mark.parametrize("path", ["", "   "])
def test_a_blank_path_is_refused(bridges: Set, chosen: Path, path: str) -> None:
    failures = collect(bridges.projects)
    assert bridges.projects.createIn("", path) == ""
    assert failures == [("empty-name", "")]


@pytest.mark.parametrize(
    "name", ["a//b", "/a", "a/", "../x", "a/../b", "./a", "C:\\x", "a\\b"]
)
def test_a_name_with_a_separator_is_refused_not_renamed(
    bridges: Set, chosen: Path, name: str
) -> None:
    failures = collect(bridges.projects)
    assert bridges.projects.createIn("", name) == ""
    assert failures == [("separator", name)]
    assert sorted(p.name for p in chosen.iterdir()) == ["settings.json"]


def test_a_part_that_is_a_run_is_invalid(bridges: Set, chosen: Path) -> None:
    make_run(chosen / "r1")
    failures = collect(bridges.projects)
    assert bridges.projects.createIn("", "r1") == ""
    assert bridges.projects.createIn("r1", "inside") == ""
    assert [code for code, _ in failures] == ["invalid", "not-found"]
    assert not (chosen / "r1" / "inside").exists()


@pytest.mark.parametrize("again", ["Samples", "SAMPLES", " samples "])
def test_the_same_name_in_another_case_exists(
    bridges: Set, chosen: Path, again: str
) -> None:
    assert bridges.projects.createIn("", "Samples")
    failures = collect(bridges.projects)
    assert bridges.projects.createIn("", again) == ""
    assert [code for code, _ in failures] == ["exists"]
    assert sorted(p.name for p in chosen.iterdir()) == ["Samples", "settings.json"]


def test_an_existing_project_cannot_be_made_again(bridges: Set, chosen: Path) -> None:
    make_project(bridges, "Top")
    failures = collect(bridges.projects)
    assert bridges.projects.createIn("", "TOP") == ""
    assert bridges.projects.createIn("Top", "other") == ""
    assert [code for code, _ in failures] == ["exists", "invalid"]
    assert sorted(p.name for p in chosen.iterdir()) == ["Top", "settings.json"]


def test_a_project_without_a_user_is_refused(bridges: Set) -> None:
    failures = collect(bridges.projects)
    assert bridges.projects.createIn("", "a") == ""
    assert [code for code, _ in failures] == ["not-found"]
    assert not bridges.context.data_folder.path.exists()


def test_order_is_most_recent_run_first_then_empty_projects_by_path(
    bridges: Set, chosen: Path
) -> None:
    for path in ("zeta", "Beta", "alpha", "old", "new"):
        make_project(bridges, path)
    make_run(chosen / "old" / "r1", "2026-01-01T10:00:00+00:00")
    make_run(chosen / "new" / "r2", "2026-06-01T10:00:00+00:00")
    bridges.projects.refresh()
    assert names(bridges) == ["new", "old", "alpha", "Beta", "zeta"]


def test_runs_count_in_the_project(bridges: Set, chosen: Path) -> None:
    make_project(bridges, "a")
    make_run(chosen / "a" / "r1", "2026-02-01T10:00:00+00:00")
    make_run(chosen / "a" / "r2", "2026-03-01T10:00:00+00:00")
    make_run(chosen / "a" / "r3", "2026-02-15T10:00:00+00:00")
    bridges.projects.refresh()
    by_path = {g["path"]: g for g in bridges.projects.projects}
    assert (by_path["a"]["runs"], by_path["a"]["lastRun"]) == (
        3,
        "2026-03-01T10:00:00+00:00",
    )
    assert bridges.projects.runCount("a") == 3


def test_run_count_of_an_unknown_project(bridges: Set, chosen: Path) -> None:
    failures = collect(bridges.projects)
    assert bridges.projects.runCount("nope") == 0
    assert bridges.projects.runCount("../elodie") == 0
    assert [code for code, _ in failures] == ["not-found", "not-found"]


def test_remove_needs_the_right_count_and_moves_to_the_trash(
    bridges: Set, chosen: Path, trashed: list[Path]
) -> None:
    make_project(bridges, "a")
    make_run(chosen / "a" / "r1")
    failures = collect(bridges.projects)
    assert bridges.projects.remove("a", 1)
    assert not failures
    assert not (chosen / "a").exists()
    assert (trashed[0] / "r1" / "run.json").is_file()
    assert bridges.projects.projects == []


def test_a_stale_count_refuses(bridges: Set, chosen: Path, trashed: list[Path]) -> None:
    make_project(bridges, "a")
    make_run(chosen / "a" / "r1")
    make_run(chosen / "a" / "r2")
    failures = collect(bridges.projects)
    assert not bridges.projects.remove("a", 1)
    assert failures == [("count-changed", "2")]
    assert (chosen / "a").is_dir() and trashed == []


def test_removing_an_unknown_project(
    bridges: Set, chosen: Path, trashed: list[Path]
) -> None:
    failures = collect(bridges.projects)
    assert not bridges.projects.remove("nope", 0)
    assert not bridges.projects.remove("../elodie", 0)
    assert [code for code, _ in failures] == ["not-found", "not-found"]
    assert trashed == [] and chosen.is_dir()


def test_a_refusing_trash_leaves_everything_in_place(
    bridges: Set, chosen: Path, refusing_trash: list[Path]
) -> None:
    make_project(bridges, "a")
    assert bridges.shell.chooseProject("a")
    failures = collect(bridges.projects)
    assert not bridges.projects.remove("a", 0)
    assert failures == [("no-trash", "no trash here")]
    assert (chosen / "a").is_dir()
    assert bridges.shell.project == "a"
    assert names(bridges) == ["a"]


@pytest.mark.parametrize(("removed", "stays"), [("a", False), ("x", True)])
def test_removing_the_chosen_project_leaves_it_and_another_one_does_not(
    bridges: Set,
    chosen: Path,
    trashed: list[Path],
    removed: str,
    stays: bool,
) -> None:
    for path in ("a", "x"):
        make_project(bridges, path)
    assert bridges.shell.chooseProject("a")
    assert bridges.projects.remove(removed, 0)
    assert bridges.shell.project == ("a" if stays else "")


def test_a_project_whose_name_starts_like_the_removed_one_stays(
    bridges: Set, chosen: Path, trashed: list[Path]
) -> None:
    make_project(bridges, "ab")
    make_project(bridges, "a")
    assert bridges.shell.chooseProject("ab")
    assert bridges.projects.remove("a", 0)
    assert bridges.shell.project == "ab"


def test_a_damaged_run_is_counted_and_blocks_a_removal_that_expects_none(
    bridges: Set, chosen: Path, trashed: list[Path]
) -> None:
    make_project(bridges, "g")
    bad = chosen / "g" / "run1"
    bad.mkdir()
    (bad / "run.json").write_text("garbage{", encoding="utf-8")
    failures = collect(bridges.projects)
    assert bridges.projects.runCount("g") == 1
    assert not bridges.projects.remove("g", 0)
    assert failures == [("count-changed", "1")]
    assert trashed == [] and (chosen / "g").is_dir()


def test_a_user_folder_that_vanished_is_not_recreated(
    bridges: Set, chosen: Path
) -> None:
    import shutil

    shutil.rmtree(chosen)
    failures = collect(bridges.projects)
    assert bridges.projects.createIn("", "x") == ""
    assert failures == [("not-found", chosen.name)]
    assert not chosen.exists()


@pytest.mark.parametrize("name", [".", "..", "---", " / ", "…"])
def test_a_name_without_a_letter_or_digit_is_invalid(
    bridges: Set, chosen: Path, name: str
) -> None:
    failures = collect(bridges.projects)
    assert bridges.projects.createIn("", name) == ""
    assert [code for code, _ in failures] in (["invalid"], ["separator"])
    assert names(bridges) == []


def test_create_in_makes_one_project_at_the_top_and_refuses_one_inside_another(
    bridges: Set, chosen: Path
) -> None:
    failures = collect(bridges.projects)
    assert bridges.projects.createIn("", "curves") == "curves"
    assert bridges.projects.createIn("curves", "device a") == ""
    assert names(bridges) == ["curves"]
    assert failures == [("invalid", "device a")]


def test_create_in_refuses_a_slash_instead_of_renaming_it_or_making_two_levels(
    bridges: Set, chosen: Path
) -> None:
    failures = collect(bridges.projects)
    assert bridges.projects.createIn("", "x/y") == ""
    assert bridges.projects.createIn("", "a\\b") == ""
    assert failures == [("separator", "x/y"), ("separator", "a\\b")]
    assert names(bridges) == [] and not (chosen / "x").exists()


def test_create_in_refuses_what_create_refuses(bridges: Set, chosen: Path) -> None:
    failures = collect(bridges.projects)
    assert bridges.projects.createIn("", "  ") == ""
    bridges.projects.createIn("", "Curves")
    assert bridges.projects.createIn("", "curves") == ""
    assert bridges.projects.createIn("nowhere", "x") == ""
    assert failures == [
        ("empty-name", ""),
        ("exists", "curves"),
        ("not-found", "nowhere"),
    ]
    assert names(bridges) == ["Curves"]


def test_create_in_without_a_user_is_refused(bridges: Set) -> None:
    failures = collect(bridges.projects)
    assert bridges.projects.createIn("", "x") == ""
    assert [code for code, _ in failures] == ["not-found"]


def test_last_and_children(bridges: Set, chosen: Path) -> None:
    for path in ("a", "b", "e"):
        make_project(bridges, path)
    rows = {g["path"]: g for g in bridges.projects.projects}
    assert {p: g["children"] for p, g in rows.items()} == {"a": 0, "b": 0, "e": 0}
    assert not any(g["last"] for g in rows.values())
    assert bridges.shell.chooseProject("b")
    assert [g["path"] for g in bridges.projects.projects if g["last"]] == ["b"]
    assert bridges.shell.chooseProject("e")
    assert [g["path"] for g in bridges.projects.projects if g["last"]] == ["e"]


def test_last_follows_the_user_and_is_gone_with_the_project(
    bridges: Set, chosen: Path, trashed: list[Path]
) -> None:
    make_project(bridges, "g")
    assert bridges.shell.chooseProject("g")
    other = bridges.users.create("Other")
    bridges.shell.chooseUser(other)
    assert bridges.projects.projects == []
    bridges.shell.chooseUser(chosen.name)
    assert [g["path"] for g in bridges.projects.projects if g["last"]] == ["g"]
    assert bridges.projects.remove("g", 0)
    assert bridges.projects.projects == []


def test_open_folder_opens_a_project_of_the_user_only(
    bridges: Set, chosen: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    opened: list[Path] = []
    monkeypatch.setattr(
        settings_module, "open_folder", lambda path: opened.append(path) or True
    )
    make_project(bridges, "ab")
    failures = collect(bridges.projects)
    assert bridges.projects.openFolder("ab")
    assert opened == [chosen / "ab"] and not failures
    for bad in ("", "..", "../..", "/", str(tmp_path), "a/../..", "nope", "a\0b"):
        failures.clear()
        assert not bridges.projects.openFolder(bad)
        assert [code for code, _ in failures] in (["not-found"], ["invalid"])
    assert opened == [chosen / "ab"]


def test_open_folder_without_a_user_is_not_found(bridges: Set) -> None:
    failures = collect(bridges.projects)
    assert not bridges.projects.openFolder("a")
    assert [code for code, _ in failures] == ["not-found"]


def test_a_project_that_is_a_link_out_of_the_data_folder_is_not_opened(
    bridges: Set, chosen: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    opened: list[Path] = []
    monkeypatch.setattr(
        settings_module, "open_folder", lambda path: opened.append(path) or True
    )
    outside = tmp_path / "elsewhere"
    outside.mkdir()
    make_project(bridges, "real")
    try:
        (chosen / "escape").symlink_to(outside, target_is_directory=True)
        (chosen / "inner").symlink_to(chosen / "real", target_is_directory=True)
    except OSError, NotImplementedError:
        pytest.skip("symlinks cannot be made here")
    bridges.projects.refresh()
    failures = collect(bridges.projects)
    assert not bridges.projects.openFolder("escape")
    assert [code for code, _ in failures] == ["not-found"]
    assert bridges.projects.openFolder("inner")
    assert opened == [chosen / "inner"]


def test_last_is_live_but_does_not_rebuild_the_view(bridges: Set, chosen: Path) -> None:
    make_project(bridges, "g")
    make_project(bridges, "h")
    told: list[int] = []
    bridges.projects.projectsChanged.connect(lambda: told.append(1))
    assert bridges.shell.chooseProject("g")
    assert [g["path"] for g in bridges.projects.projects if g["last"]] == ["g"]
    assert bridges.shell.chooseProject("h")
    assert [g["path"] for g in bridges.projects.projects if g["last"]] == ["h"]
    assert told == []  # the screen would lose its selection


def test_the_last_used_project_comes_first_then_the_newest_run_then_by_path(
    bridges: Set, chosen: Path
) -> None:
    for path in ("zeta", "alpha", "old", "new"):
        make_project(bridges, path)
    make_run(chosen / "old" / "r1", "2026-01-01T10:00:00+00:00")
    make_run(chosen / "new" / "r2", "2026-06-01T10:00:00+00:00")
    assert bridges.shell.chooseProject("zeta")
    bridges.projects.refresh()
    assert names(bridges) == ["zeta", "new", "old", "alpha"]
    assert [g["last"] for g in bridges.projects.projects][:2] == [True, False]
