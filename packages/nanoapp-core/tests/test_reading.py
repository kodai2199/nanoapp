"""Reading an author's plugin (M10 R11, R12, R16, R22, R24): a save becomes a described copy, or a
mistake with file and line. Real uv, offline, and real `sync` processes; every wait is for an
event."""

import os
import queue
import shutil
import subprocess
import sys
import threading
import time
import tomllib
from pathlib import Path

import pytest
from nanoapp_core import copies, create, environments, plugins, reading, sources
from nanoapp_core.copies import Copies
from nanoapp_core.problems import sentence
from nanoapp_core.reading import Reader, has_driver, read
from nanoapp_core.settings import plugin_folders
from nanoapp_sdk.manifest import Manifest
from nanoapp_sdk.problem import Problem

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


@pytest.fixture(autouse=True)
def outcomes(monkeypatch):
    monkeypatch.setattr(reading, "_outcomes", {})


@pytest.fixture
def app(tmp_path):
    made = Copies(tmp_path / "data")
    yield made
    made.close()


@pytest.fixture
def home(tmp_path):
    return plugin(tmp_path / "mine" / "plug").resolve()


class Watched:
    """A reader on tiny ticks, and what it says."""

    def __init__(self, app, homes, **more):
        self.homes = list(homes)
        self.changes: queue.Queue = queue.Queue()
        self.ticks = threading.Condition()
        self.count = 0
        more = {"every": 0.01, **HOW, **more}
        self.reader = Reader(app, self._homes, self.changes.put, **more)

    def _homes(self):
        with self.ticks:
            self.count += 1
            self.ticks.notify_all()
        return list(self.homes)

    def until(self, home: Path, *states: str) -> copies.Shown:
        while True:
            shown = copies.shown(home)  # first: a reading may begin after the state
            if self.reader.state(home) in states:
                return shown
            self.changes.get(timeout=WAIT)

    def looked(self, times: int = 4) -> None:
        with self.ticks:
            wanted = self.count + times
            assert self.ticks.wait_for(lambda: self.count >= wanted, WAIT)


@pytest.fixture
def watched(app):
    made = []

    def make(*homes, **more) -> Watched:
        one = Watched(app, homes, **more)
        made.append(one)
        one.reader.start()
        return one

    yield make
    for one in made:
        one.reader.close()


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


def test_a_save_being_read_says_so(watched, home, monkeypatch):
    seen = watched(home)
    good = seen.until(home, "ready")
    begun, go, real = threading.Event(), threading.Event(), reading._describe

    def held(*args):
        begun.set()
        assert go.wait(WAIT)
        return real(*args)

    monkeypatch.setattr(reading, "_describe", held)
    write(home, {"exp.py": ADDED})
    assert begun.wait(WAIT)
    now = copies.shown(home)
    assert (now.copy, now.problem.code) == (good.copy, "plugin-reading")
    assert seen.reader.state(home) == "reading"
    go.set()
    while copies.shown(home).copy == good.copy:
        seen.changes.get(timeout=WAIT)
    assert parameters(copies.shown(home)) == ["start", "stop"]


def test_new_parameter_without_uv(watched, home, monkeypatch):
    seen = watched(home)
    assert parameters(seen.until(home, "ready")) == ["start"]
    calls = []
    for name in ("lock", "prepare"):
        monkeypatch.setattr(environments, name, lambda *a, **k: calls.append(1))
    write(home, {"exp.py": ADDED})
    while parameters(seen.until(home, "ready")) != ["start", "stop"]:
        seen.changes.get(timeout=WAIT)
    assert not calls


def test_a_copy_read_well_is_not_read_twice(app, home, monkeypatch):
    first = read(app, home, **HOW)
    monkeypatch.setattr(reading, "_describe", None)
    assert read(app, home, **HOW) == first


