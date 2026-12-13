"""``python -m nanoapp_sdk``: sync, check and run, in a plugin folder."""

import os
import signal
import subprocess
import sys

import pytest

from nanoapp_sdk import testing

from nanoapp_sdk.tooling import manifest
from nanoapp_sdk.tooling.cli import main

PROJECT = """\
[project]
name = "demo"
version = "0.1.0"
requires-python = ">=3.11"
dependencies = ["nanoapp-sdk"]

[tool.nanoapp]
entries = {entries}
"""

CODE = """\
from nanoapp_sdk import Param, experiment


@experiment(name="Count", columns={"i": "", "v": "V", "flag": ""})
def count(
    run,
    n: int = Param(3, min=1),
    scale: float = Param(1.0),
    flag: bool = Param(False),
    label: str = Param("x"),
):
    run.log("starting " + label)
    for i in range(n):
        run.emit(i=i, v=i * scale, flag=flag)


@experiment(name="Fail", columns={"i": ""})
def fail(run):
    run.emit(i=1)
    raise RuntimeError("boom")


@experiment(name="Wait", columns={"i": ""})
def wait(run):
    run.emit(i=0)
    for _ in range(1000):
        run.sleep(60)
"""

DRIVER_CODE = """\
from nanoapp_sdk import driver, kinds


@driver(name="My source meter", channels=("1", "2"))
class MySourceMeter(kinds.SourceMeter):
    def connect(self, address): pass
    def set_voltage(self, channel, volts): pass
    def measure_voltage(self, channel): return 0.0
    def measure_current(self, channel): return 0.0
    def write(self, command): pass
    def query(self, command): return ""
"""

TRANSFER_CODE = """\
from nanoapp_sdk import Param, experiment, kinds


@experiment(
    name="Transfer curve",
    columns={"vg": "V", "vds": "V", "ids": "A"},
    plots=[("vg", "ids")],
)
def transfer_curve(
    run,
    gate: kinds.SourceMeter,
    drain: kinds.SourceMeter,
    vds: float = Param(0.1, unit="V", min=-1, max=1),
    vg_start: float = Param(-20, unit="V"),
    vg_stop: float = Param(20, unit="V"),
    step: float = Param(0.5, unit="V", min=0.001),
    settle: float = Param(0.02, unit="s", min=0),
):
    for vg in run.sweep(vg_start, vg_stop, step):
        gate.set_voltage(vg)
        drain.set_voltage(vds)
        run.sleep(settle)
        run.emit(vg=vg, vds=vds, ids=drain.measure_current())
"""


def plugin(tmp_path, entries=("plugin:count",), code=CODE):
    listed = "[" + ", ".join(f'"{entry}"' for entry in entries) + "]"
    (tmp_path / "pyproject.toml").write_text(
        PROJECT.format(entries=listed), encoding="utf-8", newline="\n"
    )
    (tmp_path / "plugin.py").write_text(code, encoding="utf-8", newline="\n")
    (tmp_path / "meter.py").write_text(DRIVER_CODE, encoding="utf-8", newline="\n")
    return tmp_path


def words(text):
    return [line.split() for line in text.splitlines()]


# --- sync and check --------------------------------------------------------------------


def test_sync_then_check(tmp_path, capsys):
    folder = plugin(tmp_path)
    assert main(["sync"], folder=folder) == 0
    assert capsys.readouterr().out.strip() == "pyproject.toml updated"
    assert main(["sync"], folder=folder) == 0
    assert capsys.readouterr().out.strip() == "pyproject.toml is already up to date"
    assert main(["check"], folder=folder) == 0
    captured = capsys.readouterr()
    assert captured.out.strip() == "the manifest matches the code"
    assert captured.err == ""


def test_check_fails_when_the_code_changed_and_touches_nothing(tmp_path, capsys):
    folder = plugin(tmp_path)
    main(["sync"], folder=folder)
    capsys.readouterr()
    (folder / "plugin.py").write_text(
        CODE.replace("Param(3, min=1)", "Param(4, min=1)"), encoding="utf-8"
    )
    before = (folder / "pyproject.toml").read_bytes()
    assert main(["check"], folder=folder) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "plugin:count" in captured.err
    assert "python -m nanoapp_sdk sync" in captured.err.splitlines()[-1]
    assert "Traceback" not in captured.err
    assert (folder / "pyproject.toml").read_bytes() == before


@pytest.mark.parametrize("command", [["sync"], ["check"], ["run"]])
def test_a_folder_without_pyproject_is_one_plain_line(tmp_path, capsys, command):
    assert main(command, folder=tmp_path) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert len(captured.err.splitlines()) == 1
    assert captured.err.startswith("error: ")
    assert "pyproject.toml" in captured.err
    assert "Traceback" not in captured.err


