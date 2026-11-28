"""The groups bridge: the groups of the chosen user (M4 spec, F5, F6)."""

from pathlib import Path

import pytest
from nanoapp.bridges import settings as settings_module
from nanoapp_core.workspace import Workspace

from tests.bridges_support import Set, collect, make_group, make_run

pytest_plugins = ("tests.bridges_support",)


@pytest.fixture
def chosen(bridges: Set) -> Path:
    """A chosen user, ``elodie``; the path is the user's folder."""
    folder = bridges.users.create("elodie")
    assert bridges.shell.chooseUser(folder)
    return bridges.context.data_folder / folder


def names(bridges: Set) -> list[str]:
    return [g["path"] for g in bridges.groups.groups]


def test_no_user_no_groups(bridges: Set) -> None:
    assert bridges.groups.groups == []


def test_a_created_group_is_found_by_the_core(bridges: Set, chosen: Path) -> None:
    failures = collect(bridges.groups)
    assert bridges.groups.createIn("", "Samples 1") == "Samples 1"
    assert not failures
    user = Workspace(bridges.context.data_folder).user(chosen.name)
    assert Workspace(bridges.context.data_folder).groups(user) == ["Samples 1"]
    (row,) = bridges.groups.groups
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


def test_nested_groups_are_made_and_listed(bridges: Set, chosen: Path) -> None:
    assert bridges.groups.createIn("", "a") == "a"
    assert bridges.groups.createIn("a", "b") == "a/b"
    assert bridges.groups.createIn("a/b", "c") == "a/b/c"
    assert (chosen / "a" / "b" / "c").is_dir()
    assert sorted(names(bridges)) == ["a", "a/b", "a/b/c"]
    by_path = {g["path"]: g for g in bridges.groups.groups}
    assert by_path["a/b/c"]["name"] == "c"
    assert by_path["a/b/c"]["parent"] == "a/b"
    assert by_path["a/b/c"]["depth"] == 2
    assert by_path["a"]["parent"] == "" and by_path["a"]["depth"] == 0


def test_groups_made_by_hand_or_by_the_core_appear_after_refresh(
    bridges: Set, chosen: Path
) -> None:
    (chosen / "by hand" / "deep").mkdir(parents=True)
    ws = Workspace(bridges.context.data_folder)
    ws.group_folder(ws.user(chosen.name), "by core/x")
    assert bridges.groups.groups == []
    bridges.groups.refresh()
    assert sorted(names(bridges)) == [
        "by core",
        "by core/x",
        "by hand",
        "by hand/deep",
    ]


def test_the_groups_follow_the_chosen_user(bridges: Set, chosen: Path) -> None:
    make_group(bridges, "mine")
    other = bridges.users.create("other")
    (bridges.context.data_folder / other / "theirs").mkdir()
    assert bridges.shell.chooseUser(other)
    assert names(bridges) == ["theirs"]
    bridges.shell.leaveUser()
    assert bridges.groups.groups == []
    bridges.shell.chooseUser(chosen.name)
    assert names(bridges) == ["mine"]


@pytest.mark.parametrize("path", ["Élodie's", "CON", "trailing.. "])
def test_awkward_names_become_valid_folders(
    bridges: Set, chosen: Path, path: str
) -> None:
    failures = collect(bridges.groups)
    made = bridges.groups.createIn("", path)
    assert made and not failures
    assert (chosen / made).is_dir()
    assert not any(part.endswith((".", " ")) for part in made.split("/"))


@pytest.mark.parametrize("path", ["", "   "])
def test_a_blank_path_is_refused(bridges: Set, chosen: Path, path: str) -> None:
    failures = collect(bridges.groups)
    assert bridges.groups.createIn("", path) == ""
    assert failures == [("empty-name", "")]


@pytest.mark.parametrize(
    "name", ["a//b", "/a", "a/", "../x", "a/../b", "./a", "C:\\x", "a\\b"]
)
def test_a_name_with_a_separator_is_refused_not_renamed(
    bridges: Set, chosen: Path, name: str
) -> None:
    failures = collect(bridges.groups)
    assert bridges.groups.createIn("", name) == ""
    assert failures == [("separator", name)]
    assert sorted(p.name for p in chosen.iterdir()) == ["profile.json"]


def test_a_part_that_is_a_run_is_invalid(bridges: Set, chosen: Path) -> None:
    make_run(chosen / "r1")
    failures = collect(bridges.groups)
    assert bridges.groups.createIn("", "r1") == ""
    assert bridges.groups.createIn("r1", "inside") == ""
    assert [code for code, _ in failures] == ["invalid", "not-found"]
    assert not (chosen / "r1" / "inside").exists()


