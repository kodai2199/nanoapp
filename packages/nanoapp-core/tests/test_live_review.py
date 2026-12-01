"""What the safety review found: the time between steps, outputs that are not detached,
a zero that never sticks, a close that always ends."""

import importlib.util
import sys
import threading
import time
from pathlib import Path

import pytest
from nanoapp_core import bench
from nanoapp_core import live as live_module
from nanoapp_core.live import BenchRefused

HERE = Path(__file__).resolve().parent


def _load():
    if "live_support" not in sys.modules:
        spec = importlib.util.spec_from_file_location(
            "live_support", HERE / "live_support.py"
        )
        module = importlib.util.module_from_spec(spec)
        sys.modules["live_support"] = module
        spec.loader.exec_module(module)
    return sys.modules["live_support"]


support = _load()
make_rig = support.make_rig
token = support.token
instrument = support.instrument
project = support.project
FULL = support.FULL
SLOW = {"max_voltage": 10.0, "max_step": 0.5, "step_delay": 1.0}


def refused(call, *args):
    with pytest.raises(BenchRefused) as caught:
        call(*args)
    return caught.value.code, caught.value.detail


def volts(rig, name="m1", channel="a"):
    return [v for c, v in rig.voltages(name) if c == channel]


def one_meter(make_rig, tmp_path, roles=None, **kwargs):
    rig = make_rig(
        instruments=[instrument(tmp_path, "m1")],
        roles=roles or project(gate=("m1:a", FULL), drain=("m1:b", FULL)),
        **kwargs,
    ).open()
    rig.connected("m1")
    return rig


def finished(rig, role="gate"):
    return rig.wait_until(
        lambda v: rig.role(role).walk is None, what=f"the walk of {role} to end"
    )


def at_zero(rig, role="gate"):
    return rig.wait_until(
        lambda v: rig.role(role).walk is None and rig.role(role).output == 0.0,
        what=f"{role} at zero",
    )


def record_sets(rig):
    """(clock, role, volts) of every set the bench sends, read from the fake clock."""
    calls = []
    instruments = rig.live.instruments
    real = instruments.request

    def spy(name, method, /, **kwargs):
        if method == "call" and kwargs.get("method") == "set_voltage":
            calls.append((rig.now, kwargs["name"], kwargs["args"][0]))
        return real(name, method, **kwargs)

    instruments.request = spy
    return calls


def spacings(calls, role):
    times = [at for at, name, _ in calls if name == role]
    return [b - a for a, b in zip(times, times[1:])]


# the time between two steps (decision A)


def test_a_flood_of_set_stop_and_wakes_never_shortens_the_step_delay(
    make_rig, tmp_path
):
    rig = one_meter(
        make_rig,
        tmp_path,
        roles=project(gate=("m1:a", SLOW), drain=("m1:b", FULL)),
    )
    calls = record_sets(rig)
    for i in range(120):
        rig.live.set("gate", "5" if i % 3 else "-5")
        if i % 7 == 0:
            rig.live.stop("gate")
        try:
            rig.live.set_limit("drain", "max_voltage", str(5 + i % 5))
        except BenchRefused:
            pass  # drain is walking: refused, as it should be
        rig.live.set("drain", "1")
        time.sleep(0.002)
    # How far the flood's own walks got depends on when the worker thread runs (on a slow system
    # each is replaced before its first step): a last walk of 10 or more steps, from wherever the
    # output stands, makes sure enough steps were sent for the delay between them to mean something.
    rig.live.set("gate", "5")
    rig.wait_until(lambda v: rig.role("gate").walk is None, what="the walk to end")
    sent = [at for at, name, _ in calls if name == "gate"]
    assert len(sent) > 5
    assert all(gap >= 1.0 - 1e-9 for gap in spacings(calls, "gate")), spacings(
        calls, "gate"
    )
    assert all(gap >= 0.0123 - 1e-9 for gap in spacings(calls, "drain"))


