"""The app reads the authors' plugins (M10 R5, R7, R9, R11, R15, R23): the real bridges, the
real reader, real uv offline and real processes. Every wait is for an event."""

import contextlib
import os
import shutil
import subprocess
import sys
import threading
from collections.abc import Callable, Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from core_support import analyses as record_support
from core_support.copies import fresh  # noqa: F401
from core_support.envs import needs_uv
from nanoapp_core import copies, create, environments, reading, sources
from nanoapp_core.names import SystemFolders
from nanoapp_core.problems import sentence, words

from nanoapp import bridges
from nanoapp.bridges import AppContext, Bridges, authors
from nanoapp.bridges.base import source_problem
from tests.plugins_support import Remote
from tests.bridges_support import enter_project, until

pytestmark = [needs_uv, pytest.mark.usefixtures("fresh")]
pytest_plugins = ("tests.bridges_support",)


@pytest.fixture(autouse=True)
def offline(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("UV_OFFLINE", "1")
    monkeypatch.setenv("UV_PYTHON", sys.executable)


class App:
    def __init__(self, folders: SystemFolders, tmp: Path) -> None:
        self.plugins = folders.settings / "plugins"
        self.root = tmp / "authors"
        self.context = AppContext.load(folders)
        self.context.app_root = None
        self.context.author_root = self.root
        self.tmp = tmp
        self.made: Bridges | None = None

    def start(self) -> Bridges:
        self.made = bridges.register(self.context, self.tmp / "no-i18n")
        return self.made

    def enter(self) -> None:
        """Into the project, not waiting for the instruments."""
        made = self.made
        enter_project(
            SimpleNamespace(
                context=self.context,
                shell=made.shell,
                users=made.users,
                projects=made.projects,
            ),
            "g",
        )

    def open_project(self) -> None:
        self.enter()
        until(lambda: self.made.instruments.active, what="the instruments")

    def create(self, example: str, name: str) -> Path:
        """Installed: the open app is told, by the list's Refresh."""
        self.plugins.mkdir(parents=True, exist_ok=True)
        made = created(example, name, self.plugins)
        if self.made is not None:
            self.made.experiments.reload()
        return made

    def offers(self) -> dict[str, dict]:
        return {o["plugin"]: o for o in self.made.experiments.offers}

    def offer(self, plugin: str, check: Callable[[dict], Any]) -> dict:
        until(
            lambda: plugin in self.offers() and check(self.offers()[plugin]),
            what=f"the offer of {plugin}: {self.offers().get(plugin)}",
        )
        return self.offers()[plugin]

    def state(self, home: Path, *states: str) -> None:
        until(
            lambda: self.made.authors.state(str(home)) in states,
            what=f"{home.name} {states}, is {self.made.authors.state(str(home))}",
        )

    def copies_left(self) -> list[str]:
        return [p.name for p in (self.root / "copies").iterdir() if p.is_dir()]

    def close(self) -> None:
        if self.made is not None:
            self.made.close()
            self.made = None


@pytest.fixture
def app(qapp: Any, folders: SystemFolders, tmp_path: Path) -> Iterator[App]:
    made = App(folders, tmp_path)
    yield made
    made.close()


def created(example: str, name: str, parent: Path) -> Path:
    """A plugin that needs no package from the network: without the example's pytest, which uv
    would look for in a cache that may not have it. It appears in `parent` whole."""
    making = parent.parent / f"making-{parent.name}"
    making.mkdir(exist_ok=True)
    made = create.create(example, name, making)
    edit(made / "pyproject.toml", '[dependency-groups]\ndev = ["pytest>=8"]\n', "")
    return made.rename(parent / made.name).resolve()


def ready(offer: dict) -> bool:
    return bool(offer["parameters"]) and offer["problem"] == {}


def codes(offer: dict) -> list[str]:
    return [b["code"] for b in offer["blockers"]]


def names(offer: dict) -> list[str]:
    return [p["name"] for p in offer["parameters"]]


def edit(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new, 1), encoding="utf-8")


