"""Second review round, forms, discovery, queue and CLI (G3): one uv sync per plugin folder,
a call after `close()` builds nothing, `plugins.find` sees a same-size rewrite, a malformed
confirmation answer is a refusal, the CLI names the roles for an unknown one."""

import os
import threading
from types import SimpleNamespace

import pytest
from nanoapp_core import cli, environments, formcheck, plugins
from nanoapp_core.instrument_files import InstrumentSet
from nanoapp_core.plugins import Plugin
from nanoapp_core.runcontrol import Request
from nanoapp_core.runqueue import RunQueue
from nanoapp_core.errors import RunRefused
from nanoapp_sdk.spec import RoleSpec
from tests.harness.entries import experiment_entry

from core_support.queue_requests import Control, request
from nanoapp_sdk.spec import ParamSpec

WAIT = 10.0


def fake_plugin(folder, name="p", refs=("m:a", "m:b")):
    folder.mkdir(parents=True, exist_ok=True)
    entries = tuple(experiment_entry(entry=ref, plugin=name) for ref in refs)
    return Plugin(name, "1", folder, entries, (), (), None, ())


def failing(calls=None, hold=None, entered=None):
    """An `ensure` that records, optionally waits on `hold`, then fails the build."""

    def ensure(plugin, folder, **options):
        if calls is not None:
            calls.append((plugin, options))
        if entered is not None:
            entered.set()
        if hold is not None:
            hold.wait(WAIT)
        raise environments.EnvironmentProblem(plugin, "build-failed", "x")

    return ensure


def run_all(targets):
    threads = [threading.Thread(target=t, daemon=True) for t in targets]
    for thread in threads:
        thread.start()
    return threads


def join(threads):
    for thread in threads:
        thread.join(WAIT)
        assert not thread.is_alive(), "a call hung"


def test_two_entries_of_one_plugin_build_one_at_a_time(tmp_path, monkeypatch):
    plugin = fake_plugin(tmp_path / "p")
    monkeypatch.setattr(plugins, "find", lambda folders, system=None: [plugin])
    count = {"now": 0, "max": 0}
    lock = threading.Lock()
    overlap = threading.Event()  # never set: a second build would not wait for it

    def ensure(name, folder, **options):
        with lock:
            count["now"] += 1
            count["max"] = max(count["max"], count["now"])
        overlap.wait(0.3)
        with lock:
            count["now"] -= 1
        raise environments.EnvironmentProblem(name, "build-failed", "x")

    monkeypatch.setattr(environments, "ensure", ensure)
    check = formcheck.FormCheck([tmp_path])
    join(
        run_all([lambda r=r: check.form(Request(f"p:{r}", {})) for r in ("m:a", "m:b")])
    )
    assert count["max"] == 1


def test_entries_of_different_plugins_build_together(tmp_path, monkeypatch):
    found = [
        fake_plugin(tmp_path / "a", "a", ("m:x",)),
        fake_plugin(tmp_path / "b", "b", ("m:x",)),
    ]
    monkeypatch.setattr(plugins, "find", lambda folders, system=None: found)
    barrier = threading.Barrier(2, timeout=WAIT)  # both must be inside `ensure`

    def ensure(name, folder, **options):
        barrier.wait()
        raise environments.EnvironmentProblem(name, "build-failed", "x")

    monkeypatch.setattr(environments, "ensure", ensure)
    check = formcheck.FormCheck([tmp_path])
    answers = {}

    def ask(name):
        answers[name] = check.form(Request(f"{name}:m:x", {}))

    join(run_all([lambda n=n: ask(n) for n in ("a", "b")]))
    assert all(
        a.error and a.error["type"] == "EnvironmentProblem" for a in answers.values()
    )


def test_a_call_waiting_when_the_check_closes_builds_nothing(tmp_path, monkeypatch):
    plugin = fake_plugin(tmp_path / "p")
    monkeypatch.setattr(plugins, "find", lambda folders, system=None: [plugin])
    calls, hold, entered = [], threading.Event(), threading.Event()
    monkeypatch.setattr(environments, "ensure", failing(calls, hold, entered))
    check = formcheck.FormCheck([tmp_path])
    results = []

    def ask(ref):
        results.append(check.form(Request(f"p:{ref}", {})))

    first = run_all([lambda: ask("m:a")])
    assert entered.wait(WAIT)
    # same entry (its lock) and another entry of the plugin (the folder's lock)
    waiters = run_all([lambda: ask("m:a"), lambda: ask("m:b")])
    check.close()
    hold.set()
    join(first + waiters)
    assert len(calls) == 1, "a call made after close() still built"
    assert len(results) == 3 and all(r.error for r in results)


MANIFEST = """[project]
name = "demo"
version = "0.1.0"
[tool.nanoapp]
entries = ["demo_plugin:demo"]
systems = ["linux"]
"""


def test_find_sees_a_same_size_rewrite_in_the_same_mtime_tick(tmp_path):
    folder = tmp_path / "demo"
    folder.mkdir()
    path = folder / "pyproject.toml"
    path.write_text(MANIFEST)
    before = path.stat()
    assert plugins.find([tmp_path])[0].version == "0.1.0"
    path.write_text(MANIFEST.replace("0.1.0", "0.2.0"))
    os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
    assert path.stat().st_size == before.st_size
    assert plugins.find([tmp_path])[0].version == "0.2.0"


@pytest.mark.parametrize(
    "answer",
    [object(), SimpleNamespace(lines=5), SimpleNamespace(lines=(), problems=["oops"])],
)
def test_a_malformed_confirmation_is_a_refusal(answer):
    control = Control()
    control.confirm = lambda request: answer
    queue = RunQueue(control)
    try:
        with pytest.raises(RunRefused) as refused:
            queue.add(request("fixed"))
    finally:
        queue.close()
    assert refused.value.problems[""].code == "confirm-error"
    assert queue.view().entries == ()


ENTRY = experiment_entry(
    roles=(
        RoleSpec(
            "src",
            "source",
            ("a",),
            shape="list",
            settings=(
                ParamSpec.from_data({"name": "level", "type": "float", "unit": "V"}),
            ),
        ),
        RoleSpec("gate", "source", ("a",), shape="one"),
    ),
)
INSTRUMENTS = InstrumentSet(
    {}, {"gate": ("sim", "a")}, {"src": [("sim", "a"), ("sim", "b")]}, {}
)


@pytest.mark.parametrize(
    "settings, at_ends, flag",
    [([], ["nope=keep"], "--at-end"), (["nope.x=1"], [], "--setting")],
)
def test_an_unknown_role_names_the_roles(settings, at_ends, flag):
    with pytest.raises(cli.CliError, match="unknown role 'nope'.*src, gate"):
        cli._roles_of(ENTRY, INSTRUMENTS, [], settings, at_ends)


def test_an_end_that_is_not_zero_or_keep_keeps_its_own_message():
    with pytest.raises(cli.CliError, match="--at-end needs role"):
        cli._roles_of(ENTRY, INSTRUMENTS, [], [], ["gate=bogus"])


def test_the_old_at_end_name_is_refused_and_the_message_names_keep():
    with pytest.raises(cli.CliError, match=r"zero\|keep; got 'gate=hold'"):
        cli._roles_of(ENTRY, INSTRUMENTS, [], [], ["gate=hold"])