def test_failed_reading_keeps_the_good_copy(watched, home):
    seen = watched(home)
    good = seen.until(home, "ready").copy
    write(home, {"exp.py": "x = (\n"})
    shown = seen.until(home, "mistake")
    assert shown.copy == good
    assert shown.problem.code == "plugin-mistake"
    assert shown.problem.facts["text"] == "exp.py:1: SyntaxError: '(' was never closed"


def test_again_after_offline_succeeds(watched, home, monkeypatch):
    real = environments.lock

    def offline(*args, **options):
        raise environments.EnvironmentProblem(
            "plug", "build-failed", "no", network="no-connection"
        )

    monkeypatch.setattr(environments, "lock", offline)
    seen = watched(home)
    assert seen.until(home, "mistake").problem.facts["cause"] == "no-connection"
    monkeypatch.setattr(environments, "lock", real)
    seen.looked()  # nothing changed: not tried again by itself
    assert seen.reader.state(home) == "mistake"
    seen.reader.again(home)
    assert parameters(seen.until(home, "ready")) == ["start"]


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


def test_save_during_a_reading_is_read_next(watched, home, tmp_path):
    # the first reading waits for a file this test makes, so the save lands inside it
    gate, loading = tmp_path / "gate", tmp_path / "loading"
    slow = (
        "import pathlib, time\n"
        f"pathlib.Path({str(loading)!r}).touch()\n"
        f"while not pathlib.Path({str(gate)!r}).exists():\n    time.sleep(0.005)\n"
    )
    write(home, {"exp.py": slow + EXPERIMENT})
    seen = watched(home)
    appeared(loading, seen)
    write(home, {"exp.py": ADDED})
    gate.touch()
    while True:
        seen.changes.get(timeout=WAIT)
        shown = copies.shown(home)
        good = shown and shown.copy and shown.problem is None
        if good and parameters(shown) == ["start", "stop"]:
            return


def appeared(path: Path, seen: Watched) -> None:
    """Wait, tick by tick, for a file a plugin writes."""
    for _ in range(int(WAIT / 0.01)):
        if path.exists():
            return
        seen.looked(1)
    raise AssertionError(f"{path} never appeared")


def test_its_own_lock_file_is_no_save(watched, home, monkeypatch):
    reads = []
    real = reading._reading

    def counted(*args, **options):
        reads.append(1)
        return real(*args, **options)

    monkeypatch.setattr(reading, "_reading", counted)
    seen = watched(home)
    seen.until(home, "ready")
    seen.looked()
    assert reads == [1]


def quiet(app, watched, home, monkeypatch) -> tuple[Watched, list]:
    """A reader that has read `home`, and the looks its later readings begin from."""
    seen = watched(home)
    seen.until(home, "ready")
    seen.looked()
    reads = []
    real = reading._reading

    def counted(*args, **options):
        reads.append((home / "exp.py").read_bytes())
        return real(*args, **options)

    monkeypatch.setattr(reading, "_reading", counted)
    return seen, reads


def test_two_halves_read_once(app, watched, home, monkeypatch):
    seen, reads = quiet(app, watched, home, monkeypatch)
    # one change per look, so no two looks in a row agree until the file is whole
    real, pieces = (
        app.look,
        [ADDED[: n + 1] for n in range(0, len(ADDED), 20)] + [ADDED],
    )
    left = list(pieces)

    def look(folder):
        if left:
            (folder / "exp.py").write_bytes(left.pop(0).encode())
        return real(folder)

    monkeypatch.setattr(app, "look", look)
    seen.looked(len(pieces) + 4)
    seen.until(home, "ready")
    assert reads == [ADDED.encode()]


@pytest.mark.parametrize("newline", ["\n", "\r\n"])
def test_rename_save(app, watched, home, monkeypatch, newline):
    seen, reads = quiet(app, watched, home, monkeypatch)
    write(home, {".exp.py.swp": "junk"})
    seen.looked()
    assert not reads  # an editor's file beside it is no save
    temporary = home / "exp.py.tmp"
    temporary.write_bytes(ADDED.replace("\n", newline).encode())
    os.replace(temporary, home / "exp.py")
    while parameters(seen.until(home, "ready")) != ["start", "stop"]:
        seen.changes.get(timeout=WAIT)


