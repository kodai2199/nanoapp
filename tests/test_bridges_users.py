"""The users bridge: the list, creating and removing users (M4 spec, F2, F3)."""

import json
import os
import sys
from pathlib import Path

import pytest
from nanoapp.bridges import settings as settings_module
from nanoapp_core.record import RecordWriter, write_json
from nanoapp_core.workspace import PROFILE, Workspace

from tests.bridges_support import Set, collect, make_run

pytest_plugins = ("tests.bridges_support",)


def data(bridges: Set) -> Path:
    return bridges.context.data_folder


def test_no_users_in_a_data_folder_that_does_not_exist(bridges: Set) -> None:
    assert bridges.users.users == []
    assert not data(bridges).exists()


def test_a_created_user_is_found_by_the_core(bridges: Set) -> None:
    failures = collect(bridges.users)
    folder = bridges.users.create("Élodie")
    assert folder and not failures
    user = Workspace(data(bridges)).user(folder)
    assert user.profile.name == "Élodie"
    assert [u["folder"] for u in bridges.users.users] == [folder]
    row = bridges.users.users[0]
    assert (row["name"], row["runs"], row["lastRun"], row["language"]) == (
        "Élodie",
        0,
        "",
        "en",
    )


def test_the_name_is_trimmed_and_kept_as_typed(bridges: Set) -> None:
    folder = bridges.users.create("  Zoe Q  ")
    assert Workspace(data(bridges)).user(folder).profile.name == "Zoe Q"


def test_a_user_made_by_hand_or_by_the_core_appears_after_refresh(
    bridges: Set,
) -> None:
    (data(bridges) / "by hand").mkdir(parents=True)
    Workspace(data(bridges)).create_user("By Core")
    assert bridges.users.users == []
    bridges.users.refresh()
    assert [u["name"] for u in bridges.users.users] == ["By Core", "by hand"]


@pytest.mark.parametrize("name", ["a/b", "CON", "trailing.. ", "Élodie", "x" * 300])
def test_awkward_names_become_valid_folders(bridges: Set, name: str) -> None:
    failures = collect(bridges.users)
    folder = bridges.users.create(name)
    assert folder and not failures
    assert (data(bridges) / folder).is_dir()
    assert Path(folder).name == folder
    assert not folder.endswith((".", " "))
    assert Workspace(data(bridges)).user(folder).profile.name == name.strip()


@pytest.mark.parametrize("name", ["", "   ", "\t\n"])
def test_a_blank_name_is_refused(bridges: Set, name: str) -> None:
    failures = collect(bridges.users)
    assert bridges.users.create(name) == ""
    assert failures == [("empty-name", "")]
    assert not data(bridges).exists()


@pytest.mark.parametrize("again", ["Elodie", "ELODIE", " elodie "])
def test_the_same_name_in_another_case_exists(bridges: Set, again: str) -> None:
    assert bridges.users.create("Elodie")
    failures = collect(bridges.users)
    assert bridges.users.create(again) == ""
    assert [code for code, _ in failures] == ["exists"]
    assert len(bridges.users.users) == 1
    assert len([p for p in data(bridges).iterdir()]) == 1


def test_a_data_folder_that_cannot_be_made_is_not_writable_or_os_error(
    bridges: Set,
) -> None:
    data(bridges).parent.mkdir(parents=True)
    data(bridges).write_text("a file", encoding="utf-8")
    failures = collect(bridges.users)
    assert bridges.users.create("a") == ""
    assert len(failures) == 1
    code, detail = failures[0]
    assert code in ("not-writable", "os-error") and detail


def test_the_last_used_user_is_first_then_by_name_ignoring_case(bridges: Set) -> None:
    for name in ("bruno", "Alice", "carla", "Dario"):
        bridges.users.create(name)
    assert [u["name"] for u in bridges.users.users] == [
        "Alice",
        "bruno",
        "carla",
        "Dario",
    ]
    assert not any(u["last"] for u in bridges.users.users)
    bridges.context.settings.last_user = "carla"
    bridges.users.refresh()
    assert [u["name"] for u in bridges.users.users] == [
        "carla",
        "Alice",
        "bruno",
        "Dario",
    ]
    assert [u["last"] for u in bridges.users.users] == [True, False, False, False]


