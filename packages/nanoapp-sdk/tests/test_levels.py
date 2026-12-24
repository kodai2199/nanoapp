"""The table of how the level of an output is known and moved.

Each row puts a real ``Link`` in one state by real calls, does one thing to a fake instrument
and judges what the instrument saw. The checker looks only at the voltage at the terminals and
at the list of commands, never at what the link believes. Its rules:

P1  no command moves the terminals by more than ``max_step`` (but ``jump``'s own, and one
    zero sent blind by ``make_safe``); without ``max_step``, one command per try
P2  no command moves the terminals away from the target; making safe never grows them
P3  ``make_safe`` returns only at 0 V, a set only at its target; one lost command does not
    stop the way to zero
P4  with no level to start from, a set or a jump raises and sends nothing
P5  what is told afterwards is the instrument's register, or "not known"
P6  with no failure and no doubt, the commands and reads are those of the released version
P7  ``step_delay`` between two commands of a walk, and a walk always ends
"""

import itertools
import math
from types import SimpleNamespace

import pytest

from nanoapp_sdk import kinds, testing
from nanoapp_sdk.runtime.engine import Link, kept_state

STEP = 0.5
EPS = 1e-9
BASE = {"current_limit": 1e-6, "max_voltage": 20.0, "max_edge": 10.0}
LIMITS = {"stepped": {**BASE, "max_step": STEP, "step_delay": 1.0}, "free": BASE}


class Instrument:
    """A register, an on/off switch and a clamp. ``volts`` is what a device feels.

    ``fail(n)``: what happens to the n-th set: None, "lost" (raises, not applied) or
    "applied" (applied, then raises). ``read``: "true", "raises", "nan".
    """

    def __init__(self):
        self.register, self.on, self.clamp, self.read = 5.0, True, math.inf, "true"
        self.log, self.sets, self.fail = [], 0, None

    @property
    def volts(self):
        if not self.on:
            return 0.0
        return math.copysign(min(abs(self.register), self.clamp), self.register)

    def set_current_limit(self, channel, amps):
        self.log.append(("limit",))

    def measure_voltage(self, channel):
        self.log.append(("read",))
        if self.read == "raises":
            raise OSError("no reply")
        return math.nan if self.read == "nan" else self.volts

    def set_voltage(self, channel, volts):
        self.sets += 1
        how = self.fail(self.sets) if self.fail else None
        before, was_on = self.volts, self.on
        if how != "lost":
            self.register, self.on = volts, self.on or volts != 0
        self.log.append(("set", volts, before, self.volts, was_on, how is not None))
        if how:
            raise OSError("VISA timeout")


def linked(kind, driver, limits, log):
    binding = SimpleNamespace(
        argument="out",
        kind=kind,
        driver=driver,
        channel="a",
        limits=dict(limits),
        at_end="zero",
    )
    control = SimpleNamespace(
        sleep=lambda seconds: log.append(("sleep", seconds)), checkpoint=lambda: None
    )
    return Link(binding, control, SimpleNamespace(log=lambda text: None))


# -- the states a link can hold, each reached by real calls ------------------------------

# name: (the level asked for by the set that raised, its method, whether it was applied)
RAISED = {
    f"{name}_{how}": (target, method, how)
    for name, target, method in (
        ("up", 5.5, "set_voltage"),
        ("down", 4.5, "set_voltage"),
        ("jump0", 0.0, "jump"),
        ("jumpminus", -5.0, "jump"),
    )
    for how in ("applied", "lost")
}
STATES = ("never", "known", *RAISED)


def held(state):
    """The checker's own idea of the levels possible in ``state``; None: never set."""
    if state == "never":
        return None
    if state == "known":
        return (5.0, 5.0)
    return tuple(sorted((5.0, RAISED[state][0])))


def widen(levels, volts):
    """``levels`` after a set of ``volts`` that raised."""
    if levels is None:
        return (-math.inf, math.inf)
    return (min(levels[0], volts), max(levels[1], volts))


