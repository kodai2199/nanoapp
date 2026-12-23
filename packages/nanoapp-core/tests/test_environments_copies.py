"""The environments of copies: one for each set of dependencies, never changed once built (R15,
R16, R21)."""

import shutil
import socket
import subprocess
import sys
import threading
from pathlib import Path

import pytest
from nanoapp_core import copies, environments, formcheck
from nanoapp_core.copies import Copies
from nanoapp_core.problems import words
from nanoapp_core.environments import (
    ChangedMeanwhile,
    Copy,
    EnvironmentProblem,
    ensure,
    env_path,
    is_current,
    keep_outside,
    lock,
    needs,
    prepare,
)
from nanoapp_core.plugins import environment_problem
from nanoapp_core.store import lock_file, unlock

from core_support.copies import files_of, fresh, script, write  # noqa: F401
from core_support.envs import BUILD_SYSTEM, make_thing, needs_uv, version_in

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


def plugin(root: Path, tail: str = "") -> Path:
    """A plugin's folder that needs nothing, written by hand."""
    return write(root, {"pyproject.toml": project("") + tail, "uv.lock": ""})


def refused(tmp_path: Path, home: Path) -> str | None:
    """The cause for which neither `lock` nor `prepare` touches `home`; None: uv is run."""
    causes = []
    before = files_of(tmp_path)
    for call, what in ((lock, home), (prepare, Copy(home, home, "0" * 12))):
        with pytest.raises(EnvironmentProblem) as problem:
            call("plug", what, uv=str(tmp_path / "no-uv"))
        causes.append(problem.value.cause)
        if problem.value.cause != "uv-missing":
            said = words(environment_problem(problem.value))
            detail = problem.value.detail
            assert detail and said["en"] != said["it"]
            assert all(
                detail in text and "could not" not in text for text in said.values()
            )
            assert files_of(tmp_path) == before and not (tmp_path / "data").exists()
    assert causes[0] == causes[1]
    return None if causes[0] == "uv-missing" else causes[0]


@pytest.mark.parametrize(
    "source, cause",
    [
        ('thing = { path = "lib" }', "source-inside"),
        ('thing = { path = "./lib", editable = true }', "source-inside"),
        ('thing = { path = "../plug/lib" }', "source-inside"),
        ('thing = [{ path = "lib", marker = "os_name == \'nt\'" }]', "source-inside"),
        ("thing = { workspace = true }", "workspace-source"),
        ('thing = { path = "../lib" }', None),
        ('thing = { path = "vendor/thing.whl" }', None),
        ('thing = { path = ".wheels/thing.whl" }', "source-left-out"),
        ('thing = { path = "a.egg-info/thing.whl" }', "source-left-out"),
        ('thing = { git = "https://example.invalid/thing" }', None),
    ],
)
def test_a_source_a_copy_cannot_hold_is_refused(tmp_path, source, cause):
    home = plugin(tmp_path / "plug", source + "\n")
    files = ["lib/x", "plug/lib/x", "plug/vendor/thing.whl"]
    files += ["plug/.wheels/thing.whl", "plug/a.egg-info/thing.whl"]
    write(tmp_path, dict.fromkeys(files, ""))
    assert refused(tmp_path, home) == cause


def test_an_own_workspace_is_refused(tmp_path):
    home = plugin(tmp_path / "plug", "[tool.uv.workspace]\n")
    assert refused(tmp_path, home) == "own-workspace"


