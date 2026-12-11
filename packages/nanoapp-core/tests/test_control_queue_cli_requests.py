"""Review fixes of the form, run control, queue and CLI (M6.4 steps 3-4, F3): a slow worker
start blocks nothing else, what shows between queue entries, an add refused when its summary
fails, a layout that stays through a typo, a cached plugin discovery, requests carried back
with their answers, pick problem codes, endings of the driver's kind, and the CLI's
empty and indexless picks."""

import importlib.util
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from nanoapp_core import cli, formcheck, plugins, runqueue
from nanoapp_core.formcheck import ConfirmResult, FormCheck, FormResult, check_roles
from nanoapp_core.runcontrol import Pick, Request
from nanoapp_sdk.tooling.manifest import RoleSpec
from nanoapp_core.errors import RunRefused

HERE = Path(__file__).resolve().parent


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


rigs = _load("roles_rig_fix3", HERE / "roles_rig.py")
m64 = _load("queue_m64_fix3", HERE / "test_runqueue_requests.py")
alive = rigs.alive

FOLDERS = [rigs.TEST_PLUGINS, rigs.REAL_PLUGINS]
SWEEP = "lockin-sweep:lockin_sweep:lockin_sweep"
KEEPS = "keeps:keeps:keeps_gate"
SRC = ["lockin1:aux1", "lockin1:aux2", "lockin1:aux3"]
OFFERED = {
    "lockin": ["lockin1:ref"],
    "sources": SRC,
    "meter": [],
    "gate": ["m:a"],
    "drain": ["n:a"],
}


@pytest.fixture
def make():
    made = []

    def build(**keys):
        check = FormCheck(FOLDERS, offered=lambda: OFFERED, env=rigs.ENV, **keys)
        made.append(check)
        return check

    yield build
    pids = []
    for check in made:
        pids += check.pids()
        check.close()
    deadline = time.monotonic() + 20
    while any(alive(pid) for pid in pids) and time.monotonic() < deadline:
        time.sleep(0.05)
    assert not [pid for pid in pids if alive(pid)], "a form worker was left"


def sweep(roles=None, **values):
    return Request(SWEEP, {"tau": 0.01, **values}, roles=roles)


# 1: one slow start blocks nothing else


def test_a_slow_worker_start_delays_neither_another_experiments_form_nor_close(
    make, monkeypatch
):
    release = threading.Event()
    waiting = threading.Event()
    started = []

    class Slow(formcheck.WorkerProcess):
        def start(self, hello_timeout=20.0):
            if "lockin_sweep" in self._command[-1]:
                waiting.set()
                release.wait(60)
            hello = super().start(hello_timeout)
            started.append(self)
            return hello

    monkeypatch.setattr(formcheck, "WorkerProcess", Slow)
    check = make()
    answers = []
    slow = threading.Thread(
        target=lambda: answers.append(check.form(sweep({"sources": (Pick(SRC[0]),)})))
    )
    slow.start()
    try:
        assert waiting.wait(30)
        gate = Request(KEEPS, {}, roles={"gate": Pick("m:a"), "drain": Pick("n:a")})
        began = time.monotonic()
        assert check.form(gate).ok  # another entry: not behind the slow start
        assert time.monotonic() - began < 15
        assert slow.is_alive()
        began = time.monotonic()
        check.close()  # does not wait for the start either
        assert time.monotonic() - began < 5
        assert slow.is_alive()
    finally:
        release.set()
        slow.join(30)
    assert not slow.is_alive()
    assert answers[0].error is not None and not answers[0].ok  # closed: refused
    sweeps = [w for w in started if "lockin_sweep" in w._command[-1]]
    deadline = time.monotonic() + 20
    while any(w.alive for w in sweeps) and time.monotonic() < deadline:
        time.sleep(0.05)
    assert not any(w.alive for w in sweeps)  # the late start killed its own worker
    assert check.pids() == []


# 4: the layout stays through a typo


def test_a_layout_the_worker_gave_stays_while_the_core_finds_a_problem(make):
    check = make()
    roles = {"sources": (Pick(SRC[0], {"use": "inner", "points": 3}),)}
    good = check.form(sweep(roles))
    assert good.ok and good.layout is not None
    typo = check.form(sweep(roles, tau=-1))
    assert not typo.ok and typo.problems
    assert typo.layout == good.layout


