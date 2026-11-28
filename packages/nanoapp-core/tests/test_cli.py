"""``python -m nanoapp_core``: plugins, bench and run, as a user starts them."""

import importlib.util
import json
import os
import signal
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

import pytest

from nanoapp_core import cli
from nanoapp_core.runstate import RunState
from nanoapp_core.session import RunResult

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
PLUGINS = HERE / "plugins"
WAIT = 120.0
LIMITS = {"max_voltage": 10, "max_step": 0.5}
SLOW = {"max_voltage": 30, "max_step": 0.1, "step_delay": 0.02}


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


filemeter = load("filemeter_cli", HERE / "filemeter.py")


def _processes_with(token):
    """The pids whose environment holds ``token``; None where /proc is not there."""
    if not Path("/proc/self/environ").exists():
        return None
    needle = token.encode()
    found = []
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit() or int(entry.name) == os.getpid():
            continue
        try:
            if needle in (entry / "environ").read_bytes():
                found.append(int(entry.name))
        except OSError:
            continue
    return found


@pytest.fixture
def token():
    """Marks every process a test starts; none may be left when the test ends."""
    value = f"NANOAPP_CLI_TEST_{uuid.uuid4().hex}"
    yield value
    deadline = time.monotonic() + 10
    left = _processes_with(value)
    while left and time.monotonic() < deadline:
        time.sleep(0.1)
        left = _processes_with(value)
    assert not left, f"processes left running: {left}"


@pytest.fixture
def env(token):
    return {**os.environ, "UV_OFFLINE": "1", token: "1"}


def spawn(env, *args, cwd=None, **kwargs):
    return subprocess.Popen(
        [sys.executable, "-m", "nanoapp_core", *map(str, args)],
        env=env,
        cwd=cwd,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        encoding="utf-8",
        **kwargs,
    )


def cli_run(env, *args, cwd=None):
    proc = spawn(env, *args, cwd=cwd)
    try:
        out, err = proc.communicate(timeout=WAIT)
    except subprocess.TimeoutExpired:
        proc.kill()
        out, err = proc.communicate()
        pytest.fail(f"the command did not end in time\n{out}\n{err}")
    return proc.returncode, out, err


def toml_text(value):
    return json.dumps(value)  # a JSON string is a TOML basic string


def instrument(tmp_path, name, limits=LIMITS, **keys):
    address = tmp_path / name
    keys = {"check_every": 0, "connect_timeout": 5, **keys}
    lines = [
        f"[instruments.{name}]",
        'driver = "file-source-meter"',
        f"address = {toml_text(str(address))}",
        *(f"{key} = {value}" for key, value in keys.items()),
        f"[instruments.{name}.limits]",
        *(f"{key} = {value}" for key, value in limits.items()),
    ]
    return "\n".join(lines) + "\n"


def write_bench(tmp_path, limits=LIMITS, extra=""):
    roles = '[roles]\ngate = "m:a"\ndrain = "m:b"\n'
    path = tmp_path / "bench.toml"
    path.write_text(instrument(tmp_path, "m", limits) + extra + roles, encoding="utf-8")
    return path


def rows(out):
    """The lines of a table on stdout: the header, then one per point."""
    lines = out.splitlines()
    return lines[0], lines[1:]


# plugins


def test_plugins_lists_every_plugin_and_its_entries(env):
    code, out, err = cli_run(env, "plugins", "--plugins", PLUGINS)
    assert code == 0, err
    lines = out.splitlines()
    by_name = {line.split()[0]: line for line in lines if not line.startswith(" ")}
    assert set(by_name) == {"file-source-meter", "scenarios"}
    assert "driver: File source meter" in by_name["file-source-meter"]
    assert "0.1.0" in by_name["scenarios"]
    for title in ("Sweep", "Divides", "Asks"):
        assert sum(f"experiment: {title}" in line for line in lines) == 1


