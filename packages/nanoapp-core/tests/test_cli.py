"""``python -m nanoapp_core``: plugins, bench and run, as a user starts them."""

import csv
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
from nanoapp_core.bench import (
    ProjectBench,
    ProjectRole,
    Instrument,
    save_project,
    save_instruments,
)
from nanoapp_core.record import RUN_FILE
from nanoapp_core.jsonio import read_json
from nanoapp_core.runstate import RunState, RunResult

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


support = load("live_support_cli", HERE / "live_support.py")


def _processes_with(token):
    """The pids whose environment holds ``token`` (see ``live_support.processes_with``)."""
    return support.processes_with(token)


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


def _sigint_default():
    """Runs in the child before it starts: it must get Ctrl+C whoever started pytest.

    A job started in the background (`cmd &`, a CI step, an agent's background task)
    has SIGINT set to "ignore", and every child inherits that; Python then installs no
    KeyboardInterrupt handler and a Ctrl+C is silently lost.
    """
    signal.signal(signal.SIGINT, signal.SIG_DFL)


# `preexec_fn` is refused on Windows; the tests that send SIGINT are POSIX only anyway
SIGINT_DEFAULT = {"preexec_fn": _sigint_default} if os.name == "posix" else {}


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
        'plugin = "file-source-meter"',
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
    assert {"file-source-meter", "scenarios"} <= set(by_name)  # others may be there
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


def test_plugins_notes_a_suggested_analysis_whose_plugin_is_not_installed(
    env, tmp_path
):
    alone = tmp_path / "alone" / "transfer-curve"
    alone.mkdir(parents=True)
    source = REPO / "plugins" / "transfer-curve" / "pyproject.toml"
    (alone / "pyproject.toml").write_bytes(source.read_bytes())
    code, out, err = cli_run(env, "plugins", "--plugins", tmp_path / "alone")
    assert code == 0, err
    lines = out.splitlines()
    assert "experiment: Transfer curve" in lines[0]
    assert "problem:" not in out
    notes = [line for line in lines if line.startswith("note:")]
    assert len(notes) == 1 and "'fet-analyses'" in notes[0]  # one per missing plugin
    assert "not installed" in notes[0]
    assert "threshold_voltage" in notes[0]


def test_plugins_shows_an_analysis_by_the_id_an_experiment_writes(env):
    code, out, err = cli_run(env, "plugins", cwd=REPO)
    assert code == 0, err
    (line,) = [x for x in out.splitlines() if "analysis: Threshold voltage" in x]
    assert line.endswith("(fet-analyses:threshold_voltage)")
    assert (
        "fet_analyses:"
        not in out.split("analysis: Threshold voltage")[1].split("\n")[0]
    )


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
        for n, text in enumerate(source.read_text(encoding="utf-8").splitlines(), 1)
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
        **SIGINT_DEFAULT,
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
    assert "stopping:" in err and "stopped:" in err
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
        **SIGINT_DEFAULT,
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
            os.killpg(proc.pid, signal.SIGKILL)  # nothing of the project is left behind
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


