"""`Shell.landing`: where a project opens, per user (M6.5, O7 and Q1)."""

import pytest
from nanoapp_core.datafolder import DataFolder
from nanoapp_core.settings import LANDINGS, SETTINGS_FILE

from nanoapp.bridges.shell import Shell
from tests.bridges_support import Set, collect, make_project

pytest_plugins = ("tests.bridges_support",)


@pytest.fixture
def user(bridges: Set) -> str:
    """A user chosen, in no project."""
    folder = bridges.users.create("u")
    assert bridges.shell.chooseUser(folder)
    return folder


def open_project(bridges: Set, path: str) -> str:
    """Leave any project, open ``path`` (made if new); the section it opens on."""
    bridges.shell.leaveProject()
    if path not in bridges.context.data_folder.projects(bridges.shell.current_user()):
        path = make_project(bridges, path)
    assert bridges.shell.chooseProject(path)
    return bridges.shell.section


def test_a_new_user_lands_on_the_overview(bridges: Set, user: str) -> None:
    assert bridges.shell.landing == "overview"
    assert open_project(bridges, "g") == "overview"


def test_no_user_lands_on_the_overview(bridges: Set) -> None:
    assert bridges.shell.landing == "overview"


@pytest.mark.parametrize("landing", ["overview", "bench", "experiments", "runs"])
def test_a_project_opens_on_the_chosen_section(
    bridges: Set, user: str, landing: str
) -> None:
    assert bridges.shell.setLanding(landing)
    assert bridges.shell.landing == landing
    assert open_project(bridges, "g") == landing
    # Opening another project, from this one, lands there as well.
    assert bridges.shell.setSection("overview")
    assert open_project(bridges, "h") == landing


def test_the_change_is_told_once_and_the_section_follows_at_the_next_opening(
    bridges: Set, user: str
) -> None:
    seen: list[str] = []
    bridges.shell.landingChanged.connect(lambda: seen.append(bridges.shell.landing))
    assert bridges.shell.setLanding("runs")
    assert bridges.shell.setLanding("runs")
    assert seen == ["runs"]
    assert bridges.shell.section == "overview"  # no project open: nothing moved


def test_last_is_the_section_the_user_was_in_when_they_left(
    bridges: Set, user: str
) -> None:
    assert bridges.shell.setLanding("last")
    assert open_project(bridges, "g") == "overview"  # none left yet
    assert bridges.shell.setSection("runs")
    assert open_project(bridges, "h") == "runs"
    assert bridges.shell.setSection("experiments")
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
    other = bridges.users.create("v")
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
    assert restarted.landing == "last"
    assert restarted.chooseProject("g")
    assert restarted.section == "overview"


def test_another_value_is_refused_and_changes_nothing(bridges: Set, user: str) -> None:
    shell = bridges.shell
    assert shell.setLanding("bench")
    failures = collect(shell)
    for value in ("", "Bench", "settings", "bench ", "last "):
        assert not shell.setLanding(value)
    assert shell.landing == "bench"
    assert [code for code, _ in failures] == ["invalid-value"] * 5
    assert set(LANDINGS) == {"overview", "bench", "experiments", "runs", "last"}


def test_it_is_saved_in_the_users_settings_and_only_theirs(
    bridges: Set, user: str
) -> None:
    other = bridges.users.create("v")
    assert bridges.shell.setLanding("experiments")
    data = DataFolder(bridges.context.data_folder.path)
    assert data.user(user).settings.landing == "experiments"
    assert data.user(other).settings.landing == "overview"
    assert (bridges.context.data_folder.path / user / SETTINGS_FILE).is_file()
    assert bridges.shell.chooseUser(other)
    assert bridges.shell.landing == "overview"
    assert bridges.shell.chooseUser(user)
    assert bridges.shell.landing == "experiments"
    restarted = Shell(bridges.context)
    assert restarted.chooseUser(user)
    assert restarted.landing == "experiments"


def test_with_no_user_nothing_is_saved(bridges: Set) -> None:
    assert not bridges.shell.setLanding("bench")
    assert bridges.shell.landing == "overview"
