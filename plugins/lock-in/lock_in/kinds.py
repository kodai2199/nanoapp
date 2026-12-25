"""The kinds the lock-in experiment asks for: its own copies, by name, of those the drivers declare
(``sr830``, ``hp34401a`` and ``keithley``), word for word (``test_kinds.py`` and the core's
``test_kind_copies_agree`` keep them true). Nothing is imported from the drivers' plugins.
"""

from nanoapp_sdk import LimitError, kinds
from nanoapp_sdk.kinds import (
    SourceMeter,
)  # the SDK's own: any Keithley channel plays it

__all__ = [
    "DCMeter",
    "DCSource",
    "LockIn",
    "Multimeter",
    "SineOutput",
    "SourceMeter",
    "Voltmeter",
]


class LockIn(kinds.Kind):
    """Reads X and Y against the internal reference, and sets its frequency (a run
    holds one role per channel, so the experiment's frequency goes through this one)."""

    label = {"en": "Lock-in", "it": "Lock-in"}
    field_labels = {
        "frequency": {"en": "Frequency", "it": "Frequenza"},
        "max_frequency": {"en": "Largest frequency", "it": "Frequenza massima"},
    }
    methods = (
        "set_reference",
        "set_input",
        "input",
        "set_filter",
        "read_xy",
        "overloads",
        "state",
        "set_frequency",
        "frequency",
    )
    limits = ("max_frequency",)
    limit_units = {"max_frequency": "Hz"}
    readings = (("frequency", "Hz", "frequency"),)
    setting = ("frequency", "Hz", "set_frequency")
    level = "frequency"
    bound = "max_frequency"
    at_end = ("keep",)


class SineOutput(kinds.Kind):
    """The sine output's amplitude (rms). It has no zero: 4 mV is the smallest."""

    label = {"en": "Sine output", "it": "Uscita sinusoidale"}
    field_labels = {
        "amplitude": {"en": "Amplitude", "it": "Ampiezza"},
        "max_step": {"en": "Largest jump", "it": "Salto massimo"},
        "step_delay": {"en": "Wait between steps", "it": "Attesa tra i passi"},
    }
    methods = ("set_amplitude", "amplitude")
    limits = ("max_step", "step_delay")
    limit_units = {"max_step": "V", "step_delay": "s"}
    default_limits = {"max_step": 0.002, "step_delay": 0.1}
    readings = (("amplitude", "V", "amplitude"),)
    setting = ("amplitude", "V", "set_amplitude")
    level = "amplitude"
    zero = 0.004
    at_end = ("keep",)


class DCSource(kinds.Kind):
    """A DC output: sets a level and reads it back."""

    label = {"en": "DC source", "it": "Sorgente DC"}
    field_labels = {
        "level": {"en": "Level", "it": "Livello"},
        "max_level": {"en": "Largest level", "it": "Livello massimo"},
        "max_step": {"en": "Largest jump", "it": "Salto massimo"},
        "step_delay": {"en": "Wait between steps", "it": "Attesa tra i passi"},
    }
    methods = ("set_level", "level")
    limits = ("max_level", "max_step", "step_delay")
    limit_units = {"max_level": "V", "max_step": "V", "step_delay": "s"}
    default_limits = {"max_step": 0.001, "step_delay": 0.1}
    readings = (("level", "V", "level"),)
    setting = ("level", "V", "set_level")
    level = "level"
    bound = "max_level"
    at_end = ("zero", "keep")


class Voltmeter(kinds.Kind):
    """A DC input: reads a voltage."""

    label = {"en": "Voltmeter", "it": "Voltmetro"}
    field_labels = {"voltage": {"en": "Voltage", "it": "Tensione"}}
    methods = ("read_voltage",)
    readings = (("voltage", "V", "read_voltage"),)
    at_end = ("keep",)


class Multimeter(kinds.Kind):
    """Reads a DC or AC voltage, set up once per run.

    ``configure_voltage(mode, nplc, bandwidth)``: ``mode`` is ``"dc"`` or ``"ac"``;
    ``nplc`` (0.02, 0.2, 1, 10 or 100) matters in DC, ``bandwidth`` (3, 20 or 200 Hz)
    in AC; the other one is not looked at. ``read_voltage()`` takes one reading.
    """

    label = {"en": "Multimeter", "it": "Multimetro"}
    field_labels = {"voltage": {"en": "Voltage", "it": "Tensione"}}
    methods = ("configure_voltage", "read_voltage")
    readings = (("voltage", "V", "read_voltage"),)
    at_end = ("keep",)


class DCMeter(kinds.Kind):
    """Reads a DC voltage and current, put back as found when the run ends.

    ``start_meter(mode, limit)``: ``mode`` is ``"voltmeter"`` (sources 0 A under a voltage
    limit of ``limit`` volts), ``"ammeter"`` (sources 0 V under a current limit of ``limit``
    amperes) or ``"as_is"`` (changes nothing; ``limit`` is not looked at, and an output that
    is off is refused). ``meter_voltage()`` and ``meter_current()`` take one reading each.
    ``end_meter()`` puts the channel back: an output the run switched on goes to 0 and off,
    one found on goes to 0 V and stays on.

    Every move of a live voltage output (the ammeter's start, ``end_meter``, ``set_voltage``)
    keeps the channel's steps: ``max_step`` and ``step_delay``. The kind walks, as
    ``SourceMeter`` does, and hands the driver the walk (``_meter_walker``) before the two
    calls that move the output in the middle of their own work.

    ``current_limit`` goes to the driver (``set_current_limit(amps)``) before the first
    ``set_voltage`` off zero, unless a meter is started: that has the limit it was given.
    """

    label = {"en": "DC meter", "it": "Misuratore DC"}
    methods = (
        "start_meter",
        "meter_voltage",
        "meter_current",
        "end_meter",
        "set_voltage",
        "measure_voltage",
    )
    limits = ("max_voltage", "max_step", "step_delay", "current_limit")
    limit_units = {
        "max_voltage": "V",
        "max_step": "V",
        "step_delay": "s",
        "current_limit": "A",
    }
    setting = ("voltage", "V", "set_voltage")
    level = "measure_voltage"
    bound = "max_voltage"
    safe = "end_meter"
    at_end = ("zero",)

    @classmethod
    def call(cls, link, method, *args):
        if method in ("start_meter", "end_meter"):
            link.send("_meter_walker", cls.walker(link))
            link.state["limited"] = False
        elif method == "set_voltage" and args and args[0] != cls.zero:
            cls._limit(link, args[0])
        value = super().call(link, method, *args)
        if method == "start_meter":  # by the meter's own limit
            link.state["limited"] = True
        return value

    @classmethod
    def _limit(cls, link, level):
        """The channel's current limit, sent once before a level off zero."""
        amps = link.limits.get("current_limit")
        if amps is None or link.state.get("limited"):
            return
        try:
            link.send("set_current_limit", amps)
            link.state["limited"] = True
        except LimitError:  # not at the level it is at: nearer zero is safer without
            held = link.state.get(cls.setting[0])
            if not isinstance(held, float) or abs(level) >= abs(held):
                raise

    @classmethod
    def make_safe(cls, link):
        """``end_meter``, which walks what it must; then to zero a level still held off it: set
        with no meter started, or left by a walk that failed."""
        try:
            link.send("_meter_walker", cls.walker(link))
            link.send(cls.safe)
        finally:  # a voltmeter holds no level, so its channel is not walked
            if link.state.get(cls.setting[0], cls.zero) != cls.zero:
                super().make_safe(link)
