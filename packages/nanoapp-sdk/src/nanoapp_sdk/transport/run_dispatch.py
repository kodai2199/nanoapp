"""The worker of an experiment or an analysis: form, check, layout, confirm and the run."""

from __future__ import annotations

import builtins
import dataclasses
import threading

from nanoapp_sdk.runtime.control import Control
from nanoapp_sdk.runtime.engine import (
    Port,
    Result,
    _run_error,
    _Sink,
    arrange,
    play,
    play_sets,
)
from nanoapp_sdk.declare.form import (
    PluginError,
    _misuse,
    build_form,
    checked,
    collect_form,
    layout_parts,
    run_check,
    run_confirm,
    file_hook,
    run_file_fields,
    run_layout,
    run_plan,
    thin_levels,
)
from nanoapp_sdk._text import plain
from nanoapp_sdk.declare.drawing import run_drawings
from nanoapp_sdk.declare.analysis import input_sets
from nanoapp_sdk.wire import (
    Confirm,
    Deferred,
    FileFields,
    Form,
    KindCall,
    Plan,
    RemoteError,
    RunLayout,
    RunLog,
    RunPause,
    RunPaused,
    RunPoints,
    RunProgress,
    RunResume,
    RunState,
    RunStop,
    Start,
)
from nanoapp_sdk.errors import Aborted, LimitError, OutputOff, ParameterError
from nanoapp_sdk.declare.experiment import _plot_block
from nanoapp_sdk.values import fill_values
from nanoapp_sdk.transport.supervision import Busy, _remote, _Watcher, _Worker

_POINTS_EVERY = 0.05  # how often waiting points are sent
CHECK_LIMIT = 5.0  # seconds the author's check, layout or confirm may take


class _StreamSink(_Sink):
    """The sink of a run in a worker: points go to the core only, not into ``Result``.

    A run may produce points for hours; the core keeps them, the worker must not.
    """

    def point(self, values, elapsed=None):
        sent = dict(values)
        if elapsed is not None:
            sent["elapsed"] = elapsed
        self._event("point", sent)


_NO_PLAN = {
    "levels": {},
    "counts": {},
    "seconds": None,
    "points": None,
    "rows": None,
    "drawings": {},
}


class _Checks:
    """Runs the author's ``check``, ``layout``, ``confirm`` and ``plan`` on a thread of their own.

    One job at a time, each under ``CHECK_LIMIT`` (read when the job starts). A job that
    overruns is answered as the plugin's error and its thread is left to finish: it is a
    daemon, so it dies with the worker. Until it does, a new job is refused at once.
    """

    def __init__(self):
        self._lock = threading.Lock()
        self._busy = False
        self._doing: tuple = ("check", None)  # what the job is running: name, function

    def doing(self, what: str, func) -> None:
        """The job tells which author's function it is about to call."""
        self._doing = (what, func)

    def submit(self, job, finish) -> None:
        """Run ``job()`` on its own thread; ``finish(value, error)`` is called exactly once.

        ``error`` is what the job raised, or a ``PluginError`` (type ``Timeout``) when it ran
        past the limit. Raises ``PluginError`` (type ``Busy``) at once when a job is running.
        """
        limit = CHECK_LIMIT
        with self._lock:
            if self._busy:
                _what, func = self._doing
                raise _misuse(func, "Busy", "the previous check is still running")
            self._busy = True
        gate = threading.Lock()
        settled: list = []

        def settle(value, error):
            with gate:
                if settled:
                    return
                settled.append(True)
            timer.cancel()
            finish(value, error)

        def overran():
            what, func = self._doing
            error = _misuse(func, "Timeout", f"{what} took longer than {limit:g} s")
            settle(None, error)

        def work():
            try:
                value, error = job(), None
            except BaseException as exc:  # the author's, and SystemExit too
                value, error = None, exc
            with self._lock:  # before the reply: the next request may come at once
                self._busy = False
            settle(value, error)

        timer = threading.Timer(limit, overran)
        timer.daemon = True
        timer.start()
        threading.Thread(target=work, daemon=True, name="check").start()


class _Named:
    """What an experiment's ``Port`` asks of a link: its name, for messages."""

    def __init__(self, name):
        self.name = name


