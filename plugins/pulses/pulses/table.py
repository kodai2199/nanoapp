"""The pulse file: read once, whatever its format, into a table of number columns.

A CSV needs only the standard library. Feather and Parquet need pyarrow, imported
only when one of them is read. Every guess (header row, delimiter, decimal mark,
column) can be overridden; ``None`` means detect. The reading is strict: a value
that is missing, not a number or not finite refuses the whole file and names its row
(counted from 1 in file order, without the header row).
"""

import csv
import io
import math
import re
import tomllib
from functools import cache
from pathlib import Path

from nanoapp_sdk import File, ParameterError

__all__ = ["Table", "TableError", "describe", "number", "read_table", "text"]

MAX_BYTES = 10 * 1024 * 1024
_FORMATS = {
    ".csv": "csv", ".txt": "csv", ".tsv": "csv",
    ".feather": "feather", ".arrow": "feather", ".parquet": "parquet",
}  # fmt: skip
_NAMES = {"csv": "CSV", "feather": "Feather", "parquet": "Parquet"}
_DELIMITERS = {",": "csv_comma", ";": "csv_semicolon", "\t": "csv_tab"}
_NUMBER = re.compile(
    r"[+-]?(?:\d+\.?\d*|\.\d+)(?:e[+-]?\d+)?|[+-]?(?:inf|infinity|nan)", re.I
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
        """``column`` by name, or by its number (from 1) when no name matches."""
        if column not in self._columns and column.strip().isdigit():
            names = list(self._columns)
            if 1 <= int(column) <= len(names):
                return names[int(column) - 1]
        if column not in self._columns:
            raise TableError(
                "unknown_column",
                file=self.file.name,
                column=column,
                columns=", ".join(self.number_columns),
            )
        return column

    def values(self, column: str) -> list[float]:
        """Every row of ``column``, in order, repeats kept. ``TableError`` names the
        row and the value of the first one that is missing, not a number or not finite."""
        name, out = self.file.name, []
        for row, cell in enumerate(self._columns[self.resolve(column)], 1):
            shown = cell.strip() if isinstance(cell, str) else cell
            if cell is None or shown == "":
                raise TableError("missing", file=name, row=row)
            if isinstance(cell, str):
                text = shown.replace(",", ".") if self.decimal == "," else shown
                if not _NUMBER.fullmatch(text):
                    raise TableError("not_a_number", file=name, row=row, value=shown)
                number = float(text)
            else:
                number = float(cell)
            if not math.isfinite(number):
                raise TableError("not_finite", file=name, row=row, value=shown)
            out.append(number)
        return out


def read_table(file: File, *, header=None, delimiter=None, decimal=None) -> Table:
    """Read ``file`` (a File: name and bytes). Header, delimiter and decimal apply to a
    CSV only; None detects them."""
    fmt = _FORMATS.get("." + file.name.rpartition(".")[2].lower())
    if fmt is None:
        raise TableError("bad_suffix", file=file.name)
    if file.size > MAX_BYTES:
        raise TableError("too_large", file=file.name, size=round(file.size / 2**20))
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
    return bool(
        _NUMBER.fullmatch(
            cell.strip().replace(",", ".") if mark == "," else cell.strip()
        )
    )


def _split(text, delimiter):
    try:
        rows = list(csv.reader(io.StringIO(text), delimiter=delimiter))
    except csv.Error:
        return []
    while rows and not rows[-1]:
        rows.pop()
    return rows


def _detect_delimiter(text) -> str:
    """The one that splits every row into the same number of fields (two or more),
    then the one that makes the most cells numbers."""
    best, best_score = ",", None
    for candidate in _DELIMITERS:
        rows = [row for row in _split(text, candidate) if row]
        cells = [cell for row in rows for cell in row]
        mark = "." if candidate == "," else ","
        regular = (
            len({len(row) for row in rows}) == 1 and len(rows[0]) > 1 if rows else False
        )
        score = (
            regular,
            sum(_is_number(c, mark) for c in cells) / len(cells) if cells else 0.0,
        )
        if best_score is None or score > best_score:
            best, best_score = candidate, score
    return best


def _read_csv(file, header, delimiter, decimal) -> Table:
    try:
        text = file.text
    except ParameterError:
        raise TableError("not_text", file=file.name) from None
    if delimiter is not None and delimiter == decimal:
        raise TableError("same_mark")
    delimiter = delimiter or _detect_delimiter(text)
    rows = _split(text, delimiter)
    if decimal is None:
        holds = delimiter != "," and any(
            _COMMA_NUMBER.fullmatch(c) for row in rows for c in row
        )
        decimal = "," if holds else "."
    if header is None:
        header = bool(rows) and not all(_is_number(c, decimal) for c in rows[0])
    width = max((len(row) for row in rows), default=0)
    names = _unique(
        rows[0] + [""] * (width - len(rows[0]))
        if header and rows
        else range(1, width + 1)
    )
    data = rows[1:] if header else rows
    columns = {
        name: [row[i] if i < len(row) and row[i].strip() else None for row in data]
        for i, name in enumerate(names)
    }
    numeric = []
    for name, cells in columns.items():
        seen = [c for c in cells if c is not None]
        count = sum(_is_number(c, decimal) for c in seen)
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
    return Table(file, fmt, columns, numeric)


def number(value: float, lang: str = "en") -> str:
    text = (
        format(value, ".6g").replace("-0", "0") if value == 0 else format(value, ".6g")
    )
    text = text.replace("-", "−")
    return text.replace(".", ",") if lang == "it" else text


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
    sep = say("separator")
    shown = [number(v, lang) for v in values[:6]] + (["…"] if len(values) > 6 else [])
    return head + say(
        "column",
        name=name,
        position=table.number_columns.index(name) + 1
        if name in table.number_columns
        else 0,
        count=len(table.number_columns),
        n=len(values),
        low=number(min(values), lang),
        high=number(max(values), lang),
        first=sep.join(shown),
    )
