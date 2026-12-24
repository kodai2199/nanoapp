"""The doors that read a plugin again, forget it, or wait for it to be read (M10 R4, Y3): the
real bridges and reader, pressed as the screens press them."""

# ruff: noqa: F811 - the fixtures of test_bridges_authors
import os
import subprocess
import sys
import threading
import time
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from core_support.copies import fresh  # noqa: F401
from core_support.envs import needs_uv
from nanoapp_core import cli, copies, environments, reading, sources

from nanoapp.bridges.instruments import jobs
from tests.bridges.test_bridges_authors import (  # noqa: F401
    App,
    app,
    created,
    edit,
    names,
    offline,
    ready,
)
from tests.bridges_support import collect, until
from tests.plugins_support import git

pytestmark = [needs_uv, pytest.mark.usefixtures("fresh")]
pytest_plugins = ("tests.bridges_support",)


def item(app: App, plugin: str) -> dict:
    return next((i for i in app.made.plugins.items if i["name"] == plugin), {})


def hold_readings(monkeypatch: pytest.MonkeyPatch) -> threading.Event:
    gate, real = threading.Event(), reading._describe

    def slow(*args: Any) -> Any:
        gate.wait(60)
        return real(*args)

    monkeypatch.setattr(reading, "_describe", slow)
    return gate


def test_the_settings_row_reads_a_failed_one_again(app: App) -> None:
    app.start()
    page = app.made.plugins
    app.plugins.mkdir(parents=True, exist_ok=True)
    plugin = created("iv-curve", "Mine", app.plugins)
    edit(plugin / "iv_curve.py", "def iv_curve(", "def iv_curve((")
    page.refresh()  # reads a folder never read; the list follows the reading
    until(lambda: item(app, "mine").get("again"), what="the mistake")
    why = item(app, "mine")["why"]["words"]["en"]
    assert why.startswith("iv_curve.py:") and "press Prepare again" in why
    edit(plugin / "iv_curve.py", "def iv_curve((", "def iv_curve(")
    page.prepare(str(plugin))
    until(lambda: item(app, "mine").get("why") == {}, what="ready")
    assert item(app, "mine")["again"] is False and item(app, "mine")["author"]


def test_an_update_makes_the_form_anew_whatever_it_declares(
    app: App, tmp_path: Path, trashed: list
) -> None:
    repo = created("iv-curve", "Theirs", tmp_path)
    python = [sys.executable, "-m", "nanoapp_sdk", "sync"]
    subprocess.run(python, cwd=repo, check=True, capture_output=True)
    git(repo, "init", "-q")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "one")
    git(repo, "tag", "v1")
    app.start()
    app.open_project()
    page = app.made.plugins
    page.addGit(repo.as_uri(), "")
    until(lambda: not page.busy, timeout=60, what="the clone")
    path = item(app, "theirs")["path"]
    page.prepare(path)
    until(lambda: not page.busy, timeout=60, what="the environment")
    offer = app.offer("theirs", ready)
    app.made.experiments.open(offer["ref"])
    run = app.made.run
    field = offer["parameters"][0]["name"]
    declared = run.values[field]
    run.setValue(field, "0.25")
    until(lambda: run.values[field] != declared, what="typed")
    hub, timer = app.made.instruments.hub, run._check.check_timer
    until(
        lambda: not timer.isActive() and hub.checking is None, what="the value checked"
    )
    edit(repo / "iv_curve.py", "# The output goes back", "# The output returns")
    git(repo, "commit", "-qam", "two")
    git(repo, "tag", "v2")
    page.update(path)
    until(lambda: not page.busy, timeout=60, what="the update")
    until(lambda: run.values.get(field) == declared, what="a new form")


def test_the_experiment_card_reads_a_failed_one_again(app: App) -> None:
    app.plugins.mkdir(parents=True, exist_ok=True)
    plugin = created("iv-curve", "Mine", app.plugins)
    edit(plugin / "iv_curve.py", "def iv_curve(", "def iv_curve((")
    app.start()
    app.open_project()
    broken = app.offer("mine", lambda o: o.get("again"))
    edit(plugin / "iv_curve.py", "def iv_curve((", "def iv_curve(")
    app.made.experiments.prepare(broken["ref"])
    app.offer("mine", ready)