def test_no_command_prints_the_help(tmp_path, capsys):
    assert main([], folder=tmp_path) == 1
    assert "python -m nanoapp_sdk" in capsys.readouterr().out


def test_bad_usage_is_one_plain_line(tmp_path, capsys):
    assert main(["frobnicate"], folder=tmp_path) == 1
    err = capsys.readouterr().err
    assert err.startswith("error: ") and len(err.splitlines()) == 1


def test_load_gives_the_objects_and_leaves_nothing_behind(tmp_path):
    folder = plugin(tmp_path, entries=("plugin:count", "meter:MySourceMeter"))
    loaded = manifest.load(folder)
    assert list(loaded) == ["plugin:count", "meter:MySourceMeter"]
    assert loaded["plugin:count"].__nanoapp__.spec.name == "Count"
    assert "plugin" not in sys.modules and "meter" not in sys.modules


# --- run -------------------------------------------------------------------------------


def test_run_prints_the_header_and_one_row_per_point(tmp_path, capsys):
    folder = plugin(tmp_path)
    args = ["run", "--set", "n=2", "--set", "scale=0.5", "--set", "flag=YES"]
    assert main([*args, "--set", "label=hi"], folder=folder) == 0
    captured = capsys.readouterr()
    assert words(captured.out) == [
        ["i", "v", "(V)", "flag"],
        ["0", "0", "True"],
        ["1", "0.5", "True"],
    ]
    assert captured.err.splitlines() == ["log: starting hi", "done: 2 points"]
    widths = {len(line) for line in captured.out.splitlines()}
    assert len(widths) == 1  # fixed-width columns


def test_run_formats_numbers_with_six_digits(tmp_path, capsys):
    main(["run", "--set", "n=2", "--set", "scale=0.123456789"], folder=plugin(tmp_path))
    assert words(capsys.readouterr().out)[2] == ["1", "0.123457", "False"]


def test_run_finds_an_experiment_by_name_or_by_entry(tmp_path, capsys):
    folder = plugin(tmp_path, entries=("plugin:count", "plugin:fail"))
    assert main(["run", "count", "--set", "n=1"], folder=folder) == 0
    assert main(["run", "plugin:count", "--set", "n=1"], folder=folder) == 0
    err = capsys.readouterr().err
    assert err.count("done: 1 points") == 2


@pytest.mark.parametrize(
    ("args", "words_in_message"),
    [
        (["--set", "n=abc"], ["'n'", "whole number", "abc"]),
        (["--set", "n=1.5"], ["'n'", "whole number"]),
        (["--set", "scale=fast"], ["'scale'", "number"]),
        (["--set", "flag=maybe"], ["'flag'", "true or false", "maybe"]),
        (["--set", "n"], ["--set", "name=value"]),
        (["--set", "nothing=1"], ["nothing", "parameters are", "scale"]),
        (["--set", "n=0"], ["'n'", "at least 1"]),
        (["nothing"], ["nothing", "plugin:count"]),
    ],
)
def test_run_refuses_a_bad_request_in_one_line(
    tmp_path, capsys, args, words_in_message
):
    assert main(["run", *args], folder=plugin(tmp_path)) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert len(captured.err.splitlines()) == 1
    assert captured.err.startswith("error: ")
    for word in words_in_message:
        assert word in captured.err


def test_run_with_several_experiments_needs_a_name(tmp_path, capsys):
    folder = plugin(tmp_path, entries=("plugin:count", "plugin:fail"))
    assert main(["run"], folder=folder) == 1
    err = capsys.readouterr().err
    assert err.startswith("error: ")
    assert "plugin:count" in err and "plugin:fail" in err


def test_run_in_a_plugin_without_an_experiment_says_how_to_try_a_driver(
    tmp_path, capsys
):
    folder = plugin(tmp_path, entries=("meter:MySourceMeter",))
    assert main(["run"], folder=folder) == 1
    err = capsys.readouterr().err
    assert err.startswith("error: this plugin has no experiment to run")
    assert (
        "testing.start(experiment, roles={...}).wait()" in err
        and len(err.splitlines()) == 1
    )


def test_run_help_says_it_uses_simulated_instruments_and_where_to_bind_a_driver(
    capsys,
):
    assert main(["run", "--help"]) == 0
    out = " ".join(capsys.readouterr().out.split())
    assert "simulated instruments" in out and "never on your own driver" in out
    assert "testing.start(experiment, roles=" in out


