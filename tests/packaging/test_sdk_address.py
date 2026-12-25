"""Where a created plugin takes its SDK from (M10 R6): the release's own file, a path in a checkout,
or NANOAPP_SDK_BASE; a release built here that uv locks against; and a public release that no
upload writes over. The release is built from a copy, and ``gh`` is a fake."""

import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import sysconfig
import tomllib
import zipfile
from pathlib import Path

import pytest

from nanoapp_core import create, environments
from tests.packaging.test_install_scripts import _copy_of_the_checkout

REPO = Path(__file__).resolve().parent.parent.parent
SDK = REPO / "packages" / "nanoapp-sdk"
VERSION = tomllib.loads((SDK / "pyproject.toml").read_text(encoding="utf-8"))[
    "project"
]["version"]
WHEEL = f"nanoapp_sdk-{VERSION}-py3-none-any.whl"
TAGGED = "https://github.com/kodai2199/nanoapp/releases/download/v1.2.0-rc1"
ENV = {
    **os.environ,
    "PYTHONDONTWRITEBYTECODE": "1",
    "UV_OFFLINE": "1",
    "UV_PYTHON": sys.executable,
}
ENV.pop("VIRTUAL_ENV", None)
ENV.pop("NANOAPP_SDK_BASE", None)
# the build backend may have to be fetched, as for the app's own wheel
ONLINE = {k: v for k, v in ENV.items() if k != "UV_OFFLINE"}


def run(cwd: Path, *command: str, env=ENV) -> str:
    done = subprocess.run(
        command, cwd=cwd, capture_output=True, text=True, env=env, timeout=600
    )
    assert done.returncode == 0, done.stdout + done.stderr
    return done.stdout


@pytest.fixture(scope="module")
def release(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, Path, Path]:
    """The files of a release tagged v1.2.0-rc1, the checkout that built them, and the core
    wheel unpacked."""
    if shutil.which("uv") is None or shutil.which("git") is None:
        pytest.skip("uv and git needed")
    work = tmp_path_factory.mktemp("release")
    copy = _copy_of_the_checkout(work)
    out = work / "files é"  # a space and an accent, as a user's folder may have
    script = str(copy / "scripts" / "build_release.py")
    arguments = ["--out", str(out), "--base-url", TAGGED + "/"]
    run(copy, sys.executable, script, *arguments, env=ONLINE)
    (wheel,) = out.glob("nanoapp_core-*.whl")
    with zipfile.ZipFile(wheel) as core:
        core.extractall(work / "core")
    return out, copy, work / "core"


def source_in(core: Path, env: dict) -> dict:
    """``sdk_source()`` as the built core says it."""
    code = "from nanoapp_core.create import sdk_source; print(sdk_source(), end='')"
    value = run(core, sys.executable, "-c", code, env={**env, "PYTHONPATH": str(core)})
    return tomllib.loads(f"sdk = {value}")["sdk"]


@pytest.mark.xdist_group("sdk-address")
def test_address_has_the_release_tag(release):
    out, copy, core = release
    assert (out / WHEEL).is_file()
    assert source_in(core, ENV) == {"url": f"{TAGGED}/{WHEEL}"}
    # written for the wheels only: left behind it would change what a checkout does
    assert (
        not (copy / "packages/nanoapp-core/src/nanoapp_core/examples")
        .joinpath("sdk-address.txt")
        .exists()
    )


def test_base_override(tmp_path):
    folder = tmp_path / "a b é"
    folder = folder if sys.platform == "win32" else folder.with_name('a b é "c')
    file = {"path": f"{folder.as_posix()}/{WHEEL}"}
    cases = {
        "https://example.test/x/": {"url": f"https://example.test/x/{WHEEL}"},
        "http://127.0.0.1:8000": {"url": f"http://127.0.0.1:8000/{WHEEL}"},
        str(folder): file,
        str(folder) + os.sep: file,
        folder.as_uri(): file,
    }
    for base, source in cases.items():
        value = create.sdk_source({"NANOAPP_SDK_BASE": base})
        assert tomllib.loads(f"sdk = {value}")["sdk"] == source, base


def lock_sync_and_test(folder: Path) -> str:
    """The new plugin locked, synced, checked and tested. The `dev` group is left out, so that
    `uv lock` needs nothing from the network; pytest is this environment's."""
    path = folder / "pyproject.toml"
    text = path.read_text(encoding="utf-8")
    group = '[dependency-groups]\ndev = ["pytest>=8"]\n'
    assert group in text
    path.write_text(text.replace(group, ""), encoding="utf-8", newline="\n")
    uv = environments.find_uv()
    run(folder, uv, "lock")
    run(folder, uv, "run", "python", "-m", "nanoapp_sdk", "check")
    code = (
        "import sys; sys.path.append(sys.argv.pop(1)); import pytest; "
        "sys.exit(pytest.main(['-q', '-p', 'no:cacheprovider']))"
    )
    run(folder, uv, "run", "python", "-c", code, sysconfig.get_path("purelib"))
    return (folder / "uv.lock").read_text(encoding="utf-8")


