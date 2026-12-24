"""Test set-up for the whole repository: no test writes under the real home (M3 spec, F14).

Before any test module is imported, home and the per-user folders of every system point
at a temporary folder, so code that looks for them finds the fake ones. An audit hook
then refuses, with PermissionError, any write by the test process under the real home
outside the repository and the temporary folder. uv keeps its real cache and Pythons, so
plugin environments are not built again from the network. The SDK's own test run on
Python 3.11 loads this file too, so it keeps to 3.11 syntax.
"""

import atexit
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import pytest

# A process started by a test run (a pytest-xdist worker, a nested pytest) inherits HOME already
# pointed at the first run's fake folder: the real one is what that run recorded.
_REAL_HOME = Path(os.environ.get("NANOAPP_TEST_REAL_HOME") or Path.home())
_ROOT = Path(__file__).resolve().parent
# One temporary folder for the whole run, deleted by the process that began it: a worker may
# end without tidying, and uv leaves a lock file for every project. Pytest's own `tmp_path`
# folders stay outside it, where the last runs can be looked at.
_temp = os.environ.setdefault("PYTEST_DEBUG_TEMPROOT", tempfile.gettempdir())
if "NANOAPP_TEST_REAL_HOME" not in os.environ:
    tempfile.tempdir = tempfile.mkdtemp(prefix="nanoapp-tests-")
    atexit.register(shutil.rmtree, tempfile.tempdir, ignore_errors=True)
    for _variable in ("TMPDIR", "TEMP", "TMP"):
        os.environ[_variable] = tempfile.tempdir
_FAKE = Path(tempfile.mkdtemp(prefix="nanoapp-home-")).resolve()


