"""The users bridge: the list, creating and removing users (M4 spec, F2, F3)."""

from dataclasses import replace
import json
import os
import sys
from pathlib import Path

import pytest
from nanoapp.bridges import settings as settings_module
from nanoapp_core.record import RecordWriter
from nanoapp_core.datafolder import DataFolder
from nanoapp_core.settings import SETTINGS_FILE, UserSettings, write_settings

from tests.bridges_support import Set, collect, make_run
from tests.bridges_support import act, make_user, runs_in

pytest_plugins = ("tests.bridges_support",)


def data(bridges: Set) -> Path:
    return bridges.context.data_folder.path


def test_no_users_in_a_data_folder_that_does_not_exist(bridges: Set) -> None:
    assert bridges.users.snapshot["users"] == []
    assert not data(bridges).exists()


def test_a_created_user_is_found_by_the_core(bridges: Set) -> None:
    failures = collect(bridges.users)
    folder = make_user(bridges, "Élodie")
    assert folder and not failures
    user = DataFolder(data(bridges)).user(folder)
    assert user.settings.name == "Élodie"
    assert [u["folder"] for u in bridges.users.snapshot["users"]] == [folder]
    row = bridges.users.snapshot["users"][0]
    assert (row["name"], row["runs"], row["lastRun"], row["language"]) == (
        "Élodie",
        0,
        "",
        "en",
    )


def test_the_name_is_trimmed_and_kept_as_typed(bridges: Set) -> None:
    folder = make_user(bridges, "  Zoe Q  ")
    assert DataFolder(data(bridges)).user(folder).settings.name == "Zoe Q"


def test_a_user_made_by_hand_or_by_the_core_appears_after_refresh(
    bridges: Set,
) -> None:
    (data(bridges) / "by hand").mkdir(parents=True)
    DataFolder(data(bridges)).create_user("By Core")
    assert bridges.users.snapshot["users"] == []
    bridges.users.refresh()
    assert [u["name"] for u in bridges.users.snapshot["users"]] == [
        "By Core",
        "by hand",
    ]


@pytest.mark.parametrize("name", ["a/b", "CON", "trailing.. ", "Élodie", "x" * 300])
def test_awkward_names_become_valid_folders(bridges: Set, name: str) -> None:
    failures = collect(bridges.users)
    folder = make_user(bridges, name)
    assert folder and not failures
    assert (data(bridges) / folder).is_dir()
    assert Path(folder).name == folder
    assert not folder.endswith((".", " "))
    assert DataFolder(data(bridges)).user(folder).settings.name == name.strip()


@pytest.mark.parametrize("name", ["", "   ", "\t\n"])
def test_a_blank_name_is_refused(bridges: Set, name: str) -> None:
    failures = collect(bridges.users)
    assert make_user(bridges, name) == ""
    assert failures == [("empty-name", {})]
    assert not data(bridges).exists()


@pytest.mark.parametrize("again", ["Elodie", "ELODIE", " elodie "])
def test_the_same_name_in_another_case_exists(bridges: Set, again: str) -> None:
    assert make_user(bridges, "Elodie")
    failures = collect(bridges.users)
    assert make_user(bridges, again) == ""
    assert [code for code, _ in failures] == ["exists"]
    assert len(bridges.users.snapshot["users"]) == 1
    assert len([p for p in data(bridges).iterdir()]) == 1


def test_a_data_folder_that_cannot_be_made_is_not_writable_or_os_error(
    bridges: Set,
) -> None:
    data(bridges).parent.mkdir(parents=True)
    data(bridges).write_text("a file", encoding="utf-8")
    failures = collect(bridges.users)
    assert make_user(bridges, "a") == ""
    assert len(failures) == 1
    code, facts = failures[0]
    assert code in ("not-writable", "os-error") and facts["reason"]


def test_the_last_used_user_is_first_then_by_name_ignoring_case(bridges: Set) -> None:
    for name in ("bruno", "Alice", "carla", "Dario"):
        make_user(bridges, name)
    assert [u["name"] for u in bridges.users.snapshot["users"]] == [
        "Alice",
        "bruno",
        "carla",
        "Dario",
    ]
    assert not any(u["last"] for u in bridges.users.snapshot["users"])
    bridges.context.settings = replace(bridges.context.settings, last_user="carla")
    bridges.users.refresh()
    assert [u["name"] for u in bridges.users.snapshot["users"]] == [
        "carla",
        "Alice",
        "bruno",
        "Dario",
    ]
    assert [u["last"] for u in bridges.users.snapshot["users"]] == [
        True,
        False,
        False,
        False,
    ]


