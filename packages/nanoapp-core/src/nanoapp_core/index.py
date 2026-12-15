"""The plugin index (M8.1 F4): the list of plugins `plugins-index.toml` keeps on master.

Read, never trusted: `parse` checks the schema. `load` takes the list the way the update check takes
its answer (`nanoapp_core.updates`: its fetch, its User-Agent, its once-a-day state): from GitHub
at most once a day, else the cached copy, else the copy the release carries; the result says which.
Standard library only.
"""

from __future__ import annotations

import dataclasses
import re
import tomllib
from collections.abc import Callable
from datetime import date
from pathlib import Path

from nanoapp_core import updates

INDEX_URL = (
    f"https://raw.githubusercontent.com/{updates.REPO}/master/plugins-index.toml"
)
LANGUAGES = ("en", "it")
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")


@dataclasses.dataclass(frozen=True)
class Entry:
    id: str  # the plugin's manifest name
    name: dict[str, str]
    description: dict[str, str]
    git: str
    first_party: bool
    min_app: str

    def needs_newer_app(self, current: str) -> bool:
        """The app ``current`` is older than the one this plugin asks for."""
        wanted, mine = (
            updates.parse_version(self.min_app),
            updates.parse_version(current),
        )
        return (
            wanted is not None
            and mine is not None
            and updates._key(mine) < updates._key(wanted)
        )


@dataclasses.dataclass(frozen=True)
class Listing:
    entries: tuple[Entry, ...]
    source: str  # "web" (asked today), "cache" (offline: an older copy) or "release"
    day: str  # the ISO day of the web or cached copy; "" for the release's


def _words(row: dict, key: str, where: str) -> dict[str, str]:
    value = row.get(key)
    if not isinstance(value, dict):
        raise ValueError(f"{where}: {key} needs {' and '.join(LANGUAGES)}")
    for language in LANGUAGES:
        text = value.get(language)
        if not isinstance(text, str) or not text.strip():
            raise ValueError(f"{where}: {key} needs {language}")
    return {language: value[language] for language in LANGUAGES}


def parse(text: str) -> tuple[Entry, ...]:
    """The entries of an index file; raises ``ValueError`` saying what is wrong."""
    data = tomllib.loads(text)
    if data.get("version") != 1:
        raise ValueError("version must be 1")
    rows = data.get("plugin", [])
    if not isinstance(rows, list):
        raise ValueError("plugin must be a list of tables")
    entries: list[Entry] = []
    for number, row in enumerate(rows, 1):
        plugin_id = row.get("id")
        where = f"plugin {number}"
        if not isinstance(plugin_id, str) or not _ID.fullmatch(plugin_id):
            raise ValueError(f"{where}: id must be the plugin's name")
        where = f"plugin {plugin_id}"
        if any(entry.id == plugin_id for entry in entries):
            raise ValueError(f"{where}: id appears twice")
        git = row.get("git")
        if not isinstance(git, str) or not git.startswith("https://"):
            raise ValueError(f"{where}: git must be an https address")
        if not isinstance(row.get("first_party"), bool):
            raise ValueError(f"{where}: first_party must be true or false")
        min_app = row.get("min_app")
        if not isinstance(min_app, str) or updates.parse_version(min_app) is None:
            raise ValueError(f"{where}: min_app must be a version such as 0.2.0")
        entries.append(
            Entry(
                plugin_id,
                _words(row, "name", where),
                _words(row, "description", where),
                git,
                row["first_party"],
                min_app,
            )
        )
    return tuple(entries)


def _text(state: dict, key: str) -> str:
    value = state.get(key)
    return value if isinstance(value, str) else ""


def _cached(state: dict) -> tuple[Entry, ...] | None:
    try:
        return parse(_text(state, "text"))
    except ValueError:
        return None


def load(
    cache: Path,
    release: Path,
    *,
    today: date,
    fetch: Callable[[str], str] = updates.fetch_text,
) -> Listing:
    """The index: asked of GitHub at most once a day (``cache`` keeps the answer and the day;
    a failed or broken answer does not use the day up), else the cached copy, else the file at
    ``release`` (the copy the release carries). Raises nothing but ``release``'s own faults."""
    state = updates.read_state(cache)
    kept = _cached(state)
    day = _text(state, "day")
    if kept is not None and day == today.isoformat():
        return Listing(kept, "web", day)
    try:
        text = fetch(INDEX_URL)
        entries = parse(text)
    except (
        Exception
    ):  # offline, timeout, a file that breaks the schema: not the user's concern
        pass
    else:
        updates.write_state(cache, {"day": today.isoformat(), "text": text})
        return Listing(entries, "web", today.isoformat())
    if kept is not None:
        return Listing(kept, "cache", day)
    return Listing(parse(release.read_text(encoding="utf-8")), "release", "")
