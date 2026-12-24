"""``python -m nanoapp_core analyse``: an analysis on stored runs, started from the command line."""

import os
import shutil
import signal
import subprocess
import sys
from pathlib import Path

import pytest

from nanoapp_core.record import Inputs, read_record
from nanoapp_core.runstate import RunResult  # noqa: F401  (the CLI's own exit codes are asserted)

from core_support import analyses as support
from core_support.analyses import make_run, sweep
from core_support.cli_rig import write_instruments


FET = {"vg": "V", "ids": "A", "elapsed": "s"}
WAIT = 120.0
MEAN = "means:means:mean"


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


def test_a_refused_analysis_is_one_plain_error(env, runs, project, tmp_path):
    odd = make_run(project, "run-x", [{"x": 1.0}], {"x": "ohm"}, run="x")
    for ref, folders, extra, said in [
        ("nope", runs, (), "no plugin named “nope”"),
        (MEAN, [odd], (), "No run has a column “vg” in V"),
        (MEAN, [tmp_path], (), "is not a run"),
        (MEAN, runs, ("--map", "ids"), "--map needs input=column"),
        (MEAN, runs, ("--map", "zz=vg"), "no input “zz”"),
        (MEAN, runs, ("--set", "scale=-1"), "scale"),
    ]:
        code, out, err = analyse(env, ref, *folders, *extra)
        assert code == 1 and out == "" and err.startswith("error: ") and said in err
        assert "Traceback" not in err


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
    assert read_record(result_folder(out)).raw["state"] == "stopped"


@pytest.mark.parametrize("command", ["run", "instruments", "analyse"])
def test_a_syntax_error_in_a_plugin_is_one_line_with_no_traceback(
    env, tmp_path, runs, command
):
    plugin, source = {
        "run": ("scenarios", "scenarios.py"),
        "instruments": ("file-source-meter", "file_source_meter.py"),
        "analyse": ("means", "means.py"),
    }[command]
    broken = tmp_path / "plugins"
    for name in ("scenarios", "file-source-meter", "means"):
        shutil.copytree(support.TEST_PLUGINS / name, broken / name)
    code = (broken / plugin / source).read_text(encoding="utf-8")
    (broken / plugin / source).write_text(code + "def oops(:\n", encoding="utf-8")
    line = code.count("\n") + 1
    path = write_instruments(tmp_path)
    args = {
        "run": ("run", "scenarios:scenarios:sweep", "--instruments", path),
        "instruments": ("instruments", path),
        "analyse": ("analyse", MEAN, *runs),
    }[command]
    status, out, err = cli(env, *args, "--plugins", broken)
    said = out + err
    assert f"{source}:{line}: SyntaxError: " in said, said
    assert "Traceback" not in said and 'File "' not in said


def test_a_stale_manifest_names_the_plugin_and_the_command_to_type(env, tmp_path):
    broken = tmp_path / "plugins"
    for name in ("scenarios", "file-source-meter"):
        shutil.copytree(support.TEST_PLUGINS / name, broken / name)
    source = broken / "scenarios" / "scenarios.py"
    code = source.read_text(encoding="utf-8")
    source.write_text(code.replace('name="Sweep"', 'name="Renamed"'), encoding="utf-8")
    path = write_instruments(tmp_path)
    args = ("run", "scenarios:scenarios:sweep", "--instruments", path)
    status, out, err = cli(env, *args, "--plugins", broken)
    assert status == 1
    assert (
        "The manifest of “scenarios” no longer matches its code (differs in: name). "
        "Run “uv run python -m nanoapp_sdk sync” in " in err
    ), err