# Ctrl+C is a handler's business, not an exception's: the command counts the presses, a
# watcher asks the runner to stop, and only the third press gives up. The child below sends
# SIGINT to itself from inside the start, at an exact moment. "ensure": the instruments
# began, the experiment's process is not there yet. "started": the experiment is running
# and setting voltages. "checks": the start is still connecting, before anything began.
# "twice": as "ensure", and a second press lands while the instruments are being made safe.
EARLY_CTRL_C = """
import json, os, signal, sys, threading, time
from pathlib import Path
from nanoapp_core import cli, environments, runner
from nanoapp_core.actor import Actor
from nanoapp_core.runstate import StopRequested, WorkerUp

where = os.environ["EARLY_CTRL_C"]
voltages = Path(os.environ["EARLY_CTRL_C_METER"]) / "voltages.jsonl"
stopped, said = threading.Event(), []

real_send = Actor.send
def send(self, event):
    if isinstance(event, WorkerUp) and where == "started":
        deadline = time.monotonic() + 60
        while not moving():
            assert time.monotonic() < deadline
            time.sleep(0.01)
        press(stopped.is_set)
    real_send(self, event)
    if isinstance(event, StopRequested):
        stopped.set()
Actor.send = send

real_say = cli._CtrlC._say
def say(self, text):
    real_say(self, text)
    said.append(text)
cli._CtrlC._say = say

def press(until):
    os.kill(os.getpid(), signal.SIGINT)  # the handler runs on this thread, at once
    deadline = time.monotonic() + 30
    while not until():
        assert time.monotonic() < deadline, "the press was not taken"
        time.sleep(0.01)

def moving():
    lines = voltages.read_text().splitlines() if voltages.exists() else []
    return any(json.loads(line)["volts"] for line in lines)

real_ensure = environments.ensure
def ensure(name, *args, **kwargs):
    if where in ("ensure", "twice") and name == "scenarios":  # not the driver's
        press(stopped.is_set)
    return real_ensure(name, *args, **kwargs)
environments.ensure = ensure

real_connect = runner.Runner._connect_used
def connect(self, used):
    if where == "checks":
        press(lambda: self._stop_early)
    return real_connect(self, used)
runner.Runner._connect_used = connect

real_claim = runner.Runner._finish
claims = []
def claim(self, *args, **kwargs):
    if where == "twice" and not claims:
        claims.append(1)
        press(lambda: any("still bringing" in text for text in said))
    return real_claim(self, *args, **kwargs)
runner.Runner._finish = claim

sys.exit(cli.main())
"""


def child(env, tmp_path, script, mode, *args, **extra):
    path = write_bench(tmp_path, limits=SLOW)
    return subprocess.Popen(
        [
            sys.executable,
            "-c",
            script,
            "run",
            str(args[0]),
            *map(str, common(path)),
            *map(str, args[1:]),
        ],
        env={**env, "EARLY_CTRL_C": mode, "EARLY_CTRL_C_METER": str(tmp_path / "m")},
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        encoding="utf-8",
        **SIGINT_DEFAULT,
        **extra,
    )


def finish(proc):
    try:
        out, err = proc.communicate(timeout=WAIT)
    except subprocess.TimeoutExpired:
        proc.kill()
        out, err = proc.communicate()
        pytest.fail(f"the command did not end in time\n{out}\n{err}")
    return out, err


LONG_SWEEP = ["scenarios:scenarios:sweep", "--set", "stop=30", "--set", "step=1"]


@pytest.mark.skipif(sys.platform == "win32", reason="Ctrl+C is a signal here")
@pytest.mark.parametrize("where", ["ensure", "started", "twice"])
def test_a_ctrl_c_while_the_run_starts_ends_aborted_at_zero_volts(env, tmp_path, where):
    proc = child(env, tmp_path, EARLY_CTRL_C, where, *LONG_SWEEP)
    out, err = finish(proc)
    assert proc.returncode == 130, err
    assert "stopped:" in err
    assert "stopping:" in err
    assert "before the run started" not in err
    assert "NOT SAFE" not in err
    assert "Traceback" not in err
    assert filemeter.last(tmp_path / "m") == {"a": 0.0, "b": 0.0}
    if where == "twice":
        assert "still bringing the instruments to their safe state" in err


@pytest.mark.skipif(sys.platform == "win32", reason="Ctrl+C is a signal here")
def test_a_ctrl_c_while_the_start_is_checking_stops_it_before_anything_began(
    env, tmp_path
):
    proc = child(env, tmp_path, EARLY_CTRL_C, "checks", *LONG_SWEEP)
    out, err = finish(proc)
    assert proc.returncode == 130, err
    assert "stopped before the run started" in err
    assert "Traceback" not in err
    assert filemeter.voltages(tmp_path / "m") == []


def press_after_first_row(proc, presses, pause=0.0):
    """Wait for the first row, then send SIGINT `presses` times."""
    timer = threading.Timer(WAIT, proc.kill)
    timer.start()
    try:
        assert "vg" in proc.stdout.readline()  # the header
        assert proc.stdout.readline().strip()  # the first row
        for _ in range(presses):
            proc.send_signal(signal.SIGINT)
            time.sleep(pause)
        return proc.communicate()
    finally:
        timer.cancel()
        proc.kill()


