"""M6.4 F3, F4, F7: an experiment worker run with roles, settings, a file and a layout.

Each test starts a real worker and plays the app core over the pipes, as ``test_worker.py``
does (with a smaller ``Core``). Every wait is on a condition (5 s at most).
"""

import base64
import hashlib
import subprocess
import sys
import threading
import time

import pytest

from nanoapp_sdk import kinds

from nanoapp_sdk.transport import driver_dispatch
from nanoapp_sdk.transport.protocol import Channel, RemoteError, decode

WAIT = 5

PLUGIN = """
from nanoapp_sdk import File, Layout, Param, Plot, Role, Roles, Settings, experiment, kinds


class Source(Settings):
    use: str = Param("fixed", choices=("fixed", "inner"))
    value: float = Param(0.0, unit="V", when=("use", "fixed"))


@experiment(name="Many", columns={"n": "", "v": "V"})
def many(
    run,
    sources: list[kinds.SourceMeter] = Roles(min=1, max=3, each=Source),
    probe: kinds.SourceMeter | None = None,
    gate: kinds.SourceMeter = Role(each=Source),
):
    run.log(f"probe {probe is None}")
    run.log(f"gate {gate.channel} {gate.settings.use}")
    for source in sources:
        run.log(f"{source.channel} {source.settings.use} {source.settings.as_dict()}")
        source.set_voltage(1.0)
    if probe is not None:
        run.emit(n=len(sources), v=probe.measure_voltage())
    else:
        run.emit(n=len(sources), v=0.0)


@experiment(name="Table", columns={"n": ""})
def table(run, voltages: File = Param(suffixes=(".csv",), max_kb=1)):
    run.log(f"{voltages.name} {voltages.size} {voltages.sha256[:6]}")
    run.emit(n=len(voltages.text.split()))


def laid(form):
    names = [f"v{pick.index}" for pick in form.sources]
    return Layout(
        {**{n: "V" for n in names}, "i": "A"},
        plots=[Plot(names[0], "i", log_y=True), (names[-1], "i")],
    )


@experiment(name="Laid", layout=laid)
def laid_run(run, sources: list[kinds.SourceMeter] = Roles(min=1, max=3)):
    for source in sources:
        source.set_voltage(0.5)
    volts = {f"v{i}": 0.5 for i in range(len(sources))}
    run.emit(i=1e-6, **volts)
    run.emit(i=2e-6, **volts)


def refusing(form):
    return Layout({"x": "V"}, plots=[("x", "y")])


@experiment(name="Refused", layout=refusing)
def refused_run(run, out: kinds.SourceMeter):
    out.set_voltage(1.0)


def hidden_check(form):
    return {form.sources[0].field("value"): "hidden bad"}


@experiment(name="Hidden", columns={"n": ""}, check=hidden_check)
def hidden_run(
    run, sources: list[kinds.SourceMeter] = Roles(min=1, max=2, each=Source)
):
    run.emit(n=len(sources))


LAYOUT_CALLS = []


def counted(form):
    LAYOUT_CALLS.append(1)
    return Layout({"n": ""})


@experiment(name="Counted", layout=counted)
def counted_run(run):
    run.log(f"layout calls {len(LAYOUT_CALLS)}")
    run.emit(n=1)


@experiment(name="Late", columns={"n": ""})
def late(run, out: kinds.SourceMeter | None = None):
    run.emit(n=1)
"""


class Spy:
    """The worker's output, noting any line that is not a protocol frame."""

    def __init__(self, stream):
        self._stream = stream
        self.bad = []

    def readline(self):
        line = self._stream.readline()
        if line.strip():
            try:
                decode(line)
            except ValueError:
                self.bad.append(line)
        return line


