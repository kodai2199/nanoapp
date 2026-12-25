"""What each call sends and says, by what the worker knows of the channel and what the
instrument is."""

import contextlib
import io
import threading
from random import Random

import pytest

from nanoapp_sdk import LimitError, experiment, testing
from nanoapp_sdk.transport import driver_dispatch
from nanoapp_sdk.transport.driver_dispatch import _DriverWorker
from nanoapp_sdk.wire import Call, RunBegin, Safe

from keithley.kinds import DCMeter

MODELS = ("2400", "2612")
CHANNEL = {"2400": "out", "2612": "a"}
# the writes that move an output, by either language
TOKENS = {
    ":OUTP OFF": "off",
    ":OUTP ON": "on",
    ":SOUR:FUNC VOLT": "volts",
    ":SOUR:FUNC CURR": "amps",
    ":SOUR:VOLT:LEV ": "v ",
    "smua.source.output = smua.OUTPUT_OFF": "off",
    "smua.source.output = smua.OUTPUT_ON": "on",
    "smua.source.func = smua.OUTPUT_DCVOLTS": "volts",
    "smua.source.func = smua.OUTPUT_DCAMPS": "amps",
    "smua.source.levelv = ": "v ",
}
INSTRUMENT = {  # output, source function, current level
    "off": (False, "VOLT", 0.0),
    "off, current function": (False, "CURR", 1e-3),
    "off, 0 A": (False, "CURR", 0.0),
    "0 A": (True, "CURR", 0.0),
    "current": (True, "CURR", 1e-3),
    "voltage": (True, "VOLT", 0.0),
}


@pytest.fixture(autouse=True)
def no_idle_threads(monkeypatch):
    """Nothing pauses or sends a notice here, and no worker is closed: thousands of threads."""
    monkeypatch.setattr(_DriverWorker, "_act_loop", lambda self: None)
    monkeypatch.setattr(driver_dispatch._Watcher, "start", lambda self: None)


def break_once(meter, name):
    """The next call of ``name`` raises."""
    real = getattr(meter, name)

    def broken(*args):
        setattr(meter, name, real)
        raise OSError("no reply")

    setattr(meter, name, broken)


STEPS = {"max_step": 0.5, "max_voltage": 20.0}


def press(meter, channel, target=0.0, kind="DCMeter", stop=False, **limits):
    """Zero, a hand set, or Stop (and a set to 0), as the app presses it, through the
    driver's worker: look, walk in steps, and ``safe`` after a Zero only. The walk's error
    (or None) and what ``safe`` says of the channel."""
    if kind == "SourceMeter":
        limits = {"current_limit": 1e-6, **limits}
    binding = {"name": "m", "channel": channel, "kind": kind, "limits": limits}
    worker, bound = getattr(meter, "live", (None, None))
    if bound != binding:  # the app keeps one run begun from press to press
        worker = _DriverWorker("x:y", lambda: meter, io.BytesIO(), io.BytesIO())
        worker._connected = True
        worker._begin(RunBegin.from_json({"run": 1, "bindings": [binding]}))
        meter.live = worker, binding

    def call(method, *args):
        message = {"run": 1, "name": "m", "method": method, "args": list(args)}
        return worker._call(Call.from_json(message))["value"]

    failed = None
    try:
        level, step = call("_look", target == 0.0), limits.get("max_step", 1e9)
        while level != target:
            level += max(-step, min(step, target - level))
            call("set_voltage", level)
    except Exception as error:
        failed = str(error)
    said = None
    if target == 0.0 and not stop:
        said = worker._safe(Safe.from_json({"run": 1}))["results"]["m"]
    return failed, said


def known(meter, channel, knowledge):
    """Bring the worker to what it knows of the channel."""
    if knowledge in ("metered", "put back", "failed"):
        meter.start_meter(channel, "voltmeter", 5.0)
    if knowledge == "put back":
        meter.end_meter(channel)
    if knowledge == "failed":
        break_once(meter, "_output_off")
        with pytest.raises(OSError):
            meter.end_meter(channel)
    if knowledge == "source":
        meter.set_current_limit(channel, 1e-3)
        meter.set_voltage(channel, 1.0)


def tokens(writes):
    found = []
    for line in writes:
        for command, token in TOKENS.items():
            if line.startswith(command):
                found.append(token + line[len(command) :])
    return found


METERED = ["off", "volts"]  # a voltmeter the run switched on, put back
LIVE = "sourcing current: nothing was changed; switch it off at the instrument"
METER = "is a meter in this run"
ONCE = "already a source or a meter"
NOT_OFF = "Switch the output off before using it as a voltmeter"
# a set on a channel whose function the worker has not seen: it looks first
UNSEEN = {
    "set_voltage 0.5": {
        "off": ["v 0.5", "on"],
        # switched on as it is, it would source the current left in it
        "off, current function": ["volts", "v 0.5", "on"],
        "off, 0 A": ["volts", "v 0.5", "on"],
        "0 A": LIVE,
        "current": LIVE,
        "voltage": ["v 0.5"],
    },
    "set_voltage 0": {
        "off": ["v 0"],
        "off, current function": [],  # nothing is out: it stays a current source
        "off, 0 A": [],
        "0 A": LIVE,
        "current": LIVE,
        "voltage": ["v 0"],
    },
}
CONFIGURE = {
    "off": ["volts"],
    "off, current function": [],  # configured when a level is asked of it
    "off, 0 A": [],
    "0 A": LIVE,
    "current": LIVE,
    "voltage": ["volts"],
}
VOLTMETER = {
    "off": ["amps", "on"],
    "off, current function": ["amps", "on"],
    "off, 0 A": ["amps", "on"],
    "0 A": NOT_OFF,
    "current": NOT_OFF,
    "voltage": NOT_OFF,
}
AGAIN = "has only now been put back"
OTHERWISE = {**UNSEEN, "set_current_limit": CONFIGURE, "start_meter": VOLTMETER}
FINISHED = {
    "end_meter": METERED,
    "set_voltage 0": [*METERED, "v 0"],
    "set_voltage 0.5": (METERED, AGAIN),
    "set_current_limit": [*METERED, "volts"],
    "start_meter": [*METERED, "amps", "on"],
}


