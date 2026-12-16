"""The simulated SR830 and 34401A: one driver plugin, no instrument needed.

It plays the kinds of the real drivers (``sr830`` and ``hp34401a``) on their channels, with
the same methods, limits and ``at_end``: ``ref`` is the lock-in and its reference
frequency, ``sine`` is SINE OUT, ``aux1``..``aux4`` are AUX OUT, ``in1``..``in4`` are
AUX IN, and ``in`` is a 34401A beside it. An experiment that uses a kind declares its own
copy by name; ``test_kind_copies_agree`` in the core and ``test_kinds_match_the_sr830``
here keep the copies the same.

The model is simple and the same every time (``SIM830::<n>`` seeds from ``n``), with a
little seeded noise (``noise``, 1e-9 V; ``noise = 0`` switches it off)::

    f       the reference frequency (1000 Hz at the start), h the harmonic (1)
    drive   aux1 + 0.5 aux2 + 0.25 aux3 + 0.125 aux4 + (sine - 4 mV)
    R       g * drive / sqrt(1 + (f / f0)**2) / h
    phase   -atan(f / f0), in degrees
    X, Y    R cos(phase), R sin(phase)    # volts, or amperes in a current input
    in_k    0.98 * aux_k + 1 mV
    in      the 34401A: DC reads like in1, AC reads SINE OUT's amplitude (rms)
    g = 1e-3, f0 = 10 kHz; AUX OUT starts at 0 V, SINE OUT at its 4 mV floor

``read_xy`` gives volts in the voltage inputs ``A`` and ``A-B``, and amperes in ``I 1M``
and ``I 100M`` (the volts divided by 1e6 or 1e8). R keeps the sign of the drive, so a
sweep through zero is smooth. Like the SR830, the driver refuses with ``LimitError`` what
the instrument could not take (a frequency outside 0.001 Hz to 102 kHz, a harmonic
outside 1 to 19999 or with harmonic times frequency over 102 kHz, an output beyond
10.5 V, a SINE OUT outside 4 mV to 5 V, a time constant or slope the SR830 lacks); the
kinds' limits stop most of it earlier. Overloads are reported from ``overloaded``, a
tuple of ``"input"``, ``"filter"`` and ``"output"`` that a test sets.
"""

import math
import random

from nanoapp_sdk import LimitError, __version__, driver, kinds

_ANSWERING = {f"SIM830::{n}" for n in range(1, 5)}
_GAIN = 1e-3
_F0 = 10_000.0
_AUX_WEIGHTS = (1.0, 0.5, 0.25, 0.125)
_MAX_DETECTION = 102_000.0  # harmonic * frequency, Hz
_INPUTS = ("A", "A-B", "I 1M", "I 100M")
_AMPERE_DIVISOR = {"I 1M": 1e6, "I 100M": 1e8}
_SLOPES = (6, 12, 18, 24)
_TIME_CONSTANTS = tuple(float(f"{m}e{e}") for e in range(-5, 5) for m in (1, 3))
_NPLC = (0.02, 0.2, 1, 10, 100)
_BANDWIDTH = (3, 20, 200)
_FLOOR = 0.004  # SINE OUT's smallest amplitude


def _number(value, what):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise LimitError(f"{what} must be a number; got {value!r}")
    if not math.isfinite(value):
        raise LimitError(f"{what} must be a finite number; got {value!r}")
    return float(value)


def _in_range(value, low, high, unit, what):
    value = _number(value, what)
    if not low <= value <= high:
        raise LimitError(
            f"{what} {value:g} {unit} is outside {low:g} to {high:g} {unit}"
        )
    return value


def _one_of(table, value, what):
    if value not in table:
        allowed = ", ".join(f"{number:g}" for number in table)
        raise ValueError(f"{what} {value!r} is not one the 34401A has: {allowed}")


# --8<-- [start:kind-lockin]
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


# --8<-- [end:kind-lockin]


class FrequencySource(kinds.Kind):
    """The reference oscillator's frequency."""

    label = {"en": "Frequency source", "it": "Sorgente di frequenza"}
    field_labels = {
        "frequency": {"en": "Frequency", "it": "Frequenza"},
        "max_frequency": {"en": "Largest frequency", "it": "Frequenza massima"},
    }
    methods = ("set_frequency", "frequency")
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


# --8<-- [start:kind-dc]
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


# --8<-- [end:kind-dc]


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


