"""The kind a Keithley plays beside ``SourceMeter``. An experiment that reads a Keithley as a
meter keeps its own copy, with the same name, methods, limits and ``at_end``."""

from nanoapp_sdk import kinds


class DCMeter(kinds.Kind):
    """Reads a DC voltage and current, put back as found when the run ends.

    ``start_meter(mode, limit)``: ``mode`` is ``"voltmeter"`` (sources 0 A under a voltage
    limit of ``limit`` volts), ``"ammeter"`` (sources 0 V under a current limit of ``limit``
    amperes) or ``"as_is"`` (changes nothing; ``limit`` is not looked at, and an output that
    is off is refused). ``meter_voltage()`` and ``meter_current()`` take one reading each.
    ``end_meter()`` puts the channel back: an output the run switched on goes to 0 and off,
    one found on goes to 0 V and stays on.
    """

    label = {"en": "DC meter", "it": "Misuratore DC"}
    methods = ("start_meter", "meter_voltage", "meter_current", "end_meter")
    safe = "end_meter"
    at_end = ("zero",)
