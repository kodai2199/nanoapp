"""The bench's pure rules: parsing a typed number, the limits, the instrument name."""

import math
import re
from collections.abc import Mapping

from nanoapp_sdk.problem import Problem
from nanoapp_sdk.spec import KindSpec
from nanoapp_sdk.values import parse_number


_NAME = re.compile(r"[A-Za-z0-9_-]{1,40}")
_MAX_STEP_DELAY = 60.0  # seconds: the one limit with an upper bound


class _Invalid(ValueError):
    """Text that is not an acceptable number; `problem` says why: `invalid` with the
    `reason` (`not-a-number`, `not-finite`, `negative`, `zero-step`, `too-large`)
    and, for `too-large`, the `max`."""

    def __init__(self, reason: str, **facts: float) -> None:
        super().__init__(reason)
        self.problem = Problem("invalid", {"reason": reason, **facts})


def _typed(text: object) -> float:
    """A number as a user types it (the rule is the SDK's `parse_number`); `_Invalid`
    says why not: "not-finite" for "inf", "nan" and "1e999", else "not-a-number"."""
    value = parse_number(text)
    if value is not None:
        return value
    cleaned = text.strip() if isinstance(text, str) else ""
    if cleaned.isascii():
        try:
            found = float(cleaned.replace(",", "."))
        except ValueError:
            found = 0.0
        if not math.isfinite(found):
            raise _Invalid("not-finite")
    raise _Invalid("not-a-number")


def _parse_limit(name: str, text: str) -> float:
    value = _typed(text)
    if value < 0:
        raise _Invalid("negative")
    if name in ("max_step", "max_rate") and value == 0:
        raise _Invalid("zero-step")
    if name == "step_delay" and value > _MAX_STEP_DELAY:
        raise _Invalid("too-large", max=_MAX_STEP_DELAY)
    return value


def _limit_error(name: str, value: float | None) -> str | None:
    """Why a value a file holds cannot be used: only a `step_delay` over the bound."""
    if name == "step_delay" and value is not None and value > _MAX_STEP_DELAY:
        return "too-large"
    return None


def _number(value: object) -> float | None:
    """`value` if it is a finite number (not a bool), else None."""
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value) if math.isfinite(value) else None


def _beyond(kind: KindSpec, limits: Mapping[str, float], value: float) -> float | None:
    """The kind's bound when `value` is larger than it (either sign), else None."""
    largest = limits.get(kind.bound) if kind.bound is not None else None
    if largest is not None and abs(value) > largest:
        return largest
    return None


def _below_output(
    kind: KindSpec, limit: str, value: float | None, output: float | None
) -> bool:
    """A new bound under the value the channel is at."""
    return (
        limit == kind.bound
        and value is not None
        and output is not None
        and abs(output) > value
    )
