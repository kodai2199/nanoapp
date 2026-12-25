"""The wire protocol between app core and plugin worker. Standard library only.

One JSON object per line (UTF-8), in three shapes: request ``{"id", "method",
"params"}``, reply ``{"id", "result"}`` or ``{"id", "error"}``, and notice
``{"method", "params"}``, which is never answered. An error reply may carry ``"data"``
(JSON) beside ``type``, ``message`` and ``where``. Private: not part of the plugin API.

Every method is a frozen dataclass below, with what it means and what it answers. The
protocol has one version, ``PROTOCOL``: the worker's ``hello`` says it and the core
refuses a worker that says another (its environment must then be rebuilt with the current
SDK). ``Channel`` frames and matches replies; ``Channel.ask`` and ``send`` take a message.

Time limits: the author's ``check``, ``layout`` and ``confirm`` run on a thread of their
own, one at a time; ``describe``, ``start`` and ``shutdown`` are answered all the while,
and ``shutdown`` ends the process even then. At the end of input (the core has gone) every
binding is made safe, ``"keep"`` included, since only the core remembers a keep; the
worker says so on standard error.
"""

import dataclasses
import errno
import json
import os
import queue
import sys
import threading
import time
import types
import typing
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, BinaryIO, ClassVar, Self

from nanoapp_sdk.errors import ParameterError

PROTOCOL = 10
LOCK_WAIT = 3.0  # longest a driver worker waits for an instrument held by another


class ProtocolError(Exception):
    """A line that is not a JSON object, or a frame of no known shape."""


class ChannelClosed(Exception):
    """The other side is gone."""


class CallTimeout(Exception):
    """No reply within the time limit."""


class RemoteError(Exception):
    """An error reply from the other side."""

    def __init__(
        self,
        type: str,
        message: str,
        where: str | None = None,
        data: Any = None,
    ):
        super().__init__(message)
        self.type = type
        self.message = message
        self.where = where
        self.data = data  # anything JSON the replying side adds (None when nothing)


