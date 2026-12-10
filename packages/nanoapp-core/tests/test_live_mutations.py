"""Properties of the live bench that a mutation test found nothing guarding: each
test here fails when one line of `live` package that carries the property is broken.

The rig is the one of the other `test_live_*.py` files: a fake clock, the wait double
and a recording spy on the instruments' requests; no real sleeping."""

import importlib.util
import sys
import tomllib
from pathlib import Path

import pytest
from nanoapp_core import bench
from nanoapp_core.errors import BenchRefused
from nanoapp_core.live.views import NotSafe

HERE = Path(__file__).resolve().parent


def _load():
    if "live_support" not in sys.modules:
        spec = importlib.util.spec_from_file_location(
            "live_support", HERE / "live_support.py"
        )
        module = importlib.util.module_from_spec(spec)
        sys.modules["live_support"] = module
        spec.loader.exec_module(module)
    return sys.modules["live_support"]


support = _load()
make_rig = support.make_rig
token = support.token
instrument = support.instrument
project = support.project
FULL = support.FULL


def refused(call, *args):
    with pytest.raises(BenchRefused) as caught:
        call(*args)
    return caught.value.code, caught.value.detail


def volts(rig, name="m1", channel="a"):
    return [v for c, v in rig.voltages(name) if c == channel]


def limits(step=0.5, delay=0.0, top=10.0):
    return {"max_voltage": top, "max_step": step, "step_delay": delay}


def one_meter(make_rig, tmp_path, roles, **kwargs):
    rig = make_rig(instruments=[instrument(tmp_path, "m1")], roles=roles, **kwargs)
    return rig.open()


def connected(make_rig, tmp_path, roles, **kwargs):
    rig = one_meter(make_rig, tmp_path, roles, **kwargs)
    rig.connected("m1")
    return rig


def finished(rig, role="gate"):
    rig.wait_until(lambda v: rig.role(role).walk is None, what=f"the walk of {role}")


def spy(rig, monkeypatch, raises=None):
    """Every request the bench makes: (fake clock, method, arguments). `raises(method,
    arguments)` gives the text of an error to raise instead of making the request."""
    calls = []
    instruments = rig.live.instruments
    real = instruments.request

    def request(name, method, /, **kwargs):
        calls.append((rig.now, method, kwargs))
        text = raises(method, kwargs) if raises is not None else None
        if text:
            raise RuntimeError(text)
        return real(name, method, **kwargs)

    monkeypatch.setattr(instruments, "request", request)
    return calls


def sets(calls, role):
    """The voltages the bench's walks sent to this role, in order."""
    return [
        k["args"][0]
        for _, m, k in calls
        if m == "call" and k.get("method") == "set_voltage" and k["name"] == role
    ]


def set_times(calls):
    return [t for t, m, k in calls if m == "call" and k.get("method") == "set_voltage"]


# the limits on a hand set


def test_the_maximum_voltage_itself_is_allowed_and_a_little_beyond_it_is_not(
    make_rig, tmp_path
):
    rig = connected(make_rig, tmp_path, project(gate=("m1:a", limits(top=2.0))))
    assert refused(rig.live.set, "gate", "2.0001") == ("beyond-limit", 2.0)
    assert refused(rig.live.set, "gate", "-2.0001") == ("beyond-limit", 2.0)
    rig.live.set("gate", "2")
    finished(rig)
    rig.live.set("gate", "-2")
    finished(rig)
    assert volts(rig)[3:5] == [2.0, 1.5] and volts(rig)[-1] == -2.0
    assert max(abs(v) for v in volts(rig)) == 2.0


