import sys
import types
from pathlib import Path

import pytest
from scripted import IDN, NOT_A_NUMBER, OVERRANGE, Scripted34401A

from nanoapp_sdk import Param, experiment, testing
from nanoapp_sdk.manifest import Manifest

from hp34401a import link
from hp34401a.driver import HP34401A, InstrumentError, OverrangeError
from hp34401a.kinds import Multimeter

CHANNEL = "in"


@experiment(name="Read", columns={"v": "V"})
def read(
    run,
    dmm: Multimeter,
    mode: str = Param("dc", choices=["dc", "ac"]),
    nplc: float = Param(1.0),
    bandwidth: float = Param(20.0),
):
    dmm.configure_voltage(mode, nplc, bandwidth)
    run.emit(v=dmm.read_voltage())
    run.emit(v=dmm.read_voltage())


def run(meter, **params):
    return testing.start(read, params=params, roles={"dmm": (meter, CHANNEL)}).wait()


def test_the_manifest_matches_the_code():
    testing.check_plugin(Path(__file__).parent.parent)


def test_the_driver_is_declared_with_its_channel_and_kind():
    declared = Manifest.read(".").spec("hp34401a.driver:HP34401A")
    assert [c.name for c in declared.channels] == [CHANNEL]
    assert [k.name for k in declared.kinds] == ["Multimeter"]
    assert HP34401A.__nanoapp__.kinds == (Multimeter,)


def test_the_kind_is_as_the_experiments_copy_it():
    assert Multimeter.methods == ("configure_voltage", "read_voltage")
    assert Multimeter.limits == ()
    assert Multimeter.at_end == ("keep",)
    assert Multimeter.readings == (("voltage", "V", "read_voltage"),)


@pytest.mark.parametrize("maker", IDN)
def test_identifies_three_makers(monkeypatch, maker):
    fake = Scripted34401A(IDN[maker])
    monkeypatch.setattr(link, "open_link", lambda address: fake)
    meter = HP34401A()
    meter.connect("GPIB0::22::INSTR")
    assert meter.identify() == IDN[maker]
    meter.disconnect()
    assert fake.closed
    assert fake.writes == []
    assert set(fake.all_lines()) == {"*IDN?"}  # connecting and asking only read


@pytest.mark.parametrize(
    "idn",
    [
        "KEITHLEY INSTRUMENTS INC.,MODEL 2400,4012345,C32",
        "Agilent Technologies,34410A,MY47001234,2.35",
        "STANFORD_RESEARCH_SYSTEMS,SR830,s/n12345,ver1.07",
        "Somebody Else,34401A,0,1",
        "",
    ],
)
def test_another_instrument_is_refused_with_its_answer(monkeypatch, idn):
    fake = Scripted34401A(idn)
    monkeypatch.setattr(link, "open_link", lambda address: fake)
    with pytest.raises(ConnectionError, match="34401A") as caught:
        HP34401A().connect("GPIB0::22::INSTR")
    assert repr(idn) in str(caught.value)
    assert fake.closed and fake.writes == []


def test_a_link_that_does_not_open_says_nothing_answers(monkeypatch):
    def refuse(address):
        raise OSError("timeout")

    monkeypatch.setattr(link, "open_link", refuse)
    with pytest.raises(ConnectionError, match="nothing answers at GPIB0::22::INSTR"):
        HP34401A().connect("GPIB0::22::INSTR")


def test_dc_configuration_lines(connect):
    meter, fake = connect()
    meter.configure_voltage(CHANNEL, "dc", 10, 20)
    assert fake.lines == [
        ("query", "*IDN?"),
        ("query", "SYST:ERR?"),  # whatever stood in the queue before
        ("write", "CONF:VOLT:DC AUTO"),
        ("write", "CALC:STAT OFF"),
        ("write", "TRIG:SOUR IMM"),
        ("write", "TRIG:COUN 1"),
        ("write", "SAMP:COUN 1"),
        ("write", "VOLT:DC:NPLC 10"),
        ("query", "SYST:ERR?"),
    ]
    assert (fake.function, fake.nplc, fake.autorange) == ("DC", 10, True)