def test_the_delay_holds_for_stop_zero_and_close_walks_too(make_rig, tmp_path):
    rig = one_meter(make_rig, tmp_path, roles=project(gate=("m1:a", SLOW)))
    calls = record_sets(rig)
    rig.live.set("gate", "2")
    finished(rig)
    rig.live.stop("gate")
    rig.live.set("gate", "1")
    rig.live.stop("gate")
    finished(rig)
    rig.live.set("gate", "2")
    finished(rig)
    rig.live.zero()
    rig.wait_until(lambda v: v.zero.state == "idle")
    rig.live.set("gate", "1.5")
    finished(rig)
    assert rig.close() == ()
    gaps = spacings(calls, "gate")
    assert len(gaps) >= 12 and all(gap >= 1.0 - 1e-9 for gap in gaps), gaps
    assert volts(rig)[-1] == 0.0


# limits and channels under a walk (decision B)


def test_limits_channels_and_the_rule_are_refused_while_a_role_walks(
    make_rig, tmp_path
):
    rig = one_meter(make_rig, tmp_path)
    rig.waits.hold(2)
    rig.live.set("gate", "5")
    rig.waits.wait_for_steps(2)
    assert refused(rig.live.set_limit, "gate", "max_step", None) == ("busy", "gate")
    assert refused(rig.live.set_limit, "gate", "max_voltage", "1") == ("busy", "gate")
    assert refused(rig.live.bind, "gate", "m1:b")[0] in ("busy", "taken")
    assert refused(rig.live.bind, "gate", None) == ("busy", "gate")
    assert refused(rig.live.warn, "gate") == ("busy", "gate")
    assert refused(rig.live.accept, "gate") == ("busy", "gate")
    assert refused(rig.live.cancel_warning, "gate") == ("busy", "gate")
    rig.live.set_limit("drain", "max_voltage", "4")  # another role: allowed
    rig.waits.release()
    finished(rig)
    assert volts(rig) == [0.5 * i for i in range(1, 11)]  # every step 0.5, none missed
    assert rig.role("gate").limits[1].value == 0.5


def test_a_clear_or_a_lower_maximum_cannot_turn_a_walk_into_a_jump(make_rig, tmp_path):
    rig = one_meter(make_rig, tmp_path)
    rig.waits.hold(3)
    rig.live.set("gate", "6")
    rig.waits.wait_for_steps(3)
    assert refused(rig.live.set_limit, "gate", "max_step", None)[0] == "busy"
    assert refused(rig.live.set_limit, "gate", "max_voltage", "1")[0] == "busy"
    rig.live.stop("gate")  # the stop walk also goes in steps
    rig.waits.release()
    at_zero(rig)
    sent = volts(rig)
    assert all(abs(b - a) <= 0.5 + 1e-9 for a, b in zip([0.0] + sent, sent)), sent
    assert sent[-1] == 0.0


def test_a_maximum_under_the_present_voltage_and_a_clear_are_refused(
    make_rig, tmp_path
):
    rig = one_meter(make_rig, tmp_path)
    rig.live.set("gate", "6")
    finished(rig)
    assert refused(rig.live.set_limit, "gate", "max_voltage", "5") == (
        "below-output",
        6.0,
    )
    assert refused(rig.live.set_limit, "gate", "max_voltage", "5,9")[0] == (
        "below-output"
    )
    assert refused(rig.live.set_limit, "gate", "max_step", None) == (
        "output-not-zero",
        ("gate", 6.0),
    )
    assert refused(rig.live.set_limit, "gate", "step_delay", "") == (
        "output-not-zero",
        ("gate", 6.0),
    )
    saved = bench.load_project(rig.bench_path).roles["gate"].limits
    assert saved == FULL
    rig.live.set_limit("gate", "max_voltage", "6")  # equal is fine
    rig.live.set_limit("gate", "max_voltage", "8")
    rig.live.set_limit("gate", "max_step", "0.25")  # changed, not cleared
    rig.live.stop("gate")
    at_zero(rig)
    rig.live.set_limit("gate", "max_voltage", "1")
    rig.live.set_limit("gate", "max_step", None)  # at zero: allowed


