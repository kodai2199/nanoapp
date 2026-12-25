"""The Keithley as a DC meter: voltmeter, ammeter or as it is, put back as found."""

import pytest

from nanoapp_sdk import LimitError, experiment, testing
from nanoapp_sdk.runtime.control import Control

from keithley.base import InstrumentError, LiveOutputError
from keithley.kinds import DCMeter
from keithley.scpi import KeithleySCPI
from keithley.tsp import Keithley2612

ALL = ("2400", "2420", "6430", "2612", "2612B")
CHANNEL = {model: "a" if model.startswith("2612") else "out" for model in ALL}
OFF_MESSAGE = "The output is off: use it as a voltmeter or an ammeter"


@pytest.fixture
def waits(monkeypatch):
    """The waits a run asks for, in order with the writes: ``("wait", seconds)`` in ``fake.lines``."""

    def watch(fake):
        monkeypatch.setattr(
            Control, "sleep", lambda self, seconds: fake.lines.append(("wait", seconds))
        )

    return watch


def probe(mode, limit=None):
    @experiment(name="Probe", columns={"v": "V", "i": "A"})
    def probe(run, meter: DCMeter):
        meter.start_meter(mode, limit)
        run.emit(v=meter.meter_voltage(), i=meter.meter_current())

    return probe


def run(driver, channel, experiment_, limits=None):
    result = testing.start(
        experiment_, roles={"meter": (driver, channel)}, limits=limits
    ).wait()
    assert result.state == "done", result.error
    return result


def levels(fake):
    """The voltages written as levels, in order."""
    return [
        float(text.rsplit(" ", 1)[1])
        for text in fake.writes
        if text.startswith((":SOUR:VOLT:LEV", "smua.source.levelv ="))
    ]


def test_the_meter_kind_is_what_the_plan_says():
    assert DCMeter.methods == (
        "start_meter",
        "meter_voltage",
        "meter_current",
        "end_meter",
        "set_voltage",  # the walks of a live output, under the channel's steps
        "measure_voltage",
    )
    assert DCMeter.safe == "end_meter" and DCMeter.at_end == ("zero",)
    for driver, channels in ((KeithleySCPI, ["out"]), (Keithley2612, ["a", "b"])):
        spec = driver.__nanoapp__.spec
        assert [k.name for k in spec.kinds] == ["SourceMeter", "DCMeter"]
        assert {c.name: c.kinds for c in spec.channels} == {
            c: ("SourceMeter", "DCMeter") for c in channels
        }


@pytest.mark.parametrize("model", ALL)
def test_voltmeter_sources_zero_amps(connect, model):
    meter, fake = connect(model)
    channel = CHANNEL[model]
    fake.preset(channel, on=False, external=0.35)
    result = run(meter, channel, probe("voltmeter", 5.0))
    assert result.points[0]["v"] == pytest.approx(0.35)
    assert result.points[0]["i"] == 0.0
    # the run's end put it back: off, and the voltage source function again
    assert (fake.output[channel], fake.func[channel]) == (False, "VOLT")
    assert levels(fake) == [] and fake.ilevel[channel] == 0.0
    assert fake.vlimit[channel] == 5.0
    lines = fake.writes
    on = next(
        i for i, line in enumerate(lines) if line.endswith(("OUTP ON", "OUTPUT_ON"))
    )
    assert any("CURR" in line or "DCAMPS" in line for line in lines[:on])
    assert any("PROT 5" in line or "limitv = 5" in line for line in lines[:on])


@pytest.mark.parametrize(
    "model, limit",
    [("2400", 0.01), ("2400", 250.0), ("2420", 100.0), ("6430", 1e-4), ("2612", 0.001)],
)
def test_a_voltmeter_limit_outside_the_model_is_refused(connect, model, limit):
    meter, fake = connect(model)
    with pytest.raises(LimitError, match="voltage limit"):
        meter.start_meter(CHANNEL[model], "voltmeter", limit)
    assert fake.writes == []