@pytest.mark.parametrize("again", ["Samples", "SAMPLES", " samples "])
def test_the_same_name_in_another_case_exists(
    bridges: Set, chosen: Path, again: str
) -> None:
    assert bridges.groups.createIn("", "Samples")
    failures = collect(bridges.groups)
    assert bridges.groups.createIn("", again) == ""
    assert [code for code, _ in failures] == ["exists"]
    assert sorted(p.name for p in chosen.iterdir()) == ["Samples", "profile.json"]


def test_an_existing_group_cannot_be_made_again_and_a_new_one_uses_the_parent_as_is(
    bridges: Set, chosen: Path
) -> None:
    make_group(bridges, "Top/inner")
    failures = collect(bridges.groups)
    assert bridges.groups.createIn("Top", "INNER") == ""
    assert bridges.groups.createIn("", "TOP") == ""
    assert [code for code, _ in failures] == ["exists", "exists"]
    assert bridges.groups.createIn("Top", "other") == "Top/other"
    assert sorted(p.name for p in chosen.iterdir()) == ["Top", "profile.json"]


def test_a_group_without_a_user_is_refused(bridges: Set) -> None:
    failures = collect(bridges.groups)
    assert bridges.groups.createIn("", "a") == ""
    assert [code for code, _ in failures] == ["not-found"]
    assert not bridges.context.data_folder.exists()


def test_order_is_most_recent_run_first_then_empty_groups_by_path(
    bridges: Set, chosen: Path
) -> None:
    for path in ("zeta", "Beta", "alpha", "old", "new/inner"):
        make_group(bridges, path)
    make_run(chosen / "old" / "r1", "2026-01-01T10:00:00+00:00")
    make_run(chosen / "new" / "inner" / "r2", "2026-06-01T10:00:00+00:00")
    bridges.groups.refresh()
    assert names(bridges) == ["new", "new/inner", "old", "alpha", "Beta", "zeta"]


def test_runs_count_in_the_group_and_below(bridges: Set, chosen: Path) -> None:
    make_group(bridges, "a/b")
    make_run(chosen / "a" / "r1", "2026-02-01T10:00:00+00:00")
    make_run(chosen / "a" / "b" / "r2", "2026-03-01T10:00:00+00:00")
    make_run(chosen / "a" / "b" / "r3", "2026-02-15T10:00:00+00:00")
    bridges.groups.refresh()
    by_path = {g["path"]: g for g in bridges.groups.groups}
    assert (by_path["a"]["runs"], by_path["a"]["lastRun"]) == (
        3,
        "2026-03-01T10:00:00+00:00",
    )
    assert (by_path["a/b"]["runs"], by_path["a/b"]["lastRun"]) == (
        2,
        "2026-03-01T10:00:00+00:00",
    )
    assert bridges.groups.runCount("a") == 3
    assert bridges.groups.runCount("a/b") == 2


def test_run_count_of_an_unknown_group(bridges: Set, chosen: Path) -> None:
    failures = collect(bridges.groups)
    assert bridges.groups.runCount("nope") == 0
    assert bridges.groups.runCount("../elodie") == 0
    assert [code for code, _ in failures] == ["not-found", "not-found"]


def test_remove_needs_the_right_count_and_moves_to_the_trash(
    bridges: Set, chosen: Path, trashed: list[Path]
) -> None:
    make_group(bridges, "a/b")
    make_run(chosen / "a" / "b" / "r1")
    failures = collect(bridges.groups)
    assert bridges.groups.remove("a", 1)
    assert not failures
    assert not (chosen / "a").exists()
    assert (trashed[0] / "b" / "r1" / "run.json").is_file()
    assert bridges.groups.groups == []


def test_a_stale_count_refuses(bridges: Set, chosen: Path, trashed: list[Path]) -> None:
    make_group(bridges, "a")
    make_run(chosen / "a" / "r1")
    make_run(chosen / "a" / "r2")
    failures = collect(bridges.groups)
    assert not bridges.groups.remove("a", 1)
    assert failures == [("count-changed", "2")]
    assert (chosen / "a").is_dir() and trashed == []


def test_removing_an_unknown_group(
    bridges: Set, chosen: Path, trashed: list[Path]
) -> None:
    failures = collect(bridges.groups)
    assert not bridges.groups.remove("nope", 0)
    assert not bridges.groups.remove("../elodie", 0)
    assert [code for code, _ in failures] == ["not-found", "not-found"]
    assert trashed == [] and chosen.is_dir()


