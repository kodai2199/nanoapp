"""Roles: what an instrument can do, as seen by a driver author and by an experiment author.

A driver subclasses a role and fills in the primitive methods. The SDK wraps those methods so that
safety limits are enforced around the author's code, never inside it. An experiment sees the role as
a proxy bound to one channel.
"""

import functools
import math
from collections.abc import Callable
from typing import Any, ClassVar

from .errors import LimitError

DEFAULT_LIMITS: dict[str, float] = {"max_voltage": math.inf, "max_step": 1.0}


class SourceMeterProxy:
    """Experiment-side view of one SourceMeter channel. Every call is an abort checkpoint."""

    def __init__(self, invoke: Callable[[str, list], Any], check: Callable[[], None]):
        self._invoke = invoke
        self._check = check

    def _call(self, method: str, *args: Any) -> Any:
        self._check()
        return self._invoke(method, list(args))

    def ramp_to(self, volts: float) -> None:
        self._call("ramp_to", volts)

    def set_voltage(self, volts: float) -> None:
        self._call("set_voltage", volts)

    def measure_voltage(self) -> float:
        return self._call("measure_voltage")

    def measure_current(self) -> float:
        return self._call("measure_current")


class Role:
    """Base of all roles. `_role_name` is what the manifests call the role."""

    _role_name: ClassVar[str]
    proxy_class: ClassVar[type]


class SourceMeter(Role):
    """Drivers implement `connect`, `set_voltage`, `measure_voltage` and `measure_current`.

    The SDK provides `ramp_to` and `make_safe` and enforces `max_voltage` on every `set_voltage`.
    """

    _role_name = "SourceMeter"
    proxy_class = SourceMeterProxy
    # Methods a host or experiment may invoke on a channel.
    _sdk_methods = ("set_voltage", "measure_voltage", "measure_current", "ramp_to")

    def __init__(self) -> None:
        self._sdk_limits = dict(DEFAULT_LIMITS)
        self._sdk_setpoints: dict[str, float] = {}

    def __init_subclass__(cls, **kwargs: Any) -> None:
        super().__init_subclass__(**kwargs)
        inner = cls.__dict__.get("set_voltage")
        if inner is not None:

            @functools.wraps(inner)
            def guarded(self: "SourceMeter", channel: str, volts: float) -> None:
                self._sdk_check_voltage(volts)
                inner(self, channel, volts)
                self._sdk_setpoints[channel] = float(volts)

            cls.set_voltage = guarded  # type: ignore[method-assign]

    # What the author implements.

    def connect(self, address: str) -> None:
        raise NotImplementedError

    def set_voltage(self, channel: str, volts: float) -> None:
        raise NotImplementedError

    def measure_voltage(self, channel: str) -> float:
        raise NotImplementedError

    def measure_current(self, channel: str) -> float:
        raise NotImplementedError

    # What the SDK provides.

    def ramp_to(self, channel: str, volts: float) -> None:
        """Walk to `volts` in steps of at most `max_step`, calling `set_voltage` for each."""
        self._sdk_check_voltage(volts)  # refuse the whole ramp before the first step
        target = float(volts)
        current = self._sdk_setpoints.get(channel)
        if current is None:
            current = float(self.measure_voltage(channel))
        delta = target - current
        steps = math.ceil(abs(delta) / self._sdk_limits["max_step"] - 1e-9)
        for i in range(1, steps + 1):
            self.set_voltage(
                channel, target if i == steps else current + delta * i / steps
            )

    def make_safe(self) -> None:
        """Ramp every channel to 0 V. Tries every channel, then raises the first error."""
        first: Exception | None = None
        for channel in self._sdk_channels():
            try:
                self.ramp_to(channel, 0.0)
            except Exception as exc:
                first = first or exc
        if first is not None:
            raise first

    # Plumbing used by the worker and by `testing`.

    def _sdk_channels(self) -> list[str]:
        info = getattr(type(self), "_sdk_driver", None)
        return list(info["channels"]) if info else list(self._sdk_setpoints)

    def _sdk_check_voltage(self, volts: float) -> None:
        limit = self._sdk_limits["max_voltage"]
        if not math.isfinite(volts) or abs(volts) > limit:
            raise LimitError(f"{volts} V is beyond max_voltage {limit} V")

    def _sdk_connect(self, address: str, limits: dict | None = None) -> None:
        merged = {**DEFAULT_LIMITS, **(limits or {})}
        if not merged["max_step"] > 0:
            raise ValueError("max_step must be positive")
        self._sdk_limits = merged
        self._sdk_setpoints = {}
        self.connect(address)

    def _sdk_call(self, channel: str, method: str, args: list) -> Any:
        if method not in self._sdk_methods:
            raise ValueError(f"unknown role method {method!r}")
        if channel not in self._sdk_channels():
            raise ValueError(f"unknown channel {channel!r}")
        return getattr(self, method)(channel, *args)

    def _sdk_state(self) -> dict:
        return {
            "channels": {
                channel: {
                    "voltage": float(self.measure_voltage(channel)),
                    "current": float(self.measure_current(channel)),
                }
                for channel in self._sdk_channels()
            }
        }
