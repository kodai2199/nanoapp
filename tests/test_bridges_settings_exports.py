"""The export switches in `Settings`: per user, in the settings (M6 step 8a)."""

from tests.bridges_support import Set
from tests.run_support import RunSet, open_project

pytest_plugins = ("tests.bridges_support", "tests.run_support")


def test_both_switches_are_on_by_default_and_follow_the_user(bridges: Set) -> None:
    assert bridges.settings.exportCsv and bridges.settings.exportPng
    bridges.users.create("a")
    bridges.shell.chooseUser("a")
    assert bridges.settings.exportCsv and bridges.settings.exportPng


def test_a_switch_is_saved_in_the_users_settings_and_tells_it(bridges: Set) -> None:
    bridges.users.create("a")
    bridges.shell.chooseUser("a")
    csv_told, png_told = [], []
    bridges.settings.exportCsvChanged.connect(lambda: csv_told.append(1))
    bridges.settings.exportPngChanged.connect(lambda: png_told.append(1))
    bridges.settings.exportCsv = False
    assert not bridges.settings.exportCsv and bridges.settings.exportPng
    assert csv_told == [1] and png_told == []
    saved = bridges.context.data_folder.user(bridges.shell.user).settings
    assert saved.export_after_run == ("png",)
    bridges.settings.exportPng = False
    bridges.settings.exportCsv = True
    assert bridges.context.data_folder.user(
        bridges.shell.user
    ).settings.export_after_run == ("csv",)
    bridges.settings.exportCsv = True  # no change: nothing told
    assert csv_told == [1, 1]


def test_each_user_has_their_own_switches(bridges: Set) -> None:
    bridges.users.create("a")
    bridges.users.create("b")
    bridges.shell.chooseUser("a")
    bridges.settings.exportPng = False
    told = []
    bridges.settings.exportPngChanged.connect(lambda: told.append(1))
    bridges.shell.chooseUser("b")
    assert bridges.settings.exportPng and told
    bridges.shell.chooseUser("a")
    assert not bridges.settings.exportPng


def test_without_a_user_nothing_is_written(bridges: Set) -> None:
    bridges.settings.exportCsv = False
    assert bridges.settings.exportCsv


def test_the_run_control_reads_the_switches_when_a_run_ends(run_set: RunSet) -> None:
    control = open_project(run_set)
    assert tuple(control.kwargs["exports"]()) == ("csv", "png")
    run_set.base.settings.exportCsv = False
    assert tuple(control.kwargs["exports"]()) == ("png",)