def test_a_refusing_trash_leaves_everything_in_place(
    bridges: Set, chosen: Path, refusing_trash: list[Path]
) -> None:
    make_group(bridges, "a")
    assert bridges.shell.chooseGroup("a")
    failures = collect(bridges.groups)
    assert not bridges.groups.remove("a", 0)
    assert failures == [("no-trash", "no trash here")]
    assert (chosen / "a").is_dir()
    assert bridges.shell.group == "a"
    assert names(bridges) == ["a"]


@pytest.mark.parametrize(
    ("removed", "stays"),
    [("a", False), ("a/b", False), ("a/b/c", True), ("x", True), ("a/y", True)],
)
def test_removing_the_chosen_group_or_one_above_it_leaves_it_not_one_below(
    bridges: Set,
    chosen: Path,
    trashed: list[Path],
    removed: str,
    stays: bool,
) -> None:
    for path in ("a/b/c", "x", "a/y"):
        make_group(bridges, path)
    assert bridges.shell.chooseGroup("a/b")
    assert bridges.groups.remove(removed, 0)
    assert bridges.shell.group == ("a/b" if stays else "")


def test_a_group_whose_name_starts_like_the_removed_one_stays(
    bridges: Set, chosen: Path, trashed: list[Path]
) -> None:
    make_group(bridges, "ab")
    make_group(bridges, "a")
    assert bridges.shell.chooseGroup("ab")
    assert bridges.groups.remove("a", 0)
    assert bridges.shell.group == "ab"


def test_a_damaged_run_is_counted_and_blocks_a_removal_that_expects_none(
    bridges: Set, chosen: Path, trashed: list[Path]
) -> None:
    make_group(bridges, "g")
    bad = chosen / "g" / "run1"
    bad.mkdir()
    (bad / "run.json").write_text("garbage{", encoding="utf-8")
    failures = collect(bridges.groups)
    assert bridges.groups.runCount("g") == 1
    assert not bridges.groups.remove("g", 0)
    assert failures == [("count-changed", "1")]
    assert trashed == [] and (chosen / "g").is_dir()


def test_a_user_folder_that_vanished_is_not_recreated(
    bridges: Set, chosen: Path
) -> None:
    import shutil

    shutil.rmtree(chosen)
    failures = collect(bridges.groups)
    assert bridges.groups.createIn("", "x") == ""
    assert failures == [("not-found", chosen.name)]
    assert not chosen.exists()


@pytest.mark.parametrize("name", [".", "..", "---", " / ", "…"])
def test_a_name_without_a_letter_or_digit_is_invalid(
    bridges: Set, chosen: Path, name: str
) -> None:
    failures = collect(bridges.groups)
    assert bridges.groups.createIn("", name) == ""
    assert [code for code, _ in failures] in (["invalid"], ["separator"])
    assert names(bridges) == []


def test_create_in_makes_one_group_at_the_top_or_inside_another(
    bridges: Set, chosen: Path
) -> None:
    failures = collect(bridges.groups)
    assert bridges.groups.createIn("", "curves") == "curves"
    assert bridges.groups.createIn("curves", "device a") == "curves/device a"
    assert names(bridges) == ["curves", "curves/device a"] or sorted(
        names(bridges)
    ) == [
        "curves",
        "curves/device a",
    ]
    assert not failures


def test_create_in_refuses_a_slash_instead_of_renaming_it_or_making_two_levels(
    bridges: Set, chosen: Path
) -> None:
    failures = collect(bridges.groups)
    assert bridges.groups.createIn("", "x/y") == ""
    assert bridges.groups.createIn("", "a\\b") == ""
    assert failures == [("separator", "x/y"), ("separator", "a\\b")]
    assert names(bridges) == [] and not (chosen / "x").exists()


def test_create_in_refuses_what_create_refuses(bridges: Set, chosen: Path) -> None:
    failures = collect(bridges.groups)
    assert bridges.groups.createIn("", "  ") == ""
    bridges.groups.createIn("", "Curves")
    assert bridges.groups.createIn("", "curves") == ""
    assert bridges.groups.createIn("nowhere", "x") == ""
    assert failures == [
        ("empty-name", ""),
        ("exists", "curves"),
        ("not-found", "nowhere"),
    ]
    assert names(bridges) == ["Curves"]


def test_create_in_without_a_user_is_refused(bridges: Set) -> None:
    failures = collect(bridges.groups)
    assert bridges.groups.createIn("", "x") == ""
    assert [code for code, _ in failures] == ["not-found"]


