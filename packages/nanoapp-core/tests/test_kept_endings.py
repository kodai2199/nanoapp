"""How a run's ending treats a channel it keeps on: a run that finishes or is stopped by the
user leaves it where it is; a run that fails brings it to zero, like any other channel, and
an instrument that cannot be reached is reported not safe. Real workers on file meters; the
experiments are in `plugins/keeps`."""

import importlib.util
import os
import signal
import sys
from pathlib import Path

import pytest

from nanoapp_core.runstate import RunState

_spec = importlib.util.spec_from_file_location(
    "kept_rig", Path(__file__).with_name("kept_rig.py")
)
rig = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rig)
make_rig, token, run = rig.make_rig, rig.token, rig.run
until, exp, BOTH = rig.until, rig.exp, rig.BOTH
filemeter = rig.filemeter
linux_only = pytest.mark.skipif(sys.platform != "linux", reason="uses os.kill")
HELD = {"gate": {"value": 0.5, "unit": "V"}}


def gate_at(tmp_path):
    return filemeter.last(tmp_path / "m")["a"]


def set_by_the_run(tmp_path):
    until(
        lambda: any(v == 0.5 for _, v in filemeter.voltages(tmp_path / "m")),
        "the run to set the gate",
    )


def stop_when_set(tmp_path):
    def meanwhile(runner):
        set_by_the_run(tmp_path)
        assert runner.stop()

    return meanwhile


def kill_the_driver(bench, tmp_path):
    def meanwhile(runner):
        set_by_the_run(tmp_path)
        os.kill(bench.live.pids()[0], signal.SIGKILL)

    return meanwhile


def test_a_run_that_finishes_leaves_the_kept_channel_on(make_rig, tmp_path, run):
    bench = rig.two_rig(make_rig, tmp_path)
    out = run(bench, BOTH, exp("keeps_gate"), {"level": 0.5})
    assert out.result.state is RunState.DONE and out.result.safe
    assert out.result.kept == HELD and gate_at(tmp_path) == 0.5


def test_a_run_stopped_by_the_user_leaves_the_kept_channel_on(make_rig, tmp_path, run):
    bench = rig.two_rig(make_rig, tmp_path)
    out = run(bench, BOTH, exp("keeps_then_holds"), meanwhile=stop_when_set(tmp_path))
    assert out.result is not None, out.refused
    assert out.result.state is RunState.ABORTED and out.result.safe
    assert out.result.kept == HELD and gate_at(tmp_path) == 0.5
    assert bench.role("gate").kept == (0.5, "V")


@pytest.mark.parametrize(
    "experiment", ["keeps_then_fails", "keeps_then_instrument_error", "keeps_then_dies"]
)
def test_a_failed_run_brings_the_kept_channel_to_zero(
    make_rig, tmp_path, run, experiment
):
    bench = rig.two_rig(make_rig, tmp_path)
    out = run(bench, BOTH, exp(experiment))
    assert out.result.state is RunState.FAILED and out.result.safe
    assert out.result.kept == {}
    assert gate_at(tmp_path) == 0.0
    assert not any("kept on" in text for text in out.logs())
    bench.wait_until(lambda v: bench.role("gate").kept is None, what="no kept channel")
    assert bench.live.kept() == []


def test_a_failed_run_names_the_kept_channel_it_brought_to_zero(
    make_rig, tmp_path, run
):
    bench = rig.two_rig(make_rig, tmp_path)
    out = run(bench, BOTH, exp("keeps_then_fails"))
    assert out.result.state is RunState.FAILED and out.result.safe
    assert out.result.kept_zeroed == ("gate",)
    assert any(
        text.startswith("Outputs brought to zero:") and "gate 0.000 V" in text
        for text in out.logs()
    ), out.logs()


def test_a_run_that_keeps_the_channel_names_no_zeroed_one(make_rig, tmp_path, run):
    bench = rig.two_rig(make_rig, tmp_path)
    out = run(bench, BOTH, exp("keeps_gate"), {"level": 0.5})
    assert out.result.state is RunState.DONE and out.result.kept == HELD
    assert out.result.kept_zeroed == ()
    assert not any("gate 0.000 V" in text for text in out.logs())


@linux_only
def test_a_lost_instrument_is_started_again_and_its_kept_channel_zeroed(
    make_rig, tmp_path, run
):
    bench = rig.two_rig(make_rig, tmp_path)
    out = run(
        bench,
        BOTH,
        exp("keeps_then_calls"),
        meanwhile=kill_the_driver(bench, tmp_path),
    )
    assert out.result.state is RunState.FAILED and out.result.safe
    assert out.result.kept == {} and gate_at(tmp_path) == 0.0
    assert not any("kept on" in text for text in out.logs())
    assert out.result.kept_zeroed == ("gate",)
    assert any(
        text.startswith("Outputs brought to zero:") and "gate 0.000 V" in text
        for text in out.logs()
    ), out.logs()


@linux_only
def test_an_instrument_that_cannot_be_reached_is_reported_not_safe(
    make_rig, tmp_path, run
):
    bench = rig.two_rig(make_rig, tmp_path)
    filemeter.set_flags(tmp_path / "m", fail_connect_from=2)
    out = run(
        bench,
        BOTH,
        exp("keeps_then_calls"),
        meanwhile=kill_the_driver(bench, tmp_path),
    )
    assert out.result.state is RunState.FAILED and out.result.safe is False
    (entry,) = out.result.not_safe
    assert entry.startswith("m: ")
    assert out.result.kept == {}