def prepare(kind, link, inst, state):
    if state == "never":
        return
    kind.call(link, "set_voltage", 5.0)
    if state in RAISED:
        target, method, how = RAISED[state]
        inst.fail, inst.sets = lambda n: how, 0
        with pytest.raises(OSError):
            kind.call(link, method, target)


# -- the rows ----------------------------------------------------------------------------

READS = ("true", "clamped", "short", "raises", "nan", "off")
TARGETS = {
    "set6": 6.0,
    "set3": 3.0,
    "set5": 5.0,
    "set-1": -1.0,
    "jump_in": 4.0,
    "jump_out": 16.0,
    "safe": 0.0,
    "keep": None,
}
FAILS = {
    "none": None,
    "first_applied": lambda n: "applied" if n == 1 else None,
    "first_lost": lambda n: "lost" if n == 1 else None,
    "middle_applied": lambda n: "applied" if n == 2 else None,
    "middle_lost": lambda n: "lost" if n == 2 else None,
    "all_lost": lambda n: "lost",
    "all_applied": lambda n: "applied",
}


def setting(inst, read):
    """What the instrument does when read, from now on."""
    if read in ("raises", "nan"):
        inst.read = read
    elif read == "clamped":
        inst.clamp = 2.0
    elif read == "short":
        inst.clamp = 0.0
    elif read == "off":  # switched off and on again
        inst.register, inst.on = 0.0, False


def perform(kind, link, op):
    """What the operation raised, if anything."""
    try:
        if op == "safe":
            kind.make_safe(link)
        elif op == "keep":
            kept_state(kind, link)
        else:
            method = "jump" if op.startswith("jump") else "set_voltage"
            kind.call(link, method, TARGETS[op])
    except Exception as error:
        return error
    return None


def told_by(kind, link, inst):
    """What a keep would be shown as, without its reading in the log."""
    log = list(inst.log)
    told = kept_state(kind, link)["value"]
    inst.log[:] = log
    return told


def play(state, read, op, fail, limits):
    """The instrument, what the operation raised and what is told afterwards."""
    kind = kinds.SourceMeter
    inst = Instrument()
    link = linked(kind, inst, LIMITS[limits], inst.log)
    prepare(kind, link, inst, state)
    setting(inst, read)
    inst.log.clear()
    inst.sets, inst.fail = 0, FAILS[fail]
    error = perform(kind, link, op)
    return inst, link, error, told_by(kind, link, inst)


def commands(log):
    return [entry for entry in log if entry[0] == "set"]


def trace(log):
    """The commands and reads, in short: L current limit, R read, a number is a set."""
    short = {"limit": "L", "read": "R"}
    return " ".join(short.get(e[0]) or f"{e[1]:g}" for e in log if e[0] != "sleep")