# nothing detaches a channel that is not at zero (decision C)


def test_nothing_detaches_an_output_that_is_not_at_zero(make_rig, tmp_path):
    rig = make_rig(
        instruments=[instrument(tmp_path, "m1"), instrument(tmp_path, "m2")],
        roles=project(gate=("m1:a", FULL), drain=("m2:a", FULL)),
    ).open()
    rig.connected("m1", "m2")
    rig.live.set("gate", "2")
    finished(rig)
    assert rig.role("gate").output == 2.0 and rig.role("drain").output is None
    before = (rig.instruments_path.read_bytes(), rig.bench_path.read_bytes())
    pids = sorted(rig.live.pids())
    want = ("output-not-zero", ("gate", 2.0))
    assert refused(rig.live.disconnect, "m1") == want
    assert refused(rig.live.disconnect) == want
    assert refused(rig.live.remove_instrument, "m1") == want
    assert refused(rig.live.set_address, "m1", str(tmp_path / "elsewhere")) == want
    assert refused(rig.live.bind, "gate", None) == want
    assert refused(rig.live.bind, "gate", "m1:b") == want
    assert refused(rig.live.set_limit, "gate", "step_delay", None) == want
    assert refused(rig.live.pause_live) == want
    assert (rig.instruments_path.read_bytes(), rig.bench_path.read_bytes()) == before
    assert sorted(rig.live.pids()) == pids and rig.role("gate").output == 2.0
    assert support.filemeter.last(tmp_path / "m1")["a"] == 2.0
    rig.live.disconnect("m2")  # the other one is not touched by the rule
    rig.wait_until(lambda v: rig.instrument_view("m2").state == "not connected")
    rig.live.rename_instrument("m1", "smu1")  # a rename keeps the connection
    rig.live.zero()
    rig.wait_until(lambda v: v.zero.state == "idle" and rig.role("gate").output == 0.0)
    rig.live.disconnect("smu1")
    rig.wait_until(lambda v: rig.instrument_view("smu1").state == "not connected")
    assert support.filemeter.last(tmp_path / "m1")["a"] == 0.0


def test_the_output_is_none_until_a_set_and_zero_after_a_stop(make_rig, tmp_path):
    rig = one_meter(make_rig, tmp_path)
    assert rig.role("gate").output is None
    rig.live.set("gate", "1")
    finished(rig)
    assert rig.role("gate").output == 1.0
    rig.live.stop("gate")
    at_zero(rig)
    rig.live.bind("gate", None)  # now allowed
    assert rig.role("gate").output is None


def test_close_still_brings_an_output_to_zero_by_itself(make_rig, tmp_path):
    rig = one_meter(make_rig, tmp_path)
    rig.live.set("gate", "2")
    finished(rig)
    assert rig.close() == ()
    assert support.filemeter.last(tmp_path / "m1")["a"] == 0.0


def test_an_acceptance_does_not_survive_a_remove_and_an_add_of_the_name(
    make_rig, tmp_path
):
    rig = one_meter(make_rig, tmp_path, roles=project(gate="m1:a"))
    rig.live.warn("gate")
    rig.now = 10.0
    rig.live.accept("gate")
    assert rig.role("gate").accepted
    rig.live.remove_instrument("m1")
    rig.live.add_instrument("m1", "file-source-meter", str(tmp_path / "other"))
    assert rig.role("gate").channel == "m1:a" and not rig.role("gate").accepted
    rig.now = 20.0
    rig.live.warn("gate")
    rig.now = 30.0
    rig.live.accept("gate")
    rig.live.set_address("m1", str(tmp_path / "again"))
    assert not rig.role("gate").accepted


