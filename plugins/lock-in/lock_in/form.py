"""The lock-in measurement: its roles, their settings, the run's settings (R4, R5).

One experiment for the old app's "Lock-in and DC sources" panel: any mix of sources (SINE OUT, AUX OUT,
the reference frequency, Keithley channels) and readings (lock-in, AUX IN, Keithley, multimeter), in a
single point, a 1D sweep or a serpentine map. ``checks``, ``summary`` and ``layout`` are its hooks; ``measure`` is the run.
"""

from nanoapp_sdk import (
    Experiment,
    Heading,
    Line,
    Param,
    Role,
    Roles,
    Settings,
    experiment,
)

from lock_in import checks, summary
from lock_in.kinds import (
    DCMeter,
    DCSource,
    LockIn,
    Multimeter,
    SineOutput,
    SourceMeter,
    Voltmeter,
)
from lock_in.layout import layout
from lock_in.measure import measure
from lock_in.texts import t

USE = ("fixed", "inner", "outer")
USE_LABELS = {
    "fixed": t("Fixed", "Fisso"),
    "inner": t("Inner axis", "Asse interno"),
    "outer": t("Outer axis", "Asse esterno"),
}
USE_HELP = t(
    "Fixed: set once. Inner axis: swept fastest. Outer axis: one step per row of a map.",
    "Fisso: impostato una volta. Asse interno: il più veloce. Asse esterno: un passo per riga.",
)
SWEPT = ("use", ["inner", "outer"])
TIME_CONSTANTS = tuple(float(f"{m}e{e}") for e in range(-5, 5) for m in (1, 3))
START = t("Start", "Inizio")
STOP = t("Stop", "Fine")
POINTS = t("Points", "Punti")
NAME = t("Column name", "Nome della colonna")
NAME_HELP = t(
    "The column's name; left empty, the channel's own name.",
    "Il nome della colonna; se vuoto, il nome del canale.",
)


# -- what a role carries ------------------------------------------------------------------


class Source(Settings):
    use: str = Param(
        "fixed",
        choices=USE,
        choice_labels=USE_LABELS,
        label=t("Use as", "Usa come"),
        help=USE_HELP,
    )
    value: float = Param(
        0.0, unit="V", label=t("Value", "Valore"), when=("use", "fixed")
    )
    start: float = Param(0.0, unit="V", label=START, when=SWEPT)
    stop: float = Param(1.0, unit="V", label=STOP, when=SWEPT)
    points: int = Param(11, min=2, max=100_000, label=POINTS, when=SWEPT)
    settle: float = Param(
        0.1,
        unit="s",
        min=0.0,
        label=t("Settling time", "Tempo di assestamento"),
        help=t(
            "Wait after the source is set.",
            "Attesa dopo l'impostazione della sorgente.",
        ),
    )
    ratio: float = Param(
        1.0,
        min=1e-15,
        max=1.0,
        label=t("Sample/source ratio", "Rapporto campione/sorgente"),
        help=t(
            "A divider between source and sample: 1 is direct. Each point also records "
            "the sample's estimated voltage.",
            "Un partitore tra sorgente e campione: 1 è diretto. Ogni punto registra anche "
            "la tensione stimata sul campione.",
        ),
    )


class SineSource(Source):
    value: float = Param(
        0.1,
        unit="V",
        min=0.004,
        max=5.0,
        label=t("Value", "Valore"),
        when=("use", "fixed"),
    )
    start: float = Param(0.01, unit="V", min=0.004, max=5.0, label=START, when=SWEPT)
    stop: float = Param(1.0, unit="V", min=0.004, max=5.0, label=STOP, when=SWEPT)


class AuxSource(Source):
    value: float = Param(
        0.0,
        unit="V",
        min=-10.5,
        max=10.5,
        label=t("Value", "Valore"),
        when=("use", "fixed"),
    )
    start: float = Param(0.0, unit="V", min=-10.5, max=10.5, label=START, when=SWEPT)
    stop: float = Param(1.0, unit="V", min=-10.5, max=10.5, label=STOP, when=SWEPT)


class Named(Settings):
    name: str = Param("", label=NAME, help=NAME_HELP)