def finished(call):
    """What the user set up since the failure is as if no meter had been there."""
    ours = ("off, current function", "off, 0 A", "0 A")
    since = OTHERWISE.get(call, dict.fromkeys(INSTRUMENT, []))
    return {
        state: FINISHED[call] if state in ours else since[state] for state in INSTRUMENT
    }


# (call, knowledge) -> per instrument state: the writes, the words of a refusal with
# nothing sent, or (writes, words) for one that sends and then refuses
TABLE = {
    ("end_meter", "never"): {
        "off": [],
        "off, current function": [],
        "off, 0 A": [],
        "0 A": [],  # the user's, or a lost driver's: a person's Zero switches it off
        "current": LIVE,
        "voltage": [],
    },
    ("end_meter", "metered"): dict.fromkeys(INSTRUMENT, METERED),
    ("end_meter", "put back"): dict.fromkeys(INSTRUMENT, []),
    ("end_meter", "source"): {
        "off": [],
        "off, current function": [],
        "off, 0 A": [],
        "0 A": [],  # the user's, or a lost driver's: a person's Zero switches it off
        "current": LIVE,
        "voltage": [],
    },
    # a source the run holds was seen: no question, and the output is not switched again
    ("set_voltage 0.5", "source"): dict.fromkeys(INSTRUMENT, ["v 0.5"]),
    ("set_voltage 0", "source"): dict.fromkeys(INSTRUMENT, ["v 0"]),
    ("set_voltage 0.5", "metered"): dict.fromkeys(INSTRUMENT, METER),
    ("set_voltage 0", "metered"): dict.fromkeys(INSTRUMENT, METER),
    **{(call, k): UNSEEN[call] for call in UNSEEN for k in ("never", "put back")},
    **{("set_current_limit", k): CONFIGURE for k in ("never", "put back", "source")},
    ("set_current_limit", "metered"): dict.fromkeys(INSTRUMENT, METER),
    **{("start_meter", k): VOLTMETER for k in ("never", "put back")},
    ("start_meter", "metered"): dict.fromkeys(INSTRUMENT, ONCE),
    ("start_meter", "source"): dict.fromkeys(INSTRUMENT, ONCE),
    # putting back failed: every call finishes it first, where it is still the driver's
    **{(call, "failed"): finished(call) for call in ("end_meter", *OTHERWISE)},
}
CALLS = {
    "end_meter": lambda meter, channel: meter.end_meter(channel),
    "set_voltage 0.5": lambda meter, channel: meter.set_voltage(channel, 0.5),
    "set_voltage 0": lambda meter, channel: meter.set_voltage(channel, 0.0),
    "set_current_limit": lambda meter, channel: meter.set_current_limit(channel, 1e-3),
    "start_meter": lambda meter, channel: meter.start_meter(channel, "voltmeter", 5.0),
}
CELLS = [
    pytest.param(call, knowledge, state, said, id=f"{call}-{knowledge}-{state}")
    for (call, knowledge), row in TABLE.items()
    for state, said in row.items()
]


@pytest.mark.parametrize("model", MODELS)
@pytest.mark.parametrize("call,knowledge,state,said", CELLS)
def test_what_is_sent_and_said(connect, model, call, knowledge, state, said):
    meter, fake = connect(model)
    channel = CHANNEL[model]
    fake.preset(channel, on=False)
    known(meter, channel, knowledge)
    on, func, amps = INSTRUMENT[state]
    fake.preset(channel, on=on, func=func)
    fake.ilevel[channel] = amps
    before = len(fake.writes)
    words = None
    if isinstance(said, str):
        said, words = [], said
    elif isinstance(said, tuple):
        said, words = said
    if words:
        with pytest.raises(Exception, match=words):
            CALLS[call](meter, channel)
    else:
        CALLS[call](meter, channel)
    assert tokens(fake.writes[before:]) == said


@pytest.mark.parametrize("model", MODELS)
def test_an_as_is_run_leaves_a_0_a_source_as_the_user_set_it(connect, model):
    meter, fake = connect(model)
    channel = CHANNEL[model]
    fake.preset(channel, on=True, func="CURR", external=2.0)

    @experiment(name="Watch", columns={"v": "V"})
    def watch(run, meter: DCMeter):
        meter.start_meter("as_is", None)
        run.emit(v=meter.meter_voltage())
        meter.end_meter()

    result = testing.start(watch, roles={"meter": (meter, channel)}).wait()
    assert result.state == "done", result.error
    assert fake.output[channel] is True and fake.writes == []


@pytest.mark.parametrize("model", MODELS)
def test_zero_says_why_it_cannot_take_a_current_off(connect, model):
    meter, fake = connect(model)
    channel = CHANNEL[model]
    fake.preset(channel, on=True, func="CURR", external=2.0)
    fake.ilevel[channel] = 1e-3
    failed, said = press(meter, channel)
    assert "switch it off at the instrument" in failed
    assert "switch it off at the instrument" in said
    assert fake.output[channel] is True and fake.writes == []
    fake.preset(channel, on=False)  # as the user does, at the instrument
    assert press(meter, channel) == (None, None)


@pytest.mark.parametrize("model", MODELS)
def test_an_instrument_that_does_not_answer_is_still_sent_zero(connect, model):
    meter, fake = connect(model)
    channel = CHANNEL[model]
    fake.preset(channel, on=True, level=2.0)
    break_once(meter, "_state")
    meter.set_voltage(channel, 0.0)
    assert fake.level[channel] == 0.0
    break_once(meter, "_state")
    with pytest.raises(OSError):
        meter.set_voltage(channel, 0.5)
    assert fake.level[channel] == 0.0