def test_plugins_shows_what_to_give_run(env):
    code, out, err = cli_run(env, "plugins", "--plugins", PLUGINS)
    assert code == 0, err
    lines = out.splitlines()
    # one entry of its kind: the plain name; several: plugin:module:object
    (single,) = [line for line in lines if line.startswith("file-source-meter")]
    assert single.endswith("(file-source-meter)")
    (sweep,) = [line for line in lines if "experiment: Sweep" in line]
    assert sweep.split()[:5] == [
        "scenarios",
        "0.1.0",
        "experiment:",
        "Sweep",
        "(scenarios:scenarios:sweep)",
    ]
    (asks,) = [line for line in lines if "experiment: Asks" in line]
    assert asks.startswith(" ")  # under the plugin
    assert asks.endswith("(scenarios:scenarios:asks)")


def test_plugins_shows_the_plain_name_of_an_experiment_plugin_with_one_entry(env):
    code, out, err = cli_run(env, "plugins", cwd=REPO)
    assert code == 0, err
    (line,) = [line for line in out.splitlines() if "Transfer curve" in line]
    assert line.endswith("(transfer-curve)")


def test_plugins_shows_the_problem_of_a_broken_plugin_and_lists_the_others(
    env, tmp_path
):
    broken = tmp_path / "more" / "badplugin"
    broken.mkdir(parents=True)
    (broken / "pyproject.toml").write_text(
        '[project]\nname = "badplugin"\n\n[tool.nanoapp]\nentries = ["a:b"]\n',
        encoding="utf-8",
    )
    code, out, err = cli_run(
        env, "plugins", "--plugins", PLUGINS, "--plugins", tmp_path / "more"
    )
    assert code == 0, err
    lines = {line.split()[0]: line for line in out.splitlines()}
    assert "problem:" in lines["badplugin"]
    assert "badplugin" in lines["badplugin"]
    assert "experiment: Sweep" in lines["scenarios"]
    assert "Traceback" not in err


def test_plugins_on_an_empty_folder_says_so(env, tmp_path):
    empty = tmp_path / "empty"
    empty.mkdir()
    code, out, err = cli_run(env, "plugins", "--plugins", empty)
    assert code == 0, err
    assert out.strip() == f"no plugins found in {empty}"


def test_plugins_looks_in_the_plugins_folder_of_the_current_folder_by_default(env):
    code, out, err = cli_run(env, "plugins", cwd=REPO)
    assert code == 0, err
    assert "sim-source-meter" in out
    assert "experiment: Transfer curve" in out


# bench


def test_bench_connects_an_instrument_and_shows_its_identity(env, tmp_path):
    path = write_bench(tmp_path)
    code, out, err = cli_run(env, "bench", path, "--plugins", PLUGINS)
    assert code == 0, err
    (line,) = out.splitlines()
    words = line.split()
    assert words[:2] == ["m", "file-source-meter"]
    assert str(tmp_path / "m") in line
    assert "connected" in line
    assert "not " not in line
    assert len(words) > 4  # and the identity after the state
    assert filemeter.connects(tmp_path / "m") == 1


def test_bench_shows_an_instrument_that_never_answers_and_the_other_connected(
    env, tmp_path
):
    (tmp_path / "h").mkdir()
    filemeter.set_flags(tmp_path / "h", hang=["connect"])
    extra = instrument(tmp_path, "h", connect_timeout=0.5)
    path = write_bench(tmp_path, extra=extra)
    code, out, err = cli_run(env, "bench", path, "--plugins", PLUGINS)
    assert code == 1, err
    by_name = {line.split()[0]: line for line in out.splitlines()}
    assert list(by_name) == ["m", "h"]  # the order of the bench
    assert " connected " in by_name["m"] + " "
    assert "not reachable" in by_name["h"]
    assert "no answer within 0.5 s" in by_name["h"]


def test_bench_without_instruments_says_so(env, tmp_path):
    path = tmp_path / "empty.toml"
    path.write_text("", encoding="utf-8")
    code, out, err = cli_run(env, "bench", path, "--plugins", PLUGINS)
    assert code == 0, err
    assert out.strip() == f"no instruments in {path}"


def test_bench_with_a_missing_file_is_one_error_line(env, tmp_path):
    code, out, err = cli_run(env, "bench", tmp_path / "none.toml")
    assert code == 1
    assert err.startswith("error: ")
    assert len(err.splitlines()) == 1
    assert out == ""


# run


