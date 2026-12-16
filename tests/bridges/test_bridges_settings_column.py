"""The column's share in `Settings`: per user, kept in the user's settings."""

from tests.bridges_support import Set

pytest_plugins = ("tests.bridges_support", "tests.run_support")


def _saved(bridges: Set) -> float:
    return bridges.context.data_folder.user(bridges.shell.user).settings.column_share


def test_the_share_is_saved_cut_to_its_range_and_tells_it(bridges: Set) -> None:
    bridges.users.create("a")
    bridges.shell.chooseUser("a")
    told = []
    bridges.settings.columnShareChanged.connect(lambda: told.append(1))
    assert bridges.settings.columnShare == 0
    bridges.settings.setColumnShare(0.5)
    assert bridges.settings.columnShare == 0.5 and _saved(bridges) == 0.5
    assert told == [1]
    bridges.settings.setColumnShare(7)
    assert bridges.settings.columnShare == 1.0
    bridges.settings.setColumnShare(0.1)
    assert bridges.settings.columnShare == 0.3 and _saved(bridges) == 0.3
    bridges.settings.setColumnShare(-2)  # not set: the screen's default
    assert bridges.settings.columnShare == 0 and _saved(bridges) == 0
    bridges.settings.setColumnShare(0)  # no change: nothing told
    assert told == [1, 1, 1, 1]


def test_each_user_has_their_own_share(bridges: Set) -> None:
    bridges.users.create("a")
    bridges.users.create("b")
    bridges.shell.chooseUser("a")
    bridges.settings.setColumnShare(0.4)
    told = []
    bridges.settings.columnShareChanged.connect(lambda: told.append(1))
    bridges.shell.chooseUser("b")
    assert bridges.settings.columnShare == 0 and told
    bridges.shell.chooseUser("a")
    assert bridges.settings.columnShare == 0.4


def test_without_a_user_nothing_is_kept(bridges: Set) -> None:
    bridges.settings.setColumnShare(0.4)
    assert bridges.settings.columnShare == 0
