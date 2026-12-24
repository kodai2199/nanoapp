"""Reading an author's plugin (M10 R12, R16, R22, R24): one described copy of it, or a mistake
with file and line, kept until the app is reopened. Real uv, offline, and real `sync` processes; every wait is for an
event."""

import os
import subprocess
import sys
import threading
import time
import tomllib
from pathlib import Path

import pytest
from nanoapp_core.problems import Problem
from nanoapp_core import copies, create, environments, plugins, reading, sources
from nanoapp_core.copies import Copies
from nanoapp_core.problems import sentence
from nanoapp_core.reading import Reader, read
from nanoapp_core.settings import plugin_folders
from nanoapp_sdk.manifest import Manifest

from core_support.copies import files_of, fresh, write  # noqa: F401
from core_support.envs import make_thing, needs_uv

pytestmark = [needs_uv, pytest.mark.usefixtures("fresh")]

HOW = {"python": sys.executable, "offline": True}
SDK = Path(__file__).resolve().parents[2] / "nanoapp-sdk"
WAIT = 60.0

EXPERIMENT = """from nanoapp_sdk import Param, experiment


@experiment(name="Demo", columns={"x": "V"})
def demo(run, start: float = Param(1.0, unit="V")):
    run.emit(x=start)
"""
DRIVER = """from pathlib import Path

from nanoapp_sdk import driver as instrument
from nanoapp_sdk import kinds

Path(MARK).touch()


@instrument(name="Box", channels=("main",))
class Box(kinds.SourceMeter):
    def connect(self, address):
        pass

    def set_voltage(self, volts, channel):
        pass

    def set_current_limit(self, amps, channel):
        pass

    def measure_voltage(self, channel):
        return 0.0

    def measure_current(self, channel):
        return 0.0
"""


def project(entry: str = "exp:demo", sdk: Path = SDK, needs: str = "") -> str:
    return (
        '[project]\nname = "plug"\nversion = "0.1.0"\nrequires-python = ">=3.11"\n'
        f'dependencies = ["nanoapp-sdk"{needs}]\n\n[tool.uv]\npackage = false\n\n'
        f"[tool.uv.sources]\nnanoapp-sdk = {{ path = '{sdk.as_posix()}', editable = true }}\n\n"
        f'[tool.nanoapp]\nentries = ["{entry}"]\n'
    )


def plugin(folder: Path, code: str = EXPERIMENT, **more) -> Path:
    return write(folder, {"pyproject.toml": project(**more), "exp.py": code})


@pytest.fixture
def app(tmp_path):
    made = Copies(tmp_path / "data")
    yield made
    made.close()


@pytest.fixture
def home(tmp_path):
    return plugin(tmp_path / "mine" / "plug").resolve()


@pytest.fixture
def opened(app):
    """A reader as the app has it: started, and every home read."""
    made = []

    def make(homes, wait=True, **more) -> Reader:
        reader = Reader(app, homes, lambda _: None, **HOW, **more)
        made.append(reader)
        reader.start()
        for folder in homes() if wait else ():
            done(reader, folder)
        return reader

    yield make
    for reader in made:
        reader.close()


def done(reader: Reader, home: Path) -> None:
    reader.wait(threading.Event(), lambda: reader.state(home) in ("ready", "mistake"))


def parameters(shown: copies.Shown) -> list[str]:
    assert shown.problem is None, sentence(shown.problem)
    return [p.name for p in Manifest.read(shown.copy.folder).specs[0].parameters]


ADDED = EXPERIMENT.replace('="V")):', '="V"), stop: float = Param(2.0)):')


def test_missing_lock_is_made(app, home):
    assert not (home / "uv.lock").exists()
    assert parameters(read(app, home, **HOW)) == ["start"]
    assert (home / "uv.lock").is_file()


def test_only_uv_lock_is_written_at_home(app, home):
    write(home, {"table.csv": "1\n"})
    before = {name: (home / name).read_bytes() for name in files_of(home)}
    assert read(app, home, **HOW).problem is None
    after = {name: (home / name).read_bytes() for name in files_of(home)}
    assert after.pop("uv.lock") and after == before


