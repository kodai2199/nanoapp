"""The Plugins bridge: where plugins come from, and what the user can do to each (M7 step 6a).

It holds no visible text: a refusal or a failure is a code and a detail (`message`, `failed`), what
worked is `done(action, detail)`; the screen words them. The sources (`<settings>/plugins.toml`),
Git, the plugin's manifest and its environment are the core's (`nanoapp_core.sources`, `plugins`,
`environments`); this bridge lists them, asks the bench whether a run uses the plugin, runs what is
slow (Git, an environment) off the GUI thread, one job at a time, and tells the Experiments bridge
to read the plugins again after a change.
"""

from __future__ import annotations

import functools
import logging
import os
import re
import shutil
import stat
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

from nanoapp_core import environments, plugins, sources
from nanoapp_core.settings import plugin_folders
from nanoapp_core.sources import Source, SourceError, git_command
from PySide6.QtCore import Property, QObject, Signal, Slot

from nanoapp._shipped import shipped_plugins
from nanoapp.bridges import trash
from nanoapp.bridges._hub import Feed, Job, launch, release_feed
from nanoapp.bridges.base import Bridge, guarded
from nanoapp.bridges.bench import Bench
from nanoapp.bridges.context import AppContext
from nanoapp.bridges.experiments import Experiments

log = logging.getLogger("nanoapp.plugins")

JOIN_WAIT = 5.0  # seconds closing the app waits for a job
GIT_TIMEOUT = 120.0  # seconds one Git command may take (the core's own limit)


def clear_incoming(settings: Path) -> None:
    """Remove what an add that never ended left in `<settings>/plugins/.incoming`, where the core
    clones first (a half-made clone is never on record). Only that folder is touched."""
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

        shutil.rmtree(incoming, onexc=writable)
    except OSError:
        log.exception("The leftovers of an unfinished add were not removed")


def _one_line(text: object) -> str:
    return " ".join(str(text).split())


def _label(name: str) -> str:
    """A plugin's name as words: separators become spaces, the first letter a capital."""
    words = re.sub(r"[-_]+", " ", name).strip()
    return words[:1].upper() + words[1:]


def _resolved(path: Path) -> Path:
    try:
        return Path(path).resolve()
    except OSError:
        return Path(path)


def _version_key(tag: str) -> tuple[int, ...]:
    """The numbers in a tag ("v1.10.2" is (1, 10, 2)); empty for a tag with none."""
    return tuple(int(part) for part in re.findall(r"\d+", tag))


def newest_tag(tags: list[str]) -> str:
    """The highest of `tags` by its numbers ("" for none that has one)."""
    numbered = [tag for tag in tags if _version_key(tag)]
    return max(numbered, key=lambda tag: (_version_key(tag), tag), default="")


def _acting(action: str) -> Callable:
    """Wrap a slot: the last message is cleared, a refusal of the core (`SourceError`) or an
    environment's (`EnvironmentProblem`) is `failed`, nothing else leaves it."""

    def wrap(slot: Callable) -> Callable:
        @functools.wraps(slot)
        def run(self: Plugins, *args: Any) -> Any:
            self._begin(action)
            try:
                return slot(self, *args)
            except SourceError as error:
                self._fail(error.code, error.detail)
            except environments.EnvironmentProblem as error:
                self._fail(error.cause, _one_line(error))
            except Exception as error:
                log.exception("Plugins.%s failed", action)
                self._fail("internal", _one_line(error))
            return None

        return run

    return wrap


