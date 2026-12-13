"""`Settings.set`: the one way a setting is written, and the `changed` signal that follows it."""

import pytest
from nanoapp_core.settings import (
    SETTINGS_FILE,
    AppSettings,
    UserSettings,
    read_settings,
)

from tests.bridges_support import Set, collect

pytest_plugins = ("tests.bridges_support",)


def told(bridges: Set) -> list[tuple[str, str]]:
    seen: list[tuple[str, str]] = []
    bridges.settings.changed.connect(lambda scope, name: seen.append((scope, name)))
    return seen


def user_settings(bridges: Set) -> UserSettings:
    user = bridges.shell.current_user()
    assert user is not None
    return read_settings(UserSettings, user.folder, name=user.settings.name)[0]


def test_an_app_setting_is_kept_told_and_its_property_follows(bridges: Set) -> None:
    seen = told(bridges)
    shown: list[int] = []
    bridges.settings.showSimulatedChanged.connect(lambda: shown.append(1))
    bridges.settings.set("app", "simulated", True)
    assert bridges.context.settings.simulated is True
    saved = read_settings(AppSettings, bridges.context.folders.settings)[0]
    assert saved.simulated is True
    assert bridges.settings.showSimulated is True
    assert seen == [("app", "simulated")] and shown == [1]


def test_a_user_setting_is_kept_in_that_users_file(bridges: Set) -> None:
    folder = bridges.users.create("a")
    bridges.shell.chooseUser(folder)
    seen = told(bridges)
    bridges.settings.set("user", "theme", "dark")
    assert user_settings(bridges).theme == "dark"
    assert bridges.shell.current_user().settings.theme == "dark"
    assert seen == [("user", "theme")]


def test_a_value_already_held_writes_and_tells_nothing(bridges: Set) -> None:
    bridges.users.create("a")
    bridges.shell.chooseUser("a")
    files = [
        bridges.context.folders.settings / SETTINGS_FILE,
        bridges.shell.current_user().folder / SETTINGS_FILE,
    ]
    before = [file.read_bytes() for file in files]
    seen = told(bridges)
    bridges.settings.set("app", "simulated", False)
    bridges.settings.set("user", "theme", "system")
    assert seen == [] and [file.read_bytes() for file in files] == before


def test_a_user_setting_with_no_user_is_not_written(bridges: Set) -> None:
    seen = told(bridges)
    failures = collect(bridges.settings)
    bridges.settings.set("user", "theme", "dark")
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
    bridges.users.create("a")
    bridges.shell.chooseUser("a")
    before = bridges.context.settings, bridges.shell.current_user().settings
    seen = told(bridges)
    failures = collect(bridges.settings)
    bridges.settings.set(scope, name, value)
    assert [code for code, _ in failures] == ["invalid-value"]
    assert seen == []
    assert before == (
        bridges.context.settings,
        bridges.shell.current_user().settings,
    )


def test_an_export_setting_tells_only_the_switch_that_changed(bridges: Set) -> None:
    bridges.users.create("a")
    bridges.shell.chooseUser("a")
    csv: list[int] = []
    png: list[int] = []
    bridges.settings.exportCsvChanged.connect(lambda: csv.append(1))
    bridges.settings.exportPngChanged.connect(lambda: png.append(1))
    bridges.settings.set("user", "export_after_run", ("png",))
    assert (bridges.settings.exportCsv, bridges.settings.exportPng) == (False, True)
    assert csv == [1] and png == []
