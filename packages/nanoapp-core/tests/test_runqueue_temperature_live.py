"""A series over the instruments' temperature, on a real worker (M9.1 P16): a simulated
cryostat and a test plugin whose run reads the temperature. Each step sets the controller
through the instruments and waits, no run is made for the wait, a timeout holds the queue and
the controller stays where it was set through all of it. Events, never fixed sleeps."""

import threading

import time

import pytest

from nanoapp_core import instrument_files, environments, plugins, runcontrol, runqueue
from nanoapp_core import runner as runner_module
from nanoapp_core.errors import Refused, RunRefused
from nanoapp_core.runcontrol import Pick, Request
from nanoapp_core.runqueue import RunQueue
from nanoapp_core.runstate import RunState

from core_support.lend import until
from core_support.live import kill
from core_support.live import ENV, FOLDERS, WAIT, project
from core_support.runcontrol_rig import Bundle, FakeAwake

COLD = {"max_temperature": 400.0, "max_rate": 6000.0}  # a set point in one step
RUNS_WAIT = 3 * WAIT


@pytest.fixture(autouse=True)
def short_waits(monkeypatch):
    monkeypatch.setattr(runner_module, "_CLOSE_WAIT", 3.0)
    monkeypatch.setattr(runner_module, "_SETTLE_WAIT", 3.0, raising=False)
    monkeypatch.setattr(runcontrol, "_SLEEP_CHECK", 0.02)


class Rig:
    """A control and a queue on a set of instruments with a simulated cryostat as `controller`."""

    def __init__(self, make_rig, tmp_path, monkeypatch):
        # only what the series uses: a first-party VISA plugin (keithley, ...) needs packages that
        # an offline build cannot fetch
        found = [
            p for p in plugins.find(FOLDERS) if p.name in ("reads", "sim-cryostat")
        ]
        for plugin in found:  # built here, so no run is told "preparing"
            environments.ensure(plugin.name, plugin.folder, **ENV)
        cryostat = instrument_files.Instrument(
            "cryo", "sim-cryostat", "CRYO::0", {}, {}, check_every=0.0
        )
        self.instruments = make_rig(
            instruments=[cryostat],
            roles=project(controller=("cryo:sample", COLD)),
            simulated=True,
            plugins_=found,
        ).open()
        self.instruments.connected("cryo")
        self.instruments.waits.ticks = "real"  # read all the time, as in the app
        self.instruments.wait_until(
            lambda v: self.instruments.role("controller").readings[0].value is not None,
            what="a reading",
        )
        self.control = Bundle(self.instruments, tmp_path, monkeypatch)
        self.started = []
        real = self.control.rc.start

        def start(request):
            self.started.append(request)
            return real(request)

        self.control.rc.start = start
        self.queue = RunQueue(self.control.rc, keep_awake=FakeAwake([]))
        self.read = next(
            o.ref for o in self.control.rc.offers() if o.name == "Read temperature"
        )
        monkeypatch.setattr(runqueue, "_SETTLE_EVERY", 0.05)

    def over(self):
        """The queue is off and its last run is whole."""
        until(lambda: not self.queue.view().on, "the queue to switch off", RUNS_WAIT)
        self.quiet()

    def held(self):
        until(lambda: self.queue.view().held is not None, "a hold", RUNS_WAIT)
        self.quiet()
        return self.queue.view().held

    def quiet(self):
        until(lambda: not self.control.rc.view().busy, "the run to end", RUNS_WAIT)
        until(
            lambda: not self.instruments.view().lent,
            "the instruments to be free",
            RUNS_WAIT,
        )

    def kept(self):
        """The kept temperature, as the instruments read it (the simulation never lands exactly)."""
        kept = self.instruments.role("controller").kept
        return kept and (round(kept[0]), kept[1])

    def level(self):
        """The temperature the controller reads now."""
        return self.instruments.role("controller").readings[0].value


@pytest.fixture
def rig(make_rig, tmp_path, monkeypatch, token):
    built = Rig(make_rig, tmp_path, monkeypatch)
    yield built
    built.queue.close()
    built.control.rc.close()


FAST = {"tolerance": "1", "dwell": "0.2", "timeout": "60"}


