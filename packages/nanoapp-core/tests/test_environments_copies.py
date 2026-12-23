"""The environments of copies: one for each set of dependencies, never changed once built (R15,
R16, R21)."""

import shutil
import subprocess
import sys
import threading
from pathlib import Path

import pytest
from nanoapp_core import copies, environments, formcheck
from nanoapp_core.copies import Copies
from nanoapp_core.environments import (
    ChangedMeanwhile,
    EnvironmentProblem,
    ensure,
    env_path,
    is_current,
    keep_outside,
    lock,
    needs,
    prepare,
)
from nanoapp_core.store import lock_file, unlock

from core_support.copies import files_of, fresh, script, write  # noqa: F401
from core_support.envs import make_thing, needs_uv, version_in

pytestmark = [needs_uv, pytest.mark.usefixtures("fresh")]

HOW = {"python": sys.executable, "offline": True}


def project(dependencies: str, sources: str = "") -> str:
    return (
        '[project]\nname = "plug"\nversion = "0.1.0"\nrequires-python = ">=3.11"\n'
        f"dependencies = [{dependencies}]\n\n[tool.uv]\npackage = false\n\n"
        f"[tool.uv.sources]\n{sources}"
    )


def make(tmp_path: Path, where: str = "mine", dep: str = "1.0.0") -> Path:
    home = tmp_path / where / "plug"
    home.mkdir(parents=True)
    make_thing(home.parent, "thing", dep)
    (home / "pyproject.toml").write_text(
        project('"thing"', f'thing = {{ path = "../thing-{dep}" }}\n'), encoding="utf-8"
    )
    lock("plug", home, **HOW)
    return home


@pytest.fixture
def app(tmp_path):
    made = Copies(tmp_path / "data")
    yield made
    made.close()


def snapshot(folder: Path) -> dict:
    return {
        name: ((folder / name).read_bytes(), (folder / name).stat().st_mtime_ns)
        for name in files_of(folder)
    }


def test_relative_source_path(app, tmp_path):
    home = make(tmp_path)
    before = files_of(home)
    python = prepare("plug", app.take(home), **HOW)
    assert version_in(python) == "1.0.0"
    assert python.is_relative_to(tmp_path / "data" / "envs")
    assert files_of(home) == before


def test_nothing_in_the_environment_points_at_the_authors_folders(app, tmp_path):
    home = make(tmp_path)
    text = (home / "pyproject.toml").read_text(encoding="utf-8")
    (home / "pyproject.toml").write_text(text.replace(" }", ", editable = true }"))
    lock("plug", home, **HOW)
    python = prepare("plug", app.take(home), **HOW)
    (home.parent / "thing-1.0.0/src/thing/__init__.py").write_text("VERSION = 'new'\n")
    assert version_in(python) == "1.0.0"


def test_the_same_relative_path_from_two_places_is_two_environments(app, tmp_path):
    one, two = make(tmp_path, "one"), make(tmp_path, "two")
    for name in ("pyproject.toml", "uv.lock"):
        assert (one / name).read_bytes() == (two / name).read_bytes()
    assert env_path(app.take(one).folder) != env_path(app.take(two).folder)


def test_new_entry_needs_no_build(app, tmp_path, monkeypatch):
    home = make(tmp_path)
    first = prepare("plug", app.take(home), **HOW)
    with open(home / "pyproject.toml", "a", encoding="utf-8") as manifest:
        manifest.write('\n[tool.nanoapp]\nentries = ["a:b"]\n')
    (home / "a.py").write_text("")
    monkeypatch.setattr(environments, "_run", lambda *a, **k: pytest.fail("uv ran"))
    assert prepare("plug", app.take(home), **HOW) == first