# --8<-- [start:driver]
@driver(
    name="SR830 lock-in (simulated)",
    channels={
        "ref": (LockIn, FrequencySource),
        "sine": (SineOutput,),
        **{f"aux{n}": (DCSource,) for n in range(1, 5)},
        **{f"in{n}": (Voltmeter,) for n in range(1, 5)},
        "in": (Multimeter,),
    },
    simulated=True,
)
class SimLockIn(LockIn, FrequencySource, SineOutput, DCSource, Voltmeter, Multimeter):
    """The simulated lock-in, seeded by its address ``SIM830::<n>`` (``n`` 1 to 4)."""

    # --8<-- [end:driver]

    def __init__(self, seed=0, noise=1e-9):
        self.noise = noise
        self.overloaded = ()
        self._rng = random.Random(seed)
        self._frequency = 1000.0
        self._harmonic = 1
        self._input = "A"
        self._time_constant = 0.1
        self._slope = 12
        self._sine = _FLOOR
        self._aux = [0.0] * 4
        self._mode = "dc"

    def discover(self):
        return [
            ("SIM830::1", "Simulated SR830 lock-in 1"),
            ("SIM830::2", "Simulated SR830 lock-in 2"),
        ]

    def connect(self, address=None):
        if address not in _ANSWERING:
            raise ConnectionError(f"nothing answers at {address}")
        # The worker builds the driver with no arguments and then connects: seed from
        # the address, so the same address gives the same numbers.
        self.__init__(seed=int(address.rpartition("::")[2]), noise=self.noise)

    def identify(self):
        return f"NanoApp,SimSR830,0,{__version__}"

    # -- model ----------------------------------------------------------------------

    def _noisy(self, value):
        return value + (self._rng.gauss(0.0, self.noise) if self.noise else 0.0)

    def _signal(self):
        drive = sum(w * v for w, v in zip(_AUX_WEIGHTS, self._aux))
        drive += self._sine - _FLOOR
        roll_off = 1.0 / math.sqrt(1.0 + (self._frequency / _F0) ** 2)
        return _GAIN * drive * roll_off / self._harmonic

    def _phase(self):
        return -math.atan(self._frequency / _F0)

    # -- LockIn ---------------------------------------------------------------------

    def read_xy(self, channel):
        r, phase = self._signal(), self._phase()
        divisor = _AMPERE_DIVISOR.get(self._input, 1.0)
        return [
            self._noisy(r * math.cos(phase)) / divisor,
            self._noisy(r * math.sin(phase)) / divisor,
        ]

    def set_reference(self, channel, harmonic):
        if isinstance(harmonic, bool) or not isinstance(harmonic, int):
            raise LimitError(f"the harmonic must be a number; got {harmonic!r}")
        if not 1 <= harmonic <= 19999:
            raise LimitError(f"the harmonic must be 1 to 19999; got {harmonic}")
        self._check_detection(harmonic, self._frequency)
        self._harmonic = harmonic

    def set_input(self, channel, name):
        if name not in _INPUTS:
            raise LimitError(
                f"the input must be {', '.join(_INPUTS[:-1])} or {_INPUTS[-1]}; got {name!r}"
            )
        self._input = name
        return name

    def input(self, channel):
        return self._input

    def set_filter(self, channel, time_constant, slope):
        seconds = _number(time_constant, "the time constant")
        if not any(math.isclose(seconds, t, rel_tol=1e-6) for t in _TIME_CONSTANTS):
            raise LimitError(
                f"the time constant {seconds:g} s is not one of the SR830's: "
                + ", ".join(f"{t:g}" for t in _TIME_CONSTANTS)
            )
        if isinstance(slope, bool) or slope not in _SLOPES:
            raise LimitError(f"the slope must be 6, 12, 18 or 24 dB/oct; got {slope!r}")
        self._time_constant = seconds
        self._slope = slope

    def overloads(self, channel):
        return list(self.overloaded)

    def state(self, channel):
        state = {
            "frequency": self._frequency,
            "harmonic": self._harmonic,
            "input": self._input,
            "time_constant": self._time_constant,
            "slope": self._slope,
            "sine": self._sine,
        }
        for n, volts in enumerate(self._aux, 1):
            state[f"aux{n}"] = volts
        return state

    # -- FrequencySource ------------------------------------------------------------

    @staticmethod
    def _check_detection(harmonic, hertz):
        if harmonic * hertz > _MAX_DETECTION:
            raise LimitError(
                f"harmonic {harmonic} at {hertz:g} Hz detects above "
                f"{_MAX_DETECTION:g} Hz: lower the harmonic or the frequency"
            )

    def set_frequency(self, channel, hz):
        hertz = _in_range(hz, 0.001, _MAX_DETECTION, "Hz", "the frequency")
        self._check_detection(self._harmonic, hertz)
        self._frequency = hertz

    def frequency(self, channel):
        return self._frequency

    # -- SineOutput -----------------------------------------------------------------

    def set_amplitude(self, channel, v):
        self._sine = _in_range(v, _FLOOR, 5.0, "V", "the SINE OUT amplitude")

    def amplitude(self, channel):
        return self._sine

    # -- DCSource, Voltmeter and Multimeter -----------------------------------------

    @staticmethod
    def _index(channel):
        return int(channel[-1]) - 1

    def set_level(self, channel, v):
        self._aux[self._index(channel)] = _in_range(
            v, -10.5, 10.5, "V", "the AUX OUT level"
        )

    def level(self, channel):
        return self._aux[self._index(channel)]

    def read_voltage(self, channel):
        if channel == "in":
            if self._mode == "ac":
                return self._noisy(self._sine)
            return self._noisy(0.98 * self._aux[0] + 1e-3)
        return self._noisy(0.98 * self._aux[self._index(channel)] + 1e-3)

    def configure_voltage(self, channel, mode, nplc, bandwidth):
        if mode == "dc":
            _one_of(_NPLC, nplc, "NPLC")
        elif mode == "ac":
            _one_of(_BANDWIDTH, bandwidth, "bandwidth")
        else:
            raise ValueError(f'mode {mode!r} is not "dc" or "ac"')
        self._mode = mode