def test_a_folder_that_goes_is_forgotten(watched, home):
    seen = watched(home)
    seen.until(home, "ready")
    seen.homes.clear()
    seen.looked()
    assert copies.shown(home) is None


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
def test_close_ends_a_reading_and_its_children(watched, tmp_path):
    mark = tmp_path / "pids"
    seen = watched(plugin(tmp_path / "plug", endless(mark)))
    appeared(mark, seen)
    seen.reader.close()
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


def test_slow_build_does_not_stop_another_plugin(watched, tmp_path, monkeypatch):
    slow = plugin(tmp_path / "slow" / "plug").resolve()
    quick = plugin(tmp_path / "quick" / "plug").resolve()
    release = threading.Event()
    real = environments.lock

    def lock(name, home, **options):
        if home == slow:
            assert release.wait(WAIT)
        return real(name, home, **options)

    monkeypatch.setattr(environments, "lock", lock)
    seen = watched(slow, quick)
    seen.until(quick, "ready")
    assert seen.reader.state(slow) == "reading"
    release.set()
    seen.until(slow, "ready")


def box(folder: Path, mark: Path, code: str = DRIVER) -> Path:
    return plugin(folder, code.replace("MARK", repr(str(mark))), entry="exp:Box")


def test_driver_code_not_imported_by_the_watcher(watched, tmp_path):
    mark = tmp_path / "imported"
    home = box(tmp_path / "plug", mark).resolve()
    seen = watched(home)
    seen.until(home, "new")
    assert not mark.exists() and copies.shown(home) is None
    assert seen.reader.drivers() == [home]
    results = seen.reader.read_drivers([home], threading.Event())
    assert mark.exists() and results[home].problem is None
    assert copies.shown(home) is None  # nothing shown until `show`
    seen.reader.show(results)
    assert seen.reader.state(home) == "ready" and seen.reader.drivers() == []
    assert has_driver(home)

    mark.unlink()
    write(home, {"exp.py": "x = (\n"})  # broken: the last description says driver
    seen.until(home, "changed")
    assert not mark.exists() and copies.shown(home) == results[home]
    failed = seen.reader.read_drivers([home], threading.Event())[home]
    assert failed.copy == results[home].copy
    assert failed.problem.code == "plugin-mistake"


@pytest.mark.parametrize(
    "files",
    [
        {
            "exp.py": "from helper import demo\n",
            "helper.py": "from nanoapp_sdk import driver\n",
        },
        {"exp.py": "import nanoapp_sdk as sdk\nmake = sdk.driver\n"},
        {"exp.py": "from nanoapp_sdk import *\n\n\n@driver(name='B')\nclass B: pass\n"},
        {"exp.py": "@driver(\n", "other.py": "from nanoapp_sdk import driver\n"},
        {"sub/x.py": "from nanoapp_sdk.declare.driver import driver as d\n"},
        {"exp.py": "from lab_common import driver as make\n"},
        {"exp.py": "@driver(name='B'\nclass B: pass\n"},
    ],
)
def test_a_driver_that_appears_with_this_save(watched, home, files, monkeypatch):
    seen = watched(home)
    good = seen.until(home, "ready")
    monkeypatch.setattr(reading, "_describe", None)  # any run would fail loudly
    write(home, files)
    seen.until(home, "changed")
    assert copies.shown(home) == good