def judge(inst, error, told, *, before, raised, unreadable, op, limits):
    """The rules broken. ``before``, ``raised``: the levels possible before the operation,
    and whether the last set before it raised."""
    broken = []
    sets = commands(inst.log)
    step = STEP if limits == "stepped" else None
    target, jumping = TARGETS[op], op.startswith("jump")
    hull, blind = before, 0
    no_start = before is None or before[1] - before[0] > STEP + EPS
    for i, (_, volts, old, new, was_on, failed) in enumerate(sets):
        if step and not jumping and abs(new - old) > step + EPS:
            wide = hull is None or hull[1] - hull[0] > step + EPS
            stuck = i >= 2 and sets[i - 1][5] and sets[i - 2][5]
            blind += 1
            if not (op == "safe" and volts == 0 and unreadable and (wide or stuck)):
                broken.append(f"P1 {old:g} -> {new:g}")
            elif blind > 1:
                broken.append("P1 two blind zeros")
        if op == "safe":
            if abs(new) > abs(old) + EPS or (not was_on and new != 0):
                broken.append(f"P2 grew {old:g} -> {new:g}")
        elif abs(new - target) > abs(old - target) + EPS:
            broken.append(f"P2 away from {target:g}: {old:g} -> {new:g}")
        hull = widen(hull, volts) if failed else (volts, volts)
    if step is None:
        if op != "safe" and len(sets) > 1:
            broken.append("P1 several commands without max_step")
        if any(not sets[i - 1][5] for i in range(1, len(sets))):
            broken.append("P1 a second command after one that returned")

    any_failed = any(entry[5] for entry in sets)
    if op == "safe":
        if error is None and (inst.register != 0 or any_failed):
            broken.append(f"P3 returned at {inst.register:g}")
        if inst.register != 0:
            gave_up = len(sets) >= 2 and all(entry[5] for entry in sets[-2:])
            blind_zero_lost = unreadable and no_start and any_failed
            if not gave_up and not blind_zero_lost:
                broken.append(f"P3 gave up at {inst.register:g}: {error!r}")
            if unreadable and not any(entry[1] == 0 for entry in sets):
                broken.append("P3 left on, unreadable, with no zero tried")
    elif op != "keep":
        if error is None and inst.register != target:
            broken.append(f"P3 set returned at {inst.register:g}, not {target:g}")
        if error is not None and not any_failed:
            if not (unreadable or op == "jump_out"):
                broken.append(f"P3 refused without cause: {error!r}")
        doubt = before is not None and before[0] != before[1]
        no_level = unreadable and (
            before is None or (doubt and (jumping or (step and no_start)))
        )
        if (no_level or op == "jump_out") and (error is None or sets):
            broken.append(f"P4 {len(sets)} commands, error {error!r}")

    if sets or before is not None:
        if sets[-1][5] if sets else raised:
            if told is not None:
                broken.append(f"P5 told {told!r} after a set that raised")
        elif told != inst.register:
            broken.append(f"P5 told {told!r}, register {inst.register:g}")
    elif told != (None if unreadable else inst.volts):
        broken.append(f"P5 told {told!r} for a level never set")

    if step and not jumping:
        waited = None
        for entry in inst.log:
            if entry[0] == "set":
                if waited is False:
                    broken.append("P7 two commands without a step_delay")
                waited = False
            elif entry == ("sleep", 1.0) and waited is False:
                waited = True
    if len(sets) > 60:
        broken.append(f"P7 {len(sets)} commands")
    return broken


def rows(state, op):
    for read in READS:
        if read == "off" and state == "known":
            continue  # nobody switches an instrument off in the middle of a run
        for limits in LIMITS:
            sent = None
            for fail in FAILS:
                if fail != "none":
                    if sent is None:
                        dry = play(state, read, op, "none", limits)[0]
                        sent = len(commands(dry.log))
                    if sent < (2 if fail.startswith("middle") else 1):
                        continue
                yield read, fail, limits


@pytest.mark.parametrize("op", TARGETS)
@pytest.mark.parametrize("state", STATES)
def test_row(state, op):
    broken = []
    for read, fail, limits in rows(state, op):
        inst, _link, error, told = play(state, read, op, fail, limits)
        found = judge(
            inst,
            error,
            told,
            before=held(state),
            raised=state in RAISED,
            unreadable=read in ("raises", "nan"),
            op=op,
            limits=limits,
        )
        broken += [f"{read} {fail} {limits}: {line}" for line in found[:2]]
    assert not broken, f"{len(broken)} broken:\n" + "\n".join(broken[:30])


# -- P6: with no failure and no doubt, as the released version ----------------------------

# The released version's commands and reads, got by running it (a552269b). It had no
# ``jump``: those lines are written by hand from the design.
DOWN = "4.5 4 3.5 3"  # from 5 V
# a level set before is never read again, so the readings make no difference
KNOWN = {  # op: (stepped, free)
    "set6": ("5.5 6", "6"),
    "set3": (DOWN, "3"),
    "set5": ("5", "5"),
    "set-1": (f"{DOWN} 2.5 2 1.5 1 0.5 0 -0.5 -1", "-1"),
    "jump_in": ("4", "4"),
    "jump_out": ("", ""),
    "safe": (f"{DOWN} 2.5 2 1.5 1 0.5 0", "0"),
    "keep": ("", ""),
}
UP = "0.5 1 1.5 2 2.5 3"  # from 0 V
# never set, ``stepped``: what follows the current limit and the read of 5, 2 or 0 V
NEVER = {
    "set6": ("5.5 6", "2.5 3 3.5 4 4.5 5 5.5 6", f"{UP} 3.5 4 4.5 5 5.5 6"),
    "set3": (DOWN, "2.5 3", UP),
    "set5": ("5", "2.5 3 3.5 4 4.5 5", f"{UP} 3.5 4 4.5 5"),
    "set-1": (KNOWN["set-1"][0], "1.5 1 0.5 0 -0.5 -1", "-0.5 -1"),
    "jump_in": ("4", "4", "4"),
    "jump_out": ("", "", ""),
    "safe": (KNOWN["safe"][0], "1.5 1 0.5 0", "0"),
}


