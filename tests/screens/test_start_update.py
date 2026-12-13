"""The update line and the note of the last update on the start screen (M7 step 6c-2; spec F, R8, R9).

The app runs off-screen on temporary folders. The Updates bridge is given a release by hand and its
outside parts are fakes: no network, no hand-over started, the app never quits.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from nanoapp_core import updates as core_updates
from PySide6.QtCore import QObject
from nanoapp_core.names import SystemFolders
from nanoapp_core.problems import Problem
from nanoapp_core.settings import AppSettings

from nanoapp.bridges import AppContext
from nanoapp.bridges import updates as updates_module
from nanoapp.bridges.base import said
from tests.conftest import ShownApp

Start = Callable[..., ShownApp]

RELEASE = {"version": "0.8.0", "tag": "v0.8.0", "url": "https://example.org/v0.8.0"}


class Outside:
    """What the bridge does outside the app, recorded."""

    def __init__(self, tmp_path: Path) -> None:
        self.started: list[Path] = []
        self.quit: list[int] = []
        self.urls: list[str] = []
        self.tmp = tmp_path

    def fetch_text(self, url: str) -> str:
        if url.endswith("/install-requirements.txt"):
            return "".join(
                f"{name} @ https://example.org/{name}-1.0-py3-none-any.whl\n"
                for name in ("nanoapp", "nanoapp-core", "nanoapp-sdk")
            )
        return "pkg==1\n"

    def attach(self, bridge: Any) -> None:
        bridge.fetch_text = self.fetch_text
        bridge.starter = self.started.append
        bridge.quitter = lambda: self.quit.append(1)
        bridge.find_uv = lambda: "/fake/uv"
        bridge.work_folder = lambda: self.tmp / "update-work"


@pytest.fixture
def outside(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Outside:
    made = Outside(tmp_path)
    monkeypatch.setattr(
        updates_module, "open_url", lambda url: made.urls.append(url) or True
    )
    return made


@pytest.fixture
def install_kind(monkeypatch: pytest.MonkeyPatch) -> Callable[[str], None]:
    """Make the next app think it was installed as `kind` (`how` is read once, at the bridge's start)."""

    def use(kind: str) -> None:
        monkeypatch.setattr(
            core_updates, "read_install", lambda prefix: core_updates.Install(kind)
        )

    return use


@pytest.fixture
def make_app(
    start_app: Start, tmp_path: Path, outside: Outside
) -> Callable[[], ShownApp]:
    """Start the app on the start screen with a user, and nothing asked at start-up (the check is off)."""

    def make() -> ShownApp:
        from tests.screens.test_screens import populate

        populate(tmp_path / "data")
        folders = SystemFolders(tmp_path / "cfg", tmp_path / "logs", tmp_path / "docs")
        settings = AppSettings(
            data_folder=tmp_path / "data", last_user="Alice", update_check=False
        )
        shown = start_app(context=AppContext(folders, settings))
        outside.attach(shown.bridges.updates)
        return shown

    return make


@pytest.fixture
def app(make_app: Callable[[], ShownApp]) -> ShownApp:
    return make_app()


def offer(app: ShownApp) -> Any:
    bridge = app.bridges.updates
    bridge._set_available(dict(RELEASE))
    app.wait_until(lambda: app.find("updateBanner").property("visible"), "the line")
    return bridge


def shown(app: ShownApp, name: str) -> bool:
    return bool(app.find(name).property("visible"))


def test_nothing_is_shown_while_no_update_is_out(app: ShownApp) -> None:
    for name in ("updateLine", "updateBanner", "updateOutcome", "updateMessage"):
        assert not shown(app, name)


def test_the_line_names_both_versions_and_has_three_buttons(app: ShownApp) -> None:
    offer(app)
    version = app.bridges.shell.version
    assert (
        app.find("updateText").property("text")
        == f"NanoApp 0.8.0 is out. You have {version}."
    )
    assert app.find("updateButton").property("text") == "Update"
    assert app.find("updateNews").property("text") == "What is new"
    assert app.find("updateDismiss").property("label")
    assert app.find("updateButton").property("enabled")
    assert app.warnings == []


def test_what_is_new_opens_the_releases_page(app: ShownApp, outside: Outside) -> None:
    offer(app)
    app.click(app.find("updateNews"))
    assert outside.urls == [RELEASE["url"]]


def test_the_cross_hides_the_line_until_a_newer_release(
    app: ShownApp, tmp_path: Path
) -> None:
    offer(app)
    app.click(app.find("updateDismiss"))
    app.wait_until(lambda: not shown(app, "updateBanner"), "the line to go")
    assert app.bridges.updates.available == {}
    assert (tmp_path / "cfg" / "update.json").is_file()


def test_update_prepares_then_asks_to_leave_then_starts_and_quits(
    app: ShownApp, outside: Outside
) -> None:
    offer(app)
    app.click(app.find("updateButton"))
    app.wait_until(lambda: outside.quit, "the app to be asked to quit")
    (script,) = outside.started
    assert script.is_file() and outside.started == [script]


def test_update_is_off_while_a_run_goes_with_the_reason_and_does_nothing(
    app: ShownApp, outside: Outside
) -> None:
    offer(app)
    app.bridges.run._set(busy=True)
    app.wait_until(lambda: not app.find("updateButton").property("enabled"), "off")
    assert app.find("updateReason").property("text")
    app.click(app.find("updateButton"))
    assert not app.bridges.updates.busy and outside.started == []
    app.bridges.run._set(busy=False)
    app.wait_until(lambda: app.find("updateButton").property("enabled"), "on again")


def test_update_is_off_while_the_queue_is_on(app: ShownApp) -> None:
    offer(app)
    app.bridges.queue.assign(on=True)
    app.wait_until(lambda: not app.find("updateButton").property("enabled"), "off")


def test_a_stay_at_the_leaving_question_forgets_the_prepared_update(
    app: ShownApp, outside: Outside
) -> None:
    bridge = offer(app)
    bridge._script = Path("prepared.sh")
    run = app.bridges.run
    run._set(
        leaveFacts={"running": True, "title": "Run", "waiting": 0, "queueOn": False},
        leaving="asking",
    )
    app.wait_until(lambda: app.find("leavingStay").property("visible"), "the sheet")
    app.click(app.find("leavingStay"))
    app.wait_until(lambda: run.leaving == "", "the question to end")
    assert bridge._script is None and outside.started == [] and outside.quit == []


def test_the_keyboard_reaches_every_button_of_the_line(app: ShownApp) -> None:
    offer(app)
    app.find("switchUserButton").forceActiveFocus()  # the stop before the line
    app.settle()
    names = []
    for _ in range(3):
        app.tab()
        names.append(app.focus_name())
    assert names == ["updateButton", "updateNews", "updateDismiss"]
    app.tab()  # on from the cross: the find field of the projects
    assert app.focus_name() not in names


@pytest.mark.parametrize(("kind", "how"), [("zip", "page"), ("brew", "command")])
def test_an_install_that_cannot_update_itself_shows_the_page_or_the_command(
    install_kind: Callable[[str], None],
    make_app: Callable[[], ShownApp],
    outside: Outside,
    kind: str,
    how: str,
) -> None:
    install_kind(kind)
    app = make_app()
    assert app.bridges.updates.how == how
    offer(app)
    if how == "page":
        assert app.find("updateButton").property("text") == "Download"
        app.click(app.find("updateButton"))
        assert outside.urls == [RELEASE["url"]] and outside.started == []
    else:
        assert not shown(app, "updateButton")
        assert shown(app, "updateCommand")
        assert app.find("updateCommand").property("text") == "brew upgrade nanoapp"


def test_a_refusal_is_worded_under_the_line(app: ShownApp) -> None:
    bridge = offer(app)
    bridge.refusedProblem.emit("update", said(Problem("not-prepared")))
    app.wait_until(lambda: shown(app, "updateMessage"), "the refusal")
    assert "Press Update again" in app.find("updateMessage").property("text")


def test_a_cross_that_cannot_save_says_why_under_the_line(
    app: ShownApp, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse_to_write(path: Path, version: str) -> None:
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(core_updates, "dismiss", refuse_to_write)
    offer(app)
    app.click(app.find("updateDismiss"))
    app.wait_until(lambda: shown(app, "updateMessage"), "the refusal")
    assert "Permission denied" in app.find("updateMessage").property("text")
    assert shown(app, "updateBanner")


# --- the note of the last update ---------------------------------------------------------------


def note(app: ShownApp, tmp_path: Path, outcome: str, log: str = "") -> str:
    logs = tmp_path / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    (logs / "update-outcome.txt").write_text(outcome)
    if log:
        (logs / "update.log").write_text(log)
    app.bridges.updates.start()
    app.wait_until(lambda: shown(app, "updateOutcome"), "the note")
    return str(app.find("updateOutcome").property("text"))


def test_an_update_that_went_through_says_so(app: ShownApp, tmp_path: Path) -> None:
    assert note(app, tmp_path, "ok 0.8.0\n") == "Updated to 0.8.0."
    assert not app.find("updateShowLog").property("visible")


def test_a_failed_update_says_why_and_that_the_old_version_is_still_here(
    app: ShownApp, tmp_path: Path
) -> None:
    text = note(
        app,
        tmp_path,
        "failed 0.8.0 2 restored\n",
        "resolving\nerror: no solution found\n",
    )
    version = app.bridges.shell.version
    # the first line of what the log ended with
    assert text == f"The update to 0.8.0 failed: resolving. {version} is still here."


def test_an_update_that_could_not_be_undone_says_to_run_the_install_line_again(
    app: ShownApp, tmp_path: Path
) -> None:
    text = note(app, tmp_path, "failed 0.8.0 2 not-restored\n", "error: disk full\n")
    version = app.bridges.shell.version
    assert text == (
        f"The update to 0.8.0 failed: error: disk full, and {version} could not be "
        "put back: run the install line again."
    )


def test_show_the_log_opens_the_log_folder_and_the_cross_closes_the_note(
    app: ShownApp, tmp_path: Path, outside: Outside
) -> None:
    note(app, tmp_path, "failed 0.8.0 2 restored\n", "error: no\n")
    app.click(app.find("updateShowLog"))
    assert len(outside.urls) == 1 and outside.urls[0].endswith("/logs")
    app.click(app.find("updateOutcome").findChild(QObject, "messageClose"))
    app.wait_until(lambda: not shown(app, "updateOutcome"), "the note to close")
    assert app.bridges.updates.outcome == {}


def test_the_command_field_is_first_in_the_tab_chain_and_backtab_walks_back(
    install_kind: Callable[[str], None], make_app: Callable[[], ShownApp]
) -> None:
    from PySide6.QtCore import Qt

    install_kind("brew")
    app = make_app()
    offer(app)
    app.find("switchUserButton").forceActiveFocus()  # the stop before the line
    app.settle()
    names = []
    for _ in range(3):
        app.tab()
        names.append(app.focus_name())
    assert names == ["updateCommand", "updateNews", "updateDismiss"]
    back = []
    for _ in range(3):
        app.key(Qt.Key.Key_Backtab, Qt.KeyboardModifier.ShiftModifier)
        back.append(app.focus_name())
    assert back == ["updateNews", "updateCommand", "switchUserButton"]


def test_backtab_walks_back_over_the_buttons_of_a_self_updating_install(
    app: ShownApp,
) -> None:
    from PySide6.QtCore import Qt

    offer(app)
    app.find("updateDismiss").forceActiveFocus()
    app.settle()
    back = []
    for _ in range(3):
        app.key(Qt.Key.Key_Backtab, Qt.KeyboardModifier.ShiftModifier)
        back.append(app.focus_name())
    assert back == ["updateNews", "updateButton", "switchUserButton"]


def test_the_update_button_is_off_while_the_update_is_prepared(app: ShownApp) -> None:
    bridge = offer(app)
    assert app.find("updateButton").property("enabled") is True
    bridge._set_busy(True)
    app.settle()
    assert app.find("updateButton").property("enabled") is False
    bridge._set_busy(False)
    app.settle()
    assert app.find("updateButton").property("enabled") is True
