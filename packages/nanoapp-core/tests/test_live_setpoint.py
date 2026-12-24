"""A set point the controller holds, far from the sample's temperature: whatever happened
since it was set, a hand set starts from it, one step at a time. Judged on the commands
sent, on a real worker with the simulated cryostat (its sample stays near 300 K)."""

import pytest
from nanoapp_core import instrument_files
from nanoapp_core.runner import Pick
from nanoapp_sdk.spec import RoleSpec
from nanoapp_sdk.wire import RemoteError, RunBegin

from core_support.lend import until
from core_support.live import finished, project
from core_support.rolenames import bind_roles
from core_support.runcontrol_rig import Request

ROLE = "cryo:sample"
COLD = {"max_temperature": 400.0, "max_rate": 600.0}  # 10 K a step, one a second


class Bench:
    def __init__(self, rig, monkeypatch):
        self.rig, self.live, self.walks = rig, rig.live, rig.live.walks
        self.agent = self.walks.agents["cryo"]
        self.sent, self.fail = [], None  # `fail`: the method whose next call raises
        self.call = self.walks.call
        monkeypatch.setattr(self.walks, "call", self._noting)

    def _noting(self, a, role, method, *args):
        if method == self.fail:
            raise OSError("no reply")
        if method == "set_temperature":
            self.sent.append(args[0])
        return self.call(a, role, method, *args)

    def set(self, kelvin):
        """Type a set point; the commands it sent."""
        self.sent.clear()
        self.walks.set("controller", str(kelvin))
        finished(self.rig, "controller")
        return list(self.sent)

    def outside(self, kelvin):
        """The controller's set point moves and nobody tells the app."""
        self.call(self.agent, ROLE, "set_temperature", kelvin)

    def new_run(self, change):
        """`change`, then wait for the instruments run that follows it."""
        first = self.agent.run_id
        change()
        until(
            lambda: (
                self.rig.waits.tick()
                or (self.agent.run_id not in (None, first) and self.agent.bindings)
            ),
            "a new run",
        )

    def borrow(self, picks, role, kind, end):
        """Lend what `picks` says as a run does, and end the loan with `end`."""
        self.live.channels.bind_scope(
            "y#run", {role: picks}, [RoleSpec(role, kind, ())]
        )
        loan = self.live.loans.lend([picks], scope="y#run")
        self.new_run(lambda: end(loan))


@pytest.fixture
def bench(make_rig, monkeypatch):
    cryostat = instrument_files.Instrument(
        "cryo", "sim-cryostat", "CRYO::100000", {}, {}, check_every=0.0
    )
    rig = make_rig(
        instruments=[cryostat], roles=project(controller=(ROLE, COLD)), simulated=True
    ).open()
    rig.connected("cryo")
    bench = Bench(rig, monkeypatch)
    until(lambda: bench.agent.bindings, "the instruments run")
    bench.set(350)
    return bench


def limit(bench, monkeypatch):
    bench.new_run(
        lambda: bench.live.channels.set_limit("controller", "max_temperature", "390")
    )


def busy(bench, monkeypatch):
    instruments = bench.live.connections.instruments
    ask, refusals = instruments.ask, []

    def refusing(name, message, *args, **kwargs):
        if isinstance(message, RunBegin) and not refusals:
            refusals.append(name)
            raise RemoteError("Busy", "run 'x' has not ended; one run at a time")
        return ask(name, message, *args, **kwargs)

    monkeypatch.setattr(instruments, "ask", refusing)
    limit(bench, monkeypatch)
    assert refusals


def pause(bench, monkeypatch):
    assert bench.live.loans.pause_live().wait(10)
    bench.new_run(bench.live.loans.resume_live)


def failed_set(bench, monkeypatch):
    bench.fail = "set_temperature"
    assert bench.set(340) == []
    bench.fail = None


def failed_set_and_pause(bench, monkeypatch):
    failed_set(bench, monkeypatch)
    pause(bench, monkeypatch)


