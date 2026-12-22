import pytest

from nanoapp_sdk import Param, experiment, kinds, testing
from pretend_meter import Link, PretendMeter

# These tests drive the output. They stop running once Link is a real instrument's.
pretend = pytest.mark.skipif(Link.ADDRESS != "PRETEND::1", reason="Link is real")


@experiment(name="One point", columns={"v": "V", "i": "A"})
def one_point(run, smu: kinds.SourceMeter, volts: float = Param(1.0, unit="V")):
    smu.set_voltage(volts)
    run.emit(v=smu.measure_voltage(), i=smu.measure_current())


def measure(volts, current_limit):
    meter = PretendMeter()
    meter.connect(Link.ADDRESS)
    result = testing.start(
        one_point,
        roles={"smu": (meter, "main")},
        params={"volts": volts},
        limits={"current_limit": current_limit},
    ).wait()
    assert result.state == "done", result.error
    assert meter.link.volts == 0.0  # the run leaves the output at 0 V
    return result.points[0]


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
