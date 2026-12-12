"""F6 to F10: kinds, limits around the driver's code, and the safe state after every ending."""

import pytest

from nanoapp_sdk import (
    LimitError,
    Param,
    ParameterError,
    driver,
    experiment,
    kinds,
    testing,
)
from nanoapp_sdk.runtime.control import Control
from nanoapp_sdk.runtime.engine import bind


@driver(name="Recorder", channels=("a", "b"))
class Recorder(kinds.SourceMeter):
    """Remembers every voltage it is sent. It has no limit code at all."""

    def __init__(self, start=None):
        self.volts = {"a": 0.0, "b": 0.0} | (start or {})
        self.sent = []

    def connect(self, address):
        pass

    def set_voltage(self, channel, volts):
        self.sent.append((channel, volts))
        self.volts[channel] = volts

    def measure_voltage(self, channel):
        return self.volts[channel]

    def measure_current(self, channel):
        return 1e-6 * self.volts[channel]

    def sent_to(self, channel):
        return [volts for name, volts in self.sent if name == channel]


def steps(start, values):
    return [abs(b - a) for a, b in zip([start, *values], values)]


@experiment(name="Go", columns={"v": "V"})
def go(
    run, out: kinds.SourceMeter, target: float = Param(20.0), back: bool = Param(False)
):
    out.set_voltage(target)
    if back:
        out.set_voltage(-target)
    run.emit(v=out.measure_voltage())


def run_go(meter, limits=None, **params):
    return testing.start(
        go, roles={"out": (meter, "a")}, limits=limits, params=params
    ).wait()


# --- limits (F7) -----------------------------------------------------------------------


def test_without_limits_a_voltage_is_sent_as_it_is_and_the_run_ends_at_zero():
    meter = Recorder()
    result = run_go(meter)
    assert result.state == "done"
    assert result.points == [{"v": 20.0}]
    assert meter.sent == [("a", 20.0), ("a", 0.0)]


def test_a_change_larger_than_max_step_is_walked_and_lands_exactly():
    meter = Recorder()
    result = run_go(meter, limits={"max_step": 1.0})
    sent = meter.sent_to("a")
    assert result.points == [{"v": 20.0}]
    assert max(steps(0.0, sent)) <= 1.0 + 1e-9
    assert 20.0 in sent and sent[-1] == 0.0
    assert len(sent) == 40


def test_the_return_from_plus_20_to_minus_20_never_jumps():
    meter = Recorder()
    result = run_go(meter, limits={"max_step": 2.5, "max_voltage": 20.0}, back=True)
    sent = meter.sent_to("a")
    assert result.points == [{"v": -20.0}]
    assert max(steps(0.0, sent)) <= 2.5 + 1e-9
    assert 20.0 in sent and -20.0 in sent and sent[-1] == 0.0


def test_a_walk_starts_from_where_the_instrument_is():
    meter = Recorder(start={"a": 3.0})
    run_go(meter, limits={"max_step": 1.0}, target=0.0)
    assert meter.sent_to("a")[:3] == [2.0, 1.0, 0.0]
    assert max(steps(3.0, meter.sent_to("a"))) <= 1.0 + 1e-9


def test_a_step_that_does_not_divide_the_change_still_lands_exactly():
    meter = Recorder()
    run_go(meter, limits={"max_step": 0.3}, target=1.0)
    sent = meter.sent_to("a")
    assert 1.0 in sent and sent[-1] == 0.0
    assert max(steps(0.0, sent)) <= 0.3 + 1e-9


@pytest.mark.parametrize("target", [25.0, -20.5])
def test_beyond_max_voltage_is_a_limit_error_and_nothing_is_sent(target):
    meter = Recorder()
    result = run_go(meter, limits={"max_voltage": 20.0}, target=target)
    assert result.state == "failed"
    assert result.error.type == "LimitError"
    assert "out" in result.error.message and "20" in result.error.message
    assert result.error.file.endswith("test_kinds.py")
    assert all(abs(volts) <= 20.0 for volts in meter.sent_to("a"))
    assert target not in meter.sent_to("a")


