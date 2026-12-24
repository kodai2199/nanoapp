"""The doors that read a plugin again, forget it, or wait for it to be read (M10 R4, Y3): the
real bridges and reader, pressed as the screens press them."""

# ruff: noqa: F811 - the fixtures of test_bridges_authors
import subprocess
import sys
import threading
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from core_support.copies import fresh  # noqa: F401
from core_support.envs import needs_uv
from nanoapp_core import reading

from nanoapp.bridges.instruments import jobs
from tests.bridges.test_bridges_authors import (  # noqa: F401
    App,
    add_parameter,
    app,
    created,
    edit,
    names,
    offline,
    ready,
)
from tests.bridges_support import collect, enter_project, until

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


def test_forget_then_add_reads_anew(app: App, tmp_path: Path) -> None:
    (tmp_path / "elsewhere").mkdir()
    far = created("iv-curve", "Far", tmp_path / "elsewhere")
    app.start()
    app.open_project()
    page = app.made.plugins
    page.addFolder(str(far))
    before = names(app.offer("far", ready))
    page.forget(str(far))
    add_parameter(far)
    page.addFolder(str(far))
    assert app.offer("far", lambda o: ready(o) and names(o) != before)


def git(repo: Path, *args: str) -> None:
    who = ["-c", "user.name=t", "-c", "user.email=t@example.org"]
    who += ["-c", "commit.gpgsign=false", "-c", "tag.gpgsign=false"]
    subprocess.run(["git", *who, *args], cwd=repo, check=True, capture_output=True)


def test_an_update_makes_the_form_anew_whatever_it_declares(
    app: App, tmp_path: Path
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
    assert "name-taken" in str((refused, page.message))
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


def enter(app: App) -> None:
    made = app.made
    rs = SimpleNamespace(
        context=app.context,
        shell=made.shell,
        users=made.users,
        projects=made.projects,
    )
    enter_project(rs, "g")


def test_the_instruments_wait_for_a_driver_being_read(
    app: App, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    meter(app, tmp_path)
    gate = hold_readings(monkeypatch)
    app.start()
    try:
        enter(app)
        until(lambda: app.made.instruments.opening, what="opening")
        assert not app.made.instruments.active
    finally:
        gate.set()
    until(lambda: smu1(app).get("state") == "connected", what="connected")


def test_leaving_the_project_ends_the_wait(
    app: App, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    meter(app, tmp_path)
    gate, ended = hold_readings(monkeypatch), threading.Event()
    real = jobs._await_readings

    def told(*args: Any) -> None:
        real(*args)
        ended.set()

    monkeypatch.setattr(jobs, "_await_readings", told)
    app.start()
    try:
        enter(app)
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


@pytest.mark.parametrize("used, waits", [(False, False), (True, True)])
def test_one_being_prepared_is_waited_for_only_when_used(
    app: App, tmp_path: Path, used: bool, waits: bool
) -> None:
    home = meter(app, tmp_path)
    app.start()  # from here on the folder is an author's
    if not used:
        (app.context.folders.settings / "instruments.toml").unlink()
    seen: list[bool] = []
    authors = SimpleNamespace(
        homes=lambda: [home],
        pending=lambda _: "preparing",
        wait=lambda stop, until: seen.append(not until()),
    )
    jobs._await_readings(app.context, authors, threading.Event())
    assert seen == [waits]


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
        enter(app)
        until(lambda: instruments.openingProgress, what="the progress")
        assert instruments.openingProgress == {"step": "resolving"}
    finally:
        gate.set()