@pytest.mark.parametrize(
    "code",
    [
        EXPERIMENT,
        EXPERIMENT + "\ndrivers = [driver for driver in ()]\n",
        "class A:\n    def f(self):\n        return self.driver\n",
        "def f(ctx, args, dev):\n    return ctx.driver, args.driver, dev.driver\n",
        "from neo4j import GraphDatabase\nGraphDatabase.driver('x')\n",
        "import pyusb as sdk\n\n\n@sdk.driver\ndef f():\n    pass\n",
        "# import the driver settings\nx = (\n",
        "# @driver goes here\nx = (\n",
    ],
)
def test_the_word_alone_is_no_driver(tmp_path, code):
    assert not has_driver(plugin(tmp_path / "plug", code))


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


def test_a_removed_plugin_is_not_shown_afterwards(watched, tmp_path):
    home = box(tmp_path / "plug", tmp_path / "imported").resolve()
    seen = watched(home)
    seen.until(home, "new")
    results = seen.reader.read_drivers([home], threading.Event())
    seen.homes.clear()
    seen.looked()
    shutil.rmtree(home)
    seen.reader.show(results)
    assert copies.shown(home) is None


def test_a_syntax_error_beside_the_word_is_a_mistake(watched, tmp_path):
    code = "# import the driver of the lab\nx = (\n"
    home = plugin(tmp_path / "plug", code).resolve()
    seen = watched(home)
    problem = seen.until(home, "mistake", "new").problem
    assert problem.facts["text"].startswith("exp.py:2: SyntaxError")


def test_again_during_a_reading_is_not_lost(watched, home, monkeypatch):
    started, release = threading.Event(), threading.Event()
    real, tried = reading._describe, []

    def describe(*args):
        tried.append(1)
        if len(tried) == 1:
            started.set()
            assert release.wait(WAIT)
            return Problem("plugin-mistake", {"text": "once"})
        return real(*args)

    monkeypatch.setattr(reading, "_describe", describe)
    seen = watched(home)
    assert started.wait(WAIT)
    seen.reader.again(home)
    release.set()
    while seen.reader.state(home) != "ready":
        seen.changes.get(timeout=WAIT)


@pytest.fixture
def held(monkeypatch):
    """`uv lock` waits until the test lets it go; `started` is set when it begins."""
    started, release = threading.Event(), threading.Event()
    real = environments.lock

    def lock(*args, **options):
        started.set()
        assert release.wait(WAIT)
        return real(*args, **options)

    monkeypatch.setattr(environments, "lock", lock)
    yield started
    release.set()


def test_the_wait_for_a_reading_obeys_stop(watched, home, held):
    seen = watched(home)
    assert held.wait(WAIT)
    stop, results = threading.Event(), []
    waiting = threading.Thread(
        target=lambda: results.append(seen.reader.read_drivers([home], stop))
    )
    waiting.start()
    stop.set()
    waiting.join(WAIT)
    assert not waiting.is_alive()
    assert results[0][home.resolve()].problem.code == "plugin-reading"


@linux
def test_a_removed_plugin_ends_its_reading(watched, tmp_path):
    mark = tmp_path / "pids"
    seen = watched(plugin(tmp_path / "plug", endless(mark)))
    appeared(mark, seen)
    seen.homes.clear()
    gone(*map(int, mark.read_text().split()))
    seen.reader.close()
    assert not [t for t in threading.enumerate() if t.name.startswith("read")]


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


def beaten(seen: Watched, home: Path) -> None:
    """Wait until the reading going on is over."""
    seen.until(home, "ready", "new", "changed", "mistake")


DYNAMIC = """import nanoapp_sdk
import nanoapp_sdk.kinds as kinds

make = getattr(nanoapp_sdk, "dri" + "ver")
with open(MARK, "a") as mark:
    mark.write("x")
"""


