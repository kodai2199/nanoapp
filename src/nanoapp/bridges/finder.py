"""The finder bridge: search users, groups and commands by name, and go to a result."""

from __future__ import annotations

import re
import time
import unicodedata
from dataclasses import dataclass
from typing import Any

from PySide6.QtCore import QObject, Slot

from nanoapp.bridges.base import Bridge, guarded
from nanoapp.bridges.context import AppContext
from nanoapp.bridges.groups import Groups
from nanoapp.bridges.shell import Shell
from nanoapp.bridges.users import Users

LIMIT = 8
SEPARATOR = " › "
_WORDS = re.compile(r"[\W_]+")


# Letters that do not decompose into a base letter and a mark, folded to what one types without them.
_LETTERS = str.maketrans(
    {
        "\u00f8": "o",
        "\u0142": "l",
        "\u0111": "d",
        "\u00e6": "ae",
        "\u0153": "oe",
        "\u00df": "ss",
        "\u0131": "i",
        "\u00fe": "th",
    }
)
MAX_AGE = (
    2.0  # seconds an index may be used for the empty query before it is read again
)


def fold(text: str) -> str:
    """``text`` without case and accents, for matching."""
    plain = unicodedata.normalize("NFKD", text.casefold().translate(_LETTERS))
    return "".join(char for char in plain if not unicodedata.combining(char))


@dataclass(slots=True)
class Entry:
    """One thing the finder can find; ``name`` and ``path`` are already folded."""

    kind: str
    title: str
    subtitle: str
    user: str
    group: str
    command: str
    name: str
    words: tuple[str, ...]
    path: str
    last_run: str
    of_user: str  # the folder of the user it belongs to ("" for a command)

    def result(self) -> dict:
        return {
            "kind": self.kind,
            "title": self.title,
            "subtitle": self.subtitle,
            "user": self.user,
            "group": self.group,
            "command": self.command,
        }


def _entry(kind: str, title: str, **fields: Any) -> Entry:
    name = fold(title)
    words = tuple(word for word in _WORDS.split(name) if word)
    fields.setdefault("subtitle", "")
    fields.setdefault("user", "")
    fields.setdefault("group", "")
    fields.setdefault("command", "")
    fields.setdefault("path", "")
    fields.setdefault("last_run", "")
    return Entry(kind, title, name=name, words=words, of_user=fields["user"], **fields)


def level(query: str, entry: Entry) -> int | None:
    """How well ``query`` (folded) matches: 0 exact, 1 prefix, 2 prefix of a word, 3 substring.

    A query with a ``/`` is matched against a group's whole path instead of its name; a group
    also matches, as a substring only, when the query is part of its path.
    """
    name = entry.name
    if "/" in query and entry.kind == "group":
        name = entry.path
    if name == query:
        return 0
    if name.startswith(query):
        return 1
    if any(word.startswith(query) for word in entry.words) and "/" not in query:
        return 2
    if query in name:
        return 3
    if entry.kind == "group" and query in entry.path:
        return 3
    return None