@pytest.mark.skipif(sys.platform == "win32", reason="Ctrl+C is a signal here")
def test_the_second_ctrl_c_says_the_instruments_are_still_being_made_safe(
    env, tmp_path
):
    # An experiment that ignores Stop is killed after the grace (5 s): the run is still
    # being ended when the second press comes, and the press changes nothing.
    path = write_bench(tmp_path, limits=SLOW)
    proc = spawn(
        env,
        "run",
        "scenarios:scenarios:ignores_stop",
        *common(path),
        **SIGINT_DEFAULT,
    )
    out, err = press_after_first_row(proc, 2, pause=0.3)
    assert proc.returncode == 130, err
    assert err.count("stopping:") == 1
    assert "still bringing the instruments to their safe state" in err
    assert "stopped:" in err and "NOT SAFE" not in err
    assert "gave up" not in err
    assert filemeter.last(tmp_path / "m") == {"a": 0.0, "b": 0.0}


@pytest.mark.skipif(sys.platform == "win32", reason="Ctrl+C is a signal here")
def test_the_third_ctrl_c_gives_up_and_the_drivers_zero_their_own_outputs(
    env, tmp_path
):
    path = write_bench(tmp_path, limits=SLOW)
    proc = spawn(
        env,
        "run",
        "scenarios:scenarios:ignores_stop",
        *common(path),
        **SIGINT_DEFAULT,
    )
    out, err = press_after_first_row(proc, 3, pause=0.2)
    assert proc.returncode == 130, err
    assert "gave up" in err and "NOT confirmed" in err
    assert "Traceback" not in err
    deadline = time.monotonic() + WAIT
    while filemeter.last(tmp_path / "m") not in (None, {"a": 0.0, "b": 0.0}):
        assert time.monotonic() < deadline, "the outputs were left up"
        time.sleep(0.05)


# A start that fails after an instrument began says how the instruments ended.
FAILED_START = """
import os, sys
from nanoapp_core import cli, environments, errors, runner
from nanoapp_sdk.transport.protocol import RemoteError

def ensure(name, *args, **kwargs):
    raise errors.Refused("the environment could not be built")
if os.environ["EARLY_CTRL_C"] == "unsafe":
    def ask(self, run, name):
        raise RemoteError("Broken", "the output cannot be set to zero")
    runner.Runner._ask_safe = ask
    # an experiment that never started has nothing to make safe, but an instrument it
    # routed a call to: let the run have routed one before its start failed
    real_init = runner._Run.__init__
    def init(self, *args, **kwargs):
        real_init(self, *args, **kwargs)
        self.routed.add("m")
    runner._Run.__init__ = init
real = environments.ensure
environments.ensure = lambda name, *a, **k: ensure(name) if name == "scenarios" else real(name, *a, **k)
sys.exit(cli.main())
"""


@pytest.mark.parametrize("mode", ["safe", "unsafe"])
def test_a_start_that_fails_after_the_instruments_began_says_how_they_ended(
    env, tmp_path, mode
):
    proc = child(env, tmp_path, FAILED_START, mode, "scenarios:scenarios:sweep")
    out, err = finish(proc)
    assert "error: " in err and "environment could not be built" in err
    if mode == "safe":
        assert proc.returncode == 1, err
        assert "the instruments are at their safe state" in err
        assert "NOT SAFE" not in err
    else:
        assert proc.returncode == 3, err
        assert "NOT SAFE" in err and "cannot be set to zero" in err
    assert "Traceback" not in err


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


@pytest.mark.skipif(sys.platform != "linux", reason="systemd-inhibit is Linux's")
def test_a_refused_run_never_asks_to_keep_the_pc_awake(env, tmp_path):
    # As on a CI runner: the system refuses to hold the PC awake. A run refused before
    # it starts must not ask, so its one line is the error.
    fake = tmp_path / "bin"
    fake.mkdir()
    inhibit = fake / "systemd-inhibit"
    inhibit.write_text("#!/bin/sh\necho refused >&2\nexit 1\n")
    inhibit.chmod(0o755)
    env = {**env, "PATH": f"{fake}{os.pathsep}{env.get('PATH', '')}"}
    path = write_bench(tmp_path, limits={})
    code, out, err = cli_run(env, "run", "scenarios:scenarios:sweep", *common(path))
    assert code == 1
    assert err.startswith("error: "), err
    assert "awake" not in err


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
    assert len(points) == 401  # -20 V to 20 V in steps of 0.1 V
    assert "done: 401 points" in err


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


