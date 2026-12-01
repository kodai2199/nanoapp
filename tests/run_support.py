"""Fixtures and fakes for the Experiments and Run bridges (M6 step 8a).

`FakeControl` stands in for the core's `RunControl` through `AppContext.control_factory`: it records
every call, answers `offers` and `check` from what a test sets, and shows the `RunView` a test gives
it (`show`, which also fires `on_change` like the core does, from the calling thread). `order` is a
shared list where the fake bench and the fake control write what happens to them.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest
from nanoapp.bridges.experiments import Experiments
from nanoapp.bridges.run import Run
from nanoapp.bridges.runs import Runs
from nanoapp_core.experiments import Blocker, Offer
from nanoapp_core.runcontrol import LeftBehind, Request, RunRefused, RunView

from tests.bridges_support import FakeFactory, Set

pytest_plugins = ("tests.bridges_support",)

PARAMETERS = (
    {
        "name": "vds",
        "type": "float",
        "unit": "V",
        "default": 0.1,
        "min": -1.0,
        "max": 1.0,
    },
    {"name": "n", "type": "int", "default": 3},
    {"name": "mode", "type": "str", "choices": ["a", "b"], "default": "a"},
    {"name": "fast", "type": "bool", "default": False},
    {"name": "tag", "type": "str", "default": ""},
)


def make_offer(
    name: str = "Transfer curve",
    plugin: str = "plug",
    entry: str = "mod:exp",
    blockers: tuple = (),
    problem: str | None = None,
    parameters: tuple = PARAMETERS,
    **more: Any,
) -> Offer:
    fields: dict[str, Any] = {
        "ref": f"{plugin}:{entry}",
        "name": name,
        "plugin": plugin,
        "version": "1.0",
        "folder": Path("/plugins") / plugin,
        "roles": (("gate", "SourceMeter"), ("drain", "SourceMeter")),
        "parameters": parameters,
        "columns": {"vg": "V", "ids": "A"},
        "plots": (["vg", "ids"],),
        "in_name": ("vds",),
        "blockers": blockers,
        "problem": problem,
    }
    fields.update(more)
    return Offer(**fields)


def make_view(**changes: Any) -> RunView:
    base: dict[str, Any] = {
        "state": "idle",
        "run": None,
        "experiment": "",
        "title": "",
        "request": None,
        "folder": None,
        "points": 0,
        "done": None,
        "total": None,
        "started": None,
        "elapsed": 0.0,
        "remaining": None,
        "safe": None,
        "not_safe": (),
        "error": None,
        "error_detail": None,
        "no_limits": (),
        "simulated": False,
        "exported": (),
        "export_problems": (),
        "awake": None,
        "busy": False,
    }
    base.update(changes)
    return RunView(**base)


class FakeControl:
    """A `RunControl` that does what a test says. Calls land in `calls` as `(name, *args)`."""

    def __init__(self, live: Any, folders: Any, **kwargs: Any) -> None:
        self.live, self.folders, self.kwargs = live, folders, kwargs
        self.calls: list[tuple[Any, ...]] = []
        self.offer_list: list[Offer] = [make_offer()]
        self.problems: dict[str, tuple] = {}
        self.blockers: tuple[Blocker, ...] = ()
        self.current = make_view()
        self.refuse: dict[str, Exception] = {}
        self.start_gate: threading.Event | None = None
        self.close_result = True
        self.close_gate: threading.Event | None = None
        self.closed = (
            False  # `begin_close` or `abandon` was called: like the core, no start
        )
        self.left = LeftBehind()
        self.order: list[str] = []
        self.threads: dict[str, str] = {}
        self.closed_with: list[float | None] = []
        self.ended_listeners: list[Callable[[Any], None]] = []

    def _do(self, name: str, *args: Any) -> None:
        self.threads[name] = threading.current_thread().name
        self.calls.append((name, *args))
        if name in self.refuse:
            raise self.refuse[name]

    def called(self, name: str) -> list[tuple[Any, ...]]:
        return [call[1:] for call in self.calls if call[0] == name]

    def offers(self) -> list[Offer]:
        self._do("offers")
        return list(self.offer_list)

    def check(self, request: Request) -> tuple[Any, Any, Any]:
        self._do("check", request)
        return dict(request.values), dict(self.problems), tuple(self.blockers)

    def folder_name(self, request: Request) -> str:
        self._do("folder_name", request)
        return f"run-{request.name or 'x'}"

    def start(self, request: Request) -> str:
        self._do("start", request)
        if self.closed:
            raise RunRefused("The run control closed.", (Blocker("closed", ()),))
        if self.start_gate is not None:
            assert self.start_gate.wait(30)
        return "r1"

    def pause(self) -> None:
        self._do("pause")

    def resume(self) -> None:
        self._do("resume")

    def stop(self) -> bool:
        self._do("stop")
        self.order.append("control stop")
        return True

    def set_notes(self, notes: str) -> None:
        self._do("set_notes", notes)

    def view(self) -> RunView:
        return self.current

    def begin_close(self) -> None:
        self._do("begin_close")
        self.closed = True
        self.order.append("control begin_close")

    def close(self, timeout: float | None = None) -> bool:
        self._do("close", timeout)
        self.closed = True  # `close` is `begin_close` and a wait
        self.closed_with.append(timeout)
        if self.close_gate is not None:
            self.close_gate.wait(30 if timeout is None else timeout)
        self.order.append("control closed")
        return self.close_result

    def abandon(self, reason: str = "", *, force: bool = False) -> bool:
        self._do("abandon", *((reason, "force") if force else (reason,)))
        self.closed = True
        self.order.append("control abandoned")
        return True

    def left_behind(self) -> LeftBehind:
        return self.left

    def on_ended(self, listener: Callable[[Any], None]) -> Callable[[], None]:
        """As the core's: `listener(result)` when a run ends; answers how to remove it."""
        self.ended_listeners.append(listener)
        return lambda: self.ended_listeners.remove(listener)

    def end(self, result: Any) -> None:
        """A run ended: tell the listeners, on the calling thread."""
        for listener in list(self.ended_listeners):
            listener(result)

    def show(self, **changes: Any) -> None:
        """Make the view what `changes` say and tell the bridge, as the core does."""
        self.current = make_view(**changes)
        self.kwargs["on_change"]()


