"""A Stop or a Ctrl+C that comes while start() is still running ends the run safely.

Every moment after the instruments' run began counts, including the ones before start() has
returned: the experiment may already be setting voltages. The run then ends "aborted", with the
outputs back at zero and the record closed as aborted. Before anything began, nothing is touched.
"""

import importlib.util
import threading
import time
from pathlib import Path

import pytest

from nanoapp_core import session as session_module, table
from nanoapp_core.runstate import RunMachine, RunState
from nanoapp_core.session import SaveTo

HERE = Path(__file__).resolve().parent


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


helpers = load("test_session_helpers_early_stop", HERE / "test_session.py")
filemeter = helpers.filemeter
exp = helpers.exp
make = helpers.make  # the fixture: a Rig over real workers
bench_data = helpers.bench_data
SLOW = helpers.SLOW
WAIT = helpers.WAIT
USER = {"folder": "Giulio", "name": "Giulio"}


def wait_for_voltage(directory):
    """Wait until the experiment has put a voltage other than zero on the meter."""
    deadline = time.monotonic() + WAIT
    while not any(volts for _, volts in filemeter.voltages(directory)):
        assert time.monotonic() < deadline, "the experiment set no voltage"
        time.sleep(0.01)


def interrupt(session, how):
    """What reaches the session at that moment: Stop from another thread, or Ctrl+C."""
    if how == "ctrl_c":
        raise KeyboardInterrupt
    thread = threading.Thread(target=session.stop)
    thread.start()
    thread.join(WAIT)
    assert not thread.is_alive()


@pytest.mark.parametrize("where", ["ensure", "started"])
@pytest.mark.parametrize("how", ["stop", "ctrl_c"])
def test_a_stop_while_start_runs_ends_aborted_at_zero_volts(
    make, tmp_path, monkeypatch, where, how
):
    # "ensure": the instruments began, the experiment's process is not there yet.
    # "started": the experiment is running and setting voltages; start() has not returned.
    rig = make(bench_data(tmp_path, limits=SLOW))
    session = rig.session
    directory = tmp_path / "m"

    if where == "ensure":
        real_ensure = session_module.environments.ensure

        def ensure(*args, **kwargs):
            run = session._run  # the drivers' environments are made earlier, by connect
            if run is not None and run.bindings:
                interrupt(session, how)
            return real_ensure(*args, **kwargs)

        monkeypatch.setattr(session_module.environments, "ensure", ensure)
    else:
        real_started = RunMachine.started

        def started(machine):
            wait_for_voltage(directory)
            interrupt(session, how)
            return real_started(machine)

        monkeypatch.setattr(RunMachine, "started", started)

    save = SaveTo(
        tmp_path / "data" / "Group", user=USER, group_name="Group", name="early"
    )
    session.start(exp("sweep"), {"stop": 20, "step": 1}, save=save)
    result = rig.finish()

    assert result.state is RunState.ABORTED and result.safe
    assert not result.not_safe
    assert filemeter.last(directory) == {"a": 0.0, "b": 0.0}
    assert helpers.steps_within(filemeter.voltages(directory), SLOW["max_step"])
    assert rig.states()[-1] == "aborted"
    assert result.folder is not None
    stored = table.open_run(result.folder)
    assert stored.record["state"] == "aborted"
    assert not stored.interrupted_now


def test_ctrl_c_before_anything_began_touches_nothing(make, tmp_path, monkeypatch):
    rig = make(bench_data(tmp_path, limits=SLOW))
    session = rig.session

    def connect(self, used):
        raise KeyboardInterrupt

    with monkeypatch.context() as patch:
        patch.setattr(session_module.Session, "_connect_used", connect)
        with pytest.raises(KeyboardInterrupt):
            session.start(exp("sweep"))
    assert filemeter.voltages(tmp_path / "m") == []
    assert [name for name, _ in rig.pids if name == "experiment"] == []
    assert session.wait(0.1) is None
    result = rig.run(exp("sweep"))  # the session is fine for the next run
    assert result.state is RunState.DONE
