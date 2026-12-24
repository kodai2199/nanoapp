"""What the two Keithley drivers share: the link, the model table, the safety rules.

The rules, from the lab's old app. Nothing here resets the instrument: ``connect`` and
``identify`` only read, and ``disconnect`` only closes the link. An output is switched on by
``set_voltage`` (a level other than 0 V, after the level is set) or by ``start_meter`` as a
voltmeter or an ammeter, and switched off only by ``end_meter``, and only if the run switched
it on. A subclass supplies the command language (its ``_`` methods).
"""

from nanoapp_sdk import LimitError, OutputOff, Switch, kinds

from keithley import link
from keithley.kinds import DCMeter
from keithley.models import describe, model_of

MODES = ("voltmeter", "ammeter", "as_is")


# --8<-- [start:switch]
OUTPUT_CHECK = {
    "output_check": Switch(
        {
            "en": "Stop a run if this output switches off",
            "it": "Ferma la misura se questa uscita si spegne",
        },
        help={
            "en": "Asks the instrument on every reading whether the output is still on. "
            "Adds a few milliseconds per reading.",
            "it": "Chiede allo strumento a ogni lettura se l'uscita è ancora accesa. "
            "Aggiunge qualche millisecondo per lettura.",
        },
    )
}
# --8<-- [end:switch]


class LiveOutputError(LimitError):
    """The channel's output is on and sourcing current: nothing was switched."""


def _live(channel):
    return LiveOutputError(
        f"channel {channel}'s output is on and sourcing current: "
        "nothing was changed; switch it off at the instrument or use another channel"
    )


class InstrumentError(RuntimeError):
    """The instrument's error queue held an error after the channel was configured."""


