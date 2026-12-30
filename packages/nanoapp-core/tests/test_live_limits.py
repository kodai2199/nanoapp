"""The live instruments limits: the step-delay bound, a maximum, what an acceptance does and
what cannot change while a role walks."""

from __future__ import annotations

import subprocess
import sys
import json
import threading
import time
from dataclasses import replace

import pytest
from core_support.live import saved_limits, files, instrument, project
from core_support.lend import refused
from core_support.live import instruments_on_m1, finished, volts, step_limits
import tomllib
from core_support.live import FULL, WAIT
from nanoapp_core import instrument_files, store
from nanoapp_core.errors import Refused
from nanoapp_core.instruments import Instruments
from nanoapp_core.live.walk import Walks
from nanoapp_core.store import lock_file, unlock
from nanoapp_sdk.kinds import pace
from nanoapp_sdk.problem import Problem


def slow(delay=4.0):
    return {"max_voltage": 10.0, "max_step": 0.5, "step_delay": delay}


def instruments_with_delay(make_rig, tmp_path, delay=4.0, **kwargs):
    rig = make_rig(
        instruments=[instrument(tmp_path, "m1")],
        roles=project(gate=("m1:a", slow(delay)), drain=("m1:b", slow(delay))),
        **kwargs,
    ).open()
    rig.connected("m1")
    return rig


def move_clock(rig, seconds):
    with rig.clock_lock:
        rig.now += seconds


@pytest.mark.parametrize("text", ["60", "60.0", "0", "59,9"])
def test_a_delay_up_to_the_bound_is_accepted(make_rig, tmp_path, text):
    rig = instruments_with_delay(make_rig, tmp_path)
    rig.live.channels.set_limit("gate", "step_delay", text)
    saved = saved_limits(rig, "gate")["step_delay"]
    assert saved == float(text.replace(",", "."))


@pytest.mark.parametrize("text", ["60.0001", "60.5", "61", "1e3", "100000"])
def test_a_delay_over_the_bound_is_refused_with_the_bound_and_nothing_is_saved(
    make_rig, tmp_path, text
):
    rig = instruments_with_delay(make_rig, tmp_path)
    before = files(rig)
    assert refused(rig.live.channels.set_limit, "gate", "step_delay", text) == Problem(
        "invalid", {"reason": "too-large", "max": 60.0}
    )
    assert files(rig) == before


def too_slow(tmp_path, make_rig, **kwargs):
    """A project file that already holds a step delay of 100 s on `gate`."""
    return make_rig(
        instruments=[instrument(tmp_path, "m1")],
        roles=project(gate=("m1:a", slow(100.0)), drain=("m1:b", slow(1.0))),
        **kwargs,
    )


def test_a_file_with_a_larger_delay_loads_and_shows_the_limit_with_an_error(
    make_rig, tmp_path
):
    rig = too_slow(tmp_path, make_rig).open()
    gate = rig.role("gate")
    shown = {limit.name: limit for limit in gate.limits}
    assert shown["step_delay"].value == 100.0
    assert shown["step_delay"].error == "too-large"
    assert shown["max_voltage"].error is None and shown["max_step"].error is None
    assert rig.role("drain").limits_state == "set"
    assert all(limit.error is None for limit in rig.role("drain").limits)


def test_a_larger_delay_cannot_be_accepted_away_and_the_role_cannot_be_set(
    make_rig, tmp_path
):
    rig = too_slow(tmp_path, make_rig).open()
    rig.connected("m1")
    assert refused(rig.live.channels.warn, "gate").code == "invalid"
    assert refused(rig.live.channels.accept, "gate").code in ("not-warned", "invalid")
    assert refused(rig.live.walks.set, "gate", "1") == Problem(
        "no-limits", {"role": "m1:a"}
    )
    assert rig.role("gate").can_set is False
    assert rig.voltages("m1") == []


def test_a_larger_delay_is_never_sent_to_a_driver(make_rig, tmp_path):
    rig = too_slow(tmp_path, make_rig).open()
    rig.connected("m1")
    rig.wait_until(
        lambda v: rig.role("drain").readings[0].value is not None,
        what="the drain channel is followed",
    )
    bindings = rig.live.channels.bindings("m1")  # what the driver is told
    assert set(bindings) == {"m1:a", "m1:b"}  # or Zero could not reach it
    assert bindings["m1:a"]["limits"]["step_delay"] == 60.0  # the longest it takes


