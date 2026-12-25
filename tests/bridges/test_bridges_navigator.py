"""The navigator bridge: every decision of where the window is and what may open next."""

from __future__ import annotations

from typing import Any

import pytest

from nanoapp.bridges.navigator import Navigator
from tests.bridges_support import enter_project, settle, until
from tests.run_support import RunSet, open_project, ready
from tests.bridges.test_bridges_run_run import REF, going

pytest_plugins = ("tests.bridges_support", "tests.run_support")


@pytest.fixture
def nav(run_set: RunSet) -> Navigator:
    base = run_set.base
    return Navigator(
        run_set.context,
        base.shell,
        base.users,
        base.settings,
        base.instruments,
        run_set.run,
        run_set.experiments,
        run_set.runs,
    )


def opened(nav: Navigator) -> list[tuple[str, dict]]:
    seen: list[tuple[str, dict]] = []
    nav.opening.connect(lambda name, args: seen.append((name, dict(args))))
    return seen


def in_project(run_set: RunSet) -> None:
    open_project(run_set)


def open_page(run_set: RunSet) -> None:
    in_project(run_set)
    run_set.experiments.open(REF)
    until(lambda: run_set.run.experiment.get("ref") == REF, what="the form")


def test_the_screen_follows_user_project_and_section(
    nav: Navigator, run_set: RunSet
) -> None:
    assert (nav.screen, nav.inProject, nav.selecting) == ("start", False, False)
    run_set.users.create("a")
    run_set.users.create("b")
    assert (nav.screen, nav.selecting) == ("select", True)
    folder = run_set.users.users[0]["folder"]
    run_set.shell.chooseUser(folder)
    assert (nav.screen, nav.selecting) == ("start", False)
    in_project(run_set)
    assert (nav.screen, nav.inProject) == ("overview", True)
    for section in ("instruments", "runs", "experiments"):
        assert nav.chooseSection(section)
        assert nav.screen == section
    run_set.shell.leaveProject()
    until(lambda: not run_set.shell.project, what="the project to close")
    assert nav.screen == "start"


def test_the_experiment_page_shows_until_the_user_goes_back_to_the_list(
    nav: Navigator, run_set: RunSet
) -> None:
    open_page(run_set)
    assert (nav.screen, nav.showsExperimentPage) == ("experiment", True)
    assert nav.guidePage == "run"
    nav.closePage()
    assert (nav.screen, nav.showsExperimentPage) == ("experiments", False)
    assert nav.guidePage == "experiments"
    run_set.experiments.open(REF)  # opening one brings the page back
    assert nav.screen == "experiment"
    nav.closePage()
    run_set.runs.parametersWanted.emit(
        "plug:mod:exp", {"values": {}, "sample": "r"}
    )  # a past run's parameters too
    assert nav.screen == "experiment"


def test_a_sheet_opens_by_name_with_its_arguments_once(nav: Navigator) -> None:
    seen = opened(nav)
    assert nav.open("settings", {})
    assert nav.open("removeUser", {"folder": "a", "runs": 2})
    assert seen == [("settings", {}), ("removeUser", {"folder": "a", "runs": 2})]
    nav.shown("settings", True)
    assert not nav.open("settings", {})  # open already: not twice
    assert len(seen) == 2


def test_no_new_user_or_project_while_the_data_folder_cannot_be_used(
    nav: Navigator, run_set: RunSet
) -> None:
    run_set.users.create("a")
    run_set.shell.chooseUser(run_set.users.users[0]["folder"])
    seen = opened(nav)
    nav.blocked = True
    assert not nav.open("newUser", {})
    assert not nav.open("newProject", {})
    assert not nav.open("renameProject", {"path": "g"})
    assert nav.open("settings", {})  # the way out stays
    assert [name for name, _ in seen] == ["settings"]


def test_a_new_project_needs_a_user_and_no_open_project(
    nav: Navigator, run_set: RunSet
) -> None:
    seen = opened(nav)
    assert not nav.open("newProject", {})  # no user
    run_set.users.create("a")
    run_set.shell.chooseUser(run_set.users.users[0]["folder"])
    assert nav.open("newProject", {})
    nav.shown("newProject", False)
    in_project(run_set)
    assert not nav.open("newProject", {})
    assert not nav.open("renameProject", {"path": "g"})
    assert nav.open("newUser", {})
    assert [name for name, _ in seen] == ["newProject", "newUser"]


def test_back_steps_by_where_the_window_is(nav: Navigator, run_set: RunSet) -> None:
    assert nav.backStep() == ""  # nothing to go back to outside a project
    assert nav.sidebarStep() == ""
    open_page(run_set)
    assert nav.backStep() == "page"
    assert nav.sidebarStep() == "overview"
    nav.closePage()
    assert nav.backStep() == "overview"  # the list goes back to the overview
    nav.chooseSection("runs")
    assert nav.backStep() == "overview"
    nav.chooseSection("overview")
    assert nav.backStep() == "leave"
    assert nav.sidebarStep() == "leave"


