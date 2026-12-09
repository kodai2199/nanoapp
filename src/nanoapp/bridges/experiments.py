"""The Experiments bridge: what the open project's bench can run, and what is in the way of each."""

from __future__ import annotations

import functools
import logging
import re
import threading
import time
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from nanoapp_core import environments
from nanoapp_core.datafolder import last_values
from nanoapp_core.declared import sdk_kind_label
from nanoapp_core.experiments import Offer
from nanoapp_core.errors import Blocker
from nanoapp_core.names import plain_text
from nanoapp_core.settings import plugin_folders
from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot

from nanoapp._shipped import shipped_plugins
from nanoapp.bridges._hub import Feed, Job, launch, release_feed
from nanoapp.bridges._text import in_language
from nanoapp.bridges.base import Bridge
from nanoapp.bridges.bench import Bench
from nanoapp.bridges.context import AppContext
from nanoapp.bridges.finder import fold
from nanoapp.bridges.runs import _value_text
from nanoapp.bridges.shell import Shell

log = logging.getLogger("nanoapp.experiments")

REFRESH_MS = (
    300  # the offers are worked out at most this often (the bench changes all the time)
)
JOIN_WAIT = 5.0  # seconds a closing app waits for a job
_BLANKS = re.compile(r"\s+")
_PLUGIN_WORDS = re.compile(r"[\s\-_.]+")


def _one_line(text: object) -> str:
    return " ".join(str(text).split())


def _plain(value: object) -> Any:
    """A detail as QML takes it: tuples become lists, paths text."""
    if isinstance(value, (tuple, list)):
        return [_plain(item) for item in value]
    if isinstance(value, Path):
        return str(value)
    return value


def _kind_label(kind: str, language: str, labels: Mapping[str, Any] | None) -> str:
    """The words of a kind in the app's language: the SDK's label for a kind it ships, else
    the label a driver plugin declares (`labels`, from the core's offer), else the name."""
    return (
        in_language(sdk_kind_label(kind) or (labels or {}).get(kind), language) or kind
    )


def blocker_detail(
    blocker: Blocker, language: str = "en", labels: Mapping[str, Any] | None = None
) -> Any:
    """A blocker's detail as plain data; a `wrong-kind` one (role, found, wanted) names the
    kinds in words (`labels`: the offer's `kind_labels`)."""
    detail = _plain(blocker.detail)
    if blocker.code == "wrong-kind":
        detail = [
            detail[0],
            *(_kind_label(str(k), language, labels) for k in detail[1:]),
        ]
    return detail


def _blocker(
    blocker: Blocker, language: str = "en", labels: Mapping[str, Any] | None = None
) -> dict[str, Any]:
    return {"code": blocker.code, "detail": blocker_detail(blocker, language, labels)}


def _offer_map(
    offer: Offer, preparing: Mapping[str, float], language: str
) -> dict[str, Any]:
    """One offer as the screen reads it. `since` is when its plugin's environment began to build."""
    blockers = [_blocker(b, language, offer.kind_labels) for b in offer.blockers]
    building = offer.plugin in preparing
    return {
        "ref": offer.ref,
        "name": in_language(offer.name, language),
        "plugin": offer.plugin,
        "version": offer.version,
        "roles": [
            {
                "name": name,
                "kind": kind,
                "kindLabel": _kind_label(kind, language, offer.kind_labels),
            }
            for name, kind in offer.roles
        ],
        # the declared labels, for a run of this experiment opened in Runs
        "parameters": [
            {
                "name": str(p["name"]),
                "label": in_language(p.get("label"), language) or str(p["name"]),
            }
            for p in offer.parameters
            if "name" in p
        ],
        "canStart": not blockers and not offer.problem and not building,
        "blocker": blockers[0] if blockers else {},
        "blockers": blockers,
        "problem": offer.problem or "",
        "file": str(Path(offer.folder) / "pyproject.toml") if offer.problem else "",
        "preparing": building,
        "since": preparing.get(offer.plugin, 0.0) if building else 0.0,
    }


def _last_map(offer: Offer | None, last: Mapping | None) -> dict[str, Any]:
    """The values of the last used experiment's last run in the project, as the Runs list's
    `values` say them (`name`, `value`, `unit`) and the sample; {} for none. Files are left out."""
    if offer is None or last is None:
        return {}
    specs = {str(p["name"]): p for p in offer.parameters if "name" in p}
    shown = []
    for name, value in last["parameters"].items():
        spec = specs.get(name, {})
        if spec.get("type") == "file" or value is None:
            continue
        shown.append(
            {
                "name": name,
                "value": _value_text(value),
                "unit": str(spec.get("unit") or ""),
            }
        )
    return {"values": shown, "sample": str(last["sample"])}