class _Points:
    """The points of a run, sent as ``run.points`` batches: every 50 ms and at the end."""

    def __init__(self, send):
        self._send = send
        self._lock = threading.Lock()
        self._items: list = []
        self._over = threading.Event()
        self._thread = threading.Thread(target=self._loop, daemon=True, name="points")

    def start(self) -> None:
        self._thread.start()

    def add(self, point) -> None:
        with self._lock:
            self._items.append(point)

    def flush(self) -> None:
        with self._lock:  # sent under the lock: batches keep their order
            if self._items:
                batch, self._items = self._items, []
                self._send(batch)

    def close(self) -> None:
        self._over.set()
        self._thread.join(2)
        self.flush()

    def _loop(self) -> None:
        while not self._over.wait(_POINTS_EVERY):
            self.flush()


def _raise_again(error: RemoteError, control):
    """Raise in the experiment the exception that the other side answered with."""
    name, message = error.type, error.message
    if name == "Aborted":
        control.request_stop()  # the run ends as "stopped"
        raise Aborted() from None
    known = {c.__name__: c for c in (LimitError, OutputOff, ParameterError)}
    kind = known.get(name) or getattr(builtins, name, None)
    if isinstance(kind, type) and issubclass(kind, Exception):
        try:
            exc = kind(message)
        except Exception:
            exc = None
        if exc is not None:
            raise exc from None
    try:
        kind = type(name, (Exception,), {})
    except (TypeError, ValueError):
        kind = type("RemoteError", (Exception,), {})
    raise kind(message) from None


def _plan(decl, roles: dict, form) -> list:
    """``[(role, kind, binding name, pick)]`` in experiment order, for the ports of a run.

    The binding name is what the core routes ``kind.call`` by: the item's ``"binding"`` if it
    has one, else the role's name, or ``"role[i]"`` for an item of a list.
    """
    plan = []
    used: dict = {}  # binding name -> who has it
    for role in decl.spec.roles:
        picks = getattr(form, role.name)
        if picks is None:
            continue
        listed = role.shape == "list"
        for index, pick in enumerate(picks if listed else [picks]):
            item = (roles[role.name] if listed else roles.get(role.name)) or {}
            item = item[index] if listed else item
            name = item.get("binding")
            if not (isinstance(name, str) and name):
                name = f"{role.name}[{index}]" if listed else role.name
            label = f"{role.name}[{index}]" if listed else role.name
            if name in used:
                raise ParameterError(
                    f"binding '{name}' is given to both '{used[name]}' and '{label}'; "
                    "each instrument needs its own binding name"
                )
            used[name] = label
            plan.append((role.name, decl.kinds[role.name], name, pick))
    return plan


def _layout_payload(layout) -> dict:
    """The ``run.layout`` notice of a layout: its columns and its plots, as the manifest has them."""
    units, labels, plots, _log = layout_parts(layout)
    columns = []
    for name, unit in units.items():
        block = {"name": name, "unit": unit}
        if name in labels:
            block["label"] = labels[name]
        columns.append(block)
    return {"columns": columns, "plots": [_plot_block(plot) for plot in plots]}


