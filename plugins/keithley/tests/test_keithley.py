import re
import sys
import types
from pathlib import Path

import pytest
from scripted import IDN, ScriptedKeithley

from nanoapp_sdk import LimitError, experiment, kinds, testing
from nanoapp_sdk.manifest import Manifest
from nanoapp_sdk.runtime.control import Control
from nanoapp_sdk.runtime.engine import Binding, Link

from keithley import link
from keithley.base import InstrumentError, LiveOutputError
from keithley.scpi import KeithleySCPI
from keithley.tsp import Keithley2612

ALL = ("2400", "2420", "6430", "2612", "2612B")
CHANNEL = {model: "a" if model.startswith("2612") else "out" for model in ALL}


@experiment(name="Level", columns={"v": "V", "i": "A"})
def level(run, out: kinds.SourceMeter):
    out.set_voltage(2.0)
    run.emit(v=out.measure_voltage(), i=out.measure_current())


@experiment(name="Look", columns={"v": "V", "i": "A"})
def look(run, out: kinds.SourceMeter):
    run.emit(v=out.measure_voltage(), i=out.measure_current())


def run(meter, channel, experiment_, **options):
    result = testing.start(
        experiment_, roles={"out": (meter, channel)}, **options
    ).wait()
    assert result.state == "done", result.error
    return result


def test_the_manifest_matches_the_code():
    testing.check_plugin(Path(__file__).parent.parent)


def test_the_drivers_are_declared_with_their_channels():
    declared = Manifest.read(".").spec("keithley.tsp:Keithley2612")
    assert declared.name == {"en": "Keithley 2612", "it": "Keithley 2612"}
    assert [c.name for c in declared.channels] == ["a", "b"]
    assert [c.name for c in KeithleySCPI.__nanoapp__.spec.channels] == ["out"]


@pytest.mark.parametrize("model", ALL)
def test_no_reset_line_is_ever_sent(connect, model):
    meter, fake = connect(model)
    channel = CHANNEL[model]
    run(meter, channel, level)
    meter.disconnect()
    lines = " ".join(fake.all_lines()).lower()
    assert "*rst" not in lines and "reset" not in lines


def test_the_sources_hold_no_reset_either():
    for module in ("base", "scpi", "tsp"):
        text = open(f"keithley/{module}.py", encoding="utf-8").read().lower()
        assert not re.search(r"\*rst|reset\(", text)


@pytest.mark.parametrize("model", ALL)
def test_connect_and_identify_only_read(monkeypatch, model):
    channel = CHANNEL[model]
    fake = ScriptedKeithley(model)
    fake.preset(channel, on=True, level=7.0)
    meter = Keithley2612() if fake.tsp else KeithleySCPI()
    monkeypatch.setattr(link, "open_link", lambda address: fake)
    meter.connect("GPIB0::24::INSTR")
    assert meter.identify() == IDN[model]
    assert fake.writes == []
    assert fake.output[channel] and fake.level[channel] == 7.0


def test_an_unknown_idn_is_refused_with_its_answer(connect):
    idn = "HEWLETT-PACKARD,34401A,0,10-5-2"
    with pytest.raises(ConnectionError, match="34401A"):
        connect("2400", idn=idn)


def test_the_scpi_driver_refuses_a_2612_and_the_2612_driver_a_2400(monkeypatch):
    for fake, meter in (
        (ScriptedKeithley("2612"), KeithleySCPI()),
        (ScriptedKeithley("2400"), Keithley2612()),
    ):
        monkeypatch.setattr(link, "open_link", lambda address, fake=fake: fake)
        with pytest.raises(ConnectionError, match="it answers"):
            meter.connect("GPIB0::1::INSTR")
        assert fake.closed and fake.writes == []