# as uv 0.14 decides where the lock file goes
@pytest.mark.parametrize(
    "parents, at, member",
    [
        ({"": 'members = ["plugins/*"]'}, "plugins/p", True),
        ({"": 'members = ["./plugins/*/"]'}, "plugins/p", True),
        ({"": 'members = ["**/p"]'}, "plugins/x/p", True),
        ({"": 'members = ["plugins/*"]\nexclude = ["plugins"]'}, "plugins/p", True),
        ({"": 'members = ["plugins/*"]\nexclude = ["plugins/p"]'}, "plugins/p", False),
        (
            {"": 'members = ["plugins/*"]\nexclude = ["./plugins/p/"]'},
            "plugins/p",
            False,
        ),
        ({"": 'members = ["plugins/*"]\nexclude = ["*"]'}, "plugins/p", False),
        ({"": 'members = ["plugins/*"]'}, "plugins/x/p", False),
        ({"": 'members = ["other/*"]'}, "plugins/p", False),
        ({"": 'members = 3\nexclude = "x"'}, "plugins/p", False),
        # the nearest pyproject.toml above decides
        ({"": 'members = ["mid/p"]', "mid": None}, "mid/p", False),
        ({"": 'members = ["mid/p"]', "mid": "members = []"}, "mid/p", False),
    ],
)
def test_a_member_of_a_parent_workspace_is_refused(tmp_path, parents, at, member):
    for where, table in parents.items():
        text = "[tool.ruff]\n" if table is None else f"[tool.uv.workspace]\n{table}\n"
        write(tmp_path / where, {"pyproject.toml": text})
    home = plugin(tmp_path / at)
    assert refused(tmp_path, home) == ("workspace-member" if member else None)


def by_hand(app: Copies, tmp_path: Path):
    return app.take(plugin(tmp_path / "mine" / "plug"))


def test_an_edit_in_the_authors_venv_does_not_reach_ours(app, tmp_path, monkeypatch):
    monkeypatch.setenv("UV_LINK_MODE", "hardlink")  # uv's own choice on Windows
    monkeypatch.setenv("UV_CACHE_DIR", str(tmp_path / "cache"))
    home = make(tmp_path)
    subprocess.run(
        ["uv", "sync", "--offline", "--python", sys.executable],
        cwd=home,
        check=True,
        capture_output=True,
    )
    python = prepare("plug", app.take(home), **HOW)
    theirs = next((home / ".venv").rglob("thing/__init__.py"), None)
    assert theirs is not None
    theirs.write_text("VERSION = 'theirs'\n", encoding="utf-8")
    assert version_in(python) == "1.0.0"


def test_a_full_disk_at_the_stamp_is_told(app, tmp_path, monkeypatch):
    copy = by_hand(app, tmp_path)

    def full(*_):
        env_path(copy.folder).mkdir(parents=True)
        (env_path(copy.folder) / "nanoapp-stamp").mkdir()  # nothing can be written

    monkeypatch.setattr(environments, "_sync", full)
    with pytest.raises(EnvironmentProblem) as problem:
        prepare("plug", copy)
    assert problem.value.cause == "not-written" and problem.value.detail


# a uv that says it runs, and leaves a child that holds what it inherited
FAKE_UV = """#!{python}
import os, socket
link = socket.create_connection(("127.0.0.1", {port}))
if os.fork() == 0:
    os.close(1), os.close(2)
    link.send(b"c")  # the child is there, and holds what uv was given
link.recv(1)
"""


def fake_uv(tmp_path: Path):
    server = socket.create_server(("127.0.0.1", 0))
    server.settimeout(30)
    uv = tmp_path / "uv"
    text = FAKE_UV.format(python=sys.executable, port=server.getsockname()[1])
    uv.write_text(text, encoding="utf-8")
    uv.chmod(0o755)
    return server, uv


PREPARE_WITH = """
import sys
from pathlib import Path
from nanoapp_core.copies import Copies
from nanoapp_core.environments import env_path, prepare
app = Copies(Path(sys.argv[1]))
copy = app.take(Path(sys.argv[2]))
print(env_path(copy.folder), flush=True)
prepare("plug", copy, uv=sys.argv[3])
"""


@pytest.mark.skipif(sys.platform == "win32", reason="nothing is inherited there")
def test_uv_outliving_its_app_keeps_the_environment_locked(tmp_path):
    server, uv = fake_uv(tmp_path)
    other = script(PREPARE_WITH, tmp_path / "data", plugin(tmp_path / "plug"), uv)
    env = Path(other.stdout.readline().strip())
    link = server.accept()[0]
    link.recv(1)
    other.kill()
    other.wait()
    assert lock_file(Path(f"{env}.lock")) is None
    link.close()  # uv and its child end
    server.close()
    unlock(lock_file(Path(f"{env}.lock"), wait=True))