def test_run_refuses_a_driver(tmp_path, capsys):
    folder = plugin(tmp_path, entries=("plugin:count", "meter:MySourceMeter"))
    assert main(["run", "MySourceMeter"], folder=folder) == 1
    err = capsys.readouterr().err
    assert "only experiments can be run" in err and len(err.splitlines()) == 1
    assert main(["run", "--set", "n=1"], folder=folder) == 0  # the only experiment


def test_run_reports_the_authors_file_and_line_of_a_failure(tmp_path, capsys):
    folder = plugin(tmp_path, entries=("plugin:fail",))
    assert main(["run"], folder=folder) == 1
    captured = capsys.readouterr()
    line = CODE.splitlines().index('    raise RuntimeError("boom")') + 1
    last = captured.err.splitlines()[-1]
    assert last.startswith("failed: ")
    assert "boom" in last and "plugin.py" in last and f"line {line}" in last
    assert "Traceback" not in captured.err


def test_run_refuses_a_third_source_meter_in_one_line(tmp_path, capsys):
    code = (
        "from nanoapp_sdk import experiment, kinds\n"
        "@experiment(name='X', columns={'a': ''})\n"
        "def x(run, one: kinds.SourceMeter, two: kinds.SourceMeter,"
        " three: kinds.SourceMeter):\n    pass\n"
    )
    folder = plugin(tmp_path, entries=("plugin:x",), code=code)
    assert main(["run"], folder=folder) == 1
    err = capsys.readouterr().err
    assert err.startswith("error: ") and "'three'" in err and "--role three=c" in err
    assert len(err.splitlines()) == 1


def test_run_on_the_default_simulated_instruments(tmp_path, capsys):
    folder = plugin(tmp_path, entries=("plugin:transfer_curve",), code=TRANSFER_CODE)
    args = ["--set", "vg_start=-1", "--set", "vg_stop=1", "--set", "step=1"]
    assert main(["run", *args, "--set", "settle=0"], folder=folder) == 0
    captured = capsys.readouterr()
    rows = words(captured.out)
    assert rows[0] == ["vg", "(V)", "vds", "(V)", "ids", "(A)"]
    assert [row[0] for row in rows[1:]] == ["-1", "0", "1"]
    assert captured.err.splitlines()[-1] == "done: 3 points"


DIODE_CODE = """\
from nanoapp_sdk import Param, experiment, kinds

@experiment(name="Diode", columns={"v": "V", "i": "A"})
def diode(run, smu: kinds.SourceMeter, volts: float = Param(0.9, unit="V")):
    smu.set_voltage(volts)
    run.emit(v=volts, i=smu.measure_current())
"""


def test_run_role_wires_a_role_to_a_channel_of_the_simulated_meter(tmp_path, capsys):
    folder = plugin(tmp_path, entries=("plugin:diode",), code=DIODE_CODE)
    assert main(["run", "--role", "smu=a"], folder=folder) == 0
    on_gate = float(words(capsys.readouterr().out)[1][1])
    assert abs(on_gate) < 1e-6  # the transistor's gate only leaks
    assert main(["run", "--role", "smu=c", "--set", "volts=1.2"], folder=folder) == 0
    captured = capsys.readouterr()
    row = words(captured.out)[1]
    assert row[0] == "1.2" and 1e-3 < float(row[1]) < 1e-2
    assert captured.err.splitlines()[-1] == "done: 1 points"


def test_run_without_role_still_gives_the_first_channel(tmp_path, capsys):
    folder = plugin(tmp_path, entries=("plugin:diode",), code=DIODE_CODE)
    assert main(["run"], folder=folder) == 0
    assert abs(float(words(capsys.readouterr().out)[1][1])) < 1e-6


@pytest.mark.parametrize(
    "args, words_in_message",
    [
        (["--role", "smu=d"], ["'d'", "a, b, c"]),
        (["--role", "gate=c"], ["'gate'", "smu"]),
        (["--role", "smu"], ["--role", "NAME=CHANNEL", "'smu'"]),
        (["--role", "=c"], ["--role", "NAME=CHANNEL"]),
        (["--role", "smu=c", "--role", "smu=a"], ["'smu'", "twice"]),
    ],
)
def test_run_role_refuses_a_bad_request_in_one_line(
    tmp_path, capsys, args, words_in_message
):
    folder = plugin(tmp_path, entries=("plugin:diode",), code=DIODE_CODE)
    assert main(["run", *args], folder=folder) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert len(captured.err.splitlines()) == 1
    assert captured.err.startswith("error: ")
    for word in words_in_message:
        assert word in captured.err


