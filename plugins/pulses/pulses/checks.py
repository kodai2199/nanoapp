"""The form's own problems (R4), and what the checks, the plan and the summary read from the file.

The file is read once per change of its fields: ``reading`` is cached on the file's bytes and
the reading settings, since every hook of one form change asks for it again.
"""

from functools import lru_cache

from nanoapp_sdk import File

from pulses.table import TableError, number, read_table, text

MAX_VOLTS = 200.0  # V: the bound of every channel, whatever its own limit
DELIMITERS = {"comma": ",", "semicolon": ";", "tab": "\t"}
OTHER = {"gate": "drain", "drain": "gate"}


def both(value: float) -> dict:
    return {lang: number(value, lang) for lang in ("en", "it")}


def words(key: str, role: str, **fields) -> dict:
    """``key`` with the nouns of ``role`` ("gate" or "drain") filled in."""
    nouns = {n: text(f"{n}_{role}") for n in ("the", "The", "of", "name")}
    return text(key, **nouns, **fields)


@lru_cache(maxsize=4)
def _table(name, data, header, delimiter, decimal):
    try:
        file = File(name, data)
        return read_table(file, header=header, delimiter=delimiter, decimal=decimal)
    except TableError as error:
        return error


@lru_cache(maxsize=4)
def _values(table, column):
    try:
        return table.values(column)
    except TableError as error:
        return error


def table_of(form):
    """The file read with the form's settings; none yet (no column) means detect them all.
    Raises the ``TableError`` that refuses it."""
    given = (form.header, DELIMITERS[form.delimiter], form.decimal)
    guess = (None, None, None) if not form.column else given
    found = _table(form.file.name, form.file.data, *guess)
    if isinstance(found, TableError):
        raise found
    return found


def reading(form):
    """``(table, column, values)`` of the pulse file, or the ``TableError`` that refuses it."""
    table = table_of(form)
    column = table.resolve(form.column) if form.column else table.pick(form.pulsed)
    found = _values(table, column)
    if isinstance(found, TableError):
        raise found
    return table, column, found


def largest(pick) -> float:
    return min(pick.limits.get("max_voltage", MAX_VOLTS), MAX_VOLTS)


def other_levels(form) -> list:
    """The other channel's values, in order: one when fixed, else ``other_points`` of them."""
    if form.other_use == "fixed":
        return [form.other_value]
    last = form.other_points - 1
    return [
        form.other_start + (form.other_stop - form.other_start) * i / last
        for i in range(last)
    ] + [form.other_stop]


def check(form):
    problems = {}
    pulsed, other = form.pulsed, OTHER[form.pulsed]
    picks = {"gate": form.gate, "drain": form.drain}
    if form.gate.channel == form.drain.channel:
        problems["drain"] = text(
            "same_channel", channel=form.drain.channel, other=text("the_gate")
        )
    values = []
    try:
        values = reading(form)[2]
    except TableError as error:
        problems["file"] = {lang: error.say(lang) for lang in ("en", "it")}
    limit = largest(picks[pulsed])
    for row, volts in enumerate(values, 1):
        if abs(volts) > limit:
            problems["file"] = words(
                "beyond_row", pulsed, row=row, volts=both(volts), limit=both(limit)
            )
            break
    if form.edges == "direct":
        edge = picks[pulsed].limits.get("max_edge")
        if edge is None:
            problems["edges"] = words("no_edges", pulsed)
        elif values:
            steps = [
                (k, abs(b - a)) for k, (a, b) in enumerate(zip(values, values[1:]), 1)
            ]
            found = next((s for s in steps if s[1] > edge + 1e-9), None)
            if found:
                text_ = words(
                    "edge_jump",
                    pulsed,
                    a=found[0],
                    b=found[0] + 1,
                    jump=both(found[1]),
                    limit=both(edge),
                )
            elif abs(values[-1]) > edge + 1e-9:
                text_ = words(
                    "edge_back",
                    pulsed,
                    a=len(values),
                    jump=both(abs(values[-1])),
                    limit=both(edge),
                )
            else:
                text_ = None
            if text_:
                problems["edges"] = text_
    others = (
        {"other_value": form.other_value}
        if form.other_use == "fixed"
        else {
            "other_start": form.other_start,
            "other_stop": form.other_stop,
        }
    )
    for field, volts in others.items():
        if abs(volts) > largest(picks[other]):
            problems[field] = words(
                "beyond_level",
                other,
                volts=both(volts),
                limit=both(largest(picks[other])),
            )
    if form.other_use == "swept" and form.other_start == form.other_stop:
        problems["other_stop"] = text("two_ends")
    return problems