def test_each_step_sets_the_controller_and_runs_only_its_run(rig):
    rig.queue.add_series(
        Request(rig.read, {}),
        "temperature",
        "100; 200",
        settle=FAST,
        controller="cryo:sample",
    )
    rig.queue.run()
    rig.over()
    assert [r.experiment for r in rig.started] == [rig.read] * 2  # no run for the wait
    assert [x.state for x in rig.control.spy.given] == [RunState.DONE] * 2
    assert rig.kept() == (200, "K")  # kept through the step and after the series


def test_no_series_on_a_controller_without_its_limits(rig):
    rig.instruments.live.channels.set_channel_limit("cryo", "sample", "max_rate", "")
    with pytest.raises(RunRefused) as error:
        rig.queue.add_series(
            Request(rig.read, {}),
            "temperature",
            "100",
            settle=FAST,
            controller="cryo:sample",
        )
    found = [*error.value.blockers, *error.value.problems.values()]
    assert [p.code for p in found] == ["limits-incomplete"]
    assert not rig.queue.view().entries


def test_a_step_reads_a_controller_that_no_experiment_has_bound(rig):
    """The form of the experiment on show may use no temperature at all."""
    live = rig.instruments.live
    live.channels.bind_scope("", {}, ())  # the rig's own binding
    assert rig.control.rc.temperature("cryo:sample") == (None, None)
    picks = {"controller": Pick("cryo:sample")}
    request = Request(rig.read, {}, roles=picks)
    rig.queue.add_series(
        request, "temperature", "100; 200", settle=FAST, controller="cryo:sample"
    )
    rig.queue.run()
    rig.over()
    assert rig.queue.view().held is None
    assert [x.state for x in rig.control.spy.given] == [RunState.DONE] * 2
    assert live.channels.scope_of("queue#temperature") == {}  # let go


def test_a_step_that_never_settles_holds_the_queue_and_the_run_waits(rig):
    settle = {**FAST, "timeout": "1"}
    rig.instruments.live.channels.set_channel_limit("cryo", "sample", "max_rate", "600")
    waits = rig.instruments.waits
    waits.hold(waits.steps + 3)  # on its way for as long as the queue waits
    rig.queue.add_series(
        Request(rig.read, {}),
        "temperature",
        "100",
        settle=settle,
        controller="cryo:sample",
    )
    rig.queue.run()
    until(lambda: rig.queue.view().held is not None, "a hold", RUNS_WAIT)
    held = rig.queue.view().held
    assert held.code == "held-failed"
    assert held.facts["error"]["en"].endswith(" K, not within 1 K of 100 K after 1 s")
    assert held.facts["error"]["it"].endswith(" K, non entro 1 K da 100 K dopo 1 s")
    assert rig.started == []  # the step's run waits
    assert [e.request.series["step"] for e in rig.queue.view().entries] == [1]
    waits.release()
    # a held queue leaves the controller to its set point: no safe state walks it away
    rig.instruments.wait_until(
        lambda v: round(rig.level()) == 100,
        what="the controller to stay at its set point",
    )


def test_a_stop_during_the_wait_holds_the_queue_and_starts_nothing(rig):
    rig.queue.add_series(
        Request(rig.read, {}),
        "temperature",
        "400",
        settle=FAST,
        controller="cryo:sample",
    )
    rig.queue.run()
    until(lambda: rig.queue.view().settling is not None, "the wait", RUNS_WAIT)
    assert rig.queue.stop()
    until(lambda: rig.queue.view().held is not None, "a hold", RUNS_WAIT)
    assert rig.queue.view().held.code == "held-stopped"
    assert rig.started == []


@pytest.mark.parametrize("press", ["stop", "clear"])
def test_the_set_point_stays_where_a_stop_or_a_clear_found_it(rig, press):
    waits = rig.instruments.waits
    channels = rig.instruments.live.channels
    channels.set_channel_limit("cryo", "sample", "max_rate", "600")  # 10 K a step
    waits.hold(waits.steps + 3)
    rig.queue.add_series(
        Request(rig.read, {}),
        "temperature",
        "400",
        settle=FAST,
        controller="cryo:sample",
    )
    rig.queue.run()
    waits.wait_for_steps(waits.hold_at)
    at = channels.outs()["cryo:sample"]
    getattr(rig.queue, press)()
    until(lambda: not rig.queue.view().on, "the queue off", RUNS_WAIT)
    waits.release()
    until(lambda: not rig.instruments.live.walks.walking("cryo:sample"), "no walk")
    assert channels.outs()["cryo:sample"] == at < 400
    assert rig.started == []


