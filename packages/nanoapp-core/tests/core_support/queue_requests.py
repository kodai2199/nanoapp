"""What the tests of the queue's requests share: a stand-in control with the lockin sweep's real manifest, and a request that picks sources for it."""

from pathlib import Path
from nanoapp_core import plugins
from nanoapp_core.experiments import Offer
from nanoapp_core.formcheck import Pick
from nanoapp_core.runcontrol import Request
from nanoapp_sdk.problem import Problem
from core_support.queue_rig import FakeControl

TESTS = Path(__file__).resolve().parents[1]

REF = "lockin-sweep:lockin_sweep:lockin_sweep"


FOLDERS = [TESTS / "plugins", TESTS.parents[2] / "plugins"]


def lockin_sweep_spec():
    for plugin in plugins.find(FOLDERS):
        for entry in plugin.entries:
            if entry.kind == "experiment" and f"{plugin.name}:{entry.ref}" == REF:
                return entry.spec
    raise AssertionError("lockin-sweep not found")


class Control(FakeControl):
    """The fake control with the sweep's real manifest and a `confirm` the test steers."""

    def __init__(self):
        super().__init__()
        self.confirmed = []
        self.lines = ("Sources go to 1 V",)
        self.confirm_raises = None

    def spec(self, ref):
        return lockin_sweep_spec() if ref == REF else None

    def offers(self):
        spec = lockin_sweep_spec()
        return [
            Offer(
                REF,
                "Sweep",
                "lockin-sweep",
                "1",
                Path("."),
                (),
                spec.parameters,
                {},
                (),
                (),
                (),
            )
        ]

    def check(self, request):
        if request.experiment != REF:
            return super().check(request)
        return {}, {}, tuple(self.blockers)

    def confirm(self, request):
        self.confirmed.append(request)
        if self.confirm_raises is not None:
            raise self.confirm_raises
        return type("Confirmed", (), {"lines": self.lines})()


def picks(*uses):
    """sources picked on aux1, aux2, ...: `uses` each pick's `use`."""
    return {
        "sources": tuple(
            Pick(f"lockin1:aux{i + 1}", {"use": use}) for i, use in enumerate(uses)
        )
    }


def request(*uses, **values):
    return Request(REF, values, "n", "s", "notes", picks(*uses))


def hold(blockers=(), problems=None, code="held-refused", **facts):
    """The `held` problem of a start the check at its turn refused."""
    return Problem(
        code,
        {
            "blockers": [b.to_json() for b in blockers],
            "problems": {n: p.to_json() for n, p in (problems or {}).items()},
            **facts,
        },
    )