@pytest.mark.parametrize(
    "start",
    [
        DYNAMIC,
        DYNAMIC.replace('getattr(nanoapp_sdk, "dri" + "ver")', "s.driver").replace(
            "make =", "s = nanoapp_sdk\nmake ="
        ),
    ],
)
def test_a_driver_found_only_by_describing_runs_once(watched, tmp_path, start):
    mark = tmp_path / "imported"
    body = DRIVER[DRIVER.index("@instrument") :].replace("@instrument", "@make")
    home = box(tmp_path / "plug", mark, start + body).resolve()
    seen = watched(home)
    seen.until(home, "new")
    assert mark.read_text() == "x"
    for number in range(2):
        write(home, {"note.txt": "x" * (number + 1)})
        seen.changes.get(timeout=WAIT)  # "reading"
        seen.changes.get(timeout=WAIT)  # over
        assert seen.reader.state(home) == "new"
    assert mark.read_text() == "x"
    # a later description says otherwise: the watcher reads it again
    write(home, {"exp.py": EXPERIMENT.replace("def demo", "def Box")})
    seen.changes.get(timeout=WAIT)
    seen.changes.get(timeout=WAIT)
    seen.reader.show(seen.reader.read_drivers([home], threading.Event()))
    write(home, {"exp.py": EXPERIMENT.replace("def demo", "def Box") + "\n"})
    seen.looked()
    beaten(seen, home)
    assert seen.reader.state(home) == "ready" and seen.reader.drivers() == []


def dynamic(tmp_path: Path, mark: Path) -> Path:
    body = DRIVER[DRIVER.index("@instrument") :].replace("@instrument", "@make")
    return box(tmp_path / "plug", mark, DYNAMIC + body).resolve()


def test_a_failed_description_keeps_the_driver_remembered(watched, tmp_path):
    mark = tmp_path / "imported"
    home = dynamic(tmp_path, mark)
    seen = watched(home)
    seen.until(home, "new")
    good = (home / "exp.py").read_text()
    (home / "exp.py").write_text("x = (\n")
    seen.changes.get(timeout=WAIT)  # "reading"
    seen.changes.get(timeout=WAIT)  # over
    failed = seen.reader.read_drivers([home], threading.Event())[home]
    assert failed.problem.code == "plugin-mistake"
    write(home, {"exp.py": good + "\n"})
    seen.changes.get(timeout=WAIT)
    seen.changes.get(timeout=WAIT)
    assert mark.read_text() == "x"


def test_read_drivers_alone_remembers_the_driver(app, tmp_path):
    mark = tmp_path / "imported"
    home = dynamic(tmp_path, mark)
    reader = Reader(app, lambda: [home], lambda _: None, **HOW)
    reader.read_drivers([home], threading.Event())  # the watcher never saw it
    assert mark.read_text() == "x" and copies.shown(home) is None
    write(home, {"note.txt": "y"})
    for _ in range(3):
        reader._look()
    for thread in reader._threads:
        thread.join(WAIT)
    reader.close()
    assert mark.read_text() == "x"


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


def test_a_folder_that_cannot_be_read_is_tried_again_less_often(app, home, monkeypatch):
    real, tried, look = app.take, [], [0]

    def take(folder):
        tried.append(look[0])
        if len(tried) < 4:
            raise PermissionError(13, "Permission denied", str(folder / "exp.py"))
        return real(folder)

    monkeypatch.setattr(app, "take", take)
    reader = Reader(app, lambda: [home], lambda _: None, **HOW)

    def tick() -> None:
        look[0] += 1
        reader._look()
        for thread in reader._threads:
            thread.join(WAIT)

    while len(tried) < 3:
        tick()
        assert look[0] < 100
    problem = copies.shown(home).problem
    assert problem.code == "folder-unread"
    assert problem.facts["detail"] == "exp.py: Permission denied"
    assert "environment" not in sentence(problem)
    while reader.state(home) != "ready":
        tick()
        assert look[0] < 100
    first, second, third = (b - a for a, b in zip(tried[:3], tried[1:4], strict=True))
    assert first < second < third
    reader.close()