class Deferred:
    """What a request handler returns to answer later, from another thread.

    The channel then serves the next request at once; ``done(result)`` or ``fail(exc)``
    (the first call only) writes the reply. Called before the channel has the object, the
    outcome waits for it.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._outcome: dict | None = None
        self._send: Callable[[dict], None] | None = None

    def done(self, result: Any) -> None:
        self._finish({"result": result})

    def fail(self, exc: BaseException) -> None:
        self._finish({"error": error_payload(exc)})

    def _finish(self, outcome: dict) -> None:
        with self._lock:
            if self._outcome is not None:
                return
            self._outcome = outcome
            send = self._send
        if send is not None:
            send(outcome)

    def _attach(self, send: Callable[[dict], None]) -> None:
        with self._lock:
            self._send = send
            outcome = self._outcome
        if outcome is not None:
            send(outcome)


def encode(message: dict) -> bytes:
    """One frame: compact JSON on a single line ending in a newline."""
    text = json.dumps(message, ensure_ascii=False, separators=(",", ":"))
    return text.encode("utf-8") + b"\n"


def decode(line: bytes) -> dict:
    """The frame in one line; raises ProtocolError if it is not a JSON object."""
    try:
        message = json.loads(line.decode("utf-8"))
    except ValueError as exc:  # includes UnicodeDecodeError and JSONDecodeError
        raise ProtocolError(f"not JSON: {exc}") from exc
    if not isinstance(message, dict):
        raise ProtocolError("a frame must be a JSON object")
    return message


def error_payload(exc: BaseException, where: str | None = None) -> dict:
    """The ``error`` member of a reply for an exception."""
    if isinstance(exc, RemoteError):
        payload = {"type": exc.type, "message": exc.message, "where": exc.where}
        if exc.data is not None:
            payload["data"] = exc.data
        return payload
    return {"type": type(exc).__name__, "message": str(exc), "where": where}


def _is_id(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


class _Call:
    """One request waiting for its reply."""

    def __init__(self) -> None:
        self.done = threading.Event()
        self.result: Any = None
        self.error: BaseException | None = None


# --- the lock of an instrument ------------------------------------------------------
#
# Held by a driver worker (``Connect.lock``); the core locks its own files the same way.


def lock_file(path: Path, *, wait: bool = False) -> int | None:
    """Lock `path` (made if missing) against every other holder, in this process too; the
    system frees it when the process ends. The descriptor to `unlock`, or None when it is held
    (with `wait`, waits for it instead)."""
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o644)
    try:
        while True:
            try:
                if sys.platform == "win32":
                    import msvcrt

                    msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl

                    how = fcntl.LOCK_EX | (0 if wait else fcntl.LOCK_NB)
                    fcntl.flock(fd, how)
                return fd
            except OSError as error:
                # only "someone holds it" may be waited for: a disk that cannot lock at all
                # must be told, not waited for ever
                held = isinstance(error, (BlockingIOError, PermissionError))
                if not held and error.errno != errno.EDEADLK:
                    raise
                if not wait:
                    os.close(fd)
                    return None
                time.sleep(0.05)  # Windows has no wait without a time limit
    except BaseException:
        os.close(fd)
        raise


def unlock(fd: int, *, inherited: bool = False) -> None:
    """Let go. A child process that inherited the descriptor goes on holding the lock, unless
    `inherited` frees it for them too."""
    if sys.platform == "win32":  # closing alone frees it only some time later
        import msvcrt

        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
    elif inherited:
        import fcntl

        fcntl.flock(fd, fcntl.LOCK_UN)
    os.close(fd)


# --- the messages -------------------------------------------------------------------
#
# One frozen dataclass per kind. ``wire`` is its method name on the wire, ``to_json()`` its
# ``params`` and ``from_json(params)`` reads them back, or raises ``ParameterError``
# naming the field. A reply's ``result`` is plain JSON and is described under the
# request that gets it.

RunId = str | int  # the core makes them text; a test may use a number
MESSAGES: dict[str, type["Message"]] = {}

_SAY = {
    list: "a list",
    dict: "an object",
    str: "text",
    bool: "true or false",
    int: "a whole number",
}


def _members(kind: Any) -> tuple:
    """The types a field may hold: `kind`, or each type of a union."""
    if typing.get_origin(kind) in (types.UnionType, typing.Union):
        return typing.get_args(kind)
    return (kind,)


def _fits(value: Any, kind: Any) -> bool:
    """True when `value` is of `kind`: a type, a union, or ``list[...]`` of one (a bool is
    no number; ``Any`` takes everything)."""
    if kind is Any:
        return True
    for member in _members(kind):
        origin = typing.get_origin(member) or member
        if isinstance(value, bool) and origin is not bool:
            continue
        if not isinstance(value, origin):
            continue
        if origin is list and typing.get_args(member):
            if not all(_fits(item, typing.get_args(member)[0]) for item in value):
                continue
        return True
    return False


def _said(kind: Any) -> str:
    members = [m for m in _members(kind) if m is not type(None)]
    if float in members:
        return "a number"
    return _SAY.get(
        typing.get_origin(members[0]) or members[0], "the right kind of value"
    )


@dataclass(frozen=True)
class Message:
    """What every message does: a ``wire`` name and the fields of its ``params``."""

    wire: ClassVar[str]

    def to_json(self) -> dict:
        return {
            each.name: getattr(self, each.name) for each in dataclasses.fields(self)
        }

    @classmethod
    def from_json(cls, params: Any) -> Self:
        if not isinstance(params, dict):
            raise ParameterError(f"'{cls.wire}' needs its parameters as an object")
        fields = {each.name: each for each in dataclasses.fields(cls)}
        for key in params:
            if key not in fields:
                raise ParameterError(
                    f"'{cls.wire}' has no '{key}'; it has: {', '.join(fields) or 'nothing'}"
                )
        for name, spec in fields.items():
            if name not in params:
                if (
                    spec.default is dataclasses.MISSING
                    and spec.default_factory is dataclasses.MISSING
                ):
                    raise ParameterError(f"the request needs '{name}'")
                continue
            if not _fits(params[name], spec.type):
                raise ParameterError(
                    f"'{name}' must be {_said(spec.type)}; got {params[name]!r}"
                )
        return cls(**params)


def message(wire: str):
    """Register a message class under its name on the wire."""

    def register(cls):
        cls.wire = wire
        MESSAGES[wire] = cls
        return cls

    return register


def parse(method: str, params: Any) -> Message:
    """The message ``method`` carries; ``LookupError`` when it names no kind."""
    kind = MESSAGES.get(method)
    if kind is None:
        raise LookupError(f"no method {method!r}")
    return kind.from_json(params)


# The worker says what it is; the core refuses a worker whose ``protocol`` is another
# (its environment must be rebuilt with the current SDK).


@message("hello")
@dataclass(frozen=True)
class Hello(Message):
    """Notice, first of all: what the worker is. ``kind`` is "driver", "experiment" or
    "analysis"; ``entry`` is the ``module:name`` it serves."""

    protocol: int
    sdk: str
    kind: str
    pid: int
    entry: str


# Requests every worker answers, with or without a run, whatever the check threads do.


@message("describe")
@dataclass(frozen=True)
class Describe(Message):
    """Request: the worker answers its own manifest block, to compare with the manifest."""


@message("shutdown")
@dataclass(frozen=True)
class Shutdown(Message):
    """Request: end the process, even while a check runs. A driver worker makes its
    bindings safe first. The reply is ``{}``, written before the process ends."""


# A driver worker.


@message("connect")
@dataclass(frozen=True)
class Connect(Message):
    """Request: open the instrument at ``address``. Reply ``{"identity": text | None}``.

    ``lock`` is the file the worker holds, from before the driver touches the instrument
    until its process ends; None takes none. Held by another for ``LOCK_WAIT``: the error
    ``InstrumentHeld``; no lock can be taken at all: ``LockFailed``.
    """

    address: str
    lock: str | None


@message("disconnect")
@dataclass(frozen=True)
class Disconnect(Message):
    """Request: close the instrument. Reply ``{}``."""


@message("identify")
@dataclass(frozen=True)
class Identify(Message):
    """Request: the instrument's identity, or None when the driver has none."""


