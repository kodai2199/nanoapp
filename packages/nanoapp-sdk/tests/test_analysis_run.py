"""M8 1b: running an analysis: input run objects, ``testing.start``, the analysis worker, the CLI.

The worker tests start a real worker on a temp plugin and play the app core over pipes; every
wait is on an event (5 s at most).
"""

import json
import subprocess
import sys
import threading
import time

import pytest

from nanoapp_sdk import (
    Param,
    ParameterError,
    Runs,
    analysis,
    experiment,
    kinds,
    testing,
)
from nanoapp_sdk.transport import protocol as _protocol
from nanoapp_sdk.transport.protocol import Channel, RemoteError
from nanoapp_sdk.declare.analysis import InputRun, Segment
from nanoapp_sdk.tooling.cli import main

WAIT = 5


def run_of(vg, **more):
    columns = {"vg": [float(v) for v in vg], **more.pop("columns", {})}
    return InputRun(
        more.get("id", "r1"),
        more.get("name", "Sweep"),
        more.get("sample"),
        more.get("parameters", {}),
        {"vg": "V"},
        columns,
    )


def shape(run, column="vg"):
    return [(s.direction, s.cycle, s.start, s.stop) for s in run.segments(column)]


# --- value() ------------------------------------------------------------------


def test_value_of_a_constant_column():
    r = run_of([0, 1, 2], columns={"vds": [0.1, 0.1, 0.1 * (1 + 1e-12)]})
    assert r.value("vds") == 0.1


def test_value_of_a_column_that_changes_falls_back_to_the_parameter_or_none():
    r = run_of([0, 1, 2], parameters={"vg": 7.0, "temp": 300.0})
    assert r.value("vg") == 7.0  # the column varies: the parameter answers
    assert r.value("temp") == 300.0
    assert r.value("nothing") is None
    assert run_of([0, 1, 2]).value("vg") is None


def test_value_of_a_constant_zero_column_is_zero():
    assert run_of([0, 1], columns={"vds": [0.0, 0.0]}).value("vds") == 0.0


def test_the_column_wins_over_a_parameter_when_constant():
    r = run_of([0, 1], columns={"vds": [0.5, 0.5]}, parameters={"vds": 9.0})
    assert r.value("vds") == 0.5


def test_has_and_a_missing_column_is_a_readable_error():
    r = run_of([0, 1])
    assert r.has("vg") and not r.has("vds")
    with pytest.raises(KeyError, match="no column 'vds'"):
        r["vds"]


def test_the_description_of_a_run():
    r = run_of([0], id="abc", name="Dev 1", sample="S1", parameters={"a": 1})
    assert (r.id, r.name, r.sample, r.parameters, r.units) == (
        "abc",
        "Dev 1",
        "S1",
        {"a": 1},
        {"vg": "V"},
    )


# --- segments() ---------------------------------------------------------------


def test_segments_of_an_up_sweep_is_one_forward_segment():
    r = run_of([0, 1, 2, 3])
    assert shape(r) == [("forward", 1, 0, 4)]
    (seg,) = r.segments("vg")
    assert isinstance(seg, Segment) and seg["vg"] == [0, 1, 2, 3]


def test_segments_up_and_down():
    r = run_of([0, 1, 2, 1, 0])
    assert shape(r) == [("forward", 1, 0, 3), ("backward", 1, 3, 5)]
    assert [s["vg"] for s in r.segments("vg")] == [[0, 1, 2], [1, 0]]


def test_segments_up_down_up_down_have_cycles_1_1_2_2():
    r = run_of([0, 1, 2, 1, 0, 1, 2, 1, 0])
    assert [(s.direction, s.cycle) for s in r.segments("vg")] == [
        ("forward", 1),
        ("backward", 1),
        ("forward", 2),
        ("backward", 2),
    ]


def test_repeated_points_at_the_turn_make_no_segment():
    r = run_of([0, 1, 2, 2, 2, 1, 0])
    assert [(s.direction, s.cycle) for s in r.segments("vg")] == [
        ("forward", 1),
        ("backward", 1),
    ]
    assert sum(len(s["vg"]) for s in r.segments("vg")) == 7  # nothing lost or doubled


def test_a_falling_first_sweep_is_backward_cycle_1():
    r = run_of([2, 1, 0, 1, 2])
    assert [(s.direction, s.cycle) for s in r.segments("vg")] == [
        ("backward", 1),
        ("forward", 1),
    ]


