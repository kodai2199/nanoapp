"""Copies of an author's plugin: what is in them, and when they are deleted (R9, R10, R21)."""

import os
import shutil
import sys
from pathlib import Path

import pytest
from nanoapp_core import copies
from nanoapp_core.copies import Copies, Shown, copy_of
from nanoapp_core.errors import Refused
from nanoapp_core.store import lock_file, unlock

from core_support.copies import files_of, fresh, script, write  # noqa: F401

pytestmark = pytest.mark.usefixtures("fresh")

APP = """
import sys
from pathlib import Path
from nanoapp_core.copies import Copies
app = Copies(Path(sys.argv[1]))
sys.stdin.readline()
app.tidy([Path(sys.argv[2])])
print(app.take(Path(sys.argv[2])).folder, flush=True)
sys.stdin.readline()
app.close()
"""


@pytest.fixture
def app(tmp_path):
    made = Copies(tmp_path / "data")
    yield made
    made.close()


@pytest.fixture
def home(tmp_path):
    return write(tmp_path / "my plugìn", {"a.py": "A = 1\n", "d/table.csv": "1,2\n"})


def test_what_is_copied(app, home, tmp_path):
    write(
        home,
        {
            "strings.toml": "",
            "src/pkg/m.py": "",
            ".venv/x": "",
            ".git/x": "",
            ".#a.py": "",
            "d/__pycache__/x.pyc": "",
            "env/pyvenv.cfg": "",
            "env/lib/x.py": "",
        },
    )
    outside = write(tmp_path / "outside", {"o.py": "O = 1\n"})
    if sys.platform != "win32":
        os.symlink(outside / "o.py", home / "linked.py")
        os.symlink(outside, home / "linked_folder")
        os.mkfifo(home / "pipe")
    copy = app.take(home)
    expected = {"a.py", "d/table.csv", "strings.toml", "src/pkg/m.py"}
    if sys.platform != "win32":
        expected.add("linked.py")
        assert not (copy.folder / "linked.py").is_symlink()
    assert files_of(copy.folder) == expected
    assert copy.home == home.resolve()
    assert copy.folder.name == home.name
    assert copy.folder.parent.name == copy.code
    assert len(copy.code) == 12 and len(copy.folder.parents[1].name) == 8
    assert copy_of(copy.folder / "d" / "table.csv") == copy
    assert copy_of(home) is None


def test_same_contents_same_copy(app, home):
    first = app.take(home)
    os.utime(home / "a.py", (1, 1))
    assert app.take(home) == first


def test_data_file_changes_the_code_and_the_old_copy_stays(app, home):
    first = app.take(home)
    (home / "d" / "table.csv").write_text("3,4\n")
    second = app.take(home)
    assert second.code != first.code
    assert (first.folder / "d" / "table.csv").read_text() == "1,2\n"
    assert (second.folder / "d" / "table.csv").read_text() == "3,4\n"


def test_the_copy_holds_what_was_hashed(app, home, monkeypatch):
    real = copies._read

    def read_then_save(path, limit):
        data = real(path, limit)
        if path.name == "a.py":
            path.write_text("A = 2\n")
        return data

    monkeypatch.setattr(copies, "_read", read_then_save)
    first = app.take(home)
    monkeypatch.setattr(copies, "_read", real)
    assert (first.folder / "a.py").read_text() == "A = 1\n"
    assert app.take(home).code != first.code
    (home / "a.py").write_text("A = 1\n")
    assert app.take(home) == first


def test_two_folders_with_the_same_contents_are_two_copies(app, home, tmp_path):
    other = tmp_path / "other" / home.name
    shutil.copytree(home, other)
    first, second = app.take(home), app.take(other)
    assert first.code == second.code and first.folder != second.folder
    assert copy_of(first.folder).home == home.resolve()
    assert copy_of(second.folder).home == other.resolve()
    assert app.take(other) == second


def test_too_many_files_refused_without_reading_them(app, home, monkeypatch):
    for number in range(2000):
        (home / f"{number}.txt").touch()
    monkeypatch.setattr(copies, "_read", lambda *_: pytest.fail("a file was read"))
    for call in (app.look, app.take):
        with pytest.raises(Refused) as refused:
            call(home)
        assert refused.value.problem.code == "folder-too-big"


def test_empty_folders_count_towards_the_limit(app, home):
    for number in range(2000):
        (home / str(number)).mkdir()
    for call in (app.look, app.take):
        with pytest.raises(Refused):
            call(home)