@pytest.mark.skipif(sys.platform == "win32", reason="nothing is inherited there")
def test_a_cancelled_build_frees_the_environment(app, tmp_path):
    server, uv = fake_uv(tmp_path)
    copy = by_hand(app, tmp_path)
    stop, links = threading.Event(), []

    def cancel() -> None:
        links.append(server.accept()[0])
        links[0].recv(1)
        stop.set()

    other = threading.Thread(target=cancel)
    other.start()
    with pytest.raises(EnvironmentProblem) as problem:
        prepare("plug", copy, uv=str(uv), stop=stop)
    assert problem.value.cause == "cancelled"
    # uv's child still has the descriptor, and the environment is free all the same
    fd = lock_file(Path(f"{env_path(copy.folder)}.lock"))
    links[0].close()
    server.close()
    other.join()
    assert fd is not None
    unlock(fd)


def build_dist(
    tmp_path: Path, out: Path, code: str, kind: str = "wheel", needs: str = ""
) -> None:
    """A `thing` 1.0.0 holding VERSION = `code` in `out`, always under the same name."""
    source = make_thing(
        tmp_path / f"build-{code}-{len(list(tmp_path.iterdir()))}", "thing", "1.0.0"
    )
    init = source / "src" / "thing" / "__init__.py"
    init.write_text(f'VERSION = "{code}"\n', encoding="utf-8")
    text = (source / "pyproject.toml").read_text(encoding="utf-8")
    text = text.replace("dependencies = []", f"dependencies = [{needs}]")
    (source / "pyproject.toml").write_text(text, encoding="utf-8")
    subprocess.run(
        ["uv", "build", f"--{kind}", "--offline", "--out-dir", out, source],
        check=True,
        capture_output=True,
    )


WHEEL = "thing-1.0.0-py3-none-any.whl"


def uv_table(extra: str, dependencies: str = '"thing"') -> str:
    return project(dependencies).replace("[tool.uv.sources]\n", extra)


def find_links(at: str) -> str:
    return uv_table(f"find-links = [{at!r}]\nno-index = true\n")


def index(url: str, flat: bool = True) -> str:
    kind = 'format = "flat"\n' if flat else ""
    return uv_table(
        f'[[tool.uv.index]]\nname = "v"\nurl = "{url}"\n{kind}'
        '[tool.uv.sources]\nthing = { index = "v" }\n'
    )


def source(path: str) -> str:
    return project('"thing"', f'thing = {{ path = "{path}" }}\n')


def url(path: Path) -> str:
    return project(f'"thing @ {path.as_uri()}"')


def through_outside(home: Path) -> str:
    """A folder beside the plugin that takes `thing` back from inside it."""
    outer = make_thing(home.parent, "outer", "1.0.0")
    text = (outer / "pyproject.toml").read_text(encoding="utf-8")
    text = text.replace("dependencies = []", 'dependencies = ["thing"]')
    text += '[tool.uv.sources]\nthing = { path = "../plug/lib" }\n'
    (outer / "pyproject.toml").write_text(text, encoding="utf-8")
    return project('"outer"', 'outer = { path = "../outer-1.0.0" }\n')


