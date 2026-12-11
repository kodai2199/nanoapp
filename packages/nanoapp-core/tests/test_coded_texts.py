"""A plugin's environment problem carries what uv said apart from the core's own words.

The English sentence stays (command line, logs, older readers); the app words the code in its own
language, so the core never has to know it."""

import subprocess
from pathlib import Path

import pytest
from nanoapp_core import environments
from nanoapp_core.environments import EnvironmentProblem, ensure


def _plugin_folder(root: Path, *, lock: bool) -> Path:
    folder = root / "plug"
    folder.mkdir()
    (folder / "pyproject.toml").write_text("[project]\n", encoding="utf-8")
    if lock:
        (folder / "uv.lock").write_text("", encoding="utf-8")
    return folder


def test_a_missing_lock_has_no_tool_output(tmp_path: Path) -> None:
    folder = _plugin_folder(tmp_path, lock=False)
    with pytest.raises(EnvironmentProblem) as caught:
        ensure("plug", folder, uv="/nonexistent/uv")
    assert caught.value.cause == "lock-missing"
    assert caught.value.detail == ""
    assert "uv lock" in str(caught.value)  # the English text stays


def test_a_failed_build_keeps_the_tools_words_apart(
    tmp_path: Path, monkeypatch
) -> None:
    folder = _plugin_folder(tmp_path, lock=True)

    def fake_uv(command, cwd, env, timeout, stop, plugin):
        return subprocess.CompletedProcess(command, 2, "", "\nerror: no such thing\n")

    monkeypatch.setattr(environments, "_run", fake_uv)
    with pytest.raises(EnvironmentProblem) as caught:
        ensure("plug", folder, uv="uv")
    assert caught.value.cause == "build-failed"
    assert (
        caught.value.detail == "error: no such thing"
    )  # uv's own words, nothing of ours
    assert caught.value.timeout is None
    assert str(caught.value).startswith(
        "Building the environment of plugin plug failed."
    )


def test_an_outdated_lock_has_no_tool_output(tmp_path: Path, monkeypatch) -> None:
    folder = _plugin_folder(tmp_path, lock=True)

    def fake_uv(command, cwd, env, timeout, stop, plugin):
        err = "error: The lockfile at `uv.lock` needs to be updated"
        return subprocess.CompletedProcess(command, 2, "", err)

    monkeypatch.setattr(environments, "_run", fake_uv)
    with pytest.raises(EnvironmentProblem) as caught:
        ensure("plug", folder, uv="uv")
    assert (caught.value.cause, caught.value.detail) == ("lock-outdated", "")


def test_a_timeout_says_how_long(tmp_path: Path, monkeypatch) -> None:
    folder = _plugin_folder(tmp_path, lock=True)

    def fake_uv(command, cwd, env, timeout, stop, plugin):
        raise subprocess.TimeoutExpired(command, timeout, stderr=b"downloading\n")

    monkeypatch.setattr(environments, "_run", fake_uv)
    with pytest.raises(EnvironmentProblem) as caught:
        ensure("plug", folder, uv="uv", timeout=7)
    assert caught.value.cause == "build-failed"
    assert caught.value.timeout == 7
    assert caught.value.detail == "downloading"


def test_a_plugin_warning_reaches_the_log_with_its_key_and_facts() -> None:
    from types import SimpleNamespace

    from nanoapp_core.plugins import Coded
    from nanoapp_core.runner import Runner

    warning = Coded(
        "demo is not declared for linux", "not-declared", plugin="demo", system="linux"
    )
    told: list[tuple] = []
    stub = SimpleNamespace(
        plugins=[SimpleNamespace(name="demo", warnings=(warning, "plain"))],
        _emit=lambda kind, run, **data: told.append((kind, run, data)),
    )
    Runner._warn(stub, "demo", set())
    assert told[0] == (
        "warning",
        None,
        {
            "text": str(warning),
            "key": "not-declared",
            "args": {"plugin": "demo", "system": "linux"},
        },
    )
    assert told[1][2]["key"] is None and told[1][2]["args"] == {}


def test_a_step_that_failed_keeps_the_code_of_a_worker_error() -> None:
    from nanoapp_core.instruments import InstrumentLost
    from nanoapp_core.live.walk import _why
    from nanoapp_core.plugins import Coded
    from nanoapp_core.worker import WorkerDied

    died = Coded("it ended", "died-waiting", method="set")
    assert _why(WorkerDied(died)).code == "died-waiting"
    lost = InstrumentLost("smu1", "Instrument smu1 stopped answering: it ended", died)
    assert _why(lost).code == "died-waiting"  # the cause, not the sentence around it
    plain = InstrumentLost("smu1", "Instrument smu1 is not connected", None)
    assert _why(plain) == "Instrument smu1 is not connected"
    assert not hasattr(_why(plain), "code")
    assert _why(KeyError()) == "KeyError"
    # what a driver says is told as its own words, so the app labels it ("The plugin says: ...")
    from nanoapp_sdk.transport.protocol import RemoteError

    said = _why(RemoteError("RuntimeError", "relay stuck closed on channel a"))
    assert said == "relay stuck closed on channel a"
    assert said.code == "driver-said" and said.facts == {"detail": str(said)}
