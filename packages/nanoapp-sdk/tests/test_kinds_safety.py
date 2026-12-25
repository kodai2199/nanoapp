"""M6.4 review: the walk and make_safe, on fake links, with a read-back that lies."""

import pytest

from nanoapp_sdk import LimitError, kinds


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

    def has(self, method):
        return False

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
    float("nan"),
    float("inf"),
    None,
    True,
    "1.0",
]


# the walk --------------------------------------------------------------------------


def test_a_target_that_is_not_a_multiple_of_max_step_lands_exactly():
    link = Link({"max_step": 1.0})
    kinds.SourceMeter.call(link, "set_voltage", 2.5)
    assert len(link.sent) == 3 and link.sent[-1] == 2.5
    steps = [b - a for a, b in zip([0.0, *link.sent], link.sent)]
    assert all(0 < step <= 1.0 + 1e-9 for step in steps)


def test_million_step_walk_allowed():
    assert kinds.MAX_STEPS == 1_000_000
    stepper = kinds.Stepper(0.0, 1000.0, 1e-3)  # counts only: nothing is walked here
    assert stepper.steps == 1_000_000 and stepper.left == 1_000_000
    assert kinds.Stepper(0.0, 1000.0, 1e-3).next_level == pytest.approx(1e-3)


def test_more_than_million_refused():
    with pytest.raises(LimitError, match=r"1000001 steps.*1000000"):
        kinds.Stepper(0.0, 1000.001, 1e-3)
    link = Link({"max_step": 1e-3})
    link.state["voltage"] = 0.0
    with pytest.raises(LimitError, match=r"max_step.*2000000"):
        kinds.SourceMeter.call(link, "set_voltage", 2000.0)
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


def test_a_failing_setter_mid_walk_walks_again_calls_safe_and_raises_the_first_error():
    link = Link({"max_step": 1.0}, fail_on={2})
    link.state["voltage"] = 3.0
    with pytest.raises(OSError, match="dropped 2"):
        Safe.make_safe(link)
    assert link.calls == [
        ("set_voltage", 2.0),
        ("set_voltage", 1.0),  # fails
        ("set_voltage", 1.0),  # walked again, in steps
        ("set_voltage", 0.0),
        ("output_off",),
    ]


def test_errors_in_the_fallback_do_not_hide_the_first_one():
    link = Link({"max_step": 1.0}, fail_on={2, 3})
    link.state["voltage"] = 3.0
    with pytest.raises(OSError, match="dropped 2"):
        Safe.make_safe(link)
    assert link.calls[-1] == ("output_off",)
    assert link.sent == [2.0, 1.0, 1.0, 1.0, 0.0]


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
        ("measure_voltage",),  # asked again before the one direct zero
        ("set_voltage", 0.0),
        ("output_off",),
    ]


def test_a_read_back_that_raises_sends_zero_directly_then_safe_and_raises_it():
    link = Link(read=OSError("timeout"))
    with pytest.raises(OSError, match="timeout"):
        Safe.make_safe(link)
    assert link.calls == [
        ("measure_voltage",),
        ("measure_voltage",),  # asked again before the one direct zero
        ("set_voltage", 0.0),
        ("output_off",),
    ]


def test_a_kind_without_a_safe_method_walks_again_when_its_walk_fails():
    link = Link({"max_step": 1.0}, fail_on={1})
    link.state["voltage"] = 2.0
    with pytest.raises(OSError, match="dropped 1"):
        kinds.SourceMeter.make_safe(link)
    assert link.sent == [1.0, 1.0, 0.0]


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


# a kind that cannot be zeroed is never walked to zero ------------------------------


class KeepOnly(Safe):
    at_end = ("keep",)


def test_a_keep_only_kind_is_not_zeroed_but_still_calls_safe():
    link = Link({"max_step": 1.0}, read=3.0)
    KeepOnly.make_safe(link)
    assert link.calls == [("output_off",)]


def test_a_walk_of_too_many_steps_to_safety_is_not_a_jump():
    link = Link({"max_step": 0.00001}, read=20.0)
    with pytest.raises(LimitError, match="max_step"):
        Safe.make_safe(link)
    assert link.sent == []
    assert link.calls == [("measure_voltage",), ("output_off",)]  # safe is still asked


def test_a_huge_read_back_without_a_bound_is_stopped_by_the_step_count():
    link = Link({"max_step": 0.1}, read=1e6)
    with pytest.raises(LimitError, match="max_step"):
        kinds.SourceMeter.call(link, "set_voltage", 1.0)
    assert link.sent == []


# --- jump and check_level (M9.2 A2) -------------------------------------------------


class Checked(kinds.SourceMeter):
    """A driver with its own check_level, the Keithley's way."""


class JumpLink(Link):
    def __init__(self, *args, has=(), **kwargs):
        super().__init__(*args, **kwargs)
        self._has = set(has)

    def has(self, method):
        return method in self._has

    def send(self, method, *args):
        if method == "check_level" and "check_level" in self._has:
            self.calls.append((method, *args))
            if abs(args[0]) > 30:
                raise LimitError("the model's envelope")
            return None
        return super().send(method, *args)