@pytest.mark.parametrize("why", ["refused", "zero"])
def test_a_walk_that_ends_short_holds_the_queue_at_once(rig, monkeypatch, why):
    waits, live = rig.instruments.waits, rig.instruments.live
    live.channels.set_channel_limit("cryo", "sample", "max_rate", "600")
    waits.hold(waits.steps + 3)
    rig.queue.add_series(
        Request(rig.read, {}),
        "temperature",
        "400",
        settle=FAST,
        controller="cryo:sample",
    )
    rig.queue.run()
    waits.wait_for_steps(waits.hold_at)
    if why == "zero":
        live.zeroing.zero()
    else:
        call = live.walks.call

        def refuse(a, role, method, *args):
            if method == "set_temperature":
                raise OSError("interlock")
            return call(a, role, method, *args)

        monkeypatch.setattr(live.walks, "call", refuse)
    waits.release()
    assert rig.held().facts["problems"][""]["code"] == "temperature-set"
    assert rig.started == []


@pytest.mark.parametrize("press", ["stop", "clear"])
def test_a_value_set_by_hand_during_the_wait_is_reached_after_all(rig, press):
    waits, live = rig.instruments.waits, rig.instruments.live
    live.channels.set_channel_limit("cryo", "sample", "max_rate", "600")
    waits.hold(waits.steps + 3)
    rig.queue.add_series(
        Request(rig.read, {}),
        "temperature",
        "400",
        settle=FAST,
        controller="cryo:sample",
    )
    rig.queue.run()
    waits.wait_for_steps(waits.hold_at)
    live.walks.set("cryo:sample", "310")
    getattr(rig.queue, press)()
    until(lambda: not rig.queue.view().on, "the queue off", RUNS_WAIT)
    waits.release()
    until(lambda: not live.walks.walking("cryo:sample"), "no walk")
    assert live.channels.outs()["cryo:sample"] == 310


@pytest.mark.parametrize(
    "way", ["remove", "move, clear", "remove series", "take", "repeat"]
)
def test_the_walk_ends_with_the_step_it_was_for(rig, way):
    waits, live = rig.instruments.waits, rig.instruments.live
    live.channels.set_channel_limit("cryo", "sample", "max_rate", "600")
    waits.hold(waits.steps + 3)
    settle = {**FAST, "timeout": "1"}
    request = Request(rig.read, {})
    rig.queue.add_series(
        request, "temperature", "400; 390", settle=settle, controller="cryo:sample"
    )
    rig.queue.run()
    assert rig.held().code == "held-failed"
    assert live.walks.walking("cryo:sample")
    first = rig.queue.view().entries[0]
    if way == "remove":
        rig.queue.remove(first.id)
    elif way == "take":  # Edit
        rig.queue.take(first.id)
    elif way == "repeat":  # as a series over the step itself
        rig.queue.repeat_series(
            [first.id], "temperature", "390", settle=settle, controller="cryo:sample"
        )
    elif way == "remove series":
        rig.queue.remove_series(first.request.series["id"])
    else:
        rig.queue.move(first.id, 1)
        assert live.walks.walking("cryo:sample")  # still lined up
        rig.queue.clear()
    waits.release()
    until(lambda: not live.walks.walking("cryo:sample"), "no walk")
    assert live.channels.outs()["cryo:sample"] < 390


def test_a_series_that_never_started_ends_no_walk(rig):
    waits, live = rig.instruments.waits, rig.instruments.live
    live.channels.set_channel_limit("cryo", "sample", "max_rate", "600")
    rig.queue.add_series(
        Request(rig.read, {}),
        "temperature",
        "310",
        settle=FAST,
        controller="cryo:sample",
    )
    waits.hold(waits.steps + 3)
    live.walks.set("cryo:sample", "310")  # by hand, to the same value
    rig.queue.clear()
    waits.release()
    until(lambda: not live.walks.walking("cryo:sample"), "no walk")
    assert live.channels.outs()["cryo:sample"] == 310