def _words(text: str, split: re.Pattern[str] = _BLANKS) -> list[str]:
    """The words of `text`, case and accents ignored."""
    return [word for word in split.split(fold(text)) if word]


def _haystack(offer: Mapping[str, Any]) -> list[str]:
    """The words a filter looks in: the name's, the plugin's and, for a damaged plugin, the file's."""
    words = _words(str(offer["name"])) + _words(str(offer["plugin"]), _PLUGIN_WORDS)
    if offer["file"]:
        words += _words(Path(offer["file"]).name, _PLUGIN_WORDS)
    return words


def _read(
    control: Any, project_folder: Path | None, data_folder: Any
) -> tuple[list, str, dict[str, Mapping], Mapping | None]:
    """The offers, the experiment of the project's newest run, as a name ("" when none), the
    manifest block of each experiment that can be read (the form's roles, settings and groups)
    and the values of that experiment's last run (what its page starts from; None for none)."""
    offers = list(control.offers())
    newest = ""
    values = None
    if project_folder is not None:
        runs = data_folder.runs(project_folder, below=False)
        if runs:
            newest = plain_text(
                max(runs, key=lambda run: (run.started, run.folder.name)).experiment
            )
            values = last_values(project_folder, newest)
    declared: dict[str, Mapping] = {}
    ask = getattr(control, "declared", None)
    for offer in offers if ask is not None else ():
        block = None if offer.problem else ask(offer.ref)
        if block is not None:
            declared[offer.ref] = block
    return offers, newest, declared, values


def _safely(action: str) -> Callable:
    """Wrap a slot so nothing leaves it: a failure is `refused(action, "internal", text)`."""

    def wrap(slot: Callable) -> Callable:
        @functools.wraps(slot)
        def run(self: Experiments, *args: Any) -> Any:
            try:
                return slot(self, *args)
            except Exception as error:
                log.exception("Experiments.%s failed", action)
                self.refused.emit(action, "internal", _one_line(error))
            return None

        return run

    return wrap


