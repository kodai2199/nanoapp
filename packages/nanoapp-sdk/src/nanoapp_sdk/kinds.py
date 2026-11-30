"""Kinds: what an instrument can do, whatever its model."""

from __future__ import annotations

import math

from .errors import LimitError

__all__ = ["Kind", "Raw", "SourceMeter", "by_name"]


class Kind:
    """The base of every kind. A new kind is a class on ``Kind``.

    ``methods``
        The calls an experiment may make, by name. Positional arguments only.
    ``limits``
        The names of the safety limits this kind understands.
    ``limit_units``
        One unit (text) for each name in ``limits``, so that a window can draw a form.
    ``readings``
        What can be read: ``(name, unit, method)`` for each, the method one of ``methods``.
    ``setting``
        What can be set by hand: ``(name, unit, method)``, or ``None`` when nothing can.
    ``whole_instrument``
        False: an experiment gets one channel, and the driver's methods take the
        channel as their first argument. True: the experiment gets the whole
        instrument and the driver's methods take no channel.
    ``by_methods``
        False: a driver plays this kind by building on its class. True: any driver
        that has the methods can be bound to it.

    ``call`` and ``make_safe`` receive a *link*, the SDK's line to one bound channel:

    ``link.send(method, *args)``  one call of the driver's own method
    ``link.limits``               the limits of this run, as a dict; a missing key is no limit
    ``link.name``                 the experiment's argument name, for messages
    ``link.state``                a dict the kind may use; empty at the start of each run
    ``link.sleep(seconds)``       a wait between two instructions
    ``link.checkpoint()``         lets Stop and Pause act in the middle of a long call
    ``link.log(message)``         a line in the run log

    Example:

        >>> from nanoapp_sdk import driver, experiment, kinds, testing
        >>> class Thermometer(kinds.Kind):
        ...     methods = ("read_temperature",)
        >>> @driver(name="Toy thermometer", channels=("stage",))
        ... class Toy(Thermometer):
        ...     def connect(self, address):
        ...         pass
        ...     def read_temperature(self, channel):
        ...         return 4.2
        >>> @experiment(name="Cold", columns={"t": "K"})
        ... def cold(run, stage: Thermometer):
        ...     run.emit(t=stage.read_temperature())
        >>> testing.run(cold, roles={"stage": Toy()}).points
        [{'t': 4.2}]
    """

    methods: tuple = ()
    limits: tuple = ()
    limit_units: dict = {}
    readings: tuple = ()
    setting: tuple | None = None
    whole_instrument: bool = False
    by_methods: bool = False

    @classmethod
    def call(cls, link, method, *args):
        """Carry out one call of an experiment. By default: straight to the driver."""
        return link.send(method, *args)

    @classmethod
    def make_safe(cls, link):
        """Bring the channel to its safe state. By default there is nothing to do."""
        return None