def test_run_role_refuses_a_role_that_is_not_a_source_meter(tmp_path, capsys):
    code = (
        "from nanoapp_sdk import experiment, kinds\n"
        "@experiment(name='X', columns={'a': ''})\n"
        "def x(run, link: kinds.Raw, smu: kinds.SourceMeter):\n    pass\n"
    )
    folder = plugin(tmp_path, entries=("plugin:x",), code=code)
    assert main(["run", "--role", "link=a"], folder=folder) == 1
    err = capsys.readouterr().err
    assert err.startswith("error: ") and "'link'" in err and len(err.splitlines()) == 1
    assert main(["run", "--role", "smu=c"], folder=folder) == 0


def test_run_help_mentions_role(capsys):
    assert main(["run", "--help"]) == 0
    assert "--role NAME=CHANNEL" in capsys.readouterr().out


# --- Stop ------------------------------------------------------------------------------


def interrupt_times(monkeypatch, times):
    """Make the main thread's wait raise KeyboardInterrupt ``times`` times, then work."""
    real = testing._Handle.wait
    left = [times]

    def wait(handle, timeout=None):
        if left[0]:
            left[0] -= 1
            raise KeyboardInterrupt
        return real(handle, timeout)

    monkeypatch.setattr(testing._Handle, "wait", wait)


def test_ctrl_c_stops_the_run_and_exits_130(tmp_path, capsys, monkeypatch):
    interrupt_times(monkeypatch, 1)
    assert main(["run"], folder=plugin(tmp_path, entries=("plugin:wait",))) == 130
    err = capsys.readouterr().err
    assert err.splitlines()[-1].startswith("stopped: ")
    assert "safe state" in err
    assert "still bringing" not in err


def test_a_second_ctrl_c_while_stopping_is_ignored(tmp_path, capsys, monkeypatch):
    interrupt_times(monkeypatch, 2)
    assert main(["run"], folder=plugin(tmp_path, entries=("plugin:wait",))) == 130
    err = capsys.readouterr().err.splitlines()
    assert err.count("still bringing the instruments to their safe state") == 1
    assert err[-1].startswith("stopped: ")


@pytest.mark.skipif(sys.platform == "win32", reason="needs POSIX signals")
def test_ctrl_c_while_the_run_starts_stops_it_too(tmp_path, capsys, monkeypatch):
    """The first point can be answered before the start has returned the handle."""
    real = testing._launch

    def launch_then_interrupt(*args):
        handle = real(*args)
        signal.raise_signal(signal.SIGINT)
        return handle

    monkeypatch.setattr(testing, "_launch", launch_then_interrupt)
    assert main(["run"], folder=plugin(tmp_path, entries=("plugin:wait",))) == 130
    err = capsys.readouterr().err
    assert err.splitlines()[-1].startswith("stopped: ")
    assert "safe state" in err


# --- a real process --------------------------------------------------------------------


def python_m(*args, cwd):
    return subprocess.run(
        [sys.executable, "-m", "nanoapp_sdk", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        timeout=120,
    )


def test_check_in_a_separate_process(tmp_path):
    folder = plugin(tmp_path)
    assert main(["sync"], folder=folder) == 0
    done = python_m("check", cwd=folder)
    assert done.returncode == 0
    assert done.stdout.strip() == "the manifest matches the code"


def test_sync_in_an_empty_folder_fails_plainly(tmp_path):
    done = python_m("sync", cwd=tmp_path)
    assert done.returncode == 1
    assert done.stderr.startswith("error: ")
    assert "Traceback" not in done.stderr


def _sigint_default():
    """Runs in the child before it starts: a job started in the background has SIGINT
    ignored and every child inherits that, so a Ctrl+C would be silently lost."""
    signal.signal(signal.SIGINT, signal.SIG_DFL)


# `preexec_fn` is refused on Windows; the test that sends SIGINT is POSIX only anyway
SIGINT_DEFAULT = {"preexec_fn": _sigint_default} if os.name == "posix" else {}


@pytest.mark.skipif(sys.platform == "win32", reason="needs POSIX signals")
def test_sigint_to_a_running_process_stops_it_with_130(tmp_path):
    folder = plugin(tmp_path, entries=("plugin:wait",))
    process = subprocess.Popen(
        [sys.executable, "-m", "nanoapp_sdk", "run"],
        cwd=folder,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        **SIGINT_DEFAULT,
    )
    try:
        process.stdout.readline()  # the header
        process.stdout.readline()  # the first point: the run is under way
        process.send_signal(signal.SIGINT)
        _, err = process.communicate(timeout=120)
    finally:
        process.kill()
        process.wait()
    assert process.returncode == 130
    assert err.splitlines()[-1].startswith("stopped: ")
    assert "Traceback" not in err