def test_choosing_a_user_moves_it_first(bridges: Set) -> None:
    for name in ("a", "b"):
        bridges.users.create(name)
    assert bridges.shell.chooseUser("b")
    assert [u["folder"] for u in bridges.users.users] == ["b", "a"]


def test_runs_and_last_run_count_every_run_below_the_user(bridges: Set) -> None:
    folder = bridges.users.create("elodie")
    root = data(bridges) / folder
    make_run(root / "g" / "run-1", "2026-05-01T10:00:00+02:00")
    make_run(root / "g" / "deeper" / "run-2", "2026-05-03T09:00:00+02:00")
    (root / "run-3").mkdir()
    writer = RecordWriter(
        root / "run-3",
        {"started": "2026-05-02T08:00:00+02:00", "name": "r3"},
    )
    writer.close()
    bridges.users.refresh()
    (row,) = bridges.users.users
    assert row["runs"] == 3
    assert row["lastRun"] == "2026-05-03T09:00:00+02:00"
    assert bridges.users.runCount(folder) == 3


def test_the_language_of_the_profile_is_listed(bridges: Set) -> None:
    folder = bridges.users.create("a")
    write_json(
        data(bridges) / folder / PROFILE, {"format": 1, "name": "a", "language": "it"}
    )
    bridges.users.refresh()
    assert bridges.users.users[0]["language"] == "it"


def test_run_count_of_an_unknown_user(bridges: Set) -> None:
    failures = collect(bridges.users)
    assert bridges.users.runCount("nobody") == 0
    assert failures == [("not-found", "nobody")]


def test_remove_needs_the_right_count_and_moves_to_the_trash(
    bridges: Set, trashed: list[Path]
) -> None:
    folder = bridges.users.create("elodie")
    make_run(data(bridges) / folder / "g" / "r1")
    failures = collect(bridges.users)
    assert bridges.users.remove(folder, 1)
    assert not failures
    assert not (data(bridges) / folder).exists()
    assert [p.name for p in trashed] == [f"0-{folder}"]
    assert (trashed[0] / "g" / "r1" / "run.json").is_file()
    assert bridges.users.users == []


def test_a_stale_count_refuses_and_names_the_present_number(
    bridges: Set, trashed: list[Path]
) -> None:
    folder = bridges.users.create("elodie")
    make_run(data(bridges) / folder / "r1")
    make_run(data(bridges) / folder / "r2")
    failures = collect(bridges.users)
    assert not bridges.users.remove(folder, 1)
    assert failures == [("count-changed", "2")]
    assert (data(bridges) / folder).is_dir()
    assert trashed == []


def test_removing_an_unknown_user(bridges: Set, trashed: list[Path]) -> None:
    failures = collect(bridges.users)
    assert not bridges.users.remove("nobody", 0)
    assert failures == [("not-found", "nobody")]
    assert trashed == []


@pytest.mark.parametrize("folder", ["", "..", "../x", "a/b"])
def test_removing_a_path_that_is_not_a_user_folder(
    bridges: Set, trashed: list[Path], folder: str
) -> None:
    (data(bridges) / "a" / "b").mkdir(parents=True)
    failures = collect(bridges.users)
    assert not bridges.users.remove(folder, 0)
    assert [code for code, _ in failures] == ["not-found"]
    assert trashed == []


