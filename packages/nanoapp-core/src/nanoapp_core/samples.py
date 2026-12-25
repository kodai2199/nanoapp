"""What a user's analyses remember: fields per sample, columns per experiment (M8).

One file, ``samples.json``, beside the user's projects (in the user's folder)::

    {"format": 1,
     "samples": {"<sample>": {"<field> [<unit>]": value, ...}, ...},
     "mappings": {"<experiment>": {"<analysis>": {"<input column>": "<run column>"}}}}

``samples`` holds what a ``Param(remember="sample")`` field was last given for that sample
(its name and unit are its identity across analyses: a number is never read in another unit). ``mappings`` holds, per experiment, the run
column each analysis input was last read from, and keeps the analyses in order of use
(newest last). The file is written whole or not at all; one that cannot be read is kept
aside as ``samples.json.damaged`` before a new one is written, so nothing is lost silently.
Standard library and ``record`` only.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Mapping
from pathlib import Path

from nanoapp_core.store import Store, StoreRefused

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


def _load(store: Store) -> tuple[dict, bool]:
    """`(data, unusable)`: the file's content, or an empty one when it is missing or unusable.

    `unusable` is True when a file is still there that cannot be used (of another format, or
    not readable); the next write sets it aside. A damaged one is set aside by the read.
    """
    try:
        data = store.read()
    except (OSError, StoreRefused) as error:
        log.warning("%s unusable, nothing remembered from it: %s", store.path, error)
        return _empty(), True
    if data is None:
        return _empty(), False
    for key in ("samples", "mappings"):
        if not isinstance(data.get(key), dict):
            data[key] = {}
    return data, False


def _save(store: Store, data: dict, unusable: bool) -> None:
    if unusable:  # an earlier copy stays: the next gets the next free number
        store.set_aside()
    store.write(data)


def _store(user_folder: Path | str) -> Store:
    return Store(Path(user_folder) / SAMPLES_FILE, _FORMAT)


def _key(name: str, unit: str | None) -> str:
    return f"{name} [{unit}]" if unit else name


def remembered(
    user_folder: Path | str, sample: str, units: Mapping[str, str | None]
) -> dict[str, object]:
    """What is remembered for `sample` of the fields in `units` (their names, each with its
    unit); {} for none, or for an empty sample name."""
    if not sample:
        return {}
    found = _load(_store(user_folder))[0]["samples"].get(sample)
    kept = found if isinstance(found, dict) else {}
    keys = {name: _key(name, unit) for name, unit in units.items()}
    return {name: kept[key] for name, key in keys.items() if key in kept}


def remember(
    user_folder: Path | str,
    sample: str,
    values: Mapping[str, object],
    units: Mapping[str, str | None],
) -> None:
    """Keep `values` for `sample`, over what was kept; a value of None forgets its field.
    `units` has the unit of each.

    Nothing is written for an empty sample name, or when nothing changes.
    """
    if not sample:
        return
    store = _store(user_folder)
    with _lock:
        data, unusable = _load(store)
        kept = data["samples"].get(sample)
        fields = dict(kept) if isinstance(kept, dict) else {}
        before = dict(fields)
        for name, value in values.items():
            key = _key(name, units[name])
            if value is None:
                fields.pop(key, None)
            else:
                fields[key] = value
        if fields == before and not unusable and store.path.exists():
            return
        if fields:
            data["samples"][sample] = fields
        else:
            data["samples"].pop(sample, None)
        _save(store, data, unusable)


def _of_experiment(data: dict, experiment: str) -> dict:
    found = data["mappings"].get(experiment)
    return found if isinstance(found, dict) else {}


def mappings(user_folder: Path | str, experiment: str) -> dict[str, dict[str, str]]:
    """Every analysis run on `experiment` runs and its columns, the most recent first."""
    found = _of_experiment(_load(_store(user_folder))[0], experiment)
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
    store = _store(user_folder)
    with _lock:
        data, unusable = _load(store)
        mine = _of_experiment(data, experiment)
        mine.pop(analysis, None)  # reinserted: last in order is the latest used
        mine[analysis] = {str(k): str(v) for k, v in mapping.items()}
        data["mappings"][experiment] = mine
        _save(store, data, unusable)