def add_parameter(plugin: Path) -> None:
    source = plugin / "iv_curve.py"
    edit(source, "    points: int", "    added: float = Param(1.0),\n    points: int")


def test_a_save_while_open_changes_nothing(app: App) -> None:
    app.start()
    app.open_project()
    plugin = app.create("iv-curve", "Mine")
    app.made.authors.look()
    before = names(app.offer("mine", ready))
    copy = copies.shown(plugin).copy
    add_parameter(plugin)
    app.made.authors.look()
    app.made.authors.read(str(plugin))
    assert app.made.authors.state(str(plugin)) == "ready"
    assert copies.shown(plugin).copy == copy
    assert names(app.offers()["mine"]) == before


@pytest.mark.parametrize("away", ["", "pyproject.toml"])
def test_a_loaded_plugin_stays_without_its_folder(
    app: App, tmp_path: Path, away: str
) -> None:
    plugin = app.create("iv-curve", "Mine")
    app.start()
    app.open_project()
    before = names(app.offer("mine", ready))
    gone = plugin / away
    gone.rename(tmp_path / "gone")
    page = app.made.plugins
    page.refresh()
    app.made.experiments.refresh()
    assert [i["name"] for i in page.items if i["name"] == "mine"] == ["mine"]
    assert names(app.offers()["mine"]) == before
    (tmp_path / "gone").rename(gone)
    add_parameter(plugin)
    page.refresh()
    assert app.made.authors.state(str(plugin)) == "ready"
    assert names(app.offers()["mine"]) == before


