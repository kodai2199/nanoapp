"""One run of an experiment through real worker processes: the runner.

The runner is the single object a command line (or a window) talks to. It checks a
request against the manifests and the bench, connects the instruments the run uses, starts
a new experiment worker for the run, carries the experiment's calls to the drivers, turns
what the workers tell into events, and always makes the instruments safe at the end.
Nothing of a plugin is imported here.
"""

import base64
import hashlib
import importlib.metadata
import platform
import shutil
import threading
import uuid
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from nanoapp_sdk.declare.form import _check_each
from nanoapp_sdk.transport.protocol import RemoteError
from nanoapp_sdk.errors import ParameterError
from nanoapp_sdk.tooling.manifest import KindSpec
from nanoapp_sdk.declare.params import File, check_values, file_name_problem

from nanoapp_core import environments, names, plugins, table
from nanoapp_core.actor import Actor, Lane, LaneEffectors
from nanoapp_core.bench import Bench
from nanoapp_core.environments import EnvironmentProblem
from nanoapp_core.errors import Refused, StoppedBeforeStart
from nanoapp_core.formcheck import Chosen, Pick, check_roles
from nanoapp_core.instruments import InstrumentLost, Instruments, State, Status
from nanoapp_core.plugins import Coded, Plugin, PluginNotFound
from nanoapp_core.record import (
    INPUTS_DIR,
    Input,
    Inputs,
    RecordError,
    RecordWriter,
    bench_changed,
    local_offset,
    now_iso,
)
from nanoapp_core.runstate import (
    FINAL,
    ArmGrace,
    BodyEnded,
    CallRouted,
    Change,
    CloseRequested,
    CloseResources,
    Cond,
    Effect,
    Finish,
    Gate,
    GraceOver,
    Kill,
    Machine,
    MadeSafe,
    Notify,
    Observed,
    PauseRequested,
    RELEASE_STEPS,
    Reached,
    RecordClosed,
    ResumeRequested,
    RunResult,
    RunState,
    RunStatus,
    Signal,
    StartFailed,
    StartEntered,
    StartOver,
    StartRequested,
    StopRequested,
    WorkerExited,
    WorkerReportedEnd,
    WorkerSpawned,
    WorkerUp,
)
from nanoapp_core.runstate import InstrumentLost as LostEvent
from nanoapp_core.worker import (
    WorkerDied,
    WorkerProcess,
    WorkerRefused,
    WorkerTimeout,
    worker_command,
)

__all__ = [
    "Event",
    "Pick",
    "SaveTo",
    "Runner",
    "RunSettings",
]

_STARTED_WAIT = 5.0  # longest the end of a run waits for its start to be recorded
_FINAL_WAIT = 5.0  # longest it waits for the final change to reach the events
_CLOSE_WAIT = 60.0  # longest `close` waits for an active run to end
_SETTLE_WAIT = 60.0  # longest a failed start waits for its run to be made safe
_STDERR_LINES = 5
_SETTLE_TRIES = 50  # most times a Ctrl+C may bring `start` back into its safe path
_START_OVER_WAIT = 30.0  # longest `start` waits to see that it is over


@dataclass(frozen=True)
class Event:
    """Something that happened; `run` is the run it belongs to, if any."""

    kind: str  # "instrument", "run", "points", "progress", "log", "paused", "warning", "layout"
    run: str | None
    data: Mapping[str, object]


@dataclass(frozen=True)
class RunSettings:
    hello_timeout: float = 20.0
    start_timeout: float = (
        60.0  # the `start` request, which carries an analysis's input runs
    )
    stop_grace: float = 5.0  # how long an experiment may ignore Stop before its kill
    env: Mapping[str, object] = field(default_factory=dict)  # for environments.ensure


@dataclass(frozen=True)
class SaveTo:
    """Where and as whom a run is saved: its folder is made inside `project`."""

    project: Path  # the project folder; made (with parents) if missing
    user: Mapping[str, str] = field(
        default_factory=dict
    )  # {"folder": ..., "name": ...}
    project_name: str = ""  # the project as shown, e.g. "Graphene FETs/2026"
    name: str = ""
    sample: str = ""
    notes: str = ""
    # an analysis result's name as parts (`analyses.run_analysis`), for the app to word
    name_parts: Mapping[str, object] | None = None


def _picks_refused(problems: Sequence[Mapping]) -> Refused:
    """The refusal of a request whose picks do not fit, with its problems."""
    error = Refused(
        "The picks do not fit: "
        + "; ".join(f"{p['field'] or 'request'}: {p['message']}" for p in problems),
        "picks",
        (", ".join(str(p["field"] or "") for p in problems),),
    )
    error.problems = tuple(problems)
    return error


def _binding_kinds(entry, roles: Mapping[str, object]) -> dict[str, str]:
    """Each binding name's kind."""
    return {name: item.kind for item, names in _picks(entry, roles) for name in names}


def _at_end_of(run, name: str) -> dict:
    """The `at_end` a `run.begin` binding carries: the role's, else its kind's first."""
    kind_decl = run.kind_decls.get(name)
    return {} if kind_decl is None or kind_decl[1] is None else {"at_end": kind_decl[1]}


def _brought_to_zero(run: _Run) -> list[tuple[str, KindSpec, str]]:
    """`(argument, kind declaration, at_end)` of each setting the safe state brought to zero:
    the roles that end at zero, and those that end by keeping the channel on when the run did
    not keep it (a failed run's safe state zeroes it). A lost instrument counts: starting it
    again (`_recover`) zeroed its outputs."""
    return [
        (argument, decl, kind_decl[1])
        for argument, (owner, _channel) in run.roles.items()
        if (kind_decl := run.kind_decls.get(argument)) is not None
        and (decl := kind_decl[0]).setting is not None
        and (
            kind_decl[1] == "zero"
            or (kind_decl[1] == "keep" and argument not in run.kept_channels)
        )
        and owner in run.safe_targets()
    ]


def kept_text(binding: str, value: float | None, unit: str) -> str:
    """The log line for a channel a run left on on (the one place the words live)."""
    if value is None:
        return f"{binding} kept on, value not known"
    return f"{binding} kept on at {value:.3f} {unit}"


def _channel_text(instrument: str, channel: str | None) -> str:
    return instrument if channel is None else f"{instrument}:{channel}"


def _problems_of(exc: RemoteError) -> tuple[Mapping, ...] | None:
    """The problems a worker's refusal of `start` carries, or None if it has none."""
    data = exc.data
    if not isinstance(data, Mapping) or "problems" not in data:
        return None
    return tuple(_problem(p) for p in data["problems"] or () if isinstance(p, Mapping))


def _problem(item: Mapping) -> dict:
    """One problem in the shape every report of the runner has: `field`, `message`, and the
    `code` when it has one."""
    found = {"field": item.get("field"), "message": item.get("message")}
    if item.get("code"):
        found["code"] = item["code"]
    return found


def _bench_targets(item, bench) -> list[tuple[str, tuple[str, str | None]]]:
    """`(binding name, (instrument, channel))` the bench gives the declared role `item`.

    A single role is bound as its own name, a list role as "role[i]" in bench order, an
    optional role left without a channel not at all. Raises `Refused` when the bench has
    no such role, gives the wrong shape of it, or a list of the wrong length.
    """
    name = item.name
    if item.shape == "list":
        if name in bench.roles:
            raise Refused(
                f"The role '{name}' is a list of channels in this experiment; the "
                f"bench gives it one channel.",
                "wrong-shape",
                (name, "list"),
            )
        found = bench.lists.get(name, ())
        if len(found) < item.min:
            raise Refused(
                f"The role '{name}' needs at least {item.min} channels; the bench "
                f"gives {len(found)}.",
                "list-too-short",
                (name, len(found), item.min),
            )
        if item.max is not None and len(found) > item.max:
            raise Refused(
                f"The role '{name}' takes at most {item.max} channels; the bench "
                f"gives {len(found)}.",
                "list-too-long",
                (name, len(found), item.max),
            )
        return [(f"{name}[{i}]", target) for i, target in enumerate(found)]
    if name in bench.lists:
        raise Refused(
            f"The role '{name}' is one channel in this experiment; the bench gives "
            f"it a list of channels.",
            "wrong-shape",
            (name, item.shape),
        )
    if name not in bench.roles:
        if item.shape == "optional":
            return []
        have = ", ".join([*bench.roles, *bench.lists]) or "none"
        raise Refused(
            f"The experiment needs the role '{name}', which the bench does "
            f"not have. The bench roles: {have}.",
            "missing-role",
            (name, item.kind),
        )
    return [(name, bench.roles[name])]


def _wire(values: Mapping[str, object]) -> dict[str, object]:
    """The parameters as `start` carries them: a file is its name, base64 text and sha256."""
    return {
        name: (
            {
                "name": value.name,
                "data": base64.b64encode(value.data).decode("ascii"),
                "sha256": value.sha256,
            }
            if isinstance(value, File)
            else value
        )
        for name, value in values.items()
    }


def _offered(item, bench) -> list[tuple[str, str | None]]:
    """`(instrument, channel)` the bench offers declared role `item`, in bench order: the
    one channel of a single or optional role, every channel of a list role. Raises `Refused`
    when the bench gives the wrong shape."""
    name = item.name
    if item.shape == "list":
        if name in bench.roles:
            raise Refused(
                f"The role '{name}' is a list of channels in the experiment; "
                f"the bench gives it one channel.",
                "wrong-shape",
                (name, "list"),
            )
        return list(bench.lists.get(name, ()))
    if name in bench.lists:
        raise Refused(
            f"The role '{name}' is one channel in the experiment; the bench gives "
            f"it a list of channels.",
            "wrong-shape",
            (name, item.shape),
        )
    return [bench.roles[name]] if name in bench.roles else []


def _picks(entry, roles: Mapping[str, object]) -> list[tuple[object, list[str]]]:
    """`(declared role, its binding names)` for the roles an experiment is run with."""
    found = []
    for item in entry.spec.roles if entry.kind == "experiment" else ():
        if item.shape == "list":
            bound = []
            while f"{item.name}[{len(bound)}]" in roles:
                bound.append(f"{item.name}[{len(bound)}]")
        else:
            bound = [item.name] if item.name in roles else []
        found.append((item, bound))
    return found


def _start_roles(entry, run) -> dict:
    """The `roles` a `start` carries: what each role is bound to, with each
    pick's settings as the request gave them (else the defaults of the role's settings)."""
    sent: dict = {}
    for item, bound in _picks(entry, run.roles):
        picks = []
        for name in bound:
            instrument, channel = run.roles[name]
            kind_decl = run.kind_decls.get(name)
            chosen = run.picks.get(name)
            pick = {
                "channel": instrument if channel is None else f"{instrument}:{channel}",
                "kind": item.kind,
                "settings": (
                    dict(chosen.settings)
                    if chosen is not None
                    else {s["name"]: s.get("default") for s in item.settings}
                ),
                "binding": name,
            }
            if kind_decl is not None and kind_decl[1] is not None:
                pick["at_end"] = kind_decl[1]
            picks.append(pick)
        sent[item.name] = (
            picks if item.shape == "list" else (picks[0] if picks else None)
        )
    return sent


_CORE_ERRORS = ("WorkerDied", "ProtocolError", "RecordError")