def test_run_prints_the_header_and_the_rows_and_ends_at_zero_volts(env, tmp_path):
    path = write_bench(tmp_path)
    code, out, err = cli_run(env, "run", "scenarios:scenarios:sweep", *common(path))
    assert code == 0, err
    header, points = rows(out)
    assert header.split() == ["vg", "(V)", "vd", "(V)", "i", "(A)"]
    assert len(points) == 5  # 0, 0.5, 1, 1.5, 2
    assert [float(p.split()[0]) for p in points] == [0, 0.5, 1, 1.5, 2]
    assert "done: 5 points" in err
    assert "run: done" in err
    assert filemeter.last(tmp_path / "m") == {"a": 0.0, "b": 0.0}


def common(bench):
    return ("--bench", bench, "--plugins", PLUGINS)


def test_run_set_changes_the_number_of_rows(env, tmp_path):
    path = write_bench(tmp_path)
    code, out, err = cli_run(
        env,
        "run",
        "scenarios:scenarios:sweep",
        *common(path),
        "--set",
        "stop=1",
        "--set",
        "step=0.25",
    )
    assert code == 0, err
    assert len(rows(out)[1]) == 5  # 0, 0.25, 0.5, 0.75, 1


def test_run_names_the_authors_file_and_line_when_the_experiment_fails(env, tmp_path):
    path = write_bench(tmp_path)
    code, out, err = cli_run(env, "run", "scenarios:scenarios:divides", *common(path))
    assert code == 1
    source = PLUGINS / "scenarios" / "scenarios.py"
    line = next(
        n
        for n, text in enumerate(source.read_text().splitlines(), 1)
        if "1 / 0" in text
    )
    assert "failed:" in err
    assert "division by zero" in err
    assert f"scenarios.py, line {line}" in err
    assert "Traceback" not in err
    assert filemeter.last(tmp_path / "m") == {"a": 0.0, "b": 0.0}


@pytest.mark.skipif(sys.platform == "win32", reason="Ctrl+C is a signal here")
def test_run_stopped_with_ctrl_c_ends_aborted_at_zero_volts(env, tmp_path):
    path = write_bench(tmp_path, limits=SLOW)
    proc = spawn(
        env,
        "run",
        "scenarios:scenarios:sweep",
        *common(path),
        "--set",
        "stop=30",
        "--set",
        "step=1",
    )
    timer = threading.Timer(WAIT, proc.kill)
    timer.start()
    try:
        assert "vg" in proc.stdout.readline()  # the header
        assert proc.stdout.readline().strip()  # the first row
        proc.send_signal(signal.SIGINT)
        out, err = proc.communicate()
    finally:
        timer.cancel()
        proc.kill()
    assert proc.returncode == 130, err
    assert len(out.splitlines()) < 30
    assert "stopped:" in err
    assert "NOT SAFE" not in err
    assert "Traceback" not in err
    assert filemeter.last(tmp_path / "m") == {"a": 0.0, "b": 0.0}


@pytest.mark.skipif(sys.platform == "win32", reason="process groups are POSIX")
def test_a_ctrl_c_of_the_terminal_reaches_the_workers_and_changes_nothing(
    env, tmp_path
):
    # A terminal sends SIGINT to the whole foreground process group: the command and
    # its workers. The workers ignore it; the command stops the run cleanly.
    path = write_bench(tmp_path, limits=SLOW)
    proc = spawn(
        env,
        "run",
        "scenarios:scenarios:sweep",
        *common(path),
        "--set",
        "stop=30",
        "--set",
        "step=1",
        start_new_session=True,
    )
    timer = threading.Timer(WAIT, proc.kill)
    timer.start()
    try:
        assert "vg" in proc.stdout.readline()  # the header
        assert proc.stdout.readline().strip()  # the first row
        os.killpg(proc.pid, signal.SIGINT)
        out, err = proc.communicate()
    finally:
        timer.cancel()
        try:
            os.killpg(proc.pid, signal.SIGKILL)  # nothing of the group is left behind
        except ProcessLookupError:
            pass
    assert proc.returncode == 130, err
    assert len(out.splitlines()) < 30
    assert "stopped:" in err
    assert "NOT SAFE" not in err
    assert "Python runtime state" not in err
    assert "stopped answering" not in err
    assert filemeter.last(tmp_path / "m") == {"a": 0.0, "b": 0.0}
    assert filemeter.connects(tmp_path / "m") == 1


