"""What the two Keithley drivers share: the link, the model table, the safety rules.

The rules, from the lab's old app. Nothing here resets the instrument: ``connect`` and
``identify`` only read, and ``disconnect`` only closes the link. An output is switched on by
``set_voltage`` (a level other than 0 V, after the level is set) or by ``start_meter`` as a
voltmeter or an ammeter, and switched off only by ``end_meter``, and only if the run switched
it on. A subclass supplies the command language (its ``_`` methods).
"""

import contextlib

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
        # channel -> the last level asked of a source; 0 once walked back, or read off
        self._level = {}
        # channel -> (mode, whether the run switched the output on, whether putting it back
        # began): what the driver itself did, and all it ever undoes unasked
        self._meter = {}
        self._restored = set()  # channels a meter was put back on: nothing left to undo
        self._volts = set()  # channels seen not sourcing current, since a run's end
        # channel -> current limit still to write: an off current source stays one
        self._pending = {}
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
        """First use of the channel in a run: look, refuse a live current source, configure;
        an off one is configured when a level is asked of it."""
        self._limit.pop(channel, None)  # refused below, an older one no longer counts
        self._pending.pop(channel, None)
        self._model.check_limit(amps)
        self._finish_meter(channel)
        if channel in self._meter:
            raise RuntimeError(
                f"channel {channel} is a meter in this run: a channel is a source or a meter"
            )
        on, sourcing_current = self._see(channel)
        if on and sourcing_current:
            raise _live(channel)
        if sourcing_current and not on:
            self._pending[channel] = amps  # nothing is out: written with a level
        else:
            self._setup(channel, on, amps)
        self._limit[channel] = amps
        self._on[channel] = on

    def _setup(self, channel, on, amps):
        """The channel made a voltage source under its current limit."""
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
        self._pending.pop(channel, None)
        self._volts.add(channel)

    # --8<-- [start:check_level]
    def check_level(self, channel, volts):
        """Refuse a level outside the model's envelope with the channel's current limit.
        With no limit set the instrument judges: a walk to 0 V passes when it was refused."""
        self._model.check_level(volts, self._limit.get(channel, 0.0))

    # --8<-- [end:check_level]

    def set_voltage(self, channel, volts):
        if self._finish_meter(channel, volts == 0.0) and volts != 0.0:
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
        last = self._level.get(channel, 0.0)
        # on the way down an output found off stays off
        down = abs(volts) < abs(last) and volts * last >= 0.0
        # a level means nothing to a current source
        unsure = channel not in self._volts or channel in self._pending
        if unsure or (volts != 0.0 and not self._on.get(channel)):
            try:
                on, sourcing_current = self._see(channel)
            except Exception:
                if volts != 0.0 and not down:  # no answer: still walked down
                    raise
                if volts == 0.0 and channel in self._pending:
                    # sent, but not said at zero: it may have been switched on
                    self._set_level(channel, 0.0)
                    raise
            else:
                if on and sourcing_current:
                    raise _live(channel)
                if sourcing_current and volts == 0.0:  # off: nothing is out
                    self._level[channel] = 0.0
                    return
                # 0 V goes out whatever the setup would say
                if channel in self._pending and volts != 0.0:
                    self._setup(channel, on, self._pending[channel])
                elif sourcing_current:  # else switched on as a current source
                    self._voltage_function(channel)
                    self._volts.add(channel)
        # not known until everything returned: a set that raised leaves it to be asked
        on = self._on.pop(channel, None)
        if volts != 0.0:
            self._level[channel] = volts  # before: a set that raises may have moved it
        self._set_level(channel, volts)
        if volts == 0.0:
            self._level[channel] = 0.0  # walked back: the source's run is over
        if not on and volts != 0.0 and not down:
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
            self._level[channel] = 0.0  # a walk starts from here
            return 0.0  # at the terminals, whatever level is programmed
        volts = self._read(channel)[0]
        # already there: no walk will say so. A shorted device reads 0 V at any level
        if volts == 0.0 and self._level.get(channel):
            with contextlib.suppress(Exception):
                self._level[channel] = self._programmed(channel)
        return volts

    def measure_current(self, channel):
        if not self._is_on(channel):
            return 0.0
        return self._read(channel)[1]

    def start_meter(self, channel, mode, limit):
        """Voltmeter (0 A, ``limit`` volts), ammeter (0 V, ``limit`` amperes) or as it is."""
        if mode not in MODES:
            raise ValueError(f'mode {mode!r} is not "voltmeter", "ammeter" or "as_is"')
        self._finish_meter(channel)
        if self._level.get(channel) or channel in self._meter:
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
                    self._walk_to_zero(
                        channel, self._programmed(channel)
                    )  # the function of a live output stays
                self._configure(channel, limit, switch_function=not on)
                if not on:
                    self._set_level(channel, 0.0)
            problems = self._errors(channel)
            if problems:
                raise InstrumentError(
                    f"the {self._model.name} refused the {mode} setup of channel {channel}: "
                    + "; ".join(problems)
                )
        # before: a raise leaves it to be undone
        self._meter[channel] = (mode, not on, False)
        if mode != "as_is" and not on:
            self._output_on(channel)
            # again: after a start given up that returned late, it is put back once more
            self._meter[channel] = (mode, True, False)

    def meter_voltage(self, channel):
        return self._metered(channel)[0]

    def meter_current(self, channel):
        return self._metered(channel)[1]

    def end_meter(self, channel):
        """Put the channel back as found: switched on by the run, 0 and off; found on, 0 V.
        One no run metered is not touched: what is on there is the user's."""
        if channel in self._meter:
            if self._meter[channel][2]:  # it raised before
                self._finish_meter(channel, True)
            else:
                self._put_back(channel)
            return
        if channel not in self._restored:
            on, sourcing_current = self._see(channel)
            if on and sourcing_current and self._programmed_current(channel) != 0.0:
                raise _live(channel)
        if not self._level.get(channel):  # else it is still walked, answer or no answer
            self._on.pop(channel, None)  # the next run looks again
            self._volts.discard(channel)

    def _put_back(self, channel):
        mode, switched_on, _ = self._meter[channel]
        self._meter[channel] = (mode, switched_on, True)  # until it is undone
        self._on.pop(channel, None)
        self._volts.discard(channel)
        if mode == "ammeter":
            try:
                try:
                    start = self._programmed(channel)
                except Exception:  # one lost reply is no reason for a jump
                    start = self._programmed(channel)
            except Exception:  # it does not answer: it is brought to zero all the same
                self._set_level(channel, 0.0)
                if switched_on:
                    self._output_off(channel)
                raise
            self._walk_to_zero(channel, start)
        if switched_on:
            self._output_off(channel)
            if mode == "voltmeter":
                self._voltage_function(channel)  # its 0 A is off the channel now
        # gone already when a call given up comes back late
        self._meter.pop(channel, None)
        self._restored.add(channel)

    def _finish_meter(self, channel, zero=False):
        """Finish a putting back that raised, before anything else moves the channel. True:
        the channel was moved. It looks first: what the user set up since is the user's.
        ``zero``: towards 0 V, so done also when the instrument does not answer."""
        mode, _, ending = self._meter.get(channel, (None, None, False))
        if not ending:
            return False
        try:
            on, sourcing_current = self._state(channel)
            if mode == "ammeter":
                ours = not sourcing_current
            else:
                ours = sourcing_current and (
                    not on or self._programmed_current(channel) == 0.0
                )
        except Exception:
            if not zero:
                raise
            ours = True
        if ours:
            self._put_back(channel)
            return True
        del self._meter[channel]
        self._restored.add(channel)
        return False

    def _last_level(self, channel):
        """The last level asked of the source; 0 once walked back, or read off. The SDK
        walks down from it when a run that set nothing gets no answer."""
        return self._level.get(channel)

    def _programmed_level(self, channel):
        """A live voltage output's programmed level, remembered; else None. Asked as a
        person's walk or the walk to zero begins: hands may have been on the panel."""
        on, sourcing_current = self._state(channel)
        if on and sourcing_current:
            self._volts.discard(channel)  # so the next set looks, and refuses it
        elif on:
            self._level[channel] = volts = self._programmed(channel)
            return volts

    def _before_walk(self, channel, walk, zero):
        """The app's worker calls it before a person's Zero, Stop or set reads the level, with
        the channel's steps. The channel is looked at anew: hands may have been on the panel.
        A 0 A source (a voltmeter, whoever left it) is switched off by a Zero; a set is refused."""
        self._walkers[channel] = walk
        self._finish_meter(channel, zero)
        try:
            on, sourcing_current = self._see(channel)
        except Exception:  # one lost reply is no reason to give up; no answer is said
            on, sourcing_current = self._see(channel)
        if on and sourcing_current:
            if not zero or self._programmed_current(channel) != 0.0:
                raise _live(channel)
            try:
                self._output_off(channel)
            except Exception:  # arrived or not: off is what counts
                if self._output_is_on(channel):
                    raise
            self._on[channel] = False

    def _see(self, channel):
        """``_state``, and remember it. One that does not answer changes nothing."""
        on, sourcing_current = self._state(channel)
        self._on[channel] = on
        (self._volts.discard if sourcing_current else self._volts.add)(channel)
        return on, sourcing_current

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

    def _walk_to_zero(self, channel, start):
        """A voltage output down to 0 V under the channel's steps, as the kind walks it.

        Called outside a run, with no walk given, it goes in one step.
        """
        walk = self._walkers.get(channel) or (lambda start, target, send: send(target))
        walk(
            start,
            0.0,
            lambda volts: self._set_level(channel, volts),
        )
