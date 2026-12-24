import sys
import types
from pathlib import Path

import pytest
from nanoapp_sdk import LimitError, experiment, testing
from nanoapp_sdk.manifest import Manifest
from scripted import ESR_COMMAND, ESR_EXECUTION, IDN, ScriptedSR830

from sr830 import link
from sr830.driver import SR830, InstrumentError
from sr830.kinds import DCSource, FrequencySource, LockIn, SineOutput, Voltmeter

CHANNELS = ["ref", "sine", "aux1", "aux2", "aux3", "aux4", "in1", "in2", "in3", "in4"]
TIME_CONSTANTS = [
    10e-6, 30e-6, 100e-6, 300e-6, 1e-3, 3e-3, 10e-3, 30e-3, 100e-3, 300e-3,
    1.0, 3.0, 10.0, 30.0, 100.0, 300.0, 1e3, 3e3, 10e3, 30e3,
]  # fmt: skip
FAST = {"max_step": 1.0, "step_delay": 0}


@experiment(name="Aux", columns={"v": "V"})
def aux_up(run, out: DCSource):
    out.set_level(1.0)
    run.emit(v=out.level())


@experiment(name="Pitch", columns={"hz": "Hz"})
def pitch(run, out: LockIn):
    out.set_frequency(5000.0)
    run.emit(hz=out.frequency())


@experiment(name="Sine", columns={"v": "V"})
def sine_up(run, out: SineOutput):
    out.set_amplitude(0.5)
    out.set_amplitude(0.004)
    run.emit(v=out.amplitude())


def run(lockin, channel, experiment_, **options):
    result = testing.start(
        experiment_, roles={"out": (lockin, channel)}, **options
    ).wait()
    assert result.state == "done", result.error
    return result


def test_the_manifest_matches_the_code():
    testing.check_plugin(Path(__file__).parent.parent)


def test_the_driver_is_declared_with_its_channels():
    declared = Manifest.read(".").spec("sr830.driver:SR830")
    assert [c.name for c in declared.channels] == CHANNELS
    played = {c.name: list(c.kinds) for c in declared.channels}
    assert played["ref"] == ["LockIn", "FrequencySource"]
    assert played["sine"] == ["SineOutput"]
    assert played["aux3"] == ["DCSource"]
    assert played["in4"] == ["Voltmeter"]


def test_the_kinds_carry_the_contract():
    assert LockIn.methods == (
        "set_reference", "set_input", "input", "set_filter", "read_xy", "overloads",
        "state", "set_frequency", "frequency",
    )  # fmt: skip
    assert LockIn.limits == ("max_frequency",) and LockIn.bound == "max_frequency"
    assert FrequencySource.methods == ("set_frequency", "frequency")
    assert FrequencySource.limits == ("max_frequency",)
    assert SineOutput.methods == ("set_amplitude", "amplitude")
    assert DCSource.methods == ("set_level", "level")
    assert DCSource.limits == ("max_level", "max_step", "step_delay")
    assert Voltmeter.methods == ("read_voltage",)
    for kind in (LockIn, FrequencySource, SineOutput, Voltmeter):
        assert kind.at_end == ("keep",)
    assert DCSource.at_end == ("zero", "keep")


def test_default_steps_are_the_old_apps():
    assert SineOutput.default_limits == {"max_step": 0.002, "step_delay": 0.1}
    assert DCSource.default_limits == {"max_step": 0.001, "step_delay": 0.1}


def test_sine_floor_is_zero(connect):
    assert SineOutput.zero == 0.004
    assert SineOutput.describe()["zero"] == 0.004
    lockin, fake = connect()
    with pytest.raises(LimitError, match="0.004"):
        lockin.set_amplitude("sine", 0.003)
    assert fake.writes == ["OUTX 1"]
    result = run(lockin, "sine", sine_up, limits=FAST)
    assert result.points == [{"v": 0.004}]
    assert fake.sine == 0.004