@pytest.mark.parametrize("target", [0.0, 1.0])
@pytest.mark.parametrize("model", MODELS)
def test_one_press_finishes_a_put_back_that_failed_and_goes_on(connect, model, target):
    meter, fake = connect(model)
    channel = CHANNEL[model]
    fake.preset(channel, on=False, external=0.35)
    known(meter, channel, "failed")
    real = meter._output_off

    def broken(channel):
        raise OSError("no reply")

    meter._output_off = broken
    failed, said = press(meter, channel, target)
    assert "no reply" in failed  # the fault, not "is a meter"
    assert target or "no reply" in said
    assert fake.output[channel] is True
    meter._output_off = real
    failed, _ = press(meter, channel, target)
    assert failed is None
    assert (fake.output[channel], fake.func[channel]) == (target != 0.0, "VOLT")
    assert not target or fake.level[channel] == target


@pytest.mark.parametrize("model", MODELS)
def test_a_stopped_walk_is_finished_under_the_steps_of_the_press(connect, model):
    meter, fake = connect(model)
    channel = CHANNEL[model]
    fake.preset(channel, on=True, level=2.0)
    meter.start_meter(channel, "ammeter", 1e-3)
    fake.preset(channel, on=True, level=2.0)

    def stopped(start, target, send):
        raise OSError("stopped")

    meter._meter_walker(channel, stopped)
    with pytest.raises(OSError):
        meter.end_meter(channel)
    before = len(fake.writes)
    assert press(meter, channel, **STEPS) == (None, None)
    sent = [t for t in tokens(fake.writes[before:]) if t.startswith("v ")]
    assert sent[:4] == ["v 1.5", "v 1", "v 0.5", "v 0"]
    assert fake.level[channel] == 0.0 and fake.output[channel] is True


def mute(fake):
    """It obeys, and answers nothing."""

    def query(command):
        raise OSError("no reply")

    fake.query = query


@pytest.mark.parametrize("pressed", [False, True])
@pytest.mark.parametrize("model", MODELS)
def test_a_mute_instrument_is_walked_to_zero_at_a_runs_end_and_by_zero(
    connect, model, pressed
):
    meter, fake = connect(model)
    channel = CHANNEL[model]
    if pressed:
        assert press(meter, channel, 2.0, **STEPS)[0] is None
        mute(fake)
        press(meter, channel, **STEPS)
    else:

        @experiment(name="Set", columns={"v": "V"})
        def body(run, meter: DCMeter):
            meter.set_voltage(2.0)
            mute(fake)

        roles = {"meter": (meter, channel)}
        testing.start(body, roles=roles, limits={"meter": STEPS}).wait()
    levels = [t for t in tokens(fake.writes) if t.startswith("v ")]
    assert levels[-5:] == ["v 2", "v 1.5", "v 1", "v 0.5", "v 0"]


@pytest.mark.parametrize("found_on", [False, True])
@pytest.mark.parametrize("model", MODELS)
def test_a_mute_ammeter_is_brought_to_zero(connect, model, found_on):
    meter, fake = connect(model)
    channel = CHANNEL[model]
    fake.preset(channel, on=found_on)
    meter.start_meter(channel, "ammeter", 1e-3)
    fake.level[channel] = 1.0  # at the panel
    real = fake.query
    mute(fake)
    with pytest.raises(OSError):
        meter.end_meter(channel)
    assert (fake.level[channel], fake.output[channel]) == (0.0, found_on)
    fake.query = real
    assert press(meter, channel) == (None, None)


@pytest.mark.parametrize("kind", ["DCMeter", "SourceMeter"])
@pytest.mark.parametrize("model", MODELS)
def test_a_set_never_takes_over_a_0_a_source(connect, model, kind):
    meter, fake = connect(model)
    channel = CHANNEL[model]
    fake.preset(channel, on=True, func="CURR", external=2.0)
    failed, _ = press(meter, channel, 0.5, kind=kind)
    assert "switch it off at the instrument" in failed
    assert fake.writes == [] and fake.output[channel] is True


@pytest.mark.parametrize("metered", [False, True])
@pytest.mark.parametrize("model", MODELS)
def test_after_a_zero_took_a_0_a_source_off_a_set_drives_a_voltage(
    connect, model, metered
):
    meter, fake = connect(model)
    channel = CHANNEL[model]
    if metered:
        known(meter, channel, "put back")
    fake.preset(channel, on=True, func="CURR", external=2.0)
    assert press(meter, channel, **STEPS) == (None, None)
    assert fake.output[channel] is False
    assert press(meter, channel, 0.5) == (None, None)
    assert (fake.output[channel], fake.func[channel]) == (True, "VOLT")
    assert fake.level[channel] == 0.5


@pytest.mark.parametrize("target", [0.0, 3.5])
@pytest.mark.parametrize("model", MODELS)
def test_what_the_user_set_up_since_a_failed_put_back_moves_in_steps(
    connect, model, target
):
    meter, fake = connect(model)
    channel = CHANNEL[model]
    known(meter, channel, "failed")
    fake.preset(channel, on=True, level=3.0)
    before = len(fake.writes)
    assert press(meter, channel, target, **STEPS) == (None, None)
    sent = tokens(fake.writes[before:])
    assert "off" not in sent and sent[0] == ("v 3.5" if target else "v 2.5")
    assert (fake.output[channel], fake.level[channel]) == (True, target)


@pytest.mark.parametrize("model", MODELS)
def test_a_run_that_never_metered_leaves_the_users_0_a_source(connect, model):
    meter, fake = connect(model)
    channel = CHANNEL[model]
    fake.preset(channel, on=True, func="CURR")

    @experiment(name="Refused", columns={"v": "V"})
    def body(run, meter: DCMeter):
        meter.start_meter("voltmeter", 5.0)

    result = testing.start(body, roles={"meter": (meter, channel)}).wait()
    assert result.state == "failed"
    assert fake.writes == [] and fake.output[channel] is True