def test_jump_within_edge_is_one_command():
    link = JumpLink({"max_edge": 1.0, "max_step": 0.1, "max_voltage": 10.0}, read=0.5)
    kinds.SourceMeter.call(link, "jump", 1.5)
    assert link.sent == [1.5]  # one command, not a walk of steps of 0.1
    kinds.SourceMeter.call(link, "jump", 0.6)
    assert link.sent == [1.5, 0.6]
    assert link.slept == []


def test_jump_beyond_edge_refused():
    link = JumpLink({"max_edge": 1.0, "max_voltage": 20.0}, read=0.0)
    with pytest.raises(LimitError, match=r"\Aa 10 V jump; the out allows 1 V\Z"):
        kinds.SourceMeter.call(link, "jump", 10.0)
    assert link.sent == []  # nothing sent, and never walked quietly


def test_jump_without_edge_refused():
    link = JumpLink({"max_voltage": 20.0}, read=0.0)
    with pytest.raises(LimitError, match=r"\Athe out has no direct edges\Z"):
        kinds.SourceMeter.call(link, "jump", 0.1)
    assert link.sent == []


def test_jump_beyond_max_voltage_refused():
    link = JumpLink({"max_edge": 50.0, "max_voltage": 5.0}, read=0.0)
    with pytest.raises(LimitError, match="beyond limit"):
        kinds.SourceMeter.call(link, "jump", 6.0)
    assert link.sent == []


def test_check_level_default():
    link = JumpLink({"max_voltage": 10.0})
    kinds.SourceMeter.call(link, "check_level", -10.0)
    with pytest.raises(LimitError, match="beyond"):
        kinds.SourceMeter.call(link, "check_level", 10.5)
    wide = JumpLink({"max_voltage": 500.0})
    with pytest.raises(LimitError, match="200"):
        kinds.SourceMeter.call(wide, "check_level", 250.0)
    assert link.sent == [] and link.calls == []  # it touches no instrument


def test_check_level_uses_the_drivers_own_when_it_has_one():
    link = JumpLink({"max_voltage": 100.0}, has=("check_level",))
    kinds.SourceMeter.call(link, "check_level", 20.0)
    with pytest.raises(LimitError, match="envelope"):
        kinds.SourceMeter.call(link, "check_level", 40.0)
    assert link.calls == [("check_level", 20.0), ("check_level", 40.0)]


@pytest.mark.parametrize(
    "limits, read, volts, sent",
    [
        ({"max_edge": 2.0, "max_voltage": 10.0}, 0.5, -1.5, [-1.5]),  # negative volts
        ({"max_edge": 0, "max_voltage": 10.0}, 2.0, 2.0, [2.0]),  # only the same level
        ({"max_edge": 1.0, "max_voltage": 10.0}, 0.0, 1.0, [1.0]),  # exactly the edge
        ({"max_edge": 0.3, "max_voltage": 10.0}, 0.1, 0.4, [0.4]),  # float noise
    ],
)
def test_jump_edge_cases_pass(limits, read, volts, sent):
    link = JumpLink(limits, read=read)
    kinds.SourceMeter.call(link, "jump", volts)
    assert link.sent == sent


@pytest.mark.parametrize(
    "limits, read, volts",
    [
        ({"max_edge": 0, "max_voltage": 10.0}, 2.0, 2.5),  # zero edge: no change at all
        ({"max_edge": 1.0, "max_voltage": 10.0}, 0.5, -0.6),  # across zero counts
        ({"max_edge": 1.0, "max_voltage": 10.0}, 0.0, 1.001),  # just beyond the edge
    ],
)
def test_jump_edge_cases_refused(limits, read, volts):
    link = JumpLink(limits, read=read)
    with pytest.raises(LimitError, match="jump"):
        kinds.SourceMeter.call(link, "jump", volts)
    assert link.sent == []


def test_jump_after_a_walked_set_voltage_starts_from_the_new_level():
    link = JumpLink({"max_edge": 1.0, "max_step": 0.5, "max_voltage": 10.0}, read=0.0)
    kinds.SourceMeter.call(link, "set_voltage", 3.0)  # walked, not read again
    with pytest.raises(LimitError, match="jump"):
        kinds.SourceMeter.call(link, "jump", 0.5)  # 2.5 V away from 3 V
    kinds.SourceMeter.call(link, "jump", 3.8)
    assert link.sent[-1] == 3.8


@pytest.mark.parametrize("bad", [9.9e37, float("nan"), "x", None])
def test_first_jump_with_an_unusable_read_back_sends_nothing(bad):
    link = JumpLink({"max_edge": 1.0, "max_voltage": 10.0}, read=bad)
    with pytest.raises(LimitError, match="read back"):
        kinds.SourceMeter.call(link, "jump", 0.5)
    assert link.sent == []