def test_steps_below_a_billionth_of_the_range_are_no_steps():
    r = run_of([0, 1, 1 - 1e-12, 2, 1])  # a wobble of 1e-12 on a range of 2
    assert [s.direction for s in r.segments("vg")] == ["forward", "backward"]


def test_segments_slice_every_column_and_a_flat_run_is_one_segment():
    r = run_of([0, 1, 0], columns={"ids": [5.0, 6.0, 7.0]})
    up, down = r.segments("vg")
    assert (up["ids"], down["ids"]) == ([5.0, 6.0], [7.0])
    assert shape(run_of([1, 1, 1])) == [("forward", 1, 0, 3)]
    assert run_of([]).segments("vg") == []


# --- testing.start --------------------------------------------------------------


@analysis(name="Peak", columns={"run": "", "dir": "", "peak": "A", "vds": "V"})
def peak(run, runs=Runs(vg="V", ids="A", vds=("V", None), min=1), top: int = Param(1)):
    for r in runs:
        for seg in r.segments("vg"):
            run.emit(
                run=r.name,
                dir=seg.direction,
                peak=max(seg["ids"]) * top,
                vds=r.value("vds") if r.value("vds") is not None else -1.0,
            )


@analysis(name="Sets", columns={"run": "", "length": "m"})
def sets_analysis(
    run,
    runs=Runs(vg="V", ids="A", min=2),
    length: float = Param(1.0, unit="m", remember="sample"),
):
    run.log(f"call with {len(runs)} runs")
    for r in runs:
        run.emit(run=r.name, length=length)


def test_testing_run_takes_dict_runs():
    result = testing.start(
        peak,
        runs=[
            {
                "name": "A",
                "columns": {"vg": [0, 1, 0], "ids": [1e-6, 3e-6, 2e-6]},
                "parameters": {"vds": 0.2},
            },
            {"columns": {"vg": [0, 1], "ids": [4e-6, 5e-6], "vds": [0.1, 0.1]}},
        ],
        params={"top": 2},
    ).wait()
    assert result.state == "done", result.error
    assert result.points == [
        {"run": "A", "dir": "forward", "peak": 6e-6, "vds": 0.2},
        {"run": "A", "dir": "backward", "peak": 4e-6, "vds": 0.2},
        {"run": "run 2", "dir": "forward", "peak": 1e-5, "vds": 0.1},
    ]


def test_testing_run_refuses_runs_that_miss_a_column_or_break_the_bounds():
    with pytest.raises(ParameterError, match="no column for 'ids'"):
        testing.start(peak, runs=[{"columns": {"vg": [0, 1]}}]).wait()
    with pytest.raises(ParameterError, match="at least 1"):
        testing.start(peak, runs=[]).wait()
    with pytest.raises(ParameterError, match="differ in length"):
        testing.start(peak, runs=[{"columns": {"vg": [0, 1], "ids": [1.0]}}]).wait()


def test_an_experiment_and_an_analysis_are_not_mixed_up():
    with pytest.raises(ParameterError, match="runs=\\["):
        testing.start(peak).wait()
    with pytest.raises(TypeError, match="runs= is for an @analysis"):
        testing.start(sweep_there_and_back, runs=[{"columns": {}}]).wait()


@experiment(name="There and back", columns={"vg": "V", "ids": "A"})
def sweep_there_and_back(run, gate: kinds.SourceMeter, drain: kinds.SourceMeter):
    drain.set_voltage(0.1)
    for start, stop in ((-20, 20), (20, -20)):
        for vg in run.sweep(start, stop, 5):
            gate.set_voltage(vg)
            run.emit(vg=vg, ids=drain.measure_current())


def test_testing_run_chains_from_an_experiment_run():
    measured = testing.start(sweep_there_and_back).wait()
    assert measured.state == "done"
    result = testing.start(peak, runs=[measured]).wait()
    assert result.state == "done", result.error
    assert [p["dir"] for p in result.points] == ["forward", "backward"]


def test_an_error_in_the_analysis_fails_the_run_with_its_own_line():
    @analysis(name="Bad", columns={"x": "V"})
    def bad(run, runs=Runs(vg="V")):
        raise RuntimeError("no good")

    result = testing.start(bad, runs=[{"columns": {"vg": [0.0]}}]).wait()
    assert result.state == "failed" and result.error.type == "RuntimeError"
    assert result.error.file.endswith("test_analysis_run.py")


# --- the worker ---------------------------------------------------------------