@pytest.mark.parametrize("model", MODELS)
def test_a_current_switched_on_at_the_panel_since_a_set_is_seen(connect, model):
    meter, fake = connect(model)
    channel = CHANNEL[model]
    known(meter, channel, "put back")
    assert press(meter, channel, 1.0) == (None, None)
    fake.preset(channel, on=True, func="CURR", external=1.0)
    fake.ilevel[channel] = 1e-3
    for target in (0.0, 0.5):
        failed, _ = press(meter, channel, target)
        assert "sourcing current" in failed


@pytest.mark.parametrize("model", MODELS)
def test_a_meter_start_that_returns_after_the_takeover_is_undone(
    connect, monkeypatch, model
):
    monkeypatch.setattr(driver_dispatch, "_exit", lambda code: None)
    monkeypatch.setattr(driver_dispatch, "_QUIET_WAIT", 0.2)
    meter, fake = connect(model)
    channel = CHANNEL[model]
    stuck, taken, real = threading.Event(), threading.Event(), meter._output_on
    end = meter.end_meter

    def slow(channel):
        stuck.set()
        taken.wait(5)
        real(channel)

    def noting(channel):
        end(channel)
        taken.set()  # the takeover has put it back: now the start returns

    meter._output_on, meter.end_meter = slow, noting
    worker = _DriverWorker("x:y", lambda: meter, io.BytesIO(), io.BytesIO())
    worker._connected = True
    binding = {"name": "m", "channel": channel, "kind": "DCMeter", "limits": {}}
    worker._begin(RunBegin.from_json({"run": 1, "bindings": [binding]}))
    start = {"run": 1, "name": "m", "method": "start_meter"}
    message = Call.from_json(start | {"args": ["voltmeter", 5.0]})

    def late():
        with pytest.raises(RuntimeError, match="given up"):
            worker._call(message)

    thread = threading.Thread(target=late, daemon=True)
    thread.start()
    assert stuck.wait(5)
    worker._end_of_input()
    thread.join(5)
    assert (fake.output[channel], fake.func[channel]) == (False, "VOLT")


@pytest.mark.parametrize("model", MODELS)
def test_a_walk_refused_for_its_steps_is_still_to_be_finished(connect, model):
    meter, fake = connect(model)
    channel = CHANNEL[model]
    fake.preset(channel, on=True, level=2.0)
    meter.start_meter(channel, "ammeter", 1e-3)
    fake.preset(channel, on=True, level=2.0)  # raised at the panel

    def too_long(start, target, send):
        raise LimitError("too many steps")

    meter._meter_walker(channel, too_long)
    with pytest.raises(LimitError):
        meter.end_meter(channel)
    with pytest.raises(LimitError, match="too many steps"):  # not "is a meter"
        meter.set_voltage(channel, 0.0)
    assert press(meter, channel, **STEPS) == (None, None)
    assert fake.level[channel] == 0.0


@pytest.mark.parametrize("model", MODELS)
def test_a_lost_voltmeter_is_off_and_clear_after_one_zero(connect, model):
    meter, fake = connect(model)
    channel = CHANNEL[model]
    fake.preset(channel, on=True, func="CURR", external=2.0)
    assert press(meter, channel, **STEPS) == (None, None)
    assert fake.output[channel] is False


@pytest.mark.parametrize("kind", ["DCMeter", "SourceMeter"])
@pytest.mark.parametrize("stop", [True, False])
@pytest.mark.parametrize("model", MODELS)
def test_a_mute_instrument_is_walked_to_zero_once(connect, model, kind, stop):
    meter, fake = connect(model)
    channel = CHANNEL[model]
    assert press(meter, channel, 2.0, kind, **STEPS)[0] is None
    before = len(fake.writes)
    real = fake.query
    mute(fake)
    failed, _ = press(meter, channel, 0.0, kind, stop, **STEPS)
    assert "no reply" in failed
    sent = [t for t in tokens(fake.writes[before:]) if t != "volts"]
    assert sent[:4] == ["v 1.5", "v 1", "v 0.5", "v 0"]
    assert set(sent[4:]) <= {"v 0"}, "raised again on the way down"
    fake.query = real
    assert press(meter, channel, 0.5, kind, **STEPS) == (None, None)
    assert fake.level[channel] == 0.5


@pytest.mark.parametrize("model", MODELS)
def test_a_new_limit_forgets_no_level_of_a_mute_instrument(connect, model):
    meter, fake = connect(model)
    channel = CHANNEL[model]
    press(meter, channel, 2.0, **STEPS)
    mute(fake)
    press(meter, channel, **{**STEPS, "max_voltage": 10.0})
    assert fake.level[channel] == 0.0


@pytest.mark.parametrize("model", MODELS)
def test_a_zero_with_one_lost_write_never_switches_the_output_on(connect, model):
    meter, fake = connect(model)
    channel = CHANNEL[model]
    press(meter, channel, 8.0, "SourceMeter", **STEPS)
    fake.preset(channel, on=True, func="CURR", external=2.0)  # the user's 0 A source
    break_once(meter, "_configure")
    before = len(fake.writes)
    press(meter, channel, 0.0, "SourceMeter", **STEPS)
    assert "on" not in tokens(fake.writes[before:])


@pytest.mark.parametrize("model", MODELS)
def test_a_runs_set_never_switches_a_current_source_on(connect, model):
    meter, fake = connect(model)
    channel = CHANNEL[model]
    press(meter, channel, stop=True)
    fake.preset(channel, on=False, func="CURR")
    fake.ilevel[channel] = 1e-3

    @experiment(name="Set", columns={"v": "V"})
    def body(run, meter: DCMeter):
        meter.set_voltage(2.0)

    testing.start(body, roles={"meter": (meter, channel)}).wait()
    assert fake.func[channel] == "VOLT"


@pytest.mark.parametrize("model", MODELS)
def test_the_app_dying_switches_nothing_on(connect, monkeypatch, model):
    monkeypatch.setattr(driver_dispatch, "_exit", lambda code: None)
    meter, fake = connect(model)
    channel = CHANNEL[model]
    press(meter, channel, 8.0, **STEPS)
    fake.preset(channel, on=False, level=8.0)  # at the panel
    before = len(fake.writes)
    meter.live[0]._end_of_input()
    assert "on" not in tokens(fake.writes[before:])
    assert fake.level[channel] == 0.0