@pytest.mark.xdist_group("sdk-address")
@pytest.mark.parametrize("example", [e.id for e in create.EXAMPLES])
def test_a_created_plugin_locks_against_a_built_release(tmp_path, release, example):
    out, _copy, core = release
    env = {**ENV, "NANOAPP_SDK_BASE": out.as_uri()}
    value = create.sdk_source(env)
    assert tomllib.loads(f"sdk = {value}")["sdk"] == source_in(core, env)
    folder = create.create(example, "Diode test", tmp_path, sdk=value)
    lock = tomllib.loads(lock_sync_and_test(folder))
    (sdk,) = [p for p in lock["package"] if p["name"] == "nanoapp-sdk"]
    assert Path(sdk["source"]["path"]).name == WHEEL


def test_a_created_plugin_locks_against_the_checkout(tmp_path):
    sdk = create.sdk_source({})
    assert tomllib.loads(f"sdk = {sdk}")["sdk"] == {
        "path": SDK.as_posix(),
        "editable": True,
    }
    lock_sync_and_test(create.create("iv-curve", "Diode test", tmp_path, sdk=sdk))


def test_a_checkout_without_examples_still_builds(tmp_path, monkeypatch):
    """The update check in CI builds the base commit with this script, and that commit may be
    older than the examples."""
    spec = importlib.util.spec_from_file_location(
        "build_release", REPO / "scripts" / "build_release.py"
    )
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    root, out = tmp_path / "base", tmp_path / "files"
    (root / "packages" / "nanoapp-sdk").mkdir(parents=True)
    shutil.copy(SDK / "pyproject.toml", root / "packages" / "nanoapp-sdk")

    def run_without_building(command, cwd, what):
        if what == "uv build":
            for name in ("nanoapp-0", "nanoapp_core-0", "nanoapp_sdk-" + VERSION):
                (out / f"{name}-py3-none-any.whl").write_bytes(b"wheel")

    monkeypatch.setattr(script, "_run", run_without_building)
    monkeypatch.setattr(script.ship_plugins, "stage", lambda *folders: None)
    script.build(out, root=root)
    assert len((out / "install-requirements.txt").read_text("utf-8").splitlines()) == 3


# A release as gh shows it: {"tag", "draft", "assets": {name: text}}; every call goes to a log. It does what
# gh does with a name already there: refuses, unless told to --clobber.
GH = """#!{python}
import json, os, sys
state_file, log = os.environ["GH_STATE"], os.environ["GH_LOG"]
args = sys.argv[1:]
with open(log, "a") as f:
    f.write(json.dumps(args) + "\\n")
with open(state_file) as f:
    state = json.load(f)
verb = args[1]
def read(files):
    return {os.path.basename(x).replace(" ", "."): open(x).read() for x in files}
if verb == "list":
    print(state.get("tag", ""))
elif verb == "view":
    if "isDraft" in args:
        if state.get("broken"):
            sys.exit(1)
        print("true" if state["draft"] else "false")
    else:
        print("\\n".join(state["assets"]))
elif verb == "upload":
    files = [x for x in args[3:] if not x.startswith("-")]
    if "--clobber" not in args and set(read(files)) & set(state["assets"]):
        sys.exit("asset already exists")
    state["assets"].update(read(files))
elif verb == "create":
    files = args[args.index("--generate-notes") + 1 :]
    state = dict(tag=args[2], draft=True, assets=read(x for x in files if os.sep in x))
elif verb == "download":
    for name, text in state["assets"].items():
        with open(os.path.join(args[args.index("-D") + 1], name), "w") as f:
            f.write(text)
elif verb == "edit":
    state["draft"] = False
with open(state_file, "w") as f:
    json.dump(state, f)
"""
FILES = ["NanoApp Setup.exe", "install.sh", "nanoapp_sdk.whl"]
UPLOADED = ["NanoApp.Setup.exe", "install.sh", "nanoapp_sdk.whl"]
POSIX = pytest.mark.skipif(sys.platform == "win32", reason="the job runs on Linux")


def release_of(state: str, *names: str) -> dict:
    """A release of the tag holding these files as an earlier run built them."""
    assets = dict.fromkeys(names, "old")
    return {"tag": "v1.2.0", "draft": state == "draft", "assets": assets}