def released(state, read, op, limits):
    free = limits == "free"
    if state == "known":
        return KNOWN[op][free]
    if op == "keep":
        return "R"
    # no level: nothing but the blind zero of make_safe, which asks once more than released
    if read in ("raises", "nan"):
        return "L R R 0" if op == "safe" else "L R"
    if free:
        sent = "" if op == "jump_out" else f"{TARGETS[op]:g}"
    else:
        sent = NEVER[op][{"true": 0, "clamped": 1, "short": 2, "off": 2}[read]]
    return f"L R {sent}".rstrip()


@pytest.mark.parametrize("op", TARGETS)
@pytest.mark.parametrize("state", ["never", "known"])
def test_without_failure_or_doubt_it_does_as_released(state, op):
    for read, fail, limits in rows(state, op):
        if fail == "none":
            inst = play(state, read, op, fail, limits)[0]
            assert trace(inst.log) == released(state, read, op, limits), (read, limits)


# -- after a make_safe that failed, the instrument answers again --------------------------


@pytest.mark.parametrize("then", ["set3", "set-1", "safe"])
@pytest.mark.parametrize("fail", ["all_lost", "all_applied"])
@pytest.mark.parametrize("read", ["true", "raises"])
@pytest.mark.parametrize("state", STATES)
def test_after_a_failed_make_safe(state, read, fail, then):
    for limits in LIMITS:
        inst, link, _error, _told = play(state, read, "safe", fail, limits)
        before, raised = held(state), state in RAISED
        for _, volts, *_rest in commands(inst.log):  # all of them raised
            before, raised = widen(before, volts), True
        inst.log.clear()
        inst.sets, inst.fail, inst.read = 0, None, "true"
        error = perform(kinds.SourceMeter, link, then)
        found = judge(
            inst,
            error,
            told_by(kinds.SourceMeter, link, inst),
            before=before,
            raised=raised,
            unreadable=False,
            op=then,
            limits=limits,
        )
        assert not found, (limits, found[:4])


# -- kinds that are not a source meter ---------------------------------------------------


class Oven:
    """A set point the controller answers, far from the sample's temperature."""

    def __init__(self):
        self.point, self.log, self.fail, self.mute = 300.0, [], None, False

    def set_temperature(self, channel, kelvin):
        how, self.fail = self.fail, None
        old = self.point
        if how != "lost":
            self.point = kelvin
        self.log.append(("set", kelvin, old))
        if how:
            raise OSError("bus timeout")

    def read_setpoint(self, channel):
        self.log.append(("read",))
        if self.mute:
            raise OSError("no reply")
        return self.point

    def read_temperature(self, channel):
        raise AssertionError("no walk asks for the sample's temperature")


@pytest.mark.parametrize("mute", [False, True])
@pytest.mark.parametrize("limits", [{"max_rate": 600.0}, {}])
@pytest.mark.parametrize("target", [270.0, 300.0])
@pytest.mark.parametrize("how", ["applied", "lost"])
def test_a_set_point_in_doubt_is_asked_of_the_controller(how, target, limits, mute):
    oven = Oven()
    kind = kinds.TemperatureController
    link = linked(kind, oven, limits, oven.log)
    kind.call(link, "set_temperature", 290.0)
    oven.fail = how
    with pytest.raises(OSError):
        kind.call(link, "set_temperature", 280.0)
    oven.mute = mute
    oven.log.clear()
    kind.call(link, "set_temperature", target)
    assert ("read",) in oven.log
    assert oven.point == target
    for _, new, old in commands(oven.log):
        assert abs(new - target) <= abs(old - target)
        assert not limits or abs(new - old) <= 10.0 + EPS
    assert limits or len(commands(oven.log)) == 1