class _ExperimentWorker(_Worker):
    kind = "experiment"

    def __init__(self, entry, obj, out, source):
        super().__init__(entry, obj, out, source)
        self._run_id = None
        self._control: Control | None = None
        self._started = False
        self._checks = _Checks()
        self._handlers[Start] = self._start
        self._handlers[Form] = self._form
        self._handlers[Confirm] = self._confirm
        self._handlers[Plan] = self._plan
        self._handlers[FileFields] = self._file_fields
        self._notices.update(
            {
                RunStop: lambda m: self._control_of(m, "request_stop"),
                RunPause: lambda m: self._control_of(m, "request_pause"),
                RunResume: lambda m: self._control_of(m, "request_resume"),
            }
        )

    def _start(self, message):
        run = message.run
        if self._started:
            raise Busy("this worker serves one run, and it has started")
        decl = self._obj.__nanoapp__
        values, form, plan = self._arrange(decl, message)
        layout = self._vet(decl, form)
        self._started = True
        self._run_id = run
        self._control = Control()
        thread = threading.Thread(
            target=self._work,
            args=(run, decl, values, form, layout, plan, self._control),
            daemon=True,
        )
        self._writer.after_reply(thread.start)  # nothing is sent before the reply
        return {"started": True}

    def _arrange(self, decl, message) -> tuple:
        """``(values, form, plan)`` of a ``start``; ``plan`` is what ``_ports`` turns to ports."""
        values = fill_values(decl.spec.parameters, message.params)
        roles = message.roles
        if not isinstance(roles, dict):
            raise ParameterError("'roles' must be an object")
        form = build_form(decl, values, roles)
        return values, form, _plan(decl, roles, form)

    def _vet(self, decl, form):
        """Run ``check`` and ``layout`` as the form does, before any instrument is touched.

        A problem, the author's error or an overrun refuses the start: ``RemoteError`` whose
        ``data`` lists the problems (and the error, when there is one). Returns the checked
        ``Layout`` (None without one), which the run uses: the author's layout runs once.
        """
        if decl.check is None and decl.layout is None:
            return None
        outcome: list = []
        finished = threading.Event()

        def job():
            self._checks.doing("check", decl.check)
            problems = run_check(decl, form)
            self._checks.doing("layout", decl.layout)
            return problems, run_layout(decl, form)

        def finish(value, error):
            outcome.append((value, error))
            finished.set()

        try:
            self._checks.submit(job, finish)
        except PluginError as error:
            raise self._refusal(error) from None
        finished.wait()  # the time limit settles every job
        value, error = outcome[0]
        if isinstance(error, PluginError):
            raise self._refusal(error) from None
        if error is not None:
            raise error
        problems, layout = value
        if problems:
            shown = "; ".join(f"{p['field']}: {plain(p['message'])}" for p in problems)
            raise RemoteError(
                "ParameterError",
                f"the form has problems: {shown}",
                None,
                {"problems": problems},
            )
        return layout

    def _refusal(self, error: PluginError) -> RemoteError:
        one = error.error
        return RemoteError(
            one.type,
            one.message,
            f"{one.file}:{one.line}",
            {"problems": [], "error": self._plugin_error(error)},
        )

    @staticmethod
    def _plugin_error(error: PluginError) -> dict:
        one = error.error
        return {
            "type": one.type,
            "message": one.message,
            "file": one.file,
            "line": one.line,
        }

    def _later(self, job, message, empty: dict):
        """Answer ``job(message)`` from the check thread, so other requests are served meanwhile.

        ``empty`` is the reply shape with nothing in it: the plugin's error (author's code
        failing, or taking longer than ``CHECK_LIMIT``, or a check still running) is added
        to it as ``error``.
        """
        later = Deferred()

        def finish(value, error):
            if error is None:
                later.done(value)
            elif isinstance(error, PluginError):
                later.done({**empty, "error": self._plugin_error(error)})
            else:
                later.fail(_remote(error))

        try:
            self._checks.submit(lambda: job(message), finish)
        except PluginError as error:
            return {**empty, "error": self._plugin_error(error)}
        return later

    def _form(self, message):
        """What the form shows: check's problems and the layout, for any values and picks.

        Every parameter or pick that does not fit is a problem on its field; ``check`` runs
        only without them, and the layout is still given when it can be computed (when
        parameters are at fault it cannot: ``null``). The author's own code failing, or
        overrunning the time limit, comes back as ``error`` (and nothing else is known).
        """
        return self._later(
            self._form_job, message, {"problems": [], "layout": None, "notes": None}
        )

    def _form_job(self, message):
        decl = self._obj.__nanoapp__
        form, problems = collect_form(decl, message.params, message.roles)
        layout, notes = None, None  # notes: None when check did not run
        try:
            if not problems:
                self._checks.doing("check", decl.check)
                problems, notes = checked(decl, form)
                self._checks.doing("layout", decl.layout)
                layout = run_layout(decl, form)
            elif form is not None:
                self._checks.doing("layout", decl.layout)
                try:
                    layout = run_layout(decl, form)
                except PluginError:
                    pass  # it failed for the very problems listed
        except PluginError as error:
            return {
                "problems": [],
                "layout": None,
                "notes": None,
                "error": self._plugin_error(error),
            }
        shown = None if layout is None else _layout_payload(layout)
        return {"problems": problems, "layout": shown, "notes": notes}

    def _confirm(self, message):
        """The lines to show before a run starts; problems on fields, or the author's error."""
        return self._later(self._confirm_job, message, {"lines": []})

    def _confirm_job(self, message):
        decl = self._obj.__nanoapp__
        form, problems = collect_form(decl, message.params, message.roles)
        if problems:
            return {"lines": [], "problems": problems}
        self._checks.doing("confirm", decl.confirm)
        try:
            return {"lines": run_confirm(decl, form)}
        except PluginError as error:
            return {"lines": [], "error": self._plugin_error(error)}

    def _plan(self, message):
        """The levels the run will set, thinned for drawing, and the form's drawings; problems on
        fields, or the error."""
        return self._later(self._plan_job, message, dict(_NO_PLAN))

    def _plan_job(self, message):
        decl = self._obj.__nanoapp__
        form, problems = collect_form(decl, message.params, message.roles)
        if problems:
            return {**_NO_PLAN, "problems": problems}
        self._checks.doing("plan", decl.plan)
        try:
            found = run_plan(decl, form)
        except PluginError as error:
            return {**_NO_PLAN, "error": self._plugin_error(error)}
        levels, counts = thin_levels(found["levels"])
        return {
            "levels": levels,
            "counts": counts,
            "seconds": found["seconds"],
            "points": found["points"],
            "rows": found["rows"],
            "drawings": run_drawings(decl, form, self._entry),
        }

    def _file_fields(self, message):
        return self._later(self._file_fields_job, message, {"fields": {}})

    def _file_fields_job(self, message):
        decl = self._obj.__nanoapp__
        form, problems = collect_form(decl, message.params, message.roles)
        if problems:
            return {"fields": {}, "problems": problems}
        self._checks.doing("file_fields", file_hook(decl, message.file))
        try:
            return run_file_fields(decl, form, message.new, message.file)
        except PluginError as error:
            return {"fields": {}, "error": self._plugin_error(error)}

    def _work(self, run, decl, values, form, layout, plan, control) -> None:
        points = _Points(lambda batch: self.send(RunPoints(run=run, points=batch)))

        def on_event(kind, payload):
            if kind == "point":
                points.add(payload)
            elif kind == "progress":
                self.send(RunProgress(run=run, done=payload[0], total=payload[1]))
            elif kind == "log":
                self.send(RunLog(run=run, text=payload))
            elif kind == "layout":
                self.send(RunLayout(run=run, **_layout_payload(payload)))

        watcher = _Watcher(
            control, lambda paused: self.send(RunPaused(run=run, paused=paused))
        )
        result = Result()
        sink = _StreamSink(result, on_event)
        points.start()
        watcher.start()
        try:
            self._play(decl, values, form, layout, plan, run, control, sink, result)
        except BaseException as exc:  # a fault of the SDK itself, not of the author
            result.state, result.error = "failed", _run_error(exc)
        watcher.end()
        points.close()
        error = dataclasses.asdict(result.error) if result.error else None
        self.send(
            RunState(run=run, state=result.state, error=error, started=result.started)
        )

    def _play(self, decl, values, form, layout, plan, run, control, sink, result):
        play(
            decl,
            values,
            self._ports(run, decl, plan, control),
            control,
            sink,
            result,
            form=form,
            layout=layout,
        )

    def _ports(self, run, decl, plan, control) -> dict:
        """What the function gets by name besides ``run`` and the parameters."""
        by_role = {}
        for role, kind, argument, pick in plan:
            by_role.setdefault(role, []).append(
                Port(
                    kind,
                    _Named(argument),
                    control,
                    self._carrier(run, argument, control),
                    settings=pick.settings,
                    channel=pick.channel,
                    at_end=pick.at_end,
                )
            )
        return arrange(decl, by_role)

    def _carrier(self, run, argument, control):
        def carry(method, args):
            try:
                reply = self._channel.ask(
                    KindCall(run=run, name=argument, method=method, args=list(args))
                )
            except RemoteError as error:
                _raise_again(error, control)
            return reply.get("value") if isinstance(reply, dict) else reply

        return carry

    def _control_of(self, message, action) -> None:
        control = self._control
        if control is not None and self._run_id == message.run:
            self._act(getattr(control, action))