def test_a_clear_leaves_a_walk_set_by_hand_after_the_step_was_stopped(rig):
    waits, live = rig.instruments.waits, rig.instruments.live
    live.channels.set_channel_limit("cryo", "sample", "max_rate", "600")
    waits.hold(waits.steps + 3)
    rig.queue.add_series(
        Request(rig.read, {}),
        "temperature",
        "400",
        settle=FAST,
        controller="cryo:sample",
    )
    rig.queue.run()
    waits.wait_for_steps(waits.hold_at)
    rig.queue.stop()
    assert rig.held().code == "held-stopped"
    waits.release()
    until(lambda: not live.walks.walking("cryo:sample"), "the step's walk over")
    waits.hold(waits.steps + 3)
    live.walks.set("cryo:sample", "400")  # by hand, to the same value
    rig.queue.clear()
    assert live.walks.walking("cryo:sample")
    waits.release()
    until(lambda: not live.walks.walking("cryo:sample"), "no walk")
    assert live.channels.outs()["cryo:sample"] == 400


def test_the_dwell_counts_once_the_set_point_has_arrived(rig):
    """Within the tolerance but still on its way, the instruments would refuse the run."""
    waits, live = rig.instruments.waits, rig.instruments.live
    live.channels.set_channel_limit("cryo", "sample", "max_rate", "600")
    waits.hold(waits.steps + 3)
    settle = {**FAST, "tolerance": "200"}
    rig.queue.add_series(
        Request(rig.read, {}),
        "temperature",
        "400",
        settle=settle,
        controller="cryo:sample",
    )
    rig.queue.run()
    waits.wait_for_steps(waits.hold_at)
    told = []  # ten looks at the temperature, the dwell long over
    rig.queue._on_change = lambda: told.append(rig.queue.view().settling)
    until(lambda: len(told) > 10, "the wait to look again")
    assert rig.started == [] and rig.queue.view().held is None
    waits.release()
    rig.over()
    assert rig.queue.view().held is None and len(rig.started) == 1
    assert live.channels.outs()["cryo:sample"] == 400


def test_a_clear_after_the_time_limit_ends_the_walk_too(rig):
    waits, live = rig.instruments.waits, rig.instruments.live
    live.channels.set_channel_limit("cryo", "sample", "max_rate", "600")
    waits.hold(waits.steps + 3)
    settle = {**FAST, "timeout": "1"}
    rig.queue.add_series(
        Request(rig.read, {}),
        "temperature",
        "400",
        settle=settle,
        controller="cryo:sample",
    )
    rig.queue.run()
    assert rig.held().code == "held-failed"
    assert live.walks.walking("cryo:sample")  # Continue may still find it settled
    at = live.channels.outs()["cryo:sample"]
    rig.queue.clear()
    waits.release()
    until(lambda: not live.walks.walking("cryo:sample"), "no walk")
    assert live.channels.outs()["cryo:sample"] == at < 400


def test_every_run_of_a_step_is_measured_at_the_steps_temperature(rig):
    """The first run of the second step is taken out: the other still goes to 200 K."""
    at = []
    given = rig.control.rc.start
    rig.control.rc.start = lambda r: (
        at.append(rig.instruments.live.channels.outs()["cryo:sample"]),
        given(r),
    )[1]
    ids = [rig.queue.add(Request(rig.read, {})).id for _ in range(2)]
    rig.queue.repeat_series(
        ids, "temperature", "100; 200", settle=FAST, controller="cryo:sample"
    )
    rig.queue.remove(rig.queue.view().entries[2].id)
    rig.queue.run()
    rig.over()
    assert rig.queue.view().held is None
    named = [r.series["value"]["set"] for r in rig.started]
    assert named == [100, 100, 200] and at == named


