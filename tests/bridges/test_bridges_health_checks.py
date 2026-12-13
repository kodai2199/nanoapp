"""Health bridge, checks: the checks off the GUI thread, the report on the clipboard (M7 step 6b; R7)."""

from __future__ import annotations

import threading
from typing import Any

import pytest
from nanoapp_core import doctor as core_doctor
from nanoapp_core import plugins as core_plugins
from nanoapp_core.problems import Problem

from nanoapp.bridges import health as health_module
from nanoapp.bridges import run as run_module
from nanoapp.bridges.health import Health
from tests.bridges_support import until
from tests.plugins_support import PluginsSet, make_plugin

pytest_plugins = ("tests.bridges_support", "tests.run_support", "tests.plugins_support")


class Checker:
    """Stands for `run_checks`: records what it was given and on which thread."""

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []
        self.threads: list[str] = []
        self.gate: threading.Event | None = None
        self.error: Exception | None = None

    def __call__(self, **kwargs: Any) -> list[core_doctor.Check]:
        self.calls.append(kwargs)
        self.threads.append(threading.current_thread().name)
        if self.gate is not None:
            assert self.gate.wait(20)
        if self.error is not None:
            raise self.error
        return [
            core_doctor.Check("uv", "ok", "uv-found", ("0.9.1", kwargs["uv"])),
            core_doctor.Check("git", "missing", "git-missing"),
        ]


@pytest.fixture
def doctor(plugins_set: PluginsSet, monkeypatch: pytest.MonkeyPatch) -> Any:
    monkeypatch.setattr(health_module, "shipped_plugins", lambda: plugins_set.shipped)
    bridge = Health(
        plugins_set.rs.base.context, plugins_set.plugins, plugins_set.rs.base.bench
    )
    bridge.checker = Checker()
    bridge.find_uv = lambda: "/fake/uv"
    seen: list[tuple[str, dict]] = []
    bridge.refusedProblem.connect(
        lambda _a, problem: seen.append((problem["code"], problem["facts"]))
    )
    bridge.seen = seen  # type: ignore[attr-defined]
    yield bridge
    bridge.shutdown()
    bridge.release()


def test_nothing_runs_until_the_screen_asks(doctor: Health) -> None:
    assert doctor.checks == [] and doctor.busy is False and doctor.message == {}
    assert doctor.checker.calls == []  # type: ignore[attr-defined]
    assert doctor.system == core_plugins.current_system()
    assert doctor.appVersion == health_module.__version__


def test_the_checks_run_off_the_gui_thread_and_are_listed(doctor: Health) -> None:
    checker: Checker = doctor.checker  # type: ignore[assignment]
    checker.gate = threading.Event()
    busy: list[bool] = []
    doctor.busyChanged.connect(lambda: busy.append(doctor.busy))
    doctor.checkAgain()
    assert doctor.busy is True and doctor.checks == []
    doctor.checkAgain()  # while they run: nothing more
    checker.gate.set()
    until(lambda: not doctor.busy, what="the checks")
    assert busy == [True, False]
    assert len(checker.calls) == 1
    assert checker.threads[0] != threading.current_thread().name
    assert doctor.checks == [
        {
            "id": "uv",
            "state": "ok",
            "code": "uv-found",
            "details": ["0.9.1", "/fake/uv"],
            "problem": {},
        },
        {
            "id": "git",
            "state": "missing",
            "code": "git-missing",
            "details": [],
            "problem": {},
        },
    ]


def test_the_checks_are_given_uv_the_folders_and_the_system(
    doctor: Health, plugins_set: PluginsSet
) -> None:
    context = plugins_set.rs.base.context
    doctor.checkAgain()
    until(lambda: doctor.checks, what="the checks")
    call = doctor.checker.calls[0]  # type: ignore[attr-defined]
    assert call["uv"] == "/fake/uv"
    assert call["system"] == core_plugins.current_system()
    assert call["folders"] == {
        "data": context.data_folder.path,
        "settings": context.folders.settings,
        "logs": context.folders.logs,
    }


