"""What the parts of the Run bridge share: a part that is released drops the callables it was given."""

from __future__ import annotations

import functools
from types import FunctionType, MethodType
from typing import Any


def nothing(*args: Any, **kwargs: Any) -> None:
    """What a released part calls in place of the bridge's callables."""


def drop_callbacks(part: object) -> None:
    """Replace the functions, bound methods and partials a part holds by `nothing`, so that the
    bridge it was built with is freed by reference counting once released."""
    for name, value in list(vars(part).items()):
        if isinstance(value, (FunctionType, MethodType, functools.partial)):
            setattr(part, name, nothing)