@message("discover")
@dataclass(frozen=True)
class Discover(Message):
    """Request: search for instruments. Reply ``{"found": [{"address", "description"}]}``.
    A worker whose driver lacks ``discover`` answers ``UnknownMethod``."""


@message("run.begin")
@dataclass(frozen=True)
class RunBegin(Message):
    """Request: a run begins, one at a time. ``bindings`` is one item per instrument the
    run uses, ``{"name", "channel", "kind", "limits", "at_end"?}`` (``at_end`` is
    ``"zero"`` or ``"keep"``). Reply ``{}``."""

    run: RunId
    bindings: list[dict]


@message("call")
@dataclass(frozen=True)
class Call(Message):
    """Request: call ``method`` of the kind on the binding called ``name``. Reply
    ``{"value": ...}``.

    ``_look``: the level of the setting read as a new run would, for a walk the core
    takes (its one argument: whether to the kind's zero); answers what ``level`` answered."""

    run: RunId
    name: str
    method: str
    args: list = field(default_factory=list)


@message("safe")
@dataclass(frozen=True)
class Safe(Message):
    """Request: bring every binding of the run to its safe state. Reply
    ``{"results": {name: None | reason}}`` and, when something was left on,
    ``"kept": {name: {"value", "unit"}}``. ``failed`` says the run ended failed: then
    nothing is kept and every channel goes to zero.

    ``left``: ``{name: value | None}``, where a channel made safe now is; None: not
    known; no entry: the run never set it."""

    run: RunId
    failed: bool = False


