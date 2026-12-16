"""The run (R7, R8): what a lock-in measurement does, in order."""

from lock_in import conversions
from lock_in.axes import QUANTITIES, ROLES, SOURCES, picks, sequence, source_name
from lock_in.layout import lockin_columns, scalars

SETTING = {  # a source's setter and the method that reads it back
    "sine": ("set_amplitude", "amplitude"),
    "aux": ("set_level", "level"),
    "keithley_sources": ("set_voltage", "measure_voltage"),
}
INPUTS = {"A": "A", "A-B": "A−B", "I 1M": "I (1 MΩ)", "I 100M": "I (100 MΩ)"}


class InputError(Exception):
    """The SR830 is not on the input the run asked for; ``it`` is the Italian message."""

    def __init__(self, en, it):
        super().__init__(en)
        self.it = it


class _Pick:
    """A live port, shaped like the form's ``Pick``: ``axes.py`` reads the form and the run alike."""

    def __init__(self, role, index, port):
        self.role, self.index, self.port = role, index, port
        self.channel, self.settings, self.at_end = (
            port.channel,
            port.settings,
            port.at_end,
        )

    def field(self, setting=None):
        base = self.role if self.index is None else f"{self.role}[{self.index}]"
        return base if setting is None else f"{base}.{setting}"


class _Live:
    """The experiment as ``self`` holds it in ``measure``, shaped like the form."""

    def __init__(self, experiment):
        self._experiment = experiment
        for role in ROLES:
            one = getattr(experiment, role)
            if isinstance(one, list):
                one = [_Pick(role, i, port) for i, port in enumerate(one)]
            elif one is not None:
                one = _Pick(role, None, one)
            setattr(self, role, one)

    def __getattr__(self, name):
        return getattr(self._experiment, name)

    def field(self, name):
        return name


def measure(experiment, run):
    """Called by ``LockinMeasurement.measure``; ``experiment`` is its ``self``."""
    form = _Live(experiment)
    lock = form.lockin.port if form.lockin is not None else None
    every, inner, outer = sequence(form)
    steady = [
        a
        for a in every
        if a is not inner and a is not outer and (lock or a.key != "frequency")
    ]  # set once, before the points: fixed ones (a swept one the sequence ignores stays at its start)
    by_key = {pick.field(): pick for pick in picks(form, SOURCES)}
    levels = {}

    def set_level(axis, level):
        if axis.key == "frequency":
            lock.set_frequency(level)
        else:
            pick = by_key[axis.key]
            getattr(pick.port, SETTING[pick.role][0])(level)
        levels[axis.key] = level
        if axis.settle:
            run.sleep(axis.settle)

    _log_state(run, form, "Start")
    try:
        _configure(run, form)
        for axis in steady:
            set_level(axis, axis.levels[0])
        rows = outer.levels if outer else [None]
        total = len(rows) * (len(inner.levels) if inner else 1)
        done = 0
        for r, row in enumerate(rows):
            if outer:
                set_level(outer, row)
            for level in inner.levels[:: 1 if r % 2 == 0 else -1] if inner else [None]:
                if inner:
                    set_level(inner, level)
                run.sleep(form.wait)
                done += 1
                run.emit(**_point(run, form, lock, by_key, levels, done))
                run.progress(done, total)
    except Exception:
        try:
            _log_state(run, form, "End")
        except Exception:
            pass  # the run failed first: that is the error that matters
        raise
    _log_state(run, form, "End")


def _configure(run, form):
    """Multimeters, the reference (SINE OUT's amplitude is kept), then the Keithley meters."""
    for pick in picks(form, ("multimeters",)):
        s = pick.settings
        pick.port.configure_voltage(
            s.mode, getattr(s, "nplc", None), getattr(s, "bandwidth", None)
        )  # the one the mode hides is not looked at
    if form.lockin is not None:
        lock, ref = form.lockin.port, form.reference
        lock.set_reference(ref.harmonic)
        chose = lock.set_input(ref.input)
        if chose is not None and chose != ref.input:
            raise InputError(
                f"The SR830 chose {INPUTS.get(chose, chose)} instead of "
                f"{INPUTS[ref.input]}: check the input and the current sensitivity "
                "on the instrument",
                f"L'SR830 ha scelto {INPUTS.get(chose, chose)} invece di "
                f"{INPUTS[ref.input]}: controlla l'ingresso e la sensibilità di "
                "corrente sullo strumento",
            )
        lock.set_filter(ref.time_constant, ref.slope)
    for pick in picks(form, ("keithley_meters",)):
        s = pick.settings
        pick.port.start_meter(s.mode, s.limit if s.mode == "voltmeter" else None)
    if form.lockin is not None:
        run.log("Reference set: " + _show(form.lockin.port.state()))


def _show(state):
    return ", ".join(
        f"{key} = {value:g}" if isinstance(value, (int, float)) else f"{key} = {value}"
        for key, value in state.items()
    )


def _log_state(run, form, when):
    """One line: the SR830's state (its SINE OUT and four AUX OUTs, picked or not), the sources'."""
    state = dict(form.lockin.port.state()) if form.lockin is not None else {}
    if form.lockin is None:
        for pick in picks(form, ("sine", "aux")):
            read = SETTING[pick.role][1]
            state[source_name(form, pick)] = getattr(pick.port, read)()
    for pick in picks(form, ("keithley_sources",)):
        state[source_name(form, pick)] = pick.port.measure_voltage()
    run.log(f"{when}: " + _show(state))


def _point(run, form, lock, by_key, levels, number):
    """Every column of one point: the levels asked and read back, then the readings."""
    point = {}
    if lock is not None:
        point["frequency"] = levels["frequency"]
        point["detection_frequency"] = form.reference.harmonic * levels["frequency"]
    memo = {}  # a reading taken once a point, whoever asks (a Keithley's voltage)

    def read(pick, method):
        if (pick.channel, method) not in memo:
            memo[pick.channel, method] = getattr(pick.port, method)()
        return memo[pick.channel, method]

    for key, pick in by_key.items():
        name = source_name(form, pick)
        back = read(pick, SETTING[pick.role][1])
        point[name], point[name + "_read"] = levels[key], back
        if pick.settings.ratio != 1.0:
            point[name + "_sample"] = back * pick.settings.ratio
    if lock is not None:
        point.update(_lockin(run, form, lock, number))
    for one in scalars(form):
        raw = read(one.pick, one.method)
        if one.converted:
            point[one.name] = conversions.convert(one.pick.settings, raw, one.ac)
            point[one.name + "_raw"] = raw
        else:
            point[one.name] = raw
    return point


def _lockin(run, form, lock, number):
    """X, Y, R and phase from one reading, converted; an overload is logged, a changed input stops."""
    s = form.lockin.settings
    x, y = lock.read_xy()
    over = lock.overloads()
    if over:
        run.log(f"Overload at point {number}: {', '.join(over)}")
    found = lock.input()
    if found != form.reference.input:
        raise InputError(
            f"The SR830's input changed during the run: expected "
            f"{INPUTS[form.reference.input]}, found {INPUTS.get(found, found)}",
            f"L'ingresso dell'SR830 è cambiato durante la misura: atteso "
            f"{INPUTS[form.reference.input]}, trovato {INPUTS.get(found, found)}",
        )
    raw = conversions.convert_phasor(None, x, y)
    values = {}
    for q, column in lockin_columns(form).items():
        values[column] = conversions.convert_phasor(s, x, y)[QUANTITIES.index(q)]
        if s.conversion != "none":
            values[column + "_raw"] = raw[QUANTITIES.index(q)]
    return values