# saving, runs, show and export (M3)

SWEEP = "scenarios:scenarios:sweep"


def save_args(tmp_path, *more):
    return ("--data", tmp_path / "data", "--user", "Giulio", "--project", "FETs", *more)


def saved_run(env, tmp_path, *more):
    """Run the sweep saved; return its folder and what it printed."""
    path = write_bench(tmp_path)
    code, out, err = cli_run(
        env, "run", SWEEP, *common(path), *save_args(tmp_path), *more
    )
    assert code == 0, err
    (folder,) = (tmp_path / "data" / "Giulio" / "FETs").iterdir()
    return folder, out, err


def read_csv(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.reader(f))


def test_the_roadmap_example_saves_shows_exports_and_lists_the_transfer_curve(
    env, tmp_path
):
    data = tmp_path / "data"
    code, out, err = cli_run(
        env,
        "run",
        "transfer-curve",
        "--bench",
        "bench.example.toml",
        "--data",
        data,
        "--user",
        "Giulio",
        "--project",
        "FETs",
        "--set",
        "step=2",
        "--set",
        "vds=0.2",
        cwd=REPO,
    )
    assert code == 0, err
    assert "done: 21 points" in err
    (folder,) = (data / "Giulio" / "FETs").iterdir()
    assert "vds" in folder.name  # the experiment lists vds for the name
    assert str(folder) in out
    exported = sorted(p.suffix for p in (folder / "exports").iterdir())
    assert exported == [
        ".csv",
        ".png",
        ".png",
        ".png",
    ]  # the default: one image per plot
    assert all(str(p) in out for p in (folder / "exports").iterdir())

    code, out, err = cli_run(env, "show", folder)
    assert code == 0, err
    assert "Transfer curve" in out and "Giulio" in out and "FETs" in out
    assert "vds" in out and "done" in out and "21" in out

    code, out, err = cli_run(env, "export", folder, "--to", "csv", "--out", tmp_path)
    assert code == 0, err
    (written,) = [Path(line.strip()) for line in out.splitlines() if ".csv" in line]
    header, *body = read_csv(written)
    assert "vds [V]" in header
    assert len(body) == 21  # -20 V to 20 V in steps of 2 V; ramps are not points
    column = header.index("vds [V]")
    assert {float(row[column]) for row in body} == {0.2}

    code, out, err = cli_run(env, "runs", "--data", data)
    assert code == 0, err
    (line,) = out.splitlines()
    assert "done" in line and "Transfer curve" in line and "21" in line
    assert str(folder.relative_to(data).as_posix()) in line


def test_run_with_data_saves_the_run_and_prints_its_folder_and_exports(env, tmp_path):
    folder, out, err = saved_run(env, tmp_path, "--name", "S12", "--sample", "A1")
    record = read_json(folder / RUN_FILE)
    assert record["state"] == "done" and record["points"] == 5
    assert record["name"] == "S12" and record["sample"] == "A1"
    assert record["user"]["name"] == "Giulio" and record["project"] == "FETs"
    assert (tmp_path / "data" / "Giulio" / "settings.json").is_file()
    assert f"run folder: {folder}" in out.splitlines()
    exports = sorted((folder / "exports").iterdir())
    assert [p.suffix for p in exports] == [".csv"]  # the sweep declares no plot
    assert all(f"exported: {p}" in out.splitlines() for p in exports)
    assert len(rows(out)[1]) == 5 + 2  # the rows, the folder, the export


def test_run_without_data_saves_nothing_and_prints_no_folder(env, tmp_path):
    path = write_bench(tmp_path)
    code, out, err = cli_run(env, "run", SWEEP, *common(path))
    assert code == 0, err
    assert len(rows(out)[1]) == 5
    assert not (tmp_path / "data").exists()


def test_run_with_data_needs_a_user_and_a_project(env, tmp_path):
    path = write_bench(tmp_path)
    for missing in ("--user", "--project"):
        args = list(save_args(tmp_path))
        at = args.index(missing)
        del args[at : at + 2]
        code, out, err = cli_run(env, "run", SWEEP, *common(path), *args)
        assert code == 2
        assert err.startswith("error: ") and missing in err
        assert len(err.splitlines()) == 1
        assert out == ""
    assert not (tmp_path / "data").exists()