class Conversion(Settings):
    """A reading's conversion into the physical signal; the raw reading is kept beside it."""

    conversion: str = Param(
        "none",
        choices=("none", "sr570", "voltage"),
        choice_labels={
            "none": t("None", "Nessuna"),
            "sr570": t("SR570 current amplifier", "Amplificatore di corrente SR570"),
            "voltage": t("Voltage divider or gain", "Partitore o guadagno di tensione"),
        },
        label=t("Convert the reading", "Converti la lettura"),
        help=t(
            "The SR570 and the divider are typed here, never controlled.",
            "L'SR570 e il partitore si scrivono qui, non si controllano.",
        ),
    )
    sensitivity: float = Param(
        1e-6,
        unit="A/V",
        min=1e-12,
        max=1e-3,
        label=t("SR570 sensitivity", "Sensibilità SR570"),
        when=("conversion", "sr570"),
    )
    polarity: int = Param(
        1,
        choices=(1, -1),
        label=t("SR570 polarity", "Polarità SR570"),
        when=("conversion", "sr570"),
    )
    multiplier: float = Param(
        1.0,
        min=0.0,
        label=t("Gain multiplier", "Moltiplicatore di guadagno"),
        when=("conversion", "voltage"),
    )
    notes: str = Param(
        "",
        label=t("Conversion notes", "Note sulla conversione"),
        when=("conversion", ["sr570", "voltage"]),
    )


class Offsets(Conversion):
    """What a DC reading adds: not offered on an AC one."""

    voltage_zero: float = Param(
        0.0,
        unit="V",
        label=t("Voltage zero", "Zero di tensione"),
        when=("conversion", ["sr570", "voltage"]),
    )
    current_correction: float = Param(
        0.0,
        unit="A",
        label=t("Current correction", "Correzione di corrente"),
        when=("conversion", "sr570"),
    )


class LockinBase(Named):
    quantities: list[str] = Param(
        ("X", "Y", "R", "phase"),
        choices=("X", "Y", "R", "phase"),
        choice_labels={"phase": "θ"},
        min=1,
        label=t("Read", "Leggi"),
        help=t(
            "X and Y are read at the same instant; the ones not ticked get no column.",
            "X e Y si leggono nello stesso istante; quelle senza spunta non hanno colonna.",
        ),
    )


class LockinReading(Conversion, LockinBase):
    """X and Y are AC: no zero or offset."""


class VoltageReading(Offsets, Named):
    pass


class KeithleyReads(Source):
    read_i: bool = Param(True, label=t("Read the current", "Leggi la corrente"))
    i_name: str = Param(
        "",
        label=t("Current column name", "Nome della colonna della corrente"),
        help=NAME_HELP,
        when=("read_i", True),
    )
    read_v: bool = Param(True, label=t("Read the voltage", "Leggi la tensione"))
    v_name: str = Param(
        "",
        label=t("Voltage column name", "Nome della colonna della tensione"),
        help=NAME_HELP,
        when=("read_v", True),
    )


class KeithleySource(Offsets, KeithleyReads):
    pass


class MeterBase(Settings):
    mode: str = Param(
        "voltmeter",
        choices=("voltmeter", "ammeter", "as_is"),
        choice_labels={
            "voltmeter": t("Voltmeter (sources 0 A)", "Voltmetro (sorgente 0 A)"),
            "ammeter": t("Ammeter (sources 0 V)", "Amperometro (sorgente 0 V)"),
            "as_is": t("Read it as it is", "Leggi com'è"),
        },
        label=t("Meter mode", "Modo del misuratore"),
    )
    limit: float = Param(
        10.0,
        unit="V",
        min=0.0001,
        label=t("Voltage limit", "Limite di tensione"),
        when=("mode", "voltmeter"),
    )
    i_name: str = Param(
        "",
        label=t("Current column name", "Nome della colonna della corrente"),
        help=NAME_HELP,
        when=("mode", ["ammeter", "as_is"]),
    )
    v_name: str = Param(
        "",
        label=t("Voltage column name", "Nome della colonna della tensione"),
        help=NAME_HELP,
        when=("mode", ["voltmeter", "as_is"]),
    )


class MeterReading(Offsets, MeterBase):
    pass


class MultimeterBase(Named):
    mode: str = Param(
        "dc",
        choices=("dc", "ac"),
        choice_labels={
            "dc": t("DC voltage", "Tensione DC"),
            "ac": t("AC voltage (rms)", "Tensione AC (rms)"),
        },
        label=t("Measure", "Misura"),
    )
    nplc: float = Param(
        1.0,
        choices=(0.02, 0.2, 1.0, 10.0, 100.0),
        label="NPLC",
        when=("mode", "dc"),
    )
    bandwidth: float = Param(
        20.0,
        unit="Hz",
        choices=(3.0, 20.0, 200.0),
        label=t("AC bandwidth", "Banda AC"),
        when=("mode", "ac"),
    )


class MultimeterReading(Offsets, MultimeterBase):
    pass


# -- the experiment ------------------------------------------------------------------------


