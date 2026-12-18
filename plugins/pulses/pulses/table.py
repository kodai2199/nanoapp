"""The pulse file: read once, whatever its format, into a table of number columns.

A CSV needs only the standard library. Feather and Parquet need pyarrow, imported
only when one of them is read. Every guess (header row, delimiter, decimal mark,
column) can be overridden; ``None`` means detect. The reading is strict: a value
that is missing, not a number or not finite refuses the whole file and names its row
(counted from 1 in file order, without the header row).
"""

import csv
import io
import itertools
import math
import re
import tomllib
from functools import cache
from pathlib import Path

from nanoapp_sdk import File, ParameterError

__all__ = ["Table", "TableError", "describe", "number", "read_table", "text"]

MAX_BYTES = 10 * 1024 * 1024
SAMPLE = 1000  # the lines the delimiter is chosen on
_FORMATS = {
    ".csv": "csv", ".txt": "csv", ".tsv": "csv",
    ".feather": "feather", ".arrow": "feather", ".parquet": "parquet",
}  # fmt: skip
_NAMES = {"csv": "CSV", "feather": "Feather", "parquet": "Parquet"}
_DELIMITERS = {",": "csv_comma", ";": "csv_semicolon", "\t": "csv_tab"}
_NUMBER = re.compile(
    r"\s*(?:[+-]?(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:e[+-]?[0-9]+)?|[+-]?(?:inf|infinity|nan))\s*",
    re.I,
)
_COMMA_NUMBER = re.compile(r"\s*[+-]?\d*,\d+(?:e[+-]?\d+)?\s*", re.I)
# a column's name says what it holds: (prefixes, words) per pulsed channel
_SAYS = {"gate": (("vg",), ("gate",)), "drain": (("vds", "vd"), ("drain", "bias"))}


@cache
def _words() -> dict:
    return tomllib.loads((Path(__file__).parent / "words.toml").read_text("utf-8"))


def _say(lang: str, key: str, fields: dict) -> str:
    words = _words()
    return words.get(lang, words["en"])[key].format(**fields)


def text(key: str, **fields) -> dict:
    """The sentence ``key`` in every language. A field may itself be ``{"en": ..., "it": ...}``."""
    return {
        lang: _say(
            lang,
            key,
            {k: v[lang] if isinstance(v, dict) else v for k, v in fields.items()},
        )
        for lang in ("en", "it")
    }


class TableError(ParameterError):
    """The file is refused. ``str()`` is English; ``say("it")`` another language."""

    def __init__(self, key: str, **fields):
        self.key, self.fields = key, fields
        super().__init__(_say("en", key, fields))

    def say(self, lang: str) -> str:
        return _say(lang, self.key, self.fields)