class Experiments(Bridge):
    """The experiments of the open project.

    `shown` (the offers that match `filter`, in the same order: every word of the filter starts a word
    of an offer's name or plugin; all of them when it is blank),
    `offers` (maps: ref, name, plugin, version, roles, parameters (name, label), canStart, blocker, blockers, problem, file,
    preparing, since), `lastUsed` (the ref of the experiment of the project's newest run), `pluginFolders`
    and `loading`. `open(ref)` shows an experiment's page; `prepare(ref)` builds its plugin's
    environment. `refused(action, code, detail)` says why a slot did nothing (`not-found`,
    `unreadable`, an environment's `uv-missing`, `lock-outdated`, `lock-missing`, `build-failed`,
    `internal`); `done(action, detail)` that it did.
    """

    offersChanged = Signal()
    filterChanged = Signal()
    shownChanged = Signal()
    lastUsedChanged = Signal()
    lastValuesChanged = Signal()
    loadingChanged = Signal()
    refused = Signal(str, str, str)  # action, code, detail
    done = Signal(str, str)  # action, detail

    def __init__(
        self,
        context: AppContext,
        shell: Shell,
        bench: Bench,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(context, parent)
        self._shell = shell
        self._hub = bench.hub
        self._offers: list[dict[str, Any]] = []
        self._shown: list[dict[str, Any]] = []
        self._filter = ""
        self._found: dict[str, Offer] = {}
        self._declared: dict[str, Mapping] = {}
        self._last_used = ""
        self._last_read: Mapping | None = None
        self._last_values: dict[str, Any] = {}
        self._loading = False
        self._preparing: dict[str, float] = {}
        self._stops: dict[str, threading.Event] = {}
        self._token = 0
        self._running = False  # a job reads the offers
        self._again = False  # the offers changed again meanwhile
        self._listed = False  # the offers of this control were read once
        self._jobs: set[Job] = set()
        self._shut = False
        # Set by the Run bridge: called with the offer that `open` chose.
        self.on_open: Callable[[Offer], None] | None = None
        # Set by the Run bridge: called when a read of the offers ends, changed or not.
        self.on_listed: Callable[[], None] | None = None
        self.clock: Callable[[], float] = time.time
        self._feed = Feed(self._on_job, self)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(REFRESH_MS)
        self._timer.timeout.connect(self._recompute)
        self._hub.subscribe(self._control_moved)
        bench.rolesChanged.connect(self.refresh)
        bench.instrumentsChanged.connect(self.refresh)
        bench.zeroingChanged.connect(self.refresh)
        bench.notSafeChanged.connect(self.refresh)
        bench.readyChanged.connect(self.refresh)
        shell.projectChanged.connect(self._control_moved)
        shell.projectChanged.connect(self._clear_filter)

    # Properties.

    offers = Property("QVariantList", lambda self: self._offers, notify=offersChanged)
    shown = Property("QVariantList", lambda self: self._shown, notify=shownChanged)
    lastUsed = Property(str, lambda self: self._last_used, notify=lastUsedChanged)
    lastValues = Property(
        "QVariantMap", lambda self: self._last_values, notify=lastValuesChanged
    )
    loading = Property(bool, lambda self: self._loading, notify=loadingChanged)
    pluginFolders = Property(
        "QVariantList", lambda self: self._plugin_places(), constant=True
    )

    def _get_filter(self) -> str:
        return self._filter

    def _set_filter(self, text: str) -> None:
        if text != self._filter:
            self._filter = text
            self._apply_filter()
            self.filterChanged.emit()

    filter = Property(str, _get_filter, _set_filter, notify=filterChanged)

    def _clear_filter(self) -> None:
        self._set_filter("")

    def _apply_filter(self) -> None:
        """Keep the offers in which every word of the filter starts a word."""
        words = _words(self._filter)
        if words:
            shown = [
                offer
                for offer in self._offers
                if all(
                    any(one.startswith(word) for one in _haystack(offer))
                    for word in words
                )
            ]
        else:
            shown = list(self._offers)
        if shown != self._shown:
            self._shown = shown
            self.shownChanged.emit()

    def _plugin_places(self) -> list[str]:
        folders = plugin_folders(
            self._context.folders.settings,
            self._context.app_root,
            shipped=shipped_plugins(),
            include_hidden=True,  # places to show the user, not what is read
        )
        return [str(folder) for folder in folders]

    def offer(self, ref: str) -> Offer | None:
        """The core's offer for `ref` as last read (Python side, for the Run bridge)."""
        return self._found.get(ref)

    def declared(self, ref: str) -> Mapping | None:
        """The manifest block of the experiment `ref` as last read (None: unknown or unreadable;
        Python side, for the Run bridge: the form's roles, settings and groups)."""
        return self._declared.get(ref)

    # Following the bench.

    def _control_moved(self, *unused: object) -> None:
        self._listed = False
        if self._hub.control is None:
            self._token += 1
            self._set_offers([], {}, "")
            self._set_loading(False)
        else:
            self._recompute()

    @Slot()
    def refresh(self) -> None:
        """The bench or a run changed: read the offers again soon (once per `REFRESH_MS`)."""
        if (
            self._hub.control is not None
            and not self._shut
            and not self._timer.isActive()
        ):
            self._timer.start()

    @Slot()
    @_safely("reload")
    def reload(self) -> None:
        """Read the plugin folders again, in a job."""
        self._recompute()

    @Slot(str)
    @_safely("showPluginFolder")
    def showPluginFolder(self, path: str) -> None:
        """Show one of `pluginFolders` in the file manager (any other path is refused: `not-found`)."""
        from nanoapp.bridges import (
            settings,
        )  # looked up at call time: tests replace `open_folder`

        if path not in self.pluginFolders:
            self.refused.emit("showPluginFolder", "not-found", path)
        elif settings.open_folder(Path(path)):
            self.done.emit("showPluginFolder", path)
        else:
            self.refused.emit("showPluginFolder", "os-error", path)

    def _recompute(self) -> None:
        control = self._hub.control
        if control is None or self._shut:
            return
        if self._running:
            self._again = True
            return
        user = self._shell.current_user()
        project = self._shell.project
        folder = user.folder / project if user is not None and project else None
        data_folder = self._context.data_folder
        self._token += 1
        self._running = True
        # "Reading" shows only until the first read: a later one (the bench changed) keeps the
        # empty state, which would otherwise flicker away under the user's click
        self._set_loading(not self._offers and not self._listed)
        self._jobs.add(
            launch(
                self._feed,
                "offers",
                self._token,
                lambda: _read(control, folder, data_folder),
            )
        )

    def relabel(self) -> None:
        """The app's language changed: the offers again, their texts in it."""
        self._set_offers(
            list(self._found.values()), self._preparing, self._last_used_name()
        )

    def _set_loading(self, loading: bool) -> None:
        if loading != self._loading:
            self._loading = loading
            self.loadingChanged.emit()

    def _set_offers(
        self,
        found: list[Offer],
        preparing: Mapping[str, float],
        newest: str,
        declared_moved: bool = False,
    ) -> None:
        maps = [_offer_map(offer, preparing, self._context.language) for offer in found]
        fresh = {offer.ref: offer for offer in found}
        # the map holds a few of an offer's fields: a change in the rest (a range, a default, a
        # role's settings, `confirm`) is a change too, for the form open on it
        moved = declared_moved or fresh != self._found
        self._found = fresh
        if maps != self._offers or moved:
            self._offers = maps
            self._apply_filter()
            self.offersChanged.emit()
        last = next(
            (o.ref for o in found if plain_text(o.name) == newest and not o.problem), ""
        )
        if last != self._last_used:
            self._last_used = last
            self.lastUsedChanged.emit()
        values = _last_map(fresh.get(last), self._last_read)
        if values != self._last_values:
            self._last_values = values
            self.lastValuesChanged.emit()

    def _on_job(self, job: Job) -> None:
        self._jobs.discard(job)
        if self._shut:
            return
        if job.kind == "offers":
            self._offers_read(job)
        else:
            self._prepared(job)

    def _offers_read(self, job: Job) -> None:
        self._running = False
        again, self._again = self._again, False
        if self._hub.control is not None and job.key == self._token:
            if job.error is not None:
                log.error("The offers were not read: %s", job.error)
                self.refused.emit("reload", "internal", _one_line(job.error))
            else:
                offers, newest, declared, self._last_read = job.outcome
                self._listed = True
                moved = declared != self._declared
                self._declared = declared
                self._set_offers(offers, self._preparing, newest, moved)
            # loading ends once the offers are in: a listener told of the end finds them
            self._set_loading(False)
            if self.on_listed is not None:
                self.on_listed()  # a later read leaves `loading` as it was
        if again:
            self._recompute()

    # Opening and preparing.

    @Slot(str)
    @_safely("open")
    def open(self, ref: str) -> None:
        """Make `ref` the experiment of the Run bridge and show its page."""
        offer = self._found.get(ref)
        if offer is None:
            self.refused.emit("open", "not-found", ref)
            return
        if offer.problem:
            self.refused.emit("open", "unreadable", ref)
            return
        if self.on_open is not None:
            self.on_open(offer)
        self._shell.setSection("experiments")
        self.done.emit("open", ref)

    @Slot(str)
    @_safely("prepare")
    def prepare(self, ref: str) -> None:
        """Build the environment of the experiment's plugin, in a job."""
        offer = self._found.get(ref)
        if offer is None or offer.problem:
            self.refused.emit("prepare", "not-found", ref)
            return
        plugin, folder = offer.plugin, Path(offer.folder)
        if plugin in self._preparing:
            return
        if self._hub.changing(plugin):
            self.refused.emit("prepare", "plugin-changing", plugin)
            return
        stop = threading.Event()
        self._stops[plugin] = stop
        self._hub.set_building(plugin, True)
        self._preparing[plugin] = self.clock()
        self._set_offers(
            list(self._found.values()), self._preparing, self._last_used_name()
        )
        self._jobs.add(
            launch(
                self._feed,
                "prepare",
                (plugin, ref),
                lambda: environments.ensure(plugin, folder, stop=stop),
            )
        )

    def _last_used_name(self) -> str:
        found = self._found.get(self._last_used)
        return plain_text(found.name) if found is not None else ""

    @Slot(str)
    @_safely("cancelPrepare")
    def cancelPrepare(self, ref: str) -> None:
        """Stop building the environment of the experiment's plugin."""
        offer = self._found.get(ref)
        stop = self._stops.get(offer.plugin) if offer is not None else None
        if stop is None:
            self.refused.emit("cancelPrepare", "not-found", ref)
            return
        stop.set()

    def _prepared(self, job: Job) -> None:
        plugin, ref = job.key  # type: ignore[misc]
        cancelled = self._stops.pop(plugin, None)
        self._preparing.pop(plugin, None)
        self._hub.set_building(plugin, False)
        error = job.error
        cause = getattr(error, "cause", "")
        if error is None:
            self.done.emit("prepare", ref)
        elif cause == "cancelled" or (cancelled is not None and cancelled.is_set()):
            self.done.emit("cancelPrepare", ref)
        elif isinstance(error, environments.EnvironmentProblem):
            self.refused.emit("prepare", cause, _one_line(error))
        else:
            log.error("The environment of %s was not built: %s", plugin, error)
            self.refused.emit("prepare", "internal", _one_line(error))
        self._set_offers(
            list(self._found.values()), self._preparing, self._last_used_name()
        )
        self._recompute()

    # The end.

    def shutdown(self) -> None:
        """Stop the builds and wait for the jobs (the app is quitting)."""
        self._shut = True
        self._timer.stop()
        for plugin, stop in self._stops.items():
            stop.set()
            self._hub.set_building(plugin, False)
        for job in list(self._jobs):
            job.thread.join(JOIN_WAIT)
            if job.thread.is_alive():
                log.error(
                    "An experiments job (%s) did not end in %s seconds",
                    job.kind,
                    JOIN_WAIT,
                )
        self._jobs.clear()

    def release(self) -> None:
        """Cut what this bridge keeps to itself, after `shutdown()` (see `Running.close`)."""
        self._shut = True
        release_feed(self._feed)
        self.on_open = None
        self.on_listed = None
        self._offers, self._shown, self._found, self._declared = [], [], {}, {}
