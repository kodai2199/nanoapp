"""The simulated lock-in driver plugin: an SR830-like fake that defines its own kinds.

The instrument has a lock-in (X, Y, R and phase), a frequency source (its reference
oscillator), four DC outputs (``aux1`` to ``aux4``) and four voltmeter inputs (``in1`` to
``in4``). Each channel plays its own kinds: ``ref`` is a ``LockIn`` and a
``FrequencySource`` at once, ``aux1``..``aux4`` are ``DCSource`` and ``in1``..``in4`` are
``Voltmeter``. The four kinds are declared here, with the methods an experiment calls and
the limits and endings that go with them; an experiment in another plugin declares its own
copy of the ones it uses, by name.

The model is simple and the same for a seed (``SIM830::<n>`` seeds from ``n``), with a
little seeded noise (``noise``, 1e-9 V; ``noise = 0`` switches it off)::

    f      the oscillator frequency, set by set_frequency or set_reference (1000 Hz at start)
    h      the harmonic (1 at start)
    R      = g * (aux1 + 0.5 * aux2 + 0.25 * aux3 + 0.125 * aux4) / sqrt(1 + (f / f0)**2) / h
    phase  = -atan(f / f0), in degrees
    X, Y   = R * cos(phase), R * sin(phase)
    in_k   = 0.98 * aux_k + 1 mV
    g = 1e-3, f0 = 10 kHz; every DC level starts at 0 V; the amplitude starts at 4 mV

R keeps the sign of the drive, so a sweep through zero is smooth. A value the instrument
could not take (a frequency outside 0.001 Hz to 102 kHz, a harmonic outside 1 to 19999, an
output beyond 10.5 V, an amplitude outside 4 mV to 5 V) raises ``ValueError``; the kinds'
limits stop most of them earlier.
"""

import math
import random

from nanoapp_sdk import __version__, driver, kinds

_ANSWERING = {f"SIM830::{n}" for n in range(1, 5)}
_GAIN = 1e-3
_F0 = 10_000.0
_AUX_WEIGHTS = (1.0, 0.5, 0.25, 0.125)
_MAX_FREQUENCY = 102_000.0


# --8<-- [start:kind-lockin]
class LockIn(kinds.Kind):
    """Reads X, Y, R and phase of a signal against a reference."""

    label = {"en": "Lock-in", "it": "Lock-in"}
    field_labels = {
        "x": {"en": "X (in phase)", "it": "X (in fase)"},
        "y": {"en": "Y (quadrature)", "it": "Y (in quadratura)"},
        "r": {"en": "R (magnitude)", "it": "R (modulo)"},
        "phase": {"en": "Phase", "it": "Fase"},
        "max_frequency": {"en": "Largest frequency", "it": "Frequenza massima"},
    }
    methods = (
        "read_x",
        "read_y",
        "read_r",
        "read_phase",
        "set_reference",
        "set_time_constant",
    )
    limits = ("max_frequency",)
    limit_units = {"max_frequency": "Hz"}
    readings = (
        ("x", "V", "read_x"),
        ("y", "V", "read_y"),
        ("r", "V", "read_r"),
        ("phase", "deg", "read_phase"),
    )
    at_end = ("keep",)


# --8<-- [end:kind-lockin]


class FrequencySource(kinds.Kind):
    """An oscillator: a frequency and an amplitude."""

    label = {"en": "Frequency source", "it": "Sorgente di frequenza"}
    field_labels = {
        "frequency": {"en": "Frequency", "it": "Frequenza"},
        "amplitude": {"en": "Amplitude", "it": "Ampiezza"},
        "max_frequency": {"en": "Largest frequency", "it": "Frequenza massima"},
    }
    methods = ("set_frequency", "frequency", "set_amplitude", "amplitude")
    limits = ("max_frequency",)
    limit_units = {"max_frequency": "Hz"}
    readings = (("frequency", "Hz", "frequency"), ("amplitude", "V", "amplitude"))
    setting = ("frequency", "Hz", "set_frequency")
    level = "frequency"
    bound = "max_frequency"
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