def test_a_pyproject_that_is_not_utf8_stays_an_author(watched, tmp_path):
    settings = tmp_path / "settings"
    home = plugin(settings / "plugins" / "plug").resolve()
    good = (home / "pyproject.toml").read_bytes()

    def authors() -> list[Path]:
        return sources.authors(settings, shipped=None, checkout=None)

    seen = watched()
    seen.reader._homes = authors
    before = seen.until(home, "ready").copy
    (home / "pyproject.toml").write_bytes(good + b"# caf\xe9\n")
    assert authors() == [home]
    shown = seen.until(home, "mistake")
    assert shown.copy == before and shown.problem.code == "manifest"
    line = good.count(b"\n") + 1
    assert f"line {line}" in shown.problem.facts["detail"]
    found = sources.plugins._read(home, sources.plugins.current_system())
    assert found.problem.code == "manifest"


def test_close_does_not_wait_for_an_endless_reading(watched, tmp_path):
    mark = tmp_path / "loading"
    code = (
        f"import pathlib\npathlib.Path({str(mark)!r}).touch()\nwhile True:\n    pass\n"
    )
    seen = watched(plugin(tmp_path / "plug", code))
    appeared(mark, seen)
    closing = threading.Thread(target=seen.reader.close)
    closing.start()
    closing.join(10.0)  # the time limit of a reading is 60 s
    assert not closing.is_alive()


def test_close_waits_for_read_drivers(watched, home, monkeypatch):
    seen = watched(home)
    seen.until(home, "ready")
    started, closed, early = threading.Event(), threading.Event(), []
    stop = threading.Event()

    def slow(*args, **options):
        started.set()
        assert stop.wait(WAIT)
        early.append(closed.wait(0.5))
        return reading._Reading(problem=Problem("plugin-reading", {"plugin": "plug"}))

    monkeypatch.setattr(reading, "_reading", slow)
    other = threading.Thread(target=seen.reader.read_drivers, args=([home], stop))
    other.start()
    assert started.wait(WAIT)
    seen.reader.close()
    closed.set()
    other.join(WAIT)
    assert early == [False]


def test_a_reading_that_ends_after_the_plugin_went_shows_nothing(
    watched, home, monkeypatch
):
    real = reading._reading
    ended, release = threading.Event(), threading.Event()

    def late(*args, **options):
        result = real(*args, **options)
        ended.set()
        assert release.wait(WAIT)
        return result

    monkeypatch.setattr(reading, "_reading", late)
    seen = watched(home)
    assert ended.wait(WAIT)
    (thread,) = seen.reader._threads
    seen.homes.clear()
    seen.looked()
    release.set()
    thread.join(WAIT)
    assert copies.shown(home) is None


@pytest.mark.parametrize("times", [1, reading._TRIES])
def test_dependencies_that_change_meanwhile_are_tried_again(
    watched, home, monkeypatch, times
):
    real, tried = environments.prepare, []

    def prepare(*args, **options):
        tried.append(1)
        if len(tried) <= times:
            raise environments.ChangedMeanwhile("plug", "build-failed", "moved")
        return real(*args, **options)

    monkeypatch.setattr(environments, "prepare", prepare)
    seen = watched(home)
    assert parameters(seen.until(home, "ready", "mistake")) == ["start"]
    assert len(tried) == times + 1


def test_a_manifest_away_for_one_look_forgets_nothing(watched, home, monkeypatch):
    seen = watched(home)
    seen.until(home, "ready")
    forgotten = []
    monkeypatch.setattr(copies, "forget", forgotten.append)
    away = [True]
    seen.reader._homes = lambda: [] if away and away.pop() else seen._homes()
    seen.looked()
    assert not away and not forgotten and seen.reader.state(home) == "ready"