class Pokes(kinds.SourceMeter):
    """A kind that sends the setter itself."""

    extra = (*kinds.SourceMeter.extra, "poke")

    @classmethod
    def call(cls, link, method, *args):
        if method == "poke":
            return link.send("set_voltage", 0.1)
        return super().call(link, method, *args)


@pytest.mark.parametrize("how", ["applied", "lost", None])
def test_a_kind_that_sends_the_setter_itself(how):
    inst = Instrument()
    link = linked(Pokes, inst, LIMITS["stepped"], inst.log)
    inst.fail = lambda n: how
    if how:
        with pytest.raises(OSError):
            Pokes.call(link, "poke")
        assert kept_state(Pokes, link)["value"] is None
        inst.read, inst.fail = "raises", None
        with pytest.raises(OSError, match="no reply"):  # no level it can be near
            Pokes.call(link, "set_voltage", 0.1)
    else:
        Pokes.call(link, "poke")
        assert kept_state(Pokes, link)["value"] == 0.1


@pytest.mark.parametrize("how", ["applied", "lost"])
def test_make_safe_gives_up_after_two_tries_in_which_nothing_returned(how):
    """Not one try for each step the instrument takes without answering."""
    inst = Instrument()
    link = linked(kinds.SourceMeter, inst, LIMITS["stepped"], inst.log)
    inst.fail = lambda n: how
    with pytest.raises(OSError):
        kinds.SourceMeter.make_safe(link)
    assert len(commands(inst.log)) == 2


@pytest.mark.parametrize("method", ["set_voltage", "jump"])
def test_the_level_read_is_held_when_the_first_command_raises(method):
    inst = Instrument()
    link = linked(kinds.SourceMeter, inst, LIMITS["stepped"], inst.log)
    inst.fail = lambda n: "lost" if n == 1 else None
    with pytest.raises(OSError):
        kinds.SourceMeter.call(link, method, 5.3)
    inst.read = "raises"
    kinds.SourceMeter.call(link, "set_voltage", 5.3)  # one of the two, a step apart
    assert inst.register == 5.3
    assert all(abs(e[3] - e[2]) <= STEP for e in commands(inst.log))


def test_a_reading_over_the_bound_in_doubt_is_not_replaced_by_a_guess():
    inst = Instrument()
    link = linked(
        kinds.SourceMeter, inst, {**LIMITS["stepped"], "max_voltage": 8.0}, inst.log
    )
    kinds.SourceMeter.call(link, "set_voltage", 5.0)
    inst.fail, inst.sets = lambda n: "lost", 0
    with pytest.raises(OSError):
        kinds.SourceMeter.call(link, "set_voltage", 5.5)
    inst.log.clear()
    inst.register, inst.fail = 9.0, None  # turned up at the panel
    with pytest.raises(kinds.LimitError, match="beyond the limit"):
        kinds.SourceMeter.call(link, "set_voltage", 5.0)
    assert not commands(inst.log)


def test_a_reading_that_never_falls_ends_make_safe():
    inst = Instrument()
    inst.measure_voltage = lambda channel: 2.0

    def set_voltage(channel, volts):
        inst.log.append(("set", volts))
        if volts <= 1.0:
            raise OSError("refused")

    inst.set_voltage = set_voltage
    link = linked(kinds.SourceMeter, inst, LIMITS["stepped"], inst.log)
    with pytest.raises(OSError):
        kinds.SourceMeter.make_safe(link)
    assert 2 <= len(commands(inst.log)) <= 8
    assert all(entry[1] >= 1.0 for entry in commands(inst.log))


class SineOutput(kinds.Kind):
    """As the lock-ins declare it: keeps only, and cannot be 0 V."""

    methods = ("set_voltage", "measure_voltage")
    setting = ("amplitude", "V", "set_voltage")
    level = "measure_voltage"
    zero = 0.004
    at_end = ("keep",)