def test_egg_info_is_left_out(app, home):
    first = app.look(home)
    write(home, {"src/a.egg-info/PKG-INFO": "1"})
    assert [name for name, *_ in app.look(home) if ".egg-info" in name] == []
    assert len(app.look(home)) == len(first) + 1  # src/
    assert files_of(app.take(home).folder) == {"a.py", "d/table.csv"}
    assert (home / "src/a.egg-info/PKG-INFO").is_file()


@pytest.mark.skipif(sys.platform == "win32", reason="no execute bit there")
def test_the_execute_bit_stays(app, home):
    first, seen = app.take(home), app.look(home)
    (home / "a.py").chmod(0o755)
    assert app.look(home) != seen
    second = app.take(home)
    assert second.code != first.code
    assert os.access(second.folder / "a.py", os.X_OK)
    assert not os.access(second.folder / "d" / "table.csv", os.X_OK)


@pytest.mark.skipif(sys.platform == "win32", reason="links need a privilege")
def test_looping_link_skipped(app, home):
    os.symlink("me", home / "me")
    assert files_of(app.take(home).folder) == {"a.py", "d/table.csv"}


def test_a_plugin_at_a_drive_root_is_taken(app, monkeypatch):
    monkeypatch.setattr(copies, "_files", lambda _: iter(()))
    root = Path(Path.cwd().anchor)
    copy = app.take(root)
    assert copy.folder.is_dir() and copy.folder.parent.name == copy.code


def test_too_many_bytes_refused(app, home):
    with open(home / "big", "wb") as big:
        big.truncate(20 * 1024 * 1024 + 1)
    with pytest.raises(Refused):
        app.take(home)


@pytest.mark.skipif(sys.platform == "win32", reason="links need a privilege")
def test_dangling_link_skipped(app, home):
    os.symlink("nowhere@host.123", home / ".#a.py")
    os.symlink("nowhere", home / "gone.py")
    assert files_of(app.take(home).folder) == {"a.py", "d/table.csv"}


def test_look_sees_a_save_and_not_the_left_out(app, home):
    first = app.look(home)
    write(home, {".venv/x": "1", "d/__pycache__/x": "1"})
    assert app.look(home) == first
    (home / "a.py").write_text("A = 22\n")
    assert app.look(home) != first


def test_author_folder_not_read_yet_is_never_given(app, home, tmp_path):
    assert copies.shown(home) is None
    copies.only_copies(lambda folder: folder == home.resolve())
    waiting = copies.shown(home)
    assert waiting.copy is None and waiting.problem.code == "plugin-reading"
    assert copies.shown(tmp_path / "shipped") is None
    read = Shown(app.take(home), None)
    copies.show(home, read)
    assert copies.shown(home) == read
    app.close()
    assert copies.shown(home).copy is None


def _locks(data: Path) -> list[Path]:
    return sorted((data / "copies").glob("*/lock"))


def _start(data: Path, home: Path):
    other = script(APP, data, home)
    other.stdin.write("go\n")
    other.stdin.flush()
    return other, Path(other.stdout.readline().strip())


def _kill(app, folder: Path) -> None:
    """End `app` and wait until the system has let its lock go: on Windows a moment later (the
    interpreter of a virtual environment is a child of the program killed here)."""
    app.kill()
    app.wait()
    unlock(lock_file(folder.parents[1] / "lock", wait=True))


def test_killed_app_is_tidied(tmp_path, home):
    other, folder = _start(tmp_path / "data", home)
    _kill(other, folder)
    assert folder.is_dir()
    app = Copies(tmp_path / "data")
    app.tidy([home])
    assert not folder.parents[1].exists()
    assert len(_locks(tmp_path / "data")) == 1
    app.close()
    assert not _locks(tmp_path / "data")


def test_open_app_is_not_tidied(tmp_path, home):
    other, folder = _start(tmp_path / "data", home)
    env = tmp_path / "data" / "envs" / ("gone-" + "a" * 16)
    env.mkdir(parents=True)
    app = Copies(tmp_path / "data")
    app.tidy([])
    assert folder.is_dir() and env.is_dir()
    other.communicate("close\n")
    assert not folder.exists()
    app.tidy([])
    assert not env.exists()
    app.close()


