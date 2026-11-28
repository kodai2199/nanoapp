"""Helpers for tests: read and steer the folder of the file source meter."""

import json
from pathlib import Path


def _lines(path):
    try:
        text = Path(path).read_text(encoding="utf-8")
    except FileNotFoundError:
        return []
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def voltages(directory) -> list[tuple[str, float]]:
    """Every ``(channel, volts)`` sent to the meter, in order."""
    return [
        (r["channel"], r["volts"]) for r in _lines(Path(directory) / "voltages.jsonl")
    ]


def last(directory) -> dict[str, float]:
    """The last voltage per channel; 0.0 for a channel never set."""
    result = {"a": 0.0, "b": 0.0}
    result.update(voltages(directory))
    return result


def set_flags(directory, **flags) -> None:
    """Write ``flags.json``: ``hang``, ``fail`` (lists of method names), ``fail_connect_from``, ``only_on_connect``."""
    (Path(directory) / "flags.json").write_text(json.dumps(flags), encoding="utf-8")


def connects(directory) -> int:
    """How many connects succeeded."""
    return len(_lines(Path(directory) / "connects.jsonl"))