@pytest.mark.parametrize(("text", "allowed"), [("60", True), ("60.0001", False)])
def test_the_step_delay_bound_is_exactly_sixty_seconds(
    make_rig, tmp_path, text, allowed
):
    rig = connected(make_rig, tmp_path, project(gate=("m1:a", limits())))
    if allowed:
        rig.live.set_limit("gate", "step_delay", text)
        saved = bench.load_project(rig.bench_path).roles["gate"].limits
        assert saved["step_delay"] == 60.0
    else:
        assert refused(rig.live.set_limit, "gate", "step_delay", text) == (
            "invalid",
            ("too-large", 60.0),
        )


def test_set_is_refused_with_incomplete_limits_until_they_are_accepted(
    make_rig, tmp_path
):
    rig = connected(make_rig, tmp_path, project(gate=("m1:a", {"max_voltage": 5.0})))
    assert rig.role("gate").limits_state == "incomplete"
    assert refused(rig.live.set, "gate", "1") == ("no-limits", "gate")
    assert not rig.role("gate").can_set
    assert rig.role("gate").cannot_set_why == "no-limits"
    assert rig.voltages("m1") == []
    rig.live.warn("gate")
    rig.now = 10.0
    rig.live.accept("gate")
    rig.live.set("gate", "1")
    finished(rig)
    assert rig.voltages("m1") == [("a", 1.0)]  # accepted: one jump


# walks


def test_a_step_never_exceeds_max_step_when_it_does_not_divide_the_change(
    make_rig, tmp_path
):
    rig = connected(make_rig, tmp_path, project(gate=("m1:a", limits(step=0.3))))
    rig.live.set("gate", "1")
    finished(rig)
    sent = volts(rig)
    assert sent == [0.25, 0.5, 0.75, 1.0]
    assert all(abs(b - a) <= 0.3 + 1e-9 for a, b in zip([0.0, *sent], sent))


def test_a_walk_goes_on_from_the_last_voltage_it_set_and_does_not_measure_again(
    make_rig, tmp_path
):
    rig = connected(make_rig, tmp_path, project(gate=("m1:a", limits())))
    rig.live.set("gate", "1")
    finished(rig)
    # the only way to tell a walk asked the instrument: now the instrument cannot answer
    support.filemeter.set_flags(tmp_path / "m1", fail=["measure_voltage"])
    rig.live.set("gate", "2")
    finished(rig)
    support.filemeter.set_flags(tmp_path / "m1")
    assert volts(rig) == [0.5, 1.0, 1.5, 2.0], rig.view().problems


def test_the_final_safe_of_a_zero_waits_for_the_step_delay(
    make_rig, tmp_path, monkeypatch
):
    rig = connected(make_rig, tmp_path, project(gate=("m1:a", limits(delay=4.0))))
    rig.live.set("gate", "1")
    finished(rig)
    calls = spy(rig, monkeypatch)
    rig.live.zero()
    rig.wait_until(lambda v: v.zero.state == "idle", what="the zero")
    (safe_at,) = [t for t, m, _ in calls if m == "safe"]
    assert sets(calls, "gate") == [0.5, 0.0]
    # the safe may send a set of its own: not before the delay of the last step has passed
    assert safe_at - max(set_times(calls)) >= 4.0 - 1e-9


# what a user typed is never saved


