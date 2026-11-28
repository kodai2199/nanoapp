"""``@driver``: a class becomes an instrument driver."""

from __future__ import annotations

from dataclasses import dataclass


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
    file name and the class's line and naming what is missing.
    """
    raise NotImplementedError
