"""The wire protocol between the app core and a plugin worker. Standard library only.

One JSON object per line (UTF-8), in three shapes: a request ``{"id", "method",
"params"}``, a reply ``{"id", "result"}`` or ``{"id", "error"}``, and a notice
``{"method", "params"}`` that is never answered. Private: not part of the plugin API.

The methods are the keys of ``_handlers`` in ``_worker.py``. The protocol has one version,
``PROTOCOL``: the worker's ``hello`` says it, and the core refuses a worker that says another
(the plugin's environment must then be rebuilt with the current SDK).

A driver worker answers ``discover``, its search for instruments, with no parameters:
``{"found": [{"address", "description"}]}``. A worker that lacks it answers ``UnknownMethod``.
During a run (between ``run.begin`` and ``run.end``) a driver worker sends the notice
``run.readings`` as ``{"run": <id>, "readings": [{"kind", "channel", "set", "read",
"age"}]}``. ``kind`` is the kind class's name, ``channel`` the channel (``None`` for a
whole-instrument kind), ``set`` is ``{quantity: value}`` for what the kind declares as its
``setting`` (or ``{}``), ``read`` the same for its ``readings``, and ``age`` the seconds since
the binding was last set or read, by the worker's clock. The list holds only the bindings that
changed since the previous notice; at most four notices a second per worker (the latest values
win), and one last notice after ``safe`` and before ``run.end`` is answered. The worker makes
no call to the driver for it. In a driver worker ``bind`` items may carry ``"at_end"``, and
the reply to ``safe`` may carry ``"kept": {binding: {"value", "unit"}}`` beside ``"results"``:
the channels left as they are (only when something is kept on). ``safe`` may carry
``"failed": true`` (the run ended failed): then nothing is kept, every channel is brought to zero.

An experiment worker answers, any number of times and with or without a run (before
``start``, during it or after it, on the request thread): ``form`` with ``{"params": {...},
"roles": {...}}`` -> ``{"problems": [{"field", "message"}], "layout": {"columns", "plots"} |
null}``, the author's ``check`` and ``layout`` for these values and picked channels
(``message`` is text or a language dict); a parameter or a pick that does not fit comes back
as a problem on its field (``"top"``, ``"gate"``, ``"sources[1].value"``), and an exception of
the author's own code as ``{"problems": [], "layout": null, "error": {"type", "message",
"file", "line"}}``. ``confirm`` with the same params -> ``{"lines": [...]}`` (text or language
dicts), or ``{"lines": [], "error": {...}}`` likewise. ``roles`` is ``{role: null | pick |
[pick, ...]}``, a pick being ``{"channel": text, "kind": text, "settings": {...}}``. ``start``
takes the same ``roles`` (a pick may add ``"binding"``, the name the core routes ``kind.call``
by, ``"role"`` or ``"role[i]"``, and ``"at_end"``, ``"zero"`` or ``"keep"``); an experiment's
``start`` without ``roles`` is refused. When the experiment has a ``layout``, the worker sends
one notice before the first point, ``run.layout`` with ``{"run": <id>, "columns": [{"name",
"unit", "label"?}], "plots": [...]}`` in the manifest's shapes.

An error reply may carry ``"data"`` (JSON) beside ``type``, ``message`` and ``where``. Time
limits: the author's ``check``, ``layout`` and ``confirm`` run on a thread of their own, one
at a time, and a ``form`` or ``confirm`` that takes longer than 5 s is answered as the
plugin's error (``{"type": "Timeout", "message": "check took longer than 5 s", "file",
"line"}``, the file and line of the author's function), never left hanging. While one is
still running, a new ``form`` or ``confirm`` is answered at once with the same shape of error
(``type`` "Busy", "the previous check is still running"), not queued. ``describe``, ``start``
and ``shutdown`` are answered all the while, and ``shutdown`` ends the process even then.
``form`` lists every parameter and pick problem (not only the first, each on the field at
fault, a pick whose ``kind`` is not its role's included); ``check`` runs only when there are
none, but ``layout`` is still given when it can be computed (``null`` when parameters are at
fault, or it fails for the problems listed). ``confirm`` answers ``{"lines": [...]}``, or
``{"lines": [], "problems": [{"field", "message"}]}`` (``form``'s shape) when parameters or
picks do not fit, or ``{"lines": [], "error": {...}}`` when the author's code fails or
overruns; a pick's ``"at_end"`` reaches it as ``pick.at_end`` (the pick's own, else the
role's first at_end value). ``start`` runs ``check`` (and ``layout`` when declared) first, under the
same limit and before any instrument call; a problem, the author's error or an overrun
refuses it with an error reply whose ``data`` is ``{"problems": [...]}`` (plus ``"error":
{...}`` for the author's error), and two bindings with one name are refused with
``ParameterError``. At the end of input (the core has gone) every binding is made safe,
``"keep"`` included, since only the core remembers a keep; the worker says so on standard
error. The final ``run.state`` notice of an experiment worker says how the run ended,
``"state": "done"|"stopped"|"failed"``, and also carries ``"started": true|false``: whether the experiment function was called (false when the layout was refused
or raised first), so a core can skip making channels safe for a run that never touched them;
a ``start`` refused by ``check`` or ``layout`` sends no notice at all.

The ``hello`` of a worker started on an ``@analysis`` says ``"kind": "analysis"``. Its
``start`` has no ``roles`` and carries ``"inputs"`` in their place, the runs the person
picked: ``[{"id", "name", "sample", "parameters": {name: value}, "units": {column: SI unit},
"fields": {name: value}, "columns": {analysis column: [numbers]}}]``, each column in SI units
and named as the analysis names it (the core maps the run's columns), an optional one left
out when the run has none. ``"fields"`` (always there, ``{}`` when the analysis has none) holds
the values of the analysis's ``remember="sample"`` parameters for the run's sample, which
differ from sample to sample; the top-level ``params`` keep the other settings. The worker
calls the analysis once per set of runs whose ``fields`` are the same (sets in first-seen
order), with ``fields`` merged over ``params``; the rows, plots and log of all calls are the
one result. It refuses a ``start`` (``ParameterError``) whose inputs miss a needed column or
``fields``, differ in a column's length, or hold a set (all the runs when there is one)
fewer than ``Runs(min=)`` or more than ``Runs(max=)``; with several sets the message names
the samples. The
rest is an experiment's: ``run.points``, ``run.log``, ``run.progress``, ``run.layout``,
``run.state``, ``run.stop`` and ``form`` (an analysis has no ``confirm``: ``UnknownMethod``).
"""

import json
import queue
import threading
import time
from collections.abc import Callable
from typing import Any, BinaryIO

PROTOCOL = 6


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