class _RunEffects(LaneEffectors):
    """Carries out the model's effects for one runner. On the lane, in order: changes become
    events, the experiment and the instruments are told, the grace timer is armed. What blocks
    (the ending, a kill, letting go of the instruments) gets a thread of its own, named
    `nanoapp-*`, which reports back by events."""

    def __init__(self, runner: "Runner | None" = None) -> None:
        # the runners that answer for the runs it names: one, or (shared actor) the last two
        self._runners: tuple[Runner, ...] = ()
        self._spawned: list[threading.Thread] = []  # only the lane touches it
        self._timers: list[threading.Timer] = []
        super().__init__("runner-changes")
        if runner is not None:
            self.adopt(runner)

    def adopt(self, runner: "Runner") -> None:
        """`runner` answers for the runs it makes. The previous one stays: its last effects
        may still be on their way. Called by the thread that makes the runner."""
        self._runners = (*self._runners[-1:], runner)

    def runner_for(self, run_id: str) -> "Runner | None":
        """The adopted runner that has the run `run_id`, newest first."""
        for runner in reversed(self._runners):
            if run_id in runner._by_id:
                return runner
        return None

    def handle(self, effect: Effect) -> None:
        if isinstance(effect, Notify):
            if effect.kind == "change":
                runner = self.runner_for(effect.payload.run)  # type: ignore[attr-defined]
                if runner is not None:
                    runner._changed(effect.payload)  # type: ignore[arg-type]
            return
        if isinstance(effect, CloseResources):
            if self._runners:
                self._spawn("close", self._runners[-1]._close_resources)
            return
        runner = self.runner_for(getattr(effect, "run", ""))
        if runner is None:
            return
        run = runner._by_id[effect.run]  # type: ignore[attr-defined]
        if isinstance(effect, Signal):
            runner._signal(run, effect.method)
        elif isinstance(effect, ArmGrace):
            self._timers.append(runner._arm_grace(run))
        elif isinstance(effect, Kill):
            self._spawn("kill", runner._kill_overdue, run)
        elif isinstance(effect, Finish):
            claim = effect.claim
            run.ending = True
            if claim.abandon:
                run.started.set()  # nothing waits for the experiment to have started
            self._spawn(
                "finish",
                runner._finish,
                run,
                claim.outcome,
                claim.error,
                claim.detail,
                claim.abandon,
            )

    def _spawn(self, name: str, target: Callable[..., None], *args: object) -> None:
        thread = threading.Thread(
            target=target, args=args, name=f"nanoapp-{name}", daemon=True
        )
        self._spawned = [t for t in self._spawned if t.is_alive()] + [thread]
        thread.start()

    def threads(self) -> list[threading.Thread]:
        spawned = [t for t in (*self._spawned, *self._timers) if t.is_alive()]
        return super().threads() + spawned

    def close(self, timeout: float | None = None) -> bool:
        done = super().close(timeout)
        for timer in self._timers:
            timer.cancel()
        for thread in (*self._spawned, *self._timers):
            if thread is not threading.current_thread():
                thread.join(timeout)
        return done and not any(t.is_alive() for t in self._spawned)


class _Run:
    """Everything the runner knows about one run."""

    def __init__(
        self,
        run_id: str,
        roles: Mapping[str, tuple[str, str | None]],
        used: Sequence[str],
    ) -> None:
        self.id = run_id
        self.roles = dict(roles)  # experiment argument -> (instrument, channel)
        self.kinds: dict[str, str] = {}  # binding name -> its kind
        # binding name -> {"value", "unit"} of a channel a driver left as it is at the end
        self.kept_channels: dict[str, dict] = {}
        self.started_kept: tuple[str, ...] = ()  # bindings taken over already kept
        self.problems: tuple[
            Mapping, ...
        ] = ()  # the worker refused to start with these
        self.never_started = (
            False  # the experiment said it never began (`started: false`)
        )
        self.routed: set[str] = (
            set()
        )  # instruments the runner sent a call of this run to
        # experiment argument -> (the bound driver's declaration of the kind, its at_end)
        self.kind_decls: dict[str, tuple[KindSpec, str | None]] = {}
        # binding name -> the request's pick, settings and at_end checked (empty: defaults)
        self.picks: dict[str, Chosen] = {}
        # the lines the user confirmed (the request's `confirmation`), as written
        self.confirmation: tuple[object, ...] = ()
        self.layout_seen = False  # a `run.layout` notice was taken
        self.points_seen = False  # a `run.points` notice came
        self.layout_run = False  # the columns and plots come with the worker's layout
        self.used = list(used)  # instruments, in bench order
        self.reached = False  # the run model has this run (`Reached` was sent)
        self.worker: WorkerProcess | None = None
        self.live = False  # the experiment accepted its start
        self.started = threading.Event()  # ... and the machine knows it
        self.ending = False  # the ending was claimed and its finisher is on its way
        self.lost_names: dict[str, str] = {}  # instrument -> why it stopped answering
        self.bindings: dict[
            str, list[dict]
        ] = {}  # instrument -> its run.begin bindings
        self.timer: threading.Timer | None = None
        self.detail: Mapping | None = None
        self.final: Change | None = None
        self.final_seen = threading.Event()
        self.result: RunResult | None = None
        self.finished = threading.Event()
        self.folder: Path | None = None  # set when the run is saved
        self.writer: RecordWriter | None = None
        self.instrument_rows: list[dict] = []  # the record's `instruments`
        self.save_error: str | None = None  # the data could not be written
        self.record_closed = False  # the io lane's
        self.begun: list[str] = []  # instruments whose run.begin was answered, in order
        self.beginning: str | None = (
            None  # the one whose run.begin was sent, unanswered
        )
        self.lent = False  # the instruments are lent to this run
        # an analysis: the `inputs` its `start` carries, and the record's `source.inputs`
        self.inputs: list[dict] | None = None
        self.sources: list[Input] = []
        self.by_sample: dict[str, dict[str, object]] = {}  # field -> {sample: value}
        self.actor: Actor | None = None  # the runner's: the model's facts of this run
        self.seen: RunStatus | None = None  # the last of them
        self.points_total = 0

    def touched(self) -> list[str]:
        """Instruments that may have a run in their driver: those begun, then the one in flight."""
        names = list(self.begun)
        beginning = self.beginning
        if beginning is not None and beginning not in names:
            names.append(beginning)
        return names

    def unstarted(self) -> bool:
        """The experiment never began: its start was not accepted, or it said it did not and
        no call was routed and no point came (a worker cannot hide a run that did work)."""
        if not self.live:
            return True
        return self.never_started and not self.routed and not self.points_seen

    def safe_targets(self) -> list[str]:
        """Instruments `safe` is asked of: every one that began, but for a run that never
        started only those it routed a call to (a start that timed out may have moved one)."""
        names = self.touched()
        if self.unstarted():
            return [name for name in names if name in self.routed]
        return names

    def armed(self) -> bool:
        """An instrument's run.begin was sent, or the experiment's process exists: the safe
        path is the only way out."""
        return bool(self.begun) or self.beginning is not None or self.worker is not None

    def facts(self) -> RunStatus | None:
        """The model's status of this run, while it is the current or the previous one."""
        if self.actor is None:
            return None
        slot = self.actor.snapshot().slot
        for status in (slot.run, slot.previous):
            if status is not None and status.id == self.id:
                self.seen = status
                return status
        return self.seen

    def claimed(self) -> bool:
        """The ending of the run's body has been claimed."""
        facts = self.facts()
        return facts is not None and facts.claim is not None

    @property
    def lost(self) -> str | None:
        """Why an instrument was lost during the run (the first one's text), if one was."""
        facts = self.facts()
        return None if facts is None else facts.lost

    @property
    def overdue(self) -> bool:
        """The experiment ignored Stop for the whole grace and was killed."""
        facts = self.facts()
        return facts is not None and facts.overdue