def test_a_link_that_does_not_open_says_nothing_answers(monkeypatch):
    def refuse(address):
        raise OSError("no such board")

    monkeypatch.setattr(link, "open_link", refuse)
    with pytest.raises(ConnectionError, match="nothing answers at GPIB0::9::INSTR"):
        KeithleySCPI().connect("GPIB0::9::INSTR")


@pytest.mark.parametrize("model", ALL)
def test_the_current_limit_is_sent_before_the_first_level(connect, model):
    meter, fake = connect(model)
    run(meter, CHANNEL[model], level)
    writes = fake.writes
    limit = next(
        i for i, line in enumerate(writes) if "PROT" in line or "limiti" in line
    )
    first = next(
        i for i, line in enumerate(writes) if "LEV" in line or "levelv" in line
    )
    assert limit < first
    assert fake.limit[CHANNEL[model]] == 1e-6  # the SDK's default, 1 uA


@pytest.mark.parametrize(
    "model, call, args",
    [
        ("2400", "set_current_limit", (1e-10,)),
        ("2400", "set_current_limit", (2.0,)),
        ("2420", "set_current_limit", (4.0,)),
        ("6430", "set_current_limit", (0.2,)),
        ("2612", "set_current_limit", (1e-9,)),
        ("2612B", "set_current_limit", (2.0,)),
        ("2400", "set_voltage", (250.0,)),
        ("2420", "set_voltage", (-64.0,)),
        ("2612", "set_voltage", (203.0,)),
    ],
)
def test_out_of_table_values_are_refused_unsent(connect, model, call, args):
    meter, fake = connect(model)
    channel = CHANNEL[model]
    before = len(fake.lines)
    with pytest.raises(LimitError):
        getattr(meter, call)(channel, *args)
    assert fake.lines[before:] == []


def test_the_2420_envelope_follows_the_current_limit(connect):
    meter, fake = connect("2420")
    meter.set_current_limit("out", 3.0)
    meter.set_voltage("out", 20.0)
    with pytest.raises(LimitError, match="lower the current limit"):
        meter.set_voltage("out", 30.0)
    meter.set_current_limit("out", 1.0)
    meter.set_voltage("out", 60.0)
    assert fake.level["out"] == 60.0
    with pytest.raises(LimitError):
        meter.set_current_limit("out", 3.0)  # 60 V is up, 3 A would break the envelope


def test_the_2612_envelope_follows_the_current_limit(connect):
    meter, fake = connect("2612")
    meter.set_current_limit("a", 1.5)
    meter.set_voltage("a", 20.0)
    with pytest.raises(LimitError):
        meter.set_voltage("a", 21.0)
    meter.set_current_limit("a", 0.1)
    meter.set_voltage("a", 200.0)
    assert fake.level["a"] == 200.0


@pytest.mark.parametrize("model", ALL)
def test_a_live_current_source_is_refused_and_nothing_switched(monkeypatch, model):
    channel = CHANNEL[model]
    fake = ScriptedKeithley(model)
    fake.preset(channel, on=True, func="CURR", level=1e-3)
    meter = Keithley2612() if fake.tsp else KeithleySCPI()
    monkeypatch.setattr(link, "open_link", lambda address: fake)
    meter.connect("GPIB0::24::INSTR")
    with pytest.raises(LiveOutputError, match="sourcing current"):
        meter.set_current_limit(channel, 1e-6)
    assert fake.writes == []
    assert fake.output[channel] and fake.func[channel] == "CURR"


def test_a_live_voltage_output_keeps_its_level_through_the_configuration(connect):
    meter, fake = connect("2400")
    fake.preset("out", on=True, level=15.0)
    meter.set_current_limit("out", 1e-6)
    assert fake.output["out"] and fake.level["out"] == 15.0
    assert meter.measure_voltage("out") == 15.0