def test_warn_after_accept_changes_nothing(make_rig, tmp_path):
    rig = one_meter(make_rig, tmp_path, roles=project(gate="m1:a"))
    rig.live.warn("gate")
    rig.now = 10.0
    rig.live.accept("gate")
    rig.live.warn("gate")
    assert rig.role("gate").accepted and rig.role("gate").warning_remaining is None


# stop is "this channel to zero" (decision E)


def test_stop_without_a_walk_brings_a_channel_away_from_zero_back(make_rig, tmp_path):
    rig = one_meter(make_rig, tmp_path)
    rig.live.set("gate", "2")
    finished(rig)
    rig.live.stop("gate")
    at_zero(rig)
    assert volts(rig) == [0.5, 1.0, 1.5, 2.0, 1.5, 1.0, 0.5, 0.0]
    assert support.filemeter.last(tmp_path / "m1")["b"] == 0.0
    rig.live.stop("gate")  # at zero: nothing
    rig.live.stop("drain")  # never set: nothing
    time.sleep(0.1)
    assert len(volts(rig)) == 8 and volts(rig, channel="b") == []


# a zero never stays "running" (decision D)


def test_a_zero_ends_when_the_instrument_is_lost_in_the_middle(make_rig, tmp_path):
    rig = one_meter(make_rig, tmp_path, roles=project(gate=("m1:a", FULL)))
    rig.live.set("gate", "3")
    finished(rig)
    rig.waits.hold(rig.waits.steps + 2)
    rig.live.zero()
    rig.waits.wait_for_steps(rig.waits.steps + 2)
    support.kill(rig.live.pids()[0])
    rig.wait_until(lambda v: rig.instrument_view("m1").state == "not responding")
    rig.waits.release()
    view = rig.wait_until(lambda v: v.zero.state != "running", what="the zero to end")
    assert view.zero.state == "failed"
    assert view.zero.not_safe[0].role == "gate" and view.zero.not_safe[0].value > 0
    assert refused(rig.live.set, "gate", "1")[0] == "not-connected"


def test_zero_and_actions_are_refused_while_zeroing_and_set_cannot_slip_in(
    make_rig, tmp_path
):
    rig = one_meter(make_rig, tmp_path)
    rig.live.set("gate", "2")
    finished(rig)
    rig.waits.hold(rig.waits.steps + 1)
    rig.live.zero()
    rig.waits.wait_for_steps(rig.waits.steps + 1)
    assert refused(rig.live.set, "gate", "5") == ("busy", "gate")
    assert refused(rig.live.set_limit, "gate", "max_step", "1") == ("busy", "zeroing")
    assert refused(rig.live.bind, "gate", None) == ("busy", "zeroing")
    assert refused(rig.live.warn, "gate")[0] in ("busy", "limits-set")
    rig.waits.release()
    rig.wait_until(lambda v: v.zero.state == "idle")
    assert volts(rig)[-1] == 0.0 and max(volts(rig)) == 2.0


# a thread that meets an unexpected error (decision G)


def test_an_unexpected_error_in_an_instrument_thread_is_shown_and_can_be_tried_again(
    make_rig, tmp_path, monkeypatch, capfd
):
    rig = make_rig(
        instruments=[instrument(tmp_path, "m1")],
        roles=project(gate=("m1:a", FULL)),
    )
    real = live_module.LiveBench._rebind
    calls = []

    def boom(self, *args):
        calls.append(1)
        if len(calls) == 1:
            raise TypeError("boom")
        return real(self, *args)

    monkeypatch.setattr(live_module.LiveBench, "_rebind", boom)
    rig.open()
    view = rig.wait_until(
        lambda v: rig.instrument_view("m1").state == "not responding",
        what="the instrument to be marked",
    )
    assert "boom" in rig.instrument_view("m1").reason
    assert ("thread-failed", ("m1", "TypeError: boom")) in [
        (p.code, p.detail) for p in view.problems
    ]
    assert not view.ready and view.next == "connect"
    assert "TypeError: boom" in capfd.readouterr().err  # logged
    (agent,) = rig.live._agents.values()
    assert agent.thread.is_alive()
    rig.live.zero()  # does not hang on the broken instrument
    rig.wait_until(lambda v: v.zero.state != "running", what="the zero to end")
    rig.live.connect("m1")
    view = rig.wait_until(lambda v: v.ready, what="the second try")
    assert view.problems == () and rig.instrument_view("m1").state == "connected"


