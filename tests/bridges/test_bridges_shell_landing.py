"""`Shell.landing`: where a project opens, per user (M6.5, O7 and Q1)."""

import pytest
from nanoapp_core.datafolder import DataFolder
from nanoapp_core.settings import LANDINGS, SETTINGS_FILE

from nanoapp.bridges.shell import Shell
from tests.bridges_support import Set, act, collect, make_project, watch
from tests.bridges_support import make_user

pytest_plugins = ("tests.bridges_support",)


@pytest.fixture
def user(bridges: Set) -> str:
    """A user chosen, in no project."""
    folder = make_user(bridges, "u")
    assert act(bridges.shell, "chooseUser", folder=folder)["ok"]
    return folder


def open_project(bridges: Set, path: str) -> str:
    """Leave any project, open ``path`` (made if new); the section it opens on."""
    bridges.shell.leaveProject()
    if path not in bridges.context.data_folder.projects(bridges.shell.current_user()):
        path = make_project(bridges, path)
    assert act(bridges.shell, "chooseProject", path=path)["ok"]
    return bridges.shell.section


def test_a_new_user_lands_on_the_overview(bridges: Set, user: str) -> None:
    assert bridges.shell.snapshot["landing"] == "overview"
    assert open_project(bridges, "g") == "overview"


def test_no_user_lands_on_the_overview(bridges: Set) -> None:
    assert bridges.shell.snapshot["landing"] == "overview"


@pytest.mark.parametrize("landing", ["overview", "bench", "experiments", "runs"])
def test_a_project_opens_on_the_chosen_section(
    bridges: Set, user: str, landing: str
) -> None:
    assert act(bridges.shell, "setLanding", value=landing)["ok"]
    assert bridges.shell.snapshot["landing"] == landing
    assert open_project(bridges, "g") == landing
    # Opening another project, from this one, lands there as well.
    assert act(bridges.shell, "setSection", name="overview")["ok"]
    assert open_project(bridges, "h") == landing


def test_the_change_is_told_once_and_the_section_follows_at_the_next_opening(
    bridges: Set, user: str
) -> None:
    seen = watch(bridges.shell, "landing")
    assert act(bridges.shell, "setLanding", value="runs")["ok"]
    assert act(bridges.shell, "setLanding", value="runs")["ok"]
    assert seen == ["runs"]
    assert bridges.shell.section == "overview"  # no project open: nothing moved


def test_last_is_the_section_the_user_was_in_when_they_left(
    bridges: Set, user: str
) -> None:
    assert act(bridges.shell, "setLanding", value="last")["ok"]
    assert open_project(bridges, "g") == "overview"  # none left yet
    assert act(bridges.shell, "setSection", name="runs")["ok"]
    assert open_project(bridges, "h") == "runs"
    assert act(bridges.shell, "setSection", name="experiments")["ok"]
    bridges.shell.leaveProject()
    assert bridges.shell.section == "overview"
    assert open_project(bridges, "g") == "experiments"


def test_last_is_kept_for_each_user_and_not_after_a_restart(
    bridges: Set, user: str
) -> None:
    shell = bridges.shell
    assert shell.setLanding("last")
    assert open_project(bridges, "g") == "overview"
    assert shell.setSection("runs")
    shell.leaveProject()
    other = make_user(bridges, "v")
    assert shell.chooseUser(other)
    assert shell.setLanding("last")
    assert (
        open_project(bridges, "g") == "overview"
    )  # the first user's memory is not this one's
    assert shell.setSection("bench")
    shell.leaveProject()
    assert shell.chooseUser(user)
    assert open_project(bridges, "g") == "runs"
    assert shell.chooseUser(other)
    assert open_project(bridges, "g") == "bench"
    # A restart: a new bridge on the same folder remembers the choice, not the section.
    restarted = Shell(bridges.context)
    assert restarted.chooseUser(user)
    assert restarted.snapshot["landing"] == "last"
    assert restarted.chooseProject("g")
    assert restarted.section == "overview"


def test_another_value_is_refused_and_changes_nothing(bridges: Set, user: str) -> None:
    shell = bridges.shell
    assert act(shell, "setLanding", value="bench")["ok"]
    failures = collect(shell)
    for value in ("", "Bench", "settings", "bench ", "last "):
        assert not act(shell, "setLanding", value=value)["ok"]
    assert shell.snapshot["landing"] == "bench"
    assert [code for code, _ in failures] == ["invalid-value"] * 5
    assert set(LANDINGS) == {"overview", "bench", "experiments", "runs", "last"}


def test_it_is_saved_in_the_users_settings_and_only_theirs(
    bridges: Set, user: str
) -> None:
    other = make_user(bridges, "v")
    assert act(bridges.shell, "setLanding", value="experiments")["ok"]
    data = DataFolder(bridges.context.data_folder.path)
    assert data.user(user).settings.landing == "experiments"
    assert data.user(other).settings.landing == "overview"
    assert (bridges.context.data_folder.path / user / SETTINGS_FILE).is_file()
    assert act(bridges.shell, "chooseUser", folder=other)["ok"]
    assert bridges.shell.snapshot["landing"] == "overview"
    assert act(bridges.shell, "chooseUser", folder=user)["ok"]
    assert bridges.shell.snapshot["landing"] == "experiments"
    restarted = Shell(bridges.context)
    assert restarted.chooseUser(user)
    assert restarted.snapshot["landing"] == "experiments"


def test_with_no_user_nothing_is_saved(bridges: Set) -> None:
    assert act(bridges.shell, "setLanding", value="bench")[
        "ok"
    ]  # told, and nothing kept
    assert bridges.shell.snapshot["landing"] == "overview"
    assert not bridges.context.folders.settings.exists()
