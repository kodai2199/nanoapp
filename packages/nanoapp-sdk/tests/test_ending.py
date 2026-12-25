"""M6.4 F8: how a run ends an instrument: walk to zero, or keep it on, and say what is kept."""

import io
import math
import threading
from types import SimpleNamespace

import pytest

from nanoapp_sdk.wire import Connect, Call, RunBegin, RunEnd, Safe
from nanoapp_sdk import Role, Roles, driver, experiment, kinds, testing
from nanoapp_sdk.transport import driver_dispatch
from nanoapp_sdk.transport.supervision import Closing
from nanoapp_sdk.transport.driver_dispatch import _DriverWorker
from sdk_support import refused_parameter as refused


class DC(kinds.Kind):
    methods = ("set_level", "level", "park")
    setting = ("level", "V", "set_level")
    level = "level"
    at_end = ("zero", "keep")
    safe = "park"


class Sine(kinds.Kind):
    methods = ("set_frequency", "read_frequency")
    setting = ("frequency", "Hz", "set_frequency")
    level = "read_frequency"
    at_end = ("keep",)


class Plain(kinds.Kind):
    methods = ("read",)


@driver(name="Rack", channels=("c1", "c2"))
class Rack(DC):
    def __init__(self):
        self.levels = {"c1": 0.0, "c2": 0.0}
        self.parked = []
        self.reads = []

    def connect(self, address=None):
        pass

    def set_level(self, channel, volts):
        self.levels[channel] = volts

    def level(self, channel):
        self.reads.append(channel)
        return self.levels[channel]

    def park(self, channel):
        self.parked.append(channel)


@driver(name="Gen", channels=("g",))
class Gen(Sine):
    def __init__(self):
        self.frequency = None

    def connect(self, address=None):
        pass

    def set_frequency(self, channel, hertz):
        self.frequency = hertz

    def read_frequency(self, channel):
        return self.frequency or 0.0


@driver(name="Reader", channels=("r",))
class Reader(Plain):
    def connect(self, address=None):
        pass

    def read(self, channel):
        return 1.0


@experiment(name="Two", columns={"n": ""})
def two(run, sources: list[DC] = Roles(min=1, max=2)):
    for source, level in zip(sources, (1.0, 2.0)):
        source.set_level(level)
    run.emit(n=1)


@experiment(name="Kept", columns={"n": ""})
def kept(run, out: DC = Role(at_end=("keep", "zero"))):
    out.set_level(1.5)
    run.emit(n=1)


# --- the engine (testing.start) ---------------------------------------------------------------


def test_the_default_at_end_is_the_roles_first_and_zero_walks_back():
    rack = Rack()
    result = testing.start(two, roles={"sources": [(rack, "c1"), (rack, "c2")]}).wait()
    assert result.state == "done" and rack.levels == {"c1": 0.0, "c2": 0.0}
    assert rack.parked == ["c1", "c2"]
    assert result.kept == {}


def test_a_role_whose_first_at_end_is_keep_leaves_the_channel_and_reports_it():
    rack = Rack()
    result = testing.start(kept, roles={"out": (rack, "c1")}).wait()
    assert result.state == "done"
    assert rack.levels["c1"] == 1.5 and rack.parked == []
    assert result.kept == {"out": {"value": 1.5, "unit": "V"}}


def test_at_end_chooses_per_role_or_per_item():
    rack = Rack()
    roles = {"sources": [(rack, "c1"), (rack, "c2")]}
    result = testing.start(two, roles=roles, at_end={"sources[1]": "keep"}).wait()
    assert rack.levels == {"c1": 0.0, "c2": 2.0}
    assert result.kept == {"sources[1]": {"value": 2.0, "unit": "V"}}
    rack = Rack()
    roles = {"sources": [(rack, "c1"), (rack, "c2")]}
    result = testing.start(two, roles=roles, at_end={"sources": "keep"}).wait()
    assert rack.levels == {"c1": 1.0, "c2": 2.0}
    assert sorted(result.kept) == ["sources[0]", "sources[1]"]
    rack = Rack()
    result = testing.start(
        kept, roles={"out": (rack, "c1")}, at_end={"out": "zero"}
    ).wait()
    assert rack.levels["c1"] == 0.0 and result.kept == {}


