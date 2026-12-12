"""`Runs.latest` (M6.5): the three newest runs of the open project, as the rows the list has, whatever
the list's filter, scope and selection are; it follows the project and the language."""

from __future__ import annotations

from tests.bridges_support import until
from tests.runs_support import stamp

pytest_plugins = ("tests.bridges_support", "tests.runs_support")


def latest_names(project) -> list[str]:
    return [row["name"] for row in project.runs.latest]


def wait_latest(project, names: list[str]) -> None:
    until(lambda: latest_names(project) == names, what=f"latest {names}")


def test_there_is_nothing_in_a_project_without_runs(rig) -> None:
    project = rig()
    project.settle()
    assert list(project.runs.latest) == []


def test_the_three_newest_come_first(rig) -> None:
    project = rig()
    for minute in range(5):
        project.run(f"r{minute}", name=f"run {minute}", started=stamp(minute))
    project.reload()
    wait_latest(project, ["run 4", "run 3", "run 2"])
    row = project.runs.latest[0]
    assert row["folder"] == str(project.project / "r4")
    assert {"experiment", "when", "outcome", "values", "sample"} <= set(row)
    assert list(project.runs.latest) == list(project.runs.rows)[:3]


def test_the_filter_and_the_scope_do_not_touch_it(rig) -> None:
    project = rig()
    for minute in range(4):
        project.run(f"r{minute}", name=f"run {minute}", started=stamp(minute))
    project.reload()
    wait_latest(project, ["run 3", "run 2", "run 1"])
    project.runs.filter = "run 0"
    project.runs.scope = "all"
    project.settle()
    assert latest_names(project) == ["run 3", "run 2", "run 1"]


def test_it_changes_when_a_run_is_added(rig) -> None:
    project = rig()
    project.run("a", name="first", started=stamp(1))
    project.reload()
    wait_latest(project, ["first"])
    seen: list[int] = []
    project.runs.latestChanged.connect(lambda: seen.append(1))
    project.run("b", name="second", started=stamp(2))
    project.reload()
    wait_latest(project, ["second", "first"])
    assert seen


def test_it_is_empty_when_the_project_is_left(rig) -> None:
    project = rig()
    project.run("a", name="first", started=stamp(1))
    project.reload()
    wait_latest(project, ["first"])
    project.bridges.shell.leaveProject()
    until(lambda: not project.runs.latest, what="latest emptied")