def test_the_voltmeter_limits_of_each_model(connect):
    for model, limit in (
        ("2400", 0.02),
        ("2400", 200.0),
        ("2420", 60.0),
        ("6430", 2e-4),
    ):
        meter, fake = connect(model)
        meter.start_meter("out", "voltmeter", limit)
        assert fake.vlimit["out"] == limit


@pytest.mark.parametrize("model", ["2420", "2612"])
def test_ammeter_walks_to_zero_first(connect, model):
    meter, fake = connect(model)
    channel = CHANNEL[model]
    fake.preset(channel, on=True, level=2.5)
    result = run(meter, channel, probe("ammeter", 1e-3), {"max_step": 1.0})
    assert levels(fake) == pytest.approx(
        [5 / 3, 5 / 6, 0.0, 0.0]
    )  # in steps, then the end
    assert result.points[0]["v"] == 0.0 and result.points[0]["i"] == 0.0
    walked = [
        i for i, line in enumerate(fake.writes) if "LEV" in line or "levelv" in line
    ]
    limited = next(
        i for i, line in enumerate(fake.writes) if "PROT" in line or "limiti" in line
    )
    assert walked[2] < limited  # the level reached 0 V before the protection was set
    assert (
        fake.output[channel] and fake.level[channel] == 0.0
    )  # found on: left on, at 0 V


@pytest.mark.parametrize("model", ["2420", "2612"])
def test_live_source_function_never_switched(connect, model):
    meter, fake = connect(model)
    channel = CHANNEL[model]
    fake.preset(channel, on=True, level=1.0)
    with pytest.raises(
        LiveOutputError, match="Switch the output off before using it as a voltmeter"
    ):
        meter.start_meter(channel, "voltmeter", 10.0)
    assert fake.writes == [] and fake.func[channel] == "VOLT"
    meter.start_meter(channel, "ammeter", 1e-3)
    meter.end_meter(channel)
    assert not any(
        ("SOUR:FUNC" in line or "source.func" in line) for line in fake.writes
    )
    assert fake.func[channel] == "VOLT" and fake.output[channel]


@pytest.mark.parametrize("model", ["2420", "2612"])
def test_an_ammeter_on_a_live_current_source_is_refused(connect, model):
    meter, fake = connect(model)
    channel = CHANNEL[model]
    fake.preset(channel, on=True, func="CURR")
    with pytest.raises(LiveOutputError):
        meter.start_meter(channel, "ammeter", 1e-3)
    assert fake.writes == []


@pytest.mark.parametrize("model", ["2420", "2612"])
def test_as_is_refused_with_output_off(connect, model):
    meter, fake = connect(model)
    channel = CHANNEL[model]
    fake.preset(channel, on=False)
    with pytest.raises(RuntimeError, match=OFF_MESSAGE):
        meter.start_meter(channel, "as_is", None)
    assert fake.writes == []


@pytest.mark.parametrize("model", ["2420", "2612"])
def test_as_is_reads_and_changes_nothing(connect, model):
    meter, fake = connect(model)
    channel = CHANNEL[model]
    fake.preset(channel, on=True, level=0.5)
    result = run(meter, channel, probe("as_is"))
    assert result.points[0]["v"] == pytest.approx(0.5)
    assert result.points[0]["i"] == pytest.approx(0.5 / 1e6)
    assert fake.writes == []


@pytest.mark.parametrize("model", ["2420", "2612"])
def test_end_meter_puts_back_as_found(connect, model):
    meter, fake = connect(model)
    channel = CHANNEL[model]
    # switched on in the run: 0 and off, whichever mode
    for mode, limit in (("voltmeter", 5.0), ("ammeter", 1e-3)):
        fake.preset(channel, on=False)
        run(meter, channel, probe(mode, limit))
        assert (fake.output[channel], fake.level[channel]) == (False, 0.0)
        assert fake.func[channel] == "VOLT" and fake.ilevel[channel] == 0.0
    # found on: 0 V, and on
    fake.preset(channel, on=True, level=3.0)
    run(meter, channel, probe("ammeter", 1e-3))
    assert (fake.output[channel], fake.level[channel]) == (True, 0.0)
    assert fake.func[channel] == "VOLT"


