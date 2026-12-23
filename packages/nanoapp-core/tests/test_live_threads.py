"""The live instruments' parts hold one lock order: calls from many threads at once
(readings, lends, zeroing, setting, connecting, closing) never deadlock."""

import threading
from collections import Counter

from core_support.lend import instruments_rig
from nanoapp_core.errors import Refused

QUIET = {"lend": 2, "pause": 2, "limit": 2, "zero": 2}  # while nothing walks
BUSY = {"set": 2}  # while the others go on


def test_many_threads_driving_every_part_neither_deadlock_nor_fail(make_rig, tmp_path):
    rig = instruments_rig(make_rig, tmp_path)
    live = rig.live
    stop = threading.Event()  # the end of the test
    calm = threading.Event()  # the end of the first phase
    done = Counter()
    failures = []
    threads = []

    def hammer(until, **actions):
        """A thread that calls each action in turn until told to stop; a refusal
        (busy, lent, zeroing, closed) is an answer, a hang is the failure."""

        def go():
            try:
                turn = 0
                while not until.is_set():
                    turn += 1
                    for name, action in actions.items():
                        try:
                            action(turn)
                        except Refused:
                            continue
                        done[name] += 1
            except BaseException as error:
                failures.append(error)

        thread = threading.Thread(target=go, daemon=True)
        thread.start()
        threads.append(thread)
        return thread

    def drive(needed):
        """Wait until every action in `needed` has succeeded that many times."""
        rig.wait_until(
            lambda v: all(done[name] >= count for name, count in needed.items()),
            what=f"every part to be driven: {dict(done)}",
            timeout=60.0,
        )

    def read(turn):
        live.view()
        live.channels.kept()
        stop.wait(0.001)  # a reader that never yields would starve the others

    def zero(turn):
        live.zeroing.zero()
        stop.wait(0.01)  # asking again at once would keep every other part refused

    def lend(turn):
        live.loans.lend(["gate"], timeout=5.0).give_back(None)

    def pause(turn):
        live.loans.pause_live()
        live.loans.resume_live()

    first = [
        hammer(calm, read=read),
        hammer(calm, lend=lend),
        hammer(calm, pause=pause),
        hammer(calm, zero=zero),
        hammer(
            calm,
            limit=lambda turn: live.channels.set_limit(
                "drain", "max_voltage", str(5 + turn % 3)
            ),
            search=lambda turn: live.connections.search(),
            cancel=lambda turn: live.connections.cancel_search(),
        ),
    ]
    drive(QUIET)
    calm.set()
    for thread in first:
        thread.join(30.0)
    again = threading.Event()
    toggler = hammer(
        again,
        disconnect=lambda turn: live.connections.disconnect("m"),
        connect=lambda turn: live.connections.connect("m"),
    )
    drive({"disconnect": 2, "connect": 2})
    again.set()
    toggler.join(30.0)  # no late disconnect may land after the reconnect below
    live.connections.connect("m")
    rig.connected("m")
    hammer(stop, read=read, lend=lend)
    walking = threading.Event()
    walker = hammer(
        walking,
        set=lambda turn: live.walks.set("gate", "1"),
        stop=lambda turn: live.walks.stop("gate"),
    )
    hammer(stop, zero=zero)
    drive(BUSY)
    walking.set()
    walker.join(30.0)
    closed = []

    def close():
        while not closed:
            try:
                closed.append(rig.close(timeout=5.0))
            except Refused as refusal:  # `lend` has the gate just now: a run is going
                assert refusal.problem.code == "in-run"

    closer = threading.Thread(target=close, daemon=True)
    closer.start()
    closer.join(15.0)
    stop.set()
    for thread in threads:
        thread.join(30.0)
    stuck = [t for t in (closer, *threads) if t.is_alive()]
    assert not stuck, f"{len(stuck)} threads still running: a deadlock"
    assert failures == []
    # close ended within its timeout and no zero was left waiting ("zero-late"). Under this
    # load an instrument may be lost to a timeout; close then says so, which is the honest
    # answer, not a failure.
    assert len(closed) == 1
    assert "zero-late" not in [entry.reason.code for entry in closed[0]]
