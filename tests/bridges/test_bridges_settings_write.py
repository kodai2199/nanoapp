"""`Settings`' ``set`` and ``setExport``: the one way a setting is written, and the snapshot that follows."""

import pytest
from nanoapp_core.settings import (
    SETTINGS_FILE,
    AppSettings,
    UserSettings,
    read_settings,
)

from tests.bridges_support import Set, act, collect
from tests.bridges_support import make_user

pytest_plugins = ("tests.bridges_support",)


def told(bridges: Set) -> list[int]:
    seen: list[int] = []
    bridges.settings.snapshotChanged.connect(lambda: seen.append(1))
    return seen


def user_settings(bridges: Set) -> UserSettings:
    user = bridges.shell.current_user()
    assert user is not None
    return read_settings(UserSettings, user.folder, name=user.settings.name)[0]


def test_an_app_setting_is_kept_and_the_snapshot_follows(bridges: Set) -> None:
    seen = told(bridges)
    assert act(bridges.settings, "set", scope="app", name="simulated", value=True)["ok"]
    assert bridges.context.settings.simulated is True
    saved = read_settings(AppSettings, bridges.context.folders.settings)[0]
    assert saved.simulated is True
    assert bridges.settings.snapshot["showSimulated"] is True and seen == [1]


def test_a_user_setting_is_kept_in_that_users_file(bridges: Set) -> None:
    bridges.shell.chooseUser(make_user(bridges, "a"))
    act(bridges.settings, "set", scope="user", name="theme", value="dark")
    assert user_settings(bridges).theme == "dark"
    assert bridges.shell.current_user().settings.theme == "dark"


def test_a_value_already_held_writes_and_tells_nothing(bridges: Set) -> None:
    make_user(bridges, "a")
    bridges.shell.chooseUser("a")
    files = [
        bridges.context.folders.settings / SETTINGS_FILE,
        bridges.shell.current_user().folder / SETTINGS_FILE,
    ]
    before = [file.read_bytes() for file in files]
    seen = told(bridges)
    act(bridges.settings, "set", scope="app", name="simulated", value=False)
    act(bridges.settings, "set", scope="user", name="theme", value="system")
    assert seen == [] and [file.read_bytes() for file in files] == before


def test_a_user_setting_with_no_user_is_not_written(bridges: Set) -> None:
    seen = told(bridges)
    failures = collect(bridges.settings)
    act(bridges.settings, "set", scope="user", name="theme", value="dark")
    assert seen == [] and failures == []


@pytest.mark.parametrize(
    ("scope", "name", "value"),
    [
        ("app", "simulated", "yes"),
        ("app", "theme", "dark"),  # a user's setting, not the computer's
        ("user", "simulated", True),  # the computer's setting, not a user's
        ("user", "theme", "purple"),
        ("app", "last_language", "not a code"),
        ("project", "theme", "dark"),
    ],
)
def test_a_setting_that_is_not_good_is_refused_and_nothing_changes(
    bridges: Set, scope: str, name: str, value: object
) -> None:
    make_user(bridges, "a")
    bridges.shell.chooseUser("a")
    before = bridges.context.settings, bridges.shell.current_user().settings
    seen = told(bridges)
    failures = collect(bridges.settings)
    act(bridges.settings, "set", scope=scope, name=name, value=value)
    assert [code for code, _ in failures] == ["invalid-value"]
    assert seen == []
    assert before == (bridges.context.settings, bridges.shell.current_user().settings)


def test_the_export_switches_are_on_without_a_user_and_follow_each_user(
    bridges: Set,
) -> None:
    def shown() -> tuple[bool, bool]:
        snapshot = bridges.settings.snapshot
        return snapshot["exportCsv"], snapshot["exportPng"]

    assert shown() == (True, True)
    act(bridges.settings, "setExport", kind="csv", value=False)  # no user: nothing
    assert shown() == (True, True)
    make_user(bridges, "a")
    make_user(bridges, "b")
    bridges.shell.chooseUser("a")
    assert act(bridges.settings, "setExport", kind="csv", value=False)["ok"]
    assert shown() == (False, True)
    assert user_settings(bridges).export_after_run == ("png",)
    seen = told(bridges)
    act(bridges.settings, "setExport", kind="csv", value=False)  # no change
    assert seen == []
    bridges.shell.chooseUser("b")
    assert shown() == (True, True) and seen == [1]
    bridges.shell.chooseUser("a")
    assert shown() == (False, True)
