"""The form and confirm calls through the experiment's own worker (M6.4 D4, F5, F9, R6):
problems on the right fields, the layout's columns, an author's check that raises or hangs,
the protocol 2 fallback, worker reuse and no process left behind. Real test plugins."""

import hashlib
import importlib.util
import os
import signal
import time
from pathlib import Path

import pytest
from nanoapp_core import environments, formcheck
from nanoapp_core.formcheck import FormCheck
from nanoapp_core.runcontrol import Pick, Request

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("roles_rig", HERE / "roles_rig.py")
rigs = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rigs)
rig_for = rigs.rig_for
alive = rigs.alive

FOLDERS = [rigs.TEST_PLUGINS, rigs.REAL_PLUGINS]
SWEEP = "lockin-sweep:lockin_sweep:lockin_sweep"
PULSES = "pulses:pulses:pulses"
OLD = "sdk05:old_sweep:old_sweep"
SRC = ["lockin1:aux1", "lockin1:aux2", "lockin1:aux3"]
OFFERED = {"lockin": ["lockin1:ref"], "sources": SRC, "meter": []}
INNER = {"use": "inner", "start": 0.0, "stop": 1.0, "points": 3}


def offered_of(table):
    return lambda: table


@pytest.fixture
def make():
    made = []

    def build(offered=None, **keys):
        check = FormCheck(
            FOLDERS,
            offered=offered_of(offered or OFFERED),
            env=rigs.ENV,
            **keys,
        )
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


def csv(data=b"0.0\n1.0\n2.0\n", name="v.csv"):
    return {"name": name, "data": data, "sha256": hashlib.sha256(data).hexdigest()}


def fields(problems):
    return [p["field"] for p in problems]


def test_the_authors_check_puts_its_problems_on_the_picks_that_cause_them(make):
    form = make().form(
        sweep(
            {
                "sources": (
                    Pick(SRC[0], INNER),
                    Pick(SRC[1], INNER),
                    Pick(
                        SRC[2], {"use": "outer", "start": 0.0, "stop": 1.0, "points": 2}
                    ),
                )
            }
        )
    )
    assert fields(form.problems) == ["sources[1].use"]
    assert form.error is None and not form.ok
    assert form.layout is not None  # the layout is still given when it can be computed


def test_a_parameter_problem_comes_from_the_core_and_asks_no_worker(make):
    check = make()
    form = check.form(sweep(frequency=-1.0))
    (problem,) = form.problems
    assert problem["field"] == "frequency" and problem["code"] == "below-min"
    assert check.pids() == []  # the worker is asked only when the core has none


def test_a_pick_the_bench_does_not_offer_is_a_core_problem(make):
    check = make()
    form = check.form(sweep({"sources": (Pick("lockin1:aux9"),)}))
    assert fields(form.problems) == ["sources[0]"] and check.pids() == []


def test_a_role_the_bench_leaves_unbound_is_the_benchs_blocker_not_a_form_problem(make):
    form = make(offered={"lockin": [], "sources": SRC, "meter": []}).form(sweep())
    assert "lockin" not in fields(form.problems)


def test_the_worker_names_the_parameter_at_fault(make):
    form = make().form(sweep(harmonic=3, frequency=50000.0))
    assert fields(form.problems) == ["harmonic"]
    message = form.problems[0]["message"]
    assert (
        isinstance(message, dict) and "en" in message
    )  # text or one text per language


def test_the_layout_gives_the_columns_of_the_picks(make):
    form = make().form(
        sweep(
            {
                "sources": (
                    Pick(SRC[2], INNER),
                    Pick(SRC[0], {"use": "fixed", "value": 1.0}),
                )
            }
        )
    )
    assert form.ok
    names = [c["name"] for c in form.layout["columns"]]
    assert names == ["aux3", "aux1", "X", "Y", "R", "phase"]
    assert form.layout["plots"]


def test_a_downward_sweep_is_drawn_on_increasing_axes(make):
    down = {"use": "inner", "start": 1.0, "stop": 0.0, "points": 3}
    outer = {"use": "outer", "start": 2.0, "stop": 1.0, "points": 2}
    form = make().form(sweep({"sources": (Pick(SRC[0], down), Pick(SRC[1], outer))}))
    assert form.ok and form.error is None
    grid = form.layout["plots"][0]
    assert grid["xs"] == [0.0, 0.5, 1.0] and grid["ys"] == [1.0, 2.0]