def test_a_new_parameter_needs_no_build(app, home, monkeypatch):
    assert parameters(read(app, home, **HOW)) == ["start"]
    for name in ("lock", "prepare"):
        monkeypatch.setattr(environments, name, None)
    write(home, {"exp.py": ADDED})
    assert parameters(read(app, home, **HOW)) == ["start", "stop"]


def test_a_folder_that_cannot_be_read_is_a_mistake(opened, app, home, monkeypatch):
    real = app.take

    def take(folder):
        raise PermissionError(13, "Permission denied", str(folder / "exp.py"))

    monkeypatch.setattr(app, "take", take)
    reader = opened(lambda: [home])
    problem = copies.shown(home).problem
    assert reader.state(home) == "mistake" and problem.code == "folder-unread"
    assert problem.facts["detail"] == "exp.py: Permission denied"
    assert "environment" not in sentence(problem)
    monkeypatch.setattr(app, "take", real)
    reader.read(home)
    done(reader, home)
    assert reader.state(home) == "ready"


def test_src_plugin_is_read(app, tmp_path):
    text = project(entry="mylib.exp:demo")
    home = write(
        tmp_path / "plug",
        {
            "pyproject.toml": text,
            "src/mylib/__init__.py": "",
            "src/mylib/exp.py": EXPERIMENT,
        },
    )
    assert parameters(read(app, home, **HOW)) == ["start"]


@pytest.mark.parametrize(
    "line",
    [
        "open(Path(__file__).parent / 'no.csv')",
        "raise ValueError(repr(__file__))",
        "raise ValueError(Path(__file__).as_uri())",
    ],
)
def test_messages_name_the_author_file(app, tmp_path, line):
    code = f"from pathlib import Path\n{line}\n"
    home = plugin(tmp_path / "Université a b" / "plug", code).resolve()
    shown = read(app, home, **HOW)
    text = shown.problem.facts["text"]
    assert text.startswith("exp.py:2: ") and "plug" in text
    assert "copies" not in text


@pytest.mark.parametrize(
    "default",
    [
        "str(Path(__file__).parent / 'table.csv')",
        "(Path(__file__).parent / 'table.csv').as_uri()",
        "str(Path(__file__).parents[1])",
    ],
)
def test_a_value_holding_the_copy_path_is_refused(app, tmp_path, default):
    code = "from pathlib import Path\n" + EXPERIMENT.replace(
        'start: float = Param(1.0, unit="V")', f"table: str = Param({default})"
    ).replace("x=start", "x=1.0")
    shown = read(app, plugin(tmp_path / "plug", code), **HOW)
    assert shown.problem.code == "copy-path"
    assert shown.problem.facts["name"] == "table"


@pytest.mark.parametrize(
    "files, code, facts",
    [
        ({}, "def other(): pass\n", {"line": 14, "entry": "exp:demo"}),
        ({}, "import os\nos._exit(0)\n", None),
    ],
)
def test_a_reading_that_gives_no_manifest(app, tmp_path, files, code, facts):
    shown = read(app, plugin(tmp_path / "plug", code), **HOW)
    assert shown.copy is None
    if facts:
        assert (shown.problem.code, dict(shown.problem.facts)) == (
            "entry-missing",
            facts,
        )
    else:
        assert shown.problem.code == "program-ended"
        assert dict(shown.problem.facts) == {"file": "exp.py", "code": 0, "detail": ""}


def test_a_plugin_that_prints_without_end(app, tmp_path):
    code = "import sys\nfor _ in range(10000):\n    print('x' * 100)\n" + EXPERIMENT
    code += "sys.stderr.write('y' * 3_000_000)\n"
    assert parameters(read(app, plugin(tmp_path / "plug", code), **HOW)) == ["start"]


def appeared(path: Path) -> None:
    """Wait for a file a plugin writes."""
    pause = threading.Event()
    for _ in range(int(WAIT / 0.01)):
        if path.exists():
            return
        pause.wait(0.01)
    raise AssertionError(f"{path} never appeared")


@pytest.fixture
def started(app):
    """A reader that is reading its homes; closed at the end."""
    made = []

    def make(*homes) -> Reader:
        reader = Reader(app, lambda: list(homes), lambda _: None, **HOW)
        made.append(reader)
        reader.start()
        return reader

    yield make
    for reader in made:
        reader.close()