def test_one_installed_during_the_tidying_is_read(
    app: App, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    gate, order = threading.Event(), []
    aside, start = copies.Copies._unneeded, reading.Reader.start

    def slow(self: Any, *args: Any) -> list[Path]:
        gate.wait()
        doomed = aside(self, *args)
        order.append("moved aside")
        return doomed

    def started(self: Any) -> None:
        order.append("reading")
        start(self)

    monkeypatch.setattr(copies.Copies, "_unneeded", slow)
    monkeypatch.setattr(reading.Reader, "start", started)
    (tmp_path / "elsewhere").mkdir()
    far = created("iv-curve", "Far", tmp_path / "elsewhere")
    app.start()
    try:
        app.open_project()
        app.made.plugins.addFolder(str(far))
        assert app.made.authors.state(str(far)) == "reading" and order == []
    finally:
        gate.set()  # a failure must not leave the close waiting
    app.offer("far", ready)
    assert order[:2] == ["moved aside", "reading"]


def test_a_failed_one_is_read_once_each_time_asked(
    app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    reads: list[Path] = []
    real = reading.read

    def counted(*args: Any, **more: Any) -> Any:
        reads.append(args[1])
        return real(*args, **more)

    monkeypatch.setattr(reading, "read", counted)
    plugin = app.create("iv-curve", "Mine")
    edit(plugin / "iv_curve.py", "def iv_curve(", "def iv_curve((")
    app.start()
    app.state(plugin, "mistake")
    edit(plugin / "iv_curve.py", "def iv_curve((", "def iv_curve(")
    app.made.authors.look()  # a failed one has its button alone
    assert app.made.authors.state(str(plugin)) == "mistake" and len(reads) == 1
    app.made.authors.read(str(plugin))
    app.state(plugin, "ready")
    app.made.authors.look()
    assert len(reads) == 2


def test_not_read_yet_offers_nothing(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    app.create("iv-curve", "Mine")
    monkeypatch.setattr(reading.Reader, "read", lambda self, home: None)
    app.start()
    app.open_project()
    offer = app.offer("mine", lambda o: True)
    assert offer["problem"]["code"] == "plugin-reading" and not offer["canStart"]
    assert offer["parameters"] == []


def test_folder_dropped_in_by_hand_is_never_started_unread(app: App) -> None:
    app.start()
    app.open_project()
    app.plugins.mkdir(parents=True, exist_ok=True)
    plugin = created("iv-curve", "Dropped", app.plugins)
    seen: list[dict] = []
    app.made.experiments.offersChanged.connect(
        lambda: seen.extend(app.made.experiments.offers)
    )
    app.made.authors.look()
    offer = app.offer("dropped", ready)
    # whatever was listed before it was read had nothing to start
    assert all(o["canStart"] is False for o in seen if not o["parameters"])
    folder = Path(app.made.experiments.offer(offer["ref"]).folder)
    assert folder.is_relative_to(app.root.resolve())
    assert not (plugin / ".venv").exists()


def test_mistake_blocks_only_its_plugin(app: App) -> None:
    bad = app.create("iv-curve", "Bad")
    app.create("iv-curve", "Good")
    edit(bad / "iv_curve.py", "def iv_curve(", "def iv_curve((")
    app.start()
    app.open_project()
    offer = app.offer("bad", lambda o: o["problem"].get("code") == "plugin-mistake")
    assert not offer["canStart"] and not offer["parameters"]
    assert "plugin-mistake" not in codes(app.offer("good", ready))


def test_offline_then_again(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    lock, offline = environments.lock, [True]

    def locked(plugin: str, home: Path, **more: Any) -> None:
        if offline:
            raise environments.EnvironmentProblem(
                plugin, "failed", "no", network="no-connection"
            )
        lock(plugin, home, **more)

    monkeypatch.setattr(environments, "lock", locked)
    app.start()
    app.open_project()
    plugin = app.create("iv-curve", "Mine")
    offer = app.offer("mine", lambda o: o["problem"].get("code") == "environment")
    assert offer["problem"]["facts"]["cause"] == "no-connection"
    # the file named is the author's
    assert Path(offer["file"]).parent == plugin
    offline.clear()
    rows = app.made.plugins
    until(lambda: any(i["name"] == "mine" and i["again"] for i in rows.items))
    app.made.plugins.prepare(str(plugin))
    app.offer("mine", ready)


def test_analysis_keeps_its_copy(app: App, tmp_path: Path) -> None:
    app.start()
    app.open_project()
    plugin = app.create("peak-current", "Peaks")
    app.made.authors.look()
    app.state(plugin, "ready")
    analyses = app.made.analyses
    user = app.made.shell.current_user().folder
    run = record_support.make_run(
        user / "g",
        "one",
        [{"v": 0.0, "i": 1.0}, {"v": 1.0, "i": 2.0}],
        {"v": "V", "i": "A"},
        user=user.name,
        project_name="g",
    )
    ref = "peaks:peak_current:peak_current"
    form = analyses.formFor(ref, [str(run)])
    assert form["ref"] == ref, form
    # code that would fail when run: the loaded copy is the one that runs
    source = plugin / "peak_current.py"
    text = source.read_text(encoding="utf-8")
    head, found, tail = text.partition("\ndef peak_current(")
    assert found
    signature, colon, body = tail.partition("):\n")
    source.write_text(
        f"{head}{found}{signature}{colon}    raise RuntimeError('new code')\n{body}",
        encoding="utf-8",
    )
    # and it starts with the whole folder gone
    plugin.rename(tmp_path / "gone")
    app.made.authors.look()
    columns = {"v": "v", "i": "i"}
    assert (
        analyses.formWords(ref, [str(run)])["ref"] == ref
    )  # another language: no new look
    ended: list[tuple] = []
    analyses.finished.connect(lambda *got: ended.append(got))
    analyses.start(ref, [str(run)], {}, columns)
    assert analyses.uses_plugin("peaks") and not analyses.uses_plugin("other")
    until(lambda: ended, what="the analysis")
    assert ended[0][1] == "done", ended


WAITS = """import os
import pathlib
import threading

from nanoapp_sdk import experiment


@experiment(name="Mine", columns={{"x": "V"}})
def iv_curve(run):
    pathlib.Path({pid!r}).write_text(str(os.getpid()))
    threading.Event().wait()
"""


def alive(pid: int) -> bool:
    if sys.platform == "win32":  # os.kill(pid, 0) would end it: the copies tell there
        return False
    with contextlib.suppress(OSError):
        os.kill(pid, 0)
        return True
    return False


def test_shutdown_leaves_no_copy_and_no_process(app: App, tmp_path: Path) -> None:
    plugin = app.create("iv-curve", "Mine")
    pid = tmp_path / "pid"
    source = plugin / "iv_curve.py"
    source.write_text(
        "import os, pathlib, threading\n"
        f"pathlib.Path({str(pid)!r}).write_text(str(os.getpid()))\n"
        "threading.Event().wait()\n" + source.read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    app.start()
    until(lambda: pid.exists() and pid.read_text(), what="the reading to hang")
    assert app.copies_left()
    app.close()
    assert not alive(int(pid.read_text()))
    assert app.copies_left() == []
    assert not (plugin / ".venv").exists()


def test_a_root_that_cannot_be_used_is_said_and_the_app_still_closes(app: App) -> None:
    app.root.write_text("in the way", encoding="utf-8")
    mine = app.create("iv-curve", "Mine")
    app.start()
    app.open_project()
    offer = app.offer("mine", lambda o: o["problem"] != {})
    assert offer["problem"]["code"] == "environment" and not offer["canStart"]
    app.create("iv-curve", "Later")
    app.offer("later", lambda o: o["problem"].get("code") == "environment")
    app.root.unlink()
    app.made.authors.read(str(mine))
    app.offer("mine", ready)
    app.close()
    assert app.copies_left() == []


def test_closing_waits_for_the_tidying(
    app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    gate, order = threading.Event(), []
    close = copies.Copies.close

    def tidy(self: Any, *args: Any) -> None:
        gate.wait()
        order.append("tidied")

    monkeypatch.setattr(copies.Copies, "tidy", tidy)
    monkeypatch.setattr(
        copies.Copies, "close", lambda self: (order.append("closed"), close(self))
    )
    plugin = app.create("iv-curve", "Mine")
    app.start()
    threading.Timer(0.3, gate.set).start()
    app.close()
    assert order == ["tidied", "closed"]
    assert app.copies_left() == []
    assert copies.shown(plugin) is None and copies._is_author is None


@pytest.mark.parametrize("step", ["tidy", "close"])
def test_a_disk_error_stops_neither_start_nor_close(
    app: App, monkeypatch: pytest.MonkeyPatch, step: str
) -> None:
    def broken(*args: Any) -> None:
        raise OSError("the disk says no")

    monkeypatch.setattr(copies.Copies, step, broken)
    plugin = app.create("iv-curve", "Mine")
    app.start()
    app.state(plugin, "ready")
    app.close()


def test_what_the_reader_says_is_heard_on_the_windows_thread(
    app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    heard: list[threading.Thread] = []
    hear = authors.Authors._hear

    def note(self: Any, home: str, progress: dict | None) -> None:
        heard.append(threading.current_thread())
        hear(self, home, progress)

    monkeypatch.setattr(authors.Authors, "_hear", note)
    app.start()
    app.state(app.create("iv-curve", "Mine"), "ready")
    until(lambda: heard, what="the reader")
    assert set(heard) == {threading.main_thread()}


def test_a_bridge_that_fails_while_closing_leaves_no_copy(
    app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    app.start()
    app.state(app.create("iv-curve", "Mine"), "ready")

    def broken() -> None:
        raise RuntimeError("health")

    with monkeypatch.context() as patched:
        patched.setattr(app.made.health, "shutdown", broken)
        with pytest.raises(RuntimeError):
            app.made.close()
    assert app.copies_left() == [] and app.made.authors.reader is None


OTHER = """import sys
from pathlib import Path
from nanoapp_core import environments
from nanoapp_core.copies import Copies

root, home = Path(sys.argv[1]), Path(sys.argv[2])
copies = Copies(root)
environments.lock("theirs", home)
copy = copies.take(home)
environments.prepare("theirs", copy)
print(copy.folder, environments.env_path(copy.folder), sep="|", flush=True)
sys.stdin.read()
"""


def test_another_app_keeps_its_copy_until_it_dies(app: App, tmp_path: Path) -> None:
    (tmp_path / "other").mkdir()
    theirs = created("iv-curve", "Theirs", tmp_path / "other")
    other = subprocess.Popen(
        [sys.executable, "-c", OTHER, str(app.root), str(theirs)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    )
    mine = app.create("iv-curve", "Mine")
    try:
        copy, env = map(Path, other.stdout.readline().strip().split("|"))
        app.start()
        app.state(mine, "ready")
        app.close()
        assert copy.is_dir() and env.is_dir()
    finally:
        other.kill()
        other.communicate()
    app.start()
    app.state(mine, "ready")
    app.close()
    assert not copy.exists() and not env.exists()


def test_the_plugins_page_names_the_authors_folder(app: App, tmp_path: Path) -> None:
    app.start()
    app.open_project()
    mine = app.create("iv-curve", "Mine")
    (tmp_path / "elsewhere").mkdir()
    far = created("iv-curve", "Far", tmp_path / "elsewhere")
    page = app.made.plugins
    page.addFolder(str(far))
    for plugin, kind in ((mine, "user"), (far, "folder")):
        app.state(plugin, "ready")
        until(
            lambda: any(i["name"] == plugin.name and i["why"] == {} for i in page.items)
        )
        (item,) = [i for i in page.items if i["name"] == plugin.name]
        assert (item["path"], item["sourceKind"]) == (str(plugin), kind)
    page.forget(str(far))
    assert sources.read(app.context.folders.settings) == []


def test_created_during_a_run_is_listed_and_closing_ends_it(
    app: App, tmp_path: Path
) -> None:
    # R7, and the app closed while a worker runs inside a copy
    plugin = app.create("iv-curve", "Mine")
    pid = tmp_path / "pid"
    (plugin / "iv_curve.py").write_text(WAITS.format(pid=str(pid)), encoding="utf-8")
    app.start()
    app.open_project()
    offer = app.offer("mine", lambda o: o["canStart"] and not o["parameters"])
    app.made.experiments.open(offer["ref"])
    until(lambda: app.made.run.canStart, what="the form")
    app.made.run.start()
    until(lambda: pid.exists() and pid.read_text(), what="the run")
    app.create("iv-curve", "Later")
    app.offer("later", ready)
    app.made.close()
    app.made = None
    assert not alive(int(pid.read_text()))
    assert app.copies_left() == []


START = """import sys
from nanoapp._shipped import author_root
from nanoapp.app import main
from nanoapp_core import create
from nanoapp_core.names import system_folders

plugins = system_folders().settings / "plugins"
plugins.mkdir(parents=True)
create.create("iv-curve", "Mine", plugins)
assert main(["--check"]) == 0
assert (author_root() / "copies").is_dir(), "no reader"
left = [p for p in (author_root() / "copies").iterdir() if p.is_dir()]
sys.exit(f"left: {left}" if left else 0)
"""


def test_the_apps_own_start_and_close_leave_no_copy(tmp_path: Path) -> None:
    home = str(tmp_path / "home")
    env = {**os.environ, "HOME": home, "USERPROFILE": home}
    env |= {"XDG_DATA_HOME": f"{home}/data", "XDG_CONFIG_HOME": f"{home}/config"}
    env |= {"LOCALAPPDATA": f"{home}/local", "APPDATA": f"{home}/roaming"}
    env["QT_QPA_PLATFORM"] = "offscreen"
    done = subprocess.run(
        [sys.executable, "-c", START],
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert done.returncode == 0, done.stderr[-3000:]


def test_refresh_reads_a_folder_put_in_by_hand(app: App) -> None:
    app.start()
    app.open_project()
    app.plugins.mkdir(parents=True, exist_ok=True)
    created("iv-curve", "Mine", app.plugins)
    app.made.experiments.reload()
    app.offer("mine", ready)


def told(app: App, slot: str, *args: str) -> str:
    """What the Plugins slot answered: the refusal's code, or "done"."""
    said: list[str] = []
    plugins = app.made.plugins
    refused = plugins.refusedProblem.connect(lambda a, p: said.append(p["code"]))
    done = plugins.done.connect(lambda a, d: said.append("done"))
    getattr(plugins, slot)(*args)
    until(lambda: bool(said), timeout=60, what=slot)
    plugins.refusedProblem.disconnect(refused)  # the app's own stay
    plugins.done.disconnect(done)
    return said[0]


@pytest.mark.parametrize("door", ["create", "addGit"])
def test_a_folder_about_to_be_made_takes_nothing_over(
    app: App, tmp_path: Path, door: str
) -> None:
    home = app.create("iv-curve", "foo")
    edit(home / "pyproject.toml", '\nname = "foo"\n', '\nname = "bar"\n')
    args = ["peak-current", "foo"]
    if door == "addGit":
        args = [Remote(tmp_path, "foo").url, ""]
    app.start()
    app.open_project()
    app.offer("bar", ready)
    shutil.rmtree(home)  # deleted in the file manager: it stays loaded
    app.made.plugins.analysing = lambda name: name == "bar"
    assert told(app, door, *args) == "in-use" and not home.exists()
    app.made.plugins.analysing = lambda name: False
    assert told(app, door, *args) == "done"
    shown = copies.shown(home)
    assert shown is None or not (
        shown.copy and (shown.copy.folder / "iv_curve.py").exists()
    )


def test_a_loaded_plugin_whose_environment_went_says_to_reopen(app: App) -> None:
    home = app.create("iv-curve", "mine")
    app.start()
    app.open_project()
    app.offer("mine", ready)
    shutil.rmtree(environments.env_path(copies.shown(home).copy.folder))
    app.made.plugins.refresh()
    app.made.experiments.reload()
    app.offer("mine", lambda o: "environment" in codes(o))
    assert "preparing" not in codes(app.offers()["mine"])  # no "Prepare" button
    row = next(i for i in app.made.plugins.items if i["name"] == "mine")
    assert row["why"]["facts"]["cause"] == "not-prepared" and not row["again"]
    assert row["envProblem"] == row["why"]  # what the Health page says


def test_more_than_three_files_in_the_way_are_counted() -> None:
    error = sources.SourceError("update-files", "u\na\nb\nc\nd\ne")
    said = source_problem(error)
    assert "a, b, c and 2 more." in sentence(said)
    url = "https://giulio:secret@host.example/x.git\na"
    one = source_problem(sources.SourceError("update-files", url))
    for text in words(one).values():
        assert ": a. " in text and "https://host.example/x.git" in text
        assert "secret" not in text


@pytest.mark.skipif(sys.platform == "win32", reason="links need a privilege there")
def test_a_loaded_plugin_nothing_leads_to_is_forgotten(
    app: App, tmp_path: Path
) -> None:
    (tmp_path / "work" / "w").mkdir(parents=True)
    real = created("iv-curve", "far", tmp_path / "work" / "w")
    app.plugins.mkdir(parents=True, exist_ok=True)
    (app.plugins / "far").symlink_to(real)
    app.start()
    app.open_project()
    app.offer("far", ready)
    (app.plugins / "far").unlink()
    app.made.plugins.refresh()
    app.made.plugins.analysing = lambda name: True
    assert told(app, "forget", str(real)) == "in-use"
    app.made.plugins.analysing = lambda name: False
    assert told(app, "forget", str(real)) == "done"
    assert not [i for i in app.made.plugins.items if i["name"] == "far"]
    assert copies.shown(real) is None or not copies.shown(real).copy
    assert (real / "iv_curve.py").is_file()