def test_exactly_the_limit_is_allowed_and_an_author_may_catch_a_limit_error():
    assert run_go(Recorder(), limits={"max_voltage": 20.0}).state == "done"

    @experiment(name="Careful", columns={"v": "V"})
    def careful(run, out: kinds.SourceMeter):
        for volts in (1.0, 99.0, 2.0):
            try:
                out.set_voltage(volts)
            except LimitError:
                continue
            run.emit(v=volts)

    result = testing.start(
        careful, roles={"out": (Recorder(), "a")}, limits={"max_voltage": 5.0}
    ).wait()
    assert result.state == "done"
    assert result.points == [{"v": 1.0}, {"v": 2.0}]


def test_step_delay_is_waited_between_the_steps_of_a_walk_only(monkeypatch):
    waits = []
    monkeypatch.setattr(Control, "sleep", lambda self, seconds: waits.append(seconds))
    run_go(Recorder(), limits={"max_step": 1.0, "step_delay": 0.5}, target=3.0)
    assert waits == [
        0.5,
        0.5,
        0.5,
        0.5,
    ]  # three steps up, three steps back: two waits each
    waits.clear()
    run_go(Recorder(), limits={"max_step": 1.0, "step_delay": 0.5}, target=0.5)
    assert waits == []  # one step each way: a sweep finer than max_step is not slowed


def test_limits_are_given_with_each_run():
    meter = Recorder()
    run_go(meter, limits={"max_step": 1.0})
    first = meter.sent_to("a")
    meter.sent.clear()
    run_go(meter, limits={"max_step": 5.0})
    second = meter.sent_to("a")
    assert max(steps(0.0, first)) <= 1.0 + 1e-9
    assert 1.0 + 1e-9 < max(steps(0.0, second)) <= 5.0 + 1e-9


@experiment(name="Pair", columns={"i": "A"})
def pair(
    run,
    gate: kinds.SourceMeter,
    drain: kinds.SourceMeter,
    vg: float = Param(8.0),
    fail: bool = Param(False),
):
    drain.set_voltage(0.5)
    gate.set_voltage(vg)
    if fail:
        raise RuntimeError("the sample broke")
    for _ in range(3):
        run.emit(i=drain.measure_current())


def run_pair(meter, **kwargs):
    return testing.start(
        pair, roles={"gate": (meter, "a"), "drain": (meter, "b")}, **kwargs
    ).wait()


def test_limits_can_differ_from_one_instrument_to_the_next():
    meter = Recorder()
    result = run_pair(
        meter, limits={"gate": {"max_step": 2.0}, "drain": {"max_voltage": 1.0}}
    )
    assert result.state == "done"
    assert max(steps(0.0, meter.sent_to("a"))) <= 2.0 + 1e-9
    assert meter.sent_to("b") == [0.5, 0.0]
    assert (
        run_pair(Recorder(), limits={"gate": {"max_voltage": 5.0}}).error.type
        == "LimitError"
    )


@pytest.mark.parametrize(
    ("limits", "word"),
    [
        ({"max_speed": 1.0}, "max_speed"),
        ({"max_step": 0}, "max_step"),
        ({"max_step": -1.0}, "max_step"),
        ({"max_voltage": "high"}, "max_voltage"),
        ({"step_delay": -0.1}, "step_delay"),
        ({"max_voltage": float("nan")}, "max_voltage"),
        ({"source": {"max_step": 1.0}}, "source"),
    ],
)
def test_wrong_limits_are_refused_before_anything_is_sent(limits, word):
    meter = Recorder()
    with pytest.raises(ParameterError, match=word):
        run_pair(meter, limits=limits)
    assert meter.sent == []


# --- safe state (F6) and data (F3) -----------------------------------------------------


@pytest.mark.parametrize(
    ("kwargs", "state"),
    [
        ({}, "done"),
        ({"stop_after": 1}, "aborted"),
        ({"params": {"fail": True}}, "failed"),
    ],
)
def test_every_ending_leaves_every_channel_at_zero(kwargs, state):
    meter = Recorder()
    result = run_pair(meter, limits={"max_step": 1.0}, **kwargs)
    assert result.state == state
    assert meter.volts == {"a": 0.0, "b": 0.0}
    assert max(steps(0.0, meter.sent_to("a"))) <= 1.0 + 1e-9