class Runner:
    """Runs one experiment at a time on the bench. Methods may be called from any thread.

    Events reach `on_event` one at a time, in order, on one thread of the runner; an
    exception in `on_event` is swallowed.
    """

    def __init__(
        self,
        plugin_folders: Sequence[Path],
        bench: Bench,
        *,
        on_event: Callable[[Event], None] | None = None,
        settings: RunSettings = RunSettings(),
        instruments: Instruments | None = None,
        worker_factory: Callable[..., WorkerProcess] | None = None,  # a seam for tests
        actor: Actor | None = None,
        steps: Sequence[str] | None = None,
    ) -> None:
        if steps is not None and actor is None:
            raise ValueError("steps need an actor to share")
        self._bench = bench
        self._settings = settings
        self._on_event = on_event
        self.plugins: list[Plugin] = plugins.find(plugin_folders)
        self._worker_factory = worker_factory or WorkerProcess
        self._to_close = [True]  # the instruments are let go of once
        self._resources_closed = threading.Event()
        # The record is written by the io lane alone and the listeners are called by the
        # notifier lane alone: an event is written, then handed on, in the order it was emitted.
        self._io = Lane("runner-io")
        self._notifier = Lane("runner-events")
        self._recording: _Run | None = None  # the run whose events are written
        self._folder: Path | None = None  # folder of the current or last run
        self._by_id: dict[str, _Run] = {}  # the runs the model's effects name
        # With an actor (the run control's) the slot is the control's: it takes the start and
        # frees the slot by `steps`; this runner only adopts the effects of its runs.
        self._shared = actor is not None
        self.stop_forgotten = False  # shared: a Stop before `start` was set aside
        self._steps = (
            tuple(RELEASE_STEPS if steps is None else steps)
            if actor is not None
            else ()
        )
        if actor is None:
            actor = Actor(Machine(), _RunEffects(self), "runner")
        else:
            actor.effectors.adopt(self)  # type: ignore[attr-defined]
        self._actor = actor
        self._borrowed = instruments is not None
        self._unlisten: Callable[[], None] | None = None
        if instruments is not None:
            # Someone else owns the connections: this runner only listens to them and
            # never connects, disconnects or closes one.
            self._instruments = instruments
            self._unlisten = instruments.listen(
                on_change=self._instrument_changed,
                on_notice=lambda name, method, params: self._notice(
                    name, method, params
                ),
                on_log=self._driver_stderr,
            )
        else:
            self._instruments = Instruments(
                bench,
                self.plugins,
                on_change=self._instrument_changed,
                on_notice=lambda name, method, params: self._notice(
                    name, method, params
                ),
                on_log=self._driver_stderr,
                hello_timeout=settings.hello_timeout,
                env=settings.env,
            )

    @property
    def _run(self) -> "_Run | None":
        """The current run, or the last one: the model's, with the runner's own books."""
        status = self._actor.snapshot().slot.run
        return None if status is None else self._by_id.get(status.id)

    @property
    def _starting(self) -> bool:
        """A start is in its checks, or has not returned."""
        return self._actor.snapshot().slot.starting

    @property
    def _stop_early(self) -> bool:
        """A Stop came while a start was still checking."""
        return self._actor.snapshot().slot.stop_early

    # events

    def _emit(self, kind: str, run: str | None, **data: object) -> None:
        self._publish(Event(kind, run, data))

    def _publish(self, event: Event) -> None:
        """Hand `event` to the io lane: written to the record (if it belongs to a run), then
        delivered. Never waits. From the io lane itself (a line the writing of an event
        adds) it is handled at once, so the lines come in the order they used to."""
        if self._io.on_lane():
            self._write_then_deliver(event)
        else:
            self._io.put(lambda: self._write_then_deliver(event))

    def _write_then_deliver(self, event: Event) -> None:
        """On the io lane: the point is on disk before any listener sees it."""
        if event.run is not None:
            self._record_event(event.kind, event.run, event.data)
        self._notifier.put(lambda: self._deliver(event))

    def _deliver(self, event: Event) -> None:
        """On the notifier lane: one listener, one event at a time; its error is its own."""
        if self._on_event is not None:
            try:
                self._on_event(event)
            except Exception:
                pass

    def _instrument_changed(self, status: Status) -> None:
        self._emit(
            "instrument",
            None,
            name=status.name,
            state=status.state.value,
            reason=status.reason,
            identity=status.identity,
        )

    def _active_id(self, instrument: str | None = None) -> str | None:
        """The id of the active run, if it uses `instrument` (or any, when None)."""
        run = self._run
        if run is None or run.finished.is_set():
            return None
        if instrument is not None and instrument not in run.used:
            return None
        return run.id

    def _driver_stderr(self, name: str, line: str) -> None:
        self._emit("log", self._active_id(name), source=name, text=line)

    def _notice(self, source: str | None, method: str, params: dict) -> None:
        """A notice of a worker: `source` is an instrument name, None for the experiment."""
        run = self._run
        if run is None or params.get("run") != run.id or run.finished.is_set():
            return  # another run's, or none
        label = "experiment" if source is None else source
        if method == "run.log":
            self._emit("log", run.id, source=label, text=params.get("text"))
        elif method == "run.paused":
            self._emit("paused", run.id, source=label, paused=params.get("paused"))
        elif source is not None:
            return  # a driver says no more than that
        elif method == "run.points":
            run.points_seen = True
            points = list(params.get("points") or [])
            run.points_total += len(points)
            self._actor.send(
                Observed(run.id, "points", run.points_total)
            )  # one per batch
            self._emit("points", run.id, points=points)
        elif method == "run.layout":
            if run.layout_seen or run.points_seen:  # the columns never change in a run
                self._emit(
                    "log",
                    run.id,
                    source="core",
                    text="The experiment sent a layout again, or after its first "
                    "point: ignored, the columns stay as they were.",
                    level="warning",
                    key="layout-again",
                    args={},
                )
                return
            run.layout_seen = True
            self._emit(
                "layout",
                run.id,
                columns=list(params.get("columns") or []),
                plots=list(params.get("plots") or []),
            )
            self._actor.send(
                Observed(
                    run.id,
                    "layout",
                    {
                        "columns": list(params.get("columns") or []),
                        "plots": list(params.get("plots") or []),
                    },
                )
            )
        elif method == "run.progress":
            self._emit(
                "progress", run.id, done=params.get("done"), total=params.get("total")
            )
            self._actor.send(
                Observed(run.id, "progress", (params.get("done"), params.get("total")))
            )
        elif method == "run.state":
            self._notice_state(
                run, params.get("state"), params.get("error"), params.get("started")
            )

    # instruments

    def instruments(self) -> dict[str, Status]:
        return self._instruments.all()

    def connect(self, name: str) -> Status:
        if self._borrowed:
            raise Refused(_BORROWED, "borrowed")
        return self._instruments.connect(name)

    def disconnect(self, name: str) -> None:
        if self._borrowed:
            raise Refused(_BORROWED, "borrowed")
        run = self._run
        if run is not None and not run.finished.is_set() and name in run.used:
            raise Refused(
                f"Instrument {name} is in use by the active run.",
                "instrument-in-run",
                (name,),
            )
        self._instruments.disconnect(name)

    # start

    def start(
        self,
        experiment: str,
        params: Mapping[str, object] | None = None,
        *,
        accept_no_limits: bool | Collection[str] = False,
        save: SaveTo | None = None,
        kept: Mapping[str, tuple[float | None, str]] | None = None,
        roles: Mapping[str, None | Pick | tuple[Pick, ...]] | None = None,
        confirmation: Sequence[object] = (),
    ) -> str:
        """Check, connect and begin the run; returns its id once the experiment is going.

        `roles` are the request's picks: a role's `Pick` (a list role: a tuple of them, in
        run order; an optional role: None or a `Pick`), each of a channel the bench gives that
        role, with the role's settings and at_end. None: every bench channel of a list role,
        the bench channel of any other, default settings and at_end values. A pick that does not
        fit refuses the start (`Refused.problems`).

        From the first instrument's `run.begin` on, whatever ends the start (an error, a
        timeout, a crash, a Stop from another thread, a Ctrl+C) takes one path: the
        experiment is killed, every instrument that began gets `safe` and then `run.end`,
        the record is closed, and the instruments are released. A start that fails before
        the experiment accepted it never started: no `safe` (but for an instrument it
        routed a call to), only `run.end`, and `RunResult.started` is False. A start that fails that way
        raises with the run's result (`Refused.run_result`); one that is stopped by a
        KeyboardInterrupt returns the id and the run ends "stopped". `stop()` from another
        thread during the checks ends the start with `StoppedBeforeStart`.

        A KeyboardInterrupt that lands inside this method is handled on a best-effort basis:
        it can arrive between any two lines. A program that wants Ctrl+C to be Stop should
        install a signal handler that sets a flag, and have another thread call `stop()`
        (the command line does).
        """
        return self._start(
            lambda: self._check(experiment, params, accept_no_limits, roles),
            accept_no_limits,
            kept,
            save,
            tuple(confirmation),
        )

    def start_analysis(
        self,
        analysis: str,
        params: Mapping[str, object] | None = None,
        *,
        inputs: Sequence[Mapping],
        sources: Sequence[Input],
        save: SaveTo,
        by_sample: Mapping[str, Mapping[str, object]] | None = None,
    ) -> str:
        """Begin an analysis of finished runs; returns its id once the worker is going.

        The runner path of `start` with no bench: no instrument is asked, lent or made safe.
        `inputs` is what `start` carries to the analysis (see `analyses.prepare`), `sources`
        the record's `source.inputs`; the record is saved as `save` says (an analysis is
        always saved). `by_sample` is `{field: {sample: value}}` for a sample field the samples
        differ on: the record's entry for it keeps `value` null and gains the per-sample values.
        Stop, a crash, an error and a timeout end it as they end a run.
        """
        return self._start(
            lambda: self._check_analysis(analysis, params),
            False,
            None,
            save,
            (),
            (
                list(inputs),
                list(sources),
                {k: dict(v) for k, v in (by_sample or {}).items()},
            ),
        )

    def _start(self, check, accept_no_limits, kept, save, confirmation, analysis=None):
        """`start`'s body; `check` says what runs, `analysis` the inputs of an analysis."""
        pending: _Run | None = None
        ctx: dict[str, bool] = {}  # over: start() is settled; again: Ctrl+C came again
        accepted = False  # the slot is ours: from here on, one way out
        try:
            try:
                # the one decision: closed, ending, active, or ours
                self._take_slot()
            except KeyboardInterrupt:  # the answer came (`ask` waits for it): accepted
                accepted = True
                raise
            accepted = True
            entry, bound, used, values, chosen = check()
            taken = self._take_over(bound, kept or {})
            pending = _Run(uuid.uuid4().hex[:12], bound, used)
            pending.picks = chosen
            self._remember(pending)
            pending.confirmation = confirmation
            pending.started_kept = taken
            if analysis is not None:
                pending.inputs, pending.sources, pending.by_sample = analysis
            self._folder = None
            if save is not None:
                missing = (
                    self._without_limits(bound, accept_no_limits)
                    if accept_no_limits
                    else []
                )
                self._open_record(pending, save, entry, values, missing)
            self._connect_used(used)
            self._record_instruments(pending)
            run = self._begin(pending, entry, values)
            self._start_over(False, ctx)
            return run.id
        except BaseException as exc:
            if not accepted:  # refused: the slot was never ours
                raise
            # One way out, whatever came and whenever (see `_settle`). A Ctrl+C that lands
            # inside it, or after `_begin` returned, only brings us back here.
            outcome: str | BaseException | None = None
            for _ in range(_SETTLE_TRIES):
                try:
                    outcome = self._settle(exc, pending, ctx)
                    break
                except KeyboardInterrupt:
                    ctx["again"] = True
            if outcome is None:  # interrupted over and over: nothing more can be said
                error = Refused(
                    "Interrupted again and again while the run was being ended: the "
                    "instruments may NOT be at their safe state.",
                    "interrupted-unsafe",
                )
                error.not_safe_unknown = True
                raise error from None
            if isinstance(outcome, str):
                return outcome
            if outcome is exc:
                raise
            raise outcome from None

    def _take_over(self, roles, kept: Mapping) -> tuple[str, ...]:
        """The bindings on a channel the bench keeps on (`start`'s `kept`, by `instrument:channel`
        text); a kept channel no role binds refuses the start."""
        bound = {_channel_text(i, c): name for name, (i, c) in roles.items()}
        for text, (value, unit) in kept.items():
            if text not in bound:
                shown = (
                    "at an unknown value" if value is None else f"at {value:.3f} {unit}"
                )
                role = self._bench_role(text)
                error = Refused(
                    f"{text} is kept on {shown}: zero it on the bench, or run an "
                    f"experiment that uses it.",
                    "kept",
                    (role or text, text, value, unit),
                )
                error.kept = (self._bench_role(text), text, value, unit)
                raise error
        return tuple(name for text, name in bound.items() if text in kept)

    def _refuse_absent(self, label: str) -> None:
        """Refuse a run that uses a list item bound to an instrument this PC lacks."""
        if label in self._bench.absent:
            raise Refused(
                f"{label} is bound to {self._bench.absent[label]}, "
                f"which this PC does not have.",
                "instrument-absent",
                (label, self._bench.absent[label]),
            )

    def _bench_role(self, text: str) -> str | None:
        """The bench role (a list role by its name) on the channel `text`, if any."""
        for name, (instrument, channel) in self._bench.roles.items():
            if _channel_text(instrument, channel) == text:
                return name
        for name, targets in self._bench.lists.items():
            for index, target in enumerate(targets):
                if _channel_text(*target) == text:
                    return f"{name}[{index}]"
        return None

    def _check(
        self,
        experiment,
        params,
        accept_no_limits: bool | Collection[str],
        picked: Mapping[str, object] | None = None,
    ):
        """Steps 2 to 5: nothing is touched. Returns entry, roles, used, values, picks."""
        try:
            entry = plugins.resolve(self.plugins, experiment, "experiment")
        except PluginNotFound as exc:
            raise _not_found(exc) from None
        warned: set[str] = set()
        self._warn(entry.plugin, warned)
        try:
            values = check_values(entry.spec.parameters, dict(params or {}))
        except ParameterError as exc:
            raise Refused(str(exc), "parameter", (str(exc),)) from None
        bench = self._bench
        roles: dict[str, tuple[str, str | None]] = {}
        chosen: dict[str, Chosen] = {}
        if picked is None:
            for item in entry.spec.roles:
                for name, (instrument, channel) in _bench_targets(item, bench):
                    self._refuse_absent(name)
                    self._check_pick(item, name, instrument, channel, warned)
                    roles[name] = (instrument, channel)
        else:
            decls = entry.spec.roles
            offered = {item.name: _offered(item, bench) for item in decls}
            found, problems = check_roles(
                decls,
                {
                    name: [_channel_text(*target) for target in targets]
                    for name, targets in offered.items()
                },
                picked,
                at_ends=self._allowed_at_ends,
            )
            if problems:
                raise _picks_refused(problems)
            by_name = {item.name: item for item in decls}
            for pick in found:
                item = by_name[pick.role]
                target = next(
                    t for t in offered[pick.role] if _channel_text(*t) == pick.channel
                )
                if item.shape == "list":  # the bench's own label of this channel
                    try:
                        self._refuse_absent(
                            f"{item.name}[{offered[item.name].index(target)}]"
                        )
                    except Refused as exc:
                        raise _picks_refused(
                            [
                                {
                                    "field": pick.binding,
                                    "message": str(exc),
                                    "code": "absent-instrument",
                                }
                            ]
                        ) from None
                self._check_pick(item, pick.binding, *target, warned)
                roles[pick.binding] = target
                chosen[pick.binding] = pick
            # the experiment's copy of a kind may allow more than the bound driver does
            for pick in found:
                if pick.at_end is None:
                    continue
                allowed = self._allowed_at_ends(by_name[pick.role], pick.channel)
                if pick.at_end not in allowed:
                    problems.append(
                        {
                            "field": pick.binding,
                            "message": f"'{pick.binding}': cannot end {pick.at_end!r}; "
                            f"choose from: {', '.join(allowed) or 'none'}",
                        }
                    )
            if problems:
                raise _picks_refused(problems)
        if isinstance(accept_no_limits, bool | type(None)):
            accepted = set(roles) if accept_no_limits else set()
        else:
            accepted = set(accept_no_limits)
        missing = bench.without_limits_at(
            target
            for name, target in roles.items()
            if target[1] is not None and name not in accepted
        )
        if missing:
            raise Refused(
                f"No limits are set for {', '.join(missing)}; the user must "
                f"accept a run without limits, or the bench must set them.",
                "no-limits",
                (", ".join(missing),),
            )
        used = [
            name for name in bench.instruments if name in {i for i, _ in roles.values()}
        ]
        return entry, roles, used, values, chosen

    def _check_analysis(self, analysis, params):
        """`_check` of an analysis: no roles, no bench, nothing touched."""
        try:
            entry = plugins.resolve(self.plugins, analysis, "analysis")
        except PluginNotFound as exc:
            raise _not_found(exc) from None
        self._warn(entry.plugin, set())
        try:
            values = check_values(entry.spec.parameters, dict(params or {}))
        except ParameterError as exc:
            raise Refused(str(exc), "parameter", (str(exc),)) from None
        return entry, {}, [], values, {}

    def _allowed_at_ends(self, item, channel: str) -> tuple[str, ...]:
        """The at_end values the driver bound to `channel` declares for the role's kind."""
        try:
            driver = self._bench.instruments[channel.partition(":")[0]].driver
            offer = plugins.resolve(self.plugins, driver, "driver").spec
        except KeyError, PluginNotFound:
            return ("zero", "keep")  # `_check_pick` says what is wrong with the binding
        decl = offer.kind_named(item.kind)
        return decl.at_end if decl is not None else ()

    def _check_pick(
        self,
        item,
        name: str,
        instrument: str,
        channel: str | None,
        warned: set[str],
    ) -> None:
        """Refuse when the channel bound to `name` (a role, or "role[i]" of a list role)
        cannot play what the experiment declares for it."""
        bench = self._bench
        kind = item.kind
        driver = bench.instruments[instrument].driver
        try:
            driver_entry = plugins.resolve(self.plugins, driver, "driver")
        except PluginNotFound as exc:
            raise Refused(
                f"The role '{name}' points at instrument {instrument}: {exc}",
                "role-driver",
                (name, instrument, exc.code or "plugin-unusable", dict(exc.facts)),
            ) from None
        self._warn(driver_entry.plugin, warned)
        offer = driver_entry.spec
        miss = offer.plays(channel, kind, item.methods)
        if miss is not None:
            if miss.code == "unknown-channel":
                raise Refused(
                    f"The role '{name}' points at channel '{channel}' of "
                    f"instrument {instrument}, which has channels: "
                    f"{', '.join(miss.detail) or 'none'}.",
                    "unknown-channel",
                    (name, channel, instrument, list(miss.detail)),
                )
            if miss.code == "missing-methods":
                raise Refused(
                    f"The role '{name}' needs a {kind} with "
                    f"{', '.join(item.methods)}; instrument {instrument} "
                    f"(driver {driver}) plays {kind} without: "
                    f"{', '.join(miss.detail)}.",
                    "wrong-kind",
                    (name, kind, kind, list(miss.detail)),
                )
            raise Refused(
                f"The role '{name}' needs a {kind}, but instrument {instrument} "
                f"(driver {driver}) plays: {', '.join(miss.detail) or 'nothing'}.",
                "wrong-kind",
                (name, kind, list(miss.detail)),
            )

    def _without_limits(
        self,
        roles: Mapping[str, tuple[str, str | None]],
        accept_no_limits: bool | Collection[str],
    ) -> list[str]:
        """The `instrument:channel` texts the record names as accepted without limits:
        those with none at all, and any role named in `accept_no_limits` (a loan
        applies the part of its limits the user did set, the role is still named)."""
        channeled = {name: target for name, target in roles.items() if target[1]}
        found = set(self._bench.without_limits_at(channeled.values()))
        if not isinstance(accept_no_limits, bool):
            for name in accept_no_limits:
                if name in channeled:
                    found.add(f"{channeled[name][0]}:{channeled[name][1]}")
        return sorted(found)

    def _warn(self, plugin_name: str, warned: set[str]) -> None:
        if plugin_name in warned:
            return
        warned.add(plugin_name)
        for plugin in self.plugins:
            if plugin.name == plugin_name:
                for text in plugin.warnings:
                    self._emit(
                        "warning",
                        None,
                        text=text,
                        key=getattr(text, "code", None),  # a line the app words itself
                        args=dict(getattr(text, "facts", {})),
                    )

    def _connect_used(self, used: Sequence[str]) -> None:
        for name in used:
            if self._borrowed:
                try:
                    status = self._instruments.status(name)
                except KeyError:
                    raise Refused(
                        f"Instrument {name} is not on this bench.",
                        "instrument-missing",
                        (name,),
                    ) from None
            else:
                status = self._instruments.connect(name)
            if status.state is not State.CONNECTED:
                why = f": {status.reason}" if status.reason else ""
                raise Refused(
                    f"Instrument {name} is not connected ({status.state.value}){why}",
                    "instrument-not-connected",
                    (name, status.state.value, str(status.reason or "")),
                )

    def _begin(self, run: _Run, entry, values) -> _Run:
        """Step 7: the run exists from here. `start` settles any failure (`_settle`).

        `run.begun` says which instruments have a run in their driver; `run.armed()` says
        when the run may have outputs up. Nothing here undoes anything: that is the safe path.
        """
        roles, used = run.roles, run.used
        gate = self._actor.ask(Reached(run.id))
        run.reached = gate is Gate.PROCEED
        if not run.reached:  # a Stop came to the model first
            raise StoppedBeforeStart("Stopped before the run started.")
        if run.folder is not None:
            self._actor.send(Observed(run.id, "folder", run.folder))
        kinds = _binding_kinds(entry, roles)
        run.kinds = kinds
        run.kind_decls = self._kind_decls(entry, roles, run.picks)
        run.lent = True
        try:
            self._instruments.lend(used)
        except Exception:
            run.lent = False  # nothing was lent
            raise
        for name in used:
            bindings = [
                {
                    "name": argument,
                    "channel": channel,
                    "kind": kinds[argument],
                    # a whole-instrument role has no limits of its own to give
                    "limits": (
                        self._bench.instruments[name].limits_for(channel)
                        if channel is not None
                        else {}
                    ),
                    **_at_end_of(run, argument),
                }
                for argument, (instrument, channel) in roles.items()
                if instrument == name
            ]
            run.bindings[name] = bindings
            run.beginning = name  # sent, not answered: it may have begun
            try:
                self._instruments.request(
                    name, "run.begin", run=run.id, bindings=bindings
                )
            except RemoteError as exc:
                run.beginning = None  # it answered: it did not begin
                raise Refused(
                    f"Instrument {name} refused the run: {exc.message}",
                    "instrument-refused-run",
                    (name, str(exc.message)),
                ) from None
            run.begun.append(name)
            run.beginning = None
        plugin = next(p for p in self.plugins if p.name == entry.plugin)
        python = environments.ensure(plugin.name, plugin.folder, **self._settings.env)
        worker = self._worker_factory(
            "experiment",
            worker_command(python, entry.ref),
            plugin.folder,
            on_notice=lambda method, params: self._notice(None, method, params),
            on_request=lambda method, params: self._serve(run, method, params),
            on_exit=lambda code: self._worker_exit(run, code),
            on_stderr=lambda line: self._emit(
                "log", run.id, source="experiment", text=line
            ),
        )
        run.worker = worker
        self._actor.send(WorkerSpawned(run.id))  # a Stop now arms the grace
        hello = worker.start(self._settings.hello_timeout)
        self._update_record(run, "made_by", {"sdk": hello.sdk})
        worker.check_declared(entry.spec, timeout=self._settings.hello_timeout)
        sent = (
            {"roles": _start_roles(entry, run)}
            if run.inputs is None
            else {"inputs": run.inputs}
        )
        try:
            worker.request(
                "start",
                timeout=self._settings.start_timeout,
                run=run.id,
                params=_wire(values),
                **sent,
            )
        except RemoteError as exc:
            problems = _problems_of(exc)
            if problems is not None:  # refused before any instrument call
                run.problems = problems
            data = exc.data
            error = data.get("error") if isinstance(data, Mapping) else None
            if isinstance(error, Mapping):  # the author's own error: type, file, line
                run.detail = dict(error)
            raise
        run.live = True
        try:
            self._actor.ask(WorkerUp(run.id))  # silent if a Stop came first
        except Refused:
            pass  # the run was claimed meanwhile
        run.started.set()
        if not worker.alive:  # it ended before we looked: its exit was not counted
            self._worker_exit(run, worker.exit_code)
        return run

    def _settle(
        self,
        exc: BaseException,
        pending: _Run | None,
        ctx: dict[str, bool],
    ) -> str | BaseException:
        """The one way a start that did not complete ends. Returns the run id (the run exists
        and Ctrl+C is Stop) or the exception `start` raises.

        Once an instrument's run.begin was sent (`pending.armed()`) the run is on the safe
        path: `_claim` with `abandon` (the experiment is killed first), then every instrument
        that began gets `safe` and `run.end`, the record is closed with the true outcome and
        the instruments are released, all on the run's own thread. Before that, only the run's
        own books are closed and no instrument is touched. It may be entered again after a
        further Ctrl+C landed inside it: every step is idempotent.

        A failed start gives `_run` back to the previous run only once the finishing thread
        has really ended; if it has not after `_SETTLE_WAIT`, the run stays the current one
        (no new start, `close()` waits for it) and the error says the state is unknown.
        """
        interrupted = isinstance(exc, KeyboardInterrupt)
        stopped = isinstance(exc, StoppedBeforeStart)
        known = _refusal(exc)
        error: BaseException = exc
        if known is not None and not isinstance(exc, Refused):
            error = _wrapped(exc, known)
            error.__cause__ = None
            error.__suppress_context__ = True
        if pending is not None and pending.armed():
            if interrupted:
                self._claim(pending, "stopped", None)
                self._start_over(False, ctx)
                self._note_held(pending, ctx)
                return pending.id
            reason = _reason(error, known) or str(exc) or type(exc).__name__
            self._claim(pending, "stopped" if stopped else "failed", reason)
            if pending.finished.wait(_SETTLE_WAIT):
                self._start_over(True, ctx)
                self._note_held(pending, ctx)  # the instruments are safe: Ctrl+C spent
                _carry(error, pending.result)
            else:
                self._start_over(False, ctx)
                error = _still_unsafe(reason)
            return error
        if interrupted:
            reason = "Interrupted before the run started."
        else:
            reason = _reason(error, known) or str(exc) or type(exc).__name__
        if pending is not None:
            self._abandon(
                pending, "stopped" if interrupted or stopped else "failed", reason
            )
        self._start_over(True, ctx)
        if ctx.get("again") and not interrupted:
            return KeyboardInterrupt()  # nothing was touched: let the user out
        return error

    def _take_slot(self) -> None:
        """The one decision on a start: closed, ending, active, or ours. Shared: made, and
        a Stop that came before this `start` is set aside (`stop_forgotten`)."""
        if self._shared:
            self.stop_forgotten = bool(self._actor.ask(StartEntered()))
        else:
            self._actor.ask(StartRequested())

    def _start_over(self, restore: bool, ctx: dict[str, bool]) -> None:
        """start() is over (once): another may begin. A failed start gives the last run back."""
        if ctx.get("over"):
            return
        ctx["over"] = True
        if self._shared:
            return  # the control ends its own start
        self._actor.send(StartOver(restore=restore))
        self._actor.wait(Cond.NOT_STARTING, _START_OVER_WAIT)

    def _note_held(self, run: _Run, ctx: dict[str, bool]) -> None:
        """Say that a further Ctrl+C was held back until the instruments were safe."""
        if ctx.get("again") and not ctx.get("noted"):
            ctx["noted"] = True
            self._emit(
                "log",
                run.id,
                source="core",
                text="Ctrl+C was pressed again while the instruments were being made "
                "safe; it was held back until they were.",
                key="ctrl-c-held",
                args={},
            )

    def _abandon(self, run: _Run, outcome: str, reason: str) -> None:
        """A start ended before any instrument began: close the run's story.

        No instrument is asked anything. Safe to repeat.
        """
        self._release(run)
        run.ending = True
        if run.reached:
            for event in (BodyEnded(run.id, outcome, reason), MadeSafe(run.id)):
                try:
                    self._actor.ask(event)
                except Refused:
                    pass
        elif run.writer is not None:
            self._log_unstarted(run, reason)  # no run events exist yet
        self._close_record(run, outcome, reason, True, ())
        self._record_closed(run)
        run.finished.set()

    # saving

    def run_folder(self) -> Path | None:
        """The folder of the current or last run, if it was saved."""
        return self._folder

    def _open_record(
        self,
        run: _Run,
        save: SaveTo,
        entry: plugins.PluginEntry,
        values: Mapping[str, object],
        missing: Sequence[str],
    ) -> None:
        """Make the run folder and its run.json; refuse the run if that fails."""
        spec = entry.spec
        units = {p["name"]: p.get("unit", "") for p in spec.parameters}
        # a parameter its `when` hides is not in `values`: it is not recorded (R14)
        shown = [p["name"] for p in spec.parameters if p["name"] in values]
        in_name = [n for n in spec.in_name if n in values]
        folder_name = names.run_folder_name(
            datetime.now(),
            names.plain_text(entry.name) or entry.ref,
            save.name,
            [(n, _shown_value(values[n]), units[n]) for n in in_name],
        )
        plugin = self._plugin(entry.plugin)
        kinds = _binding_kinds(entry, run.roles)
        for name in run.used:
            instrument = self._bench.instruments[name]
            driver = plugins.resolve(self.plugins, instrument.driver, "driver")
            limits = {
                argument: instrument.limits_for(channel)
                for argument, (owner, channel) in run.roles.items()
                if owner == name and channel is not None
            }
            run.instrument_rows.append(
                {
                    "name": name,
                    "plugin": driver.plugin,
                    "version": self._plugin(driver.plugin).version,
                    "sdk": None,
                    "address": instrument.address,
                    "identity": None,
                    "limits": limits,
                }
            )
        started = now_iso()
        run.layout_run = spec.layout
        if run.layout_run:  # the worker's `run.layout` notice brings them
            columns: list = []
            plots: list = []
        else:
            columns = [
                *(c.to_data() for c in spec.columns),
                {"name": "elapsed", "unit": "s"},
            ]
            plots = [_plot_json(plot) for plot in spec.plots]
        record = {
            "run": run.id,
            "name": save.name,
            "sample": save.sample,
            "notes": save.notes,
            "user": dict(save.user),
            "project": save.project_name,
            "made_by": {
                "kind": entry.kind,
                "plugin": entry.plugin,
                "version": plugin.version,
                "entry": entry.ref,
                "name": entry.name,
                "sdk": None,
            },
            "parameters": [],  # below, once the files are in the folder
            "columns": columns,
            "plots": plots,
            "in_name": in_name,
            "started": started,
            "offset": local_offset(),
            "error": None,
            "app": {
                "core": _core_version(),
                "system": platform.system(),
                "python": platform.python_version(),
            },
        }
        # the English `name` stays for the command line and older readers
        if save.name_parts:
            record["name_parts"] = dict(save.name_parts)
        bench = {
            "roles": self._record_roles(entry, run, kinds),
            "started_kept": list(run.started_kept),
            "instruments": run.instrument_rows,
            "safe": None,
            "not_safe": [],
            "no_limits": None,
        }
        if run.inputs is None:
            record["source"] = {"bench": bench}
        else:  # an analysis read runs: its source is them, no bench is described
            record["source"] = {"inputs": Inputs(tuple(run.sources)).to_json()}
        if run.layout_run:
            record["layout"] = True
        if run.confirmation:
            record["confirmation"] = list(run.confirmation)
        if missing:
            bench["no_limits"] = {
                "accepted": started,
                "instruments": list(missing),
                "text": _NO_LIMITS,
            }
        try:
            save.project.mkdir(parents=True, exist_ok=True)
            folder = names.unique_folder(save.project, folder_name)
        except OSError as exc:
            raise Refused(
                f"The run cannot be saved: could not make a folder in "
                f"{save.project}: {exc.strerror or exc}.",
                "save-folder",
                (str(save.project), str(exc.strerror or exc)),
            ) from None
        run.folder = folder
        try:
            record["parameters"] = self._record_parameters(
                spec, values, shown, folder, run.by_sample
            )
            run.writer = RecordWriter(folder, record)
        except BaseException as exc:
            # nothing else is in the folder this run made: take it away again
            shutil.rmtree(folder, ignore_errors=True)
            run.folder = None
            run.writer = None
            if isinstance(exc, RecordError):
                raise Refused(
                    f"The run cannot be saved: {exc}.", "save-record", (str(exc),)
                ) from None
            if isinstance(exc, OSError):
                raise Refused(
                    f"The run cannot be saved: could not write the input files in "
                    f"{folder}: {exc.strerror or exc}.",
                    "save-inputs",
                    (str(folder), str(exc.strerror or exc)),
                ) from None
            raise
        self._folder = folder
        self._recording = run
        if missing:
            self._core_line(run, "warning", _NO_LIMITS, key="no-limits", args={})

    @staticmethod
    def _record_parameters(
        spec, values, shown, folder: Path, by_sample: Mapping | None = None
    ) -> list[dict]:
        """The parameters the run used; each file is copied to `inputs/` first (F7) and
        recorded with the hash of the bytes written."""
        specs = {p["name"]: p for p in spec.parameters}
        taken: set[str] = set()
        rows = []
        for name in shown:
            value = values[name]
            row = {"name": name, "value": value, "unit": specs[name].get("unit", "")}
            if value is None and by_sample and by_sample.get(name):
                row["by_sample"] = dict(by_sample[name])
            if isinstance(value, File):
                stored = _input_name(value.name, taken)
                inputs = folder / INPUTS_DIR
                inputs.mkdir(exist_ok=True)
                written = bytes(value.data)
                (inputs / stored).write_bytes(written)
                row.update(
                    value=value.name,
                    sha256=hashlib.sha256(written).hexdigest(),
                    size=len(written),
                    path=f"inputs/{stored}",
                )
            rows.append(row)
        return rows

    def _record_roles(self, entry, run: _Run, kinds: Mapping[str, str]) -> list[dict]:
        """One row per binding: where it is, its settings (hidden ones left out) and its
        at_end; `kept` comes at the end."""
        try:
            decls = self._kind_decls(entry, run.roles, run.picks)
        except Exception:  # the checks passed: only a stale bench gets here
            decls = {}
        items = {
            name: item for item, bound in _picks(entry, run.roles) for name in bound
        }
        rows = []
        for argument, (owner, channel) in run.roles.items():
            chosen = run.picks.get(argument)
            if chosen is not None:
                settings = dict(chosen.settings)
            else:
                settings, _ = _check_each(items[argument].settings, {})
            kind_decl = decls.get(argument)
            at_end = kind_decl[1] if kind_decl is not None else None
            if chosen is not None and chosen.at_end is not None:
                at_end = chosen.at_end
            rows.append(
                {
                    "name": argument,
                    "kind": kinds[argument],
                    "instrument": owner,
                    "channel": channel,
                    "settings": settings,
                    "at_end": at_end,
                    "limit_units": dict(kind_decl[0].limit_units) if kind_decl else {},
                    "kept": None,
                }
            )
        return rows

    def _plugin(self, name: str) -> Plugin:
        return next(p for p in self.plugins if p.name == name)

    def _record_instruments(self, run: _Run) -> None:
        """After connecting: put each instrument's identity and SDK in the record."""
        if run.writer is None or run.inputs is not None:
            return
        for row in run.instrument_rows:
            row["identity"] = self._instruments.status(row["name"]).identity
            row["sdk"] = self._instruments.sdk_version(row["name"])
            row["simulated"] = self._simulated(row["name"])
        try:
            run.writer.update(
                source=bench_changed(run.writer.record, instruments=run.instrument_rows)
            )
        except RecordError as exc:
            raise Refused(
                f"The run cannot be saved: {exc}.", "save-record", (str(exc),)
            ) from None

    def _simulated(self, name: str) -> bool:
        """Whether the driver of instrument `name` is a simulated one (its manifest says)."""
        try:
            driver = self._bench.instruments[name].driver
            return plugins.resolve(self.plugins, driver, "driver").simulated
        except KeyError, PluginNotFound:
            return False

    def _update_record(self, run: _Run, key: str, fields: Mapping) -> None:
        """Merge `fields` into a record block while the run is live."""
        self._io.call(self._update_block, run, key, fields)

    def _update_block(self, run: _Run, key: str, fields: Mapping) -> None:
        """On the io lane."""
        if run.writer is None:
            return
        try:
            run.writer.update(**{key: {**run.writer.record[key], **fields}})
        except RecordError as exc:
            self._save_failed(run, exc)

    def _save_problem(self, run: _Run) -> str | None:
        """The message of a failed write in `run`, if any (after every write emitted so far)."""
        return self._io.call(self._save_error, run)  # type: ignore[return-value]

    def _save_error(self, run: _Run) -> str | None:
        """On the io lane."""
        if run.save_error is None and run.writer is not None:
            failure = run.writer.failed
            if failure is not None:
                run.save_error = _unsaved(failure)
        return run.save_error

    def _save_failed(self, run: _Run, exc: RecordError) -> None:
        """A write failed: say so once and stop the run (from a thread of its own). On the
        io lane."""
        if run.save_error is not None:
            return
        run.save_error = _unsaved(exc)
        text = run.save_error
        self._emit("log", run.id, source="core", text=text, level="error")
        threading.Thread(
            target=self._stop_unsaved, args=(run,), name="nanoapp-unsaved", daemon=True
        ).start()

    def _stop_unsaved(self, run: _Run) -> None:
        try:
            self.stop()
        except Exception:
            pass

    def _record_event(self, kind: str, run_id: str, data: Mapping) -> None:
        """Write what an event of the saved run tells (on the emitting thread)."""
        run = self._recording
        if run is None or run.id != run_id or run.writer is None:
            return
        try:
            if kind == "points":
                run.writer.points(data["points"])
            elif kind in ("log", "warning"):
                source = str(data.get("source") or "core")
                if source not in ("experiment", "core"):
                    source = f"driver:{source}"
                level = "warning" if kind == "warning" else data.get("level", "info")
                run.writer.log(
                    level,
                    source,
                    str(data.get("text")),
                    where=data.get("where"),
                    key=data.get("key"),
                    args=data.get("args"),
                )
            elif kind == "run":
                self._record_state(run, data)
            elif kind == "layout" and run.layout_run:
                run.writer.update(
                    columns=[
                        *data["columns"],
                        {"name": "elapsed", "unit": "s"},
                    ],
                    plots=[_plot_json(plot) for plot in data["plots"]],
                )
        except RecordError as exc:
            self._save_failed(run, exc)

    def _record_state(self, run: _Run, data: Mapping) -> None:
        assert run.writer is not None
        state = data["state"]
        self._core_line(
            run, "info", f"State: {state}", key="state", args={"state": state}
        )
        if state not in ("done", "stopped", "failed") or not data.get("error"):
            return
        if data["error"] == run.save_error:
            return  # already logged when the write failed
        detail = data.get("error_detail")
        detail = detail if isinstance(detail, Mapping) else {}
        core = run.lost is not None or not detail or detail.get("type") in _CORE_ERRORS
        where = None
        if detail.get("file"):
            where = f"{Path(str(detail['file'])).name}:{detail.get('line')}"
        self._core_line(
            run,
            "error",
            str(data["error"]),
            source="core" if core else "experiment",
            where=where,
            **_error_key(data["error"]),
        )

    def _core_line(
        self,
        run: _Run,
        level: str,
        text: str,
        *,
        source: str = "core",
        where: str | None = None,
        key: str | None = None,
        args: Mapping[str, object] | None = None,
    ) -> None:
        """A line of the run's own log: a "log" event, so the file and the window get the same.
        A run that is not saved has no such log: it says nothing. `key` and `args` let the
        app word the line; `text` stays the English."""
        if run.writer is None:
            return
        extra = {} if where is None else {"where": where}
        if key is not None:
            extra.update(key=key, args=dict(args or {}))
        self._emit("log", run.id, source=source, text=text, level=level, **extra)

    def _log_unstarted(self, run: _Run, reason: str) -> None:
        """The log of a start that failed before the run had a state machine."""
        self._core_line(run, "error", str(reason), **_error_key(reason))
        self._core_line(
            run, "info", "State: failed", key="state", args={"state": "failed"}
        )

    def _close_record(
        self,
        run: _Run,
        state: str,
        error: str | None,
        safe: bool,
        not_safe: Sequence[str],
    ) -> None:
        """Write the ending of a saved run and seal its table; never raises. Done on the io
        lane, so after every point emitted before it and before the caller goes on."""
        self._io.call(self._close_written, run, state, error, safe, not_safe)

    def _close_written(
        self,
        run: _Run,
        state: str,
        error: str | None,
        safe: bool,
        not_safe: Sequence[str],
    ) -> None:
        """On the io lane."""
        writer = run.writer
        if writer is None or run.record_closed:
            return
        run.record_closed = True
        # an analysis has no bench to close: its source stays as it was opened
        closing = (
            {}
            if run.inputs is not None
            else {
                "source": bench_changed(
                    writer.record,
                    safe=safe,
                    not_safe=list(not_safe),
                    roles=_with_kept(
                        writer.record["source"]["bench"]["roles"], run.kept_channels
                    ),
                )
            }
        )
        record = writer.close(
            state=state,
            ended=now_iso(),
            **closing,
            error=None if error is None else str(error),
            **_error_coded(error),
            ran=not run.unstarted(),
            **({"problems": [dict(p) for p in run.problems]} if run.problems else {}),
        )
        folder = run.folder
        assert folder is not None
        try:
            warnings = table.seal(folder, record)
        except Exception as exc:  # the journal stays; the run's outcome does not change
            warnings = [
                f"The points table could not be made: {exc}. The journal is kept."
            ]
        if warnings:
            try:
                table.append_log(folder, warnings)
            except OSError:
                pass
        if self._recording is run:
            self._recording = None

    # during the run

    def _serve(self, run: _Run, method: str, params: dict) -> object:
        """A request of the experiment worker: `kind.call`, passed to the instrument."""
        if method != "kind.call":
            raise LookupError(f"no method {method!r}")
        if params.get("run") != run.id:
            raise RemoteError("StaleRun", f"run {params.get('run')!r} is not active")
        name = params.get("name")
        target = run.roles.get(name)
        if target is None:
            raise RemoteError(
                "ParameterError",
                f"the run has no role '{name}'; its roles are: "
                f"{', '.join(run.roles) or 'none'}",
            )
        instrument = target[0]
        if run.ending or run.claimed():  # cheap: the model decides what is close
            raise RemoteError("StaleRun", f"run {run.id!r} is ending")
        added = instrument not in run.routed
        run.routed.add(instrument)  # before the model is asked: the ending must see it
        try:
            self._actor.ask(CallRouted(run.id, instrument))
        except Refused as exc:  # claimed meanwhile, or not active: `safe` may be asked
            if added:
                run.routed.discard(instrument)
            raise RemoteError("StaleRun", str(exc)) from None
        try:
            return self._instruments.request(
                instrument,
                "call",
                quiet=self._bench.instruments[instrument].call_timeout,
                run=run.id,
                name=name,
                method=params.get("method"),
                args=params.get("args", []),
            )
        except InstrumentLost as exc:
            lost = self._note_lost(run, instrument, exc)
            self._actor.send(LostEvent(run.id, lost))  # the model stops the run
            raise RemoteError("InstrumentLost", str(exc)) from exc

    def _signal(self, run: _Run, method: str) -> None:
        """Tell the experiment worker and every instrument in use (no answer awaited)."""
        worker = run.worker
        if worker is not None:
            try:
                worker.notify(method, run=run.id)
            except WorkerDied:
                pass
        for name in run.used:
            self._instruments.notify(name, method, run=run.id)

    def _current(self, action: str) -> _Run:
        run = self._run
        if run is None or run.finished.is_set():
            raise Refused(f"Cannot {action}: no run is active.", "no-run")
        return run

    def pause(self) -> None:
        self._actor.tell(
            PauseRequested()
        )  # the lane tells the experiment and instruments

    def resume(self) -> None:
        self._actor.tell(ResumeRequested())

    def set_notes(self, text: str) -> None:
        """Change the notes of the run that is going, through its record writer.

        Refused when no run is going, the run is not saved, its record is already closed
        or failed (the notes were not applied: never a silent nothing). Whatever the run
        saved before is kept; the notes are in run.json at once. Written by the io lane, in
        order with the points: when it returns, every point emitted before it is on disk.
        It never waits on the run, only on the writes queued before it.
        """
        run = self._current("change the notes of")
        self._io.call(self._write_notes, run, text)

    def _write_notes(self, run: _Run, text: str) -> None:
        """On the io lane."""
        writer = run.writer
        if writer is None or run.record_closed:
            raise Refused(
                "The run is not saved, or its record is already closed.",
                "record-closed",
            )
        try:
            writer.update(notes=text)
        except RecordError as exc:
            self._save_failed(run, exc)
        else:
            if writer.failed is not None or writer.record.get("notes") != text:
                raise Refused(
                    "The notes could not be written: the record is closed.",
                    "notes-not-written",
                )

    def log(self, text: str, *, level: str = "info") -> None:
        """Add a line from the core to the log of the run that is going (and its events).

        `level` is debug, info, warning or error. Refused when no run is going.
        """
        if level not in ("debug", "info", "warning", "error"):
            raise ValueError(f"Unknown log level {level!r}")
        run = self._current("log to")
        self._emit("log", run.id, source="core", text=text, level=level)

    def stop(self) -> bool:
        """Ask the run to stop. True if a Stop was started (or, while a start is still
        checking or connecting, remembered: that start then ends with `StoppedBeforeStart`).

        Call it from any thread; do not call it from inside a signal handler, which may have
        interrupted code holding a lock of the runner: let the handler set a flag and have
        another thread call `stop()`.
        """
        try:
            return bool(self._actor.tell(StopRequested()))
        except Exception:
            return False

    def _arm_grace(self, run: _Run) -> threading.Timer:
        """Start the clock after which an experiment that ignores Stop is killed: when it
        runs out the model is told, and decides."""
        timer = threading.Timer(
            self._settings.stop_grace, self._actor.send, args=(GraceOver(run.id),)
        )
        timer.name = "nanoapp-grace"
        timer.daemon = True
        run.timer = timer
        timer.start()
        return timer

    def _kill_overdue(self, run: _Run) -> None:
        """Kill the experiment's worker: it ignored Stop for the whole grace (said in
        the log), or the run is abandoned."""
        worker = run.worker
        if worker is None:
            return
        facts = run.facts()
        if facts is not None and facts.overdue:  # not for an abandon: no grace ran out
            self._emit(
                "log",
                run.id,
                source="core",
                text=f"The experiment did not stop within {self._settings.stop_grace:g} s; "
                f"its process is killed.",
                key="stop-overdue",
                args={"seconds": self._settings.stop_grace},
            )
        worker.kill()

    # the end

    def _worker_exit(self, run: _Run, code: int | None) -> None:
        """The experiment's process is gone (runs on the worker's watcher thread)."""
        if run.ending or not run.live:
            return
        tail = run.worker.stderr_tail()[-_STDERR_LINES:] if run.worker else []
        facts = run.facts()
        if facts is not None and facts.overdue:
            text = Coded(
                f"The experiment did not stop within {self._settings.stop_grace:g} s "
                f"and its process was killed.",
                "worker-overdue",
                detail=[f"{self._settings.stop_grace:g}"],
            )
        else:
            noun = "analysis" if run.inputs is not None else "experiment"
            sentence = f"The {noun}'s process ended unexpectedly (exit code {code})."
            lines = " / ".join(tail)
            if tail:
                sentence += " Its last lines: " + lines
            text = Coded(sentence, "worker-exited", detail=[str(code), lines, noun])
        self._actor.send(WorkerExited(run.id, code, text))

    def _notice_state(
        self, run: _Run, state: object, error: object, started: object = True
    ) -> None:
        """The experiment reported how it ended."""
        detail = error if isinstance(error, Mapping) else None
        if started is False:  # the worker says it never got as far as starting
            run.never_started = True
        if state not in ("done", "stopped", "failed"):
            state = "failed"
            detail = {
                "type": "ProtocolError",
                "message": "the experiment's end is unclear",
            }
        self._actor.send(
            WorkerReportedEnd(
                run.id,
                str(state),
                _describe(detail) if detail else None,
                detail,
                started is not False,
            )
        )

    def _claim(self, run: _Run, outcome: str, reason: str | None) -> None:
        """A start that did not complete, once an instrument may have begun: the model claims
        the ending (the experiment is killed before the instruments are made safe).
        Safe to call again, and again after an interrupt: the model claims once."""
        kind = "stopped" if outcome == "stopped" else "failed"
        self._actor.send(StartFailed(run.id, kind, reason, True))  # type: ignore[arg-type]

    def _release(self, run: _Run) -> None:
        """Give back the instruments lent to the run (once)."""
        if run.lent:
            run.lent = False
            self._instruments.release(run.used)

    def _note(self, run: _Run, notes: list[str], text: str) -> None:
        """An error of the ending itself, swallowed so the ending goes on: kept and logged."""
        notes.append(text)
        try:
            self._emit("log", run.id, source="core", text=text, level="error")
        except Exception:
            pass

    def _finish(self, run, outcome, error, detail, abandon=False) -> None:
        """The one ending of a run. No step may stop the others: each is guarded, and the
        instruments' `safe` comes before anything that can fail for another reason."""
        notes: list[str] = []  # errors of the ending itself
        not_safe: tuple[str, ...] = ()
        made_safe = False
        failure: str | None = None  # why the ending says the run failed, if it does
        try:
            if abandon and run.worker is not None:
                self._guard(run, notes, "kill the experiment", run.worker.kill)
            run.started.wait(_STARTED_WAIT)
            timer = run.timer
            facts = run.facts()
            failure = None if facts is None else facts.lost  # an instrument was lost
            if timer is not None:
                self._guard(run, notes, "cancel the stop timer", timer.cancel)
            crashed = outcome == "crashed"
            unsaved = self._guard(
                run, notes, "look for a failed write", self._save_problem, run
            )
            if unsaved is not None:  # the data was not kept: the run failed
                failure = unsaved
                detail = {"type": "RecordError", "message": unsaved}
            if failure is not None:
                error = failure
            run.detail = detail if detail is not None else run.detail
            if crashed:  # a call still running must end
                self._guard(
                    run, notes, "signal the stop", self._signal, run, "run.stop"
                )
            # a run that never started has nothing to make safe, but an instrument it
            # routed a call to
            if run.safe_targets():
                not_safe = self._make_safe(run, notes)
                if not not_safe:
                    self._guard(run, notes, "log the outputs", self._log_zero, run)
                self._guard(run, notes, "log the kept outputs", self._log_kept, run)
            made_safe = True
            for name in run.touched():
                if name in run.lost_names:
                    continue  # its run ended in `_recover`, or it is not there
                try:
                    self._instruments.request(name, "run.end", run=run.id)
                except Exception as exc:
                    if (
                        getattr(exc, "type", None) == "StaleRun"
                        and name not in run.begun
                    ):
                        continue  # its begin never arrived
                    self._note(run, notes, f"run.end of {name} failed: {exc}")
            self._guard(
                run,
                notes,
                "report the instruments safe",
                self._actor.ask,
                MadeSafe(run.id, tuple(not_safe), failed=failure),
            )
            run.final_seen.wait(_FINAL_WAIT)
        except Exception as exc:  # nothing above should get here; if it does, say so
            self._note(run, notes, f"the ending failed: {type(exc).__name__}: {exc}")
        finally:
            self._end_of(run, error, not_safe, made_safe, notes)

    def _guard(self, run: _Run, notes: list[str], what: str, step, *args):
        """Call `step`; an error is recorded (in `notes` and the log) and the ending goes on."""
        try:
            return step(*args)
        except Exception as exc:
            self._note(run, notes, f"could not {what}: {type(exc).__name__}: {exc}")
            return None

    def _end_of(self, run, error, not_safe, made_safe, notes) -> None:
        """The last steps of every ending; each in its own `finally`, `finished` the last."""
        result: RunResult | None = None
        try:
            try:
                worker = run.worker
                if worker is not None:
                    try:
                        worker.stop(2.0)
                    except Exception as exc:
                        self._note(run, notes, f"could not stop the experiment: {exc}")
                        self._guard(run, notes, "kill the experiment", worker.kill)
            finally:
                try:
                    self._release(run)
                except Exception as exc:
                    self._note(run, notes, f"could not release: {exc}")
            final = run.final
            if final is not None:
                state, text = final.new, final.error
                safe, unsafe = bool(final.safe), final.not_safe
            else:  # the machine did not finish: say what the ending knows
                state, text = RunState.FAILED, error
                unsafe = tuple(not_safe)
                safe = made_safe and not unsafe
                if made_safe and not unsafe:
                    pass
                elif not unsafe:
                    unsafe = ("the instruments were not made safe",)
            if notes:
                extra = "; ".join(notes)
                text = f"{text} ({extra})" if text else extra
            result = RunResult(
                run=run.id,
                state=state,
                error=text,
                error_detail=run.detail,
                safe=safe,
                not_safe=unsafe,
                folder=run.folder,
                kept=dict(run.kept_channels),
                keep_zeroed=tuple(
                    argument
                    for argument, _decl, at_end in _brought_to_zero(run)
                    if at_end == "keep" and safe
                ),
                started_kept=run.started_kept,
                problems=run.problems,
                started=not run.unstarted(),
                safed=tuple(run.safe_targets()),
                bound={
                    name: _channel_text(owner, channel)
                    for name, (owner, channel) in run.roles.items()
                },
            )
            try:
                self._close_record(
                    run,
                    state.value,
                    result.error,
                    result.safe,
                    result.not_safe,
                )
            except Exception as exc:
                self._note(run, notes, f"could not close the record: {exc}")
        finally:
            run.result = result
            self._record_closed(run)
            run.finished.set()

    def _make_safe(self, run: _Run, notes: list[str] | None = None) -> tuple[str, ...]:
        """`safe` on each instrument that began, each on its own; the texts of failures.

        Nothing an instrument (or the bookkeeping around it) raises keeps `safe` from the
        ones after it.
        """
        not_safe: list[str] = []
        for name in run.safe_targets():
            try:
                not_safe += self._safe_one(run, name)
            except Exception as exc:
                text = f"{name}: could not be made safe: {type(exc).__name__}: {exc}"
                not_safe.append(text)
                self._note(run, notes if notes is not None else [], text)
        return tuple(not_safe)

    def _kind_decls(
        self,
        entry,
        roles: Mapping[str, tuple[str, str | None]],
        picks: Mapping[str, Chosen] | None = None,
    ) -> dict[str, tuple[KindSpec, str | None]]:
        """Each role's kind as its bound driver declares it, and how the role ends.

        The at_end is the role's own `at_end` or else the kind's first one; None when the
        driver does not declare the kind.
        """
        found = {}
        for item, bound in _picks(entry, roles):
            for name in bound:
                instrument, _channel = roles[name]
                driver = self._bench.instruments[instrument].driver
                offer = plugins.resolve(self.plugins, driver, "driver").spec
                decl = offer.kind_named(item.kind)
                if decl is None:
                    continue
                pick = (picks or {}).get(name)
                at_end = pick.at_end if pick is not None else None
                if at_end is None and item.at_end:
                    at_end = item.at_end[0]
                if at_end is None and decl.at_end:
                    at_end = decl.at_end[0]
                found[name] = (decl, at_end)
        return found

    def _log_zero(self, run: _Run) -> None:
        """Say, in the run's log, which outputs the safe state brought to zero and to what."""
        brought = _brought_to_zero(run)
        zeroed = [
            f"{argument} {decl.zero:.3f} {decl.setting[1]}"
            for argument, decl, _at_end in brought
        ]
        if zeroed:
            outputs = [
                {"name": argument, "value": decl.zero, "unit": decl.setting[1]}
                for argument, decl, _at_end in brought
            ]
            self._core_line(
                run,
                "info",
                f"Outputs brought to zero: {', '.join(zeroed)}",
                key="outputs-zeroed",
                args={"outputs": outputs},
            )

    def _log_kept(self, run: _Run) -> None:
        """Say, in the run's log, which outputs the run left on and at what."""
        for binding, item in run.kept_channels.items():
            if isinstance(item, Mapping):
                value, unit = item.get("value"), str(item.get("unit") or "")
                self._core_line(
                    run,
                    "info",
                    kept_text(binding, value, unit),
                    key="kept-on",
                    args={"name": binding, "value": value, "unit": unit},
                )

    def _safe_one(self, run: _Run, name: str) -> list[str]:
        if name not in run.lost_names:
            try:
                return self._ask_safe(run, name)
            except InstrumentLost as exc:
                lost = self._note_lost(run, name, exc)
                self._actor.send(LostEvent(run.id, lost))  # the run ends FAILED
            except RemoteError as exc:
                if exc.type == "StaleRun" and name not in run.begun:
                    return []  # its begin never arrived: nothing to make safe
                return [
                    self._driver_said(
                        run,
                        name,
                        f"{name}: {exc.type}: {exc.message}",
                        exc.message,
                        where=name,
                    )
                ]
            except Exception as exc:
                return [f"{name}: {type(exc).__name__}: {exc}"]
        return self._recover(run, name)

    def _ends_failed(self, run: _Run) -> bool:
        """Whether `run` ends failed: FAILED until its body ended DONE or STOPPED (a run the
        user stopped stays STOPPED even if the process then crashed), and always when an
        instrument was lost."""
        status = self._actor.snapshot().slot.run
        if status is None or status.id != run.id:
            return True
        if run.lost_names:  # found lost here: the model may not have heard yet
            return True
        if status.lost:  # the machine ends a run with a lost instrument FAILED
            return True
        return status.outcome not in (RunState.DONE, RunState.STOPPED)

    def _ask_safe(self, run: _Run, name: str) -> list[str]:
        """One `safe` call; the texts of the roles that did not reach it."""
        reply = self._instruments.request(
            name,
            "safe",
            quiet=self._bench.instruments[name].call_timeout,
            run=run.id,
            failed=self._ends_failed(run),  # a kept channel goes to zero too
        )
        results = reply.get("results") if isinstance(reply, dict) else None
        if isinstance(reply, dict):  # channels the driver left as they are (step 3b-2)
            run.kept_channels.update(reply.get("kept") or {})
        texts = []
        for argument, message in (results or {}).items():
            if message is None:
                continue
            target = run.roles.get(argument, (name, None))
            where = name if target[1] is None else f"{name}:{target[1]}"
            texts.append(
                self._driver_said(
                    run,
                    name,
                    f"{argument} ({where}): {message}",
                    message,
                    role=argument,
                    where=where,
                )
            )
        return texts

    def _driver_said(
        self, run: _Run, name: str, text: str, said: object, **facts: object
    ) -> Coded:
        """A `safe` failure that is the driver's own words: the sentence as a `Coded`
        (`driver-said`, the words in `detail`) so the app labels them as the plugin's, and a
        log line carrying the same code and facts, which is what a saved run keeps."""
        facts = {"detail": str(said), **facts}
        self._emit(
            "log",
            run.id,
            source="core",
            text=f"{name}: could not be brought to its safe state: {text}",
            key="not-safe",
            args={
                "name": name,
                "problem": text,
                "problemCode": "driver-said",
                "problemFacts": facts,
            },
        )
        return Coded(text, "driver-said", **facts)

    def _note_lost(self, run: _Run, name: str, exc: InstrumentLost) -> Coded:
        """Remember (once) that `name` is lost in this run, and say so. Returns why the run
        fails: the sentence as a `Coded` (`stopped-answering`, with the facts of the log line),
        so the app words it in its own language."""
        status = self._instruments.status(name)
        reason = status.reason if status.state is State.NOT_RESPONDING else None
        reason = reason or exc.reason or str(exc)
        facts = {
            "name": name,
            "reason": str(reason),
            "reasonCode": getattr(reason, "code", ""),
            "reasonFacts": dict(getattr(reason, "facts", {})),
        }
        lost = Coded(str(exc), "stopped-answering", **facts)
        if run.lost_names.setdefault(name, reason) is not reason:
            return lost  # said already
        self._emit(
            "log",
            run.id,
            source="core",
            text=f"{name} stopped answering: {reason}",
            key="stopped-answering",
            args=facts,
        )
        return lost

    def _recover(self, run: _Run, name: str) -> list[str]:
        """Start a lost instrument again and make it safe; texts of what failed."""
        problem: str | None = None
        try:
            self._instruments.reconnect(name)
        except Exception as exc:
            problem = f"{type(exc).__name__}: {exc}"
        status = self._instruments.status(name)
        if problem is None and status.state is not State.CONNECTED:
            problem = status.reason or status.state.value
        texts: list[str] = []
        if problem is None:
            self._emit(
                "log",
                run.id,
                source="core",
                text=f"{name} was started again and reconnected",
                key="restarted",
                args={"name": name},
            )
            try:
                self._instruments.request(
                    name, "run.begin", run=run.id, bindings=run.bindings[name]
                )
                texts = self._ask_safe(run, name)
                self._instruments.request(name, "run.end", run=run.id)
            except InstrumentLost as exc:
                problem = str(exc)
            except RemoteError as exc:
                problem = f"{exc.type}: {exc.message}"
            except Exception as exc:
                problem = f"{type(exc).__name__}: {exc}"
        if problem is None and not texts:
            self._emit(
                "log",
                run.id,
                source="core",
                text=f"{name} is at its safe state",
                key="safe",
                args={"name": name},
            )
            return []
        if problem is None:
            return texts
        text = f"{name}: could not be brought to its safe state: {problem}"
        self._emit(
            "log",
            run.id,
            source="core",
            text=text,
            key="not-safe",
            args={"name": name, "problem": problem},
        )
        return [text]

    def _remember(self, run: _Run) -> None:
        """The model's effects name a run by id: keep the current and the previous one, and
        the ones that may still be delivering."""
        slot = self._actor.snapshot().slot
        keep = {s.id for s in (slot.run, slot.previous) if s is not None}
        for other in [
            r for r in self._by_id.values() if r.finished.is_set() and r.id not in keep
        ]:
            del self._by_id[other.id]
        run.actor = self._actor
        self._by_id[run.id] = run

    def _changed(self, change: Change) -> None:
        run = self._by_id.get(change.run)
        if run is not None:
            self._run_changed(run, change)

    def _record_closed(self, run: _Run) -> None:
        """Tell the model the ending is over: the slot may be taken again."""
        if not run.reached:
            return
        try:
            self._actor.ask(RecordClosed(run.id, steps=self._steps), _FINAL_WAIT)
        except Refused, RuntimeError, TimeoutError:
            pass

    def _run_changed(self, run: _Run, change: Change) -> None:
        data: dict[str, object] = {
            "state": change.new.value,
            "error": change.error,
            "safe": change.safe,
            "not_safe": list(change.not_safe),
        }
        if change.new in FINAL:
            data["error_detail"] = run.detail
            run.final = change
        self._emit("run", run.id, **data)
        if change.new in FINAL:
            run.final_seen.set()

    def worker_pids(self) -> list[int]:
        """The process ids of every worker alive: the drivers' and the experiment's."""
        pids = self._instruments.pids()
        run = self._run
        worker = None if run is None else run.worker
        if worker is not None and worker.alive and worker.pid is not None:
            pids.append(worker.pid)
        return pids

    def kill_experiment(self) -> bool:
        """Kill the experiment's process of the run that is going (the drivers' are not
        touched) and say whether none is alive afterwards. True too when there is none."""
        run = self._run
        worker = None if run is None else run.worker
        if worker is None:
            return True
        try:
            worker.kill()
        except Exception:
            pass
        return not worker.alive

    def wait(self, timeout: float | None = None) -> RunResult | None:
        """The result of the current or last run; None if it is not over in time."""
        run = self._run
        if run is None or not run.finished.wait(timeout):
            return None
        return run.result

    # closing

    def close(self) -> None:
        """Stop an active run (or a start still checking), wait for it to end safely, then
        close everything. With a shared actor the control owns the slot,
        its start and its ending: this runner's run is stopped, and only what the runner
        holds is let go."""
        if self._shared:
            run = (
                self._run
            )  # a run of this runner still going: stopped, waited for, killed
            if run is not None and run.reached and not run.finished.is_set():
                self.stop()
                if not self._actor.wait(
                    Cond.FINISHED, _CLOSE_WAIT + self._settings.stop_grace
                ):
                    if run.worker is not None:
                        run.worker.kill()
            if (
                run is not None
                and run.reached
                and not run.ending
                and not run.finished.is_set()
            ):
                # an abandoned run: the model left its phases before the experiment's
                # end was heard, so nobody claimed the ending; whoever waits for the
                # run is let go, with no result
                run.finished.set()
            self._close_resources()
            self._resources_closed.wait(_CLOSE_WAIT)
            self._io.close(5.0)
            self._notifier.close(5.0)
            return
        try:
            self._actor.ask(
                CloseRequested()
            )  # a start in its checks ends before it begins
        except Refused:  # closed already
            return
        if not self._actor.wait(Cond.OVER, _CLOSE_WAIT + self._settings.stop_grace):
            run = self._run  # it would not end: its process goes
            if run is not None and run.worker is not None:
                run.worker.kill()
        self._close_resources()  # the model asks for it too, once the slot is free
        self._resources_closed.wait(_CLOSE_WAIT)
        self._actor.close(5.0)  # its changes reach the io lane first
        self._io.close(5.0)  # what was emitted is written, then handed to the listeners
        self._notifier.close(5.0)  # ... and delivered, unless a listener hangs

    def _close_resources(self) -> None:
        """Let go of the instruments, once (the model's `CloseResources`, or `close`)."""
        try:
            self._to_close.pop()
        except IndexError:
            return
        try:
            if self._unlisten is not None:
                self._unlisten()  # borrowed: they stay open and connected
            else:
                self._instruments.close()
        finally:
            self._resources_closed.set()

    def __enter__(self) -> "Runner":
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()