def alive(pid: int) -> bool:
    try:
        stat = Path(f"/proc/{pid}/stat").read_text()
    except OSError:
        return False
    return stat.rsplit(")", 1)[1].split()[0] != "Z"


def gone(*pids: int) -> None:
    """Wait for processes that are not ours to end."""
    pause = threading.Event()
    for _ in range(1000):
        if not any(map(alive, pids)):
            return
        pause.wait(0.01)
    raise AssertionError(f"still alive: {[p for p in pids if alive(p)]}")


def endless(mark: Path) -> str:
    """Code that starts a child and never finishes loading; `mark` gets both process numbers."""
    return (
        "import os, pathlib, subprocess, sys\n"
        "child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(600)'])\n"
        f"pathlib.Path({str(mark)!r} + '.tmp').write_text(f'{{os.getpid()}} {{child.pid}}')\n"
        f"os.replace({str(mark)!r} + '.tmp', {str(mark)!r})\n"
        "while True:\n    pass\n"
    )


linux = pytest.mark.skipif(sys.platform != "linux", reason="reads /proc")


@linux
def test_endless_file_is_stopped(app, tmp_path):
    mark = tmp_path / "pids"
    home = plugin(tmp_path / "plug", endless(mark))
    shown = read(app, home, timeout=1.5, **HOW)
    assert shown.problem.code == "plugin-endless"
    assert dict(shown.problem.facts) == {"file": "exp.py", "seconds": 2}
    gone(*map(int, mark.read_text().split()))


@linux
def test_close_ends_a_reading_and_its_children(started, tmp_path):
    mark = tmp_path / "pids"
    reader = started(plugin(tmp_path / "plug", endless(mark)))
    appeared(mark)
    reader.close()
    gone(*map(int, mark.read_text().split()))


@linux
def test_a_killed_app_takes_its_reading_with_it(tmp_path):
    mark = tmp_path / "pids"
    home = plugin(tmp_path / "plug", endless(mark))
    app = subprocess.Popen(
        [
            sys.executable,
            "-c",
            "import sys; from nanoapp_core import copies, reading\n"
            "reading.read(copies.Copies(sys.argv[1]), sys.argv[2], "
            "python=sys.executable, offline=True)",
            str(tmp_path / "data"),
            str(home),
        ]
    )
    try:
        pause = threading.Event()
        for _ in range(int(WAIT / 0.01)):
            if mark.exists() or app.poll() is not None:
                break
            pause.wait(0.01)
        pids = list(map(int, mark.read_text().split()))
    finally:
        app.kill()
        app.wait()
    gone(*pids)


def test_slow_build_does_not_stop_another_plugin(started, tmp_path, monkeypatch):
    slow = plugin(tmp_path / "slow" / "plug").resolve()
    quick = plugin(tmp_path / "quick" / "plug").resolve()
    release = threading.Event()
    real = environments.lock

    def lock(name, home, **options):
        if home == slow:
            assert release.wait(WAIT)
        return real(name, home, **options)

    monkeypatch.setattr(environments, "lock", lock)
    reader = started(slow, quick)
    done(reader, quick)
    assert reader.state(slow) in ("reading", "preparing")  # at its lock or before
    release.set()
    done(reader, slow)


def box(folder: Path, mark: Path, code: str = DRIVER) -> Path:
    return plugin(folder, code.replace("MARK", repr(str(mark))), entry="exp:Box")


def test_git_and_shipped_never_read(tmp_path):
    settings, shipped, checkout = (tmp_path / n for n in ("settings", "app", "repo"))
    dropped = plugin(settings / "plugins" / "dropped")
    added = plugin(tmp_path / "added")
    cloned = plugin(settings / "plugins" / "cloned")
    plugin(settings / "plugins" / ".incoming")
    write(settings / "plugins" / "notes", {"readme.txt": ""})
    sources.add_folder(settings, added)  # never generated
    for root in (shipped, checkout):
        sources.add_folder(settings, plugin(root / "one"))
    record = sources.record_path(settings)
    record.write_text(
        record.read_text(encoding="utf-8")
        + f"[[plugin]]\nkind = 'git'\npath = '{cloned}'\nurl = 'u'\n",
        encoding="utf-8",
    )
    assert tomllib.loads(record.read_text(encoding="utf-8"))
    found = sources.authors(settings, shipped=shipped, checkout=checkout)
    assert found == sorted([dropped.resolve(), added.resolve()])
    for folder in (dropped, added, cloned, shipped / "one", tmp_path):
        only = sources.authors(
            settings, shipped=shipped, checkout=checkout, only=folder.resolve()
        )
        assert only == [f for f in found if f == folder.resolve()]