def lose_b_after_a(monkeypatch):
    """Instrument b found lost only once a was asked `safe`: the run's lost verdict comes
    after a's `failed=False` answer, as when b's last call reaches the model late."""
    from nanoapp_core.runner import Runner
    from nanoapp_core.runstate import InstrumentLost as LostEvent

    ask = Runner._ask_safe

    def after_a(self, run, name):
        texts = ask(self, run, name)
        if name == "m":
            self._actor.send(LostEvent(run.id, "n stopped answering"))
        return texts

    monkeypatch.setattr(Runner, "_ask_safe", after_a)


def kill_b_then_stop(bench, tmp_path):
    def meanwhile(runner):
        until(
            lambda: any(v == 0.1 for _, v in filemeter.voltages(tmp_path / "n")),
            "the run to set drain",
        )
        set_by_the_run(tmp_path)
        os.kill(bench.live.pids()[1], signal.SIGKILL)
        assert runner.stop()

    return meanwhile


def kill_b_when_set(bench, tmp_path):
    """The experiment's last call is made: its drain driver dies, the run ends by itself."""

    def meanwhile(runner):
        until(
            lambda: any(v == 0.1 for _, v in filemeter.voltages(tmp_path / "n")),
            "the run to set drain",
        )
        set_by_the_run(tmp_path)
        os.kill(bench.live.pids()[1], signal.SIGKILL)

    return meanwhile


def check_the_loss_while_making_safe(out, tmp_path):
    """Gate was asked `safe` before the loss was found: still on, and said so. Drain, started
    again, is zeroed and named so; the run failed."""
    assert out.result is not None, out.refused
    assert out.result.state is RunState.FAILED and out.result.safe
    assert set(out.result.kept) == {"gate"} and gate_at(tmp_path) == 0.5
    assert out.result.kept_zeroed == ("drain",)
    assert filemeter.last(tmp_path / "n")["a"] == 0.0
    logs = out.logs()
    assert any("n stopped answering" in text for text in logs), logs
    assert any(t.startswith("gate kept on") for t in logs), logs
    assert any(
        t.startswith("Outputs brought to zero:")
        and "drain 0.000 V" in t
        and "gate" not in t
        for t in logs
    ), logs


@linux_only
def test_an_instrument_lost_while_making_safe_fails_the_run(make_rig, tmp_path, run):
    """Its driver died after the experiment's last call: found by `safe`, the run is told
    of the loss and ends FAILED (not DONE)."""
    bench = rig.two_rig(make_rig, tmp_path)
    out = run(
        bench,
        BOTH,
        exp("keeps_both_then_ends"),
        meanwhile=kill_b_when_set(bench, tmp_path),
    )
    check_the_loss_while_making_safe(out, tmp_path)


@linux_only
def test_an_instrument_lost_while_making_safe_fails_a_stopped_run(
    make_rig, tmp_path, run
):
    """The same after a user Stop: FAILED, not ABORTED. The other kept channel stays on."""
    bench = rig.two_rig(make_rig, tmp_path)
    out = run(
        bench,
        BOTH,
        exp("keeps_both_then_holds"),
        meanwhile=kill_b_then_stop(bench, tmp_path),
    )
    check_the_loss_while_making_safe(out, tmp_path)


@pytest.mark.parametrize(
    "experiment, state",
    [
        ("keeps_both_then_holds", RunState.ABORTED),
        ("keeps_both_then_ends", RunState.DONE),
    ],
)
def test_a_stop_while_making_safe_does_not_fail_the_run(
    make_rig, tmp_path, run, monkeypatch, experiment, state
):
    """No loss: a Stop that arrives while the instruments are made safe is refused (False)
    and the outcome stays."""
    from nanoapp_core.runner import Runner

    ask, stops = Runner._ask_safe, []

    def stopping(self, run, name):
        stops.append(self.stop())
        return ask(self, run, name)

    monkeypatch.setattr(Runner, "_ask_safe", stopping)
    bench = rig.two_rig(make_rig, tmp_path)
    meanwhile = stop_when_set(tmp_path) if state is RunState.ABORTED else None
    out = run(bench, BOTH, exp(experiment), meanwhile=meanwhile)
    assert out.result.state is state and out.result.safe
    assert stops and not any(stops)
    assert set(out.result.kept) == {"gate", "drain"} and out.result.kept_zeroed == ()


@linux_only
def test_a_failed_run_still_says_the_channel_it_asked_before_the_loss_is_kept_on(
    make_rig, tmp_path, run, monkeypatch
):
    """The race: gate (a) asked `safe` with failed=False, then drain (b) found lost and
    the run ends FAILED. The gate is still on, and the result says kept on (true); the
    drain, started again after the verdict, is zeroed and named so."""
    lose_b_after_a(monkeypatch)
    bench = rig.two_rig(make_rig, tmp_path)
    out = run(
        bench,
        BOTH,
        exp("keeps_both_then_holds"),
        meanwhile=kill_b_then_stop(bench, tmp_path),
    )
    assert out.result.state is RunState.FAILED
    assert set(out.result.kept) == {"gate"} and gate_at(tmp_path) == 0.5
    assert out.result.kept_zeroed == ("drain",)
    assert filemeter.last(tmp_path / "n")["a"] == 0.0
    logs = out.logs()
    assert any(t.startswith("gate kept on") for t in logs), logs
    assert any(
        t.startswith("Outputs brought to zero:")
        and "drain 0.000 V" in t
        and "gate" not in t
        for t in logs
    ), logs


def test_a_worker_that_dies_records_its_code_so_the_app_words_it(
    make_rig, tmp_path, run
):
    from nanoapp_core import table

    bench = rig.two_rig(make_rig, tmp_path)
    out = run(bench, BOTH, exp("keeps_then_dies"))
    record = table.open_run(out.result.folder).record
    assert record["state"] == "failed"
    assert "ended unexpectedly" in record["error"]  # the sentence stays
    assert record["error_code"] == "worker-exited"
    assert record["error_facts"]["detail"][0] == "3"