def test_a_sweep_with_the_same_start_and_stop_is_a_problem_on_that_source(make):
    flat = {"use": "inner", "start": 1.0, "stop": 1.0, "points": 3}
    form = make().form(sweep({"sources": (Pick(SRC[0], flat),)}))
    assert fields(form.problems) == ["sources[0].stop"]


def test_confirm_gives_the_lines_the_author_wrote(make):
    result = make().confirm(sweep({"sources": (Pick(SRC[0], INNER),)}))
    assert result.error is None and result.problems == ()
    assert len(result.lines) == 3 and "aux1 0 to 1 V" in result.lines[0]["en"]


def test_confirm_with_a_problem_says_which(make):
    result = make().confirm(sweep(frequency=-1.0))
    assert result.lines == () and fields(result.problems) == ["frequency"]


def test_a_file_is_checked_by_the_core_then_by_the_author(make):
    check = make({"gate": ["m:a"], "bias": ["m:b"]})
    request = lambda f, **v: Request(PULSES, {"voltages": f, **v})  # noqa: E731
    form = check.form(request(csv()))
    assert form.ok, form
    lines = check.confirm(request(csv())).lines
    assert "3 values from 0 to 2 V" in lines[0]["en"]
    assert "9 points" in lines[1]["en"]
    assert check.pids() != []
    pids = check.pids()
    bad = check.form(request(csv(name="v.txt")))
    assert [(p["field"], p["code"]) for p in bad.problems] == [
        ("voltages", "wrong-suffix")
    ]
    changed = {**csv(), "sha256": hashlib.sha256(b"x").hexdigest()}
    assert [p["code"] for p in check.form(request(changed)).problems] == ["changed"]
    assert check.form(Request(PULSES, {})).problems[0]["code"] == "missing-file"
    assert check.pids() == pids  # all of it on the one worker
    # the author's own check reads the file's rows
    rows = check.form(request(csv(b"0.0\nabc\n")))
    assert fields(rows.problems) == ["voltages"]
    assert "row 2" in rows.problems[0]["message"]["en"]


def test_a_check_that_raises_is_the_plugins_error_and_start_stays_off(make):
    form = make({"gate": ["m:a"]}).form(Request("holds:holds:check_raises", {}))
    assert not form.ok and form.problems == ()
    assert form.error["type"] == "ValueError"
    assert "the author's check broke" in form.error["message"]
    assert form.error["file"].endswith("holds.py") and form.error["line"]


def test_a_check_that_hangs_is_an_error_and_the_next_call_gets_a_new_worker(
    make, monkeypatch
):
    started = []

    class Spy(formcheck.WorkerProcess):
        def start(self, hello_timeout=20.0):
            hello = super().start(hello_timeout)
            started.append(self.pid)
            return hello

    monkeypatch.setattr(formcheck, "WorkerProcess", Spy)
    check = make({"gate": ["m:a"]}, timeout=1.0)
    request = Request("holds:holds:check_hangs", {})
    began = time.monotonic()
    first = check.form(request)
    assert time.monotonic() - began < 6 and first.error is not None
    assert first.error["type"] == "WorkerTimeout" and not first.ok
    assert check.pids() == []  # the hanging worker was killed
    assert check.form(request).error is not None
    assert len(started) == 2 and started[0] != started[1]
    assert not alive(started[0])


def test_the_sdks_own_limit_answers_before_the_core_gives_up(make):
    check = make({"gate": ["m:a"]})
    request = Request("holds:holds:check_hangs", {})
    first = check.form(request)
    assert first.error["type"] == "Timeout" and "5 s" in first.error["message"]
    assert check.pids() == []  # the worker still running the check was dropped


def test_a_form_call_after_the_sdks_limit_gets_a_new_worker_not_busy(make, monkeypatch):
    started = []

    class Spy(formcheck.WorkerProcess):
        def start(self, hello_timeout=20.0):
            hello = super().start(hello_timeout)
            started.append(self.pid)
            return hello

    monkeypatch.setattr(formcheck, "WorkerProcess", Spy)
    check = make({"gate": ["m:a"]})
    request = Request("holds:holds:check_hangs", {})
    assert check.form(request).error["type"] == "Timeout"
    again = check.form(request)  # a fresh worker, not the one still busy
    assert again.error["type"] == "Timeout"
    assert len(started) == 2 and started[0] != started[1]
    assert not alive(started[0])


