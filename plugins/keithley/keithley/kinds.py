"""The kind a Keithley plays beside ``SourceMeter``. An experiment that reads a Keithley as a
meter keeps its own copy, with the same name, methods, limits and ``at_end``."""

from nanoapp_sdk import LimitError, kinds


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
