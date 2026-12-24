"""What the run queue tests share: a stand-in for the run control, and the offers it gives."""

import threading
from pathlib import Path
from types import SimpleNamespace
from nanoapp_core.experiments import Offer, check_parameters
from tests.harness.entries import experiment_entry

from nanoapp_core.runcontrol import Request
from nanoapp_core.runstate import RunState, RunResult
from nanoapp_sdk.problem import Problem
from nanoapp_sdk.spec import ParamSpec

SWEEP = "p:sweep"


OTHER = "p:other"


PARAMETERS = {
    SWEEP: (
        ParamSpec.from_data(
            {"name": "start", "type": "float", "default": 0.0, "unit": "V"}
        ),
        ParamSpec.from_data(
            {"name": "stop", "type": "float", "default": 2.0, "unit": "V"}
        ),
        ParamSpec.from_data(
            {"name": "step", "type": "float", "default": 0.5, "unit": "V", "min": 0.001}
        ),
        ParamSpec.from_data(
            {
                "name": "vds",
                "type": "float",
                "default": 0.1,
                "unit": "V",
                "min": -1,
                "max": 1,
            }
        ),
        ParamSpec.from_data(
            {"name": "points", "type": "int", "default": 5, "min": 1, "max": 100}
        ),
        ParamSpec.from_data(
            {"name": "mode", "type": "str", "default": "a", "choices": ["a", "b"]}
        ),
    ),
    OTHER: (
        ParamSpec.from_data(
            {"name": "gate", "type": "float", "default": 0.0, "unit": "V"}
        ),
    ),
}


IN_NAME = {SWEEP: ("vds",), OTHER: ()}


TITLES = {SWEEP: "Sweep", OTHER: "Other"}


def offer(ref):
    return Offer(
        ref=ref,
        name=TITLES[ref],
        plugin="p",
        version="1",
        folder=Path("."),
        roles=(),
        parameters=PARAMETERS[ref],
        columns={},
        plots=(),
        in_name=IN_NAME[ref],
        blockers=(),
    )


class FakeControl:
    """What the queue asks of a control, with the ends a test steers."""

    def __init__(self):
        self.listeners = []
        self.free_listeners = []
        self.started = []
        self.blockers = ()
        self.last = None
        self.raises = None
        self.hold_start = None  # an Event `start` waits for
        self.in_start = threading.Event()

    def offers(self):
        return [offer(SWEEP), offer(OTHER)]

    def spec(self, ref):
        if ref not in PARAMETERS:
            return None
        return SimpleNamespace(
            name=TITLES[ref],
            parameters=PARAMETERS[ref],
            in_name=IN_NAME[ref],
            roles=(),
        )

    def check(self, request):
        if request.experiment not in PARAMETERS:
            return (
                {},
                {},
                (Problem("unknown-experiment", {"experiment": request.experiment}),),
            )
        entry = experiment_entry(*PARAMETERS[request.experiment])
        converted, problems = check_parameters(entry, request.values)
        return converted, problems, tuple(self.blockers)

    def view(self):
        return SimpleNamespace(request=self.last)

    def start(self, request):
        self.in_start.set()
        if self.hold_start is not None:
            assert self.hold_start.wait(10)
        if self.raises is not None:
            raise self.raises
        self.started.append(request)
        self.last = request
        return f"run-{len(self.started)}"

    def on_ended(self, listener):
        self.listeners.append(listener)

        def remove():
            if listener in self.listeners:
                self.listeners.remove(listener)

        return remove

    def on_free(self, listener):
        self.free_listeners.append(listener)

        def remove():
            if listener in self.free_listeners:
                self.free_listeners.remove(listener)

        return remove

    def end(self, state=RunState.DONE, error=None, safe=True):
        not_safe = () if safe else ("n: could not be zeroed",)
        result = RunResult("r", state, error, None, safe, not_safe, None)
        for listener in list(self.listeners):
            listener(result)


def sweep(**values):
    return Request(SWEEP, values)