def write_files(tmp_path, limits=LIMITS, roles=None, instruments=None):
    """This PC's ``instruments.toml`` (in ``cfg``) and the project's ``bench.toml``."""
    cfg = tmp_path / "cfg"
    meters = instruments or {
        "m": Instrument(
            "m",
            "file-source-meter",
            str(tmp_path / "m"),
            {},
            {},
            check_every=0.0,
            connect_timeout=5.0,
        )
    }
    save_instruments(cfg / "instruments.toml", meters)
    folder = tmp_path / "data" / "Giulio" / "FETs"
    roles = roles or {
        "gate": ProjectRole("m:a", limits),
        "drain": ProjectRole("m:b", limits),
    }
    save_project(folder / "bench.toml", ProjectBench(roles))
    return cfg


def composed_args(tmp_path, cfg, *more):
    return (*save_args(tmp_path), "--settings", cfg, "--plugins", PLUGINS, *more)


def test_run_with_data_composes_the_bench_of_this_pc_and_the_project(env, tmp_path):
    cfg = write_files(tmp_path)
    code, out, err = cli_run(env, "run", SWEEP, *composed_args(tmp_path, cfg))
    assert code == 0, err
    assert "done: 5 points" in err
    (folder,) = [
        p for p in (tmp_path / "data" / "Giulio" / "FETs").iterdir() if p.is_dir()
    ]
    assert f"run folder: {folder}" in out.splitlines()
    assert filemeter.last(tmp_path / "m") == {"a": 0.0, "b": 0.0}


def test_run_with_data_refuses_a_value_beyond_the_limit_the_project_saved(
    env, tmp_path
):
    cfg = write_files(tmp_path)
    code, out, err = cli_run(
        env, "run", SWEEP, *composed_args(tmp_path, cfg), "--set", "stop=20"
    )
    assert code != 0
    assert "max_voltage" in err
    assert max([abs(v) for _, v in filemeter.voltages(tmp_path / "m")] or [0]) <= 10


def test_run_with_data_and_a_role_without_limits_needs_the_flag(env, tmp_path):
    cfg = write_files(tmp_path, limits={})
    code, out, err = cli_run(env, "run", SWEEP, *composed_args(tmp_path, cfg))
    assert code == 1 and "limits" in err and err.startswith("error: ")
    code, out, err = cli_run(
        env, "run", SWEEP, *composed_args(tmp_path, cfg), "--accept-no-limits"
    )
    assert code == 0, err


def test_run_with_data_says_which_instrument_this_pc_lacks(env, tmp_path):
    cfg = write_files(
        tmp_path,
        roles={
            "gate": ProjectRole("smu1:a", LIMITS),
            "drain": ProjectRole("m:b", LIMITS),
        },
    )
    code, out, err = cli_run(env, "run", SWEEP, *composed_args(tmp_path, cfg))
    assert code == 1
    assert err.splitlines() == [
        "error: gate is bound to smu1, which this PC does not have"
    ]
    assert out == ""
    assert filemeter.voltages(tmp_path / "m") == []


def test_run_with_data_follows_an_instrument_renamed_through_its_alias(env, tmp_path):
    cfg = write_files(
        tmp_path,
        instruments={
            "m": Instrument(
                "m",
                "file-source-meter",
                str(tmp_path / "m"),
                {},
                {},
                check_every=0.0,
                connect_timeout=5.0,
                aliases=("old",),
            )
        },
        roles={
            "gate": ProjectRole("old:a", LIMITS),
            "drain": ProjectRole("old:b", LIMITS),
        },
    )
    code, out, err = cli_run(env, "run", SWEEP, *composed_args(tmp_path, cfg))
    assert code == 0, err


def test_run_with_data_and_no_files_says_the_bench_lacks_the_role(env, tmp_path):
    code, out, err = cli_run(
        env,
        "run",
        SWEEP,
        "--plugins",
        PLUGINS,
        "--settings",
        tmp_path / "cfg",
        *save_args(tmp_path),
    )
    assert code == 1
    assert err.startswith("error: ") and "bench" in err
    assert len(err.splitlines()) == 1