def test_last_and_children(bridges: Set, chosen: Path) -> None:
    for path in ("a/b/c", "a/d", "e"):
        make_group(bridges, path)
    rows = {g["path"]: g for g in bridges.groups.groups}
    assert {p: g["children"] for p, g in rows.items()} == {
        "a": 2,
        "a/b": 1,
        "a/b/c": 0,
        "a/d": 0,
        "e": 0,
    }
    assert not any(g["last"] for g in rows.values())
    assert bridges.shell.chooseGroup("a/b")
    assert [g["path"] for g in bridges.groups.groups if g["last"]] == ["a/b"]
    assert bridges.shell.chooseGroup("e")
    assert [g["path"] for g in bridges.groups.groups if g["last"]] == ["e"]


def test_last_follows_the_user_and_is_gone_with_the_group(
    bridges: Set, chosen: Path, trashed: list[Path]
) -> None:
    make_group(bridges, "g")
    assert bridges.shell.chooseGroup("g")
    other = bridges.users.create("Other")
    bridges.shell.chooseUser(other)
    assert bridges.groups.groups == []
    bridges.shell.chooseUser(chosen.name)
    assert [g["path"] for g in bridges.groups.groups if g["last"]] == ["g"]
    assert bridges.groups.remove("g", 0)
    assert bridges.groups.groups == []


def test_open_folder_opens_a_group_of_the_user_only(
    bridges: Set, chosen: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    opened: list[Path] = []
    monkeypatch.setattr(
        settings_module, "open_folder", lambda path: opened.append(path) or True
    )
    make_group(bridges, "a/b")
    failures = collect(bridges.groups)
    assert bridges.groups.openFolder("a/b")
    assert opened == [chosen / "a" / "b"] and not failures
    for bad in ("", "..", "../..", "/", str(tmp_path), "a/../..", "nope", "a\0b"):
        failures.clear()
        assert not bridges.groups.openFolder(bad)
        assert [code for code, _ in failures] in (["not-found"], ["invalid"])
    assert opened == [chosen / "a" / "b"]


def test_open_folder_without_a_user_is_not_found(bridges: Set) -> None:
    failures = collect(bridges.groups)
    assert not bridges.groups.openFolder("a")
    assert [code for code, _ in failures] == ["not-found"]


def test_a_group_that_is_a_link_out_of_the_data_folder_is_not_opened(
    bridges: Set, chosen: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    opened: list[Path] = []
    monkeypatch.setattr(
        settings_module, "open_folder", lambda path: opened.append(path) or True
    )
    outside = tmp_path / "elsewhere"
    outside.mkdir()
    make_group(bridges, "real")
    try:
        (chosen / "escape").symlink_to(outside, target_is_directory=True)
        (chosen / "inner").symlink_to(chosen / "real", target_is_directory=True)
    except OSError, NotImplementedError:
        pytest.skip("symlinks cannot be made here")
    bridges.groups.refresh()
    failures = collect(bridges.groups)
    assert not bridges.groups.openFolder("escape")
    assert [code for code, _ in failures] == ["not-found"]
    assert bridges.groups.openFolder("inner")
    assert opened == [chosen / "inner"]


def test_last_is_live_but_does_not_rebuild_the_view(bridges: Set, chosen: Path) -> None:
    make_group(bridges, "g")
    make_group(bridges, "h")
    told: list[int] = []
    bridges.groups.groupsChanged.connect(lambda: told.append(1))
    assert bridges.shell.chooseGroup("g")
    assert [g["path"] for g in bridges.groups.groups if g["last"]] == ["g"]
    assert bridges.shell.chooseGroup("h")
    assert [g["path"] for g in bridges.groups.groups if g["last"]] == ["h"]
    assert told == []  # the screen would lose its selection


def test_the_last_used_group_comes_first_then_the_newest_run_then_by_path(
    bridges: Set, chosen: Path
) -> None:
    for path in ("zeta", "alpha", "old", "new", "new/inner"):
        make_group(bridges, path)
    make_run(chosen / "old" / "r1", "2026-01-01T10:00:00+00:00")
    make_run(chosen / "new" / "inner" / "r2", "2026-06-01T10:00:00+00:00")
    assert bridges.shell.chooseGroup("zeta")
    bridges.groups.refresh()
    assert names(bridges) == ["zeta", "new", "new/inner", "old", "alpha"]
    assert [g["last"] for g in bridges.groups.groups][:2] == [True, False]
