"""M9 F2: the source meter's current limit and Kind.default_limits."""

import math

import pytest

from nanoapp_sdk import DeclarationError, driver, experiment, kinds, testing

from sdk_support import refused


class Recorder(testing.SimSourceMeter):
    """The simulator, noting every call that reaches the driver, in order."""

    def __init__(self):
        super().__init__(noise=0)
        self.calls = []

    def set_current_limit(self, channel, amps):
        self.calls.append(("set_current_limit", channel, amps))
        super().set_current_limit(channel, amps)

    def set_voltage(self, channel, volts):
        self.calls.append(("set_voltage", channel, volts))
        super().set_voltage(channel, volts)


@experiment(name="Up", columns={"v": "V"})
def up(run, out: kinds.SourceMeter):
    out.set_voltage(1.0)
    out.set_voltage(2.0)


@experiment(name="Idle", columns={"i": "A"})
def idle(run, out: kinds.SourceMeter):
    run.emit(i=out.measure_current())


@experiment(name="Two", columns={"v": "V"})
def two(run, a: kinds.SourceMeter, b: kinds.SourceMeter):
    a.set_voltage(1.0)
    b.set_voltage(1.0)
    a.set_voltage(2.0)


def _start(function, roles, limits=None):
    return testing.start(function, roles=roles, limits=limits).wait()


def test_a_source_meter_without_set_current_limit_is_refused():
    class Old(kinds.SourceMeter):
        def connect(self, address):
            pass

        def set_voltage(self, channel, volts):
            pass

        def measure_voltage(self, channel):
            return 0.0

        def measure_current(self, channel):
            return 0.0

    assert "set_current_limit" in refused(
        lambda: driver(name="Old", channels=("1",))(Old)
    )


def test_a_run_with_no_limits_sends_one_microamp_before_the_first_voltage():
    meter = Recorder()
    result = _start(up, {"out": (meter, "a")})
    assert result.state == "done"
    assert meter.calls[:2] == [
        ("set_current_limit", "a", 1e-6),
        ("set_voltage", "a", 1.0),
    ]


def test_a_current_limit_set_on_the_instruments_is_the_one_sent():
    meter = Recorder()
    _start(up, {"out": (meter, "a")}, {"current_limit": 5e-3})
    assert meter.calls[0] == ("set_current_limit", "a", 5e-3)


def test_the_limit_is_sent_once_per_channel_and_not_again_for_the_walk_to_zero():
    meter = Recorder()
    _start(two, {"a": (meter, "a"), "b": (meter, "b")})
    sent = [call for call in meter.calls if call[0] == "set_current_limit"]
    assert sent == [("set_current_limit", "a", 1e-6), ("set_current_limit", "b", 1e-6)]
    assert meter.calls[-1] == ("set_voltage", "b", 0.0)


def test_a_channel_first_touched_by_the_walk_to_zero_gets_the_limit_first():
    @experiment(name="Nothing", columns={"v": "V"})
    def nothing(run, out: kinds.SourceMeter):
        pass

    meter = Recorder()
    meter.voltages["a"] = 0.5
    _start(nothing, {"out": (meter, "a")})
    assert meter.calls == [
        ("set_current_limit", "a", 1e-6),
        ("set_voltage", "a", 0.0),
    ]


def test_a_read_alone_also_sends_the_limit_first():
    meter = Recorder()
    _start(idle, {"out": (meter, "a")})
    assert meter.calls[0] == ("set_current_limit", "a", 1e-6)


def test_max_voltage_defaults_to_200_and_a_refused_call_sends_nothing():
    @experiment(name="High", columns={"v": "V"})
    def high(run, out: kinds.SourceMeter):
        out.set_voltage(201.0)

    meter = Recorder()
    result = _start(high, {"out": (meter, "a")})
    assert result.state == "failed"
    assert "max_voltage" in str(result.error)
    assert all(call[2] != 201.0 for call in meter.calls)
    assert all(volts != 201.0 for _, volts in meter.history)


def test_200_volts_is_allowed_by_default():
    @experiment(name="Top", columns={"v": "V"})
    def top(run, out: kinds.SourceMeter):
        out.set_voltage(200.0)

    meter = Recorder()
    assert _start(top, {"out": (meter, "a")}).state == "done"
    assert ("set_voltage", "a", 200.0) in meter.calls


def test_the_simulated_current_is_clipped_at_the_limit():
    meter = testing.SimSourceMeter(noise=0)
    meter.set_voltage("a", 20.0)
    meter.set_voltage("b", 1.0)
    free = meter.measure_current("b")
    assert free > 1e-6
    meter.set_current_limit("b", 1e-6)
    assert meter.measure_current("b") == 1e-6
    meter.set_voltage("b", -1.0)
    assert meter.measure_current("b") == -1e-6
    meter.set_current_limit("b", 10 * free)
    meter.set_voltage("b", 1.0)
    assert meter.measure_current("b") == free


def test_a_run_clips_the_simulated_current_at_the_default_limit():
    @experiment(name="Read", columns={"i": "A"})
    def read(run, gate: kinds.SourceMeter, drain: kinds.SourceMeter):
        gate.set_voltage(20.0)
        drain.set_voltage(1.0)
        run.emit(i=drain.measure_current())

    meter = testing.SimSourceMeter(noise=0)
    result = _start(read, {"gate": (meter, "a"), "drain": (meter, "b")})
    assert result.points == [{"i": 1e-6}]


def test_the_source_meter_declares_its_defaults_and_the_limit():
    data = kinds.SourceMeter.describe()
    assert data["default_limits"] == {"current_limit": 1e-6, "max_voltage": 200.0}
    assert "current_limit" in data["limits"]
    assert data["limit_units"]["current_limit"] == "A"
    assert "set_current_limit" in data["methods"]
    assert data["field_labels"]["current_limit"] == {
        "en": "Current limit (compliance)",
        "it": "Limite di corrente (compliance)",
    }


def test_default_limits_travel_through_from_data():
    data = kinds.SourceMeter.describe()
    assert kinds.from_data(data).describe() == data


class Toy(kinds.Kind):
    methods = ("go",)
    limits = ("top", "slow")


@pytest.mark.parametrize(
    "defaults, word",
    [
        ({"nope": 1.0}, "nope"),
        ({"top": 0.0}, "above 0"),
        ({"top": -1.0}, "above 0"),
        ({"top": math.inf}, "above 0"),
        ({"top": math.nan}, "above 0"),
        ({"top": True}, "above 0"),
        ({"top": "5"}, "above 0"),
    ],
)
def test_bad_default_limits_are_refused(defaults, word):
    class Bad(Toy):
        default_limits = defaults

    with pytest.raises(DeclarationError) as caught:
        Bad.describe()
    assert "default_limits" in str(caught.value)
    assert word in str(caught.value)


def test_default_limits_must_be_a_table():
    class Bad(Toy):
        default_limits = ("top",)

    with pytest.raises(DeclarationError, match="default_limits"):
        Bad.describe()


def test_from_data_refuses_bad_default_limits():
    data = {"name": "Odd", "limits": ["top"], "default_limits": {"top": -1}}
    with pytest.raises(ValueError, match="default_limits"):
        kinds.from_data(data)