def test_a_plugin_problem_keeps_the_last_layout_too(make, monkeypatch):
    check = make()
    request = sweep({"sources": (Pick(SRC[0]),)})
    good = check.form(request)
    assert good.layout is not None
    monkeypatch.setattr(
        check,
        "_ask",
        lambda *a: ({"problems": [{"field": "tau", "message": "no"}]}, None),
    )
    again = check.form(request)
    assert again.problems and again.layout == good.layout


def test_without_a_layout_from_the_worker_the_manifests_fixed_one_else_none(make):
    check = make()
    roles = {"gate": Pick("m:a"), "drain": Pick("n:a")}
    fixed = check.form(Request(KEEPS, {"level": "x"}, roles=roles))
    assert fixed.problems and [c["name"] for c in fixed.layout["columns"]] == ["vg"]
    assert check.form(sweep({}, tau=-1)).layout is None


# 6: the answer carries the request


def test_form_and_confirm_carry_the_request_they_answer(make):
    check = make()
    request = sweep({"sources": (Pick(SRC[0]),)})
    assert check.form(request).request is request
    assert check.confirm(request).request is request
    unknown = Request("nope:x:y", {})
    assert check.form(unknown).request is unknown
    assert check.confirm(unknown).request is unknown
    assert FormResult().request is None and ConfirmResult().request is None


# 7, 8: pick problem codes, endings of the driver's kind


def _role(**keys):
    return RoleSpec("s", "Source", (), **keys)


def _codes(decl, offered, roles, **keys):
    _, problems = check_roles([decl], {"s": offered}, {"s": roles}, **keys)
    return [p["code"] for p in problems]


def test_pick_problems_carry_a_stable_code():
    one = _role(shape="list", min=2, max=3)
    assert _codes(one, ["a:1", "a:2"], (Pick("a:9"), Pick("a:1"))) == ["not-on-bench"]
    assert _codes(one, ["a:1", "a:2"], (Pick("a:1"), Pick("a:1"))) == ["used-twice"]
    assert _codes(one, ["a:1", "a:2"], (Pick("a:1"),)) == ["too-few"]
    many = tuple(Pick(f"a:{i}") for i in range(4))
    assert "too-many" in _codes(one, [p.channel for p in many], many)
    ending = _role(shape="list")
    assert _codes(ending, ["a:1"], (Pick("a:1", at_end="sideways"),)) == ["bad-ending"]
    _, problems = check_roles([_role()], {"s": ["a:1"]}, {"s": 3})
    assert problems[0]["code"] == "not-a-pick" and problems[0]["field"] == "s"
    _, problems = check_roles([_role()], {}, {"x": None})
    assert problems[0]["code"] == "unknown-role"


def test_setting_problems_carry_the_codes_of_the_parameters():
    decl = _role(
        settings=({"name": "level", "type": "float", "default": 0.0, "min": 0.0},)
    )
    assert _codes(decl, ["a:1"], Pick("a:1", {"level": -1.0})) == ["below-min"]
    assert _codes(decl, ["a:1"], Pick("a:1", {"level": "x"})) == ["not-a-number"]
    assert _codes(decl, ["a:1"], Pick("a:1", {"nope": 1})) == ["unknown-setting"]
    assert _codes(_role(), ["a:1"], Pick("a:1", {"nope": 1})) == ["no-settings"]


def test_an_ending_must_be_allowed_by_the_role_and_by_the_drivers_kind():
    decl = _role(at_end=("zero", "keep"))
    pick = Pick("a:1", at_end="keep")
    assert _codes(decl, ["a:1"], pick, endings=lambda role, ch: ("zero", "keep")) == []
    assert _codes(decl, ["a:1"], pick, endings=lambda role, ch: ("zero",)) == [
        "bad-ending"
    ]
    chosen, _ = check_roles(
        [decl],
        {"s": ["a:1"]},
        {"s": Pick("a:1", at_end="zero")},
        endings=lambda role, ch: ("zero",),
    )
    assert chosen[0].at_end == "zero"


# 5: plugin discovery is cached