class Table:
    """What a pulse file holds: ``.format``, ``.number_columns``, and for a CSV the
    ``.header``, ``.delimiter`` and ``.decimal`` it was read with (None otherwise)."""

    def __init__(
        self,
        file,
        fmt,
        columns,
        number_columns,
        header=None,
        delimiter=None,
        decimal=None,
    ):
        self.file, self.format = file, fmt
        self._columns = columns  # name -> cells: str, a number, or None when missing
        self.number_columns = number_columns
        self.header, self.delimiter, self.decimal = header, delimiter, decimal
        self._last = (
            None  # (column, values or the TableError): the one column asked for last
        )

    def pick(self, pulsed: str) -> str:
        """The column to pulse ``pulsed`` ("gate" or "drain") with: the only number
        column, else the first whose name says it, else the first number column."""
        prefixes, words = _SAYS.get(pulsed, _SAYS["gate"])
        for name in self.number_columns if len(self.number_columns) > 1 else ():
            plain = re.sub(r"[^a-z0-9]", "", name.lower())
            if plain.startswith(prefixes) or any(word in plain for word in words):
                return name
        return self.number_columns[0]

    def resolve(self, column: str) -> str:
        """``column`` by name, or by its number among the number columns (from 1)
        when no name matches."""
        if column not in self._columns and column.strip().isdigit():
            if 1 <= int(column) <= len(self.number_columns):
                return self.number_columns[int(column) - 1]
        if column not in self._columns:
            raise TableError(
                "unknown_column",
                file=self.file.name,
                column=column,
                columns=", ".join(self.number_columns),
            )
        return column

    def values(self, column: str) -> list[float]:
        """Every row of ``column``, in order, repeats kept (do not change the list).
        ``TableError`` names the row and the value of the first one that is missing,
        not a number or not finite. The last column asked for is kept."""
        name = self.resolve(column)
        if self._last is None or self._last[0] != name:
            try:
                found = self._parse(name)
            except TableError as error:
                found = error
            self._last = (name, found)
        if isinstance(self._last[1], TableError):
            raise self._last[1]
        return self._last[1]

    def _parse(self, name: str) -> list[float]:
        file, cells = self.file.name, self._columns[name]
        if self.format != "csv":
            for row, cell in enumerate(cells, 1):
                if cell is None:
                    raise TableError("missing", file=file, row=row)
            out = [float(cell) for cell in cells]
        else:
            comma, match, out = self.decimal == ",", _NUMBER.fullmatch, []
            for row, cell in enumerate(cells, 1):
                if cell is None:
                    raise TableError("missing", file=file, row=row)
                shown = cell.replace(",", ".") if comma else cell
                if not match(shown):
                    raise TableError(
                        "not_a_number", file=file, row=row, value=cell.strip()
                    )
                out.append(float(shown))
        if not all(map(math.isfinite, out)):
            row = next(i for i, v in enumerate(out) if not math.isfinite(v))
            shown = cells[row].strip() if self.format == "csv" else cells[row]
            raise TableError("not_finite", file=file, row=row + 1, value=shown)
        return out


def read_table(file: File, *, header=None, delimiter=None, decimal=None) -> Table:
    """Read ``file`` (a File: name and bytes). Header, delimiter and decimal apply to a
    CSV only; None detects them."""
    fmt = _FORMATS.get("." + file.name.rpartition(".")[2].lower())
    if fmt is None:
        raise TableError("bad_suffix", file=file.name)
    if file.size > MAX_BYTES:
        raise TableError(
            "too_large",
            file=file.name,
            size=f"{file.size / 2**20:.1f}".removesuffix(".0"),
        )
    if fmt == "csv":
        table = _read_csv(file, header, delimiter, decimal)
    else:
        table = _read_arrow(file, fmt)
    if not table.number_columns:
        raise TableError("no_numbers", file=file.name)
    return table


def _unique(names):
    seen, out = {}, []
    for index, name in enumerate(names, 1):
        name = str(name).strip() or str(index)
        seen[name] = seen.get(name, 0) + 1
        out.append(name if seen[name] == 1 else f"{name} ({seen[name]})")
    return out


def _is_number(cell, mark) -> bool:
    return bool(_NUMBER.fullmatch(cell.replace(",", ".") if mark == "," else cell))


def _split(text, delimiter):
    try:
        rows = list(csv.reader(io.StringIO(text), delimiter=delimiter))
    except csv.Error:
        raise TableError("not_csv") from None
    while rows and not rows[-1]:
        rows.pop()
    return rows


def _lengths(rows) -> set:
    """The numbers of fields the rows have; a blank line is not a row of fields."""
    return set(map(len, rows)) - {0}


def _detect(text):
    """``(delimiter, rows)``: the delimiter that splits every row into the same number of
    fields (one counts), then the one that makes the most cells numbers, then the one giving
    most fields. Chosen on the first rows; the winner's whole file must agree."""
    head = "".join(itertools.islice(io.StringIO(text), SAMPLE))
    ranked = []
    for candidate in _DELIMITERS:
        try:
            rows = [row for row in _split(head, candidate) if row]
        except TableError:
            rows = []
        cells = [cell for row in rows for cell in row]
        mark = "." if candidate == "," else ","
        regular = len(_lengths(rows)) == 1
        fraction = (
            sum(_is_number(c, mark) for c in cells) / len(cells) if cells else 0.0
        )
        ranked.append((regular, fraction, len(rows[0]) if regular else 0, candidate))
    ranked.sort(key=lambda r: r[:3], reverse=True)  # a stable sort: ties keep the order
    for regular, _, _, candidate in ranked:
        if regular:
            rows = _split(text, candidate)
            if len(_lengths(rows)) <= 1:
                return candidate, rows
    return ranked[0][3], _split(text, ranked[0][3])