@pytest.mark.parametrize("model", ("2400", "2612"))
def test_an_instrument_error_is_raised_with_its_text(connect, model):
    meter, fake = connect(model)
    fake.refuse["PROT" if model == "2400" else "limiti"] = '-221,"Settings conflict"'
    with pytest.raises(InstrumentError, match="Settings conflict") as caught:
        meter.set_current_limit(CHANNEL[model], 1e-6)
    assert "-221" in str(caught.value)


def test_an_error_already_in_the_queue_is_not_blamed_on_the_setup(connect):
    meter, fake = connect("2400")
    fake.errors.append('-113,"Undefined header"')
    meter.set_current_limit("out", 1e-6)
    assert fake.errors == []


@pytest.mark.parametrize("model", ALL)
def test_no_auto_output_on(connect, model):
    meter, fake = connect(model)
    channel = CHANNEL[model]
    meter.set_current_limit(channel, 1e-6)
    assert (
        meter.measure_voltage(channel) == 0.0 and meter.measure_current(channel) == 0.0
    )
    fake.level[channel] = 3.0
    assert (
        meter.measure_voltage(channel) == 0.0
    )  # what is at the terminals, not the level
    assert not fake.output[channel]
    lines = " ".join(fake.all_lines())
    assert ":READ?" not in lines and ":MEAS?" not in lines and ":INIT" not in lines
    assert "measure.v(" not in lines and "measure.i(" not in lines


@pytest.mark.parametrize("model", ALL)
def test_a_run_that_only_looks_reads_nothing_while_the_output_is_off(connect, model):
    meter, fake = connect(model)
    result = run(meter, CHANNEL[model], look)
    assert result.points[0]["v"] == 0.0 and result.points[0]["i"] == 0.0
    # the SDK's walk back to 0 V ends the run with set_voltage(0), which leaves the output off
    lines = " ".join(fake.all_lines())
    assert (
        ":READ?" not in lines
        and ":MEAS?" not in lines
        and "measure.v(" not in lines
        and "measure.i(" not in lines
    )


@pytest.mark.parametrize("model", ALL)
def test_zero_volts_does_not_switch_an_output_that_is_off(connect, model):
    meter, fake = connect(model)
    channel = CHANNEL[model]
    meter.set_current_limit(channel, 1e-6)
    meter.set_voltage(channel, 0.0)  # the walk back to zero of a run that only measured
    assert not fake.output[channel]
    assert not any("OUTP ON" in line or "OUTPUT_ON" in line for line in fake.writes)
    meter.set_voltage(channel, 1.0)  # a real level still switches it on
    assert fake.output[channel]


@pytest.mark.parametrize("model", ALL)
def test_the_output_goes_on_with_the_first_level_and_stays_on_at_zero(connect, model):
    meter, fake = connect(model)
    channel = CHANNEL[model]
    result = run(meter, channel, level)
    assert result.points[0]["v"] == 2.0
    assert (
        result.points[0]["i"] == 1e-6
    )  # 2 uA through the resistor, held at the 1 uA limit
    assert fake.output[channel] and fake.level[channel] == 0.0
    writes = fake.writes
    on = next(
        i for i, line in enumerate(writes) if "OUTP ON" in line or "OUTPUT_ON" in line
    )
    first = next(
        i for i, line in enumerate(writes) if "LEV" in line or "levelv" in line
    )
    assert first < on
    assert not any("OUTP OFF" in line or "OUTPUT_OFF" in line for line in writes)
    meter.disconnect()
    assert fake.closed and fake.output[channel]


def test_the_2612_channels_are_independent(connect):
    meter, fake = connect("2612")
    meter.set_current_limit("a", 1e-3)
    meter.set_current_limit("b", 1e-6)
    meter.set_voltage("a", 5.0)
    assert fake.output == {"a": True, "b": False}
    assert fake.level == {"a": 5.0, "b": 0.0}
    assert fake.limit == {"a": 1e-3, "b": 1e-6}
    assert meter.measure_voltage("b") == 0.0 and meter.measure_current("b") == 0.0
    assert meter.measure_current("a") == pytest.approx(5e-6)
    meter.set_voltage("b", -3.0)
    assert fake.level == {"a": 5.0, "b": -3.0}


