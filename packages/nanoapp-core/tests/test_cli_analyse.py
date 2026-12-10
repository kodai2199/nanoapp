"""``python -m nanoapp_core analyse``: an analysis on stored runs, started from the command line."""

import importlib.util
import os
import signal
import subprocess
import sys
import time
import uuid
from pathlib import Path

import pytest
from nanoapp_core.record import Inputs, read_record
from nanoapp_core.runstate import (
    RunResult,  # noqa: F401  (the CLI's own exit codes are asserted)
)


def load(name, filename):
    spec = importlib.util.spec_from_file_location(
        name, Path(__file__).with_name(filename)
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


support = load("analyses_support_cli", "analyses_support.py")
live = load("live_support_cli_analyse", "live_support.py")
make_run, sweep = support.make_run, support.sweep
FET = {"vg": "V", "ids": "A", "elapsed": "s"}
WAIT = 120.0
MEAN = "means:means:mean"


@pytest.fixture
def token():
    """Marks the processes of one test so none is left behind."""
    value = f"NANOAPP_CLI_TEST_{uuid.uuid4().hex}"
    yield value
    deadline = time.monotonic() + 10
    left = live.processes_with(value)
    while left and time.monotonic() < deadline:
        time.sleep(0.1)
        left = live.processes_with(value)
    assert not left, f"processes left running: {left}"


@pytest.fixture
def env(token):
    return {**os.environ, "UV_OFFLINE": "1", token: "1"}


def _sigint_default():
    signal.signal(signal.SIGINT, signal.SIG_DFL)


def spawn(env, *args):
    extra = {"preexec_fn": _sigint_default} if os.name == "posix" else {}
    return subprocess.Popen(
        [sys.executable, "-m", "nanoapp_core", *map(str, args)],
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        encoding="utf-8",
        **extra,
    )


def cli(env, *args):
    proc = spawn(env, *args)
    try:
        out, err = proc.communicate(timeout=WAIT)
    except subprocess.TimeoutExpired:
        proc.kill()
        out, err = proc.communicate()
        pytest.fail(f"the command did not end in time\n{out}\n{err}")
    return proc.returncode, out, err


def analyse(env, *args):
    return cli(env, "analyse", "--plugins", support.TEST_PLUGINS, *args)


@pytest.fixture
def project(tmp_path):
    return tmp_path / "data" / "giulio" / "Graphene"


@pytest.fixture
def runs(project):
    a = make_run(project, "run-a", sweep(4, scale=2.0), FET, run="a", name="Sweep A")
    b = make_run(project, "run-b", sweep(4, scale=4.0), FET, run="b", name="Sweep B")
    return a, b


def result_folder(out):
    (line,) = [x for x in out.splitlines() if x.startswith("run folder: ")]
    return Path(line.removeprefix("run folder: "))


def test_analyse_runs_the_analysis_prints_its_rows_and_the_result_folder(
    env, runs, project
):
    code, out, err = analyse(env, MEAN, *runs)
    assert code == 0, err
    assert "done: 2 points" in err
    assert "Sweep A" in out and "Sweep B" in out and "mean (A)" in out
    folder = result_folder(out)
    assert folder.parent == project and folder not in runs
    record = read_record(folder)
    assert record.kind == "analysis" and record.raw["state"] == "done"
    assert isinstance(record.source, Inputs)
    assert [i.run for i in record.source.items] == ["a", "b"]
    assert record.raw["name"] == "Mean current · 2 runs"


def test_the_output_is_utf_8_whatever_the_console_encoding(env, runs):
    """A pipe on Windows takes the ANSI code page (cp1252), where the reader
    of the output decodes UTF-8 and loses all of it: the CLI says UTF-8."""
    code, out, err = analyse({**env, "PYTHONIOENCODING": "cp1252"}, MEAN, *runs)
    assert code == 0, err
    assert out is not None and "Sweep A" in out
    assert read_record(result_folder(out)).raw["name"] == "Mean current · 2 runs"


def test_set_map_and_name_reach_the_analysis(env, runs):
    code, out, err = analyse(
        env,
        MEAN,
        *runs[:1],
        "--set",
        "scale=10",
        "--map",
        "ids=ids",
        "--name",
        "Mine",
    )
    assert code == 0, err
    record = read_record(result_folder(out))
    assert record.raw["name"] == "Mine"
    assert {p["name"]: p["value"] for p in record.raw["parameters"]}["scale"] == 10.0
    assert record.source.items[0].columns == {"vg": "vg", "ids": "ids"}
    assert "Sweep A" in out and "Sweep B" not in out


def test_show_lists_the_runs_an_analysis_read(env, runs):
    _, out, _ = analyse(env, MEAN, *runs)
    code, shown, err = cli(env, "show", result_folder(out))
    assert code == 0, err
    assert (
        "inputs" in shown and "Sweep A (run-a)" in shown and "Sweep B (run-b)" in shown
    )


def test_an_unknown_analysis_is_one_plain_error(env, runs):
    code, out, err = analyse(env, "nope", *runs)
    assert code == 1 and out == ""
    assert err.startswith("error: ") and "no plugin named nope" in err
    assert "Traceback" not in err


def test_an_analysis_that_does_not_fit_the_runs_says_why(env, project):
    odd = make_run(project, "run-x", [{"x": 1.0}], {"x": "ohm"}, run="x")
    code, _, err = analyse(env, MEAN, odd)
    assert code == 1
    assert "Mean current needs a column 'vg' in V in every run" in err


def test_a_folder_that_is_not_a_run_is_refused(env, tmp_path):
    code, _, err = analyse(env, MEAN, tmp_path)
    assert code == 1 and "is not a run" in err and "Traceback" not in err


def test_a_bad_map_or_form_value_is_one_plain_error(env, runs):
    code, _, err = analyse(env, MEAN, *runs, "--map", "ids")
    assert code == 1 and "--map needs input=column" in err
    code, _, err = analyse(env, MEAN, *runs, "--map", "zz=vg")
    assert code == 1 and "no input column 'zz'" in err
    code, _, err = analyse(env, MEAN, *runs, "--set", "scale=-1")
    assert code == 1 and "scale" in err


def test_a_failing_analysis_exits_1_and_says_what_broke(env, runs):
    code, out, err = analyse(env, "means:means:breaks", *runs)
    assert code == 1
    assert "failed: RuntimeError: the analysis broke" in err
    assert read_record(result_folder(out)).raw["state"] == "failed"


@pytest.mark.skipif(os.name != "posix", reason="sends SIGINT")
def test_ctrl_c_stops_a_slow_analysis(env, runs):
    proc = spawn(
        env, "analyse", "--plugins", support.TEST_PLUGINS, "means:means:slow", *runs
    )
    try:
        assert proc.stdout.readline()  # the header: the first point came
        proc.send_signal(signal.SIGINT)
        out, err = proc.communicate(timeout=WAIT)
    finally:
        proc.kill()
        proc.communicate()
    assert proc.returncode == 130, err
    assert "stopped:" in err
    assert read_record(result_folder(out)).raw["state"] == "aborted"
