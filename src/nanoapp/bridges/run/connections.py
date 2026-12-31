"""The connections bridge: the roles of the experiment the page has open, the channels that fit
each, and the one chosen.

A choice made on the page is held in memory (`hold`): bound and shown, never written. Confirm is the
only writer (`save`, one write of the experiment's whole table), then `keep`.

`roles` is `[{name, kind, kindLabel, label, shape, choice, how, candidates}]`: `choice` is
`"instrument:channel"` or `""` (a list role: its saved channels joined by `, `), `how` says where
it came from (`saved`, `label`, `last` or `""`, a pick not yet confirmed), and `candidates` is `[{channel, label, limits, atEnds}]`,
the channels that can play the role (`label` is what the channel is wired to, `limits` the
`{name: value}` it carries). `open(ref)` resolves the roles of the experiment and binds them
on the live instruments for the page, `close()` unbinds the page.
"""

from __future__ import annotations

import errno
import logging
import os
from collections.abc import Mapping, Sequence
from typing import Any

from nanoapp_core import wiring
from nanoapp_core.errors import Refused
from nanoapp_core.instrument_files import InstrumentsError
from nanoapp_core.problems import Problem
from nanoapp_core.wiring import Candidate
from PySide6.QtCore import QObject

from nanoapp_core.plotmodel import say
from nanoapp.bridges.base import Bridge, action, said, state
from nanoapp.bridges.context import AppContext
from nanoapp.bridges.experiments import _kind_label, _saved_in
from nanoapp.bridges.shell import Shell

log = logging.getLogger(__name__)


def read_scope(
    context: AppContext, shell: Shell, scope: str
) -> tuple[Mapping[str, Any], wiring.MadeOn]:
    """What the project saved for `scope` (an experiment, or a series' controller) and the
    instruments it was confirmed on. An unreadable file confirms nothing."""
    data, user, project = context.data_folder, shell.current_user(), shell.project
    if user is None or not project:
        return {}, {}
    try:
        path = data.connections_path(user, project)
        made_on = wiring.load_made_on(path).get(scope, {})
    except ValueError, OSError:
        made_on = {}
    return _saved_in(data, user, project).get(scope, {}), made_on


def project_gone(shell: Shell) -> Problem | None:
    """The problem of a project whose folder is no longer there (renamed elsewhere):
    nothing saved in it can be read."""
    user, project = shell.current_user(), shell.project
    if user is None or not project or (user.folder / project).is_dir():
        return None
    why = os.strerror(errno.ENOENT)
    return Problem("save-folder", {"project": project, "why": why})


def write_scope(
    context: AppContext,
    shell: Shell,
    scope: str,
    table: Mapping[str, wiring.Chosen],
    instruments: Any,
) -> None:
    """Confirm's one write: the whole table of `scope`. Nothing is written for a project
    that is gone, nor over a file that cannot be read."""
    user, project = shell.current_user(), shell.project
    if user is None or not project:
        raise Refused(Problem("closed"))
    if gone := project_gone(shell):
        raise Refused(gone)
    path = context.data_folder.connections_path(user, project)
    try:
        wiring.save(path, scope, table, instruments.defined())
    except InstrumentsError as error:
        facts = {"detail": str(error)}
        raise Refused(Problem("unreadable-connections", facts)) from None


def remember_last(
    context: AppContext, shell: Shell, chosen: Mapping[str, Mapping[str, str]]
) -> None:
    """Keep the channels confirmed, by scope, as the user's last choice."""
    user = shell.current_user()
    if user is None or not any(chosen.values()):
        return
    after = user.settings
    for scope, channels in chosen.items():
        after = wiring.remember(after, scope, channels)
    try:
        saved = context.data_folder.save_settings(user, after)
    except OSError as error:  # the connections are confirmed all the same
        log.warning("Last used channels not kept: %s", error)
        return
    shell.adopt_user(saved)