def test_a_run_drives_both_2612_channels(connect):
    @experiment(name="Two", columns={"va": "V", "vb": "V"})
    def two(run, gate: kinds.SourceMeter, drain: kinds.SourceMeter):
        gate.set_voltage(3.0)
        drain.set_voltage(1.0)
        run.emit(va=gate.measure_voltage(), vb=drain.measure_voltage())

    meter, fake = connect("2612")
    roles = {"gate": (meter, "a"), "drain": (meter, "b")}
    result = testing.start(two, roles=roles).wait()
    assert result.state == "done", result.error
    assert (result.points[0]["va"], result.points[0]["vb"]) == (3.0, 1.0)
    assert fake.output == {"a": True, "b": True} and fake.level == {"a": 0.0, "b": 0.0}


def test_a_run_refuses_a_level_beyond_the_table_unsent(connect):
    meter, fake = connect("2420")
    result = testing.start(
        level,
        roles={"out": (meter, "out")},
        limits={"max_voltage": 1000.0, "current_limit": 3.0},
    ).wait()
    assert result.state == "done"  # 2 V is in the envelope at 3 A
    result = testing.start(
        level, params={}, roles={"out": (meter, "out")}, limits={"current_limit": 5.0}
    ).wait()
    assert result.state == "failed" and result.error.type == "LimitError"


def _bus(monkeypatch, instruments):
    monkeypatch.setattr(link, "list_resources", lambda: list(instruments))

    def open_link(address):
        fake = instruments[address]
        if isinstance(fake, Exception):
            raise fake
        return fake

    monkeypatch.setattr(link, "open_link", open_link)


def test_discover_lists_the_known_models_and_reports_488_1(monkeypatch):
    bus = {
        "GPIB0::5::INSTR": ScriptedKeithley("2400"),
        "GPIB0::6::INSTR": ScriptedKeithley("2420", mep=0),
        "GPIB0::7::INSTR": ScriptedKeithley("2400", idn="Agilent,34401A,0,1"),
        "GPIB0::8::INSTR": OSError("timeout"),
        "GPIB0::9::INSTR": ScriptedKeithley("2612"),
    }
    _bus(monkeypatch, bus)
    found = dict(KeithleySCPI().discover())
    assert list(found) == ["GPIB0::5::INSTR", "GPIB0::6::INSTR"]
    assert found["GPIB0::5::INSTR"] == "Keithley 2400, serial 4012345"
    assert (
        "488.1 mode: switch it to SCPI in MENU › COMMUNICATION"
        in found["GPIB0::6::INSTR"]
    )
    assert "488.1" not in found["GPIB0::5::INSTR"]
    assert dict(Keithley2612().discover()) == {
        "GPIB0::9::INSTR": "Keithley 2612, serial 1234567"
    }
    assert all(fake.closed for fake in bus.values() if hasattr(fake, "closed"))
    assert all(fake.writes == [] for fake in bus.values() if hasattr(fake, "writes"))


def test_a_probe_that_fails_halfway_skips_only_its_address(monkeypatch):
    class Deaf(ScriptedKeithley):
        def query(self, command):
            if command.startswith(":SYST"):
                raise OSError("timeout")
            return super().query(command)

    _bus(
        monkeypatch,
        {"GPIB0::1::INSTR": Deaf("2400"), "GPIB0::2::INSTR": ScriptedKeithley("6430")},
    )
    assert [a for a, _ in KeithleySCPI().discover()] == ["GPIB0::2::INSTR"]