def test_connect_writes_only_outx(connect):
    lockin, fake = connect()
    assert fake.writes == ["OUTX 1"]
    assert fake.queries[0] == "*IDN?"
    assert lockin.identify() == IDN
    assert fake.writes == ["OUTX 1"]


def test_connect_reads_away_old_errors(connect):
    fake = ScriptedSR830()
    fake.esr, fake.errs = ESR_COMMAND, 0x40
    lockin, _ = connect(fake)
    lockin.set_filter("ref", 0.3, 12)  # nothing stale is blamed on this setup


def test_refuses_other_instrument(monkeypatch):
    other = ScriptedSR830(idn="Stanford_Research_Systems,SR844,s/n1,ver1")
    monkeypatch.setattr(link, "open_link", lambda address: other)
    with pytest.raises(ConnectionError, match="is not an SR830: it answers"):
        SR830().connect("GPIB0::8::INSTR")
    assert other.closed
    assert other.writes == ["OUTX 1"]
    meter = ScriptedSR830(idn="HEWLETT-PACKARD,34401A,0,11-5-2")
    monkeypatch.setattr(link, "open_link", lambda address: meter)
    with pytest.raises(ConnectionError, match="is not an SR830"):
        SR830().connect("GPIB0::8::INSTR")


def test_nothing_answering_is_a_connection_error(monkeypatch):
    def nothing(address):
        raise OSError("timeout")

    monkeypatch.setattr(link, "open_link", nothing)
    with pytest.raises(ConnectionError, match="nothing answers at GPIB0::9::INSTR"):
        SR830().connect("GPIB0::9::INSTR")


def test_harmonic_one_before_frequency(connect):
    lockin, fake = connect()
    lockin.set_reference("ref", 3)
    lockin.set_frequency("ref", 5000.0)
    assert fake.writes == [
        "OUTX 1",
        "FMOD 1",
        "HARM 3",
        "FMOD 1",
        "HARM 1",
        "FREQ 5000",
        "HARM 3",
    ]
    assert (fake.fmod, fake.harmonic, fake.frequency) == (1, 3, 5000.0)
    lockin.set_reference("ref", 1)
    lockin.set_frequency("ref", 6000.0)
    assert fake.writes[-3:] == ["HARM 1", "FMOD 1", "FREQ 6000"]
    assert lockin.frequency("ref") == 6000.0


def test_reference_limits_refused_unsent(connect):
    lockin, fake = connect()
    for hertz in (0.0005, 102001.0, float("nan"), True):
        with pytest.raises(LimitError):
            lockin.set_frequency("ref", hertz)
    for harmonic in (0, 20000, 1.5, True):
        with pytest.raises(LimitError):
            lockin.set_reference("ref", harmonic)
    fake.frequency = 60000.0
    with pytest.raises(LimitError, match="102"):
        lockin.set_reference("ref", 2)
    lockin.set_reference("ref", 1)
    fake.harmonic = 2  # set at the front panel: the driver asks, it does not assume
    fake.frequency = 10000.0
    with pytest.raises(LimitError, match="102"):
        lockin.set_frequency("ref", 60000.0)
    assert fake.writes == ["OUTX 1", "FMOD 1", "HARM 1"]


def test_input_chosen_otherwise_refused(connect):
    lockin, fake = connect()
    assert lockin.set_input("ref", "A-B") == "A-B"
    assert lockin.input("ref") == "A-B"
    assert fake.writes[-1] == "ISRC 1"
    fake.chooses = {3: 1}
    with pytest.raises(InstrumentError) as refused:
        lockin.set_input("ref", "I 100M")
    assert str(refused.value) == (
        "The SR830 chose A-B instead of I 100M: check the input and the current "
        "sensitivity on the instrument"
    )
    with pytest.raises(LimitError, match="A, A-B, I 1M or I 100M"):
        lockin.set_input("ref", "B")
    assert fake.writes[-1] == "ISRC 3"


