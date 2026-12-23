"""M8.1 R8: the instruments show the temperature controller kind like any other, with its
reading, its set point and its two limits, and walks a set point by hand at `max_rate`.
A real worker on the simulated cryostat and a fake clock; no real sleeping."""

import pytest

from nanoapp_core import instrument_files
from nanoapp_sdk.problem import Problem
from nanoapp_sdk.wire import RemoteError, RunBegin
from core_support.lend import refused, until
from core_support.live import finished, project

COLD = {"max_temperature": 400.0, "max_rate": 60.0}  # 60 K/min: 1 K every second


@pytest.fixture
def rig(make_rig):
    cryostat = instrument_files.Instrument(
        "cryo", "sim-cryostat", "CRYO::0", {}, {}, check_every=0.0
    )
    built = make_rig(
        instruments=[cryostat],
        roles=project(controller=("cryo:sample", COLD)),
        simulated=True,
    ).open()
    built.connected("cryo")
    return built


def test_the_role_shows_the_reading_the_set_point_and_the_two_limits(rig):
    controller = rig.role("controller")
    assert controller.kind == "TemperatureController"
    assert [(r.name, r.unit) for r in controller.readings] == [("temperature", "K")]
    assert (controller.setting.name, controller.setting.unit) == ("temperature", "K")
    assert [(x.name, x.unit, x.value) for x in controller.limits] == [
        ("max_temperature", "K", 400.0),
        ("max_rate", "K/min", 60.0),
    ]
    assert controller.keep_only  # its kind only ever ends by keep
    rig.wait_until(
        lambda v: rig.role("controller").readings[0].value is not None, what="a reading"
    )
    assert rig.role("controller").readings[0].value == pytest.approx(300.0, abs=0.1)


def test_a_set_point_is_walked_a_kelvin_a_second_and_followed(rig):
    rig.live.walks.set("controller", "303")
    finished(rig, "controller")
    # a one-second delay between the three steps (a third may count once the last is sent)
    assert rig.waits.steps >= 2 and rig.now == rig.waits.steps
    assert rig.role("controller").readings[0].value == pytest.approx(303.0, abs=0.1)


def test_a_set_point_above_max_temperature_is_refused_and_nothing_is_sent(rig):
    assert refused(rig.live.walks.set, "controller", "401") == Problem(
        "beyond-limit", {"value": 400.0}
    )
    assert rig.role("controller").walk is None


def test_a_max_rate_of_zero_is_refused_like_a_max_step_of_zero(rig):
    assert refused(rig.live.channels.set_limit, "controller", "max_rate", "0") == (
        Problem("invalid", {"reason": "zero-step"})
    )


def test_after_a_failed_set_point_the_walk_goes_on_from_the_last_one(rig, monkeypatch):
    """Not from the sample, whose temperature may be far from the set point."""
    walks = rig.live.walks
    call, sent = walks.call, []

    def failing(a, role, method, *args):
        if method == "set_temperature":
            sent.append(args[0])
            if len(sent) == 2:
                raise OSError("no reply")
        elif method == "_look" and sent:
            return args[0] if args else 250.0  # told the set point, or the sample
        return call(a, role, method, *args)

    monkeypatch.setattr(walks, "call", failing)
    walks.set("controller", "303")
    rig.wait_until(lambda v: not walks.walking("controller"), what="the failure")
    walks.set("controller", "303")
    finished(rig, "controller")
    assert sent[0] < sent[2] <= sent[0] + 1.0 and sent[-1] == 303.0


@pytest.mark.parametrize("after", ["limit", "busy", "pause", "failed_set_and_pause"])
def test_a_new_instruments_run_is_told_the_set_point(rig, monkeypatch, after):
    """Its walk would start from the sample's temperature."""
    live, walks = rig.live, rig.live.walks
    agent, call, asked, fail = walks.agents["cryo"], walks.call, [], []
    walks.set("controller", "303")
    finished(rig, "controller")

    def noting(a, role, method, *args):
        if method == "set_temperature" and fail:
            fail.clear()
            raise OSError("no reply")
        if method in ("_look", "set_temperature"):
            asked.append((method, *args))
        return call(a, role, method, *args)

    monkeypatch.setattr(walks, "call", noting)
    if after == "failed_set_and_pause":
        fail.append(True)
        walks.set("controller", "304")
        rig.wait_until(
            lambda v: not fail and not walks.walking("controller"), what="the failure"
        )
    instruments = live.connections.instruments
    ask, refusals = instruments.ask, []

    def refusing(name, message, *args, **kwargs):
        if after == "busy" and isinstance(message, RunBegin) and not refusals:
            refusals.append(name)
            raise RemoteError("Busy", "run 'x' has not ended; one run at a time")
        return ask(name, message, *args, **kwargs)

    monkeypatch.setattr(instruments, "ask", refusing)
    first = agent.run_id
    if after in ("limit", "busy"):
        live.channels.set_limit("controller", "max_temperature", "350")
    else:
        assert live.loans.pause_live().wait(10)
        live.loans.resume_live()

    def begun():
        rig.waits.tick()  # a refused run is begun again at the next reading
        return agent.run_id not in (None, first)

    until(begun, "a new run")
    asked.clear()
    walks.set("controller", "302")
    finished(rig, "controller")
    assert asked[:2] == [("_look", 303.0), ("set_temperature", 302.0)]
