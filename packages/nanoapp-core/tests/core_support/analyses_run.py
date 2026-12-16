"""What the tests of an analysis run share: a runner with no instruments, and the stored runs an analysis reads."""

import threading
from nanoapp_core.instrument_files import InstrumentSet
from nanoapp_core.runner import Runner, RunSettings
from core_support import analyses as support
from core_support.analyses import WAIT

MEAN = "means:means:mean"


FET = {"vg": "V", "ids": "A", "elapsed": "s"}


class AnalysisRig:
    """A runner with no instruments, its events, and the worker processes it started."""

    def __init__(self, pids):
        self.events = []
        self.pids = pids
        self.cond = threading.Condition()
        self.runner = Runner(
            [support.TEST_PLUGINS],
            InstrumentSet({}, {}),
            on_event=self.on_event,
            settings=RunSettings(env=support.ENV, stop_grace=2.0),
        )

    def on_event(self, event):
        with self.cond:
            self.events.append(event)
            self.cond.notify_all()

    def wait_for(self, predicate, timeout=WAIT):
        with self.cond:
            return self.cond.wait_for(lambda: predicate(list(self.events)), timeout)

    def points(self):
        with self.cond:
            return [
                p for e in self.events if e.kind == "points" for p in e.data["points"]
            ]

    def finish(self, timeout=WAIT):
        result = self.runner.wait(timeout)
        assert result is not None, "the analysis did not end"
        return result