def test_plugin_discovery_is_cached_until_a_manifest_file_changes(
    tmp_path, monkeypatch
):
    folder = tmp_path / "root" / "keeps"
    folder.mkdir(parents=True)
    source = rigs.TEST_PLUGINS / "keeps" / "pyproject.toml"
    (folder / "pyproject.toml").write_bytes(source.read_bytes())
    reads = []
    real = plugins._read
    monkeypatch.setattr(
        plugins, "_read", lambda *a, **k: reads.append(a) or real(*a, **k)
    )
    first = plugins.find([tmp_path / "root"])
    again = plugins.find([tmp_path / "root"])
    assert len(reads) == 1 and again == first and again is not first
    with (folder / "pyproject.toml").open("a", encoding="utf-8") as handle:
        handle.write("\n# re-synced\n")
    assert plugins.find([tmp_path / "root"]) == first and len(reads) == 2
    (folder / "pyproject.toml").write_text("[project]\nname = 'x'\n", encoding="utf-8")
    assert plugins.find([tmp_path / "root"]) == []  # no longer a plugin


# 2, 3: the queue


@pytest.fixture
def control():
    return m64.Control()


@pytest.fixture
def queue(control):
    built = m64.base.RunQueue(control)
    yield built
    built.close()


def _shown(entry):
    return {name: value for name, value, _ in entry.differs}


def test_what_differs_between_entries_includes_picks_settings_and_endings(queue):
    queue.add(m64.request("fixed", "fixed", tau=0.01))
    other = queue.add(
        Request(
            m64.REF,
            {"tau": 0.01},
            roles={
                "sources": (
                    Pick("lockin1:aux2", {"use": "fixed", "value": 0.5}, "keep"),
                    Pick("lockin1:aux1", {"use": "fixed"}),
                )
            },
        )
    )
    shown = _shown(other)
    assert shown["sources"] == ("lockin1:aux2", "lockin1:aux1")
    assert shown["sources[0].value"] == 0.5
    assert shown["sources[0].at_end"] == "keep"
    assert "tau" not in shown
    same = queue.add(m64.request("fixed", "fixed", tau=0.01))
    assert "sources" in _shown(same)  # the order of the picks came back
    twin = queue.add(m64.request("fixed", "fixed", tau=0.01))
    assert "sources" not in _shown(twin)


@pytest.mark.parametrize(
    "steer",
    [
        lambda c: setattr(c, "confirm_raises", RuntimeError("worker gone")),
        lambda c: setattr(
            c,
            "result",
            SimpleNamespace(
                lines=(), problems=({"field": "tau", "message": "too slow"},)
            ),
        ),
        lambda c: setattr(
            c,
            "result",
            SimpleNamespace(
                lines=(),
                problems=(),
                error={"type": "WorkerTimeout", "message": "hung"},
            ),
        ),
    ],
)
def test_an_add_whose_summary_fails_is_refused_with_the_reason(control, queue, steer):
    control.result = None
    original = control.confirm

    def confirm(request):
        original(request)
        if control.result is not None:
            return control.result
        return SimpleNamespace(lines=control.lines)

    control.confirm = confirm
    steer(control)
    with pytest.raises(RunRefused) as refused:
        queue.add(m64.request("fixed"))
    assert str(refused.value) and refused.value.problems
    assert queue.view().entries == ()
    with pytest.raises(RunRefused):
        queue.add_series(m64.request("fixed"), "sources[0].value", "0:1:0.5")
    assert queue.view().entries == () and len(control.confirmed) == 2  # one each


# 10: the CLI's empty and indexless picks

picks_base = _load("cli_picks_fix3", HERE / "test_cli_picks.py")


def _roles(*picks, settings=(), endings=()):
    entry = SimpleNamespace(spec=m64._spec())
    return cli._roles_of(entry, None, list(picks), list(settings), list(endings))


def test_an_empty_pick_leaves_an_optional_role_empty_and_is_refused_for_a_one_role():
    roles = _roles("meter=", "sources=lockin1:aux1", "lockin=lockin1:ref")
    assert roles["meter"] is None and roles["lockin"].channel == "lockin1:ref"
    with pytest.raises(cli._CliError, match="lockin"):
        _roles("lockin=", "sources=lockin1:aux1")


@pytest.mark.parametrize(
    "extra",
    [
        {"endings": ["sources=keep"]},
        {"settings": ["sources.value=0.5"]},
    ],
)
def test_an_ending_or_setting_on_a_list_role_needs_an_index(extra):
    with pytest.raises(cli._CliError, match=r"give an index: sources\[0\]"):
        _roles("sources=lockin1:aux1,lockin1:aux2", **extra)