def test_a_sine_output_in_doubt_is_read():
    inst = Instrument()
    inst.register = 1.0
    link = linked(SineOutput, inst, {}, inst.log)
    SineOutput.call(link, "set_voltage", 1.0)
    inst.fail, inst.sets = lambda n: "lost" if n == 1 else None, 0
    with pytest.raises(OSError):
        SineOutput.call(link, "set_voltage", 2.0)
    inst.log.clear()
    SineOutput.call(link, "set_voltage", SineOutput.zero)
    assert [entry[0] for entry in inst.log] == ["read", "set"]
    assert inst.register == 0.004


class Ammeter(Instrument):
    def _meter_walker(self, channel, walk):
        self.walk = walk

    def end_meter(self, channel):
        self.walk(self.register, 0.0, lambda volts: self.set_voltage(channel, volts))


@pytest.mark.parametrize("fail", ["none", "first_applied", "first_lost", "middle_lost"])
def test_an_ammeter_walks_with_the_walk_it_is_given(fail):
    inst = Ammeter()
    inst.register = 2.0
    link = linked(testing.DCMeter, inst, LIMITS["stepped"], inst.log)
    inst.fail = FAILS[fail]
    error = None
    try:
        testing.DCMeter.make_safe(link)
    except OSError as exc:
        error = exc
    assert (error is None) == (fail == "none")
    assert error is not None or inst.register == 0.0
    assert all(abs(e[3] - e[2]) <= STEP for e in commands(inst.log))
    # a failed walk is finished by the walk to zero, and still reported
    assert kept_state(testing.DCMeter, link)["value"] == inst.register == 0.0


def test_a_reading_over_the_bound_refuses_a_set_and_is_walked_down():
    inst = Instrument()
    limits = {**LIMITS["stepped"], "max_voltage": 4.0}
    link = linked(kinds.SourceMeter, inst, limits, inst.log)
    with pytest.raises(kinds.LimitError, match="beyond the limit"):
        kinds.SourceMeter.call(link, "set_voltage", 3.0)
    assert not commands(inst.log)
    kinds.SourceMeter.make_safe(link)
    assert inst.register == 0.0
    assert all(abs(e[3] - e[2]) <= STEP for e in commands(inst.log))


def test_ctrl_c_in_make_safe_sends_one_zero_and_goes_on_up():
    inst = Instrument()
    link = linked(kinds.SourceMeter, inst, LIMITS["stepped"], inst.log)
    sent = []

    def set_voltage(channel, volts):
        sent.append(volts)
        if len(sent) == 1:
            raise KeyboardInterrupt

    inst.set_voltage = set_voltage
    with pytest.raises(KeyboardInterrupt):
        kinds.SourceMeter.make_safe(link)
    assert sent == [4.5, 0.0]


@pytest.mark.parametrize("readable", [True, False])
@pytest.mark.parametrize("held", [None, 5.0, (-5.0, 5.0)], ids=["never", "set", "wide"])
def test_a_refused_current_limit_and_make_safe(held, readable):
    """It walks to zero without it. Zero is sent directly only when there is no level to
    walk from and the instrument cannot be read either."""
    inst = Instrument()
    inst.register = 5.0
    link = linked(kinds.SourceMeter, inst, LIMITS["stepped"], inst.log)
    if held is not None:
        link.state["voltage"] = held  # what the worker leaves before a look
    inst.read = "true" if readable else "raises"

    def refuse(channel, amps):
        raise RuntimeError("no reply")

    inst.set_current_limit = refuse
    with pytest.raises(RuntimeError):
        kinds.SourceMeter.make_safe(link)
    walks = readable or held == 5.0
    down = [4.5, 4.0, 3.5, 3.0, 2.5, 2.0, 1.5, 1.0, 0.5, 0.0]
    assert [entry[1] for entry in commands(inst.log)] == (down if walks else [0.0])


