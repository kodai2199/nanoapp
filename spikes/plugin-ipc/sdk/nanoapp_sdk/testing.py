"""Dev mode: run an experiment against driver instances in one process, with no host."""

import threading
from dataclasses import dataclass, field

from .errors import error_payload
from .roles import SourceMeter
from .run import Run, execute, proxy_for
from .spec import get_spec


@dataclass
class RunResult:
    state: str  # "done" | "aborted" | "failed"
    points: list[dict] = field(default_factory=list)
    error: dict | None = None  # {"type", "message", "traceback"} when failed
    logs: list[str] = field(default_factory=list)


class _ListSink:
    def __init__(self) -> None:
        self.points: list[dict] = []
        self.logs: list[str] = []

    def point(self, row: dict) -> None:
        self.points.append(row)

    def progress(self, done: int, total: int) -> None:
        pass

    def log(self, message: str) -> None:
        self.logs.append(message)


def run_inprocess(
    experiment,
    *,
    params: dict | None = None,
    roles: dict[str, tuple[SourceMeter, str]],
    limits: dict | None = None,
    address: str = "SIM::TEST",
    abort_after_points: int | None = None,
) -> RunResult:
    """Run `experiment` with the same author code and limit enforcement as the real host.

    `roles` maps a role name to `(driver_instance, channel)`. Each distinct driver is connected once
    and made safe at the end, whatever the outcome. Raises ValueError for bad params or roles.
    """
    spec = get_spec(experiment)
    resolved = spec.resolve(params)
    wanted = {name for name, _ in spec.roles}
    if set(roles) != wanted:
        raise ValueError(f"roles must be exactly {sorted(wanted)}, got {sorted(roles)}")

    sink = _ListSink()
    run = Run(sink, threading.Event(), abort_after_points)
    proxies = {
        name: proxy_for(
            cls,
            lambda method, args, d=roles[name][0], c=roles[name][1]: d._sdk_call(
                c, method, args
            ),
            run,
        )
        for name, cls in spec.roles
    }

    drivers = list({id(d): d for d, _ in roles.values()}.values())
    connected: list[SourceMeter] = []
    try:
        for d in drivers:
            d._sdk_connect(address, limits)
            connected.append(d)
        state, error = execute(spec, run, proxies, resolved)
    except Exception as exc:  # connect failed
        state, error = "failed", error_payload(exc)
    for d in connected:
        try:
            d.make_safe()
        except Exception as exc:
            if error is None:
                state, error = "failed", error_payload(exc)
    return RunResult(state, sink.points, error, sink.logs)