def test_git_add_of_a_listed_name_is_refused(app: App, tmp_path: Path) -> None:
    (tmp_path / "elsewhere").mkdir()
    listed = created("iv-curve", "Theirs", tmp_path / "elsewhere")
    repo = created("iv-curve", "Theirs", tmp_path)
    git(repo, "init", "-q")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "one")
    app.start()
    app.open_project()
    page = app.made.plugins
    page.addFolder(str(listed))
    until(lambda: item(app, "theirs").get("why") == {}, what="listed")
    refused = collect(page)
    page.addGit(repo.as_uri(), "")
    until(lambda: not page.busy, timeout=60, what="the clone")
    assert "plugin-name-taken" in str((refused, page.message))
    assert [i["name"] for i in page.items].count("theirs") == 1
    assert not (app.context.folders.settings / "plugins" / "theirs").exists()


def test_a_form_of_a_forgotten_plugin_closes(app: App, tmp_path: Path) -> None:
    """Why the form needs no "Prepare again": one that did not load has none open."""
    (tmp_path / "elsewhere").mkdir()
    far = created("iv-curve", "Far", tmp_path / "elsewhere")
    app.start()
    app.open_project()
    page, run = app.made.plugins, app.made.run
    page.addFolder(str(far))
    app.made.experiments.open(app.offer("far", ready)["ref"])
    until(lambda: run.experiment, what="the form")
    page.forget(str(far))
    until(lambda: not run.experiment, what="the form closed")
    edit(far / "iv_curve.py", "def iv_curve(", "def iv_curve((")
    page.addFolder(str(far))
    broken = app.offer("far", lambda o: o.get("again"))
    app.made.experiments.open(broken["ref"])
    assert not run.experiment


def tell_wait_over(monkeypatch: pytest.MonkeyPatch) -> threading.Event:
    ended, real = threading.Event(), jobs._await_readings

    def told(*args: Any) -> None:
        real(*args)
        ended.set()

    monkeypatch.setattr(jobs, "_await_readings", told)
    return ended


def meter(app: App, tmp_path: Path) -> Path:
    """A driver plugin of the author's, and an instrument of this PC that uses it."""
    app.plugins.mkdir(parents=True, exist_ok=True)
    home = created("pretend-meter", "Meter", app.plugins)
    (app.context.folders.settings / "instruments.toml").write_text(
        'format = 2\n[instruments.smu1]\nplugin = "meter"\naddress = "PRETEND::1"\n',
        encoding="utf-8",
    )
    app.context.settings = replace(app.context.settings, simulated=True)
    return home


def smu1(app: App) -> dict:
    return next(
        (i for i in app.made.instruments.instruments if i["name"] == "smu1"), {}
    )


