"""M8.1 F3, R8: the temperature controller kind, its limits and its walk, on a fake link."""

import pytest

from nanoapp_sdk import LimitError, kinds


class Link:
    """A made-up link to a temperature controller: records every call."""

    def __init__(self, limits=None, read=300.0):
        self.limits = dict(limits or {})
        self.name = "controller"
        self.state = {}
        self.calls = []
        self.read = read
        self.slept = []

    @property
    def sent(self):
        return [c[1] for c in self.calls if c[0] == "set_temperature"]

    def send(self, method, *args):
        self.calls.append((method, *args))
        return self.read if method == "read_setpoint" else None

    def sleep(self, seconds):
        self.slept.append(seconds)

    def checkpoint(self):
        pass

    def log(self, message):
        pass


def test_the_kind_declares_what_the_spec_says():
    data = kinds.TemperatureController.describe()
    assert data["methods"] == [
        "set_temperature",
        "read_temperature",
        "read_setpoint",
    ]
    assert data["limits"] == ["max_temperature", "max_rate"]
    assert data["limit_units"] == {"max_temperature": "K", "max_rate": "K/min"}
    assert data["readings"] == [["temperature", "K", "read_temperature"]]
    assert data["setting"] == ["temperature", "K", "set_temperature"]
    assert (data["level"], data["bound"], data["at_end"]) == (
        "read_setpoint",
        "max_temperature",
        ["keep"],
    )
    assert data["label"] == {
        "en": "Temperature controller",
        "it": "Controllore di temperatura",
    }
    assert kinds.by_name("TemperatureController") is kinds.TemperatureController


def test_the_set_point_is_walked_at_max_rate_a_sixtieth_of_it_every_second():
    link = Link({"max_rate": 60.0})  # 60 K/min is 1 K each second
    kinds.TemperatureController.call(link, "set_temperature", 303.0)
    assert link.sent == [301.0, 302.0, 303.0]
    assert link.slept == [1.0, 1.0]
    assert link.calls[0] == ("read_setpoint",)  # not the sample's temperature


def test_a_slower_rate_takes_smaller_steps():
    link = Link({"max_rate": 6.0})  # 0.1 K each second
    link.state["temperature"] = 300.0
    kinds.TemperatureController.call(link, "set_temperature", 300.3)
    assert [round(v, 6) for v in link.sent] == [300.1, 300.2, 300.3]
    assert link.sent[-1] == 300.3


def test_without_max_rate_the_set_point_jumps():
    link = Link()
    kinds.TemperatureController.call(link, "set_temperature", 80.0)
    assert link.sent == [80.0] and link.slept == []


def test_the_walk_down_takes_equal_steps_under_the_rate_and_lands_exactly():
    link = Link({"max_rate": 60.0}, read=82.5)
    kinds.TemperatureController.call(link, "set_temperature", 80.0)
    assert len(link.sent) == 3 and link.sent[-1] == 80.0
    steps = [a - b for a, b in zip([82.5, *link.sent], link.sent)]
    assert all(0 < step <= 1.0 + 1e-9 for step in steps)


def test_a_value_above_max_temperature_is_refused_before_anything_is_sent():
    link = Link({"max_temperature": 400.0, "max_rate": 60.0})
    with pytest.raises(LimitError, match=r"max_temperature"):
        kinds.TemperatureController.call(link, "set_temperature", 400.5)
    assert link.calls == []


def test_a_read_back_beyond_max_temperature_refuses_the_walk():
    link = Link({"max_temperature": 400.0}, read=450.0)
    with pytest.raises(LimitError, match="read_setpoint"):
        kinds.TemperatureController.call(link, "set_temperature", 300.0)
    assert link.sent == []


def test_ending_keeps_the_controller_where_it_is():
    link = Link({"max_rate": 60.0})
    link.state["temperature"] = 80.0
    kinds.TemperatureController.make_safe(link)
    assert link.calls == []


def test_the_pace_of_a_walk_comes_from_max_rate_or_from_max_step_and_step_delay():
    assert kinds.pace({"max_rate": 30.0}) == (0.5, 1.0)
    assert kinds.pace({"max_step": 2.0, "step_delay": 0.1}) == (2.0, 0.1)
    assert kinds.pace({"max_step": 0.0}) == (None, 0.0)
    assert kinds.pace({}) == (None, 0.0)


def test_a_walk_over_the_step_limit_names_max_rate_and_not_max_step():
    link = Link({"max_rate": 0.0006})  # 1e-5 K each second: 20 K is 2 000 000 steps
    link.state["temperature"] = 300.0
    with pytest.raises(LimitError) as caught:
        kinds.TemperatureController.call(link, "set_temperature", 320.0)
    message = str(caught.value)
    assert "max_rate 0.0006 K/min" in message and "raise max_rate" in message
    assert "max_step" not in message
    assert link.sent == []