def test_each_plugin_is_given_as_the_plugins_bridge_lists_it(
    doctor: Health, plugins_set: PluginsSet
) -> None:
    ps = plugins_set
    make_plugin(ps.shipped / "alpha", "alpha", "0.7.0")
    make_plugin(ps.shipped / "quiet", "quiet")
    quiet = ps.shipped / "quiet" / "pyproject.toml"
    quiet.write_text(
        quiet.read_text(encoding="utf-8").replace(
            "[tool.nanoapp]\n",
            '[tool.nanoapp]\nrequires = [{ name = "NI-VISA", why = "reads the meter", '
            'url = "https://ni.com/visa" }]\n',
            1,
        ),
        encoding="utf-8",
    )
    ps.plugins.refresh()
    ps.plugins.hide(ps.item("quiet")["path"], True)
    doctor.checkAgain()
    until(lambda: doctor.checks, what="the checks")
    (alpha,) = doctor.checker.calls[0]["plugins"]  # type: ignore[attr-defined]
    assert (alpha.name, alpha.label, alpha.source_kind) == ("alpha", "Alpha", "shipped")
    assert alpha.env_state == "to-prepare" and alpha.env_detail == ""
    assert alpha.systems == tuple(ps.item("alpha")["systems"]) and alpha.requires == ()
    ps.plugins.hide(ps.item("quiet")["path"], False)
    doctor.checkAgain()
    until(lambda: len(doctor.checker.calls) == 2 and not doctor.busy, what="again")  # type: ignore[attr-defined]
    quiet_info = doctor.checker.calls[1]["plugins"][-1]  # type: ignore[attr-defined]
    assert quiet_info.requires == (
        ("NI-VISA", "reads the meter", "https://ni.com/visa"),
    )


def test_a_failed_environment_and_a_broken_plugin(
    doctor: Health, plugins_set: PluginsSet
) -> None:
    ps = plugins_set
    make_plugin(ps.shipped / "alpha", "alpha")
    folder = make_plugin(ps.shipped / "broken", "broken")
    (folder / "pyproject.toml").write_text("not toml [", encoding="utf-8")
    ps.plugins.refresh()
    ps.plugins._failed[ps.item("alpha")["path"]] = Problem(
        "environment",
        {"plugin": "alpha", "cause": "build-timeout", "detail": "uv said no"},
    )
    ps.plugins.refresh()
    doctor.checkAgain()
    until(lambda: doctor.checks, what="the checks")
    (alpha,) = doctor.checker.calls[0]["plugins"]  # type: ignore[attr-defined]
    assert (alpha.env_state, alpha.env_cause, alpha.env_detail) == (
        "failed",
        "build-timeout",
        "uv said no",
    )  # no row for the broken one


def test_a_check_that_fails_is_a_message_not_a_crash(doctor: Health) -> None:
    doctor.checker.error = RuntimeError("boom\nline two")  # type: ignore[attr-defined]
    doctor.checkAgain()
    until(lambda: not doctor.busy and doctor.message, what="the failure")
    assert (doctor.message["action"], doctor.message["code"]) == (
        "checkAgain",
        "internal",
    )
    assert doctor.message["facts"] == {"detail": "boom line two"}
    assert doctor.seen == [("internal", {"detail": "boom line two"})]  # type: ignore[attr-defined]
    doctor.checker.error = None  # type: ignore[attr-defined]
    doctor.checkAgain()
    assert doctor.message == {}  # cleared by the next ask
    until(lambda: doctor.checks, what="the checks")


def test_copy_report_puts_the_text_on_the_clipboard_and_returns_it(
    doctor: Health, plugins_set: PluginsSet, monkeypatch: pytest.MonkeyPatch
) -> None:
    make_plugin(plugins_set.shipped / "alpha", "alpha")
    plugins_set.plugins.refresh()
    copied: list[str] = []
    monkeypatch.setattr(run_module, "copy_text", copied.append)
    done: list[tuple[str, str]] = []
    doctor.done.connect(lambda action, detail: done.append((action, detail)))
    doctor.checkAgain()
    until(lambda: doctor.checks, what="the checks")
    text = doctor.copyReport()
    assert copied == [text] and done == [("copyReport", "")]
    assert text.startswith(f"NanoApp {health_module.__version__}\nSystem: ")
    assert "- Alpha (alpha), shipped, to-prepare" in text
    assert "[ok] uv: uv-found (0.9.1; /fake/uv)" in text
    assert "[missing] git: git-missing" in text
    assert "/home" not in text.split("Checks:")[0]  # paths only among the checks


def test_the_report_before_any_check_is_still_a_report(
    doctor: Health, monkeypatch: pytest.MonkeyPatch
) -> None:
    copied: list[str] = []
    monkeypatch.setattr(run_module, "copy_text", copied.append)
    text = doctor.copyReport()
    assert copied == [text] and "- none" in text and text.endswith("Checks:\n")


def test_closing_waits_for_the_checks_and_leaves_no_thread(
    doctor: Health, plugins_set: PluginsSet
) -> None:
    checker: Checker = doctor.checker  # type: ignore[assignment]
    checker.gate = threading.Event()
    doctor.checkAgain()
    threading.Timer(0.2, checker.gate.set).start()
    doctor.shutdown()
    assert not [
        t
        for t in threading.enumerate()
        if t.name == "nanoapp-run-checkAgain" and t.is_alive()
    ]
    doctor.checkAgain()  # after shutdown: nothing starts
    assert len(checker.calls) == 1
    doctor.release()
    assert doctor.checks == []