def test_correcting_the_delay_frees_the_role(make_rig, tmp_path):
    rig = too_slow(tmp_path, make_rig).open()
    rig.connected("m1")
    rig.live.channels.set_limit("gate", "step_delay", "2")
    gate = rig.role("gate")
    assert gate.limits_state == "set"
    assert all(limit.error is None for limit in gate.limits)
    rig.wait_until(lambda v: rig.role("gate").can_set, what="gate can be set")


def test_a_walk_says_how_long_it_will_still_take(make_rig, tmp_path):
    rig = instruments_with_delay(make_rig, tmp_path)
    assert rig.role("gate").walk is None
    rig.waits.hold(1)
    rig.live.walks.set("gate", "2")  # four steps of 0.5 V, 4 s apart
    rig.waits.wait_for_steps(1)
    walk = rig.role("gate").walk
    assert walk.state == "walking" and walk.target == 2.0
    assert walk.remaining_seconds == 12.0  # 4 s to the next step, then two more delays
    assert rig.role("drain").walk is None
    move_clock(rig, 3.0)
    assert rig.role("gate").walk.remaining_seconds == 9.0
    rig.waits.release()
    rig.wait_until(lambda v: rig.role("gate").walk is None, what="the walk ends")


def test_a_walk_with_a_zero_delay_has_nothing_left_to_wait_for(make_rig, tmp_path):
    rig = instruments_with_delay(make_rig, tmp_path, delay=0.0)
    rig.live.walks.set("gate", "2")
    rig.wait_until(lambda v: rig.role("gate").walk is None, what="the walk ends")


def test_a_zero_says_how_long_it_will_still_take(make_rig, tmp_path):
    rig = instruments_with_delay(make_rig, tmp_path)
    assert rig.view().zero.remaining_seconds is None
    rig.live.walks.set("gate", "2")
    rig.wait_until(
        lambda v: rig.role("gate").walk is None and rig.role("gate").output == 2.0,
        what="the walk ends",
    )
    assert rig.view().zero.remaining_seconds is None
    rig.waits.hold(rig.waits.steps + 1)
    rig.live.zeroing.zero()
    rig.waits.wait_for_steps(rig.waits.steps + 1)
    view = rig.view()
    assert view.zero.state == "running"
    # the delay since the walk's last step is not over: the first step of the zero waits
    # 4 s, and four steps (2.0 down to 0.0) follow, the zero waiting out the last delay
    assert view.zero.remaining_seconds == 20.0
    walk = rig.role("gate").walk
    assert walk.state == "stopping" and walk.remaining_seconds == 16.0
    move_clock(rig, 4.0)
    assert rig.view().zero.remaining_seconds == 16.0
    rig.waits.release()
    rig.wait_until(lambda v: v.zero.state == "idle", what="the zero ends")
    assert rig.view().zero.remaining_seconds is None
    assert rig.role("gate").output == 0.0


def test_a_zero_over_several_channels_says_the_longest(make_rig, tmp_path):
    rig = instruments_with_delay(make_rig, tmp_path, delay=1.0)
    rig.live.walks.set("gate", "1")  # two steps
    rig.live.walks.set("drain", "2")  # four steps
    rig.wait_until(
        lambda v: rig.role("gate").output == 1.0 and rig.role("drain").output == 2.0,
        what="both walks end",
    )
    rig.waits.hold(rig.waits.steps + 1)
    rig.live.zeroing.zero()
    rig.waits.wait_for_steps(rig.waits.steps + 1)
    left = rig.view().zero.remaining_seconds
    assert left is not None and 1.0 < left <= 5.0
    rig.waits.release()
    rig.wait_until(lambda v: v.zero.state == "idle", what="the zero ends")


def test_the_maximum_voltage_itself_is_allowed_and_a_little_beyond_it_is_not(
    make_rig, tmp_path
):
    rig = instruments_on_m1(
        make_rig, tmp_path, project(gate=("m1:a", step_limits(top=2.0)))
    )
    assert refused(rig.live.walks.set, "gate", "2.0001") == Problem(
        "beyond-limit", {"value": 2.0}
    )
    assert refused(rig.live.walks.set, "gate", "-2.0001") == Problem(
        "beyond-limit", {"value": 2.0}
    )
    rig.live.walks.set("gate", "2")
    finished(rig)
    rig.live.walks.set("gate", "-2")
    finished(rig)
    assert volts(rig)[3:5] == [2.0, 1.5] and volts(rig)[-1] == -2.0
    assert max(abs(v) for v in volts(rig)) == 2.0


