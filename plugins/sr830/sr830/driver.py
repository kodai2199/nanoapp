"""The Stanford Research SR830 lock-in amplifier over GPIB, as one driver.

Channels: ``ref`` (the lock-in and its frequency), ``sine`` (SINE OUT), ``aux1`` to ``aux4``
(AUX OUT) and ``in1`` to ``in4`` (AUX IN). Nothing here resets the instrument or switches
an output by itself: ``connect`` writes ``OUTX 1`` (answers over GPIB, changes no output) and
reads, every value is checked against the instrument's range before it is sent, and what the
instrument reports after a setting is raised as text. Sensitivity, reserve, coupling, ground,
line filters, offsets and phase stay as set on the front panel.
"""

import math

from nanoapp_sdk import LimitError, driver

from sr830 import link
from sr830.kinds import DCSource, FrequencySource, LockIn, SineOutput, Voltmeter

INPUTS = ("A", "A-B", "I 1M", "I 100M")  # ISRC 0 to 3
SLOPES = (6, 12, 18, 24)  # dB/oct, OFSL 0 to 3
TIME_CONSTANTS = tuple(
    float(f"{m}e{e}") for e in range(-5, 5) for m in (1, 3)
)  # 10 us to 30 ks: OFLT 0 to 19
MAX_DETECTION = 102_000.0  # harmonic * frequency, Hz
OVERLOADS = ((0, "input"), (1, "filter"), (2, "output"))  # LIAS? bits
ESR_BITS = (
    (0, "input queue overflow"),
    (2, "query error"),
    (4, "execution error (a value out of range)"),
    (5, "illegal command"),
)
ERRS_BITS = (
    (1, "backup error"),
    (2, "RAM error"),
    (4, "ROM error"),
    (5, "GPIB error"),
    (6, "DSP error"),
    (7, "math error"),
)


class InstrumentError(RuntimeError):
    """The SR830 reported an error, chose another input, or had its input changed."""


def _number(value, what):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise LimitError(f"{what} must be a number; got {value!r}")
    if not math.isfinite(value):
        raise LimitError(f"{what} must be a finite number; got {value!r}")
    return float(value)


def _in_range(value, low, high, what, unit):
    value = _number(value, what)
    if not low <= value <= high:
        raise LimitError(
            f"{what} {value:g} {unit} is outside {low:g} to {high:g} {unit}"
        )
    return value


def _bits(text, table):
    found = int(float(text))
    return [name for bit, name in table if found >> bit & 1]


def _signed(value):
    return value + 0.0  # no "-0.000"