@pytest.mark.parametrize("model", MODELS)
def test_a_zero_that_cannot_read_is_not_taken_for_done(connect, model):
    meter, fake = connect(model)
    channel = CHANNEL[model]
    press(meter, channel, 2.0, **STEPS)
    press(meter, channel, stop=True, **STEPS)
    fake.preset(channel, on=True, level=3.0)  # at the panel

    def unread(channel):
        raise OSError("no reply")

    meter._read = unread
    assert "no reply" in press(meter, channel, **STEPS)[0]
    assert fake.level[channel] == 0.0


@pytest.mark.parametrize("model", MODELS)
def test_a_second_press_on_a_mute_instrument_raises_nothing(connect, model):
    meter, fake = connect(model)
    channel = CHANNEL[model]
    assert press(meter, channel, 8.0, **STEPS)[0] is None
    mute(fake)
    press(meter, channel, stop=True, **STEPS)
    assert fake.level[channel] == 0.0
    for stop in (True, False):
        before = len(fake.writes)
        press(meter, channel, stop=stop, **STEPS)
        assert set(tokens(fake.writes[before:])) <= {"v 0", "volts"}


@pytest.mark.parametrize("model", MODELS)
def test_a_mute_instrument_is_walked_down_in_a_run_that_never_set_it(connect, model):
    meter, fake = connect(model)
    channel = CHANNEL[model]
    press(meter, channel, 8.0, **STEPS)
    del meter.live  # a limit was changed: a new run in the same worker
    mute(fake)
    before = len(fake.writes)
    assert press(meter, channel, stop=True, **STEPS)[0] == "no reply"
    walked = [t for t in tokens(fake.writes[before:]) if t.startswith("v ")]
    assert walked[0] == "v 7.5" and walked[-1] == "v 0" and len(walked) == 16


@pytest.mark.parametrize("model", MODELS)
@pytest.mark.parametrize("on", [False, True])  # at the panel: off, or a 0 A source
def test_a_reading_between_a_failed_zero_and_safe_switches_nothing_on(
    connect, model, on
):
    meter, fake = connect(model)
    channel = CHANNEL[model]
    press(meter, channel, 8.0, "SourceMeter", **STEPS)
    fake.preset(channel, on=on, func="CURR" if on else "VOLT", level=8.0)
    if not on:  # a 0 A source is only switched off: there is no setup to fail
        break_once(meter, "_configure")
    worker = meter.live[0]
    message = {"run": 1, "name": "m", "args": []}
    look = {**message, "method": "_look", "args": [True]}
    before = len(fake.writes)
    with contextlib.nullcontext() if on else pytest.raises(OSError):
        worker._call(Call.from_json(look))
    worker._call(Call.from_json({**message, "method": "measure_voltage"}))
    worker._safe(Safe.from_json({"run": 1}))
    assert "on" not in tokens(fake.writes[before:])


def levels(fake, channel):
    """The voltage at the output after each write from now on."""
    seen, real = [fake.level[channel]], fake.write

    def write(command):
        real(command)
        seen.append(fake.level[channel])

    fake.write = write
    return seen


def largest_move(seen):
    return max((abs(a - b) for a, b in zip(seen, seen[1:])), default=0.0)


@pytest.mark.parametrize("model", MODELS)
@pytest.mark.parametrize("kind", ["DCMeter", "SourceMeter"])
@pytest.mark.parametrize("stop", [False, True])
@pytest.mark.parametrize("lost", ["", "leveli SOUR:CURR:LEV", "source.func SOUR:FUNC"])
def test_a_users_current_source_is_left_alone(connect, model, kind, stop, lost):
    meter, fake = connect(model)
    channel = CHANNEL[model]
    press(meter, channel, 8.0, kind, **STEPS)
    fake.ilevel[channel] = 1e-3
    fake.preset(channel, on=True, func="CURR", level=8.0)
    real, before = fake.query, len(fake.writes)

    def lose_one(command):
        if any(part in command for part in lost.split()):
            fake.query = real
            raise OSError("no reply")
        return real(command)

    fake.query = lose_one
    assert press(meter, channel, kind=kind, stop=stop, **STEPS)[0]
    assert fake.writes[before:] == [] and fake.output[channel]


@pytest.mark.parametrize("model", MODELS)
@pytest.mark.parametrize("dies", [False, True])
def test_a_new_runs_end_walks_a_mute_instrument_down(connect, monkeypatch, model, dies):
    monkeypatch.setattr(driver_dispatch, "_exit", lambda code: None)
    monkeypatch.setattr(driver_dispatch, "_LAST_RESORT", 0.01)
    meter, fake = connect(model)
    channel = CHANNEL[model]
    press(meter, channel, 8.0, "SourceMeter", **STEPS)
    limits = {
        "current_limit": 1e-6,
        **STEPS,
    }  # changed: another run, which sets nothing
    binding = {"name": "m", "channel": channel, "kind": "SourceMeter", "limits": limits}
    worker = _DriverWorker("x:y", lambda: meter, io.BytesIO(), io.BytesIO())
    worker._connected = True
    worker._begin(RunBegin.from_json({"run": 2, "bindings": [binding]}))
    mute(fake)
    seen = levels(fake, channel)
    worker._end_of_input() if dies else worker._safe(Safe.from_json({"run": 2}))
    assert seen[-1] == 0.0 and largest_move(seen) <= 0.5


@pytest.mark.parametrize("model", MODELS)
@pytest.mark.parametrize("step", [0.5, 20.0])
def test_a_set_after_a_mute_stop_is_sent_though_nothing_can_be_read(
    connect, model, step
):
    meter, fake = connect(model)
    channel, steps, answers = CHANNEL[model], {**STEPS, "max_step": step}, fake.query
    press(meter, channel, 8.0, **steps)
    mute(fake)
    press(meter, channel, stop=True, **steps)

    def states_only(command):
        if "READ" in command or "measure" in command:
            raise OSError("no reply")
        return answers(command)

    fake.query = states_only
    seen = levels(fake, channel)
    assert press(meter, channel, 5.0, **steps)[0] is None
    assert seen[-1] == 5.0 and largest_move(seen) <= step