def test_ac_configuration_lines(connect):
    meter, fake = connect()
    meter.configure_voltage(CHANNEL, "ac", 10, 200)
    assert fake.writes == [
        "CONF:VOLT:AC AUTO",
        "CALC:STAT OFF",
        "TRIG:SOUR IMM",
        "TRIG:COUN 1",
        "SAMP:COUN 1",
        "DET:BAND 200",
    ]
    assert (fake.function, fake.bandwidth, fake.math) == ("AC", 200, False)


@pytest.mark.parametrize("nplc", [0.02, 0.2, 1, 10, 100])
def test_nplc_and_bandwidth_tables(connect, nplc):
    meter, fake = connect()
    meter.configure_voltage(CHANNEL, "dc", nplc, 20)
    assert fake.writes[-1] == f"VOLT:DC:NPLC {nplc:g}"
    assert fake.nplc == nplc


@pytest.mark.parametrize("bandwidth", [3, 20, 200])
def test_bandwidth_table(connect, bandwidth):
    meter, fake = connect()
    meter.configure_voltage(CHANNEL, "ac", 1, float(bandwidth))
    assert fake.writes[-1] == f"DET:BAND {bandwidth}"
    assert fake.bandwidth == bandwidth


@pytest.mark.parametrize(
    "arguments, text",
    [
        (("dc", 0.5, 20), "NPLC"),
        (("dc", 0, 20), "NPLC"),
        (("dc", 1000, 20), "NPLC"),
        (("ac", 1, 50), "bandwidth"),
        (("ac", 1, 0), "bandwidth"),
        (("dcv", 1, 20), "mode"),
        (("DC", 1, 20), "mode"),
        ((None, 1, 20), "mode"),
    ],
)
def test_a_value_off_the_tables_is_refused_unsent(connect, arguments, text):
    meter, fake = connect()
    with pytest.raises(ValueError, match=text):
        meter.configure_voltage(CHANNEL, *arguments)
    assert fake.writes == []


def test_only_the_modes_own_setting_is_checked_and_sent(connect):
    meter, fake = connect()
    meter.configure_voltage(CHANNEL, "dc", 1, 999)  # the bandwidth is AC's
    assert not any("DET:BAND" in line for line in fake.writes)
    fake.lines.clear()
    meter.configure_voltage(CHANNEL, "ac", 999, 3)  # the NPLC is DC's
    assert not any("NPLC" in line for line in fake.writes)


def test_error_queue_raised(connect):
    meter, fake = connect()
    fake.refuse["NPLC"] = '-222,"Data out of range"'
    fake.errors.append('-350,"Queue overflow"')  # already there: not this setup's
    with pytest.raises(InstrumentError, match='-222,"Data out of range"') as caught:
        meter.configure_voltage(CHANNEL, "dc", 1, 20)
    assert "Queue overflow" not in str(caught.value)
    assert fake.errors == []  # drained, so the next setup starts clean


def test_every_error_in_the_queue_is_named(connect):
    meter, fake = connect()
    fake.refuse["CALC"] = '-113,"Undefined header"'
    fake.refuse["SAMP"] = '-224,"Illegal parameter value"'
    with pytest.raises(InstrumentError) as caught:
        meter.configure_voltage(CHANNEL, "dc", 1, 20)
    assert "Undefined header" in str(caught.value)
    assert "Illegal parameter value" in str(caught.value)


def test_reading_is_one_query(connect):
    meter, fake = connect()
    fake.readings = [0.0123456]
    assert meter.read_voltage(CHANNEL) == pytest.approx(0.0123456)
    assert fake.lines[-1] == ("query", "READ?")
    assert fake.lines.count(("query", "READ?")) == 1
    assert fake.writes == []


@pytest.mark.parametrize("answer", [OVERRANGE, NOT_A_NUMBER, "+9.90000000E+37\n"])
def test_overrange_stops(connect, answer):
    meter, fake = connect()
    fake.readings = [answer]
    with pytest.raises(OverrangeError, match="overrange"):
        meter.read_voltage(CHANNEL)


