"""Worker process: `python -m nanoapp_sdk.worker module:object`, cwd = the plugin directory.

Speaks protocol v1 (one JSON object per line, UTF-8) on the real stdin/stdout. Anything a plugin
prints goes to stderr, so it can never corrupt the protocol.
"""

import importlib
import json
import os
import sys
import threading
import traceback
from collections.abc import Callable
from typing import Any, BinaryIO

from .errors import error_payload, rebuild_exception
from .run import Run, execute, proxy_for
from .spec import ExperimentSpec, driver_manifest, get_spec

PROTOCOL = 1
FLUSH_INTERVAL = 0.05


class _Slot:
    def __init__(self) -> None:
        self.event = threading.Event()
        self.message: dict | None = None


class Channel:
    """JSON lines over a pair of binary streams, with requests in both directions."""

    def __init__(self, reader: BinaryIO, writer: BinaryIO) -> None:
        self._reader = reader
        self._writer = writer
        self._write_lock = threading.Lock()
        self._pending: dict[int, _Slot] = {}
        self._pending_lock = threading.Lock()
        self._next_id = 0
        self._closed = False

    def send(self, message: dict) -> None:
        data = json.dumps(message, default=str).encode("utf-8") + b"\n"
        with self._write_lock:
            try:
                self._writer.write(data)
                self._writer.flush()
            except (OSError, ValueError):
                os._exit(1)  # the host is gone; nobody is left to talk to

    def notify(self, method: str, **params: Any) -> None:
        self.send({"method": method, "params": params})

    def reply(
        self, request_id: int, result: Any = None, error: dict | None = None
    ) -> None:
        if error is not None:
            self.send({"id": request_id, "error": error})
        else:
            self.send({"id": request_id, "result": result})

    def request(self, method: str, params: dict) -> Any:
        """Blocking request to the host. Raises the rebuilt exception on an error reply."""
        slot = _Slot()
        with self._pending_lock:
            if self._closed:
                raise ConnectionError("host connection closed")
            self._next_id += 1
            request_id = self._next_id
            self._pending[request_id] = slot
        self.send({"id": request_id, "method": method, "params": params})
        slot.event.wait()
        message = slot.message
        if message is None:
            raise ConnectionError("host connection closed")
        if "error" in message:
            raise rebuild_exception(message["error"])
        return message.get("result")

    def serve(self, dispatch: Callable[[dict], bool]) -> None:
        """Read until EOF or until `dispatch` returns False. Replies go to waiting requests."""
        try:
            for raw in iter(self._reader.readline, b""):
                try:
                    message = json.loads(raw)
                except ValueError:
                    print(f"worker: ignoring malformed line {raw!r}", file=sys.stderr)
                    continue
                if "method" in message:
                    if not dispatch(message):
                        return
                else:
                    with self._pending_lock:
                        slot = self._pending.pop(message.get("id"), None)
                    if slot is not None:
                        slot.message = message
                        slot.event.set()
        finally:
            with self._pending_lock:
                self._closed = True
                slots, self._pending = list(self._pending.values()), {}
            for slot in slots:
                slot.event.set()  # message stays None: ConnectionError


def take_over_stdio() -> tuple[BinaryIO, BinaryIO]:
    """Return (stdin, stdout) for the protocol and point `sys.stdout` and fd 1 at stderr."""
    sys.stderr.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
    protocol_out = os.fdopen(os.dup(1), "wb")
    os.dup2(2, 1)  # even C-level writes to fd 1 land on stderr
    sys.stdout = sys.stderr
    return sys.stdin.buffer, protocol_out


def _handle(
    channel: Channel, message: dict, table: dict[str, Callable[[dict], Any]]
) -> bool:
    """Run one request through `table`. Returns False after `shutdown`."""
    method, request_id = message["method"], message.get("id")
    handler = table.get(method)
    try:
        if handler is None:
            if request_id is None:
                return True  # unknown notification
            raise ValueError(f"unknown method {method!r}")
        result = handler(message.get("params") or {})
    except Exception as exc:
        if request_id is not None:
            channel.reply(request_id, error=error_payload(exc))
        return True
    if request_id is not None:
        channel.reply(request_id, result)
    return method != "shutdown"


