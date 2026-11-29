"""`Shell.section`: Bench, Experiments or Runs of the open group (M6 step 7a)."""

import pytest

from tests.bridges_support import Set, collect, make_group

pytest_plugins = ("tests.bridges_support",)


@pytest.fixture
def inside(bridges: Set) -> Set:
    """A user and a group chosen."""
    assert bridges.shell.chooseUser(bridges.users.create("u"))
    assert bridges.shell.chooseGroup(make_group(bridges, "g"))
    return bridges


def test_it_starts_at_the_bench(bridges: Set) -> None:
    assert bridges.shell.section == "bench"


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
    assert shell.setSection("runs")
    for name in ("", "Runs", "settings", "bench "):
        assert not shell.setSection(name)
    assert shell.section == "runs"
    assert [code for code, _ in failures] == ["invalid"] * 4


def test_opening_or_leaving_a_group_goes_back_to_the_bench(inside: Set) -> None:
    shell = inside.shell
    assert shell.setSection("runs")
    shell.leaveGroup()
    assert shell.section == "bench"
    assert shell.setSection("experiments")  # no group: still a name of a section
    assert shell.chooseGroup(make_group(inside, "h"))
    assert shell.section == "bench"
    assert shell.setSection("runs")
    assert shell.chooseGroup(make_group(inside, "i"))  # from one group to another
    assert shell.section == "bench"


def test_a_change_of_group_tells_the_section_changed_only_when_it_was_not_the_bench(
    inside: Set,
) -> None:
    shell = inside.shell
    seen: list[str] = []
    shell.sectionChanged.connect(lambda: seen.append(shell.section))
    shell.leaveGroup()
    assert seen == []
    assert shell.chooseGroup(make_group(inside, "h"))
    assert shell.setSection("runs")
    shell.leaveGroup()
    assert seen == ["runs", "bench"]


def test_changing_section_leaves_the_live_bench_alone(inside: Set) -> None:
    shell, group = inside.shell, inside.shell.group
    changes: list[str] = []
    shell.groupChanged.connect(lambda: changes.append("group"))
    assert shell.setSection("runs") and shell.setSection("bench")
    assert changes == [] and shell.group == group
