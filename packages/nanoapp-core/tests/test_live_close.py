"""The live instruments end: close brings every output to zero, leaves no thread or worker, and
ends in time whatever a driver does."""

from __future__ import annotations

import json
import pytest
import subprocess
import sys
import threading
import time
from pathlib import Path
from nanoapp_core import instrument_files
from nanoapp_core.live.views import NotSafe
from nanoapp_core.problems import sentence
from nanoapp_sdk.problem import Problem
from core_support import live as support
from core_support.rolespec import chosen, limited
from core_support.live import FULL, instrument, project
from core_support.live import instruments_on_m1, finished, volts
from nanoapp_core import search


def test_a_lost_instrument_is_returned_by_close(make_rig, tmp_path):
    rig = instruments_on_m1(make_rig, tmp_path)
    rig.live.walks.set("gate", "1")
    finished(rig)
    support.kill(rig.live.pids()[0])
    rig.wait_until(lambda v: v.zero.not_safe != ())
    drain = Problem("lost-unknown", {"instrument": "m1", "role": "m1:b"})
    assert rig.close() == (
        NotSafe("m1:a", "m1:a", Problem("lost"), 1.0),
        NotSafe("m1:b", "m1:b", drain, None),  # nothing set on it: not known
    )


def test_close_brings_the_output_to_zero_first_and_leaves_no_worker(make_rig, tmp_path):
    rig = instruments_on_m1(make_rig, tmp_path)
    rig.live.walks.set("gate", "2")
    finished(rig)
    assert rig.close() == ()
    assert volts(rig)[-1] == 0.0
    assert support.filemeter.last(tmp_path / "m1") == {"a": 0.0, "b": 0.0}
    assert rig.live.pids() == []


def test_close_reports_what_it_could_not_make_safe(make_rig, tmp_path):
    rig = instruments_on_m1(make_rig, tmp_path)
    rig.live.walks.set("gate", "1")
    finished(rig)
    support.filemeter.set_flags(tmp_path / "m1", fail=["set_voltage"])
    report = rig.close()
    # the driver's own safe word tries every bound channel, the idle one too
    assert [(n.role, n.channel) for n in report] == [
        ("m1:a", "m1:a"),
        ("m1:b", "m1:b"),
    ]
    assert all("told to fail" in sentence(n.reason) for n in report)
    assert rig.close() == report  # the same answer the second time


def test_close_ends_a_walk_in_progress_at_zero(make_rig, tmp_path):
    rig = instruments_on_m1(make_rig, tmp_path)
    rig.waits.hold(2)
    rig.live.walks.set("gate", "2")
    rig.waits.wait_for_steps(2)
    rig.waits.release()
    assert rig.close() == ()
    assert support.filemeter.last(tmp_path / "m1")["a"] == 0.0