def run_driver(cls: type, channel: Channel) -> None:
    instance = cls()
    connected = False

    def connect(params: dict) -> None:
        nonlocal connected
        instance._sdk_connect(params["address"], params.get("limits"))
        connected = True

    def require_connected() -> Any:
        if not connected:
            raise RuntimeError("driver is not connected")
        return instance

    table = {
        "describe": lambda params: driver_manifest(cls),
        "shutdown": lambda params: None,
        "connect": connect,
        "call": lambda params: require_connected()._sdk_call(
            params["channel"], params["method"], params.get("args", [])
        ),
        "state": lambda params: require_connected()._sdk_state(),
        "make_safe": lambda params: require_connected().make_safe(),
    }
    channel.serve(lambda message: _handle(channel, message, table))


class _BatchingSink:
    """Collects points and progress and sends them at most every 50 ms, and at the end."""

    def __init__(self, channel: Channel) -> None:
        self._channel = channel
        self._lock = threading.Lock()
        self._points: list[dict] = []
        self._progress: tuple[int, int] | None = None
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, name="flusher", daemon=True)
        self._thread.start()

    def point(self, row: dict) -> None:
        with self._lock:
            self._points.append(row)

    def progress(self, done: int, total: int) -> None:
        with self._lock:
            self._progress = (done, total)

    def log(self, message: str) -> None:
        print(message, file=sys.stderr, flush=True)

    def _loop(self) -> None:
        while not self._stop.wait(FLUSH_INTERVAL):
            self.flush()

    def flush(self) -> None:
        with self._lock:  # held while sending so batches keep their order
            points, self._points = self._points, []
            progress, self._progress = self._progress, None
            if points:
                self._channel.notify("run.points", points=points)
            if progress is not None:
                self._channel.notify(
                    "run.progress", done=progress[0], total=progress[1]
                )

    def close(self) -> None:
        self._stop.set()
        self._thread.join()
        self.flush()


def run_experiment(spec: ExperimentSpec, channel: Channel) -> None:
    lock = threading.Lock()
    state: dict[str, Any] = {"thread": None, "abort": threading.Event()}

    def role_call(role: str, method: str, args: list) -> Any:
        return channel.request(
            "role.call", {"role": role, "method": method, "args": args}
        )

    def execute_run(params: dict, abort: threading.Event) -> None:
        sink = _BatchingSink(channel)
        run = Run(sink, abort)
        proxies = {
            name: proxy_for(cls, lambda m, a, n=name: role_call(n, m, a), run)
            for name, cls in spec.roles
        }
        channel.notify("run.state", state="running", error=None)
        final, error = execute(spec, run, proxies, params)
        sink.close()  # points and progress first, then the final state
        channel.notify("run.state", state=final, error=error)

    def start(params: dict) -> dict:
        resolved = spec.resolve(params.get("params"))
        with lock:
            thread = state["thread"]
            if thread is not None and thread.is_alive():
                raise RuntimeError("a run is already active")
            state["abort"] = abort = threading.Event()
            state["thread"] = threading.Thread(
                target=execute_run, args=(resolved, abort), name="run", daemon=True
            )
            state["thread"].start()
        return {"started": True}

    def abort(params: dict) -> None:
        state["abort"].set()

    table = {
        "describe": lambda params: spec.manifest(),
        "shutdown": lambda params: None,
        "start": start,
        "abort": abort,
    }
    channel.serve(lambda message: _handle(channel, message, table))


def load_target(target: str) -> Any:
    module_name, _, attribute = target.partition(":")
    if not module_name or not attribute:
        raise SystemExit(f"target must look like module:object, got {target!r}")
    sys.path.insert(0, os.getcwd())
    return getattr(importlib.import_module(module_name), attribute)


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 1:
        print("usage: python -m nanoapp_sdk.worker module:object", file=sys.stderr)
        return 2
    stdin, stdout = take_over_stdio()
    channel = Channel(stdin, stdout)
    try:
        target = load_target(argv[0])
        if hasattr(target, "_sdk_driver"):
            kind = "driver"
        else:
            spec = get_spec(target)
            kind = "experiment"
    except Exception:
        traceback.print_exc()
        return 2
    channel.notify("hello", protocol=PROTOCOL, kind=kind, pid=os.getpid())
    if kind == "driver":
        run_driver(target, channel)
    else:
        run_experiment(spec, channel)
    stdout.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
