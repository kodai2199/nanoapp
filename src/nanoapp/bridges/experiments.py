"""The Experiments bridge: what the open project's instruments can run, and what is in the way of each."""

from __future__ import annotations

import logging
import re
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import replace
from pathlib import Path
from typing import Any

from nanoapp_core import copies, environments, wiring
from nanoapp_core.errors import Refused
from nanoapp_core.experiments import Offer, sdk_kind_label
from nanoapp_core.names import plain_text
from nanoapp_core.settings import EXPERIMENT_ORDERS, plugin_folders
from nanoapp_core.plugins import ExperimentSpec
from nanoapp_core.problems import LANGUAGES, Problem
from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot

from nanoapp._shipped import shipped_plugins
from nanoapp_core.plotmodel import say
from nanoapp.bridges.base import (
    Bridge,
    action,
    problem_of,
    progress_map,
    refuse,
    said,
    state,
)
from nanoapp.bridges.authors import Authors
from nanoapp.bridges.instruments import Instruments
from nanoapp.bridges.context import AppContext
from nanoapp.bridges.finder import fold, fold_words
from nanoapp.bridges.runs.common import LATEST
from nanoapp.bridges.shell import Shell

log = logging.getLogger("nanoapp.experiments")

REFRESH_MS = 300  # the offers are worked out at most this often (the instruments change all the time)
# what a run going shows that its end takes away: the run itself, and the outputs it moved (zero again)
_WITH_THE_RUN = ("run-active", "output-not-zero")
_BLANKS = re.compile(r"\s+")
_PLUGIN_WORDS = re.compile(r"[\s\-_.]+")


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
    return say(sdk_kind_label(kind) or (labels or {}).get(kind), language) or kind


def _kind_words(kinds: object, labels: Mapping[str, Any] | None) -> dict[str, str]:
    """The kind (or the kinds a role may be bound to) said in each language, for a sentence that
    names it."""
    names = [kinds] if isinstance(kinds, str) else list(kinds)  # type: ignore[call-overload]
    return {
        language: ", ".join(_kind_label(str(name), language, labels) for name in names)
        for language in LANGUAGES
    }


def blocker_said(
    blocker: Problem, labels: Mapping[str, Any] | None = None
) -> dict[str, Any]:
    """A blocker as the screens read it (`said`): a `wrong-kind` names its kinds in words
    (`labels`: the offer's `kind_labels`), and a `run-active` that names its experiment also
    carries `ending`, the sentence for a run that is over and still being finished."""
    shown: dict[str, Any] = {}
    if blocker.code == "wrong-kind":
        shown = {
            name: _kind_words(blocker.facts[name], labels) for name in ("kind", "bound")
        }
    told = said(blocker, **shown)
    if blocker.code == "run-active" and blocker.facts.get("experiment"):
        told["ending"] = said(Problem("run-ending", dict(blocker.facts)))
    return told


def _home(folder: object) -> Path:
    """The folder the user knows: an author's, never the copy of it."""
    copy = copies.copy_of(Path(str(folder)))
    return copy.home if copy is not None else Path(str(folder))


def _offer_map(
    offer: Offer, preparing: Mapping[str, float], language: str
) -> dict[str, Any]:
    """One offer as the screen reads it. `since` is when its plugin's environment began to build."""
    blockers = [blocker_said(b, offer.kind_labels) for b in offer.blockers]
    building = offer.plugin in preparing
    shown = copies.shown(_home(offer.folder)) if offer.problem else None
    unread = None if shown is None or shown.copy else shown.problem
    return {
        "ref": offer.ref,
        "name": say(offer.name, language),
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
                "name": p.name,
                "label": say(p.label, language) or p.name,
            }
            for p in offer.parameters
        ],
        "canStart": not blockers and not offer.problem and not building,
        "blocker": blockers[0] if blockers else {},
        "blockers": blockers,
        "problem": said(offer.problem),
        "file": str(_home(offer.folder) / "pyproject.toml") if offer.problem else "",
        "preparing": building,
        # it never loaded: `prepare` reads it again
        "again": unread is not None and unread.code != "plugin-reading",
        "since": preparing.get(offer.plugin, 0.0) if building else 0.0,
    }