def test_the_real_link_wraps_pyvisa_and_is_imported_late(monkeypatch):
    assert "pyvisa" not in sys.modules
    calls = []

    class Resource:
        def write(self, text):
            calls.append(text)

        def query(self, text):
            return "answer\n"

        def close(self):
            calls.append("close")

    class Manager:
        def open_resource(self, address):
            calls.append(address)
            return Resource()

        def list_resources(self, query):
            return (f"found {query}",)

    fake = types.SimpleNamespace(ResourceManager=Manager)
    monkeypatch.setitem(sys.modules, "pyvisa", fake)
    opened = link.open_link("GPIB0::1::INSTR")
    opened.write("x")
    assert opened.query("y") == "answer"
    opened.close()
    assert calls == ["GPIB0::1::INSTR", "x", "close"]
    assert link.list_resources() == ["found GPIB?*::INSTR"]


def test_no_visa_backend_means_nothing_to_list(monkeypatch):
    def no_backend():
        raise ValueError("Could not locate a VISA implementation")

    monkeypatch.setitem(
        sys.modules, "pyvisa", types.SimpleNamespace(ResourceManager=no_backend)
    )
    assert link.list_resources() == []


def test_with_pyvisa_py_only_gpib_is_asked(monkeypatch):
    """pyvisa-py's own list asks every interface, and its network one waits a second."""
    pytest.importorskip("pyvisa_py")
    from pyvisa_py.highlevel import PyVisaLibrary

    def every_interface(self, session, query="?*::INSTR"):
        raise AssertionError("asked every interface, the network one included")

    monkeypatch.setattr(PyVisaLibrary, "list_resources", every_interface)
    assert isinstance(link.list_resources(), list)


@experiment(name="Edge", columns={"v": "V"})
def edge(run, out: kinds.SourceMeter):
    out.jump(20.0)
    run.emit(v=out.measure_voltage())


@experiment(name="Level check", columns={"v": "V"})
def level_check(run, out: kinds.SourceMeter):
    out.check_level(30.0)
    run.emit(v=0.0)


def test_jump_is_one_command(connect):
    meter, fake = connect("2420")
    run(
        meter,
        "out",
        edge,
        limits={"max_edge": 25.0, "max_step": 1.0, "max_voltage": 40.0},
    )
    sets = [line for line in fake.writes if line.startswith(":SOUR:VOLT:LEV")]
    assert float(sets[0].split()[1]) == 20.0  # one command up, not 1 V steps
    assert float(sets[1].split()[1]) == 19.0  # the walk back to 0 V keeps its steps


def test_check_level_uses_envelope(connect):
    meter, fake = connect("2420")
    result = testing.start(
        level_check,
        roles={"out": (meter, "out")},
        limits={"current_limit": 3.0, "max_voltage": 100.0},
    ).wait()
    assert result.state == "failed" and "envelope" in result.error.message
    assert fake.level.get("out", 0.0) == 0.0  # nothing was driven
    ok = testing.start(
        level_check,
        roles={"out": (meter, "out")},
        limits={"current_limit": 1.0, "max_voltage": 100.0},
    ).wait()
    assert ok.state == "done", ok.error


@pytest.mark.parametrize("model", ("2420", "2612"))
def test_output_check_on_stops(connect, model):
    meter, fake = connect(model)
    channel = CHANNEL[model]
    state = ":OUTP:STAT?" if model == "2420" else f"print(smu{channel}.source.output)"

    @experiment(name="Switched", columns={"v": "V"})
    def switched(run, out: kinds.SourceMeter):
        out.set_voltage(2.0)
        fake.output[channel] = False  # someone presses the front panel
        run.emit(v=out.measure_voltage())

    result = testing.start(
        switched,
        roles={"out": (meter, channel)},
        switches={"out": {"output_check": True}},
    ).wait()
    assert result.state == "failed" and result.error.type == "OutputOff"
    assert result.error.message == "The out's output was switched off during the run"
    assert fake.level[channel] == 0.0
    assert state in fake.all_lines()