def test_changed_dependency_gets_its_own_environment(app, tmp_path):
    home = make(tmp_path)
    old = app.take(home)
    first = prepare("plug", old, **HOW)
    built = snapshot(env_path(old.folder))
    make_thing(home.parent, "thing", "2.0.0")
    (home / "pyproject.toml").write_text(
        project('"thing"', 'thing = { path = "../thing-2.0.0" }\n'), encoding="utf-8"
    )
    lock("plug", home, **HOW)
    second = prepare("plug", app.take(home), **HOW)
    assert (version_in(first), version_in(second)) == ("1.0.0", "2.0.0")
    assert ensure("plug", old.folder) == first
    assert {
        n: v for n, v in snapshot(env_path(old.folder)).items() if n in built
    } == built


def test_ensure_on_a_copy_never_runs_uv(app, tmp_path, monkeypatch):
    home = make(tmp_path)
    copy = app.take(home)
    monkeypatch.setattr(environments, "_run", lambda *a, **k: pytest.fail("uv ran"))
    with pytest.raises(EnvironmentProblem) as problem:
        ensure("plug", copy.folder, **HOW)
    assert problem.value.cause == "not-prepared"
    assert not env_path(copy.folder).exists()


@pytest.mark.parametrize("when", ["before", "during"])
def test_home_changed_during_the_build(app, tmp_path, monkeypatch, when):
    home = make(tmp_path)
    copy = app.take(home)
    real = environments._run

    def save() -> None:
        (home / "pyproject.toml").write_text(project(""), encoding="utf-8")

    def run(*args, **kwargs):
        done = real(*args, **kwargs)
        save()
        return done

    if when == "before":
        save()
    else:
        monkeypatch.setattr(environments, "_run", run)
    with pytest.raises(ChangedMeanwhile):
        prepare("plug", copy, **HOW)
    assert not is_current(copy.folder)


def test_a_half_built_environment_is_started_over(app, tmp_path):
    home = make(tmp_path)
    copy = app.take(home)
    (env_path(copy.folder) / "left").mkdir(parents=True)
    prepare("plug", copy, **HOW)
    assert not (env_path(copy.folder) / "left").exists()


def test_author_venv_untouched(app, tmp_path):
    home = make(tmp_path)
    subprocess.run(
        ["uv", "sync", "--offline", "--python", sys.executable],
        cwd=home,
        check=True,
        capture_output=True,
    )
    before = snapshot(home)
    python = prepare("plug", app.take(home), **HOW)
    assert snapshot(home) == before
    shutil.rmtree(home / ".venv")
    assert version_in(python) == "1.0.0"


def test_a_new_build_takes_the_sources_as_they_are_now(app, tmp_path):
    home = make(tmp_path)
    copy = app.take(home)
    prepare("plug", copy, **HOW)
    (home.parent / "thing-1.0.0/src/thing/__init__.py").write_text("VERSION = 'new'\n")
    shutil.rmtree(env_path(copy.folder))
    assert version_in(prepare("plug", copy, **HOW)) == "new"


def test_tidy_keeps_what_an_open_copy_runs_in_and_what_is_being_built(app, tmp_path):
    home = make(tmp_path)
    python = prepare("plug", app.take(home), **HOW)
    (home / "pyproject.toml").write_text(project(""), encoding="utf-8")
    building = tmp_path / "data" / "envs" / ("plug-" + "a" * 16)
    building.mkdir()
    held = lock_file(Path(f"{building}.lock"))
    app.tidy([home])
    assert python.is_file() and building.is_dir()
    unlock(held)
    app.tidy([home])
    assert python.is_file() and not building.exists()


def test_tidy_keeps_an_environment_given_out_while_it_looks(app, tmp_path, monkeypatch):
    home = make(tmp_path)
    prepare("plug", app.take(home), **HOW)
    make_thing(home.parent, "thing", "2.0.0")
    newer = project('"thing"', 'thing = { path = "../thing-2.0.0" }\n')
    saved = (home / "pyproject.toml").read_text(encoding="utf-8")
    (home / "pyproject.toml").write_text(newer, encoding="utf-8")
    lock("plug", home, **HOW)
    old = app.take(home)
    python = prepare("plug", old, **HOW)
    env = env_path(old.folder)
    app.close()
    (home / "pyproject.toml").write_text(saved, encoding="utf-8")
    lock("plug", home, **HOW)
    again = Copies(tmp_path / "data")
    real, given = copies.lock_file, []

    def taken_meanwhile(path, **kwargs):
        if path.name == f"{env.name}.lock" and not given:
            (home / "pyproject.toml").write_text(newer, encoding="utf-8")
            lock("plug", home, **HOW)
            given.append(prepare("plug", again.take(home), **HOW))
        return real(path, **kwargs)

    monkeypatch.setattr(copies, "lock_file", taken_meanwhile)
    again.tidy([home])
    assert given == [python] and python.is_file()
    again.close()