_BORROWED = "The instruments are on loan from the bench: connect them there."

_NO_LIMITS = (
    "The user accepted a run without limits and takes responsibility for any damage."
)


def _carry(error: BaseException, result: RunResult | None) -> None:
    """Hang the result of a run that was made safe (or not) on the error of its start."""
    try:
        error.run_result = result  # type: ignore[attr-defined]
        if (
            result is not None
            and result.problems
            and not getattr(error, "problems", ())
        ):
            error.problems = result.problems  # type: ignore[attr-defined]
    except AttributeError:
        pass


def _still_unsafe(reason: str) -> Refused:
    error = Refused(
        f"{reason} The run is still being brought to its safe state and the instruments "
        f"may NOT be safe.",
        "still-unsafe",
        (reason,),
    )
    error.not_safe_unknown = True
    return error


def _with_kept(rows: Sequence[Mapping], kept: Mapping[str, Mapping]) -> list[dict]:
    """The record's role rows with what each channel was left at: `{value, unit}` or None."""
    found = []
    for row in rows:
        left = kept.get(row["name"])
        found.append(
            {
                **row,
                "kept": (
                    {"value": left.get("value"), "unit": left.get("unit")}
                    if isinstance(left, Mapping)
                    else None
                ),
            }
        )
    return found