# each: what pyproject.toml says, given the plugin's folder; where `thing` is built
# there ("src": as a source folder), and the cause for refusing it (None: it runs)
FORMS = {
    "folder-url": (lambda h: url(h / "lib"), "lib:src", "source-inside"),
    "folder-in-a-group": (
        lambda h: project(
            "", 'thing = { path = "lib" }\n[dependency-groups]\ndev = ["thing"]\n'
        ),
        "lib:src",
        "source-inside",
    ),
    "folder-under-a-marker": (
        lambda h: project(f""" "thing @ {(h / "lib").as_uri()} ; os_name == 'nt'" """),
        "lib:src",
        "source-inside",
    ),
    "folder-through-another": (through_outside, "lib:src", "source-inside"),
    "wheel-path": (lambda h: source(f"vendor/{WHEEL}"), "vendor", None),
    "sdist-path": (lambda h: source("vendor/thing-1.0.0.tar.gz"), "vendor:sdist", None),
    "find-links": (lambda h: find_links("vendor"), "vendor", None),
    "find-links-sdist": (lambda h: find_links("vendor"), "vendor:sdist", None),
    "find-links-in-the-plugin": (lambda h: find_links("."), ".", None),
    "find-links-through-its-name": (lambda h: find_links("../plug"), ".", None),
    "folder-git": (
        lambda h: project('"thing"', f'thing = {{ git = "{(h / "lib").as_uri()}" }}\n'),
        "lib:git",
        "source-inside",
    ),
    "find-links-outside": (lambda h: find_links("../wh"), "../wh", None),
    "flat-index": (lambda h: index("vendor"), "vendor", None),
    "simple-index": (lambda h: index("idx", flat=False), "idx/thing", None),
    "wheel-url": (lambda h: url(h / "vendor" / WHEEL), "vendor", "source-left-out"),
    "wheel-absolute": (
        lambda h: source((h / "vendor" / WHEEL).as_posix()),
        "vendor",
        "source-left-out",
    ),
    "find-links-absolute": (
        lambda h: find_links((h / "vendor").as_posix()),
        "vendor",
        "source-left-out",
    ),
    "find-links-url": (
        lambda h: find_links((h / "vendor").as_uri()),
        "vendor",
        "source-left-out",
    ),
    "find-links-left-out": (
        lambda h: find_links(".wheels"),
        ".wheels",
        "source-left-out",
    ),
}


@pytest.mark.parametrize("form", FORMS)
def test_every_form_of_a_local_package(app, tmp_path, form):
    pyproject, at, cause = FORMS[form]
    at, _, kind = at.partition(":")

    def plugin_of(who: str) -> Path:
        home = tmp_path / who / "plug"
        put(home, f"{who}-old")
        write(home, {"pyproject.toml": pyproject(home)})
        if at.startswith("idx"):
            link = f'<a href="{WHEEL}">{WHEEL}</a>'
            write(home, {f"{at}/index.html": link})
        return home

    def put(home: Path, code: str) -> None:
        if kind in ("src", "git"):
            shutil.rmtree(home / at, ignore_errors=True)
            make_thing(home, "thing", "1.0.0").rename(home / at)
            who = ["-c", "user.name=a", "-c", "user.email=a@b"]
            for args in (["init"], ["add", "."], [*who, "commit", "-m", "a"]):
                if kind == "git":
                    subprocess.run(
                        ["git", *args], cwd=home / at, check=True, capture_output=True
                    )
        else:
            build_dist(tmp_path, home / at, code, kind or "wheel")

    def read(home: Path) -> tuple[str, Path]:
        copy = app.take(home)
        if not is_current(copy.folder):  # as a reading does
            lock("plug", home, **HOW)
            copy = app.take(home)
        return version_in(prepare("plug", copy, **HOW)), env_path(copy.folder)

    home = plugin_of("alice")
    if cause:
        with pytest.raises(EnvironmentProblem) as problem:
            lock("plug", home, **HOW)
            prepare("plug", app.take(home), **HOW)
        assert problem.value.cause == cause and problem.value.detail
        return
    first, env = read(home)
    assert first == "alice-old"
    before = needs(home)
    put(home, "alice-new")
    if at.startswith(".."):  # outside: not watched; the next build takes it
        shutil.rmtree(env)
    else:
        assert needs(home) != before
    assert read(home)[0] == "alice-new"
    other, its = read(plugin_of("bob"))
    assert other == "bob-old" and its != env_path(app.take(home).folder)