def test_continue_waits_again_while_the_set_point_is_still_on_its_way(rig):
    waits, live = rig.instruments.waits, rig.instruments.live
    live.channels.set_channel_limit("cryo", "sample", "max_rate", "600")
    waits.hold(waits.steps + 3)
    settle = {**FAST, "timeout": "1"}
    rig.queue.add_series(
        Request(rig.read, {}),
        "temperature",
        "400",
        settle=settle,
        controller="cryo:sample",
    )
    rig.queue.run()
    assert rig.held().code == "held-failed"
    assert live.walks.walking("cryo:sample")
    rig.queue.proceed(rig.queue.view().hold)
    until(lambda: rig.queue.view().settling is not None, "the wait again")
    assert rig.queue.view().held is None and rig.started == []
    rig.queue.clear()
    waits.release()
    until(lambda: not live.walks.walking("cryo:sample"), "no walk")


def timed_out(rig, runs=1):
    """The step's time is over and its set point still walks."""
    waits, live = rig.instruments.waits, rig.instruments.live
    live.channels.set_channel_limit("cryo", "sample", "max_rate", "600")
    waits.hold(waits.steps + 3)
    ids = [rig.queue.add(Request(rig.read, {})).id for _ in range(runs)]
    settle = {**FAST, "timeout": "1"}
    rig.queue.repeat_series(
        ids, "temperature", "400", settle=settle, controller="cryo:sample"
    )
    rig.queue.run()
    assert rig.held().code == "held-failed"
    assert live.walks.walking("cryo:sample")
    return waits, live


@pytest.mark.parametrize("value", ["310", "400"])
def test_continue_does_not_take_over_a_set_point_walked_by_hand(rig, value):
    waits, live = timed_out(rig)
    live.walks.set("cryo:sample", value)
    by_hand, hold = live.walks.asked("cryo:sample"), rig.queue.view().hold
    rig.queue.proceed(hold)
    until(lambda: rig.queue.view().hold != hold and rig.queue.view().held, "an answer")
    assert rig.queue.view().held.code == "held-refused"
    assert live.walks.asked("cryo:sample") == by_hand
    rig.queue.clear()
    waits.release()
    until(lambda: not live.walks.walking("cryo:sample"), "no walk")
    assert live.channels.outs()["cryo:sample"] == float(value)


def test_continue_waits_again_with_another_run_of_the_step_first(rig):
    waits, live = timed_out(rig, runs=2)
    rig.queue.move(rig.queue.view().entries[0].id, 1)
    rig.queue.proceed(rig.queue.view().hold)
    until(lambda: rig.queue.view().settling is not None, "the wait again")
    rig.queue.clear()
    waits.release()


@pytest.mark.parametrize("between", ["nothing", "set by hand", "connected again"])
def test_a_later_run_of_a_step_dwells_again_only_if_something_came_between(
    rig, monkeypatch, between
):
    """Away and back by hand at a hold point (another sample put in) is a new dwell."""
    live, there = rig.instruments.live, []
    real = rig.queue._hold_temperature
    monkeypatch.setattr(
        rig.queue,
        "_hold_temperature",
        lambda series, held: (there.append(held), real(series, held))[1],
    )
    if between != "connected again":  # as in the window: only the wait itself binds it
        live.channels.bind_scope("", {}, ())
    request = Request(rig.read, {}, roles={"controller": Pick("cryo:sample")})
    ids = [rig.queue.add(request).id for _ in range(2)]
    settle = {**FAST, "dwell": "2"}
    rig.queue.repeat_series(
        ids, "temperature", "100", settle=settle, controller="cryo:sample"
    )
    rig.queue.add_hold(rig.queue.view().entries[1].id)
    rig.queue.run()
    assert rig.held().code == "held-point"
    if between == "connected again":
        live.connections.disconnect("cryo")
        rig.instruments.wait_until(
            lambda v: rig.instruments.role("controller").readings[0].value is None,
            what="no reading",
        )
        live.connections.connect("cryo")
        rig.instruments.connected("cryo")
    for value in ("300", "100") if between == "set by hand" else ():
        live.walks.set("cryo:sample", value)
        until(lambda: not live.walks.walking("cryo:sample"), f"at {value}")
    began = time.monotonic()
    rig.queue.proceed(rig.queue.view().hold)
    until(
        lambda: len(rig.started) == 2 or rig.queue.view().held,
        "the second run",
        RUNS_WAIT,
    )
    assert rig.queue.view().held is None  # it says why the run did not start
    assert (time.monotonic() - began >= 2) is (between != "nothing")
    assert there == [False, between == "nothing"]