@pytest.mark.parametrize("sources", ["1", '"x"', "{ a = 1 }"])
def test_a_broken_pyproject_stops_nothing(tmp_path, sources):
    text = f"[tool.uv]\nsources = {sources}\n"
    home = write(tmp_path / "p", {"pyproject.toml": text, "uv.lock": ""})
    assert environments.author_env(home, home)


def test_another_apps_build_is_waited_for_and_the_wait_stops(app, tmp_path):
    copy = app.take(make(tmp_path))
    env_path(copy.folder).parent.mkdir(parents=True)
    held = lock_file(Path(f"{env_path(copy.folder)}.lock"))
    stop = threading.Event()
    threading.Timer(0.3, stop.set).start()
    with pytest.raises(EnvironmentProblem) as problem:
        prepare("plug", copy, stop=stop, **HOW)
    assert problem.value.cause == "cancelled"
    unlock(held)


PREPARE = """
import sys
from pathlib import Path
from nanoapp_core.copies import Copies
from nanoapp_core.environments import prepare
app = Copies(Path(sys.argv[1]))
copy = app.take(Path(sys.argv[2]))
print(prepare("plug", copy, python=sys.executable, offline=True), flush=True)
sys.stdin.readline()
app.close()
"""


def test_two_apps_preparing_the_same_environment(tmp_path):
    home = make(tmp_path)
    others = [script(PREPARE, tmp_path / "data", home) for _ in range(2)]
    pythons = [Path(other.stdout.readline().strip()) for other in others]
    assert pythons[0] == pythons[1] and version_in(pythons[0]) == "1.0.0"
    for other in others:
        other.communicate("close\n")


def test_a_shipped_build_leaves_an_authors_environment(app, tmp_path):
    copy = app.take(make(tmp_path))
    prepare("plug", copy, **HOW)
    shipped = make(tmp_path, "shipped")
    keep_outside(shipped.parent, tmp_path / "data" / "envs")
    ensure("plug", shipped, **HOW)
    assert is_current(copy.folder) and is_current(shipped)


def test_needs_ignores_the_nanoapp_table(tmp_path):
    home = write(tmp_path / "p", {"pyproject.toml": project(""), "uv.lock": "x"})
    first = needs(home)
    with open(home / "pyproject.toml", "a", encoding="utf-8") as manifest:
        manifest.write('\n[tool.nanoapp]\nentries = ["a:b"]\n')
    assert needs(home) == first
    # the form's worker still starts again when the manifest changes
    stamp = formcheck._stamp(home)
    with open(home / "pyproject.toml", "a", encoding="utf-8") as manifest:
        manifest.write("x = 1\n")
    assert needs(home) == first and formcheck._stamp(home) != stamp
    (home / "uv.lock").write_text("y")
    assert needs(home) != first
    (home / "uv.lock").unlink()
    assert needs(home) is None


def test_lock_makes_a_missing_or_outdated_lock_file(tmp_path):
    home = write(tmp_path / "p" / "plug", {"pyproject.toml": project("")})
    lock("plug", home, **HOW)
    assert (home / "uv.lock").is_file()
    assert files_of(home) == {"pyproject.toml", "uv.lock"}
    (home / "pyproject.toml").write_text(project('"not-there-at-all"'))
    with pytest.raises(EnvironmentProblem) as problem:
        lock("plug", home, **HOW)
    assert problem.value.cause in ("build-failed", "no-connection")
