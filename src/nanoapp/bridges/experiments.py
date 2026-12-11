"""The Experiments bridge: what the open project's bench can run, and what is in the way of each."""

from __future__ import annotations

import logging
import re
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import replace
from pathlib import Path
from typing import Any

from nanoapp_core import environments
from nanoapp_core.datafolder import last_parameters
from nanoapp_core.errors import Blocker, Refused
from nanoapp_core.experiments import Offer, sdk_kind_label
from nanoapp_core.names import plain_text
from nanoapp_core.settings import plugin_folders
from nanoapp_core.plugins import ExperimentSpec
from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot

from nanoapp._shipped import shipped_plugins
from nanoapp.bridges._text import in_language
from nanoapp.bridges.base import (
    Bridge,
    action,
    coded,
    environment_refusal,
    one_line,
    refusal,
    refuse,
    state,
)
from nanoapp.bridges.bench import Bench
from nanoapp.bridges.context import AppContext
from nanoapp.bridges.finder import fold
from nanoapp.bridges.runs.wording import _choice_label, _labelled, _value_and_unit
from nanoapp.bridges.shell import Shell

log = logging.getLogger("nanoapp.experiments")

REFRESH_MS = (
    300  # the offers are worked out at most this often (the bench changes all the time)
)
# what a run going shows that its end takes away: the run itself, and the outputs it moved (zero again)
_WITH_THE_RUN = ("run-active", "output-not-zero")
JOIN_WAIT = 5.0  # seconds a closing app waits for a job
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
    return (
        in_language(sdk_kind_label(kind) or (labels or {}).get(kind), language) or kind
    )


def _kinds_label(
    kinds: object, language: str, labels: Mapping[str, Any] | None
) -> str | list[str]:
    """One kind in words, or each of a list of kinds (the ones a channel plays)."""
    if isinstance(kinds, list):
        return [_kind_label(str(k), language, labels) for k in kinds]
    return _kind_label(str(kinds), language, labels)


def blocker_detail(
    blocker: Blocker, language: str = "en", labels: Mapping[str, Any] | None = None
) -> Any:
    """A blocker's detail as plain data; a `wrong-kind` one (role, found, wanted) names the
    kinds in words (`labels`: the offer's `kind_labels`)."""
    detail = _plain(blocker.detail)
    if blocker.code == "wrong-kind":
        detail = [
            detail[0],
            *(_kinds_label(k, language, labels) for k in detail[1:3]),
            *detail[3:],  # the methods the driver lacks, as they are
        ]
    return detail


def refusal_detail(
    error: Refused, language: str = "en", labels: Mapping[str, Any] | None = None
) -> list[Any]:
    """The detail a coded refusal of a start is told with: its facts (as a blocker of the same
    code has them), then the core's sentence, which the screen says for a code it has no words
    for."""
    return [
        *blocker_detail(Blocker(error.code, tuple(error.detail)), language, labels),
        one_line(error),
    ]


def start_refusal(
    error: Refused, language: str = "en", labels: Mapping[str, Any] | None = None
) -> tuple[str, Any]:
    """The `(code, detail)` a `Refused` of a start is told as: a coded one by its code with its
    facts and sentence, any other as `refused` with the sentence."""
    if error.code and isinstance(error.detail, tuple):
        return error.code, refusal_detail(error, language, labels)
    return "refused", one_line(error)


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
        **coded(offer.problem),
        "file": str(Path(offer.folder) / "pyproject.toml") if offer.problem else "",
        "preparing": building,
        "since": preparing.get(offer.plugin, 0.0) if building else 0.0,
    }