@driver(
    name="SR830 lock-in",
    channels={
        "ref": (LockIn, FrequencySource),
        "sine": (SineOutput,),
        **{f"aux{n}": (DCSource,) for n in range(1, 5)},
        **{f"in{n}": (Voltmeter,) for n in range(1, 5)},
    },
)
class SR830(LockIn, FrequencySource, SineOutput, DCSource, Voltmeter):
    def connect(self, address):
        try:
            self._link = link.open_link(address)
        except Exception as error:
            raise ConnectionError(f"nothing answers at {address}: {error}") from error
        try:
            self._link.write("OUTX 1")
            idn = self._link.query("*IDN?")
        except Exception as error:
            self._link.close()
            raise ConnectionError(f"nothing answers at {address}: {error}") from error
        if not self._is_sr830(idn):
            self._link.close()
            raise ConnectionError(f"{address} is not an SR830: it answers {idn!r}")
        self._input = None  # what set_input chose, to notice a front-panel change
        self._internal = False  # FMOD 1 sent in this session
        self._errors()  # what stood in the status bytes is not this session's

    @staticmethod
    def _is_sr830(idn):
        parts = [part.strip().upper() for part in idn.split(",")]
        return len(parts) >= 2 and parts[1] == "SR830" and "STANFORD" in parts[0]

    def identify(self):
        return self._link.query("*IDN?")

    def disconnect(self):
        self._link.close()

    def discover(self):
        found = []
        for address in link.list_resources():
            try:
                probe = link.open_link(address)
            except Exception:
                continue  # nothing usable answers there
            try:
                idn = probe.query("*IDN?")
                if self._is_sr830(idn):
                    serial = idn.split(",")[2].strip().removeprefix("s/n")
                    found.append((address, f"Stanford SR830, serial {serial}"))
            except Exception:
                pass
            finally:
                probe.close()
        return found

    # -- what the instrument reports ---------------------------------------------

    def _errors(self):
        esr = _bits(self._link.query("*ESR?"), ESR_BITS)
        return esr + _bits(self._link.query("ERRS?"), ERRS_BITS)

    def _check(self, what):
        problems = self._errors()
        if problems:
            raise InstrumentError(
                f"the SR830 reported an error {what}: " + "; ".join(problems)
            )

    def _send(self, what, *commands):
        for command in commands:
            self._link.write(command)
        self._check(what)

    def _use_internal_reference(self):
        if not self._internal:
            self._link.write("FMOD 1")
            self._internal = True

    # -- LockIn ------------------------------------------------------------------

    def set_reference(self, channel, harmonic):
        if isinstance(harmonic, bool) or not isinstance(harmonic, int):
            raise LimitError(f"the harmonic must be a whole number; got {harmonic!r}")
        if not 1 <= harmonic <= 19999:
            raise LimitError(f"the harmonic must be 1 to 19999; got {harmonic}")
        hertz = self.frequency(channel)
        if harmonic * hertz > MAX_DETECTION:
            raise LimitError(
                f"harmonic {harmonic} at {hertz:g} Hz detects above "
                f"{MAX_DETECTION:g} Hz: lower the harmonic or the frequency"
            )
        self._use_internal_reference()
        self._send("setting the reference", f"HARM {harmonic}")

    def set_input(self, channel, name):
        if name not in INPUTS:
            raise LimitError(
                f"the input must be {', '.join(INPUTS[:-1])} or {INPUTS[-1]}; got {name!r}"
            )
        self._send("setting the input", f"ISRC {INPUTS.index(name)}")
        chosen = self.input(channel)
        if chosen != name:
            raise InstrumentError(
                f"The SR830 chose {chosen} instead of {name}: check the input and "
                "the current sensitivity on the instrument"
            )
        self._input = name
        return name

    def input(self, channel):
        return INPUTS[int(self._link.query("ISRC?"))]

    def set_filter(self, channel, time_constant, slope):
        seconds = _number(time_constant, "the time constant")
        index = next(
            (
                i
                for i, t in enumerate(TIME_CONSTANTS)
                if math.isclose(t, seconds, rel_tol=1e-6)
            ),
            None,
        )
        if index is None:
            raise LimitError(
                f"the time constant {seconds:g} s is not one of the SR830's: "
                + ", ".join(f"{t:g}" for t in TIME_CONSTANTS)
            )
        if isinstance(slope, bool) or slope not in SLOPES:
            raise LimitError(f"the slope must be 6, 12, 18 or 24 dB/oct; got {slope!r}")
        self._send("setting the filter", f"OFLT {index}", f"OFSL {SLOPES.index(slope)}")

    def read_xy(self, channel):
        if self._input is not None:
            found = self.input(channel)
            if found != self._input:
                raise InstrumentError(
                    "The SR830's input changed during the run: "
                    f"expected {self._input}, found {found}"
                )
        x, y = self._link.query("SNAP? 1,2").split(",")
        return [float(x), float(y)]

    def overloads(self, channel):
        return _bits(self._link.query("LIAS?"), OVERLOADS)

    def state(self, channel):
        query = self._link.query
        state = {
            "frequency": self.frequency(channel),
            "harmonic": int(query("HARM?")),
            "input": self.input(channel),
            "time_constant": TIME_CONSTANTS[int(query("OFLT?"))],
            "slope": SLOPES[int(query("OFSL?"))],
            "sine": self.amplitude(channel),
        }
        for n in range(1, 5):
            state[f"aux{n}"] = self.level(f"aux{n}")
        return state

    # -- FrequencySource ---------------------------------------------------------

    def set_frequency(self, channel, hz):
        hertz = _in_range(hz, 0.001, MAX_DETECTION, "the frequency", "Hz")
        harmonic = int(self._link.query("HARM?"))
        if harmonic * hertz > MAX_DETECTION:
            raise LimitError(
                f"harmonic {harmonic} at {hertz:g} Hz detects above "
                f"{MAX_DETECTION:g} Hz: lower the harmonic or the frequency"
            )
        self._use_internal_reference()
        # harmonic 1 first, so the previous harmonic never limits the new frequency
        commands = [f"FREQ {hertz:.9g}"]
        if harmonic != 1:
            commands = ["HARM 1", *commands, f"HARM {harmonic}"]
        self._send("setting the frequency", *commands)

    def frequency(self, channel):
        return float(self._link.query("FREQ?"))

    # -- SineOutput --------------------------------------------------------------

    def set_amplitude(self, channel, v):
        volts = _in_range(v, 0.004, 5.0, "the SINE OUT amplitude", "V")
        self._send("setting SINE OUT", f"SLVL {volts:.3f}")

    def amplitude(self, channel):
        return float(self._link.query("SLVL?"))

    # -- DCSource and Voltmeter --------------------------------------------------

    @staticmethod
    def _index(channel):
        return int(channel[-1])

    def set_level(self, channel, v):
        volts = _in_range(v, -10.5, 10.5, "the AUX OUT level", "V")
        self._send(
            "setting AUX OUT", f"AUXV {self._index(channel)},{_signed(volts):.3f}"
        )

    def level(self, channel):
        return float(self._link.query(f"AUXV? {self._index(channel)}"))

    def read_voltage(self, channel):
        return float(self._link.query(f"OAUX? {self._index(channel)}"))