def test_choosing_a_user_moves_it_first(bridges: Set) -> None:
    for name in ("a", "b"):
        make_user(bridges, name)
    assert bridges.shell.chooseUser("b")
    assert [u["folder"] for u in bridges.users.snapshot["users"]] == ["b", "a"]


def test_runs_and_last_run_count_every_run_below_the_user(bridges: Set) -> None:
    folder = make_user(bridges, "elodie")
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
    (row,) = bridges.users.snapshot["users"]
    assert row["runs"] == 3
    assert row["lastRun"] == "2026-05-03T09:00:00+02:00"
    assert runs_in(bridges.users, folder=folder) == 3


def test_the_language_of_the_settings_is_listed(bridges: Set) -> None:
    folder = make_user(bridges, "a")
    write_settings(data(bridges) / folder, UserSettings(name="a", language="it"))
    bridges.users.refresh()
    assert bridges.users.snapshot["users"][0]["language"] == "it"


def test_run_count_of_an_unknown_user(bridges: Set) -> None:
    failures = collect(bridges.users)
    assert runs_in(bridges.users, folder="nobody") == 0
    assert failures == [("not-found", {"what": "folder", "name": "nobody"})]


def test_remove_needs_the_right_count_and_moves_to_the_trash(
    bridges: Set, trashed: list[Path]
) -> None:
    folder = make_user(bridges, "elodie")
    make_run(data(bridges) / folder / "g" / "r1")
    failures = collect(bridges.users)
    assert act(bridges.users, "remove", folder=folder, expectedRuns=1)["ok"]
    assert not failures
    assert not (data(bridges) / folder).exists()
    assert [p.name for p in trashed] == [f"0-{folder}"]
    assert (trashed[0] / "g" / "r1" / "run.json").is_file()
    assert bridges.users.snapshot["users"] == []


def test_a_stale_count_refuses_and_names_the_present_number(
    bridges: Set, trashed: list[Path]
) -> None:
    folder = make_user(bridges, "elodie")
    make_run(data(bridges) / folder / "r1")
    make_run(data(bridges) / folder / "r2")
    failures = collect(bridges.users)
    assert not act(bridges.users, "remove", folder=folder, expectedRuns=1)["ok"]
    assert failures == [("count-changed", {"count": 2})]
    assert (data(bridges) / folder).is_dir()
    assert trashed == []


def test_removing_an_unknown_user(bridges: Set, trashed: list[Path]) -> None:
    failures = collect(bridges.users)
    assert not act(bridges.users, "remove", folder="nobody", expectedRuns=0)["ok"]
    assert failures == [("not-found", {"what": "folder", "name": "nobody"})]
    assert trashed == []


@pytest.mark.parametrize("folder", ["", "..", "../x", "a/b"])
def test_removing_a_path_that_is_not_a_user_folder(
    bridges: Set, trashed: list[Path], folder: str
) -> None:
    (data(bridges) / "a" / "b").mkdir(parents=True)
    failures = collect(bridges.users)
    assert not act(bridges.users, "remove", folder=folder, expectedRuns=0)["ok"]
    assert [code for code, _ in failures] == ["not-found"]
    assert trashed == []


def test_a_refusing_trash_leaves_everything_in_place(
    bridges: Set, refusing_trash: list[Path]
) -> None:
    folder = make_user(bridges, "elodie")
    bridges.shell.chooseUser(folder)
    failures = collect(bridges.users)
    left = []
    bridges.shell.userChanged.connect(lambda: left.append(1))
    assert not act(bridges.users, "remove", folder=folder, expectedRuns=0)["ok"]
    assert failures == [("no-trash", {"reason": "no trash here"})]
    assert refusing_trash == [data(bridges) / folder]
    assert (data(bridges) / folder / SETTINGS_FILE).is_file()
    assert bridges.shell.user == folder
    assert bridges.context.settings.last_user == folder
    assert not left
    assert [u["folder"] for u in bridges.users.snapshot["users"]] == [folder]


def test_removing_the_chosen_user_clears_the_shell_and_the_last_user(
    bridges: Set, trashed: list[Path]
) -> None:
    for name in ("a", "b"):
        make_user(bridges, name)
    bridges.shell.chooseUser("a")
    assert act(bridges.users, "remove", folder="a", expectedRuns=0)["ok"]
    assert bridges.shell.user == ""
    assert bridges.context.settings.last_user is None
    assert [u["folder"] for u in bridges.users.snapshot["users"]] == ["b"]
    assert not any(u["last"] for u in bridges.users.snapshot["users"])
    # it is saved, too
    from nanoapp.bridges.context import AppContext

    assert AppContext.load(bridges.context.folders).settings.last_user is None