def test_run_with_data_and_a_damaged_instruments_file_is_one_error_line(env, tmp_path):
    cfg = tmp_path / "cfg"
    cfg.mkdir()
    (cfg / "instruments.toml").write_text("format = [\n", encoding="utf-8")
    code, out, err = cli_run(
        env, "run", SWEEP, "--plugins", PLUGINS, "--settings", cfg, *save_args(tmp_path)
    )
    assert code == 1
    assert err.startswith("error: ") and "instruments.toml" in err
    assert len(err.splitlines()) == 1
    assert (cfg / "instruments.toml").exists()  # nothing is moved


def test_bench_with_data_connects_the_instruments_of_this_pc(env, tmp_path):
    cfg = write_files(tmp_path)
    code, out, err = cli_run(
        env,
        "bench",
        "--data",
        tmp_path / "data",
        "--user",
        "Giulio",
        "--project",
        "FETs",
        "--settings",
        cfg,
        "--plugins",
        PLUGINS,
    )
    assert code == 0, err
    (line,) = out.splitlines()
    assert line.split()[:4] == [
        "m",
        "file-source-meter",
        str(tmp_path / "m"),
        "connected",
    ]


def test_bench_without_a_file_or_data_is_an_error(env):
    code, out, err = cli_run(env, "bench")
    assert code == 1 and err.startswith("error: ") and "--data" in err
    code, out, err = cli_run(env, "bench", "--data", "x")
    assert code == 2 and "--user" in err


def test_the_example_files_run_the_transfer_curve_on_the_simulated_source_meter(
    env, tmp_path
):
    cfg = tmp_path / "cfg"
    save_instruments(
        cfg / "instruments.toml",
        {"smu1": Instrument("smu1", "sim-source-meter", "SIM::1", {}, {})},
    )
    limits = {"max_voltage": 25.0, "max_step": 1.0, "step_delay": 0.01}
    save_project(
        tmp_path / "data" / "Giulio" / "FETs" / "bench.toml",
        ProjectBench(
            {
                "gate": ProjectRole("smu1:a", limits),
                "drain": ProjectRole("smu1:b", limits),
            }
        ),
    )
    args = ("--settings", cfg, *save_args(tmp_path))
    code, out, err = cli_run(
        env, "run", "transfer-curve", *args, "--set", "step=2", cwd=REPO
    )
    assert code == 0, err
    assert "done: 21 points" in err
    # the same run with a value beyond the saved limit is refused
    code, out, err = cli_run(
        env,
        "run",
        "transfer-curve",
        *args,
        "--set",
        "vg_stop=30",
        "--set",
        "step=2",
        cwd=REPO,
    )
    assert code != 0 and "max_voltage" in err


def test_a_failed_export_is_printed_and_logged_and_leaves_the_exit_code(env, tmp_path):
    from nanoapp_core.datafolder import Settings, DataFolder

    datafolder = DataFolder(tmp_path / "data")
    user = datafolder.create_user("Giulio")
    datafolder.save_settings(
        user, Settings("Giulio", export_after_run=("bogus", "csv"))
    )
    folder, out, err = saved_run(env, tmp_path)
    assert "Export to bogus failed" in err
    assert [p.name for p in (folder / "exports").iterdir()] == ["points.csv"]
    log = (folder / "log.jsonl").read_text(encoding="utf-8")
    assert "Export to bogus failed: " in log


def test_runs_says_so_when_there_are_none(env, tmp_path):
    code, out, err = cli_run(env, "runs", "--data", tmp_path / "none")
    assert code == 0, err
    assert out.strip() == "No runs."


def test_runs_lists_the_newest_first_one_line_each_and_exports_the_list(env, tmp_path):
    first, _, _ = saved_run(env, tmp_path, "--name", "first")
    time.sleep(1.1)
    path = write_bench(tmp_path)
    code, out, err = cli_run(
        env, "run", SWEEP, *common(path), *save_args(tmp_path), "--name", "second"
    )
    assert code == 0, err
    data = tmp_path / "data"
    code, out, err = cli_run(env, "runs", "--data", data)
    assert code == 0, err
    lines = out.splitlines()
    assert len(lines) == 2
    assert "second" in lines[0] and "first" in lines[1]
    assert all("done" in line and "Sweep" in line for line in lines)
    assert first.relative_to(data).as_posix() in lines[1]

    code, out, err = cli_run(env, "runs", "--data", data, "--project", "Nowhere")
    assert (code, out.strip()) == (0, "No runs.")
    code, out, err = cli_run(env, "runs", "--data", data, "--user", "Giulio")
    assert len(out.splitlines()) == 2

    target = tmp_path / "list.csv"
    code, out, err = cli_run(
        env, "runs", "--data", data, "--to", "csv", "--out", target
    )
    assert code == 0, err
    assert str(target) in out
    header, *body = read_csv(target)
    assert "folder" in header and len(body) == 2
    assert body[0][header.index("name")] == "second"