def test_input_changed_stops_reading(connect):
    lockin, fake = connect()
    lockin.set_input("ref", "A-B")
    fake.isrc_after_snaps = (1, 2)  # someone presses the front panel after one reading
    assert lockin.read_xy("ref") == [1.0e-3, 2.0e-3]
    with pytest.raises(InstrumentError) as stopped:
        lockin.read_xy("ref")
    assert str(stopped.value) == (
        "The SR830's input changed during the run: expected A-B, found I 1M"
    )
    assert fake.snaps == 1


def test_one_snap_for_xy(connect):
    lockin, fake = connect()
    fake.x, fake.y = -0.25, 0.5
    assert lockin.read_xy("ref") == [-0.25, 0.5]
    assert fake.queries.count("SNAP? 1,2") == 1
    assert not [q for q in fake.queries if q.startswith(("OUTP", "OAUX"))]
    assert fake.writes == ["OUTX 1"]


@pytest.mark.parametrize("index, seconds", list(enumerate(TIME_CONSTANTS)))
def test_time_constant_table(connect, index, seconds):
    lockin, fake = connect()
    lockin.set_filter("ref", seconds, 24)
    assert fake.writes[-2:] == [f"OFLT {index}", "OFSL 3"]


def test_time_constant_and_slope_must_be_the_instruments(connect):
    lockin, fake = connect()
    for seconds, slope in (
        (0.2, 12),
        (0.0, 12),
        (float("nan"), 12),
        (0.1, 10),
        (0.1, True),
    ):
        with pytest.raises(LimitError):
            lockin.set_filter("ref", seconds, slope)
    assert fake.writes == ["OUTX 1"]
    for slope, code in ((6, 0), (12, 1), (18, 2), (24, 3)):
        lockin.set_filter("ref", 0.1, slope)
        assert fake.writes[-1] == f"OFSL {code}"
    assert [w for w in fake.writes if w.startswith("OFLT")] == ["OFLT 8"] * 4


def test_error_status_raised(connect):
    class Failing(ScriptedSR830):
        def write(self, command):
            super().write(command)
            if command.startswith("OFLT"):
                self.esr |= ESR_EXECUTION
            if command.startswith("OFSL"):
                self.errs |= 0x40

    lockin, _ = connect(Failing())
    with pytest.raises(InstrumentError, match="execution error.*DSP error"):
        lockin.set_filter("ref", 0.1, 12)
    lockin.set_amplitude("sine", 0.5)  # what was reported is not reported twice


def test_an_illegal_command_is_an_error_too(connect):
    lockin, fake = connect()
    fake.esr = ESR_COMMAND
    with pytest.raises(InstrumentError, match="illegal command"):
        lockin.set_amplitude("sine", 0.5)


def test_overloads_reported(connect):
    lockin, fake = connect()
    assert lockin.overloads("ref") == []
    fake.lias = 0b101
    assert lockin.overloads("ref") == ["input", "output"]
    fake.lias = 0b010
    assert lockin.overloads("ref") == ["filter"]
    fake.lias = 0b1000  # reference unlock is not an overload
    assert lockin.overloads("ref") == []


def test_outputs_and_inputs(connect):
    lockin, fake = connect()
    lockin.set_amplitude("sine", 0.5)
    assert fake.writes[-1] == "SLVL 0.500"
    assert lockin.amplitude("sine") == 0.5
    lockin.set_level("aux2", -1.25)
    assert fake.writes[-1] == "AUXV 2,-1.250"
    assert lockin.level("aux2") == -1.25
    fake.aux_in[2] = 0.321
    assert lockin.read_voltage("in3") == 0.321
    assert fake.queries[-1] == "OAUX? 3"
    for call in (
        lambda: lockin.set_amplitude("sine", 5.1),
        lambda: lockin.set_level("aux1", 10.6),
        lambda: lockin.set_level("aux1", float("nan")),
    ):
        with pytest.raises(LimitError):
            call()
    assert fake.writes[-1] == "AUXV 2,-1.250"