PLUGIN = """
from nanoapp_sdk import Param, Runs, analysis, experiment


@analysis(name="Rows", columns={"run": "", "n": "", "total": "V", "cycles": ""})
def rows(
    run,
    runs=Runs(vg="V", ids="A", vds=("V", None), min=1, max=3),
    scale: float = Param(1.0, min=0.0),
    boom: bool = Param(False),
):
    for r in runs:
        if boom:
            raise RuntimeError("boom in the analysis")
        segments = r.segments("vg")
        run.log(f"{r.name}: {len(segments)} segments")
        run.progress(1, len(runs))
        run.emit(
            run=r.name,
            n=len(r["vg"]),
            total=sum(r["vg"]) * scale,
            cycles=segments[-1].cycle,
        )


@analysis(name="Sets", columns={"run": "", "length": "m"})
def sets(
    run,
    runs=Runs(vg="V", ids="A", min=2, max=3),
    length: float = Param(1.0, unit="m", remember="sample"),
):
    run.log(f"call with {len(runs)} runs")
    for r in runs:
        run.emit(run=r.name, length=length)


@experiment(name="Plain", columns={"x": "V"})
def plain(run, top: float = Param(1.0)):
    run.emit(x=top)
"""


class Core:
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
        self.channel = Channel(
            self.proc.stdout,
            self.proc.stdin,
            on_request=self._request,
            on_notice=self._notice,
        )
        self.channel.start()

    def _notice(self, method, params):
        with self.cond:
            self.notices.append((method, params))
            self.cond.notify_all()

    def _request(self, method, params):
        raise LookupError(method)

    def request(self, name, /, **params):
        return self.channel.request(name, timeout=WAIT, **params)

    def wait_notice(self, method, timeout=WAIT, **match):
        end = time.monotonic() + timeout
        with self.cond:
            seen = 0
            while True:
                while seen < len(self.notices):
                    name, params = self.notices[seen]
                    seen += 1
                    if name == method and all(
                        params.get(k) == v for k, v in match.items()
                    ):
                        return params
                left = end - time.monotonic()
                if left <= 0:
                    raise AssertionError(f"no {method} notice within {timeout} s")
                self.cond.wait(left)

    def points(self, run):
        found = []
        with self.cond:
            for name, params in self.notices:
                if name == "run.points" and params["run"] == run:
                    found.extend(params["points"])
        return found

    def kill(self):
        self.proc.kill()
        self.proc.wait()


@pytest.fixture
def start(tmp_path):
    (tmp_path / "an_plugin.py").write_text(PLUGIN, encoding="utf-8")
    cores = []

    def make(entry="an_plugin:rows"):
        core = Core(tmp_path, entry)
        cores.append(core)
        core.wait_notice("hello")
        return core

    yield make
    for core in cores:
        core.kill()


def item(name, vg, ids=None, **more):
    ids = ids if ids is not None else [1e-6] * len(vg)
    return {
        "id": more.pop("id", name),
        "name": name,
        "sample": more.pop("sample", None),
        "fields": more.pop("fields", {}),
        "parameters": more.pop("parameters", {}),
        "units": {"vg": "V", "ids": "A"},
        "columns": {"vg": vg, "ids": ids, **more.pop("columns", {})},
    }


def test_the_protocol_documents_inputs():
    assert "inputs" in _protocol.__doc__ and "analysis" in _protocol.__doc__


def test_hello_says_kind_analysis_and_the_protocol(start):
    core = start()
    hello = core.wait_notice("hello")
    assert hello["kind"] == "analysis" and hello["protocol"] == _protocol.PROTOCOL


def test_an_experiment_worker_says_experiment(start):
    core = start("an_plugin:plain")
    assert core.wait_notice("hello")["kind"] == "experiment"
    assert core.request("start", run="r1", params={"top": 2.0}, roles={}) == {
        "started": True
    }
    assert core.wait_notice("run.state", run="r1")["state"] == "done"


def test_start_with_inputs_emits_the_points(start):
    core = start()
    reply = core.request(
        "start",
        run="r1",
        params={"scale": 2.0},
        inputs=[item("A", [0.0, 1.0, 2.0, 1.0]), item("B", [1.0, 1.0])],
    )
    assert reply == {"started": True}
    state = core.wait_notice("run.state", run="r1")
    assert state["state"] == "done" and state["error"] is None
    assert core.points("r1") == [
        {
            "run": "A",
            "n": 4,
            "total": 8.0,
            "cycles": 1,
            "elapsed": pytest.approx(0, abs=5),
        },
        {
            "run": "B",
            "n": 2,
            "total": 4.0,
            "cycles": 1,
            "elapsed": pytest.approx(0, abs=5),
        },
    ]
    assert core.wait_notice("run.log", text="A: 2 segments")
    assert core.wait_notice("run.progress", done=1, total=2)


