"""The pulses experiment's form: two roles, the pulse file read as soon as it is chosen, and the
other channel, fixed or swept (R1 to R4). ``checks`` and ``summary`` are its hooks; the run is D2."""

from nanoapp_sdk import (
    Experiment,
    File,
    FromFile,
    Heading,
    Noted,
    Line,
    Param,
    Path,
    Role,
    experiment,
    kinds,
)

from pulses import checks, measure, plots, summary
from pulses.table import TableError, describe

DRAWN = 10_000  # the levels of the file's drawing: longer files are thinned


def t(en, it):
    return {"en": en, "it": it}


# --8<-- [start:from_file]
def file_fields(form, new):
    """The columns and, for a CSV, the reading settings the file shows once it is chosen.
    A new file is read with every guess left to the reader; a change of a field reads it again."""
    pulsed = form.pulsed
    table = checks.table_of(form, guess=new)
    csv = table.format == "csv"
    fields = {
        "column": FromFile(table.number_columns, table.pick(pulsed) if new else None),
        "header": FromFile(value=table.header if new else None, shown=csv),
        "delimiter": FromFile(
            value=next(k for k, v in checks.DELIMITERS.items() if v == table.delimiter)
            if csv and new
            else None,
            shown=csv,
        ),
        "decimal": FromFile(value=table.decimal if new else None, shown=csv),
    }
    return Noted(fields, preview(form, table, new))


def preview(form, table, new):
    """The notes of the file hook: under the file field, how the file was read and what the
    column holds, in both languages; none when the values are refused (the check says why)."""
    try:
        column = (
            table.resolve(form.column)
            if form.column and not new
            else table.pick(form.pulsed)
        )
        return {"file": {lang: describe(table, column, lang) for lang in ("en", "it")}}
    except TableError:
        return {}


# --8<-- [end:from_file]


def levels_drawing(form):
    """The file's levels, thinned to what fits, as one line."""
    try:
        values = checks.reading(form)[2]
    except TableError:
        return []
    if len(values) > DRAWN:
        last = len(values) - 1
        values = [values[n * last // (DRAWN - 1)] for n in range(DRAWN)]
    return [Path(values)]


@experiment(
    name=t("Pulses", "Impulsi"),
)  # fmt: skip
class pulses(Experiment):
    gate: kinds.SourceMeter = Role(label=t("Gate", "Gate"))
    drain: kinds.SourceMeter = Role(label=t("Drain", "Drain"))

    pulsed: str = Param(
        "gate",
        choices=("gate", "drain"),
        choice_labels={"gate": t("Gate", "Gate"), "drain": t("Drain", "Drain")},
        label=t("Pulsed channel", "Canale a impulsi"),
    )
    edges: str = Param(
        "ramped",
        choices=("ramped", "direct"),
        choice_labels={
            "ramped": t("Ramped", "A rampa"),
            "direct": t("Direct", "Diretti"),
        },
        label=t("Edges", "Fronti"),
    )
    wait: float = Param(
        0.4,
        unit="s",
        min=0.0,
        max=86_400.0,
        step=0.1,
        label=t("Wait after each value", "Attesa dopo ogni valore"),
        help=t(
            "Software timing: the wait starts once the level is set. It is not a pulse width: "
            "walks and readings add time, and the real times are saved.",
            "Tempi del software: l'attesa inizia quando il livello è impostato. Non è la larghezza "
            "di un impulso: rampe e letture aggiungono tempo, e i tempi reali sono salvati.",
        ),
    )
    file: File = Param(
        suffixes=(".csv", ".txt", ".tsv", ".feather", ".arrow", ".parquet"),
        max_kb=10_240,
        label=t("Pulse file", "File degli impulsi"),
    )
    column: str = Param("", label=t("Column", "Colonna"))
    header: bool = Param(True, label=t("Header row", "Riga di intestazione"))
    delimiter: str = Param(
        "comma",
        choices=tuple(checks.DELIMITERS),
        choice_labels={
            "comma": t("Comma", "Virgola"),
            "semicolon": t("Semicolon", "Punto e virgola"),
            "tab": t("Tab", "Tabulazione"),
        },
        label=t("Delimiter", "Delimitatore"),
    )
    decimal: str = Param(
        ".",
        choices=(".", ","),
        choice_labels={
            ".": t("Point (.)", "Punto (.)"),
            ",": t("Comma (,)", "Virgola (,)"),
        },
        label=t("Decimal separator", "Separatore decimale"),
    )
    other_use: str = Param(
        "fixed",
        choices=("fixed", "swept"),
        choice_labels={"fixed": t("Fixed", "Fisso"), "swept": t("Swept", "Spazzato")},
        label=t("Use", "Uso"),
        help=t(
            "The drain voltage when the gate is pulsed, the gate voltage when the drain is.",
            "La tensione di drain quando si pulsa il gate, quella di gate quando si pulsa il drain.",
        ),
    )
    other_value: float = Param(
        0.0, unit="V", label=t("Value", "Valore"), when=("other_use", "fixed")
    )
    other_start: float = Param(
        0.0, unit="V", label=t("Start", "Inizio"), when=("other_use", "swept")
    )
    other_stop: float = Param(
        0.01, unit="V", label=t("Stop", "Fine"), when=("other_use", "swept")
    )
    other_points: int = Param(
        3,
        min=2,
        max=100_000,
        label=t("Points", "Punti"),
        when=("other_use", "swept"),
    )
    other_wait: float = Param(
        0.4,
        unit="s",
        min=0.0,
        max=86_400.0,
        step=0.1,
        label=t("Wait after a change", "Attesa dopo una modifica"),
    )

    pulses_heading = Heading(t("Pulses", "Impulsi"), [pulsed, edges, wait])
    # --8<-- [start:from_file_heading]
    file_heading = Heading(
        t("Pulse file", "File degli impulsi"),
        [file, column, header, delimiter, decimal],
        from_file=("file", file_fields),
        drawing=levels_drawing,
    )
    # --8<-- [end:from_file_heading]
    other_heading = Heading(
        t("Other channel", "Altro canale"),
        [
            other_use,
            other_value,
            Line(other_start, other_stop, other_points),
            other_wait,
        ],
    )

    def layout(self):
        return plots.layout(self)

    def check(self):
        return checks.check(self)

    def plan(self):
        return summary.plan(self)

    def confirm(self):
        return summary.confirm(self)

    def measure(self, run):
        measure.measure(self, run)
