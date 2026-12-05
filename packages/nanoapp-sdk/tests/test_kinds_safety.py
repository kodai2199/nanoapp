"""M6.4 review: the walk and make_safe, on fake links, with a read-back that lies."""

import pytest

from nanoapp_sdk import DeclarationError, LimitError, kinds


class Link:
    """A made-up link to a source meter: records every call, fails on demand."""

    def __init__(self, limits=None, read=0.0, fail_on=()):
        self.limits = dict(limits or {})
        self.name = "out"
        self.state = {}
        self.calls = []
        self.read = read  # what measure_voltage answers, or an exception to raise
        self.fail_on = set(fail_on)  # numbers (from 1) of the set_voltage calls to fail
        self.attempts = 0
        self.slept = []

    @property
    def sent(self):
        return [c[1] for c in self.calls if c[0] == "set_voltage"]

    def send(self, method, *args):
        self.calls.append((method, *args))
        if method == "measure_voltage":
            if isinstance(self.read, Exception):
                raise self.read
            return self.read
        if method == "set_voltage":
            self.attempts += 1
            if self.attempts in self.fail_on:
                raise OSError(f"link dropped {self.attempts}")
        return None

    def sleep(self, seconds):
        self.slept.append(seconds)

    def checkpoint(self):
        pass

    def log(self, message):
        pass


class Safe(kinds.SourceMeter):
    methods = kinds.SourceMeter.methods + ("output_off",)
    safe = "output_off"


BAD_READS = [
    9.91e37,  # SCPI's not-a-number sentinel, what an overload reads
    9.9e37,  # its +infinity
    -9.9e37,
    float("nan"),
    float("inf"),
    -float("inf"),
    None,
    True,
    "1.0",
]


# the walk --------------------------------------------------------------------------


def test_a_downward_walk_goes_in_steps_and_lands_on_the_target():
    link = Link({"max_step": 1.0})
    link.state["voltage"] = 3.0
    kinds.SourceMeter.call(link, "set_voltage", -1.0)
    assert link.sent == [2.0, 1.0, 0.0, -1.0]


def test_a_target_that_is_not_a_multiple_of_max_step_lands_exactly():
    link = Link({"max_step": 1.0})
    kinds.SourceMeter.call(link, "set_voltage", 2.5)
    assert len(link.sent) == 3 and link.sent[-1] == 2.5
    steps = [b - a for a, b in zip([0.0, *link.sent], link.sent)]
    assert all(0 < step <= 1.0 + 1e-9 for step in steps)


def test_a_max_step_larger_than_the_change_is_one_step():
    link = Link({"max_step": 10.0})
    link.state["voltage"] = 0.0
    kinds.SourceMeter.call(link, "set_voltage", 0.5)
    assert link.sent == [0.5]


def test_a_walk_of_exactly_max_steps_runs_and_one_more_is_refused():
    assert kinds.MAX_STEPS == 10_000
    link = Link({"max_step": 1e-3})
    link.state["voltage"] = 0.0
    kinds.SourceMeter.call(link, "set_voltage", 10.0)
    assert len(link.sent) == 10_000 and link.sent[-1] == 10.0
    link = Link({"max_step": 1e-3})
    link.state["voltage"] = 0.0
    with pytest.raises(LimitError, match=r"max_step.*20000"):
        kinds.SourceMeter.call(link, "set_voltage", 20.0)
    assert link.calls == []


# the read-back ---------------------------------------------------------------------


@pytest.mark.parametrize("read", BAD_READS)
def test_a_read_back_that_is_not_a_number_refuses_the_walk(read):
    link = Link({"max_voltage": 20.0, "max_step": 1.0}, read=read)
    with pytest.raises(LimitError) as caught:
        kinds.SourceMeter.call(link, "set_voltage", 1.0)
    message = str(caught.value)
    assert "out" in message and "measure_voltage" in message and "V" in message
    assert link.sent == []