def closed_page(bench, monkeypatch):
    bench.live.channels.unbind_scope("")
    until(lambda: bench.rig.waits.tick() or bench.agent.run_id is None, "the run's end")
    bench.new_run(lambda: bind_roles(bench.live, {"controller": ROLE}))


def moved_by_a_run_never_heard_of_again(bench, monkeypatch):
    bench.set(340)
    bench.outside(350.0)
    bench.borrow(
        ROLE,
        "gate",
        "TemperatureController",
        lambda loan: bench.live.loans.reclaim("the run did not end"),
    )


def moved_by_a_run_not_known_safe(bench, monkeypatch):
    bench.set(340)
    bench.outside(350.0)
    bench.borrow(
        ROLE,
        "gate",
        "TemperatureController",
        lambda loan: loan.give_back(None, not_safe_unknown=["cryo"]),
    )


def moved_by_raw_commands(bench, monkeypatch):
    bench.set(340)
    bench.outside(350.0)
    bench.borrow("cryo", "raw", "Raw", lambda loan: loan.give_back(None))


def moved_with_the_page_closed(bench, monkeypatch):
    bench.set(340)
    bench.outside(350.0)
    closed_page(bench, monkeypatch)


EVENTS = [
    limit,
    busy,
    pause,
    failed_set,
    failed_set_and_pause,
    closed_page,
    moved_by_a_run_never_heard_of_again,
    moved_by_a_run_not_known_safe,
    moved_by_raw_commands,
    moved_with_the_page_closed,
]


def judge(sent, start, target):
    steps = [start, *sent]
    assert sent and sent[-1] == target, steps
    assert all(abs(b - a) <= 10.0 + 1e-9 for a, b in zip(steps, steps[1:])), steps
    assert steps == sorted(steps, reverse=True), steps


@pytest.mark.parametrize("event", EVENTS, ids=lambda event: event.__name__)
def test_a_hand_set_starts_from_the_controllers_set_point(bench, monkeypatch, event):
    event(bench, monkeypatch)
    judge(bench.set(325), 350.0, 325.0)


def test_a_run_that_only_reads_leaves_the_set_point_alone(bench, control):
    bundle = control(bench.rig)
    bench.new_run(
        lambda: (
            bundle.rc.start(
                Request(
                    "reads:reads:read", {}, name="r", roles={"controller": Pick(ROLE)}
                )
            ),
            bundle.rc.wait(40),
        )
    )
    assert bench.rig.role("controller").output == 350.0
    judge(bench.set(325), 350.0, 325.0)


def test_a_controller_connected_again_is_asked(bench):
    """It started again, at 300 K."""
    connections = bench.live.connections
    connections.disconnect("cryo")
    until(lambda: bench.agent.ops == 0, "disconnected")
    bench.new_run(lambda: connections.connect("cryo"))
    judge(bench.set(285), 300.0, 285.0)


def test_a_set_point_that_cannot_be_read_sends_nothing(bench, monkeypatch):
    pause(bench, monkeypatch)
    bench.fail = "_look"
    assert bench.set(325) == []
    assert [p.code for p in bench.rig.view().problems] == ["set-failed"]


@pytest.mark.parametrize("known", ["set_before", "read"])
def test_a_set_point_equal_to_the_answer_is_sent(bench, monkeypatch, known):
    """With the loop off the answer is the measured temperature: the set turns it on."""
    if known == "read":
        moved_with_the_page_closed(bench, monkeypatch)
    assert bench.set(350) == [350.0]


def test_stop_leaves_the_set_point_where_the_walk_was(bench, monkeypatch):
    """0 K is no safe state: a Stop that walked there would cool the cryostat."""
    noting = bench.walks.call

    def pressing(a, role, method, *args):
        value = noting(a, role, method, *args)
        if method == "set_temperature" and len(bench.sent) == 2:
            bench.walks.stop("controller")
        return value

    monkeypatch.setattr(bench.walks, "call", pressing)
    assert bench.set(300) == [340.0, 330.0]
    assert bench.rig.role("controller").output == 330.0
    bench.sent.clear()
    bench.walks.stop("controller")  # nothing walks: nothing is done
    assert not bench.walks.walking("controller") and bench.sent == []