@pytest.mark.parametrize("model", MODELS)
def test_a_stop_whose_every_line_times_out_does_not_jump(connect, model):
    meter, fake = connect(model)
    channel = CHANNEL[model]
    press(meter, channel, 8.0, **STEPS)
    seen, noted = levels(fake, channel), fake.write

    def write(command):
        noted(command)
        raise OSError("write timed out")  # it arrived all the same

    fake.write = write
    mute(fake)
    assert press(meter, channel, stop=True, **STEPS)[0]
    assert largest_move(seen) <= 0.5
    press(meter, channel, **STEPS)  # Zero, pressed next, does whatever it takes
    assert seen[-1] == 0.0


@pytest.mark.parametrize("model", MODELS)
def test_a_stop_after_a_set_that_timed_out_walks_a_mute_instrument_down(connect, model):
    meter, fake = connect(model)
    channel, real = CHANNEL[model], fake.write

    def write(command):
        real(command)
        if fake.level[channel] == 8.0:
            raise OSError("write timed out")

    fake.write = write
    assert press(meter, channel, 8.0, **STEPS)[0] == "write timed out"
    fake.write = real
    mute(fake)
    seen = levels(fake, channel)
    press(meter, channel, stop=True, **STEPS)
    assert seen[-1] == 0.0 and largest_move(seen) <= 0.5


@pytest.mark.parametrize("model", MODELS)
def test_a_shorted_device_reads_zero_and_the_next_walk_starts_at_the_level(
    connect, monkeypatch, model
):
    meter, fake = connect(model)
    channel = CHANNEL[model]
    press(meter, channel, 8.0, **STEPS)
    monkeypatch.setattr(meter, "_read", lambda channel: (0.0, 1e-6))
    message = {"run": 1, "name": "m", "args": []}
    worker, seen = meter.live[0], levels(fake, channel)
    worker._call(Call.from_json({**message, "method": "measure_voltage"}))
    worker._call(Call.from_json({**message, "method": "set_voltage", "args": [8.5]}))
    assert seen[-1] == 8.5 and min(seen) == 8.0


@pytest.mark.parametrize("lost", [False, True])
@pytest.mark.parametrize("target", [8.0, 7.5, 1.0, -1.0, 0.0])
@pytest.mark.parametrize("model", MODELS)
def test_a_press_on_a_shorted_device_moves_in_steps(
    connect, monkeypatch, model, target, lost
):
    meter, fake = connect(model)
    channel = CHANNEL[model]
    press(meter, channel, 8.0, **STEPS)
    monkeypatch.setattr(meter, "_read", lambda channel: (0.0, 1e-6))
    if lost:  # the reply to the programmed level's question
        break_once(meter, "_programmed_level")
    seen = levels(fake, channel)
    assert press(meter, channel, target, **STEPS)[0] is None
    assert fake.level[channel] == target and largest_move(seen) <= 0.5


@pytest.mark.parametrize("way", ["end", "zero", "stop", "death"])
@pytest.mark.parametrize("hand,shorted", [(2.0, False), (12.0, False), (8.0, True)])
@pytest.mark.parametrize("kind", ["DCMeter", "SourceMeter"])
@pytest.mark.parametrize("model", MODELS)
def test_a_way_down_starts_from_the_level_the_instrument_is_programmed_to(
    connect, monkeypatch, model, kind, hand, shorted, way
):
    monkeypatch.setattr(driver_dispatch, "_exit", lambda code: None)
    meter, fake = connect(model)
    channel = CHANNEL[model]
    assert press(meter, channel, 8.0, kind, **STEPS)[0] is None
    fake.level[channel] = hand  # at the panel
    if shorted:  # 0 V at the terminals, whatever is programmed
        monkeypatch.setattr(meter, "_read", lambda channel: (0.0, 1e-6))
    seen = levels(fake, channel)
    if way == "end":
        meter.live[0]._safe(Safe.from_json({"run": 1}))
    elif way == "death":
        meter.live[0]._end_of_input()
    else:
        press(meter, channel, 0.0, kind, way == "stop", **STEPS)
    assert (max(seen), seen[-1]) == (hand, 0.0)
    assert largest_move(seen) <= 0.5


@pytest.mark.parametrize("model", MODELS)
def test_a_mute_instrument_costs_one_more_time_out_at_a_runs_end(connect, model):
    meter, fake = connect(model)
    channel = CHANNEL[model]
    press(meter, channel, 8.0, "SourceMeter", **STEPS)
    asked = []

    def silent(command):
        asked.append(command)
        raise OSError("no reply")

    fake.query = silent
    meter.live[0]._safe(Safe.from_json({"run": 1}))
    assert fake.level[channel] == 0.0
    assert len(asked) == 1, asked  # the level's question, and no other


@pytest.mark.parametrize("model", MODELS)
def test_a_runs_end_writes_nothing_to_a_current_source_switched_on_since(
    connect, model
):
    meter, fake = connect(model)
    channel = CHANNEL[model]
    press(meter, channel, 8.0, "SourceMeter", **STEPS)
    fake.ilevel[channel] = 1e-3
    fake.preset(channel, on=True, func="CURR", level=8.0)  # at the panel
    before = len(fake.writes)
    reply = meter.live[0]._safe(Safe.from_json({"run": 1}))
    assert fake.writes[before:] == []
    assert "sourcing current" in reply["results"]["m"]