def test_an_at_end_the_role_does_not_allow_is_refused_naming_the_item():
    rack = Rack()
    text = refused(
        lambda: testing.start(
            kept,
            roles={"out": (rack, "c1")},
            at_end={"out": "park"},
        ).wait()
    )
    assert "out" in text and "park" in text

    @experiment(name="Zeroed", columns={"n": ""})
    def zeroed(run, out: DC = Role(at_end=("zero",))):
        pass

    text = refused(
        lambda: testing.start(
            zeroed, roles={"out": (rack, "c1")}, at_end={"out": "keep"}
        ).wait()
    )
    assert "'out'" in text and "keep" in text
    assert "ghost" in refused(
        lambda: testing.start(
            two, roles={"sources": [(rack, "c1")]}, at_end={"ghost": "keep"}
        ).wait()
    )


def test_a_kept_channel_never_set_is_read_with_the_kinds_level():
    rack = Rack()
    rack.levels["c1"] = 0.75

    @experiment(name="Look", columns={"n": ""})
    def look(run, out: DC = Role(at_end=("keep",))):
        run.emit(n=1)

    result = testing.start(look, roles={"out": (rack, "c1")}).wait()
    assert result.kept == {"out": {"value": 0.75, "unit": "V"}}
    assert rack.reads == ["c1"]


def test_a_keep_only_kind_reports_what_the_run_set_and_otherwise_its_read_back():
    gen = Gen()

    @experiment(name="Tone", columns={"n": ""})
    def tone(run, out: Sine):
        out.set_frequency(1000.0)

    result = testing.start(tone, roles={"out": (gen, "g")}).wait()
    assert result.kept == {"out": {"value": 1000.0, "unit": "Hz"}}
    assert gen.frequency == 1000.0

    @experiment(name="Silent", columns={"n": ""})
    def silent(run, out: Sine):
        pass

    result = testing.start(silent, roles={"out": (Gen(), "g")}).wait()
    assert result.kept == {"out": {"value": 0.0, "unit": "Hz"}}


# --- the driver worker -----------------------------------------------------------------------


def worker(cls):
    made = _DriverWorker("m:Drv", cls, io.BytesIO(), io.BytesIO())
    made.send = lambda message: None
    made._connect(Connect(address="x", lock=None))
    return made


def item(name, kind="DC", channel="c1", **extra):
    return {"name": name, "channel": channel, "kind": kind, "limits": {}} | extra


def call(made, name, method, *args, run=1):
    return made._call(
        Call.from_json({"run": run, "name": name, "method": method, "args": list(args)})
    )


def test_safe_keeps_what_the_binding_says_and_reports_it():
    made = worker(Rack)
    made._begin(
        RunBegin.from_json(
            {
                "run": 1,
                "bindings": [
                    item("a"),
                    item("b", channel="c2", at_end="keep"),
                ],
            }
        )
    )
    call(made, "a", "set_level", 1.0)
    call(made, "b", "set_level", 2.0)
    reply = made._safe(Safe.from_json({"run": 1}))
    rack = made._driver
    assert reply == {
        "results": {"a": None, "b": None},
        "kept": {"b": {"value": 2.0, "unit": "V"}},
        "left": {"a": 0.0},
    }
    assert rack.levels == {"c1": 0.0, "c2": 2.0} and rack.parked == ["c1"]


def test_a_reply_without_a_keep_has_no_kept_key():
    made = worker(Rack)
    made._begin(RunBegin.from_json({"run": 1, "bindings": [item("a")]}))
    assert made._safe(Safe.from_json({"run": 1})) == {
        "results": {"a": None},
        "left": {"a": 0.0},
    }


def test_the_end_of_input_makes_a_kept_channel_safe_too(monkeypatch, capsys):
    # only the core remembers a kept channel, and at the end of input the core is gone
    monkeypatch.setattr(driver_dispatch, "_exit", lambda code: None)
    made = worker(Rack)
    made._begin(
        RunBegin.from_json(
            {"run": 1, "bindings": [item("a"), item("b", channel="c2", at_end="keep")]}
        )
    )
    call(made, "a", "set_level", 1.0)
    call(made, "b", "set_level", 2.0)
    made._end_of_input()
    assert made._driver.levels == {"c1": 0.0, "c2": 0.0}
    assert "'b'" in capsys.readouterr().err


class _DeadPipe(io.TextIOBase):
    """A stderr whose reader is gone, as when the process that started the worker died."""

    def write(self, text):
        raise BrokenPipeError(32, "Broken pipe")