def _plot_json(plot: object) -> object:
    """A declared plot as the record keeps it: a pair stays a list, a mapping a dict."""
    return dict(plot) if isinstance(plot, Mapping) else list(plot)


def _shown_value(value: object) -> object:
    """A parameter's value in a folder name: a file by its name."""
    return value.name if isinstance(value, File) else value


def _input_name(name: str, taken: set[str]) -> str:
    """The name a file gets in `inputs/`: its own, or `<stem> (2)<suffix>` (then 3, ...) when
    another parameter's file has it; never a path."""
    if name != Path(name).name or name in ("", ".", ".."):
        raise OSError(f"{name!r} is not a plain file name")
    if (why := file_name_problem(name)) is not None:
        raise OSError(f"{name!r} {why}")
    stem, suffix = Path(name).stem, Path(name).suffix
    found, number = name, 1
    while found.lower() in taken:
        number += 1
        found = f"{stem} ({number}){suffix}"
    taken.add(found.lower())
    return found


def _core_version() -> str:
    try:
        return importlib.metadata.version("nanoapp-core")
    except importlib.metadata.PackageNotFoundError:
        return "unknown"


def _unsaved(exc: RecordError) -> str:
    return f"The data could not be saved: {exc}. The points up to then are kept."


def _not_found(exc: PluginNotFound) -> Refused:
    """The refusal of a plugin lookup: the lookup's own code and facts, which the app words."""
    return Refused(str(exc), exc.code or "plugin-unusable", (dict(exc.facts),))