@pytest.mark.parametrize("model", ("2420", "2612"))
def test_output_check_off_goes_on(connect, model):
    meter, fake = connect(model)
    channel = CHANNEL[model]

    @experiment(name="Switched", columns={"v": "V"})
    def switched(run, out: kinds.SourceMeter):
        out.set_voltage(2.0)
        fake.output[channel] = False
        run.emit(v=out.measure_voltage())

    before = len(fake.lines)
    result = testing.start(switched, roles={"out": (meter, channel)}).wait()
    assert result.state == "done", result.error
    asked = ":OUTP:STAT?" if model == "2420" else "source.output)"
    # the state is asked while the output is off, never again per reading once it is on
    after = fake.all_lines()[before:]
    on = next(i for i, t in enumerate(after) if "OUTP ON" in t or "OUTPUT_ON" in t)
    read = max(i for i, t in enumerate(after) if ":READ?" in t or "measure.v" in t)
    assert not any(asked in t for t in after[on:read])  # the run's end asks once more


# --- what a walk finds: the level of an output that is off is not at its terminals -------------


def on_terminals(fake, channel):
    """Every voltage the terminals take from now on, one entry per change."""
    seen = [fake.level[channel] if fake.output[channel] else 0.0]
    write = fake.write

    def watching(command):
        write(command)
        volts = fake.level[channel] if fake.output[channel] else 0.0
        if volts != seen[-1]:
            seen.append(volts)

    fake.write = watching
    return seen


def port(meter, channel):
    """The source meter kind on a real link, 0.5 V steps."""
    binding = types.SimpleNamespace(
        argument="out",
        kind=kinds.SourceMeter,
        driver=meter,
        channel=channel,
        limits={"current_limit": 1e-6, "max_voltage": 20.0, "max_step": 0.5},
        at_end="zero",
    )
    control = types.SimpleNamespace(sleep=lambda s: None, checkpoint=lambda: None)
    return Link(binding, control, types.SimpleNamespace(log=lambda text: None))


def off_with_8(connect, model):
    meter, fake = connect(model)
    fake.level[CHANNEL[model]] = 8.0
    return meter, fake, port(meter, CHANNEL[model])


def live_never_looked(connect, model):
    meter, fake = connect(model)
    fake.preset(CHANNEL[model], on=True, level=5.0)
    return meter, fake, port(meter, CHANNEL[model])


def power_cycled_after_a_lost_reply(connect, model):
    meter, fake = connect(model)
    channel = CHANNEL[model]
    link_ = port(meter, channel)
    kinds.SourceMeter.call(link_, "set_voltage", 5.0)
    write = fake.write

    def lost(command):
        if "LEV" in command or "levelv" in command:
            write(command)
            raise OSError("no reply")
        write(command)

    fake.write = lost
    with pytest.raises(OSError):
        kinds.SourceMeter.call(link_, "set_voltage", 4.5)
    fake.write = write
    fake.output[channel], fake.level[channel] = False, 0.0
    return meter, fake, link_


@pytest.mark.parametrize("then", ["measure", "set", "safe"])
@pytest.mark.parametrize(
    "state", [off_with_8, live_never_looked, power_cycled_after_a_lost_reply]
)
@pytest.mark.parametrize("model", ("2420", "2612"))
def test_a_walk_starts_from_what_is_at_the_terminals(connect, model, state, then):
    meter, fake, link_ = state(connect, model)
    channel = CHANNEL[model]
    was_on = fake.output[channel]
    seen = on_terminals(fake, channel)
    if then == "measure":
        value = kinds.SourceMeter.call(link_, "measure_voltage")
        assert value == (5.0 if was_on else 0.0)
        assert fake.output[channel] == was_on
    elif then == "set":
        kinds.SourceMeter.call(link_, "set_voltage", 0.2)
        assert seen[-1] == 0.2
    else:
        kinds.SourceMeter.make_safe(link_)
        assert seen[-1] == 0.0 and (was_on or not fake.output[channel])
    assert all(abs(b - a) <= 0.5 + 1e-9 for a, b in zip(seen, seen[1:])), seen