@message("run.end")
@dataclass(frozen=True)
class RunEnd(Message):
    """Request: the run is over; the driver worker flushes its last readings. Reply ``{}``."""

    run: RunId


@message("run.readings")
@dataclass(frozen=True)
class RunReadings(Message):
    """Notice, while a run is on a driver worker: the bindings that changed since the
    last notice, at most four a second (the latest values win), and one last after
    ``safe`` and before ``run.end`` is answered. Each item is ``{"kind", "channel",
    "set", "read", "age"}``: the kind class's name, its channel (None for a
    whole-instrument kind), ``{quantity: value}`` of its setting and of its readings,
    and the seconds since the binding was last set or read, by the worker's clock."""

    run: RunId
    readings: list[dict]


# An experiment or analysis worker.


@message("form")
@dataclass(frozen=True)
class Form(Message):
    """Request, any number of times, with or without a run: the problems of the author's
    ``check`` and the ``layout`` for these ``params`` and ``roles`` (``{role: null | pick
    | [pick, ...]}``; a pick is ``{"channel", "kind", "settings"}``). Reply
    ``{"problems": [{"field", "message"}], "layout": {"columns", "plots"} | null, "notes":
    {field: text}}`` (the notes ``check`` gave with ``Noted``, ``{}`` when none, ``null`` when ``check`` did not run):
    every parameter or pick that does not fit is a problem on its field (``"top"``,
    ``"gate"``, ``"sources[1].value"``), ``check`` runs only when there are none, and
    ``layout`` is still given when it can be computed. An error of the author's own code,
    or an overrun of the 5 s limit (``Timeout``), comes back as ``"error": {"type",
    "message", "file", "line"}``. While one check runs a new ``form`` or ``confirm``
    gets the same shape with ``"type": "Busy"``, not queued."""

    params: dict | None = None
    roles: dict | None = None


@message("confirm")
@dataclass(frozen=True)
class Confirm(Message):
    """Request: the lines the operator confirms before the run (text or language dicts).
    Reply ``{"lines": [...]}``; ``{"lines": [], "problems": [...]}`` when the parameters or
    picks do not fit; ``{"lines": [], "error": {...}}`` when the author's code fails or
    overruns. A pick's ``at_end`` reaches the author's code as ``pick.at_end``. An
    analysis has no ``confirm``."""

    params: dict | None = None
    roles: dict | None = None


@message("plan")
@dataclass(frozen=True)
class Plan(Message):
    """Request: what the run will set, for the preview the page draws from the form. Reply
    ``{"levels": {key: [...]}, "counts": {key: n}, "seconds": float | null, "points": int |
    null, "rows": int | null,
    "drawings": {heading: [{"levels": [...], "dashed": bool}, ...]}}``: the levels in the
    order the run sets them, by pick (``"sine"``, ``"aux[1]"``) or parameter, spread evenly down
    to 20,000 numbers, the full number of levels of each key, the time the run is expected to
    take and the points it measures when the plan says so, and the drawings the author's
    functions made (up to 8 paths of 10,000 levels), by the heading's text, ``""`` for the
    fields with no heading; one that failed or took over 1 s is left out. ``{"levels": {}, ...}`` with ``"problems"`` when the parameters or picks do not fit, or
    with ``"error"`` when the author's code fails or overruns, as for ``confirm``; an
    experiment without ``plan`` answers with no levels. An analysis has no ``plan``."""

    params: dict | None = None
    roles: dict | None = None


@message("file_fields")
@dataclass(frozen=True)
class FileFields(Message):
    """Request: the file in field ``file``, of a ``from_file`` heading, was chosen; ``new``: not
    seen before. Reply ``{"fields": {name: {"choices", "value" (null unless new), "shown"}}, "notes": {field: text}}``, or ``{"fields":
    {}, "problems": [...]}`` on the file field, or ``"error"`` as ``form`` does. 5 s limit."""

    params: dict | None = None
    roles: dict | None = None
    new: bool = False
    file: str = ""


