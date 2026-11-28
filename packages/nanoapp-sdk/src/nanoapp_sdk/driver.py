"""``@driver``: a class becomes an instrument driver."""

from __future__ import annotations

import inspect
import os
from dataclasses import dataclass

from . import roles as _roles
from .errors import DeclarationError


@dataclass(frozen=True)
class DriverSpec:
    """What ``@driver`` learned from a class. Stored as ``cls.__nanoapp__``."""

    name: str
    cls: type
    roles: tuple  # the role classes it plays, Raw included when it has write and query
    channels: tuple  # channel names, as text
    kind: str = "driver"


def driver(*, name: str, channels):
    """Mark a class as a driver and return it unchanged, with ``__nanoapp__`` set.

    The class builds on at least one role class and has ``connect(address)`` and every
    method of the roles it builds on. ``disconnect()`` and ``identify()`` are optional.
    ``channels`` is a non-empty list of distinct names (text).

    Every mistake raises ``DeclarationError`` when the file is loaded, starting with the
    file name and the class's line and naming what is missing. A class that is not
    written as a subclass of a role but has callable ``write`` and ``query`` plays
    ``roles.Raw`` all the same.

    Example:

        >>> from nanoapp_sdk import driver, roles
        >>> @driver(name="Toy meter", channels=("a",))
        ... class Toy(roles.SourceMeter):
        ...     def connect(self, address):
        ...         pass
        ...     def set_voltage(self, channel, volts):
        ...         pass
        ...     def measure_voltage(self, channel):
        ...         return 0.0
        ...     def measure_current(self, channel):
        ...         return 0.0
        >>> Toy.__nanoapp__.channels
        ('a',)
        >>> Toy.__nanoapp__.roles == (roles.SourceMeter,)
        True
    """

    def decorate(cls):
        where = _where(cls)

        def refuse(message):
            raise DeclarationError(f"{where} {message}")

        if not isinstance(name, str) or not name.strip():
            refuse('the driver needs a name, for example name="Keithley 2636B"')
        if (
            isinstance(channels, (str, bytes))
            or not isinstance(channels, (list, tuple))
            or not channels
        ):
            refuse(
                'channels must be a non-empty list of names, for example channels=("a", "b")'
            )
        for channel in channels:
            if not isinstance(channel, str) or not channel:
                refuse(
                    f'channels must be names written as text, such as "a"; got {channel!r}'
                )
        if len(set(channels)) != len(channels):
            refuse(f"channels must be distinct; got {tuple(channels)!r}")

        played = _roles_of(cls)
        if not played:
            refuse(
                f"{cls.__name__} plays no role: write 'class {cls.__name__}(roles.SourceMeter)' "
                "or another role from nanoapp_sdk.roles"
            )
        if not callable(getattr(cls, "connect", None)):
            refuse(
                f"{cls.__name__} has no connect(address): add 'def connect(self, address)'"
            )
        for role in played:
            for method in role.methods:
                if not callable(getattr(cls, method, None)):
                    refuse(
                        f"{cls.__name__} is missing '{method}', which {role.__name__} needs: "
                        f"add 'def {method}(self, ...)'"
                    )

        cls.__nanoapp__ = DriverSpec(
            name=name, cls=cls, roles=played, channels=tuple(channels)
        )
        return cls

    return decorate


def _roles_of(cls) -> tuple:
    """The roles a class builds on, in MRO order, then Raw if it has write and query."""
    found = []
    for base in cls.__mro__[1:]:
        if (
            issubclass(base, _roles.Role)
            and base.__dict__.get("methods")
            and "__nanoapp__" not in base.__dict__
        ):
            found.append(base)
    if (
        _roles.Raw not in found
        and callable(getattr(cls, "write", None))
        and callable(getattr(cls, "query", None))
    ):
        found.append(_roles.Raw)
    return tuple(found)


def _where(cls) -> str:
    """``file.py:line`` of the ``class`` statement, as well as it can be found."""
    try:
        lines, first = inspect.getsourcelines(cls)
        for offset, text in enumerate(lines):
            if text.lstrip().startswith("class "):
                return f"{os.path.basename(inspect.getsourcefile(cls) or '?')}:{first + offset}:"
    except (OSError, TypeError):
        pass
    for member in vars(cls).values():
        code = getattr(member, "__code__", None)
        if code is not None:
            return f"{os.path.basename(code.co_filename)}:{code.co_firstlineno}:"
    return f"{cls.__module__}.{cls.__name__}:"