def test_the_real_checks_run_on_the_core_function_by_default(
    doctor: Health, plugins_set: PluginsSet
) -> None:
    fresh = Health(
        doctor._context,
        doctor._plugins,  # type: ignore[arg-type]
        plugins_set.rs.base.bench,
    )
    assert fresh.checker is core_doctor.run_checks
    fresh.release()


def _icons(doctor: Health, paths: list[Any] | Exception) -> list[str]:
    """Make `doctor` start no real icon: `make_icons` answers `paths` (or raises), noting its thread."""
    threads: list[str] = []

    def make() -> list[Any]:
        threads.append(threading.current_thread().name)
        if isinstance(paths, Exception):
            raise paths
        return paths

    doctor.icons_refusal = lambda: None
    doctor.make_icons = make
    return threads


def test_the_icons_are_made_off_the_gui_thread_and_it_is_told(
    doctor: Health, tmp_path: Any
) -> None:
    threads = _icons(doctor, [tmp_path / "a", tmp_path / "b"])
    done: list[tuple[str, str]] = []
    doctor.done.connect(lambda action, detail: done.append((action, detail)))
    doctor.makeShortcuts()
    assert doctor.busy is True
    until(lambda: done, what="the icons")
    assert done == [("makeShortcuts", "2")] and doctor.busy is False
    assert threads == ["nanoapp-run-makeShortcuts"] and doctor.message == {}


def test_a_zip_install_makes_no_icons_and_says_why(doctor: Health) -> None:
    threads = _icons(doctor, [])
    doctor.icons_refusal = lambda: "a zip install makes no icons"
    doctor.makeShortcuts()
    assert doctor.seen == [("zip-install", {})] and threads == []  # type: ignore[attr-defined]
    assert (doctor.message["action"], doctor.message["code"]) == (
        "makeShortcuts",
        "zip-install",
    )
    assert doctor.busy is False


def test_icons_that_cannot_be_written_are_a_message(doctor: Health) -> None:
    _icons(doctor, OSError("no room"))
    doctor.makeShortcuts()
    until(lambda: doctor.message, what="the failure")
    assert (doctor.message["action"], doctor.message["code"]) == (
        "makeShortcuts",
        "os-error",
    )
    assert doctor.message["facts"] == {"reason": "no room"}
    assert doctor.busy is False


def test_the_icons_wait_while_the_checks_run(doctor: Health) -> None:
    checker: Checker = doctor.checker  # type: ignore[assignment]
    checker.gate = threading.Event()
    threads = _icons(doctor, [])
    doctor.checkAgain()
    doctor.makeShortcuts()
    assert doctor.seen == [("checks-running", {})] and threads == []  # type: ignore[attr-defined]
    checker.gate.set()
    until(lambda: not doctor.busy and doctor.checks, what="the checks")
    assert (doctor.message["action"], doctor.message["code"]) == (
        "makeShortcuts",
        "checks-running",
    )


def test_the_real_icons_are_made_with_the_default_folders_of_this_system(
    doctor: Health, monkeypatch: pytest.MonkeyPatch, tmp_path: Any
) -> None:
    from nanoapp import shortcuts

    asked: list[dict[str, Any]] = []
    monkeypatch.setattr(shortcuts, "make", lambda **kwargs: asked.append(kwargs) or [])
    system = shortcuts.system_name()
    monkeypatch.setattr(
        shortcuts, "default_folders", lambda name: shortcuts.Folders(tmp_path)
    )
    assert health_module._make_icons() == []
    assert asked == [
        {
            "system": system,
            "launcher": shortcuts.launcher(),
            "folders": shortcuts.Folders(tmp_path),
        }
    ]


@pytest.mark.parametrize(
    "url, kept",
    [
        ("https://ni.com/visa", True),
        ("http://example.org/x", True),
        ("file:///etc/passwd", False),
        ("javascript:alert(1)", False),
        ("ms-settings:network", False),
        ("//host/share", False),
        ("", False),
    ],
)
def test_only_web_addresses_reach_open_page(
    doctor: Health, plugins_set: PluginsSet, url: str, kept: bool
) -> None:
    ps = plugins_set
    make_plugin(ps.shipped / "quiet", "quiet")
    path = ps.shipped / "quiet" / "pyproject.toml"
    path.write_text(
        path.read_text(encoding="utf-8").replace(
            "[tool.nanoapp]\n",
            f'[tool.nanoapp]\nrequires = [{{ name = "X", why = "y", url = "{url}" }}]\n',
            1,
        ),
        encoding="utf-8",
    )
    ps.plugins.refresh()
    doctor.checkAgain()
    until(lambda: doctor.checks, what="the checks")
    (info,) = doctor.checker.calls[0]["plugins"]  # type: ignore[attr-defined]
    assert info.requires == (("X", "y", url if kept else ""),)
