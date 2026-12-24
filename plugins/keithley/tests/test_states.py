"""What each call sends and says, by what the worker knows of the channel and what the
instrument is."""

import io
import threading

import pytest

from nanoapp_sdk import LimitError, experiment, testing
from nanoapp_sdk.transport import driver_dispatch
from nanoapp_sdk.transport.driver_dispatch import _DriverWorker
from nanoapp_sdk.wire import Call, RunBegin, RunEnd, Safe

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
    "0 A": (True, "CURR", 0.0),
    "current": (True, "CURR", 1e-3),
    "voltage": (True, "VOLT", 0.0),
}


def break_once(meter, name):
    """The next call of ``name`` raises."""
    real = getattr(meter, name)

    def broken(*args):
        setattr(meter, name, real)
        raise OSError("no reply")

    setattr(meter, name, broken)


def press(meter, channel, target=0.0, **limits):
    """Zero, or a hand set, as the app presses it, through the driver's worker: look,
    walk, and safe after a zero. The walk's error (or None) and what ``safe`` says of
    the channel."""
    worker = _DriverWorker("x:y", lambda: meter, io.BytesIO(), io.BytesIO())
    worker._connected = True
    binding = {"name": "m", "channel": channel, "kind": "DCMeter", "limits": limits}
    worker._begin(RunBegin.from_json({"run": 1, "bindings": [binding]}))

    def call(method, *args):
        message = {"run": 1, "name": "m", "method": method, "args": list(args)}
        return worker._call(Call.from_json(message))["value"]

    failed = None
    try:
        if call("_look") != target:
            call("set_voltage", target)
    except Exception as error:
        failed = str(error)
    said = None
    if target == 0.0:
        said = worker._safe(Safe.from_json({"run": 1}))["results"]["m"]
    worker._end(RunEnd.from_json({"run": 1}))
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
        "0 A": LIVE,
        "current": LIVE,
        "voltage": ["v 0.5"],
    },
    "set_voltage 0": {
        "off": ["v 0"],
        "off, current function": ["v 0"],
        "0 A": LIVE,
        "current": LIVE,
        "voltage": ["v 0"],
    },
}
CONFIGURE = {
    "off": ["volts"],
    "off, current function": ["volts"],
    "0 A": LIVE,
    "current": LIVE,
    "voltage": ["volts"],
}
VOLTMETER = {
    "off": ["amps", "on"],
    "off, current function": ["amps", "on"],
    "0 A": NOT_OFF,
    "current": NOT_OFF,
    "voltage": NOT_OFF,
}
AGAIN = "has only now been put back"
# (call, knowledge) -> per instrument state: the writes, the words of a refusal with
# nothing sent, or (writes, words) for one that sends and then refuses
TABLE = {
    ("end_meter", "never"): {
        "off": [],
        "off, current function": [],
        "0 A": ["off"],
        "current": LIVE,
        "voltage": [],
    },
    ("end_meter", "metered"): dict.fromkeys(INSTRUMENT, METERED),
    ("end_meter", "put back"): dict.fromkeys(INSTRUMENT, []),
    ("end_meter", "source"): {
        "off": [],
        "off, current function": [],
        "0 A": ["off"],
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
    # putting back failed: every call finishes it first
    ("end_meter", "failed"): dict.fromkeys(INSTRUMENT, METERED),
    ("set_voltage 0", "failed"): dict.fromkeys(INSTRUMENT, [*METERED, "v 0"]),
    ("set_voltage 0.5", "failed"): dict.fromkeys(INSTRUMENT, (METERED, AGAIN)),
    ("set_current_limit", "failed"): dict.fromkeys(INSTRUMENT, [*METERED, "volts"]),
    ("start_meter", "failed"): dict.fromkeys(INSTRUMENT, [*METERED, "amps", "on"]),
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
    break_once(meter, "_programmed")
    with pytest.raises(OSError):
        meter.end_meter(channel)
    before = len(fake.writes)
    assert press(meter, channel, max_step=0.5, max_voltage=20.0) == (None, None)
    sent = [t for t in tokens(fake.writes[before:]) if t.startswith("v ")]
    assert sent[:4] == ["v 1.5", "v 1", "v 0.5", "v 0"]
    assert fake.level[channel] == 0.0 and fake.output[channel] is True


@pytest.mark.parametrize("model", MODELS)
def test_a_lost_voltmeters_switch_off_that_failed_is_finished_too(connect, model):
    meter, fake = connect(model)
    channel = CHANNEL[model]
    fake.preset(channel, on=True, func="CURR")
    break_once(meter, "_output_off")
    with pytest.raises(OSError):
        meter.end_meter(channel)
    meter.set_voltage(channel, 0.0)
    assert fake.output[channel] is False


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
    assert press(meter, channel, max_step=0.5, max_voltage=20.0) == (None, None)
    assert fake.level[channel] == 0.0


@pytest.mark.parametrize("model", MODELS)
def test_a_lost_voltmeter_is_off_and_clear_on_the_second_zero(connect, model):
    meter, fake = connect(model)
    channel = CHANNEL[model]
    fake.preset(channel, on=True, func="CURR", external=2.0)
    steps = {"max_step": 0.5, "max_voltage": 20.0}
    failed, _ = press(meter, channel, **steps)  # ruling 3: refused at 0 V too
    assert "switch it off at the instrument" in failed
    assert press(meter, channel, **steps) == (None, None)
    assert fake.output[channel] is False
