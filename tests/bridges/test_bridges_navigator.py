"""The navigator bridge: every decision of where the window is and what may open next."""

from __future__ import annotations

from typing import Any

import pytest

from nanoapp.bridges.navigator import Navigator
from tests.bridges_support import collect, enter_project, settle, until
from tests.run_support import RunSet, open_project
from tests.bridges.test_bridges_run_run import REF
from tests.bridges_support import make_user

pytest_plugins = ("tests.bridges_support", "tests.run_support")


@pytest.fixture
def nav(run_set: RunSet) -> Navigator:
    base = run_set.base
    return Navigator(
        run_set.context,
        base.shell,
        base.users,
        base.settings,
        base.bench,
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


# Which screen shows.


def test_the_screen_follows_user_project_and_section(
    nav: Navigator, run_set: RunSet
) -> None:
    assert (nav.screen, nav.inProject, nav.selecting) == ("start", False, False)
    make_user(run_set, "a")
    make_user(run_set, "b")
    assert (nav.screen, nav.selecting) == ("select", True)
    folder = run_set.users.snapshot["users"][0]["folder"]
    run_set.shell.chooseUser(folder)
    assert (nav.screen, nav.selecting) == ("start", False)
    in_project(run_set)
    assert (nav.screen, nav.inProject) == ("overview", True)
    for section in ("bench", "runs", "experiments"):
        assert nav.chooseSection(section)
        assert nav.screen == section
    run_set.shell.leaveProject()
    until(lambda: not run_set.shell.project, what="the project to close")
    assert nav.screen == "start"


def test_a_section_that_is_none_is_refused(nav: Navigator, run_set: RunSet) -> None:
    seen = collect(nav)
    in_project(run_set)
    assert not nav.chooseSection("nowhere")
    assert seen == [("invalid-value", {"value": "nowhere"})]
    assert nav.screen == "overview"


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
        "plug:mod:exp", {}, "r", {}
    )  # a past run's parameters too
    assert nav.screen == "experiment"


# What may open.


def test_a_sheet_opens_by_name_with_its_arguments_once(nav: Navigator) -> None:
    seen = opened(nav)
    assert nav.open("settings", {})
    assert nav.open("removeUser", {"folder": "a", "runs": 2})
    assert seen == [("settings", {}), ("removeUser", {"folder": "a", "runs": 2})]
    nav.shown("settings", True)
    assert not nav.open("settings", {})  # open already: not twice
    assert len(seen) == 2


def test_an_unknown_name_is_refused(nav: Navigator) -> None:
    seen = collect(nav)
    assert not nav.open("nowhere", {})
    assert seen == [("invalid-value", {"value": "nowhere"})]


def test_sheets_in_the_order_they_opened_and_whether_any_is_open(
    nav: Navigator,
) -> None:
    assert (list(nav.sheets), nav.overlayOpen) == ([], False)
    nav.shown("settings", True)
    nav.shown("finder", True)
    assert (list(nav.sheets), nav.overlayOpen) == (["settings", "finder"], True)
    nav.shown("settings", False)
    assert (list(nav.sheets), nav.overlayOpen) == (["finder"], True)
    nav.shown("finder", False)
    assert (list(nav.sheets), nav.overlayOpen) == ([], False)


def test_the_guide_page_is_settings_while_settings_is_open(
    nav: Navigator, run_set: RunSet
) -> None:
    assert nav.guidePage == "start"
    in_project(run_set)
    assert nav.guidePage == "overview"
    nav.chooseSection("bench")
    assert nav.guidePage == "bench"
    nav.shown("settings", True)
    assert nav.guidePage == "settings"
    nav.shown("settings", False)
    assert nav.guidePage == "bench"


def test_no_new_user_or_project_while_the_data_folder_cannot_be_used(
    nav: Navigator, run_set: RunSet
) -> None:
    make_user(run_set, "a")
    run_set.shell.chooseUser(run_set.users.snapshot["users"][0]["folder"])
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
    make_user(run_set, "a")
    run_set.shell.chooseUser(run_set.users.snapshot["users"][0]["folder"])
    assert nav.open("newProject", {})
    nav.shown("newProject", False)
    in_project(run_set)
    assert not nav.open("newProject", {})
    assert not nav.open("renameProject", {"path": "g"})
    assert nav.open("newUser", {})
    assert [name for name, _ in seen] == ["newProject", "newUser"]


# Back.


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


# Leaving.


def test_leaving_goes_through_the_bench_and_remembers_where_to(
    nav: Navigator, run_set: RunSet, monkeypatch: pytest.MonkeyPatch
) -> None:
    in_project(run_set)
    left: list[str] = []
    monkeypatch.setattr(run_set.bench, "leave", lambda: left.append("bench"))
    nav.leaveProject(True)
    assert (left, nav.toUsers) == (["bench"], True)
    assert run_set.shell.project  # the bench has not let go: the project stays
    nav.clearToUsers()
    assert not nav.toUsers
    nav.leaveProject(False)
    assert (left, nav.toUsers) == (["bench", "bench"], False)


def test_the_users_ask_is_forgotten_once_a_project_opens(
    nav: Navigator, run_set: RunSet
) -> None:
    nav.toUsers = True
    in_project(run_set)
    assert not nav.toUsers


def test_switching_user_needs_a_user_outside_a_project_and_no_slide(
    nav: Navigator, run_set: RunSet
) -> None:
    assert not nav.switchUser(False)  # nobody chosen
    make_user(run_set, "a")
    run_set.shell.chooseUser(run_set.users.snapshot["users"][0]["folder"])
    assert not nav.switchUser(True)  # the projects are still sliding in
    assert run_set.shell.user
    assert nav.switchUser(False)
    assert run_set.shell.user == ""
    run_set.shell.chooseUser(run_set.users.snapshot["users"][0]["folder"])
    in_project(run_set)
    assert not nav.switchUser(False)  # in a project: Esc goes back instead


def test_a_user_picked_in_the_side_bar_is_chosen_unless_it_is_the_one_in_hand(
    nav: Navigator, run_set: RunSet
) -> None:
    make_user(run_set, "a")
    make_user(run_set, "b")
    first, second = (one["folder"] for one in run_set.users.snapshot["users"])
    assert not nav.chooseUser(first, True)
    assert run_set.shell.user == first
    assert nav.chooseUser(
        first, True
    )  # the same one, asked for its projects: move focus
    assert not nav.chooseUser(first, False)
    assert not nav.chooseUser(second, True)
    assert run_set.shell.user == second


# Going to runs.


def test_show_run_opens_the_experiment_the_run_came_from(
    nav: Navigator, run_set: RunSet
) -> None:
    nav.showRun()  # outside a project: nothing
    assert nav.screen == "start"
    open_page(run_set)
    nav.chooseSection("bench")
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


def test_show_page_brings_the_page_back_from_any_section(
    nav: Navigator, run_set: RunSet
) -> None:
    open_page(run_set)
    nav.chooseSection("bench")
    nav.closePage()
    nav.showPage()
    assert (run_set.shell.section, nav.screen) == ("experiments", "experiment")