@experiment(name=t("Lock-in measurement", "Misura lock-in"))
class LockinMeasurement(Experiment):
    lockin: LockIn | None = Role(
        each=LockinReading,
        label=t("Lock-in", "Lock-in"),
        help=t(
            "Left empty, the reference is not touched.",
            "Se vuoto, il riferimento non è toccato.",
        ),
    )
    sine: SineOutput | None = Role(each=SineSource, label=t("SINE OUT", "SINE OUT"))
    aux: list[DCSource] = Roles(max=4, each=AuxSource, label=t("AUX OUT", "AUX OUT"))
    keithley_sources: list[SourceMeter] = Roles(
        each=KeithleySource, label=t("Keithley sources", "Sorgenti Keithley")
    )
    keithley_meters: list[DCMeter] = Roles(
        each=MeterReading, label=t("Keithley meters", "Misuratori Keithley")
    )
    aux_in: list[Voltmeter] = Roles(
        max=4, each=VoltageReading, label=t("AUX IN", "AUX IN")
    )
    multimeters: list[Multimeter] = Roles(
        each=MultimeterReading, label=t("Multimeters", "Multimetri")
    )

    sequence: str = Param(
        "single",
        choices=("single", "sweep", "map"),
        choice_labels={
            "single": t("Single point", "Punto singolo"),
            "sweep": t("1D sweep", "Sweep 1D"),
            "map": t("Serpentine map", "Mappa a serpentina"),
        },
        label=t("Sequence", "Sequenza"),
    )
    wait: float = Param(
        1.0,
        unit="s",
        min=0.0,
        step=0.1,
        label=t("Wait before readings", "Attesa prima delle letture"),
        help=t("After the last source is set.", "Dopo l'ultima sorgente impostata."),
    )

    input: str = Param(
        "A-B",
        choices=("A", "A-B", "I 1M", "I 100M"),
        choice_labels={
            "A": t("A", "A"),
            "A-B": t("A − B", "A − B"),
            "I 1M": t("I (1 MΩ)", "I (1 MΩ)"),
            "I 100M": t("I (100 MΩ)", "I (100 MΩ)"),
        },
        label=t("Lock-in input", "Ingresso del lock-in"),
        help=t(
            "A current input reads on connector A, bandwidth about 70 kHz (1 MΩ) or 700 Hz "
            "(100 MΩ); X, Y and R are then in amperes, AUX IN stays in volts.",
            "Un ingresso in corrente legge sul connettore A, banda circa 70 kHz (1 MΩ) o 700 Hz "
            "(100 MΩ); X, Y e R sono allora in ampere, AUX IN resta in volt.",
        ),
    )
    time_constant: float = Param(
        0.1,
        unit="s",
        choices=TIME_CONSTANTS,
        label=t("Time constant", "Costante di tempo"),
    )
    slope: int = Param(
        12,
        unit="dB/oct",
        choices=(6, 12, 18, 24),
        label=t("Filter slope", "Pendenza del filtro"),
    )
    frequency_use: str = Param(
        "fixed",
        choices=USE,
        choice_labels=USE_LABELS,
        label=t("Frequency use", "Uso della frequenza"),
        help=USE_HELP,
    )
    frequency: float = Param(
        137.0, unit="Hz", min=0.001, max=102_000.0, label=t("Frequency", "Frequenza"),
        when=("frequency_use", "fixed"),
    )  # fmt: skip
    freq_start: float = Param(
        10.0, unit="Hz", min=0.001, max=102_000.0, label=START, when=("frequency_use", ["inner", "outer"]),
    )  # fmt: skip
    freq_stop: float = Param(
        1000.0, unit="Hz", min=0.001, max=102_000.0, label=STOP, when=("frequency_use", ["inner", "outer"]),
    )  # fmt: skip
    freq_points: int = Param(
        21, min=2, max=100_000, label=POINTS, when=("frequency_use", ["inner", "outer"])
    )
    freq_settle: float = Param(
        1.0, unit="s", min=0.0, label=t("Settling time", "Tempo di assestamento"),
        when=("frequency_use", ["inner", "outer"]),
    )  # fmt: skip
    harmonic: int = Param(1, min=1, max=19999, label=t("Harmonic", "Armonica"))
    steps = Heading(t("Sequence", "Sequenza"), [sequence, wait])
    detection = Heading(t("Detection", "Rilevazione"), [input, time_constant, slope])
    reference = Heading(
        t("Reference", "Riferimento"),
        [
            frequency_use,
            frequency,
            Line(freq_start, freq_stop, freq_points, freq_settle),
            harmonic,
        ],
    )

    def check(self):
        return checks.problems(self)

    def layout(self):
        return layout(self)

    def plan(self):
        return summary.plan(self)

    def confirm(self):
        return summary.confirm(self)

    def measure(self, run):
        measure(self, run)