def test_a_refused_absolute_wheel_is_accepted_once_it_is_relative(app, tmp_path):
    home = tmp_path / "plug"
    build_dist(tmp_path, home / "vendor", "new")
    write(home, {"pyproject.toml": url(home / "vendor" / WHEEL)})
    with pytest.raises(EnvironmentProblem):
        lock("plug", home, **HOW)
    relative = source(f"vendor/{WHEEL}")
    (home / "pyproject.toml").write_text(relative, encoding="utf-8")
    lock("plug", home, **HOW)
    assert version_in(prepare("plug", app.take(home), **HOW)) == "new"


def test_a_damaged_lock_file_stops_nothing(tmp_path):
    lock_text = '[[package]]\nname = "x"\nsource = { path = 3 }\n'
    files = {"pyproject.toml": project(""), "uv.lock": lock_text}
    assert needs(write(tmp_path / "p", files))


def test_a_rebuilt_wheel_that_needs_more_gets_it(app, tmp_path):
    home = write(tmp_path / "plug", {"pyproject.toml": find_links("vendor")})
    build_dist(tmp_path, home / "vendor", "old")
    lock("plug", home, **HOW)
    extra = make_thing(tmp_path, "extra", "1.0.0")
    subprocess.run(
        ["uv", "build", "--wheel", "--offline", "--out-dir", home / "vendor", extra],
        check=True,
        capture_output=True,
    )
    build_dist(tmp_path, home / "vendor", "new", needs='"extra"')
    lock("plug", home, **HOW)
    assert 'name = "extra"' in (home / "uv.lock").read_text(encoding="utf-8")
    # and a requirement the pinned version does not fit is still locked
    newer = make_thing(tmp_path, "thing", "2.0.0")
    subprocess.run(
        ["uv", "build", "--wheel", "--offline", "--out-dir", home / "vendor", newer],
        check=True,
        capture_output=True,
    )
    (home / "pyproject.toml").write_text(
        find_links("vendor").replace('"thing"', '"thing==2.0.0"'), encoding="utf-8"
    )
    lock("plug", home, **HOW)
    assert 'version = "2.0.0"' in (home / "uv.lock").read_text(encoding="utf-8")


def test_a_lock_file_that_is_out_of_date_refuses_nothing(tmp_path):
    home = write(tmp_path / "plug", {"pyproject.toml": project("")})
    stale = (
        'version = 1\nrequires-python = ">=3.11"\n[[package]]\nname = "thing"\n'
        'version = "1.0.0"\nsource = { directory = "lib" }\n'
    )
    write(home, {"uv.lock": stale, "lib/x": ""})
    lock("plug", home, **HOW)


def test_the_plugin_itself_is_not_its_own_source(app, tmp_path):
    build = (
        '[project]\nname = "plug"\nversion = "0.1.0"\nrequires-python = ">=3.11"\n'
        "dependencies = []\n" + BUILD_SYSTEM
    )
    home = write(
        tmp_path / "plug", {"pyproject.toml": build, "src/plug/__init__.py": ""}
    )
    lock("plug", home, **HOW)
    assert prepare("plug", app.take(home), **HOW).is_file()


def test_a_wheel_rebuilt_under_the_same_name_keeps_a_plain_lock(
    app, tmp_path, monkeypatch
):
    home = tmp_path / "plug"
    build_dist(tmp_path, home / "vendor", "old")
    write(home, {"pyproject.toml": source(f"vendor/{WHEEL}")})
    ran, real = [], environments._run

    def run(command, *args, **kwargs):
        ran.append(command)
        return real(command, *args, **kwargs)

    monkeypatch.setattr(environments, "_run", run)
    lock("plug", home, **HOW)
    before = needs(home)
    lock("plug", home, **HOW)  # nothing rebuilt: the plain `uv lock`
    assert "--upgrade-package" not in ran[-1] and needs(home) == before


