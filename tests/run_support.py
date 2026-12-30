"""Fixtures for the Experiments and Run bridges (M6 step 8a).

`FakeControl` (`tools/fakes/run.py`) stands in for the core's `RunControl` through
`AppContext.control_factory`; `FakeControls` makes them and keeps the shared `order` list where the
fake instruments and the fake control write what happens to them.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest
import shiboken6
from nanoapp.bridges.experiments import Experiments
from nanoapp.bridges.run import Run
from nanoapp.bridges.run.connections import ExperimentConnections
from nanoapp.bridges.runs import Runs

from tests.bridges_support import FakeFactory, Set
from tools.fakes.run import FakeControl, make_offer

pytest_plugins = ("tests.bridges_support",)


class FakeControls:
    """`AppContext.control_factory`: makes `FakeControl`s and keeps them."""

    def __init__(self) -> None:
        self.made: list[FakeControl] = []
        self.setup: Callable[[FakeControl], None] | None = None
        self.order: list[str] = []

    def __call__(self, live: Any, folders: Any, **kwargs: Any) -> FakeControl:
        for old in self.made:  # the core's rule: one control on one live instruments
            assert old.live is not live or old.closed, (
                "two controls on one live instruments"
            )
        control = FakeControl(live, folders, **kwargs)
        control.order = self.order
        self.order.append("control made")
        if self.setup is not None:
            self.setup(control)
        self.made.append(control)
        return control

    @property
    def control(self) -> FakeControl:
        return self.made[-1]


@dataclass
class RunSet:
    """The bridges of a project on a fake instruments and a fake control."""

    base: Set
    controls: FakeControls
    live: FakeFactory
    runs: Runs
    experiments: Experiments
    run: Run
    connections: ExperimentConnections
    order: list[str] = field(default_factory=list)

    def __getattr__(self, name: str) -> Any:
        return getattr(self.base, name)

    def control_calls(self, name: str) -> list[tuple[Any, ...]]:
        return self.controls.control.called(name) if self.controls.made else []


@pytest.fixture
def controls() -> FakeControls:
    return FakeControls()


@pytest.fixture
def run_set(
    instruments_set: Set, fake_live: FakeFactory, controls: FakeControls
) -> Any:
    """Bridges on a fake instruments; `context.control_factory` makes `FakeControl`s."""
    instruments_set.context.control_factory = controls

    def mark(live: Any) -> None:
        opened, closed = live.open, live.close

        def open_() -> None:
            opened()
            controls.order.append("live opened")

        def close_(*args: Any, **kwargs: Any) -> Any:
            controls.order.append("live closing")
            return closed(*args, **kwargs)

        live.open, live.close = open_, close_

    fake_live.setup = mark
    assert instruments_set.instruments is not None
    runs = Runs(instruments_set.context, instruments_set.shell)
    experiments = Experiments(
        instruments_set.context, instruments_set.shell, instruments_set.instruments
    )
    run = Run(
        instruments_set.context,
        instruments_set.shell,
        instruments_set.instruments,
        experiments,
        runs,
    )
    connections = ExperimentConnections(
        instruments_set.context,
        instruments_set.shell,
        instruments_set.instruments,
        experiments,
    )
    run.use_connections(connections)
    made = RunSet(
        instruments_set, controls, fake_live, runs, experiments, run, connections
    )
    yield made
    connections.close()
    for each in (experiments, run, runs):
        if shiboken6.isValid(each):  # a test may have deleted it, as the app does
            each.shutdown()


def open_project(rs: RunSet, name: str = "g") -> FakeControl:
    """Enter a project and wait for its instruments and control; returns the control."""
    from tests.bridges_support import enter_project, until

    enter_project(rs.base, name)
    until(
        lambda: rs.base.instruments.active and rs.controls.made,
        what="the instruments and control",
    )
    until(
        lambda: not rs.experiments.loading and rs.control_calls("offers"),
        what="the offers",
    )
    return rs.controls.control


def ready(rs: RunSet) -> FakeControl:
    """Open a project and its experiment `plug:mod:exp`; wait for the first check."""
    from tests.bridges_support import until

    control = open_project(rs)
    rs.experiments.open("plug:mod:exp")
    until(lambda: rs.run.folderName, what="the first check")
    wired(rs)
    return control


def wired(rs: RunSet) -> None:
    """The open experiment's gate and drain on two fake channels (unless the test gave
    its own), and the connections confirmed: what a person does before the first Start."""
    from tests.bridges_support import until

    names = [r["name"] for r in rs.run.experiment.get("roles") or ()]
    if not names:
        return
    if names == ["gate", "drain"] and not rs.run._instruments_roles():
        set_instruments_roles(
            rs,
            (instruments_role("gate", "m:a"), instruments_role("drain", "n:a")),
        )
        until(lambda: rs.run.picks.get("drain"), what="the channels")
    if rs.run._gate.unready() is not None:
        return  # a role without its channel: nothing to confirm yet
    rs.run.confirmConnections()
    until(  # and the check after it: an earlier one may still say a role lacks one
        lambda: rs.run.confirmed and rs.run.ownBlocker.get("code") != "missing-role",
        what="the connections",
    )


def ready_with_plot(rs: RunSet) -> FakeControl:
    """`ready`, with an experiment that declares one plot, vg against ids."""
    rs.controls.setup = lambda control: setattr(
        control, "offer_list", [make_offer(plots=(["vg", "ids"],))]
    )
    return ready(rs)


def project_folder(rs: RunSet) -> Path:
    user = rs.base.shell.current_user()
    return user.folder / rs.base.shell.project


def record_run(
    folder: Path,
    experiment: str,
    started: str,
    values: dict[str, Any] | None = None,
    sample: str = "",
    units: dict[str, str] | None = None,
) -> Path:
    """A run folder with the record the core reads (`last_parameters`, `Runs`)."""
    from nanoapp_core.store import Store
    from nanoapp_core.record import RECORD_FORMAT

    folder.mkdir(parents=True, exist_ok=True)
    Store(folder / "run.json", None).write(
        {
            "format": RECORD_FORMAT,
            "source": {"bench": {}},
            "started": started,
            "state": "done",
            "made_by": {"kind": "experiment", "name": experiment},
            "sample": sample,
            "parameters": [
                {"name": k, "value": v, "unit": (units or {}).get(k, "")}
                for k, v in (values or {}).items()
            ],
        }
    )
    return folder


def collect_pairs(signal: Any, arity: int = 2) -> list[tuple[Any, ...]]:
    """What `signal` emits from now on, as tuples of `arity` values."""
    seen: list[tuple[Any, ...]] = []
    signal.connect(lambda *args: seen.append(tuple(args[:arity])))
    return seen


def collect_refusals(signal: Any) -> list[tuple[str, str, dict[str, Any]]]:
    """What a refusal signal (`refusedProblem(action, problem)`) emits from now on: the action,
    the problem's code and its facts."""
    seen: list[tuple[str, str, dict[str, Any]]] = []
    signal.connect(
        lambda action, problem: seen.append((action, problem["code"], problem["facts"]))
    )
    return seen