def waits_still(rig):
    return [e.request.series["step"] for e in rig.queue.view().entries] == [1]


def test_no_set_point_is_sent_under_a_disconnect_on_its_way(rig, monkeypatch):
    instruments = rig.instruments.live.connections.instruments
    real = instruments.disconnect
    entered, let_go = threading.Event(), threading.Event()

    def held(name):
        entered.set()
        assert let_go.wait(WAIT)
        real(name)

    monkeypatch.setattr(instruments, "disconnect", held)
    rig.queue.add_series(
        Request(rig.read, {}),
        "temperature",
        "100",
        settle=FAST,
        controller="cryo:sample",
    )
    before = rig.level()
    assert rig.instruments.role("controller").can_set
    rig.instruments.live.connections.disconnect("cryo")
    assert not rig.instruments.role("controller").can_set  # said at once
    assert entered.wait(WAIT)
    rig.queue.run()
    held = rig.held()
    assert held.code == "held-refused"
    assert held.facts["problems"][""]["code"] == "not-connected"
    assert rig.started == [] and waits_still(rig)
    assert rig.kept() is None
    assert round(rig.level()) == round(before)  # the controller was not moved
    let_go.set()


@pytest.mark.parametrize("way", ["disconnect", "killed"])
def test_a_controller_lost_during_the_dwell_holds_at_once_and_continue_goes_on(
    rig, way
):
    # the dwell ends well before the timeout: only the loss can hold it
    settle = {**FAST, "dwell": "3", "timeout": "600"}
    connections = rig.instruments.live.connections
    rig.queue.add_series(
        Request(rig.read, {}),
        "temperature",
        "100",
        settle=settle,
        controller="cryo:sample",
    )
    rig.queue.run()
    rig.instruments.wait_until(
        lambda v: (
            rig.queue.view().settling is not None
            and not rig.instruments.live.walks.walking("controller")
            and round(rig.level()) == 100
        ),
        what="the set point reached",
    )
    if way == "disconnect":
        connections.disconnect("cryo")
    else:
        kill(rig.instruments.live.pids()[0])
    held = rig.held()
    assert held.facts["problems"][""]["code"] == "temperature-lost"
    assert rig.started == [] and waits_still(rig)
    connections.connect("cryo")
    rig.instruments.wait_until(
        lambda v: rig.instruments.role("controller").can_set, what="the controller"
    )
    rig.queue.proceed(rig.queue.view().hold)
    rig.over()
    assert len(rig.started) == 1


def test_the_controller_cannot_be_disconnected_while_it_walks_to_the_step(
    make_rig, tmp_path, monkeypatch, token
):
    monkeypatch.setitem(COLD, "max_rate", 60.0)  # 1 K a second: still walking below
    rig = Rig(make_rig, tmp_path, monkeypatch)
    try:
        rig.queue.add_series(
            Request(rig.read, {}),
            "temperature",
            "100",
            settle=FAST,
            controller="cryo:sample",
        )
        rig.queue.run()
        rig.instruments.wait_until(
            lambda v: rig.instruments.live.walks.walking("controller"),
            what="the walk",
        )
        with pytest.raises(Refused):
            rig.instruments.live.connections.disconnect("cryo")
        assert rig.queue.stop()
        rig.held()
        assert rig.started == [] and waits_still(rig)
    finally:
        rig.queue.close()
        rig.control.rc.close()


def test_a_set_point_typed_during_the_dwell_holds_the_queue(rig):
    """Within the tolerance still, but on its way elsewhere: the run would carry a wrong label."""
    settle = {"tolerance": "400", "dwell": "30", "timeout": "60"}
    rig.queue.add_series(
        Request(rig.read, {}),
        "temperature",
        "100",
        settle=settle,
        controller="cryo:sample",
    )
    rig.queue.run()
    walks = rig.instruments.live.walks
    until(lambda: rig.queue.view().settling is not None, "the wait")
    until(lambda: not walks.walking("cryo:sample"), "the set point there")
    walks.set("cryo:sample", "300")
    held = rig.held()
    assert held.facts["problems"][""]["code"] == "temperature-set"
    assert rig.started == [] and waits_still(rig)
    until(lambda: not walks.walking("cryo:sample"), "the hand's walk over")
    assert rig.instruments.live.channels.outs()["cryo:sample"] == 300