def _uv_dir(*args: str) -> str | None:
    try:
        done = subprocess.run(["uv", *args], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if done.returncode != 0:
        return None
    return done.stdout.strip() or None


# uv's own folders stay where they are (they hold downloads, never test data).
for _variable, _args in (
    ("UV_CACHE_DIR", ("cache", "dir")),
    ("UV_PYTHON_INSTALL_DIR", ("python", "dir")),
):
    if not os.environ.get(_variable):
        _found = _uv_dir(*_args)
        if _found:
            os.environ[_variable] = _found

os.environ["NANOAPP_TEST_REAL_HOME"] = str(_REAL_HOME)
os.environ["HOME"] = str(_FAKE)
os.environ["USERPROFILE"] = str(_FAKE)
os.environ["APPDATA"] = str(_FAKE / "AppData" / "Roaming")
os.environ["LOCALAPPDATA"] = str(_FAKE / "AppData" / "Local")
for _variable, _sub in (
    ("XDG_CONFIG_HOME", ".config"),
    ("XDG_STATE_HOME", ".local/state"),
    ("XDG_DATA_HOME", ".local/share"),
    ("XDG_CACHE_HOME", ".cache"),
    ("XDG_DOCUMENTS_DIR", "Documents"),
):
    os.environ[_variable] = str(_FAKE / _sub)


def _key(path: str) -> str:
    return os.path.normcase(os.path.abspath(path)).rstrip("\\/") + os.sep


_HOME_KEYS = {_key(str(_REAL_HOME)), _key(os.path.realpath(_REAL_HOME))}
_ALLOWED = {
    _key(str(p))
    for p in (
        _ROOT,
        _FAKE,
        _temp,
        os.path.realpath(_temp),
        os.environ.get("UV_CACHE_DIR"),
        os.environ.get(
            "NANOAPP_ZIP_KEEP"
        ),  # a folder CI asks the zip tests to keep a copy in
    )
    if p
}
_WRITE_FLAGS = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_APPEND | os.O_TRUNC
_PATH_EVENTS = {"os.mkdir", "os.remove", "os.rmdir", "os.truncate", "shutil.rmtree"}
_inside = threading.local()


def _refused(raw: object) -> str | None:
    """The path when writing to it would touch the real home, else None."""
    if isinstance(raw, int) or raw is None:
        return None
    try:
        key = _key(os.fsdecode(raw))
    except (TypeError, ValueError):
        return None
    if not any(key.startswith(home) for home in _HOME_KEYS):
        return None
    if any(key.startswith(allowed) for allowed in _ALLOWED):
        return None
    return key.rstrip(os.sep)


def _guard(event: str, args: tuple) -> None:
    if getattr(_inside, "busy", False):
        return
    if event == "open":
        path, mode, flags = args
        writing = (isinstance(mode, str) and any(c in mode for c in "wax+")) or (
            isinstance(flags, int) and flags & _WRITE_FLAGS
        )
        targets = (path,) if writing else ()
    elif event == "os.symlink":
        # args are (what the link says, the link): the first is text, resolved against nothing,
        # and writing it touches nothing, so only the link's own path counts
        targets = args[1:2]
    elif event in ("os.rename", "os.replace", "os.link"):
        targets = args[:2]
    elif event in _PATH_EVENTS:
        targets = args[:1]
    else:
        return
    _inside.busy = True
    try:
        for target in targets:
            refused = _refused(target)
            if refused is not None:
                raise PermissionError(
                    f"A test tried to write under the real home folder: {refused}"
                )
    finally:
        _inside.busy = False


sys.addaudithook(_guard)


# The example plugins are projects of their own: their tests run in a copy
# (tests/packaging/test_examples.py), never inside the core package.
collect_ignore_glob = ["packages/nanoapp-core/src/nanoapp_core/examples/*"]


def pytest_configure(config) -> None:
    """Build the plugin environments the tests start workers in, once, before any test runs.

    On a fresh runner the first tests that need one would build it: pytest-xdist workers would
    build the same environment at once, each waiting on uv's lock, and the real-process tests
    would time out (their waits are seconds) or end with a worker still starting. Only the main
    process does it (a pytest-xdist worker has `workerinput`); a failure here is left for the
    tests that need the environment to report. The arguments are those of the core's test helpers
    (`core_support.live.ENV`), so the stamp is the one the tests find.
    """
    if hasattr(config, "workerinput"):
        return
    try:
        from nanoapp_core import environments
    except ImportError:  # the SDK's own run on an older Python has no core
        return
    folders = [*(_ROOT / "plugins").glob("*")]
    folders += (_ROOT / "packages" / "nanoapp-core" / "tests" / "plugins").glob("*")
    for folder in sorted(folders):
        if not (folder / "uv.lock").is_file():
            continue
        try:
            environments.ensure(
                folder.name, folder, python=sys.executable, offline=True
            )
        except Exception:  # noqa: BLE001
            pass


# Threads that are meant to outlive a test, by name prefix, with the reason. None today.
_PROCESS_LIFETIME_THREADS: dict[str, str] = {}
_JOIN_GRACE = 3.0  # seconds, shared by all the threads of one test


@pytest.fixture(autouse=True)
def _no_app_thread_outlives_the_test():
    """A test leaves no `nanoapp-*` thread behind: what it made, it closed.

    A thread a test left running stays for the rest of its pytest-xdist worker and can fail an
    unrelated test later. Threads still alive when the test's fixtures have closed get a short
    join (the owner's close has already asked them to end); those still alive after it fail the
    test, by name.
    """
    before = {t.ident for t in threading.enumerate()}
    yield
    new = [
        t
        for t in threading.enumerate()
        if t.ident not in before
        and t.name.startswith("nanoapp-")
        and not t.name.startswith(tuple(_PROCESS_LIFETIME_THREADS))
    ]
    deadline = time.monotonic() + _JOIN_GRACE
    for thread in new:
        thread.join(max(0.0, deadline - time.monotonic()))
    alive = sorted(t.name for t in new if t.is_alive())
    if alive:
        pytest.fail(f"threads still alive after the test closed everything: {alive}")


def pytest_addoption(parser) -> None:
    parser.addoption(
        "--quick",
        action="store_true",
        help="leave out the tests that took more than a second in CI (tests/durations.json): "
        "the local run of every change; CI runs them all",
    )


def pytest_collection_modifyitems(config, items) -> None:
    """``--quick`` keeps the tests that took at most a second in CI on this system
    (`tests/durations.json`, refreshed from CI with `scripts/durations.py merge`), and the new ones."""
    if not config.getoption("quick", False):
        return
    from scripts.durations import quick

    try:
        recorded = json.loads((_ROOT / "tests" / "durations.json").read_text("utf-8"))
    except (OSError, ValueError):
        recorded = {}
    mine = quick([item.nodeid for item in items], recorded.get(sys.platform, {}))
    kept, left = [], []
    for item in items:
        (kept if item.nodeid in mine else left).append(item)
    if left:
        config.hook.pytest_deselected(items=left)
    items[:] = kept


_seconds: dict[str, float] = {}


def pytest_runtest_logreport(report) -> None:
    """With ``NANOAPP_TEST_DURATIONS=FILE``, add up the seconds of each test's set-up, call and
    tear-down (the file is written at the end). Under pytest-xdist the main process gets every
    worker's reports, and only it writes the file."""
    if os.environ.get("NANOAPP_TEST_DURATIONS"):
        _seconds[report.nodeid] = _seconds.get(report.nodeid, 0.0) + report.duration


def pytest_sessionfinish(session) -> None:
    target = os.environ.get("NANOAPP_TEST_DURATIONS")
    if not target or hasattr(session.config, "workerinput"):
        return
    Path(target).write_text(
        json.dumps({k: round(v, 3) for k, v in sorted(_seconds.items())}, indent=1)
        + "\n",
        encoding="utf-8",
    )
