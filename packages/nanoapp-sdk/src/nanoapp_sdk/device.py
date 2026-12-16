"""Device fields an analysis asks for, remembered per sample.

``device.channel_length()``, ``device.channel_width()`` (unit ``"m"``) and
``device.oxide_capacitance()`` (unit ``"F/m2"``) each return a fresh ``Param``
that is optional, remembered per sample and shown under a "Device" heading, so
the one value a person types for a sample fills the field in every analysis.

A field is known by its argument name, so the argument must be named exactly
``channel_length``, ``channel_width`` or ``oxide_capacitance``: ``@analysis``
refuses any other name.

Example:

>>> from nanoapp_sdk import Inputs, analysis, device
>>> @analysis(name="Width", columns={"w": "m"})
... def width(
...     run,
...     runs=Inputs(vg="V"),
...     channel_width: float | None = device.channel_width(),
... ):
...     pass
>>> width.__nanoapp__.spec.parameters[0].remember
'sample'
"""

from __future__ import annotations

from nanoapp_sdk.declare.params import Heading, Param

__all__ = ["channel_length", "channel_width", "oxide_capacitance"]


def _field(name: str, unit: str, en: str, it: str) -> Param:
    param = Param(
        None,
        unit=unit,
        label={"en": en, "it": it},
        remember="sample",
        heading=Heading({"en": "Device", "it": "Dispositivo"}),
    )
    param._device = name
    return param


def channel_length() -> Param:
    """The channel length ``L``, in metres; name the argument ``channel_length``."""
    return _field("channel_length", "m", "Channel length", "Lunghezza del canale")


def channel_width() -> Param:
    """The channel width ``W``, in metres; name the argument ``channel_width``."""
    return _field("channel_width", "m", "Channel width", "Larghezza del canale")


def oxide_capacitance() -> Param:
    """The oxide capacitance per area, in F/m2; name the argument ``oxide_capacitance``."""
    return _field(
        "oxide_capacitance",
        "F/m2",
        "Oxide capacitance",
        "Capacità dell'ossido",
    )