# --8<-- [start:driver]
@driver(
    name={"en": "SR830 lock-in (simulated)", "it": "Lock-in SR830 (simulato)"},
    channels={
        "ref": (LockIn, FrequencySource),
        **{f"aux{n}": (DCSource,) for n in range(1, 5)},
        **{f"in{n}": (Voltmeter,) for n in range(1, 5)},
    },
    simulated=True,
)
class SimLockIn(LockIn, FrequencySource, DCSource, Voltmeter):
    """The simulated lock-in, seeded by its address ``SIM830::<n>`` (``n`` from 1 to 4)."""

    # --8<-- [end:driver]

    def __init__(self, seed=0, noise=1e-9):
        self.noise = noise
        self._rng = random.Random(seed)
        self._frequency = 1000.0
        self._harmonic = 1
        self._amplitude = 0.004
        self._time_constant = 0.1
        self._aux = [0.0] * 4

    def discover(self):
        return [
            ("SIM830::1", "Simulated SR830 lock-in 1"),
            ("SIM830::2", "Simulated SR830 lock-in 2"),
        ]

    def connect(self, address=None):
        if address not in _ANSWERING:
            raise ConnectionError(f"nothing answers at {address}")
        # The worker builds the class with no arguments and then connects: the
        # seed comes from the address, and the same address gives the same numbers.
        self.__init__(seed=int(address.rpartition("::")[2]), noise=self.noise)

    def identify(self):
        return f"NanoApp,SimSR830,0,{__version__}"

    # -- the model ----------------------------------------------------------

    def _noisy(self, value):
        return value + (self._rng.gauss(0.0, self.noise) if self.noise else 0.0)

    def _signal(self):
        drive = sum(w * v for w, v in zip(_AUX_WEIGHTS, self._aux))
        roll_off = 1.0 / math.sqrt(1.0 + (self._frequency / _F0) ** 2)
        return _GAIN * drive * roll_off / self._harmonic

    def _phase(self):
        return -math.degrees(math.atan(self._frequency / _F0))

    # -- LockIn -------------------------------------------------------------

    def read_r(self, channel):
        return self._noisy(self._signal())

    def read_phase(self, channel):
        return self._noisy(self._phase())

    def read_x(self, channel):
        return self._noisy(self._signal() * math.cos(math.radians(self._phase())))

    def read_y(self, channel):
        return self._noisy(self._signal() * math.sin(math.radians(self._phase())))

    def set_reference(self, channel, frequency_hz, harmonic):
        self._check_frequency(frequency_hz)
        if (
            isinstance(harmonic, bool)
            or not isinstance(harmonic, int)
            or not 1 <= harmonic <= 19999
        ):
            raise ValueError(
                f"harmonic must be a whole number from 1 to 19999; got {harmonic!r}"
            )
        self._frequency = float(frequency_hz)
        self._harmonic = harmonic

    def set_time_constant(self, channel, seconds):
        if not seconds >= 0:
            raise ValueError(f"time constant must be 0 s or more; got {seconds!r}")
        self._time_constant = float(seconds)

    # -- FrequencySource ----------------------------------------------------

    @staticmethod
    def _check_frequency(hertz):
        if isinstance(hertz, bool) or not 0.001 <= hertz <= _MAX_FREQUENCY:
            raise ValueError(f"frequency must be 0.001 to 102000 Hz; got {hertz!r}")

    def set_frequency(self, channel, hertz):
        self._check_frequency(hertz)
        self._frequency = float(hertz)

    def frequency(self, channel):
        return self._frequency

    def set_amplitude(self, channel, volts):
        if not 0.004 <= volts <= 5.0:
            raise ValueError(f"amplitude must be 0.004 to 5 V; got {volts!r}")
        self._amplitude = float(volts)

    def amplitude(self, channel):
        return self._amplitude

    # -- DCSource and Voltmeter ---------------------------------------------

    @staticmethod
    def _index(channel):
        return int(channel[-1]) - 1

    def set_level(self, channel, volts):
        if isinstance(volts, bool) or not -10.5 <= volts <= 10.5:
            raise ValueError(f"an output takes -10.5 to 10.5 V; got {volts!r}")
        self._aux[self._index(channel)] = float(volts)

    def level(self, channel):
        return self._aux[self._index(channel)]

    def read_voltage(self, channel):
        return self._noisy(0.98 * self._aux[self._index(channel)] + 1e-3)