def test_the_end_of_input_makes_a_kept_channel_safe_with_stderr_gone(monkeypatch):
    # the owner died: its pipes close together, and the complaint must not stop the walk
    monkeypatch.setattr(driver_dispatch, "_exit", lambda code: None)
    monkeypatch.setattr(driver_dispatch.sys, "stderr", _DeadPipe())
    made = worker(Rack)
    made._begin(
        RunBegin.from_json(
            {"run": 1, "bindings": [item("b", channel="c2", at_end="keep")]}
        )
    )
    call(made, "b", "set_level", 2.0)
    made._end_of_input()
    assert made._driver.levels == {"c1": 0.0, "c2": 0.0}


# --- where a channel made safe is: ``left`` -----------------------------------------------


def test_an_ammeter_that_zeroes_inside_the_driver_is_left_at_zero():
    made = worker(testing.SimSourceMeter)
    begin = item("a", "DCMeter", "a", limits={"max_step": 0.1, "step_delay": 0.0})
    made._begin(RunBegin.from_json({"run": 1, "bindings": [begin]}))
    made._driver.set_voltage("a", 0.5)  # kept from a run before
    call(made, "a", "start_meter", "ammeter", 1.0)
    assert made._driver.voltages["a"] == 0.0
    assert made._safe(Safe.from_json({"run": 1}))["left"] == {"a": 0.0}


def meter(kind="SourceMeter", limits=None, **extra):
    """A worker on the simulated meter with a run begun on channel ``a``, and what the
    driver was asked, in order."""
    made = worker(testing.SimSourceMeter)
    asked, sim = [], made._driver
    for name in ("set_current_limit", "measure_voltage", "set_voltage"):
        real = getattr(sim, name)

        def noting(*args, name=name, real=real):
            asked.append(name)
            return real(*args)

        setattr(sim, name, noting)
    bound = item("a", kind, "a", limits=limits or {}, **extra)
    made._begin(RunBegin.from_json({"run": 1, "bindings": [bound]}))
    return made, sim, asked


def fails(*args):
    raise OSError("VISA timeout")


def safe_of(made):
    return made._safe(Safe.from_json({"run": 1}))


@pytest.mark.parametrize("mode", ["voltmeter", "as_is", None])
def test_a_channel_the_run_never_set_has_no_entry_in_left(mode):
    made, _sim, _asked = meter("DCMeter")
    if mode:
        call(made, "a", "start_meter", mode, 1.0)
    assert "left" not in safe_of(made)


@pytest.mark.parametrize("raised", [False, True])
def test_a_meter_the_author_set_ends_at_zero_or_not_safe(raised):
    made, sim, _asked = meter("DCMeter")
    call(made, "a", "set_voltage", 0.1)
    if raised:
        sim.set_voltage = fails
        with pytest.raises(OSError):
            call(made, "a", "set_voltage", 0.2)
    reply = safe_of(made)
    if raised:  # the walk to zero cannot be sent either: said, nothing believed
        assert reply["results"]["a"] == "VISA timeout" and "left" not in reply
    else:
        assert reply["left"] == {"a": 0.0}


def test_a_make_safe_that_raises_says_nothing_about_left():
    made, sim, _asked = meter()
    call(made, "a", "set_voltage", 1.0)
    sim.set_voltage = fails
    reply = safe_of(made)
    assert reply["results"]["a"] == "VISA timeout" and "left" not in reply


@pytest.mark.parametrize("raised", [False, True])
def test_a_keep_only_channel_is_left_at_the_last_set_value(raised):
    made = worker(Gen)
    made._begin(RunBegin.from_json({"run": 1, "bindings": [item("a", "Sine", "g")]}))
    call(made, "a", "set_frequency", 10.0)
    if raised:
        made._driver.set_frequency = fails
        with pytest.raises(OSError):
            call(made, "a", "set_frequency", 20.0)
    reply = made._safe(Safe.from_json({"run": 1, "failed": raised}))
    shown = reply["left"]["a"] if raised else reply["kept"]["a"]["value"]
    assert shown == (None if raised else 10.0)


def test_a_new_run_reads_and_remembers_no_doubt_of_the_last():
    made, sim, asked = meter()
    real, sim.set_voltage = sim.set_voltage, fails
    with pytest.raises(OSError):
        call(made, "a", "set_voltage", 1.0)
    made._end(RunEnd.from_json({"run": 1}))
    sim.set_voltage = real
    made._begin(
        RunBegin.from_json({"run": 2, "bindings": [item("a", "SourceMeter", "a")]})
    )
    asked.clear()
    call(made, "a", "set_voltage", 0.5, run=2)
    assert asked == ["set_current_limit", "measure_voltage", "set_voltage"]


# --- ``_look``: a walk the core takes starts as a new run's does ---------------------------