# readings (findings 14 and 15)


def test_readings_are_cleared_when_a_role_moves_to_another_channel(make_rig, tmp_path):
    (tmp_path / "m1").mkdir()
    for channel, volts_ in (("a", 1.0), ("b", 2.0)):
        with open(tmp_path / "m1" / "voltages.jsonl", "a", encoding="utf-8") as file:
            file.write(f'{{"channel": "{channel}", "volts": {volts_}}}\n')
    rig = one_meter(make_rig, tmp_path, roles=project(gate=("m1:a", FULL)))
    rig.wait_until(lambda v: rig.role("gate").readings[0].value == 1.0)
    rig.live.bind("gate", "m1:b")
    assert rig.role("gate").readings[0].value is None
    rig.wait_until(lambda v: rig.role("gate").readings[0].value == 2.0)


def test_the_other_channels_keep_reading_while_one_walks(make_rig, tmp_path):
    rig = one_meter(make_rig, tmp_path)
    rig.wait_until(lambda v: rig.role("drain").readings[0].value is not None)
    rig.waits.hold(2)
    rig.live.set("gate", "5")
    rig.waits.wait_for_steps(2)
    with open(tmp_path / "m1" / "voltages.jsonl", "a", encoding="utf-8") as file:
        file.write('{"channel": "b", "volts": 3.0}\n')
    rig.waits.release()
    rig.wait_until(lambda v: rig.role("drain").readings[0].value == 3.0)
    finished(rig)


# close (decision G)


