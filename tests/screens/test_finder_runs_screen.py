"""The finder lists runs and opens one here (M6.1, F8 and Q4): its words and icon, Enter on a run
with no project open and with one open, the status line for the changes made on runs.
Driven by keys through `app.create` off-screen on temporary folders."""

from __future__ import annotations

from pathlib import Path

from nanoapp_core.datafolder import DataFolder

from tests.conftest import ShownApp
from tests.runs_support import make_record_run
from tests.screens.test_screens import Start, context, ctrl, keys, open_state

pytest_plugins = ("tests.bridges_support", "tests.runs_support")

GRAPHENE = "Graphene FETs"
TUBES = "Tubes"


def start(start_app: Start, tmp_path: Path) -> ShownApp:
    """Anna has two projects with a run each; the Graphene one is named, sampled and dated."""
    data = tmp_path / "data"
    data_folder = DataFolder(data)
    user = data_folder.create_user("Anna")
    data_folder.project_folder(user, GRAPHENE)
    data_folder.project_folder(user, TUBES)
    make_record_run(
        data / "Anna" / GRAPHENE / "r1",
        name="S12",
        sample="chip 3",
        experiment="Transfer curve",
        started="2026-05-21T10:00:00.000+00:00",
        ended="2026-05-21T10:00:30.000+00:00",
    )
    make_record_run(
        data / "Anna" / TUBES / "t1",
        name="Tube run",
        sample="CNT",
        experiment="",
        started="2026-04-01T10:00:00.000+00:00",
        ended="2026-04-01T10:00:30.000+00:00",
    )
    return start_app(context=context(tmp_path, data, "Anna"))


def results(app: ShownApp) -> list[dict]:
    return app.find("finder").property("results").toVariant()


def runs_of(app: ShownApp) -> list[dict]:
    return [row for row in results(app) if row["title"].startswith(("S12", "Tube"))]


def ask(app: ShownApp, text: str) -> None:
    Key, _ = keys()
    ctrl(app, Key.Key_F)
    app.wait_until(lambda: open_state(app, "finder"), "the finder")
    app.type(text)
    app.wait_until(lambda: len(runs_of(app)) > 0, f"a run for {text!r}")


def opened_folder(app: ShownApp) -> str:
    return app.bridges.runs.opened.get("folder", "")


def test_the_finder_names_runs_in_its_prompt_and_shows_them_with_a_run_icon_and_label(
    start_app: Start, tmp_path: Path
) -> None:
    app = start(start_app, tmp_path)
    ctrl(app, keys()[0].Key_F)
    app.wait_until(lambda: open_state(app, "finder"), "the finder")
    assert (
        app.find("finder").property("placeholderText")
        == "Find a user, a project, a run or a command"
    )
    app.type("s12")
    app.wait_until(lambda: len(runs_of(app)) == 1, "the run")
    row = runs_of(app)[0]
    assert row["title"] == "S12 · Transfer curve · chip 3"
    assert row["subtitle"].startswith(GRAPHENE)
    assert row["trailing"] == "run"
    assert row["iconName"] == "list"
    assert row["kind"] == "run"


def test_enter_on_a_run_with_no_project_open_opens_its_project_and_the_run_in_all_projects(
    start_app: Start, tmp_path: Path
) -> None:
    app = start(start_app, tmp_path)
    assert app.bridges.shell.project == ""
    ask(app, "s12")
    app.key(keys()[0].Key_Return)
    app.wait_until(lambda: not open_state(app, "finder"), "the finder closes")
    app.wait_until(lambda: app.bridges.shell.project == GRAPHENE, "the project opens")
    app.wait_until(lambda: app.bridges.shell.section == "runs", "the Runs section")
    assert app.bridges.runs.scope == "all"
    wanted = str(tmp_path / "data" / "Anna" / GRAPHENE / "r1")
    app.wait_until(lambda: opened_folder(app) == wanted, "the run opens")
    assert app.warnings == []


def test_enter_on_a_run_of_another_project_opens_it_here_without_leaving(
    start_app: Start, tmp_path: Path
) -> None:
    app = start(start_app, tmp_path)
    assert app.bridges.shell.chooseProject(TUBES)
    app.wait_until(lambda: app.bridges.shell.project == TUBES, "the project")
    ask(app, "s12")
    app.key(keys()[0].Key_Return)
    wanted = str(tmp_path / "data" / "Anna" / GRAPHENE / "r1")
    app.wait_until(lambda: opened_folder(app) == wanted, "the run opens here")
    assert app.bridges.shell.project == TUBES
    assert app.bridges.shell.section == "runs"
    assert app.bridges.runs.scope == "all"
    assert not open_state(app, "finder")


def test_a_command_and_a_project_still_go_as_before(
    start_app: Start, tmp_path: Path
) -> None:
    app = start(start_app, tmp_path)
    ask(app, "tube")
    rows = results(app)
    assert rows[0]["kind"] == "project" and rows[0]["trailing"] == "project"
    app.key(keys()[0].Key_Return)
    app.wait_until(lambda: app.bridges.shell.project == TUBES, "the project opens")
    assert app.bridges.shell.section != "runs"


def say_done(app: ShownApp, action: str, detail: str) -> str:
    app.bridges.runs.done.emit(action, detail)
    app.wait_until(lambda: app.find("statusNotice").isVisible(), f"the {action} notice")
    return app.find("statusNoticeText").property("text")


def test_each_change_on_runs_is_said_once_in_the_status_line(
    start_app: Start, tmp_path: Path
) -> None:
    app = start(start_app, tmp_path)
    assert say_done(app, "edit", "/x/r1") == "Details saved"
    assert not app.find("statusNoticeShow").isVisible()
    assert say_done(app, "move", f"3\t{TUBES}") == f"Moved 3 runs to {TUBES}"
    assert app.find("statusNoticeShow").isVisible()
    assert say_done(app, "move", f"1\t{TUBES}") == f"Moved 1 run to {TUBES}"
    assert say_done(app, "trash", "2") == "Moved 2 runs to the trash"
    assert say_done(app, "trash", "/x/r1") == "Moved 1 run to the trash"
    assert not app.find("statusNoticeShow").isVisible()
    assert (
        say_done(app, "setNotes", "/x/r1") == "Moved 1 run to the trash"
    )  # no new line
    assert app.warnings == []


def test_show_in_the_notice_opens_the_runs_of_that_project(
    start_app: Start, tmp_path: Path
) -> None:
    app = start(start_app, tmp_path)
    say_done(app, "move", f"2\t{TUBES}")
    app.click(app.find("statusNoticeShow"))
    app.wait_until(lambda: app.bridges.shell.project == TUBES, "the project")
    app.wait_until(lambda: app.bridges.shell.section == "runs", "the Runs section")
    assert app.bridges.runs.scope == "project"
    assert not app.find("statusNotice").isVisible()
