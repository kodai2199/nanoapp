"""What each call sends and says, by what the worker knows of the channel and what the
instrument is."""

import io

import pytest

from nanoapp_sdk import experiment, testing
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


def press_zero(meter, channel):
    """Zero as the app presses it, through the driver's worker: look, walk, safe. The
    walk's error (or None) and what ``safe`` says of the channel."""
    worker = _DriverWorker("x:y", lambda: meter, io.BytesIO(), io.BytesIO())
    worker._connected = True
    binding = {"name": "m", "channel": channel, "kind": "DCMeter", "limits": {}}
    worker._begin(RunBegin.from_json({"run": 1, "bindings": [binding]}))

    def call(method, *args):
        message = {"run": 1, "name": "m", "method": method, "args": list(args)}
        return worker._call(Call.from_json(message))["value"]

    failed = None
    try:
        if call("_look") != 0.0:
            call("set_voltage", 0.0)
    except Exception as error:
        failed = str(error)
    said = worker._safe(Safe.from_json({"run": 1}))["results"]["m"]
    worker._end(RunEnd.from_json({"run": 1}))
    return failed, said


def known(meter, channel, knowledge):
    """Bring the worker to what it knows of the channel."""
    if knowledge in ("metered", "put back"):
        meter.start_meter(channel, "voltmeter", 5.0)
    if knowledge == "put back":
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
        "0 A": LIVE,
        "current": LIVE,
        "voltage": ["v 0.5"],
    },
    "set_voltage 0": {"off": ["v 0"], "0 A": LIVE, "current": LIVE, "voltage": ["v 0"]},
}
CONFIGURE = {"off": ["volts"], "0 A": LIVE, "current": LIVE, "voltage": ["volts"]}
VOLTMETER = {
    "off": ["amps", "on"],
    "0 A": NOT_OFF,
    "current": NOT_OFF,
    "voltage": NOT_OFF,
}
# (call, knowledge) -> per instrument state: the writes, or the words of the refusal
TABLE = {
    ("end_meter", "never"): {
        "off": [],
        "0 A": ["off"],
        "current": LIVE,
        "voltage": [],
    },
    ("end_meter", "metered"): dict.fromkeys(INSTRUMENT, METERED),
    ("end_meter", "put back"): dict.fromkeys(INSTRUMENT, []),
    ("end_meter", "source"): {
        "off": [],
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
    **{
        ("set_current_limit", k): CONFIGURE for k in ("never", "put back", "source")
    },
    ("set_current_limit", "metered"): dict.fromkeys(INSTRUMENT, METER),
    **{("start_meter", k): VOLTMETER for k in ("never", "put back")},
    ("start_meter", "metered"): dict.fromkeys(INSTRUMENT, ONCE),
    ("start_meter", "source"): dict.fromkeys(INSTRUMENT, ONCE),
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
    if isinstance(said, str):
        with pytest.raises(Exception, match=said):
            CALLS[call](meter, channel)
        assert fake.writes[before:] == []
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
    failed, said = press_zero(meter, channel)
    assert "switch it off at the instrument" in failed
    assert "switch it off at the instrument" in said
    assert fake.output[channel] is True and fake.writes == []
    fake.preset(channel, on=False)  # as the user does, at the instrument
    assert press_zero(meter, channel) == (None, None)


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
