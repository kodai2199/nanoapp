"""The form's own problems (R6): each puts its reason on the field that is wrong."""

from lock_in.axes import (
    MAX_DETECTION,
    axes,
    instrument,
    picks,
    reading_columns,
    source_columns,
)
from lock_in.texts import t


def problems(form):
    """``{field: message}``; the first problem a field has stays."""
    found = {}

    def add(field, en, it):
        found.setdefault(field, t(en, it))

    if not picks(form):
        add(
            form.field("lockin"),
            "Pick at least one source or one reading",
            "Scegli almeno una sorgente o una lettura",
        )
        return found
    _sequence(form, add)
    _frequency(form, add)
    _channels(form, add)
    _conversions(form, add)
    _names(form, add, found)
    return found


def _sequence(form, add):
    every = axes(form)
    inner = [a for a in every if a.use == "inner"]
    outer = [a for a in every if a.use == "outer"]
    sequence = form.sequence
    if sequence == "single":
        for axis in inner + outer:
            add(
                axis.field,
                "A single point has no axis: set it Fixed, or choose a 1D sweep",
                "Un punto singolo non ha assi: imposta Fisso, o scegli uno sweep 1D",
            )
    else:
        if not inner and (sequence == "sweep" or not outer):
            sweep = sequence == "sweep"
            add(
                form.field("sequence"),
                "A 1D sweep needs one source on Inner axis: set one, or choose Single point."
                if sweep
                else "A map needs one source on Inner axis and one on Outer axis: set them, "
                "or choose another sequence.",
                "Uno sweep 1D richiede una sorgente su Asse interno: impostala, o scegli "
                "Punto singolo."
                if sweep
                else "Una mappa richiede una sorgente su Asse interno e una su Asse esterno: "
                "impostale, o scegli un'altra sequenza.",
            )
        for axis in inner[1:]:
            add(
                axis.field,
                "Only one source can be on Inner axis",
                "Solo una sorgente può stare sull'asse interno",
            )
        if sequence == "sweep":
            for axis in outer:
                add(
                    axis.field,
                    "A 1D sweep has no Outer axis: set it Inner or Fixed",
                    "Uno sweep 1D non ha asse esterno: imposta Interno o Fisso",
                )
        elif not outer and inner:
            add(
                form.field("sequence"),
                "A map needs one source on Outer axis: set one, or choose a 1D sweep.",
                "Una mappa richiede una sorgente su Asse esterno: impostala, o scegli "
                "uno sweep 1D.",
            )
        for axis in outer[1:]:
            add(
                axis.field,
                "Only one source can be on Outer axis",
                "Solo una sorgente può stare sull'asse esterno",
            )
    for axis in every:
        if axis.use != "fixed" and axis.levels[0] == axis.levels[-1]:
            add(
                axis.stop_field,
                "Start and stop are the same: the sweep has one value, not several points",
                "Inizio e fine coincidono: lo sweep ha un solo valore, non più punti",
            )


def _frequency(form, add):
    ref = form.reference
    if form.lockin is None:
        if ref.frequency_use != "fixed":
            add(
                form.field("frequency_use"),
                "Sweeping the frequency needs the lock-in: pick one",
                "Per variare la frequenza serve il lock-in: sceglilo",
            )
        return
    top = ref.harmonic * max(abs(v) for v in axes(form)[0].levels)  # the frequency axis
    if top > MAX_DETECTION:
        add(
            form.field("harmonic"),
            f"Harmonic × frequency is {top:g} Hz; the lock-in follows up to {MAX_DETECTION:g} Hz",
            f"Armonica × frequenza fa {top:g} Hz; il lock-in arriva a {MAX_DETECTION:g} Hz",
        )


def _channels(form, add):
    sr830 = picks(form, ("lockin", "sine", "aux"))
    for pick in sr830[1:]:
        if instrument(pick) != instrument(sr830[0]):
            add(
                pick.field(),
                "The lock-in, SINE OUT and AUX OUT must be on the same SR830",
                "Il lock-in, SINE OUT e AUX OUT devono essere sullo stesso SR830",
            )
    seen = set()
    for pick in picks(form):
        if pick.channel in seen:
            add(
                pick.field(),
                f"{pick.channel} is already used by another pick: one channel, one role",
                f"{pick.channel} è già usato da un'altra scelta: un canale, un ruolo",
            )
        seen.add(pick.channel)


def _conversions(form, add):
    current_input = form.reference.input.startswith("I")
    for pick in picks(
        form, ("lockin", "keithley_sources", "keithley_meters", "aux_in", "multimeters")
    ):
        s = pick.settings
        conversion = getattr(s, "conversion", "none")
        if conversion == "none":
            continue
        if (pick.role == "keithley_meters" and s.mode == "ammeter") or (
            pick.role == "lockin" and current_input
        ):
            add(
                pick.field("conversion"),
                "A current reading is not converted: a conversion works on voltages",
                "Una lettura di corrente non si converte: la conversione vale per le tensioni",
            )
        if conversion == "voltage" and s.multiplier <= 0:
            add(
                pick.field("multiplier"),
                "The multiplier must be above 0",
                "Il moltiplicatore deve essere maggiore di 0",
            )
        if pick.role == "multimeters" and s.mode == "ac":
            for field in ("voltage_zero", "current_correction"):
                if getattr(s, field, 0):
                    add(
                        pick.field(field),
                        "An AC reading has no zero or offset: leave it at 0",
                        "Una lettura AC non ha zero né offset: lascialo a 0",
                    )


def _names(form, add, found):
    taken = set(source_columns(form))
    for field, columns in reading_columns(form):
        if field.partition(".")[0] in found:  # the pick is refused already
            continue
        clash = next((c for c in columns if c in taken), None)
        if clash is not None:
            add(
                field,
                f"The column '{clash}' is already used: give this reading another name",
                f"La colonna '{clash}' è già usata: dai a questa lettura un altro nome",
            )
        taken.update(columns)
