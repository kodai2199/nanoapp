"""A queued run keeps the description it was added under: its numbers are read,
and start, only under those names, types and units."""

from dataclasses import replace

import pytest

from core_support.queue_requests import Control, hold, lockin_sweep_spec, request
from nanoapp_core.errors import RunRefused
from nanoapp_core.runqueue import RunQueue
from nanoapp_sdk.problem import Problem


class Changing(Control):
    """A control whose plugin is edited under the queue: `now` is what it says today."""

    def __init__(self):
        super().__init__()
        self.now = lockin_sweep_spec()

    def spec(self, ref):
        return self.now

    def check(self, request):
        """As `RunControl.check` says it: the numbers would be read otherwise now."""
        converted, problems, blockers = super().check(request)
        now, then = self.now, request.described
        if then and then.moved(request, now.parameters, now.roles):
            blockers = (Problem("form-outdated"), *blockers)
        return converted, problems, blockers


@pytest.fixture
def queued():
    control = Changing()
    queue = RunQueue(control)
    yield control, queue
    queue.close()


def moved(spec, name: str, **change):
    return tuple(replace(s, **change) if s.name == name else s for s in spec)


def edit(control, *, parameters=None, settings=None):
    spec = control.now
    if parameters is not None:
        spec = replace(spec, parameters=parameters(spec.parameters))
    if settings is not None:
        roles = tuple(
            replace(r, settings=settings(r.settings)) if r.name == "sources" else r
            for r in spec.roles
        )
        spec = replace(spec, roles=roles)
    control.now = spec


def one(**values):
    asked = request("fixed", **values)
    asked.roles["sources"][0].settings["value"] = 500.0
    return asked


@pytest.mark.parametrize(
    "change",
    [
        {"parameters": lambda p: moved(p, "tau", unit="ms")},
        {"parameters": lambda p: moved(p, "tau", type="int")},
        {"parameters": lambda p: tuple(s for s in p if s.name != "tau")},
        {"settings": lambda p: moved(p, "value", unit="mV")},
    ],
)
def test_a_run_whose_numbers_would_be_read_otherwise_holds(queued, change):
    control, queue = queued
    queue.add(one(tau=0.5))
    edit(control, **change)
    queue.run()
    held = hold(problems={"": Problem("entry-changed")})
    assert queue.view().held == held and control.started == []
    queue.proceed(queue.view().hold)
    assert queue.view().held == held and control.started == []


def test_a_plugin_changed_in_other_ways_still_runs(queued):
    control, queue = queued
    queue.add(one(tau=0.5))
    new = replace(control.now.parameters[0], name="gain", default=1.0)
    edit(control, parameters=lambda p: (*moved(p, "tau", label="T"), new))
    queue.run()
    assert queue.view().held is None and len(control.started) == 1


@pytest.mark.parametrize("again", ["taken back", "repeated"])
def test_the_description_stays_the_one_of_the_add(queued, again):
    """An entry put back, or repeated as a series, is not stamped with today's."""
    control, queue = queued
    entry = queue.add(one(tau=0.5))
    edit(control, parameters=lambda p: moved(p, "tau", unit="ms"))
    if again == "repeated":
        assert [n for n in queue.shared_targets([entry.id]) if n == "tau"]
        with pytest.raises(RunRefused):  # a series is new: refused, the entry stays
            queue.repeat_series([entry.id], "tau", "1, 2")
    else:
        queue.add(queue.take(entry.id), back=True)
    held = queue.view().entries[0].request.described.parameters
    assert next(s.unit for s in held if s.name == "tau") == "s"
    queue.run()
    assert control.started == []