def test_an_instrument_that_was_only_read_is_made_safe_too():
    @experiment(name="Look", columns={"v": "V"})
    def look(run, out: kinds.SourceMeter):
        run.emit(v=out.measure_voltage())

    meter = Recorder(start={"a": 4.0})
    testing.start(look, roles={"out": (meter, "a")}, limits={"max_step": 1.0}).wait()
    assert meter.sent_to("a") == [3.0, 2.0, 1.0, 0.0]


def test_one_instrument_failing_to_get_safe_does_not_stop_the_others():
    @driver(name="Stuck", channels=("a", "b"))
    class Stuck(Recorder):
        def set_voltage(self, channel, volts):
            if channel == "a" and volts == 0.0:
                raise OSError("the instrument does not answer")
            super().set_voltage(channel, volts)

    meter = Stuck()
    result = run_pair(meter)
    assert meter.volts["b"] == 0.0
    assert any(
        line.startswith("safe state failed: gate:") and "does not answer" in line
        for line in result.log
    )
    assert result.state == "failed"
    assert "does not answer" in result.error.message
    failed = run_pair(Stuck(), params={"fail": True})
    assert failed.error.message == "the sample broke"
    assert any(line.startswith("safe state failed: gate:") for line in failed.log)


def test_voltage_changes_alone_are_not_data():
    @experiment(name="Ramp only", columns={"v": "V"})
    def ramp_only(run, out: kinds.SourceMeter):
        out.set_voltage(10.0)
        out.set_voltage(-10.0)

    meter = Recorder()
    result = testing.start(
        ramp_only, roles={"out": (meter, "a")}, limits={"max_step": 1.0}
    ).wait()
    assert result.state == "done"
    assert result.points == []
    assert len(meter.sent) > 30


# --- one experiment, any driver (F8) ---------------------------------------------------


def test_a_second_driver_runs_the_same_experiment_unchanged():
    @driver(name="Other", channels=("1", "2"))
    class Other(kinds.SourceMeter):
        def __init__(self):
            self.level = {}

        def connect(self, address):
            pass

        def set_voltage(self, channel, volts):
            self.level[channel] = volts

        def measure_voltage(self, channel):
            return self.level.get(channel, 0.0)

        def measure_current(self, channel):
            return 2e-6 * self.level.get(channel, 0.0)

    recorder, other = Recorder(), Other()
    first = run_pair(recorder)
    second = testing.start(
        pair, roles={"gate": (other, "1"), "drain": (other, "2")}
    ).wait()
    assert first.state == second.state == "done"
    assert first.points == [{"i": 0.5e-6}] * 3
    assert second.points == [{"i": 1e-6}] * 3
    assert other.level == {"1": 0.0, "2": 0.0}


# --- binding and ports (F11) -----------------------------------------------------------


@driver(name="Single", channels=("only",))
class Single(Recorder):
    def __init__(self):
        super().__init__(start={"only": 0.0})


def test_a_one_channel_driver_needs_no_channel_name():
    meter = Single()
    assert testing.start(go, roles={"out": meter}).wait().state == "done"
    assert meter.sent == [("only", 20.0), ("only", 0.0)]


@pytest.mark.parametrize(
    ("bindings", "word"),
    [
        ({"gate": (Recorder(), "a")}, "drain"),
        ({"gate": (Recorder(), "a"), "drain": (Recorder(), "c")}, "a, b"),
        ({"gate": (Recorder(), "a"), "drain": Recorder()}, "drain"),
        ({"gate": (Recorder(), "a"), "drain": (object(), "b")}, "drain"),
        (
            {
                "gate": (Recorder(), "a"),
                "drain": (Recorder(), "b"),
                "bulk": (Recorder(), "a"),
            },
            "bulk",
        ),
    ],
)
def test_wrong_bindings_are_refused_by_name(bindings, word):
    with pytest.raises(ParameterError, match=word):
        bind(pair.__nanoapp__, bindings, None)


def test_a_driver_that_does_not_play_the_kind_is_refused():
    class Thermometer(kinds.Kind):
        methods = ("read_temperature",)

    @experiment(name="Warm", columns={"t": "K"})
    def warm(run, stage: Thermometer):
        run.emit(t=stage.read_temperature())

    with pytest.raises(ParameterError, match="stage"):
        bind(warm.__nanoapp__, {"stage": (Recorder(), "a")}, None)