def _last_map(
    offer: Offer | None, last: Mapping | None, language: str = "en"
) -> dict[str, Any]:
    """The parameters of the last used experiment's last run in the project, as the Runs list's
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
                **_value_and_unit(value, spec.get("unit")),
                **_labelled(_choice_label(spec.get("choice_labels"), value, language)),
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
    and the parameters of that experiment's last run (what its page starts from; None for none)."""
    offers = list(control.offers())
    newest = ""
    values = None
    if project_folder is not None:
        runs = data_folder.runs(project_folder, below=False)
        if runs:
            newest = plain_text(
                max(runs, key=lambda run: (run.started, run.folder.name)).experiment
            )
            values = last_parameters(project_folder, newest)
    specs: dict[str, ExperimentSpec] = {}
    ask = getattr(control, "spec", None)
    for offer in offers if ask is not None else ():
        found = None if offer.problem else ask(offer.ref)
        if found is not None:
            specs[offer.ref] = found
    return offers, newest, specs, values


class Experiments(Bridge):
    """The experiments of the open project.

    `shown` (the offers that match `filter`, in the same order: every word of the filter starts a word
    of an offer's name or plugin; all of them when it is blank),
    `offers` (maps: ref, name, plugin, version, roles, parameters (name, label), canStart, blocker, blockers, problem, file,
    preparing, since), `lastUsed` (the ref of the experiment of the project's newest run), `pluginFolders`
    and `loading`. `open(ref)` shows an experiment's page; `prepare(ref)` builds its plugin's
    environment. `refused(action, code, detail)` says why a slot did nothing (`not-found`,
    `unreadable`, an environment's `uv-missing`, `lock-outdated`, `lock-missing`, `build-failed`,
    `internal`); `done(action, detail)` that it did; `prepareFailed(plugin, code, detail)` that building a
    plugin's environment failed (`code` as `environment_refusal` gives it, `detail` what uv said).
    """

    offers = state("QVariantList", [])
    shown = state("QVariantList", [])
    lastUsed = state(str, "")
    lastParameters = state("QVariantMap", {})
    loading = state(bool, False)
    filterChanged = Signal()
    done = Signal(str, str)  # action, detail
    prepareFailed = Signal(
        str, str, str
    )  # plugin, code, detail: a build of its environment failed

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
        self._filter = ""
        self._found: dict[str, Offer] = {}
        self._specs: dict[str, ExperimentSpec] = {}
        self._last_read: Mapping | None = None
        self._preparing: dict[str, float] = {}
        self._stops: dict[str, threading.Event] = {}
        self._again = False  # the offers changed again meanwhile
        self._reads = 0  # reads launched, counted
        self._stale_to = (
            0  # reads up to this one began before the core let its control go
        )
        self._listed = False  # the offers of this control were read once
        self._shut = False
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
        bench.rolesChanged.connect(self.refresh)
        bench.instrumentsChanged.connect(self.refresh)
        bench.zeroingChanged.connect(self.refresh)
        bench.notSafeChanged.connect(self.refresh)
        bench.readyChanged.connect(self.refresh)
        shell.projectChanged.connect(self._control_moved)
        shell.projectChanged.connect(self._clear_filter)

    # Properties.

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
                for offer in self.offers
                if all(
                    any(one.startswith(word) for one in _haystack(offer))
                    for word in words
                )
            ]
        else:
            shown = list(self.offers)
        self.shown = shown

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

    def spec(self, ref: str) -> ExperimentSpec | None:
        """The manifest spec of the experiment `ref` as last read (None: unknown or unreadable;
        Python side, for the Run bridge: the form's roles, settings and groups)."""
        return self._specs.get(ref)

    # Following the bench.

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
        """The bench or a run changed: read the offers again soon (once per `REFRESH_MS`)."""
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
            if any(b.code == "run-active" and b.detail for b in offer.blockers)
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
        self._set_offers(list(found.values()), self._preparing, self._last_used_name())
        self.refresh()

    @action("reload")
    def reload(self) -> None:
        """Read the plugin folders again, in a job."""
        self._recompute()

    @action("showPluginFolder", str)
    def showPluginFolder(self, path: str) -> None:
        """Show one of `pluginFolders` in the file manager (any other path is refused: `not-found`)."""
        from nanoapp.bridges import (
            settings,
        )  # looked up at call time: tests replace `open_folder`

        if path not in self.pluginFolders:
            refuse("not-found", path)
        if not settings.open_folder(Path(path)):
            refuse("os-error", path)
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
        data_folder = self._context.data_folder
        # "Reading" shows only until the first read: a later one (the bench changed) keeps the
        # empty state, which would otherwise flicker away under the user's click
        self.loading = not self.offers and not self._listed
        self._reads += 1
        number = self._reads
        self.launch(
            "reload",
            lambda: _read(control, folder, data_folder),
            lambda outcome: self._read_done(outcome, number),
            self._read_failed,
        )

    def relabel(self) -> None:
        """The app's language changed: the offers again, their texts in it."""
        self._set_offers(
            list(self._found.values()), self._preparing, self._last_used_name()
        )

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
            self._apply_filter()
            if forced:
                self.offersChanged.emit()
        last = next(
            (o.ref for o in found if plain_text(o.name) == newest and not o.problem), ""
        )
        self.lastUsed = last
        values = _last_map(fresh.get(last), self._last_read, self._context.language)
        self.lastParameters = values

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
            offers, newest, specs, self._last_read = outcome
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
            self.refused.emit("reload", *refusal(error, (), "reload"))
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

    @action("open", str)
    def open(self, ref: str) -> None:
        """Make `ref` the experiment of the Run bridge and show its page."""
        offer = self._found.get(ref)
        if offer is None:
            refuse("not-found", ref)
        if offer.problem:
            refuse("unreadable", ref)
        if self.on_open is not None:
            self.on_open(offer)
        self._shell.setSection("experiments")
        self.done.emit("open", ref)

    @action("prepare", str)
    def prepare(self, ref: str) -> None:
        """Build the environment of the experiment's plugin, in a job."""
        offer = self._found.get(ref)
        if offer is None or offer.problem:
            refuse("not-found", ref)
        plugin, folder = offer.plugin, Path(offer.folder)
        if plugin in self._preparing:
            return
        if self._hub.changing(plugin):
            refuse("plugin-changing", plugin)
        stop = threading.Event()
        self._stops[plugin] = stop
        self._hub.set_building(plugin, True)
        self._preparing[plugin] = self.clock()
        self._set_offers(
            list(self._found.values()), self._preparing, self._last_used_name()
        )
        self.launch(
            f"prepare:{plugin}",  # one key a plugin: builds of other plugins run side by side
            lambda: environments.ensure(plugin, folder, stop=stop),
            lambda _: self._built(plugin, ref, None),
            lambda error: self._built(plugin, ref, error),
        )

    def _last_used_name(self) -> str:
        found = self._found.get(self.lastUsed)
        return plain_text(found.name) if found is not None else ""

    @action("cancelPrepare", str)
    def cancelPrepare(self, ref: str) -> None:
        """Stop building the environment of the experiment's plugin."""
        offer = self._found.get(ref)
        stop = self._stops.get(offer.plugin) if offer is not None else None
        if stop is None:
            refuse("not-found", ref)
        stop.set()

    def _built(self, plugin: str, ref: str, error: BaseException | None) -> None:
        cancelled = self._stops.pop(plugin, None)
        self._preparing.pop(plugin, None)
        self._hub.set_building(plugin, False)
        cause = getattr(error, "cause", "")
        if error is None:
            self.done.emit("prepare", ref)
        elif cause == "cancelled" or (cancelled is not None and cancelled.is_set()):
            self.done.emit("cancelPrepare", ref)
        elif isinstance(error, environments.EnvironmentProblem):
            self.prepareFailed.emit(plugin, *environment_refusal(error))
        else:
            self.refused.emit("prepare", *refusal(error, (), "prepare"))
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
        if self.join_launches(JOIN_WAIT):
            log.error("An experiments job did not end in %s seconds", JOIN_WAIT)
        self.drop_launches()

    def release(self) -> None:
        """Cut what this bridge keeps to itself, after `shutdown()` (see `Running.close`)."""
        self._shut = True
        self.drop_launches()
        self.on_open = None
        self.on_listed = None
        self.offers, self.shown, self._found, self._specs = [], [], {}, {}