@message("start")
@dataclass(frozen=True)
class Start(Message):
    """Request: start the run; one run to a worker. It runs ``check`` and ``layout`` first,
    under the same limit and before any instrument call; a problem, the author's error or
    an overrun refuses it with an error reply whose ``data`` is ``{"problems": [...]}``
    (and ``"error": {...}``). Reply ``{"started": true}``, written before any notice.

    An experiment takes ``roles``: a pick may add ``"binding"`` (the name the core routes
    ``kind.call`` by: the role, or ``role[i]``) and ``"at_end"``. An analysis takes
    ``inputs`` instead: one item per run the person picked, ``{"id", "name", "sample",
    "parameters", "units": {column: SI unit}, "fields": {name: value}, "columns":
    {analysis column: [numbers]}}``, each column in SI units under the analysis's own
    name for it (an optional one the run lacks is left out). ``fields`` holds the
    ``remember="sample"`` values of the run's sample; the analysis is called once per
    set of runs whose ``fields`` agree, with ``fields`` merged over ``params``, and the
    rows, plots and log of all calls make one result."""

    run: RunId
    params: dict | None = None
    roles: dict | None = None
    inputs: list[dict] | None = None


@message("kind.call")
@dataclass(frozen=True)
class KindCall(Message):
    """Request from the worker to the core: call ``method`` of the instrument bound to the
    role ``name``. Reply ``{"value": ...}``."""

    run: RunId
    name: str
    method: str
    args: list = field(default_factory=list)


@message("run.stop")
@dataclass(frozen=True)
class RunStop(Message):
    """Notice to every worker of the run: stop at the next step."""

    run: RunId


@message("run.pause")
@dataclass(frozen=True)
class RunPause(Message):
    """Notice to every worker of the run: pause at the next checkpoint."""

    run: RunId


@message("run.resume")
@dataclass(frozen=True)
class RunResume(Message):
    """Notice to every worker of the run: go on."""

    run: RunId


@message("run.points")
@dataclass(frozen=True)
class RunPoints(Message):
    """Notice: a batch of points, each ``{column: value}``."""

    run: RunId
    points: list[dict]


@message("run.progress")
@dataclass(frozen=True)
class RunProgress(Message):
    """Notice: ``done`` of ``total`` steps."""

    run: RunId
    done: int | float
    total: int | float


@message("run.log")
@dataclass(frozen=True)
class RunLog(Message):
    """Notice: a line for the run's log (from the author, or a driver's ``Raw`` command)."""

    run: RunId
    text: str


@message("run.layout")
@dataclass(frozen=True)
class RunLayout(Message):
    """Notice, once before the first point: ``columns`` (``{"name", "unit", "label"?}``) and
    ``plots`` in the manifest's shapes."""

    run: RunId
    columns: list[dict]
    plots: list[list | dict]


@message("run.paused")
@dataclass(frozen=True)
class RunPaused(Message):
    """Notice: the run paused (true) or went on (false)."""

    run: RunId
    paused: bool


@message("run.alive")
@dataclass(frozen=True)
class RunAlive(Message):
    """Notice: a sign of life while the worker waits, at most once a second."""

    run: RunId


@message("run.state")
@dataclass(frozen=True)
class RunState(Message):
    """Notice, the last of a run: how it ended, ``state`` "done", "stopped" or "failed",
    with the author's ``error`` (``{"type", "message", ...}``) when it failed, and
    ``started``: whether the experiment function was called (false when ``check`` or
    ``layout`` refused or raised first), so the core can skip making channels safe that
    the run never touched. A ``start`` refused by ``check`` or ``layout`` sends none."""

    run: RunId
    state: str
    error: dict | None = None
    started: bool = False