def old_sdk(folder: Path) -> Path:
    """An SDK from before the app could ask it for a report."""
    return write(
        folder,
        {
            "pyproject.toml": '[project]\nname = "nanoapp-sdk"\nversion = "0.1.0"\n'
            '[build-system]\nrequires = ["uv_build>=0.9"]\nbuild-backend = "uv_build"\n',
            "src/nanoapp_sdk/__init__.py": "",
            "src/nanoapp_sdk/__main__.py": "import sys\n"
            "sys.exit('error: unrecognized arguments: --report')\n",
        },
    )


def test_older_sdk_gives_the_two_lines(app, tmp_path):
    old = old_sdk(tmp_path / "old-sdk")
    make_thing(tmp_path, "thing", "1.0.0")
    home = plugin(tmp_path / "plug", sdk=old, needs=', "nanoapp-sdk<0.2", "thing"')
    text = (home / "pyproject.toml").read_text(encoding="utf-8")
    text = text.replace(
        "[tool.uv.sources]\n",
        "[tool.uv.sources]\nthing = { path = '../thing-1.0.0' }\n",
    )
    (home / "pyproject.toml").write_text(text, encoding="utf-8")
    shown = read(app, home, **HOW)
    assert shown.problem.code == "sdk-old"
    dependencies, source = shown.problem.facts["lines"].split("\n")
    assert '"thing"' in dependencies and dependencies.endswith("  # [project]")
    assert source == f"nanoapp-sdk = {create.sdk_source()}  # [tool.uv.sources]"
    text = (home / "pyproject.toml").read_text(encoding="utf-8").split("\n")
    text = [dependencies if x.startswith("dependencies =") else x for x in text]
    text = [source if x.startswith("nanoapp-sdk =") else x for x in text]
    (home / "pyproject.toml").write_text("\n".join(text), encoding="utf-8")
    assert parameters(read(app, home, **HOW)) == ["start"]


def test_a_broken_pyproject_names_its_line(app, home):
    write(home, {"pyproject.toml": "[project\n"})
    shown = read(app, home, **HOW)
    assert shown.problem.code == "manifest"
    assert "line 1" in shown.problem.facts["detail"]


@pytest.fixture
def held(monkeypatch):
    """`uv lock` runs until its reading is stopped; `started` is set when it begins."""
    started = threading.Event()
    real = environments.lock

    def lock(*args, **options):
        started.set()
        assert options["stop"].wait(WAIT)
        return real(*args, **options)

    monkeypatch.setattr(environments, "lock", lock)
    return started


@linux
def test_a_forgotten_plugin_ends_its_reading_and_its_children(started, tmp_path):
    mark = tmp_path / "pids"
    home = plugin(tmp_path / "plug", endless(mark))
    reader = started(home)
    appeared(mark)
    reader.forget(home)
    gone(*map(int, mark.read_text().split()))


@pytest.mark.parametrize(
    "files, entry, named",
    [
        (
            {"src/mylib/__init__.py": "", "src/mylib/exp.py": ""},
            "mylib.exp",
            "src/mylib/exp.py",
        ),
        ({"pkg/__init__.py": ""}, "pkg", "pkg/__init__.py"),
    ],
)
def test_the_file_that_never_loads_is_named(app, tmp_path, files, entry, named):
    files[named] = "while True:\n    pass\n"
    home = write(
        tmp_path / "plug", {**files, "pyproject.toml": project(f"{entry}:demo")}
    )
    shown = read(app, home, timeout=1.5, **HOW)
    assert shown.problem.facts["file"] == named


def test_no_message_sends_the_author_to_a_terminal(app, home):
    with open(home / "pyproject.toml", "a", encoding="utf-8") as file:
        file.write('\n[[tool.nanoapp.declared]]\nentry = "exp:demo"\n')
    text = read(app, home, **HOW).problem.facts["text"]
    assert "outside the nanoapp markers" in text and "python -m" not in text