def _haystack(offer: Mapping[str, Any]) -> list[str]:
    """The words a filter looks in: the name's, the plugin's and, for a damaged plugin, the file's."""
    words = fold_words(str(offer["name"]), _BLANKS) + fold_words(
        str(offer["plugin"]), _PLUGIN_WORDS
    )
    if offer["file"]:
        words += fold_words(Path(offer["file"]).name, _PLUGIN_WORDS)
    return words


def _picks_of(
    data: Any, instruments: Any, user: Any, project: str
) -> Callable[..., dict[str, Any]] | None:
    """What the list reads an experiment's roles as before its page binds them: the
    channels `wiring.resolve_picks` gives (saved choice, then the label match, then the
    user's last) and its saved lists. Read only; the page binds them when it opens."""
    if user is None or not project:
        return None
    saved = _saved_in(data, user, project)
    last = user.settings.last_channels

    def picks(scope: str, roles: Any) -> dict[str, Any]:
        mine, used = saved.get(scope, {}), last.get(scope, {})
        chosen = wiring.resolve_picks(
            roles,
            instruments.fitting,
            instruments.channel_key,
            mine,
            used,
        )
        found: dict[str, Any] = {n: c.channel for n, c in chosen.items()}
        # declared now: a name the author renamed is left alone
        found.update(wiring.saved_lists(roles, instruments.channel_key, mine))
        return found

    return picks


def _saved_in(data: Any, user: Any, project: str) -> Mapping[str, Mapping[str, Any]]:
    """The project's saved connections ({} with no project, or a file that cannot be read)."""
    if user is None or not project:
        return {}
    try:
        return wiring.load_connections(data.connections_path(user, project))
    except (ValueError, OSError) as error:
        log.warning("Connections not read: %s", error)
        return {}


def _lacking_of(
    data: Any, instruments: Any, user: Any, project: str
) -> Callable[[str, Any], list[str]]:
    """The channels an experiment's saved lists name that its instruments lack, by its ref and
    roles. The page's bindings have no say: the saved list is what it opens with."""
    saved = _saved_in(data, user, project)

    def lacking(ref: str, roles: Any) -> list[str]:
        lists = wiring.saved_lists(roles, instruments.channel_key, saved.get(ref, {}))
        return [
            channel
            for role in roles
            for channel in lists.get(role.name, ())
            if channel not in {c.channel for c in instruments.fitting(role.kind)}
        ]

    return lacking


def _read(
    control: Any,
    project_folder: Path | None,
    data_folder: Any,
    picks: Any = None,
    lacking: Callable[[str, Any], list[str]] | None = None,
) -> tuple[list, str, dict[str, Mapping], list[tuple[str, Any, str]]]:
    """The offers, the experiment of the project's newest run, as a ref ("" when not offered), the
    manifest block of each experiment that can be read (the form's roles, settings and headings)
    and the experiments of the newest runs, distinct, newest first, as (ref, name as recorded, start)."""
    offers = list(control.offers() if picks is None else control.offers(picks))
    newest = ""
    recent: list[tuple[str, Any, str]] = []
    seen: set[str] = set()
    offered = {offer.ref for offer in offers}
    # the first offer of each name, one that can run before a damaged one
    named = {
        plain_text(offer.name): offer.ref
        for offer in sorted(reversed(offers), key=lambda offer: not offer.problem)
    }

    def ref_of(run: Any) -> str:
        """What the record names; its name only when that is not offered (two plugins may offer
        experiments of one name)."""
        name = plain_text(run.experiment)
        return run.entry if run.entry in offered else named.get(name, "")

    if project_folder is not None:
        runs = data_folder.runs(project_folder, below=False)
        for run in runs:  # newest first
            ref = ref_of(run)
            key = ref or plain_text(run.experiment)
            if run.kind == "experiment" and key not in seen:
                seen.add(key)
                recent.append((ref, run.experiment, run.started))
        measured = [run for run in runs if run.kind == "experiment"]
        if measured:
            last = max(measured, key=lambda run: (run.started, run.folder.name))
            newest = ref_of(last)
    specs: dict[str, ExperimentSpec] = {}
    ask = getattr(control, "spec", None)
    for offer in offers if ask is not None else ():
        found = None if offer.problem else ask(offer.ref)
        if found is not None:
            specs[offer.ref] = found
    for place, offer in enumerate(offers):
        spec = specs.get(offer.ref)
        if lacking and spec and (channels := lacking(offer.ref, spec.roles)):
            first = Problem("not-on-instruments", {"channels": channels})
            offers[place] = replace(offer, blockers=(first, *offer.blockers))
    return offers, newest, specs, recent


