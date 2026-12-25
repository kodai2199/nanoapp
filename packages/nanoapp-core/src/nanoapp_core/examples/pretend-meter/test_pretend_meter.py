import pytest

from nanoapp_sdk import Param, experiment, kinds, testing
from pretend_meter import Link, PretendMeter

# These tests drive the output. They stop running once Link is a real instrument's.
pretend = pytest.mark.skipif(Link.ADDRESS != "PRETEND::1", reason="Link is real")


class Spy(Link):
    """The pretend link, keeping the list of the commands it was sent."""

    def __init__(self, on=False, function="VOLT"):
        super().__init__(Link.ADDRESS)
        self.on, self.function, self.sent = on, function, []

    def write(self, command):
        self.sent.append(command)
        super().write(command)


@experiment(name="One point", columns={"v": "V", "i": "A"})
def one_point(run, smu: kinds.SourceMeter, volts: float = Param(1.0, unit="V")):
    smu.set_voltage(volts)
    run.emit(v=smu.measure_voltage(), i=smu.measure_current())


@experiment(name="Read", columns={"v": "V", "i": "A"})
def read(run, smu: kinds.SourceMeter):
    run.emit(v=smu.measure_voltage(), i=smu.measure_current())


def start(experiment, link, current_limit=1e-6, **params):
    meter = PretendMeter()
    meter.connect(Link.ADDRESS)
    meter.link = link
    return testing.start(
        experiment,
        roles={"smu": (meter, "main")},
        params=params,
        limits={"current_limit": current_limit},
    ).wait()


def measure(volts, current_limit=1e-6):
    result = start(one_point, Spy(), current_limit, volts=volts)
    assert result.state == "done", result.error
    return result.points[0]


@pretend
def test_voltage_is_selected_and_limited_before_the_output_comes_on():
    link = Spy(function="CURR")
    assert start(one_point, link, volts=1.0).state == "done"
    assert link.sent == [
        ":SOUR:FUNC VOLT",
        ":SENS:CURR:PROT 1e-06",
        ":SOUR:VOLT 1.0",
        ":OUTP ON",
        ":SOUR:VOLT 0.0",  # the run ends at 0 V
    ]


@pretend
@pytest.mark.parametrize(
    "experiment, params", [(read, {}), (one_point, {"volts": 0.0})]
)
def test_reading_or_asking_for_0_v_never_switches_the_output_on(experiment, params):
    link = Spy()
    meter = PretendMeter()
    meter.connect(Link.ADDRESS)
    meter.link = link
    roles = {"smu": (meter, "main")}
    result = testing.start(experiment, roles=roles, params=params).wait()
    assert result.points == [{"v": 0.0, "i": 0.0}]
    assert meter.measure_voltage("main") == 0.0  # a reading between runs, too
    assert ":OUTP ON" not in link.sent


@pretend
def test_an_output_switched_by_hand_is_believed():
    meter = PretendMeter()
    meter.connect(Link.ADDRESS)
    meter.set_current_limit("main", 1e-6)
    meter.link.volts, meter.link.on = 5.0, True  # at the front panel
    assert meter.measure_voltage("main") == 5.0
    meter.set_voltage("main", 1.0)
    meter.link.on = False
    meter.set_voltage("main", 2.0)
    assert not meter.link.on  # switched off by hand: it stays off
    assert meter.measure_voltage("main") == 0.0


@pretend
def test_a_live_current_source_is_left_alone():
    link = Spy(on=True, function="CURR")
    result = start(one_point, link, volts=1.0)
    assert result.state == "failed" and "current source" in str(result.error)
    assert all(command.startswith(":SOUR:VOLT ") for command in link.sent), link.sent


@pretend
def test_the_load_is_ten_megohm():
    assert measure(1.0, current_limit=1e-6) == pytest.approx({"v": 1.0, "i": 1e-7})


@pretend
@pytest.mark.parametrize("sign", [1, -1])
def test_the_current_stops_at_the_limit_and_the_voltage_drops(sign):
    point = measure(50.0 * sign, current_limit=1e-6)
    assert point == pytest.approx({"v": 10.0 * sign, "i": 1e-6 * sign})


@pretend
def test_nothing_answers_at_another_address():
    with pytest.raises(ConnectionError, match="nothing answers at PRETEND::2"):
        PretendMeter().connect("PRETEND::2")


def test_the_manifest_matches_the_code():
    testing.check_plugin()