def _read_csv(file, header, delimiter, decimal) -> Table:
    try:
        text = file.text
    except ParameterError:
        raise TableError("not_text", file=file.name) from None
    if delimiter is not None and delimiter == decimal:
        raise TableError("same_mark")
    delimiter, rows = (
        (delimiter, _split(text, delimiter)) if delimiter else _detect(text)
    )
    if decimal is None:
        holds = delimiter != "," and any(
            _COMMA_NUMBER.fullmatch(c) for row in rows for c in row
        )
        decimal = "," if holds else "."
    top = rows[0] if rows else []
    first = next((row for row in rows if row), [])
    if header is None:  # some cell that is not empty and not a number
        header = any(c.strip() and not _is_number(c, decimal) for c in top)
    if len(_lengths(rows)) > 1:
        bad = next(i for i, row in enumerate(rows) if row and len(row) != len(first))
        raise TableError(
            "ragged",
            file=file.name,
            row=bad + 1 - header,
            found=len(rows[bad]),
            expected=len(first),
        )
    width = len(first)
    names = _unique(top + [""] * (width - len(top)) if header else range(1, width + 1))
    data = rows[1:] if header else rows
    columns = {
        name: [row[i] if i < len(row) and row[i].strip() else None for row in data]
        for i, name in enumerate(names)
    }
    numeric = []
    for name, cells in columns.items():
        seen = [c for c in cells if c is not None]
        if decimal == ",":
            seen = [c.replace(",", ".") for c in seen]
        count = sum(1 for _ in filter(None, map(_NUMBER.fullmatch, seen)))
        if count and 2 * count >= len(seen):
            numeric.append(name)
    return Table(file, "csv", columns, numeric, header, delimiter, decimal)


def _read_arrow(file, fmt) -> Table:
    import pyarrow as pa  # only a Feather or Parquet file needs it

    try:
        if fmt == "feather":
            import pyarrow.feather as feather

            table = feather.read_table(io.BytesIO(file.data))
        else:
            import pyarrow.parquet as parquet

            table = parquet.read_table(io.BytesIO(file.data))
    except (pa.ArrowException, OSError, ValueError):
        raise TableError("unreadable", file=file.name, format=_NAMES[fmt]) from None
    names = _unique(table.schema.names)
    columns, numeric = {}, []
    for name, field, column in zip(names, table.schema, table.columns, strict=True):
        columns[name] = column.to_pylist()
        kind = field.type
        if (
            pa.types.is_integer(kind)
            or pa.types.is_floating(kind)
            or pa.types.is_decimal(kind)
        ):
            numeric.append(name)
    if numeric and table.num_rows == 0:
        raise TableError("no_values", file=file.name, column=numeric[0])
    return Table(file, fmt, columns, numeric)


def number(value: float) -> str:
    """``value`` as shown, in either language: the decimal point, a true minus sign."""
    text = format(value, ".6g")
    return "0" if value == 0 else text.replace("-", "−")


def describe(table: Table, column: str, lang: str = "en") -> str:
    """The preview line: how the file was read, and what ``column`` holds. May raise
    the ``TableError`` of ``table.values(column)``."""
    values = table.values(column)
    name = table.resolve(column)

    def say(key, **fields):
        return _say(lang, key, fields)

    if table.format == "csv":
        head = say(
            "read_csv",
            delimiter=say(_DELIMITERS[table.delimiter]),
            decimal=say("decimal_comma" if table.decimal == "," else "decimal_point"),
            header=say("header" if table.header else "no_header"),
        )
    else:
        head = say("read_other", format=_NAMES[table.format])
    shown = [number(v) for v in values[:6]] + (["…"] if len(values) > 6 else [])
    return head + say(
        "column",
        name=name,
        position=table.number_columns.index(name) + 1
        if name in table.number_columns
        else 0,
        count=len(table.number_columns),
        n=len(values),
        low=number(min(values)),
        high=number(max(values)),
        first=", ".join(shown),
    )