def test_the_instruments_wait_for_a_driver_being_read(
    app: App, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    meter(app, tmp_path)
    gate = hold_readings(monkeypatch)
    app.start()
    try:
        app.enter()
        until(lambda: app.made.instruments.opening, what="opening")
        assert not app.made.instruments.active
    finally:
        gate.set()
    until(lambda: smu1(app).get("state") == "connected", what="connected")


def test_leaving_the_project_ends_the_wait(
    app: App, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    meter(app, tmp_path)
    gate, ended = hold_readings(monkeypatch), tell_wait_over(monkeypatch)
    app.start()
    try:
        app.enter()
        until(lambda: app.made.instruments.opening, what="opening")
        app.made.shell.leaveProject()
        assert ended.wait(10) and not app.made.instruments.opening
        assert not app.made.instruments.active
    finally:
        gate.set()


def test_a_folder_nobody_reads_does_not_hold_the_opening(app: App) -> None:
    app.start()
    app.plugins.mkdir(parents=True, exist_ok=True)
    created("pretend-meter", "Dropped", app.plugins)
    app.open_project()


def hold_locks(monkeypatch: pytest.MonkeyPatch, plugin: str) -> threading.Event:
    """uv takes its time over the lock of `plugin`."""
    gate, lock = threading.Event(), environments.lock

    def slow(name: str, home: Path, **more: Any) -> None:
        if name == plugin:
            gate.wait(60)
        lock(name, home, **more)

    monkeypatch.setattr(environments, "lock", slow)
    return gate


@pytest.mark.parametrize("used", [False, True])
def test_one_being_prepared_is_waited_for_only_when_used(
    app: App, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, used: bool
) -> None:
    home = meter(app, tmp_path)
    if not used:
        (app.context.folders.settings / "instruments.toml").unlink()
    gate = hold_locks(monkeypatch, "meter")
    app.start()
    try:
        app.enter()
        app.state(home, "preparing")
        if used:
            until(lambda: app.made.instruments.opening, what="opening")
            assert not app.made.instruments.active
        else:
            until(lambda: app.made.instruments.active, what="open without it")
    finally:
        gate.set()
    until(lambda: app.made.instruments.active, what="the instruments")
    if used:
        until(lambda: smu1(app).get("state") == "connected", what="connected")


def test_a_driver_that_starts_changing_during_the_wait_is_not_connected(
    app: App, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    meter(app, tmp_path)
    gate = hold_readings(monkeypatch)
    app.start()
    try:
        app.enter()
        until(lambda: app.made.instruments.opening, what="opening")
        app.made.instruments.hub.set_changing("meter", True)
    finally:
        gate.set()
    until(lambda: smu1(app), what="the instrument")
    assert smu1(app)["reason"]["code"] == "plugin-changing"


def test_quitting_ends_the_wait(app: App, tmp_path: Path, monkeypatch) -> None:
    meter(app, tmp_path)
    gate, ended = hold_readings(monkeypatch), tell_wait_over(monkeypatch)
    app.start()
    try:
        app.enter()
        until(lambda: app.made.instruments.opening, what="opening")
        asked = time.monotonic()
        app.made.instruments.shutdown()  # waits for the open's job
        assert ended.wait(10) and time.monotonic() - asked < 20
    finally:
        gate.set()


def test_a_plugin_forgotten_while_read_is_not_shown_again(
    app: App, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "elsewhere").mkdir()
    far = created("iv-curve", "Far", tmp_path / "elsewhere")
    gate = hold_readings(monkeypatch)
    app.start()
    page = app.made.plugins
    try:
        page.addFolder(str(far))
        app.state(far, "reading", "preparing")
        until(lambda: copies.shown(far), what="asked")
        page.forget(str(far))
    finally:
        gate.set()
    reader = app.made.authors.reader
    for thread in list(reader._threads):
        thread.join(30)
    assert copies.shown(far) is None


def test_a_driver_mistake_keeps_only_its_instrument_off(
    app: App, tmp_path: Path
) -> None:
    home = meter(app, tmp_path)
    created("pretend-meter", "Spare", app.plugins)
    with (app.context.folders.settings / "instruments.toml").open("a") as file:
        file.write('[instruments.smu2]\nplugin = "spare"\naddress = "PRETEND::1"\n')
    edit(home / "pretend_meter.py", "class PretendMeter", "class PretendMeter((")
    app.start()
    app.open_project()
    until(
        lambda: smu1(app),
        what=lambda: str(
            (app.made.instruments.instruments, app.made.instruments.problems)
        ),
    )
    assert smu1(app)["state"] != "connected"
    assert "pretend_meter.py:" in str(smu1(app))
    until(
        lambda: any(
            i["name"] == "smu2" and i["state"] == "connected"
            for i in app.made.instruments.instruments
        ),
        what=lambda: str(app.made.instruments.instruments),
    )


def test_the_opening_tells_the_progress_of_a_plugin_it_waits_for(
    app: App, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    meter(app, tmp_path)
    gate = hold_readings(monkeypatch)
    app.start()
    try:  # already being prepared before the open, and no event after it
        instruments, authors = app.made.instruments, app.made.authors
        monkeypatch.setattr(authors, "state", lambda _: "preparing")
        monkeypatch.setattr(authors, "progress", lambda _: {"step": "resolving"})
        app.enter()
        until(lambda: instruments.openingProgress, what="the progress")
        assert instruments.openingProgress == {"step": "resolving"}
    finally:
        gate.set()


@pytest.mark.skipif(os.name == "nt" or os.geteuid() == 0, reason="needs chmod to bite")
def test_a_plugins_folder_that_cannot_be_read_is_said_and_the_app_opens(
    app: App, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "elsewhere").mkdir()
    far = created("iv-curve", "Far", tmp_path / "elsewhere")
    sources.add_folder(app.context.folders.settings, far)
    app.plugins.mkdir(parents=True, exist_ok=True)
    app.plugins.chmod(0)
    try:
        app.start()
        app.open_project()
        app.offer("far", ready)
        app.made.plugins.refresh()
        said = item(app, "plugins")["why"]["words"]["en"]
        assert "could not be read" in said
        assert cli.main(["plugins"], plugins=[app.plugins]) == 0
        assert "could not be read" in capsys.readouterr().out
    finally:
        app.plugins.chmod(0o755)
