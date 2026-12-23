"""Where a walk starts after a set that raised. The meter here keeps its physical output, and
its reads lie low (compliance) or fail, so only what the link was told can be trusted."""

import math
import random

import pytest

from nanoapp_sdk import experiment, kinds, testing

STEP = 0.5
LIMITS = {"max_step": STEP, "step_delay": 0.0, "max_voltage": 20.0}


class Meter(testing.SimSourceMeter):
    """``fail``: set number -> "before" or "after" the level is applied."""

    def __init__(self, fail=None, clamp=math.inf, blind_from=math.inf):
        super().__init__(noise=0)
        self.fail, self.clamp, self.blind_from = fail or {}, clamp, blind_from
        self.n, self.output, self.trace = 0, 0.0, []

    def set_voltage(self, channel, volts):
        self.n += 1
        how = self.fail.get(self.n)
        if how != "before":
            self.output = volts
            self.trace.append(volts)
        if how:
            raise RuntimeError("VISA timeout")

    def measure_voltage(self, channel):
        if self.n >= self.blind_from:
            return math.nan
        return math.copysign(min(abs(self.output), self.clamp), self.output)


def largest(trace):
    return max(abs(b - a) for a, b in zip([0.0, *trace], trace))


def play(func, meter, **options):
    options.setdefault("limits", LIMITS)
    return testing.start(func, roles={"out": (meter, "a")}, **options).wait()


@experiment(name="Again", columns={"v": "V"})
def again(run, out: kinds.SourceMeter):
    out.set_voltage(10.0)
    try:
        out.set_voltage(10.5)
    except Exception:
        pass
    out.set_voltage(11.0)


@experiment(name="Up", columns={"v": "V"})
def up(run, out: kinds.SourceMeter):
    out.set_voltage(10.0)
    out.set_voltage(10.5)


@experiment(name="Kept", columns={"v": "V"})
def kept(run, out: kinds.SourceMeter):
    out.set_voltage(10.0)
    try:
        out.set_voltage(10.5)
    except Exception:
        pass


@pytest.mark.parametrize("how", ["before", "after"])
@pytest.mark.parametrize("func", [again, up], ids=["next_set", "make_safe"])
def test_after_a_failed_step_no_walk_jumps_in_compliance(func, how):
    meter = Meter(fail={21: how}, clamp=2.0)
    play(func, meter)
    assert largest(meter.trace) <= STEP + 1e-9
    assert meter.output == 0.0


def test_an_unreadable_level_after_a_failed_step_is_not_a_jump_to_zero():
    meter = Meter(fail={21: "before"}, blind_from=21)
    play(up, meter)
    assert largest(meter.trace) <= STEP + 1e-9
    assert meter.output == 0.0


def test_a_kept_level_is_unknown_after_a_failed_step():
    meter = Meter(fail={21: "after"}, clamp=2.0)
    result = play(kept, meter, at_end={"out": "keep"})
    assert result.kept["out"]["value"] is None


@experiment(name="Jumps", columns={"v": "V"})
def jumps(run, out: kinds.SourceMeter):
    out.jump(5.0)
    out.jump(0.0)


@pytest.mark.parametrize("how", ["before", "after"])
@pytest.mark.parametrize("blind", [False, True])
def test_after_a_failed_jump_the_output_is_never_raised(how, blind):
    meter = Meter(fail={2: how}, blind_from=2 if blind else math.inf)
    play(jumps, meter, limits={**LIMITS, "max_edge": 5.0})
    after = meter.trace[1:]  # everything sent once the output was at 5 V
    assert all(abs(v) <= 5.0 for v in after)
    assert meter.output == 0.0
    # a jump applied and not answered leaves 0 V: nothing puts it back up
    if how == "after":
        assert not any(after)


class Cryostat(testing.SimCryostat):
    def __init__(self):
        super().__init__(noise=0)
        self.n = 0

    def set_temperature(self, channel, kelvin):
        self.n += 1
        super().set_temperature(channel, kelvin)
        if self.n == 3:  # applied, then the reply fails
            raise RuntimeError("bus timeout")

    def read_temperature(self, channel):
        return 295.0


@experiment(name="Cool", columns={"t": "K"})
def cool(run, controller: kinds.TemperatureController):
    controller.set_temperature(295.0)
    try:
        controller.set_temperature(280.0)
    except Exception:
        pass
    controller.set_temperature(270.0)


def test_a_set_point_does_not_go_back_up_after_a_failed_set():
    cryostat = Cryostat()
    testing.start(
        cool, roles={"controller": (cryostat, "sample")}, limits={"max_rate": 600.0}
    ).wait()
    points = [k for _, k in cryostat.history]
    assert all(b <= a for a, b in zip(points, points[1:]))


# -- any failures, any order -------------------------------------------------------------


class Watched(Meter):
    """Checks each change of the physical output as it is made."""

    def __init__(self, seed):
        self.rng = random.Random(seed)
        super().__init__(clamp=self.rng.choice([math.inf, 2.0, 0.0]))
        self.target, self.jumping, self.doubt, self.broken = 0.0, False, False, []
        self.blind = False

    def set_voltage(self, channel, volts):
        how = self.rng.choice([None] * 8 + ["before", "after"])
        old, new = self.output, volts
        if how != "before":
            direct_zero = new == 0.0 and self.failed_before
            # after a failed jump the level is one of two far apart: never raised
            allowed = self.doubt and abs(new) <= abs(old) + STEP
            if not self.jumping and not direct_zero and not allowed:
                if abs(new - old) > STEP + 1e-9:
                    self.broken.append(("step", old, new))
                if abs(new - self.target) > abs(old - self.target) + STEP + 1e-9:
                    self.broken.append(("away", old, new, self.target))
            self.output = new
        if how:
            self.failed_before = True
            self.doubt = self.doubt or self.jumping
            raise RuntimeError("VISA timeout")
        self.doubt = False

    failed_before = False

    def measure_voltage(self, channel):
        if self.blind and self.rng.random() < 0.3:
            raise RuntimeError("no reply")
        return super().measure_voltage(channel)


@pytest.mark.parametrize("keep", [False, True])
def test_any_failures_keep_the_output_within_its_limits(keep):
    for seed in range(300):
        meter = Watched(seed)

        @experiment(name="Random", columns={"v": "V"})
        def script(run, out: kinds.SourceMeter):
            meter.blind = True
            for _ in range(6):
                meter.jumping = meter.rng.random() < 0.2
                meter.target = meter.rng.choice([-2.0, 0.0, 1.0, 1.5, 3.0])
                try:
                    (out.jump if meter.jumping else out.set_voltage)(meter.target)
                except Exception:
                    pass
            meter.jumping, meter.target = False, 0.0

        result = play(
            script,
            meter,
            limits={**LIMITS, "max_edge": 6.0},
            at_end={"out": "keep" if keep else "zero"},
        )
        assert not meter.broken, (seed, meter.broken[:3])
        if keep and result.kept:
            value = result.kept["out"]["value"]
            # never shown as anything it is not; a level not known shows nothing
            assert value is None or value == meter.output, (seed, value, meter.output)
        elif result.state == "done":
            assert meter.output == 0.0, (seed, meter.output)