@pytest.mark.parametrize("call", ["lock", "prepare"])
def test_what_the_disk_refuses_is_told(app, tmp_path, monkeypatch, call):
    home = plugin(tmp_path / "plug")
    copy = app.take(home)

    def refuse(*args, **kwargs):
        raise PermissionError("locked by another program")

    monkeypatch.setattr(environments, "_build_lock", refuse)
    with pytest.raises(EnvironmentProblem) as problem:
        if call == "lock":
            lock("plug", home)
        else:
            prepare("plug", copy)
    assert problem.value.cause == "not-written"
    said = words(environment_problem(problem.value))
    assert said["en"] != said["it"]
    assert all("locked by" in text for text in said.values())


def test_a_deleted_wheel_is_told_with_the_authors_path(app, tmp_path):
    home = write(tmp_path / "plug", {"pyproject.toml": find_links("vendor")})
    build_dist(tmp_path, home / "vendor", "old")
    lock("plug", home, **HOW)
    (home / "vendor" / WHEEL).unlink()
    copy = app.take(home)
    with pytest.raises(EnvironmentProblem) as problem:
        prepare("plug", copy, **HOW)
    assert str(home / "vendor" / WHEEL) in str(problem.value)
    assert copy.code not in str(problem.value)


def test_the_wait_for_another_apps_build_ends_with_the_time(app, tmp_path):
    copy = by_hand(app, tmp_path)
    env_path(copy.folder).parent.mkdir(parents=True)
    held = lock_file(Path(f"{env_path(copy.folder)}.lock"))
    with pytest.raises(EnvironmentProblem) as problem:
        prepare("plug", copy, timeout=0.3)
    assert problem.value.cause == "build-failed" and problem.value.timeout == 0.3
    unlock(held)


def test_a_folder_made_again_is_not_offered_the_old_copy(app, tmp_path):
    home = plugin(tmp_path / "mine" / "plug")
    copies.only_copies(lambda _: True)
    copies.show(home, copies.Shown(app.take(home), None))
    shutil.rmtree(home)
    copies.forget(home)
    assert copies.shown(plugin(home)).copy is None


def test_a_file_that_goes_while_it_is_copied_is_taken_again(app, tmp_path, monkeypatch):
    home = plugin(tmp_path / "mine" / "plug")
    real, gone = copies._read, []

    def read(path, limit):
        if not gone:  # an editor saves by renaming
            gone.append(path)
            raise FileNotFoundError(path)
        return real(path, limit)

    monkeypatch.setattr(copies, "_read", read)
    assert (app.take(home).folder / "pyproject.toml").is_file()


def test_another_apps_tidy_never_takes_a_folder_being_made(app, tmp_path, monkeypatch):
    real, others = copies.lock_file, []

    def lock_of_the_new_folder(path, **kwargs):
        if path.name == "lock" and path.parent != app._all and not others:
            # the folder is there, its lock not yet: another app tidies now
            others.append(threading.Thread(target=app.tidy, args=([],), daemon=True))
            others[0].start()
            others[0].join(0.5)
        return real(path, **kwargs)

    monkeypatch.setattr(copies, "lock_file", lock_of_the_new_folder)
    made = Copies(tmp_path / "data")
    others[0].join(30)
    assert made.take(plugin(tmp_path / "mine" / "plug")).folder.is_dir()
    made.close()


@pytest.mark.parametrize(
    "pyproject", [find_links("vendor"), index("vendor")], ids=["find-links", "flat"]
)
def test_a_wheel_replaced_by_a_newer_one_is_what_runs(app, tmp_path, pyproject):
    home = write(tmp_path / "plug", {"pyproject.toml": pyproject})
    build_dist(tmp_path, home / "vendor", "old")
    lock("plug", home, **HOW)
    (home / "vendor" / WHEEL).unlink()
    newer = make_thing(tmp_path, "thing", "1.0.1")
    subprocess.run(
        ["uv", "build", "--wheel", "--offline", "--out-dir", home / "vendor", newer],
        check=True,
        capture_output=True,
    )
    assert needs(home) is None  # what tells a reading to lock
    lock("plug", home, **HOW)
    assert version_in(prepare("plug", app.take(home), **HOW)) == "1.0.1"
