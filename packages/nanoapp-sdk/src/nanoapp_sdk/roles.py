"""Roles: what an instrument can do, whatever its model."""

from __future__ import annotations


class Role:
    """The base of every role. A new role is a class on ``Role``.

    ``methods``
        The calls an experiment may make, by name. Positional arguments only.
    ``limits``
        The names of the safety limits this role understands.
    ``whole_instrument``
        False: an experiment gets one channel, and the driver's methods take the
        channel as their first argument. True: the experiment gets the whole
        instrument and the driver's methods take no channel.
    ``by_methods``
        False: a driver plays this role by building on its class. True: any driver
        that has the methods can be bound to it.

    ``call`` and ``make_safe`` receive a *link*, the SDK's line to one bound channel:

    ``link.send(method, *args)``  one call of the driver's own method
    ``link.limits``               the limits of this run, as a dict; a missing key is no limit
    ``link.name``                 the experiment's argument name, for messages
    ``link.state``                a dict the role may use; empty at the start of each run
    ``link.sleep(seconds)``       a wait between two instructions
    ``link.checkpoint()``         lets Stop and Pause act in the middle of a long call
    ``link.log(message)``         a line in the run log
    """

    methods: tuple = ()
    limits: tuple = ()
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


class SourceMeter(Role):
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
    """

    methods = ("set_voltage", "measure_voltage", "measure_current")
    limits = ("max_voltage", "max_step", "step_delay")

    @classmethod
    def call(cls, link, method, *args):
        raise NotImplementedError

    @classmethod
    def make_safe(cls, link):
        raise NotImplementedError


class Raw(Role):
    """A whole instrument spoken to in its own command language.

    The experiment calls ``write(command)`` and ``query(command)``. Any driver that has
    these two methods can be bound. Nothing is checked: raw commands go around the
    limits. Each one is written to the run log as ``raw write: <command>`` or
    ``raw query: <command>``. There is no safe state.
    """

    methods = ("write", "query")
    whole_instrument = True
    by_methods = True

    @classmethod
    def call(cls, link, method, *args):
        raise NotImplementedError