def test_set_is_refused_with_incomplete_limits_until_they_are_accepted(
    make_rig, tmp_path
):
    rig = instruments_on_m1(
        make_rig, tmp_path, project(gate=("m1:a", {"max_voltage": 5.0}))
    )
    assert rig.role("gate").limits_state == "incomplete"
    assert refused(rig.live.walks.set, "gate", "1") == Problem(
        "no-limits", {"role": "m1:a"}
    )
    assert not rig.role("gate").can_set
    assert rig.role("gate").cannot_set_why == "no-limits"
    assert rig.voltages("m1") == []
    rig.live.channels.warn("gate")
    rig.now = 10.0
    rig.live.channels.accept("gate")
    rig.live.walks.set("gate", "1")
    finished(rig)
    assert rig.voltages("m1") == [("a", 1.0)]  # accepted: one jump


def snapshot(root):
    """What the app wrote (the pretend meter in `m1` writes what it is told, when it is told)."""
    return {
        str(p.relative_to(root)): p.read_bytes()
        for p in sorted(root.rglob("*"))
        if p.is_file() and p.parent != root / "m1"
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
    rig = instruments_on_m1(
        make_rig, tmp_path, project(gate="m1:a", drain=("m1:b", FULL))
    )
    before = snapshot(tmp_path)
    rig.live.channels.warn("gate")
    rig.now = 10.0
    rig.live.channels.accept("gate")
    assert rig.role("gate").accepted
    assert snapshot(tmp_path) == before
    # then every other kind of save: the instruments file
    rig.live.channels.set_limit("drain", "max_voltage", "5")
    rig.live.connections.add_instrument("m2", "file-source-meter", str(tmp_path / "m2"))
    rig.live.channels.set_limit("gate", "max_voltage", "3")
    assert rig.role("gate").accepted  # still, in memory: three limits not all set
    for path in (rig.instruments_path,):
        # parsed, not raw: a Windows path is written with doubled backslashes
        mentions = accepts(tomllib.loads(path.read_text(encoding="utf-8")), tmp_path)
        assert not mentions, f"{path.name}: {mentions}"
        left = {p.name for p in path.parent.iterdir()} - {path.name + ".lock"}
        assert left == {path.name}
    rig.close()
    again = make_rig(write=False).open()
    assert not again.role("gate").accepted and not again.role("gate").can_set


# another app on the same instruments file: every change is made on the file as it is now


def from_another_app(rig, **limits):
    """Save `limits` on m1, and a second instrument, as another app would."""
    path = rig.instruments_path
    items = instrument_files.load_instruments(path)
    held = {**items["m1"].channel_limits, "a": limits}
    items["m1"] = replace(items["m1"], limits={}, channel_limits=held)
    items["theirs"] = replace(items["m1"], name="theirs", address="elsewhere")
    instrument_files.save_instruments(path, items)


def test_a_label_saved_here_does_not_undo_what_another_app_saved(make_rig, tmp_path):
    rig = instruments_on_m1(make_rig, tmp_path)
    from_another_app(rig, max_voltage=2.0)
    rig.live.connections.set_wired_to("m1", "b", "drain pad")
    items = instrument_files.load_instruments(rig.instruments_path)
    assert items["m1"].limits_for("a") == {"max_voltage": 2.0}
    assert items["m1"].wired_to == {"b": "drain pad"} and "theirs" in items
    # what both changed is the last person's, and only that
    rig.live.connections.set_limit("m1", "a", "max_voltage", 5.0)
    items = instrument_files.load_instruments(rig.instruments_path)
    assert items["m1"].limits_for("a") == {"max_voltage": 5.0}
    assert items["m1"].wired_to == {"b": "drain pad"} and "theirs" in items
    taken = refused(
        rig.live.connections.add_instrument, "theirs", "file-source-meter", "new"
    )
    assert taken.code == "exists"


def test_a_run_and_a_set_use_the_limits_in_the_file_now(make_rig, tmp_path):
    rig = instruments_on_m1(make_rig, tmp_path)
    from_another_app(rig, max_voltage=2.0, max_step=0.5, step_delay=0.0)
    assert refused(rig.live.walks.set, "gate", "3") == Problem(
        "beyond-limit", {"value": 2.0}
    )
    loan = rig.live.loans.lend(["gate"])
    assert loan.instrument_set.instruments["m1"].limits_for("a")["max_voltage"] == 2.0
    loan.give_back()


def test_a_file_that_cannot_be_read_is_not_written_over(make_rig, tmp_path):
    rig = instruments_on_m1(make_rig, tmp_path)
    rig.instruments_path.write_text("half of an edit [", encoding="utf-8")
    before = files(rig)
    found = refused(rig.live.connections.set_wired_to, "m1", "b", "drain pad")
    assert found.code == "unreadable-instruments" and files(rig) == before


@pytest.mark.parametrize("theirs", ["removed", "renamed"])
def test_an_instrument_another_app_took_away_is_neither_brought_back_nor_used(
    make_rig, tmp_path, theirs
):
    rig = instruments_on_m1(make_rig, tmp_path)
    path = rig.instruments_path
    item = instrument_files.load_instruments(path)["m1"]
    now = {} if theirs == "removed" else {"other": replace(item, name="other")}
    instrument_files.save_instruments(path, now)
    before = files(rig)
    for call, args in (
        (rig.live.connections.set_wired_to, ("m1", "b", "drain pad")),
        (rig.live.walks.set, ("gate", "1")),
        (rig.live.loans.lend, (["gate"],)),
    ):
        assert refused(call, *args).code == "not-found"
    assert files(rig) == before


def moved_elsewhere(rig, key):
    """Another app gives m1 another address or driver, and the limits of that device."""
    path = rig.instruments_path
    items = instrument_files.load_instruments(path)
    now = items["m1"].address + "-other" if key == "address" else "file-meter"
    top = {"max_voltage": 100.0, "max_step": 100.0, "step_delay": 0.0}
    items["m1"] = replace(items["m1"], **{key: now}, channel_limits={"a": top})
    instrument_files.save_instruments(path, items)
    return now


@pytest.mark.parametrize("key", ["address", "driver"])
def test_limits_written_for_another_device_never_drive_the_connected_one(
    make_rig, tmp_path, key
):
    rig = instruments_on_m1(make_rig, tmp_path)
    rig.live.walks.set("gate", "1")
    finished(rig, "gate")
    now = moved_elsewhere(rig, key)
    before, sent = files(rig), volts(rig)
    connections = rig.live.connections
    for call, args in (
        (rig.live.walks.set, ("gate", "50")),
        (rig.live.loans.lend, (["gate"],)),
        (rig.live.channels.set_limit, ("gate", "max_voltage", "100")),
        (connections.set_limit, ("m1", "a", "max_voltage", 100.0)),
        (connections.set_wired_to, ("m1", "b", "drain pad")),
        (connections.set_switch, ("m1", "a", "spare", True)),
        (connections.rename_instrument, ("m1", "smu")),
        (connections.set_address, ("m1", "elsewhere")),
        (connections.remove_instrument, ("m1",)),
    ):
        assert refused(call, *args) == Problem("changed-elsewhere", {"name": "m1"})
    assert files(rig) == before and volts(rig) == sent
    assert rig.live.channels.limits_of("m1:a")["max_voltage"] == 10.0
    if key == "address":  # the other app's device is taken, though not shown here
        taken = refused(connections.add_instrument, "m2", "file-source-meter", now)
        assert taken.code == "address-in-use"
    # what takes an output down goes on with what this app holds
    rig.live.walks.stop("gate")
    finished(rig, "gate")
    assert volts(rig)[len(sent) :] and volts(rig)[-1] == 0.0
    rig.live.zeroing.zero()
    assert rig.live.zeroing.idle.wait(WAIT)


@pytest.mark.parametrize(
    "call, args, name",
    [
        ("set_limit", ("m1", "a", "max_step", 1.0), "m1"),
        ("add_instrument", ("new", "file-source-meter", "new"), "m1"),
        ("rename_instrument", ("m1", "smu"), "smu"),
        ("set_address", ("m1", "third"), "m1"),
        ("set_switch", ("m1", "a", "spare", True), "m1"),
    ],
)
def test_a_first_change_here_keeps_what_another_app_saved(
    make_rig, tmp_path, call, args, name
):
    rig = instruments_on_m1(make_rig, tmp_path)
    from_another_app(rig, max_voltage=2.0)
    getattr(rig.live.connections, call)(*args)
    items = instrument_files.load_instruments(rig.instruments_path)
    assert items[name].limits_for("a")["max_voltage"] == 2.0 and "theirs" in items


def test_a_name_another_app_has_just_added_is_taken(make_rig, tmp_path):
    rig = instruments_on_m1(make_rig, tmp_path)
    from_another_app(rig, max_voltage=2.0)
    before = files(rig)
    add = rig.live.connections.add_instrument
    assert refused(add, "theirs", "file-source-meter", "new").code == "exists"
    assert files(rig) == before


def test_nothing_saves_between_reading_again_and_writing(
    make_rig, tmp_path, monkeypatch
):
    rig = instruments_on_m1(make_rig, tmp_path)
    side = rig.instruments_path.with_name(rig.instruments_path.name + ".lock")
    write = instrument_files.save_instruments
    free = []

    def look(path, items):
        fd = lock_file(side)  # as another app would, to save a tighter limit now
        free.append(fd is not None)
        if fd is not None:
            unlock(fd)
        write(path, items)

    monkeypatch.setattr(instrument_files, "save_instruments", look)
    rig.live.connections.set_wired_to("m1", "b", "drain pad")
    rig.live.channels.set_limit("gate", "max_voltage", "5")
    rig.live.channels.set_channel_limit("m1", "a", "max_voltage", "4")
    assert free == [False, False, False]


def test_a_save_that_waits_for_another_app_holds_up_no_stop(
    make_rig, tmp_path, monkeypatch
):
    rig = instruments_on_m1(make_rig, tmp_path)
    rig.live.walks.set("gate", "1")
    finished(rig, "gate")
    path = rig.instruments_path
    waiting = threading.Event()

    def held(where):
        fd = lock_file(where)
        if fd is None:
            waiting.set()
        return fd

    monkeypatch.setattr(store, "lock_file", held)
    monkeypatch.setattr(store, "_SAVE_WAIT", WAIT)
    fd = lock_file(path.with_name(path.name + ".lock"))
    saver = threading.Thread(
        target=rig.live.connections.set_wired_to, args=("m1", "b", "drain pad")
    )
    saver.start()
    try:
        assert waiting.wait(WAIT)
        rig.live.walks.stop("gate")
        finished(rig, "gate")
        rig.live.zeroing.zero()
        assert rig.live.zeroing.idle.wait(WAIT)
        assert volts(rig)[-1] == 0.0 and saver.is_alive()
        monkeypatch.setattr(store, "_SAVE_WAIT", 0.05)
    finally:
        unlock(fd)
        saver.join(WAIT)
    assert instrument_files.load_instruments(path)["m1"].wired_to == {"b": "drain pad"}
    fd = lock_file(path.with_name(path.name + ".lock"))
    try:  # never for ever
        refusal = refused(rig.live.connections.set_wired_to, "m1", "b", "")
        assert refusal.code == "saving-elsewhere"
        assert rig.live.channels.fitting("SourceMeter")  # a look waits for nobody
    finally:
        unlock(fd)


@pytest.mark.parametrize("press", ["stop", "zero"])
def test_stop_and_zero_take_the_tighter_step_in_the_file(make_rig, tmp_path, press):
    rig = instruments_on_m1(
        make_rig, tmp_path, roles=project(gate=("m1:a", step_limits(1.0)))
    )
    rig.live.walks.set("gate", "1")
    finished(rig, "gate")
    sent = len(volts(rig))
    from_another_app(rig, max_voltage=10.0, max_step=0.25, step_delay=0.0)
    if press == "stop":
        rig.live.walks.stop("gate")
        finished(rig, "gate")
    else:
        rig.live.zeroing.zero()
        assert rig.live.zeroing.idle.wait(WAIT)
    now = volts(rig)[sent:]  # a zero's `safe` sends 0 once more
    assert now[:4] == [0.75, 0.5, 0.25, 0.0] and set(now[4:]) <= {0.0}


@pytest.mark.parametrize(
    "theirs, expected",
    [
        ({"max_step": 0.25}, (0.25, 0.01)),
        ({"max_step": 5.0, "step_delay": 0.5}, (1.0, 0.5)),
        ({"max_rate": 6.0}, (0.1, 1.0)),
        ({"max_rate": 6000.0}, (1.0, 1.0)),  # never a larger step for it
        ({}, (1.0, 0.01)),  # none there: what is held
        ({"max_step": 0.25, "step_delay": 1e9}, (0.25, 0.01)),  # that delay is unusable
    ],
)
def test_only_a_slower_pace_is_taken_from_the_file(
    make_rig, tmp_path, theirs, expected
):
    rig = instruments_on_m1(make_rig, tmp_path)
    from_another_app(rig, **theirs)
    held = {"max_voltage": 10.0, "max_step": 1.0, "step_delay": 0.01}
    assert pace(rig.live.connections.tightened("m1", "a", held)) == expected


def test_the_pace_of_another_device_is_not_taken_by_a_stop(make_rig, tmp_path):
    rig = instruments_on_m1(make_rig, tmp_path)
    moved_elsewhere(rig, "address")
    held = {"max_step": 1.0, "step_delay": 0.01}
    path = rig.instruments_path
    items = instrument_files.load_instruments(path)
    items["m1"] = replace(items["m1"], channel_limits={"a": {"max_step": 0.25}})
    instrument_files.save_instruments(path, items)
    assert rig.live.connections.tightened("m1", "a", held) == held


@pytest.mark.parametrize("presses", [1, 2])
@pytest.mark.parametrize("held", [step_limits(1.0), {}], ids=["limits", "none"])
def test_a_close_after_a_slow_stop_goes_at_the_pace_held_here(
    make_rig, tmp_path, held, presses
):
    later = [0.0]
    rig = instruments_on_m1(
        make_rig,
        tmp_path,
        roles=project(gate=("m1:a", held)),
        wait=threading.Event.wait,
        clock=lambda: time.monotonic() + later[0],
    )
    if not held:  # working without limits, accepted
        rig.live.channels.warn("gate")
        later[0] = 10.0
        rig.live.channels.accept("gate")
    rig.live.walks.set("gate", "5")
    finished(rig, "gate")
    from_another_app(rig, max_voltage=10.0, max_step=0.25, step_delay=4.0)
    for level in (4.75, 4.5)[:presses]:
        rig.live.walks.stop("gate")
        rig.wait_until(lambda v: volts(rig)[-1] <= level, what="a slow step")
    # the slow wait under way is longer than the close may take
    assert rig.live.close(timeout=3.0) == ()
    assert volts(rig)[-1] == 0.0


@pytest.mark.parametrize("then", ["stop", "zero", "close"])
def test_a_delay_no_instrument_takes_does_not_leave_a_level_out_of_reach(
    make_rig, tmp_path, then
):
    roles = project(gate=("m1:a", step_limits(1.0)), drain=("m1:b", step_limits(1.0)))
    rig = instruments_on_m1(make_rig, tmp_path, roles=roles)
    rig.live.walks.set("gate", "5")
    finished(rig, "gate")
    from_another_app(rig, max_voltage=10.0, max_step=1.0, step_delay=61.0)
    rig.live.walks.set("drain", "1")  # reads the file again
    finished(rig, "drain")
    assert not rig.role("gate").can_set
    if then == "stop":
        rig.live.walks.stop("gate")
        finished(rig, "gate")
    elif then == "zero":
        rig.live.zeroing.zero()
        rig.wait_until(lambda v: rig.live.zeroing.idle.is_set(), what="zero")
    else:
        assert rig.live.close(timeout=10.0) == ()
    assert [v for c, v in rig.voltages("m1") if c == "a"][-1] == 0.0


def test_a_stop_keeps_the_last_good_delay_and_the_rest_of_what_was_typed(
    make_rig, tmp_path
):
    roles = project(gate=("m1:a", step_limits(1.0)), drain=("m1:b", step_limits(1.0)))
    rig = instruments_on_m1(
        make_rig, tmp_path, roles=roles, wait=threading.Event.wait, clock=time.monotonic
    )
    rig.live.walks.set("gate", "5")
    finished(rig, "gate")
    from_another_app(rig, max_voltage=10.0, max_step=0.5, step_delay=61.0)
    rig.live.walks.set("drain", "1")  # reads the file again
    finished(rig, "drain")
    given = rig.live.channels.bindings("m1")[rig.role("gate").channel]["limits"]
    assert (given["step_delay"], given["max_step"]) == (0.0, 0.5)
    rig.live.walks.stop("gate")
    finished(rig, "gate")  # not one step a minute
    assert [v for c, v in rig.voltages("m1") if c == "a"][-2:] == [0.5, 0.0]


def test_a_level_found_on_is_named_when_its_delay_was_never_good(make_rig, tmp_path):
    (tmp_path / "m1").mkdir()
    left = {"channel": "a", "volts": 8.0}  # by the last use of the instrument
    (tmp_path / "m1" / "voltages.jsonl").write_text(json.dumps(left) + "\n")
    roles = project(gate=("m1:a", step_limits(1.0, 61.0)))
    rig = instruments_on_m1(
        make_rig, tmp_path, roles=roles, wait=threading.Event.wait, clock=time.monotonic
    )
    (said,) = rig.live.close(timeout=2.0)
    assert volts(rig)[-1] > 0.0 and "m1:a" in str(said)


def test_a_close_in_the_instant_an_instrument_connects_still_zeroes_it(
    make_rig, tmp_path, monkeypatch
):
    (tmp_path / "m1").mkdir()
    left = {"channel": "a", "volts": 2.0}
    (tmp_path / "m1" / "voltages.jsonl").write_text(json.dumps(left) + "\n")
    closing, looked = threading.Event(), threading.Event()
    real, down = Instruments.connect, Walks.stand_down

    def connect(self, name, **more):
        status = real(self, name, **more)  # said connected; the asker looks again later
        closing.wait(WAIT)
        threading.Timer(0.1, looked.set).start()
        return status

    def stand_down(self):
        agents = down(self)
        closing.set()
        looked.wait(WAIT)
        return agents

    monkeypatch.setattr(Instruments, "connect", connect)
    monkeypatch.setattr(Walks, "stand_down", stand_down)
    rig = instruments_on_m1(
        make_rig, tmp_path, roles=project(gate=("m1:a", step_limits(1.0)))
    )
    assert rig.live.close(timeout=5.0) == ()
    assert volts(rig)[-1] == 0.0


@pytest.mark.parametrize("pressed", ["set", "stop"])
def test_a_rename_during_a_walk_is_refused_and_the_walk_goes_on(
    make_rig, tmp_path, pressed
):
    rig = instruments_on_m1(
        make_rig,
        tmp_path,
        roles=project(gate=("m1:a", step_limits(1.0, 0.3))),
        wait=threading.Event.wait,
        clock=time.monotonic,
    )
    rig.live.walks.set("gate", "8")
    if pressed == "stop":
        finished(rig, "gate")
        rig.live.walks.stop("gate")
    before, sent = files(rig), len(volts(rig))
    rig.wait_until(lambda v: len(volts(rig)) > sent, what="a step")
    assert refused(rig.live.connections.rename_instrument, "m1", "m2").code == "busy"
    assert files(rig) == before
    finished(rig, "gate")
    assert volts(rig)[-1] == (8.0 if pressed == "set" else 0.0)
    rig.live.connections.rename_instrument("m1", "m2")  # still: it may be renamed


@pytest.mark.parametrize("first", [None, "stop", "zero", "stopped"])
def test_a_close_never_waits_for_the_slower_pace_of_another_app(
    make_rig, tmp_path, first
):
    roles = project(gate=("m1:a", step_limits(1.0)))
    rig = instruments_on_m1(
        make_rig, tmp_path, roles=roles, wait=threading.Event.wait, clock=time.monotonic
    )
    rig.live.walks.set("gate", "0.25" if first == "stopped" else "5")
    finished(rig, "gate")
    sent = len(volts(rig))
    from_another_app(rig, max_voltage=10.0, max_step=0.25, step_delay=60.0)
    if first is not None:
        rig.live.zeroing.zero() if first == "zero" else rig.live.walks.stop("gate")
        rig.wait_until(lambda v: len(volts(rig)) > sent, what="the slow walk")
        assert volts(rig)[-1] == (0.0 if first == "stopped" else 4.75)
    assert rig.live.close(timeout=WAIT) == ()
    now = volts(rig)[sent - 1 :]
    assert now[-1] == 0.0
    assert all(abs(a - b) <= 1.0 for a, b in zip(now, now[1:]))


def test_a_step_too_small_for_one_walk_refuses_no_stop(make_rig, tmp_path):
    rig = instruments_on_m1(make_rig, tmp_path)
    rig.live.walks.set("gate", "1")
    finished(rig, "gate")
    from_another_app(rig, max_step=1e-9)
    rig.live.walks.stop("gate")
    finished(rig, "gate")
    assert volts(rig)[-1] == 0.0


def test_a_limit_another_app_saved_is_shown_once_read(make_rig, tmp_path):
    rig = instruments_on_m1(make_rig, tmp_path)
    from_another_app(rig, max_voltage=2.0)
    seen = len(rig.changes.calls)
    refused(rig.live.walks.set, "gate", "3")
    with rig.changes.cond:
        assert rig.changes.cond.wait_for(
            lambda: any("roles" in p for _, p in rig.changes.calls[seen:]), WAIT
        )
    (limit,) = [one for one in rig.role("gate").limits if one.name == "max_voltage"]
    assert limit.value == 2.0


HOLD = """
import sys
from nanoapp_core.store import lock_file
assert lock_file(__import__("pathlib").Path(sys.argv[1])) is not None
print("held", flush=True)
sys.stdin.read()
"""


@pytest.mark.parametrize("close", [False, True])
def test_no_file_and_no_lock_holds_up_what_takes_an_output_down(
    make_rig, tmp_path, close
):
    rig = instruments_on_m1(make_rig, tmp_path)
    rig.live.walks.set("gate", "1")
    finished(rig, "gate")
    path = rig.instruments_path
    path.write_text("half of an edit [", encoding="utf-8")
    side = path.with_name(path.name + ".lock")
    other = subprocess.Popen(
        [sys.executable, "-c", HOLD, str(side)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        assert other.stdout.readline().strip() == "held"
        refusal = refused(rig.live.walks.set, "gate", "2")
        assert refusal.code == "unreadable-instruments"
        if close:
            assert rig.live.close() == ()
        else:
            rig.live.walks.stop("gate")
            finished(rig, "gate")
            rig.live.zeroing.zero()
            assert rig.live.zeroing.idle.wait(WAIT)
        assert volts(rig)[-1] == 0.0
    finally:
        other.communicate()


def test_a_delay_never_good_is_stood_in_by_the_drivers_default(make_rig, tmp_path):
    lockin = instrument_files.Instrument(
        "l", "sim-lock-in", "SIM::1", {}, {"sine": {"step_delay": 61.0}}
    )
    rig = make_rig(
        instruments=[lockin], roles=project(sine=("l:sine", {})), simulated=True
    ).open()
    ((_, binding),) = rig.live.channels.bindings("l").items()
    assert binding["limits"]["step_delay"] == 0.1  # not one step a minute


@pytest.mark.parametrize("typed_as", ["role", "channel", "instrument"])
def test_a_delay_typed_while_zero_walks_on_a_stand_in_is_taken_next_step(
    make_rig, tmp_path, typed_as
):
    (tmp_path / "m1").mkdir()
    left = {"channel": "a", "volts": 3.0}
    (tmp_path / "m1" / "voltages.jsonl").write_text(json.dumps(left) + "\n")
    limits = step_limits(1.0, 61.0)
    meter = instrument(tmp_path, "m1")
    if typed_as == "instrument":  # a delay for the whole instrument
        meter = replace(meter, limits=limits)
        limits = {}
    rig = make_rig(
        instruments=[meter],
        roles=project(gate=("m1:a", limits)),
        wait=threading.Event.wait,
        clock=time.monotonic,
    ).open()
    rig.connected("m1")
    rig.live.zeroing.zero()
    rig.wait_until(lambda v: volts(rig)[-1] == 2.0, what="the first step")
    if typed_as == "role":
        rig.live.channels.set_limit("gate", "step_delay", "0")
    else:
        channel = "a" if typed_as == "channel" else None
        rig.live.channels.set_channel_limit("m1", channel, "step_delay", "0")
    rig.wait_until(lambda v: v.zero.state != "running", what="zero")  # not a minute
    assert volts(rig)[-1] == 0.0 and rig.view().zero.not_safe == ()


@pytest.mark.parametrize("wrong", ["50", "0.5"], ids=["at once", "after a step"])
def test_a_delay_typed_on_a_stand_in_may_be_corrected_until_the_walk_ends(
    make_rig, tmp_path, wrong
):
    (tmp_path / "m1").mkdir()
    left = {"channel": "a", "volts": 3.0}
    (tmp_path / "m1" / "voltages.jsonl").write_text(json.dumps(left) + "\n")
    rig = make_rig(
        instruments=[instrument(tmp_path, "m1")],
        roles=project(gate=("m1:a", step_limits(1.0, 61.0))),
        wait=threading.Event.wait,
        clock=time.monotonic,
    ).open()
    rig.connected("m1")
    rig.live.zeroing.zero()
    rig.wait_until(lambda v: volts(rig)[-1] == 2.0, what="the first step")
    rig.live.channels.set_limit("gate", "step_delay", wrong)
    if wrong == "0.5":
        rig.wait_until(lambda v: volts(rig)[-1] == 1.0, what="the next step")
    with pytest.raises(Refused):  # cleared: no delay to go at
        rig.live.channels.set_limit("gate", "step_delay", None)
    rig.live.channels.set_limit("gate", "step_delay", "0")
    rig.wait_until(lambda v: v.zero.state != "running", what="zero")
    assert volts(rig)[-1] == 0.0 and rig.view().zero.not_safe == ()