def test_forward_redoes_a_back_from_the_page_to_the_list(
    nav: Navigator, run_set: RunSet
) -> None:
    assert nav.forwardStep() == ""  # nothing to redo
    open_page(run_set)
    assert nav.goBack() == "page"
    assert nav.screen == "experiments"
    assert nav.forwardStep() == "page"
    assert (nav.screen, run_set.run.experiment.get("ref")) == ("experiment", REF)
    assert nav.forwardStep() == ""


def test_forward_redoes_a_back_from_a_section_to_the_overview(
    nav: Navigator, run_set: RunSet
) -> None:
    in_project(run_set)
    nav.chooseSection("runs")
    assert nav.goBack() == "overview"
    assert nav.screen == "overview"
    assert nav.forwardStep() == "overview"
    assert nav.screen == "runs"
    assert nav.forwardStep() == ""


def test_two_backs_are_redone_in_reverse_order(nav: Navigator, run_set: RunSet) -> None:
    open_page(run_set)
    assert (nav.goBack(), nav.goBack()) == ("page", "overview")
    assert nav.screen == "overview"
    assert nav.forwardStep() == "overview"
    assert nav.screen == "experiments"  # the list
    assert nav.forwardStep() == "page"
    assert nav.screen == "experiment"


@pytest.mark.parametrize("move", ["section", "page", "showPage", "run", "leave"])
def test_any_other_move_forgets_what_back_undid(
    nav: Navigator, run_set: RunSet, move: str
) -> None:
    open_page(run_set)
    control = ready(run_set)
    assert nav.goBack() == "page"
    if move == "section":
        nav.chooseSection("instruments")
    elif move == "page":
        run_set.experiments.open(REF)
    elif move == "showPage":
        nav.showPage()
    elif move == "run":
        going(control, run_set)
    else:
        run_set.shell.leaveProject()
        until(lambda: not run_set.shell.project, what="the project close")
    settle()
    assert nav.forwardStep() == ""


def test_leaving_is_not_redone(nav: Navigator, run_set: RunSet) -> None:
    in_project(run_set)
    assert nav.backStep() == "leave"
    assert nav.goBack() == "leave"  # asks nothing of the stack
    assert nav.forwardStep() == ""


def test_leaving_goes_through_the_instruments_and_remembers_where_to(
    nav: Navigator, run_set: RunSet, monkeypatch: pytest.MonkeyPatch
) -> None:
    in_project(run_set)
    left: list[str] = []
    monkeypatch.setattr(
        run_set.instruments, "leave", lambda: left.append("instruments")
    )
    nav.leaveProject(True)
    assert (left, nav.toUsers) == (["instruments"], True)
    assert run_set.shell.project  # the instruments have not let go: the project stays
    nav.clearToUsers()
    assert not nav.toUsers
    nav.leaveProject(False)
    assert (left, nav.toUsers) == (["instruments", "instruments"], False)


def test_switching_user_needs_a_user_outside_a_project_and_no_slide(
    nav: Navigator, run_set: RunSet
) -> None:
    assert not nav.switchUser(False)  # nobody chosen
    run_set.users.create("a")
    run_set.shell.chooseUser(run_set.users.users[0]["folder"])
    assert not nav.switchUser(True)  # the projects are still sliding in
    assert run_set.shell.user
    assert nav.switchUser(False)
    assert run_set.shell.user == ""
    run_set.shell.chooseUser(run_set.users.users[0]["folder"])
    in_project(run_set)
    assert not nav.switchUser(False)  # in a project: Esc goes back instead


def test_a_user_picked_in_the_side_bar_is_chosen_unless_it_is_the_one_in_hand(
    nav: Navigator, run_set: RunSet
) -> None:
    run_set.users.create("a")
    run_set.users.create("b")
    first, second = (one["folder"] for one in run_set.users.users)
    assert not nav.chooseUser(first, True)
    assert run_set.shell.user == first
    assert nav.chooseUser(
        first, True
    )  # the same one, asked for its projects: move focus
    assert not nav.chooseUser(first, False)
    assert not nav.chooseUser(second, True)
    assert run_set.shell.user == second


def test_show_run_opens_the_experiment_the_run_came_from(
    nav: Navigator, run_set: RunSet
) -> None:
    nav.showRun()  # outside a project: nothing
    assert nav.screen == "start"
    open_page(run_set)
    nav.chooseSection("instruments")
    nav.closePage()
    nav.showRun()
    assert (run_set.shell.section, nav.screen) == ("experiments", "experiment")


def test_the_notice_shows_the_runs_of_a_project(
    nav: Navigator, run_set: RunSet
) -> None:
    path = enter_project(run_set.base, "g")
    assert not nav.showRunsOf("")
    assert nav.showRunsOf(path)
    assert (run_set.runs.scope, run_set.shell.section) == ("project", "runs")
    settle()
    assert nav.screen == "runs"
    assert not nav.showRunsOf("not/a/project")


def test_a_found_run_opens_in_all_projects(
    nav: Navigator, run_set: RunSet, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = enter_project(run_set.base, "g")
    opened_folders: list[Any] = []
    monkeypatch.setattr(run_set.runs, "open", opened_folders.append)
    nav.openRun(path, "/some/run")
    assert (run_set.runs.scope, run_set.shell.section) == ("all", "runs")
    assert opened_folders == ["/some/run"]