class Core:
    """The app core, as a test needs it: one worker process and a Channel to it."""

    def __init__(self, folder, entry):
        self.proc = subprocess.Popen(
            [sys.executable, "-m", "nanoapp_sdk", "worker", entry],
            cwd=folder,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )
        self.notices = []
        self.cond = threading.Condition()
        self.on_call = None
        self.spy = Spy(self.proc.stdout)
        self.channel = Channel(
            self.spy, self.proc.stdin, on_request=self._request, on_notice=self._notice
        )
        self.channel.start()

    def _notice(self, method, params):
        with self.cond:
            self.notices.append((method, params))
            self.cond.notify_all()

    def _request(self, method, params):
        if method == "kind.call" and self.on_call is not None:
            return self.on_call(params)
        raise LookupError(method)

    def request(self, name, /, **params):
        return self.channel.request(name, timeout=WAIT, **params)

    def wait_notice(self, method, since=0, timeout=WAIT):
        end = time.monotonic() + timeout
        with self.cond:
            seen = since
            while True:
                while seen < len(self.notices):
                    name, params = self.notices[seen]
                    seen += 1
                    if name == method:
                        return params
                left = end - time.monotonic()
                if left <= 0:
                    raise AssertionError(f"no {method} notice within {timeout} s")
                self.cond.wait(left)

    def count(self, method):
        with self.cond:
            return sum(1 for name, _ in self.notices if name == method)

    def hello(self):
        return self.wait_notice("hello")

    def kill(self):
        self.proc.kill()
        self.proc.wait()


@pytest.fixture
def start(tmp_path):
    (tmp_path / "wf_plugin.py").write_text(PLUGIN, encoding="utf-8")
    cores = []

    def make(entry):
        core = Core(tmp_path, f"wf_plugin:{entry}")
        cores.append(core)
        core.hello()
        return core

    yield make
    for core in cores:
        core.kill()
    assert all(core.spy.bad == [] for core in cores)


def pick(channel, **settings):
    return {"channel": channel, "kind": "SourceMeter", "settings": settings}


class Answers:
    def __init__(self, value=0.25):
        self.calls, self.value = [], value

    def __call__(self, params):
        self.calls.append(params)
        return {"value": self.value}


def points_of(core):
    batches = [p["points"] for m, p in core.notices if m == "run.points"]
    return [point for batch in batches for point in batch]


def logs_of(core):
    return [p["text"] for m, p in core.notices if m == "run.log"]


def test_start_runs_list_optional_and_single_roles_with_their_settings(start):
    core = start("many")
    core.on_call = Answers()
    roles = {
        "sources": [pick("A:1", use="inner"), pick("A:2", value=0.5)],
        "probe": pick("B:1"),
        "gate": pick("C:1"),
    }
    assert core.request("start", run=1, params={}, roles=roles) == {"started": True}
    state = core.wait_notice("run.state")
    assert state["state"] == "done", state
    assert logs_of(core) == [
        "probe False",
        "gate C:1 fixed",
        "A:1 inner {'use': 'inner'}",
        "A:2 fixed {'use': 'fixed', 'value': 0.5}",
    ]
    calls = core.on_call.calls
    assert [(c["name"], c["method"]) for c in calls] == [
        ("sources[0]", "set_voltage"),
        ("sources[1]", "set_voltage"),
        ("probe", "measure_voltage"),
    ]
    assert [p["n"] for p in points_of(core)] == [2]


def test_an_optional_role_left_out_is_none_and_a_binding_name_may_be_given(start):
    core = start("many")
    core.on_call = Answers()
    roles = {
        "sources": [dict(pick("A:1"), binding="first")],
        "probe": None,
        "gate": pick("C:1"),
    }
    core.request("start", run=1, params={}, roles=roles)
    assert core.wait_notice("run.state")["state"] == "done"
    assert logs_of(core)[0] == "probe True"
    assert [c["name"] for c in core.on_call.calls] == ["first"]


def test_a_start_without_roles_is_refused(start):
    core = start("late")
    core.on_call = Answers()
    with pytest.raises(RemoteError) as caught:
        core.request("start", run=1, params={})
    assert caught.value.type == "ParameterError" and "roles" in caught.value.message
    assert core.on_call.calls == [] and core.count("run.state") == 0


def test_bad_roles_are_refused_before_anything_happens(start):
    core = start("many")
    core.on_call = Answers()
    base = {"sources": [pick("A:1")], "probe": None, "gate": pick("C:1")}
    bad = [
        ({**base, "sources": []}, "sources"),
        ({**base, "sources": [pick("A:1", use="outer")]}, "sources[0]"),
        ({**base, "gate": None}, "gate"),
        ({**base, "extra": None}, "extra"),
    ]
    for roles, word in bad:
        with pytest.raises(RemoteError) as caught:
            core.request("start", run=1, params={}, roles=roles)
        assert caught.value.type == "ParameterError" and word in caught.value.message
    assert core.on_call.calls == [] and core.count("run.state") == 0
    assert core.request("start", run=2, params={}, roles=base) == {"started": True}