def test_a_missing_needed_column_is_refused(start):
    core = start()
    bad = item("A", [0.0, 1.0])
    del bad["columns"]["ids"]
    with pytest.raises(RemoteError, match="no column for 'ids'") as caught:
        core.request("start", run="r1", inputs=[bad])
    assert caught.value.type == "ParameterError"
    # a refused start leaves the worker free for a good one
    assert core.request("start", run="r2", inputs=[item("A", [0.0])]) == {
        "started": True
    }


def test_the_bounds_of_runs_are_refused(start):
    core = start()
    with pytest.raises(RemoteError, match="at least 1"):
        core.request("start", run="r1", inputs=[])
    with pytest.raises(RemoteError, match="at most 3"):
        core.request("start", run="r1", inputs=[item(str(i), [0.0]) for i in range(4)])
    with pytest.raises(RemoteError, match="needs 'inputs'"):
        core.request("start", run="r1")
    with pytest.raises(RemoteError, match="scale"):
        core.request(
            "start", run="r1", params={"scale": -1.0}, inputs=[item("A", [0.0])]
        )


def test_an_exception_in_the_analysis_is_a_readable_error(start):
    core = start()
    core.request("start", run="r1", params={"boom": True}, inputs=[item("A", [0.0])])
    state = core.wait_notice("run.state", run="r1")
    assert state["state"] == "failed"
    assert state["error"]["type"] == "RuntimeError"
    assert state["error"]["message"] == "boom in the analysis"
    assert (
        state["error"]["file"].endswith("an_plugin.py") and state["error"]["line"] > 0
    )


def test_an_analysis_has_no_confirm_but_answers_form(start):
    core = start()
    with pytest.raises(RemoteError):
        core.request("confirm", params={})
    reply = core.request("form", params={"scale": 2.0})
    assert reply["problems"] == []
    bad = core.request("form", params={"scale": -1.0})
    assert bad["problems"][0]["field"] == "scale"


def test_100_000_points_of_3_columns_reach_the_function_in_under_2_seconds(start):
    count = 100_000
    vg = [i * 1e-3 for i in range(count)]
    big = {
        "id": "big",
        "name": "Big",
        "sample": None,
        "fields": {},
        "parameters": {},
        "units": {"vg": "V", "ids": "A", "vds": "V"},
        "columns": {"vg": vg, "ids": [1e-9 * v for v in vg], "vds": [0.1] * count},
    }
    core = start()
    began = time.monotonic()
    core.request("start", run="r1", inputs=[big])
    core.wait_notice("run.state", run="r1")
    took = time.monotonic() - began
    assert core.points("r1")[0]["n"] == count
    print(f"100k x 3 columns: {took:.2f} s")
    assert took < 2


# --- the CLI ------------------------------------------------------------------


def stored_run(folder, name, rows):
    folder.mkdir()
    (folder / "run.json").write_text(
        json.dumps(
            {
                "run": folder.name,
                "name": name,
                "sample": "S1",
                "parameters": [{"name": "vds", "value": 0.1, "unit": "V"}],
                "columns": [{"name": "VG", "unit": "V"}, {"name": "ids", "unit": "A"}],
            }
        ),
        encoding="utf-8",
    )
    lines = ["VG [V],ids [A]", *(f"{vg},{ids}" for vg, ids in rows)]
    (folder / "points.csv").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return folder


PROJECT = """\
[project]
name = "demo"
version = "0.1.0"
requires-python = ">=3.11"
dependencies = ["nanoapp-sdk"]

[tool.nanoapp]
entries = ["an_plugin:rows", "an_plugin:sets", "an_plugin:plain"]
"""


def cli_plugin(tmp_path):
    folder = tmp_path / "plug"
    folder.mkdir()
    (folder / "an_plugin.py").write_text(PLUGIN, encoding="utf-8")
    (folder / "pyproject.toml").write_text(PROJECT, encoding="utf-8")
    assert main(["sync"], folder=folder) == 0
    return folder


