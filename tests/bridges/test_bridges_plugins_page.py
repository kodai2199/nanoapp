"""What stands behind the Plugins page (M10 R5, R8, R12, W8): a new plugin from an example, its
removal and what each row says, through the real bridges and reader."""

# ruff: noqa: F811 - the fixtures of test_bridges_authors
import errno
import os
import subprocess
import sys
import threading
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from core_support.copies import fresh  # noqa: F401
from core_support.envs import needs_uv
from nanoapp_core import create, environments, sources, store

from nanoapp.bridges import plugins as plugins_bridge

from tests.bridges.test_bridges_authors import App, app, offline, ready  # noqa: F401
from tests.bridges.test_bridges_authors import created, edit
from tests.bridges.test_bridges_wiring import item
from tests.plugins_support import git
from tests.bridges_support import until

pytestmark = [needs_uv, pytest.mark.usefixtures("fresh")]
pytest_plugins = ("tests.bridges_support",)


@pytest.fixture(autouse=True)
def no_dev_group(monkeypatch: pytest.MonkeyPatch) -> None:
    """What the dialog makes does without the example's pytest, as `created` does."""

    def make(*args: Any, **options: Any) -> Path:
        made = create.create(*args, **options)
        edit(made / "pyproject.toml", '[dependency-groups]\ndev = ["pytest>=8"]\n', "")
        return made

    fake = SimpleNamespace(**{**vars(create), "create": make})
    monkeypatch.setattr(plugins_bridge, "making", fake)


def tree(*roots: Path) -> dict[str, bytes | str]:
    found: dict[str, bytes | str] = {}
    for root in roots:
        for path in root.rglob("*"):
            if path.is_symlink():
                found[str(path)] = os.readlink(path)
            else:
                found[str(path)] = path.read_bytes() if path.is_file() else "folder"
    return found


def install(app: App, example: str, name: str) -> Path:
    """Through the dialog, and read."""
    page = app.made.plugins
    done: list[tuple[str, str]] = []
    page.done.connect(lambda *said: done.append(said))
    page.create(example, name)
    until(lambda: not page.creating, what="created")
    path = Path(next(where for action, where in done if action == "create"))
    until(lambda: item(app, path.name).get("reading") == "ready", what="read")
    return path


def refusals(app: App) -> str:
    return app.made.plugins.message.get("code", "")


def test_the_dialog_offers_the_examples_and_judges_the_name(app: App) -> None:
    app.start()
    page = app.made.plugins
    assert [e["kind"] for e in page.examples] == ["experiment", "driver", "analysis"]
    install(app, "iv-curve", "Mine")
    (app.plugins / "notes").mkdir()
    before = tree(app.plugins)
    for name, code in (
        ("", "name-no-letter"),
        ("CON", "name-reserved"),
        ("Pytest", "name-reserved"),
        ("MINE", "name-taken"),
        ("Notes", "folder-exists"),
    ):
        assert page.nameProblem(name)["code"] == code, name
        page.create("iv-curve", name)
        until(lambda: not page.creating, what="refused")
        assert refusals(app) == code, name
    assert page.nameProblem("Diodo è 2") == {}
    assert page.folderFor("Diodo è 2") == str(app.plugins / "diodo-e-2")
    assert page.folderFor("!") == ""
    assert tree(app.plugins) == before


@pytest.mark.parametrize(
    "error, code",
    [
        (OSError(errno.ENOSPC, "No space left"), "disk-full"),
        (PermissionError(errno.EACCES, "Permission denied"), "cannot-create"),
        (None, "folder-exists"),  # one appears meanwhile
    ],
)
def test_a_failed_create_leaves_nothing_half_made(
    app: App, monkeypatch: pytest.MonkeyPatch, error: OSError | None, code: str
) -> None:
    app.start()
    real = store.rename

    def fail(old: Path, new: Path) -> None:
        if error:
            raise error
        new.mkdir()
        (new / "theirs").write_text("kept")
        real(old, new)

    monkeypatch.setattr(store, "rename", fail)
    page = app.made.plugins
    page.create("iv-curve", "Mine")
    until(lambda: not page.creating, what="refused")
    assert refusals(app) == code and not item(app, "mine")
    left = sorted(p.name for p in app.plugins.rglob("*"))
    assert left == ([] if error else ["mine", "theirs"])