def test_an_offline_failure_is_not_kept_for_a_copy(app, home, monkeypatch):
    """The copy is the same after an undo; whether its environment can be made is not."""
    real = environments.prepare

    def offline(*args, **options):
        raise environments.EnvironmentProblem(
            "plug", "build-failed", "no", network="no-connection"
        )

    monkeypatch.setattr(environments, "prepare", offline)
    assert read(app, home, **HOW).problem is not None
    monkeypatch.setattr(environments, "prepare", real)
    assert read(app, home, **HOW).problem is None


def test_a_pyproject_that_is_not_utf8_stays_an_author(opened, tmp_path):
    settings = tmp_path / "settings"
    home = plugin(settings / "plugins" / "plug").resolve()
    good = (home / "pyproject.toml").read_bytes()
    (home / "pyproject.toml").write_bytes(good + b"# caf\xe9\n")

    def authors() -> list[Path]:
        return sources.authors(settings, shipped=None, checkout=None)

    assert authors() == [home]
    opened(authors)
    shown = copies.shown(home)
    assert shown.problem.code == "manifest"
    line = good.count(b"\n") + 1
    assert f"line {line}" in shown.problem.facts["detail"]
    found = sources.plugins._read(home, sources.plugins.current_system())
    assert found.problem.code == "manifest"


def test_close_does_not_wait_for_an_endless_reading(started, tmp_path):
    mark = tmp_path / "loading"
    code = (
        f"import pathlib\npathlib.Path({str(mark)!r}).touch()\nwhile True:\n    pass\n"
    )
    reader = started(plugin(tmp_path / "plug", code))
    appeared(mark)
    closing = threading.Thread(target=reader.close)
    closing.start()
    closing.join(10.0)  # the time limit of a reading is 60 s
    assert not closing.is_alive()


def test_a_reading_that_ends_after_the_plugin_went_shows_nothing(
    started, home, monkeypatch
):
    real = reading.read
    ended, release = threading.Event(), threading.Event()

    def late(*args, **options):
        found = real(*args, **options)
        ended.set()
        assert release.wait(WAIT)
        return found

    monkeypatch.setattr(reading, "read", late)
    reader = started(home)
    assert ended.wait(WAIT)
    reader.forget(home)
    release.set()
    reader.close()
    assert copies.shown(home) is None


def test_a_driver_is_read_like_any_other(opened, tmp_path):
    mark = tmp_path / "imported"
    home = plugin(
        tmp_path / "plug", DRIVER.replace("MARK", repr(str(mark))), entry="exp:Box"
    ).resolve()
    opened(lambda: [home])
    assert mark.exists() and copies.shown(home).problem is None


@pytest.mark.parametrize("ahead, code", [(1, "sdk-old"), (-1, "sdk-new")])
def test_another_protocol(app, home, monkeypatch, ahead, code):
    monkeypatch.setattr(reading, "PROTOCOL", reading.PROTOCOL + ahead)
    assert read(app, home, **HOW).problem.code == code


@linux
def test_a_child_that_keeps_stderr_costs_little(app, tmp_path):
    mark = tmp_path / "pid"
    code = (
        "import pathlib, subprocess, sys\n"
        "child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'],\n"
        "    stdout=subprocess.DEVNULL, start_new_session=True)\n"
        f"pathlib.Path({str(mark)!r}).write_text(str(child.pid))\n"
    )
    home = plugin(tmp_path / "plug", code + EXPERIMENT)
    read(app, tmp_path / "plug", **HOW)  # the environment is made
    write(home, {"exp.py": code + ADDED})
    os.kill(int(mark.read_text()), 9)
    began = time.monotonic()
    try:
        assert read(app, home, **HOW).problem is None
        assert time.monotonic() - began < 4.0
    finally:
        os.kill(int(mark.read_text()), 9)


# --- a plugin is read once ------------------------------------------------------------------