class Plugins(Bridge):
    """The plugins the app finds, and what can be done to them.

    `items`: a map per plugin, sorted by `label`: name, label, version, `sourceKind`
    ("shipped", "checkout", "folder", "git" or "user": <settings>/plugins by hand), path, url and
    ref (Git), hidden, systems, `problem` (the manifest's, "" for none), `env` ("ready",
    "to-prepare", "failed" or "preparing"), `envDetail` (why it failed) and `updateTo` (a newer
    tag of a Git plugin, "" for none; only `checkUpdates` fills it). `busy` is true while a job
    runs (Git, an environment); `message` is the last refusal or failure, `{action, code, detail}`
    (an empty map for none).

    Slots: `addFolder(path)`, `addGit(url, ref)`, `update(path)`, `remove(path)` (a Git plugin, to
    the trash), `forget(path)` (a folder plugin; the folder is never touched), `hide(path, hidden)`,
    `prepare(path)`, `showFolder(path)`, `refresh()` and `checkUpdates()`. A slot that did what it
    was asked emits `done(action, detail)`; one that could not emits `failed(code, detail)` (the
    core's `no-manifest`, `bad-manifest`, `exists`, `not-found`, `git-missing`, `git-failed`,
    `not-git`, `not-folder`, `trash-failed`, `shipped`, the environment's `uv-missing`,
    `lock-outdated`, `lock-missing`, `build-failed`, and `busy`, `in-use`, `unreadable`,
    `invalid`, `not-writable`, `os-error`, `internal`). Everything that changes a plugin is
    refused with `in-use` while a run or a queued entry uses it, and with `busy` while a job runs.
    """

    itemsChanged = Signal()
    busyChanged = Signal()
    messageChanged = Signal()
    done = Signal(str, str)  # action, detail

    def __init__(
        self,
        context: AppContext,
        bench: Bench,
        experiments: Experiments,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(context, parent)
        self._hub = bench.hub
        self._experiments: Experiments | None = experiments
        self._items: list[dict[str, Any]] = []
        self._busy = False
        self._message: dict[str, str] = {}
        self._action = ""
        self._updates: dict[str, str] = {}  # plugin folder -> a newer tag
        self._failed: dict[str, str] = {}  # plugin folder -> why its environment failed
        self._preparing: set[str] = set()  # plugin folders
        self._job: Job | None = None
        self._changing = ""  # the plugin the job out changes, told to the hub
        self._changed_name = ""  # the one the job that ended changed
        self._stop = threading.Event()
        self._shut = False
        self.git = "git"  # the program Git runs through; tests replace it
        self._feed = Feed(self._on_job, self)
        clear_incoming(context.folders.settings)  # an add that was cut short by a quit
        if experiments is not None:
            experiments.done.connect(self._experiments_done)
        self._reload()

    items = Property("QVariantList", lambda self: self._items, notify=itemsChanged)
    busy = Property(bool, lambda self: self._busy, notify=busyChanged)
    message = Property("QVariantMap", lambda self: self._message, notify=messageChanged)

    # --- what is listed -----------------------------------------------------------------

    def _read(self) -> list[dict[str, Any]]:
        settings = self._context.folders.settings
        shipped = shipped_plugins()
        folders = plugin_folders(
            settings, self._context.app_root, shipped=shipped, include_hidden=True
        )
        records = [
            (_resolved(record.path), record) for record in sources.read(settings)
        ]
        found = [self._item(p, records, shipped) for p in plugins.find(folders)]
        found.sort(key=lambda item: (item["label"].casefold(), item["path"]))
        return found

    def _item(
        self,
        plugin: plugins.Plugin,
        records: list[tuple[Path, Source]],
        shipped: Path | None,
    ) -> dict[str, Any]:
        folder = _resolved(plugin.folder)
        path = str(plugin.folder)
        record = next((r for where, r in records if where == folder), None)
        if record is not None and record.kind in ("folder", "git"):
            kind = record.kind
        else:
            kind = self._kind_of(folder, shipped)
        if path in self._preparing:
            env, detail = "preparing", ""
        elif self._is_ready(plugin):
            env, detail = "ready", ""
        elif path in self._failed:
            env, detail = "failed", self._failed[path]
        else:
            env, detail = "to-prepare", ""
        return {
            "name": plugin.name,
            "label": _label(plugin.name),
            "version": plugin.version,
            "sourceKind": kind,
            "path": path,
            "url": record.url if record is not None else "",
            "ref": record.ref if record is not None else "",
            "hidden": bool(record is not None and record.hidden),
            "systems": list(plugin.systems),
            "problem": plugin.problem or "",
            "env": env,
            "envDetail": detail,
            "updateTo": self._updates.get(path, ""),
        }

    def _kind_of(self, folder: Path, shipped: Path | None) -> str:
        if shipped is not None and folder.is_relative_to(_resolved(shipped)):
            return "shipped"
        root = self._context.app_root
        if root is not None and folder.is_relative_to(_resolved(root / "plugins")):
            return "checkout"
        if folder.is_relative_to(_resolved(self._context.folders.settings / "plugins")):
            return "user"
        return "folder"

    @staticmethod
    def _is_ready(plugin: plugins.Plugin) -> bool:
        try:
            return environments.is_ready(plugin.name, plugin.folder)
        except OSError:
            return False

    def _reload(self, changed: bool = False) -> None:
        """Read the list again; `changed`: a plugin was changed, so the bench's offers are read
        again too (and the run control made for the new folders when they differ)."""
        items = self._read()
        if changed or items != self._items:
            self._items = items
            self.itemsChanged.emit()
        if changed:
            self._hub.reread_plugins()
            if self._experiments is not None:
                self._experiments.reload()

    @Slot()
    @_acting("refresh")
    @guarded()
    def refresh(self) -> None:
        """Read the sources and the plugins' states again."""
        self._reload()

    def _experiments_done(self, action: str, detail: str) -> None:
        """The Experiments bridge built an environment: its state shows here too."""
        if action == "prepare" and not self._shut:
            self._reload()

    def _item_at(self, path: str) -> dict[str, Any] | None:
        where = _resolved(Path(path))
        return next(
            (item for item in self._items if _resolved(Path(item["path"])) == where),
            None,
        )

    # --- messages -----------------------------------------------------------------------

    def _begin(self, action: str) -> None:
        self._action = action
        if self._message:
            self._message = {}
            self.messageChanged.emit()

    def _fail(self, code: str, detail: str = "") -> None:
        self._message = {"action": self._action, "code": code, "detail": detail}
        self.messageChanged.emit()
        super()._fail(code, detail)

    def _done(self, detail: str = "") -> None:
        self.done.emit(self._action, detail)

    # --- refusals -----------------------------------------------------------------------

    def _refused(self, name: str = "", touches: bool = False) -> bool:
        """True (and failed) while a job runs, while Experiments builds the environment of `name`
        (`touches`: the slot changes its files or environment), or while a run, a queued entry or
        the bench uses `name`."""
        if self._shut:
            self._fail("busy", "")
            return True
        if self._job is not None:
            self._fail("busy", "")
            return True
        if touches and name and self._hub.building(name):
            self._fail("busy", name)
            return True
        if name and self._hub.uses_plugin(name):
            self._fail("in-use", name)
            return True
        if name and self._hub.bench_uses_plugin(name):
            self._fail("in-use", f"bench:{name}")
            return True
        return False

    def _name_at(self, path: str) -> str:
        """The plugin's name at `path`, or what the core reads from the folder."""
        item = self._item_at(path)
        return item["name"] if item is not None else Path(path).name

    def _record(self, path: str, kind: str) -> Source:
        """The record of `path`, or a stand-in of `kind` the core refuses (not on record)."""
        where = _resolved(Path(path))
        for record in sources.read(self._context.folders.settings):
            if _resolved(record.path) == where:
                return record
        return Source(kind, Path(path))

    # --- changes made on the spot -------------------------------------------------------

    @Slot(str)
    @_acting("addFolder")
    @guarded()
    def addFolder(self, path: str) -> None:
        """Use the plugin in `path` where it is (the folder is never copied or changed)."""
        if self._refused():
            return
        source = sources.add_folder(self._context.folders.settings, Path(path))
        self._changed("addFolder", str(source.path))

    @Slot(str)
    @_acting("forget")
    @guarded()
    def forget(self, path: str) -> None:
        """Drop a folder plugin from the list; its folder is left as it is."""
        if self._refused(self._name_at(path)):
            return
        sources.forget(
            self._context.folders.settings,
            self._record(path, "folder"),
            shipped=shipped_plugins(),
        )
        self._updates.pop(str(Path(path)), None)
        self._changed("forget", path)

    @Slot(str)
    @_acting("remove")
    @guarded()
    def remove(self, path: str) -> None:
        """Move a Git plugin's clone to the trash and drop it from the list, in a job. Whether a
        run or the bench uses it is asked again, in the job, right before the folder moves."""
        name = self._name_at(path)
        if self._refused(name, touches=True):
            return
        settings, hub = self._context.folders.settings, self._hub
        record, shipped = self._record(path, "git"), shipped_plugins()
        folder = str(Path(path))

        def work() -> Any:
            sources.remove(
                settings,
                record,
                trash.move_to_trash,  # looked up at call time: tests replace it
                in_use=lambda plugin: (
                    hub.uses_plugin(plugin) or hub.bench_uses_plugin(plugin)
                ),
                shipped=shipped,
            )

        self._launch("remove", folder, work, name)

    @Slot(str, bool)
    @_acting("hide")
    @guarded()
    def hide(self, path: str, hidden: bool) -> None:
        """Hide the plugin at `path` from the offers, or show it again."""
        item = self._item_at(path)
        if item is None:
            self._fail("not-found", path)
            return
        if self._refused(item["name"]):
            return
        sources.hide(self._context.folders.settings, Path(item["path"]), hidden)
        self._changed("hide", path)

    @Slot(str)
    @_acting("showFolder")
    @guarded()
    def showFolder(self, path: str) -> None:
        """Show the plugin's folder in the file manager (a path not listed: `not-found`)."""
        from nanoapp.bridges import settings  # looked up at call time: tests replace it

        item = self._item_at(path)
        if item is None:
            self._fail("not-found", path)
        elif settings.open_folder(Path(item["path"])):
            self._done(item["path"])
        else:
            self._fail("os-error", item["path"])

    # --- jobs ---------------------------------------------------------------------------

    @Slot(str, str)
    @_acting("addGit")
    @guarded()
    def addGit(self, url: str, ref: str) -> None:
        """Clone the repository at `url` (at the tag or branch `ref`, newest tag when empty)
        into the user plugins folder, in a job. Nothing is left behind when it fails."""
        url, ref = url.strip(), ref.strip()
        if not url:
            self._fail("invalid", url)
            return
        if self._refused():
            return
        settings, git = self._context.folders.settings, self.git

        def work() -> Any:
            return sources.add_git(settings, url, ref, git=git, timeout=GIT_TIMEOUT)

        self._launch("addGit", "", work)

    @Slot(str)
    @_acting("update")
    @guarded()
    def update(self, path: str) -> None:
        """Fetch a Git plugin and check out its newest tag (or its branch's head), then build its
        environment again, in a job. When Git fails the previous commit is checked out again."""
        item = self._item_at(path)
        name = item["name"] if item is not None else Path(path).name
        if self._refused(name, touches=True):
            return
        settings, git = self._context.folders.settings, self.git
        source = self._record(path, "git")
        shipped = shipped_plugins()
        folder = Path(item["path"] if item is not None else path)
        stop = self._stop

        def work() -> Any:
            sources.update(
                settings, source, git=git, timeout=GIT_TIMEOUT, shipped=shipped
            )
            try:
                environments.ensure(name, folder, stop=stop)
            except environments.EnvironmentProblem as problem:
                return problem  # the update worked; the environment says why not
            return None

        self._preparing.add(str(folder))
        self._launch("update", str(folder), work, name)
        self._reload()

    @Slot(str)
    @_acting("prepare")
    @guarded()
    def prepare(self, path: str) -> None:
        """Build the plugin's environment again (nothing is done when it is up to date), in a job."""
        item = self._item_at(path)
        if item is None:
            self._fail("not-found", path)
            return
        if item["problem"]:
            self._fail("unreadable", item["problem"])
            return
        if self._refused(item["name"], touches=True):
            return
        name, folder, stop = item["name"], Path(item["path"]), self._stop
        self._failed.pop(item["path"], None)
        self._preparing.add(item["path"])
        self._launch(
            "prepare",
            item["path"],
            lambda: environments.ensure(name, folder, stop=stop),
            name,
        )
        self._reload()

    @Slot()
    @_acting("checkUpdates")
    @guarded()
    def checkUpdates(self) -> None:
        """Ask each Git plugin's repository for its newest tag, in a job; `updateTo` says which
        are newer than what is installed. Never done by itself."""
        if self._refused():
            return
        settings, git = self._context.folders.settings, self.git
        self._launch("checkUpdates", "", lambda: _newer_tags(settings, git))

    def _launch(
        self, kind: str, key: object, work: Callable[[], Any], changing: str = ""
    ) -> None:
        """Start the job; `changing` is the plugin it changes, kept away from runs meanwhile."""
        if changing:
            self._changing = changing
            self._hub.set_changing(changing, True)
        self._job = launch(self._feed, kind, key, work)
        self._set_busy(True)

    def _unchanging(self) -> None:
        if self._changing:
            self._hub.set_changing(self._changing, False)
            self._changed_name, self._changing = self._changing, ""

    def _set_busy(self, busy: bool) -> None:
        if busy != self._busy:
            self._busy = busy
            self.busyChanged.emit()

    def _on_job(self, job: Job) -> None:
        """A job ended, on the GUI thread."""
        if job is not self._job:
            return
        self._job = None
        self._unchanging()
        self._set_busy(False)
        if self._shut:
            return
        self._action = job.kind
        self._preparing.discard(str(job.key))
        error = job.error
        if job.kind == "addGit":
            self._added(job)
        elif job.kind == "checkUpdates":
            self._checked(job)
        elif error is not None:
            self._job_failed(job, error)
        else:
            self._job_done(job)

    def _added(self, job: Job) -> None:
        if job.error is not None:
            self._job_failed(job, job.error)
            return
        self._changed("addGit", str(job.outcome.path))

    def _job_done(self, job: Job) -> None:
        path = str(job.key)
        if job.kind == "remove":
            self._updates.pop(path, None)
            self._failed.pop(path, None)
        if job.kind == "update":
            self._updates.pop(path, None)
            self._failed.pop(path, None)
            problem = job.outcome
            if isinstance(problem, environments.EnvironmentProblem):
                self._failed[path] = _one_line(problem)
                self._reload(changed=True)  # updated, but not done: no "done" to word
                self._action = "prepare"
                self._fail(problem.cause, _one_line(problem))
                return
        self._changed(job.kind, path, reread=job.kind != "prepare")

    def _job_failed(self, job: Job, error: BaseException) -> None:
        path = str(job.key)
        if isinstance(error, SourceError):
            # the job asked again whether a run uses the plugin: the code, not the core's words
            detail = self._changed_name if error.code == "in-use" else error.detail
            self._fail(error.code, detail)
        elif isinstance(error, environments.EnvironmentProblem):
            if error.cause != "cancelled":
                self._failed[path] = _one_line(error)
            self._fail(error.cause, _one_line(error))
        else:
            log.error("The plugin job %s failed: %s", job.kind, error)
            self._fail("internal", _one_line(error))
        if job.kind in ("update", "prepare"):
            self._reload()

    def _checked(self, job: Job) -> None:
        if job.error is not None:
            self._job_failed(job, job.error)
            return
        found, problems = job.outcome
        self._updates = found
        self._reload()
        if problems:
            self._fail(*problems[0])
        else:
            self._done(str(len(found)))

    def _changed(self, action: str, detail: str, reread: bool = True) -> None:
        """A plugin was added, changed or dropped: read the list (and, with `reread`, the bench's
        offers), tell."""
        self._reload(changed=reread)
        self._action = action
        self._done(detail)

    # --- end ----------------------------------------------------------------------------

    def shutdown(self) -> None:
        """Stop a build and wait for the job (the app is quitting)."""
        self._shut = True
        self._stop.set()
        job = self._job
        self._unchanging()
        if job is not None:
            job.thread.join(JOIN_WAIT)
            if job.thread.is_alive():
                log.error(
                    "A plugins job (%s) did not end in %s seconds", job.kind, JOIN_WAIT
                )
        self._job = None

    def release(self) -> None:
        """Cut what the bridge keeps itself, after `shutdown()` (see `Running.close`)."""
        self._shut = True
        release_feed(self._feed)
        if self._experiments is not None:
            try:
                self._experiments.done.disconnect(self._experiments_done)
            except RuntimeError, TypeError:
                pass  # already gone
        self._experiments = None
        self._items = []


def _newer_tags(
    settings: Path, git: str
) -> tuple[dict[str, str], list[tuple[str, str]]]:
    """For each Git plugin that follows the newest tag: `{folder: a tag newer than its own}`, and
    `(code, detail)` for each repository that could not be asked. Runs on a job's thread."""
    found: dict[str, str] = {}
    problems: list[tuple[str, str]] = []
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
            problems.append((error.code, error.detail))
            continue
        if newest and _version_key(newest) > _version_key(own):
            found[str(source.path)] = newest
    return found, problems