# how the SDK begins its message when the experiment's check finds problems in the form
_FORM_PROBLEMS = "the form has problems: "


def _wrapped(exc: BaseException, text: str) -> Refused:
    """The refusal a start error that is no `Refused` becomes: the experiment's own refusal
    (`experiment-refused`: its message) or a failed build (the cause, uv's words)."""
    if isinstance(exc, RemoteError):
        said = str(exc.message)
        if (
            exc.type == "ParameterError"
        ):  # the SDK's own lead-in is not the experiment's words
            said = said.removeprefix(_FORM_PROBLEMS)
        return Refused(text, "experiment-refused", (said,))
    if isinstance(exc, EnvironmentProblem):
        cause = "build-timeout" if exc.timeout is not None else str(exc.cause)
        return Refused(text, cause, (str(exc.detail),))
    return Refused(text)


def _refusal(exc: BaseException) -> str | None:
    """The refusal sentence for an error of the start, or None if it is not one."""
    if isinstance(exc, Refused):
        return str(exc)
    if isinstance(exc, RemoteError):
        return f"The experiment refused to start: {exc.message}"
    if isinstance(
        exc,
        (EnvironmentProblem, InstrumentLost, WorkerDied, WorkerRefused, WorkerTimeout),
    ):
        return str(exc)
    return None