def test_runs_to_a_file_needs_out(env, tmp_path):
    code, out, err = cli_run(env, "runs", "--data", tmp_path, "--to", "csv")
    assert code == 1
    assert err.startswith("error: ") and "--out" in err


def test_show_prints_the_record_the_first_points_and_the_last_log_lines(env, tmp_path):
    folder, _, _ = saved_run(env, tmp_path, "--notes", "warm day")
    code, out, err = cli_run(env, "show", folder)
    assert code == 0, err
    lines = out.splitlines()
    assert any("Sweep" in line and "scenarios" in line for line in lines)
    assert any("Giulio" in line and "FETs" in line for line in lines)
    assert any(line.strip().startswith("stop = 2") for line in lines)
    assert any("gate" in line and "m:a" in line for line in lines)
    assert any("file-source-meter" in line for line in lines)
    assert any(line.startswith("state") and "done" in line for line in lines)
    assert any(line.startswith("safe") and "yes" in line for line in lines)
    assert any(line.startswith("points") and "5" in line for line in lines)
    assert "warm day" in out
    assert "interrupted" not in out
    at = next(n for n, line in enumerate(lines) if line.split()[:1] == ["vg"])
    assert (
        len(
            [
                x
                for x in lines[at + 1 :]
                if x.strip()[:1].isdigit() or x.strip()[:1] == "-"
            ]
        )
        >= 5
    )


def test_show_completes_a_run_the_app_left_running(env, tmp_path):
    folder, _, _ = saved_run(env, tmp_path)
    record = read_json(folder / RUN_FILE)
    record.update(state="running", ended=None, safe=None)
    (folder / RUN_FILE).write_text(json.dumps(record), encoding="utf-8")
    (folder / "points.parquet").unlink()
    (folder / "points.jsonl").write_text(
        '{"vg": 0, "vd": 0, "i": 0, "elapsed": 0.1}\n', encoding="utf-8"
    )
    code, out, err = cli_run(env, "show", folder)
    assert code == 0, err
    assert "interrupted: the app stopped before it ended" in out
    assert read_json(folder / RUN_FILE)["state"] == "interrupted"


def test_export_prints_every_file_written(env, tmp_path):
    folder, _, _ = saved_run(env, tmp_path)
    out_dir = tmp_path / "out"
    code, out, err = cli_run(
        env, "export", folder, "--to", "csv", "--to", "feather", "--out", out_dir
    )
    assert code == 0, err
    assert sorted(out.split()) == sorted(str(p) for p in out_dir.iterdir())
    assert sorted(p.suffix for p in out_dir.iterdir()) == [".csv", ".feather"]


@pytest.mark.parametrize(
    "argv, words",
    [
        (["show", "{tmp}"], "not a run"),
        (["export", "{tmp}", "--to", "csv"], "not a run"),
        (["export", "{run}", "--to", "docx"], "docx"),
        (["show", "{other}"], "another development version"),
        (["runs", "--data", "{tmp}", "--to", "docx", "--out", "x"], "docx"),
    ],
)
def test_show_export_and_runs_errors_are_one_plain_line_and_exit_1(
    env, tmp_path, argv, words
):
    folder, _, _ = saved_run(env, tmp_path)
    other = tmp_path / "other"
    other.mkdir()
    record = read_json(folder / RUN_FILE)
    record["format"] = 99
    (other / RUN_FILE).write_text(json.dumps(record), encoding="utf-8")
    values = {"tmp": tmp_path / "plain", "run": folder, "other": other}
    values["tmp"].mkdir()
    argv = [a.format(**values) for a in argv]
    code, out, err = cli_run(env, *argv)
    assert code == 1
    assert err.startswith("error: ") and words in err
    assert len(err.splitlines()) == 1
    assert "Traceback" not in err