def test_a_refusing_trash_leaves_everything_in_place(
    bridges: Set, refusing_trash: list[Path]
) -> None:
    folder = bridges.users.create("elodie")
    bridges.shell.chooseUser(folder)
    failures = collect(bridges.users)
    left = []
    bridges.shell.userChanged.connect(lambda: left.append(1))
    assert not bridges.users.remove(folder, 0)
    assert failures == [("no-trash", "no trash here")]
    assert refusing_trash == [data(bridges) / folder]
    assert (data(bridges) / folder / PROFILE).is_file()
    assert bridges.shell.user == folder
    assert bridges.context.settings.last_user == folder
    assert not left
    assert [u["folder"] for u in bridges.users.users] == [folder]


def test_removing_the_chosen_user_clears_the_shell_and_the_last_user(
    bridges: Set, trashed: list[Path]
) -> None:
    for name in ("a", "b"):
        bridges.users.create(name)
    bridges.shell.chooseUser("a")
    assert bridges.users.remove("a", 0)
    assert bridges.shell.user == ""
    assert bridges.context.settings.last_user is None
    assert [u["folder"] for u in bridges.users.users] == ["b"]
    assert not any(u["last"] for u in bridges.users.users)
    # it is saved, too
    from nanoapp.bridges.context import AppContext

    assert AppContext.load(bridges.context.folders).settings.last_user is None


def test_removing_another_user_keeps_the_chosen_one(
    bridges: Set, trashed: list[Path]
) -> None:
    for name in ("a", "b"):
        bridges.users.create(name)
    bridges.shell.chooseUser("a")
    assert bridges.users.remove("b", 0)
    assert bridges.shell.user == "a"
    assert bridges.context.settings.last_user == "a"


@pytest.mark.skipif(
    sys.platform == "win32" or (hasattr(os, "geteuid") and os.geteuid() == 0),
    reason="needs a read-only folder that is enforced",
)
def test_a_read_only_data_folder_is_not_writable(bridges: Set) -> None:
    data(bridges).mkdir(parents=True)
    data(bridges).chmod(0o500)
    try:
        failures = collect(bridges.users)
        assert bridges.users.create("a") == ""
        assert [code for code, _ in failures] == ["not-writable"]
        assert failures[0][1]
    finally:
        data(bridges).chmod(0o700)


def test_a_user_made_in_the_window_has_the_current_language(bridges: Set) -> None:
    first = bridges.users.create("a")
    assert Workspace(data(bridges)).user(first).profile.language == "en"
    bridges.context.settings.language = "it"
    second = bridges.users.create("b")
    assert Workspace(data(bridges)).user(second).profile.language == "it"
    assert {u["folder"]: u["language"] for u in bridges.users.users} == {
        first: "en",
        second: "it",
    }


def test_a_damaged_run_is_counted_and_blocks_a_removal_that_expects_none(
    bridges: Set, trashed: list[Path]
) -> None:
    folder = bridges.users.create("Anna")
    bad = data(bridges) / folder / "run1"
    bad.mkdir()
    (bad / "run.json").write_text("garbage{", encoding="utf-8")
    failures = collect(bridges.users)
    assert bridges.users.runCount(folder) == 1
    assert not bridges.users.remove(folder, 0)
    assert failures == [("count-changed", "1")]
    assert trashed == [] and (data(bridges) / folder).is_dir()
    bridges.users.refresh()
    assert bridges.users.users[0]["runs"] == 1
    assert bridges.users.users[0]["lastRun"] == ""


@pytest.mark.parametrize("name", [".", "..", "---", " / "])
def test_a_name_without_a_letter_or_digit_is_invalid(bridges, name: str) -> None:
    failures = collect(bridges.users)
    assert bridges.users.create(name) == ""
    assert failures == [("invalid", name.strip())]
    assert bridges.users.users == []


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("Anna Rossi", "AR"),
        ("Chiara De Luca", "CL"),
        ("bruno", "B"),
        ("Élodie", "É"),
        ("李 雷", "李雷"),
        ("jean-luc picard", "JP"),
        ("ada_lovelace", "AL"),
        ("  spaced   out  ", "SO"),
        ("ß", "ß"),
        ("e\u0301lodie", "\u00c9"),  # decomposed
        ("a\u0301na b\u0301", "\u00c1B"),
        ("(x) 42", "X"),
        ("42", "4"),
        ("-", "-"),
        ("", "?"),
        ("   ", "?"),
    ],
)
def test_initials(name: str, expected: str) -> None:
    from nanoapp.bridges.users import initials

    assert initials(name) == expected


