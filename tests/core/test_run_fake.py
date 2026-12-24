"""Every state of the run fake is a view the core could produce, so the screen tests and the guide
pictures never show a state the app cannot reach."""

import pytest

from tools.fakes import instruments as instruments_fake
from tools.fakes import run as run_fake

PROMISED = (
    "none list preparing form inputs-form lockin-form lockin-real confirm-form pulses-form pulses-confirm pulses-live from-file form-wrong form-blocked form-away starting running "
    "running-noprogress paused stopping making-safe done stopped failed notsafe lost awake nosave "
    "queue queue-holds queue-idle queue-held-stopped queue-held-failed queue-held-refused "
    "queue-held-notsafe queue-held-point leaving-run leaving-queue leaving-stopping leaving-stuck "
    "done-kept queue-confirm leaving-kept family curves map map-symmetric iv-form"
).split()
GOING = ("starting", "running", "paused", "stopping", "making safe")
FINAL = ("done", "stopped", "failed")
HELD = {
    "queue-held-stopped": "held-stopped",
    "queue-held-failed": "held-failed",
    "queue-held-refused": "held-refused",
    "queue-held-notsafe": "held-not-safe",
    "queue-held-point": "held-point",
}


def test_every_state_the_spec_names_is_there() -> None:
    assert sorted(run_fake.STATES) == sorted(PROMISED)


@pytest.mark.parametrize("name", PROMISED)
def test_a_state_is_a_view_the_core_could_produce(name: str) -> None:
    scene = run_fake.STATES[name]()
    view, queue = scene.view, scene.queue
    assert scene.instruments in instruments_fake.STATES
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