def test_state_names_the_outputs(connect):
    lockin, fake = connect()
    fake.aux[3] = 2.0
    assert lockin.state("ref") == {
        "frequency": 1000.0, "harmonic": 1, "input": "A-B", "time_constant": 0.3,
        "slope": 12, "sine": 1.0, "aux1": 0.0, "aux2": 0.0, "aux3": 0.0, "aux4": 2.0,
    }  # fmt: skip
    assert fake.writes == ["OUTX 1"]


def test_aux_out_walks_and_comes_back(connect):
    lockin, fake = connect()
    result = run(lockin, "aux1", aux_up, limits={"max_step": 0.5, "step_delay": 0})
    assert result.points == [{"v": 1.0}]
    assert fake.aux[0] == 0.0  # the kind's at-end default walked it back
    assert fake.writes[1:] == [f"AUXV 1,{v:.3f}" for v in (0.5, 1.0, 0.5, 0.0)]


def test_no_reset_ever(connect):
    lockin, fake = connect()
    lockin.set_reference("ref", 2)
    lockin.set_frequency("ref", 1234.0)
    lockin.set_input("ref", "A")
    lockin.set_filter("ref", 0.1, 12)
    lockin.set_amplitude("sine", 0.1)
    lockin.set_level("aux4", 1.0)
    lockin.read_xy("ref")
    lockin.state("ref")
    lockin.disconnect()
    lines = " ".join(fake.all_lines()).lower()
    assert "*rst" not in lines and "reset" not in lines and "*cls" not in lines
    assert fake.closed


def _bus(monkeypatch, instruments):
    monkeypatch.setattr(link, "list_resources", lambda: list(instruments))

    def open_link(address):
        fake = instruments[address]
        if isinstance(fake, Exception):
            raise fake
        return fake

    monkeypatch.setattr(link, "open_link", open_link)


def test_discover_lists_only_the_sr830s(monkeypatch):
    bus = {
        "GPIB0::5::INSTR": ScriptedSR830(),
        "GPIB0::6::INSTR": ScriptedSR830(idn="Stanford_Research_Systems,SR844,s/n1,v"),
        "GPIB0::7::INSTR": OSError("timeout"),
        "GPIB0::8::INSTR": ScriptedSR830(
            idn="KEITHLEY INSTRUMENTS INC.,MODEL 2400,1,C"
        ),
    }
    _bus(monkeypatch, bus)
    assert dict(SR830().discover()) == {
        "GPIB0::5::INSTR": "Stanford SR830, serial 41234"
    }
    assert all(fake.closed for fake in bus.values() if hasattr(fake, "closed"))
    assert all(fake.writes == [] for fake in bus.values() if hasattr(fake, "writes"))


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


def test_the_lock_in_role_sets_the_frequency_under_its_limit(connect):
    lockin, fake = connect()
    result = run(lockin, "ref", pitch, limits={"max_frequency": 10000.0})
    assert result.points == [{"hz": 5000.0}]
    assert fake.frequency == 5000.0
    result = testing.start(
        pitch, roles={"out": (lockin, "ref")}, limits={"max_frequency": 1000.0}
    ).wait()
    assert result.state == "failed" and "max_frequency" in result.error.message


@pytest.mark.parametrize(
    "call,args", [("set_frequency", (2000.0,)), ("set_reference", (2,))]
)
def test_a_reference_set_to_external_at_the_panel_is_made_internal_again(
    connect, call, args
):
    lockin, fake = connect()
    lockin.set_frequency("ref", 1000.0)
    fake.fmod = 0  # the front panel: the frequency set here no longer counts
    getattr(lockin, call)("ref", *args)
    assert fake.fmod == 1
