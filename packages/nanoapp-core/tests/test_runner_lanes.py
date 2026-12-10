"""The record and the listeners on the runner's lanes (stage G2).

Record writes (points, log lines, notes, the close) go through one thread, the io lane; the
listeners are called by another, the notifier lane, fed by the first. So: a point is on disk
before any `on_event` sees it; notes land in the record in order with the points; the record
is closed after the last point; a listener (or a disk) that blocks or raises stalls nobody
but itself. No mutex guards the record.
"""

from __future__ import annotations

import importlib.util
import threading
from pathlib import Path

import pytest

from nanoapp_core import runner as runner_module
from nanoapp_core.actor import Lane
from nanoapp_core.errors import Refused
from nanoapp_core.record import JOURNAL, RUN_FILE, RecordWriter, read_journal
from nanoapp_core.jsonio import read_json
from nanoapp_core.runner import Runner, RunSettings
from nanoapp_core.runstate import BodyEnded, MadeSafe, Reached, RecordClosed
from nanoapp_core.runstate import StartOver, StartRequested

HERE = Path(__file__).resolve().parent
WAIT = 20.0


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


rigs = _load("lanes_roles_rig", HERE / "roles_rig.py")


# -- the lane itself --------------------------------------------------------------------


def test_a_lane_runs_its_jobs_in_order_on_one_thread():
    lane = Lane("test-lane")
    seen, threads = [], set()
    for i in range(200):
        lane.put(lambda i=i: (seen.append(i), threads.add(threading.current_thread())))
    lane.call(lambda: None)  # after every job put before it
    assert seen == list(range(200)) and len(threads) == 1
    assert threading.current_thread() not in threads
    assert lane.close(WAIT) and lane.threads() == []


def test_a_job_that_raises_does_not_stop_the_lane():
    lane = Lane("test-lane")
    seen = []

    def boom():
        raise RuntimeError("no")

    lane.put(boom)
    lane.put(lambda: seen.append("after"))
    lane.call(lambda: None)
    assert seen == ["after"]
    lane.close(WAIT)


def test_call_gives_the_value_or_raises_the_error_in_the_caller():
    lane = Lane("test-lane")
    try:
        assert lane.call(lambda a, b: a + b, 1, 2) == 3
        with pytest.raises(ValueError, match="bad"):
            lane.call(lambda: (_ for _ in ()).throw(ValueError("bad")))
        # on the lane itself it runs at once instead of waiting for itself
        assert lane.call(
            lambda: lane.call(lambda: threading.current_thread().name)
        ) == ("nanoapp-test-lane")
    finally:
        lane.close(WAIT)


def test_after_close_a_put_is_dropped_and_a_call_runs_inline():
    lane = Lane("test-lane")
    assert lane.close(WAIT)
    seen = []
    lane.put(lambda: seen.append("put"))
    assert lane.call(lambda: threading.current_thread()) is threading.current_thread()
    assert seen == []


# -- the runner's record ----------------------------------------------------------------


class Lanes:
    """A runner with a made-up run that has a real record writer."""

    def __init__(self, tmp_path, on_event=None):
        self.events = []
        self.delivered = threading.Condition()
        self.listener = on_event
        self.runner = Runner(
            [HERE / "plugins"],
            rigs.compose({}, {}),
            on_event=self._on_event,
            settings=RunSettings(),
        )
        self.folder = tmp_path / "run"
        self.folder.mkdir()
        run = runner_module._Run("r1", {}, [])
        run.folder = self.folder
        run.inputs = []  # an analysis-style record: nothing of a bench to close
        run.writer = RecordWriter(self.folder, {"name": "S12", "notes": ""})
        self.run = run
        self.runner._remember(run)
        self.runner._recording = run
        for event in (StartRequested(), Reached(run.id)):
            self.runner._actor.ask(event)

    def _on_event(self, event):
        try:
            if self.listener is not None:
                self.listener(event)
        finally:  # counted once the listener has finished with it
            with self.delivered:
                self.events.append(event)
                self.delivered.notify_all()

    def points(self):
        return len(read_journal(self.folder / JOURNAL)[0])

    def emit_points(self, first, last):
        for i in range(first, last):
            self.runner._emit("points", "r1", points=[{"x": i}])

    def wait_delivered(self, count_points):
        with self.delivered:
            assert self.delivered.wait_for(
                lambda: sum(e.kind == "points" for e in self.events) >= count_points,
                WAIT,
            )

    def end(self):
        """Let the made-up run end, as `_fake_run` does, and close the runner."""
        for event in (
            BodyEnded(self.run.id, "done"),
            MadeSafe(self.run.id),
            RecordClosed(self.run.id),
        ):
            try:
                self.runner._actor.ask(event)
            except Refused:
                pass
        self.runner._actor.send(StartOver())
        self.run.finished.set()
        self.runner.close()