@pytest.mark.parametrize("value", [float("nan"), float("inf")])
def test_a_reading_that_is_no_number_never_starts_the_run(rig, monkeypatch, value):
    """A sensor taken out: many controllers answer with a number that is none."""
    walks = rig.instruments.live.walks
    real = walks.call
    monkeypatch.setattr(
        walks,
        "call",
        lambda a, role, method, *more: (
            value if method == "read_temperature" else real(a, role, method, *more)
        ),
    )
    settle = {**FAST, "timeout": "2"}
    rig.queue.add_series(
        Request(rig.read, {}),
        "temperature",
        "100",
        settle=settle,
        controller="cryo:sample",
    )
    rig.queue.run()
    assert rig.held().code == "held-failed"
    assert rig.started == [] and rig.level() is None


def test_the_channels_own_stop_during_the_wait_holds_the_queue(rig):
    waits, live = rig.instruments.waits, rig.instruments.live
    live.channels.set_channel_limit("cryo", "sample", "max_rate", "600")
    waits.hold(waits.steps + 3)
    settle = {**FAST, "timeout": "600"}
    rig.queue.add_series(
        Request(rig.read, {}),
        "temperature",
        "400",
        settle=settle,
        controller="cryo:sample",
    )
    rig.queue.run()
    waits.wait_for_steps(waits.hold_at)
    live.walks.stop("cryo:sample")
    waits.release()
    held = rig.held()
    assert held.facts["problems"][""]["code"] == "temperature-set"
    assert rig.started == [] and waits_still(rig)


@pytest.mark.parametrize("name", ["Cryo", "cold"])
@pytest.mark.parametrize("when", ["waiting", "held"])
def test_a_step_follows_its_controller_renamed(rig, name, when):
    """As the roles do: the old name stays an alias."""
    live = rig.instruments.live
    settle = {**FAST, "tolerance": "0" if when == "held" else "1", "timeout": "1"}
    rig.queue.add_series(
        Request(rig.read, {}),
        "temperature",
        "100",
        settle=settle,
        controller="cryo:sample",
    )
    if when == "held":
        rig.queue.run()
        assert rig.held().code == "held-failed"
        until(lambda: not live.walks.walking("cryo:sample"), "no walk")
    live.connections.rename_instrument("cryo", name)
    rig.instruments.connected(name)
    if when == "waiting":
        rig.queue.run()
        rig.over()
        assert rig.queue.view().held is None, rig.queue.view().held
        assert [x.state for x in rig.control.spy.given] == [RunState.DONE]
    else:
        hold = rig.queue.view().hold
        rig.queue.proceed(hold)
        until(lambda: rig.queue.view().hold != hold, "the wait again", RUNS_WAIT)
        assert rig.held().code == "held-failed"  # it was set and read again


def test_renaming_the_controller_in_the_dwell_is_not_setting_it(rig):
    settle = {**FAST, "tolerance": "1", "dwell": "2", "timeout": "60"}
    rig.queue.add_series(
        Request(rig.read, {}),
        "temperature",
        "100",
        settle=settle,
        controller="cryo:sample",
    )
    rig.queue.run()
    live = rig.instruments.live
    until(lambda: live.walks.asked("cryo:sample")[0], "the set point sent", RUNS_WAIT)
    until(lambda: not live.walks.walking("cryo:sample"), "arrived", RUNS_WAIT)
    live.connections.rename_instrument("cryo", "cold")
    rig.over()
    assert rig.queue.view().held is None, rig.queue.view().held
    assert [x.state for x in rig.control.spy.given] == [RunState.DONE]


def test_a_waiting_run_is_held_when_its_instrument_is_replaced(rig):
    approved = {"cryo": ("sim-cryostat", "CRYO::0")}  # what Confirm saw
    rig.queue.add(Request(rig.read, {}, made_on=approved))
    rig.instruments.live.connections.set_address("cryo", "CRYO::1")
    rig.queue.run()
    held = rig.held()
    codes = [b["code"] for b in held.facts["blockers"]]
    assert held.code == "held-refused" and "instrument-replaced" in codes, held
    assert rig.started == []