class Keithley(kinds.SourceMeter, DCMeter):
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
        self._on = {}  # channel -> whether the output is on; absent: ask
        self._held = (
            set()
        )  # channels a source holds: set away from 0 V, not yet walked back
        self._meter = {}  # channel -> (mode, whether the run switched the output on)
        self._restored = set()  # channels a meter was put back on: nothing left to undo
        self._volts = set()  # channels seen not sourcing current, since a meter's end
        self._unfinished = set()  # channels whose putting back raised, or was stopped
        self._walkers = {}  # channel -> the walk the DC meter kind gave: the channel's steps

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
        self._limit.pop(channel, None)  # refused below, an older one no longer counts
        self._volts.discard(channel)
        self._model.check_limit(amps)
        self._finish_meter(channel)
        if channel in self._meter:
            raise RuntimeError(
                f"channel {channel} is a meter in this run: a channel is a source or a meter"
            )
        on, sourcing_current = self._state(channel)
        if on and sourcing_current:
            raise _live(channel)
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
        self._volts.add(channel)

    # --8<-- [start:check_level]
    def check_level(self, channel, volts):
        """Refuse a level outside the model's envelope with the channel's current limit.
        With no limit set the instrument judges: a walk to 0 V passes when it was refused."""
        self._model.check_level(volts, self._limit.get(channel, 0.0))

    # --8<-- [end:check_level]

    def set_voltage(self, channel, volts):
        if self._finish_meter(channel) and volts != 0.0:
            # the output has just moved: a level worked out before it could be a jump
            raise RuntimeError(
                f"channel {channel}'s meter has only now been put back: "
                "nothing was set; set it again"
            )
        if channel in self._meter:  # a LimitError: refused with nothing sent
            raise LimitError(
                f"channel {channel} is a meter in this run: a channel is a source or a meter"
            )
        self.check_level(channel, volts)
        # not known until everything returned: a set that raised leaves it to be asked
        on = self._on.pop(channel, None)
        if channel not in self._volts:  # a level means nothing to a current source
            try:
                on, sourcing_current = self._state(channel)
            except Exception:
                if volts != 0.0:  # one that does not answer is still sent its 0 V
                    raise
            else:
                if on and sourcing_current:
                    raise _live(channel)
                # off with a current left in it: switched on, it would source that
                current = sourcing_current and volts != 0.0
                if current and self._programmed_current(channel) != 0.0:
                    self._voltage_function(channel)
                    sourcing_current = False
                if not sourcing_current:
                    self._volts.add(channel)
        if on is None and volts != 0.0:  # 0 V switches nothing on: it needs no answer
            on = self._output_is_on(channel)
        if volts != 0.0:
            self._held.add(channel)  # before: a set that raises may have moved it
        self._set_level(channel, volts)
        if volts == 0.0:
            self._held.discard(channel)  # walked back: the source's run is over
        if not on and volts != 0.0:
            # 0 V on an output that is off is the walk back of a run that only measured
            self._output_on(channel)
            on = True
        if on is not None:
            self._on[channel] = on

    # --8<-- [start:checked]
    def _checked(self, channel):
        """Raise ``OutputOff`` if the user asked for the check and the output is off."""
        on = getattr(self, "switches", {}).get(channel, {}).get("output_check")
        if on and not self._output_is_on(channel):
            raise OutputOff(channel)

    # --8<-- [end:checked]

    def _is_on(self, channel):
        """Whether a reading may be taken: it would switch an output that is off on."""
        if not self._on.get(channel):
            self._on[channel] = self._output_is_on(channel)
            return self._on[channel]
        self._checked(channel)
        return True

    def measure_voltage(self, channel):
        if not self._is_on(channel):
            return 0.0  # at the terminals, whatever level is programmed
        return self._read(channel)[0]

    def measure_current(self, channel):
        if not self._is_on(channel):
            return 0.0
        return self._read(channel)[1]

    def start_meter(self, channel, mode, limit):
        """Voltmeter (0 A, ``limit`` volts), ammeter (0 V, ``limit`` amperes) or as it is."""
        if mode not in MODES:
            raise ValueError(f'mode {mode!r} is not "voltmeter", "ammeter" or "as_is"')
        self._finish_meter(channel)
        if channel in self._held or channel in self._meter:
            raise RuntimeError(
                f"channel {channel} is already a source or a meter in this run: "
                "a channel is one or the other, once"
            )
        if mode == "voltmeter":
            self._model.check_voltage_limit(limit)
        elif mode == "ammeter":
            self._model.check_limit(limit)
        on, sourcing_current = self._state(channel)
        if mode == "voltmeter" and on:
            raise LiveOutputError(
                f"Switch the output off before using it as a voltmeter (channel {channel}'s "
                "output is on): nothing was changed"
            )
        if mode == "ammeter" and on and sourcing_current:
            raise _live(channel)
        if mode == "as_is":
            if not on:
                raise RuntimeError(
                    "The output is off: use it as a voltmeter or an ammeter"
                )
        else:
            self._errors(
                channel
            )  # whatever stood in the queue before is not this setup's
            if mode == "voltmeter":
                self._configure_voltmeter(channel, limit)
            else:
                if on:
                    self._walk_to_zero(channel)  # the function of a live output stays
                self._configure(channel, limit, switch_function=not on)
                if not on:
                    self._set_level(channel, 0.0)
            problems = self._errors(channel)
            if problems:
                raise InstrumentError(
                    f"the {self._model.name} refused the {mode} setup of channel {channel}: "
                    + "; ".join(problems)
                )
        self._meter[channel] = (mode, not on)  # before: a raise leaves it to be undone
        if mode != "as_is" and not on:
            self._output_on(channel)
            # again: after a start given up that returned late, it is put back once more
            self._meter[channel] = (mode, True)

    def meter_voltage(self, channel):
        return self._metered(channel)[0]

    def meter_current(self, channel):
        return self._metered(channel)[1]

    def end_meter(self, channel):
        """Put the channel back as found: switched on by the run, 0 and off; found on, 0 V."""
        self._on.pop(channel, None)  # it may be switched off here
        self._volts.discard(channel)
        self._unfinished.add(channel)  # until it returns: Stop raises mid-walk too
        try:
            self._put_back(channel)
        except LimitError:
            if channel not in self._meter:  # refused, and nothing was ours to undo
                self._unfinished.discard(channel)
            raise
        self._unfinished.discard(channel)

    def _finish_meter(self, channel, walk=None):
        """Finish a putting back that raised, before anything else moves the channel. True:
        it did. The app's worker calls it with ``walk`` before a person's Zero, Stop or set:
        then also the voltmeter of a worker that was lost is undone."""
        if walk is not None:
            self._walkers[channel] = walk
        if channel in self._unfinished:
            self.end_meter(channel)
            return True
        if (
            walk is not None
            and channel not in self._meter
            and channel not in self._volts
        ):
            try:
                self._put_back(channel)
            except LimitError:
                raise
            except Exception:
                pass  # no answer: the reading that follows says so, and 0 V is still sent
        return False

    def _put_back(self, channel):
        if channel not in self._meter:
            if channel in self._restored:
                return  # what the user has there now is theirs
            # a voltmeter's 0 A, left by a worker that was lost: electrically nothing
            on, sourcing_current = self._state(channel)
            if on and sourcing_current:
                if self._programmed_current(channel) != 0.0:
                    raise _live(channel)
                self._output_off(channel)
            return
        mode, switched_on = self._meter[channel]
        if mode != "as_is":  # as it was found: nothing was changed, nothing to put back
            if mode == "ammeter":  # found on: 0 V, and it stays on
                self._walk_to_zero(channel)
            if switched_on:
                self._output_off(channel)
                if mode == "voltmeter":
                    self._voltage_function(channel)  # its 0 A is off the channel now
        del self._meter[channel]  # only once undone: a failure is tried again
        self._restored.add(channel)

    def _metered(self, channel):
        if channel not in self._meter:
            raise RuntimeError(
                f"channel {channel} is not a meter: call start_meter first"
            )
        return self._read(channel)

    def _meter_walker(self, channel, walk):
        """The DC meter kind hands the walk of the channel's steps before ``start_meter``
        and ``end_meter``, which move the output themselves."""
        self._walkers[channel] = walk

    def _walk_to_zero(self, channel):
        """A voltage output down to 0 V under the channel's steps, as the kind walks it.

        Called outside a run, with no walk given, it goes in one step.
        """
        walk = self._walkers.get(channel) or (lambda start, target, send: send(target))
        walk(
            self._programmed(channel),
            0.0,
            lambda volts: self._set_level(channel, volts),
        )