def test_cli_run_reads_run_folders(tmp_path, capsys, monkeypatch):
    folder = cli_plugin(tmp_path)
    monkeypatch.syspath_prepend(str(folder))
    one = stored_run(tmp_path / "r1", "One", [(0, 1e-6), (1, 2e-6), (0, 3e-6)])
    two = stored_run(tmp_path / "r2", "Two", [(0, 1e-6), (1, 2e-6)])
    capsys.readouterr()
    assert main(["run", "rows", "--runs", str(one), str(two)], folder=folder) == 0
    out = capsys.readouterr()
    assert "One" in out.out and "Two" in out.out and "done: 2 points" in out.err


def test_cli_run_says_what_is_missing(tmp_path, capsys, monkeypatch):
    folder = cli_plugin(tmp_path)
    monkeypatch.syspath_prepend(str(folder))
    bare = tmp_path / "bare"
    bare.mkdir()
    (bare / "run.json").write_text("{}", encoding="utf-8")
    capsys.readouterr()
    assert main(["run", "rows", "--runs", str(bare)], folder=folder) == 1
    err = capsys.readouterr().err
    assert "Parquet" in err and "nanoapp_core analyse" in err
    assert main(["run", "rows"], folder=folder) == 1
    assert "--runs" in capsys.readouterr().err
    assert main(["run", "--help"]) == 0
    assert "Parquet" in " ".join(capsys.readouterr().out.split())


# --- gaps: a point with no number reads NaN and is left out of the arithmetic -------------

NAN = float("nan")


def test_value_of_a_constant_column_ignores_a_gap():
    assert run_of([0, 1, 2], columns={"vds": [NAN, 0.1, 0.1]}).value("vds") == 0.1
    r = run_of([0, 1, 2], columns={"vds": [0.1, NAN, 0.1]}, parameters={"vds": 9.0})
    assert r.value("vds") == 0.1
    r = run_of([0, 1, 2], columns={"vds": [NAN, NAN, NAN]}, parameters={"vds": 9.0})
    assert (
        r.value("vds") == 9.0
    )  # nothing finite: the parameter, as for a column that varies


def test_segments_ignore_a_gap_in_the_swept_column():
    # the gap stays in the segment it falls in; it makes no turn of its own
    r = run_of([0, 1, 2, NAN, 3, 2, 1, 0])
    assert shape(r) == [("forward", 1, 0, 5), ("backward", 1, 5, 8)]
    r = run_of([NAN, 0, 1, 2, 1, NAN, 0])
    assert shape(r) == [("forward", 1, 0, 4), ("backward", 1, 4, 7)]
    assert shape(run_of([NAN, NAN])) == [("forward", 1, 0, 2)]


# --- sample fields: one call per set of runs whose fields agree ---------------------


def lengths(core, run):
    return [(p["run"], p["length"]) for p in core.points(run)]


def test_runs_with_other_sample_fields_are_called_in_sets_one_result(start):
    core = start("an_plugin:sets")
    a, b = {"length": 5e-5}, {"length": 1e-4}
    assert core.request(
        "start",
        run="r1",
        inputs=[
            item("A1", [0.0, 1.0], sample="A", fields=a),
            item("B1", [0.0, 1.0], sample="B", fields=b),
            item("A2", [0.0, 1.0], sample="A", fields=a),
            item("B2", [0.0, 1.0], sample="B", fields=b),
        ],
    ) == {"started": True}
    state = core.wait_notice("run.state", run="r1")
    assert state["state"] == "done" and state["error"] is None
    assert lengths(core, "r1") == [
        ("A1", 5e-5),
        ("A2", 5e-5),
        ("B1", 1e-4),
        ("B2", 1e-4),
    ]
    logs = [p["text"] for n, p in core.notices if n == "run.log"]
    assert logs == ["call with 2 runs", "call with 2 runs"]


def test_runs_sharing_their_fields_are_one_call_and_the_form_value_is_the_default(
    start,
):
    core = start("an_plugin:sets")
    core.request(
        "start",
        run="r1",
        params={"length": 3.0},
        inputs=[item("A", [0.0], fields={}), item("B", [0.0], fields={})],
    )
    assert core.wait_notice("run.state", run="r1")["state"] == "done"
    assert lengths(core, "r1") == [("A", 3.0), ("B", 3.0)]
    logs = [p["text"] for n, p in core.notices if n == "run.log"]
    assert logs == ["call with 2 runs"]