def test_a_run_stays_held_after_the_new_instrument_is_confirmed(rig):
    old = {"cryo": ("sim-cryostat", "CRYO::0")}
    rig.queue.add(Request(rig.read, {}, made_on=old))
    rig.instruments.live.connections.set_address("cryo", "CRYO::1")
    # a run confirmed on the new one is a new entry; the old one keeps its record
    new = {"cryo": ("sim-cryostat", "CRYO::1")}
    rig.queue.add(Request(rig.read, {}, made_on=new))
    rig.queue.run()
    codes = [b["code"] for b in rig.held().facts["blockers"]]
    assert "instrument-replaced" in codes and rig.started == []


def test_a_queued_series_does_not_drive_a_replaced_controller(rig, monkeypatch):
    heard = []
    monkeypatch.setattr(rig.control.rc, "set_temperature", lambda *a: heard.append(a))
    now = rig.instruments.live.channels.defined()
    made_on = {name: (item.driver, item.address) for name, item in now.items()}
    rig.queue.add_series(
        Request(rig.read, {}),
        "temperature",
        "100",
        settle=FAST,
        controller="cryo:sample",
        made_on=made_on,
    )
    rig.instruments.live.connections.set_address("cryo", "CRYO::1")
    rig.queue.run()
    codes = [b["code"] for b in rig.held().facts["blockers"]]
    assert "instrument-replaced" in codes and heard == []


def test_a_channel_the_record_says_nothing_of_holds_the_run(rig):
    picks = {"controller": Pick("cryo:sample")}
    rig.queue.add(Request(rig.read, {}, roles=picks, made_on={}))
    rig.queue.run()
    codes = [b["code"] for b in rig.held().facts["blockers"]]
    assert "connections-unconfirmed" in codes and rig.started == []


def record_of(rig, *names):
    now = rig.instruments.live.channels.defined()
    return {n: (now[n].driver, now[n].address) for n in names}


def test_a_controller_replaced_while_the_summary_is_asked_again_is_not_driven(
    rig, monkeypatch
):
    """The check of the entry's turn has passed: the plugin's `confirm` is slow, and the
    address changes meanwhile. The record is checked again where the set point is sent."""
    live = rig.instruments.live
    armed = []

    def confirm(request):
        if armed:
            armed.clear()
            live.connections.set_address("cryo", "CRYO::1")
            rig.instruments.wait_until(
                lambda v: rig.instruments.instrument_view("cryo").state != "connected",
                what="the old device left",
            )
            rig.instruments.connected("cryo")
        return ("sweep 100 K",)

    monkeypatch.setattr(rig.queue, "_confirm", confirm)
    driven = []
    real = rig.instruments.live.walks.set

    def heard(channel, *args, **kwargs):
        asked = real(channel, *args, **kwargs)
        driven.append(channel)
        return asked

    monkeypatch.setattr(live.walks, "set", heard)
    rig.queue.add_series(
        Request(rig.read, {}),
        "temperature",
        "100",
        settle=FAST,
        controller="cryo:sample",
        made_on=record_of(rig, "cryo"),
    )
    armed.append(True)
    rig.queue.run()
    codes = [b["code"] for b in rig.held().facts["blockers"]]
    assert not armed and codes == ["instrument-replaced"]
    assert driven == [] and rig.started == []


def test_a_series_repeated_on_another_controller_forgets_the_old_one(rig):
    live = rig.instruments.live
    live.connections.add_instrument("cryo2", "sim-cryostat", "CRYO::2")
    live.connections.set_limit("cryo2", "sample", "max_temperature", 400.0)
    live.connections.set_limit("cryo2", "sample", "max_rate", 6000.0)
    live.connections.connect("cryo2")
    rig.instruments.connected("cryo2")
    (first,) = rig.queue.add_series(
        Request(rig.read, {}, roles={}),
        "temperature",
        "100",
        settle=FAST,
        controller="cryo:sample",
        made_on=record_of(rig, "cryo"),
    )
    (again,) = rig.queue.repeat_series(
        [first.id],
        "temperature",
        "150",
        settle=FAST,
        controller="cryo2:sample",
        made_on=record_of(rig, "cryo2"),
    )
    assert set(again.request.made_on) == {"cryo2"}