class ExperimentConnections(Bridge):
    """Which channel plays each role of the open experiment, for the page that shows them."""

    roles = state("QVariantList", [])
    experiment = state(str, "")

    def __init__(
        self,
        context: AppContext,
        shell: Shell,
        instruments: Any,
        experiments: Any,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(context, parent)
        self._shell = shell
        self._instruments = instruments
        self._experiments = experiments
        self._choices: dict[str, wiring.Choice] = {}
        self._lists: dict[str, list[str]] = {}
        self._kept: set[str] = set()  # list roles whose channels the project saved
        self._decls: tuple[Any, ...] = ()
        self._labels: Mapping[str, Any] = {}
        self._scope = ""
        self._chosen: dict[str, list[str]] | None = None  # `chosen`, read once
        self._made_on: wiring.MadeOn | None = None  # `made_on`, likewise
        shell.projectChanged.connect(self.close)
        shell.userChanged.connect(self.close)
        instruments.instrumentsChanged.connect(self._show)
        instruments.activeChanged.connect(self._bind_again)
        experiments.offersChanged.connect(self._follow)

    # Python side, for the Run bridge.

    def rows(self) -> list[dict[str, Any]]:
        """One row per channel that fits a role of the open experiment (`role[i]` per place of a
        list), the chosen one first: the channels the form's picks are offered."""
        found = []
        for role in self.roles:
            names = [c for c in role["choice"].split(", ") if c]
            kept = role["name"] in self._kept
            chosen = set(names)
            names += [
                c["channel"] for c in role["candidates"] if c["channel"] not in names
            ]
            ends = {c["channel"]: c["atEnds"] for c in role["candidates"]}
            for place, channel in enumerate(names):
                listed = role["shape"] == "list"
                row = {
                    "name": f"{role['name']}[{place}]" if listed else role["name"],
                    "role": role["name"],
                    "channel": channel,
                    "kindLabel": role["kindLabel"],
                    "chosen": channel in chosen,
                    "atEnds": ends.get(channel, []),
                    "keepOnly": bool(ends.get(channel)) and "zero" not in ends[channel],
                }
                if channel not in ends:  # saved, and gone: never offered, never sent
                    row["missingCode"] = "not-on-instruments"
                if kept:  # a saved list: only its channels start picked
                    row["saved"] = channel in chosen
                found.append(row)
        return found

    def chosen(self) -> Mapping[str, list[str]]:
        """What the project saved for the open experiment: each role's channels, under the
        instruments' current names."""
        if self._chosen is None:
            current = self._instruments.channel_key
            self._chosen = {
                role: [current(c) for c in wiring.channels_of(v)]
                for role, v in self._saved().items()
            }
        return self._chosen

    def made_on(self) -> wiring.MadeOn:
        """The instruments the project confirmed the open experiment's channels on."""
        if self._made_on is None:
            self._made_on = read_scope(self._context, self._shell, self._scope)[1]
        return self._made_on

    def replaced(self, channels: Sequence[str]) -> dict[str, bool]:
        """The instruments of `channels` that were not confirmed (`wiring.replaced`)."""
        return wiring.replaced(channels, self.made_on(), self._instruments.defined())

    def approved(self, channels: Sequence[str]) -> wiring.MadeOn:
        """The record a request for `channels` carries (`wiring.vouched`)."""
        return wiring.vouched(channels, self.made_on(), self._instruments.defined())

    def project_gone(self) -> Problem | None:
        return project_gone(self._shell)

    def forget_chosen(self) -> None:
        """Read the file again the next time."""
        self._chosen = self._made_on = None

    def hold(self, picks: Mapping[str, Sequence[str]]) -> None:
        """The form's picks of these roles, in memory: bound and shown, not saved."""
        current, changed = self._instruments.channel_key, False
        for decl in self._decls:
            if (channels := picks.get(decl.name)) is None:
                continue
            if decl.shape == "list":
                held = self._lists.get(decl.name, [])
            else:
                channel = self._choices.get(decl.name, wiring.Choice()).channel
                held = [channel] if channel else []
            if [current(c) for c in held] == [current(c) for c in channels]:
                continue
            changed = True
            if decl.shape == "list":
                self._lists[decl.name] = list(channels)
            else:
                self._choices[decl.name] = wiring.Choice(next(iter(channels), None))
        if not changed:
            return
        self._bind_said()
        self._show()

    def save(self, picks: Mapping[str, Sequence[str]]) -> None:
        """`write_scope` of the open experiment, a role left empty too."""
        table: dict[str, wiring.Chosen] = {}
        for decl in self._decls:
            channels = list(picks.get(decl.name, ()))
            one = next(iter(channels), "")
            table[decl.name] = channels if decl.shape == "list" else one
        write_scope(self._context, self._shell, self._scope, table, self._instruments)
        self.forget_chosen()

    def keep(self, picks: Mapping[str, Sequence[str]]) -> None:
        """What `save` wrote: shown as saved, bound, and remembered as the user's last choice."""
        lists = [d.name for d in self._decls if d.shape == "list"]
        singles = [d.name for d in self._decls if d.shape != "list"]
        self._lists = {n: list(picks.get(n, ())) for n in lists}
        self._kept = set(lists)
        for name in singles:
            self._choices[name] = wiring.Choice(
                next(iter(picks.get(name, ())), None), "saved"
            )
        self._bind()
        self._show()
        chosen = {n: picks[n][0] for n in singles if picks.get(n)}
        remember_last(self._context, self._shell, {self._scope: chosen})

    # QML.

    @action("open", str)
    def open(self, ref: str) -> None:
        """Resolve the roles of experiment `ref` and bind them on the instruments for the page."""
        self.close()
        offer = self._experiments.offer(ref)
        spec = self._experiments.spec(offer.ref) if offer is not None else None
        if offer is None or spec is None:
            return
        self._scope = offer.ref
        self._decls, self._labels = tuple(spec.roles), offer.kind_labels
        saved, current = self._saved(), self._instruments.channel_key
        kept = wiring.saved_lists(self._decls, current, saved)
        self._lists = {
            d.name: kept.get(d.name, []) for d in self._decls if d.shape == "list"
        }
        self._kept = set(kept)
        self._choices = wiring.resolve_picks(
            self._decls, self._instruments.fitting, current, saved, self._last()
        )
        # named and shown first: a refused binding leaves the experiment open, to act on
        self.assign(experiment=ref)
        self._show()
        self._bind()

    @action("close")
    def close(self) -> None:
        """The page is shut: what it chose is no longer bound, and nothing is shown."""
        scope, self._scope, self._decls = self._scope, "", ()
        self._choices, self._lists, self._kept = {}, {}, set()
        self.forget_chosen()
        if scope:
            self._instruments.attempt("channels.unbind_scope", scope)
        self.assign(roles=[], experiment="")

    # Inside.

    def _follow(self) -> None:
        """The open experiment's plugin was replaced, with other roles: resolve and bind them again."""
        offer = self._experiments.offer(self._scope) if self._scope else None
        spec = self._experiments.spec(offer.ref) if offer is not None else None
        if spec is None:
            return
        roles = [(d.name, d.kind, d.shape) for d in spec.roles]
        if roles != [(d.name, d.kind, d.shape) for d in self._decls]:
            self.open(self._scope)

    def _saved(self) -> Mapping[str, Any]:
        data, user = self._context.data_folder, self._shell.current_user()
        return _saved_in(data, user, self._shell.project).get(self._scope, {})

    def _last(self) -> Mapping[str, str]:
        user = self._shell.current_user()
        return user.settings.last_channels.get(self._scope, {}) if user else {}

    def _bind_said(self) -> None:
        """`_bind`; a refusal is said, and the page stays."""
        try:
            self._bind()
        except Refused as error:
            self.refusedProblem.emit("hold", said(error.problem))

    def _bind_again(self) -> None:
        """Instruments newly opened hold nothing of the open page: bind it once."""
        if self._scope and self._instruments.active:
            self._bind_said()
            self._show()

    def _bind(self) -> None:
        """What the page chose is what the live instruments hold for it."""
        roles: dict[str, Any] = {n: c.channel for n, c in self._choices.items()}
        roles.update(self._lists)
        failure = self._instruments.attempt(
            "channels.bind_scope", self._scope, roles, self._decls
        )
        if failure is not None:
            raise Refused(failure)

    def _show(self) -> None:
        """The roles as QML reads them, with the limits the instruments carry now."""
        if not self._scope:
            return
        self.forget_chosen()
        language, current = self._context.language, self._instruments.channel_key
        saved = {c for channels in self.chosen().values() for c in channels}
        shown = []
        for decl in self._decls:
            candidates = self.candidates(decl.kind)
            if decl.shape == "list":
                held = self._lists.get(decl.name, ())
                choice = ", ".join(map(current, held))
                how = "saved" if decl.name in self._kept else ""
            else:
                picked = self._choices.get(decl.name, wiring.Choice())
                choice = current(picked.channel) if picked.channel else ""
                how = picked.how
            stale = self.replaced([c for c in choice.split(", ") if c in saved])
            if stale:
                how = ""
            shown.append(
                {
                    "name": decl.name,
                    "kind": decl.kind,
                    "kindLabel": _kind_label(decl.kind, language, self._labels),
                    "label": say(decl.label, language) or decl.name,
                    "shape": decl.shape,
                    "choice": choice,
                    "how": how if choice else "",
                    # its saved channel is on another instrument than the confirmed one
                    "replaced": next((n for n, other in stale.items() if other), ""),
                    "candidates": candidates,
                }
            )
        self.assign(roles=shown)

    def candidates(self, kind: str) -> list[dict[str, Any]]:
        """The channels that play `kind`, with what each is wired to and its limits."""
        limits = {i["name"]: i.get("limits", {}) for i in self._instruments.instruments}
        return [
            {
                "channel": c.channel,
                "label": c.wired_to,
                "limits": _limits_of(limits, c),
                "atEnds": list(c.at_end),
            }
            for c in self._instruments.fitting(kind)
        ]

    def relabel(self) -> None:
        """The language changed: the role labels again."""
        self._show()


def _limits_of(
    limits: Mapping[str, Mapping[str, Mapping[str, float]]], found: Candidate
) -> dict[str, float]:
    """The limits `found` carries: its instrument's own, then its channel's."""
    name, _, channel = found.channel.partition(":")
    table = limits.get(name, {})
    return {**table.get("", {}), **(table.get(channel, {}) if channel else {})}