@pytest.mark.parametrize("model", ["2420", "2612"])
def test_end_meter_without_a_start_writes_nothing(connect, model):
    meter, fake = connect(model)
    meter.end_meter(CHANNEL[model])
    assert fake.writes == []


@pytest.mark.parametrize("model", ["2420", "2612"])
def test_a_failed_run_still_ends_the_meter(connect, model):
    meter, fake = connect(model)
    channel = CHANNEL[model]
    fake.preset(channel, on=False)

    @experiment(name="Fails", columns={"v": "V"})
    def fails(run, meter: DCMeter):
        meter.start_meter("voltmeter", 5.0)
        raise RuntimeError("boom")

    result = testing.start(fails, roles={"meter": (meter, channel)}).wait()
    assert result.state != "done"
    assert fake.output[channel] is False and fake.func[channel] == "VOLT"


@pytest.mark.parametrize("model", ["2420", "2612"])
def test_a_meter_needs_a_start_and_a_known_mode(connect, model):
    meter, fake = connect(model)
    channel = CHANNEL[model]
    with pytest.raises(RuntimeError, match="start_meter"):
        meter.meter_voltage(channel)
    with pytest.raises(RuntimeError, match="start_meter"):
        meter.meter_current(channel)
    with pytest.raises(ValueError, match="voltmeter"):
        meter.start_meter(channel, "ohms", 1.0)
    assert fake.writes == []


@pytest.mark.parametrize("model", ["2420", "2612"])
def test_a_refused_setup_names_the_instruments_error(connect, model):
    meter, fake = connect(model)
    channel = CHANNEL[model]
    fake.refuse["PROT"] = '-221,"Settings conflict"'
    fake.refuse["limitv"] = '-221,"Settings conflict"'
    with pytest.raises(InstrumentError, match="Settings conflict"):
        meter.start_meter(channel, "voltmeter", 5.0)
    assert fake.output[channel] is False


@pytest.mark.parametrize("model", ["2420", "2612"])
def test_one_run_source_or_meter(connect, model):
    meter, fake = connect(model)
    channel = CHANNEL[model]
    # a meter, then a source on the same channel
    meter.start_meter(channel, "voltmeter", 5.0)
    with pytest.raises(RuntimeError, match="meter"):
        meter.set_current_limit(channel, 1e-6)
    meter.end_meter(channel)
    meter.set_current_limit(channel, 1e-6)  # free again
    # a source, then a meter on the same channel
    meter.set_voltage(channel, 0.5)
    with pytest.raises(RuntimeError, match="source"):
        meter.start_meter(channel, "voltmeter", 5.0)
    meter.set_voltage(channel, 0.0)  # walked back: the source's run is over
    meter.start_meter(channel, "ammeter", 1e-3)
    meter.end_meter(channel)


STEPS = {"max_step": 0.1, "step_delay": 0.05}


def steps_of(fake):
    """``(level, wait before it)`` for every level written: the walk's levels and its pace."""
    found, wait = [], None
    for kind, text in fake.lines:
        if kind == "wait":
            wait = text
        elif text.startswith((":SOUR:VOLT:LEV", "smua.source.levelv =")):
            found.append((float(text.rsplit(" ", 1)[1]), wait))
            wait = None
    return found


