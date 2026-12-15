"""What the two Keithley drivers share: the link, the model table, the safety rules.

The rules, from the lab's old app. Nothing here resets the instrument, switches an output off
or switches one on by itself: ``connect`` and ``identify`` only read, ``set_voltage`` alone
switches the output on (a level other than 0 V), after the level is set, and ``disconnect``
only closes the link. A subclass supplies the command language (its ``_`` methods).
"""

from nanoapp_sdk import kinds

from keithley import link
from keithley.models import describe, model_of


class LiveOutputError(RuntimeError):
    """The channel's output is on and sourcing current: nothing was switched."""


class InstrumentError(RuntimeError):
    """The instrument's error queue held an error after the channel was configured."""


class Keithley(kinds.SourceMeter):
    MODELS = {}  # the models this driver speaks, by name, from keithley.models

    def connect(self, address):
        try:
            self._link = link.open_link(address)
        except Exception as error:
            raise ConnectionError(f"nothing answers at {address}: {error}") from error
        try:
            idn = self._link.query("*IDN?")
        except Exception as error:
            self._link.close()
            raise ConnectionError(f"nothing answers at {address}: {error}") from error
        self._model = model_of(idn, self.MODELS)
        if self._model is None:
            self._link.close()
            raise ConnectionError(
                f"{address} is not a model this driver speaks: it answers {idn!r}"
            )
        self._limit = {}  # channel -> the current limit in force
        self._on = {}  # channel -> whether the output is on

    def identify(self):
        return self._link.query("*IDN?")

    def disconnect(self):
        self._link.close()

    def discover(self):
        found = []
        for address in link.list_resources():
            try:
                found.extend(self._probe(address))
            except Exception:
                continue  # whatever answers there, it is not usable
        return found

    def _probe(self, address):
        probe = link.open_link(address)
        try:
            idn = probe.query("*IDN?")
            if model_of(idn, self.MODELS) is None:
                return []
            return [(address, describe(idn) + self._probe_note(probe, idn))]
        finally:
            probe.close()

    def set_current_limit(self, channel, amps):
        """First use of the channel in a run: look, refuse a live current source, configure."""
        self._model.check_limit(amps)
        on, sourcing_current = self._state(channel)
        if on and sourcing_current:
            raise LiveOutputError(
                f"channel {channel}'s output is on and sourcing current: "
                "nothing was changed; switch it off at the instrument or use another channel"
            )
        if on:
            self._model.check_level(self._programmed(channel), amps)
        self._errors(channel)  # whatever stood in the queue before is not this setup's
        self._configure(channel, amps)
        problems = self._errors(channel)
        if problems:
            raise InstrumentError(
                f"the {self._model.name} refused the setup of channel {channel}: "
                + "; ".join(problems)
            )
        self._limit[channel] = amps
        self._on[channel] = on

    def set_voltage(self, channel, volts):
        self._model.check_level(
            volts, self._limit.get(channel, self._model.limit_range[1])
        )
        self._set_level(channel, volts)
        if not self._on.get(channel) and volts != 0.0:
            # 0 V on an output that is off is the walk back of a run that only measured
            self._output_on(channel)
            self._on[channel] = True

    def measure_voltage(self, channel):
        if not self._on.get(channel):
            return self._programmed(channel)  # a reading would switch the output on
        return self._read(channel)[0]

    def measure_current(self, channel):
        if not self._on.get(channel):
            return 0.0
        return self._read(channel)[1]