@pytest.mark.parametrize("kind", ["user", "folder", "hidden"])
@pytest.mark.parametrize("away", ["folder", "pyproject.toml"])
def test_a_loaded_plugin_outlives_its_folder(opened, tmp_path, kind, away):
    settings = tmp_path / "settings"
    (settings / "plugins").mkdir(parents=True)
    parent = tmp_path / "mine" if kind == "folder" else settings / "plugins"
    home = plugin(parent / "plug").resolve()
    if kind == "folder":
        sources.add_folder(settings, home)
    if kind == "hidden":  # another one of the same folder is hidden
        other = plugin(settings / "plugins" / "other")
        sources.hide(settings, other, True)
    reader = opened(lambda: [home])
    copy = copies.shown(home).copy
    gone = home if away == "folder" else home / away
    gone.rename(tmp_path / "gone")

    def listed() -> list[tuple[str, Path]]:
        folders = plugin_folders(settings, None)
        return [(p.name, p.folder) for p in plugins.find(folders)]

    assert listed() == [("plug", copy.folder)]
    reader.read(home)
    (tmp_path / "gone").rename(gone)
    write(home, {"exp.py": ADDED})
    reader.read(home)
    assert copies.shown(home).copy == copy and listed() == [("plug", copy.folder)]
    if kind == "folder":
        gone.rename(tmp_path / "gone")
        sources.forget(settings, sources.read(settings)[0])
        reader.forget(home)
        assert listed() == []


def entries(settings: Path) -> dict[Path, str]:
    """What is listed, by home: "ready", or the problem's code."""
    found = plugins.find(plugin_folders(settings, None))
    assert len(found) == len({p.home or p.folder for p in found})  # one home, once
    return {p.home or p.folder: p.problem.code if p.problem else "ready" for p in found}


@pytest.mark.parametrize("how", ["copied", "renamed", "added elsewhere"])
def test_the_first_loaded_keeps_the_name(opened, tmp_path, how, monkeypatch):
    monkeypatch.setattr(copies, "_is_author", lambda home: True)
    settings = tmp_path / "settings"
    first = plugin(settings / "plugins" / "plug").resolve()
    reader = opened(lambda: [first])
    copy = copies.shown(first).copy
    if how == "added elsewhere":
        second = plugin(tmp_path / "mine" / "plug", ADDED).resolve()
        sources.add_folder(settings, second)
    elif how == "renamed":
        second = first.rename(first.with_name("plug2"))
        write(second, {"exp.py": ADDED})
    else:  # listed before the loaded one
        second = plugin(first.with_name("a-backup"), ADDED).resolve()

    def expected() -> None:
        assert entries(settings) == {first: "ready", second: "duplicate"}
        (held,) = [
            p for p in plugins.find(plugin_folders(settings, None)) if p.problem is None
        ]
        assert held.folder == copy.folder

    expected()  # with the other not read yet
    reader.read(second)
    done(reader, second)
    expected()
    if how == "added elsewhere":
        first.rename(tmp_path / "gone")
        expected()
    reader.forget(first)
    assert entries(settings)[second] == "ready"


@pytest.mark.skipif(sys.platform == "win32", reason="links need privilege")
@pytest.mark.parametrize("change", ["moved", "removed", "pointed elsewhere"])
def test_a_linked_plugin_stays_with_its_copy(opened, tmp_path, change):
    settings = tmp_path / "settings"
    (settings / "plugins").mkdir(parents=True)
    real = plugin(tmp_path / "real" / "far").resolve()
    link = settings / "plugins" / "far"
    link.symlink_to(real, target_is_directory=True)
    reader = opened(lambda: sources.authors(settings, shipped=None, checkout=None))
    copy = copies.shown(real).copy
    assert entries(settings) == {real: "ready"}
    if change == "moved":
        real.rename(tmp_path / "gone")
    else:
        link.unlink()
    if change == "pointed elsewhere":
        other = plugin(tmp_path / "other" / "far", ADDED).resolve()
        link.symlink_to(other, target_is_directory=True)
        reader.read(link)
        done(reader, other)
        assert entries(settings) == {real: "ready", other: "duplicate"}
    else:
        assert entries(settings) == {real: "ready"}
    (held,) = [
        p for p in plugins.find(plugin_folders(settings, None)) if p.problem is None
    ]
    assert held.folder == copy.folder