def test_a_look_sends_the_current_limit_again_and_reads():
    made, sim, asked = meter()
    call(made, "a", "set_voltage", 1.0)
    sim.voltages["a"] = 0.25  # touched at the panel
    asked.clear()
    assert call(made, "a", "_look") == {"value": 0.25}
    assert asked == ["set_current_limit", "measure_voltage"]
    call(made, "a", "set_voltage", 0.25)
    assert asked[2:] == ["set_voltage"]  # held: not read again


def test_a_look_refused_at_first_touch_sends_nothing_and_holds_what_it_held():
    made, sim, asked = meter()
    call(made, "a", "set_voltage", 1.0)
    real, sim.set_current_limit = sim.set_current_limit, fails
    asked.clear()
    with pytest.raises(OSError):
        call(made, "a", "_look")
    assert asked == []
    sim.set_current_limit = real
    call(made, "a", "set_voltage", 1.0)
    assert asked == ["set_current_limit", "set_voltage"]  # held: not read again


def test_a_look_at_a_channel_never_set_is_held():
    made, _sim, asked = meter()
    call(made, "a", "_look")
    call(made, "a", "set_voltage", 0.5)
    assert asked == ["set_current_limit", "measure_voltage", "set_voltage"]


@pytest.mark.parametrize("held", ["set", "never", "doubt"])
@pytest.mark.parametrize("answer", ["raises", "nan"])
def test_a_look_that_cannot_read(held, answer):
    made, sim, _asked = meter()
    if held != "never":
        call(made, "a", "set_voltage", 1.0)
    if held == "doubt":
        real, sim.set_voltage = sim.set_voltage, fails
        with pytest.raises(OSError):
            call(made, "a", "set_voltage", 2.0)
        sim.set_voltage = real
    sim.measure_voltage = fails if answer == "raises" else lambda channel: math.nan
    if held == "set":
        assert call(made, "a", "_look") == {"value": 1.0}
    elif answer == "raises":
        with pytest.raises(OSError):
            call(made, "a", "_look")
    else:
        assert math.isnan(call(made, "a", "_look")["value"])


@pytest.mark.parametrize("read", [True, False])
@pytest.mark.parametrize("answers", [[30.0], [OSError, 30.0], [None, 30.0]])
def test_a_look_for_a_set_asks_the_programmed_level(read, answers):
    made, sim, _asked = meter()
    call(made, "a", "set_voltage", 1.0)
    sim.measure_voltage = (lambda channel: 0.0) if read else fails  # 0.0: a short
    left = list(answers)

    def programmed(channel):
        answer = left.pop(0)
        return fails() if answer is OSError else answer

    sim._programmed_level = programmed
    # asked again only after a reading came back, and only when the question raised
    level = 30.0 if answers == [30.0] or (read and answers[0] is OSError) else None
    # 30 V is over the bound: answered all the same, for the core to refuse
    assert call(made, "a", "_look") == {"value": level or (0.0 if read else 1.0)}


def test_a_zero_that_cannot_be_read_is_sent_and_not_taken_for_done():
    made, sim, _asked = meter()
    call(made, "a", "set_voltage", 0.0)
    sim.voltages["a"] = 3.0  # at the panel
    sim.measure_voltage = fails
    with pytest.raises(OSError):
        call(made, "a", "_look", True)
    assert sim.voltages["a"] == 0.0


def test_a_stop_in_doubt_with_no_reading_goes_to_zero():
    made, sim, _asked = meter()
    call(made, "a", "set_voltage", 1.0)
    real, sim.set_voltage = sim.set_voltage, fails
    with pytest.raises(OSError):
        call(made, "a", "set_voltage", 1.2)
    sim.set_voltage, sim.measure_voltage = real, fails
    with pytest.raises(OSError):
        call(made, "a", "_look", True)
    assert sim.voltages["a"] == 0.0


def test_a_reading_of_zero_is_no_level():
    made, sim, _asked = meter()
    call(made, "a", "set_voltage", 1.0)
    real, sent = sim.set_voltage, []
    sim.measure_voltage = lambda channel: 0.0  # a shorted device
    call(made, "a", "measure_voltage")
    sim.set_voltage = lambda channel, volts: (sent.append(volts), real(channel, volts))
    call(made, "a", "set_voltage", 1.2)
    assert min(sent) > 1.0


