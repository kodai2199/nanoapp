"""What the tests of the run control share: its stand-ins for the clock, the awake guard and the live instruments, and a bundle that builds a control over a real instruments."""

import dataclasses
import threading
from nanoapp_core.runcontrol import Request, RunControl
from nanoapp_core.runner import SaveTo, Runner, RunSettings
from core_support import filemeter
from core_support import live as support
from core_support.crashes import LONG
from core_support.lend import until
from core_support.live import FOLDERS, WAIT
from core_support.runner import exp
from core_support.saving import USER


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


class Hold:
    def __init__(self, order):
        self.order, self.released = order, 0

    def release(self):
        self.released += 1
        self.order.append("released")


class FakeAwake:
    def __init__(self, order, why=None):
        self.order, self.why = order, why
        self.calls, self.holds, self.on_lost = [], [], None

    def __call__(self, reason, *, on_lost=None, **kwargs):
        self.calls.append(reason)
        self.on_lost = on_lost
        if self.why:
            return None, self.why
        self.holds.append(Hold(self.order))
        return self.holds[-1], None


class Watch:
    def __init__(self, *answers):
        self.answers = list(answers)

    def slept(self):
        return self.answers.pop(0) if self.answers else None


class Spy:
    """The live instruments, as the run control sees it, counting what a run owes it."""

    def __init__(self, live, order):
        self.live, self.order = live, order
        self.lent, self.given, self.kwargs, self.reclaims = [], [], [], []
        self.channels = live.channels
        self.walks = live.walks
        self.connections = live.connections
        self.loans = self  # run control reaches `lend` and `reclaim` through the part
        self.simulated = frozenset()
        self.refuse = None

    def view(self):
        return self.live.view()

    def peek(self, scope, roles, decls):
        return self.live.peek(scope, roles, decls)

    def lend(self, roles, **kwargs):
        if self.refuse is not None:
            raise self.refuse
        loan = self.live.loans.lend(roles, **kwargs)
        self.lent.append(loan)

        def give_back(result=None, **more):
            self.given.append(result)
            self.kwargs.append(more)
            self.order.append("loan back")
            return loan.give_back(result, **more)

        return dataclasses.replace(
            loan, give_back=give_back, simulated=loan.simulated | self.simulated
        )

    def reclaim(self, reason=""):
        self.reclaims.append(reason)
        return self.live.loans.reclaim(reason)


class Bundle:
    def __init__(self, rig, tmp_path, monkeypatch, *, why=None, watch=None, save=None):
        self.rig, self.tmp_path = rig, tmp_path
        self.order, self.views = [], []
        self.points, self.logs = [], []
        self.layouts = []
        self.cond = threading.Condition()
        self.clock = Clock()
        self.spy = Spy(rig.live, self.order)
        self.awake = FakeAwake(self.order, why)
        self.closed = []
        real = Runner.close
        order, closed = self.order, self.closed

        def close(runner):
            closed.append(runner)
            real(runner)
            order.append("runner closed")

        monkeypatch.setattr(Runner, "close", close)
        self.rc = RunControl(
            self.spy,
            FOLDERS,
            save=save or self.save,
            exports=lambda: ["csv"],
            on_change=self.on_change,
            on_points=lambda run, points: self.points.extend(points),
            on_layout=lambda run, layout: self.layouts.append((run, layout)),
            on_log=self.on_log,
            clock=self.clock,
            keep_awake=self.awake,
            sleep_watch=watch or Watch(),
            settings=RunSettings(env=support.ENV),
        )

    def save(self, request):
        return SaveTo(
            self.tmp_path / "data" / "Project",
            user=USER,
            project_name="Project",
            name=request.name,
            sample=request.sample,
            notes=request.notes,
        )

    def on_change(self):
        view = self.rc.view()
        with self.cond:
            self.views.append(view)
            self.cond.notify_all()

    def on_log(self, run, line):
        with self.cond:
            self.logs.append((run, line))
            self.cond.notify_all()

    def wait_view(self, predicate, what, timeout=WAIT):
        with self.cond:
            ok = self.cond.wait_for(
                lambda: predicate(self.rc.view()), timeout
            )  # on_change wakes it
        assert ok, f"timed out waiting for {what}: {self.rc.view()}"
        return self.rc.view()

    def wait_log(self, text, timeout=WAIT):
        with self.cond:
            ok = self.cond.wait_for(
                lambda: any(text in line["text"] for _, line in self.logs), timeout
            )
        assert ok, f"no log line with {text!r} in {self.logs}"

    def states(self):
        found = []
        for view in self.views:
            if not found or found[-1] != view.state:
                found.append(view.state)
        return found

    def voltage(self, name="m"):
        until(
            lambda: any(volts for _, volts in filemeter.voltages(self.tmp_path / name)),
            "the experiment to set a voltage",
        )

    def settled(self, *, held=True):
        """What every ending owes: once each, in order, and the instruments reading again."""
        self.rc.wait(WAIT)
        until(lambda: self.order[-1:] == ["runner closed"], "the ending")
        expected = ["loan back"] + (["released"] if held else []) + ["runner closed"]
        assert self.order == expected
        assert len(self.spy.lent) == len(self.spy.given) == 1
        assert len(self.closed) == 1
        if held:
            assert [h.released for h in self.awake.holds] == [1]
        until(lambda: not self.rig.view().lent, "the loan to end")
        for role in ("gate", "drain"):
            self.rig.wait_until(
                lambda v, role=role: self.rig.role(role).readings[0].value is not None,
                what=f"the instruments read {role} again",
            )


def tagged(**values):
    values = {"stop": "1", "step": "0,5", **values}
    return Request(exp("tagged"), values, name="S12", sample="A1", notes="first")


def long_run(name="sweep", **values):
    return Request(exp(name), {**LONG, **values})


def endless():
    return long_run(stop=200)  # a run that only a Stop (or the end of 200 steps) ends