def wire(name, data):
    return {
        "name": name,
        "data": base64.b64encode(data).decode(),
        "sha256": hashlib.sha256(data).hexdigest(),
    }


def test_a_file_value_arrives_as_a_file(start):
    core = start("table")
    data = b"1 2 3\n"
    core.request("start", run=1, params={"voltages": wire("v.csv", data)}, roles={})
    assert core.wait_notice("run.state")["state"] == "done"
    assert logs_of(core) == [f"v.csv 6 {hashlib.sha256(data).hexdigest()[:6]}"]
    assert [p["n"] for p in points_of(core)] == [3]


def test_a_bad_file_is_refused_before_the_run_starts(start):
    core = start("table")
    for value, word in (
        (wire("v.txt", b"1"), "voltages"),
        (wire("v.csv", b"x" * 2048), "voltages"),
        ({**wire("v.csv", b"1"), "sha256": "0" * 64}, "sha256"),
    ):
        with pytest.raises(RemoteError) as caught:
            core.request("start", run=1, params={"voltages": value}, roles={})
        assert caught.value.type == "ParameterError" and word in caught.value.message
    assert core.count("run.state") == 0


def test_the_layout_is_sent_before_the_first_point(start):
    core = start("laid_run")
    core.on_call = Answers()
    roles = {"sources": [pick("A:1"), pick("A:2")]}
    core.request("start", run=1, params={}, roles=roles)
    assert core.wait_notice("run.state")["state"] == "done"
    names = [m for m, _ in core.notices]
    assert names.index("run.layout") < names.index("run.points")
    assert core.count("run.layout") == 1
    layout = core.wait_notice("run.layout")
    assert layout == {
        "run": 1,
        "columns": [
            {"name": "v0", "unit": "V", "label": "V0"},
            {"name": "v1", "unit": "V", "label": "V1"},
            {"name": "i", "unit": "A", "label": "I"},
        ],
        "plots": [{"x": "v0", "y": "i", "log_y": True}, ["v1", "i"]],
    }
    assert len(points_of(core)) == 2


def test_an_experiment_with_fixed_columns_sends_no_layout(start):
    core = start("late")
    core.request("start", run=1, params={}, roles={})
    assert core.wait_notice("run.state")["state"] == "done"
    assert core.count("run.layout") == 0


def test_a_layout_the_rules_refuse_refuses_the_start_before_any_call(start):
    # was: the run started and failed; now start runs the layout first (M6.4 review B)
    core = start("refused_run")
    core.on_call = Answers()
    with pytest.raises(RemoteError) as caught:
        core.request("start", run=1, params={}, roles={"out": pick("A:1")})
    assert caught.value.type == "LayoutError" and "'y'" in caught.value.message
    assert core.on_call.calls == []
    assert core.count("run.layout") == 0 and core.count("run.state") == 0


def test_the_kind_names_a_driver_may_be_asked_for_skip_kinds_built_from_data():
    built = kinds.from_data({"name": "OnlyFromData", "methods": ["go"]})
    assert built.__name__ == "OnlyFromData"
    assert "OnlyFromData" not in driver_dispatch._kind_names()
    assert "SourceMeter" in driver_dispatch._kind_names()


# --- fix 10d: a hidden field's problem is dropped; the layout runs once per run ------------


def test_a_problem_on_a_field_the_form_hides_does_not_refuse_the_start(start):
    core = start("hidden_run")
    core.on_call = Answers()
    roles = {"sources": [pick("A:1", use="inner")]}  # value shows only when fixed
    core.request("start", run=1, params={}, roles=roles)
    assert core.wait_notice("run.state")["state"] == "done"


def test_a_problem_on_a_field_the_form_shows_still_refuses_the_start(start):
    core = start("hidden_run")  # one worker serves one run
    core.on_call = Answers()
    shown = {"sources": [pick("A:1", use="fixed")]}
    with pytest.raises(RemoteError) as caught:
        core.request("start", run=1, params={}, roles=shown)
    assert [p["field"] for p in caught.value.data["problems"]] == ["sources[0].value"]


def test_the_layout_is_called_once_per_start(start):
    core = start("counted_run")
    core.request("start", run=1, params={}, roles={})
    assert core.wait_notice("run.state")["state"] == "done"
    assert logs_of(core) == ["layout calls 1"]
    assert core.count("run.layout") == 1
