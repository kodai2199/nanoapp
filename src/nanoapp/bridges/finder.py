"""The finder bridge: search users, projects and commands by name, and go to a result."""

from __future__ import annotations

import logging
import re
import time
import unicodedata
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from nanoapp_core import tidy
from nanoapp_core.datafolder import User
from PySide6.QtCore import QDate, QLocale, QObject

from nanoapp_core.plotmodel import say
from nanoapp.bridges._text import analysis_name, every_text
from nanoapp.bridges.base import Bridge, action, refuse
from nanoapp.bridges.context import AppContext
from nanoapp.bridges.projects import Projects
from nanoapp.bridges.shell import Shell
from nanoapp.bridges.users import Users

log = logging.getLogger("nanoapp.app")

LIMIT = 8
MAX_RUNS = 5  # of the results: the runs come after everything else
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


def fold_words(text: str, split: re.Pattern[str] = _WORDS) -> list[str]:
    """The words of `text`, folded (case and accents ignored), cut where `split` matches."""
    return [word for word in split.split(fold(text)) if word]


@dataclass(slots=True)
class Entry:
    """One thing the finder can find; ``name`` and ``path`` are already folded."""

    kind: str
    title: str
    subtitle: str
    user: str
    project: str
    command: str
    name: str
    words: tuple[str, ...]
    path: str
    last_run: str
    of_user: str  # the folder of the user it belongs to ("" for a command)
    folder: str = ""  # a run's folder, absolute ("" for the rest)

    def result(self) -> dict:
        return {
            "kind": self.kind,
            "title": self.title,
            "subtitle": self.subtitle,
            "user": self.user,
            "project": self.project,
            "command": self.command,
            "folder": self.folder,
        }


def _entry(kind: str, title: str, **fields: Any) -> Entry:
    name = fold(title)
    words = tuple(fold_words(title))
    fields.setdefault("subtitle", "")
    fields.setdefault("user", "")
    fields.setdefault("project", "")
    fields.setdefault("command", "")
    fields.setdefault("path", "")
    fields.setdefault("last_run", "")
    fields.setdefault("folder", "")
    extra = fields.pop("extra_words", ())
    words += tuple(word for text in extra for word in fold_words(text))
    return Entry(kind, title, name=name, words=words, of_user=fields["user"], **fields)


def _day(started: str, language: str = "en") -> str:
    """``started`` (ISO, with its offset) as a local date such as ``21 May``; ``""`` if unreadable."""
    try:
        when = datetime.fromisoformat(started).astimezone()
    except ValueError:
        return ""
    return QLocale(language).toString(QDate(when.year, when.month, when.day), "d MMM")


def level(query: str, entry: Entry) -> int | None:
    """How well ``query`` (folded) matches: 0 exact, 1 prefix, 2 prefix of a word, 3 substring.

    A query with a ``/`` is matched against a project's whole path instead of its name; a project
    also matches, as a substring only, when the query is part of its path.
    """
    name = entry.name
    if "/" in query and entry.kind == "project":
        name = entry.path
    if name == query:
        return 0
    if name.startswith(query):
        return 1
    if any(word.startswith(query) for word in entry.words) and "/" not in query:
        return 2
    if query in name:
        return 3
    if entry.kind in ("project", "run") and query in entry.path:
        return 3
    return None