def test_a_look_asks_again_after_one_lost_reply():
    made, sim, _asked = meter()
    call(made, "a", "set_voltage", 1.0)
    sim.voltages["a"] = 0.0  # power cycled
    real, lost = sim.measure_voltage, []

    def lose_one(channel):
        if not lost:
            lost.append(channel)
            raise OSError("no reply")
        return real(channel)

    sim.measure_voltage = lose_one
    assert call(made, "a", "_look") == {"value": 0.0}


@pytest.mark.parametrize("stuck", [False, True])
def test_the_end_of_input_lets_a_slow_walk_finish_but_not_a_stuck_call(
    monkeypatch, stuck
):
    left, later = threading.Event(), []
    monkeypatch.setattr(driver_dispatch, "_exit", later.append)
    limits = {"max_step": 0.25, "step_delay": 0.2, "max_voltage": 20.0}
    made, sim, _asked = meter(limits=limits)
    sim.voltages["a"] = 2.0  # eight steps: longer than the last resort
    if stuck:
        sim.set_voltage = lambda *args: left.wait(5)
    with monkeypatch.context() as patched:
        patched.setattr(driver_dispatch, "_LAST_RESORT", 1.0)
        patched.setattr(driver_dispatch, "_exit", lambda code: left.set())
        made._end_of_input()
        assert left.is_set() == stuck
    assert stuck or sim.voltages["a"] == 0.0
    # it still watches the process leave, by what was set when it began: here, the test's
    assert left.wait(5) and not later


@pytest.mark.parametrize("kind", ["SourceMeter", "DCMeter"])
def test_a_call_given_up_that_returns_late_is_made_safe_again(monkeypatch, kind):
    monkeypatch.setattr(driver_dispatch, "_exit", lambda code: None)
    monkeypatch.setattr(driver_dispatch, "_QUIET_WAIT", 0.2)
    made, sim, _asked = meter(kind, limits={"max_step": 0.25})
    stuck, walked, real = threading.Event(), threading.Event(), sim.set_voltage

    def slow(channel, volts):
        if volts:  # the level of the run: applied only after the takeover's walk
            stuck.set()
            walked.wait(5)
        real(channel, volts)
        walked.set()

    sim.set_voltage = slow

    def late():
        with pytest.raises(RuntimeError, match="given up"):
            call(made, "a", "set_voltage", 0.25)

    thread = threading.Thread(target=late, daemon=True)
    thread.start()
    assert stuck.wait(5)
    made._end_of_input()
    thread.join(5)
    assert [volts for _, volts in sim.history] == [0.0, 0.25, 0.0]


def test_the_simulated_meter_keeps_what_it_must_undo_until_it_is_undone():
    sim = testing.SimSourceMeter()
    sim.start_meter("a", "ammeter", 1e-3)
    sim.set_voltage("a", 0.5)

    def broken(start, target, send):
        raise OSError("no reply")

    sim._meter_walker("a", broken)
    with pytest.raises(OSError):
        sim.end_meter("a")
    sim._meter_walker("a", lambda start, target, send: send(target))
    sim.end_meter("a")
    assert sim.voltages["a"] == 0.0


def test_a_frozen_process_does_not_count_the_freeze_as_silence(monkeypatch):
    clock, pieces, gone = [0.0], [], threading.Event()

    def sleep(seconds):
        clock[0] += seconds if pieces else 1000 * seconds  # frozen through the first
        pieces.append(seconds)

    class Slow:
        def connect(self, address):
            pass

        def disconnect(self):
            gone.wait(5)  # still busy while the last resort counts

    made = worker(Slow)
    fake = SimpleNamespace(monotonic=lambda: clock[0], sleep=sleep)
    monkeypatch.setattr(driver_dispatch, "time", fake)
    monkeypatch.setattr(driver_dispatch, "_exit", lambda code: gone.set())
    made._end_of_input()
    assert gone.is_set() and len(pieces) == driver_dispatch._LAST_RESORT
    assert max(pieces) <= 1.0


def test_a_closed_input_ends_the_wait_for_the_lock(monkeypatch):
    waiting, seen, raised = threading.Event(), [], []

    def held(path):
        waiting.set()

    monkeypatch.setattr(driver_dispatch, "lock_file", held)

    class Never:
        def connect(self, address):
            seen.append(address)

    made = _DriverWorker("m:Drv", Never, io.BytesIO(), io.BytesIO())

    def connect():
        try:
            made._connect(Connect(address="x", lock="somewhere"))
        except Closing as error:
            raised.append(error)

    thread = threading.Thread(target=connect, daemon=True)
    thread.start()
    assert waiting.wait(5)
    made._input_closed()
    thread.join(5)
    assert raised and seen == []