@pytest.mark.parametrize("model", ["2420", "2612"])
def test_an_ammeter_walks_a_live_output_under_the_channels_steps(connect, waits, model):
    meter, fake = connect(model)
    channel = CHANNEL[model]
    waits(fake)
    fake.preset(channel, on=True, level=2.0)
    run(meter, channel, probe("ammeter", 1e-3), STEPS)
    walk = steps_of(fake)[:-1]  # the last write is end_meter's, from 0 V
    assert [level for level, _ in walk] == pytest.approx(
        [2.0 - 0.1 * n for n in range(1, 21)], abs=1e-9
    )
    assert [wait for _, wait in walk] == [None] + [0.05] * 19  # none before the first


@pytest.mark.parametrize("model", ["2420", "2612"])
@pytest.mark.parametrize("found_on", [False, True])
def test_end_meter_walks_to_zero_under_the_channels_steps(
    connect, waits, model, found_on
):
    meter, fake = connect(model)
    channel = CHANNEL[model]
    waits(fake)
    fake.preset(channel, on=found_on, level=0.0)

    @experiment(name="Leave", columns={"v": "V"})
    def leave(run, meter: DCMeter):
        meter.start_meter("ammeter", 1e-3)
        fake.level[channel] = 0.5  # a level the run left on the output
        fake.lines.clear()
        run.emit(v=0.0)

    run(meter, channel, leave, STEPS)
    walk = steps_of(fake)
    assert [level for level, _ in walk] == pytest.approx(
        [0.5 - 0.1 * n for n in range(1, 6)], abs=1e-9
    )
    assert [wait for _, wait in walk] == [None] + [0.05] * 4
    assert fake.level[channel] == 0.0 and fake.output[channel] is found_on


def test_a_walk_too_long_for_the_steps_is_refused_and_nothing_is_written(connect):
    meter, fake = connect("2420")
    fake.preset("out", on=True, level=2.0)
    result = testing.start(
        probe("ammeter", 1e-3),
        roles={"meter": (meter, "out")},
        limits={"max_step": 1e-7},  # 2 V in 20 million steps: past MAX_STEPS
    ).wait()
    assert result.state == "failed" and "steps" in str(result.error)
    assert levels(fake) == []


@pytest.mark.parametrize("model", ["2420", "2612"])
def test_a_level_set_with_no_meter_started_ends_at_zero(connect, model):
    meter, fake = connect(model)
    channel = CHANNEL[model]
    fake.preset(channel, on=False)

    @experiment(name="Poke", columns={"v": "V"})
    def poke(run, meter: DCMeter):
        meter.set_voltage(0.1)

    run(meter, channel, poke)
    assert levels(fake)[-1] == 0.0


@pytest.mark.parametrize("model", ["2420", "2612"])
def test_a_level_goes_on_under_the_channels_current_limit(connect, model):
    meter, fake = connect(model)
    channel = CHANNEL[model]
    fake.preset(channel, on=False)
    fake.limit[channel] = 1.0  # as an earlier use left it
    seen = []

    @experiment(name="Poke", columns={"v": "V"})
    def poke(run, meter: DCMeter):
        meter.set_voltage(0.1)
        seen.append((fake.output[channel], fake.limit[channel]))

    run(meter, channel, poke, limits={"meter": {"current_limit": 1e-6}})
    assert seen == [(True, 1e-6)]


@pytest.mark.parametrize("model", ["2420", "2612"])
def test_a_meter_start_that_fails_mid_walk_still_ends_at_zero(connect, model):
    meter, fake = connect(model)
    channel = CHANNEL[model]
    fake.preset(channel, on=True, level=3.0)
    write, seen = fake.write, []

    def second_step_lost(text):
        if text.startswith((":SOUR:VOLT:LEV", "smua.source.levelv =")):
            seen.append(text)
            if len(seen) == 2:
                raise OSError("bus")
        write(text)

    fake.write = second_step_lost

    result = testing.start(
        probe("ammeter", 1e-3),
        roles={"meter": (meter, channel)},
        limits={"meter": {"max_step": 1.0}},
    ).wait()
    assert result.state != "done"
    assert levels(fake)[-1] == 0.0