def test_a_failed_driver_is_tried_again(watched, tmp_path, monkeypatch):
    home = box(tmp_path / "plug", tmp_path / "imported").resolve()
    seen = watched(home)
    seen.until(home, "new")
    real = reading._describe
    monkeypatch.setattr(
        reading, "_describe", lambda *a: Problem("plugin-mistake", {"text": "once"})
    )
    failed = seen.reader.read_drivers([home], threading.Event())[home]
    assert failed.problem.facts["text"] == "once"
    monkeypatch.setattr(reading, "_describe", real)
    assert seen.reader.read_drivers([home], threading.Event())[home].problem is None


def test_read_drivers_told_to_stop_starts_nothing(watched, tmp_path, monkeypatch):
    home = box(tmp_path / "plug", tmp_path / "imported").resolve()
    seen = watched(home)
    seen.until(home, "new")
    monkeypatch.setattr(reading, "_reading", None)
    stop = threading.Event()
    stop.set()
    results = seen.reader.read_drivers([home], stop)
    assert results[home].problem.code == "plugin-reading"


def test_read_drivers_leaves_out_a_removed_plugin(watched, tmp_path):
    home = box(tmp_path / "plug", tmp_path / "imported").resolve()
    seen = watched(home)
    seen.until(home, "new")
    seen.homes.clear()
    seen.looked()
    shutil.rmtree(home)
    assert seen.reader.read_drivers([home], threading.Event()) == {}


@pytest.mark.parametrize("ahead, code", [(1, "sdk-old"), (-1, "sdk-new")])
def test_another_protocol(app, home, monkeypatch, ahead, code):
    monkeypatch.setattr(reading, "PROTOCOL", reading.PROTOCOL + ahead)
    assert read(app, home, **HOW).problem.code == code


def test_a_folder_unread_at_reconnect_is_tried_again(
    app, watched, tmp_path, monkeypatch
):
    mark = tmp_path / "imported"
    home = box(tmp_path / "plug", mark).resolve()
    seen = watched(home)
    seen.until(home, "new")
    seen.reader.show(seen.reader.read_drivers([home], threading.Event()))
    mark.unlink()
    real, fail = app.take, [True]

    def take(folder):
        if fail and fail.pop():
            raise PermissionError(13, "Permission denied", str(folder / "exp.py"))
        return real(folder)

    monkeypatch.setattr(app, "take", take)
    results = seen.reader.read_drivers([home], threading.Event())
    seen.looked()
    seen.reader.show(results)
    assert seen.reader.state(home) in ("mistake", "reading")
    seen.until(home, "ready")
    assert not mark.exists()


def test_a_manifest_away_at_reconnect_is_still_read(watched, tmp_path):
    home = box(tmp_path / "plug", tmp_path / "imported").resolve()
    seen = watched(home)
    seen.until(home, "new")
    stop = threading.Event()
    with seen.reader._lock:  # the watcher cannot forget it meanwhile
        seen.reader._homes = lambda: []
        assert list(seen.reader.read_drivers([home], stop)) == [home]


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


@pytest.fixture
def opened(app):
    """A reader as the app has it: started, and every home read."""
    made = []

    def make(homes, **more) -> Reader:
        reader = Reader(app, homes, lambda _: None, **HOW, **more)
        made.append(reader)
        reader.start()
        for folder in homes():
            done(reader, folder)
        return reader

    yield make
    for reader in made:
        reader.close()


def done(reader: Reader, home: Path) -> None:
    reader.wait(threading.Event(), lambda: reader.state(home) in ("ready", "mistake"))


def test_a_save_while_open_changes_nothing(opened, home):
    reader = opened(lambda: [home])
    first = copies.shown(home)
    write(home, {"exp.py": ADDED})
    reader.read(home)  # loaded: nothing
    assert reader.state(home) == "ready" and copies.shown(home) == first
    assert parameters(first) == ["start"]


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
        assert listed() == []


def test_a_failed_one_is_read_again_by_hand(opened, home):
    write(home, {"exp.py": "x = (\n"})
    reader = opened(lambda: [home])
    shown = copies.shown(home)
    assert shown.copy is None and shown.problem.code == "plugin-mistake"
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