def test_an_overload_sentinel_read_back_names_the_value_and_is_not_a_level():
    link = Link({"max_voltage": 20.0}, read=9.91e37)
    with pytest.raises(
        LimitError, match=r"out.*measure_voltage.*9\.91e\+37.*not a finite number"
    ):
        kinds.SourceMeter.call(link, "set_voltage", 1.0)
    assert link.sent == []


def test_a_huge_read_back_without_a_bound_is_stopped_by_the_step_count():
    link = Link({"max_step": 0.1}, read=1e6)
    with pytest.raises(LimitError, match="max_step"):
        kinds.SourceMeter.call(link, "set_voltage", 1.0)
    assert link.sent == []


def test_a_read_back_exactly_at_the_bound_is_usable():
    link = Link({"max_voltage": 20.0}, read=-20.0)
    kinds.SourceMeter.call(link, "set_voltage", 1.0)
    assert link.sent == [1.0]


def test_a_read_back_that_raises_is_not_hidden():
    link = Link(read=OSError("timeout"))
    with pytest.raises(OSError, match="timeout"):
        kinds.SourceMeter.call(link, "set_voltage", 1.0)
    assert link.sent == []


# make_safe -------------------------------------------------------------------------


def test_make_safe_reads_the_level_when_nothing_was_set():
    link = Link({"max_step": 1.0}, read=2.0)
    kinds.SourceMeter.make_safe(link)
    assert link.sent == [1.0, 0.0]
    assert [c for c in link.calls if c[0] == "measure_voltage"] == [
        ("measure_voltage",)
    ]


def test_make_safe_starts_from_the_state_without_reading():
    link = Link({"max_step": 1.0}, read=99.0)
    link.state["voltage"] = 2.0
    Safe.make_safe(link)
    assert link.calls == [
        ("set_voltage", 1.0),
        ("set_voltage", 0.0),
        ("output_off",),
    ]


def test_a_failing_setter_mid_walk_still_zeroes_calls_safe_and_raises_the_first_error():
    link = Link({"max_step": 1.0}, fail_on={2})
    link.state["voltage"] = 3.0
    with pytest.raises(OSError, match="dropped 2"):
        Safe.make_safe(link)
    assert link.calls == [
        ("set_voltage", 2.0),
        ("set_voltage", 1.0),  # fails
        ("set_voltage", 0.0),  # the one direct try
        ("output_off",),
    ]


def test_errors_in_the_fallback_do_not_hide_the_first_one():
    link = Link({"max_step": 1.0}, fail_on={2, 3})
    link.state["voltage"] = 3.0
    with pytest.raises(OSError, match="dropped 2"):
        Safe.make_safe(link)
    assert link.calls[-1] == ("output_off",)
    assert link.attempts == 3


def test_a_failing_safe_method_is_raised_after_a_clean_walk():
    class Failing(Safe):
        pass

    link = Link()
    link.state["voltage"] = 1.0

    def boom(*args):
        raise OSError("relay stuck")

    send = link.send
    link.send = lambda method, *args: (
        boom() if method == "output_off" else send(method, *args)
    )
    with pytest.raises(OSError, match="relay stuck"):
        Failing.make_safe(link)
    assert link.sent == [0.0]


@pytest.mark.parametrize("read", BAD_READS)
def test_an_unusable_read_back_sends_zero_directly_then_safe(read):
    link = Link({"max_voltage": 20.0, "max_step": 0.1}, read=read)
    with pytest.raises(LimitError):
        Safe.make_safe(link)
    assert link.calls == [
        ("measure_voltage",),
        ("set_voltage", 0.0),
        ("output_off",),
    ]


def test_a_read_back_that_raises_sends_zero_directly_then_safe_and_raises_it():
    link = Link(read=OSError("timeout"))
    with pytest.raises(OSError, match="timeout"):
        Safe.make_safe(link)
    assert link.calls == [
        ("measure_voltage",),
        ("set_voltage", 0.0),
        ("output_off",),
    ]


def test_a_kind_without_a_safe_method_still_zeroes_when_its_walk_fails():
    link = Link({"max_step": 1.0}, fail_on={1})
    link.state["voltage"] = 2.0
    with pytest.raises(OSError, match="dropped 1"):
        kinds.SourceMeter.make_safe(link)
    assert link.sent == [1.0, 0.0]