def break_once(meter, name, *, after=False):
    """The next call of ``name`` raises, ``after`` doing what it does when asked."""
    real = getattr(meter, name)

    def broken(*args):
        setattr(meter, name, real)
        if after:
            real(*args)
        raise OSError("no reply")

    setattr(meter, name, broken)


@pytest.mark.parametrize("model", ["2420", "2612"])
def test_what_a_meter_must_undo_is_kept_until_it_is_undone(connect, model):
    meter, fake = connect(model)
    channel = CHANNEL[model]
    # the output is switched on, and the reply is lost
    break_once(meter, "_output_on", after=True)
    with pytest.raises(OSError):
        meter.start_meter(channel, "voltmeter", 5.0)
    meter.end_meter(channel)
    assert (fake.output[channel], fake.func[channel]) == (False, "VOLT")
    # switching it off fails: the next end_meter tries again
    meter.start_meter(channel, "voltmeter", 5.0)
    break_once(meter, "_output_off")
    with pytest.raises(OSError):
        meter.end_meter(channel)
    assert fake.output[channel] is True
    meter.end_meter(channel)
    assert (fake.output[channel], fake.func[channel]) == (False, "VOLT")


@pytest.mark.parametrize("model", ["2420", "2612"])
def test_a_run_on_a_new_connection_leaves_what_it_did_not_switch_on(connect, model):
    meter, fake = connect(model)
    channel = CHANNEL[model]
    meter.start_meter(channel, "voltmeter", 5.0)
    meter.connect("GPIB0::24::INSTR")  # as a worker started again: no record
    meter.end_meter(channel)  # 0 A: a person's Zero switches it off (test_states.py)
    assert fake.output[channel] is True
    fake.preset(channel, on=True, level=3.4)
    before = len(fake.writes)
    meter.end_meter(channel)
    assert fake.output[channel] is True and len(fake.writes) == before
    fake.preset(channel, on=True, func="CURR")
    fake.ilevel[channel] = 1e-6  # a current somebody set: refused, said, left
    with pytest.raises(LiveOutputError, match="switch it off at the instrument"):
        meter.end_meter(channel)
    assert fake.output[channel] is True and len(fake.writes) == before


@pytest.mark.parametrize("model", ["2420", "2612"])
@pytest.mark.parametrize(
    "mode,volts",
    [("as_is", 0.2), ("as_is", 2.0), ("as_is", float("nan")), (None, 500.0)],
    ids=["a-meter", "bound", "bad-value", "envelope"],
)
def test_a_set_refused_before_anything_is_sent_moves_nothing(
    connect, model, mode, volts
):
    meter, fake = connect(model)
    channel = CHANNEL[model]
    fake.preset(channel, on=True, level=0.5)

    @experiment(name="Refused", columns={"v": "V"})
    def refused(run, meter: DCMeter):
        if mode:
            meter.start_meter(mode, None)
        meter.set_voltage(volts)

    result = testing.start(
        refused,
        roles={"meter": (meter, channel)},
        limits={"meter": {"max_voltage": 1000.0 if mode is None else 1.0}},
    ).wait()
    assert result.state == "failed"
    assert levels(fake) == []


@pytest.mark.parametrize("model", ["2420", "2612"])
def test_a_refused_set_after_one_that_returned_still_ends_at_zero(connect, model):
    meter, fake = connect(model)
    channel = CHANNEL[model]
    fake.preset(channel, on=False)

    @experiment(name="Poke twice", columns={"v": "V"})
    def poke(run, meter: DCMeter):
        meter.set_voltage(0.3)
        meter.set_voltage(500.0)

    testing.start(
        poke,
        roles={"meter": (meter, channel)},
        limits={"meter": {"max_voltage": 1000.0}},
    ).wait()
    assert levels(fake) == [0.3, 0.0]