def test_the_run_command_refuses_them_as_one_error_line(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("UV_OFFLINE", "1")
    cfg = picks_base.lock_in_bench(tmp_path)
    plugins_args = [str(arg) for p in picks_base.PLUGINS for arg in ("--plugins", p)]
    for args, wanted in (
        (["--end", "sources=keep"], "give an index: sources[0]"),
        (["--pick", "lockin="], "lockin"),
    ):
        code = cli.main(
            [
                "run",
                SWEEP,
                *map(str, picks_base.base.save_args(tmp_path)),
                "--settings",
                str(cfg),
                *plugins_args,
                "--set",
                "tau=0.01",
                *args,
            ]
        )
        err = capsys.readouterr().err
        assert code == 1 and err.startswith("error: ") and wanted in err
        assert len(err.splitlines()) == 1


def test_a_kept_channel_reads_plainly_in_a_reason():
    kept = m64.Blocker("kept", ("gate", "m:a", 0.5, "V"))
    assert runqueue._blocker_text(kept) == "kept:gate:m:a at 0.5 V"
    assert runqueue._blocker_text(m64.Blocker("not-safe", ("g", "a"))) == "not-safe:g:a"


# F4: a list item bound to an instrument this PC lacks


def _ghost_bench(tmp_path):
    from nanoapp_core.bench import (
        Instrument,
        ProjectBench,
        ProjectChannel,
        ProjectRole,
        save_instruments,
        save_project,
    )

    limits = picks_base.LIMITS
    instruments = {
        "lockin1": Instrument(
            "lockin1", "sim-lock-in", "SIM830::1", {}, {}, check_every=0.0
        )
    }
    roles = {
        "lockin": ProjectRole("lockin1:ref", {"max_frequency": 102000.0}),
        "sources": ProjectRole(
            channels=(
                ProjectChannel("lockin1:aux1", limits),
                ProjectChannel("ghost:aux1", limits),
            )
        ),
    }
    cfg = tmp_path / "cfg"
    save_instruments(cfg / "instruments.toml", instruments)
    save_project(
        tmp_path / "data" / "Giulio" / "FETs" / "bench.toml", ProjectBench(roles)
    )
    return cfg


def test_a_run_that_uses_a_missing_list_item_is_refused_and_one_that_skips_it_is_not(
    tmp_path, monkeypatch, capsys
):
    monkeypatch.setenv("UV_OFFLINE", "1")
    cfg = _ghost_bench(tmp_path)
    plugins_args = [str(a) for p in picks_base.PLUGINS for a in ("--plugins", p)]

    def run(*extra):
        code = cli.main(
            [
                "run",
                SWEEP,
                *map(str, picks_base.base.save_args(tmp_path)),
                "--settings",
                str(cfg),
                *plugins_args,
                "--set",
                "tau=0.01",
                *extra,
            ]
        )
        return code, capsys.readouterr().err

    code, err = run()  # every bench channel: the missing one included
    assert code != 0 and "sources[1] is bound to ghost" in err
    code, err = run("--pick", "sources=ghost:aux1")
    assert code != 0 and "sources[1]" in err
    code, err = run("--pick", "sources=lockin1:aux1")  # leaves it out
    assert "ghost" not in err and code == 0, err


def test_one_instrument_is_not_a_whole_and_a_channel_in_one_run():
    decls = [RoleSpec("s", "Source", ()), RoleSpec("t", "Source", ())]
    offered = {"s": ["a", "a:1", "b:1"], "t": ["a", "a:1", "b:1"]}
    for first, second in [("a", "a:1"), ("a:1", "a")]:
        chosen, problems = check_roles(
            decls, offered, {"s": Pick(first), "t": Pick(second)}
        )
        assert [(p["field"], p["code"]) for p in problems] == [("t", "used-twice")]
        assert [c.channel for c in chosen] == [first]
    _, problems = check_roles(decls, offered, {"s": Pick("a:1"), "t": Pick("b:1")})
    assert problems == []


def test_role_settings_given_as_text_or_a_whole_float_are_converted_as_parameters_are():
    decl = _role(
        settings=(
            {"name": "level", "type": "float", "default": 0.0},
            {"name": "count", "type": "int", "default": 1},
        )
    )
    chosen, problems = check_roles(
        [decl], {"s": ["a:1"]}, {"s": Pick("a:1", {"level": "1.5", "count": 3.0})}
    )
    assert problems == []
    assert chosen[0].settings == {"level": 1.5, "count": 3}
    assert isinstance(chosen[0].settings["count"], int)
    assert _codes(decl, ["a:1"], Pick("a:1", {"count": "3.5"})) == ["not-an-integer"]