def test_the_kinds_own_zero_is_exempt_from_the_bound():
    class Offset(Safe):
        zero = 5.0

    link = Link({"max_voltage": 1.0})
    link.state["voltage"] = 1.0
    Offset.make_safe(link)
    assert link.calls == [("set_voltage", 5.0), ("output_off",)]
    with pytest.raises(LimitError, match="beyond the limit"):
        Offset.call(Link({"max_voltage": 1.0}), "set_voltage", 5.0)


# the walk to safety is never one jump ----------------------------------------------


def test_make_safe_from_beyond_the_bound_walks_down_in_steps():
    link = Link({"max_voltage": 5.0, "max_step": 1.0}, read=8.0)
    kinds.SourceMeter.make_safe(link)
    assert link.sent == [7.0, 6.0, 5.0, 4.0, 3.0, 2.0, 1.0, 0.0]


def test_make_safe_from_beyond_the_bound_keeps_the_step_delay():
    link = Link({"max_voltage": 5.0, "max_step": 4.0, "step_delay": 0.5}, read=8.0)
    kinds.SourceMeter.make_safe(link)
    assert link.sent == [4.0, 0.0]
    assert link.slept == [0.5]


def test_an_ordinary_walk_accepts_noise_just_over_the_bound():
    link = Link({"max_voltage": 5.0}, read=5.004)
    kinds.SourceMeter.call(link, "set_voltage", 1.0)
    assert link.sent == [1.0]


def test_an_ordinary_walk_refuses_a_read_back_really_beyond_the_bound():
    link = Link({"max_voltage": 5.0}, read=5.2)
    with pytest.raises(
        LimitError, match=r"read back 5\.2 V, beyond the limit of 5\.0 V"
    ):
        kinds.SourceMeter.call(link, "set_voltage", 1.0)
    assert link.sent == []


def test_make_safe_with_a_read_back_that_is_not_finite_sends_zero_directly():
    link = Link({"max_voltage": 5.0, "max_step": 1.0}, read=float("nan"))
    with pytest.raises(LimitError, match="not a finite number"):
        kinds.SourceMeter.make_safe(link)
    assert link.sent == [0.0]


# a kind that cannot be zeroed is never walked to zero ------------------------------


class HoldOnly(Safe):
    at_end = ("hold",)


def test_a_hold_only_kind_is_not_zeroed_but_still_calls_safe():
    link = Link({"max_step": 1.0}, read=3.0)
    HoldOnly.make_safe(link)
    assert link.calls == [("output_off",)]


def test_a_hold_only_kind_without_safe_sends_nothing():
    class Hold(kinds.SourceMeter):
        at_end = ("hold",)

    link = Link(read=3.0)
    link.state["voltage"] = 3.0
    Hold.make_safe(link)
    assert link.calls == []


# a kind that cannot walk never runs unbounded --------------------------------------


class NoLevel(kinds.Kind):
    methods = ("set_v", "get_v")
    limits = ("max_v", "max_step")
    setting = ("v", "V", "set_v")
    bound = "max_v"


def test_a_setting_without_a_level_refuses_the_call_and_sends_nothing():
    link = Link({"max_v": 5.0})
    with pytest.raises(DeclarationError, match="declares a setting but no level"):
        NoLevel.call(link, "set_v", 1000.0)
    assert link.calls == []


def test_a_setting_without_a_level_refuses_make_safe_and_sends_nothing():
    link = Link()
    with pytest.raises(DeclarationError, match="declares a setting but no level"):
        NoLevel.make_safe(link)
    assert link.calls == []


def test_a_walk_of_too_many_steps_to_safety_is_not_a_jump():
    link = Link({"max_step": 0.001}, read=20.0)
    with pytest.raises(LimitError, match="max_step"):
        Safe.make_safe(link)
    assert link.sent == []
    assert link.calls == [("measure_voltage",), ("output_off",)]  # safe is still asked