def test_an_unknown_method_or_a_keyword_argument_fails_the_run_with_a_clear_message():
    @experiment(name="Old habit", columns={"v": "V"})
    def old_habit(run, out: kinds.SourceMeter):
        out.ramp_to(5.0)

    result = testing.start(old_habit, roles={"out": (Recorder(), "a")}).wait()
    assert (result.state, result.error.type) == ("failed", "AttributeError")
    assert "ramp_to" in result.error.message and "set_voltage" in result.error.message

    @experiment(name="Keyword", columns={"v": "V"})
    def keyword(run, out: kinds.SourceMeter):
        out.set_voltage(volts=5.0)

    result = testing.start(keyword, roles={"out": (Recorder(), "a")}).wait()
    assert (result.state, result.error.type) == ("failed", "TypeError")


def test_a_voltage_that_is_not_a_number_fails_the_run_and_sends_nothing():
    @experiment(name="Text", columns={"v": "V"})
    def text(run, out: kinds.SourceMeter):
        out.set_voltage("5")

    meter = Recorder()
    result = testing.start(text, roles={"out": (meter, "a")}).wait()
    assert (result.state, result.error.type) == ("failed", "TypeError")
    assert "5" not in [volts for _, volts in meter.sent]


# --- raw access (F9) -------------------------------------------------------------------


@driver(name="Talker", channels=("a", "b"))
class Talker(Recorder):
    def __init__(self):
        super().__init__()
        self.written = []

    def write(self, command):
        self.written.append(command)

    def query(self, command):
        return "ACME,Model 1,0001,1.0" if command == "*IDN?" else ""


@experiment(name="Ask", columns={"idn": ""})
def ask(run, inst: kinds.Raw):
    run.emit(idn=inst.query("*IDN?"))
    inst.write("OUTP ON")


def test_raw_commands_reach_the_instrument_as_they_are_and_are_logged():
    talker = Talker()
    result = testing.start(ask, roles={"inst": talker}).wait()
    assert result.state == "done"
    assert result.points == [{"idn": "ACME,Model 1,0001,1.0"}]
    assert talker.written == ["OUTP ON"]
    assert result.log == ["raw query: *IDN?", "raw write: OUTP ON"]
    assert talker.sent == []  # Raw has no safe state of its own


def test_raw_needs_a_driver_with_write_and_query():
    with pytest.raises(ParameterError, match="inst"):
        testing.start(ask, roles={"inst": Recorder()}).wait()


def test_raw_and_a_source_meter_role_can_share_one_instrument():
    @experiment(name="Both", columns={"idn": ""})
    def both(run, inst: kinds.Raw, out: kinds.SourceMeter):
        out.set_voltage(1.0)
        run.emit(idn=inst.query("*IDN?"))

    talker = Talker()
    result = testing.start(both, roles={"inst": talker, "out": (talker, "b")}).wait()
    assert result.state == "done"
    assert talker.sent == [("b", 1.0), ("b", 0.0)]


# --- a kind written outside the SDK, with public names only (F10) ----------------------


class Heater(kinds.Kind):
    """A stage heater: the experiment sets a temperature and reads it back."""

    methods = ("set_temperature", "read_temperature")
    limits = ("max_temperature",)

    @classmethod
    def call(cls, link, method, *args):
        if method == "set_temperature":
            limit = link.limits.get("max_temperature")
            if limit is not None and args[0] > limit:
                raise LimitError(
                    f"{link.name}: {args[0]} K is beyond the limit of {limit} K"
                )
            link.log(f"heating to {args[0]} K")
        return link.send(method, *args)

    @classmethod
    def make_safe(cls, link):
        link.send("heater_off")


@driver(name="Fake stage", channels=("stage",))
class FakeStage(Heater):
    def __init__(self):
        self.kelvin, self.on = 4.2, False

    def connect(self, address):
        pass

    def set_temperature(self, channel, kelvin):
        self.kelvin, self.on = kelvin, True

    def read_temperature(self, channel):
        return self.kelvin

    def heater_off(self, channel):
        self.on = False