class _AnalysisWorker(_ExperimentWorker):
    """An analysis: the experiment's run path, the finished runs handed in place of ports.

    ``start`` carries ``inputs`` (see ``_protocol``); no roles, no instrument, no ``confirm``.
    The function is called once per set of runs whose sample fields agree; ``values``,
    ``form``, ``layout`` and ``plan`` are lists with one item per call.
    """

    kind = "analysis"

    def __init__(self, entry, obj, out, source):
        super().__init__(entry, obj, out, source)
        del self._handlers[Confirm]
        del self._handlers[Plan]

    def _arrange(self, decl, message) -> tuple:
        given = message.params
        if given is not None and not isinstance(given, dict):
            raise ParameterError("'params' must be an object")
        values, forms, plan = [], [], []
        for fields, runs in input_sets(decl.spec.runs, message.inputs):
            values.append(
                fill_values(decl.spec.parameters, {**(given or {}), **fields})
            )
            forms.append(build_form(decl, values[-1], {}))
            plan.append(runs)
        return values, forms, plan

    def _vet(self, decl, form):
        return [super(_AnalysisWorker, self)._vet(decl, each) for each in form]

    def _play(self, decl, values, form, layout, plan, run, control, sink, result):
        sets = list(zip(values, form, layout, plan))
        play_sets(decl, sets, control, sink, result)