def test_overrange_stops_the_run_and_keeps_the_points_before(connect):
    meter, fake = connect()
    fake.readings = [0.25, OVERRANGE]
    result = run(meter)
    assert result.state == "failed"
    assert result.error.type == "OverrangeError"
    assert result.points == [{"v": 0.25}]


def test_a_run_configures_reads_and_leaves_the_instrument_as_it_is(connect):
    meter, fake = connect()
    fake.readings = [0.25, 0.5]
    result = run(meter, mode="ac", bandwidth=3)
    assert result.state == "done", result.error
    assert result.points == [{"v": 0.25}, {"v": 0.5}]
    assert fake.function == "AC" and fake.bandwidth == 3
    assert fake.lines[-1] == ("query", "READ?")  # nothing sent at the end


def test_a_refused_setup_fails_the_run_with_the_instruments_text(connect):
    meter, fake = connect()
    fake.refuse["DET:BAND"] = '-221,"Settings conflict"'
    result = run(meter, mode="ac")
    assert result.state == "failed"
    assert result.error.type == "InstrumentError"
    assert "Settings conflict" in result.error.message


def test_no_reset_line_is_ever_sent(connect):
    meter, fake = connect()
    run(meter)
    meter.disconnect()
    lines = " ".join(fake.all_lines()).lower()
    assert "*rst" not in lines and "reset" not in lines


def test_the_driver_holds_no_reset_either():
    for module in ("driver", "link"):
        text = (Path("hp34401a") / f"{module}.py").read_text(encoding="utf-8").lower()
        assert "*rst" not in text and "reset(" not in text


def _bus(monkeypatch, instruments):
    monkeypatch.setattr(link, "list_resources", lambda: list(instruments))

    def open_link(address):
        fake = instruments[address]
        if isinstance(fake, Exception):
            raise fake
        return fake

    monkeypatch.setattr(link, "open_link", open_link)


def test_discover_lists_the_34401A_only(monkeypatch):
    bus = {
        "GPIB0::5::INSTR": Scripted34401A(IDN["agilent"]),
        "GPIB0::6::INSTR": Scripted34401A("KEITHLEY INSTRUMENTS INC.,MODEL 2400,1,1"),
        "GPIB0::7::INSTR": OSError("timeout"),
        "GPIB0::8::INSTR": Scripted34401A(IDN["hp"]),
        "GPIB0::9::INSTR": Scripted34401A(IDN["keysight"]),
    }
    _bus(monkeypatch, bus)
    assert dict(HP34401A().discover()) == {
        "GPIB0::5::INSTR": "Agilent 34401A, serial MY47001234",
        "GPIB0::8::INSTR": "HP 34401A, serial 0",
        "GPIB0::9::INSTR": "Keysight 34401A, serial MY53001234",
    }
    assert all(fake.closed for fake in bus.values() if hasattr(fake, "closed"))
    assert all(fake.writes == [] for fake in bus.values() if hasattr(fake, "writes"))


def _fake_pyvisa(monkeypatch):
    opened = []

    class Resource:
        def write(self, text):
            pass

        def query(self, text):
            return "answer\n"

        def close(self):
            pass

    class Manager:
        def open_resource(self, address):
            opened.append(Resource())
            return opened[-1]

    monkeypatch.setitem(
        sys.modules, "pyvisa", types.SimpleNamespace(ResourceManager=Manager)
    )
    return opened


def test_timeout_thirty_seconds(monkeypatch):
    """NPLC 100 takes two seconds a reading on a 50 Hz line, and a READ? waits for it."""
    opened = _fake_pyvisa(monkeypatch)
    assert link.TIMEOUT_MS == 30_000
    opened_link = link.open_link("GPIB0::22::INSTR")
    assert opened[0].timeout == 30_000
    assert opened_link.query("*IDN?") == "answer"


def test_no_visa_backend_means_nothing_to_list(monkeypatch):
    def no_backend():
        raise ValueError("Could not locate a VISA implementation")

    monkeypatch.setitem(
        sys.modules, "pyvisa", types.SimpleNamespace(ResourceManager=no_backend)
    )
    assert link.list_resources() == []