@pytest.mark.skipif(sys.platform == "win32", reason="links need privilege")
def test_a_link_and_its_target_are_one_plugin(opened, tmp_path):
    settings = tmp_path / "settings"
    (settings / "plugins").mkdir(parents=True)
    real = plugin(tmp_path / "real" / "far").resolve()
    (settings / "plugins" / "far").symlink_to(real, target_is_directory=True)
    sources.add_folder(settings, real)
    opened(lambda: [real])
    assert entries(settings) == {real: "ready"}


def test_a_project_file_gone_at_the_copy_is_the_folders_trouble(app, home, monkeypatch):
    real = app.take

    def take(folder):
        (folder / "pyproject.toml").rename(folder / "saving")
        return real(folder)

    monkeypatch.setattr(app, "take", take)
    problem = read(app, home, **HOW).problem
    assert problem.code == "folder-unread"
    assert problem.facts["detail"].startswith("pyproject.toml: ")


def test_a_failed_one_is_read_again_by_hand(opened, home):
    write(home, {"exp.py": "x = (\n"})
    reader = opened(lambda: [home])
    shown = copies.shown(home)
    assert shown.copy is None and shown.problem.code == "plugin-mistake"
    assert "exp.py:1: SyntaxError" in shown.problem.facts["text"]
    write(home, {"exp.py": EXPERIMENT})
    assert reader.state(home) == "mistake"
    reader.read(home)
    done(reader, home)
    assert parameters(copies.shown(home)) == ["start"]


def test_a_forgotten_one_is_read_anew(opened, home):
    reader = opened(lambda: [home])
    reader.forget(home)
    assert copies.shown(home) is None
    write(home, {"exp.py": ADDED})
    reader.read(home)
    done(reader, home)
    assert parameters(copies.shown(home)) == ["start", "stop"]


def test_nothing_is_read_before_the_start(app, home):
    reader = Reader(app, lambda: [home], lambda _: None, **HOW)
    reader.read(home)  # tidy may be moving old environments aside
    assert copies.shown(home) is None and reader.state(home) == "reading"
    reader.start()
    done(reader, home)
    assert reader.state(home) == "ready"
    reader.close()


def test_forgetting_ends_its_reading(app, home, held):
    reader = Reader(app, lambda: [home], lambda _: None, **HOW)
    reader.start()
    assert held.wait(WAIT)
    reader.forget(home)
    assert reader.state(home) == "reading"
    reader.close()
    assert copies.shown(home) is None


@pytest.mark.parametrize("who", ["stop", "close"])
def test_wait_obeys_stop(app, home, held, who):
    reader = Reader(app, lambda: [home], lambda _: None, **HOW)
    reader.start()
    assert held.wait(WAIT)
    stop = threading.Event()
    waiting = threading.Thread(target=reader.wait, args=(stop, lambda: False))
    waiting.start()
    closing = threading.Thread(target=stop.set if who == "stop" else reader.close)
    closing.start()
    waiting.join(WAIT)
    assert not waiting.is_alive()
    reader.close()
    closing.join(WAIT)


@pytest.mark.parametrize("times, state", [(1, "ready"), (reading._TRIES, "mistake")])
def test_dependencies_that_keep_changing_end_as_a_mistake(
    opened, home, monkeypatch, times, state
):
    real, tried = environments.prepare, []

    def prepare(*args, **options):
        tried.append(1)
        if len(tried) <= times:
            raise environments.ChangedMeanwhile("plug")
        return real(*args, **options)

    monkeypatch.setattr(environments, "prepare", prepare)
    assert opened(lambda: [home]).state(home) == state
    if state == "mistake":
        assert copies.shown(home).problem.code == "kept-changing"


def test_two_of_one_name_at_the_opening_go_by_the_list(opened, tmp_path, monkeypatch):
    """R6: the first listed wins, also when the other is read first."""
    monkeypatch.setattr(copies, "_is_author", lambda home: True)
    settings = tmp_path / "settings"
    first = plugin(settings / "plugins" / "plug").resolve()
    second = plugin(tmp_path / "mine" / "plug", ADDED).resolve()
    sources.add_folder(settings, second)
    gate, real = threading.Event(), reading._describe

    def slow(copy, *args):
        if copy.home == first:
            gate.wait(30)
        return real(copy, *args)

    monkeypatch.setattr(reading, "_describe", slow)
    reader = opened(lambda: [first, second], wait=False)
    done(reader, second)
    assert copies.shown(first).problem.code == "plugin-reading"
    assert entries(settings)[second] == "duplicate"
    gate.set()
    done(reader, first)
    assert entries(settings) == {first: "ready", second: "duplicate"}


