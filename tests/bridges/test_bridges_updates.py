"""Updates bridge: the start-up check, the switch, dismissing, the way to update, the hand-over
(M7 step 6b; R8, R9). No network, no real home or logs, no real hand-over."""

from __future__ import annotations

import json
import threading
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtCore import QUrl
from nanoapp_core import updates as core_updates
from nanoapp_core.settings import SETTINGS_FILE, AppSettings, read_settings

from nanoapp.bridges import settings as settings_module
from nanoapp.bridges import updates as updates_module
from nanoapp.bridges.updates import Updates
from tests.bridges_support import until
from tests.plugins_support import PluginsSet, use

pytest_plugins = ("tests.bridges_support", "tests.run_support", "tests.plugins_support")

TODAY = date(2026, 12, 5)


def release(tag: str) -> dict[str, Any]:
    return {"tag_name": tag, "html_url": f"https://example.org/releases/{tag}"}


class Net:
    """Stands for the web: the releases GitHub lists, and the constraints files."""

    def __init__(self) -> None:
        self.releases: list[dict[str, Any]] = [release("v0.8.0"), release("v0.7.0")]
        self.error: Exception | None = None
        self.asked: list[str] = []
        self.threads: list[str] = []
        self.gate: threading.Event | None = None
        self.texts: dict[str, str] | None = None

    def fetch(self) -> list[dict[str, Any]]:
        self.threads.append(threading.current_thread().name)
        if self.gate is not None:
            assert self.gate.wait(20)
        if self.error is not None:
            raise self.error
        return self.releases

    def fetch_text(self, url: str) -> str:
        self.asked.append(url)
        self.threads.append(threading.current_thread().name)
        if self.gate is not None:
            assert self.gate.wait(20)
        if self.error is not None:
            raise self.error
        if url.endswith("/install-requirements.txt"):
            base = url.rsplit("/", 1)[0]
            return "".join(
                f"{name} @ {base}/{name.replace('-', '_')}-1.0-py3-none-any.whl\n"
                for name in ("nanoapp", "nanoapp-core", "nanoapp-sdk")
            )
        return "pkg==1\n"


class Handover:
    def __init__(self) -> None:
        self.started: list[Path] = []
        self.error: OSError | None = None

    def __call__(self, script: Path) -> None:
        if self.error is not None:
            raise self.error
        self.started.append(script)


class Kit:
    def __init__(self, ps: PluginsSet, bridge: Updates, net: Net, handover: Handover):
        self.ps, self.bridge, self.net, self.handover = ps, bridge, net, handover
        self.seen: list[tuple[str, dict]] = []
        self.quit = kit_quits
        self.leave: list[int] = []
        bridge.refusedProblem.connect(
            lambda _name, problem: self.seen.append((problem["code"], problem["facts"]))
        )
        bridge.readyToLeave.connect(lambda: self.leave.append(1))

    @property
    def settings(self) -> Path:
        return self.ps.settings

    @property
    def logs(self) -> Path:
        return self.ps.rs.base.context.folders.logs

    def settle(self) -> None:
        until(lambda: not self.bridge.checking and not self.bridge.busy, what="the job")


kit_quits: list[int] = []  # what the fake quitter saw; the kit fixture empties it


def make_bridge(ps: PluginsSet, net: Net, handover: Handover, tmp: Path) -> Updates:
    bridge = Updates(ps.rs.base.context, ps.rs.base.bench)
    bridge.fetch = net.fetch
    bridge.fetch_text = net.fetch_text
    bridge.today = lambda: TODAY
    bridge.starter = handover
    bridge.quitter = lambda: kit_quits.append(1)
    bridge.prefix = tmp / "prefix"
    bridge.launcher = lambda: ["/fake/nanoapp-gui"]
    bridge.find_uv = lambda: "/fake/uv"
    bridge.pid = lambda: 4242
    bridge.work_folder = lambda: tmp / "work"
    return bridge


