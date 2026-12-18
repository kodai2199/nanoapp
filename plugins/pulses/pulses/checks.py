"""The form's own problems (R4), and what the checks, the plan and the summary read from the file.

The file is read once per change of its fields: ``reading`` is cached on the file's bytes and
the reading settings, since every hook of one form change asks for it again.
"""

import hashlib
from collections import OrderedDict

from pulses.table import Table, TableError, number, read_table, text

MAX_VOLTS = 200.0  # V: the bound of every channel, whatever its own limit
DELIMITERS = {"comma": ",", "semicolon": ";", "tab": "\t"}
OTHER = {"gate": "drain", "drain": "gate"}


def both(value: float) -> dict:
    return dict.fromkeys(("en", "it"), number(value))


def words(key: str, role: str, **fields) -> dict:
    """``key`` with the nouns of ``role`` ("gate" or "drain") filled in."""
    nouns = {n: text(f"{n}_{role}") for n in ("the", "The", "of", "name")}
    return text(key, **nouns, **fields)


_TABLES = (
    OrderedDict()
)  # (name, content, header, delimiter, decimal) -> Table or TableError
KEPT = 2  # the tables kept: a 10 MB file read is 100 MB or more of cells


def _table(file, header, delimiter, decimal):
    """``file`` read once per content and settings. A table is also kept under the settings it
    was read with, so the form's own values find it; at most ``KEPT`` tables stay."""
    digest = hashlib.blake2b(file.data, digest_size=16).digest()
    key = (file.name, digest, header, delimiter, decimal)
    if key not in _TABLES:
        try:
            found = read_table(
                file, header=header, delimiter=delimiter, decimal=decimal
            )
            _TABLES[
                (file.name, digest, found.header, found.delimiter, found.decimal)
            ] = found
        except TableError as error:
            found = error
        _TABLES[key] = found
        while (
            len({id(t) for t in _TABLES.values() if isinstance(t, Table)}) > KEPT
            or len(_TABLES) > 4 * KEPT
        ):
            _TABLES.popitem(last=False)
    _TABLES.move_to_end(key)
    return _TABLES[key]


def table_of(form, guess=False):
    """The file read with the form's settings, or with all of them detected when ``guess`` or
    when no column is set yet. Raises the ``TableError`` that refuses it."""
    given = (form.header, DELIMITERS[form.delimiter], form.decimal)
    found = _table(form.file, *((None,) * 3 if guess or not form.column else given))
    if isinstance(found, TableError):
        raise found
    return found


def reading(form):
    """``(table, column, values)`` of the pulse file, or the ``TableError`` that refuses it."""
    table = table_of(form)
    column = table.resolve(form.column) if form.column else table.pick(form.pulsed)
    return table, column, table.values(column)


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