def test_close_twice_and_from_several_threads_gives_one_answer(make_rig, tmp_path):
    rig = one_meter(make_rig, tmp_path)
    rig.live.set("gate", "1")
    finished(rig)
    answers = []
    threads = [
        threading.Thread(target=lambda: answers.append(rig.live.close(timeout=20)))
        for _ in range(4)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(30)
        assert not thread.is_alive()
    assert len(answers) == 4 and all(a == () for a in answers)
    assert rig.live.close() == ()


def test_close_from_inside_on_change_does_not_deadlock(make_rig, tmp_path):
    answers = []
    holder = []

    def on_change(parts):
        if holder and not answers:
            answers.append(holder[0].live.close(timeout=10))

    rig = make_rig(
        instruments=[instrument(tmp_path, "m1")],
        roles=project(gate=("m1:a", FULL)),
        on_change=on_change,
    )
    holder.append(rig)
    rig.open()
    deadline = time.monotonic() + support.WAIT
    while not answers and time.monotonic() < deadline:
        time.sleep(0.05)
    assert answers == [()]
    assert rig.live.close() == ()


def test_a_close_that_raised_raises_the_same_error_on_every_later_call(
    make_rig, tmp_path, monkeypatch
):
    rig = one_meter(make_rig, tmp_path)
    rig.live.set("gate", "1")
    finished(rig)
    boom = RuntimeError("the close broke")

    def broken(deadline):
        raise boom

    monkeypatch.setattr(rig.live, "_shutdown", broken)
    for _ in range(3):
        with pytest.raises(RuntimeError) as caught:
            rig.live.close(timeout=5)
        assert caught.value is boom
    monkeypatch.undo()
    rig.live._shutdown(time.monotonic() + 20)


def test_a_second_close_that_times_out_does_not_say_all_is_safe(
    make_rig, tmp_path, monkeypatch
):
    rig = one_meter(make_rig, tmp_path)
    rig.live.set("gate", "1")
    finished(rig)
    inside, release = threading.Event(), threading.Event()
    real = rig.live._shutdown

    def slow(deadline):
        inside.set()
        assert release.wait(support.WAIT)
        return real(time.monotonic() + 20)

    monkeypatch.setattr(rig.live, "_shutdown", slow)
    first = []
    thread = threading.Thread(target=lambda: first.append(rig.live.close(timeout=20)))
    thread.start()
    assert inside.wait(support.WAIT)
    answer = rig.live.close(timeout=0.2)  # the first is still shutting down
    assert [(e.reason) for e in answer] == ["close-still-running"]
    assert answer != ()
    release.set()
    thread.join(support.WAIT)
    assert not thread.is_alive() and first == [()]
    assert rig.live.close() == ()  # once it is over, everyone gets the real answer


@pytest.mark.parametrize("signal", [KeyboardInterrupt, SystemExit])
def test_a_ctrl_c_in_the_close_propagates_once_and_is_not_replayed(
    make_rig, tmp_path, monkeypatch, signal
):
    rig = one_meter(make_rig, tmp_path)
    rig.live.set("gate", "1")
    finished(rig)

    def interrupted(deadline):
        raise signal()

    monkeypatch.setattr(rig.live, "_shutdown", interrupted)
    with pytest.raises(signal):
        rig.live.close(timeout=5)
    for _ in range(2):  # a later close (a cleanup, an atexit) is not interrupted
        answer = rig.live.close(timeout=5)
        assert [e.reason for e in answer] == ["close-failed"]
    monkeypatch.undo()
    rig.live._shutdown(time.monotonic() + 20)


def test_close_during_open_waits_for_it_and_open_after_close_is_refused(
    make_rig, tmp_path, monkeypatch
):
    gate, entered = threading.Event(), threading.Event()
    real = live_module.search_module.drivers

    def slow(*args, **kwargs):
        entered.set()
        assert gate.wait(support.WAIT)
        return real(*args, **kwargs)

    monkeypatch.setattr(live_module.search_module, "drivers", slow)
    rig = make_rig(instruments=[instrument(tmp_path, "m1")], roles=project())
    opener = threading.Thread(target=rig.live.open)
    opener.start()
    assert entered.wait(support.WAIT)
    answers = []
    closer = threading.Thread(target=lambda: answers.append(rig.live.close(timeout=20)))
    closer.start()
    time.sleep(0.1)
    assert answers == []  # it waits for the open to end
    gate.set()
    closer.join(30)
    opener.join(30)
    assert answers == [()] and not closer.is_alive()
    with pytest.raises(RuntimeError):
        rig.live.open()
    assert rig.live.pids() == []


def test_close_that_was_never_opened_and_open_after_close(make_rig):
    rig = make_rig()
    assert rig.live.close() == ()
    with pytest.raises(RuntimeError):
        rig.live.open()


def test_close_ends_within_its_timeout_even_when_a_driver_hangs(make_rig, tmp_path):
    rig = make_rig(
        instruments=[instrument(tmp_path, "m1", call_timeout=60.0)],
        roles=project(gate=("m1:a", FULL)),
        waits=support.Waits(ticks="none"),
    ).open()
    rig.connected("m1")
    rig.live.set("gate", "1")
    finished(rig)
    support.filemeter.set_flags(tmp_path / "m1", hang=["set_voltage"])
    start = time.monotonic()
    report = rig.close(timeout=1.5)
    took = time.monotonic() - start
    assert took < 10, took
    assert [(n.role, n.channel) for n in report] == [("gate", "m1:a")]
    assert report[0].value == 1.0
    assert rig.live.pids() == []