def test_create_waits_behind_no_other_job(app: App) -> None:
    app.start()
    page, hub = app.made.plugins, app.made.instruments.hub
    gate = threading.Event()
    page._start("update", "x", lambda: gate.wait(60), lambda _: None, "other")
    try:
        install(app, "iv-curve", "Mine")
        assert page.busy and hub.changing("other")
    finally:
        gate.set()
    until(lambda: not page.busy, what="the other job")


def test_what_a_quit_left_half_made_is_no_plugin(app: App) -> None:
    app.plugins.mkdir(parents=True)
    created("iv-curve", "Mine", app.plugins).rename(app.plugins / ".new-1234")
    app.start()
    assert not item(app, "mine") and app.made.authors.homes() == []


def test_a_row_says_how_its_reading_goes(
    app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    gate = threading.Event()

    def slow(*_, progress, **__) -> None:
        progress(environments.Progress("downloading", name="numpy"))
        gate.wait(60)
        raise environments.EnvironmentProblem("sync-failed", "offline", "mine")

    real = environments.prepare
    monkeypatch.setattr(environments, "prepare", slow)
    app.start()
    page = app.made.plugins
    try:
        page.create("iv-curve", "Mine")
        until(
            lambda: (
                page.prepareProgress.get(item(app, "mine").get("path"), {}).get("name")
                == "numpy"
            ),
            what="the progress",
        )
        row = item(app, "mine")
        assert (row["reading"], row["env"], row["author"]) == (
            "preparing",
            "preparing",
            True,
        )
    finally:
        gate.set()
    until(lambda: item(app, "mine").get("reading") == "mistake", what="failed")
    assert item(app, "mine")["again"] and page.prepareProgress == {}
    monkeypatch.setattr(environments, "prepare", real)
    page.prepare(item(app, "mine")["path"])  # "Prepare again": a reading
    until(lambda: item(app, "mine").get("reading") == "ready", what="ready")
    assert not page.busy


@pytest.mark.skipif(sys.platform != "linux", reason="a throwaway trash by XDG")
def test_a_users_plugin_goes_to_the_trash(
    app: App, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setenv("XDG_DATA_HOME", str(data))
    app.start()
    page = app.made.plugins
    path = install(app, "iv-curve", "Mine")
    assert item(app, "mine")["sourceKind"] == "user" and not item(app, "mine")["link"]
    page.hide(str(path), True)
    # a manifest that says another name meanwhile: the loaded one is what is used
    edit(path / "pyproject.toml", '\nname = "mine"\n', '\nname = "other"\n')
    asked: list[str] = []
    page.analysing = lambda name: asked.append(name) or len(asked) > 1
    before = tree(app.plugins)
    page.remove(str(path))  # in use only once the job asks
    until(lambda: not page.busy, what="refused")
    assert refusals(app) == "in-use" and asked == ["mine", "mine"]
    page.remove(str(path))  # in use at the press
    assert refusals(app) == "in-use" and tree(app.plugins) == before
    page.analysing = lambda name: False
    page.remove(str(path))
    until(lambda: not page.busy, what="removed")
    assert (data / "Trash" / "files" / "mine" / "iv_curve.py").is_file()
    assert not path.exists() and not item(app, "mine") and not item(app, "other")
    assert "mine" not in (app.context.folders.settings / "plugins.toml").read_text()
    assert app.made.authors.state(str(path)) == "reading"  # forgotten


def test_no_trash_and_the_folder_stays(app: App, refusing_trash: list) -> None:
    app.start()
    page = app.made.plugins
    path = install(app, "iv-curve", "Mine")
    before = tree(app.plugins)
    page.remove(str(path))
    until(lambda: not page.busy, what="refused")
    assert refusals(app) == "trash-failed" and tree(app.plugins) == before
    assert item(app, "mine")["reading"] == "ready"


def test_a_folder_added_from_elsewhere_is_only_forgotten(
    app: App, tmp_path: Path, trashed: list
) -> None:
    (tmp_path / "elsewhere").mkdir()
    far = created("iv-curve", "Far", tmp_path / "elsewhere")
    app.start()
    page = app.made.plugins
    page.addFolder(str(far))
    until(lambda: item(app, "far").get("reading") == "ready", what="read")
    before = tree(far.parent)
    page.remove(str(far))
    until(lambda: not page.busy, what="refused")
    assert refusals(app) == "added-folder"
    assert item(app, "far")["sourceKind"] == "folder"
    page.forget(str(far))
    page.remove(str(app.plugins))  # nor the plugins folder itself
    until(lambda: not page.busy, what="refused")
    assert refusals(app) == "not-found" and app.plugins.is_dir()
    (app.plugins / "my-notes").mkdir()  # no plugin, so not listed
    page.remove(str(app.plugins / "my-notes"))
    until(lambda: not page.busy, what="refused")
    assert refusals(app) == "not-found"
    assert not item(app, "far") and trashed == [] and tree(far.parent) == before


@pytest.mark.skipif(sys.platform == "win32", reason="links need a privilege there")
def test_of_a_link_the_link_goes(app: App, tmp_path: Path, trashed: list) -> None:
    (tmp_path / "elsewhere").mkdir()
    far = created("iv-curve", "Far", tmp_path / "elsewhere")
    app.plugins.mkdir(parents=True)
    (app.plugins / "far").symlink_to(far, target_is_directory=True)
    app.start()
    page = app.made.plugins
    until(lambda: item(app, "far").get("reading") == "ready", what="read")
    assert item(app, "far")["sourceKind"] == "user" and item(app, "far")["link"]
    before = tree(far.parent)
    page.remove(item(app, "far")["path"])
    until(lambda: not page.busy, what="removed")
    assert not item(app, "far") and tree(far.parent) == before
    assert not (app.plugins / "far").is_symlink() and trashed == []


def test_a_driver_installed_while_open_waits_for_a_refresh(app: App) -> None:
    app.start()
    install(app, "pretend-meter", "First")
    assert item(app, "first")["needsRefresh"] is False  # no project
    app.open_project()
    until(lambda: item(app, "first")["needsRefresh"] is False, what="had at the open")
    install(app, "pretend-meter", "Second")
    install(app, "iv-curve", "Curve")
    until(lambda: item(app, "second")["needsRefresh"], what="W8")
    assert not item(app, "first")["needsRefresh"]
    assert not item(app, "curve")["needsRefresh"]  # no driver
    app.made.instruments.reload()
    until(
        lambda: app.made.instruments.active and not item(app, "second")["needsRefresh"],
        what="opened again",
    )


def git_driver(tmp_path: Path) -> Path:
    repo = created("pretend-meter", "Meter", tmp_path)
    python = [sys.executable, "-m", "nanoapp_sdk", "sync"]
    subprocess.run(python, cwd=repo, check=True, capture_output=True)
    environments.lock("meter", repo)  # a Git plugin brings its own lock file
    git(repo, "init", "-q")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "one")
    git(repo, "tag", "v1")
    return repo


def test_a_git_driver_prepared_or_updated_while_open_waits(
    app: App, tmp_path: Path
) -> None:
    repo = git_driver(tmp_path)
    app.start()
    app.open_project()
    page = app.made.plugins

    def job(start: Callable[[], None], waits: bool) -> None:
        start()
        until(lambda: not page.busy, timeout=60, what="the job")
        until(lambda: item(app, "meter")["needsRefresh"] is waits, what=f"{waits}")

    job(lambda: page.addGit(repo.as_uri(), ""), False)  # to prepare: its next step
    job(lambda: page.prepare(item(app, "meter")["path"]), True)
    app.made.instruments.reload()
    until(
        lambda: app.made.instruments.active and not item(app, "meter")["needsRefresh"],
        what="opened again",
    )
    edit(repo / "pretend_meter.py", "import", "# two\nimport")
    git(repo, "commit", "-qam", "two")
    git(repo, "tag", "v2")
    job(lambda: page.update(item(app, "meter")["path"]), True)


@pytest.mark.parametrize(
    "record", ['kind = "git"', 'kind = "folder"', 'kind = "shipped"\nhidden = true']
)
def test_a_new_plugin_takes_nothing_from_a_dead_record(app: App, record: str) -> None:
    settings = app.context.folders.settings
    settings.mkdir(parents=True, exist_ok=True)
    where = (app.plugins / "mine").as_posix()
    text = f"[[plugin]]\n{record}\npath = '{where}'\n"
    sources.record_path(settings).write_text(text, encoding="utf-8")
    app.start()
    kept = sources.read(settings)
    app.made.plugins.create("iv-curve", "pytest")  # refused: nothing is dropped
    until(lambda: not app.made.plugins.creating, what="refused")
    assert sources.read(settings) == kept
    install(app, "iv-curve", "Mine")
    row = item(app, "mine")
    assert row["sourceKind"] == "user" and row["author"] and not row["hidden"]


def test_a_folder_nobody_reads_waits_for_prepare_again(app: App) -> None:
    app.start()
    page = app.made.plugins
    hand = created("iv-curve", "Hand", app.plugins)  # put there by hand
    page.checkUpdates()  # reads the list again, and no folder
    until(lambda: not page.busy and item(app, "hand"), what="listed")
    row = item(app, "hand")
    assert (row["reading"], row["env"], row["again"]) == ("", "to-prepare", True)
    assert row["problem"] == {} and row["why"] == {}
    page.prepare(str(hand))
    until(lambda: item(app, "hand")["reading"] == "ready", what="read")
    rows: list[dict] = []
    page.done.connect(lambda *_: rows.append(item(app, "new")))
    page.create("iv-curve", "New")
    until(lambda: rows, what="created")
    assert rows[0]["reading"] and not rows[0]["again"]  # read from the start


def test_building_a_driver_the_instruments_have_asks_no_refresh(
    app: App, tmp_path: Path
) -> None:
    repo = git_driver(tmp_path)
    app.start()
    page = app.made.plugins
    page.addGit(repo.as_uri(), "")
    until(lambda: not page.busy, timeout=60, what="added")
    app.open_project()
    page.refresh()  # read once while it has no environment
    page.prepare(item(app, "meter")["path"])
    until(lambda: not page.busy, timeout=60, what="built")
    assert item(app, "meter")["env"] == "ready"
    assert not item(app, "meter")["needsRefresh"]


def test_a_hidden_users_plugin_is_never_built_in_its_folder(app: App) -> None:
    app.start()
    path = install(app, "iv-curve", "Mine")
    app.made.plugins.hide(str(path), True)
    app.close()
    app.start()
    until(lambda: item(app, "mine").get("reading") == "ready", what="read")
    assert item(app, "mine")["author"]
    app.made.plugins.prepare(str(path))
    until(lambda: not app.made.plugins.busy, timeout=60, what="done")
    assert not (path / ".venv").exists()


def test_a_record_not_written_after_the_trash_is_said(
    app: App, monkeypatch: pytest.MonkeyPatch, trashed: list
) -> None:
    app.start()
    page = app.made.plugins
    path = install(app, "iv-curve", "Mine")
    page.hide(str(path), True)  # a record to drop

    def full(*args: Any) -> None:
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(sources, "_write", full)
    page.remove(str(path))
    until(lambda: not page.busy, what="said")
    assert refusals(app) == "list-not-saved" and len(trashed) == 1
    assert not item(app, "mine")
    page.refresh()  # the record left behind is nothing
    assert not item(app, "mine")