def test_two_apps_starting_together(tmp_path, home):
    others = [script(APP, tmp_path / "data", home) for _ in range(4)]
    for other in others:
        other.stdin.write("go\n")
        other.stdin.flush()
    folders = [Path(other.stdout.readline().strip()) for other in others]
    assert len(set(folders)) == 4 and all(f.is_dir() for f in folders)
    for other in others:
        other.communicate("close\n")
        assert other.returncode == 0
    assert not _locks(tmp_path / "data")


HOLDER = """
import json, socket, sys
from nanoapp_sdk.wire import PROTOCOL
hello = {"protocol": PROTOCOL, "sdk": "0", "kind": "driver", "pid": 0, "entry": "a:b"}
print(json.dumps({"method": "hello", "params": hello}), flush=True)
link = socket.create_connection(("127.0.0.1", int(sys.argv[1])))
link.recv(1)  # lives on after its app, as one still bringing an output to zero
"""

APP_WITH_WORKER = """
import sys
from pathlib import Path
from nanoapp_core.copies import Copies
from nanoapp_core.worker import WorkerProcess
app = Copies(Path(sys.argv[1]))
copy = app.take(Path(sys.argv[2]))
WorkerProcess("w", [sys.executable, "-c", sys.argv[3], sys.argv[4]], copy.folder).start()
print(copy.folder, flush=True)
sys.stdin.readline()
"""


@pytest.mark.skipif(
    sys.platform == "win32", reason="there an open cwd holds the folder"
)
def test_a_worker_outliving_its_app_keeps_its_copy(tmp_path, home):
    import socket

    server = socket.create_server(("127.0.0.1", 0))
    server.settimeout(30)
    port = server.getsockname()[1]
    other = script(APP_WITH_WORKER, tmp_path / "data", home, HOLDER, port)
    folder = Path(other.stdout.readline().strip())
    link, _ = server.accept()
    other.kill()
    other.wait()
    env = tmp_path / "data" / "envs" / ("gone-" + "a" * 16)
    env.mkdir(parents=True)
    app = Copies(tmp_path / "data")
    app.tidy([])
    assert folder.is_dir() and env.is_dir()
    link.close()
    server.close()
    unlock(lock_file(folder.parents[1] / "lock", wait=True))  # until the worker ends
    app.tidy([])
    assert not folder.exists() and not env.exists()
    app.close()


def test_a_folder_that_cannot_be_moved_is_left_for_the_next_start(
    tmp_path, home, monkeypatch
):
    other, folder = _start(tmp_path / "data", home)
    _kill(other, folder)
    app = Copies(tmp_path / "data")

    def refuse(*_):
        raise PermissionError("a file in it is open")

    with monkeypatch.context() as held:
        held.setattr(copies, "rename", refuse)
        app.tidy([home])
        app.close()
    assert folder.is_dir()
    Copies(tmp_path / "data").tidy([home])
    assert not folder.exists()


def test_a_lock_that_cannot_be_opened_stops_nothing(tmp_path, app):
    envs = tmp_path / "data" / "envs"
    kept, stale = envs / f"a-{'a' * 16}", envs / f"b-{'b' * 16}"
    for folder in (kept, stale):
        folder.mkdir(parents=True)
    Path(f"{kept}.lock").mkdir()  # no file can be opened there
    app.tidy([])
    assert kept.is_dir() and not stale.exists()


def test_a_disk_that_cannot_lock_is_told_not_waited_for(tmp_path, monkeypatch):
    if sys.platform == "win32":
        pytest.skip("flock")
    import errno
    import fcntl

    def cannot(*_):
        raise OSError(errno.ENOLCK, "no locks available")

    monkeypatch.setattr(fcntl, "flock", cannot)
    with pytest.raises(OSError):
        lock_file(tmp_path / "lock", wait=True)


def test_environments_no_plugin_needs_are_removed(tmp_path, home, app):
    envs = tmp_path / "data" / "envs"
    write(home, {"pyproject.toml": "[project]\nname='x'\n", "uv.lock": ""})
    wanted = app.take(home)
    from nanoapp_core.environments import author_env, env_path

    needed = envs / author_env(home, home)
    stale = envs / f"{home.name}-{'a' * 16}"
    shipped = envs / f"{home.name}-{'b' * 12}"
    broken = envs / f"broken-{'c' * 16}"
    for folder in (needed, stale, shipped, broken):
        folder.mkdir(parents=True)
    assert env_path(wanted.folder) == needed
    app.tidy([home, tmp_path / "broken"])
    assert needed.is_dir() and shipped.is_dir() and broken.is_dir()
    assert not stale.exists()