def test_a_sample_with_too_few_runs_refuses_the_start_before_any_call(start):
    core = start("an_plugin:sets")
    with pytest.raises(RemoteError) as refused:
        core.request(
            "start",
            run="r1",
            inputs=[
                item("A1", [0.0], sample="A", fields={"length": 5e-5}),
                item("A2", [0.0], sample="A", fields={"length": 5e-5}),
                item("B1", [0.0], sample="B", fields={"length": 1e-4}),
            ],
        )
    assert str(refused.value) == (
        "sample B has 1 run with its own length; "
        "this analysis needs at least 2 runs with the same values"
    )
    assert not [n for n, _ in core.notices if n == "run.points"]


def test_the_upper_bound_counts_per_set(start):
    core = start("an_plugin:sets")
    four = [item(f"A{i}", [0.0], sample="A", fields={"length": 1.0}) for i in range(4)]
    other = [item(f"B{i}", [0.0], sample="B", fields={"length": 2.0}) for i in range(2)]
    with pytest.raises(RemoteError, match="sample A has 4 runs with its own length"):
        core.request("start", run="r1", inputs=four + other)
    assert core.request("start", run="r1", inputs=four[:3] + other) == {"started": True}
    assert core.wait_notice("run.state", run="r1")["state"] == "done"


def test_an_input_without_fields_or_with_an_unknown_one_is_refused(start):
    core = start("an_plugin:sets")
    bare = item("A", [0.0])
    del bare["fields"]
    with pytest.raises(RemoteError, match="'fields'"):
        core.request("start", run="r1", inputs=[bare, bare])
    with pytest.raises(RemoteError, match="unknown parameter 'width'"):
        core.request(
            "start",
            run="r1",
            inputs=[item("A", [0.0], fields={"width": 1.0})] * 2,
        )


def test_a_field_value_that_does_not_fit_refuses_the_start(start):
    core = start("an_plugin:sets")
    with pytest.raises(RemoteError, match="length"):
        core.request(
            "start",
            run="r1",
            inputs=[item(n, [0.0], fields={"length": "wide"}) for n in ("A", "B")],
        )
    assert not [n for n, _ in core.notices if n == "run.points"]


def test_testing_run_splits_by_the_fields_of_each_run():
    result = testing.start(
        sets_analysis,
        runs=[
            {
                "name": "A1",
                "columns": {"vg": [0, 1], "ids": [1.0, 2.0]},
                "fields": {"length": 1.0},
            },
            {
                "name": "B1",
                "columns": {"vg": [0, 1], "ids": [1.0, 2.0]},
                "fields": {"length": 2.0},
            },
            {
                "name": "A2",
                "columns": {"vg": [0, 1], "ids": [1.0, 2.0]},
                "fields": {"length": 1.0},
            },
            {
                "name": "B2",
                "columns": {"vg": [0, 1], "ids": [1.0, 2.0]},
                "fields": {"length": 2.0},
            },
        ],
    ).wait()
    assert result.state == "done", result.error
    assert [(p["run"], p["length"]) for p in result.points] == [
        ("A1", 1.0),
        ("A2", 1.0),
        ("B1", 2.0),
        ("B2", 2.0),
    ]
    assert result.log == ["call with 2 runs", "call with 2 runs"]
    with pytest.raises(ParameterError, match="sample B has 1 run with its own length"):
        testing.start(
            sets_analysis,
            runs=[
                {"columns": {"vg": [0], "ids": [1.0]}, "fields": {"length": 1.0}},
                {"columns": {"vg": [0], "ids": [1.0]}, "fields": {"length": 1.0}},
                {
                    "sample": "B",
                    "columns": {"vg": [0], "ids": [1.0]},
                    "fields": {"length": 2.0},
                },
            ],
        ).wait()


def test_cli_run_takes_the_sample_field_of_each_run(tmp_path, capsys, monkeypatch):
    folder = cli_plugin(tmp_path)
    monkeypatch.syspath_prepend(str(folder))
    runs = [
        stored_run(tmp_path / name, name, [(0, 1e-6), (1, 2e-6)])
        for name in ("r1", "r2", "r3", "r4")
    ]
    given = [str(r) for r in runs]
    fields = []
    for run, value in zip(given, ("1", "1", "2", "2")):
        fields += ["--field", run, f"length={value}"]
    capsys.readouterr()
    assert main(["run", "sets", "--runs", *given, *fields], folder=folder) == 0
    out = capsys.readouterr()
    assert "done: 4 points" in out.err and out.err.count("call with 2 runs") == 2
    assert (
        main(
            ["run", "sets", "--runs", *given, "--field", given[0], "x=1"], folder=folder
        )
        == 1
    )
    assert "not a sample field" in capsys.readouterr().err