def collect_codes(signal: Any) -> list[tuple[str, str]]:
    """What a refusal signal (`refusedProblem(action, problem)`) emits from now on: the action and
    the problem's code, for a test that is about which refusal and not about its facts."""
    seen: list[tuple[str, str]] = []
    signal.connect(lambda action, problem: seen.append((action, problem["code"])))
    return seen


def instruments_role(
    name: str,
    channel: str,
    kind: str = "SourceMeter",
    *,
    keep_only: bool = False,
    label: str | None = None,
    missing: str = "",
    at_ends: tuple[str, ...] = (),
    saved: bool = True,
    chosen: bool = True,
) -> dict[str, Any]:
    """One entry of the Instruments bridge's `roles`, as the form reads it (`name` "sources[1]" is the
    role `sources`, place 1). A list's channel is one the project saved (`saved`), so the form starts
    with it; `saved=False` is a channel that only fits. `chosen`: what the connections chose."""
    role, _, rest = name.partition("[")
    return {
        "name": name,
        "role": role,
        "index": int(rest.rstrip("]")) if rest else -1,
        "kind": kind,
        "kindLabel": label or kind,
        "channel": channel,
        "missingCode": missing,
        "keepOnly": keep_only,
        "atEnds": list(at_ends),
        "saved": saved,
        "chosen": chosen,
    }


LOCKIN_INSTRUMENTS = (
    instruments_role("lockin", "sr830:ref", "LockIn", keep_only=True, label="Lock-in"),
    instruments_role("sources[0]", "smu1:a", "DCSource", label="DC source"),
    instruments_role("sources[1]", "sr830:aux1", "DCSource", label="DC source"),
    instruments_role("meter", "dmm:v", "Voltmeter", keep_only=True, label="Voltmeter"),
)


def set_instruments_roles(rs: RunSet, roles: tuple[dict[str, Any], ...]) -> None:
    """Make the form see these instruments roles (the Instruments bridge's `roles` entries) and tell it."""
    rs.run._instruments_roles = lambda: list(roles)  # type: ignore[method-assign]
    rs.run._check.instruments_moved()


def open_lockin(
    rs: RunSet, roles: tuple[dict[str, Any], ...] = LOCKIN_INSTRUMENTS
) -> FakeControl:
    """A project whose control offers the lock-in sweep, the instruments as given; its form open and
    first checked."""
    from tools.fakes import run as run_fake
    from tests.bridges_support import until

    def setup(control: FakeControl) -> None:
        control.offer_list = [run_fake.lockin_offer()]
        control.specs[run_fake.LOCKIN] = run_fake.lockin_spec()

    rs.controls.setup = setup
    rs.run._instruments_roles = lambda: list(roles)  # type: ignore[method-assign]
    control = open_project(rs)
    rs.experiments.open(run_fake.LOCKIN)
    until(lambda: rs.run.experiment.get("roles") and rs.run.folderName, what="the form")
    return control