@pytest.mark.parametrize("copied", [True, False])
def test_an_uncopied_plugin_keeps_its_name(opened, tmp_path, monkeypatch, copied):
    """R5: what came with the app, a checkout or Git is not replaced by an author's one."""
    plugin(tmp_path / "git" / "plug").resolve()
    mine = plugin(tmp_path / "settings" / "plugins" / "plug", ADDED).resolve()
    monkeypatch.setattr(copies, "_is_author", lambda home: home == mine)
    if copied:
        opened(lambda: [mine])
    found = plugins.find([tmp_path / "settings" / "plugins", tmp_path / "git"])
    duplicates = {p.home for p in found if p.problem and p.problem.code == "duplicate"}
    assert duplicates == {mine}


def test_a_loaded_plugin_is_found_in_no_folder_given(opened, tmp_path):
    """R7: whoever keeps the folders it was made with still finds a plugin moved away."""
    home = plugin(tmp_path / "settings" / "plugins" / "plug").resolve()
    opened(lambda: [home])
    folders = plugin_folders(tmp_path / "settings", None)
    home.rename(tmp_path / "gone")
    assert [p.folder for p in plugins.find(folders)] == [copies.shown(home).copy.folder]


def test_until_it_has_started_every_plugin_is_still_to_be_read(app, home):
    """An opening of the instruments waits for this: old environments may still be moving."""
    reader = Reader(app, lambda: [home], lambda _: None, **HOW)
    try:
        assert reader.pending(home) == "reading"
    finally:
        reader.close()


def test_a_start_that_fails_leaves_nothing_to_wait_for(app, home):
    def homes():
        raise OSError("gone")

    reader = Reader(app, homes, lambda _: None, **HOW)
    try:
        with pytest.raises(OSError):
            reader.start()
        assert reader.pending(home) == ""
    finally:
        reader.close()


@pytest.mark.parametrize("detail", ["", "Aborted"])
def test_a_program_that_ended_says_what_to_do(detail):
    facts = {"file": "a.py", "code": 3} | ({"detail": detail} if detail else {})
    assert "press Prepare again" in sentence(Problem("program-ended", facts))


def test_a_dot_folder_added_by_hand_is_listed_and_read(opened, tmp_path):
    settings = tmp_path / "settings"
    home = plugin(tmp_path / "work" / ".mine").resolve()
    plugin(settings / "plugins" / ".skipped")
    sources.add_folder(settings, home)
    folders = plugin_folders(settings, None)
    assert [p.folder for p in plugins.find(folders)] == [home]
    assert sources.authors(settings, shipped=None, checkout=None) == [home]
    assert opened(lambda: [home]).state(home) == "ready"


def test_at_most_four_are_read_at_once_and_a_build_holds_no_place(
    app, tmp_path, monkeypatch
):
    slow = [f"build{n}" for n in range(4)]
    names = [*slow, *(f"plug{n}" for n in range(6))]
    homes = [plugin(tmp_path / name / name).resolve() for name in names]
    going, built = [], threading.Event()
    let = threading.Event()

    def described(copy, *_):
        going.append(copy.home)
        let.wait(WAIT)
        return Problem("plugin-mistake", {"text": "x"})

    monkeypatch.setattr(reading, "_describe", described)
    env = reading.environments
    monkeypatch.setattr(env, "is_current", lambda folder: folder.name not in slow)
    monkeypatch.setattr(env, "lock", lambda *a, **k: built.wait(3 * WAIT))
    monkeypatch.setattr(env, "prepare", lambda *a, **k: None)
    reader = Reader(app, lambda: homes, lambda _: None)
    reader.start()
    try:
        reader.wait(threading.Event(), lambda: len(going) >= 4)
        time.sleep(0.2)  # time for a fifth that must not come
        assert len(going) == 4
    finally:
        let.set()
    for home in homes[4:]:
        done(reader, home)
    assert all(reader.state(home) != "mistake" for home in homes[:4])  # still building
    built.set()
    for home in homes[:4]:
        done(reader, home)
    reader.close()