class SourceMeter(Kind):
    """One channel that sets a voltage and reads voltage and current.

    The experiment calls ``set_voltage(volts)``, ``measure_voltage()`` and
    ``measure_current()``. The driver writes the same three with ``channel`` first.

    Limits: ``max_voltage`` (largest voltage, either sign; beyond it ``LimitError`` and
    nothing is sent), ``max_step`` (largest single change; a larger one is walked in
    steps, the last of which lands exactly on the target) and ``step_delay`` (wait
    between two steps of a walk; none before the first or after the last). The walk
    starts from the last voltage set on this channel in this run; before the first one
    the driver is asked with ``measure_voltage``. Each step is a checkpoint.

    Safe state: the channel walks back to 0 V, under the same limits.

    Example:

        >>> from nanoapp_sdk import experiment, kinds, testing
        >>> @experiment(name="Up", columns={"v": "V"})
        ... def up(run, out: kinds.SourceMeter):
        ...     out.set_voltage(2.0)
        >>> meter = testing.SimSourceMeter(noise=0)
        >>> result = testing.run(up, roles={"out": (meter, "a")}, limits={"max_step": 1.0})
        >>> meter.history
        [('a', 1.0), ('a', 2.0), ('a', 1.0), ('a', 0.0)]
    """

    methods = ("set_voltage", "measure_voltage", "measure_current")
    limits = ("max_voltage", "max_step", "step_delay")
    limit_units = {"max_voltage": "V", "max_step": "V", "step_delay": "s"}
    readings = (
        ("voltage", "V", "measure_voltage"),
        ("current", "A", "measure_current"),
    )
    setting = ("voltage", "V", "set_voltage")

    @classmethod
    def call(cls, link, method, *args):
        if method == "set_voltage":
            if len(args) != 1:
                raise TypeError(
                    f"{link.name}.set_voltage() takes one value, the voltage; "
                    f"got {len(args)}"
                )
            return cls._walk(link, args[0])
        return link.send(method, *args)

    @classmethod
    def make_safe(cls, link):
        cls._walk(link, 0.0)

    @classmethod
    def _walk(cls, link, volts):
        """Go to ``volts`` under the limits, in steps if ``max_step`` asks for them."""
        if (
            isinstance(volts, bool)
            or not isinstance(volts, (int, float))
            or not math.isfinite(volts)
        ):
            raise TypeError(
                f"{link.name}: a voltage must be a finite number, in volts; got {volts!r}"
            )
        volts = float(volts)
        largest = link.limits.get("max_voltage")
        if largest is not None and abs(volts) > largest:
            raise LimitError(
                f"{link.name}: {volts} V is beyond the limit of {largest} V (max_voltage)"
            )
        start = link.state.get("voltage")
        if start is None:
            start = float(link.send("measure_voltage"))
        delta = volts - start
        biggest = link.limits.get("max_step")
        steps = 1
        if biggest is not None:
            steps = max(1, math.ceil(abs(delta) / biggest - 1e-9))
        delay = link.limits.get("step_delay", 0)
        for i in range(1, steps + 1):
            if i > 1:
                link.checkpoint()
                if delay > 0:
                    link.sleep(delay)
            value = volts if i == steps else start + delta * i / steps
            link.send("set_voltage", value)
            link.state["voltage"] = value


class Raw(Kind):
    """A whole instrument spoken to in its own command language.

    The experiment calls ``write(command)`` and ``query(command)``. Any driver that has
    these two methods can be bound. Nothing is checked: raw commands go around the
    limits. Each one is written to the run log as ``raw write: <command>`` or
    ``raw query: <command>``. There is no safe state.

    Example:

        >>> from nanoapp_sdk import experiment, kinds, testing
        >>> @experiment(name="Who", columns={"idn": ""})
        ... def who(run, inst: kinds.Raw):
        ...     run.emit(idn=inst.query("*IDN?"))
        >>> result = testing.run(who)
        >>> result.points[0]["idn"].split(",")[:2]
        ['NanoApp', 'SimSourceMeter']
        >>> result.log
        ['raw query: *IDN?']
    """

    methods = ("write", "query")
    whole_instrument = True
    by_methods = True

    @classmethod
    def call(cls, link, method, *args):
        link.log(f"raw {method}: {args[0] if args else ''}")
        return link.send(method, *args)


def by_name(name: str) -> type[Kind]:
    """The kind class called ``name``: ``Kind`` itself is not one.

    Raises ``LookupError``, listing the known names, when no kind has that name.

    Example:

        >>> from nanoapp_sdk import kinds
        >>> kinds.by_name("SourceMeter") is kinds.SourceMeter
        True
        >>> try:
        ...     kinds.by_name("Thermostat")
        ... except LookupError as error:
        ...     print("known:", "Raw" in str(error))
        known: True
    """
    found, todo = {}, [Kind]
    while todo:
        for sub in todo.pop(0).__subclasses__():
            found.setdefault(sub.__name__, sub)
            todo.append(sub)
    if name not in found:
        raise LookupError(
            f"no kind named {name!r}; the kinds are: {', '.join(sorted(found))}"
        )
    return found[name]
