"""The Plugins bridge: where plugins come from, and what the user can do to each (M7 step 6a).

It holds no visible text: a refusal or a failure is a code and a detail (`message`, `refused`), what
worked is `done(action, detail)`; the screen words them. The sources (`<settings>/plugins.toml`),
Git, the plugin's manifest and its environment are the core's (`nanoapp_core.sources`, `plugins`,
`environments`); this bridge lists them, asks the instruments whether a run uses the plugin, runs what is
slow (Git, an environment) off the GUI thread, one job at a time, and tells the Experiments bridge
to read the plugins again after a change.
"""

from __future__ import annotations

import contextlib
import logging
import os
import re
import shutil
import stat
import threading
import time
from datetime import date
from collections.abc import Callable
from pathlib import Path
from typing import Any

from nanoapp_core import (
    copies,
    create as making,
    environments,
    plugins,
    sources,
    updates,
)
from nanoapp_core import index as plugin_index
from nanoapp_core.settings import plugin_folders
from nanoapp_core.errors import Refused
from nanoapp_core.plugins import environment_gone, environment_problem
from nanoapp_core.problems import Problem
from nanoapp_core.sources import Source, SourceError, git_command
from nanoapp_core.store import resolved
from PySide6.QtCore import QObject, QTimer, Signal

from nanoapp import __version__
from nanoapp._shipped import shipped_index, shipped_plugins
from nanoapp.bridges import trash
from nanoapp.bridges.authors import Authors
from nanoapp.bridges.base import (
    Bridge,
    action,
    progress_map,
    source_problem,
    refuse,
    said,
    state,
)
from nanoapp.bridges.instruments import Instruments
from nanoapp.bridges.context import AppContext
from nanoapp.bridges.experiments import Experiments

log = logging.getLogger("nanoapp.plugins")

JOIN_WAIT = 5.0  # seconds closing the app waits for a job
INDEX_CACHE = "plugins-index.json"  # in the settings folder
GIT_TIMEOUT = 120.0  # seconds one Git command may take (the core's own limit)
INCOMING_KEPT = 3600.0  # seconds a clone is left alone: another app may be making it


def clear_incoming(settings: Path) -> None:
    """Remove what an add or update that never ended left in `<settings>/plugins/.incoming`,
    where the core clones first (a half-made clone is never on record). In a work folder older
    than `INCOMING_KEPT` only the clone goes: anything else is an old folder of the user's."""
    root = settings / "plugins"
    incoming = root / ".incoming"
    try:
        if incoming.is_symlink() or not incoming.is_dir():
            return
        if incoming.resolve().parent != root.resolve():
            return

        def writable(function: Callable, path: str, error: BaseException) -> None:
            os.chmod(path, stat.S_IWRITE)  # Git's pack files are read-only on Windows
            function(path)

        for left in incoming.iterdir():
            if time.time() - left.lstat().st_mtime <= INCOMING_KEPT:
                continue
            if not left.is_symlink() and (left / ".clone").is_dir():
                shutil.rmtree(left / ".clone", onexc=writable)
            with contextlib.suppress(OSError):
                left.rmdir()
        with contextlib.suppress(OSError):  # not empty: a clone still being made
            incoming.rmdir()
    except OSError:
        log.exception("The leftovers of an unfinished add were not removed")


def _why(problem: Problem | None) -> dict[str, Any]:
    """What the row says under its state. The state already says a manifest cannot be read, so
    its why is only the reader's words; any other problem says all of itself."""
    if problem is None:
        return {}
    if problem.code == "plugin-mistake":  # the state says the words; here, where
        return said(Problem("mistake-place", {"detail": problem.facts.get("text")}))
    detail = problem.facts.get("detail")
    if problem.code == "manifest" and detail:
        return said(Problem("manifest-reader", {"detail": detail}))
    return said(problem)


def _label(name: str) -> str:
    """A plugin's name as words: separators become spaces, the first letter a capital."""
    words = re.sub(r"[-_]+", " ", name).strip()
    return words[:1].upper() + words[1:]


def newest_tag(tags: list[str]) -> str:
    """The highest release tag of `tags` ("" for none: `v1.3-rc1` or `latest` are not releases)."""
    return sources.newest_tag(tags)


