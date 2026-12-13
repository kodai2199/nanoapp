"""The fake of the run controller, the queue and the experiments list (M6 step 8b part 3): every state
builds, is a view the core could produce, feeds the real bridges without a refusal and says in their
properties what its name promises."""

from typing import Any

import pytest

from tools.fakes import bench as bench_fake
from tools.fakes import run as run_fake
from tests.bridges_support import enter_project, until
from tests.queue_support import QueueSet

pytest_plugins = ("tests.bridges_support", "tests.run_support", "tests.queue_support")

PROMISED = (
    "none list preparing form lockin-form confirm-form form-wrong form-blocked form-away starting running "
    "running-noprogress paused stopping making-safe done stopped failed notsafe lost awake nosave "
    "queue queue-holds queue-idle queue-held-stopped queue-held-failed queue-held-refused "
    "queue-held-notsafe queue-held-point leaving-run leaving-queue leaving-stopping leaving-stuck "
    "done-kept queue-confirm leaving-kept family curves map map-symmetric"
).split()
GOING = ("starting", "running", "paused", "stopping", "making safe")
FINAL = ("done", "stopped", "failed")

# name: (the run's state, points drawn in each plot)
RUNS: dict[str, tuple[str, int]] = {
    **{name: ("idle", 0) for name in "none list preparing form form-wrong".split()},
    **{
        name: ("idle", 0)
        for name in "form-blocked form-away queue-idle lockin-form confirm-form".split()
    },
    "starting": ("starting", 0),
    "running": ("running", 47),
    "running-noprogress": ("running", 47),
    "paused": ("paused", 47),
    "stopping": ("stopping", 47),
    "making-safe": ("making safe", 47),
    "done": ("done", 81),
    "stopped": ("stopped", 47),
    "failed": ("failed", 47),
    "notsafe": ("failed", 46),
    "lost": ("failed", 46),
    "awake": ("running", 47),
    "nosave": ("failed", 47),
    "queue": ("running", 47),
    "queue-holds": ("running", 47),
    "queue-held-stopped": ("stopped", 47),
    "queue-held-failed": ("failed", 47),
    "queue-held-refused": ("done", 81),
    "queue-held-notsafe": ("failed", 46),
    "queue-held-point": ("done", 81),
    "leaving-run": ("running", 47),
    "leaving-queue": ("idle", 0),
    "leaving-stopping": ("stopping", 47),
    "leaving-stuck": ("stopping", 47),
    "done-kept": ("done", 81),
    "queue-confirm": ("idle", 0),
    "leaving-kept": ("idle", 0),
    "family": ("running", 130),
    "curves": ("done", 81),
    "map": ("running", 231),
    "map-symmetric": ("running", 231),
}
HELD = {
    "queue-held-stopped": "held-stopped",
    "queue-held-failed": "held-failed",
    "queue-held-refused": "held-refused",
    "queue-held-notsafe": "held-not-safe",
    "queue-held-point": "held-point",
}


def test_every_state_the_spec_names_is_there() -> None:
    assert sorted(run_fake.STATES) == sorted(PROMISED)
    assert sorted(RUNS) == sorted(PROMISED)


@pytest.mark.parametrize("name", PROMISED)
def test_a_state_is_a_view_the_core_could_produce(name: str) -> None:
    scene = run_fake.STATES[name]()
    view, queue = scene.view, scene.queue
    assert scene.bench in bench_fake.STATES
    assert view.busy == (view.state in GOING)
    assert (view.state == "idle") == (view.started is None)
    assert (view.state in FINAL) == (view.safe is not None)
    assert len(scene.points) == view.points
    assert all(o.ref != "" and (o.problem or o.version) for o in scene.offers)
    if view.state != "idle":
        assert view.experiment in [o.ref for o in scene.offers]
    if view.state in ("done", "stopped") or name == "nosave":
        assert view.error is None or name == "nosave"
    if view.safe is False:
        assert view.not_safe
    if queue.on:
        assert queue.position is not None and queue.total is not None
        assert queue.total == queue.position + queue.waiting
    else:
        assert queue.position is None and queue.total is None and queue.held is None
    if queue.held is not None:
        assert queue.held.code == HELD[name]
    # While a run goes the core offers its experiment as run-active, and nothing else.
    going = [o for o in scene.offers if o.ref == view.experiment and o.blockers]
    assert bool(going) == (view.busy or bool(going))


# The bridges on each state.


def open_project(qs: QueueSet, seams: run_fake.Seams) -> None:
    """Enter a project on the fake bench, wait for the fake control, the offers and the queue, and open
    the state's experiment (what `tests.queue_support.ready` does for the test fakes)."""
    enter_project(qs.rs.base, "g")
    experiments = qs.rs.experiments
    until(
        lambda: qs.rs.base.bench.active and seams.controls, what="the bench and control"
    )
    until(
        lambda: (
            not experiments.loading
            and len(experiments.offers) == len(seams.scene.offers)
        ),
        what="the offers",
    )
    until(lambda: qs.queue._hub.queue is not None, what="the queue")
    if seams.opened:
        experiments.open(seams.opened)
        until(lambda: qs.rs.run.folderName, what="the first check")


def collect(signal: Any, into: list[tuple[Any, ...]]) -> None:
    signal.connect(lambda *args: into.append(args))


@pytest.mark.parametrize("name", PROMISED)
def test_the_bridges_say_what_the_state_promises(
    name: str, real_queue_set: QueueSet
) -> None:
    qs = real_queue_set
    seams = run_fake.seams(name)
    scene = seams.scene
    qs.rs.base.context.control_factory = seams.control_factory
    qs.rs.base.context.queue_factory = seams.queue_factory
    refusals: list[tuple[Any, ...]] = []
    for bridge in (qs.rs.experiments, qs.rs.run, qs.queue):
        collect(bridge.refusedProblem, refusals)
    open_project(qs, seams)
    seams.replay()
    run, queue, experiments = qs.rs.run, qs.queue, qs.rs.experiments
    state, drawn = RUNS[name]
    view, held = scene.view, scene.queue

    until(lambda: run.view["state"] == state, what=f"the run to say {state}")
    until(lambda: run.log.rowCount() == len(scene.log), what="the log lines")
    counts = (
        [41, drawn] if name == "family" else [drawn, drawn]
    )  # a family: its first curve
    if drawn:
        until(
            lambda: (
                [
                    p["feed"].count if p["kind"] == "lines" else p["feed"].filled
                    for p in run.plots
                ]
                == counts
            ),
            what="the points",
        )
    until(
        lambda: queue.waiting == held.waiting and queue.on == held.on,
        what="the queue",
    )
    assert refusals == []
    assert [o["ref"] for o in experiments.offers] == [o.ref for o in scene.offers]
    assert run.view["busy"] == view.busy and run.view["points"] == view.points
    assert len(run.plots) == (len(counts) if drawn or state == "starting" else 0)
    assert run.log.rowCount() == len(scene.log)
    assert queue.total == (held.total or 0) and queue.position == (held.position or 0)
    assert queue.holdAfter == held.hold_after
    assert queue.held.get("code", "") == HELD.get(name, "")
    first = next((e.id for e in held.entries if e.kind == "run"), None)
    assert [e["next"] for e in queue.entries] == [e.id == first for e in held.entries]
    assert qs.queue._hub.control is not None and seams.controls