class Finder(Bridge):
    """Search for the user, project or command to go to; the QML runs the commands."""

    def __init__(
        self,
        context: AppContext,
        shell: Shell,
        users: Users,
        projects: Projects,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(context, parent)
        self._shell = shell
        self._index: list[Entry] | None = None
        self._built = 0.0
        self._commands: list[Entry] = []
        users.usersChanged.connect(self._drop)
        shell.userChanged.connect(self._drop)  # the runs are the chosen user's
        projects.projectsChanged.connect(self._drop)
        shell.dataFolderChanged.connect(self._drop)

    def _drop(self) -> None:
        self._index = None

    def _build(self) -> list[Entry]:
        """Every user and project of the data folder, read once until something refreshes."""
        data_folder = self._context.data_folder
        stats = data_folder.user_stats()
        entries: list[Entry] = []
        for user in data_folder.users():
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
            for path, run in data_folder.project_stats(user).items():
                head, _, leaf = path.rpartition("/")
                entries.append(
                    _entry(
                        "project",
                        leaf,
                        subtitle=f"{name}{SEPARATOR}{head}" if head else name,
                        user=folder,
                        project=path,
                        path=fold(path),
                        last_run=run.last_started or "",
                    )
                )
        current = self._shell.current_user()
        if current is not None:
            try:
                entries.extend(self._runs(current))
            except OSError as error:  # the runs are lost, not the users and projects
                log.warning(
                    "Cannot read the runs of %s: %s", current.folder.name, error
                )
        return entries

    def _runs(self, user: User) -> list[Entry]:
        """The chosen user's runs, newest first."""
        data_folder = self._context.data_folder
        language = self._context.language
        entries = []
        for project, run in tidy.user_runs(data_folder, user):
            experiment = say(run.experiment, language)
            name = analysis_name(run.name, run.name_parts, language)
            # a part the name already says (an analysis's experiment and sample) is not said twice
            said = {fold(part) for part in (name, *name.split(" · "))}
            parts = [name]
            for part in (experiment, run.sample):
                if part and fold(part) not in said:
                    parts.append(part)
                    said.add(fold(part))
            title = " · ".join(part for part in parts if part)
            if not title:  # nothing to find it by but its place
                continue
            day = _day(run.started, language)
            entries.append(
                _entry(
                    "run",
                    title,
                    subtitle=f"{project}, {day}" if day else project,
                    user=user.folder.name,
                    project=project,
                    path=fold(project),
                    # the words the Runs filter searches: both languages of the declared names
                    extra_words=(
                        run.name,
                        name,
                        *every_text(run.name_parts.get("name", "")),
                        run.sample,
                        *every_text(run.experiment),
                        project,
                    ),
                    last_run=run.started,
                    folder=str(run.folder),
                )
            )
        return entries

    def _entries(self) -> list[Entry]:
        if self._index is None:
            self._index = self._build()
            self._built = time.monotonic()
        return self._index

    @action("refresh")
    def refresh(self) -> None:
        """Read the data folder again at the next search."""
        self._index = None

    @action("setCommands", "QVariantList")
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
                refuse("invalid-value", value=str(item)[:80])
            found.append(_entry("command", item["title"], command=item["id"]))
        self._commands = found

    @action("find", str, result="QVariantList", nothing=[])
    def find(self, text: str) -> list:
        """At most 8 results: ``{kind, title, subtitle, user, project, command, folder}``, best first.

        The runs (``folder`` is the run's folder) come after the rest, at most 5 of them.
        """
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
        matched.sort(key=lambda pair: pair[0].kind == "project")
        matched.sort(key=lambda pair: pair[0].last_run, reverse=True)
        matched.sort(
            key=lambda pair: not (pair[0].of_user and pair[0].of_user == current)
        )
        matched.sort(key=lambda pair: pair[0].kind == "command")
        matched.sort(key=lambda pair: pair[1])
        matched.sort(key=lambda pair: pair[0].kind == "run")
        # At most MAX_RUNS runs, which come last, in what is left of LIMIT.
        others = [pair for pair in matched if pair[0].kind != "run"]
        runs = [pair for pair in matched if pair[0].kind == "run"]
        # Matching runs keep up to three slots, so a crowd of projects cannot hide them.
        shown = others[: LIMIT - min(len(runs), 3)]
        shown += runs[: min(MAX_RUNS, LIMIT - len(shown))]
        return [entry.result() for entry, _ in shown]

    def _suggestions(self, entries: list[Entry]) -> list:
        """With nothing typed: the user's most recent projects, then the other users."""
        current = self._shell.user
        mine = [e for e in entries if e.kind == "project" and e.of_user == current]
        mine.sort(key=lambda e: e.last_run, reverse=True)
        others = [e for e in entries if e.kind == "user" and e.of_user != current]
        return [e.result() for e in (*mine, *others)[:LIMIT]]

    @action("go", "QVariantMap", result=bool, nothing=False)
    def go(self, result: dict) -> bool:
        """Go to a user or project result; ``False`` for a command or a run (the QML runs those)."""
        kind = result.get("kind")
        folder, path = result.get("user", ""), result.get("project", "")
        if kind in ("command", "run"):
            return False
        if kind not in ("user", "project") or not isinstance(folder, str):
            refuse("invalid-value", value=str(kind))
        if kind == "project" and not isinstance(path, str):
            refuse("invalid-value", value=str(path))
        data_folder = self._context.data_folder
        try:
            user = data_folder.user(folder)
        except LookupError:
            refuse("not-found", what="folder", name=folder)
        if kind == "user":
            return self._shell.chooseUser(folder)
        if path not in data_folder.projects(user):
            refuse("not-found", what="folder", name=path)
        if (self._shell.user != folder or self._shell.project != path) and (
            self._shell.project and self._shell.gated(lambda: self.go(result))
        ):
            return (
                True  # the open instruments close first, then both steps below follow
            )
        if self._shell.user != folder and not self._shell.chooseUser(folder):
            return False
        return self._shell.chooseProject(path)