@pytest.mark.parametrize("model", ("2420", "2612"))
def test_a_read_after_a_voltmeter_run_asks_and_finds_the_output_off(connect, model):
    meter, fake = connect(model)
    channel = CHANNEL[model]
    meter.set_current_limit(channel, 1e-6)
    meter.set_voltage(channel, 1.0)
    fake.output[channel] = False
    meter._level.clear()
    meter.start_meter(channel, "voltmeter", 10.0)
    meter.end_meter(channel)
    assert meter.measure_voltage(channel) == 0.0 and not fake.output[channel]


@pytest.mark.parametrize("model", ("2420", "2612"))
def test_a_reading_of_a_live_output_asks_nothing_else(connect, model):
    meter, fake = connect(model)
    channel = CHANNEL[model]
    meter.set_current_limit(channel, 1e-6)
    meter.set_voltage(channel, 1.0)
    for read in (meter.measure_voltage, meter.measure_current):
        before = len(fake.lines)
        read(channel)
        sent = fake.all_lines()[before:]
        assert len(sent) == (2 if fake.tsp else 1)
        assert not any("OUTP:STAT" in line or "source.output" in line for line in sent)


# --- an instrument that obeys but does not answer is brought to zero -----------------------


def stops_answering(fake):
    def deaf(command):
        raise OSError("no reply")

    fake.query = deaf


def lost_a_level_then_deaf(connect, model):
    meter, fake = connect(model)
    link_ = port(meter, CHANNEL[model])
    kinds.SourceMeter.call(link_, "set_voltage", 5.0)
    write = fake.write

    def once(command):
        fake.write = write
        stops_answering(fake)
        raise OSError("no reply")

    fake.write = once
    with pytest.raises(OSError):
        kinds.SourceMeter.call(link_, "set_voltage", 4.5)
    return fake, link_


def deaf_from_the_start(connect, model):
    meter, fake, link_ = live_never_looked(connect, model)
    stops_answering(fake)
    return fake, link_


@pytest.mark.parametrize("state", [lost_a_level_then_deaf, deaf_from_the_start])
@pytest.mark.parametrize("model", ("2420", "2612"))
def test_an_instrument_that_obeys_but_does_not_answer_is_zeroed(connect, model, state):
    fake, link_ = state(connect, model)
    assert fake.level[CHANNEL[model]] == 5.0
    with pytest.raises(OSError):
        kinds.SourceMeter.make_safe(link_)
    assert fake.level[CHANNEL[model]] == 0.0


@pytest.mark.parametrize("model", ("2420", "2612"))
def test_zero_written_unasked_does_not_record_the_output_as_off(connect, model):
    meter, fake, link_ = live_never_looked(connect, model)
    asked, real = [], fake.query

    def silent(command):
        raise OSError("no reply")

    def query(command):
        asked.append(command)
        return real(command)

    fake.query = silent  # 0 V goes to an instrument that does not answer
    meter.set_voltage(CHANNEL[model], 0.0)
    fake.query = query
    meter.set_voltage(CHANNEL[model], 4.0)
    assert asked  # still unknown: asked before writing


@pytest.mark.parametrize("why", ["beyond_the_envelope", "refused_by_the_instrument"])
def test_a_high_output_goes_to_zero_though_its_current_limit_is_refused(connect, why):
    meter, fake = connect("2400")
    fake.preset("out", on=True, level=100.0)  # left on before the app was restarted
    limits = {"max_voltage": 200.0, "max_step": 1.0, "current_limit": 1e-6}
    if why == "beyond_the_envelope":
        limits["current_limit"] = 0.5  # 0.105 A at most above 21 V
    else:
        fake.refuse = {":SENS:CURR:PROT": '-222,"Parameter data out of range"'}
    binding = Binding("out", kinds.SourceMeter, meter, "out", limits, at_end="zero")
    with pytest.raises((LimitError, InstrumentError)):
        kinds.SourceMeter.make_safe(Link(binding, Control(), None))
    assert fake.level["out"] == 0.0