@pytest.fixture
def kit(
    plugins_set: PluginsSet, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Any:
    monkeypatch.setattr(updates_module, "__version__", "0.7.0")
    kit_quits.clear()
    net, handover = Net(), Handover()
    bridge = make_bridge(plugins_set, net, handover, tmp_path)
    made = Kit(plugins_set, bridge, net, handover)
    yield made
    bridge.shutdown()
    bridge.release()


# --- at start-up -------------------------------------------------------------------------


def test_nothing_is_asked_before_start_and_the_defaults_are_quiet(kit: Kit) -> None:
    b = kit.bridge
    assert (b.available, b.checking, b.busy, b.outcome, b.message) == (
        {},
        False,
        False,
        {},
        {},
    )
    assert b.enabled is True and b.canUpdate is False
    assert (b.how, b.command) == ("self", "")
    assert kit.net.threads == []


def test_start_asks_off_the_gui_thread_and_offers_a_newer_release(kit: Kit) -> None:
    kit.net.gate = threading.Event()
    checking: list[bool] = []
    kit.bridge.checkingChanged.connect(lambda: checking.append(kit.bridge.checking))
    kit.bridge.start()
    assert kit.bridge.checking is True and kit.bridge.available == {}
    kit.net.gate.set()
    kit.settle()
    assert checking == [True, False]
    assert kit.net.threads and kit.net.threads[0] != threading.current_thread().name
    assert kit.bridge.available == {
        "version": "0.8.0",
        "tag": "v0.8.0",
        "url": "https://example.org/releases/v0.8.0",
    }
    assert kit.bridge.canUpdate is True and kit.seen == []
    assert json.loads((kit.settings / "update.json").read_text())["tag"] == "v0.8.0"


@pytest.mark.parametrize(
    "releases", [[release("v0.7.0")], [release("v0.6.0")], [], [release("nightly")]]
)
def test_no_newer_release_offers_nothing(kit: Kit, releases: list) -> None:
    kit.net.releases = releases
    kit.bridge.start()
    kit.settle()
    assert kit.bridge.available == {} and kit.bridge.canUpdate is False


def test_start_with_the_switch_off_asks_nothing(kit: Kit) -> None:
    kit.bridge.setEnabled(False)
    kit.bridge.start()
    kit.settle()
    assert kit.net.threads == [] and kit.bridge.enabled is False


def test_the_switch_is_kept_in_the_settings_and_switching_on_asks_at_once(
    kit: Kit,
) -> None:
    b = kit.bridge
    changed: list[bool] = []
    b.enabledChanged.connect(lambda: changed.append(b.enabled))
    b.setEnabled(False)
    data = json.loads((kit.settings / SETTINGS_FILE).read_text())
    assert (
        data["update_check"] is False
        and read_settings(AppSettings, kit.settings)[0].update_check is False
    )
    b.setEnabled(False)  # nothing changed: nothing said
    assert kit.net.threads == []
    b.setEnabled(True)
    kit.settle()
    assert changed == [False, True] and b.available["version"] == "0.8.0"
    assert read_settings(AppSettings, kit.settings)[0].update_check is True


def test_switching_off_hides_what_was_found(kit: Kit) -> None:
    kit.bridge.start()
    kit.settle()
    assert kit.bridge.available
    kit.bridge.setEnabled(False)
    assert kit.bridge.available == {} and kit.bridge.canUpdate is False


def test_a_switch_that_cannot_be_saved_changes_nothing_and_says_why(
    kit: Kit, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(*_: Any) -> None:
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(settings_module, "write_settings", refuse)
    kit.bridge.setEnabled(False)
    assert kit.bridge.enabled is True
    assert kit.seen == [("not-writable", {"reason": "Permission denied"})]
    assert kit.bridge.message["action"] == "setEnabled"


# --- dismissing ----------------------------------------------------------------------------


def test_dismiss_hides_the_release_until_a_newer_one_is_out(
    kit: Kit, plugins_set: PluginsSet, tmp_path: Path
) -> None:
    kit.bridge.start()
    kit.settle()
    kit.bridge.dismiss()
    assert kit.bridge.available == {} and kit.bridge.canUpdate is False
    again = make_bridge(plugins_set, kit.net, kit.handover, tmp_path)
    again.start()
    until(lambda: not again.checking, what="the check")
    assert again.available == {}  # dismissed
    kit.net.releases = [release("v0.9.0")]
    kit.net.error = None
    later = make_bridge(plugins_set, kit.net, kit.handover, tmp_path)
    later.today = lambda: date(2026, 12, 6)  # the check asks once a day
    later.start()
    until(lambda: not later.checking, what="the check")
    assert later.available["version"] == "0.9.0"
    for one in (again, later):
        one.shutdown()
        one.release()


def test_dismiss_with_nothing_offered_does_nothing(kit: Kit) -> None:
    kit.bridge.dismiss()
    assert kit.bridge.available == {} and kit.seen == []
    assert not (kit.settings / "update.json").exists()


# --- how --------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "how", "command"),
    [
        (None, "self", ""),
        ('kind = "tool"\n', "self", ""),
        ('kind = "zip"\n', "page", ""),
        ('kind = "appimage"\n', "page", ""),
        ('kind = "brew"\n', "command", "brew upgrade nanoapp"),
        (
            'kind = "winget"\n',
            "command",
            core_updates.how_to_update(core_updates.Install("winget"))[1],
        ),
        ('kind = "nonsense"\n', "self", ""),
    ],
)
def test_how_the_install_updates_is_read_from_the_prefix_it_runs_in(
    plugins_set: PluginsSet,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    text: str | None,
    how: str,
    command: str,
) -> None:
    prefix = tmp_path / "installed"
    prefix.mkdir()
    if text is not None:
        (prefix / "install.toml").write_text(text)
    monkeypatch.setattr(updates_module.sys, "prefix", str(prefix))
    bridge = Updates(plugins_set.rs.base.context, plugins_set.rs.base.bench)
    assert (bridge.how, bridge.command) == (how, command)
    bridge.release()


def test_only_a_self_updating_install_can_update(kit: Kit) -> None:
    kit.bridge.start()
    kit.settle()
    kit.bridge._how = "page"
    kit.bridge._settle()
    assert kit.bridge.canUpdate is False
    kit.bridge.update()
    assert kit.seen == [("not-self", {})] and kit.net.asked == []


# --- the outcome of the last hand-over ----------------------------------------------------------


def test_the_outcome_of_a_hand_over_is_told_once(
    kit: Kit, plugins_set: PluginsSet, tmp_path: Path
) -> None:
    kit.logs.mkdir(parents=True, exist_ok=True)
    (kit.logs / "update-outcome.txt").write_text("ok 0.8.0\n")
    kit.net.releases = []
    kit.bridge.start()
    assert kit.bridge.outcome == {
        "ok": True,
        "version": "0.8.0",
        "reason": "",
        "restored": None,
    }
    again = make_bridge(plugins_set, kit.net, kit.handover, tmp_path)
    again.start()
    assert again.outcome == {}
    again.release()


def test_a_failed_update_says_why_and_whether_it_was_put_back(kit: Kit) -> None:
    kit.logs.mkdir(parents=True, exist_ok=True)
    (kit.logs / "update.log").write_text("resolving\nerror: no solution\n")
    (kit.logs / "update-outcome.txt").write_text("failed 0.8.0 2 restored\n")
    kit.net.releases = []
    kit.bridge.start()
    out = kit.bridge.outcome
    assert (out["ok"], out["version"], out["restored"]) == (False, "0.8.0", True)
    assert "error: no solution" in out["reason"]


def test_no_outcome_file_no_outcome(kit: Kit) -> None:
    kit.bridge.start()
    kit.settle()
    assert kit.bridge.outcome == {}


# --- the page -------------------------------------------------------------------------------------


def test_open_page_shows_the_releases_page(
    kit: Kit, monkeypatch: pytest.MonkeyPatch
) -> None:
    opened: list[str] = []
    monkeypatch.setattr(
        updates_module, "open_url", lambda url: opened.append(url) or True
    )
    kit.bridge.openPage()
    assert opened == [] and kit.seen == [("no-update", {})]
    kit.bridge.start()
    kit.settle()
    kit.bridge.openPage()
    assert opened == ["https://example.org/releases/v0.8.0"]
    monkeypatch.setattr(updates_module, "open_url", lambda url: False)
    kit.bridge.openPage()
    assert kit.seen[-1] == (
        "cannot-open",
        {"path": "https://example.org/releases/v0.8.0"},
    )


# --- update ----------------------------------------------------------------------------------------


def offered(kit: Kit) -> None:
    kit.bridge.start()
    kit.settle()
    assert kit.bridge.available


def test_update_prepares_off_the_gui_thread_keeps_the_script_and_says_leave(
    kit: Kit, tmp_path: Path
) -> None:
    offered(kit)
    kit.net.threads.clear()
    kit.net.gate = threading.Event()
    busy: list[bool] = []
    kit.bridge.busyChanged.connect(lambda: busy.append(kit.bridge.busy))
    kit.bridge.update()
    assert kit.bridge.busy is True and kit.bridge.canUpdate is False and kit.leave == []
    kit.bridge.update()  # a second time while it prepares
    assert kit.seen == [("update-busy", {})]
    kit.net.gate.set()
    until(lambda: kit.leave, what="the leave")
    assert busy == [True, False] and kit.bridge.busy is False
    assert kit.net.threads and set(kit.net.threads) != {threading.current_thread().name}
    base = f"https://github.com/{core_updates.REPO}/releases/download"
    assert kit.net.asked == [
        f"{base}/v0.7.0/install-requirements.txt",
        f"{base}/v0.7.0/constraints.txt",
        f"{base}/v0.8.0/install-requirements.txt",
        f"{base}/v0.8.0/constraints.txt",
    ]
    assert kit.handover.started == [] and kit.quit == []  # nothing runs before leave()
    script = kit.bridge._script
    assert (
        script is not None and script.parent == tmp_path / "work" and script.is_file()
    )
    text = script.read_text()
    assert "4242" in text and "/fake/nanoapp-gui" in text and "ok 0.8.0" in text
    # the install (the release's wheels), then the way back (the running version's)
    assert "/v0.8.0/nanoapp_core-1.0" in text and "/v0.7.0/nanoapp_core-1.0" in text
    assert text.index("/v0.8.0/nanoapp_core") < text.index("/v0.7.0/nanoapp_core")
    assert str(tmp_path / "work" / "constraints.txt") in text
    assert str(tmp_path / "work" / "previous-constraints.txt") in text
    assert text.index("constraints.txt") < text.index("previous-constraints.txt")
    assert str(kit.logs / "update.log") in text
    assert kit.seen == [("update-busy", {})]  # only the second ask


def test_update_is_refused_without_a_release_found(kit: Kit) -> None:
    kit.bridge.update()
    assert kit.seen == [("no-update", {})] and kit.handover.started == []
    message = kit.bridge.message
    assert (message["action"], message["code"], message["facts"]) == (
        "update",
        "no-update",
        {},
    )


@pytest.mark.parametrize("queued", [False, True])
def test_update_is_refused_while_a_run_goes_or_an_entry_waits(
    kit: Kit, queued: bool
) -> None:
    offered(kit)
    from tests.run_support import open_project

    open_project(kit.ps.rs)
    until(lambda: kit.ps.rs.base.bench.hub.queue is not None, what="the queue")
    use(kit.ps.rs, "plug:mod:exp", queued=queued)
    kit.bridge.update()
    assert kit.seen == [("update-busy", {})] and kit.net.asked == [] and kit.leave == []
    assert kit.handover.started == [] and kit.bridge.busy is False


def test_a_run_that_begins_while_the_files_are_fetched_stops_the_update(
    kit: Kit,
) -> None:
    from tests.run_support import open_project

    offered(kit)
    open_project(kit.ps.rs)
    until(lambda: kit.ps.rs.base.bench.hub.queue is not None, what="the queue")
    kit.net.gate = threading.Event()
    kit.bridge.update()
    use(kit.ps.rs, "plug:mod:exp")
    kit.net.gate.set()
    until(lambda: not kit.bridge.busy, what="the job")
    assert (
        kit.seen == [("update-busy", {})]
        and kit.handover.started == []
        and kit.leave == []
    )


@pytest.mark.parametrize(
    ("version", "code"), [("0.7.0", "no-constraints"), ("dev", "no-previous")]
)
def test_what_could_not_be_fetched_is_a_code_and_nothing_starts(
    kit: Kit, monkeypatch: pytest.MonkeyPatch, version: str, code: str
) -> None:
    offered(kit)
    monkeypatch.setattr(updates_module, "__version__", version)
    if code == "no-constraints":
        real = kit.net.fetch_text
        kit.bridge.fetch_text = lambda url: "" if "v0.8.0" in url else real(url)
    kit.bridge.update()
    until(lambda: kit.seen, what="the refusal")
    assert kit.seen[0][0] == code
    assert (
        kit.bridge.message["code"] == code and kit.bridge.message["action"] == "update"
    )
    assert kit.handover.started == [] and kit.leave == [] and kit.bridge.busy is False


def prepared(kit: Kit) -> Path:
    """An update prepared and waiting for the answer of the leaving question."""
    offered(kit)
    kit.bridge.update()
    until(lambda: kit.leave, what="the leave")
    assert kit.seen == []
    script = kit.bridge._script
    assert script is not None
    return script


def test_a_hand_over_that_cannot_be_started_is_an_error_and_the_app_stays(
    kit: Kit,
) -> None:
    prepared(kit)
    kit.handover.error = PermissionError(13, "Permission denied")
    kit.bridge.leave()
    assert (
        kit.seen == [("not-writable", {"reason": "Permission denied"})]
        and kit.quit == []
    )
    kit.handover.error = None  # the script is kept: a second try works
    kit.bridge.leave()
    assert len(kit.handover.started) == 1 and kit.quit == [1]


def test_leave_starts_the_prepared_hand_over_once_and_quits(kit: Kit) -> None:
    script = prepared(kit)
    assert kit.handover.started == [] and kit.quit == []
    kit.bridge.leave()
    assert kit.handover.started == [script] and kit.quit == [1] and kit.seen == []
    kit.bridge.leave()  # the script is spent
    assert kit.handover.started == [script] and kit.quit == [1]
    assert kit.seen == [("not-prepared", {})]


def test_leave_without_an_update_prepared_is_refused(kit: Kit) -> None:
    offered(kit)
    kit.bridge.leave()
    assert kit.seen == [("not-prepared", {})] and kit.quit == []
    assert kit.bridge.message["action"] == "leave"


def test_cancel_update_forgets_the_script_and_starts_nothing(kit: Kit) -> None:
    prepared(kit)
    kit.bridge.cancelUpdate()
    kit.bridge.leave()
    assert kit.seen == [("not-prepared", {})]
    assert kit.handover.started == [] and kit.quit == []
    kit.bridge.cancelUpdate()  # nothing prepared: nothing happens, nothing says
    assert kit.seen == [("not-prepared", {})]
    kit.bridge.update()  # the user may ask again
    until(lambda: len(kit.leave) == 2, what="the second leave")
    kit.bridge.leave()
    assert len(kit.handover.started) == 1


def test_a_run_started_between_prepare_and_leave_refuses_leave(kit: Kit) -> None:
    from tests.run_support import open_project

    script = prepared(kit)
    open_project(kit.ps.rs)
    until(lambda: kit.ps.rs.base.bench.hub.queue is not None, what="the queue")
    use(kit.ps.rs, "plug:mod:exp")
    kit.bridge.leave()
    assert (
        kit.seen == [("update-busy", {})]
        and kit.bridge.message["code"] == "update-busy"
    )
    assert kit.handover.started == [] and kit.quit == []
    assert kit.bridge._script == script  # kept, for when the run has ended


def test_a_queue_waiting_between_prepare_and_leave_refuses_leave(kit: Kit) -> None:
    from tests.run_support import open_project

    prepared(kit)
    open_project(kit.ps.rs)
    until(lambda: kit.ps.rs.base.bench.hub.queue is not None, what="the queue")
    use(kit.ps.rs, "plug:mod:exp", queued=True)
    kit.bridge.leave()
    assert kit.seen == [("update-busy", {})] and kit.quit == []


class Gate:
    """Stands for the Run bridge's gate: keeps the change like a question waiting for an answer."""

    def __init__(self, asks: bool) -> None:
        self.asks, self.kept = asks, []

    def __call__(self, change: Any, hold: bool = False) -> bool:
        self.kept.append((change, hold))
        return self.asks


def test_ask_to_leave_goes_through_the_gate_and_leaves_when_it_says_so(
    kit: Kit,
) -> None:
    prepared(kit)
    gate = Gate(asks=True)
    kit.bridge.gate = gate
    kit.bridge.askToLeave()
    assert [hold for _, hold in gate.kept] == [True]
    assert kit.handover.started == [] and kit.quit == []  # the question is open
    gate.kept[0][0]()  # the user went on: the gate makes its change
    assert len(kit.handover.started) == 1 and kit.quit == [1]


def test_ask_to_leave_with_nothing_open_leaves_at_once(kit: Kit) -> None:
    prepared(kit)
    kit.bridge.gate = Gate(asks=False)
    kit.bridge.askToLeave()
    assert len(kit.handover.started) == 1 and kit.quit == [1]


def test_a_stay_after_the_question_leaves_nothing_to_start(kit: Kit) -> None:
    prepared(kit)
    gate = Gate(asks=True)
    kit.bridge.gate = gate
    kit.bridge.askToLeave()
    kit.bridge.cancelUpdate()  # the sheet's Stay
    gate.kept[0][0]()  # a change the gate still held is made: it finds nothing prepared
    assert kit.handover.started == [] and kit.quit == []


def test_ask_to_leave_without_a_prepared_update_is_refused(kit: Kit) -> None:
    kit.bridge.gate = Gate(asks=True)
    kit.bridge.askToLeave()
    assert kit.seen == [("not-prepared", {})] and kit.bridge.gate.kept == []


def test_the_real_gate_asks_the_leaving_question_for_a_run(kit: Kit) -> None:
    """The bridges' own wiring (`register`): with a run going, the question is asked."""
    from tests.run_support import open_project

    prepared(kit)
    run = kit.ps.rs.run
    kit.bridge.gate = run.gate
    open_project(kit.ps.rs)
    until(lambda: kit.ps.rs.base.bench.hub.queue is not None, what="the queue")
    use(kit.ps.rs, "plug:mod:exp")
    kit.bridge.askToLeave()
    assert run.leaving == "asking" and kit.quit == []
    run.leaveStay()
    kit.bridge.cancelUpdate()
    assert run.leaving == "" and kit.quit == [] and kit.handover.started == []


def test_a_job_that_breaks_says_internal(kit: Kit) -> None:
    offered(kit)

    def broken() -> str:
        raise RuntimeError("boom\nthere")

    kit.bridge.find_uv = broken
    kit.bridge.update()
    until(lambda: kit.seen, what="the failure")
    assert kit.seen == [("internal", {"detail": "boom there"})] and kit.leave == []
    assert kit.handover.started == []


# --- end ------------------------------------------------------------------------------------------------


def test_show_log_opens_the_log_folder(
    kit: Kit, monkeypatch: pytest.MonkeyPatch
) -> None:
    opened: list[str] = []
    monkeypatch.setattr(
        updates_module, "open_url", lambda url: opened.append(url) or True
    )
    kit.bridge.showLog()
    assert opened == [QUrl.fromLocalFile(str(kit.logs)).toString()] and kit.seen == []
    monkeypatch.setattr(updates_module, "open_url", lambda url: False)
    kit.bridge.showLog()
    assert kit.seen == [("cannot-open", {"path": str(kit.logs)})]


def test_dismiss_outcome_closes_the_note(kit: Kit) -> None:
    kit.logs.mkdir(parents=True, exist_ok=True)
    (kit.logs / "update-outcome.txt").write_text("ok 0.8.0\n")
    kit.net.releases = []
    kit.bridge.start()
    changed: list[int] = []
    kit.bridge.outcomeChanged.connect(lambda: changed.append(1))
    kit.bridge.dismissOutcome()
    assert kit.bridge.outcome == {} and changed == [1]
    kit.bridge.dismissOutcome()
    assert changed == [1]


def test_closing_waits_for_a_job_and_leaves_no_thread(kit: Kit) -> None:
    kit.net.gate = threading.Event()
    kit.bridge.start()
    threading.Timer(0.2, kit.net.gate.set).start()
    kit.bridge.shutdown()
    assert not [
        t
        for t in threading.enumerate()
        if t.name.startswith("nanoapp-run-") and t.is_alive()
    ]
    kit.bridge.start()  # after shutdown: nothing more is asked
    assert len(kit.net.threads) == 1
    kit.bridge.release()
    assert kit.bridge.available == {} and kit.leave == []


def test_the_default_launcher_is_the_gui_script_beside_the_interpreter(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    exe = tmp_path / "bin" / "python"
    exe.parent.mkdir()
    exe.write_text("")
    monkeypatch.setattr(updates_module.sys, "executable", str(exe))
    monkeypatch.setattr(updates_module.sys, "platform", "linux")
    assert updates_module.gui_launcher() == [str(exe), "-m", "nanoapp"]
    (exe.parent / "nanoapp-gui").write_text("")
    assert updates_module.gui_launcher() == [str(exe.parent / "nanoapp-gui")]


def test_register_builds_the_bridges_and_start_is_not_called_by_it(
    qapp: Any, context: Any, tmp_path: Path
) -> None:
    from nanoapp.bridges import register

    made = register(context, tmp_path / "i18n")
    assert isinstance(made.updates, Updates) and made.updates.available == {}
    assert made.doctor is not None and made.doctor.checks == []
    made.close()
    assert made.updates._shut and made.doctor._shut


# --- the folder of a prepared update (review fix 10) ---------------------------------------


def test_cancel_update_removes_the_prepared_folder(kit: Kit, tmp_path: Path) -> None:
    offered(kit)
    kit.bridge.update()
    until(lambda: kit.leave, what="the leave")
    assert (tmp_path / "work" / "constraints.txt").is_file()
    kit.bridge.cancelUpdate()
    assert not (tmp_path / "work").exists() and kit.bridge._script is None


def test_a_second_update_removes_the_folder_of_the_first(
    kit: Kit, tmp_path: Path
) -> None:
    offered(kit)
    folders = iter([tmp_path / "first", tmp_path / "second"])
    kit.bridge.work_folder = lambda: next(folders)
    kit.bridge.update()
    until(lambda: kit.leave, what="the leave")
    assert (tmp_path / "first").is_dir()
    kit.bridge.update()
    until(lambda: len(kit.leave) == 2, what="the second leave")
    assert not (tmp_path / "first").exists() and (tmp_path / "second").is_dir()


def test_a_started_hand_over_keeps_its_folder(kit: Kit, tmp_path: Path) -> None:
    offered(kit)
    kit.bridge.update()
    until(lambda: kit.leave, what="the leave")
    kit.bridge.leave()
    assert kit.handover.started and (tmp_path / "work").is_dir()
    kit.bridge.cancelUpdate()
    assert (tmp_path / "work").is_dir()  # the script runs from it


def test_a_failed_preparation_leaves_no_folder(kit: Kit, tmp_path: Path) -> None:
    offered(kit)
    kit.net.error = OSError("offline")
    kit.bridge.update()
    kit.settle()
    assert kit.seen and not kit.leave
    assert not (tmp_path / "work").exists()


def test_a_source_run_without_a_version_asks_nothing(
    kit: Kit, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(updates_module, "__version__", "0.0.0")
    kit.bridge.start()
    kit.settle()
    assert kit.net.threads == [] and kit.bridge.available == {}
    kit.bridge.setEnabled(False)
    kit.bridge.setEnabled(True)  # switching on asks at once, but not here
    kit.settle()
    assert kit.net.threads == []