def test_when_the_owner_is_killed_each_driver_brings_its_channel_to_zero(
    tmp_path, token
):
    cfg, data = tmp_path / "cfg", tmp_path / "data"
    roles = project(gate=("m1:a", FULL), drain=("m1:b", FULL))
    instrument_files.save_instruments(
        cfg / "instruments.toml", limited([instrument(tmp_path, "m1")], roles)
    )
    data.mkdir()
    (data / "roles.json").write_text(json.dumps(chosen(roles)), encoding="utf-8")
    owner = subprocess.Popen(
        [
            sys.executable,
            str(HERE / "live_owner.py"),
            str(cfg / "instruments.toml"),
            str(data / "roles.json"),
            str(support.PLUGINS),
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        stdin=subprocess.DEVNULL,
    )
    try:
        line = owner.stdout.readline()
        assert line.startswith("READY"), line + owner.stderr.read()
        pids = [int(p) for p in line.split()[1:]]
        assert len(pids) == 1 and support.alive(pids[0])
        assert support.filemeter.last(tmp_path / "m1")["a"] == 2.0
        support.kill(owner.pid)  # SIGKILL, or TerminateProcess on Windows
        owner.wait(30)
        waits_for(
            lambda: support.filemeter.last(tmp_path / "m1")["a"] == 0.0,
            "the driver to bring the channel to zero",
        )
        waits_for(lambda: not support.alive(pids[0]), "the driver's process to end")
    finally:
        owner.kill()
        owner.wait(30)
        owner.stdout.close()
        owner.stderr.close()
    sent = [v for c, v in support.filemeter.voltages(tmp_path / "m1") if c == "a"]
    assert sent[-1] == 0.0 and 2.0 in sent


def test_after_close_no_thread_and_no_worker_of_the_instruments_is_left(
    make_rig, tmp_path
):
    before = instruments_threads()
    rig = make_rig(
        instruments=[instrument(tmp_path, "m1"), instrument(tmp_path, "m2")],
        roles=project(gate=("m1:a", FULL), drain=("m2:a", FULL)),
    )
    rig.open()
    rig.connected("m1", "m2")
    rig.live.connections.search()
    rig.live.walks.set("gate", "1")
    pids = rig.live.pids()
    assert len(pids) == 2 and instruments_threads() - before
    rig.close()
    assert instruments_threads() - before == set()
    waits_for(lambda: not any(support.alive(p) for p in pids), "the workers to end")
    assert rig.live.pids() == []


def test_closing_in_the_middle_of_a_search_leaves_no_search_behind(make_rig, tmp_path):
    before = instruments_threads()
    rig = make_rig(simulated=True).open()
    rig.live.connections.search()
    assert rig.close() == ()
    assert instruments_threads() - before == set()
    assert not rig.view().search.searching


def test_on_change_is_never_called_after_close_returns(make_rig, tmp_path):
    rig = make_rig(
        instruments=[instrument(tmp_path, "m1")],
        roles=project(gate=("m1:a", FULL)),
        waits=support.Waits(ticks="none"),
    ).open()
    rig.connected("m1")
    rig.close()
    ended = time.monotonic()
    count = len(rig.changes.calls)
    time.sleep(0.4)
    assert len(rig.changes.calls) == count
    assert all(at <= ended for at, _ in rig.changes.calls)


HERE = Path(__file__).resolve().parent


def instruments_threads():
    return {
        t
        for t in threading.enumerate()
        if t.name.startswith(("liveinstruments", "instruments-check", "search-"))
    }


def waits_for(predicate, what, timeout=support.WAIT):
    deadline = time.monotonic() + timeout
    while not predicate():
        assert time.monotonic() < deadline, f"timed out waiting for {what}"
        time.sleep(0.05)


def test_close_twice_and_from_several_threads_gives_one_answer(make_rig, tmp_path):
    rig = instruments_on_m1(make_rig, tmp_path)
    rig.live.walks.set("gate", "1")
    finished(rig)
    answers = []
    threads = [
        threading.Thread(target=lambda: answers.append(rig.live.close(timeout=20)))
        for _ in range(4)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(30)
        assert not thread.is_alive()
    assert len(answers) == 4 and all(a == () for a in answers)
    assert rig.live.close() == ()


def test_close_from_inside_on_change_does_not_deadlock(make_rig, tmp_path):
    answers = []
    holder = []

    def on_change(parts):
        if holder and not answers:
            answers.append(holder[0].live.close(timeout=10))

    rig = instruments_on_m1(make_rig, tmp_path, on_change=on_change)
    holder.append(rig)  # only now: a close while it still opens refuses the open
    rig.live.walks.set("gate", "1")
    deadline = time.monotonic() + support.WAIT
    while not answers and time.monotonic() < deadline:
        time.sleep(0.05)
    assert answers == [()]
    assert rig.live.close() == ()


def test_a_close_that_raised_raises_the_same_error_on_every_later_call(
    make_rig, tmp_path, monkeypatch
):
    rig = instruments_on_m1(make_rig, tmp_path)
    rig.live.walks.set("gate", "1")
    finished(rig)
    boom = RuntimeError("the close broke")

    def broken(deadline, *_):
        raise boom

    monkeypatch.setattr(rig.live, "_shutdown", broken)
    for _ in range(3):
        with pytest.raises(RuntimeError) as caught:
            rig.live.close(timeout=5)
        assert caught.value is boom
    monkeypatch.undo()
    rig.live._shutdown(time.monotonic() + 20, True)


def test_a_second_close_that_times_out_does_not_say_all_is_safe(
    make_rig, tmp_path, monkeypatch
):
    rig = instruments_on_m1(make_rig, tmp_path)
    rig.live.walks.set("gate", "1")
    finished(rig)
    inside, release = threading.Event(), threading.Event()
    real = rig.live._shutdown

    def slow(deadline, *_):
        inside.set()
        assert release.wait(support.WAIT)
        return real(time.monotonic() + 20, True)

    monkeypatch.setattr(rig.live, "_shutdown", slow)
    first = []
    thread = threading.Thread(target=lambda: first.append(rig.live.close(timeout=20)))
    thread.start()
    assert inside.wait(support.WAIT)
    answer = rig.live.close(timeout=0.2)  # the first is still shutting down
    assert [(e.reason) for e in answer] == [Problem("close-still-running")]
    assert answer != ()
    release.set()
    thread.join(support.WAIT)
    assert not thread.is_alive() and first == [()]
    assert rig.live.close() == ()  # once it is over, everyone gets the real answer


@pytest.mark.parametrize("signal", [KeyboardInterrupt, SystemExit])
def test_a_ctrl_c_in_the_close_propagates_once_and_is_not_replayed(
    make_rig, tmp_path, monkeypatch, signal
):
    rig = instruments_on_m1(make_rig, tmp_path)
    rig.live.walks.set("gate", "1")
    finished(rig)

    def interrupted(deadline, *_):
        raise signal()

    monkeypatch.setattr(rig.live, "_shutdown", interrupted)
    with pytest.raises(signal):
        rig.live.close(timeout=5)
    for _ in range(2):  # a later close (a cleanup, an atexit) is not interrupted
        answer = rig.live.close(timeout=5)
        assert [e.reason for e in answer] == [Problem("close-failed")]
    monkeypatch.undo()
    rig.live._shutdown(time.monotonic() + 20, True)


def test_close_during_open_waits_for_it_and_open_after_close_is_refused(
    make_rig, tmp_path, monkeypatch
):
    gate, entered = threading.Event(), threading.Event()
    real = search.drivers

    def slow(*args, **kwargs):
        entered.set()
        assert gate.wait(support.WAIT)
        return real(*args, **kwargs)

    monkeypatch.setattr(search, "drivers", slow)
    rig = make_rig(instruments=[instrument(tmp_path, "m1")], roles=project())
    opener = threading.Thread(target=rig.live.open)
    opener.start()
    assert entered.wait(support.WAIT)
    answers = []
    closer = threading.Thread(target=lambda: answers.append(rig.live.close(timeout=20)))
    closer.start()
    time.sleep(0.1)
    assert answers == []  # it waits for the open to end
    gate.set()
    closer.join(30)
    opener.join(30)
    assert answers == [()] and not closer.is_alive()
    with pytest.raises(RuntimeError):
        rig.live.open()
    assert rig.live.pids() == []


def test_close_that_was_never_opened_and_open_after_close(make_rig):
    rig = make_rig()
    assert rig.live.close() == ()
    with pytest.raises(RuntimeError):
        rig.live.open()


def test_close_ends_within_its_timeout_even_when_a_driver_hangs(make_rig, tmp_path):
    rig = make_rig(
        instruments=[instrument(tmp_path, "m1", call_timeout=60.0)],
        roles=project(gate=("m1:a", FULL)),
        waits=support.Waits(ticks="none"),
    ).open()
    rig.connected("m1")
    rig.live.walks.set("gate", "1")
    finished(rig)
    support.filemeter.set_flags(tmp_path / "m1", hang=["set_voltage"])
    start = time.monotonic()
    report = rig.close(timeout=1.5)
    took = time.monotonic() - start
    assert took < 10, took
    assert [(n.role, n.channel) for n in report] == [("m1:a", "m1:a")]
    assert report[0].value == 1.0
    assert rig.live.pids() == []