def test_run_without_limits_needs_the_flag(env, tmp_path):
    path = write_bench(tmp_path, limits={})
    code, out, err = cli_run(env, "run", "scenarios:scenarios:sweep", *common(path))
    assert code == 1
    assert err.startswith("error: ")
    assert "limits" in err
    assert out == ""
    assert filemeter.voltages(tmp_path / "m") == []

    code, out, err = cli_run(
        env, "run", "scenarios:scenarios:sweep", *common(path), "--accept-no-limits"
    )
    assert code == 0, err
    assert len(rows(out)[1]) == 5


@pytest.mark.parametrize(
    "argv, words",
    [
        (["run", "nothing-here"], "nothing-here"),
        (["run", "scenarios:scenarios:sweep", "--set", "nope=1"], "nope"),
        (["run", "scenarios:scenarios:sweep", "--set", "step=abc"], "step"),
        (["run", "scenarios:scenarios:sweep", "--set", "step"], "name=value"),
        (["run", "scenarios:scenarios:sweep", "--set", "step=0"], "step"),
    ],
)
def test_run_refused_is_one_error_line_and_exit_1(env, tmp_path, argv, words):
    path = write_bench(tmp_path)
    code, out, err = cli_run(env, *argv, *common(path))
    assert code == 1
    assert err.startswith("error: ")
    assert words in err
    assert len(err.splitlines()) == 1
    assert out == ""


def test_run_with_a_missing_bench_file_is_one_error_line(env, tmp_path):
    code, out, err = cli_run(
        env,
        "run",
        "scenarios:scenarios:sweep",
        *common(tmp_path / "none.toml"),
    )
    assert code == 1
    assert err.startswith("error: ")
    assert "none.toml" in err
    assert out == ""


def test_run_without_a_bench_option_is_an_error(env):
    code, out, err = cli_run(env, "run", "scenarios", "--plugins", PLUGINS)
    assert code == 1
    assert err.startswith("error: ")
    assert "--bench" in err


# no command, unknown command


def test_no_command_prints_the_usage_and_exits_1(env):
    code, out, err = cli_run(env)
    assert code == 1
    assert "usage:" in out
    for command in ("plugins", "bench", "run"):
        assert command in out


def test_an_unknown_command_is_an_error_and_exits_1(env):
    code, out, err = cli_run(env, "dance")
    assert code == 1
    assert err.startswith("error: ")
    assert "dance" in err


# the repository's own plugins and example bench


def test_the_example_bench_shows_the_simulated_source_meter_connected(env):
    code, out, err = cli_run(env, "bench", "bench.example.toml", cwd=REPO)
    assert code == 0, err
    (line,) = out.splitlines()
    assert line.split()[:3] == ["smu1", "sim-source-meter", "SIM::1"]
    assert "connected" in line
    assert "not " not in line


def test_the_example_bench_runs_the_transfer_curve(env):
    code, out, err = cli_run(
        env, "run", "transfer-curve", "--bench", "bench.example.toml", cwd=REPO
    )
    assert code == 0, err
    header, points = rows(out)
    assert header.split()[0] == "vg"
    assert len(points) == 81  # -20 V to 20 V in steps of 0.5 V
    assert "done: 81 points" in err


# how a run ended, and the exit code


@pytest.mark.parametrize(
    "state, safe, expected",
    [
        (RunState.DONE, True, 0),
        (RunState.FAILED, True, 1),
        (RunState.ABORTED, True, 130),
        (RunState.DONE, False, 3),
        (RunState.FAILED, False, 3),
        (RunState.ABORTED, False, 3),
    ],
)
def test_the_exit_code_follows_how_the_run_ended(capsys, state, safe, expected):
    not_safe = () if safe else ("gate (m:a): did not answer", "m: lost")
    result = RunResult("r1", state, "it broke", None, safe, not_safe)
    assert cli._report(result, 4) == expected
    err = capsys.readouterr().err
    if safe:
        assert "NOT SAFE" not in err
    else:
        (line,) = [x for x in err.splitlines() if x.startswith("NOT SAFE:")]
        assert "gate (m:a): did not answer" in line
        assert "m: lost" in line
        assert "safe state" not in err