def test_each_user_has_initials_and_an_avatar(bridges: Set) -> None:
    folder = bridges.users.create("Chiara De Luca")
    (row,) = bridges.users.users
    assert row["folder"] == folder and row["initials"] == "CL"
    assert isinstance(row["avatar"], int) and 0 <= row["avatar"] < 8


def test_avatars_are_stable_and_spread_evenly() -> None:
    from nanoapp.bridges.users import avatar

    assert avatar("anna") == avatar("anna")
    assert avatar("élodie") == avatar("élodie")  # composed or not
    counts = [0] * 8
    for number in range(2000):
        counts[avatar(f"user {number}")] += 1
    assert all(150 <= count <= 350 for count in counts), counts


def test_initials_and_avatars_are_the_same_in_another_process() -> None:
    import subprocess
    import sys

    names = ["Anna Rossi", "Chiara De Luca", "bruno", "Élodie", "李 雷", ""]
    code = (
        "import json,sys;from nanoapp.bridges.users import initials, avatar;"
        "names=json.loads(sys.argv[1]);"
        "print(json.dumps([[initials(n), avatar(n)] for n in names]))"
    )
    done = subprocess.run(
        [sys.executable, "-c", code, json.dumps(names)],
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
        env={**os.environ, "PYTHONHASHSEED": "123", "QT_QPA_PLATFORM": "offscreen"},
    )
    from nanoapp.bridges.users import avatar, initials

    assert json.loads(done.stdout) == [[initials(n), avatar(n)] for n in names]
    # Pinned: a change here would move every user's colour.
    assert [avatar(n) for n in names[:3]] == [1, 6, 0]


def test_open_folder_opens_the_users_folder_only(
    bridges: Set, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    opened: list[Path] = []
    monkeypatch.setattr(
        settings_module, "open_folder", lambda path: opened.append(path) or True
    )
    failures = collect(bridges.users)
    folder = bridges.users.create("Anna")
    assert bridges.users.openFolder(folder)
    assert opened == [data(bridges) / folder] and not failures
    for bad in ("", "..", ".", "/", str(tmp_path), "../x", "a\0b", "missing"):
        failures.clear()
        assert not bridges.users.openFolder(bad)
        assert [code for code, _ in failures] in (["not-found"], ["invalid"])
    assert opened == [data(bridges) / folder]


def test_open_folder_reports_a_file_manager_that_fails(
    bridges: Set, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings_module, "open_folder", lambda path: False)
    folder = bridges.users.create("Anna")
    failures = collect(bridges.users)
    assert not bridges.users.openFolder(folder)
    assert [code for code, _ in failures] == ["os-error"]


def make_link(link: Path, target: Path) -> None:
    try:
        link.symlink_to(target, target_is_directory=True)
    except OSError, NotImplementedError:
        pytest.skip("symlinks cannot be made here")


def test_a_user_that_is_a_link_out_of_the_data_folder_is_not_opened(
    bridges: Set, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    opened: list[Path] = []
    monkeypatch.setattr(
        settings_module, "open_folder", lambda path: opened.append(path) or True
    )
    outside = tmp_path / "elsewhere"
    outside.mkdir()
    inside = bridges.users.create("Inside")
    make_link(data(bridges) / "Linked", outside)
    make_link(data(bridges) / "Twin", data(bridges) / inside)
    failures = collect(bridges.users)
    assert not bridges.users.openFolder("Linked")
    assert [code for code, _ in failures] == ["not-found"]
    assert bridges.users.openFolder("Twin")  # resolves inside: allowed
    assert opened == [data(bridges) / "Twin"]