class FakeControls:
    """`AppContext.control_factory`: makes `FakeControl`s and keeps them."""

    def __init__(self) -> None:
        self.made: list[FakeControl] = []
        self.setup: Callable[[FakeControl], None] | None = None
        self.order: list[str] = []

    def __call__(self, live: Any, folders: Any, **kwargs: Any) -> FakeControl:
        for old in self.made:  # the core's rule: one control on one live bench
            assert old.live is not live or old.closed, "two controls on one live bench"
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
    """The bridges of a project on a fake bench and a fake control."""

    base: Set
    controls: FakeControls
    live: FakeFactory
    runs: Runs
    experiments: Experiments
    run: Run
    order: list[str] = field(default_factory=list)

    def __getattr__(self, name: str) -> Any:
        return getattr(self.base, name)

    def control_calls(self, name: str) -> list[tuple[Any, ...]]:
        return self.controls.control.called(name) if self.controls.made else []


@pytest.fixture
def controls() -> FakeControls:
    return FakeControls()


@pytest.fixture
def run_set(bench_set: Set, fake_live: FakeFactory, controls: FakeControls) -> Any:
    """Bridges on a fake bench; `context.control_factory` makes `FakeControl`s."""
    bench_set.context.control_factory = controls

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
    assert bench_set.bench is not None
    runs = Runs(bench_set.context, bench_set.shell)
    experiments = Experiments(bench_set.context, bench_set.shell, bench_set.bench)
    run = Run(bench_set.context, bench_set.shell, bench_set.bench, experiments, runs)
    made = RunSet(bench_set, controls, fake_live, runs, experiments, run)
    yield made
    experiments.shutdown()
    run.shutdown()
    runs.shutdown()


def open_project(rs: RunSet, name: str = "g") -> FakeControl:
    """Enter a project and wait for its bench and control; returns the control."""
    from tests.bridges_support import enter_project, until

    enter_project(rs.base, name)
    until(
        lambda: rs.base.bench.active and rs.controls.made, what="the bench and control"
    )
    until(
        lambda: not rs.experiments.loading and rs.control_calls("offers"),
        what="the offers",
    )
    return rs.controls.control


def project_folder(rs: RunSet) -> Path:
    user = rs.base.shell.current_user()
    return user.folder / rs.base.shell.project


def record_run(
    folder: Path,
    experiment: str,
    started: str,
    values: dict[str, Any] | None = None,
    sample: str = "",
) -> Path:
    """A run folder with the record the core reads (`last_values`, `Runs`)."""
    from nanoapp_core.record import write_json

    folder.mkdir(parents=True, exist_ok=True)
    write_json(
        folder / "run.json",
        {
            "format": 1,
            "started": started,
            "state": "done",
            "experiment": {"name": experiment},
            "sample": sample,
            "parameters": [{"name": k, "value": v} for k, v in (values or {}).items()],
        },
    )
    return folder


def collect_pairs(signal: Any, arity: int = 2) -> list[tuple[Any, ...]]:
    """What `signal` emits from now on, as tuples of `arity` values."""
    seen: list[tuple[Any, ...]] = []
    signal.connect(lambda *args: seen.append(tuple(args[:arity])))
    return seen