def test_a_worker_is_reused_and_close_leaves_no_process(make):
    check = make()
    request = sweep({"sources": (Pick(SRC[0]),)})
    assert check.form(request).ok
    (pid,) = check.pids()
    assert check.form(request).ok and check.confirm(request).lines
    assert check.pids() == [pid]
    check.close()
    deadline = time.monotonic() + 20
    while alive(pid) and time.monotonic() < deadline:
        time.sleep(0.05)
    assert not alive(pid) and check.pids() == []
    assert check.form(request).error is not None  # closed: no new worker


def test_a_crashed_worker_is_started_again_on_the_next_call(make):
    check = make()
    request = sweep({"sources": (Pick(SRC[0]),)})
    assert check.form(request).ok
    (pid,) = check.pids()
    os.kill(
        pid, getattr(signal, "SIGKILL", signal.SIGTERM)
    )  # TerminateProcess on Windows
    deadline = time.monotonic() + 20
    # the worker's own view too: on Windows the exit code shows before the handle is signalled,
    # and a call that still finds the worker "alive" gets the died-while-waiting error
    while (alive(pid) or pid in check.pids()) and time.monotonic() < deadline:
        time.sleep(0.05)
    result = check.form(request)
    assert result.ok, result.error
    assert check.pids() != [pid] and len(check.pids()) == 1


def test_a_changed_environment_gets_a_new_worker(make, monkeypatch):
    check = make()
    request = sweep({"sources": (Pick(SRC[0]),)})
    assert check.form(request).ok
    (pid,) = check.pids()
    monkeypatch.setattr(environments, "_fingerprint", lambda folder: "changed")
    assert check.form(request).ok
    assert check.pids() != [pid] and len(check.pids()) == 1


def test_a_protocol_2_plugin_has_the_manifests_layout_and_no_confirm_lines(make):
    check = make({"gate": ["sim:a"]})
    request = Request(OLD, {"stop": 1.0})
    form = check.form(request)
    assert form.ok and form.problems == ()
    assert [c["name"] for c in form.layout["columns"]] == ["vg", "i"]
    assert check.confirm(request).lines == ()
    assert check.form(Request(OLD, {"stop": "x"})).problems[0]["code"] == "not-a-number"


def test_unknown_experiments_are_a_problem_not_a_crash(make):
    assert make().form(Request("nope:x:y", {})).problems


def test_confirm_leaves_an_unbound_role_to_the_benchs_blocker_as_the_form_does(make):
    check = make(offered={"lockin": [], "sources": SRC, "meter": []})
    result = check.confirm(sweep())
    assert "lockin" not in fields(result.problems)


def test_a_form_worker_is_stamped_with_the_plugins_python_files(tmp_path):
    folder = tmp_path / "plug"
    (folder / ".venv").mkdir(parents=True)
    (folder / "pyproject.toml").write_text("[project]\nname='x'\n")
    (folder / "uv.lock").write_text("")
    code = folder / "x.py"
    code.write_text("a = 1\n")
    first = formcheck._stamp(folder)
    assert first == formcheck._stamp(folder)
    (folder / ".venv" / "lib.py").write_text("ignored = 1\n")
    assert formcheck._stamp(folder) == first  # the environment is not the plugin's code
    code.write_text("a = 22\n")
    assert formcheck._stamp(folder) != first
    (folder / "pyproject.toml").write_text("[project]\nname='y'\n")
    assert formcheck._stamp(folder) is not None
    (folder / "pyproject.toml").unlink()
    assert formcheck._stamp(folder) is None


def test_an_edited_plugin_file_gets_a_new_worker(make, monkeypatch):
    check = make()
    request = sweep({"sources": (Pick(SRC[0]),)})
    assert check.form(request).ok
    (pid,) = check.pids()
    monkeypatch.setattr(formcheck, "_stamp", lambda folder: "edited")
    assert check.form(request).ok
    assert check.pids() != [pid] and len(check.pids()) == 1