class Faulty:
    """Fails some of the instrument's lines, and notes each move of a live voltage output."""

    def __init__(self, fake, channel):
        self.fake, self.channel = fake, channel
        self.fail = lambda kind: ""  # -> "", "before" or "after" the line has arrived
        self.moves = []
        self.raised = False  # a move away from zero
        self.touched = False  # by a hand at the panel, and not read since
        self.query, self.write = fake.query, fake.write
        fake.query, fake.write = self.asked, self.sent

    def asked(self, command):
        reads = "READ" in command or "measure" in command
        if self.fail("reading" if reads else "query"):
            raise OSError("no reply")
        return self.query(command)

    def at(self):
        fake, channel = self.fake, self.channel
        live = fake.output[channel] and fake.func[channel] == "VOLT"
        return fake.level[channel] if live else 0.0

    def sent(self, command):
        when, before = self.fail("write"), self.at()
        if when != "before":
            self.write(command)
            self.moves.append(abs(self.at() - before))
            self.raised |= self.at() > before
        if when:
            raise OSError("write timed out")


def one_action(random, meter, fake, link, channel):
    """A press, a run, a hand at the panel or the app's death; what must hold after each."""
    faults = random.choice(("none", "none", "once", "mute", "readings"))
    left = [random.randrange(25)]

    def once(kind):
        left[0] -= 1
        return random.choice(("before", "after")) if left[0] == -1 else ""

    link.fail = {
        "none": lambda kind: "",
        "once": once,
        "mute": lambda kind: "before" if kind != "write" else "",
        "readings": lambda kind: "before" if kind == "reading" else "",
    }[faults]
    link.moves.clear()
    link.raised = False
    before = len(fake.writes)
    action = random.choice(("zero", "stop", "set", "run", "panel", "death"))
    kind = random.choice(("DCMeter", "SourceMeter"))
    limits = random.choice((STEPS, {**STEPS, "max_voltage": 10.0}))
    current = fake.output[channel] and fake.func[channel] == "CURR"
    was = fake.output[channel]
    if action == "panel":
        link.fail = lambda kind: ""
        func = random.choice(("VOLT", "CURR"))
        fake.ilevel[channel] = random.choice((0.0, 1e-3))
        volts = random.choice((0.0, 1.0, 3.0)) if func == "VOLT" else 0.0
        outside = random.choice((0.0, 2.0))
        on = random.random() < 0.7
        fake.preset(channel, on=on, func=func, level=volts, external=outside)
        link.touched = True
        return
    if action == "run":
        mode = random.choice(("voltmeter", "ammeter", "as_is", "never", "sets"))

        @experiment(name="Any", columns={"v": "V"})
        def body(run, meter: DCMeter):
            if mode == "sets":
                meter.set_voltage(1.5)
            elif mode != "never":
                meter.start_meter(mode, 1e-3)
                meter.meter_voltage()

        meter.__dict__.pop("live", None)  # a run of its own: the presses' run was ended
        roles = {"meter": (meter, channel)}
        testing.start(body, roles=roles, limits={"meter": STEPS}).wait()
        if current and mode in ("as_is", "never") and not meter._meter:
            assert len(fake.writes) == before, "a run changed what it only reads"
    elif action == "death":
        if hasattr(meter, "live"):
            meter.live[0]._end_of_input()
        meter.__dict__.pop("live", None)
        meter.__init__()  # another worker takes the instrument
        link.fail = lambda kind: ""
        meter.connect("GPIB0::24::INSTR")
    else:
        if hasattr(meter, "live") and random.random() < 0.5:  # the app's own readings
            read = {"run": 1, "name": "m", "method": "measure_voltage", "args": []}
            with contextlib.suppress(Exception):
                meter.live[0]._call(Call.from_json(read))
            was = fake.output[channel]  # ``:READ?`` switches a 2400 on by itself
            link.raised = False
        target = random.choice((0.5, 2.0)) if action == "set" else 0.0
        failed, said = press(meter, channel, target, kind, action == "stop", **limits)
        flows = fake.output[channel] and fake.func[channel] == "CURR"
        if failed is None and said is None:  # what the app then shows is true
            assert not flows, "a current source is up, and nothing is said"
            assert target == 0.0 or fake.output[channel]
            # a level changed by hand and no reading: the one the app set is believed
            assert link.at() == target or (link.touched and faults == "readings")
        if target and current and faults == "none":
            assert "sourcing" in failed or "put back" in failed
        if target == 0.0 and faults == "mute":
            assert link.at() == 0.0, "it obeys, and was left up"
    if action != "set" and action != "run":
        # a 2400 switched off by hand is switched on by the reading of an app that dies
        byhand = link.touched and action == "death"
        assert was or byhand or not fake.output[channel], "a way down switched it on"
        # a way down asks the level first: where it answers, a hand's change is no excuse
        asked = faults in ("none", "readings")
        assert (link.touched and not asked) or not link.raised, "a way down went up"
    asked = action in ("zero", "stop", "set", "death") and faults in (
        "none",
        "readings",
    )
    if asked or (faults not in ("mute", "readings") and not link.touched):
        # one that cannot be read may be sent its zero directly, and one a hand moved
        # may be walked from what was asked of it last, when it cannot say its level
        assert max(link.moves, default=0.0) <= 0.5 + 1e-9, "a jump"
    if faults == "none" and action in ("zero", "stop", "set"):  # it was read
        link.touched = False


@pytest.mark.parametrize("model", MODELS)
@pytest.mark.parametrize("seed", range(200))
def test_nothing_jumps_and_nothing_is_said_that_is_not_so(
    connect, monkeypatch, model, seed
):
    monkeypatch.setattr(driver_dispatch, "_exit", lambda code: None)
    # each death leaves a thread that waits this long
    monkeypatch.setattr(driver_dispatch, "_LAST_RESORT", 0.01)
    random = Random(seed)
    meter, fake = connect(model)
    channel = CHANNEL[model]
    link = Faulty(fake, channel)
    for _ in range(14):
        one_action(random, meter, fake, link, channel)
    link.fail = lambda kind: ""  # it answers again: one Zero is enough, or says why not
    failed, _ = press(meter, channel, **STEPS)
    amps = fake.ilevel[channel] if fake.func[channel] == "CURR" else 0.0
    if fake.output[channel] and amps:
        assert "sourcing current" in failed
    else:
        assert failed is None and link.at() == 0.0