def script(work: Path, name: str, state: dict, files=FILES, publish="true"):
    """A release job's script against a fake release: what it did, the release after, and
    the calls that could write."""
    (work / "bin").mkdir(exist_ok=True)
    (work / "release-files").mkdir(exist_ok=True)
    for file in files:
        (work / "release-files" / file).write_text("new", encoding="utf-8")
    gh = work / "bin" / "gh"
    gh.write_text(GH.replace("{python}", sys.executable), encoding="utf-8")
    gh.chmod(0o755)
    (work / "state.json").write_text(json.dumps(state), encoding="utf-8")
    (work / "log").write_text("", encoding="utf-8")
    env = {
        **ENV,
        "PATH": f"{work / 'bin'}{os.pathsep}{os.environ['PATH']}",
        "GH_STATE": str(work / "state.json"),
        "GH_LOG": str(work / "log"),
        "GITHUB_REF_NAME": "v1.2.0",
        "PUBLISH": publish,
        "STABLE": "true",
    }
    done = subprocess.run(
        ["bash", str(REPO / "scripts" / name)],
        cwd=work,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )
    log = (work / "log").read_text(encoding="utf-8").splitlines()
    calls = [c for c in map(json.loads, log) if c[1] not in ("list", "view")]
    after = json.loads((work / "state.json").read_text(encoding="utf-8"))
    return done, after, calls


@POSIX
@pytest.mark.parametrize(
    "state, verbs",
    [
        ({}, ["create", "edit"]),
        (release_of("draft", "install.sh"), ["upload", "edit"]),
        (release_of("public"), ["upload", "edit"]),
        (release_of("public", "install.sh"), ["upload", "edit"]),
        (release_of("public", *UPLOADED), ["edit"]),
    ],
    ids=["new", "draft", "public, empty", "public, one there", "public, complete"],
)
def test_public_file_never_replaced(tmp_path, state, verbs):
    done, after, calls = script(tmp_path, "ci_release_publish.sh", state)
    assert done.returncode == 0, done.stderr
    assert [c[1] for c in calls] == verbs and "--latest" in calls[-1]
    assert after["draft"] is False and sorted(after["assets"]) == UPLOADED
    # only a public file stays as it was
    kept = set() if state.get("draft") else set(state.get("assets", ()))
    assert {n for n, text in after["assets"].items() if text == "old"} == kept
    if not state:
        assert "--draft" in calls[0]


@POSIX
def test_nothing_is_uploaded_when_the_state_is_not_known(tmp_path):
    state = {**release_of("public"), "broken": True}
    for name in ("ci_release_publish.sh", "ci_release_public.sh"):
        done, after, calls = script(tmp_path, name, state)
        assert done.returncode != 0 and calls == [] and after == state


ZIPS = [f"NanoApp-1.2.0-{s}-x86_64.zip" for s in ("linux", "macos", "windows")]


@POSIX
def test_a_rerun_of_a_published_tag_hashes_the_public_files(tmp_path):
    """A rebuilt zip differs from the public one, and the package managers must name what
    they will download."""
    state = release_of("public", *ZIPS)
    done, _, _ = script(tmp_path, "ci_release_public.sh", state, files=ZIPS)
    assert done.returncode == 0, done.stderr
    (tmp_path / "scripts").symlink_to(REPO / "scripts")
    run(tmp_path, "bash", "scripts/ci_package_files.sh")
    files = [p for p in (tmp_path / "package-files").rglob("*") if p.is_file()]
    said = "".join(
        p.read_text(encoding="utf-8", errors="replace") for p in files
    ).lower()
    assert hashlib.sha256(b"old").hexdigest() in said
    assert hashlib.sha256(b"new").hexdigest() not in said
    # and the job does it before the package files are made
    job = (REPO / ".github" / "workflows" / "full.yml").read_text(encoding="utf-8")
    assert job.index("ci_release_public.sh") < job.index("ci_package_files.sh")


@POSIX
@pytest.mark.parametrize(
    "state, publish",
    [
        ({}, "true"),
        (release_of("draft", "install.sh"), "true"),
        (release_of("public", "install.sh"), "false"),
    ],
    ids=["new tag", "draft", "dry run"],
)
def test_the_built_files_stay_unless_the_release_is_public(tmp_path, state, publish):
    done, _, calls = script(tmp_path, "ci_release_public.sh", state, publish=publish)
    assert done.returncode == 0 and calls == [], done.stderr
    assert (tmp_path / "release-files" / "install.sh").read_text("utf-8") == "new"