@pytest.fixture
def lanes(tmp_path):
    made = []

    def build(on_event=None):
        rig = Lanes(tmp_path, on_event)
        made.append(rig)
        return rig

    yield build
    for rig in made:
        rig.end()


def test_a_point_is_on_disk_before_on_event_sees_it(lanes):
    on_disk = []  # for each point event: how many points the journal held when it came

    def listener(event):
        if event.kind == "points":
            journal = len(read_journal(rig.folder / JOURNAL)[0])
            on_disk.append((event.data["points"][0]["x"], journal))

    rig = lanes(listener)
    rig.emit_points(0, 300)
    rig.wait_delivered(300)
    assert [x for x, _ in on_disk] == list(range(300))  # in order, none lost
    assert all(held >= x + 1 for x, held in on_disk)  # its own point was already there


def test_a_listener_that_blocks_delays_the_record_not_at_all(lanes):
    release = threading.Event()
    entered = threading.Event()

    def listener(event):
        if event.kind == "points":
            entered.set()
            release.wait(WAIT)

    rig = lanes(listener)
    try:
        rig.emit_points(0, 50)
        assert entered.wait(WAIT)  # the listener holds the first one
        rig.runner.set_notes("while the listener sleeps")  # runs behind the 50 writes
        assert rig.points() == 50  # all on disk, none yet through the listener
        assert read_json(rig.folder / RUN_FILE)["notes"] == "while the listener sleeps"
        assert not any(e.kind == "points" for e in rig.events)
        # the machine still answers: a change goes through its inbox and lane
        rig.runner._actor.ask(BodyEnded(rig.run.id, "done"))
        rig.runner._actor.ask(MadeSafe(rig.run.id))
    finally:
        release.set()
    rig.wait_delivered(50)


def test_a_listener_that_raises_stops_neither_the_record_nor_the_next_events(lanes):
    def listener(event):
        raise RuntimeError("listener bug")

    rig = lanes(listener)
    rig.emit_points(0, 30)
    rig.wait_delivered(30)
    assert rig.points() == 30


def test_a_slow_disk_does_not_stall_the_thread_that_emits(lanes):
    rig = lanes()
    release = threading.Event()
    writer = rig.run.writer
    real = writer.points

    def slow(batch):
        release.wait(WAIT)
        real(batch)

    writer.points = slow  # the disk hangs
    try:
        done = threading.Event()

        def emit():
            rig.emit_points(0, 20)
            done.set()

        thread = threading.Thread(target=emit, daemon=True)
        thread.start()
        assert done.wait(5.0), "emitting waited for the disk"
        assert rig.events == [] or all(e.kind != "points" for e in rig.events)
    finally:
        release.set()
    rig.wait_delivered(20)
    assert rig.points() == 20


def test_notes_set_during_a_run_land_in_order_with_the_points(lanes):
    rig = lanes()
    for i in range(40):
        rig.emit_points(i, i + 1)
        rig.runner.set_notes(f"after {i}")
        # when set_notes returns, every point emitted before it is written, and it is too
        assert rig.points() == i + 1
        assert read_json(rig.folder / RUN_FILE)["notes"] == f"after {i}"


def test_the_record_is_closed_after_the_last_point_and_before_the_result(lanes):
    rig = lanes()
    release = threading.Event()
    writer = rig.run.writer
    real = writer.points

    def slow(batch):
        release.wait(WAIT)
        real(batch)

    writer.points = slow
    rig.emit_points(0, 5)
    closed = threading.Event()

    def close():
        rig.runner._close_record(rig.run, "done", None, True, ())
        closed.set()

    threading.Thread(target=close, daemon=True).start()
    assert not closed.wait(0.3)  # behind the five writes: not before the last point
    release.set()
    assert closed.wait(WAIT)
    assert rig.run.record_closed and rig.points() == 5
    assert read_json(rig.folder / RUN_FILE)["state"] == "done"
    with pytest.raises(Refused):
        rig.runner.set_notes("too late")  # the closed record takes no notes