class Channel:
    """Requests, replies and notices over a pair of binary streams.

    A reader thread takes frames in: notices go to ``on_notice`` on that thread, requests are
    queued for a serving thread that runs ``on_request`` one at a time, so a handler may itself
    call ``request`` on this channel. Replies are matched to callers by id.
    """

    def __init__(
        self,
        reader: BinaryIO,
        writer: BinaryIO,
        *,
        on_request: Callable[[str, dict], Any] | None = None,
        on_notice: Callable[[str, dict], None] | None = None,
        on_close: Callable[[], None] | None = None,
        name: str = "",
    ):
        self._reader = reader
        self._writer = writer
        self._on_request = on_request
        self._on_notice = on_notice
        self._on_close = on_close
        self._name = name
        self._write_lock = threading.Lock()
        self._lock = threading.Lock()  # guards _pending, _next_id, _closed
        self._pending: dict[int, _Call] = {}
        self._next_id = 1
        self._closed = False
        self._last_frame = (
            0.0  # time.monotonic() of the latest line from the other side
        )
        self._jobs: queue.Queue[tuple[int, str, dict] | None] = queue.Queue()

    @property
    def closed(self) -> bool:
        return self._closed

    def start(self) -> None:
        """Start the reader and the serving thread (both daemon); returns at once."""
        prefix = f"{self._name}-" if self._name else ""
        threading.Thread(
            target=self._read_loop, name=f"{prefix}reader", daemon=True
        ).start()
        threading.Thread(
            target=self._serve_loop, name=f"{prefix}server", daemon=True
        ).start()

    def send(self, message: Message) -> None:
        """Send a message as a notice; raises ChannelClosed if the channel is gone."""
        self.notify(message.wire, **message.to_json())

    def ask(
        self,
        message: Message,
        timeout: float | None = None,
        quiet: float | None = None,
    ) -> Any:
        """``request`` for a message: the reply's result, or what ``request`` raises."""
        return self.request(
            message.wire, timeout=timeout, quiet=quiet, **message.to_json()
        )

    def notify(self, method: str, /, **params: Any) -> None:
        """Send a notice; raises ChannelClosed if the channel is gone."""
        self._send({"method": method, "params": params})

    def request(
        self,
        method: str,
        /,
        timeout: float | None = None,
        quiet: float | None = None,
        **params: Any,
    ) -> Any:
        """Call a method on the other side and block for its result.

        Raises RemoteError for an error reply, CallTimeout when no reply comes in ``timeout``
        seconds in all, or when nothing at all (notice, request or reply) has arrived from the
        other side for ``quiet`` seconds since the later of the request and the last frame,
        ChannelClosed when the channel is or goes away.
        """
        call = _Call()
        with self._lock:
            if self._closed:
                raise ChannelClosed("the channel is closed")
            ident = self._next_id
            self._next_id += 1
            self._pending[ident] = call
        try:
            started = time.monotonic()
            self._send({"id": ident, "method": method, "params": params})
            self._wait(call, method, started, timeout, quiet)
        finally:
            with self._lock:
                self._pending.pop(ident, None)
        if call.error is not None:
            raise call.error
        return call.result

    def _wait(
        self,
        call: _Call,
        method: str,
        started: float,
        timeout: float | None,
        quiet: float | None,
    ) -> None:
        total = None if timeout is None else started + timeout
        while True:
            limits = []
            if total is not None:
                limits.append(total)
            if quiet is not None:
                limits.append(max(started, self._last_frame) + quiet)
            if not limits:
                call.done.wait()
                return
            if call.done.wait(max(0.0, min(limits) - time.monotonic())):
                return
            now = time.monotonic()
            if total is not None and now >= total:
                raise CallTimeout(f"no reply to {method!r} in {timeout} s")
            if quiet is not None and now >= max(started, self._last_frame) + quiet:
                raise CallTimeout(f"nothing heard for {quiet} s waiting for {method!r}")

    def close(self) -> None:
        """Close the writer and fail every waiting call. Safe to call more than once."""
        self._shutdown()

    def _shutdown(self) -> None:
        with self._lock:
            if self._closed:
                return
            self._closed = True
            waiting = list(self._pending.values())
            self._pending.clear()
        for call in waiting:
            call.error = ChannelClosed("the channel closed before the reply")
            call.done.set()
        self._jobs.put(None)
        try:
            self._writer.close()
        except (OSError, ValueError):
            pass
        if self._on_close is not None:
            try:
                self._on_close()
            except Exception:
                pass

    def _send(self, message: dict) -> None:
        if self._closed:
            raise ChannelClosed("the channel is closed")
        data = encode(message)
        try:
            with self._write_lock:
                self._writer.write(data)
                self._writer.flush()
        except (OSError, ValueError) as exc:
            self._shutdown()
            raise ChannelClosed(f"cannot write: {exc}") from exc

    def _reply(self, message: dict) -> None:
        try:
            self._send(message)
        except ChannelClosed:
            pass

    def _read_loop(self) -> None:
        try:
            while True:
                try:
                    line = self._reader.readline()
                except (OSError, ValueError):
                    break
                if not line:
                    break
                if not line.strip():
                    continue
                self._last_frame = time.monotonic()
                try:
                    self._dispatch(decode(line))
                except ProtocolError as exc:
                    self._reply({"id": None, "error": error_payload(exc)})
        finally:
            self._shutdown()

    def _dispatch(self, frame: dict) -> None:
        method = frame.get("method")
        params = frame.get("params", {})
        if isinstance(method, str):
            if not isinstance(params, dict):
                raise ProtocolError("params must be an object")
            if "id" not in frame:
                self._deliver_notice(method, params)
            elif _is_id(frame["id"]):
                self._jobs.put((frame["id"], method, params))
            else:
                raise ProtocolError("the id of a request must be an integer")
            return
        if "id" in frame and "method" not in frame:
            ident = frame["id"]
            if ident is None:
                return  # a protocol complaint from the peer: never answered
            if _is_id(ident) and "result" in frame:
                self._resolve(ident, result=frame["result"])
                return
            error = frame.get("error")
            if _is_id(ident) and isinstance(error, dict):
                where = error.get("where")
                if (
                    isinstance(error.get("type"), str)
                    and isinstance(error.get("message"), str)
                    and (where is None or isinstance(where, str))
                ):
                    self._resolve(
                        ident,
                        error=RemoteError(
                            error["type"], error["message"], where, error.get("data")
                        ),
                    )
                    return
        raise ProtocolError("a frame of no known shape")

    def _resolve(
        self, ident: int, result: Any = None, error: BaseException | None = None
    ) -> None:
        with self._lock:
            call = self._pending.pop(ident, None)
        if call is None:
            return  # a late reply to a call that timed out
        call.result = result
        call.error = error
        call.done.set()

    def _deliver_notice(self, method: str, params: dict) -> None:
        if self._on_notice is None:
            return
        try:
            self._on_notice(method, params)
        except Exception:
            pass  # a bad notice handler must not stop the reader

    def _serve_loop(self) -> None:
        while True:
            job = self._jobs.get()
            if job is None:
                return
            ident, method, params = job
            try:
                if self._on_request is None:
                    raise RemoteError("UnknownMethod", f"no handler for {method!r}")
                try:
                    result = self._on_request(method, params)
                except LookupError as exc:
                    raise RemoteError("UnknownMethod", str(exc) or method) from exc
                if isinstance(result, Deferred):
                    result._attach(lambda body, ident=ident: self._answer(ident, body))
                    continue
                frame = {"id": ident, "result": result}
                encode(frame)  # fail here, not half-way through a write
            except Exception as exc:
                frame = {"id": ident, "error": error_payload(exc)}
            self._reply(frame)

    def _answer(self, ident: int, body: dict) -> None:
        """Write the reply a ``Deferred`` finished with; one that cannot be encoded fails."""
        frame = {"id": ident, **body}
        try:
            encode(frame)
        except (TypeError, ValueError) as exc:
            frame = {"id": ident, "error": error_payload(exc)}
        self._reply(frame)
