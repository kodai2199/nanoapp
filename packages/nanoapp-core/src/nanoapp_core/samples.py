"""What a user's analyses remember: fields per sample, columns per experiment (M8).

One file, ``samples.json``, beside the user's projects (in the user's folder)::

    {"format": 1,
     "samples": {"<sample>": {"<field>": value, ...}, ...},
     "mappings": {"<experiment>": {"<analysis>": {"<input column>": "<run column>"}}}}

``samples`` holds what a ``Param(remember="sample")`` field was last given for that sample
(its name is its identity across analyses). ``mappings`` holds, per experiment, the run
column each analysis input was last read from, and keeps the analyses in order of use
(newest last). The file is written whole or not at all; one that cannot be read is kept
aside as ``samples.json.damaged`` before a new one is written, so nothing is lost silently.
Standard library and ``record`` only.
"""

from __future__ import annotations

import json
import logging
import os
import threading
from collections.abc import Mapping
from pathlib import Path

from nanoapp_core.record import write_json

__all__ = [
    "SAMPLES_FILE",
    "last_mapping",
    "last_used",
    "mappings",
    "remember",
    "remember_mapping",
    "remembered",
]

SAMPLES_FILE = "samples.json"
_FORMAT = 1
log = logging.getLogger("nanoapp.core.samples")
_lock = threading.Lock()


def _empty() -> dict:
    return {"format": _FORMAT, "samples": {}, "mappings": {}}


def _load(path: Path) -> tuple[dict, bool]:
    """`(data, damaged)`: the file's content, or an empty one when it is missing or unusable."""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        return _empty(), False
    except (OSError, ValueError) as error:
        log.warning("%s unusable, nothing remembered from it: %s", path, error)
        return _empty(), True
    if not isinstance(data, dict):
        log.warning("%s unusable, nothing remembered from it: not a JSON object", path)
        return _empty(), True
    for key in ("samples", "mappings"):
        if not isinstance(data.get(key), dict):
            data[key] = {}
    return data, False


def _save(path: Path, data: dict, damaged: bool) -> None:
    if damaged:  # an earlier damaged copy stays: the next gets the next free number
        aside = path.with_name(path.name + ".damaged")
        number = 0
        while aside.exists():
            number += 1
            aside = path.with_name(f"{path.name}.damaged.{number}")
        os.replace(path, aside)
    write_json(path, data)


def _file(user_folder: Path | str) -> Path:
    return Path(user_folder) / SAMPLES_FILE


def remembered(user_folder: Path | str, sample: str) -> dict[str, object]:
    """The fields remembered for `sample` ({} for none, or for an empty sample name)."""
    if not sample:
        return {}
    found = _load(_file(user_folder))[0]["samples"].get(sample)
    return dict(found) if isinstance(found, dict) else {}


def remember(
    user_folder: Path | str, sample: str, values: Mapping[str, object]
) -> None:
    """Keep `values` for `sample`, over what was kept; a value of None forgets its field.

    Nothing is written for an empty sample name, or when nothing changes.
    """
    if not sample:
        return
    path = _file(user_folder)
    with _lock:
        data, damaged = _load(path)
        kept = data["samples"].get(sample)
        fields = dict(kept) if isinstance(kept, dict) else {}
        before = dict(fields)
        for name, value in values.items():
            if value is None:
                fields.pop(name, None)
            else:
                fields[name] = value
        if fields == before and not damaged and path.exists():
            return
        if fields:
            data["samples"][sample] = fields
        else:
            data["samples"].pop(sample, None)
        _save(path, data, damaged)


def _of_experiment(data: dict, experiment: str) -> dict:
    found = data["mappings"].get(experiment)
    return found if isinstance(found, dict) else {}


def mappings(user_folder: Path | str, experiment: str) -> dict[str, dict[str, str]]:
    """Every analysis run on `experiment` runs and its columns, the most recent first."""
    found = _of_experiment(_load(_file(user_folder))[0], experiment)
    return {
        str(analysis): {str(k): str(v) for k, v in each.items() if isinstance(v, str)}
        for analysis, each in reversed(list(found.items()))
        if isinstance(each, dict)
    }


def last_mapping(
    user_folder: Path | str, experiment: str, analysis: str
) -> dict[str, str]:
    """The run column each input of `analysis` was last read from on `experiment` runs."""
    return mappings(user_folder, experiment).get(analysis, {})


def last_used(user_folder: Path | str, experiment: str) -> list[str]:
    """The analyses run on `experiment` runs, the most recent first."""
    return list(mappings(user_folder, experiment))


def remember_mapping(
    user_folder: Path | str,
    experiment: str,
    analysis: str,
    mapping: Mapping[str, str],
) -> None:
    """Keep the columns `analysis` read on `experiment` runs, and that it was the latest used."""
    path = _file(user_folder)
    with _lock:
        data, damaged = _load(path)
        mine = _of_experiment(data, experiment)
        mine.pop(analysis, None)  # reinserted: last in order is the latest used
        mine[analysis] = {str(k): str(v) for k, v in mapping.items()}
        data["mappings"][experiment] = mine
        _save(path, data, damaged)