@pytest.mark.parametrize("stop", [False, True])
@pytest.mark.parametrize("kind", ["SourceMeter", "DCMeter"])
@pytest.mark.parametrize("model", MODELS)
def test_zero_stop_and_set_0_leave_an_off_current_source_as_it_is(
    connect, model, kind, stop
):
    meter, fake = connect(model)
    channel = CHANNEL[model]
    fake.preset(channel, on=False, func="CURR")
    fake.ilevel[channel] = 1e-3
    assert press(meter, channel, kind=kind, stop=stop) == (None, None)
    assert fake.writes == [] and fake.func[channel] == "CURR"


def setup_of(writes):
    """Where the current limit is written."""
    return [i for i, line in enumerate(writes) if "PROT" in line or "limiti" in line]


@pytest.mark.parametrize("model", MODELS)
def test_a_level_after_zero_configures_the_off_current_source_first(connect, model):
    meter, fake = connect(model)
    channel = CHANNEL[model]
    fake.preset(channel, on=False, func="CURR")
    assert press(meter, channel, kind="SourceMeter") == (None, None)
    assert press(meter, channel, 2.0, kind="SourceMeter") == (None, None)
    assert (fake.output[channel], fake.func[channel]) == (True, "VOLT")
    sent = tokens(fake.writes)
    assert sent[0] == "volts" and sent[-1] == "on"
    assert setup_of(fake.writes)


@pytest.mark.parametrize("func", ["CURR", "VOLT"])
@pytest.mark.parametrize("model", MODELS)
def test_an_output_switched_on_between_the_limit_and_the_level(connect, model, func):
    meter, fake = connect(model)
    channel = CHANNEL[model]
    fake.preset(channel, on=False, func="CURR")
    meter.set_current_limit(channel, 1e-3)
    fake.preset(channel, on=True, func=func, external=2.0)  # at the panel
    if func == "CURR":
        with pytest.raises(Exception, match=LIVE):
            meter.set_voltage(channel, 0.0)
        assert fake.writes == []
    else:  # a live voltage output gets its limit before its level
        meter.set_voltage(channel, 0.5)
        assert setup_of(fake.writes)[0] < len(fake.writes) - 1
        assert "on" not in tokens(fake.writes) and fake.level[channel] == 0.5


@pytest.mark.parametrize("model", MODELS)
def test_an_unread_off_current_source_is_not_taken_for_configured(connect, model):
    meter, fake = connect(model)
    channel = CHANNEL[model]
    fake.preset(channel, on=False, func="CURR")
    meter.set_current_limit(channel, 1e-3)
    break_once(meter, "_state")
    with pytest.raises(OSError):
        meter.set_voltage(channel, 0.5)
    assert fake.writes == []
    meter.set_voltage(channel, 0.5)
    assert setup_of(fake.writes) and fake.output[channel] is True
    meter.set_current_limit(channel, 1e-3)  # a new run: off again, a current source
    fake.preset(channel, on=False, func="CURR")
    meter.set_current_limit(channel, 1e-3)
    fake.preset(channel, on=True, func="CURR", external=2.0)  # at the panel
    break_once(meter, "_state")
    with pytest.raises(OSError):  # sent, never taken for zero
        meter.set_voltage(channel, 0.0)


@pytest.mark.parametrize("why", ["beyond the envelope", "refused"])
@pytest.mark.parametrize("model", MODELS)
def test_an_output_switched_on_at_the_panel_goes_to_zero_though_its_setup_fails(
    connect, model, why
):
    meter, fake = connect(model)
    channel = CHANNEL[model]
    fake.preset(channel, on=False, func="CURR")
    meter.set_current_limit(channel, 1.0 if why == "beyond the envelope" else 1e-3)
    fake.preset(channel, on=True, func="VOLT", level=50.0)
    if why == "refused":
        fake.refuse["PROT" if model == "2400" else "limiti"] = '-221,"Conflict"'
    meter.set_voltage(channel, 0.0)
    assert fake.level[channel] == 0.0


@pytest.mark.parametrize("model", MODELS)
def test_no_level_is_written_while_the_current_limit_is_refused(connect, model):
    meter, fake = connect(model)
    channel = CHANNEL[model]
    fake.preset(channel, on=False, func="CURR")
    meter.set_current_limit(channel, 1e-3)
    fake.preset(channel, on=True, func="VOLT", level=8.0)
    fake.refuse["PROT" if model == "2400" else "limiti"] = '-221,"Conflict"'
    for volts in (7.0, 6.0):
        with pytest.raises(Exception, match="refused the setup"):
            meter.set_voltage(channel, volts)
    assert fake.level[channel] == 8.0


def test_a_stop_walks_down_a_level_the_current_limit_does_not_go_with(connect):
    """100 V with 0.5 A is outside the 2400: the limit goes with the next level set."""
    meter, fake = connect("2400")
    fake.preset("out", on=True, level=100.0)
    limits = {"current_limit": 0.5, "max_step": 20.0, "max_voltage": 200.0}
    failed, _ = press(meter, "out", stop=True, **limits)
    assert failed is None and fake.level["out"] == 0.0
    failed, _ = press(meter, "out", target=100.0, **limits)
    assert "envelope" in failed and fake.level["out"] < 100.0
    assert fake.limit["out"] == 0.5


def test_a_meter_that_did_not_start_leaves_the_limit_to_be_sent(connect):
    meter, fake = connect("2400")
    fake.preset("out", on=False)
    fake.limit["out"] = 1.0
    seen = []

    @experiment(name="Poke", columns={"v": "V"})
    def poke(run, meter: DCMeter):
        with pytest.raises(LimitError):
            meter.start_meter("voltmeter", 1e6)
        meter.set_voltage(0.1)
        seen.append(fake.limit["out"])

    limits = {"meter": {"current_limit": 1e-6}}
    result = testing.start(poke, roles={"meter": (meter, "out")}, limits=limits).wait()
    assert result.state == "done" and seen == [1e-6], result.error