@pytest.mark.parametrize("asked", [1.0, 50.0], ids=["refused", "out_of_range"])
@pytest.mark.parametrize("model", ["2400", "2612"])
def test_an_older_larger_limit_does_not_keep_a_high_output_on(connect, model, asked):
    meter, fake = connect(model)
    channel = CHANNEL[model]
    limits = {"max_voltage": 200.0, "max_step": 1.0, "current_limit": 1.0}
    binding = Binding("out", kinds.SourceMeter, meter, channel, limits, at_end="zero")
    kinds.SourceMeter.call(Link(binding, Control(), None), "set_voltage", 10.0)
    fake.preset(channel, on=True, level=100.0)  # raised at the front panel
    limits["current_limit"] = asked
    with pytest.raises((LimitError, InstrumentError)):
        kinds.SourceMeter.make_safe(Link(binding, Control(), None))
    assert fake.level[channel] == 0.0


# --- a channel only read is not a source ------------------------------------------------------


@pytest.mark.parametrize("levels", [(), (0.0,), (1.0, 0.0)])
@pytest.mark.parametrize("model", ("2420", "2612"))
def test_a_channel_never_set_or_walked_back_can_be_a_voltmeter(connect, model, levels):
    meter, fake = connect(model)
    channel = CHANNEL[model]
    meter.set_current_limit(channel, 1e-6)
    meter.measure_voltage(channel)  # a periodic reading
    for volts in levels:
        meter.set_voltage(channel, volts)
    meter.set_current_limit(channel, 1e-6)  # a look
    meter.measure_voltage(channel)
    if fake.output[channel]:  # switched on by the run: the refusal says what to do
        with pytest.raises(LiveOutputError, match="Switch the output off"):
            meter.start_meter(channel, "voltmeter", 10.0)
        fake.output[channel] = False
    meter.start_meter(channel, "voltmeter", 10.0)


@pytest.mark.parametrize("lost", [False, True])
@pytest.mark.parametrize("model", ("2420", "2612"))
def test_a_channel_set_away_from_zero_is_a_source(connect, model, lost):
    meter, fake = connect(model)
    channel = CHANNEL[model]
    meter.set_current_limit(channel, 1e-6)
    if lost:  # the set raised: the level may be on the terminals all the same

        def deaf(command):
            raise OSError("no reply")

        write, fake.write = fake.write, deaf
        with pytest.raises(OSError):
            meter.set_voltage(channel, 1.0)
        fake.write = write
    else:
        meter.set_voltage(channel, 1.0)
    with pytest.raises(RuntimeError, match="already a source"):
        meter.start_meter(channel, "voltmeter", 10.0)


@pytest.mark.parametrize("behind", [1, 2, "*IDN?"])
def test_a_reply_that_comes_late_answers_no_other_question(connect, behind):
    meter, fake = connect("2612")
    fake.preset("a", on=True, level=6.0)
    for _ in range(1 if behind == "*IDN?" else behind):
        fake.late = True
        with pytest.raises(TimeoutError):
            meter.identify() if behind == "*IDN?" else meter._read("a")
    assert meter._programmed("a") == 6.0


def test_old_replies_and_no_answer_is_a_time_out(connect, monkeypatch):
    meter, fake = connect("2612")
    monkeypatch.setattr(fake, "query", lambda command: "")
    fake.unread = ["0.00000e+00\t6.00000e+00"]
    with pytest.raises(TimeoutError):
        meter._programmed("a")


def test_the_visa_link_reads_the_next_reply():
    class Resource:
        def read(self):
            return "1.00000e+00\t2\n"

    assert link.VisaLink(Resource()).read() == "1.00000e+00\t2"