def snapshot(root):
    return {
        str(p.relative_to(root)): p.read_bytes()
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


def accepts(node, folder):
    """Every key or string value under node that says "accept" (the folder's name may)."""
    if isinstance(node, dict):
        found = [k for k in node if "accept" in k.lower()]
        return found + [m for v in node.values() for m in accepts(v, folder)]
    if isinstance(node, list):
        return [m for v in node for m in accepts(v, folder)]
    if isinstance(node, str) and "accept" in node.replace(str(folder), "").lower():
        return [node]
    return []


def test_an_acceptance_is_never_written_to_disk(make_rig, tmp_path):
    rig = connected(make_rig, tmp_path, project(gate="m1:a", drain=("m1:b", FULL)))
    before = snapshot(tmp_path)
    rig.live.warn("gate")
    rig.now = 10.0
    rig.live.accept("gate")
    assert rig.role("gate").accepted
    assert snapshot(tmp_path) == before
    # then every other kind of save: the bench file and the instruments file
    rig.live.set_limit("drain", "max_voltage", "5")
    rig.live.add_instrument("m2", "file-source-meter", str(tmp_path / "m2"))
    rig.live.set_limit("gate", "max_voltage", "3")
    assert rig.role("gate").accepted  # still, in memory: three limits not all set
    for path in (rig.instruments_path, rig.bench_path):
        # parsed, not raw: a Windows path is written with doubled backslashes
        mentions = accepts(tomllib.loads(path.read_text(encoding="utf-8")), tmp_path)
        assert not mentions, f"{path.name}: {mentions}"
        assert [p.name for p in path.parent.iterdir()] == [path.name]
    rig.close()
    again = make_rig(write=False).open()
    assert not again.role("gate").accepted and not again.role("gate").can_set


# nothing is taken from a channel that walks


def test_disconnect_remove_and_a_new_address_are_refused_busy_during_a_walk(
    make_rig, tmp_path
):
    rig = connected(
        make_rig,
        tmp_path,
        project(gate=("m1:a", limits(delay=4.0)), drain=("m1:b", FULL)),
    )
    rig.live.set("gate", "0.5")
    finished(rig)
    rig.live.set("gate", "0")  # the output is back at zero; its delay is still due
    finished(rig)
    assert rig.role("gate").output == 0.0
    done = rig.waits.steps
    rig.waits.hold(done + 1)
    try:
        rig.live.set("gate", "1")  # waits out the delay before its first step
        rig.waits.wait_for_steps(done + 1)
        assert rig.role("gate").walk is not None and rig.role("gate").output == 0.0
        assert refused(rig.live.disconnect, "m1") == ("busy", "gate")
        assert refused(rig.live.remove_instrument, "m1") == ("busy", "gate")
        assert refused(rig.live.set_address, "m1", str(tmp_path / "elsewhere")) == (
            "busy",
            "gate",
        )
        assert rig.instrument_view("m1").state == "connected"
    finally:
        rig.waits.release()
    finished(rig)


# a zero


def test_a_zero_walks_every_bound_channel_of_one_instrument(
    make_rig, tmp_path, monkeypatch
):
    rig = connected(
        make_rig, tmp_path, project(gate=("m1:a", FULL), drain=("m1:b", FULL))
    )
    rig.live.set("gate", "1")
    rig.live.set("drain", "2")
    finished(rig)
    finished(rig, "drain")
    calls = spy(rig, monkeypatch)
    rig.live.zero()
    rig.wait_until(lambda v: v.zero.state == "idle", what="the zero")
    # the bench itself walks each channel, in steps; not only the driver's safe state
    assert sets(calls, "gate") == [0.5, 0.0]
    assert sets(calls, "drain") == [1.5, 1.0, 0.5, 0.0]
    assert rig.role("gate").output == 0.0 and rig.role("drain").output == 0.0


def failing_zero(make_rig, tmp_path, monkeypatch):
    """Gate and drain at 1 V; in the zero, the step of gate from 0.5 to 0 V raises."""
    rig = connected(
        make_rig, tmp_path, project(gate=("m1:a", FULL), drain=("m1:b", FULL))
    )
    rig.live.set("gate", "1")
    rig.live.set("drain", "1")
    finished(rig)
    finished(rig, "drain")

    def raises(method, arguments):
        if (
            method == "call"
            and arguments.get("method") == "set_voltage"
            and arguments["name"] == "gate"
            and arguments["args"][0] == 0.0
        ):
            return "step boom"

    spy(rig, monkeypatch, raises)
    rig.live.zero()
    rig.wait_until(lambda v: v.zero.state != "running", what="the zero to end")
    return rig


def test_a_walk_step_that_fails_in_a_zero_is_reported_not_safe(
    make_rig, tmp_path, monkeypatch
):
    rig = failing_zero(make_rig, tmp_path, monkeypatch)
    view = rig.view()
    assert view.zero.state == "failed" and not view.ready
    assert [(n.role, n.channel, n.reason) for n in view.zero.not_safe] == [
        ("gate", "m1:a", "step boom")
    ]
    assert ("not-safe", "gate") in [(r.code, r.detail) for r in view.waiting]
    # the close's zero reads the level back: the driver's own safe had put it at zero
    assert rig.close() == ()


def test_a_role_whose_zero_walk_failed_keeps_its_real_output_flagged(
    make_rig, tmp_path, monkeypatch
):
    rig = failing_zero(make_rig, tmp_path, monkeypatch)
    # the driver's safe state told no fault for gate, yet its walk stopped at 0.5 V:
    # it is not declared at zero, and the one whose walk went well is
    (entry,) = rig.view().zero.not_safe
    assert (entry.role, entry.value) == (
        "gate",
        None,
    )  # the failed step may have applied
    assert rig.role("gate").output is None
    assert rig.role("drain").output == 0.0


def test_a_safe_request_that_raises_marks_every_bound_role_not_safe(
    make_rig, tmp_path, monkeypatch
):
    rig = connected(
        make_rig, tmp_path, project(gate=("m1:a", FULL), drain=("m1:b", FULL))
    )
    rig.live.set("gate", "1")
    finished(rig)
    spy(rig, monkeypatch, lambda m, k: "safe boom" if m == "safe" else None)
    rig.live.zero()
    view = rig.wait_until(lambda v: v.zero.state != "running", what="the zero to end")
    assert view.zero.state == "failed" and not view.ready
    assert sorted((n.role, n.reason) for n in view.zero.not_safe) == [
        ("drain", "safe boom"),
        ("gate", "safe boom"),
    ]
    assert sorted(n.role for n in rig.close()) == ["drain", "gate"]


def test_a_zero_ended_early_reports_a_channel_left_up_as_lost(
    make_rig, tmp_path, monkeypatch
):
    rig = connected(make_rig, tmp_path, project(gate=("m1:a", FULL)))
    rig.live.set("gate", "1")
    finished(rig)
    # the agent may meet the lost instrument before the status notice has been taken:
    # the zero's own report must not depend on that notice
    monkeypatch.setattr(rig.live._connections, "note_lost", lambda name: None)
    (pid,) = rig.live.pids()
    support.kill(pid)
    rig.wait_until(
        lambda v: rig.instrument_view("m1").state == "not responding",
        what="the loss",
    )
    rig.live.zero()
    view = rig.wait_until(lambda v: v.zero.state != "running", what="the zero to end")
    assert view.zero.state == "failed"
    assert view.zero.not_safe == (NotSafe("gate", "m1:a", "lost", 1.0),)


def test_a_zero_where_no_run_could_be_begun_is_a_failure_not_a_success(
    make_rig, tmp_path, monkeypatch
):
    rig = connected(
        make_rig, tmp_path, project(gate=("m1:a", FULL), drain=("m1:b", FULL))
    )
    rig.live.disconnect("m1")
    rig.wait_until(lambda v: rig.instrument_view("m1").state == "not connected")
    spy(rig, monkeypatch, lambda m, k: "begin boom" if m == "run.begin" else None)
    rig.live.connect("m1")
    rig.connected("m1")
    rig.wait_until(lambda v: v.problems != (), what="the run refused")
    rig.live.zero()
    view = rig.wait_until(lambda v: v.zero.state != "running", what="the zero to end")
    reason = "no run could be begun on the instrument"
    assert view.zero.state == "failed" and not view.ready
    assert sorted((n.role, n.reason) for n in view.zero.not_safe) == [
        ("drain", reason),
        ("gate", reason),
    ]
    assert sorted(n.role for n in rig.close()) == ["drain", "gate"]