@experiment(name="Warm up", columns={"t": "K"})
def warm_up(run, stage: Heater, target: float = Param(300.0, unit="K")):
    stage.set_temperature(target)
    run.emit(t=stage.read_temperature())


def test_a_new_role_gets_ports_limits_and_a_safe_state():
    stage = FakeStage()
    result = testing.start(
        warm_up, roles={"stage": stage}, limits={"max_temperature": 320.0}
    ).wait()
    assert result.state == "done"
    assert result.points == [{"t": 300.0}]
    assert result.log == ["heating to 300.0 K"]
    assert stage.on is False
    hot = testing.start(
        warm_up,
        roles={"stage": (FakeStage(), "stage")},
        limits={"max_temperature": 320.0},
        params={"target": 400.0},
    ).wait()
    assert (hot.state, hot.error.type) == ("failed", "LimitError")
    with pytest.raises(ParameterError, match="max_step"):
        testing.start(
            warm_up, roles={"stage": FakeStage()}, limits={"max_step": 1.0}
        ).wait()


def sdk_kinds():
    return [
        item
        for item in (getattr(kinds, name) for name in kinds.__all__)
        if isinstance(item, type)
    ]


@pytest.mark.parametrize("kind", sdk_kinds(), ids=lambda kind: kind.__name__)
def test_a_role_gives_one_unit_to_each_limit_and_readings_and_setting_are_methods(
    kind,
):
    assert set(kind.limit_units) == set(kind.limits)
    assert all(isinstance(unit, str) for unit in kind.limit_units.values())
    for name, unit, method in kind.readings:
        assert name and isinstance(unit, str)
        assert method in kind.methods
    if kind.setting is not None:
        name, unit, method = kind.setting
        assert name and isinstance(unit, str)
        assert method in kind.methods


def test_a_role_says_nothing_about_itself_until_it_is_told_to():
    class Bare(kinds.Kind):
        methods = ("poke",)

    assert (Bare.limit_units, Bare.readings, Bare.setting) == ({}, (), None)


def test_the_source_meter_describes_its_form_and_its_panel():
    assert kinds.SourceMeter.limit_units == {
        "max_voltage": "V",
        "max_step": "V",
        "step_delay": "s",
    }
    assert kinds.SourceMeter.readings == (
        ("voltage", "V", "measure_voltage"),
        ("current", "A", "measure_current"),
    )
    assert kinds.SourceMeter.setting == ("voltage", "V", "set_voltage")


def test_raw_has_no_limits_no_readings_and_nothing_to_set():
    assert (kinds.Raw.limits, kinds.Raw.limit_units) == ((), {})
    assert (kinds.Raw.readings, kinds.Raw.setting) == ((), None)


def test_by_name_finds_a_role_and_lists_the_known_names_when_it_cannot():
    assert kinds.by_name("SourceMeter") is kinds.SourceMeter
    assert kinds.by_name("Raw") is kinds.Raw

    class Spectrometer(kinds.Kind):
        methods = ("scan",)

    assert kinds.by_name("Spectrometer") is Spectrometer
    with pytest.raises(LookupError) as caught:
        kinds.by_name("Frobnicator")
    message = str(caught.value)
    assert "Frobnicator" in message
    assert "SourceMeter" in message and "Raw" in message


@driver(name="Stubborn", channels=("a", "b"))
class Stubborn(Recorder):
    """Tells the truth the first time it is asked, then 9 V; counts the questions."""

    def __init__(self):
        super().__init__()
        self.measured = 0

    def measure_voltage(self, channel):
        self.measured += 1
        return self.volts[channel] if self.measured == 1 else 9.0


@experiment(name="Up twice", columns={"v": "V"})
def up_twice(run, out: kinds.SourceMeter):
    out.set_voltage(1.0)
    out.set_voltage(2.0)
    run.emit(v=2.0)


def test_the_walk_starts_from_the_last_voltage_set_not_from_a_new_measurement():
    meter = Stubborn()
    result = testing.start(
        up_twice, roles={"out": (meter, "a")}, limits={"max_step": 0.5}
    ).wait()
    assert result.state == "done"
    assert meter.sent_to("a")[:4] == [0.5, 1.0, 1.5, 2.0]
    assert meter.sent_to("a")[-1] == 0.0
    assert meter.measured == 1  # the first walk only, before anything was set
