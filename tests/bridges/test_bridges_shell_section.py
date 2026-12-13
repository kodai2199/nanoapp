"""`Shell.section`: Overview, Bench, Experiments or Runs of the open project (M6 step 7a)."""

import pytest

from tests.bridges_support import Set, act, collect, make_project
from tests.bridges_support import make_user

pytest_plugins = ("tests.bridges_support",)


@pytest.fixture
def inside(bridges: Set) -> Set:
    """A user and a project chosen."""
    assert bridges.shell.chooseUser(make_user(bridges, "u"))
    assert bridges.shell.chooseProject(make_project(bridges, "g"))
    return bridges


def test_it_starts_at_the_overview(bridges: Set) -> None:
    assert bridges.shell.section == "overview"


def test_each_section_can_be_chosen_and_the_change_is_told_once(inside: Set) -> None:
    shell = inside.shell
    seen: list[str] = []
    shell.sectionChanged.connect(lambda: seen.append(shell.section))
    for name in ("experiments", "runs", "runs", "bench"):
        assert shell.setSection(name)
        assert shell.section == name
    assert seen == [
        "experiments",
        "runs",
        "bench",
    ]  # choosing the same one says nothing


def test_another_name_is_refused_and_changes_nothing(inside: Set) -> None:
    shell = inside.shell
    failures = collect(shell)
    assert act(shell, "setSection", name="runs")["ok"]
    for name in ("", "Runs", "settings", "bench "):
        assert not act(shell, "setSection", name=name)["ok"]
    assert shell.section == "runs"
    assert [code for code, _ in failures] == ["invalid-value"] * 4


def test_opening_or_leaving_a_project_goes_back_to_the_overview(inside: Set) -> None:
    shell = inside.shell
    assert shell.setSection("runs")
    shell.leaveProject()
    assert shell.section == "overview"
    assert shell.setSection("experiments")  # no project: still a name of a section
    assert shell.chooseProject(make_project(inside, "h"))
    assert shell.section == "overview"
    assert shell.setSection("runs")
    assert shell.chooseProject(make_project(inside, "i"))  # from one project to another
    assert shell.section == "overview"


def test_a_change_of_project_tells_the_section_changed_only_when_it_was_not_the_overview(
    inside: Set,
) -> None:
    shell = inside.shell
    seen: list[str] = []
    shell.sectionChanged.connect(lambda: seen.append(shell.section))
    shell.leaveProject()
    assert seen == []
    assert shell.chooseProject(make_project(inside, "h"))
    assert shell.setSection("runs")
    shell.leaveProject()
    assert seen == ["runs", "overview"]


def test_changing_section_leaves_the_live_bench_alone(inside: Set) -> None:
    shell, project = inside.shell, inside.shell.project
    changes: list[str] = []
    shell.projectChanged.connect(lambda: changes.append("project"))
    assert shell.setSection("runs") and shell.setSection("bench")
    assert changes == [] and shell.project == project