class Plugins(Bridge):
    """The plugins the app finds, and what can be done to them.

    `items`: a map per plugin, sorted by `label`: name, label, version, `author` (the user's own
    code, read once), `reading` (of an author's: "reading", "preparing", "mistake" or "ready";
    else ""), `again` (it never loaded and nothing will read it by itself: `prepare` does),
    `needsRefresh` (its driver waits for the instruments to open again), `sourceKind`
    ("shipped", "checkout", "folder", "git" or "user": in <settings>/plugins), `link` (a "user"
    row that stands for a link: `remove` takes the link alone), path, url and
    ref (Git), hidden, systems, `why` (what the row says under its state: `problem`, or only the manifest reader's words), `problem` (why it cannot be used, said: `{code, facts, words, short}`;
    `{}` for none), `notes` (what the core found out and is not wrong: a list of said problems),
    `env` ("ready", "to-prepare", "failed" or "preparing"), `envProblem` (why the environment
    failed, said; `{}` for none) and `updateTo` (a newer tag of a Git plugin, "" for none; only
    `checkUpdates` fills it). `busy` is true while a job runs (Git, an environment); `message` is
    the last refusal or failure, said, with the `action` that failed (an empty map for none).

    `examples` is what `create` offers: `id`, `kind` ("experiment", "driver" or "analysis"),
    `name` and `sentence` (by language). `nameProblem(name)` says why `name` cannot be a new
    plugin ({} when it can) and `folderFor(name)` where it would be made ("" for none).
    `create(example, name)` makes it, `creating` meanwhile; `done("create", path)` follows.

    `prepareProgress` says how a build is going, by plugin path, while `env` is "preparing": `step`
    ("resolving", "fetching", "python", "downloading", "installing" or "installed"), `name` and `size` of
    what uv fetches, `done` and `total` and `fraction` (0 to 1, -1 when not known).

    `index` is the plugin index once `browse()` read it: `source` ("web", "cache" or "release"), `day` and
    `entries` (id, name and description in each language, git, firstParty, minApp and `state`: "install",
    "installed", "builtin" or "needs"); `install(id)` adds an entry through `addGit`.

    Slots: `addFolder(path)`, `addGit(url, ref)`, `update(path)`, `remove(path)` (a Git or "user"
    plugin, to the trash), `forget(path)` (a folder plugin; the folder is never touched), `hide(path, hidden)`,
    `prepare(path)`, `showFolder(path)`, `refresh()` and `checkUpdates()`. A slot that did what it
    was asked emits `done(action, detail)`; one that could not emits `refusedProblem(action, said)`.
    Everything that changes a plugin is
    refused with `in-use` while a run or a queued entry uses it, and with `busy` while a job runs.
    The app reads a plugin once, so `forget`, `remove` and `update` are also refused while an
    analysis of it runs, and while it is not yet known what uses it.
    """

    items = state("QVariantList", [])
    busy = state(bool, False)
    message = state("QVariantMap", {})
    prepareProgress = state("QVariantMap", {})
    index = state("QVariantMap", {})
    examples = state("QVariantList", [])
    creating = state(bool, False)
    done = Signal(str, str)  # action, detail
    # a plugin's folder: it was updated, removed or forgotten
    replaced = Signal(str)

    def __init__(
        self,
        context: AppContext,
        instruments: Instruments,
        experiments: Experiments,
        parent: QObject | None = None,
        authors: Authors | None = None,
    ) -> None:
        super().__init__(context, parent)
        self._authors = authors
        self._follow = QTimer(self, singleShot=True, interval=100)
        self._follow.timeout.connect(self._reload)
        self._instruments = instruments
        self._hub = instruments.hub
        # whether an analysis of a plugin runs: `make_bridges` gives the Analyses bridge's answer
        self.analysing: Callable[[str], bool] = lambda name: False
        self._experiments: Experiments | None = experiments
        self._updates: dict[str, str] = {}  # plugin folder -> a newer tag
        # plugin folder -> why its environment failed (an `environment` problem)
        self._failed: dict[str, Problem] = {}
        self._preparing: set[str] = set()  # plugin folders
        self._changing = ""  # the plugin the job out changes, told to the hub
        self._stop = threading.Event()
        self._shut = False
        self.git = "git"  # the program Git runs through; tests replace it
        self.fetch_index: Callable[[str], str] = updates.fetch_text
        self.today: Callable[[], date] = date.today
        self._listing: plugin_index.Listing | None = None
        # a shipped plugin's name as its index entry words it ("FET sweeps"), by plugin
        self._names = {
            e.id: dict(e.name)
            for e in plugin_index.parse(shipped_index().read_text(encoding="utf-8"))
        }
        self.examples = [
            {"id": e.id, "kind": e.kind, "name": e.name, "sentence": dict(e.sentence)}
            for e in making.EXAMPLES
        ]
        # drivers updated while the instruments were open
        self._stale: set[str] = set()
        instruments.activeChanged.connect(self._instruments_changed)
        self.refusedProblem.connect(self._remember)
        clear_incoming(context.folders.settings)  # an add that was cut short by a quit
        if experiments is not None:
            experiments.done.connect(self._experiments_done)
        self._reload()

    # --- what is listed -----------------------------------------------------------------

    def _read(self) -> list[dict[str, Any]]:
        settings = self._context.folders.settings
        shipped = shipped_plugins()
        folders = plugin_folders(
            settings, self._context.app_root, shipped=shipped, include_hidden=True
        )
        records = [(resolved(record.path), record) for record in sources.read(settings)]
        hidden = {where for where, record in records if record.hidden}
        found = [
            self._item(p, records, shipped)
            for p in plugins.find(folders, hidden=hidden)
        ]
        found.sort(key=lambda item: (item["label"].casefold(), item["path"]))
        return found

    def _names_held(self, but: str = "") -> set[str]:
        """The names the plugins listed and not hidden answer to, but the one at `but`."""
        return {i["name"] for i in self._read() if not i["hidden"] and i["path"] != but}

    def _item(
        self,
        plugin: plugins.Plugin,
        records: list[tuple[Path, Source]],
        shipped: Path | None,
    ) -> dict[str, Any]:
        home = plugin.home or plugin.folder  # an author's own folder, never the copy
        folder = resolved(home)
        path = str(home)
        record = next((r for where, r in records if where == folder), None)
        shown = copies.shown(home)  # None: not an author's
        unread = None if shown is None or shown.copy else shown.problem
        if record is not None and record.kind in ("folder", "git"):
            kind = record.kind
        else:
            kind = self._kind_of(folder, shipped)
        author = shown is not None
        reading = self._authors.state(path) if author and self._authors else ""
        problem, reader = plugin.problem, self._authors and self._authors.reader
        # not read and nobody is going to: it waits for the button, it is not "reading"
        waiting = unread is not None and unread.code == "plugin-reading"
        idle = waiting and reader is not None and not reader.pending(home)
        if idle:
            reading, problem = "", None
        hidden = bool(record is not None and record.hidden)
        failure: dict[str, Any] = {}
        if path in self._preparing or reading == "preparing":
            env = "preparing"
        elif not idle and self._is_ready(plugin):
            env = "ready"
        elif path in self._failed:
            env = "failed"
            failure = said(self._failed[path])
        else:
            env = "to-prepare"
        waits = not hidden and self._waits(plugin, path, env)
        why = _why(problem)
        loaded = shown is not None and shown.copy
        if env == "to-prepare" and loaded and problem is None:  # no button builds it
            why = failure = said(environment_gone(plugin.name))
        return {
            "name": plugin.name,
            "author": author,
            "reading": reading,
            "needsRefresh": waits,
            # it never loaded: it can be read again
            "again": unread is not None and (idle or not waiting),
            "label": _label(plugin.name),
            "names": self._names.get(
                plugin.name, {}
            ),  # by language, from the shipped index
            "version": plugin.version,
            "sourceKind": kind,
            "link": kind == "user"
            and resolved(self._own_folder()) not in (folder, folder.parent),
            "path": path,
            "url": record.url if record is not None else "",
            "ref": record.ref if record is not None else "",
            "hidden": hidden,
            "systems": list(plugin.systems),
            "problem": said(problem),
            "why": why,
            "notes": [said(note) for note in plugin.notes],
            "env": env,
            "envProblem": failure,
            "updateTo": self._updates.get(path, ""),
        }

    def _kind_of(self, folder: Path, shipped: Path | None) -> str:
        if shipped is not None and folder.is_relative_to(resolved(shipped)):
            return "shipped"
        root = self._context.app_root
        if root is not None and folder.is_relative_to(resolved(root / "plugins")):
            return "checkout"
        settings = self._context.folders.settings
        inside = folder.is_relative_to(resolved(settings / "plugins"))
        if inside or sources.entries_to(settings, folder):  # or a link put there
            return "user"
        return "folder"

    def _waits(self, plugin: plugins.Plugin, path: str, env: str) -> bool:
        """Whether the open instruments do not have the driver of `plugin` as it is now."""
        if not self._instruments.active or plugin.problem or env != "ready":
            return False
        if not any(entry.kind == "driver" for entry in plugin.entries):
            return False
        opened = self._hub.opened_plugins()
        had = next(
            (p for p in opened if p.name == plugin.name and p.problem is None), None
        )
        return (
            had is None
            or resolved(had.folder) != resolved(plugin.folder)  # read anew: a new copy
            or (not plugin.code and had.entries != plugin.entries)
            or path in self._stale
        )

    def _instruments_changed(self) -> None:
        if not self._instruments.active:
            self._stale.clear()
        self.follow()

    @staticmethod
    def _is_ready(plugin: plugins.Plugin) -> bool:
        try:
            return environments.is_ready(plugin.name, plugin.folder)
        except OSError:
            return False

    def _reload(self, changed: bool = False) -> None:
        """Read the list again; `changed`: a plugin was changed, so the instruments' offers are read
        again too (and the run control made for the new folders when they differ)."""
        if changed and self._authors is not None:
            self._authors.look()  # first: what it begins to read is listed as "reading"
        items = self._read()
        self.items = items
        # the jobs' builds, and the ones of the readings
        self.prepareProgress = {
            **{k: v for k, v in self.prepareProgress.items() if k in self._preparing},
            **{
                i["path"]: self._authors.progress(i["path"])
                for i in items
                if i["reading"] == "preparing"
            },
        }
        if self._listing is not None:
            self.index = self._index_map(self._listing, items)
        if changed:
            self._hub.reread_plugins()
            if self._experiments is not None:
                self._experiments.reload()

    @staticmethod
    def _index_map(
        listing: plugin_index.Listing, items: list[dict[str, Any]]
    ) -> dict[str, Any]:
        """The index list: each entry with its state, "builtin" or "installed" (a plugin of that
        name is found), "needs" (a newer app) or "install"; the words stay in both languages."""
        found = {item["name"]: item for item in items}
        entries = []
        for entry in listing.entries:
            item = found.get(entry.id)
            if item is not None:
                shipped = item["sourceKind"] in ("shipped", "checkout")
                kind = "builtin" if shipped else "installed"
            elif entry.needs_newer_app(__version__):
                kind = "needs"
            else:
                kind = "install"
            entries.append(
                {
                    "id": entry.id,
                    "name": dict(entry.name),
                    "description": dict(entry.description),
                    "git": entry.git,
                    "firstParty": entry.first_party,
                    "minApp": entry.min_app,
                    "state": kind,
                }
            )
        return {"source": listing.source, "day": listing.day, "entries": entries}

    @action("refresh")
    def refresh(self) -> None:
        """Read the sources and the plugins' states again, and the folders never read."""
        self.message = {}
        if self._authors is not None:
            self._authors.look()
        self._reload()
        self._follow.stop()  # what `look` said is read already

    def follow(self, *_: str) -> None:
        """A reading moved on: read the list again soon (uv says a lot while it prepares)."""
        if not self._shut and not self._follow.isActive():
            self._follow.start()

    def _experiments_done(self, name: str, detail: str) -> None:
        """The Experiments bridge built an environment: the state shows here too."""
        if name == "prepare" and not self._shut:
            self._reload()

    def _item_at(self, path: str) -> dict[str, Any] | None:
        where = resolved(Path(path))
        return next(
            (item for item in self.items if resolved(Path(item["path"])) == where),
            None,
        )

    def _remember(self, name: str, problem: dict[str, Any]) -> None:
        self.message = {"action": name, **problem}

    # --- refusals -----------------------------------------------------------------------

    def _free(self, name: str = "", touches: bool = False) -> None:
        """Refuse while a job runs, while Experiments builds the environment of `name`
        (`touches`: the slot changes files or the environment), or while a run, a queued entry or
        the instruments use `name`."""
        if self._shut or self.launching():
            refuse("plugins-busy")
        if touches and name and self._hub.building(name):
            refuse("plugins-busy")
        if name and self._hub.uses_plugin(name):
            refuse("in-use")
        if name and self._hub.instruments_uses_plugin(name):
            refuse("in-use")

    def _needed(self, name: str) -> str:
        """Why the loaded plugin `name` may not be dropped or replaced now: a code, or ""."""
        hub = self._hub
        if (
            hub.uses_plugin(name)
            or hub.instruments_uses_plugin(name)
            or self.analysing(name)
        ):
            return "in-use"
        # instruments opening or closing, or an entry on its way into the queue: who they use
        # is unknown
        instruments = self._instruments
        if instruments.opening or instruments.closing or hub.lining_up:
            return "plugins-busy"
        return ""

    def _free_to_drop(self, name: str, touches: bool = False) -> None:
        """`_free`, and nothing keeps the plugin `name` loaded."""
        self._free(name, touches)
        if code := self._needed(name):
            refuse(code)

    def _name_at(self, path: str) -> str:
        """The plugin's name at `path`, or what the core reads from the folder."""
        item = self._item_at(path)
        return item["name"] if item is not None else Path(path).name

    def _record(self, path: str, kind: str) -> Source:
        """The record of `path`, or a stand-in of `kind` that the core refuses (not on record)."""
        where = resolved(Path(path))
        for record in sources.read(self._context.folders.settings):
            if resolved(record.path) == where:
                return record
        return Source(kind, Path(path))

    # --- a new plugin -------------------------------------------------------------------

    def _own_folder(self) -> Path:
        return self._context.folders.settings / "plugins"

    @action("nameProblem", str, result="QVariantMap", nothing={})
    def nameProblem(self, name: str) -> dict[str, Any]:
        """Asked at each key, so of the list as it is."""
        taken = [item["name"] for item in self.items]
        return said(making.check_name(name, self._own_folder(), taken))

    @action("folderFor", str, result=str, nothing="")
    def folderFor(self, name: str) -> str:
        slug = making.plugin_name(name)
        return str(self._own_folder() / slug) if slug else ""

    @action("create", str, str)
    def create(self, example: str, name: str) -> None:
        """Make `name` from `example` in the user's plugins folder. A job of its own: it waits
        behind no install or update, and is not the one `busy` speaks of."""
        self.message = {}
        if self._shut or self.creating:
            refuse("plugins-busy")
        parent, taken = self._own_folder(), [item["name"] for item in self.items]
        # here, not in the job: the record has no lock
        if making.check_name(name, parent, taken) is None:
            folder = parent / making.plugin_name(name)
            self._still_needed(folder)
            sources.drop_dead(self._context.folders.settings, folder)
            self._drop_gone(folder)

        def work() -> Path:
            with contextlib.suppress(OSError):  # `create` says what is wrong with it
                parent.mkdir(parents=True, exist_ok=True)
            return making.create(example, name, parent, taken=taken)

        def done(folder: Path) -> None:
            self.creating = False
            self._changed("create", str(resolved(folder)))

        def failed(error: BaseException) -> None:
            self.creating = False
            raise error

        self.creating = True
        self.launch("create", work, done, failed)

    # --- changes made on the spot -------------------------------------------------------

    @action("addFolder", str)
    def addFolder(self, path: str) -> None:
        """Use the plugin in `path` where it is (the folder is never copied or changed)."""
        self.message = {}
        self._free()
        source = sources.add_folder(self._context.folders.settings, Path(path))
        self._changed("addFolder", str(source.path))

    @action("forget", str)
    def forget(self, path: str) -> None:
        """Drop a folder plugin from the list; the folder is left as it is."""
        self.message = {}
        self._free_to_drop(self._name_at(path))
        if not self._stranded(path):
            sources.forget(
                self._context.folders.settings,
                self._record(path, "folder"),
                shipped=shipped_plugins(),
            )
        self._drop(path)
        self._updates.pop(str(Path(path)), None)
        self._changed("forget", path)

    @action("remove", str)
    def remove(self, path: str) -> None:
        """Move a Git plugin's clone, or a plugin of the user's plugins folder, to the trash and
        drop it from the list, in a job. Whether it is in use is asked again, in the job, right
        before the folder moves."""
        self.message = {}
        item = self._item_at(path)
        if item is None:  # only what is listed goes to the trash
            refuse("not-found", what="plugin")
        # as listed: a link is another folder once it is gone
        name, folder = item["name"], item["path"]
        self._free_to_drop(name, touches=True)
        settings = self._context.folders.settings
        record, shipped = self._record(path, "git"), shipped_plugins()

        def work() -> Problem | None:
            try:
                sources.remove(
                    settings,
                    record,
                    trash.move_to_trash,  # looked up at call time: tests replace it
                    # the loaded name: an author's manifest may say another by now
                    in_use=lambda _: bool(self._needed(name)),
                    shipped=shipped,
                )
            except OSError as error:  # only the record's write, the folder being gone
                return Problem(
                    "list-not-saved", {"detail": error.strerror or str(error)}
                )

        def done(unsaved: Problem | None) -> None:
            self._drop(folder)
            self._updates.pop(folder, None)
            self._failed.pop(folder, None)
            if unsaved is not None:
                self._reload(changed=True)
                raise Refused(unsaved)
            self._changed("remove", folder)

        self._start("remove", folder, work, done, name)

    @action("hide", str, bool)
    def hide(self, path: str, hidden: bool) -> None:
        """Hide the plugin at `path` from the offers, or show it again."""
        self.message = {}
        item = self._item_at(path)
        if item is None:
            refuse("not-found", what="plugin")
        self._free(item["name"])
        if not hidden and item["name"] in self._names_held(item["path"]):
            refuse("plugin-name-taken", name=item["name"])
        sources.hide(self._context.folders.settings, Path(item["path"]), hidden)
        self._changed("hide", path)

    @action("showFolder", str)
    def showFolder(self, path: str) -> None:
        """Show the plugin's folder in the file manager (a path not listed: `not-found`)."""
        self.message = {}
        from nanoapp.bridges import settings  # looked up at call time: tests replace it

        item = self._item_at(path)
        if item is None:
            refuse("not-found", what="plugin")
        if not settings.open_folder(Path(item["path"])):
            refuse("cannot-open", path=item["path"])
        self.done.emit("showFolder", item["path"])

    def _still_needed(self, folder: Path) -> None:
        """Refuse to make `folder` anew while the plugin loaded from it may not go. One that
        is there is not about to be made: its door says so itself."""
        shown = None if os.path.lexists(folder) else copies.shown(folder)
        if shown is None or shown.copy is None:
            return
        if code := self._needed(plugins.at(shown.copy.folder).name):
            refuse(code)

    def _drop_gone(self, folder: Path, made: bool = False) -> None:
        """What was read of a plugin that was at `folder` is nothing of what is made there."""
        if (made or not os.path.lexists(folder)) and copies.shown(folder):
            self._drop(str(folder))

    def _stranded(self, path: str) -> bool:
        """A loaded plugin, listed though no record and nothing in the plugins folder leads to
        it any more: its copy is all there is to drop."""
        shown = copies.shown(Path(path))
        return (
            shown is not None
            and shown.copy is not None
            and self._record(path, "").kind == ""
            and resolved(Path(path)).parent != resolved(self._own_folder())
            and not sources.entries_to(self._context.folders.settings, Path(path))
        )

    def _drop(self, path: str) -> None:
        """Removed or forgotten: added again, it is read anew, and its forms are made anew."""
        if self._authors is not None:
            self._authors.forget(path)
        self.replaced.emit(path)

    # --- jobs ---------------------------------------------------------------------------

    @action("addGit", str, str)
    def addGit(self, url: str, ref: str) -> None:
        """Clone the repository at `url` (at the tag or branch `ref`, the newest tag when empty)
        into the user plugins folder, in a job. A failure leaves nothing behind."""
        self.message = {}
        url, ref = url.strip(), ref.strip()
        if not url:
            refuse("empty-address")
        self._free()
        settings, git = self._context.folders.settings, self.git

        taken = self._names_held()

        def work() -> Any:
            return sources.add_git(
                settings,
                url,
                ref,
                git=git,
                timeout=GIT_TIMEOUT,
                taken=taken,
                claim=self._still_needed,
            )

        def done(source: Source) -> None:
            self._drop_gone(source.path, made=True)
            self._changed("addGit", str(source.path))

        self._start("addGit", "", work, done)

    @action("browse")
    def browse(self) -> None:
        """Read the plugin index (GitHub at most once a day, else the cached copy, else the
        release's), in a job; `index` holds it, saying where it came from."""
        self.message = {}
        self._free()
        cache = self._context.folders.settings / INDEX_CACHE
        fetch, today = self.fetch_index, self.today()

        def work() -> Any:
            return plugin_index.load(cache, shipped_index(), today=today, fetch=fetch)

        def done(listing: plugin_index.Listing) -> None:
            self._listing = listing
            self._reload()

        self._start("browse", "", work, done)

    @action("install", str)
    def install(self, entry: str) -> None:
        """Add the index's entry `entry` from its Git address, newest tag: `addGit`'s own job.
        An entry the list does not offer to install (installed, built in, needing a newer app)
        is `not-found`."""
        offered = next(
            (
                one
                for one in self.index.get("entries", [])
                if one["id"] == entry and one["state"] == "install"
            ),
            None,
        )
        if offered is None:
            self.message = {}
            refuse("not-found", what="plugin")
        self.addGit(offered["git"], "")

    @action("update", str)
    def update(self, path: str) -> None:
        """Put a Git plugin's newest tag (or its branch's head) in the place of its folder,
        which goes to the trash, and build its environment, in a job."""
        self.message = {}
        item = self._item_at(path)
        name = item["name"] if item is not None else Path(path).name
        self._free_to_drop(name, touches=True)
        settings, git = self._context.folders.settings, self.git
        source = self._record(path, "git")
        shipped = shipped_plugins()
        folder = Path(item["path"] if item is not None else path)
        stop, tell = self._stop, self.reporter(str(folder))

        taken = self._names_held(path)

        def work() -> Any:
            sources.update(
                settings,
                source,
                trash.move_to_trash,  # looked up at call time: tests replace it
                git=git,
                timeout=GIT_TIMEOUT,
                in_use=lambda plugin: bool(self._needed(plugin)),
                shipped=shipped,
                taken=taken,
            )
            try:
                environments.ensure(name, folder, stop=stop, progress=tell)
            except environments.EnvironmentProblem as problem:
                return problem  # the update worked; the environment says why not
            return None

        def done(problem: environments.EnvironmentProblem | None) -> None:
            self._updates.pop(str(folder), None)
            self._failed.pop(str(folder), None)
            self.replaced.emit(str(folder))  # also when the new code cannot be prepared
            if self._instruments.active:
                self._stale.add(str(folder))
            if problem is None:
                self._changed("update", str(folder))
                return
            failure = environment_problem(problem)
            self._failed[str(folder)] = failure
            self._reload(changed=True)  # updated, but not done: no "done" to word
            self.refusedProblem.emit("prepare", said(failure))

        self._preparing.add(str(folder))
        self._start("update", str(folder), work, done, name)
        self._reload()

    @action("prepare", str)
    def prepare(self, path: str) -> None:
        """Build the plugin's environment again (nothing is done when it is up to date), in a job."""
        self.message = {}
        item = self._item_at(path)
        if item is None:
            refuse("not-found", what="plugin")
        # an author's plugin is prepared by reading it, never built in its own folder
        read = item["again"] or (item["author"] and not item["problem"])
        if read and self._authors is not None:
            self._authors.read(item["path"])
            self._reload()
            return
        if item["problem"]:  # it cannot be used: the plugin's own problem is the answer
            raise Refused(Problem.from_json(item["problem"]))
        self._free(item["name"], touches=True)
        name, folder, stop = item["name"], Path(item["path"]), self._stop
        self._failed.pop(item["path"], None)
        self._preparing.add(item["path"])
        self._start(
            "prepare",
            item["path"],
            lambda: environments.ensure(
                name, folder, stop=stop, progress=self.reporter(item["path"])
            ),
            lambda _: self._changed("prepare", item["path"], reread=False),
            name,
        )
        self._reload()

    @action("checkUpdates")
    def checkUpdates(self) -> None:
        """Ask each Git plugin's repository for its newest tag, in a job; `updateTo` says which
        is newer than the installed one. Never done by itself."""
        self.message = {}
        self._free()
        settings, git = self._context.folders.settings, self.git

        def done(answer: tuple[dict[str, str], list[Problem]]) -> None:
            found, problems = answer
            self._updates = found
            self._reload()
            if problems:
                raise Refused(problems[0])
            self.done.emit("checkUpdates", str(len(found)))

        self._start("checkUpdates", "", lambda: _newer_tags(settings, git), done)

    def _start(
        self,
        kind: str,
        path: str,
        work: Callable[[], Any],
        done: Callable[[Any], None],
        changing: str = "",
    ) -> None:
        """Start a job; `changing` is the plugin it changes, kept away meanwhile."""
        if changing:
            self._changing = changing
            self._hub.set_changing(changing, True)
        self.busy = True

        def ended() -> bool:
            self._unchanging()
            self.busy = False
            self._preparing.discard(path)
            self.prepareProgress = {
                key: one for key, one in self.prepareProgress.items() if key != path
            }
            return not self._shut

        def landed(outcome: Any) -> None:
            if ended():
                done(outcome)

        def failed(error: BaseException) -> None:
            if ended():
                self._job_failed(kind, path, error)

        self.launch(kind, work, landed, failed)

    def _unchanging(self) -> None:
        if self._changing:
            self._hub.set_changing(self._changing, False)
        self._changing = ""

    def _job_failed(self, kind: str, path: str, error: BaseException) -> None:
        try:
            if isinstance(error, SourceError) and error.code == "in-use":
                # the job asked again whether a run uses the plugin: the code, not the core's words
                refuse("in-use")
            if isinstance(error, environments.EnvironmentProblem):
                failure = environment_problem(error)
                if error.cause != "cancelled":
                    self._failed[path] = failure
                raise Refused(failure)
            raise error
        finally:
            if kind in ("update", "prepare"):
                self._reload()

    def _changed(self, name: str, detail: str, reread: bool = True) -> None:
        """A plugin was added, changed or dropped: read the list (and, with `reread`, the instruments'
        offers), tell."""
        self._reload(changed=reread)
        self.done.emit(name, detail)

    def on_progress(self, key: str, event: Any) -> None:
        if key in self._preparing:  # not a late word of a build that is over
            self.prepareProgress = {**self.prepareProgress, key: progress_map(event)}

    # --- end ----------------------------------------------------------------------------

    def shutdown(self) -> None:
        """Stop the build and wait for the job (the app is quitting)."""
        self._shut = True
        self._follow.stop()
        self._stop.set()
        self._unchanging()
        if self.join_launches(JOIN_WAIT):
            log.error("A plugins job did not end in %s seconds", JOIN_WAIT)
        self.drop_launches()
        self.busy = False

    def release(self) -> None:
        """Cut what the bridge keeps, after `shutdown()` (see `Running.close`)."""
        self._shut = True
        self.drop_launches()
        if self._experiments is not None:
            try:
                self._experiments.done.disconnect(self._experiments_done)
            except RuntimeError, TypeError:
                pass  # already gone
        self._experiments = None
        self.items = []
        self.index = {}


def _newer_tags(settings: Path, git: str) -> tuple[dict[str, str], list[Problem]]:
    """For each Git plugin that follows the newest tag: `{folder: a tag newer than its own}`, and
    `(code, detail)` for each repository that could not be asked. Runs on a job's thread."""
    found: dict[str, str] = {}
    problems: list[Problem] = []
    for source in sources.read(settings):
        if source.kind != "git" or source.ref or not source.path.is_dir():
            continue  # a pinned tag or branch stays where it is
        try:
            listing = git_command(
                git,
                ["ls-remote", "--tags", "--refs", "--", source.url or "origin"],
                source.path,
                GIT_TIMEOUT,
            )
            tags = [
                line.partition("refs/tags/")[2].strip()
                for line in listing.splitlines()
                if "refs/tags/" in line
            ]
            newest = newest_tag(tags)
            try:
                own = git_command(
                    git, ["describe", "--tags", "--abbrev=0"], source.path, GIT_TIMEOUT
                ).strip()
            except SourceError:
                own = ""  # no tag reaches what is checked out
        except SourceError as error:
            problems.append(source_problem(error))
            continue
        if newest and (sources.tag_key(newest) or ()) > (sources.tag_key(own) or ()):
            found[str(source.path)] = newest
    return found, problems