def test_removing_another_user_keeps_the_chosen_one(
    bridges: Set, trashed: list[Path]
) -> None:
    for name in ("a", "b"):
        make_user(bridges, name)
    bridges.shell.chooseUser("a")
    assert act(bridges.users, "remove", folder="b", expectedRuns=0)["ok"]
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
        assert make_user(bridges, "a") == ""
        assert [code for code, _ in failures] == ["not-writable"]
        assert failures[0][1]["reason"]
    finally:
        data(bridges).chmod(0o700)


def test_a_user_made_in_the_window_has_the_current_language(bridges: Set) -> None:
    first = make_user(bridges, "a")
    assert DataFolder(data(bridges)).user(first).settings.language == "en"
    bridges.context.write_setting("app", "last_language", "it")
    second = make_user(bridges, "b")
    assert DataFolder(data(bridges)).user(second).settings.language == "it"
    assert {u["folder"]: u["language"] for u in bridges.users.snapshot["users"]} == {
        first: "en",
        second: "it",
    }


def test_a_damaged_run_is_counted_and_blocks_a_removal_that_expects_none(
    bridges: Set, trashed: list[Path]
) -> None:
    folder = make_user(bridges, "Anna")
    bad = data(bridges) / folder / "run1"
    bad.mkdir()
    (bad / "run.json").write_text("garbage{", encoding="utf-8")
    failures = collect(bridges.users)
    assert runs_in(bridges.users, folder=folder) == 1
    assert not act(bridges.users, "remove", folder=folder, expectedRuns=0)["ok"]
    assert failures == [("count-changed", {"count": 1})]
    assert trashed == [] and (data(bridges) / folder).is_dir()
    bridges.users.refresh()
    assert bridges.users.snapshot["users"][0]["runs"] == 1
    assert bridges.users.snapshot["users"][0]["lastRun"] == ""


@pytest.mark.parametrize("name", [".", "..", "---", " / "])
def test_a_name_without_a_letter_or_digit_is_invalid(bridges, name: str) -> None:
    failures = collect(bridges.users)
    assert make_user(bridges, name) == ""
    assert failures == [("invalid-value", {"value": name.strip()})]
    assert bridges.users.snapshot["users"] == []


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


def test_each_user_has_initials(bridges: Set) -> None:
    folder = make_user(bridges, "Chiara De Luca")
    (row,) = bridges.users.snapshot["users"]
    assert row["folder"] == folder and row["initials"] == "CL"


def test_initials_are_the_same_in_another_process() -> None:
    import subprocess
    import sys

    names = ["Anna Rossi", "Chiara De Luca", "bruno", "Élodie", "李 雷", ""]
    code = (
        "import json,sys;from nanoapp.bridges.users import initials;"
        "names=json.loads(sys.argv[1]);"
        "print(json.dumps([initials(n) for n in names]))"
    )
    done = subprocess.run(
        [sys.executable, "-c", code, json.dumps(names)],
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
        env={**os.environ, "PYTHONHASHSEED": "123", "QT_QPA_PLATFORM": "offscreen"},
    )
    from nanoapp.bridges.users import initials

    assert json.loads(done.stdout) == [initials(n) for n in names]


def test_open_folder_opens_the_users_folder_only(
    bridges: Set, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    opened: list[Path] = []
    monkeypatch.setattr(
        settings_module, "open_folder", lambda path: opened.append(path) or True
    )
    failures = collect(bridges.users)
    folder = make_user(bridges, "Anna")
    assert act(bridges.users, "openFolder", folder=folder)["ok"]
    assert opened == [data(bridges) / folder] and not failures
    for bad in ("", "..", ".", "/", str(tmp_path), "../x", "a\0b", "missing"):
        failures.clear()
        assert not act(bridges.users, "openFolder", folder=bad)["ok"]
        assert [code for code, _ in failures] in (["not-found"], ["invalid"])
    assert opened == [data(bridges) / folder]


def test_open_folder_reports_a_file_manager_that_fails(
    bridges: Set, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings_module, "open_folder", lambda path: False)
    folder = make_user(bridges, "Anna")
    failures = collect(bridges.users)
    assert not act(bridges.users, "openFolder", folder=folder)["ok"]
    assert [code for code, _ in failures] == ["cannot-open"]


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
    inside = make_user(bridges, "Inside")
    make_link(data(bridges) / "Linked", outside)
    make_link(data(bridges) / "Twin", data(bridges) / inside)
    failures = collect(bridges.users)
    assert not act(bridges.users, "openFolder", folder="Linked")["ok"]
    assert [code for code, _ in failures] == ["not-found"]
    assert act(bridges.users, "openFolder", folder="Twin")[
        "ok"
    ]  # resolves inside: allowed
    assert opened == [data(bridges) / "Twin"]