class Experiments(Bridge):
    """The experiments of the open project.

    `shown` (the offers that match `filter`, in `order`: every word of the filter starts a word
    of an offer's name or plugin; all of them when it is blank),
    `order` ("last-used": the experiments of the project's newest runs first, then the rest by name, the damaged
    ones last; "name": all by name; kept for each user, changed with `setOrder`),
    `offers` (maps: ref, name, plugin, version, roles, parameters (name, label), canStart, blocker, blockers, problem, file,
    preparing, since), `lastUsed` (the ref of the experiment of the project's newest run), `latest` (up to three
    `{ref, name, when}`: the experiments of its newest runs, each once, newest first; `ref` is "" for one that is not offered), `pluginFolders`
    and `loading`. `open(ref)` shows an experiment's page; `prepare(ref)` builds its plugin's
    environment. `refusedProblem(action, problem)` says why a slot did nothing (the problem as `said`
    gives it: `unknown-experiment`, `plugin-damaged`, `plugin-changing`, an environment's own,
    `internal`); `done(action, detail)` did; `prepareFailed(plugin, problem)` building the
    plugin's environment failed. `prepareProgress` says how each build is going, by plugin name (what
    `Plugins.prepareProgress` says: `step`, `name`, `size`, `done`, `total`, `fraction`), while the offer is
    `preparing`.
    """

    offers = state("QVariantList", [])
    shown = state("QVariantList", [])
    lastUsed = state(str, "")
    latest = state("QVariantList", [])
    prepareProgress = state("QVariantMap", {})
    loading = state(bool, False)
    filterChanged = Signal()
    orderChanged = Signal()
    done = Signal(str, str)  # action, detail
    prepareFailed = Signal(
        str, "QVariantMap"
    )  # plugin, problem: a build of its environment failed

    def __init__(
        self,
        context: AppContext,
        shell: Shell,
        instruments: Instruments,
        parent: QObject | None = None,
        *,
        authors: Authors | None = None,
    ) -> None:
        super().__init__(context, parent)
        self._authors = authors
        self._shell = shell
        self._instruments = instruments
        self._hub = instruments.hub
        self._filter = ""
        self._found: dict[str, Offer] = {}
        self._specs: dict[str, ExperimentSpec] = {}
        self._recent: list[tuple[str, Any, str]] = []
        self._preparing: dict[str, float] = {}
        self._stops: dict[str, threading.Event] = {}
        self._again = False  # the offers changed again meanwhile
        self._reads = 0  # reads launched, counted
        self._stale_to = (
            0  # reads up to this one began before the core let its control go
        )
        self._listed = False  # the offers of this control were read once
        # Set by the Run bridge: called with the offer that `open` chose.
        self.on_open: Callable[[Offer], None] | None = None
        # Set by the Run bridge: called when a read of the offers ends, changed or not.
        self.on_listed: Callable[[], None] | None = None
        self.clock: Callable[[], float] = time.time
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(REFRESH_MS)
        self._timer.timeout.connect(self._recompute)
        self._hub.subscribe(self._control_moved)
        instruments.instrumentsChanged.connect(self.refresh)
        instruments.zeroingChanged.connect(self.refresh)
        instruments.notSafeChanged.connect(self.refresh)
        instruments.readyChanged.connect(self.refresh)
        shell.projectChanged.connect(self._control_moved)
        shell.projectChanged.connect(self._clear_filter)
        shell.userChanged.connect(self._order_moved)

    # Properties.

    pluginFolders = Property(
        "QVariantList", lambda self: self._plugin_places(), constant=True
    )

    def _get_filter(self) -> str:
        return self._filter

    def _set_filter(self, text: str) -> None:
        if text != self._filter:
            self._filter = text
            self._list()
            self.filterChanged.emit()

    filter = Property(str, _get_filter, _set_filter, notify=filterChanged)

    def _clear_filter(self) -> None:
        self._set_filter("")

    def _get_order(self) -> str:
        user = self._shell.current_user()
        return user.settings.experiment_order if user else EXPERIMENT_ORDERS[0]

    order = Property(str, _get_order, notify=orderChanged)

    @action("setOrder", str)
    def setOrder(self, value: str) -> None:
        """List the experiments by `value`, one of `EXPERIMENT_ORDERS`; kept in the user's settings."""
        if value not in EXPERIMENT_ORDERS:
            refuse("invalid-value", value=value)
        if value != self.order:
            self._context.write_setting("user", "experiment_order", value)
            self._order_moved()

    def _order_moved(self) -> None:
        self._list()
        self.orderChanged.emit()

    def _list(self) -> None:
        """Show the offers in which every word of the filter starts a word, in the order chosen."""
        words = fold_words(self._filter, _BLANKS)
        shown = [
            offer
            for offer in self.offers
            if all(
                any(one.startswith(word) for one in _haystack(offer)) for word in words
            )
        ]
        shown.sort(key=lambda offer: fold(offer["name"]))
        if self.order == "last-used":
            used = {ref: i for i, (ref, _, _) in enumerate(self._recent)}

            never = len(self._recent)  # after every place, those of removed ones too

            def place(offer: Mapping[str, Any]) -> int:
                if offer["file"]:  # damaged
                    return never + 1
                return used.get(offer["ref"], never)

            shown.sort(key=place)
        self.shown = shown

    def _plugin_places(self) -> list[str]:
        folders = plugin_folders(
            self._context.folders.settings,
            self._context.app_root,
            shipped=shipped_plugins(),
            include_hidden=True,  # places to show the user, not what is read
        )
        return [str(folder) for folder in folders]

    @property
    def listed(self) -> bool:
        """A list of the offers was read and none is loading."""
        return self._listed and not self.loading

    def offer(self, ref: str) -> Offer | None:
        """The core's offer for `ref` as last read (Python side, for the Run bridge)."""
        return self._found.get(ref)

    def spec(self, ref: str) -> ExperimentSpec | None:
        """The manifest spec of the experiment `ref` as last read (None: unknown or unreadable;
        Python side, for the Run bridge: the form's roles, settings and headings)."""
        return self._specs.get(ref)

    # Following the instruments.

    def _control_moved(self, *unused: object) -> None:
        self._listed = False
        if self._hub.control is None:
            self.drop_launches("reload")
            self._again = False
            self._set_offers([], {}, "")
            self.loading = False
        else:
            self._recompute()

    @Slot()
    def refresh(self) -> None:
        """The instruments or a run changed: read the offers again soon (once per `REFRESH_MS`)."""
        if (
            self._hub.control is not None
            and not self._shut
            and not self._timer.isActive()
        ):
            self._timer.start()

    def says_run_active(self) -> bool:
        """Some offer (as last read) still has "a run is going" among its blockers."""
        return any(
            blocker.code == "run-active"
            for offer in self._found.values()
            for blocker in offer.blockers
        )

    def control_free(self) -> None:
        """A check of a form found the core has let the control go of the run it named: the
        offers read before it still say "a run is going" (and the outputs it moved are away from
        zero), and any read out began before it. They say it is over now, as the check did, and are
        read again for the rest."""
        named = {
            ref: offer
            for ref, offer in self._found.items()
            if any(
                b.code == "run-active" and b.facts.get("experiment")
                for b in offer.blockers
            )
        }
        if not named:
            return
        self._stale_to = self._reads
        found = {
            ref: replace(
                offer,
                blockers=tuple(
                    b for b in offer.blockers if b.code not in _WITH_THE_RUN
                ),
            )
            if ref in named
            else offer
            for ref, offer in self._found.items()
        }
        self._set_offers(list(found.values()), self._preparing, self.lastUsed)
        self.refresh()

    @action("reload")
    def reload(self) -> None:
        """Read the plugin folders again, in a job; an author's not loaded yet is read."""
        if self._authors is not None:
            self._authors.look()
        self._recompute()

    @action("showPluginFolder", str)
    def showPluginFolder(self, path: str) -> None:
        """Show one of `pluginFolders` in the file manager (any other path is refused: `not-found`)."""
        from nanoapp.bridges import (
            settings,
        )  # looked up at call time: tests replace `open_folder`

        if path not in self.pluginFolders:
            raise Refused(Problem("not-found", {"name": path}))
        if not settings.open_folder(Path(path)):
            raise Refused(Problem("os-error", {"reason": path}))
        self.done.emit("showPluginFolder", path)

    def _recompute(self) -> None:
        control = self._hub.control
        if control is None or self._shut:
            return
        if self.launching("reload"):
            self._again = True
            return
        user = self._shell.current_user()
        project = self._shell.project
        folder = user.folder / project if user is not None and project else None
        data_folder, instruments = self._context.data_folder, self._instruments
        # "Reading" shows only until the first read: a later one (the instruments changed) keeps the
        # empty state, which would otherwise flicker away under the user's click
        self.loading = not self.offers and not self._listed
        self._reads += 1
        number = self._reads
        self.launch(
            "reload",
            lambda: _read(
                control,
                folder,
                data_folder,
                _picks_of(data_folder, instruments, user, project),
                _lacking_of(data_folder, instruments, user, project),
            ),
            lambda outcome: self._read_done(outcome, number),
            self._read_failed,
        )

    def relabel(self) -> None:
        """The app's language changed: the offers again, their texts in it."""
        self._set_offers(list(self._found.values()), self._preparing, self.lastUsed)

    def _set_offers(
        self,
        found: list[Offer],
        preparing: Mapping[str, float],
        newest: str,
        specs_moved: bool = False,
    ) -> None:
        maps = [_offer_map(offer, preparing, self._context.language) for offer in found]
        fresh = {offer.ref: offer for offer in found}
        # the map holds a few of an offer's fields: a change in the rest (a range, a default, a
        # role's settings, `confirm`) is a change too, for the form open on it
        moved = specs_moved or fresh != self._found
        self._found = fresh
        if maps != self.offers or moved:
            forced = maps == self.offers  # only the rest of an offer moved
            self.offers = maps
            if forced:
                self.offersChanged.emit()
        self._list()  # a run may have moved the order alone
        last = fresh.get(newest)
        self.lastUsed = newest if last is not None and not last.problem else ""
        self.latest = [
            {
                "ref": ref if ref in fresh else "",
                "name": say(name, self._context.language),
                "when": when,
            }
            for ref, name, when in self._recent[:LATEST]
        ]

    def _read_done(self, outcome: Any, number: int = 0) -> None:
        again, self._again = self._again, False
        if self._shut:
            return
        if number <= self._stale_to:
            # began before the control was let go: it still says "a run is going", the offers
            # already say it is over
            if again:
                self._recompute()
            return
        if self._hub.control is not None:
            offers, newest, specs, self._recent = outcome
            self._listed = True
            moved = specs != self._specs
            self._specs = specs
            self._set_offers(offers, self._preparing, newest, moved)
            self._listing_over()
        if again:
            self._recompute()

    def _read_failed(self, error: BaseException) -> None:
        again, self._again = self._again, False
        if self._shut:
            return
        if self._hub.control is not None:
            self.refusedProblem.emit("reload", said(problem_of(error, (), "reload")))
            self._listing_over()
        if again:
            self._recompute()

    def _listing_over(self) -> None:
        """Loading ends once the offers are in: the listener is told, and a later read leaves
        `loading` alone."""
        self.loading = False
        if self.on_listed is not None:
            self.on_listed()

    # Opening and preparing.

    def _enter(self, ref: str) -> None:
        offer = self._found.get(ref)
        if offer is None:
            raise Refused(Problem("unknown-experiment", {"experiment": ref}))
        if offer.problem:
            if offer.problem.code == "plugin-reading":  # no fault: said as it is
                raise Refused(offer.problem)
            raise Refused(Problem("plugin-damaged", {"experiment": ref}))
        if self.on_open is not None:
            self.on_open(offer)
        # opening is what cures "form-outdated": a folder changed on disk is read again, and
        # a form made from the old one is dropped when the new offers come
        self._recompute()

    @action("open", str)
    def open(self, ref: str) -> None:
        """Make `ref` the experiment of the Run bridge and show its page."""
        self._enter(ref)
        self._shell.setSection("experiments")
        self.done.emit("open", ref)

    @action("choose", str)
    def choose(self, ref: str) -> None:
        """Make `ref` the experiment of the Run bridge and stay on the page in hand (the queue's
        side sheet sets up its next run)."""
        self._enter(ref)
        self.done.emit("choose", ref)

    @action("prepare", str)
    def prepare(self, ref: str) -> None:
        """Build the environment of the experiment's plugin, in a job; one that never loaded
        is read again."""
        offer = self._found.get(ref)
        if offer is not None and self._authors is not None:
            home = _home(offer.folder)
            found = copies.shown(home)
            if found is not None and found.copy is None:  # an author's, not loaded yet
                self._authors.read(str(home))
                return
        if offer is None or offer.problem:
            raise Refused(Problem("unknown-experiment", {"experiment": ref}))
        plugin, folder = offer.plugin, Path(offer.folder)
        if plugin in self._preparing:
            return
        if self._hub.changing(plugin):
            raise Refused(Problem("plugin-changing", {"plugin": plugin}))
        stop = threading.Event()
        self._stops[plugin] = stop
        self._hub.set_building(plugin, True)
        self._preparing[plugin] = self.clock()
        self._set_offers(list(self._found.values()), self._preparing, self.lastUsed)
        self.launch(
            f"prepare:{plugin}",  # one key a plugin: builds of other plugins run side by side
            lambda: environments.ensure(
                plugin, folder, stop=stop, progress=self.reporter(plugin)
            ),
            lambda _: self._built(plugin, ref, None),
            lambda error: self._built(plugin, ref, error),
        )

    def on_progress(self, key: str, event: Any) -> None:
        if key in self._preparing:  # not a late word of a build that is over
            self.prepareProgress = {**self.prepareProgress, key: progress_map(event)}

    @action("cancelPrepare", str)
    def cancelPrepare(self, ref: str) -> None:
        """Stop building the environment of the experiment's plugin."""
        offer = self._found.get(ref)
        stop = self._stops.get(offer.plugin) if offer is not None else None
        if stop is None:
            raise Refused(Problem("unknown-experiment", {"experiment": ref}))
        stop.set()

    def _built(self, plugin: str, ref: str, error: BaseException | None) -> None:
        cancelled = self._stops.pop(plugin, None)
        self._preparing.pop(plugin, None)
        self.prepareProgress = {
            key: one for key, one in self.prepareProgress.items() if key != plugin
        }
        self._hub.set_building(plugin, False)
        cause = getattr(error, "cause", "")
        if error is None:
            self.done.emit("prepare", ref)
        elif cause == "cancelled" or (cancelled is not None and cancelled.is_set()):
            self.done.emit("cancelPrepare", ref)
        elif isinstance(error, environments.EnvironmentProblem):
            self.prepareFailed.emit(plugin, said(problem_of(error)))
        else:
            self.refusedProblem.emit("prepare", said(problem_of(error, (), "prepare")))
        self._set_offers(list(self._found.values()), self._preparing, self.lastUsed)
        self._recompute()

    # The end.

    def _stop_work(self) -> None:
        self._timer.stop()
        for plugin, stop in self._stops.items():
            stop.set()
            self._hub.set_building(plugin, False)