def _reason(exc: BaseException, known: str | None) -> str | None:
    """The sentence of a refusal as a `Coded` when it has a code and facts (a refusal's code
    and `detail`; a worker or instrument error's own), else the sentence."""
    if known is None:
        return None
    if isinstance(exc, Refused) and exc.code:
        detail = exc.detail
        items = list(detail) if isinstance(detail, (tuple, list)) else [detail]
        return Coded(known, exc.code, detail=[i for i in items if i != ""])
    for item in exc.args[:1]:
        if isinstance(item, Coded):
            return item
    return known


def _error_coded(error: object) -> dict[str, object]:
    """The keys of a record's ending that say why in code and facts, when the reason has them."""
    code = getattr(error, "code", None)
    if not isinstance(code, str) or not code:
        return {}
    return {"error_code": code, "error_facts": _plain(getattr(error, "facts", {}))}


def _error_key(error: object) -> dict[str, object]:
    """`key` and `args` of the log line that tells a reason the app can word."""
    found = _error_coded(error)
    if not found:
        return {}
    if (
        found["error_code"] == "stopped-answering"
    ):  # a lost instrument has its own line key
        return {"key": "stopped-answering", "args": dict(error.facts)}
    return {
        "key": "run-error",
        "args": {"code": found["error_code"], "facts": found["error_facts"]},
    }


def _plain(value: object) -> object:
    """`value` as plain data a record can hold: tuples as lists, a mapping's keys as texts."""
    if isinstance(value, Mapping):
        return {str(key): _plain(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set, frozenset)):
        return [_plain(item) for item in value]
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    return str(value)


def _describe(error: Mapping) -> str:
    """One line for an error the experiment (or the runner) reported as data."""
    kind, message = error.get("type"), error.get("message")
    text = f"{kind}: {message}" if kind else str(message or "")
    if error.get("file"):  # the file's name, not where it lies on this machine
        text += f" ({Path(str(error['file'])).name}, line {error.get('line')})"
    return text