class Finder(Bridge):
    """Search for the user, group or command to go to; the QML runs the commands."""

    def __init__(
        self,
        context: AppContext,
        shell: Shell,
        users: Users,
        groups: Groups,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(context, parent)
        self._shell = shell
        self._index: list[Entry] | None = None
        self._built = 0.0
        self._commands: list[Entry] = []
        users.usersChanged.connect(self._drop)
        groups.groupsChanged.connect(self._drop)
        shell.dataFolderChanged.connect(self._drop)

    def _drop(self) -> None:
        self._index = None

    def _build(self) -> list[Entry]:
        """Every user and group of the data folder, read once until something refreshes."""
        workspace = self._context.workspace
        stats = workspace.user_stats()
        entries: list[Entry] = []
        for user in workspace.users():
            folder = user.folder.name
            name = user.settings.name
            found = stats.get(folder)
            entries.append(
                _entry(
                    "user",
                    name,
                    user=folder,
                    last_run=(found.last_started if found else None) or "",
                )
            )
            for path, run in workspace.project_stats(user).items():
                head, _, leaf = path.rpartition("/")
                entries.append(
                    _entry(
                        "group",
                        leaf,
                        subtitle=f"{name}{SEPARATOR}{head}" if head else name,
                        user=folder,
                        group=path,
                        path=fold(path),
                        last_run=run.last_started or "",
                    )
                )
        return entries

    def _entries(self) -> list[Entry]:
        if self._index is None:
            self._index = self._build()
            self._built = time.monotonic()
        return self._index

    @Slot()
    @guarded()
    def refresh(self) -> None:
        """Read the data folder again at the next search."""
        self._index = None

    @Slot("QVariantList")
    @guarded()
    def setCommands(self, commands: list) -> None:
        """The commands the QML runs, as ``{id, title}`` with the title in the current language.

        Anything malformed fails with ``invalid`` and keeps the commands as they were.
        """
        found = []
        for item in commands:
            if (
                not isinstance(item, dict)
                or not isinstance(item.get("id"), str)
                or not isinstance(item.get("title"), str)
                or not item["id"]
            ):
                self._fail("invalid", str(item)[:80])
                return
            found.append(_entry("command", item["title"], command=item["id"]))
        self._commands = found

    @Slot(str, result="QVariantList")
    @guarded([])
    def find(self, text: str) -> list:
        """At most 8 results: ``{kind, title, subtitle, user, group, command}``, best first."""
        query = fold(text).strip()
        if not query and time.monotonic() - self._built > MAX_AGE:
            self._index = None  # opened again: what changed outside the app shows
        entries = self._entries()
        if not query:
            return self._suggestions(entries)
        matched = []
        for entry in (*entries, *self._commands):
            found = level(query, entry)
            if found is not None:
                matched.append((entry, found))
        current = self._shell.user
        # Stable sorts, least important key first: the order inside a level is kept as built.
        matched.sort(key=lambda pair: pair[0].kind == "group")
        matched.sort(key=lambda pair: pair[0].last_run, reverse=True)
        matched.sort(
            key=lambda pair: not (pair[0].of_user and pair[0].of_user == current)
        )
        matched.sort(key=lambda pair: pair[0].kind == "command")
        matched.sort(key=lambda pair: pair[1])
        return [entry.result() for entry, _ in matched[:LIMIT]]

    def _suggestions(self, entries: list[Entry]) -> list:
        """With nothing typed: the user's most recent groups, then the other users."""
        current = self._shell.user
        mine = [e for e in entries if e.kind == "group" and e.of_user == current]
        mine.sort(key=lambda e: e.last_run, reverse=True)
        others = [e for e in entries if e.kind == "user" and e.of_user != current]
        return [e.result() for e in (*mine, *others)[:LIMIT]]

    @Slot("QVariantMap", result=bool)
    @guarded(False)
    def go(self, result: dict) -> bool:
        """Go to a user or group result; ``False`` for a command (the QML runs it)."""
        kind = result.get("kind")
        folder, path = result.get("user", ""), result.get("group", "")
        if kind == "command":
            return False
        if kind not in ("user", "group") or not isinstance(folder, str):
            self._fail("invalid", str(kind))
            return False
        if kind == "group" and not isinstance(path, str):
            self._fail("invalid", str(path))
            return False
        workspace = self._context.workspace
        try:
            user = workspace.user(folder)
        except LookupError:
            self._fail("not-found", folder)
            return False
        if kind == "user":
            return self._shell.chooseUser(folder)
        if path not in workspace.projects(user):
            self._fail("not-found", path)
            return False
        if (self._shell.user != folder or self._shell.group != path) and (
            self._shell.group and self._shell.gated(lambda: self.go(result))
        ):
            return True  # the open bench closes first, then both steps below follow
        if self._shell.user != folder and not self._shell.chooseUser(folder):
            return False
        return self._shell.chooseGroup(path)