def test_one_lost_reading_of_a_channel_never_set_is_not_a_jump_to_zero():
    inst = Instrument()
    inst.register = 5.0
    link = linked(kinds.SourceMeter, inst, LIMITS["stepped"], inst.log)
    read, lost = inst.measure_voltage, []

    def lose_one(channel):
        if not lost:
            lost.append(True)
            raise OSError("no reply")
        return read(channel)

    inst.measure_voltage = lose_one
    kinds.SourceMeter.make_safe(link)
    assert inst.register == 0.0
    assert all(abs(e[3] - e[2]) <= STEP for e in commands(inst.log))


def test_a_current_limit_refused_once_does_not_end_make_safe_in_doubt():
    inst = Instrument()
    link = linked(kinds.SourceMeter, inst, LIMITS["stepped"], inst.log)
    link.state["voltage"] = (-5.0, 5.0)
    inst.register, refused = 5.0, []

    def refuse_once(channel, amps):
        if not refused:
            refused.append(True)
            raise RuntimeError("no reply")

    inst.set_current_limit = refuse_once
    with pytest.raises(RuntimeError):
        kinds.SourceMeter.make_safe(link)
    assert inst.register == 0.0


def test_a_noisy_reading_does_not_keep_make_safe_going():
    """It reads 2.00 and 2.01 V in turn and refuses every second set: nearer than the last
    time is no progress."""
    inst = Instrument()
    link = linked(kinds.SourceMeter, inst, LIMITS["stepped"], inst.log)
    readings, sent = itertools.cycle([2.0, 2.01]), []

    def refuse_every_second(channel, volts):
        sent.append(volts)
        if len(sent) > 60:
            raise KeyboardInterrupt
        if len(sent) % 2 == 0:
            raise OSError("refused")

    inst.measure_voltage = lambda channel: next(readings)
    inst.set_voltage = refuse_every_second
    with pytest.raises(OSError, match="refused"):
        kinds.SourceMeter.make_safe(link)
    assert len(sent) < 20


def test_one_lost_reading_after_two_lost_sets_is_not_a_jump_to_zero():
    inst = Instrument()
    link = linked(kinds.SourceMeter, inst, LIMITS["stepped"], inst.log)
    inst.register = link.state["voltage"] = 5.0
    inst.fail = lambda n: "lost" if n <= 2 else None
    read, asked = inst.measure_voltage, []

    def lose_the_second(channel):
        asked.append(channel)
        if len(asked) == 2:
            raise OSError("no reply")
        return read(channel)

    inst.measure_voltage = lose_the_second
    with pytest.raises(OSError):
        kinds.SourceMeter.make_safe(link)
    assert len(asked) == 3
    assert all(abs(e[3] - e[2]) <= STEP for e in commands(inst.log))


def test_a_first_command_that_is_lost_does_not_narrow_the_doubt():
    inst = Instrument()
    link = linked(kinds.SourceMeter, inst, LIMITS["stepped"], inst.log)
    inst.register = 1.0
    link.state["voltage"] = (1.0, 1.0 + STEP)
    inst.read, inst.fail = "raises", lambda n: "lost"
    with pytest.raises(OSError):  # the first command is the high end, the nearest to 5
        kinds.SourceMeter.call(link, "set_voltage", 5.0)
    inst.log.clear()
    inst.fail = None
    kinds.SourceMeter.call(link, "set_voltage", 0.0)
    assert all(new <= old for _, _, old, new, *_ in commands(inst.log))


@pytest.mark.parametrize("method, left", [("jump", 5.0), ("set_voltage", 5.5)])
def test_a_set_the_driver_refuses_leaves_the_channel_as_it_was(method, left):
    """The jump, or the second step of a walk, refused before anything is sent."""
    inst = Instrument()
    kind = kinds.SourceMeter
    link = linked(kind, inst, LIMITS["stepped"], inst.log)
    kind.call(link, "set_voltage", 5.0)
    send = inst.set_voltage

    def refusing(channel, volts):
        if volts != 5.5:
            raise kinds.LimitError("refused")
        send(channel, volts)

    inst.set_voltage = refusing
    with pytest.raises(kinds.LimitError):
        kind.call(link, method, 6.0)
    assert inst.register == left
    assert kept_state(kind, link) == {"value": left, "unit": "V"}
